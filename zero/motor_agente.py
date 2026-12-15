"""Ejecuta un paso del día autónomo con el motor elegido por política."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess

from zero import config


DATOS_SENSIBLES = ("state.json", "crm.json", "crm-retenido.json", "users.json",
                   ".env", "whatsapp-web-events.sqlite3", ".runtime")
INSTRUCCION_PRIVACIDAD = (
    "NO abras ni leas state.json, crm.json, crm-retenido.json, users.json, .env, "
    "whatsapp-web-events.sqlite3 ni .runtime/ o su contenido, en ningún directorio."
)


def motor_para(paso: str) -> str:
    """Lee el entorno al ejecutar, también si el script acaba de cargarlo."""
    return os.environ.get(f"ZERO_DIA_MOTOR_{paso.upper()}", config.DIA_MOTOR[paso])


def _respuesta_opencode(salida: str) -> tuple[bool, str]:
    """Extrae solo la respuesta del modelo. Un evento de error invalida el paso."""
    textos = []
    for linea in salida.splitlines():
        if not linea.strip():
            continue
        try:
            evento = json.loads(linea)
        except ValueError:
            return False, "opencode devolvió una línea que no es un evento JSON"
        if not isinstance(evento, dict):
            return False, "opencode devolvió un evento inválido"
        tipo = evento.get("type")
        if tipo == "error":
            error = evento.get("error")
            if isinstance(error, dict):
                datos = error.get("data") or {}
                if isinstance(datos, dict):
                    codigo = datos.get("statusCode")
                    mensaje = datos.get("message") or error.get("name") or "error del proveedor"
                    return False, f"HTTP {codigo}: {mensaje}" if codigo else str(mensaje)
            return False, str(error or "opencode informó un error")
        if tipo == "step_start":
            textos.clear()  # El texto previo a una herramienta no es la respuesta final.
        elif tipo == "text":
            parte = evento.get("part")
            if isinstance(parte, dict) and isinstance(parte.get("text"), str):
                textos.append(parte["text"])
    respuesta = "\n".join(textos).strip()
    return bool(respuesta), respuesta or "opencode devolvió una salida vacía"


CLAVES_API_CLAUDE = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")


_SENALES_CUOTA = ("429", "rate limit", "free-models-per-day", "quota")


def _es_cuota(motivo: str) -> bool:
    texto = (motivo or "").lower()
    return any(senal in texto for senal in _SENALES_CUOTA)


def correr_agente(paso: str, prompt: str, *, sistema: str | None = None,
                  cwd: str | Path, timeout: int,
                  modelo_claude: str | None = None) -> tuple[bool, str, str]:
    """Devuelve (éxito, respuesta o motivo de fallo, motor que respondió).

    Si OpenCode se queda sin cupo (el free tier de OpenRouter se agota con una corrida)
    y el paso está en DIA_RESPALDO_CLAUDE, ese paso se repite con Claude por suscripción."""
    motor = motor_para(paso)
    ok, salida, usado = _correr_con(motor, paso, prompt, sistema=sistema, cwd=cwd,
                                    timeout=timeout, modelo_claude=modelo_claude)
    if (not ok and motor == "opencode" and paso in config.DIA_RESPALDO_CLAUDE
            and _es_cuota(salida)):
        return _correr_con("claude", paso, prompt, sistema=sistema, cwd=cwd,
                           timeout=timeout, modelo_claude=modelo_claude)
    return ok, salida, usado


def _correr_con(motor: str, paso: str, prompt: str, *, sistema: str | None,
                cwd: str | Path, timeout: int,
                modelo_claude: str | None) -> tuple[bool, str, str]:
    entrada = None
    entorno = None
    if motor == "claude":
        cmd = ["claude", "-p", prompt, "--model", modelo_claude or "haiku"]
        if sistema:
            cmd.extend(["--append-system-prompt", sistema])
        if paso == "ejecutor":
            cmd.extend(["--permission-mode", "acceptEdits"])
        # Sin la llave de la API: el CLI usa la suscripción de Claude. Con la llave
        # presente (load_env la carga del .env) cobraría a la API de pago, y sin saldo
        # cada paso fallaba con "credit balance is too low".
        entorno = {k: v for k, v in os.environ.items() if k not in CLAVES_API_CLAUDE}
    elif motor == "opencode":
        # Incluye enlaces rotos. Un error de lectura impide comprobar el aislamiento.
        try:
            presentes = sorted(set(os.listdir(cwd)).intersection(DATOS_SENSIBLES))
        except OSError as exc:
            return False, f"no se pudo comprobar el aislamiento del workspace: {exc}", motor
        if presentes:
            return False, f"workspace con datos sensibles: {', '.join(presentes)}", motor
        modelo = os.environ.get("ZERO_DIA_MODELO_OPENCODE", config.DIA_MODELO_OPENCODE)
        cmd = ["opencode", "run", "-m", modelo, "--format", "json"]
        entrada = f"{sistema}\n\n{prompt}" if sistema else prompt
        # load_env() carga también las claves del negocio. OpenCode solo necesita
        # encontrar su binario, su configuración y la sesión local de OpenRouter.
        variables = ("HOME", "PATH", "LANG", "LC_ALL", "LC_CTYPE", "TMPDIR",
                     "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
                     "XDG_STATE_HOME", "XDG_RUNTIME_DIR")
        entorno = {clave: os.environ[clave] for clave in variables if clave in os.environ}
        if paso == "planificador":
            # Recibe todas las señales por stdin. No necesita abrir archivos ni shell.
            entorno["OPENCODE_CONFIG_CONTENT"] = json.dumps({"permission": {"*": "deny"}})
    else:
        return False, f"motor desconocido para {paso}: {motor!r}", motor

    try:
        resultado = subprocess.run(cmd, input=entrada, cwd=str(cwd), timeout=timeout,
                                   capture_output=True, text=True, env=entorno)
    except subprocess.TimeoutExpired:
        return False, f"{motor} superó el timeout de {timeout}s", motor
    except FileNotFoundError as exc:
        return False, f"no se pudo ejecutar {motor}: {exc}", motor
    except OSError as exc:
        return False, f"falló la ejecución de {motor}: {exc}", motor

    salida = resultado.stdout or ""
    errores = (resultado.stderr or "").strip()
    if motor == "opencode":
        ok, mensaje = _respuesta_opencode(salida)
        if resultado.returncode:
            detalle = errores or (mensaje if not ok else "")
            return False, f"opencode terminó con código {resultado.returncode}: {detalle}", motor
        if not salida.strip() and errores:
            return False, errores, motor
        return ok, mensaje, motor
    if resultado.returncode:
        detalle = errores or salida.strip()
        return False, f"claude terminó con código {resultado.returncode}: {detalle}", motor
    if paso == "ejecutor":
        salida += resultado.stderr or ""
    return True, salida.strip(), motor
