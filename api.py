"""HTTP API for ZERO — exposes the pipeline + CRM over JSON (FastAPI).

The foundation a web frontend plugs into. It reuses the exact same core the CLI
uses (orchestrator, CRM, agents) — the API is just a thin HTTP layer, no business
logic of its own. Mock backend by default. Run:

    uvicorn api:app --reload --port 8800

Then the frontend (or http://localhost:8800/docs) talks to it.
"""
from __future__ import annotations

import asyncio
import base64
import binascii
import http.client
import json
import logging
import re
import math
import os
import subprocess
import threading
import time
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Literal, Optional

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from pydantic import BaseModel

from zero._env import load_env, set_env

load_env()   # secrets locales (.env) — los de Render env ya están en os.environ
from zero.cloud_env import backed_up_keys, load_into_environ, save_secret
load_into_environ()   # + secretos guardados en la nube (sobreviven a redeploys)
from zero.agents import build_agents
from zero.config import (PLAN_WHATSAPP_CLIENTES, REGLAS_CLIENTES_CON_FLUJO, REGLAS_FLUJO_A_MEDIDA, REGLAS_PRESUPUESTO_GENERICAS,
                         REGLAS_CLIENTE_DEFAULT, REGLAS_CLIENTE_ETIQUETAS, LOGIN_LOCK_BASE_SECONDS, LOGIN_MAX_FAILS_PER_IP, LOGIN_MAX_FAILS_PER_PAIR,
                         LOGIN_MAX_FAILS_PER_USER, LOGIN_MAX_TRUSTED_IPS_PER_USER, LOGIN_TRUSTED_IP_SECONDS,
                         LOGIN_MAX_TRACKED_KEYS, LOGIN_MAX_USERNAME_LEN, LOGIN_WINDOW_SECONDS, AGENCY_CLIENT_ID, CLIENT_DISPLAY_NAMES, CRM_OPEN_STAGES, CRM_STAGES,
                         MAX_CORRIDAS_RECORDADAS, LINEAR_TITLE_MAX_CHARS,
                         DEFAULT_INBOUND_CLIENT_ID, DEFAULT_INBOUND_WHATSAPP_NUMBER,
                         DEFAULT_VENDOR_ID, LEAD_ADS_MAX_FORMS, MAX_INBOUND_MESSAGE_CHARS,
                         ONBOARDING_LOCKED_CLIENTS, ONBOARDING_MAX_BYTES,
                         ONBOARDING_MAX_FILES, ONBOARDING_MAX_TEXT_CHARS, ONBOARDING_MAX_TOTAL_BYTES,
                         PUBLIC_FORM_MAX_PER_HOUR_PER_IP,
                         PUBLIC_FORM_MAX_PER_HOUR_TOTAL, PUBLIC_FORM_SOURCES, WHATSAPP_CHAT_PHOTO,
                         QUOTE_REVIEW_REQUIRED_CLIENT_IDS, TIERS)
from zero.channels import make_outbox
from zero.icp import normalize_icp
from zero.orchestrator import Zero
from zero.backends import MotorCaido
from zero.quotes import client_pricing, compute_quote, format_quote, normalize_pricing
from zero import onboarding, onboarding_entrada, onboarding_sheets
from zero.client_data import (client_data, default_quote_mode, effective_quote_mode,
                              regla_default, reglas_validas)
from zero import runs, tasks, telemetry, progress_log
from zero.store import crm_status, estado_status, make_crm, make_memory
from zero.vendors import clients_count_for
from zero._supabase import SupabaseError

CRM_PATH = os.environ.get("CRM_PATH", "crm.json")
STATE_PATH = os.environ.get("STATE_PATH", "state.json")
FINANCE_PATH = "finance.json"   # costos de la agencia — local, gitignorado

app = FastAPI(title="ASXUM API", version="0.1.0",
              description="Lead-gen B2B — pipeline y CRM por HTTP")

# Open CORS so a frontend on another port (Vite, etc.) can call it during dev.
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
)


@app.exception_handler(SupabaseError)
async def supabase_error_handler(request: Request, exc: SupabaseError):
    """Supabase (CRM o memoria en la nube) inalcanzable/con error — nunca debe
    tirar un 500 crudo. `SupabaseCRM`/`SupabaseMemory` cargan de forma perezosa
    (por diseño, para escalar), así que el fallo real pasa recién al primer query,
    no al construirlas — por eso el manejo va acá, centralizado, y no en cada
    endpoint. 503 = "el servicio de datos está caído ahora", no un bug de ASXUM."""
    return JSONResponse(
        {"detail": f"Servicio de datos en la nube no disponible: {exc}"},
        status_code=503,
    )

# Endpoints reachable without a token: login, health, auth status, the public
# plans and the public waitlist (landing pública, sin login), and the Meta
# webhook (Meta calls it with its own verify token, not ours).
_OPEN_PATHS = {"/api/login", "/api/login/google", "/api/health", "/api/auth/status", "/api/public/plans",
               "/api/public/waitlist"}

# --- roles no-admin: a qué (método, ruta) tiene acceso cada uno --------------
# Todo lo que NO matchee acá para un rol dado exige "admin" — fail closed por
# diseño: una ruta nueva que no se agregue a estas listas queda solo para
# admin automáticamente, nunca abierta a un rol por accidente. "admin" (Diego)
# nunca pasa por esta tabla — ve todo siempre (ver auth_guard).
#
# Construido grepeando qué llama CADA PÁGINA real del dashboard (no adivinado
# — ver el prompt/auditoría que dejó esto documentado), mapeado a las
# personas/áreas que Diego asignó (2026-07-17):
#   - "cro" (Lucas): Clientes, Campañas, Vender, Forecast — más Finanzas,
#     EXCLUSIVO de este rol (ni siquiera "cto" lo tiene).
#   - "cto" (Alejandro): operación de Leads/Pipeline/Forecast — dedicado full
#     a esa área, sin Campañas/Vender/Clientes/Finanzas.
#   - Pipeline (el board), Forecast y el Dashboard/KPIs de inicio son
#     compartidos por los dos — son la vista operativa común de "en qué está
#     cada lead" y "cómo viene el mes"; Diego no pidió sacárselos a Lucas al
#     darle esas páginas a Alejandro.
_ROLE_ALLOWED: dict = {
    "cro": (
        ("GET", "/api/clients"),          # selector de cliente (global, App.jsx)
        ("GET", "/api/accounts"),         # Clientes.jsx
        ("POST", "/api/accounts"),        # Clientes.jsx (cambiar plan)
        ("GET", "/api/forecast"),         # Forecast.jsx (compartido con cto)
        ("GET", "/api/campaigns"),        # Campañas.jsx (incluye /campaigns/optimize)
        ("GET", "/api/metaads/accounts"), # verificar token del cliente en Campañas.jsx
        ("GET", "/api/marketing"),        # Campañas.jsx
        ("POST", "/api/marketing"),       # Campañas.jsx
        ("POST", "/api/campaigns"),       # Campañas.jsx (sync-leads)
        ("POST", "/api/pitch"),           # Vender.jsx (generate/send)
        ("GET", "/api/emails"),           # Vender.jsx
        ("GET", "/api/board"),            # Pipeline.jsx (compartido con cto)
        ("GET", "/api/leads"),            # Pipeline/LeadModal/CommandPalette
        ("POST", "/api/leads"),           # LeadModal (mover etapa, responder)
        ("GET", "/api/kpis"),             # Dashboard.jsx home (compartido con cto)
        ("GET", "/api/icp"),              # modal global "Buscar leads"
        ("POST", "/api/pipeline"),        # modal global "Buscar leads"
        ("GET", "/api/pipeline"),         # /pipeline/progress — avance en vivo
        ("POST", "/api/followups"),       # correr seguimientos (TRACKER)
        # Finanzas — EXCLUSIVO de cro, "cto" no lo tiene. La ruta todavía no
        # existe en este archivo (GET /api/finance está en revisión, ver
        # workspace FINANZAS) — se deja lista acá de antemano para que, apenas
        # se mergee, Lucas no quede bloqueado por el fail-closed por defecto.
        ("GET", "/api/finance"),
    ),
    "cto": (
        ("GET", "/api/clients"),          # selector de cliente (global, App.jsx)
        ("GET", "/api/leads"),            # Leads.jsx / Pipeline / LeadModal
        ("POST", "/api/leads"),           # LeadModal (mover etapa, responder)
        ("GET", "/api/board"),            # Pipeline.jsx (compartido con cro)
        ("GET", "/api/forecast"),         # Forecast.jsx (compartido con cro)
        ("GET", "/api/kpis"),             # Dashboard.jsx (overview de leads/pipeline)
        ("GET", "/api/icp"),              # modal global "Buscar leads"
        ("POST", "/api/pipeline"),        # modal global "Buscar leads" (operar el pipeline)
        ("GET", "/api/pipeline"),         # /pipeline/progress — avance en vivo
        ("POST", "/api/followups"),       # correr seguimientos (TRACKER)
    ),
    # CCO — contenido y comunicaciones (Maureen, 2026-07-20): dueña de todo lo
    # que es palabra escrita del negocio. Nada de Forecast/Clientes/Finanzas
    # (plata/proyecciones) ni Configuración (credenciales técnicas).
    "cco": (
        ("GET", "/api/clients"),          # selector de cliente (global, App.jsx)
        ("GET", "/api/kpis"),             # Dashboard.jsx home
        ("GET", "/api/board"),            # Pipeline.jsx
        ("GET", "/api/leads"),            # Pipeline/LeadModal — revisar/editar outreach
        ("POST", "/api/leads"),           # LeadModal (enviar el borrador aprobado)
        ("POST", "/api/followups"),       # correr seguimientos (TRACKER) — su trabajo central
        ("GET", "/api/vendors"),          # Whatsapp.jsx — catálogo de personalidades
        ("GET", "/api/agent-profile"),
        ("POST", "/api/agent-profile"),
        ("GET", "/api/vendor"),           # vendedor asignado a un cliente
        ("POST", "/api/vendor"),          # asignar/desplegar personalidad
        ("GET", "/api/knowledge"),        # ficha de la empresa (WhatsApp) + /versions
        ("POST", "/api/knowledge"),       # + /rollback (el match es por prefijo)
        ("GET", "/api/onboarding"),       # plantillas y lista de chequeo (mismas reglas que la ficha)
        ("POST", "/api/onboarding"),      # vista previa y aplicar catálogo/FAQ
        ("GET", "/api/cases"),            # banco de casos de prueba de la ficha
        ("POST", "/api/cases"),
        ("GET", "/api/pricing"),          # precios que cita el agente (WhatsApp)
        ("POST", "/api/pricing"),
        ("GET", "/api/whatsapp"),         # /whatsapp/status y /web/chats
        ("POST", "/api/whatsapp/web"),    # responder en un chat abierto
        ("POST", "/api/whatsapp"),        # /whatsapp/simulate — probar el chat
        ("GET", "/api/emails"),           # Vender.jsx
        ("POST", "/api/pitch"),           # Vender.jsx — compose/generate/send
        ("GET", "/api/campaigns"),        # Campañas.jsx
        ("POST", "/api/campaigns"),       # sync-leads
        ("GET", "/api/marketing"),        # Campañas.jsx
        ("POST", "/api/marketing"),
    ),
    # Operador (Diego, 2026-10-14): acotado a SUS clientes (app_metadata.clients,
    # ver _SCOPED_ROLES) y solo a Pipeline + modal "Buscar leads" + ficha del
    # lead. Prefijos finos a propósito: "*" casa un segmento, así que abrir
    # mover-etapa/responder/enviar no abre el resto de POST /api/leads.
    # Pipeline: solo start/start-selected (el POST /api/pipeline síncrono no lo
    # usa el front); progress y runs, no todo /api/pipeline.
    "operador": (
        ("GET", "/api/clients"),                # selector (filtrado a su alcance)
        ("GET", "/api/pooledge/excel-review"),    # incidencias del libro, acotadas por cliente
        ("GET", "/api/board"),                  # Pipeline.jsx
        ("GET", "/api/leads"),                  # lista, /pending, /search, /{key}
        ("POST", "/api/leads/*/stage"),         # ficha: mover etapa
        ("POST", "/api/leads/*/reply"),         # ficha: registrar respuesta
        ("POST", "/api/leads/*/send"),          # ficha: enviar borrador
        ("GET", "/api/conversation"),           # ficha: hilo del lead
        ("GET", "/api/icp"),                    # modal "Buscar leads"
        ("POST", "/api/icp"),                   # guardar el ICP de SU cliente
        ("POST", "/api/pipeline/start"),        # modal "Buscar leads"
        ("POST", "/api/pipeline/start-selected"),
        ("GET", "/api/pipeline/progress"),      # avance en vivo
        ("GET", "/api/pipeline/runs"),          # filtrado a su alcance
        # Instagram (Lead Ads): rutas exactas. Sin /api/marketing ni /api/metaads/*:
        # el token y la cuenta publicitaria siguen siendo solo de admin.
        ("POST", "/api/campaigns/sync-leads"),  # importar leads de su formulario
        ("GET", "/api/instagram/status"),       # estado: conectado, formularios, última importación
        ("POST", "/api/instagram/forms"),       # guardar los IDs de formulario de SU cliente
    ),
    # Cliente (Diego, 2026-12-26): el dueño de un negocio, acotado al suyo. Conecta sus
    # canales, le cuenta al agente sobre su negocio, lo prueba y lee sus chats. No ve ni
    # cambia plan, saldo, llaves, equipo, leads ni nada de otro negocio.
    "cliente": (
        ("GET", "/api/clients"),
        ("GET", "/api/conectar"),               # api_conectar.py: estado y opciones de SU negocio
        ("POST", "/api/conectar"),
        ("GET", "/api/onboarding/sheets"),
        ("POST", "/api/onboarding/entrada"),    # contarle al agente; no llama al modelo
        ("POST", "/api/whatsapp/simulate"),     # descuenta de su saldo
        ("GET", "/api/whatsapp/readiness"),
        ("GET", "/api/whatsapp/web"),           # estado, chats, mensajes y fotos
        ("POST", "/api/whatsapp/web/chats/*/messages"),
        ("POST", "/api/whatsapp/web/chats/*/handoff"),
    ),
}

# Roles que exigen alcance por cliente: sin app_metadata.clients -> 403 (fail
# closed), y todo lo que tocan se acota a esa lista (ver _client_scope).
_SCOPED_ROLES = frozenset({"operador", "cliente"})

_CLIENT_NOT_FOUND = "cliente no encontrado"


def _role_may_access(role: str, method: str, path: str) -> bool:
    """Match exacto o por prefijo de segmentos; un "*" en el patrón casa
    cualquier segmento (p. ej. "/api/leads/*/stage")."""
    parts = path.split("/")
    for m, prefix in _ROLE_ALLOWED.get(role, ()):
        pat = prefix.split("/")
        if (method == m and len(parts) >= len(pat)
                and all(p == "*" or p == q for p, q in zip(pat, parts))):
            return True
    return False


def _client_scope(request: Request):
    """None = sin alcance (admin/cro/cto/cco, o auth deshabilitada: ve todo).
    frozenset = los únicos client_id que este usuario puede ver o tocar."""
    # `request` es obligatorio a propósito: un handler llamado sin él no puede
    # saltarse el alcance en silencio (fail-open). Sin auth no hay `state.auth`.
    identity = getattr(request.state, "auth", None)
    if not identity or identity.get("role") not in _SCOPED_ROLES:
        return None
    return frozenset(identity.get("clients") or ())


def _require_client(request: Request, client: str) -> None:
    """Un cliente fuera del alcance responde IGUAL que uno inexistente (mismo
    status y detail): el operador no debe poder inferir que otros existen."""
    scope = _client_scope(request)
    if scope is not None and client not in scope:
        raise HTTPException(status_code=404, detail=_CLIENT_NOT_FOUND)


# "Quién está conectado" (panel de Equipo, admin-only) — última vez que se vio
# a cada identidad autenticada, en memoria de ESTE proceso. A propósito no es
# persistente ni distribuido: un restart del backend lo vacía, y si algún día
# corren varios workers no se comparte entre ellos — para el tamaño del equipo
# de hoy (un puñado de personas, un solo proceso uvicorn) es una aproximación
# honesta y gratis, no un sistema de presencia de verdad. Se actualiza para
# CUALQUIER identidad válida, incluida una sin rol asignado todavía (para que
# el panel muestre "alguien entró pero nadie le dio acceso", no solo a los ya
# autorizados).
_LAST_SEEN: dict = {}
_ONLINE_WINDOW_SECONDS = 5 * 60


ACTIVITY_PATH = os.environ.get("ACTIVITY_PATH", "activity.json")
_activity_log_instance = None


def _activity_log():
    """Singleton de proceso (mismo criterio que _LAST_SEEN) — cargado una vez,
    guardado a disco en cada touch. Ver zero/activity.py para el porqué de la
    heurística de huecos y sus límites honestos."""
    global _activity_log_instance
    if _activity_log_instance is None:
        from zero.activity import ActivityLog
        _activity_log_instance = ActivityLog(ACTIVITY_PATH)
    return _activity_log_instance


def _touch_last_seen(identity: dict) -> None:
    import time
    key = identity.get("email") or identity.get("username")
    if not key:
        return
    _LAST_SEEN[key] = time.time()
    log = _activity_log()
    log.touch(key)
    log.save()


@app.middleware("http")
async def auth_guard(request: Request, call_next):
    """Login gate — dos mecanismos: JWT de Supabase Auth (Google, con rol en
    app_metadata) o el modelo local por-persona (users.json, fallback
    transicional, sin roles = admin). Sin ninguno de los dos configurados
    (ni users.json con cuentas, ni SUPABASE_JWT_SECRET) → abierto (dev)."""
    from zero.auth import auth_enabled, token_identity
    path = request.url.path
    needs = (
        auth_enabled() and path.startswith("/api")
        and path not in _OPEN_PATHS and not path.startswith("/api/webhooks/")
        and request.method != "OPTIONS"     # let CORS preflight through
    )
    if needs:
        token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        identity = token_identity(token)
        if identity is None:
            return JSONResponse({"detail": "no autorizado"}, status_code=401)
        _touch_last_seen(identity)
        role = identity.get("role")
        if role is None:
            return JSONResponse({"detail": "sin rol asignado"}, status_code=403)
        if role != "admin" and not _role_may_access(role, request.method, path):
            return JSONResponse({"detail": "sin permiso para este recurso"}, status_code=403)
        if role in _SCOPED_ROLES:
            if not identity.get("clients"):
                return JSONResponse({"detail": "sin clientes asignados"}, status_code=403)
            if role == "cliente" and any(c in PLAN_WHATSAPP_CLIENTES for c in identity["clients"]):
                # El panel no crea esta cuenta; el script de consola podría.
                return JSONResponse({"detail": "este negocio no tiene acceso de cliente"}, status_code=403)
            # Defensa en profundidad: además de la validación en cada handler,
            # cualquier ?client= fuera del alcance se corta acá (todos los
            # valores: FastAPI se queda con uno solo y no hay que adivinar cuál).
            if any(c not in identity["clients"] for c in request.query_params.getlist("client")):
                return JSONResponse({"detail": _CLIENT_NOT_FOUND}, status_code=404)
        request.state.auth = identity
    return await call_next(request)


class Login(BaseModel):
    username: str
    password: str


_login_fails: dict = {}     # "u:<usuario>" / "ip:<ip>" / "p:<(usuario, ip)>" -> [timestamps de fallos]
_login_trusted: dict = {}   # "u:<usuario>" -> {ip: timestamp del último login correcto desde ahí}
_login_lock = threading.Lock()
_login_now = time.time      # indirección para que los tests controlen el reloj


def _login_recent(key: str, ahora: float) -> list:
    return [t for t in _login_fails.get(key, []) if ahora - t < LOGIN_WINDOW_SECONDS]


def _login_lock_remaining(key: str, tope: int, ahora: float) -> float:
    """Segundos que le quedan al bloqueo de `key` (0 = libre). Al llegar al tope
    el bloqueo dura LOGIN_LOCK_BASE_SECONDS desde el último fallo y se duplica por
    cada fallo extra, sin pasar de la ventana: siempre vence."""
    fallos = _login_recent(key, ahora)
    if len(fallos) < tope:
        return 0.0
    dura = min(LOGIN_LOCK_BASE_SECONDS * 2 ** min(len(fallos) - tope, 30), LOGIN_WINDOW_SECONDS)
    return max(0.0, fallos[-1] + dura - ahora)


def _login_is_trusted(user_key: str, ip: str, ahora: float) -> bool:
    ts = _login_trusted.get(user_key, {}).get(ip)
    return ts is not None and ahora - ts < LOGIN_TRUSTED_IP_SECONDS


def _login_blocked(user_key: str, ip_key: str, pair_key: Optional[str] = None,
                   ip: Optional[str] = None) -> float:
    """Segundos de espera (0 = puede intentar). El tope por usuario (respaldo
    contra rotación de IPs) no aplica a una IP donde ese usuario ya entró bien."""
    ahora = _login_now()
    with _login_lock:
        esperas = [_login_lock_remaining(ip_key, LOGIN_MAX_FAILS_PER_IP, ahora)]
        if pair_key is not None:
            esperas.append(_login_lock_remaining(pair_key, LOGIN_MAX_FAILS_PER_PAIR, ahora))
        if ip is None or not _login_is_trusted(user_key, ip, ahora):
            esperas.append(_login_lock_remaining(user_key, LOGIN_MAX_FAILS_PER_USER, ahora))
        return max(esperas)


def _login_evict_oldest(prefijo: str) -> bool:
    """Saca la clave con el fallo más antiguo que empiece con `prefijo`.
    False si no hay ninguna."""
    candidatas = [k for k in _login_fails if k.startswith(prefijo)]
    if not candidatas:
        return False
    _login_fails.pop(min(candidatas, key=lambda k: _login_fails[k][-1]))
    return True


def _login_register_fail(user_key: str, ip_key: str, pair_key: Optional[str] = None) -> None:
    """Registra un fallo. Con la tabla llena se EXPULSA lo más antiguo en vez de
    ignorar lo nuevo (ignorarlo deja a un atacante llenar la tabla con claves
    inventadas y luego forzar un usuario real sin límite). La clave de usuario
    tiene prioridad y desaloja IPs y pares antes que usuarios; la de par desaloja
    IPs y pares; la de IP nunca desaloja una clave de usuario ni de par."""
    ahora = _login_now()
    with _login_lock:
        if len(_login_fails) >= LOGIN_MAX_TRACKED_KEYS:   # primero, lo vencido
            for k in [k for k in _login_fails if not _login_recent(k, ahora)]:
                _login_fails.pop(k, None)
        claves = [(user_key, ("ip:", "p:", "u:"))]
        if pair_key is not None:
            claves.append((pair_key, ("ip:", "p:")))
        claves.append((ip_key, ("ip:",)))
        for k, prefijos in claves:
            if k not in _login_fails:
                while len(_login_fails) >= LOGIN_MAX_TRACKED_KEYS:
                    if not any(_login_evict_oldest(pf) for pf in prefijos):
                        break
            if k in _login_fails or len(_login_fails) < LOGIN_MAX_TRACKED_KEYS:
                _login_fails[k] = _login_recent(k, ahora) + [ahora]


def _login_register_success(user_key: str, pair_key: str, ip: str) -> None:
    """Limpia el par (no el contador por usuario: un login bueno del dueño no
    debe regalarle intentos frescos a quien esté rotando IPs) y recuerda la IP."""
    ahora = _login_now()
    with _login_lock:
        _login_fails.pop(pair_key, None)
        ips = {i: t for i, t in _login_trusted.get(user_key, {}).items()
               if ahora - t < LOGIN_TRUSTED_IP_SECONDS and i != ip}
        ips[ip] = ahora
        if len(ips) > LOGIN_MAX_TRUSTED_IPS_PER_USER:   # se queda con las más recientes
            ips = dict(sorted(ips.items(), key=lambda kv: kv[1])[-LOGIN_MAX_TRUSTED_IPS_PER_USER:])
        _login_trusted[user_key] = ips


