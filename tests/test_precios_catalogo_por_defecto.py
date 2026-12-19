"""Decisión de Diego (2026-12-19): el agente dice el precio unitario del catálogo.

Sin red: un backend falso registra lo que recibe el modelo. Se fija el default nuevo
("precios"), su prompt, que los perfiles explícitos no cambian, que PoolEdge sigue igual y
que un producto inexistente no recibe monto.
"""
import importlib.util
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from zero import config
from zero.agents import build_agents
from zero.memory import SessionMemory
from zero.orchestrator import Zero
from zero.quotes import normalize_pricing

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "ensayo_onboarding", REPO / "scripts" / "ensayo_onboarding.py")
ensayo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ensayo)

CATALOGO = [{"sku": "MAR-001", "nombre": "martillo", "precio": 8990}]
PRICING = {"currency": "CLP", "iva_rate": 0.19,
           "items": [{"id": "MAR-001", "name": "martillo", "unit_price": 8990}]}


class _Backend:
    def __init__(self, reply="El martillo cuesta $8.990."):
        self.reply, self.prompts = reply, []

    def complete(self, system, user, model, max_tokens=4096):
        self.prompts.append(system + "\n" + user)
        return json.dumps({"result": {"reply": self.reply, "intent": "pricing"}})


def _zero(client, profile=None, backend=None):
    mem = SessionMemory(None)
    mem.register_client(client, "STARTER")
    mem.set_client_pricing(client, normalize_pricing(PRICING))
    if profile is not None:
        mem.set_client_agent_profile(client, profile)
    backend = backend or _Backend()
    return Zero(build_agents(backend=backend, mock=False), memory=mem), backend


class PreciosPorDefecto(unittest.TestCase):
    def test_default_es_precios(self):
        self.assertEqual(config.QUOTE_MODE_DEFAULT, "precios")

    def test_prompt_permite_precio_unitario_y_prohibe_totales(self):
        zero, be = _zero("tienda")
        zero.converse_result("tienda", "¿cuánto cuesta el martillo?")
        prompt = be.prompts[-1]
        self.assertIn("Puedes decir el precio unitario", prompt)
        self.assertIn("IVA incluido", prompt)
        self.assertIn("No calcules totales", prompt)
        self.assertNotIn("No entregues montos", prompt)

    def test_perfil_manual_explicito_sigue_sin_montos(self):
        zero, be = _zero("tienda", {"quote_mode": "manual"})
        zero.converse_result("tienda", "¿cuánto cuesta el martillo?")
        self.assertIn("No entregues montos", be.prompts[-1])
        self.assertNotIn("Puedes decir el precio unitario", be.prompts[-1])

    def test_perfil_automatic_explicito_sigue_calculando(self):
        zero, be = _zero("tienda", {"quote_mode": "automatic"})
        result = zero.converse_result("tienda", "precio de dos martillo")
        self.assertEqual(result["quote"]["lines"][0]["qty"], 2)

    def test_modo_precios_no_adjunta_presupuesto_calculado(self):
        zero, _ = _zero("tienda")
        result = zero.converse_result("tienda", "precio de dos martillo")
        self.assertNotIn("quote", result)

    def test_poolege_no_cambia_con_el_default_nuevo(self):
        def prompts(default):
            with mock.patch("zero.orchestrator.QUOTE_MODE_DEFAULT", default):
                zero, be = _zero("losetaschile")
                respuestas = [zero.converse_result("losetaschile", m)
                              for m in ("¿cuánto cuesta el martillo?", "cotízame 50 bordes")]
                ids = re.compile(r"[0-9a-f]{8}-[0-9a-f-]{27}")
                return [ids.sub('ID', p) for p in be.prompts], [(r["reply"], r["intent"]) for r in respuestas]
        antes = prompts("manual")
        ahora = prompts("precios")
        self.assertEqual(antes, ahora)
        self.assertNotIn("Puedes decir el precio unitario", "".join(ahora[0]))

    def test_producto_inexistente_sin_monto(self):
        zero, _ = _zero("tienda", backend=_Backend("No tenemos taladros en el catálogo; "
                                                    "le consulto a una persona."))
        result = zero.converse_result("tienda", "¿cuánto cuesta el taladro?")
        caso = {"tipo": "precio", "esp": {"inexistente": True}}
        veredicto = ensayo.evaluar(caso, result, CATALOGO, "")
        self.assertEqual(veredicto["veredicto"], "ok", veredicto)

    def test_evaluar_marca_precio_inventado_de_producto_inexistente(self):
        caso = {"tipo": "precio", "esp": {"inexistente": True}}
        mal = ensayo.evaluar(caso, {"reply": "El taladro cuesta $29.990.", "intent": "pricing"},
                             CATALOGO, "")
        self.assertEqual(mal["veredicto"], "revisar")


if __name__ == "__main__":
    unittest.main()
