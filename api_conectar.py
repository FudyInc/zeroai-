"""Rutas de «Conecta tu agente» (el negocio se conecta solo) y de su administración.

Aparte de `api.py` para que se lea de una vez qué puede tocar un cliente. Dos grupos:
- `/api/conectar/*`: rol `cliente`, siempre acotado a SU negocio (`_negocio`).
- `/api/accesos*` y `/api/saldo*`: sin entrada en `_ROLE_ALLOWED`, o sea solo admin.
"""
from __future__ import annotations

import logging
import re
import secrets
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, SecretStr

from zero import auth, correo_cliente, meta_oauth, planes, saldo
from zero._env import set_env
from zero.client_data import client_data
from zero.client_integrations import (FIELDS, configured, credentials, save_credentials, secret_key,
                                      whatsapp_provider)
from zero.cloud_env import save_secret
from zero.config import (CORREO_PROVEEDORES, DEFAULT_INBOUND_WHATSAPP_NUMBER, LOCAL_LOGIN_MIN_PASSWORD_LEN,
                         ONBOARDING_LOCKED_CLIENTS, PLAN_WHATSAPP_CLIENTES)

router = APIRouter()
_estado_lock = threading.RLock()     # leer, cambiar y guardar el estado de una vez
_accesos_lock = threading.Lock()


def _api():
    import api   # tardío: `api` importa este módulo
    return api


def _usuario(request: Request) -> str:
    return (getattr(request.state, "auth", None) or {}).get("username") or "panel"


def _memoria():
    memory = _api().make_memory(_api().STATE_PATH)
    if hasattr(memory, "reload"):
        memory.reload()
    return memory


def _negocio(request: Request, client: str, *, cambia: bool = False):
    """La memoria, si este usuario puede ver el negocio. `cambia`: además, que se pueda tocar
    (PoolEdge y la agencia se administran a mano; aquí no se arriesgan)."""
    _api()._require_client(request, client)
    memory = _memoria()
    if client not in memory.clients:
        raise HTTPException(404, _api()._CLIENT_NOT_FOUND)
    if cambia and _fijo(client):
        raise HTTPException(409, "Este negocio lo administra el equipo de ASXUM.")
    return memory


def _fijo(client: str) -> bool:
    return client in PLAN_WHATSAPP_CLIENTES or client in ONBOARDING_LOCKED_CLIENTS


def _digitos(valor: Any) -> str:
    return "".join(c for c in str(valor or "") if c.isdigit())


def _estado_whatsapp(client: str) -> Dict[str, Any]:
    from zero.whatsapp_web import bridge_request, has_client_bridge
    if whatsapp_provider(client) != "web" or not has_client_bridge(client):
        return {"state": "sin_iniciar", "qr": None, "account": None}
    try:
        s = bridge_request("/status", client_id=client)
    except RuntimeError:
        # Recién lanzado, el navegador tarda unos segundos en contestar.
        return {"state": "iniciando", "qr": None, "account": None}
    return {"state": s.get("state"), "qr": s.get("qr"), "account": _digitos(s.get("account")) or None}


def _resumen(memory, client: str) -> Dict[str, Any]:
    perfil, meta = memory.get_client_agent_profile(client), memory.get_client_meta(client)
    cuenta = saldo.estado(client)
    prepago = cuenta["prepago"] = planes.es_prepago(memory, client)
    con_token = bool(_api_token_meta(client))
    numero = _digitos(perfil.get("whatsapp_number")) or None
    negocio = bool(client_data(memory, client).knowledge().strip())
    faltan = []
    if not negocio:
        faltan.append("contarle al agente sobre tu negocio")
    if not numero:
        faltan.append("vincular tu WhatsApp")
    if prepago and cuenta["disponibles"] <= 0:
        faltan.append("tener conversaciones disponibles")
    return {
        "client": client, "administrado": _fijo(client),
        "saldo": {k: cuenta.get(k) for k in ("prepago", "disponibles", "cargadas", "usadas",
                                             "respuestas_por_conversacion")},
        "negocio": {"listo": negocio},
        "whatsapp": {"numero": numero, "iniciado": whatsapp_provider(client) == "web"},
        "correo": {"conectado": configured(client, "email"),
                   "cuenta": credentials(client, "email").get("SMTP_FROM") or None,
                   "proveedores": [{"id": k, "nombre": v["nombre"], "dominios": v["dominios"],
                                    "ayuda": v["ayuda"]} for k, v in CORREO_PROVEEDORES.items()]},
        "meta": {"disponible": meta_oauth.disponible(), "autorizado": con_token,
                 "cuenta": (meta.get("ad_account") or None) if con_token else None,
                 "vence": meta.get("token_vence") if con_token else None},
        "instagram": {"formularios": len(meta.get("lead_form_ids") or []) if con_token else 0},
        # Sin número no hay a quién contestarle, diga lo que diga el modo.
        "encendido": bool(numero) and (perfil.get("response_mode") or "automatic") == "automatic",
        "faltan": faltan,
    }