@app.post("/api/login")
def login(body: Login, request: Request):
    """Cuenta solo intentos fallidos: por par usuario+IP (freno principal), por IP
    y por usuario (respaldo contra rotar IPs). Todos los bloqueos vencen y no hay
    tope global: un atacante no puede bloquear a todos, ni dejar fuera al dueño
    desde una IP donde ya entró. Ver LOGIN_* en zero/config.py."""
    from zero.auth import make_token, verify_password
    if len(body.username) > LOGIN_MAX_USERNAME_LEN:   # no inflar la tabla con claves enormes
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    usuario = body.username.strip().lower()
    ip = _client_ip(request)
    user_key, ip_key, pair_key = "u:" + usuario, "ip:" + ip, "p:" + repr((usuario, ip))
    espera = _login_blocked(user_key, ip_key, pair_key, ip)
    if espera > 0:
        raise HTTPException(status_code=429, detail="Demasiados intentos, espera unos minutos",
                            headers={"Retry-After": str(max(1, int(-(-espera // 1))))})
    token = make_token(body.username) if verify_password(body.username, body.password) else None
    if not token:
        _login_register_fail(user_key, ip_key, pair_key)
        raise HTTPException(status_code=401, detail="Usuario o contraseña incorrectos")
    _login_register_success(user_key, pair_key, ip)
    return {"token": token}


class GoogleLogin(BaseModel):
    credential: str


@app.post("/api/login/google")
def login_google(body: GoogleLogin):
    """Google directo, sin Supabase: ID token de Google -> sesión del usuario local
    vinculado a ese correo. 403 = Google confirmó la cuenta, pero no está vinculada."""
    from zero.auth import (GoogleUnavailable, google_client_id, make_token,
                           username_for_google_email, verify_google_credential)
    if not google_client_id():
        raise HTTPException(status_code=503, detail="El acceso directo con Google no está configurado")
    try:
        email = verify_google_credential(body.credential)
    except GoogleUnavailable:
        raise HTTPException(status_code=503, detail="No pudimos contactar a Google. Entra con usuario y contraseña.")
    if not email:
        raise HTTPException(status_code=401, detail="Google no confirmó la cuenta")
    username = username_for_google_email(email)
    token = make_token(username) if username else None
    if not token:
        raise HTTPException(status_code=403, detail="Esta cuenta de Google no tiene acceso")
    return {"token": token}


@app.get("/api/auth/status")
def auth_status(request: Request):
    from zero.auth import auth_enabled, google_client_id, token_identity
    token = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
    enabled = auth_enabled()
    identity = token_identity(token) if token else None
    # "authenticated" refleja login de verdad, no también "tiene permiso para
    # todo" — un JWT válido sin rol asignado sigue contando como autenticado
    # acá (el 403 de fail-closed pasa en auth_guard, no en este status check).
    authenticated = (not enabled) or identity is not None
    return {"enabled": enabled, "authenticated": authenticated,
            "username": identity.get("username") if identity else None,
            "role": identity.get("role") if identity else None,
            "full_name": identity.get("full_name") if identity else None,
            "clients": (identity.get("clients") or []) if identity else [],
            "google_client_id": google_client_id()}


# Meta semanal de horas conectadas — ver zero/activity.py para los límites
# honestos de esto (proxy de uso del dashboard, no un timesheet real). Por
# decisión de Diego (2026-07-20), aplica SOLO a "cco" por ahora: es el único
# rol cuyo trabajo real ES estar en el dashboard — para cro/cto, buena parte
# del trabajo pasa fuera (llamadas, reuniones), así que medir "horas
# conectado ahí" sería injusto/poco representativo. Ampliar acá cuando/si se
# decide un objetivo justo para los demás roles.
_WEEKLY_GOAL_BY_ROLE = {"cco": 20.0}


def _pending_work(role: Optional[str], crm) -> Optional[int]:
    """Trabajo pendiente accionable por rol — proxy simple y honesto, no una
    definición exhaustiva: para cco, borradores de outreach sin mandar (su
    trabajo central); para cro/cto, leads en la etapa que más directamente
    necesita su próxima acción. None si el rol no tiene un proxy definido
    (ej. admin, que ve todo) — el frontend no muestra el número en ese caso."""
    if role == "cco":
        return crm.pending_outreach_count()
    counts = crm.counts(None)   # agrega TODOS los clientes
    if role == "cro":
        return counts.get("replied", 0)          # respondieron, falta el siguiente paso humano
    if role == "cto":
        return counts.get("qualified", 0)        # calificados, todavía sin trabajar
    return None


@app.get("/api/team")
def team():
    """Panel de equipo — SOLO admin (sin entrada en _ROLE_ALLOWED, fail-closed
    igual que el resto). Junta las cuentas reales de Supabase Auth (quién
    existe, qué rol tiene o si no tiene ninguno todavía) con la aproximación
    de presencia de este proceso (`_LAST_SEEN`/`ActivityLog`) para mostrar
    quién está activo, cuántas horas lleva esta semana, y cuánto trabajo
    pendiente tiene según su rol. `configured=False` si no hay
    SUPABASE_URL/KEY — nunca un 500 por eso, el modelo local por-persona no
    tiene este panel."""
    import time
    from zero.auth import list_supabase_users
    users = list_supabase_users()
    now = time.time()
    log = _activity_log()
    crm = _crm()
    out = []
    for u in users:
        key = u.get("email")
        role = u.get("role")
        last_seen_ts = _LAST_SEEN.get(key)
        week_hours = log.week_hours(key, as_of=now) if key else 0.0
        out.append({
            **u,
            "online": bool(last_seen_ts and (now - last_seen_ts) < _ONLINE_WINDOW_SECONDS),
            "last_seen_here": last_seen_ts,
            "week_hours": week_hours,
            "week_goal_hours": _WEEKLY_GOAL_BY_ROLE.get(role),
            "pending_work": _pending_work(role, crm),
        })
    out.sort(key=lambda u: u.get("created_at") or "")
    return {"users": out, "configured": bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_KEY"))}


class SetRole(BaseModel):
    role: Optional[str] = None   # None = quitar el rol (vuelve a "sin acceso")


@app.post("/api/team/{user_id}/role")
def team_set_role(user_id: str, body: SetRole):
    """Asigna/cambia/quita el rol de una cuenta — admin-only. Antes esto era
    exclusivamente a mano en el panel de Supabase; ahora Diego lo hace acá."""
    from zero.auth import set_user_role
    valid_roles = {"admin", *_ROLE_ALLOWED}   # una sola fuente de verdad: _ROLE_ALLOWED de arriba
    if body.role is not None and body.role not in valid_roles:
        raise HTTPException(status_code=400,
                            detail=f"rol inválido — usa {', '.join(sorted(valid_roles))} o null")
    ok = set_user_role(user_id, body.role)
    if not ok:
        raise HTTPException(status_code=502, detail="no se pudo actualizar en Supabase")
    return {"user_id": user_id, "role": body.role}


class SetClients(BaseModel):
    clients: list[str]   # [] = quitar el alcance


@app.post("/api/team/{user_id}/clients")
def team_set_clients(user_id: str, body: SetClients):
    """Asigna los clientes de un operador — admin-only (sin entrada en
    _ROLE_ALLOWED). Cada cliente debe existir: un typo dejaría al operador
    con un alcance que no apunta a nada."""
    from zero.auth import set_user_clients
    known = set(_all_client_ids())
    unknown = [c for c in body.clients if c not in known]
    if unknown:
        raise HTTPException(status_code=400, detail=f"clientes inexistentes: {', '.join(unknown)}")
    clients = list(dict.fromkeys(body.clients))
    if not set_user_clients(user_id, clients):
        raise HTTPException(status_code=502, detail="no se pudo actualizar en Supabase")
    return {"user_id": user_id, "clients": clients}


def _crm():
    return make_crm(CRM_PATH)   # Supabase if configured, else local crm.json


# The live app is the Vite dev server (one URL, hot-reload). Anyone landing on the
# API port gets redirected there so there's a single place to work and see changes.
APP_URL = os.environ.get("APP_URL", "http://localhost:5173")


@app.get("/")
def index():
    return RedirectResponse(APP_URL)


@app.get("/favicon.svg")
def favicon():
    return FileResponse("web/favicon.svg")


# --- read ---------------------------------------------------------------------
@app.get("/api/health")
def health():
    return {"ok": True, "service": "zero", "version": "0.1.0", **crm_status(CRM_PATH),
            **estado_status()}


def _all_client_ids() -> list:
    """Todos los client_id conocidos: los que ya tienen algún lead en el CRM,
    MÁS los registrados (register_client — plan asignado) aunque todavía no
    tengan ninguno. Antes solo se miraba el CRM: un cliente recién dado de
    alta (con plan pero cero leads, ej. justo después de "Nuevo cliente" en
    el dashboard) no aparecía en ningún lado hasta correr un pipeline —
    fricción real reportada por Diego (2026-07-23). Único punto que arma esta
    unión; /api/clients y /api/accounts (vía _accounts_and_mrr) la comparten
    para no listar distinto en cada lado."""
    memory = make_memory(STATE_PATH)
    return sorted(set(_crm().client_ids()) | set(memory.clients.keys()))


@app.get("/api/clients")
def clients(request: Request):
    ids = _all_client_ids()
    scope = _client_scope(request)
    if scope is not None:
        ids = [c for c in ids if c in scope]
    # `labels` solo trae los clientes que el usuario ya puede ver; el dashboard
    # muestra el id tal cual cuando un cliente no tiene nombre propio.
    labels = {c: CLIENT_DISPLAY_NAMES[c] for c in ids if c in CLIENT_DISPLAY_NAMES}
    return {"clients": ids, "labels": labels}


_PLANS = {k: {"segment": v["segment"], "price_clp": v.get("price_clp"),
              "leads_per_mo": v.get("leads_per_mo")} for k, v in TIERS.items()}


@app.get("/api/public/plans")
def public_plans():
    """Endpoint público (sin login, en _OPEN_PATHS) — la landing lo consume en
    vivo en vez de tener los planes hardcodeados. Reutiliza _PLANS tal cual:
    ese dict ya está filtrado a segment/price_clp/leads_per_mo, nunca MRR ni
    datos de clientes reales — eso lo sigue protegiendo el login en /api/accounts."""
    return {"plans": _PLANS}


class Waitlist(BaseModel):
    """Lo que manda un formulario de la landing. Solo `email` es obligatorio:
    pedir más campos duros en un formulario público baja la conversión y no mejora
    el lead — lo que falte se pregunta después, por el canal que el visitante ya
    aceptó al dejar su correo."""
    email: str
    nombre: Optional[str] = None
    empresa: Optional[str] = None
    que_vende: Optional[str] = None
    segmento: Optional[str] = None
    origen: str = "waitlist"
    mensaje: Optional[str] = None


# Envíos recientes: por IP ({ip: [timestamps]}) y en total ([timestamps]). En
# memoria y por proceso a propósito — un reinicio olvida los conteos, y eso es
# aceptable para lo que esto frena (ver los dos topes en config.py). Guardarlo en
# disco o en Supabase sería pagar una escritura por visita para proteger una
# escritura por visita.
_public_form_hits: dict = {}
_public_form_total: list = []
_public_form_lock = threading.Lock()
_HORA = 3600.0


def _client_ip(request: Request) -> str:
    """La IP del visitante. Detrás de un proxy (Vercel/Render/Cloudflare) la real
    llega en X-Forwarded-For y `request.client` es la del proxy — sin esto, TODA
    la landing compartiría una sola cuota. La cabecera se puede falsificar: por
    eso el tope es un amortiguador, no un control de seguridad."""
    reenviada = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    if reenviada:
        return reenviada
    return request.client.host if request.client else "?"


def _rate_limited(ip: str, max_per_ip: int, max_total: int) -> bool:
    """True si el envío no se acepta: o esa IP gastó su cuota de la última hora,
    o se llegó al techo total. Un envío rechazado no se cuenta.

    El techo total se mira PRIMERO y, sobre todo, se mira antes de anotar la IP:
    así una cabecera X-Forwarded-For rotatoria ya no puede inflar
    `_public_form_hits` con una clave nueva por request — el dict no crece más
    allá del techo, que es lo que dejaba sin efecto la poda por antigüedad.
    """
    global _public_form_total
    ahora = time.time()
    with _public_form_lock:
        _public_form_total = [t for t in _public_form_total if ahora - t < _HORA]
        if len(_public_form_total) >= max_total:
            return True
        recientes = [t for t in _public_form_hits.get(ip, []) if ahora - t < _HORA]
        if len(recientes) >= max_per_ip:
            _public_form_hits[ip] = recientes
            return True
        recientes.append(ahora)
        _public_form_hits[ip] = recientes
        _public_form_total.append(ahora)
        if len(_public_form_hits) > max_total:   # poda: quedan solo las de la última hora
            for k in [k for k, v in _public_form_hits.items()
                      if not v or ahora - v[-1] > _HORA]:
                _public_form_hits.pop(k, None)
    return False


@app.post("/api/public/waitlist")
def public_waitlist(body: Waitlist, request: Request):
    """Un visitante de la landing deja sus datos: entra al CRM, no a su propio
    navegador (los dos formularios de web/ los guardaban en localStorage, donde
    el lead se pierde apenas cierra la pestaña).

    Público y sin login, como /api/public/plans — está en _OPEN_PATHS. Por eso
    todo lo que entra pasa por tres filtros: topes de envíos (por IP y total),
    email validado con las MISMAS reglas que cualquier otro lead
    (zero/validators.py, nada especial para la landing) y texto truncado.

    Responde `{"ok": true}` igual si es alta nueva o reenvío: distinguirlos le
    permitiría a cualquiera con curl preguntarle a la landing quién ya está
    inscrito, correo por correo.
    """
    from zero.validators import ValidatorRules

    # Un solo mensaje para los dos topes, a propósito: decirle a quien está
    # probando cuál de los dos pegó le dice si vale la pena rotar la IP.
    if _rate_limited(_client_ip(request), PUBLIC_FORM_MAX_PER_HOUR_PER_IP,
                     PUBLIC_FORM_MAX_PER_HOUR_TOTAL):
        raise HTTPException(status_code=429,
                            detail="demasiados envíos; inténtalo más tarde")
    if body.origen not in PUBLIC_FORM_SOURCES:
        raise HTTPException(status_code=400,
                            detail=f"origen inválido: {body.origen!r} "
                                   f"(válidos: {list(PUBLIC_FORM_SOURCES)})")
    email = (body.email or "").strip()
    if not ValidatorRules.validate_email(email):
        raise HTTPException(status_code=400, detail="email inválido")

    def _texto(v, limite=200):
        return (v or "").strip()[:limite] or None

    lead = {
        "email": email.lower(),
        "name": _texto(body.nombre, 120),
        "company": _texto(body.empresa, 160),
        "activity": _texto(body.que_vende, 300),      # a qué se dedica el negocio
        "segment": _texto(body.segmento, 80),
        "source": body.origen,
        "channel": "landing",
        "role": "",
    }
    crm = _crm()
    # upsert() por email: el mismo correo dos veces refresca el registro que ya
    # existe en vez de crear un segundo — y `stage="new"` no lo arrastra hacia
    # atrás si mientras tanto alguien ya lo contactó (advance() es forward-only).
    rec = crm.upsert(AGENCY_CLIENT_ID, lead, stage="new")
    detalle = f"formulario {body.origen}"
    mensaje = _texto(body.mensaje, MAX_INBOUND_MESSAGE_CHARS)
    if mensaje:
        detalle += f": {mensaje}"
    crm.log(AGENCY_CLIENT_ID, rec["key"], "waitlist", detalle)
    crm.save()
    return {"ok": True}


def _accounts_and_mrr():
    """Cuentas (CRM + registradas sin leads todavía, ver _all_client_ids) con
    su plan + MRR (suma de precios de lista). Único cálculo de "cuánto entra"
    del sistema — /api/accounts y /api/finance lo comparten para que nunca
    cuenten distinto. Un cliente recién registrado ya cuenta para el MRR
    aunque no tenga leads aún — la suscripción empieza al asignar el plan,
    no al primer lead."""
    memory = make_memory(STATE_PATH)
    out, mrr = [], 0
    for c in _all_client_ids():
        tier = memory.clients.get(c, {}).get("tier") or "GROWTH"
        price = TIERS.get(tier, {}).get("price_clp")
        if price:
            mrr += price
        out.append({"client": c, "tier": tier, "price_clp": price,
                    "leads_per_mo": TIERS.get(tier, {}).get("leads_per_mo")})
    return out, mrr


@app.get("/api/accounts")
def accounts():
    """Clientes con su plan y precio + MRR de la agencia (lo que facturas al mes)."""
    out, mrr = _accounts_and_mrr()
    return {"accounts": out, "mrr_clp": mrr, "plans": _PLANS}


@app.get("/api/finance")
def finance(month: Optional[str] = None):
    """Finanzas de la agencia: entra (MRR) / sale (costos) / margen del mes, más
    historial para tendencia. Siempre detrás de login (jamás en _OPEN_PATHS):
    expone el MRR real. Costos desde finance.json local (gitignorado); sin
    archivo responde el mes vacío con source="sin_datos" — nunca cifras de ejemplo."""
    from zero.finance import finance_summary, valid_month
    if month is not None and not valid_month(month):
        raise HTTPException(status_code=400, detail=f"mes inválido: {month!r} (formato AAAA-MM)")
    _, mrr = _accounts_and_mrr()
    try:
        return finance_summary(FINANCE_PATH, mrr_clp=mrr, month=month)
    except RuntimeError as e:
        # finance.json corrupto: avisar y no tocar el archivo (regla de la casa).
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/sheets/sync")
def sheets_sync():
    """Sincroniza Finanzas + cartera de leads a Google Sheets AHORA MISMO —
    sin entrada en _ROLE_ALLOWED, admin-only por el fail-closed de siempre.
    La sincronización "de verdad" corre sola cada cierto tiempo vía systemd
    timer (scripts/sync_sheets.py); esto es solo para confirmar que quedó
    bien configurado o forzar una actualización inmediata."""
    from zero.finance import finance_summary
    from zero.sheets import sync_all
    spreadsheet_id = os.environ.get("GOOGLE_SHEETS_ID")
    if not spreadsheet_id:
        raise HTTPException(status_code=400, detail="falta GOOGLE_SHEETS_ID en el entorno")
    crm = _crm()
    _, mrr = _accounts_and_mrr()
    finance_data = finance_summary(FINANCE_PATH, mrr_clp=mrr)
    leads = crm.all_leads()
    result = sync_all(spreadsheet_id, finance_data, leads)
    return {**result, "leads_count": len(leads)}


class PlanChange(BaseModel):
    tier: str


@app.post("/api/accounts/{client}/plan")
def set_plan(client: str, body: PlanChange):
    if body.tier not in TIERS:
        raise HTTPException(status_code=400, detail=f"plan inválido: {body.tier}")
    memory = make_memory(STATE_PATH)
    memory.register_client(client, body.tier)
    memory.save()
    return {"client": client, "tier": body.tier, "price_clp": TIERS[body.tier].get("price_clp")}


@app.get("/api/kpis")
def kpis(client: str):
    if client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    counts = _crm().counts(client)
    won = counts.get("won", 0)
    return {
        "total": sum(counts.values()),
        "in_pipeline": sum(counts.get(s, 0) for s in CRM_OPEN_STAGES),
        "won": won,
        "pipeline_clp": None,  # La etapa ganada no registra el monto del pedido.
    }


def _excel_report_orders(orders):
    if not isinstance(orders, list):
        raise ValueError("historial de Excel inválido")

    def reason(value):
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError("motivo inválido")
        return value

    def snapshot(item, *, historical=False):
        if item is None and not historical:
            return None
        at, pieces, total = item["at"], item["pieces"], item["total"]
        if at is not None or historical:
            stamp = datetime.fromisoformat(at.replace("Z", "+00:00"))
            if stamp.tzinfo is None:
                raise ValueError("fecha del presupuesto sin zona horaria")
            at = stamp.isoformat()
        if ((total is None and not historical)
                or any(value is not None and (type(value) is not int or value < 0)
                       for value in (pieces, total))):
            raise ValueError("piezas o total inválidos")
        safe = {"at": at, "pieces": pieces, "total": total}
        if historical:
            safe["reason"] = reason(item["reason"])
        return safe

    safe = []
    for order in orders:
        order_id, status, history = order["order_id"], order["status"], order["history"]
        if (not re.fullmatch(r"PE-\d{6}-\d+", order_id) or status not in ("applied", "queued", "review")
                or not isinstance(history, list)):
            raise ValueError("pedido del historial inválido")
        safe.append({
            "order_id": order_id,
            "status": status,
            "reason": reason(order["reason"]),
            "current": snapshot(order["current"]),
            "pending": snapshot(order["pending"]),
            "history": [snapshot(item, historical=True) for item in history],
        })
    return safe


@app.get("/api/pooledge/excel-review")
def pooledge_excel_review(request: Request, client: str):
    """Estado e historial del importador privado para el operador de PoolEdge."""
    if not getattr(request.state, "auth", None):
        raise HTTPException(status_code=401, detail="no autorizado")
    _require_client(request, client)
    if client != "losetaschile":
        raise HTTPException(status_code=404, detail=_CLIENT_NOT_FOUND)
    path = Path(os.environ.get("POOLEDGE_EXCEL_REVIEW_FILE",
                               "~/.local/state/pooledge-excel/revision.json")).expanduser()
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        checked = datetime.fromisoformat(report["updated_at"].replace("Z", "+00:00"))
        if checked.tzinfo is None or not isinstance(report["issues"], list):
            raise ValueError("formato de revisión")
        issues = []
        for item in report["issues"]:
            order_id, reason = item["order_id"], item["reason"]
            if not re.fullmatch(r"PE-\d{6}-\d+", order_id) or not isinstance(reason, str) or not reason.strip():
                raise ValueError("incidencia inválida")
            issues.append({"order_id": order_id, "reason": reason})
        response = {"updated_at": checked.isoformat(), "issues": issues}
        if "orders" in report:
            response["orders"] = _excel_report_orders(report["orders"])
    except (OSError, UnicodeError, KeyError, ValueError, AttributeError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="Informe del Excel aún no disponible") from exc
    return response


@app.get("/api/board")
def board(request: Request, client: str):
    _require_client(request, client)
    crm = _crm()
    return {
        "client": client,
        "stages": [{"stage": s, "leads": crm.list(client, s)} for s in CRM_STAGES],
    }


_LEAD_GROUPS = {
    "todos": None,
    "activos": list(CRM_OPEN_STAGES),
    "ganados": ["won"],
    "perdidos": ["lost", "disqualified"],
}


@app.get("/api/leads")
def leads(request: Request, client: str, group: str = "todos", limit: int = 50, offset: int = 0):
    _require_client(request, client)
    crm = _crm()
    stages = _LEAD_GROUPS.get(group)
    rows = crm.query(client, stages=stages, limit=limit, offset=offset)
    counts = crm.counts(client)
    total = sum(counts.values()) if stages is None else sum(counts.get(s, 0) for s in stages)
    return {"leads": rows, "total": total, "limit": limit, "offset": offset}


@app.get("/api/leads/pending")
def leads_pending(request: Request, client: str):
    """Borradores pendientes exclusivamente del negocio seleccionado.

    Devuelve solo lo que la bandeja necesita mostrar, no el registro completo
    del CRM: se lee por datos móviles y el historial de un lead puede ser
    largo. Para el detalle completo ya está GET /api/leads."""
    _require_client(request, client)
    if client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    rows = _crm().pending_outreach(client)
    return {"pending": [{
        "key": r.get("key"),
        "client_id": r.get("client_id"),
        "company": r.get("company"),
        "name": r.get("name"),
        "role": r.get("role"),
        "email": r.get("email"),
        "phone": r.get("phone"),
        "stage": r.get("stage"),
        "score": r.get("score"),
        "outreach": r.get("outreach") or {},
    } for r in rows], "total": len(rows)}


@app.get("/api/leads/search")
def leads_search(request: Request, q: str, client: str, limit: int = 20):
    """Busca leads solo dentro del negocio seleccionado."""
    _require_client(request, client)
    if len(q.strip()) < 2:
        raise HTTPException(status_code=400, detail="query muy corta (mínimo 2 caracteres)")
    if client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    rows = _crm().search(q, limit=limit, client_id=client)
    return {"results": rows, "q": q, "limit": limit}


@app.delete("/api/leads")
def leads_clear(client: str, confirm: str = ""):
    """Borra TODOS los leads de un cliente (ej. limpiar datos de prueba antes de
    una corrida real). Sin rol en _ROLE_ALLOWED a propósito → admin-only por el
    gate por defecto (fail-closed), y además exige repetir el nombre del cliente
    en `confirm` como segunda barrera contra un click/curl accidental."""
    if confirm.strip() != client.strip():
        raise HTTPException(status_code=400,
                            detail="para confirmar, repite el nombre del cliente en ?confirm=")
    removed = _crm().clear(client)
    return {"client": client, "removed": removed}


def _client_meta_cfg(client: str) -> dict:
    """Marketing config del cliente (Meta), con fallback de zonas al ICP."""
    memory = make_memory(STATE_PATH)
    cfg = dict(memory.get_client_meta(client))
    if not cfg.get("regions"):
        regions = memory.get_client_icp(client).get("regions")
        if regions:
            cfg["regions"] = regions
    return cfg


def _safe_campaigns(client: str, cfg: dict):
    """Trae campañas reales; si no hay cuenta conectada, o la API de Meta falla,
    devuelve VACÍO con el motivo — nunca campañas inventadas.

    Antes degradaba al mock y la pestaña mostraba gasto y CPL de mentira con un
    badge chico. Una cifra falsa bien maquetada se lee como real: es peor que una
    pantalla vacía que dice por qué está vacía. La pestaña sigue sin romperse."""
    from zero.metaads import make_metaads
    src = make_metaads(cfg, client_id=client)
    if not getattr(src, "live", False):
        return [], "sin_datos", None
    try:
        return src.campaigns(client, cfg), "live", None
    except Exception as e:   # token inválido, cuenta sin acceso, red, etc.
        return [], "sin_datos", str(e)[:300]


def _positive_int(value) -> Optional[int]:
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if n > 0 else None


@app.get("/api/campaigns")
def campaigns(client: str):
    """Campañas e Insights reales de la cuenta asignada al cliente."""
    from zero.metaads import CHILE, make_metaads
    cfg = _client_meta_cfg(client)
    items, source, error = _safe_campaigns(client, cfg)
    daily_spend = []
    daily_spend_error = None
    if source == "live":
        try:
            daily_spend = make_metaads(cfg, client_id=client).daily_spend()
        except Exception:
            daily_spend_error = "No se pudo obtener el gasto diario de Meta. Intenta actualizar la página."
    spent = sum(c["spent_clp"] for c in items)
    leads = sum(c["leads"] for c in items)
    return {
        "client": client,
        "campaigns": items,
        "daily_spend": daily_spend,
        "daily_spend_error": daily_spend_error,
        "summary": {
            "spent_clp": spent, "leads": leads,
            "cpl_clp": round(spent / leads) if leads else 0,
            "active": sum(1 for c in items if c["status"] == "active"),
            "currency": "CLP", "good_cpl_clp": CHILE["good_cpl_clp"],
            # Lo que Diego decidió invertir este mes (Configurar cuenta); None si
            # nunca se fijó — la pantalla no inventa un presupuesto.
            "budget_clp": _positive_int(cfg.get("monthly_budget_clp")),
            "source": source, "error": error,
        },
    }


def _paid_ads(client: str, since: Optional[str] = None, fill_posts: bool = True):
    """Anuncios ya pagados del cliente con el token de ESE cliente; nunca mock.

    Lo comparten /api/campaigns/ads y /api/campaigns/ads/suggest: los dos ven
    exactamente el mismo anuncio. Devuelve (sobre, graph_falló): el segundo separa
    "Meta no está conectado" de "Meta está conectado pero la lectura falló"."""
    from zero.metaads import client_token, make_metaads
    cfg = _client_meta_cfg(client)

    from zero.metaads import CHILE

    def unavailable(reason: str) -> dict:
        return {"client": client, "source": "unavailable", "reason": reason,
                "currency": "CLP", "target_cpl": CHILE["good_cpl_clp"], "items": []}

    if not cfg.get("ad_account"):
        return unavailable("Este cliente no tiene cuenta publicitaria de Meta asignada"), False
    if not client_token(client):
        return unavailable("Meta no conectado para este cliente (falta su token)"), False
    src = make_metaads(cfg, client_id=client)
    if not getattr(src, "live", False):
        return unavailable("Meta no conectado para este cliente"), False
    try:
        items = src.ads(client, cfg, since=since, fill_posts=fill_posts)
    except Exception as e:   # token inválido, cuenta sin acceso, moneda no CLP, red...
        return unavailable(str(e)[:300]), True
    return {"client": client, "source": "live", "reason": None, "currency": "CLP",
            "target_cpl": CHILE["good_cpl_clp"], "items": items}, False


@app.get("/api/campaigns/ads")
def campaign_ads(request: Request, client: str, since: Optional[str] = None):
    """Anuncios ya pagados del cliente: post/creatividad + métricas reales (solo lectura).

    Sin cuenta, sin token o con error de Graph responde 200 con source="unavailable",
    items=[] y el motivo — nunca anuncios de mock."""
    from zero.metaads import today_chile
    _require_client(request, client)
    if since is not None:
        try:
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", since) or date.fromisoformat(since) > today_chile():
                raise ValueError
        except ValueError:
            raise HTTPException(status_code=400, detail="since debe ser una fecha YYYY-MM-DD no futura")
    return _paid_ads(client, since)[0]


@app.get("/api/campaigns/ads/suggest")
def suggest_ad(request: Request, client: str, ad_id: str):
    """MEDIABUYER sugiere cómo mejorar UN anuncio pagado (recomienda; no edita en Meta).

    Respuestas:
    - 200 → lo que entrega MEDIABUYER {diagnostico, pocos_datos, sugerencias,
      metricas_usadas} + ad_id y mode (el motor que respondió, visible en pantalla).
    - 409 → el cliente no tiene Meta conectado (sin cuenta o sin token), con el mismo
      motivo que /ads daría como `reason`. Sin el anuncio real no hay nada que
      mejorar, así que no es un 200 vacío.
    - 502 → Meta está conectado pero la lectura falló (token vencido, red, moneda), o
      el motor de IA respondió mal; el detalle dice cuál.
    - 404 → ese ad_id no está entre los anuncios pagados de la cuenta del cliente.
    - 503 → no hay motor de IA real (nunca una plantilla de mock fuera de la suite)."""
    from zero.agents.mediabuyer import improve_ad
    from zero.metaads import CHILE, client_token, fill_from_posts
    _require_client(request, client)
    ads, graph_fallo = _paid_ads(client, fill_posts=False)
    if ads["source"] != "live":
        raise HTTPException(status_code=502 if graph_fallo else 409,
                            detail=("Meta falló: " if graph_fallo else "") + ads["reason"])
    item = next((a for a in ads["items"] if str(a.get("ad_id")) == ad_id), None)
    if item is None:
        raise HTTPException(status_code=404, detail="ese anuncio no está entre los anuncios pagados de este cliente")
    fill_from_posts([item], client_token(client))   # el post solo de ESTE anuncio

    def run(z):
        return improve_ad(z, item, CHILE["good_cpl_clp"], client)

    try:
        result, mode = _agent_op(run, campaigns_client=client)
    except HTTPException:
        raise                       # 503 sin motor, tal cual
    except MotorCaido as e:
        logging.warning("Sugerencia de anuncio de %s sin motor (%s): %s", client, e.kind, e)
        raise HTTPException(status_code=503, detail=e.motivo) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"MEDIABUYER falló: {str(e)[:300]}")
    return {**result, "ad_id": ad_id, "mode": mode}


@app.post("/api/campaigns/sync-leads")
def sync_ad_leads(request: Request, client: str):
    """Importa los formularios Lead Ads reales al CRM (lógica en zero/leadads.py)."""
    from zero.leadads import ClienteNoEncontrado, LeadAdsError, import_lead_ads
    _require_client(request, client)
    try:
        return import_lead_ads(client, make_memory(STATE_PATH), _crm)
    except ClienteNoEncontrado as e:
        raise HTTPException(status_code=404, detail=str(e))
    except LeadAdsError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/metaads/accounts")
def metaads_accounts(client: str):
    """Prueba el token del negocio seleccionado y diagnostica su cuenta asignada.

    `check` responde lo que "el token funciona" no dice: si la cuenta asignada
    existe para ese token, si está activa, si usa CLP y si Insights se puede leer
    — las cuatro cosas que, si fallan, dejan Campañas vacía sin explicar por qué."""
    from zero.metaads import MetaAds, client_token, list_ad_accounts
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    token = client_token(client)
    if not token:
        raise HTTPException(status_code=400, detail="Configura primero el token de Meta Ads de este negocio.")
    try:
        accounts = list_ad_accounts(token)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    assigned = str(memory.get_client_meta(client).get("ad_account") or "").strip()
    # Graph devuelve siempre "act_…"; un valor guardado sin prefijo es la misma cuenta.
    bare = lambda acc: str(acc or "").strip().removeprefix("act_")
    account = next((a for a in accounts if bare(a.get("id")) == bare(assigned)), None) if assigned else None
    check = {"assigned_account": assigned or None, "account_found": bool(account),
             "account_active": bool(account and str(account.get("status")) == "1"),
             "currency": account.get("currency") if account else None,
             "insights_readable": False, "error": None}
    if account:
        try:
            # La misma lectura de Insights que usa Campañas (incluida la guarda de CLP).
            MetaAds(assigned, token).daily_spend()
            check["insights_readable"] = True
        except Exception as e:   # un diagnóstico nunca debe convertirse en un 500
            check["error"] = str(e)[:300]
    check["ready"] = bool(check["account_found"] and check["account_active"]
                          and check["currency"] == "CLP" and check["insights_readable"])
    return {"accounts": accounts, "check": check}


@app.get("/api/campaigns/review")
def get_campaign_review(request: Request, client: str):
    """El último análisis guardado para volver a publicar. Leerlo no gasta saldo."""
    from zero import campaign_review, config
    _require_client(request, client)
    paused = None if config.CAMPAIGNS_CLAUDE_ON else MotorCaido.motivos["campaigns_off"]
    return {"review": campaign_review.load(client), "paused": paused}


@app.post("/api/campaigns/review")
def run_campaign_review(request: Request, client: str):
    """Claude compara los anuncios ya pagados y recomienda qué cambiar al republicar.

    Gasta saldo de Claude: solo corre a pedido, y si los datos de Meta no cambiaron
    devuelve el análisis guardado sin volver a cobrar."""
    from zero import campaign_review
    from zero.metaads import client_token, make_metaads
    _require_client(request, client)
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail=_CLIENT_NOT_FOUND)
    cfg = _client_meta_cfg(client)
    source = make_metaads(cfg, client_id=client) if cfg.get("ad_account") and client_token(client) else None
    if not getattr(source, "live", False):
        raise HTTPException(status_code=409, detail="Conecta la cuenta de Meta de este negocio para analizar sus anuncios.")
    try:
        return {"review": campaign_review.run(client, source, memory.get_client_icp(client))}
    except campaign_review.ReviewError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except MotorCaido as exc:
        logging.warning("Análisis para republicar de %s sin motor (%s): %s", client, exc.kind, exc)
        raise HTTPException(status_code=503, detail=exc.motivo) from exc
    except Exception as exc:
        logging.exception("Falló el análisis para republicar de %s", client)
        raise HTTPException(status_code=503, detail="El análisis falló por un error interno. El detalle quedó en el registro del servidor.") from exc


@app.get("/api/campaigns/optimize")
def optimize_campaigns(client: str):
    """Claude gestiona: analiza las campañas del cliente y propone un plan (no gasta)."""
    from zero.metaads import CHILE
    cfg = _client_meta_cfg(client)
    items, source, error = _safe_campaigns(client, cfg)
    if source != "live":
        raise HTTPException(status_code=502 if error else 400,
                            detail="No se pudo leer Meta." if error else "Conecta la cuenta de Meta.")
    active = [campaign for campaign in items if campaign["status"] == "active"]
    if not active:
        raise HTTPException(status_code=409, detail="Ya no hay campañas activas para analizar.")
    try:
        res, mode = _agent_op(
            lambda z: z.optimize_campaigns(client, active, good_cpl_clp=CHILE["good_cpl_clp"]),
            require_live=True, campaigns_client=client,
        )
    except MotorCaido as exc:
        logging.warning("Análisis de campañas de %s sin motor (%s): %s", client, exc.kind, exc)
        raise HTTPException(503, exc.motivo) from exc
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        # El único 503 que llega acá es el de `_sin_motor`: no hay ninguno configurado.
        raise HTTPException(503, MotorCaido.motivos["no_key"]) from exc
    except ValueError as exc:
        raise HTTPException(503, "El motor de IA respondió, pero no entregó un plan válido. Reintenta en unos minutos.") from exc
    except Exception as exc:
        logging.exception("Falló el análisis de campañas de %s", client)
        raise HTTPException(503, "El análisis falló por un error interno. El detalle quedó en el registro del servidor.") from exc
    return {"recommendations": res["recommendations"], "plan": res["plan"], "mode": mode}


class Marketing(BaseModel):
    ad_account: Optional[str] = None
    monthly_budget_clp: Optional[int] = None
    regions: Optional[list] = None
    objective: Optional[str] = None
    lead_form_ids: Optional[list[str]] = None
    lead_platform: Optional[str] = None


@app.get("/api/marketing")
def get_marketing(client: str):
    from zero.metaads import client_token
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    cfg = memory.get_client_meta(client)
    return {"client": client, "config": cfg,
            "metaads_connected": bool(cfg.get("ad_account") and client_token(client))}


@app.post("/api/marketing")
def set_marketing(client: str, body: Marketing):
    from zero.metaads import client_token
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    cfg = dict(memory.get_client_meta(client))
    updates = body.model_dump(exclude_unset=True)
    if "ad_account" in updates:
        account = (updates.pop("ad_account") or "").strip()
        if account and not account.startswith("act_"):
            account = "act_" + account
        if account and not account[4:].isdigit():
            raise HTTPException(status_code=400, detail="ID de cuenta publicitaria inválido")
        if account:
            for other, data in memory.clients.items():
                assigned = str((data.get("meta") or {}).get("ad_account") or "").strip()
                if other != client and assigned.removeprefix("act_") == account[4:]:
                    raise HTTPException(status_code=409, detail=(
                        f"La cuenta publicitaria ya está asignada a {other}."))
            cfg["ad_account"] = account
        else:
            cfg.pop("ad_account", None)
    if "lead_form_ids" in updates:
        cfg["lead_form_ids"] = _validated_form_ids(memory, client, updates.pop("lead_form_ids"))
    if "lead_platform" in updates:
        platform = str(updates.pop("lead_platform") or "").strip().lower()
        if platform not in {"instagram", "meta"}:
            raise HTTPException(status_code=400, detail="La plataforma de formularios debe ser Instagram o Meta.")
        cfg["lead_platform"] = platform
    cfg.update({k: v for k, v in updates.items() if v is not None})
    memory.set_client_meta(client, cfg)
    memory.save()
    return {"client": client, "config": cfg,
            "metaads_connected": bool(cfg.get("ad_account") and client_token(client))}


def _validated_form_ids(memory, client: str, raw, *, generic_conflict: bool = False) -> list:
    """IDs de formulario Lead Ads: solo dígitos, sin duplicados, tope en config y
    ninguno asignado a otro cliente. `generic_conflict` oculta el nombre del otro
    cliente (para quien no es admin)."""
    form_ids = [str(x).strip() for x in (raw or [])]
    if (len(form_ids) > LEAD_ADS_MAX_FORMS or any(not x.isdigit() for x in form_ids)
            or len(form_ids) != len(set(form_ids))):
        raise HTTPException(status_code=400, detail=(
            f"IDs de formularios inválidos o duplicados (máximo {LEAD_ADS_MAX_FORMS})"))
    for other, data in memory.clients.items():
        if other != client and set(form_ids) & set((data.get("meta") or {}).get("lead_form_ids") or []):
            raise HTTPException(status_code=409, detail=(
                "Un formulario ya está asignado a otro negocio." if generic_conflict
                else f"Un formulario ya está asignado a {other}."))
    return form_ids


def _instagram_status(memory, client: str) -> dict:
    """Estado de Instagram de un cliente, sin token ni cuenta publicitaria."""
    from zero.leadads import min_income_clp
    from zero.metaads import make_metaads
    cfg = memory.get_client_meta(client)
    return {"client": client,
            "connected": bool(getattr(make_metaads(cfg, client_id=client), "live", False)),
            "lead_form_ids": list(cfg.get("lead_form_ids") or []),
            "last_sync": cfg.get("lead_sync"),
            "min_income_clp": min_income_clp(client)}


@app.get("/api/instagram/status")
def instagram_status(request: Request, client: str):
    _require_client(request, client)
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail=_CLIENT_NOT_FOUND)
    return _instagram_status(memory, client)


class InstagramForms(BaseModel):
    lead_form_ids: list[str]


@app.post("/api/instagram/forms")
def set_instagram_forms(request: Request, client: str, body: InstagramForms):
    """Guarda solo los formularios (y la plataforma) del cliente; el token y la
    cuenta publicitaria no se tocan desde acá."""
    _require_client(request, client)
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail=_CLIENT_NOT_FOUND)
    identity = getattr(request.state, "auth", None) or {}
    cfg = dict(memory.get_client_meta(client))
    cfg["lead_form_ids"] = _validated_form_ids(
        memory, client, body.lead_form_ids, generic_conflict=identity.get("role") != "admin")
    cfg["lead_platform"] = "instagram"
    memory.set_client_meta(client, cfg)
    memory.save()
    return _instagram_status(memory, client)


class MetaTokenBody(BaseModel):
    token: str


@app.post("/api/metaads/token")
def set_metaads_token(client: str, body: MetaTokenBody):
    """Credencial de un negocio. Admin-only por el guard de rutas."""
    from zero.metaads import client_token_key
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    token = body.token.strip()
    if not token:
        raise HTTPException(status_code=400, detail="token vacío")
    key = client_token_key(client)
    set_env(key, token)
    backed_up = save_secret(key, token)
    return {"client": client, "configured": True, "backed_up": backed_up}


class IntegrationCredentials(BaseModel):
    values: dict[str, str]


@app.get("/api/integrations")
def client_integrations(client: str):
    """Estado de las conexiones de un negocio, sin devolver secretos."""
    from zero.client_integrations import configured, credentials, whatsapp_provider
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    return {"client": client,
            "email": configured(client, "email"),
            "vapi": configured(client, "vapi"),
            "whatsapp_cloud": configured(client, "whatsapp"),
            "whatsapp_provider": whatsapp_provider(client),
            "whatsapp_webhook_ready": bool(credentials(client, "whatsapp").get("WHATSAPP_APP_SECRET") and
                                           credentials(client, "whatsapp").get("WHATSAPP_VERIFY_TOKEN")),
            "whatsapp_number": bool(memory.get_client_agent_profile(client).get("whatsapp_number"))}


@app.post("/api/integrations")
def set_client_integration(client: str, channel: str, body: IntegrationCredentials):
    """Admin-only: credenciales exclusivamente del negocio indicado."""
    from zero.client_integrations import FIELDS, configured, credentials, save_credentials
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    if channel not in FIELDS or not set(body.values) <= set(FIELDS[channel]):
        raise HTTPException(status_code=400, detail="integración inválida")
    if not any(str(v).strip() for v in body.values.values()):
        raise HTTPException(status_code=400, detail="no se entregaron credenciales")
    if channel == "whatsapp" and body.values.get("WHATSAPP_PROVIDER") == "web":
        from zero.whatsapp_web import _client_ports
        if client != DEFAULT_INBOUND_CLIENT_ID and client not in _client_ports():
            raise HTTPException(status_code=409, detail="Este negocio aún no tiene una sesión de WhatsApp Web propia")
    exclusive = {"VAPI_API_KEY", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID",
                 "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN", "SMTP_FROM"}
    for field, value in body.values.items():
        if field in exclusive and str(value).strip():
            for other in memory.clients:
                if other != client and credentials(other, channel).get(field) == str(value).strip():
                    raise HTTPException(status_code=409, detail=f"{field} ya está asignado a {other}")
    backed_up = save_credentials(client, channel, body.values)
    return {"client": client, "channel": channel,
            "configured": configured(client, channel), "backed_up": backed_up}


@app.get("/api/leads/{key}")
def lead(request: Request, key: str, client: str):
    _require_client(request, client)
    rec = _crm().get(client, key.lower())
    if rec is None:
        raise HTTPException(status_code=404, detail="lead no encontrado")
    return rec


@app.get("/api/leads/by-ad/{ad_id}")
def leads_by_ad(request: Request, ad_id: str, client: str):
    """Leads que vinieron de un anuncio específico (click-to-WhatsApp)."""
    _require_client(request, client)
    rows = _crm().leads_by_ad_id(client, ad_id)
    return {"leads": rows, "ad_id": ad_id, "total": len(rows)}


# --- write --------------------------------------------------------------------
class StageMove(BaseModel):
    stage: str


@app.post("/api/leads/{key}/stage")
def move_stage(request: Request, key: str, client: str, body: StageMove):
    _require_client(request, client)
    crm = _crm()
    try:
        rec = crm.set_stage(client, key.lower(), body.stage, detail="api")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if rec is None:
        raise HTTPException(status_code=404, detail="lead no encontrado")
    crm.save()
    return rec


class Reply(BaseModel):
    text: Optional[str] = None
    channel: Optional[str] = None


@app.post("/api/leads/{key}/reply")
def register_reply(request: Request, key: str, client: str, body: Reply):
    """A lead replied: close its follow-up sequence and move it to `replied`."""
    _require_client(request, client)
    crm = make_crm(CRM_PATH)
    memory = make_memory(STATE_PATH)
    if crm.get(client, key.lower()) is None:
        raise HTTPException(status_code=404, detail="lead no encontrado")
    zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
    zero.register_reply(client, key.lower(), text=body.text, channel=body.channel)
    return crm.get(client, key.lower())


class SendOutreach(BaseModel):
    channel: Optional[str] = None
    subject: Optional[str] = None
    body: Optional[str] = None


@app.post("/api/leads/{key}/send")
def send_outreach(request: Request, key: str, client: str, body: SendOutreach):
    """Manda el mensaje que quedó en borrador (modo revisión, ver auto_send en
    POST /api/pipeline) — con el texto guardado o, si se manda algo en el
    body, con ediciones (para mejorar la copia antes de enviar). Agentes mock:
    esto no redacta nada, solo entrega lo que ya está escrito."""
    _require_client(request, client)
    crm = make_crm(CRM_PATH)
    memory = make_memory(STATE_PATH)
    zero = Zero(build_agents(mock=True), memory=memory, crm=crm, outbox=make_outbox())
    edits = {k: v for k, v in body.dict().items() if v is not None} or None
    try:
        return zero.send_pending_outreach(client, key.lower(), message=edits)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


# --- WhatsApp conversational agent (CONCIERGE) -------------------------------
def _mock_permitido() -> bool:
    """¿Puede este proceso caer al mock? En producción, NO.

    ZERO dejó de ser mock-first el 2026-09-08 (ver CLAUDE.md). El mock construyó el
    producto y ya no lo opera: si el motor real no está, eso es una falla que hay que
    ver y arreglar al tiro, no algo que se disimula con una respuesta de plantilla.
    El costo de disimularlo está medido — ocho días de ciclo muerto que nadie notó
    porque todo respondía igual (ver `[[zero-instrumentation-lesson]]`).

    Única puerta, y es para la suite: los tests de HTTP levantan uvicorn sin motor
    porque prueban plomería (auth, rutas, formas de respuesta), no calidad de agente.
    Solo el valor exacto "1" abre — un env declarado pero vacío NO, que es el modo de
    fallo que ya mordió antes en `_agents_best`.

    NO va en .env, ni en start.sh, ni en las units de systemd. Si aparece ahí,
    `revisar-salud.py` lo detecta y avisa: es justamente lo que ese bot vigila.
    """
    return (os.environ.get("ZERO_PIPELINE_MOCK_OK") or "").strip() == "1"


def _sin_motor(que: str):
    """El error que reemplazó a la caída silenciosa al mock."""
    return HTTPException(status_code=503, detail=(
        f"{que} necesita un motor de IA y no hay ninguno disponible. "
        "Configura LOCAL_MODEL (Ollama, gratis) o ANTHROPIC_API_KEY. "
        "Antes esto respondía con una plantilla que se veía igual que una respuesta "
        "real; ya no."))


def _anthropic_outside_whatsapp() -> bool:
    """La key de Anthropic solo se usa fuera de WhatsApp si la política lo permite."""
    from zero.config import ANTHROPIC_KEY_WHATSAPP_ONLY
    return not ANTHROPIC_KEY_WHATSAPP_ONLY


def _agents_best(source=None):
    """El mejor cerebro disponible: Anthropic → OpenAI → modelo local (Ollama).
    El local se activa con LOCAL_MODEL en el entorno (sin costo por token).

    OJO CON EL ORDEN, que es anterior a este cambio y contradice
    `[[zero-cost-policy]]`: los dos pagados se intentan ANTES que el local, que es
    gratis. Hoy da lo mismo porque no hay ninguna key configurada, pero el día que se
    ponga una, ZERO empieza a cobrar sin que nadie lo pida. `zero/alerts.py` avisa de
    ese evento en el canal de WhatsApp; en el resto del sistema, no. Decisión pendiente
    de Diego: no la cambio de mi cuenta porque invertirla altera qué motor corre.
    Ignora valores vacíos/espacios (un env declarado pero sin valor NO activa 'live').
    `source` (discovery real) se pasa a los agentes en cualquiera de los dos modos.

    Sin ninguno de los dos, levanta 503. Ya no cae al mock — ver `_mock_permitido`."""
    key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if key and _anthropic_outside_whatsapp():  # USD 5 solo para WhatsApp
        try:
            from zero.backends import AnthropicBackend
            return build_agents(backend=AnthropicBackend(api_key=key), mock=False, source=source), "live"
        except Exception:
            pass
    openai_key = (os.environ.get("OPENAI_API_KEY") or "").strip()
    if openai_key:
        try:
            from zero.backends import OpenAIBackend
            modelo = (os.environ.get("OPENAI_MODEL") or "").strip() or "gpt-4o-mini"
            return build_agents(backend=OpenAIBackend(model=modelo, api_key=openai_key),
                                mock=False, source=source), "live"
        except Exception:
            pass
    local = (os.environ.get("LOCAL_MODEL") or "").strip()
    if local:
        try:
            from zero.backends import LocalBackend
            url = os.environ.get("LOCAL_MODEL_URL", "http://localhost:11434/v1")
            return build_agents(backend=LocalBackend(model=local, base_url=url), mock=False,
                                source=source), "live"
        except Exception:
            pass
    if _mock_permitido():
        return build_agents(mock=True, source=source), "mock"
    raise _sin_motor("Esta operación")


def _whatsapp_local_model() -> str:
    """Choose the WhatsApp model without changing other local-agent workloads."""
    from zero.config import WHATSAPP_ENGINE
    return ((os.environ.get("WHATSAPP_MODEL") or "").strip() or
            (os.environ.get("LOCAL_MODEL") or "").strip() or
            WHATSAPP_ENGINE["model"])


def _agents_whatsapp(source=None):
    """El cerebro que contesta un WhatsApp entrante.

    Desde el 2026-11-08 contesta la NUBE gratis (Groq) con otro modelo de la nube
    de respaldo, y el local no entra en la cadena: cargar qwen3:14b tumbó el PC dos
    veces. `WHATSAPP_ENGINE["primary"] = "local"` vuelve al esquema anterior (local
    adelante, nube detrás), y es también lo que corre si falta la key de la nube.

    Este es el único frente del producto con motor local (ver
    `config.WHATSAPP_ENGINE`, donde vive la política y el porqué). El resto del
    sistema sigue usando `_agents_best` / `_agents_autonomous` sin cambios: la
    jaula es deliberada y no se extiende sin decisión explícita.

    Si el local no responde, contesta el respaldo (la nube gratis y, si la política
    lo permite, la API paga) y se avisa al celular del dueño: que Ollama se caiga es
    justo el evento que no debe pasar inadvertido.
    """
    from zero.config import WHATSAPP_ENGINE
    from zero.backends import FallbackBackend, LocalBackend

    # WHATSAPP_MODEL cambia solo este canal; LOCAL_MODEL conserva el resto.
    model = _whatsapp_local_model()
    url = (os.environ.get("LOCAL_MODEL_URL") or "").strip() or WHATSAPP_ENGINE["base_url"]

    paid = None
    if WHATSAPP_ENGINE.get("fallback_to_paid"):
        key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
        if key:
            try:
                from zero.backends import AnthropicBackend
                paid = AnthropicBackend(api_key=key)
            except Exception:
                paid = None

    # Respaldo del local: primero la nube gratis (si la política la enciende y hay
    # key), y detrás de ella la API paga (si `fallback_to_paid`, hoy apagado).
    # Medido el 2026-11-08: la nube no contesta mejor que qwen3 local; su valor es
    # cubrir las caídas de Ollama (WSL lo mata por memoria y tarda en recargar).
    cloud = _whatsapp_cloud_backend()
    if cloud is not None and paid is not None:
        def _warn_paid(err: Exception) -> None:
            from zero.alerts import notify_owner
            notify_owner(
                f"ASXUM: tampoco respondió la nube de WhatsApp ({err}). "
                f"Estoy contestando con Claude (API paga).",
                kind="whatsapp_paid_fallback",
            )
        secondary = FallbackBackend(cloud, secondary=paid, on_fallback=_warn_paid)
    else:
        secondary = cloud or paid
    respaldo = ("la nube gratis (Groq)" if cloud is not None else
                "Claude (API paga)" if paid is not None else None)

    def _warn(err: Exception) -> None:
        from zero.alerts import notify_owner
        notify_owner(
            f"ASXUM: el motor local de WhatsApp no respondió ({err}). "
            f"Estoy contestando con {respaldo} hasta que vuelva.",
            kind="whatsapp_engine_fallback",
        )

    if WHATSAPP_ENGINE.get("primary") == "anthropic":
        # 2026-11-11 (Diego): contesta Claude; la cadena de la nube gratis queda
        # detrás. Sin key de Anthropic, sigue el modo nube de abajo.
        claude = _whatsapp_anthropic_backend()
        if claude is not None:
            tail = _whatsapp_cloud_chain(model, url, paid=None) or _NoWhatsAppBackup()
            backend = FallbackBackend(claude, secondary=tail,
                                      on_fallback=_warn_whatsapp_claude)
            agents = build_agents(backend=backend, mock=False, source=source)
            agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"
            return agents, "anthropic"

    if WHATSAPP_ENGINE.get("primary") in ("cloud", "anthropic") and cloud is not None:
        backend = _whatsapp_cloud_chain(model, url, paid=paid)
        agents = build_agents(backend=backend, mock=False, source=source)
        agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"
        return agents, "cloud"

    # Con respaldo, una respuesta local vacía o sin JSON también cuenta como falla.
    local = LocalBackend(model=model, base_url=url, require_json=secondary is not None)
    if secondary is not None:
        local.timeout = float(WHATSAPP_ENGINE.get("local_timeout_with_backup_s") or 120.0)
    backend = FallbackBackend(local, secondary=secondary, on_fallback=_warn)
    mode = "local"

    agents = build_agents(backend=backend, mock=False, source=source)
    agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"
    return agents, mode


class _NoWhatsAppBackup:
    """El último eslabón cuando no hay respaldo: relanza, para que el
    FallbackBackend de arriba igual avise al dueño (solo avisa al cambiar)."""

    def complete(self, *a, **kw):
        raise RuntimeError("WhatsApp sin respaldo configurado")


def _whatsapp_cloud_chain(model, url, paid=None):
    """La nube gratis contesta; detrás, el otro modelo de la nube, la API paga (si
    `fallback_to_paid`) y el local (si `local_backup`). None si no hay nube."""
    from zero.config import WHATSAPP_ENGINE
    from zero.backends import FallbackBackend, LocalBackend

    cloud = _whatsapp_cloud_backend()
    if cloud is None:
        return None
    chain = [b for b in (_whatsapp_cloud_backend(backup=True), paid) if b is not None]
    if WHATSAPP_ENGINE.get("local_backup"):
        last = LocalBackend(model=model, base_url=url, require_json=False)
        last.timeout = float(WHATSAPP_ENGINE.get("local_timeout_with_backup_s") or 120.0)
        chain.append(last)
    tail = None
    for nxt in reversed(chain):
        tail = nxt if tail is None else FallbackBackend(nxt, secondary=tail)

    def _warn_cloud(err: Exception) -> None:
        from zero.alerts import notify_owner
        notify_owner(f"ASXUM: el modelo principal de WhatsApp en la nube no respondió "
                     f"({err}). Contesta el respaldo.", kind="whatsapp_engine_fallback")
    return FallbackBackend(cloud, secondary=tail or _NoWhatsAppBackup(),
                           on_fallback=_warn_cloud)


def _whatsapp_anthropic_backend():
    """Claude como motor de WhatsApp, o None si la política no lo enciende o falta
    la key. Nunca levanta: sin Claude, WhatsApp sigue con la nube gratis."""
    from zero.config import WHATSAPP_ENGINE

    cfg = WHATSAPP_ENGINE.get("anthropic") or {}
    if not cfg.get("enabled") or not cfg.get("model"):
        return None
    key = (os.environ.get(cfg.get("key_env") or "") or "").strip()
    if not key:
        return None
    try:
        from zero.backends import AnthropicBackend
        return AnthropicBackend(
            api_key=key, model=cfg["model"], base_url=cfg.get("base_url"),
            timeout=float(cfg.get("timeout_s") or 30.0),
            max_retries=int(cfg.get("max_retries") if cfg.get("max_retries") is not None else 1),
            max_tokens_cap=cfg.get("max_tokens"), thinking=cfg.get("thinking"), effort=cfg.get("effort"),
            cache_system=bool(cfg.get("cache_system")), require_text=True)
    except Exception:   # noqa: BLE001 — sin SDK o mal configurado: sigue la nube
        return None


def _claude_sin_saldo(err: Exception) -> bool:
    """¿La falla es saldo agotado? (400 «credit balance is too low»)."""
    return "credit balance" in str(err).lower()


def _warn_whatsapp_claude(err: Exception) -> None:
    """Aviso al dueño cuando Claude no contesta y entra Groq. El saldo agotado va
    con su propio `kind`: no puede quedar tapado por el antirrebote de otra falla."""
    from zero.alerts import notify_owner
    if _claude_sin_saldo(err):
        notify_owner("ASXUM: se acabó el saldo de Anthropic. WhatsApp sigue "
                     "contestando con Groq (gratis), con menos calidad. Para volver a "
                     "Claude, carga saldo en console.anthropic.com/settings/billing.",
                     kind="whatsapp_claude_sin_saldo")
        return
    notify_owner(f"ASXUM: Claude no respondió en WhatsApp ({str(err)[:200]}). "
                 f"Contesta Groq (gratis) mientras tanto.",
                 kind="whatsapp_engine_fallback")


def _whatsapp_cloud_backend(backup: bool = False):
    """El motor en la nube de WhatsApp, o None si la política no lo enciende o
    falta la key. Nunca levanta: sin nube, WhatsApp sigue con el local."""
    from zero.config import WHATSAPP_ENGINE
    from zero.backends import LocalBackend

    cfg = WHATSAPP_ENGINE.get("cloud") or {}
    if not cfg.get("enabled"):
        return None
    key = (os.environ.get(cfg.get("key_env") or "") or "").strip()
    if not key:
        return None
    model = cfg.get("backup_model") if backup else cfg["model"]
    if not model:
        return None
    return LocalBackend(model=model, base_url=cfg["base_url"], api_key=key,
                        timeout=float(cfg.get("timeout_s") or 30.0),
                        max_tokens_cap=cfg.get("max_tokens"), require_json=True)


def _whatsapp_engine_status():
    """Qué cerebro contesta un WhatsApp entrante, para mostrarlo (solo lectura).

    Se arma desde la MISMA política y los mismos overrides que usa
    `_agents_whatsapp`, para que el panel no pueda mentir sobre lo que corre.
    No hay endpoint para cambiar esto a propósito: el motor local está enjaulado
    en WhatsApp por decisión de producto, y un selector en la UI sería justo la
    puerta que esa jaula existe para mantener cerrada.
    """
    from zero.config import WHATSAPP_ENGINE

    model = _whatsapp_local_model()
    url = (os.environ.get("LOCAL_MODEL_URL") or "").strip() or WHATSAPP_ENGINE["base_url"]
    # "declarado" es la política; "listo" es si el suplente se puede construir de
    # verdad (hay key). Separados a propósito: un respaldo declarado pero sin key
    # es un respaldo que no existe, y el panel tiene que poder decirlo.
    declared = bool(WHATSAPP_ENGINE.get("fallback_to_paid"))
    return {
        "model": model,
        "base_url": url,
        "fallback_to_paid": declared,
        "fallback_ready": declared and bool((os.environ.get("ANTHROPIC_API_KEY") or "").strip()),
        # a quién se avisa si el local se cae y empieza a gastar
        "alerts_to": bool((os.environ.get("OWNER_WHATSAPP_TO") or "").strip()),
        # la nube como respaldo del local: "active" sale de la misma función que la arma
        # quién contesta de verdad: la nube solo si está pedida Y se puede armar
        "primary": _whatsapp_primary_name(),
        "local_backup": bool(WHATSAPP_ENGINE.get("local_backup")),
        "cloud": {
            "provider": (WHATSAPP_ENGINE.get("cloud") or {}).get("provider"),
            "model": (WHATSAPP_ENGINE.get("cloud") or {}).get("model"),
            "backup_model": (WHATSAPP_ENGINE.get("cloud") or {}).get("backup_model"),
            "enabled": bool((WHATSAPP_ENGINE.get("cloud") or {}).get("enabled")),
            "active": _whatsapp_cloud_backend() is not None,
        },
        "anthropic": {
            "model": (WHATSAPP_ENGINE.get("anthropic") or {}).get("model"),
            "enabled": bool((WHATSAPP_ENGINE.get("anthropic") or {}).get("enabled")),
            "active": _whatsapp_anthropic_ready(),
        },
    }


def _whatsapp_anthropic_ready() -> bool:
    """Claude se puede armar (política encendida y key presente), sin crear cliente."""
    from zero.config import WHATSAPP_ENGINE
    cfg = WHATSAPP_ENGINE.get("anthropic") or {}
    return bool(cfg.get("enabled") and cfg.get("model")
                and (os.environ.get(cfg.get("key_env") or "") or "").strip())


def _whatsapp_primary_name() -> str:
    """Quién contesta de verdad, con la misma precedencia que `_agents_whatsapp`."""
    from zero.config import WHATSAPP_ENGINE
    primary = WHATSAPP_ENGINE.get("primary")
    if primary == "anthropic" and _whatsapp_anthropic_ready():
        return "anthropic"
    if primary in ("cloud", "anthropic") and _whatsapp_cloud_backend() is not None:
        return "cloud"
    return "local"


def _discovery_source():
    """Discovery web real (DuckDuckGo, sin key) por defecto; DISCOVER=none vuelve
    al camino mock/LLM. Si la red falla, PROSPECTOR degrada a 'partial' sin crashear."""
    if (os.environ.get("DISCOVER") or "web").strip().lower() != "web":
        return None
    from zero.discovery import DuckDuckGoSource
    return DuckDuckGoSource()


def _nonempty(r) -> bool:
    """¿El agente devolvió algo útil? (string con texto, o dict con algún valor)."""
    if isinstance(r, str):
        return bool(r.strip())
    if isinstance(r, dict):
        return any(bool(v) for v in r.values())
    return r is not None


def _agents_campaigns(client: str):
    """Campañas analiza con Claude (excepción de Diego, 2026-12-24, ver
    `config.CAMPAIGNS_ENGINE`). Sin esa clave, el mejor motor disponible. Apagado no
    usa ninguno: el respaldo también puede ser de pago (OpenAI)."""
    from zero import config
    if not config.CAMPAIGNS_CLAUDE_ON:
        raise MotorCaido("campaigns_off")
    key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if not key:
        return _agents_best()
    from zero.backends import CampaignsBackend
    return build_agents(backend=CampaignsBackend(key, client), mock=False), "live"


def _agent_op(fn, memory=None, crm=None, *, require_live=False, campaigns_client=None):
    """Devuelve (resultado, modo). Solo la suite puede habilitar el respaldo
    de prueba. Con require_live se excluye incluso en ese entorno.

    `mode` tiene que llegar visible a la pantalla: es lo que impide presentar un
    borrador de prueba como real (lo ata `frontend/src/lib/modo-visible.test.js`)."""
    mem = memory if memory is not None else make_memory(STATE_PATH)
    agents, mode = _agents_campaigns(campaigns_client) if campaigns_client else _agents_best()
    if require_live and mode != "live":
        raise _sin_motor("El análisis de campañas")
    try:
        res = fn(Zero(agents, memory=mem, crm=crm))
        if mode != "mock" and not _nonempty(res):
            raise RuntimeError("el modelo live devolvió vacío")
        return res, mode
    except Exception:
        if require_live or mode == "mock" or not _mock_permitido():
            # Antes acá se reintentaba en mock "para que el agente SIEMPRE responda".
            # Se quitó el 2026-09-08: un borrador de plantilla presentado tras un fallo
            # del motor real es una falla disimulada, y disimularla es lo que hizo que
            # ocho días de ciclo muerto pasaran inadvertidos. Que el fallo se vea.
            raise
        return fn(Zero(build_agents(mock=True), memory=mem, crm=crm)), "mock"


@app.get("/api/whatsapp/status")
def whatsapp_status(client: str):
    """Prueba el token + phone_id de WhatsApp contra la Graph API real."""
    from zero.client_integrations import configured, credentials
    if client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    if not configured(client, "whatsapp"):
        raise HTTPException(status_code=400, detail="WhatsApp Cloud no está configurado para este negocio.")
    from zero.channels import whatsapp_status as _whatsapp_status
    try:
        return _whatsapp_status(credentials(client, "whatsapp"))
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/whatsapp/web/status")
def whatsapp_web_status(client: str):
    """QR and connection status for the authenticated dashboard."""
    if client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    from zero.client_integrations import whatsapp_provider
    if whatsapp_provider(client) != "web":
        raise HTTPException(status_code=409, detail="WhatsApp Web no está seleccionado")
    from zero.whatsapp_web import bridge_request
    try:
        return bridge_request("/status", client_id=client)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


class PoolEdgeCreditBody(BaseModel):
    available: float
    capacity: float


@app.get("/api/pooledge/claude-credit")
def pooledge_credit(client: str):
    from zero.pooledge_credit import CLIENT, FIELD, credit_status
    if client != CLIENT:
        raise HTTPException(404, detail=_CLIENT_NOT_FOUND)
    memory = make_memory(STATE_PATH)
    return credit_status(memory.clients.get(client, {}).get(FIELD))


@app.post("/api/pooledge/claude-credit")
def update_pooledge_credit(client: str, body: PoolEdgeCreditBody):
    from datetime import datetime, timezone
    from zero.pooledge_credit import CLIENT, FIELD
    if client != CLIENT:
        raise HTTPException(404, detail=_CLIENT_NOT_FOUND)
    if not (0 <= body.available <= body.capacity <= 100000000 and body.capacity > 0):
        raise HTTPException(422, detail="Revisa el saldo y el cupo de referencia en USD.")
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(404, detail=_CLIENT_NOT_FOUND)
    memory.clients[client][FIELD] = {"available": body.available, "capacity": body.capacity,
                                    "at": datetime.now(timezone.utc).isoformat()}
    memory.save()
    return {"ok": True}


@app.get("/api/whatsapp/readiness")
def whatsapp_client_readiness(client: str):
    """Configuration status for one business; connection health is separate."""
    memory = make_memory(STATE_PATH)
    profile = memory.get_client_agent_profile(client)
    pricing = normalize_pricing(memory.get_client_pricing(client))
    number = profile.get("whatsapp_number") or (
        DEFAULT_INBOUND_WHATSAPP_NUMBER if client == DEFAULT_INBOUND_CLIENT_ID else "")
    return {"client": client,
            "knowledge": bool(memory.get_client_knowledge(client).strip()),
            "response_rules": bool(profile.get("tone") or profile.get("instructions")),
            "pricing_items": len(pricing["items"]),
            "quote_engine": "unit_price_plus_tax",
            "quote_mode": effective_quote_mode(client, profile),
            "response_mode": profile.get("response_mode") or "automatic",
            "number": number,
            "number_bound": bool(number)}


def _whatsapp_web_inbox_request(path: str, body: dict | None = None,
                                client: Optional[str] = None):
    from zero.whatsapp_web import bridge_request
    from zero.client_integrations import whatsapp_provider
    if not client or whatsapp_provider(client) != "web":
        raise HTTPException(status_code=409, detail="WhatsApp Web no está seleccionado")
    try:
        memory = make_memory(STATE_PATH)
        expected = memory.get_client_agent_profile(client).get("whatsapp_number") or (
            DEFAULT_INBOUND_WHATSAPP_NUMBER if client == DEFAULT_INBOUND_CLIENT_ID else "")
        status = bridge_request("/status", client_id=client)
        if not expected or status.get("state") != "ready" or status.get("account") != expected:
            raise HTTPException(status_code=409, detail="el número conectado no corresponde a esta empresa")
        return bridge_request(path, body, client_id=client)
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.get("/api/whatsapp/web/chats")
def whatsapp_web_chats(client: str):
    result = _whatsapp_web_inbox_request("/chats", client=client)
    memory = make_memory(STATE_PATH)
    for chat in result.get("chats") or []:
        chat["handoff"] = memory.get_whatsapp_handoff(client, chat.get("id") or "")
    return result


@app.get("/api/whatsapp/web/chats/{chat_id}/messages")
def whatsapp_web_messages(chat_id: str, limit: int = Query(50, ge=1, le=100),
                          client: str = Query(...)):
    result = _whatsapp_web_inbox_request(
        "/chats/" + urllib.parse.quote(chat_id, safe="") + "/messages?limit=" + str(limit),
        client=client,
    )
    result["handoff"] = make_memory(STATE_PATH).get_whatsapp_handoff(client, chat_id)
    return result


_WHATSAPP_CHAT_ID_RE = re.compile(r"[\w.+-]+@(?:c\.us|g\.us|lid)", re.ASCII)
_WHATSAPP_MESSAGE_ID_RE = re.compile(
    r"(?=.{1,200}\Z)(?:true|false)_[^_\s]+@[a-z.]+_[A-Za-z0-9]+(?:_\S+)?", re.ASCII)
_chat_photo_slots = asyncio.Semaphore(WHATSAPP_CHAT_PHOTO["concurrent"])


def _whatsapp_web_photo(client: str, chat_id: str, message_id: str):
    from zero.client_integrations import whatsapp_provider
    from zero.whatsapp_web import ChatPhotoError, bridge_request, read_chat_photo
    if whatsapp_provider(client) != "web":
        raise HTTPException(status_code=409, detail="WhatsApp Web no está seleccionado")
    expected = make_memory(STATE_PATH).get_client_agent_profile(client).get("whatsapp_number") or (
        DEFAULT_INBOUND_WHATSAPP_NUMBER if client == DEFAULT_INBOUND_CLIENT_ID else "")
    try:
        status = bridge_request("/status", client_id=client)
        if status.get("state") != "ready":
            raise HTTPException(status_code=503, detail="WhatsApp Web no está conectado")
        if not expected or status.get("account") != expected:
            raise HTTPException(status_code=409, detail="el número conectado no corresponde a esta empresa")
        return read_chat_photo(client, chat_id, message_id)
    except ChatPhotoError as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, ValueError, http.client.HTTPException) as exc:
        raise HTTPException(status_code=503, detail="Puente WhatsApp Web sin conexión") from exc


@app.get("/api/whatsapp/web/chats/{chat_id}/media")
async def whatsapp_web_media(chat_id: str, client: str = Query(...), message_id: str = ""):
    """Una foto del chat, leída de WhatsApp en el momento. No se guarda ni se registra."""
    if not _WHATSAPP_CHAT_ID_RE.fullmatch(chat_id) or not _WHATSAPP_MESSAGE_ID_RE.fullmatch(message_id):
        raise HTTPException(status_code=400, detail="Id de chat o de mensaje inválido")
    # Espera su turno aquí, sin ocupar un hilo: los hilos también atienden a los clientes.
    try:
        await asyncio.wait_for(_chat_photo_slots.acquire(), WHATSAPP_CHAT_PHOTO["queue_wait_s"])
    except asyncio.TimeoutError:
        raise HTTPException(status_code=503, detail="Hay muchas fotos cargando; intenta de nuevo")
    try:
        data, kind = await run_in_threadpool(_whatsapp_web_photo, client, chat_id, message_id)
    finally:
        _chat_photo_slots.release()
    return Response(data, media_type=kind, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


class WhatsAppHandoffBody(BaseModel):
    active: bool


@app.post("/api/whatsapp/web/chats/{chat_id}/handoff")
def whatsapp_web_handoff(chat_id: str, body: WhatsAppHandoffBody,
                         client: str = Query(...)):
    # The emergency stop must work even when the bridge is down or the chat is
    # older than its 200-chat list: it only writes this business's own pause
    # record, which the agent reads before every reply. No bridge round trip.
    if not _WHATSAPP_CHAT_ID_RE.fullmatch(chat_id):
        raise HTTPException(status_code=400, detail="id de chat de WhatsApp inválido")
    memory = make_memory(STATE_PATH)
    # A business may live only in the CRM; a false 404 here keeps the agent talking.
    if client not in memory.clients and client not in _crm().client_ids():
        raise HTTPException(status_code=404, detail="empresa no encontrada")
    if body.active:
        handoff = memory.set_whatsapp_handoff(client, chat_id, "El equipo tomó la conversación")
    else:
        memory.clear_whatsapp_handoff(client, chat_id)
        handoff = None
    memory.log("whatsapp_handoff_changed", client=client, chat=chat_id, active=body.active)
    memory.save()
    return {"client": client, "chat_id": chat_id, "handoff": handoff}


class WhatsAppWebReply(BaseModel):
    text: str


@app.post("/api/whatsapp/web/chats/{chat_id}/messages")
def whatsapp_web_reply(chat_id: str, body: WhatsAppWebReply,
                       client: str = Query(...)):
    text = body.text.strip()
    if not text or len(text) > 4096:
        raise HTTPException(status_code=400, detail="Escribe un mensaje de hasta 4096 caracteres")
    chats = _whatsapp_web_inbox_request("/chats", client=client).get("chats") or []
    if not any(chat.get("id") == chat_id for chat in chats):
        raise HTTPException(status_code=404, detail="chat no encontrado en este número")
    # A human replying owns the conversation until they explicitly restore the bot.
    memory = make_memory(STATE_PATH)
    memory.set_whatsapp_handoff(client, chat_id, "El equipo respondió manualmente")
    memory.save()
    result = _whatsapp_web_inbox_request(
        "/chats/" + urllib.parse.quote(chat_id, safe="") + "/messages", {"text": text},
        client=client,
    )
    # Solo un envío confirmado queda en el historial del agente. En un chat @lid
    # el id no es el teléfono: el puente devuelve el número real en "phone".
    contact = chat_id.split("@")[0] if chat_id.endswith("@c.us") else ""
    contact = contact or str(result.get("phone") or "")
    if result.get("confirmed", True) and contact.isdigit():
        try:
            crm = make_crm(CRM_PATH)
            rec = crm.find_by_contact(phone=contact, client_id=client)
            if rec:
                crm.log(client, rec["key"], "manual_reply", text[:140])
                crm.save()
                memory = make_memory(STATE_PATH)
                memory.add_turn(client, rec["key"], "agent", text)
                memory.save()
        except Exception:
            logging.exception("No se pudo registrar la respuesta manual en el CRM")
    return result


# --- Módulo de atención: lo que el agente no pudo resolver solo -------------
# Ver zero/attention.py. Solo el equipo lo ve (rutas /api/whatsapp: admin y
# cco; el operador no tiene WhatsApp). El cliente final solo recibe la
# respuesta, y solo cuando el equipo la envía desde aquí.

@app.get("/api/whatsapp/attention")
def whatsapp_attention(client: str, include_resolved: bool = False):
    from zero.attention import choice_options
    from zero.whatsapp_event_review import list_event_reviews
    memory = make_memory(STATE_PATH)
    items = memory.list_knowledge_gaps(client, incluir_resueltas=include_resolved)
    items += list_event_reviews(memory, client, include_resolved)
    abiertas = [i for i in items if i.get("estado") == "abierta"]
    from zero import linear
    return {"client": client, "items": items, "open": len(abiertas),
            "options": choice_options(), "linear": linear.configurado()}


class AttentionLinear(BaseModel):
    clave: str


def _linear_issue_text(client: str, item: dict) -> tuple:
    """Título y descripción para Linear. Sin teléfonos, chats ni nombres de contactos."""
    from zero.linear import enmascarar
    nombre = CLIENT_DISPLAY_NAMES.get(client, client)
    pedido = enmascarar(" ".join(str(item.get("pregunta", "")).split()))
    titulo = f"[{nombre}] {pedido}"
    if len(titulo) > LINEAR_TITLE_MAX_CHARS:
        titulo = titulo[:LINEAR_TITLE_MAX_CHARS - 1].rstrip() + "…"
    lineas = [f"**Pedido:** {pedido}", "", f"- Cliente: {nombre}",
              f"- **Clientes distintos que lo pidieron: {item.get('n_clientes', 1)}**",
              f"- Mensajes totales: {item.get('veces', 1)}",
              f"- Primera vez: {item.get('primera', '-')}",
              f"- Última vez: {item.get('ultima', '-')}"]
    if item.get("reason"):
        lineas.append(f"- Motivo: {enmascarar(item['reason'])}")
    return titulo, "\n".join(lineas)


_linear_lock = threading.Lock()   # un envío a la vez: doble clic u otro operador no duplican el issue


@app.post("/api/whatsapp/attention/linear")
def whatsapp_attention_linear(body: AttentionLinear, client: str = Query(...)):
    """Envía un pedido a Linear, o actualiza el issue si ya se había enviado."""
    from zero import linear
    if not linear.configurado():
        raise HTTPException(status_code=503, detail="Linear no está configurado: falta LINEAR_API_KEY")
    with _linear_lock:
        memory = make_memory(STATE_PATH)
        item = next((i for i in memory.list_knowledge_gaps(client, incluir_resueltas=True)
                     if i.get("clave") == body.clave), None)
        if not item:
            raise HTTPException(status_code=404, detail="Ese caso ya no existe")
        if item.get("tipo") != "pedido":
            raise HTTPException(status_code=409, detail="Solo los pedidos van a Linear")
        titulo, descripcion = _linear_issue_text(client, item)
        try:
            if item.get("linear_id"):
                issue = linear.actualizar_issue(item["linear_id"], descripcion)
                accion = "actualizado"
            else:
                issue = linear.crear_issue(titulo, descripcion)
                accion = "creado"
        except linear.LinearError as e:
            raise HTTPException(status_code=502, detail=str(e))
        # La llamada tarda: recargar sin caché para no pisar lo que el agente guardó mientras tanto.
        memory = make_memory(STATE_PATH, fresh=True)
        hueco = (memory.clients.get(client, {}).get("knowledge_gaps") or {}).get(body.clave)
        if hueco is not None:
            hueco.update(linear_id=issue["id"], linear_identifier=issue["identifier"],
                         linear_url=issue["url"], linear_enviado=datetime.now(timezone.utc).isoformat())
        else:
            logging.warning("Linear: el caso %s de %s desapareció tras crear %s (%s)",
                            body.clave, client, issue["identifier"], issue["url"])
        memory.log("linear_issue", client=client, clave=body.clave,
                   identifier=issue["identifier"], accion=accion)
        memory.save()
    out = {"ok": True, "accion": accion, "identifier": issue["identifier"], "url": issue["url"]}
    if hueco is None:
        out["huerfano"] = True
    return out


class AttentionAnswer(BaseModel):
    clave: str
    respuesta: str
    send: bool = True


@app.post("/api/whatsapp/attention/answer")
def whatsapp_attention_answer(body: AttentionAnswer, client: str = Query(...)):
    """«Enviar y enseñar»: la respuesta llega a quienes esperaban y queda aprendida.

    Un pedido (cotización de una persona) se envía solo a ese cliente y se
    cierra sin aprender: no debe repetirse a otro."""
    from zero.attention import check_answer, teach_answer
    memory = make_memory(STATE_PATH)
    item = next((i for i in memory.list_knowledge_gaps(client, incluir_resueltas=True)
                 if i.get("clave") == body.clave), None)
    if not item:
        raise HTTPException(status_code=404, detail="Ese caso ya no existe")
    texto = " ".join(body.respuesta.split())
    if not texto or len(texto) > 600:
        raise HTTPException(status_code=400, detail="Escribe una respuesta de hasta 600 caracteres")
    # Validar antes de enviar: si no se puede guardar, el cliente no recibe nada.
    error = check_answer(memory, client, body.clave, texto)
    if error:
        raise HTTPException(status_code=400, detail=error)
    esperando = item.get("esperando") or (
        [{"chat_id": item["chat_id"], "lead_key": item.get("lead_key", "")}]
        if item.get("chat_id") else [])
    if item.get("tipo") == "pedido":
        esperando = esperando[-1:]
    destinos = [e for e in esperando if str(e.get("chat_id", "")).endswith(("@c.us", "@lid"))]
    if body.send and esperando and not destinos:
        raise HTTPException(status_code=400, detail="Este caso no tiene un chat de WhatsApp para enviar")
    enviados = []
    for destino in destinos if body.send else []:
        _whatsapp_web_inbox_request(
            "/chats/" + urllib.parse.quote(destino["chat_id"], safe="") + "/messages",
            {"text": texto}, client=client)
        enviados.append(destino)
    # El envío tarda: recargar para no pisar lo que el agente guardó mientras tanto.
    memory = make_memory(STATE_PATH)
    error = teach_answer(memory, client, body.clave, texto)
    if error:
        raise HTTPException(status_code=400, detail=error)
    for destino in enviados:
        if destino.get("lead_key"):
            memory.add_turn(client, destino["lead_key"], "agent", texto)
    memory.log("attention_answered", client=client, clave=body.clave, sent=len(enviados))
    memory.save()
    return {"ok": True, "sent": bool(enviados), "sent_count": len(enviados),
            "learned": item.get("tipo") != "pedido",
            "chat_id": enviados[-1]["chat_id"] if enviados else None}


class AttentionAlias(BaseModel):
    clave: str
    opcion: str


@app.post("/api/whatsapp/attention/alias")
def whatsapp_attention_alias(body: AttentionAlias, client: str = Query(...)):
    """«Equivale a…»: la frase del cliente pasa a significar esa opción del flujo."""
    from zero.attention import teach_alias
    memory = make_memory(STATE_PATH)
    error = teach_alias(memory, client, body.clave, body.opcion)
    if error:
        raise HTTPException(status_code=400, detail=error)
    memory.log("attention_alias", client=client, clave=body.clave, opcion=body.opcion)
    memory.save()
    return {"ok": True}


class AttentionDismiss(BaseModel):
    clave: str


@app.post("/api/whatsapp/attention/dismiss")
def whatsapp_attention_dismiss(body: AttentionDismiss, client: str = Query(...)):
    from zero.whatsapp_event_review import PREFIX, dismiss_event_review
    memory = make_memory(STATE_PATH)
    if body.clave.startswith(PREFIX):
        if not dismiss_event_review(memory, client, body.clave):
            raise HTTPException(status_code=404, detail="Ese caso ya no existe")
        return {"ok": True}
    if not memory.dismiss_knowledge_gap(client, body.clave):
        raise HTTPException(status_code=404, detail="Ese caso ya no existe")
    memory.save()
    return {"ok": True}


@app.get("/api/webhooks/whatsapp")
def whatsapp_verify(mode: Optional[str] = Query(None, alias="hub.mode"),
                    token: Optional[str] = Query(None, alias="hub.verify_token"),
                    challenge: Optional[str] = Query(None, alias="hub.challenge")):
    """Meta webhook verification handshake — echoes the challenge if the token matches."""
    from zero.client_integrations import credentials, whatsapp_provider
    clients = make_memory(STATE_PATH).clients
    valid = any(whatsapp_provider(c) == "meta" and
                credentials(c, "whatsapp").get("WHATSAPP_VERIFY_TOKEN") == token
                for c in clients)
    if mode == "subscribe" and token and valid:
        return PlainTextResponse(challenge or "")
    raise HTTPException(status_code=403, detail="verificación fallida")


def _process_review_group_message(memory, message: dict, crm=None) -> dict:
    """La respuesta del dueño en el grupo de revisión: no es un cliente, no hay lead.
    PoolEdge sigue con su flujo propio; otro cliente pasa primero por el presupuesto
    genérico (zero/presupuestos.py) y, si el mensaje no es sobre uno de sus borradores,
    por el lector de siempre."""
    from zero.losetas_review import handle_review_message
    if message.get("factory"):
        from zero.losetas_daily_date import handle_reply
        from zero.losetas_transport import handle_factory_reply
        # Una misma respuesta puede traer la fecha del día y el flete (pregunta conjunta).
        date_taken = handle_reply(memory, message)
        out = handle_factory_reply(memory, message)
        return dict(out, daily_date=True) if date_taken else out
    if (message.get("client") or "") != "losetaschile":
        from zero import presupuestos
        out = presupuestos.handle_review_message(memory, message, crm)
        if out.get("presupuesto"):
            return out
    return handle_review_message(memory, message)


def _process_owner_message(memory, crm, message: dict) -> dict:
    """Pausa el chat por el plazo configurado y guarda el texto del equipo en el historial."""
    from zero.config import WHATSAPP_OWNER_PHONE_HANDOFF_REASON, owner_phone_handoff_enabled
    client = message.get("client") or ""
    if not owner_phone_handoff_enabled(client):
        return {"owner_message": True, "ignored": True}
    chat_id = message["chat_id"]
    current = memory.get_whatsapp_handoff(client, chat_id)
    if (not current or current.get("expires")
            or current.get("reason") == WHATSAPP_OWNER_PHONE_HANDOFF_REASON):
        # Cada mensaje del equipo renueva el plazo de la pausa (cuenta desde el último).
        memory.set_whatsapp_handoff(client, chat_id, WHATSAPP_OWNER_PHONE_HANDOFF_REASON)
    text = (message.get("text") or "").strip()
    stored = False
    rec = crm.find_by_contact(phone=message["phone"], client_id=client) if crm else None
    if rec and text and message.get("type") in ("", "chat"):
        same = " ".join(text.split())
        recent = [t for t in memory.get_conversation(client, rec["key"])[-8:]
                  if t.get("role") == "agent"]
        # La respuesta del panel ya quedó guardada; no se duplica.
        if not any(" ".join(str(t.get("text") or "").split()) == same for t in recent):
            memory.add_turn(client, rec["key"], "agent", text)
            stored = True
    memory.log("whatsapp_owner_message", client=client, chat=chat_id,
               lead=(rec or {}).get("key"), stored=stored)
    memory.save()
    return {"owner_message": True, "paused": True, "stored": stored}


def _pause_owner_chat_before_queue(memory, message: dict) -> bool:
    """Persist the takeover before the serial inbox worker can draft another reply."""
    from zero.config import WHATSAPP_OWNER_PHONE_HANDOFF_REASON, owner_phone_handoff_enabled
    client = message.get("client") or ""
    if not owner_phone_handoff_enabled(client):
        return False
    chat_id = str(message.get("chat_id") or "")
    if not chat_id:
        return False
    current = memory.get_whatsapp_handoff(client, chat_id)
    if (not current or current.get("expires")
            or current.get("reason") == WHATSAPP_OWNER_PHONE_HANDOFF_REASON):
        # Cada mensaje del equipo renueva el plazo de la pausa (cuenta desde el último).
        memory.set_whatsapp_handoff(client, chat_id, WHATSAPP_OWNER_PHONE_HANDOFF_REASON)
        memory.save()
    return True


def _process_inbound_messages(msgs: list) -> list:
    """El trabajo pesado de un mensaje entrante (match/crear lead, CONCIERGE,
    enviar la respuesta) — corre DESPUÉS de que el webhook ya respondió (ver
    BackgroundTasks en whatsapp_inbound de abajo).

    Por qué: con el motor real (Anthropic o modelo local) generar la respuesta
    puede tardar 15-20s+ (medido en vivo con qwen2.5:7b en CPU, 2026-07-22) —
    tiempo de sobra para que Meta reintente la entrega del webhook. La
    respuesta sale por una llamada aparte a la Graph API, después de confirmar
    la recepción del mensaje."""
    crm = make_crm(CRM_PATH)
    memory = make_memory(STATE_PATH)
    # Motor local a propósito — NO _agents_best (que prefiere la API paga). Ver
    # _agents_whatsapp y config.WHATSAPP_ENGINE.
    agents, _ = _agents_whatsapp()
    zero = Zero(agents, memory=memory, crm=crm, outbox=make_outbox())
    return [_process_review_group_message(memory, m, crm) if m.get("kind") == "review_group" else
            _process_owner_message(memory, crm, m) if m.get("kind") == "owner_message" else
            zero.handle_inbound(m["from"], m["text"], to_phone_id=m.get("to_phone_id"),
                                profile_name=m.get("profile_name"),
                                whatsapp_chat_id=m.get("chat_id"),
                                ad_id=m.get("ad_id"),
                                whatsapp_message_id=m.get("id"))
            for m in msgs]


@app.post("/api/webhooks/whatsapp")
async def whatsapp_inbound(req: Request, background_tasks: BackgroundTasks):
    """Receive inbound WhatsApp messages from Meta → match to lead → reply via
    CONCIERGE. Responde de inmediato (Meta espera confirmación rápida) y
    procesa cada mensaje en segundo plano — ver _process_inbound_messages."""
    from zero.whatsapp_inbound import drop_web_served, parse_inbound, verify_meta_signature
    from zero.client_integrations import credentials, whatsapp_provider
    raw = await req.body()
    memory = make_memory(STATE_PATH)
    clients = memory.clients
    signed = [c for c in clients if whatsapp_provider(c) == "meta" and
              verify_meta_signature(raw, req.headers.get("x-hub-signature-256"),
                                    credentials(c, "whatsapp").get("WHATSAPP_APP_SECRET") or "")]
    if not signed:
        raise HTTPException(status_code=403, detail="firma inválida — no viene de Meta")
    payload = json.loads(raw.decode("utf-8"))
    msgs = parse_inbound(payload)
    allowed = {credentials(c, "whatsapp").get("WHATSAPP_PHONE_ID") for c in signed}
    msgs = [m for m in msgs if m.get("to_phone_id") in allowed and m.get("to_phone_id")]
    web_numbers = {digits for c in clients if whatsapp_provider(c) == "web"
                   if (digits := "".join(ch for ch in str(
                       memory.get_client_agent_profile(c).get("whatsapp_number") or "")
                       if ch.isdigit()))}
    # Ese número lo atiende el puente Web; si el puente cae, Meta no es respaldo.
    kept = drop_web_served(msgs, web_numbers)
    if len(kept) < len(msgs):
        logging.getLogger("zero.api").info("whatsapp meta: %d copias de un número Web descartadas",
                                           len(msgs) - len(kept))
    if kept:
        background_tasks.add_task(_process_inbound_messages, kept)
    return {"received": len(kept), "ignored_web_copies": len(msgs) - len(kept)}


@app.post("/api/webhooks/whatsapp-web")
async def whatsapp_web_inbound(req: Request, background_tasks: BackgroundTasks):
    """Receive HMAC-signed messages from the loopback WhatsApp Web bridge."""
    from zero.whatsapp_web import _client_ports, claim_event, parse_message, verify_signature
    from zero.client_integrations import whatsapp_provider
    from zero.config import DEFAULT_INBOUND_CLIENT_ID, DEFAULT_INBOUND_WHATSAPP_NUMBER
    raw = await req.body()
    if not verify_signature(raw, req.headers.get("x-zero-signature")):
        raise HTTPException(status_code=403, detail="firma inválida")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="JSON inválido")
    memory = make_memory(STATE_PATH)
    is_review = isinstance(payload, dict) and payload.get("kind") == "review_group"
    is_owner = isinstance(payload, dict) and payload.get("kind") == "owner_message"
    message = parse_message(payload, memory.clients)
    if not message:
        if is_review or is_owner:
            return {"received": 0, "ignored": True}   # not ours to read; no error for the bridge
        raise HTTPException(status_code=400, detail="mensaje inválido")
    destination = message["to_phone_id"]
    ports = _client_ports()
    allowed = []
    for client in memory.clients:
        if whatsapp_provider(client) != "web":
            continue
        if client != DEFAULT_INBOUND_CLIENT_ID and client not in ports:
            continue
        assigned = memory.get_client_agent_profile(client).get("whatsapp_number") or (
            DEFAULT_INBOUND_WHATSAPP_NUMBER if client == DEFAULT_INBOUND_CLIENT_ID else "")
        if "".join(ch for ch in str(assigned) if ch.isdigit()) == destination:
            allowed.append(client)
    if len(allowed) != 1 or (is_review and allowed != [message["client"]]):
        raise HTTPException(status_code=409, detail="número Web no asignado de forma única")
    if is_owner:
        message["client"] = allowed[0]
        # owner_message events share the serial inbox worker with customer
        # messages. Persist the takeover synchronously so an in-flight draft
        # sees it before the event itself reaches the worker.
        _pause_owner_chat_before_queue(memory, message)
    if allowed[0] not in PLAN_WHATSAPP_CLIENTES:
        message["sin_prioridad"] = True   # la cola es una sola: PoolEdge no espera a los demás
    if not claim_event(message["id"], message):
        return {"received": 0, "duplicate": True}
    # Inbox worker will process it; do not also run in background task.
    return {"received": 1}


class Simulate(BaseModel):
    message: str
    client: str
    lead: Optional[dict] = None
    # Transcripción del chat de prueba (turnos previos, [{"role","text"}]) — la
    # mantiene el frontend; el servidor no guarda nada de un ensayo.
    history: Optional[list] = None
    vendor_id: Optional[str] = None   # probar una personalidad sin asignarla


_CONTACTO_PRUEBA = "panel:prueba"   # el chat de prueba cuenta como un contacto más


@app.post("/api/whatsapp/simulate")
def whatsapp_simulate(request: Request, body: Simulate):
    """Try the agent without WhatsApp: draft (don't send) a reply to a message, to
    evaluate how it answers business questions with the same local engine and
    prompt used for real inbound WhatsApp. No delivery or CRM writes.

    Un negocio con saldo lo paga de su saldo, igual que un chat real: el modelo es el mismo."""
    from zero import planes
    _require_client(request, body.client)   # el cliente viene en el cuerpo: auth_guard no lo ve
    memory = make_memory(STATE_PATH)
    if body.client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    prepago = planes.es_prepago(memory, body.client)
    if not prepago and (getattr(request.state, "auth", None) or {}).get("role") == "cliente":
        raise HTTPException(status_code=409, detail="Este negocio todavía no tiene conversaciones asignadas.")
    if prepago or _client_scope(request) is not None:
        # Un ensayo no puede costar más que un mensaje de WhatsApp: mismo largo, historial corto.
        body.message, body.vendor_id, body.lead = body.message[:4096], None, None
        body.history = [{"role": "lead" if t.get("role") == "lead" else "agent",
                         "text": str(t.get("text") or "")[:4096]}
                        for t in (body.history or [])[-20:] if isinstance(t, dict)]
    if prepago:
        motivo = planes.admitir_prepago(memory, body.client, _CONTACTO_PRUEBA)
        if motivo:
            raise HTTPException(status_code=409, detail=motivo)
    inicio, res = datetime.now(timezone.utc), {}
    vendor = memory.get_vendor(body.vendor_id) if body.vendor_id else None
    try:
        agents, mode = _agents_whatsapp()
        res = Zero(agents, memory=memory).converse_result(
            body.client, body.message, lead=body.lead or {},
            history=body.history, vendor=vendor)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"el agente falló: {e}")
    finally:
        if prepago and not res.get("reply"):
            planes.devolver_prepago(memory, body.client, _CONTACTO_PRUEBA, inicio)
    # `quote` viene solo si el mensaje pidió precios de ítems del catálogo: el
    # presupuesto se calculó en código (zero/quotes.py), no lo inventó el modelo.
    return {"reply": res.get("reply") or "", "mode": mode,
            "quote": res.get("quote")}


def _pipeline_agents(provider=None, source=None):
    """Fija el motor de esta búsqueda sin alterar la selección de otras operaciones."""
    if provider is None:
        return _agents_best(source=source)  # clientes anteriores de la API
    from zero.backends import AnthropicBackend, LocalBackend, OpenAIBackend

    required = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
                "qwen": "LOCAL_MODEL"}
    if provider == "anthropic" and not _anthropic_outside_whatsapp():
        raise HTTPException(status_code=503,
                            detail="La key de Anthropic está reservada para el agente de WhatsApp.")
    setting = required[provider]
    value = (os.environ.get(setting) or "").strip()
    if not value:
        raise HTTPException(status_code=503, detail=f"Configura {setting} para usar {provider} en esta búsqueda.")
    try:
        if provider == "openai":
            backend = OpenAIBackend(api_key=value, model=(os.environ.get("OPENAI_MODEL") or "").strip() or "gpt-4o-mini")
        elif provider == "anthropic":
            backend = AnthropicBackend(api_key=value)
        else:
            if not value.lower().startswith("qwen"):
                raise HTTPException(status_code=503, detail="El modelo local configurado no es Qwen. Configura LOCAL_MODEL con un modelo Qwen.")
            backend = LocalBackend(model=value, base_url=os.environ.get("LOCAL_MODEL_URL") or "http://localhost:11434/v1")
        return build_agents(backend=backend, mock=False, source=source), "live"
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=503, detail=f"No se pudo inicializar {provider}. Revisa su configuración en el servidor.") from None


