"""Generated WhatsApp replies are checked before any calculated quote is appended."""
import unittest
from unittest import mock

from zero.contracts import AgentResponse
from zero.memory import SessionMemory
from zero.orchestrator import Zero
from zero.quotes import normalize_pricing


class WhatsAppResponseGateTest(unittest.TestCase):
    def setUp(self):
        self.memory = SessionMemory(None)
        self.memory.register_client("acme", "STARTER")
        agent = mock.Mock(prompt_file="concierge-whatsapp-local.md")
        self.zero = Zero({"CONCIERGE": agent}, memory=self.memory)

    @staticmethod
    def response(reply, intent="pricing"):
        return AgentResponse("test", "CONCIERGE", "done",
                             {"reply": reply, "intent": intent})

    def test_unsupported_model_amount_is_retried(self):
        with mock.patch.object(self.zero, "dispatch", side_effect=[
            self.response("Sale $99.000 al mes."),
            self.response("Te preparo una propuesta según lo que necesites."),
        ]) as dispatch:
            result = self.zero.converse_result("acme", "¿Cuánto cuesta?")
        self.assertEqual(dispatch.call_count, 2)
        self.assertNotIn("$", result["reply"])
        self.assertIn("propuesta", result["reply"])

    def test_two_unsafe_drafts_go_to_review(self):
        with mock.patch.object(self.zero, "dispatch", side_effect=[
            self.response("Sale $99.000 al mes."),
            self.response("Sale $89.000 al mes."),
        ]):
            result = self.zero.converse_result("acme", "¿Cuánto cuesta?")
        self.assertEqual(result["reply"], "")
        self.assertEqual(result["intent"], "handoff")
        # El motivo verdadero viaja a la persona que revisa (no «no entendió la consulta»).
        self.assertIn("cifra", result["gap_reason"])
        self.assertNotIn("review_reason", result)

    def test_calculated_quote_remains_available_after_model_check(self):
        self.memory.set_client_pricing("acme", normalize_pricing({
            "currency": "CLP", "iva_rate": 0.19,
            "items": [{"id": "sitio-web", "name": "sitio web", "unit_price": 12000}],
        }))
        # Cotización automática solo con el modo activado (QUOTE_MODE_DEFAULT = "manual", 08-12).
        self.memory.set_client_agent_profile("acme", {"quote_mode": "automatic"})
        with mock.patch.object(self.zero, "dispatch", return_value=self.response(
                "Te comparto el presupuesto calculado.")) as dispatch:
            result = self.zero.converse_result("acme", "precio de dos sitio web")
        dispatch.assert_called_once()
        self.assertIn("$", result["reply"])
        self.assertEqual(result["quote"]["lines"][0]["qty"], 2)


class RespuestaEnBlancoPorMontoDeLaFicha(unittest.TestCase):
    """Ensayo 2026-12-19, k02 turno 2: «cuánto es con despacho a Pudahuel?» terminó en una
    respuesta vacía. Causa: `check_reply` rechazaba cualquier cifra, también el despacho
    ($3.990) que está tal cual en la ficha; el reintento repetía el dato verdadero y el
    agente devolvía reply vacío. En modo «precios» los montos de los datos del negocio se
    pueden decir; un total inventado sigue bloqueado y la falla pasa a una persona."""

    FICHA = ("Ferretería de barrio.\nDespacho: solo en Maipú y Pudahuel. Cuesta $3.990.\n")

    def setUp(self):
        self.memory = SessionMemory(None)
        self.memory.register_client("roble", "STARTER")
        self.memory.set_client_knowledge("roble", self.FICHA)
        self.memory.set_client_pricing("roble", normalize_pricing({
            "currency": "CLP", "iva_rate": 0.19,
            "items": [{"id": "tal-01", "name": "Taladro percutor 650 W", "unit_price": 45990}],
        }))
        agent = mock.Mock(prompt_file="concierge-whatsapp-local.md")
        self.zero = Zero({"CONCIERGE": agent}, memory=self.memory)

    def converse(self, *replies, modo="precios"):
        self.memory.set_client_agent_profile("roble", {"quote_mode": modo})
        with mock.patch.object(self.zero, "dispatch", side_effect=[
                WhatsAppResponseGateTest.response(r, "info") for r in replies]) as dispatch:
            res = self.zero.converse_result("roble", "cuánto es con despacho a Pudahuel?",
                                            history=[{"role": "lead", "text": "tienen taladro percutor?"}])
        return res, dispatch.call_count

    def test_precios_monto_de_la_ficha_y_del_catalogo_no_deja_la_respuesta_vacia(self):
        res, llamadas = self.converse("El taladro sale $45.990 y el despacho a Pudahuel cuesta $3.990.")
        self.assertEqual(llamadas, 1)
        self.assertIn("$3.990", res["reply"])
        self.assertNotEqual(res.get("intent"), "handoff")

    def test_precios_total_calculado_por_el_modelo_sigue_bloqueado_y_pasa_a_persona(self):
        res, llamadas = self.converse("Con despacho serían $49.980.", "Total: $49.980.")
        self.assertEqual(llamadas, 2)
        self.assertEqual((res["reply"], res["intent"]), ("", "handoff"))
        self.assertIn("49", res["gap_reason"])

    def test_manual_no_cambia_ninguna_cifra(self):
        res, _ = self.converse("El despacho cuesta $3.990.", "El despacho cuesta $3.990.", modo="manual")
        self.assertEqual((res["reply"], res["intent"]), ("", "handoff"))


if __name__ == "__main__":
    unittest.main()
