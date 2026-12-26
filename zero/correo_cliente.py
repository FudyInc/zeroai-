"""Conectar el correo de un negocio con su dirección y una clave de aplicación.

El negocio no escribe servidores ni puertos: salen de `config.CORREO_PROVEEDORES`. Antes de
guardar se inicia sesión de verdad (sin enviar nada); una clave que no abre no se guarda.
"""
from __future__ import annotations

import re
import smtplib
import ssl
import threading
import time
from typing import Any, Dict, List, Optional

from .client_integrations import credentials, save_credentials
from .config import CORREO_INTENTOS_MAX, CORREO_INTENTOS_VENTANA_S, CORREO_PROVEEDORES

_CORREO = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
_MICROSOFT = ("outlook.", "hotmail.", "live.", "msn.")


class CorreoError(ValueError):
    """Motivo que se le puede mostrar al negocio."""


_lock = threading.Lock()
_intentos: Dict[str, List[float]] = {}


def _contar_intento(cliente: str) -> None:
    """Probar claves sin límite desde este servidor haría que el proveedor bloquee la IP."""
    ahora = time.monotonic()
    with _lock:
        previos = [t for t in _intentos.get(cliente, []) if ahora - t < CORREO_INTENTOS_VENTANA_S]
        if len(previos) >= CORREO_INTENTOS_MAX:
            raise CorreoError("Demasiados intentos seguidos. Espera unos minutos y prueba de nuevo.")
        _intentos[cliente] = previos + [ahora]


def proveedor_de(correo: str) -> Optional[str]:
    dominio = correo.rsplit("@", 1)[-1].lower()
    return next((p for p, d in CORREO_PROVEEDORES.items() if dominio in d["dominios"]), None)


def _probar(host: str, puerto: int, usuario: str, clave: str) -> None:
    with smtplib.SMTP(host, puerto, timeout=15) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(usuario, clave)


def conectar(cliente: str, correo: str, clave: str, proveedor: str, otros: List[str]) -> Dict[str, Any]:
    correo = correo.strip().lower()
    if not _CORREO.fullmatch(correo):
        raise CorreoError("Escribe un correo válido.")
    if correo.rsplit("@", 1)[1].startswith(_MICROSOFT):
        raise CorreoError("Outlook y Hotmail no permiten conectarse con una clave de aplicación. "
                          "Usa otro correo o escríbenos para ayudarte.")
    # Un dominio propio puede estar en cualquiera: ahí manda lo que el negocio eligió.
    proveedor = proveedor_de(correo) or proveedor
    datos = CORREO_PROVEEDORES.get(proveedor)
    if not datos:
        raise CorreoError("Elige dónde está alojado tu correo.")
    # Google la muestra en grupos de cuatro letras; los espacios no son parte de la clave.
    clave = "".join(clave.split())
    if not clave or len(clave) > 200 or not clave.isascii() or not clave.isprintable():
        raise CorreoError("Pega la clave de aplicación completa.")
    _contar_intento(cliente)
    try:
        _probar(datos["host"], datos["puerto"], correo, clave)
    except smtplib.SMTPAuthenticationError as exc:
        raise CorreoError(f"{datos['nombre']} rechazó la clave. Revisa que sea una clave de "
                          "aplicación, no la contraseña normal del correo.") from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise CorreoError(f"No se pudo contactar a {datos['nombre']}. Prueba de nuevo.") from exc
    # Después de probar la clave: antes, cualquiera podría averiguar qué correos usan otros.
    if any(credentials(o, "email").get("SMTP_FROM", "").lower() == correo for o in otros):
        raise CorreoError("Ese correo ya está en uso en otra cuenta.")
    save_credentials(cliente, "email", {
        "SMTP_HOST": datos["host"], "SMTP_PORT": str(datos["puerto"]),
        "SMTP_USER": correo, "SMTP_PASS": clave, "SMTP_FROM": correo})
    return {"conectado": True, "cuenta": correo}