class RunRequest(BaseModel):
    provider: Optional[Literal["openai", "anthropic", "qwen"]] = None
    client: str
    query: str
    tier: str = "GROWTH"
    count: int = 8
    icp: Optional[dict] = None   # perfil del cliente ideal (adaptación por cliente)
    # Por defecto False: deja el primer mensaje en borrador para revisar/editar
    # desde el dashboard (ver POST /api/leads/{key}/send) en vez de mandarlo
    # solo. Diego lo pidió así (2026-07-19) para controlar la calidad del
    # outbound mientras se prueba con leads reales; a futuro puede volver a
    # True para automatizarlo por completo, cliente por cliente.
    auto_send: bool = False


def _exigir_motor_real(mode: str) -> None:
    """Corta la corrida si el único cerebro disponible es el mock.

    PROSPECTOR en mock devuelve la fixture `_COMPANIES` (Andesoft, LogiSur, ...) y
    el pipeline la escribe al CRM como leads. El dashboard no distingue esos de los
    reales. `function_actions.run_job` ya se negaba a correr así en el camino
    autónomo; los botones del dashboard no, y esa era la puerta abierta."""
    if mode != "mock":
        return
    # Única puerta: la suite necesita ejercitar el pipeline completo sin red (el
    # principio mock-first de la casa). NO va en .env ni en start.sh ni en las
    # units de systemd — si algún día aparece ahí, el dashboard vuelve a poder
    # inventar leads, y ese es justamente el agujero que esto cierra.
    if (os.environ.get("ZERO_PIPELINE_MOCK_OK") or "").strip() == "1":
        return
    raise HTTPException(status_code=503, detail=(
        "No hay motor de IA disponible (ni modelo local ni ANTHROPIC_API_KEY). "
        "Correr así llenaría el CRM con empresas inventadas, así que no se corre. "
        "Revisa que Ollama esté arriba o configura una key."))


