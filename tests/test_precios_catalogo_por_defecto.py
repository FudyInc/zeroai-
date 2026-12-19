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

    def test_pooledge_no_cambia_con_el_default_nuevo(self):
        def prompts(default):
            with mock.patch("zero.config.QUOTE_MODE_DEFAULT", default):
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


class Correcciones(unittest.TestCase):
    def _guardar(self, client, mem, **kw):
        import api
        body = api.AgentProfileBody(**kw)
        with mock.patch.object(api, "make_memory", return_value=mem):
            return api.set_agent_profile(client, body)

    def test_guardar_solo_el_tono_no_congela_el_default(self):
        mem = SessionMemory(None)
        mem.register_client("tienda", "STARTER")
        r = self._guardar("tienda", mem, tone="cercano", quote_mode="precios")
        self.assertNotIn("quote_mode", r["profile"])
        self.assertNotIn("quote_mode", mem.get_client_agent_profile("tienda"))

    def test_guardar_otro_modo_si_se_persiste(self):
        mem = SessionMemory(None)
        mem.register_client("tienda", "STARTER")
        r = self._guardar("tienda", mem, quote_mode="manual")
        self.assertEqual(r["profile"]["quote_mode"], "manual")

    def test_guardar_sin_modo_en_zeroai_y_pooledge_no_persiste_nada(self):
        for cid in ("zeroai", "losetaschile"):
            mem = SessionMemory(None)
            mem.register_client(cid, "STARTER")
            r = self._guardar(cid, mem, tone="x", quote_mode="manual")
            self.assertNotIn("quote_mode", r["profile"], cid)

    def test_readiness_y_perfil_muestran_el_modo_efectivo(self):
        import api
        for cid, esperado in (("tienda", "precios"), ("losetaschile", "manual"), ("zeroai", "manual")):
            mem = SessionMemory(None)
            mem.register_client(cid, "STARTER")
            with mock.patch.object(api, "make_memory", return_value=mem):
                self.assertEqual(api.whatsapp_client_readiness(cid)["quote_mode"], esperado, cid)
                self.assertEqual(api.get_agent_profile(cid)["quote_mode_efectivo"], esperado, cid)

    def test_zeroai_sin_perfil_sigue_en_manual(self):
        zero, be = _zero("zeroai")
        zero.converse_result("zeroai", "¿cuánto cuesta el martillo?")
        self.assertIn("No entregues montos", be.prompts[-1])
        self.assertNotIn("Puedes decir el precio unitario", be.prompts[-1])

    def test_zeroai_con_perfil_explicito_precios_se_respeta(self):
        zero, be = _zero("zeroai", {"quote_mode": "precios"})
        zero.converse_result("zeroai", "¿cuánto cuesta el martillo?")
        self.assertIn("Puedes decir el precio unitario", be.prompts[-1])

    def test_presupuestos_activos_sin_deteccion_deriva_en_vez_de_precio_suelto(self):
        zero, be = _zero("tienda")
        zero.memory.clients["tienda"]["reglas"] = {"presupuestos_activos": True}
        with mock.patch("zero.presupuestos.desde_mensaje", return_value=None):
            zero.converse_result("tienda", "cotízame 50 martillos")
            self.assertIn("No entregues montos", be.prompts[-1])
            zero.converse_result("tienda", "¿cuánto cuesta el martillo?")
            self.assertIn("Puedes decir el precio unitario", be.prompts[-1])

    def test_iva_solo_se_afirma_si_el_negocio_lo_declaro(self):
        zero, be = _zero("tienda")
        zero.converse_result("tienda", "¿cuánto cuesta el martillo?")
        self.assertNotIn("IVA", be.prompts[-1].split("Puedes decir")[1].split("Nunca inventes")[0])
        zero.memory.clients["tienda"]["reglas"] = {"precios_con_iva": True}
        zero.converse_result("tienda", "¿cuánto cuesta el martillo?")
        self.assertIn("IVA incluido", be.prompts[-1])
        zero.memory.clients["tienda"]["reglas"] = {"precios_con_iva": False}
        zero.converse_result("tienda", "¿cuánto cuesta el martillo?")
        self.assertIn("se le suma IVA", be.prompts[-1])


if __name__ == "__main__":
    unittest.main()
