"""Puerta única a los datos del negocio de un cliente.

El motor no debe leer la ficha, el catálogo, las reglas por cliente ni (luego)
el stock por caminos distintos: todo pasa por `client_data(memory, client_id)`.
Hoy envuelve SessionMemory y config.py sin cambiar dónde se guarda nada; cuando
el stock real o un MCP entren, entran por aquí y el motor no se entera.
"""

from __future__ import annotations

import copy
import logging
import os
import sys
from typing import Any, Dict, List

from . import config
from .config import (CLIENT_DISPLAY_NAMES, ONBOARDING_LOCKED_CLIENTS, QUOTE_REVIEW_REQUIRED_CLIENT_IDS,
                     WHATSAPP_SILENT_REVIEW_CLIENTS)

log = logging.getLogger("zero.client_data")

_STOCK_MARK = " Stock: "


def default_quote_mode(client_id: str) -> str:
    """Modo de cotización de un cliente sin `quote_mode` guardado. PoolEdge nunca da precio
    suelto («precios» pasa a «manual»); `QUOTE_MODE_POR_CLIENTE` fija excepciones."""
    return effective_quote_mode(client_id, {})


def effective_quote_mode(client_id: str, profile: Dict[str, Any]) -> str:
    """El modo que el agente aplica de verdad: el del perfil, o el default del cliente.
    Las empresas de revisión obligatoria degradan «precios» a «manual», y el cargo puede
    degradar el modo (config.CARGOS_AGENTE[cargo]["quote_mode_degradado"]: Atención no
    adjunta presupuestos calculados)."""
    mode = (profile or {}).get("quote_mode") or config.QUOTE_MODE_POR_CLIENTE.get(
        client_id or "", config.QUOTE_MODE_DEFAULT)
    mode = config.CARGOS_AGENTE[effective_cargo(client_id, profile)]["quote_mode_degradado"].get(
        mode, mode)
    if mode == "precios" and (client_id or "") in QUOTE_REVIEW_REQUIRED_CLIENT_IDS:
        return "manual"
    return mode


def effective_cargo(client_id: str, profile: Dict[str, Any]) -> str:
    """El cargo que el agente aplica de verdad (config.CARGOS_AGENTE).

    Los clientes de CARGO_POR_CLIENTE lo tienen fijo (PoolEdge, siempre «ventas»); el resto,
    el del perfil si es un cargo conocido, o CARGO_DEFAULT."""
    cid = client_id or ""
    if cid in config.CARGO_POR_CLIENTE:
        return config.CARGO_POR_CLIENTE[cid]
    cargo = (profile or {}).get("cargo")
    return cargo if cargo in config.CARGOS_AGENTE else config.CARGO_DEFAULT


def default_cargo(client_id: str) -> str:
    """Cargo de un cliente sin `cargo` guardado en su perfil."""
    return effective_cargo(client_id, {})


def _default(nombre: str, client_id: str = "") -> Any:
    try:
        constante = config.REGLAS_CLIENTE_DEFAULT[nombre]
    except KeyError:
        raise KeyError(f"regla de cliente desconocida: {nombre!r}") from None
    propias = config.REGLAS_CLIENTE_PROPIAS.get(client_id, {})
    return getattr(config, propias.get(nombre, constante))


def regla_default(nombre: str, client_id: str = "") -> Any:
    """Valor de config que se recupera al quitar la sobrescritura del cliente."""
    return copy.deepcopy(_default(nombre, client_id))


def _calza(valor: Any, default: Any, cero: bool = False) -> bool:
    """La sobrescritura tiene la misma forma que el default (bool y número no se mezclan).
    Los números deben ser finitos y > 0 (>= 0 si `cero`): NaN/inf romperían un timedelta y
    0 o un negativo darían horas o tarifas sin sentido. Un dict vacío solo calza si su
    default también es vacío."""
    if isinstance(default, bool):
        return isinstance(valor, bool)
    if isinstance(default, (int, float)):
        return (isinstance(valor, (int, float)) and not isinstance(valor, bool)
                and valor <= sys.float_info.max and (valor >= 0 if cero else valor > 0))
    if isinstance(default, dict):
        muestra = next(iter(default.values()), None)
        return isinstance(valor, dict) and (not default or bool(valor)) and all(
            isinstance(k, str) and (muestra is None or _calza(v, muestra)) for k, v in valor.items())
    return isinstance(valor, type(default))


def reglas_validas(nombre: str, valor: Any) -> bool:
    """¿`valor` sirve como sobrescritura de la regla `nombre`? KeyError si la regla no existe."""
    if nombre == "despacho_por_comuna":
        return isinstance(valor, dict) and all(
            isinstance(comuna, str) and comuna.strip() and type(clp) is int and clp > 0
            for comuna, clp in valor.items())
    return _calza(valor, _default(nombre), nombre in config.REGLAS_CLIENTE_ADMITEN_CERO)


def regla_de(data: Any, nombre: str) -> Any:
    """Regla del cliente. Los helpers históricos de PoolEdge admiten llamadas sin data."""
    return data.regla(nombre) if data is not None else regla_default(nombre, "losetaschile")