@app.post("/api/pipeline")
def run_pipeline(req: RunRequest):
    agents, mode = _pipeline_agents(req.provider, source=_discovery_source())
    _exigir_motor_real(mode)
    crm = make_crm(CRM_PATH)
    memory = make_memory(STATE_PATH)
    memory.register_client(req.client, req.tier)
    # El mejor cerebro disponible + discovery web real. Sin fallback silencioso a
    # mock: una entrega con leads inventados sería mentirle al cliente — si el
    # motor real falla a mitad de pipeline, el resultado lo dice ({"error": etapa}).
    zero = Zero(agents, memory=memory, crm=crm, outbox=make_outbox())
    try:
        out = zero.run_pipeline(req.client, req.tier, req.query, count=req.count, icp=req.icp,
                                auto_send=req.auto_send)
    except ValueError as e:   # e.g. unknown tier
        raise HTTPException(status_code=400, detail=str(e))
    out["mode"] = mode
    out["provider"] = req.provider
    return out


# --- la misma corrida, pero mirándola mientras pasa ---------------------------

# Ruta explícita: un backend antiguo devuelve 404 en vez de ignorar provider.
@app.post("/api/pipeline/start-selected")
@app.post("/api/pipeline/start")
def start_pipeline(req: RunRequest, tareas: BackgroundTasks, request: Request):
    """Arranca el pipeline en segundo plano y devuelve el id para seguirlo.

    `POST /api/pipeline` (el de arriba) sigue igual: abre la request, corre todo y
    responde al final. Sirve para un script, pero deja al dashboard con una pantalla
    quieta durante los minutos que de verdad tarda una corrida — no hay nada que
    consultar mientras tanto. Este devuelve al instante y el avance se lee por
    `GET /api/pipeline/progress`.

    No reemplaza al otro a propósito: el endpoint síncrono ya lo usa el frontend
    actual y romperlo para agregar una animación sería cambiar algo que funciona.
    """
    # Con alcance (operador): solo un cliente suyo Y que ya exista — nunca se
    # crea uno —, con el plan ya registrado (el tier del body se ignora). Va
    # primero: un 404 de cliente ajeno no puede depender del estado del motor.
    tier = req.tier
    scoped = _client_scope(request) is not None
    # Con alcance, el servidor nunca manda solo: el primer mensaje queda en
    # borrador para revisión, mande lo que mande el cliente HTTP.
    auto_send = req.auto_send and not scoped
    if scoped:
        _require_client(request, req.client)
        if req.client not in _all_client_ids():
            raise HTTPException(status_code=404, detail=_CLIENT_NOT_FOUND)
        tier = make_memory(STATE_PATH).clients.get(req.client, {}).get("tier")
        if tier not in TIERS:
            raise HTTPException(status_code=409, detail="el cliente no tiene un plan registrado")
    # La guardia va ANTES de crear la corrida: si no hay motor real, el usuario ve
    # el error al apretar el botón, no una corrida fantasma que falla en segundo plano.
    agents, mode = _pipeline_agents(req.provider, source=_discovery_source())
    _exigir_motor_real(mode)
    run_id = runs.crear(req.client, req.query, tier)

    def correr():
        crm = make_crm(CRM_PATH)
        memory = make_memory(STATE_PATH)
        if not scoped:
            memory.register_client(req.client, tier)
        zero = Zero(agents, memory=memory, crm=crm, outbox=make_outbox())

        def avisar(**datos):
            if "fase" in datos:
                runs.fase(run_id, datos["fase"])
                return
            empresa = datos.pop("empresa", None)
            etapa = datos.pop("etapa", None)
            if empresa and etapa:
                runs.anotar(run_id, empresa, etapa, **datos)

        try:
            out = zero.run_pipeline(req.client, tier, req.query, count=req.count,
                                    icp=req.icp, auto_send=auto_send,
                                    on_progress=avisar)
            out["mode"] = mode
            runs.terminar(run_id, resumen=out.get("summary"))
        except Exception as e:   # noqa: BLE001 — corre sin nadie mirando la excepción
            # Sin esto, un pipeline que revienta deja la corrida "corriendo" para
            # siempre y el dashboard girando un spinner que no termina nunca.
            runs.terminar(run_id, error=str(e))

    tareas.add_task(correr)
    return {"run": run_id, "cliente": req.client, "consulta": req.query, "provider": req.provider}


