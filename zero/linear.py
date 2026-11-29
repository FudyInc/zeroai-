"""Linear: el backlog donde el equipo manda los pedidos que el agente no resolvió.

Solo stdlib. La key se lee del entorno en cada llamada (LINEAR_API_KEY, key
personal: va en `Authorization` sin "Bearer"). Sin key no hay mock: quien llama
debe revisar `configurado()` y avisar el motivo.
"""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

from .config import (LINEAR_API_URL, LINEAR_LABEL_PEDIDO, LINEAR_PII_MASK,
                     LINEAR_PII_PATTERNS, LINEAR_TEAM_KEY, LINEAR_TIMEOUT_SECONDS)

_TEAM_ID_CACHE: Dict[str, str] = {}
_LABEL_ID_CACHE: Dict[str, Optional[str]] = {}
_PII = [re.compile(p) for p in LINEAR_PII_PATTERNS]


class LinearError(RuntimeError):
    """Falla de Linear con un mensaje corto; nunca incluye la key."""


def enmascarar(texto: str) -> str:
    """Oculta emails, teléfonos y RUT: Linear es un servicio externo."""
    for patron in _PII:
        texto = patron.sub(LINEAR_PII_MASK, texto)
    return texto


def _key() -> str:
    return os.environ.get("LINEAR_API_KEY", "").strip()


def configurado() -> bool:
    return bool(_key())


def _gql(query: str, variables: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    key = _key()
    if not key:
        raise LinearError("Linear no está configurado: falta LINEAR_API_KEY")
    body = json.dumps({"query": query, "variables": variables or {}}).encode("utf-8")
    req = urllib.request.Request(
        LINEAR_API_URL, data=body, method="POST",
        headers={"Authorization": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=LINEAR_TIMEOUT_SECONDS) as r:
            raw = r.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        raise LinearError(f"Linear HTTP {e.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise LinearError("no pude contactar a Linear") from None
    try:
        data = json.loads(raw)
    except ValueError:
        raise LinearError("Linear respondió algo que no es JSON") from None
    if not isinstance(data, dict):
        raise LinearError("Linear respondió con una forma inesperada")
    if data.get("errors"):
        first = data["errors"][0] if isinstance(data["errors"], list) and data["errors"] else {}
        msg = str(first.get("message", "error desconocido") if isinstance(first, dict) else first)
        raise LinearError(f"Linear: {msg[:200].replace(key, '***')}")
    return data.get("data") or {}


def team_id(key: str = LINEAR_TEAM_KEY) -> str:
    if key in _TEAM_ID_CACHE:
        return _TEAM_ID_CACHE[key]
    data = _gql("query { teams { nodes { id key } } }")
    for t in (data.get("teams") or {}).get("nodes") or []:
        if t.get("key") == key:
            _TEAM_ID_CACHE[key] = t["id"]
            return t["id"]
    raise LinearError(f"Linear: no existe el equipo {key}")


def label_id(nombre: str = LINEAR_LABEL_PEDIDO) -> Optional[str]:
    """Id de la etiqueta, o None si no existe (el issue se crea sin etiqueta)."""
    if nombre in _LABEL_ID_CACHE:
        return _LABEL_ID_CACHE[nombre]
    data = _gql("query { issueLabels(first: 100) { nodes { id name } } }")
    for lb in (data.get("issueLabels") or {}).get("nodes") or []:
        if str(lb.get("name", "")).lower() == nombre.lower():
            _LABEL_ID_CACHE[nombre] = lb["id"]
            return lb["id"]
    logging.info("Linear: no existe la etiqueta %r; los issues se crean sin etiqueta", nombre)
    _LABEL_ID_CACHE[nombre] = None
    return None


def _issue(payload: Any) -> Dict[str, str]:
    node = payload.get("issue") if isinstance(payload, dict) and payload.get("success") else None
    if not isinstance(node, dict) or not node.get("id"):
        raise LinearError("Linear no devolvió el issue")
    return {"id": node["id"], "identifier": node.get("identifier", ""), "url": node.get("url", "")}


def crear_issue(titulo: str, descripcion: str) -> Dict[str, str]:
    entrada: Dict[str, Any] = {"teamId": team_id(), "title": titulo, "description": descripcion}
    etiqueta = label_id()
    if etiqueta:
        entrada["labelIds"] = [etiqueta]
    data = _gql("mutation($input: IssueCreateInput!) { issueCreate(input: $input) "
                "{ success issue { id identifier url } } }", {"input": entrada})
    return _issue(data.get("issueCreate"))


def actualizar_issue(issue_id: str, descripcion: str) -> Dict[str, str]:
    data = _gql("mutation($id: String!, $input: IssueUpdateInput!) { issueUpdate(id: $id, "
                "input: $input) { success issue { id identifier url } } }",
                {"id": issue_id, "input": {"description": descripcion}})
    return _issue(data.get("issueUpdate"))