def _api_token_meta(client: str):
    from zero.metaads import client_token
    return client_token(client)


# --- lo que hace el negocio ----------------------------------------------------

@router.get("/api/conectar")
def ver(request: Request, client: str):
    return _resumen(_negocio(request, client), client)


@router.get("/api/conectar/whatsapp")
def whatsapp_estado(request: Request, client: str):
    memory = _negocio(request, client)
    estado = _estado_whatsapp(client)
    numero = _digitos(memory.get_client_agent_profile(client).get("whatsapp_number")) or None
    return {**estado, "numero": numero, "vinculado": bool(
        estado["state"] == "ready" and numero and estado["account"] == numero)}


@router.post("/api/conectar/whatsapp/iniciar")
def whatsapp_iniciar(request: Request, client: str):
    """Levanta la sesión propia del negocio para que aparezca su QR. El agente queda apagado:
    vincular el teléfono no puede hacer que empiece a contestarles a todos sus contactos."""
    from zero.whatsapp_web import ensure_client_bridge, start_inbox_worker
    _negocio(request, client, cambia=True)
    if configured(client, "whatsapp"):
        raise HTTPException(409, "Este negocio ya usa la conexión oficial de WhatsApp.")
    with _estado_lock:
        memory = _memoria()
        perfil = dict(memory.get_client_agent_profile(client))
        if not perfil.get("whatsapp_number"):
            _api()._switch_response_mode(memory, client, "manual")
            memory.set_client_agent_profile(client, {**perfil, "response_mode": "manual"})
            memory.save()
    try:
        ensure_client_bridge(client)
    except (RuntimeError, OSError, ValueError) as exc:
        logging.warning("No se pudo iniciar el puente de %s: %s", client, exc)
        raise HTTPException(503, str(exc) if isinstance(exc, RuntimeError) else
                            "No se pudo iniciar la conexión de WhatsApp.") from exc
    save_credentials(client, "whatsapp", {"WHATSAPP_PROVIDER": "web"})
    start_inbox_worker(_api()._process_inbound_messages)
    return whatsapp_estado(request, client)


@router.post("/api/conectar/whatsapp/numero")
def whatsapp_numero(request: Request, client: str):
    """Deja como número del negocio el que se acaba de vincular. Lo dice WhatsApp, no la persona."""
    _negocio(request, client, cambia=True)
    estado = _estado_whatsapp(client)
    numero = estado["account"]
    if estado["state"] != "ready" or not numero or not 8 <= len(numero) <= 15:
        raise HTTPException(409, "WhatsApp todavía no termina de vincularse.")
    with _estado_lock:
        memory = _memoria()
        ajenos = {_digitos(memory.get_client_agent_profile(o).get("whatsapp_number"))
                  for o in memory.clients if o != client} | {DEFAULT_INBOUND_WHATSAPP_NUMBER}
        if numero in ajenos:
            raise HTTPException(409, "Ese número ya está en uso en otra cuenta. Vincula otro teléfono.")
        perfil = dict(memory.get_client_agent_profile(client))
        if _digitos(perfil.get("whatsapp_number")) != numero:
            _api()._switch_response_mode(memory, client, "manual")
            memory.set_client_agent_profile(client, {**perfil, "whatsapp_number": numero,
                                                     "response_mode": "manual"})
            memory.log("whatsapp_vinculado", client=client)
            memory.save()
    return {"numero": numero}