@app.get("/api/pipeline/progress")
def pipeline_progress(request: Request, run: str):
    """Qué empresa va en qué etapa, ahora mismo.

    Pensado para consultarse cada segundo mientras `estado == "corriendo"`. Trae
    `etapas` (el orden del vocabulario) para que el dashboard pinte la barra sin
    hardcodear los nombres que usa el backend.
    """
    datos = runs.progreso(run)
    scope = _client_scope(request)
    if datos is not None and scope is not None and datos["cliente"] not in scope:
        datos = None   # corrida ajena: indistinguible de una que no existe
    if datos is None:
        # También cae acá una corrida vieja que el anillo ya olvidó: para el
        # dashboard es lo mismo, no hay nada que mostrar.
        raise HTTPException(status_code=404, detail="esa corrida no existe o ya se olvidó")
    return datos


@app.get("/api/pipeline/runs")
def pipeline_runs(request: Request, limit: int = 10):
    """Las corridas que el proceso todavía recuerda — para reenganchar la pantalla
    después de un F5 sin tener que guardar el id en el navegador."""
    scope = _client_scope(request)
    if scope is None:
        return {"runs": runs.ultimas(limit)}
    # Se filtra ANTES de recortar: si no, corridas ajenas recientes le comerían el cupo.
    propias = [r for r in runs.ultimas(MAX_CORRIDAS_RECORDADAS) if r["cliente"] in scope]
    return {"runs": propias[:max(limit, 0)]}


