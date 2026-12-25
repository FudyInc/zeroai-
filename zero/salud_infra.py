"""Vigilancia de infraestructura para revisar-salud.py: mira resultados, no intención.

`systemctl is-active` dice que una unidad está viva en este instante; no ve un bucle de
reinicios (el dashboard hizo 3.443 seguidos con status 127 y nadie se enteró), ni un timer
que dejó de disparar. Acá se mira lo que dejó la unidad: reinicios acumulados, que el
puerto conteste, cuándo corrió por última vez cada timer diario.

Todo recibe `run` (subprocess.run) para probarse sin systemd. Los umbrales viven en
`zero/config.py`. Solo stdlib.
"""
from __future__ import annotations

import calendar
import json
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from .alerts import canales_de_aviso

_RAIZ = Path(__file__).resolve().parent.parent

SIN_CANAL = ("SEVERIDAD ALTA: NINGÚN CANAL DE AVISO CONFIGURADO (OWNER_WHATSAPP_TO y "
             "OWNER_EMAIL_TO vacíos): ASXUM no puede avisar de NINGUNA falla")


def ruta_estado() -> Path:
    return Path(os.environ.get("ZERO_SALUD_ESTADO") or _RAIZ / ".runtime" / "salud-estado.json")


def leer_estado() -> Dict:
    """Lo que dejó la revisión anterior. Si no existe o no se puede leer, arranca de cero:
    es solo una línea base, y perderla cuesta a lo más una revisión sin comparar."""
    try:
        d = json.loads(ruta_estado().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:      # noqa: BLE001
        return {}


def grabar_estado(estado: Dict) -> None:
    try:
        ruta = ruta_estado()
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:      # noqa: BLE001 — no poder escribir no puede tumbar la revisión
        pass


def _show(unidad: str, props: Sequence[str], usuario: bool,
          run: Callable = subprocess.run) -> Dict[str, str]:
    cmd = ["systemctl"] + (["--user"] if usuario else []) + ["show", unidad, "--timestamp=unix"]
    for p in props:
        cmd += ["-p", p]
    # TZ=UTC: las propiedades *USec (LastTriggerUSec) ignoran --timestamp=unix y salen como
    # texto en hora local; en UTC al menos el sufijo es fijo y se puede leer.
    r = run(cmd, capture_output=True, text=True, timeout=30, env={**os.environ, "TZ": "UTC"})
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "systemctl show falló").strip()[:200])
    return dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l)


def epoch(texto: str) -> Optional[float]:
    """Epoch de una marca de systemd: `@1797696415` (--timestamp=unix) o el texto
    `Sat 2026-12-19 16:06:55 UTC` que devuelven las propiedades *USec. None si está vacía
    (nunca ocurrió) o no se entiende."""
    t = (texto or "").strip()
    if t.startswith("@") and t[1:].replace(".", "").isdigit():
        return float(t[1:]) or None
    m = re.search(r"(\d{4})-(\d\d)-(\d\d) (\d\d):(\d\d):(\d\d) UTC$", t)
    return float(calendar.timegm(tuple(int(x) for x in m.groups()) + (0, 0, 0))) if m else None


def revisar_reinicios(unidades: Sequence[Tuple[str, bool]], estado: Dict, max_nuevos: int,
                      run: Callable = subprocess.run) -> List[str]:
    """Falla si una unidad se reinició más de `max_nuevos` veces desde la revisión anterior.

    Guarda el NRestarts visto en `estado["nrestarts"]`. Si el contador bajó (la unidad se
    reinició a mano o la máquina arrancó) es una línea base nueva, no una falla. El texto
    de la falla es estable —sin el contador— para que el antirrebote de `zero.alerts` lo
    trate como un solo problema; el detalle va en una línea no urgente aparte."""
    from zero.salud_clientes import NO_URGENTE
    previos = estado.setdefault("nrestarts", {})
    fallas: List[str] = []
    for unidad, usuario in unidades:
        clave = ("user:" if usuario else "system:") + unidad
        try:
            actual = int(_show(unidad, ["NRestarts"], usuario, run).get("NRestarts", ""))
        except Exception as e:     # noqa: BLE001
            fallas.append(NO_URGENTE + f"no se pudo leer NRestarts de {unidad}: {e}")
            continue
        antes = previos.get(clave)
        previos[clave] = actual
        if antes is not None and actual - antes > max_nuevos:
            fallas.append(f"el servicio {unidad} está reiniciándose en bucle")
            fallas.append(NO_URGENTE + f"{unidad}: {actual - antes} reinicios desde la revisión anterior "
                                       f"({antes} -> {actual})")
    return fallas


def revisar_timers(timers: Sequence[Tuple[str, bool]], max_horas: float, ahora: Optional[float] = None,
                   run: Callable = subprocess.run) -> List[str]:
    """Falla si un timer diario cargado no se disparó hace más de `max_horas`.

    Los que no existen en esta máquina se saltan (el servidor no tiene dia ni golden)."""
    from zero.salud_clientes import NO_URGENTE
    ahora = time.time() if ahora is None else ahora
    fallas: List[str] = []
    for unidad, usuario in timers:
        try:
            p = _show(unidad, ["LoadState", "ActiveState", "LastTriggerUSec", "ActiveEnterTimestamp"],
                      usuario, run)
        except Exception as e:     # noqa: BLE001
            # Sin bus de usuario (servidor, o un cron sin sesión) no es una caída de ZERO.
            sin_bus = "connect to bus" in str(e).lower()
            fallas.append((NO_URGENTE if sin_bus else "") + f"no se pudo consultar el timer {unidad}: {e}")
            continue
        if p.get("LoadState") != "loaded":
            continue
        if p.get("ActiveState") != "active":
            fallas.append(f"el timer {unidad} no está activo")
            continue
        ultimo = epoch(p.get("LastTriggerUSec", ""))
        if ultimo is None:
            # Recién activado y aún dentro del plazo: es línea base, no una falla.
            desde = epoch(p.get("ActiveEnterTimestamp", ""))
            if desde is None or (ahora - desde) / 3600 <= max_horas:
                fallas.append(NO_URGENTE + f"el timer {unidad} aún no se ha disparado (activo hace menos de {max_horas:g} h)")
            else:
                fallas.append(f"el timer {unidad} nunca se ha disparado")
        elif (ahora - ultimo) / 3600 > max_horas:
            fallas.append(f"el timer {unidad} no se dispara hace más de {max_horas:g} h")
    return fallas


def revisar_canal_de_aviso() -> List[str]:
    """Sin ningún destinatario de aviso, todo lo demás de la vigilancia habla solo.

    `notify_owner` devuelve «skipped» y nadie lo mira (267 veces entre el 1 y el 19 de
    diciembre de 2026). Esto lo vuelve una falla visible: va al log, a Healthchecks y al
    archivo de estado que lee ESTADO.md."""
    if canales_de_aviso():
        return []
    print(SIN_CANAL)
    return [SIN_CANAL]