class Correo(BaseModel):
    correo: str = Field(max_length=200)
    clave: SecretStr
    proveedor: str = Field("", max_length=20)


@router.post("/api/conectar/correo")
def correo_conectar(request: Request, client: str, body: Correo):
    memory = _negocio(request, client, cambia=True)
    try:
        return correo_cliente.conectar(client, body.correo, body.clave.get_secret_value(),
                                       body.proveedor, [c for c in memory.clients if c != client])
    except correo_cliente.CorreoError as exc:
        raise HTTPException(400, str(exc)) from exc


def _borrar_secreto(nombre: str) -> None:
    set_env(nombre, "")      # vacío = ausente para quien lo lee
    save_secret(nombre, "")


@router.post("/api/conectar/correo/quitar")
def correo_quitar(request: Request, client: str):
    _negocio(request, client, cambia=True)
    for campo in FIELDS["email"]:
        _borrar_secreto(secret_key(client, campo))
    return {"conectado": False}


@router.post("/api/conectar/meta/iniciar")
def meta_iniciar(request: Request, client: str):
    _negocio(request, client, cambia=True)
    try:
        return {"url": meta_oauth.url_inicio(client, _usuario(request))}
    except meta_oauth.MetaOAuthError as exc:
        raise HTTPException(409, str(exc)) from exc


class RetornoMeta(BaseModel):
    code: str = Field(min_length=1, max_length=4000)
    state: str = Field(min_length=1, max_length=200)


@router.post("/api/conectar/meta/terminar")
def meta_terminar(request: Request, client: str, body: RetornoMeta):
    from zero.metaads import client_token_key
    _negocio(request, client, cambia=True)
    try:
        token, vigencia = meta_oauth.canjear(client, _usuario(request), body.code, body.state)
    except meta_oauth.MetaOAuthError as exc:
        raise HTTPException(400, str(exc)) from exc
    set_env(client_token_key(client), token)
    save_secret(client_token_key(client), token)
    vence = None if vigencia is None else (
        datetime.now(timezone.utc) + timedelta(seconds=vigencia)).isoformat()
    _guardar_meta(client, token_vence=vence)
    return {"autorizado": True}


def _guardar_meta(client: str, **cambios) -> None:
    with _estado_lock:
        memory = _memoria()
        meta = dict(memory.get_client_meta(client))
        for clave, valor in cambios.items():
            if valor is None:
                meta.pop(clave, None)
            else:
                meta[clave] = valor
        memory.set_client_meta(client, meta)
        memory.save()


def _token_meta(client: str) -> str:
    token = _api_token_meta(client)
    if not token:
        raise HTTPException(409, "Primero conecta tu cuenta de Facebook.")
    return token


def _leer_meta(leer):
    try:
        return leer()
    except RuntimeError as exc:
        logging.warning("Meta no respondió al listar cuentas: %s", exc)
        raise HTTPException(502, "Meta no respondió. Vuelve a conectar tu cuenta o prueba más tarde.") from exc


@router.get("/api/conectar/meta/opciones")
def meta_opciones(request: Request, client: str):
    """Lo que la persona puede elegir con un clic: sus cuentas de anuncios y sus formularios."""
    from zero.metaads import list_ad_accounts
    memory = _negocio(request, client)
    token, meta = _token_meta(client), memory.get_client_meta(client)
    return {"cuentas": _leer_meta(lambda: list_ad_accounts(token)), "cuenta": meta.get("ad_account"),
            "formularios": _leer_meta(lambda: meta_oauth.formularios(token)),
            "elegidos": list(meta.get("lead_form_ids") or [])}


class EleccionMeta(BaseModel):
    cuenta: str = Field("", max_length=40)
    formularios: List[str] = Field(default_factory=list, max_length=200)


