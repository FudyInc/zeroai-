"""Puerta única a los datos del negocio de un cliente.

El motor no debe leer la ficha, el catálogo, las reglas por cliente ni (luego)
el stock por caminos distintos: todo pasa por `client_data(memory, client_id)`.
Hoy envuelve SessionMemory y config.py sin cambiar dónde se guarda nada; cuando
el stock real o un MCP entren, entran por aquí y el motor no se entera.
"""

from __future__ import annotations

from typing import Any, Dict, List

from .config import (CLIENT_DISPLAY_NAMES, ONBOARDING_LOCKED_CLIENTS, QUOTE_REVIEW_REQUIRED_CLIENT_IDS,
                     WHATSAPP_OWNER_PHONE_HANDOFF_CLIENTS, WHATSAPP_SILENT_REVIEW_CLIENTS)

_STOCK_MARK = " Stock: "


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

    def rules(self) -> dict:
        cid = self.client_id or ""     # el motor tolera client_id vacío; aquí también
        return {
            "quote_review_required": cid in QUOTE_REVIEW_REQUIRED_CLIENT_IDS,
            "silent_review": cid in WHATSAPP_SILENT_REVIEW_CLIENTS,
            "owner_phone_handoff": cid in WHATSAPP_OWNER_PHONE_HANDOFF_CLIENTS,
            "display_name": CLIENT_DISPLAY_NAMES.get(cid, cid),
            "onboarding_locked": cid in ONBOARDING_LOCKED_CLIENTS,
            "review_group_env": f"{cid.upper()}_REVIEW_GROUP_ID",
        }


def client_data(memory: Any, client_id: str) -> MemoryClientData:
    return MemoryClientData(memory, client_id)