@app.get("/api/avances")
def avances():
    """Decisiones y cambios de producto, versionados y visibles solo al admin."""
    try:
        entries = progress_log.list_entries()
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=503, detail=f"Registro de avances no disponible: {exc}") from exc
    return {"entries": entries}


# --- El ciclo autónomo, visible ------------------------------------------------
# El ciclo estuvo OCHO DÍAS sin ejecutar una tarea (2026-08-29 a 09-05) y nadie se
# enteró: abortaba, la cola crecía sola y la única forma de saberlo era `journalctl`,
# que —como admite scripts/sincronizar-workspaces.sh— no lo lee nadie. El aviso por
# WhatsApp (904b787) es un empujón puntual; esto responde la otra pregunta, la que un
# aviso no contesta: "¿qué hizo el ciclo esta semana?".
#
# Solo LEE. tareas.json es dato local y vivo: acá no hay POST, ni cancelar ni reencolar.
#
# Sin entrada en _ROLE_ALLOWED a propósito: una ruta que no aparece ahí ya es admin-only
# por el fail-closed del auth_guard, igual que /api/funciones/*. Esto NO es /api/public/*.

# El historial vive en la rama `audit/diaria`, no en main. Se lee con plumbing de solo
# lectura (ls-tree + show): jamás un checkout, porque dia.sh corre tandas sobre este
# mismo working tree y cambiarle la rama es exactamente lo que commitear-auditoria.sh
# explica que no se debe hacer. La rama es configurable SOLO para poder probar el caso
# "no existe" sin tocar la real.
CICLO_RAMA_SALUD = os.environ.get("CICLO_RAMA_SALUD") or "audit/diaria"
CICLO_DIR_INFORMES = "docs/auditoria"
CICLO_MAX_DIAS = 90          # tope duro: nunca se barre la rama entera
CICLO_GIT_TIMEOUT = 10.0     # una request no se puede quedar colgada esperando a git

# Un informe de un día pasado ya no cambia: se cachea por el sha del blob, así que si
# alguien lo reescribe, el sha cambia y la caché no miente.
_informes_cache: dict = {}


