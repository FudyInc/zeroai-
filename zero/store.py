"""Pick the CRM backend — Supabase if configured, else the local JSON file.

This is the single switch between "local dev / mock" and "cloud / team": set
SUPABASE_URL + SUPABASE_KEY and the whole app starts persisting to Postgres
instead of crm.json, with no other code change. `ZERO_DATOS=pc` overrides it and
keeps this machine as the primary store.
"""
from __future__ import annotations

import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from ._env import load_env
from ._supabase import SupabaseError, sb_request
from . import estado_retenido
from .config import (CRM_BREAKER_DOWN_S, CRM_BREAKER_OK_S, CRM_PROBE_TIMEOUT_S,
                     CRM_RETENIDO_SUFIJO)
from .crm import CRM
from .memory import SessionMemory

load_env()


def datos_en_pc() -> bool:
    """`ZERO_DATOS=pc` en el `.env`: este PC es la base principal y ni el estado ni el CRM
    consultan la nube, aunque Supabase esté configurado y responda (Diego, 2026-12-24: el
    tráfico de las tareas automáticas agotaba la cuota gratis)."""
    return (os.environ.get("ZERO_DATOS") or "").strip().lower() == "pc"


def _supabase_on() -> bool:
    return not datos_en_pc() and bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_KEY"))


def ruta_retenido(file_path: str) -> str:
    """Dónde vive el CRM retenido: al lado de `crm.json` (`crm-retenido.json`)."""
    p = Path(file_path)
    return str(p.with_name(f"{p.stem}{CRM_RETENIDO_SUFIJO}{p.suffix or '.json'}"))


class CRMRespaldoRetenido(CRM):
    """CRM local mientras Supabase está caído. Lee y escribe `crm-retenido.json`, que
    nace como copia de `crm.json` en la primera caída.

    Antes era de solo lectura: cada mensaje de WhatsApp de un contacto nuevo fallaba
    al registrar el lead y el cliente se quedaba sin respuesta (caída de nov-dic 2026,
    días sin atender). Ahora lo que se escribe durante la caída queda en un archivo
    aparte, así `crm.json` y su `.bak` no se tocan, y al volver la nube ese archivo
    sigue ahí para fusionarlo (`/api/health` lo avisa con `crm_retenido_pendiente`)."""

    def __init__(self, file_path: str):
        retenido = ruta_retenido(file_path)
        if not os.path.exists(retenido):
            semilla = CRM(file_path)          # un crm.json corrupto falla acá, sin tocarlo
            super().__init__(None)
            self.leads = semilla.leads
            self.path = Path(retenido)
            return
        super().__init__(retenido)


# Breaker en memoria (por proceso): evita sondear Supabase en cada request.
_breaker = {"up": True, "until": 0.0}


def _supabase_up() -> bool:
    now = time.monotonic()
    if _breaker["until"] > now:
        return _breaker["up"]
    url = os.environ["SUPABASE_URL"].rstrip("/")
    try:
        sb_request(url, os.environ["SUPABASE_KEY"], "GET", "crm_leads?select=client_id&limit=1",
                   timeout=CRM_PROBE_TIMEOUT_S)
        up = True
    except (SupabaseError, OSError, ValueError) as e:   # 402 / red / timeout / JSON roto
        print(f"[zero] CRM en la nube no disponible ({e}); uso el CRM local retenido",
              file=sys.stderr)
        up = False
    _breaker["up"] = up
    _breaker["until"] = now + (CRM_BREAKER_OK_S if up else CRM_BREAKER_DOWN_S)
    return up


def make_crm(file_path: str = "crm.json"):
    """CRM en la nube si Supabase está configurado Y responde; si no, el CRM local
    retenido (`CRMRespaldoRetenido`). `SupabaseCRM` carga perezoso (el fallo real llegaría en la primera
    operación, ya dentro del endpoint), así que se sondea acá, con un breaker para no
    sondear en cada request. Lo local no se sincroniza con la nube.

    Con `ZERO_DATOS=pc` sigue siendo `crm-retenido.json`: ahí está lo vigente, y es lo que
    copia el respaldo."""
    if datos_en_pc():
        return CRMRespaldoRetenido(file_path)
    if _supabase_on():
        if _supabase_up():
            from .crm_supabase import SupabaseCRM
            return SupabaseCRM()
        return CRMRespaldoRetenido(file_path)
    return CRM(file_path)


def crm_status(file_path: str = "crm.json") -> dict:
    """Estado del CRM para /api/health: "local", "nube" o "respaldo_local_retenido"
    (este último con la fecha de `crm.json`, para avisar que la base es vieja). Con la
    nube de vuelta, `crm_retenido_pendiente` avisa que hay un retenido sin fusionar."""
    if datos_en_pc():
        # El marcador sigue puesto: en este modo `reconciliar_estado.py --aplicar` se niega.
        return {"crm": "pc", "faltan_datos_nube": estado_retenido.activo()}
    if not _supabase_on():
        return {"crm": "local"}
    pendiente = os.path.exists(ruta_retenido(file_path))
    if _supabase_up():
        return {"crm": "nube", "crm_retenido_pendiente": pendiente}
    try:
        mtime = datetime.fromtimestamp(os.path.getmtime(file_path), timezone.utc).isoformat()
    except OSError:
        mtime = None
    return {"crm": "respaldo_local_retenido", "crm_json_modificado": mtime,
            "crm_retenido_pendiente": pendiente}


def make_memory(file_path: str = "state.json", fresh: bool = False) -> SessionMemory:
    """Cloud state (ICP, secuencias) if Supabase está configurado — si la tabla
    app_state aún no existe, cae al archivo local sin romper nada. Esa primera caída
    deja el marcador de "estado local retenido": mientras exista, se usa el archivo
    local aunque Supabase responda, hasta reconciliar (zero/estado_retenido.py)."""
    if _supabase_on():
        if estado_retenido.activo():
            estado_retenido.avisar()
            return SessionMemory(file_path)
        try:
            from .memory_supabase import SupabaseMemory
            return SupabaseMemory(fresh=fresh)
        except Exception as e:   # tabla ausente / red — degradar a local con aviso
            estado_retenido.marcar(str(e))
            print(f"[zero] estado en la nube no disponible ({e}); uso {file_path} local",
                  file=sys.stderr)
            estado_retenido.avisar()
    return SessionMemory(file_path)


def estado_status() -> dict:
    """Estado de la memoria para /api/health: "nube", "local" (sin Supabase) o
    "local_retenido" (con `retenido_desde`). No sondea la nube: sería egress en cada poll."""
    if not _supabase_on():
        return {"estado": "local", "retenido_desde": None}
    marca = estado_retenido.leer()
    if marca is None:
        return {"estado": "nube", "retenido_desde": None}
    return {"estado": "local_retenido", "retenido_desde": marca.get("desde")}