class MemoryClientData:
    def __init__(self, memory: Any, client_id: str):
        self.memory = memory
        self.client_id = client_id

    def knowledge(self) -> str:
        return self.memory.get_client_knowledge(self.client_id)

    def faq(self) -> Dict[str, str]:
        from .onboarding import faq_entries  # onboarding importa esta puerta; evita el ciclo
        return faq_entries(self.knowledge())

    def catalog(self) -> List[dict]:
        return self.price().get("items", [])

    def price(self) -> dict:
        from .quotes import client_pricing
        return client_pricing(self.client_id, self.price_raw())

    def price_raw(self) -> dict:
        return self.memory.get_client_pricing(self.client_id)

    def stock(self) -> Dict[str, str]:
        """{nombre: texto} de las líneas del catálogo con «Stock: X.»; {} si no hay."""
        from .onboarding import section_text
        out: Dict[str, str] = {}
        for line in section_text(self.knowledge(), "catalogo").splitlines():
            head, mark, tail = line.partition(_STOCK_MARK)
            if not line.startswith("- ") or not mark:
                continue
            name = head[2:].split(": precio ", 1)[0].strip()
            text = tail.strip()
            out[name] = text[:-1] if text.endswith(".") else text
        return out

    def regla_declarada(self, nombre: str) -> bool:
        """True si el negocio escribió esa regla (válida); el default de config no cuenta."""
        reglas = self.memory.clients.get(self.client_id, {}).get("reglas")
        return isinstance(reglas, dict) and nombre in reglas and reglas_validas(nombre, reglas[nombre])

    def regla(self, nombre: str) -> Any:
        """Regla de negocio: la sobrescritura del cliente si es válida, si no el default de config.
        Un dato mal cargado nunca rompe un mensaje: se avisa y se usa el default."""
        default = _default(nombre, self.client_id)    # KeyError claro si el nombre no existe
        # copia: un llamador que mute un dict no debe contaminar el default global de config
        reglas = self.memory.clients.get(self.client_id, {}).get("reglas")
        if not isinstance(reglas, dict) or nombre not in reglas:
            return copy.deepcopy(default)
        valor = reglas[nombre]
        if not reglas_validas(nombre, valor):
            log.warning("regla %r de %r ignorada: %r no calza con el tipo del default",
                        nombre, self.client_id, valor)
            return copy.deepcopy(default)
        return copy.deepcopy(valor)

    def review_group_id(self) -> str:
        """Id @g.us del grupo de revisión del cliente; "" si no tiene. Vive en el entorno
        (<CLIENTE>_REVIEW_GROUP_ID) porque el puente de WhatsApp y el parser del webhook
        también lo leen de ahí: una sola fuente."""
        return (os.environ.get(self.rules()["review_group_env"]) or "").strip()

    def derivacion(self) -> dict:
        """Adónde va una consulta que queda para una persona y cuánto calla el agente.

        {"excluido", "grupo", "whatsapp_dueno", "pausa_horas"}. El grupo vive en el entorno
        (`review_group_id`); el WhatsApp del dueño y la pausa, en el perfil del agente
        (`derivacion_whatsapp_dueno`, `derivacion_pausa_horas`). Un dato mal cargado no rompe
        nada: se ignora y queda el default de config."""
        perfil = self.memory.get_client_agent_profile(self.client_id) if self.client_id else {}
        digitos = "".join(c for c in str(perfil.get("derivacion_whatsapp_dueno") or "") if c.isdigit())
        pausa = perfil.get("derivacion_pausa_horas")
        if (isinstance(pausa, bool) or not isinstance(pausa, (int, float))
                or not 0 <= pausa <= config.DERIVACION_PAUSA_MAX_HORAS):
            pausa = config.DERIVACION_PAUSA_HORAS
        return {
            "excluido": (self.client_id or "") in config.DERIVACION_CLIENTES_EXCLUIDOS,
            "grupo": self.review_group_id(),
            "whatsapp_dueno": digitos if (config.WHATSAPP_DIGITOS_MIN <= len(digitos)
                                          <= config.WHATSAPP_DIGITOS_MAX) else "",
            "pausa_horas": float(pausa),
        }

    def rules(self) -> dict:
        cid = self.client_id or ""     # el motor tolera client_id vacío; aquí también
        return {
            "quote_review_required": cid in QUOTE_REVIEW_REQUIRED_CLIENT_IDS,
            "silent_review": cid in WHATSAPP_SILENT_REVIEW_CLIENTS,
            "owner_phone_handoff": config.owner_phone_handoff_enabled(cid),
            "display_name": CLIENT_DISPLAY_NAMES.get(cid, cid),
            "onboarding_locked": cid in ONBOARDING_LOCKED_CLIENTS,
            "review_group_env": f"{cid.upper()}_REVIEW_GROUP_ID",
        }


def client_data(memory: Any, client_id: str) -> MemoryClientData:
    return MemoryClientData(memory, client_id)
