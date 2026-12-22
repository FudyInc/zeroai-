"""Lee la planilla de Google de un negocio nuevo, solo lectura.

El negocio comparte su hoja (como Lector) con el correo de la cuenta de servicio y pega
el enlace. Aquí solo se hacen GET a la Sheets API con el ID sacado del enlace: nunca se
abre la dirección que pegaron, así que no sirve para hacer que el servidor visite otra
página. Reutiliza la autenticación de zero/sheets.py (import diferido: trae `cryptography`,
y sin ella el resto del alta debe seguir funcionando).
"""
from __future__ import annotations

import os
import re
import urllib.parse
from typing import Any, Dict, List

from .config import (ONBOARDING_HEADER_SCAN_ROWS, ONBOARDING_MAX_COLUMNS, ONBOARDING_MAX_ROWS,
                     ONBOARDING_MAX_SHEETS, ONBOARDING_RESERVED_SHEET_ENVS,
                     ONBOARDING_XLSX_MAX_EXPANDED_BYTES)
from .onboarding import OnboardingError

_RUTA = re.compile(r"/spreadsheets/(?:u/\d+/)?d/([A-Za-z0-9_-]{20,100})(?:/.*)?")
_ID = re.compile(r"[A-Za-z0-9_-]{20,100}")
SOLO_SHEETS = ("solo se aceptan enlaces de Google Sheets (https://docs.google.com/spreadsheets/…); "
               "si es otra página, copia su texto y pégalo aquí")


def es_enlace(texto: str) -> bool:
    """¿Lo pegado es una dirección (de lo que sea) y no un texto?"""
    t = (texto or "").strip()
    return bool(t) and not re.search(r"\s", t) and bool(
        re.match(r"(?i)[a-z][a-z0-9+.-]*://|www\.|docs\.google\.", t))


def extraer_id(enlace: str) -> str:
    """El ID de la hoja. Cualquier otro sitio, esquema, puerto o usuario se rechaza."""
    try:
        url = urllib.parse.urlsplit((enlace or "").strip())
        limpio = (url.scheme == "https" and url.netloc.lower() == "docs.google.com")
    except ValueError:
        limpio = False
    if not limpio:
        raise OnboardingError(422, SOLO_SHEETS)
    if url.path.startswith("/spreadsheets/d/e/"):
        raise OnboardingError(422, "ese es el enlace de «Publicar en la web»; copia el de la barra de "
                                   "direcciones o el del botón Compartir")
    found = _RUTA.fullmatch(url.path)
    if not found:
        raise OnboardingError(422, SOLO_SHEETS)
    return found[1]


def _letra(columna: int) -> str:
    out = ""
    while columna:
        columna, resto = divmod(columna - 1, 26)
        out = chr(65 + resto) + out
    return out


def _reservadas() -> set:
    return {i for env in ONBOARDING_RESERVED_SHEET_ENVS
            for i in _ID.findall(os.environ.get(env, ""))}


def cuenta() -> Dict[str, Any]:
    """Con qué correo hay que compartir la hoja. Sin cuenta configurada se dice."""
    try:
        from . import sheets
        correo = (sheets._load_key() or {}).get("client_email") or ""
    except ImportError:
        correo = ""
    return {"disponible": bool(correo), "correo": correo}


def _falla(e: Exception) -> OnboardingError:
    codigo = re.match(r"Sheets API (\d{3})", str(e))
    codigo = codigo[1] if codigo else ""
    if codigo in ("403", "404"):
        correo = cuenta()["correo"]
        return OnboardingError(422, "no tengo acceso a esa hoja: en Google Sheets pulsa Compartir y agrega "
                                    f"como Lector a {correo or 'la cuenta de servicio'}; después pega el enlace otra vez")
    if codigo == "400":
        return OnboardingError(422, "Google no pudo abrirla como hoja de cálculo; si es un Excel guardado en Drive, "
                                    "usa Archivo > Guardar como hoja de cálculo de Google, o sube el archivo")
    if codigo == "429":
        return OnboardingError(503, "Google pidió esperar: intenta de nuevo en un minuto")
    return OnboardingError(503, "Google Sheets no respondió; intenta de nuevo o sube el archivo")


