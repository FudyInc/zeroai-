#!/usr/bin/env python3
"""Revisa que ZERO esté vivo y avisa al celular si algo se cayó.

Sin IA a propósito: comprobar si un puerto responde no requiere criterio. La
cuota de un modelo es lo escaso; gastarla acá sería quemar lo caro en lo barato.

Solo avisa cuando algo URGENTE falla (ver SALUD_REPETIR_MISMO_AVISO_HORAS en
zero/config.py) — un aviso por cada revisión buena entrena a
ignorarlos, y el día que importe no lo vas a mirar. El antirrebote de
`zero.alerts` evita además 48 avisos seguidos por una misma caída.

    python3 scripts/revisar-salud.py           # revisa y avisa si hay falla
    python3 scripts/revisar-salud.py --probar  # fuerza un aviso, para verificar el canal

Aviso por silencio: si HEALTHCHECK_PING_URL está en .env, cada revisión termina
con un ping a Healthchecks.io («sigo vivo», o /fail si hubo algo urgente). Si el
PC se apaga o se cuelga, esta revisión no corre, el ping no llega y Healthchecks
avisa desde afuera — lo único que esta revisión no puede ver de sí misma.

Solo stdlib.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from zero import salud_infra        # noqa: E402
from zero._env import load_env      # noqa: E402
from zero.alerts import notify_owner  # noqa: E402
from zero.salud_clientes import (NO_URGENTE, PREFIJO_CLIENTE, aviso_cliente,  # noqa: E402
                                  problema_puente, revisar_clientes)
from zero.config import (DEFAULT_INBOUND_CLIENT_ID, GOLDEN_MOTOR, LLM_SALDO_AVISO_USD, SALUD_DASHBOARD_URL,  # noqa: E402
                         SALUD_DASHBOARD_USUARIO, SALUD_REINICIOS_MAX_ENTRE_REVISIONES,
                         SALUD_REPETIR_MISMO_AVISO_HORAS, SALUD_SERVICIOS_SISTEMA,
                         SALUD_TIMER_MAX_HORAS, SALUD_TIMERS_DIARIOS)

load_env()

TUNEL = (os.environ.get("WHATSAPP_WEBHOOK_URL") or "https://handpick-monogamy-spiny.ngrok-free.dev/api/webhooks/whatsapp").strip()


def _servicio(nombre: str, usuario: bool = False) -> bool:
    cmd = ["systemctl"] + (["--user"] if usuario else []) + ["is-active", "--quiet", nombre]
    return subprocess.run(cmd).returncode == 0


def _http(url: str, esperados: tuple, timeout: float = 12.0) -> bool:
    """True si responde alguno de los códigos esperados. Un 401 en una ruta con
    login es señal de SALUD, no de falla: el servicio está y está protegido."""
    req = urllib.request.Request(url, headers={"ngrok-skip-browser-warning": "true"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status in esperados
    except urllib.error.HTTPError as e:
        return e.code in esperados
    except Exception:
        return False


def _modelo_a_probar() -> str:
    """El modelo que atiende WhatsApp, con la misma regla que api.py::_whatsapp_local_model.

    Probar otro modelo era peor que no probar: cada 30 min cargaba qwen2.5 en la GPU,
    sacaba de ahí a qwen3 (el de WhatsApp) y el siguiente cliente esperaba la recarga
    de 8,6 GB pasando por la RAM (registro de Ollama, 2026-11-03)."""
    from zero.config import WHATSAPP_ENGINE
    return ((os.environ.get("WHATSAPP_MODEL") or "").strip() or
            (os.environ.get("LOCAL_MODEL") or "").strip() or
            WHATSAPP_ENGINE["model"])


def _nube_principal() -> bool:
    """WhatsApp contesta con la nube y el local no entra en la cadena (2026-11-08).
    Entonces probar Ollama sería justo lo que tumbaba el PC: cargar ~9 GB cada 30 min."""
    from zero.config import WHATSAPP_ENGINE
    nube = WHATSAPP_ENGINE.get("cloud") or {}
    return (WHATSAPP_ENGINE.get("primary") == "cloud" and not WHATSAPP_ENGINE.get("local_backup")
            and bool(nube.get("enabled"))
            and bool((os.environ.get(nube.get("key_env") or "") or "").strip()))


def _anthropic_principal() -> bool:
    """WhatsApp contesta con Claude (Anthropic) y el local no entra en la cadena (2026-11-20).

    Entonces Ollama y la nube gratis no importan: revisarlos solo daría avisos falsos."""
    from zero.config import WHATSAPP_ENGINE
    return WHATSAPP_ENGINE.get("primary") == "anthropic" and not WHATSAPP_ENGINE.get("local_backup")


def _nube_responde() -> bool:
    """GET /models: comprueba key y red sin gastar tokens ni cupo de requests de chat."""
    from zero.config import WHATSAPP_ENGINE
    from zero.backends import USER_AGENT
    nube = WHATSAPP_ENGINE["cloud"]
    try:
        req = urllib.request.Request(
            nube["base_url"].rstrip("/") + "/models",
            headers={"Authorization": "Bearer " + os.environ[nube["key_env"]].strip(),
                     "User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status == 200
    except Exception:
        return False


def _ollama_responde() -> bool:
    """No basta con que el puerto abra: el modelo tiene que contestar de verdad.
    Un Ollama arriba con el modelo descargado de VRAM deja al agente colgado."""
    try:
        cuerpo = json.dumps({
            "model": _modelo_a_probar(),
            "messages": [{"role": "user", "content": "di ok"}],
            "max_tokens": 5,
        }).encode()
        req = urllib.request.Request(
            "http://localhost:11434/v1/chat/completions", data=cuerpo,
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=120) as r:
            mensaje = json.loads(r.read())["choices"][0]["message"]
        # qwen3 piensa antes de contestar: con 5 tokens se los gasta en `reasoning` y
        # `content` llega vacío. Que haya generado algo es prueba de vida suficiente.
        return bool(mensaje.get("content") or mensaje.get("reasoning")
                    or mensaje.get("reasoning_content"))
    except Exception:
        return False


# Cuánto atrás se mira para decidir si algo corrió en mock. El timer es de 30 min:
# una ventana un poco mayor evita que un evento caiga justo entre dos revisiones.
VENTANA_MOCK_MIN = 45

# Clientes que NO son producción. Sin excluirlos el detector gritaría por el trabajo
# de la propia casa, y un aviso que suena siempre se ignora justo el día que importa.
#
#   auditoria → scripts/auditar.py:99 corre el pipeline en mock contra este cliente en
#               CADA auditoría, o sea al menos una vez al día.
#   acme      → el cliente del comando canónico de CLAUDE.md, el que se teclea a mano
#               para probar algo.
#
# La suite ya no aparece acá: desde tests/__init__.py escribe su telemetría en un
# temporal, no en la de producción. Antes inventaba client_id propios (`listable`,
# `vocabulario`, `veloz`) y no había forma de excluirlos por nombre.
CLIENTES_NO_PRODUCCION = ("auditoria", "acme")


def _corrio_en_mock() -> list:
    """Agentes que corrieron con motor mock en la última ventana.

    Este es el detector, y la razón por la que existe: ZERO dejó de ser mock-first el
    2026-09-08 y ya no debería haber un solo agente respondiendo con plantillas. Pero
    apagar el mock en `api.py` cierra las puertas que conozco — no prueba que no quede
    otra. Esto mira el resultado en vez de la intención: si algo respondió en mock, se
    ve acá, venga de donde venga.

    Es distinto de comprobar que Ollama responde. Ollama puede estar arriba y un agente
    igual haber caído a mock por otro camino: una ruta que se saltó `_agents_best`, un
    proceso viejo levantado antes del cambio, o `ZERO_PIPELINE_MOCK_OK` filtrado a un
    .env. Los tres son silenciosos y los tres se ven en la telemetría.
    """
    try:
        from zero import telemetry
        eventos = telemetry.eventos(limit=200)
    except Exception as e:                       # noqa: BLE001
        # Un detector que se cae en silencio es peor que no tenerlo: se diría igual
        # que "todo bien". Que su propia falla sea una falla reportada.
        return [f"no se pudo leer la telemetría para detectar mocks: {e}"]

    corte = time.time() - VENTANA_MOCK_MIN * 60
    culpables = sorted({e.get("agent") or "?" for e in eventos
                        if (e.get("engine") or "") == "mock"
                        and (e.get("ts") or 0) >= corte
                        and (e.get("client_id") or "") not in CLIENTES_NO_PRODUCCION})
    if not culpables:
        return []
    return [f"corrieron en MOCK en los últimos {VENTANA_MOCK_MIN} min: "
            + ", ".join(culpables)
            + " — el motor real falló o algo se saltó la puerta de api.py"]


# --- prueba diaria del agente (zero-golden) -----------------------------------
# El timer de las 04:30 tiene Persistent=true, y eso no basta: en WSL la máquina a
# veces arranca, se apaga sola ~19 s después y vuelve a arrancar. La corrida atrasada
# se dispara en ese arranque efímero, muere con 'signal', y el timer la da por hecha.
# Así pasaron 6 días (10-28 → 11-03) sin una sola prueba completa. Esto mira el
# RESULTADO —la última corrida que terminó— y no si el timer disparó.
GOLDEN_UNIT = "zero-golden.service"
GOLDEN_MAX_HORAS = 26          # una al día + margen; pasado esto se relanza sola
GOLDEN_URGENTE_HORAS = 50      # dos días sin prueba ya no es un atraso: es una falla
GOLDEN_REINTENTO_MIN = 120     # no relanzar en cada revisión si la anterior sigue fallando


# Lo que probar-agente.py imprime SOLO cuando corrió los casos contra el motor (exit 0
# o 1). Con el motor caído sale con 2 sin imprimirlo, y systemd igual registra
# "Finished" (SuccessExitStatus=0 1 2): esa corrida terminó, pero no probó nada.
_GOLDEN_PROBO = ("casos dentro de las reglas", "regla(s) rota(s)")


def _journal(*args: str) -> str:
    r = subprocess.run(["journalctl", "--user", "--no-pager", *args],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "journalctl falló").strip()[:200])
    return r.stdout


def _ultima_prueba_completa():
    """Epoch (s) de la última corrida de zero-golden que PROBÓ al agente, o None.

    Completa = systemd la registró como terminada (JOB_RESULT=done; las que mataron con
    'signal' no) Y su propia salida dice que corrió los casos (`_GOLDEN_PROBO`).
    Levanta si el journal no se puede leer: un detector mudo diría "todo bien"."""
    salida = _journal(f"USER_UNIT={GOLDEN_UNIT}", "JOB_TYPE=start", "JOB_RESULT=done",
                      "-o", "json", "-r", "-n", "20")
    for linea in salida.splitlines():
        if not linea.strip():
            continue
        d = json.loads(linea)
        inv = d.get("USER_INVOCATION_ID") or d.get("INVOCATION_ID")
        if inv and any(m in _journal(f"_SYSTEMD_INVOCATION_ID={inv}", "-o", "cat")
                       for m in _GOLDEN_PROBO):
            return int(d["__REALTIME_TIMESTAMP"]) / 1e6
    return None


def _estado_unidad(unidad: str):
    """(ActiveState, epoch del último arranque o None) de una unidad de usuario."""
    r = subprocess.run(["systemctl", "--user", "show", unidad, "--timestamp=unix",
                        "-p", "ActiveState", "-p", "InactiveExitTimestamp"],
                       capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "systemctl show falló").strip()[:200])
    props = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)
    ts = props.get("InactiveExitTimestamp", "").lstrip("@")
    return props.get("ActiveState", ""), (float(ts) if ts.replace(".", "").isdigit() else None)


def _prueba_diaria() -> list:
    """Si la última prueba completa del agente es más vieja que GOLDEN_MAX_HORAS, la relanza.

    Corre desde zero-salud (cada 30 min, primera vez 5 min después del arranque), o
    sea ya pasado el arranque efímero que mata a la del timer."""
    try:
        ultima = _ultima_prueba_completa()
    except Exception as e:                       # noqa: BLE001
        return [f"no se pudo leer en el journal la última prueba diaria del agente: {e}"]
    ahora = time.time()
    horas = None if ultima is None else (ahora - ultima) / 3600
    if horas is not None and horas <= GOLDEN_MAX_HORAS:
        return []
    desde = ("nunca completó una corrida que probara al agente" if ultima is None else
             "sin corrida completa desde " + datetime.fromtimestamp(ultima).strftime("%Y-%m-%d %H:%M"))
    # Lo urgente va con texto ESTABLE: main() agrupa los avisos por su texto, y uno que
    # cambia en cada revisión (horas, estado) saltaría el antirrebote cada 30 min.
    # El detalle de qué se hizo va aparte, como no urgente (se imprime, no avisa).
    fallas = [] if horas is not None and horas <= GOLDEN_URGENTE_HORAS else \
        [f"prueba diaria del agente {desde}"]
    try:
        estado, arranque = _estado_unidad(GOLDEN_UNIT)
    except Exception as e:                       # noqa: BLE001
        return fallas + [f"prueba diaria del agente: no se pudo consultar su unidad: {e}"]
    if estado in ("active", "activating", "deactivating"):
        accion = "hay una corriendo ahora"
    elif arranque is not None and ahora - arranque < GOLDEN_REINTENTO_MIN * 60:
        accion = f"se relanzó hace menos de {GOLDEN_REINTENTO_MIN} min y no terminó"
    else:
        r = subprocess.run(["systemctl", "--user", "start", "--no-block", GOLDEN_UNIT],
                           capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return fallas + ["prueba diaria del agente: no se pudo relanzar: "
                             + (r.stderr or "").strip()[:200]]
        accion = "relanzada ahora"
    horas_txt = "nunca" if horas is None else f"hace {horas:.0f} h"
    return fallas + [NO_URGENTE + f"prueba diaria del agente {desde} ({horas_txt}); {accion}"]


# --- día autónomo (zero-dia) --------------------------------------------------
# El mismo problema que la prueba diaria, y por eso la misma solución. El 2026-12-17 el
# día arrancó 09:24:29 y murió 31 s después con `status=15/TERM` —el administrador de
# usuario de WSL se cierra poco después del arranque— en plena auditoría, o sea ANTES de
# llegar al paso 3, que es donde vive el único monitoreo del día (`tanda.py --avisar`).
# Resultado: un día entero sin auditar, planificar ni ejecutar, y nadie se enteró.
#
# Por qué no un `OnFailure=` en la unidad: ese cierre del administrador de usuario se
# lleva puesto también al handler. Lo único que sobrevive es mirar el RESULTADO desde
# fuera y más tarde, que es justo lo que hace esta revisión (cada 30 min, la primera 5
# min después del arranque, ya pasada la ventana en que WSL mata lo que haya).
#
# El resultado es el sello que `dia.sh` escribe en su ÚLTIMA línea: si está la fecha de
# hoy, el día corrió entero. Que la tanda haya aprobado o no es otra pregunta.
DIA_UNIT = "zero-dia.service"
DIA_HORA_LIMITE = 10           # antes de esta hora no se relanza: el timer de las 08:00
                               # (+ RandomizedDelaySec) todavía tiene su turno
DIA_URGENTE_DIAS = 2           # un día perdido es un atraso; dos ya es una falla
DIA_REINTENTO_MIN = 180        # una tanda completa puede tardar 2 h: no relanzar encima


def _sello_dia() -> str:
    """Ruta del sello de `dia.sh`, con su mismo default y su misma variable de entorno.
    Si se separan, la salud mira un archivo y el día escribe otro, y nadie lo nota."""
    return (os.environ.get("ZERO_DIA_SELLO")
            or os.path.join(os.path.expanduser("~"), ".local", "state", "zero-dia", "ultimo-ok"))


def _dia_autonomo() -> list:
    """Si el día autónomo no terminó hoy, lo relanza; a los DIA_URGENTE_DIAS, avisa.

    Relanzar es seguro y no duplica trabajo: `dia.sh` comprueba el sello al arrancar y
    sale sin hacer nada si ya corrió hoy."""
    ruta = _sello_dia()
    try:
        with open(ruta, encoding="utf-8") as fh:
            sello = fh.read().strip()
    except FileNotFoundError:
        sello = ""
    except OSError as e:
        # Un detector que se cae en silencio diría "todo bien": que su falla sea falla.
        return [f"no se pudo leer el sello del día autónomo ({ruta}): {e}"]
    if sello:
        try:
            fecha = datetime.strptime(sello[:10], "%Y-%m-%d").date()
        except ValueError:
            return [f"el sello del día autónomo no tiene una fecha legible: {sello[:40]!r}"]
    else:
        fecha = None

    ahora_dt = datetime.now()          # hora local: `dia.sh` sella con `date +%F`
    dias = None if fecha is None else (ahora_dt.date() - fecha).days
    if dias is not None and dias <= 0:
        return []
    desde = ("nunca terminó una corrida" if fecha is None else
             f"sin corrida completa desde {fecha.isoformat()}")
    # Texto ESTABLE en lo urgente (la fecha no cambia dentro del día): main() agrupa los
    # avisos por su texto y uno que cambia en cada revisión saltaría el antirrebote.
    fallas = [] if dias is not None and dias < DIA_URGENTE_DIAS else [f"día autónomo {desde}"]

    if ahora_dt.hour < DIA_HORA_LIMITE:
        accion = f"sin relanzar antes de las {DIA_HORA_LIMITE}:00; el timer tiene su turno"
    else:
        try:
            estado, arranque = _estado_unidad(DIA_UNIT)
        except Exception as e:                   # noqa: BLE001
            return fallas + [f"día autónomo: no se pudo consultar su unidad: {e}"]
        if estado in ("active", "activating", "deactivating"):
            accion = "hay uno corriendo ahora"
        elif arranque is not None and time.time() - arranque < DIA_REINTENTO_MIN * 60:
            accion = f"se relanzó hace menos de {DIA_REINTENTO_MIN} min y no terminó"
        else:
            r = subprocess.run(["systemctl", "--user", "start", "--no-block", DIA_UNIT],
                               capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                return fallas + ["día autónomo: no se pudo relanzar: "
                                 + (r.stderr or "").strip()[:200]]
            accion = "relanzado ahora"
    dias_txt = "nunca" if dias is None else f"hace {dias} día(s)"
    return fallas + [NO_URGENTE + f"día autónomo {desde} ({dias_txt}); {accion}"]


def _estado_retenido() -> list:
    """El estado vive solo en state.json hasta reconciliar: que no se olvide. Texto estable
    (el `desde` no cambia) para que el antirrebote lo avise cada ventana, no cada corrida."""
    try:
        from zero import estado_retenido, store
        if store.datos_en_pc():
            return []                            # vivir en local es lo decidido, no una falla
        marca = estado_retenido.leer()
    except Exception as e:                       # noqa: BLE001
        return [f"no se pudo leer el marcador de estado retenido: {e}"]
    if marca is None:
        return []
    return [f"estado retenido en local desde {marca.get('desde') or 'fecha desconocida'}; "
            "correr scripts/reconciliar_estado.py"]


def _leer_memoria():
    from zero.store import make_memory
    raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return make_memory(os.path.join(raiz, os.environ.get("STATE_PATH", "state.json")))


def _saldo_claude(memory=None) -> list:
    """Avisa antes de quedarse sin saldo. Sin saldo anotado a mano no hay nada que decir:
    no se inventa un saldo. Texto estable para que el antirrebote lo repita por ventana."""
    try:
        from zero.pooledge_credit import CLIENT, FIELD, credit_status
        if memory is None:
            memory = _leer_memoria()
        registro = memory.clients.get(CLIENT, {}).get(FIELD)
        if not registro:
            return []
        estado = credit_status(registro)
    except Exception as e:                       # noqa: BLE001
        return [NO_URGENTE + f"no se pudo estimar el saldo de Anthropic del agente PoolEdge: {e}"]
    if estado.get("state") in ("empty", "unavailable") or estado.get("available") is None:
        return []
    if estado["available"] < LLM_SALDO_AVISO_USD:
        return [f"saldo estimado de Anthropic del agente PoolEdge bajo US$ {LLM_SALDO_AVISO_USD:g}: "
                "cargar en console.anthropic.com y actualizar el saldo en el dashboard"]
    return []


def revisar() -> list:
    fallas = list(_estado_retenido())
    nube = _nube_principal()
    claude = _anthropic_principal()
    lista = os.environ.get("ZERO_SALUD_SERVICIOS")
    servicios = tuple(x.strip() for x in lista.split(",") if x.strip()) if lista else SALUD_SERVICIOS_SISTEMA
    for s in servicios + (() if nube or claude else ("ollama",)):
        if not _servicio(s):
            fallas.append(f"el servicio {s} está caído")
    dashboard_usuario = os.environ.get("ZERO_SALUD_DASHBOARD_USUARIO", "1" if SALUD_DASHBOARD_USUARIO else "0") != "0"
    if dashboard_usuario:
        if not _servicio("zero-dashboard", usuario=True):
            fallas.append("el dashboard está caído")
        # is-active no ve un bucle de reinicios: se mira que el puerto conteste.
        elif not _http(SALUD_DASHBOARD_URL, (200,)):
            fallas.append("el dashboard está activo pero no responde en :5173")
    # Resultado, no intención: reinicios acumulados desde la revisión anterior y timers
    # diarios que dejaron de disparar. Una falla de consulta es una falla reportada.
    estado_infra = salud_infra.leer_estado()
    vigiladas = [(s, False) for s in servicios] + ([("zero-dashboard", True)] if dashboard_usuario else [])
    fallas.extend(salud_infra.revisar_reinicios(vigiladas, estado_infra, SALUD_REINICIOS_MAX_ENTRE_REVISIONES))
    salud_infra.grabar_estado(estado_infra)
    # Sin bus de usuario (servidor: ZERO_SALUD_DASHBOARD_USUARIO=0) no se pueden mirar los
    # timers de usuario; los de sistema sí.
    timers = [(u, usr) for u, usr in SALUD_TIMERS_DIARIOS if dashboard_usuario or not usr]
    fallas.extend(salud_infra.revisar_timers(timers, SALUD_TIMER_MAX_HORAS))
    fallas.extend(salud_infra.revisar_canal_de_aviso())
    # 401 = vivo y pidiendo login. Solo un fallo de conexión es problema.
    if not _http("http://localhost:8800/api/config", (200, 401)):
        fallas.append("el backend no responde en :8800")
    if TUNEL and not _http(TUNEL, (200, 401, 403, 405)):
        fallas.append("el túnel público no responde (WhatsApp entrante caído)")
    if claude:
        if not (os.environ.get("ANTHROPIC_API_KEY") or "").strip():
            fallas.append("falta ANTHROPIC_API_KEY: el agente de WhatsApp no puede responder")
    elif nube:
        if not _nube_responde():
            fallas.append("la nube de WhatsApp (Groq) no responde: key o red")
    elif not _ollama_responde():
        fallas.append("el motor local no contesta (WhatsApp caería a la API paga)")
    try:
        memory = _leer_memoria()
    except Exception:
        memory = None
        fallas.append("no se pudo leer el estado para revisar los agentes y el saldo de Anthropic")

    if os.environ.get("WHATSAPP_PROVIDER", "meta").lower() == "web":
        from zero.whatsapp_web import bridge_request, inbox_stats
        cliente_registrado = memory is not None and DEFAULT_INBOUND_CLIENT_ID in memory.clients
        try:
            bridge = bridge_request("/status")
            problema = problema_puente(bridge)
            if problema:
                if cliente_registrado:
                    fallas.append(aviso_cliente(memory, DEFAULT_INBOUND_CLIENT_ID, problema))
                elif bridge.get("qr") or bridge.get("state") == "scan_qr":
                    fallas.append(problema)
                else:
                    fallas.append(f"puente WhatsApp Web sin conexión ({bridge.get('state') or '?'})")
            if bridge.get("pendingInbound", 0):
                fallas.append(f"puente WhatsApp Web: {bridge['pendingInbound']} mensajes aún no aceptados por el backend")
        except Exception:
            problema = "no se pudo verificar el puente WhatsApp Web"
            fallas.append(aviso_cliente(memory, DEFAULT_INBOUND_CLIENT_ID, problema)
                          if cliente_registrado else problema)
        try:
            stats = inbox_stats()
            counts = stats["counts"]
            if counts.get("needs_review", 0):
                fallas.append(NO_URGENTE + f"WhatsApp: {counts['needs_review']} mensajes requieren revisión")
            oldest = stats.get("oldest_unfinished")
            if oldest and (datetime.now(timezone.utc) -
                           datetime.fromisoformat(oldest).replace(tzinfo=timezone.utc)).total_seconds() > 300:
                fallas.append(f"WhatsApp: {counts.get('pending', 0) + counts.get('processing', 0)} mensajes llevan más de 5 minutos sin completar")
        except Exception as e:
            fallas.append(f"no se pudo verificar el puente WhatsApp Web: {e}")
    fallas.extend(_corrio_en_mock())
    # Siempre, no solo con Claude como motor general: el agente de PoolEdge usa
    # Opus directo (LOSETASCHILE_AGENT) sea cual sea WHATSAPP_ENGINE.
    if memory is not None:
        fallas.extend(_saldo_claude(memory))
        fallas.extend(revisar_clientes(memory))
    # Siempre, sea cual sea el motor: el día autónomo no depende del modelo local.
    fallas.extend(_dia_autonomo())
    if (not claude or GOLDEN_MOTOR == "cloud") and os.environ.get("ZERO_SALUD_PRUEBA_DIARIA") != "0":
        # Contra el modelo local, con Claude como motor, no aplica: Ollama está apagado y
        # nunca completaría. Contra la nube sí: es el respaldo real y tiene que contestar.
        # "0" es para máquinas sin zero-golden (el servidor).
        fallas.extend(_prueba_diaria())
    return fallas


def _latido(urgente: bool, texto: str = "") -> None:
    """Avisa a Healthchecks.io que esta revisión corrió. Nunca rompe la revisión."""
    url = (os.environ.get("HEALTHCHECK_PING_URL") or "").strip().rstrip("/")
    if not url:
        return
    if urgente:
        url += "/fail"
    # A un tercero va solo un resumen corto (estados y contadores, nunca datos de
    # leads); el detalle completo sigue llegando por WhatsApp al dueño.
    resumen = "\n".join(linea[:160] for linea in texto.splitlines()[:8])
    try:
        urllib.request.urlopen(urllib.request.Request(
            url, data=resumen.encode(), method="POST"), timeout=10).close()
    except Exception as exc:                       # sin red: el silencio ya es el aviso
        print("latido →", type(exc).__name__, exc)


def _registrar(urgentes: list) -> None:
    """Deja el resultado de esta revisión en .runtime/salud-estado.json, que lee ESTADO.md."""
    estado = salud_infra.leer_estado()
    estado.update(ts=datetime.now().isoformat(timespec="seconds"), urgentes=urgentes,
                  sin_canal_de_aviso=salud_infra.SIN_CANAL in urgentes)
    salud_infra.grabar_estado(estado)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--probar", action="store_true",
                    help="manda un aviso de prueba y sale (para verificar el canal)")
    args = ap.parse_args()

    if args.probar:
        res = notify_owner("ASXUM: aviso de prueba. Si te llegó, el canal funciona.",
                           kind="prueba", throttle_minutes=0)
        print("aviso de prueba →", res["status"],
              "" if res["status"] == "sent" else f"({res.get('reason')})")
        return 0

    try:
        fallas = revisar()
    except Exception as exc:
        _latido(True, f"la revisión de salud se cayó: {type(exc).__name__}")
        raise
    urgentes = [f for f in fallas if not f.startswith(NO_URGENTE)]
    _registrar(urgentes)
    if not fallas:
        print("todo en orden")
        _latido(False)
        return 0

    for f in fallas:
        if f.startswith(NO_URGENTE):
            print("pendiente (sin aviso):", f[len(NO_URGENTE):])
    if not urgentes:
        _latido(False)
        return 0

    texto = "ASXUM tiene problemas:\n· " + "\n· ".join(urgentes)
    print(texto)
    # Healthchecks recibe el estado de falla. Los nombres de negocios van solo a Diego.
    publicas = [f for f in urgentes if not f.startswith(PREFIJO_CLIENTE)]
    resumen = "ASXUM tiene problemas" + "".join("\n· " + f for f in publicas)
    _latido(True, resumen)          # segundo canal: llega aunque WhatsApp sea lo caído
    # Una ventana por cada conjunto de problemas: el mismo se repite cada
    # SALUD_REPETIR_MISMO_AVISO_HORAS; uno distinto sale de inmediato.
    firma = hashlib.sha1("\n".join(sorted(urgentes)).encode()).hexdigest()[:10]
    res = notify_owner(texto, kind=f"salud:{firma}",
                       throttle_minutes=SALUD_REPETIR_MISMO_AVISO_HORAS * 60)
    print("aviso →", res["status"], f"({res.get('reason')})" if res.get("reason") else "")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