def _git_lectura(*args: str):
    """(salida, error). Nunca lanza: si git falla, el endpoint degrada a lista vacía
    con un motivo legible en vez de tirar un 500."""
    try:
        r = subprocess.run(["git", *args],
                           cwd=os.path.dirname(os.path.abspath(__file__)),
                           capture_output=True, text=True, timeout=CICLO_GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as e:
        return "", f"no se pudo consultar git ({e})"
    if r.returncode != 0:
        primera = (r.stderr or "").strip().splitlines()
        return "", primera[0] if primera else "git falló sin decir por qué"
    return r.stdout, ""


def _informes_de_salud(dias: int):
    """(informes, motivo). Los últimos `dias` informes archivados, del más nuevo al más
    viejo. `motivo` no vacío significa que no se pudo leer el historial."""
    salida, error = _git_lectura("ls-tree", CICLO_RAMA_SALUD, f"{CICLO_DIR_INFORMES}/")
    if error:
        return [], f"no se pudo leer la rama {CICLO_RAMA_SALUD}: {error}"
    filas = []
    for linea in salida.splitlines():
        try:
            meta, ruta = linea.split("\t", 1)
            sha = meta.split()[2]
        except (ValueError, IndexError):
            continue
        if not ruta.endswith(".json"):
            continue
        filas.append((os.path.basename(ruta)[:-len(".json")], sha, ruta))
    if not filas:
        return [], f"la rama {CICLO_RAMA_SALUD} todavía no tiene informes"

    filas.sort(reverse=True)                      # el más nuevo primero
    informes = []
    for fecha, sha, ruta in filas[:dias]:
        if sha in _informes_cache:
            informes.append(_informes_cache[sha])
            continue
        crudo, error = _git_lectura("show", f"{CICLO_RAMA_SALUD}:{ruta}")
        if error:
            continue
        try:
            d = json.loads(crudo)
        except json.JSONDecodeError:
            continue                              # un informe corrupto no tumba al resto
        hallazgos = d.get("hallazgos") or []
        altos = [h for h in hallazgos if h.get("gravedad") == "alta"]
        fila = {
            "fecha": fecha,
            "cuando": d.get("cuando"),
            "hallazgos": len(hallazgos),
            "altos": len(altos),
            "checks": [{"check": c.get("check"), "hallazgos": c.get("hallazgos"),
                        "estado": c.get("estado"), "motivo": c.get("motivo")}
                       for c in (d.get("checks") or []) if isinstance(c, dict)],
            "altos_detalle": [{"check": h.get("check"), "detalle": h.get("detalle"),
                               "evidencia": h.get("evidencia")} for h in altos],
        }
        _informes_cache[sha] = fila
        informes.append(fila)
    return informes, ""


def _auditoria_de_hoy():
    """El informe mecánico del día en curso (auditoria.json, gitignorado), resumido: la
    respuesta del ciclo no es lugar para volcar el informe entero."""
    try:
        d = json.loads(Path("auditoria.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    hallazgos = d.get("hallazgos") or []
    return {
        "cuando": d.get("cuando"),
        "hallazgos": len(hallazgos),
        "altos": sum(1 for h in hallazgos if h.get("gravedad") == "alta"),
        "checks": [{"check": c.get("check"), "hallazgos": c.get("hallazgos")}
                   for c in (d.get("checks") or []) if isinstance(c, dict)],
    }


@app.get("/api/ciclo/estado")
def ciclo_estado(tareas: int = 40, eventos: int = 20):
    """Qué hay en la cola, en qué quedó cada tarea y qué agentes corrieron.

    Es lo que el dashboard refresca solo. El historial de cada tarea viaja completo
    ({ts, estado, detalle}): es lo que permite ver que una tarea se intentó dos veces y
    por qué la bajó el juez, sin abrir tareas.json a mano.
    """
    limite_tareas = max(1, min(int(tareas), 200))
    limite_eventos = max(0, min(int(eventos), 200))
    return {
        "generado": time.time(),
        "cola": tasks.resumen(),
        "tareas": tasks.listar()[:limite_tareas],
        "telemetria": {
            "resumen": telemetry.resumen(),
            "eventos": telemetry.eventos(limit=limite_eventos),
        },
        "auditoria_hoy": _auditoria_de_hoy(),
    }


@app.get("/api/ciclo/salud")
def ciclo_salud(dias: int = 14):
    """El historial de salud: un informe por día, leído de la rama `audit/diaria`.

    Separado de /estado porque cambia una vez al día — releer git en cada refresco de la
    cola sería pagar un sub-proceso por segundo para datos que no se mueven.

    Si la rama no existe o git falla, responde 200 con lista vacía y el motivo: un
    historial ausente no es un error del servidor, y un 500 acá dejaría al dashboard sin
    poder mostrar el resto de la pantalla.
    """
    pedidos = max(1, min(int(dias), CICLO_MAX_DIAS))
    informes, motivo = _informes_de_salud(pedidos)
    return {
        "rama": CICLO_RAMA_SALUD,
        "dias": pedidos,
        "disponible": not motivo,
        "motivo": motivo,
        "informes": informes,
    }


class FollowupsRun(BaseModel):
    client: str
    as_of: Optional[str] = None   # solo para tests/depuración — simula "ahora"
    # Por defecto False, mismo criterio que /api/pipeline: cada seguimiento
    # queda en borrador para revisar (ver LeadModal) en vez de mandarse solo.
    auto_send: bool = False


@app.post("/api/followups")
def run_followups_endpoint(req: FollowupsRun):
    """Antes esto solo se podía correr por consola (`main.py --action
    followups`) — sin esto, el modo revisión que agregamos a TRACKER no tenía
    forma de dispararse desde el dashboard. Nota: sigue siendo un disparo
    manual, no hay todavía una corrida programada/automática."""
    crm = make_crm(CRM_PATH)
    memory = make_memory(STATE_PATH)
    agents, mode = _agents_best()
    zero = Zero(agents, memory=memory, crm=crm, outbox=make_outbox())
    out = zero.run_followups(req.client, as_of=req.as_of, auto_send=req.auto_send)
    out["mode"] = mode
    return out


# --- sales pitch (offer the service by email, demo included) ------------------
class PitchCompose(BaseModel):
    name: Optional[str] = None
    company: Optional[str] = None


@app.post("/api/pitch/compose")
def pitch_compose(body: PitchCompose):
    """Generate an editable sales pitch (subject + body) with a demo sample."""
    from zero.sales import compose_pitch
    return compose_pitch(name=body.name, company=body.company)


class PitchGen(BaseModel):
    name: Optional[str] = None
    company: Optional[str] = None
    notes: Optional[str] = None


@app.post("/api/pitch/generate")
def pitch_generate(body: PitchGen):
    """Genera un pitch con IA (creativo, distinto cada vez). Mock varía; con modelo
    (Anthropic o local) es de verdad creativo."""
    res, mode = _agent_op(lambda z: z.write_pitch({"name": body.name, "company": body.company}, body.notes or ""))
    return {"subject": res.get("subject", ""), "body": res.get("body", ""), "mode": mode}


class PitchSend(BaseModel):
    client: str
    to: str
    subject: str
    body: str


@app.post("/api/pitch/send")
def pitch_send(body: PitchSend):
    """Send the (possibly edited) pitch to a prospect via SMTP."""
    from zero.client_integrations import configured, credentials
    memory = make_memory(STATE_PATH)
    if body.client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    if not configured(body.client, "email"):
        raise HTTPException(status_code=400, detail="Configura el SMTP propio de este negocio.")
    from zero.channels import EmailSender
    try:
        res = EmailSender(credentials(body.client, "email")).send({"channel": "email", "to": body.to.strip(),
                                  "subject": body.subject, "body": body.body})
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"SMTP falló: {e}")
    if res["status"] != "sent":
        raise HTTPException(status_code=400, detail=res.get("error") or "no se pudo enviar")
    used = memory.clients[body.client].setdefault("used_emails", [])
    if body.to.strip() not in used:
        used.append(body.to.strip())
    memory.save()
    return res


@app.get("/api/emails")
def used_emails(client: str):
    """Correos ya contactados — para sugerir/autocompletar al escribir."""
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    return {"emails": sorted(memory.clients[client].get("used_emails", []))}


class TestEmail(BaseModel):
    client: str
    to: str


@app.post("/api/test-email")
def test_email(body: TestEmail):
    """Send one real test email so you can verify SMTP against your own inbox.

    Works regardless of OUTBOX_LIVE (it's a deliberate test), but needs SMTP set.
    """
    from zero.client_integrations import configured, credentials
    if body.client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    if not configured(body.client, "email"):
        raise HTTPException(status_code=400, detail="Configura primero el SMTP de este negocio.")
    from zero.channels import EmailSender
    try:
        res = EmailSender(credentials(body.client, "email")).send({
            "channel": "email", "to": body.to.strip(),
            "subject": "Prueba de ASXUM ✅",
            "body": "Si lees esto, tu envío por email quedó funcionando. — ASXUM",
        })
    except Exception as e:   # SMTP auth/connection errors → readable message
        raise HTTPException(status_code=400, detail=f"SMTP falló: {e}")
    if res["status"] != "sent":
        raise HTTPException(status_code=400, detail=res.get("error") or "no se pudo enviar")
    return res


@app.get("/api/icp")
def get_icp(request: Request, client: str):
    """The client's saved ICP, so the dashboard can show and edit it (not write-only)."""
    _require_client(request, client)
    memory = make_memory(STATE_PATH)
    return {"client": client, "icp": normalize_icp(memory.get_client_icp(client))}


class IcpBody(BaseModel):
    icp: dict


@app.post("/api/icp")
def set_icp(request: Request, client: str, body: IcpBody):
    """Guardar el ICP desde el dashboard sin tener que correr un pipeline."""
    _require_client(request, client)
    if _client_scope(request) is not None and client not in _all_client_ids():
        raise HTTPException(status_code=404, detail=_CLIENT_NOT_FOUND)   # nunca crea uno
    memory = make_memory(STATE_PATH)
    memory.set_client_icp(client, normalize_icp(body.icp))
    memory.save()
    return {"client": client, "icp": memory.get_client_icp(client)}


# --- agentes WhatsApp (vendedores) + base de conocimiento ----------------------
# El backend de la sección "Agentes" del dashboard: elegir/crear una personalidad,
# asignarla a un cliente (el "deploy") y cargarle la ficha de la empresa.

@app.get("/api/vendors")
def list_vendors():
    """Catálogo de personalidades (Fernanda, Stéfano, ...), con cuántos clientes
    tiene asignados cada una (clients_count) — presentación, no cambia el
    registro guardado."""
    memory = make_memory(STATE_PATH)
    vendors = []
    for v in memory.list_vendors():
        visible = dict(v, clients_count=clients_count_for(v["id"], memory))
        if visible.get("id") == DEFAULT_VENDOR_ID and visible.get("phone") == "+56 9 1111 1111":
            visible["phone"] = "+56 9 6453 7891"
        elif visible.get("phone") == "+56 9 2222 2222":
            visible["phone"] = ""
        vendors.append(visible)
    return {"vendors": vendors, "default": DEFAULT_VENDOR_ID}


class VendorBody(BaseModel):
    id: Optional[str] = None      # si falta, se deriva del nombre
    name: str
    tone: Optional[str] = None
    photo: Optional[str] = None
    phone: Optional[str] = None
    whatsapp_phone_id: Optional[str] = None


@app.post("/api/vendors")
def upsert_vendor(body: VendorBody):
    """Crear o editar una personalidad. Solo pisa los campos enviados."""
    memory = make_memory(STATE_PATH)
    vid = "".join(ch for ch in (body.id or body.name).strip().lower() if ch.isalnum())
    if not vid:
        raise HTTPException(status_code=400, detail="el vendedor necesita un nombre")
    vendor = dict(memory.get_vendor(vid) or {})
    vendor["id"] = vid
    for field in ("name", "tone", "photo", "phone", "whatsapp_phone_id"):
        value = getattr(body, field)
        if value is not None:
            vendor[field] = value
    memory.upsert_vendor(vendor)
    memory.save()
    return {"vendor": vendor}


@app.get("/api/vendor")
def client_vendor(client: str):
    """El vendedor asignado a este cliente (o el por defecto)."""
    memory = make_memory(STATE_PATH)
    vid = memory.get_client_vendor(client)
    return {"client": client, "vendor": memory.get_vendor(vid) or {}}


class AgentProfileBody(BaseModel):
    tone: str = ""
    instructions: str = ""
    whatsapp_number: str = ""
    quote_mode: Optional[Literal["precios", "manual", "automatic"]] = None
    response_mode: Literal["manual", "automatic"] = "manual"
    # Derivación a una persona (2026-12-19). None = no se envió: se conserva lo guardado, para
    # que un dashboard que aún no muestra estos campos no los borre al guardar el perfil.
    derivacion_whatsapp_dueno: Optional[str] = None
    derivacion_pausa_horas: Optional[float] = None


@app.get("/api/agent-profile")
def get_agent_profile(client: str):
    memory = make_memory(STATE_PATH)
    profile = memory.get_client_agent_profile(client)
    return {"client": client, "profile": profile,
            "quote_mode_efectivo": effective_quote_mode(client, profile)}


@app.post("/api/agent-profile")
def set_agent_profile(client: str, body: AgentProfileBody):
    memory = make_memory(STATE_PATH)
    if hasattr(memory, "reload"):
        memory.reload()   # no pisar lo que otro proceso guardó desde que se leyó
    number = "".join(c for c in body.whatsapp_number if c.isdigit())
    if body.whatsapp_number.strip() and not 8 <= len(number) <= 15:
        raise HTTPException(status_code=400, detail="el número de WhatsApp debe tener 8 a 15 dígitos")
    if number:
        if client != DEFAULT_INBOUND_CLIENT_ID and number == DEFAULT_INBOUND_WHATSAPP_NUMBER:
            raise HTTPException(status_code=409, detail=f"este número ya recibe los mensajes de {DEFAULT_INBOUND_CLIENT_ID}")
        for other in memory.clients:
            if other != client and "".join(c for c in str(memory.get_client_agent_profile(other).get("whatsapp_number") or "")
                                          if c.isdigit()) == number:
                raise HTTPException(status_code=409, detail=f"el número ya está asociado a {other}")
    previo = memory.get_client_agent_profile(client)
    dueno = (previo.get("derivacion_whatsapp_dueno") or "" if body.derivacion_whatsapp_dueno is None
             else "".join(c for c in body.derivacion_whatsapp_dueno if c.isdigit()))
    from zero.config import DERIVACION_PAUSA_MAX_HORAS, WHATSAPP_DIGITOS_MAX, WHATSAPP_DIGITOS_MIN
    if (body.derivacion_whatsapp_dueno or "").strip() and \
            not WHATSAPP_DIGITOS_MIN <= len(dueno) <= WHATSAPP_DIGITOS_MAX:
        raise HTTPException(status_code=400, detail=(f"el WhatsApp del dueño debe tener {WHATSAPP_DIGITOS_MIN} "
                                                     f"a {WHATSAPP_DIGITOS_MAX} dígitos, con código de país"))
    pausa = previo.get("derivacion_pausa_horas") if body.derivacion_pausa_horas is None \
        else body.derivacion_pausa_horas
    if pausa is not None and (isinstance(pausa, bool) or not isinstance(pausa, (int, float))
                              or not 0 <= pausa <= DERIVACION_PAUSA_MAX_HORAS):
        if body.derivacion_pausa_horas is None:
            pausa = None          # un valor viejo inválido se descarta (vuelve el default)
        else:
            raise HTTPException(status_code=400, detail=(
                f"la pausa de derivación debe ir de 0 a {DERIVACION_PAUSA_MAX_HORAS} horas"))
    # Un cliente sin `quote_mode` guardado que manda el modo por defecto lo deja sin guardar:
    # así un cambio futuro del default sigue aplicándole (el dashboard solo muestra el efectivo).
    modo = body.quote_mode or default_quote_mode(client)
    sin_modo = not previo.get("quote_mode") and modo == default_quote_mode(client)
    profile = {"tone": body.tone.strip()[:300],
               "instructions": body.instructions.strip()[:1200],
               "whatsapp_number": number,
               **({} if sin_modo else {"quote_mode": modo}),
               "response_mode": body.response_mode,
               "offer_flow": client == "zeroai",
               **({"derivacion_whatsapp_dueno": dueno} if dueno else {}),
               **({"derivacion_pausa_horas": pausa} if pausa is not None else {})}
    # El plan (precio y cupos) no se edita desde aquí: lo cambia POST /api/whatsapp-plan, que
    # ningún rol de contenido tiene. Este endpoint solo lo conserva al guardar el perfil.
    previous = memory.get_client_agent_profile(client)
    profile.update({k: previous[k] for k in ("plan", "plan_override") if previous.get(k)})
    paused = _switch_response_mode(memory, client, body.response_mode)
    memory.set_client_agent_profile(client, profile)
    memory.save()
    return {"client": client, "profile": profile, "paused_chats": len(paused)}


@app.get("/api/whatsapp-plan")
def get_whatsapp_plan(client: str):
    """Plan del agente de WhatsApp del cliente y su consumo del mes (solo lectura)."""
    from zero import planes
    return planes.estado(make_memory(STATE_PATH), client)


class WhatsappPlanBody(BaseModel):
    plan: Literal["pymes", "esencial", "ventas", "a_medida"]
    # Solo a_medida: cupo_conversaciones, cupo_respuestas, tope_diario_usd (null = sin límite).
    plan_override: Dict[str, Optional[float]] = {}


@app.post("/api/whatsapp-plan")
def set_whatsapp_plan(client: str, body: WhatsappPlanBody):
    """Asigna el plan del agente de WhatsApp. Sin permiso para roles de contenido (fail-closed)."""
    from zero import planes
    from zero.config import PLAN_WHATSAPP_CAMPOS_OVERRIDE, PLAN_WHATSAPP_CLIENTES
    if client in PLAN_WHATSAPP_CLIENTES:
        raise HTTPException(status_code=409, detail="el plan de este cliente está fijado en config.py")
    override = body.plan_override
    if override and body.plan != "a_medida":
        raise HTTPException(status_code=400, detail="plan_override solo aplica al plan a_medida")
    if (set(override) - set(PLAN_WHATSAPP_CAMPOS_OVERRIDE)
            or any(v is not None and not (math.isfinite(v) and v >= 0) for v in override.values())):
        raise HTTPException(status_code=400, detail="plan_override inválido: "
                            f"claves {list(PLAN_WHATSAPP_CAMPOS_OVERRIDE)}, valores >= 0")
    memory = make_memory(STATE_PATH)
    if hasattr(memory, "reload"):
        memory.reload()
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    profile = dict(memory.get_client_agent_profile(client))
    profile["plan"] = body.plan
    profile.pop("plan_override", None)
    if override:
        profile["plan_override"] = override
    memory.set_client_agent_profile(client, profile)
    memory.save()
    return planes.estado(memory, client)


def _switch_response_mode(memory, client: str, mode: str) -> list:
    """Aplica el cambio de modo sin guardar. Manual → automático pausa los chats del
    período manual (si el puente falla, levanta y no cambia nada). Pasar a manual
    nunca depende del puente: es el freno de emergencia."""
    previous = memory.get_client_agent_profile(client).get("response_mode") or "automatic"
    paused = _pause_chats_on_activation(memory, client) if (
        previous == "manual" and mode == "automatic") else []
    state = memory.clients.setdefault(client, {})
    if mode == "manual" and previous != "manual":
        state["manual_since"] = datetime.now(timezone.utc).isoformat()
    elif mode == "automatic":
        state.pop("manual_since", None)
    return paused


class ResponseModeBody(BaseModel):
    response_mode: Literal["manual", "automatic"]


@app.post("/api/whatsapp/response-mode")
def set_whatsapp_response_mode(client: str, body: ResponseModeBody):
    """Interruptor maestro del agente de WhatsApp: cambia solo el modo y deja intactos
    el tono, las reglas, el número y el modo de presupuesto."""
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="empresa no encontrada")
    paused = _switch_response_mode(memory, client, body.response_mode)
    profile = dict(memory.get_client_agent_profile(client))
    profile["response_mode"] = body.response_mode
    memory.set_client_agent_profile(client, profile)
    memory.log("whatsapp_response_mode", client=client, mode=body.response_mode, paused=len(paused))
    memory.save()
    return {"client": client, "response_mode": body.response_mode, "paused_chats": len(paused)}


def _pause_chats_on_activation(memory, client: str) -> list:
    """Manual → automático: pausa sin vencimiento los chats con actividad del período manual.

    Lo que el equipo escribió desde el teléfono antes de que el puente lo reenviara no está
    en el historial; el agente no retoma esos chats a ciegas. Sin la lista del puente no se
    activa (503/409): es mejor seguir en manual que retomar un chat atendido a mano."""
    from zero.client_integrations import whatsapp_provider
    from zero.config import WHATSAPP_ACTIVATION_PAUSE_DAYS, WHATSAPP_ACTIVATION_PAUSE_REASON
    from zero.whatsapp_web import chats_to_pause_on_activation
    if whatsapp_provider(client) != "web":
        return []
    since = datetime.now(timezone.utc) - timedelta(days=WHATSAPP_ACTIVATION_PAUSE_DAYS)
    try:
        manual_since = datetime.fromisoformat(memory.clients.get(client, {}).get("manual_since") or "")
        since = max(since, manual_since)
    except (TypeError, ValueError):
        pass
    chats = _whatsapp_web_inbox_request("/chats", client=client).get("chats") or []
    paused = []
    for chat_id in chats_to_pause_on_activation(chats, since.timestamp()):
        if not memory.get_whatsapp_handoff(client, chat_id):
            memory.set_whatsapp_handoff(client, chat_id, WHATSAPP_ACTIVATION_PAUSE_REASON)
            paused.append(chat_id)
    memory.log("whatsapp_activation_pause", client=client, paused=len(paused))
    return paused


class AssignVendor(BaseModel):
    vendor_id: str


@app.post("/api/vendor")
def assign_vendor(client: str, body: AssignVendor):
    """El "deploy": desde ahora este cliente es atendido por esa personalidad."""
    memory = make_memory(STATE_PATH)
    vendor = memory.get_vendor(body.vendor_id.strip().lower())
    if not vendor:
        raise HTTPException(status_code=404, detail="ese vendedor no existe")
    memory.set_client_vendor(client, vendor["id"])
    memory.save()
    return {"client": client, "vendor": vendor}


@app.get("/api/knowledge")
def get_knowledge(client: str):
    """La ficha de la empresa (texto libre) que alimenta al agente, y en qué
    versión está: sin ese número, quien edita no sabe si está mirando lo mismo
    que respondió el último ensayo del chat de prueba."""
    memory = make_memory(STATE_PATH)
    return {"client": client,
            "knowledge": memory.get_client_knowledge(client),
            "version": memory.get_client_knowledge_version(client),
            "versions": len(memory.list_client_knowledge_versions(client))}


class KnowledgeBody(BaseModel):
    knowledge: str
    motivo: Optional[str] = None      # "por qué este cambio" — se ve en el historial


@app.post("/api/knowledge")
def set_knowledge(client: str, body: KnowledgeBody):
    """Guardar la ficha: qué vende, precios, horarios, tono, políticas... Un
    trabajador la pega tal cual; no necesita saber de IA.

    Guardar NO sobrescribe: cada POST crea una versión nueva y la deja vigente.
    Se cambia la ficha para arreglar una respuesta y se rompen otras tres — sin
    historial, esa tarde de ajustes no tiene a dónde volver.
    """
    memory = make_memory(STATE_PATH)
    entrada = memory.set_client_knowledge(client, body.knowledge, motivo=body.motivo or "")
    memory.save()
    return {"client": client, "saved": True, "chars": entrada["chars"],
            "version": entrada["version"]}


@app.get("/api/knowledge/versions")
def knowledge_versions(client: str, version: Optional[int] = None):
    """El historial de la ficha, de la más nueva a la más vieja.

    Con `version=N` devuelve ESA versión con su texto completo; sin él, la lista
    con metadatos y un vistazo de cada una. La lista no trae los textos enteros a
    propósito: son fichas de miles de caracteres y el dashboard solo necesita
    saber qué hay antes de pedir una.
    """
    memory = make_memory(STATE_PATH)
    if version is not None:
        entrada = memory.get_client_knowledge_version_entry(client, version)
        if entrada is None:
            raise HTTPException(status_code=404, detail=f"no existe la versión {version}")
        return {"client": client, "version": entrada,
                "current": memory.get_client_knowledge_version(client)}
    actual = memory.get_client_knowledge_version(client)
    versiones = [{"version": v["version"], "chars": v.get("chars", 0),
                  "guardada": v.get("guardada"), "motivo": v.get("motivo") or "",
                  "vigente": v["version"] == actual,
                  "preview": (v.get("knowledge") or "")[:160]}
                 for v in memory.list_client_knowledge_versions(client)]
    return {"client": client, "current": actual, "versions": versiones}


@app.post("/api/knowledge/rollback")
def knowledge_rollback(client: str, version: int):
    """Vuelve a una versión anterior de la ficha.

    La restauración queda como versión NUEVA: el intento que se está dejando no
    se borra, porque saber qué se probó y no funcionó es justamente lo que evita
    volver a probarlo la semana que viene.
    """
    memory = make_memory(STATE_PATH)
    entrada = memory.rollback_client_knowledge(client, version)
    if entrada is None:
        raise HTTPException(status_code=404, detail=f"no existe la versión {version}")
    memory.save()
    return {"client": client, "restored_from": version, "version": entrada["version"],
            "chars": entrada["chars"], "knowledge": entrada["knowledge"]}


# --- onboarding por archivo (la lógica vive en zero/onboarding.py) --------------
# JSON + base64 a propósito: UploadFile exige python-multipart y el núcleo es
# solo stdlib. Política (techos, columnas, clientes bloqueados) en config.py.

def _onboarding_http(e: "onboarding.OnboardingError") -> HTTPException:
    return HTTPException(status_code=e.status, detail=e.motivo)


@app.get("/api/onboarding/template")
def onboarding_template(kind: str):
    """La plantilla CSV (solo encabezados) que la empresa completa."""
    try:
        body = onboarding.template_csv(kind)
    except onboarding.OnboardingError as e:
        raise _onboarding_http(e)
    return PlainTextResponse(body, media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="plantilla-{kind}.csv"'})


class OnboardingPreviewBody(BaseModel):
    kind: str
    filename: str = ""
    content_base64: str


@app.post("/api/onboarding/preview")
def onboarding_preview(request: Request, client: str, body: OnboardingPreviewBody):
    """Lee el archivo y muestra qué quedaría, sin escribir nada. El token solo
    sale si TODAS las filas son válidas: aplicar media lista borraría precios."""
    _require_client(request, client)
    # Techo antes de decodificar: el base64 de un archivo enorme ya es enorme.
    if len(body.content_base64) > (ONBOARDING_MAX_BYTES * 4) // 3 + 8:
        raise HTTPException(413, detail=f"el archivo supera {ONBOARDING_MAX_BYTES // 1024} KB")
    try:
        content = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(400, detail="content_base64 no es base64 válido")
    if len(content) > ONBOARDING_MAX_BYTES:
        raise HTTPException(413, detail=f"el archivo supera {ONBOARDING_MAX_BYTES // 1024} KB")
    memory = make_memory(STATE_PATH)
    try:
        result = onboarding.preview(body.kind, body.filename, content,
                                    memory.get_client_knowledge(client),
                                    memory.get_client_pricing(client))
    except onboarding.OnboardingError as e:
        raise _onboarding_http(e)
    token = None
    if result["rows"] and not result["errors"]:
        token = onboarding.PREVIEWS.put({"client": client, "kind": body.kind,
                                         "filename": body.filename, "rows": result["rows"]})
    return {"client": client, "kind": body.kind, **result, "token": token}


class OnboardingApplyBody(BaseModel):
    token: str
    motivo: str = ""


_onboarding_apply_lock = threading.Lock()


@app.post("/api/onboarding/apply")
def onboarding_apply(request: Request, client: str, body: OnboardingApplyBody):
    """Aplica la vista previa de ese token: regenera SOLO su sección de la ficha
    (versión nueva, sirve el rollback de siempre) y, si es catálogo, la lista
    de precios."""
    _require_client(request, client)
    if client in ONBOARDING_LOCKED_CLIENTS:
        raise HTTPException(409, detail=("este cliente tiene un agente afinado a mano; "
                                         "la importación no puede pisar sus datos"))
    if client not in _all_client_ids():
        raise HTTPException(404, detail=_CLIENT_NOT_FOUND)
    with _onboarding_apply_lock:
        try:
            payload = onboarding.PREVIEWS.get(body.token, client)
            memory = make_memory(STATE_PATH)
            motivo = f"importación {payload['filename'] or payload['kind']}"
            if body.motivo.strip():
                motivo += f" — {body.motivo.strip()}"
            result = onboarding.apply_rows(memory, client, payload["kind"], payload["rows"], motivo,
                                           price_normalizer=lambda p: client_pricing(client, p))
        except onboarding.OnboardingError as e:
            raise _onboarding_http(e)
        memory.save()
        onboarding.PREVIEWS.discard(body.token)
    return {"client": client, "kind": payload["kind"], **result}


# --- entrada única: varios archivos, un enlace de Google Sheets o texto pegado ---
# La lógica vive en zero/onboarding_entrada.py. Aquí: permisos, techos y guardar.

class OnboardingArchivo(BaseModel):
    filename: str = ""
    content_base64: str


class OnboardingEntradaBody(BaseModel):
    archivos: list[OnboardingArchivo] = []
    pegado: str = ""      # un enlace de Google Sheets o un texto


def _entrada_cliente(request: Request, client: str) -> None:
    _require_client(request, client)
    if client not in _all_client_ids():
        raise HTTPException(404, detail=_CLIENT_NOT_FOUND)
    if client in ONBOARDING_LOCKED_CLIENTS:
        raise HTTPException(409, detail=("este cliente tiene un agente afinado a mano; "
                                         "la importación no puede pisar sus datos"))


def _entrada_vista(client: str, memory, payload: dict, anterior: str = "") -> dict:
    """Analiza contra lo vigente, guarda lo que se va a mostrar y entrega su token: lo que
    se confirma es exactamente eso. Contestar cambia el token y vence el anterior."""
    ficha, precios = memory.get_client_knowledge(client), memory.get_client_pricing(client)
    datos = client_data(memory, client)
    iva = datos.regla("precios_con_iva") if datos.regla_declarada("precios_con_iva") else None
    resultado = onboarding_entrada.analizar(payload["fuentes"], payload["respuestas"], ficha, precios, iva)
    token = onboarding_entrada.ENTRADAS.put({**payload, "client": client, "resultado": resultado,
                                             "huella": onboarding_entrada.huella(ficha, precios)})
    if anterior:
        onboarding_entrada.ENTRADAS.discard(anterior)
    return {"client": client, "token": token, **{k: v for k, v in resultado.items() if k != "filas"}}


@app.get("/api/onboarding/sheets")
def onboarding_sheets_cuenta(request: Request, client: str):
    """El correo con el que hay que compartir la planilla para que ZERO la lea."""
    _require_client(request, client)
    return onboarding_sheets.cuenta()


@app.post("/api/onboarding/entrada")
def onboarding_entrada_leer(request: Request, client: str, body: OnboardingEntradaBody):
    """Lee lo que entregó el negocio y dice qué entendió, qué falta y qué está en duda.
    No escribe nada."""
    _entrada_cliente(request, client)
    if len(body.archivos) > ONBOARDING_MAX_FILES:
        raise HTTPException(413, detail=f"son demasiados archivos: el máximo es {ONBOARDING_MAX_FILES} a la vez")
    if sum(len(a.content_base64) for a in body.archivos) > ONBOARDING_MAX_TOTAL_BYTES * 4 // 3 + 8 * ONBOARDING_MAX_FILES:
        raise HTTPException(413, detail=f"los archivos juntos superan {ONBOARDING_MAX_TOTAL_BYTES // (1024 * 1024)} MB")
    pegado = body.pegado.strip()
    if len(pegado) > ONBOARDING_MAX_TEXT_CHARS:
        raise HTTPException(413, detail=f"el texto supera {ONBOARDING_MAX_TEXT_CHARS} caracteres: "
                                        "pega solo lo que el agente debe saber")
    if not body.archivos and not pegado:
        raise HTTPException(422, detail="sube un archivo, pega un enlace de Google Sheets o un texto")
    fuentes = []
    for archivo in body.archivos:
        try:
            content = base64.b64decode(archivo.content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise HTTPException(400, detail="content_base64 no es base64 válido")
        if len(content) > ONBOARDING_MAX_BYTES:
            raise HTTPException(413, detail=f"«{archivo.filename[:80]}» supera {ONBOARDING_MAX_BYTES // 1024} KB")
        fuentes.append(onboarding_entrada.fuente_archivo(archivo.filename, content))
    memory = make_memory(STATE_PATH)
    try:
        if onboarding_sheets.es_enlace(pegado):
            sheet_id = onboarding_sheets.extraer_id(pegado)
            onboarding_sheets.verificar_dueno(memory, client, sheet_id)
            fuentes.append(onboarding_entrada.fuente_google(sheet_id, onboarding_sheets.leer(sheet_id)))
        elif pegado:
            fuentes.append(onboarding_entrada.fuente_texto(pegado))
        return _entrada_vista(client, memory, {"fuentes": fuentes, "respuestas": {}})
    except onboarding.OnboardingError as e:
        raise _onboarding_http(e)


class OnboardingRespuestasBody(BaseModel):
    token: str
    respuestas: dict[str, str]


@app.post("/api/onboarding/entrada/respuestas")
def onboarding_entrada_responder(request: Request, client: str, body: OnboardingRespuestasBody):
    """Suma respuestas (una vacía la borra) y devuelve la vista previa recalculada."""
    _entrada_cliente(request, client)
    if len(body.respuestas) > 500 or any(len(k) > 200 or len(v) > 2000 for k, v in body.respuestas.items()):
        raise HTTPException(413, detail="demasiadas respuestas o demasiado largas")
    try:
        payload = onboarding_entrada.ENTRADAS.get(body.token, client)
        respuestas = {**payload["respuestas"], **body.respuestas}
        return _entrada_vista(client, make_memory(STATE_PATH),
                              {"fuentes": payload["fuentes"],
                               "respuestas": {k: v for k, v in respuestas.items() if v.strip()}}, body.token)
    except onboarding.OnboardingError as e:
        raise _onboarding_http(e)


class OnboardingEntradaAplicarBody(BaseModel):
    token: str


@app.post("/api/onboarding/entrada/aplicar")
def onboarding_entrada_aplicar(request: Request, client: str, body: OnboardingEntradaAplicarBody):
    """Confirma: escribe exactamente lo que se mostró, en una sola versión de la ficha."""
    _entrada_cliente(request, client)
    with _onboarding_apply_lock:
        try:
            payload = onboarding_entrada.ENTRADAS.get(body.token, client)
            resultado = payload["resultado"]
            if not resultado["puede_aplicar"]:
                raise HTTPException(409, detail="quedan preguntas por responder" if resultado["pendientes"]
                                    else "no hay nada nuevo que aplicar")
            memory = make_memory(STATE_PATH)
            if payload["huella"] != onboarding_entrada.huella(memory.get_client_knowledge(client),
                                                              memory.get_client_pricing(client)):
                raise HTTPException(409, detail="los datos del agente cambiaron mientras revisabas; "
                                                "sube los archivos otra vez para ver la comparación al día")
            hojas = [f["sheet_id"] for f in payload["fuentes"] if f.get("sheet_id")]
            for sheet_id in hojas:
                onboarding_sheets.verificar_dueno(memory, client, sheet_id)
            motivo = "importación " + ", ".join(f["nombre"] for f in payload["fuentes"])
            result = onboarding_entrada.aplicar(memory, client, resultado, motivo,
                                                price_normalizer=lambda p: client_pricing(client, p))
            for sheet_id in hojas:
                onboarding_sheets.anotar_dueno(memory, client, sheet_id)
        except onboarding.OnboardingError as e:
            raise _onboarding_http(e)
        memory.save()
        onboarding_entrada.ENTRADAS.discard(body.token)
    return {"client": client, **result}


@app.get("/api/onboarding/status")
def onboarding_status(request: Request, client: str):
    """La lista de chequeo: ¿el agente de esta empresa puede salir a producción?"""
    _require_client(request, client)
    if client not in _all_client_ids():
        raise HTTPException(404, detail=_CLIENT_NOT_FOUND)
    from zero.client_integrations import configured
    return onboarding.checklist(make_memory(STATE_PATH), client, configured(client, "whatsapp"))


def _regla_tipo(default) -> str:
    return "bool" if isinstance(default, bool) else "dict" if isinstance(default, dict) else "number"


def _regla_tipo_valor(default) -> Optional[str]:
    """Tipo de los valores de una regla dict ("number"/"text"); None si la regla no es un dict."""
    if not isinstance(default, dict):
        return None
    return "number" if all(isinstance(v, (int, float)) for v in default.values()) else "text"


def _reglas_onboarding(client: str):
    if client in REGLAS_CLIENTES_CON_FLUJO:
        return REGLAS_FLUJO_A_MEDIDA
    return REGLAS_PRESUPUESTO_GENERICAS


@app.get("/api/onboarding/reglas")
def onboarding_reglas_get(request: Request, client: str):
    """Reglas del flujo del cliente, con su valor efectivo y su valor al restablecer."""
    _require_client(request, client)
    if client not in _all_client_ids():
        raise HTTPException(404, detail=_CLIENT_NOT_FOUND)
    bloqueado = client in ONBOARDING_LOCKED_CLIENTS
    memory = make_memory(STATE_PATH)
    datos = client_data(memory, client)
    guardadas = memory.clients.get(client, {}).get("reglas")
    guardadas = guardadas if isinstance(guardadas, dict) else {}
    reglas = []
    for nombre in _reglas_onboarding(client):
        default = regla_default(nombre, client)
        etiqueta, ayuda = REGLAS_CLIENTE_ETIQUETAS.get(nombre, (nombre, ""))
        reglas.append({"nombre": nombre, "etiqueta": etiqueta, "ayuda": ayuda,
                       "tipo": _regla_tipo(default), "tipo_valor": _regla_tipo_valor(default),
                       "valor": datos.regla(nombre), "default": default,
                       "sobrescrita": nombre in guardadas and reglas_validas(nombre, guardadas[nombre])})
    return {"client": client, "aplica": True, "motivo": "", "bloqueado": bloqueado, "reglas": reglas}


def _validar_activacion_presupuestos(datos, reglas):
    from zero.losetas_review import bank_block

    faltan = []
    if not datos.catalog():
        faltan.append("un catálogo con al menos un producto con precio")
    if not datos.review_group_id():
        faltan.append("el grupo de revisión")
    abono = reglas.get("abono_clp", regla_default("abono_clp", datos.client_id))
    if abono > 0 and not bank_block(datos.knowledge()):
        faltan.append("los datos de transferencia en la ficha")
    if faltan:
        raise HTTPException(409, detail="Para activar presupuestos, configura " + ", ".join(faltan) + ".")


class OnboardingReglasBody(BaseModel):
    reglas: dict


_onboarding_reglas_lock = threading.Lock()


@app.post("/api/onboarding/reglas")
def onboarding_reglas_set(request: Request, client: str, body: OnboardingReglasBody):
    """Sobrescribe reglas del cliente; `null` en una clave vuelve esa regla a su default."""
    _require_client(request, client)
    if client not in _all_client_ids():
        raise HTTPException(404, detail=_CLIENT_NOT_FOUND)
    if client in ONBOARDING_LOCKED_CLIENTS:
        raise HTTPException(409, detail=("este cliente tiene un agente afinado a mano; "
                                         "sus reglas no se editan desde aquí"))
    permitidas = _reglas_onboarding(client)
    for nombre, valor in body.reglas.items():
        if nombre not in permitidas:
            raise HTTPException(422, detail=f"regla no disponible para este cliente: {nombre!r}")
        if valor is not None and not reglas_validas(nombre, valor):
            raise HTTPException(422, detail=f"valor inválido para la regla {nombre!r}")
    if not body.reglas:
        return onboarding_reglas_get(request, client)
    with _onboarding_reglas_lock:
        memory = make_memory(STATE_PATH)
        if hasattr(memory, "reload"):
            memory.reload()
        actuales = memory.clients.get(client, {}).get("reglas")
        nuevas = {}
        for nombre, valor in (actuales.items() if isinstance(actuales, dict) else ()):
            if nombre in REGLAS_CLIENTE_DEFAULT and reglas_validas(nombre, valor):
                nuevas[nombre] = valor
            else:
                logging.getLogger("zero.api").warning(
                    "regla %r de %r descartada al guardar: el valor guardado no es válido", nombre, client)
        for nombre, valor in body.reglas.items():
            if valor is None:
                nuevas.pop(nombre, None)
            else:
                nuevas[nombre] = valor
        if nuevas.get("presupuestos_activos") and ({"presupuestos_activos", "abono_clp"} & body.reglas.keys()):
            _validar_activacion_presupuestos(client_data(memory, client), nuevas)
        memory.set_client_reglas(client, nuevas)
        memory.log("reglas_actualizadas", client=client, claves=sorted(body.reglas))
        memory.save()
    return onboarding_reglas_get(request, client)


# --- banco de casos de prueba (por cliente) -----------------------------------

@app.get("/api/cases")
def get_cases(client: str):
    """El set de preguntas con el que se prueba a este agente después de cada
    cambio de ficha."""
    memory = make_memory(STATE_PATH)
    return {"client": client, "cases": memory.get_client_cases(client)}


class CasesBody(BaseModel):
    cases: list


@app.post("/api/cases")
def set_cases(client: str, body: CasesBody):
    """Guardar el banco completo (mismo patrón que /api/pricing: el cuerpo REEMPLAZA
    lo que había, no agrega). Se normaliza al entrar: un caso sin `pregunta` se
    descarta, porque no se puede repetir.

    `respuesta_esperada` es una referencia para que una persona compare, no un
    assert: acá no hay juez que puntúe la salida del modelo.
    """
    memory = make_memory(STATE_PATH)
    cases = memory.set_client_cases(client, body.cases)
    memory.save()
    return {"client": client, "saved": True, "cases": cases}


# --- lista de precios + presupuestos (la aritmética vive en zero/quotes.py) ----

@app.get("/api/pricing")
def get_pricing(client: str):
    """La lista de precios estructurada del cliente (ítems con precio unitario)."""
    memory = make_memory(STATE_PATH)
    return {"client": client, "pricing": client_pricing(client, memory.get_client_pricing(client))}


class PricingBody(BaseModel):
    pricing: dict


@app.post("/api/pricing")
def set_pricing(client: str, body: PricingBody):
    """Guardar la lista de precios. Se normaliza al entrar (ítems sin nombre o sin
    precio > 0 se descartan) — así los presupuestos nunca cotizan basura."""
    memory = make_memory(STATE_PATH)
    pricing = client_pricing(client, body.pricing)
    memory.set_client_pricing(client, pricing)
    memory.save()
    return {"client": client, "saved": True, "pricing": pricing}


class QuoteBody(BaseModel):
    client: str
    items: list   # [{"id": "sitio-web", "qty": 2}]


@app.post("/api/quote")
def make_quote(body: QuoteBody):
    """Cotizador directo (sin conversación): calcula el presupuesto determinista
    para los ítems pedidos, contra la lista de precios del cliente."""
    if body.client in QUOTE_REVIEW_REQUIRED_CLIENT_IDS:
        raise HTTPException(status_code=409,
                            detail="Presupuesto final pendiente de revisar despacho y datos del pedido")
    memory = make_memory(STATE_PATH)
    pricing = client_pricing(body.client, memory.get_client_pricing(body.client))
    quote = compute_quote(pricing, body.items)
    if quote is None:
        raise HTTPException(status_code=404,
                            detail="ningún ítem pedido está en la lista de precios del cliente")
    return {"client": body.client, "quote": quote, "text": format_quote(quote)}


@app.get("/api/conversation")
def conversation(request: Request, client: str, lead: str, limit: int = 50):
    """El hilo del diálogo con un lead, para verlo en el dashboard."""
    _require_client(request, client)
    memory = make_memory(STATE_PATH)
    return {"client": client, "lead": lead.strip().lower(),
            "turns": memory.get_conversation(client, lead.strip(), limit=limit)}


@app.get("/api/forecast")
def forecast(client: str):
    crm = make_crm(CRM_PATH)
    memory = make_memory(STATE_PATH)
    tier = memory.clients.get(client, {}).get("tier", "GROWTH")
    memory.register_client(client, tier)
    # ANALYST solo propone tasas (la aritmética es determinista) — con fallback a
    # mock está bien: nunca inventa datos, solo comenta.
    res, mode = _agent_op(lambda z: z.forecast(client), memory=memory, crm=crm)
    res["mode"] = "base_rates" if res.get("rate_source") == "base_rates" else mode
    return res


# --- funciones programadas (fase 2 de 3: registro + ejecución manual sobre
# zero/sandbox.py, fase 1 — ya revisada, no se toca acá) -----------------------
# Admin-only a propósito: sin entrada en _ROLE_ALLOWED, fail-closed igual que
# el resto (ver auth_guard). Corre código arbitrario contra datos reales de
# leads — más sensible que Finanzas o Configuración. Disparo por EVENTOS del
# CRM (ej. "cuando un lead cambia de etapa") queda deliberadamente fuera —
# decisión aparte, todavía no existe; el disparo automático por INTERVALO sí
# (ver `schedule` en FunctionBody y el scheduler en segundo plano más abajo).

_FUNCTION_RUN_TIMEOUT = 12   # segundos — coherente con el timeout por defecto (10s) de sandbox.py


def _current_identity_label(request: Request) -> str:
    auth = getattr(request.state, "auth", None) or {}
    return auth.get("email") or auth.get("username") or "admin"


def _agents_autonomous(source=None):
    """El cerebro de las corridas DESATENDIDAS (scheduler). Invierte la
    preferencia de _agents_best a propósito: modelo local (gratis) ANTES que
    Anthropic (pago).

    El porqué: _agents_best elige la máxima calidad, que es lo correcto cuando
    una persona aprieta un botón y mira el resultado. Pero el scheduler dispara
    solo, cada N minutos, para siempre — con la API paga eso es gasto continuo
    que nadie está viendo, justo lo que la política de costo del proyecto
    evita. El destino de producción del motor es el modelo local; acá se
    respeta literalmente."""
    local = (os.environ.get("LOCAL_MODEL") or "").strip()
    if local:
        try:
            from zero.backends import LocalBackend
            url = os.environ.get("LOCAL_MODEL_URL", "http://localhost:11434/v1")
            return build_agents(backend=LocalBackend(model=local, base_url=url),
                                mock=False, source=source), "local"
        except Exception:
            pass
    key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
    if key and _anthropic_outside_whatsapp():  # USD 5 solo para WhatsApp
        try:
            from zero.backends import AnthropicBackend
            return build_agents(backend=AnthropicBackend(api_key=key), mock=False,
                                source=source), "live"
        except Exception:
            pass
    if _mock_permitido():
        return build_agents(mock=True, source=source), "mock"
    raise _sin_motor("Esta operación")


def _zero_for_actions(crm, memory):
    """El orquestador que ejecuta lo que pide una función: los ENVÍOS (usa
    Zero._deliver — credenciales del vendedor, remitente, historial) y ahora
    también los TRABAJOS DE AGENTE (pipeline/followups, ver
    zero/function_actions.py::run_job).

    Antes los agentes iban en mock a propósito, porque una acción de envío trae
    el texto ya escrito y no necesita IA. Con los trabajos de agente eso dejó de
    ser inofensivo: run_pipeline con agentes mock inventa leads deterministas y
    los escribe en el CRM real. Por eso ahora se levanta un cerebro de verdad,
    con discovery web real, y `_engine_mode` queda anotado para que run_job
    pueda NEGARSE a correr un pipeline si lo único disponible es mock."""
    agents, mode = _agents_autonomous(source=_discovery_source())
    zero = Zero(agents, memory=memory, crm=crm, outbox=make_outbox())
    zero._engine_mode = mode   # leído por function_actions.run_job (duck-typing)
    return zero


class FunctionScope(BaseModel):
    client_id: str
    stage: Optional[str] = None


class FunctionSchedule(BaseModel):
    interval_minutes: int


class FunctionBody(BaseModel):
    id: Optional[str] = None      # si falta, se deriva del nombre (mismo criterio que vendors)
    name: str
    code: str
    lookup_scope: FunctionScope
    enabled: Optional[bool] = None
    # None/ausente = solo manual (comportamiento de siempre). Con esto, la
    # función se auto-dispara sola cada N minutos — ver zero/functions.py.
    schedule: Optional[FunctionSchedule] = None


@app.get("/api/functions")
def list_functions(client: str):
    memory = make_memory(STATE_PATH)
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    return {"functions": [fn for fn in memory.list_functions()
                          if (fn.get("lookup_scope") or {}).get("client_id") == client]}


@app.post("/api/functions")
def upsert_function(body: FunctionBody, request: Request):
    """Crear o editar una función programada. `code` se guarda tal cual lo
    escribió quien la creó — no se valida ni se parsea acá, eso es trabajo
    exclusivo de run_sandboxed (Docker) al momento de correrla."""
    from zero.functions import compute_next_run

    memory = make_memory(STATE_PATH)
    client = body.lookup_scope.client_id
    if client not in memory.clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    slug = "".join(ch for ch in body.name.strip().lower() if ch.isalnum())
    if not slug:
        raise HTTPException(status_code=400, detail="la función necesita un nombre")
    from hashlib import sha256
    fid = body.id or (sha256(client.encode("utf-8")).hexdigest()[:12] + "-" + slug)
    if not fid:
        raise HTTPException(status_code=400, detail="la función necesita un nombre")
    existing = memory.get_function(fid) or {}
    if existing and (existing.get("lookup_scope") or {}).get("client_id") != client:
        raise HTTPException(status_code=409, detail="esa función pertenece a otro negocio")

    schedule = None
    next_run = None
    if body.schedule is not None:
        if body.schedule.interval_minutes <= 0:
            raise HTTPException(status_code=400, detail="interval_minutes debe ser > 0")
        schedule = {"interval_minutes": body.schedule.interval_minutes}
        # Recalculado desde AHORA en cada guardado (crear o editar) — cambiar
        # el intervalo de una función no debe heredar el next_run del
        # intervalo viejo.
        next_run = compute_next_run(schedule["interval_minutes"])

    now = datetime.now(timezone.utc).isoformat()
    fn = {
        "id": fid,
        "name": body.name,
        "code": body.code,
        "lookup_scope": {"client_id": body.lookup_scope.client_id, "stage": body.lookup_scope.stage},
        "enabled": body.enabled if body.enabled is not None else existing.get("enabled", True),
        "schedule": schedule,
        "next_run": next_run,
        "created_by": existing.get("created_by") or _current_identity_label(request),
        "created_at": existing.get("created_at") or now,
        "updated_at": now,
        "last_run": existing.get("last_run"),
    }
    memory.upsert_function(fn)
    memory.save()
    return {"function": fn}


@app.delete("/api/functions/{function_id}")
def delete_function(function_id: str, client: str):
    memory = make_memory(STATE_PATH)
    fn = memory.get_function(function_id)
    if fn is None or (fn.get("lookup_scope") or {}).get("client_id") != client:
        raise HTTPException(status_code=404, detail="esa función no existe para este negocio")
    if not memory.delete_function(function_id):
        raise HTTPException(status_code=404, detail="esa función no existe")
    memory.save()
    return {"deleted": function_id}


@app.post("/api/functions/{function_id}/run")
def run_function(function_id: str, client: str):
    """Ejecuta la función AHORA, a pedido (evento "manual") — mismo camino de
    ejecución real que usa el scheduler automático (zero/functions.py::
    execute), nunca una segunda implementación."""
    from zero.functions import MissingScopeError, execute

    memory = make_memory(STATE_PATH)
    fn = memory.get_function(function_id)
    if fn is None or (fn.get("lookup_scope") or {}).get("client_id") != client:
        raise HTTPException(status_code=404, detail="esa función no existe para este negocio")
    if not fn.get("enabled", True):
        raise HTTPException(status_code=409, detail="esa función está deshabilitada")

    crm = make_crm(CRM_PATH)
    try:
        updated, out = execute(fn, crm, event="manual", timeout=_FUNCTION_RUN_TIMEOUT,
                              zero=_zero_for_actions(crm, memory))
    except MissingScopeError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ValueError as e:   # ctx no pasó _assert_ctx_is_safe — no debería pasar nunca
        raise HTTPException(status_code=500, detail=f"ctx inválido para el sandbox: {e}")

    memory.upsert_function(updated)
    memory.save()
    return {"function": updated, "run": out}


# --- scheduler en segundo plano: dispara funciones con `schedule` vencido ----
# Un hilo único (threading, stdlib — sin dependencias nuevas) que arranca con
# la app y cada FUNCTIONS_SCHEDULER_INTERVAL_SECONDS revisa qué funciones
# tienen next_run vencido y las corre solas, sin que nadie apriete "/run".
# Cada función due se corre en su propio hilo corto (para que una lenta no
# bloquee a las demás); la lógica de "¿ya está corriendo?" vive en
# zero.functions.RunGuard (pura, testeable sin hilos) — acá solo se sincroniza
# su acceso con un lock, porque quien la llama sí corre en varios hilos.
from zero.functions import RunGuard

_scheduler_stop = threading.Event()
_scheduler_thread: Optional[threading.Thread] = None
_running_lock = threading.Lock()
_run_guard = RunGuard()


def _run_due_function(fn: dict) -> None:
    """Corre UNA función disparada por el scheduler y persiste el resultado.
    Nunca lanza — un fallo (Docker no disponible, código roto, lo que sea)
    queda registrado en last_run, igual que degradaría un /run manual; el
    hilo del scheduler no debe caerse nunca por esto."""
    fid = fn["id"]
    memory = make_memory(STATE_PATH)
    try:
        crm = make_crm(CRM_PATH)
        from zero.functions import execute
        updated, _out = execute(fn, crm, event="schedule.tick", timeout=_FUNCTION_RUN_TIMEOUT,
                               zero=_zero_for_actions(crm, memory))
    except Exception as e:   # noqa: BLE001 — degradar, nunca tumbar el scheduler
        updated = dict(fn)
        updated["last_run"] = {
            "at": datetime.now(timezone.utc).isoformat(),
            "ok": False, "result_summary": str(e)[:500], "error": str(e)[:500],
        }
    finally:
        with _running_lock:
            _run_guard.finish(fid)
    memory.upsert_function(updated)
    memory.save()


def _scheduler_tick() -> None:
    """Un tick: revisa todas las funciones y dispara las que están vencidas.
    Pública (sin `_`) en el sentido de ser llamable directo desde tests —
    así se prueba la lógica de un tick sin esperar el intervalo real."""
    from zero.functions import due_functions
    memory = make_memory(STATE_PATH)
    for fn in due_functions(memory.list_functions()):
        fid = fn["id"]
        with _running_lock:
            if not _run_guard.try_start(fid):
                continue   # ya está corriendo — se salta este tick, no se encola
        threading.Thread(target=_run_due_function, args=(fn,), daemon=True).start()


def _scheduler_loop() -> None:
    interval = float(os.environ.get("FUNCTIONS_SCHEDULER_INTERVAL_SECONDS", "30"))
    while not _scheduler_stop.wait(interval):
        try:
            _scheduler_tick()
        except Exception:   # noqa: BLE001 — un tick roto no debe matar el hilo
            pass


from api_conectar import router as _conectar_router   # noqa: E402
app.include_router(_conectar_router)


@app.on_event("startup")
def _start_functions_scheduler():
    global _scheduler_thread
    _scheduler_stop.clear()
    _scheduler_thread = threading.Thread(target=_scheduler_loop, daemon=True)
    _scheduler_thread.start()
    from zero.whatsapp_web import start_bridge, start_inbox_worker
    start_inbox_worker(_process_inbound_messages)
    start_bridge()


@app.on_event("shutdown")
def _stop_functions_scheduler():
    _scheduler_stop.set()
    from zero.whatsapp_web import stop_bridge, stop_inbox_worker
    stop_inbox_worker()
    stop_bridge()


# --- config (secrets stored in .env, set once from the dashboard) -------------
from fastapi import APIRouter
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import SecretStr
from urllib import error as urlerror, request as urlrequest
from zero.config import LLAVES_CONFIGURABLES


class _RutaConfigSensible(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def protegido(request: Request):
            if self.path.startswith("/api/config/llaves"):
                identidad = getattr(request.state, "auth", None)
                if not identidad or identidad.get("role") != "admin":
                    raise HTTPException(403, "Se requiere una sesión de administrador.")
            try:
                response = await handler(request)
                response.headers["Cache-Control"] = "no-store"
                return response
            except RequestValidationError:
                # El 422 por defecto de Pydantic puede incluir el cuerpo con el secreto.
                raise HTTPException(422, "Revisa los campos de la solicitud.") from None

        return protegido


_config_sensible = APIRouter(prefix="/api/config", route_class=_RutaConfigSensible)
_config_lock = threading.Lock()


class NombreLlave(BaseModel):
    nombre: str


class GuardarLlave(NombreLlave):
    valor: SecretStr


def _ficha_llave(nombre: str):
    if nombre not in LLAVES_CONFIGURABLES:
        raise HTTPException(422, "Nombre de llave desconocido.")
    return LLAVES_CONFIGURABLES[nombre]


@_config_sensible.get("/llaves")
def listar_llaves():
    filas = []
    for nombre, ficha in LLAVES_CONFIGURABLES.items():
        valor = os.environ.get(nombre, "")
        filas.append({"nombre": nombre, "etiqueta": ficha["etiqueta"], "ayuda": ficha["ayuda"],
                      "configurada": bool(valor), "final": valor[-4:] if len(valor) > 4 else None})
    return filas


def _persistir_config(campos):
    # Supabase necesita tanto la URL como la llave en el entorno antes del respaldo.
    # Serializar también evita perder cambios simultáneos en .env y en la fila de la nube.
    for nombre, valor in campos.items():
        try:
            set_env(nombre, valor)
        except Exception:
            raise HTTPException(500, "No se pudo guardar la configuración local.") from None
    respaldado = bool(campos)
    for nombre, valor in campos.items():
        try:
            respaldado &= save_secret(nombre, valor)
        except Exception:
            respaldado = False
    return bool(respaldado)


@_config_sensible.post("/llaves")
def guardar_llave(body: GuardarLlave):
    ficha = _ficha_llave(body.nombre)
    valor = body.valor.get_secret_value()
    valor = valor.replace("\x1b[200~", "").replace("\x1b[201~", "")
    valor = "".join(valor.splitlines()).strip().strip("\"'“”‘’").strip()
    if not valor or not valor.isprintable():
        raise HTTPException(422, "Pega un valor válido en el campo.")
    prefijo = ficha.get("prefijo")
    if prefijo and (not valor.startswith(prefijo) or len(valor) == len(prefijo)):
        raise HTTPException(422, f"La llave debe comenzar con {prefijo} y contener el valor completo.")
    with _config_lock:
        resultado = {"ok": True, "backed_up": _persistir_config({body.nombre: valor})}
        try:
            memoria = make_memory(STATE_PATH)
            memoria.log("llave_actualizada", nombre=body.nombre)
            memoria.save()
        except Exception:
            resultado["aviso"] = "Llave guardada. No se pudo registrar la actualización."
    return resultado


@_config_sensible.post("/llaves/probar")
def probar_llave(body: NombreLlave):
    nombre = body.nombre
    url = _ficha_llave(nombre).get("prueba")
    valor = os.environ.get(nombre)
    if not valor:
        return {"ok": False, "motivo": "Primero guarda la llave."}
    if not url:
        return {"ok": False, "motivo": "Esta credencial no tiene una prueba automática."}

    req = urlrequest.Request(url)
    header, credencial = "Authorization", f"Bearer {valor}"
    if nombre == "LINEAR_API_KEY":
        req.data = b'{"query":"query { viewer { id } }"}'
        req.add_header("Content-Type", "application/json")
        credencial = valor
    elif nombre == "ANTHROPIC_API_KEY":
        req.add_header("anthropic-version", "2023-06-01")
        header, credencial = "x-api-key", valor
    elif nombre == "ELEVENLABS_API_KEY":
        header, credencial = "xi-api-key", valor
    req.add_unredirected_header(header, credencial)
    try:
        with urlrequest.urlopen(req, timeout=5) as respuesta:
            datos = json.load(respuesta)
        if nombre == "LINEAR_API_KEY":
            ok = not datos.get("errors") and bool(datos.get("data", {}).get("viewer", {}).get("id"))
        elif nombre == "OPENROUTER_API_KEY":
            ok = isinstance(datos.get("data"), dict)
        elif nombre == "ELEVENLABS_API_KEY":
            ok = bool(datos.get("user_id"))
        else:
            ok = isinstance(datos.get("data"), list)
        return {"ok": ok, "motivo": "Conexión comprobada." if ok else "Respuesta inesperada del proveedor."}
    except urlerror.HTTPError as exc:
        exc.close()
        return {"ok": False, "motivo": f"El proveedor respondió HTTP {exc.code}."}
    except Exception:
        # El cuerpo y el detalle de una excepción del proveedor pueden repetir la llave.
        return {"ok": False, "motivo": "No se pudo verificar la conexión con el proveedor."}


@app.get("/api/config")
def get_config():
    """Report which keys are configured — never returns the secret itself."""
    # El motor que corre AHORA de verdad — no inferido de las keys presentes
    # (que puede mentir: una key puede estar seteada y la construcción del
    # backend fallar igual, ej. falta `pip install anthropic`), sino la misma
    # función que decide el backend en cada request real (_agents_best).
    _, engine_mode = _agents_best()
    engine = None
    if engine_mode == "live":
        engine = ("anthropic" if (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
                  and _anthropic_outside_whatsapp() else "local")
    return {
        "engine_mode": engine_mode,   # "live" | "mock"
        "engine": engine,             # "anthropic" | "local" | None (None si mock)
        "elevenlabs": bool(os.environ.get("ELEVENLABS_API_KEY")),
        "anthropic": bool(os.environ.get("ANTHROPIC_API_KEY")),
        # cerebro local (Ollama/vLLM) — gratis; activo si hay un nombre de modelo
        "local_model": (os.environ.get("LOCAL_MODEL") or "").strip() or None,
        # discovery de leads: web real (DuckDuckGo) por defecto, o mock/LLM
        "discover": (os.environ.get("DISCOVER") or "web").strip().lower(),
        # con la API key ya lista agentes y números; assistant/phone son opcionales
        "vapi": bool(os.environ.get("VAPI_API_KEY")),
        "supabase": bool(os.environ.get("SUPABASE_URL") and os.environ.get("SUPABASE_KEY")),
        "email": bool(os.environ.get("SMTP_HOST")),
        "whatsapp": (bool(os.environ.get("WHATSAPP_WEB_BRIDGE_TOKEN"))
                     if os.environ.get("WHATSAPP_PROVIDER", "meta").lower() == "web"
                     else bool(os.environ.get("WHATSAPP_TOKEN") and os.environ.get("WHATSAPP_PHONE_ID"))),
        "whatsapp_provider": os.environ.get("WHATSAPP_PROVIDER", "meta").lower(),
        "whatsapp_verify_token_set": bool(os.environ.get("WHATSAPP_VERIFY_TOKEN")),
        "whatsapp_app_secret_set": bool(os.environ.get("WHATSAPP_APP_SECRET")),
        # whether drafted messages are actually sent (vs mock-recorded)
        "outbox_live": os.environ.get("OUTBOX_LIVE") == "1",
        "auth": bool(os.environ.get("AUTH_PASSWORD")),
        "metaads": bool(os.environ.get("META_ADS_TOKEN") and os.environ.get("META_AD_ACCOUNT_ID")),
        # nombres de los secretos respaldados en la nube (sobreviven a redeploys)
        "backed_up": backed_up_keys(),
        # Motor de WhatsApp: solo lectura (la política vive en config.WHATSAPP_ENGINE)
        "whatsapp_engine": _whatsapp_engine_status(),
    }


@app.get("/api/agents/telemetry")
def agents_telemetry(limit: int = Query(40, ge=1, le=200)):
    """Qué agente corrió, con qué motor, cuánto tardó y cómo le fue.

    Solo lectura, y admin-only por omisión (sin entrada en `_ROLE_ALLOWED`, el mismo
    fail-closed que el resto): expone el ritmo interno del sistema, no datos de un
    cliente. El registro NO contiene texto de mensajes, solo tamaños — ver
    zero/telemetry.py.
    """
    from zero.telemetry import eventos, resumen
    return {**resumen(), "recientes": eventos(limit)}


class ConfigBody(BaseModel):
    elevenlabs_api_key: Optional[str] = None
    anthropic_api_key: Optional[str] = None
    local_model: Optional[str] = None
    local_model_url: Optional[str] = None
    discover: Optional[str] = None   # "web" | "none"
    vapi_api_key: Optional[str] = None
    vapi_assistant_id: Optional[str] = None
    vapi_phone_number_id: Optional[str] = None
    supabase_url: Optional[str] = None
    supabase_key: Optional[str] = None
    smtp_host: Optional[str] = None
    smtp_port: Optional[str] = None
    smtp_user: Optional[str] = None
    smtp_pass: Optional[str] = None
    smtp_from: Optional[str] = None
    whatsapp_token: Optional[str] = None
    whatsapp_phone_id: Optional[str] = None
    whatsapp_verify_token: Optional[str] = None
    whatsapp_app_secret: Optional[str] = None
    auth_password: Optional[str] = None
    meta_ads_token: Optional[str] = None
    meta_ad_account_id: Optional[str] = None
    outbox_live: Optional[bool] = None


@_config_sensible.post("")
def set_config(body: ConfigBody):
    business_fields = (
        body.vapi_api_key, body.vapi_assistant_id, body.vapi_phone_number_id,
        body.smtp_host, body.smtp_port, body.smtp_user, body.smtp_pass, body.smtp_from,
        body.whatsapp_token, body.whatsapp_phone_id,
        body.meta_ads_token, body.meta_ad_account_id,
    )
    if any(value is not None for value in business_fields):
        raise HTTPException(status_code=400, detail=(
            "Selecciona un negocio y configura sus credenciales en Integraciones del negocio."))
    campos = {}
    if body.outbox_live is not None:
        campos["OUTBOX_LIVE"] = "1" if body.outbox_live else "0"
    for campo, valor in body.model_dump(exclude_none=True, exclude={"outbox_live"}).items():
        nombre = campo.upper()
        if valor and (nombre in LLAVES_CONFIGURABLES or nombre in {
            "SUPABASE_URL", "LOCAL_MODEL", "LOCAL_MODEL_URL", "DISCOVER",
        }):
            valor = valor.strip()
            if valor and not valor.isprintable():
                raise HTTPException(422, "Los campos de configuración deben ocupar una sola línea.")
            campos[nombre] = valor
    with _config_lock:
        return {"ok": True, "saved": list(campos), "backed_up": _persistir_config(campos)}


app.include_router(_config_sensible)


@app.get("/api/assistants")
def assistants(client: str):
    from zero.calls import list_assistants
    from zero.client_integrations import credentials
    if client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    key = credentials(client, "vapi").get("VAPI_API_KEY")
    if not key:
        raise HTTPException(status_code=400, detail="Vapi no está configurado para este negocio")
    try:
        return {"assistants": list_assistants(api_key=key)}
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/vapi/numbers")
def vapi_numbers(client: str):
    from zero.calls import list_phone_numbers
    from zero.client_integrations import credentials
    if client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    key = credentials(client, "vapi").get("VAPI_API_KEY")
    if not key:
        raise HTTPException(status_code=400, detail="Vapi no está configurado para este negocio")
    try:
        return {"numbers": list_phone_numbers(api_key=key)}
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))


class CallBody(BaseModel):
    client: str
    number: str
    name: Optional[str] = None
    assistant_id: Optional[str] = None
    phone_number_id: Optional[str] = None


@app.post("/api/call")
def call(body: CallBody):
    from zero.calls import place_call
    from zero.client_integrations import credentials
    if body.client not in make_memory(STATE_PATH).clients:
        raise HTTPException(status_code=404, detail="cliente no encontrado")
    values = credentials(body.client, "vapi")
    key = values.get("VAPI_API_KEY")
    if not key:
        raise HTTPException(status_code=400, detail="Vapi no está configurado para este negocio")
    assistant = body.assistant_id or values.get("VAPI_ASSISTANT_ID")
    phone = body.phone_number_id or values.get("VAPI_PHONE_NUMBER_ID")
    if not assistant or not phone:
        raise HTTPException(status_code=400, detail="Falta asistente o número propio del negocio")
    try:
        return place_call(body.number.strip(), body.name, assistant, phone,
                          api_key=key)
    except RuntimeError as e:
        raise HTTPException(status_code=400, detail=str(e))