@router.post("/api/conectar/meta/elegir")
def meta_elegir(request: Request, client: str, body: EleccionMeta):
    """Solo se acepta algo que el token del negocio puede ver: nunca un ID escrito a mano."""
    from zero.metaads import list_ad_accounts
    _negocio(request, client, cambia=True)
    token = _token_meta(client)
    cuenta = _digitos(body.cuenta)
    if cuenta and cuenta not in {_digitos(c.get("id")) for c in _leer_meta(lambda: list_ad_accounts(token))}:
        raise HTTPException(400, "Esa cuenta publicitaria no aparece en tu Facebook.")
    if body.formularios and not set(body.formularios) <= {
            f["id"] for f in _leer_meta(lambda: meta_oauth.formularios(token))}:
        raise HTTPException(400, "Ese formulario no aparece en tus páginas.")
    with _estado_lock:
        memory = _memoria()
        if cuenta and any(_digitos((d.get("meta") or {}).get("ad_account")) == cuenta
                          for o, d in memory.clients.items() if o != client):
            raise HTTPException(409, "Esa cuenta publicitaria ya está en uso en otra cuenta.")
        ids = _api()._validated_form_ids(memory, client, body.formularios, generic_conflict=True)
        _guardar_meta(client, ad_account=f"act_{cuenta}" if cuenta else None, lead_form_ids=ids,
                      lead_platform="instagram" if ids else None)
    return _resumen(_memoria(), client)


@router.post("/api/conectar/meta/quitar")
def meta_quitar(request: Request, client: str):
    from zero.metaads import client_token_key
    _negocio(request, client, cambia=True)
    _borrar_secreto(client_token_key(client))
    _guardar_meta(client, ad_account=None, token_vence=None, lead_form_ids=None, lead_platform=None)
    return {"autorizado": False}


class Encender(BaseModel):
    activo: bool


@router.post("/api/conectar/encender")
def encender(request: Request, client: str, body: Encender):
    memory = _negocio(request, client, cambia=True)
    if body.activo:
        faltan = _resumen(memory, client)["faltan"]
        if faltan:
            raise HTTPException(409, "Para encender tu agente falta " + ", ".join(faltan) + ".")
    with _estado_lock:
        r = _api().set_whatsapp_response_mode(client, _api().ResponseModeBody(
            response_mode="automatic" if body.activo else "manual"))
    return {"encendido": body.activo, "chats_en_pausa": r["paused_chats"]}


# --- la contraseña propia ---------------------------------------------------------

class Contrasena(BaseModel):
    actual: SecretStr = Field(max_length=200)
    nueva: SecretStr = Field(max_length=200)


@router.post("/api/conectar/contrasena")
def cambiar_contrasena(request: Request, body: Contrasena):
    """El negocio cambia su propia contraseña. Cierra sus otras sesiones y devuelve una nueva
    para esta. Los fallos usan el mismo freno que el ingreso, y son 400: un 401 lo sacaría."""
    identidad = getattr(request.state, "auth", None) or {}
    if identidad.get("source") != "local" or identidad.get("role") != "cliente":
        raise HTTPException(403, "Esta opción es solo para la cuenta de un negocio.")
    panel, usuario = _api(), identidad["username"]
    actual, nueva = body.actual.get_secret_value(), body.nueva.get_secret_value()
    ip = panel._client_ip(request)
    freno = usuario.lower()
    claves = ("u:" + freno, "ip:" + ip, "p:" + repr((freno, ip)))
    with _accesos_lock:
        if panel._login_blocked(*claves, ip) > 0:
            raise HTTPException(429, "Demasiados intentos. Espera unos minutos.")
        if not auth.verify_password(usuario, actual):
            panel._login_register_fail(*claves)
            raise HTTPException(400, "La contraseña actual no es correcta.")
        if len(nueva) < LOCAL_LOGIN_MIN_PASSWORD_LEN:
            raise HTTPException(400, f"La nueva debe tener al menos {LOCAL_LOGIN_MIN_PASSWORD_LEN} caracteres.")
        if nueva == actual:
            raise HTTPException(400, "La nueva tiene que ser distinta de la actual.")
        try:
            auth.add_user(usuario, nueva, role="cliente", clients=identidad["clients"])
        except (OSError, ValueError) as exc:
            raise HTTPException(409, "No se pudo guardar la contraseña. Sigue sirviendo la actual.") from exc
        panel._login_register_success(claves[0], claves[2], ip)   # como al entrar: borra sus fallos
        return {"token": auth.make_token(usuario)}


# --- administración: accesos y saldo (solo admin) --------------------------------

