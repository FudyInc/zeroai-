"""La puerta única de datos del cliente (zero/client_data.py).

Se protege: que cada método devuelva lo mismo que la lectura directa que
reemplaza, que el IVA fijo se aplique solo a los clientes de config, que
rules() refleje los conjuntos de config.py, y que el motor no vuelva a leer
ficha/precios por fuera de la puerta.

Run: python3 -m unittest tests.test_client_data -v
"""
from __future__ import annotations

import unittest
from pathlib import Path

from zero import config
from zero.client_data import client_data
from zero.memory import SessionMemory
from zero.onboarding import render_section
from zero.quotes import client_pricing

ROWS = [
    {"nombre": "Loseta A", "precio": 1000, "unidad": "m2", "stock": "1.200 m2"},
    {"nombre": "Loseta B", "precio": 2500},
]
FAQ = [{"pregunta": "¿Hacen envíos?", "respuesta": "Sí, a todo Chile."}]
PRICING = {"currency": "CLP", "iva_rate": 0.19,
           "items": [{"id": "a", "name": "Loseta A", "unit_price": 1000},
                     {"id": "b", "name": "Loseta B", "unit_price": 2500}]}
FIXED = next(iter(config.CLIENT_FIXED_IVA_RATES))


def _memory(cid: str) -> SessionMemory:
    m = SessionMemory(None)
    ficha = "Somos un negocio.\n\n" + render_section("catalogo", ROWS) + "\n\n" + render_section("faq", FAQ)
    m.set_client_knowledge(cid, ficha)
    m.set_client_pricing(cid, PRICING)
    return m


class ClientDataTest(unittest.TestCase):
    def test_knowledge_y_default(self):
        m = _memory("acme")
        self.assertEqual(client_data(m, "acme").knowledge(), m.get_client_knowledge("acme"))
        self.assertEqual(client_data(m, "otro").knowledge(), "")

    def test_faq(self):
        faq = client_data(_memory("acme"), "acme").faq()
        self.assertEqual(list(faq.values()), ["Sí, a todo Chile."])

    def test_stock(self):
        self.assertEqual(client_data(_memory("acme"), "acme").stock(), {"Loseta A": "1.200 m2"})
        self.assertEqual(client_data(SessionMemory(None), "acme").stock(), {})

    def test_price_raw_y_catalog(self):
        m = _memory("acme")
        cd = client_data(m, "acme")
        self.assertEqual(cd.price_raw(), m.get_client_pricing("acme"))
        self.assertEqual([i["name"] for i in cd.catalog()], ["Loseta A", "Loseta B"])

    def test_price_iva_fijo_solo_para_su_cliente(self):
        m = _memory(FIXED)
        m.set_client_pricing("acme", PRICING)
        self.assertEqual(client_data(m, FIXED).price()["iva_rate"], config.CLIENT_FIXED_IVA_RATES[FIXED])
        self.assertEqual(client_data(m, "acme").price(), client_pricing("acme", PRICING))
        self.assertEqual(client_data(m, "acme").price()["iva_rate"], 0.19)

    def test_rules_reflejan_config(self):
        for cid in ({"", "acme"} | set(config.QUOTE_REVIEW_REQUIRED_CLIENT_IDS)
                    | set(config.WHATSAPP_SILENT_REVIEW_CLIENTS)
                    | set(config.WHATSAPP_OWNER_PHONE_HANDOFF_EXCLUIDOS)
                    | set(config.ONBOARDING_LOCKED_CLIENTS)):
            r = client_data(SessionMemory(None), cid).rules()
            self.assertEqual(r["quote_review_required"], cid in config.QUOTE_REVIEW_REQUIRED_CLIENT_IDS)
            self.assertEqual(r["silent_review"], cid in config.WHATSAPP_SILENT_REVIEW_CLIENTS)
            self.assertEqual(r["owner_phone_handoff"], bool(cid) and cid not in config.WHATSAPP_OWNER_PHONE_HANDOFF_EXCLUIDOS)
            self.assertEqual(r["onboarding_locked"], cid in config.ONBOARDING_LOCKED_CLIENTS)
            self.assertEqual(r["display_name"], config.CLIENT_DISPLAY_NAMES.get(cid, cid))
            self.assertEqual(r["review_group_env"], f"{cid.upper()}_REVIEW_GROUP_ID")


class LecturaDirectaGuardTest(unittest.TestCase):
    """Parte A migró OUTREACH, TRACKER, CONCIERGE, price() y rules(); la parte B
    migró el resto de orchestrator.py y losetas_review.py (el pricing crudo del
    flujo PoolEdge va por price_raw()). Tope 0 en ambos. attention.py conserva
    sus lecturas a propósito: son el read-modify-write de enseñar a la ficha."""
    MAX_ORCHESTRATOR = 0
    MAX_LOSETAS_REVIEW = 0

    def test_orchestrator_no_vuelve_a_leer_directo(self):
        # Cuenta LLAMADAS reales (ast), no menciones en comentarios o docstrings. Es
        # igualdad a propósito: al migrar una lectura hay que bajar el tope aquí.
        import ast
        src = (Path(__file__).resolve().parent.parent / "zero" / "orchestrator.py").read_text(encoding="utf-8")
        found = sum(1 for n in ast.walk(ast.parse(src))
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr in ("get_client_knowledge", "get_client_pricing"))
        self.assertEqual(found, self.MAX_ORCHESTRATOR,
                         "orchestrator.py lee ficha/precios por fuera de client_data() "
                         "(o se migró una lectura y falta bajar MAX_ORCHESTRATOR)")

    def test_losetas_review_no_vuelve_a_leer_directo(self):
        import ast
        src = (Path(__file__).resolve().parent.parent / "zero" / "losetas_review.py").read_text(encoding="utf-8")
        found = sum(1 for n in ast.walk(ast.parse(src))
                    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr in ("get_client_knowledge", "get_client_pricing"))
        self.assertEqual(found, self.MAX_LOSETAS_REVIEW)

    def test_flujo_poolEdge_sigue_sin_iva_fijo(self):
        # price_raw a propósito: el catálogo PoolEdge recibe el iva_rate guardado
        # (normalize_pricing), no el fijo de config. Unificar con price() es otra decisión.
        from unittest import mock
        from zero.agents import build_agents
        from zero.orchestrator import Zero
        m = SessionMemory(None)
        m.set_client_pricing(FIXED, {"currency": "CLP", "iva_rate": 0.19, "items": [
            {"id": "borde-recto-nariz-50x50", "name": "Borde recto con nariz 50x50", "unit_price": 6000}]})
        zero = Zero(build_agents(mock=True), memory=m)
        with mock.patch.object(zero, "dispatch"):
            res = zero.converse_result(FIXED, "Quisiera cotizar bordes de piscina, ¿tienes catálogo?",
                                       lead={"key": "t"}, channel="whatsapp")
        self.assertEqual(res["intent"], "catalog")
        self.assertEqual(res["catalog_document"]["pricing"]["iva_rate"], 0.19)
        self.assertNotEqual(config.CLIENT_FIXED_IVA_RATES[FIXED], 0.19)

    def test_rules_tolera_client_id_vacio(self):
        from zero.client_data import client_data
        reglas = client_data(SessionMemory(None), None).rules()
        self.assertFalse(reglas["silent_review"])
        self.assertFalse(reglas["quote_review_required"])


if __name__ == "__main__":
    unittest.main()
