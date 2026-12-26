"""«Conectar con Facebook»: autorizar Meta Ads e Instagram sin copiar tokens a mano.

Meta devuelve a la persona a la página del panel con un código; el panel lo entrega al
servidor con su sesión iniciada. Así el código solo sirve a quien abrió la conexión: un enlace
armado por otro no puede dejar la cuenta de Meta de alguien en un negocio ajeno.
"""
from __future__ import annotations

import logging
import json
import os
import secrets
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from .config import (META_OAUTH_ESTADO_TTL_S, META_OAUTH_PERMISOS, META_OAUTH_RETORNO,
                     META_OAUTH_VERSION)


class MetaOAuthError(RuntimeError):
    """Motivo que se puede mostrar; nunca lleva el código, el token ni el secreto."""


_lock = threading.Lock()
_estados: Dict[str, Tuple[str, str, float]] = {}   # estado -> (cliente, usuario, vence)


def _app() -> Tuple[str, str]:
    return (os.environ.get("META_APP_ID") or "").strip(), (os.environ.get("META_APP_SECRET") or "").strip()


def disponible() -> bool:
    return all(_app())


def _retorno() -> str:
    return (os.environ.get("META_OAUTH_RETORNO") or META_OAUTH_RETORNO).strip()


def url_inicio(cliente: str, usuario: str) -> str:
    if not disponible():
        raise MetaOAuthError("La conexión con Meta todavía no está habilitada.")
    estado, ahora = secrets.token_urlsafe(32), time.monotonic()
    with _lock:
        for viejo in [e for e, (_, _, vence) in _estados.items() if vence < ahora]:
            del _estados[viejo]
        _estados[estado] = (cliente, usuario, ahora + META_OAUTH_ESTADO_TTL_S)
    return f"https://www.facebook.com/{META_OAUTH_VERSION}/dialog/oauth?" + urllib.parse.urlencode({
        "client_id": _app()[0], "redirect_uri": _retorno(), "state": estado,
        "response_type": "code", "scope": ",".join(META_OAUTH_PERMISOS)})


def _pedir_token(params: Dict[str, str]) -> Dict[str, Any]:
    url = f"https://graph.facebook.com/{META_OAUTH_VERSION}/oauth/access_token?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            datos = json.load(r)
    except (OSError, ValueError):
        # `from None`: la excepción original puede llevar la URL, y la URL lleva el secreto.
        raise MetaOAuthError("Meta no aceptó la conexión. Vuelve a intentarlo.") from None
    if not isinstance(datos, dict) or not isinstance(datos.get("access_token"), str):
        raise MetaOAuthError("Meta no entregó el permiso. Vuelve a intentarlo.")
    return datos


def canjear(cliente: str, usuario: str, codigo: str, estado: str) -> Tuple[str, Optional[int]]:
    """(token de larga duración, segundos de vigencia). El estado sirve una sola vez."""
    with _lock:
        guardado = _estados.pop(estado, None)
    if not guardado or guardado[:2] != (cliente, usuario) or guardado[2] < time.monotonic():
        raise MetaOAuthError("La conexión venció. Presiona «Conectar con Facebook» otra vez.")
    app_id, secreto = _app()
    corto = _pedir_token({"client_id": app_id, "client_secret": secreto,
                          "redirect_uri": _retorno(), "code": codigo})
    largo = _pedir_token({"grant_type": "fb_exchange_token", "client_id": app_id,
                          "client_secret": secreto, "fb_exchange_token": corto["access_token"]})
    vigencia = largo.get("expires_in")
    return largo["access_token"], vigencia if isinstance(vigencia, int) and vigencia > 0 else None


def formularios(token: str) -> List[Dict[str, Any]]:
    """Formularios de clientes potenciales de las páginas que la persona administra."""
    from .metaads import _graph_pages
    salida = []
    for pagina in _graph_pages("me/accounts", token, {
            "fields": "id,name,access_token,instagram_business_account{username}", "limit": 50}):
        if not pagina.get("access_token") or not str(pagina.get("id") or "").isdigit():
            continue
        instagram = (pagina.get("instagram_business_account") or {}).get("username")
        try:
            propios = _graph_pages(f"{pagina['id']}/leadgen_forms", pagina["access_token"],
                                   {"fields": "id,name,status", "limit": 100})
        except RuntimeError:   # una página sin permiso no esconde las demás
            logging.warning("Meta no dejó leer los formularios de una página")
            continue
        for f in propios:
            salida.append({"id": str(f.get("id") or ""), "nombre": f.get("name") or "Sin nombre",
                           "activo": f.get("status") == "ACTIVE", "pagina": pagina.get("name") or "",
                           "instagram": instagram})
    return salida