def _con_acceso(client: str) -> List[str]:
    return sorted(u for u, r in auth._load_users().items()
                  if isinstance(r, dict) and r.get("role") == "cliente" and r.get("clients") == [client])


@router.get("/api/accesos")
def accesos(client: str):
    memory = _memoria()
    if client not in memory.clients:
        raise HTTPException(404, _api()._CLIENT_NOT_FOUND)
    return {"client": client, "administrado": _fijo(client), "usuarios": _con_acceso(client),
            "saldo": saldo.estado(client), "cobertura": saldo.cobertura(memory)}


class Acceso(BaseModel):
    usuario: str = Field(max_length=40)
    confirmar: bool = False


@router.post("/api/accesos")
def crear_acceso(client: str, body: Acceso):
    """Crea la cuenta del negocio (o le cambia la clave) y lo deja con saldo, que parte en cero.
    La contraseña se muestra esta única vez."""
    memory = _memoria()
    if client not in memory.clients:
        raise HTTPException(404, _api()._CLIENT_NOT_FOUND)
    if _fijo(client):
        raise HTTPException(409, "Este negocio tiene un plan fijo; no funciona con saldo.")
    usuario = body.usuario.strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{3,40}", usuario):
        raise HTTPException(400, "El usuario lleva entre 3 y 40 letras sin tilde, números o guiones.")
    if not auth.auth_enabled():
        # Crear el primer usuario enciende el login: dejaría fuera al administrador.
        raise HTTPException(409, "Primero crea tu propia cuenta de administrador.")
    nuevo = not planes.es_prepago(memory, client)
    if nuevo and not body.confirmar and _resumen(memory, client)["encendido"]:
        return {"creado": False, "aviso": "Este agente está atendiendo con su plan mensual. Al crear el "
                "acceso pasa a funcionar con saldo, que parte en cero: deja de contestar hasta que le "
                "sumes conversaciones."}
    clave = secrets.token_urlsafe(12)
    with _accesos_lock:
        try:
            existentes = {u.lower(): u for u in auth._read_users()}
            if usuario in existentes and existentes[usuario] not in _con_acceso(client):
                raise HTTPException(409, "Ese usuario ya existe. Elige otro.")
            saldo.activar(client)
            try:
                auth.add_user(existentes.get(usuario, usuario), clave, role="cliente", clients=[client])
            except BaseException:
                if nuevo:
                    saldo.desactivar(client)     # sin usuario, el negocio sigue como estaba
                raise
        except saldo.SaldoError as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, "No se pudo guardar el usuario. Revisa users.json.") from exc
    with _estado_lock:
        memory = _memoria()
        memory.clients[client]["prepago"] = True     # ver planes.es_prepago
        memory.save()
    return {"creado": True, "usuario": usuario, "clave": clave, "saldo": saldo.estado(client)}


@router.post("/api/accesos/quitar")
def quitar_acceso(client: str, body: Acceso):
    with _accesos_lock:
        if body.usuario not in _con_acceso(client):
            raise HTTPException(404, "Ese acceso no existe.")
        auth.remove_user(body.usuario)
    return {"usuarios": _con_acceso(client)}


class Recarga(BaseModel):
    cantidad: int
    nota: str = Field("", max_length=200)
    clave: str = Field(min_length=8, max_length=80)   # la genera el panel: un doble clic no suma dos veces
    confirmar: bool = False


@router.post("/api/saldo")
def recargar(request: Request, client: str, body: Recarga):
    """Suma conversaciones. Si el saldo real no las cubre (o no se sabe), pide confirmar."""
    memory = _memoria()
    if client not in memory.clients:
        raise HTTPException(404, _api()._CLIENT_NOT_FOUND)
    if body.cantidad > 0 and not body.confirmar:
        cobertura = saldo.cobertura(memory, extra=body.cantidad)
        if cobertura["alcanza"] is not True:
            return {"aplicada": False, "cobertura": cobertura}
    try:
        cuenta = saldo.cargar(client, body.cantidad, _usuario(request), nota=body.nota, clave=body.clave)
    except saldo.SaldoError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"aplicada": True, "saldo": cuenta, "cobertura": saldo.cobertura(memory)}