def leer(sheet_id: str) -> List[Dict[str, Any]]:
    """Las pestañas de la hoja, con la misma forma que `read_xlsx_sheets`. Las ocultas se
    nombran pero su contenido ni se pide."""
    if sheet_id in _reservadas():
        raise OnboardingError(403, "esa hoja es de uso interno y no se puede importar")
    try:
        from . import sheets
    except ImportError:
        raise OnboardingError(503, "la conexión con Google Sheets no está instalada; sube el archivo")
    token = sheets.get_access_token()
    if not token:
        raise OnboardingError(503, "la conexión con Google Sheets no está configurada; sube el archivo")
    try:
        meta = sheets._request("GET", f"{sheet_id}?fields=sheets(properties)", token) or {}
        hojas: List[Dict[str, Any]] = []
        for s in (meta.get("sheets") or [])[:ONBOARDING_MAX_SHEETS]:
            p = s.get("properties") or {}
            if p.get("sheetType", "GRID") == "GRID":
                hojas.append({"nombre": str(p.get("title") or ""), "oculta": bool(p.get("hidden")),
                              "table": [], "error": ""})
        visibles = [h for h in hojas if not h["oculta"]]
        if visibles:
            # Una fila más que el tope: así se distingue «justo el tope» de «se cortó».
            tope = ONBOARDING_MAX_ROWS + ONBOARDING_HEADER_SCAN_ROWS + 1
            rangos = [("ranges", "'" + h["nombre"].replace("'", "''") + f"'!A1:{_letra(ONBOARDING_MAX_COLUMNS)}{tope}")
                      for h in visibles]
            query = urllib.parse.urlencode(rangos + [("valueRenderOption", "UNFORMATTED_VALUE"),
                                                     ("dateTimeRenderOption", "FORMATTED_STRING")])
            data = sheets._request("GET", f"{sheet_id}/values:batchGet?{query}", token) or {}
            partes = data.get("valueRanges") or []
            if len(partes) != len(visibles):
                raise OnboardingError(503, "Google entregó la hoja incompleta; intenta de nuevo")
            letras = 0
            for h, parte in zip(visibles, partes):
                filas = parte.get("values") or []
                if len(filas) >= tope:
                    h["error"] = f"trae más de {ONBOARDING_MAX_ROWS} filas"
                    continue
                letras += sum(len(str(c)) for f in filas for c in f)
                if letras > ONBOARDING_XLSX_MAX_EXPANDED_BYTES:
                    raise OnboardingError(413, "la hoja es demasiado grande")
                h["table"] = [(n, ["" if c is None else c for c in f])
                              for n, f in enumerate(filas, start=1) if any(str(c).strip() for c in f)]
    except (sheets.SheetsError, OSError, ValueError) as e:
        raise _falla(e)
    if not hojas:
        raise OnboardingError(422, "la hoja no tiene pestañas con datos")
    return hojas


# --- a qué negocio pertenece cada hoja -----------------------------------------
# La cuenta de servicio es una sola y ve las hojas de todos los negocios que la compartieron.
# Al confirmar, la hoja queda anotada en el negocio; desde ahí ningún otro la puede importar.

def verificar_dueno(memory: Any, client: str, sheet_id: str) -> None:
    for otro, ficha in memory.clients.items():
        if otro != client and sheet_id in (ficha.get("hojas_google") or []):
            raise OnboardingError(403, "esa hoja ya pertenece a otro negocio; revisa el enlace")


def anotar_dueno(memory: Any, client: str, sheet_id: str) -> None:
    hojas = memory.clients.setdefault(client, {}).setdefault("hojas_google", [])
    if sheet_id not in hojas:
        hojas.append(sheet_id)
