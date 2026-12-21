"""La ficha del negocio viaja en un bloque de sistema cacheado (revisión de #106, 2026-12-21).

Con la ficha completa en el mensaje de usuario cada turno pagaba ~6.800 tokens de entrada sin
caché. Ahora va en el prompt de sistema, después del prompt base y con su propio
cache_control, byte a byte igual entre turnos del mismo cliente. Si Claude falla, el respaldo
recibe la ficha recortada (cabe en el límite por minuto de Groq) en vez de derivar el turno.
Sin red: el cliente de Anthropic es un doble que solo registra el payload.
"""
import importlib.util
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from zero import config
from zero.agents.concierge import Concierge, FICHA_EN_SISTEMA_NOTA
from zero.backends import AnthropicBackend, FallbackBackend, SistemaConFicha
from zero.client_data import client_data
from zero.memory import SessionMemory
from zero.orchestrator import Zero
from zero.whatsapp_context import select_knowledge

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("ensayo_cache", REPO / "scripts" / "ensayo_onboarding.py")
ensayo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ensayo)

CLIENTE = config.ENSAYO_CLIENTE
RESPUESTA = json.dumps({"status": "done", "result": {"reply": "Le ayudo con eso.", "intent": "info"}})


def _claude():
    """AnthropicBackend como lo arma api.py para WhatsApp, con el cliente reemplazado."""
    cfg = config.WHATSAPP_ENGINE["anthropic"]
    backend = AnthropicBackend(api_key="sk-test", model=cfg["model"], base_url=cfg["base_url"],
                               cache_system=bool(cfg["cache_system"]), require_text=True)
    backend.client = mock.Mock()
    backend.client.messages.create.return_value = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=RESPUESTA)], usage=None, stop_reason="end_turn")
    return backend


def _zero(backend, client=CLIENTE):
    memory = SessionMemory(None)
    ensayo.dar_de_alta(memory, CLIENTE)
    if client != CLIENTE:
        memory.register_client(client, "STARTER")
        memory.set_client_knowledge(client, client_data(memory, CLIENTE).knowledge())
    agente = Concierge(backend=backend)
    agente.prompt_file = "concierge-whatsapp-local.md"
    return Zero({"CONCIERGE": agente}, memory=memory), memory


class FichaEnBloqueDeSistemaCacheado(unittest.TestCase):
    def setUp(self):
        self.claude = _claude()
        self.zero, self.memory = _zero(self.claude)
        self.ficha = client_data(self.memory, CLIENTE).knowledge()

    def _payload(self, mensaje, historial=None):
        self.claude.client.messages.create.reset_mock()
        self.zero.converse_result(CLIENTE, mensaje, lead={}, history=historial or [])
        return self.claude.client.messages.create.call_args.kwargs

    def test_la_ficha_va_en_su_propio_bloque_de_sistema_con_cache_control(self):
        payload = self._payload("tienen martillos?")
        base, ficha = payload["system"]
        self.assertEqual(base["cache_control"], {"type": "ephemeral"})
        self.assertEqual(ficha["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("Martillo de carpintero", base["text"])
        self.assertTrue(ficha["text"].endswith(self.ficha))

    def test_el_mensaje_de_usuario_no_lleva_la_ficha(self):
        payload = self._payload("tienen martillos?")
        user = payload["messages"][0]["content"]
        self.assertNotIn("Martillo de carpintero", user)
        data = json.loads(user)["data"]
        self.assertEqual(data["knowledge"], FICHA_EN_SISTEMA_NOTA)
        self.assertNotIn("knowledge_respaldo", data)
        self.assertNotIn("ficha_en_sistema", data)
        self.assertEqual(data["message"], "tienen martillos?")

    def test_el_sistema_es_byte_a_byte_igual_entre_turnos_del_mismo_cliente(self):
        uno = self._payload("hola")["system"]
        dos = self._payload("ya, y cuánto serían 2 cajas?",
                            [{"role": "lead", "text": "quiero tornillos"},
                             {"role": "agent", "text": "¿Cuántas cajas?"}])["system"]
        tres = self._payload("cotízame 2 martillos de carpintero y 1 alicate universal")["system"]
        self.assertEqual(json.dumps(uno), json.dumps(dos))
        self.assertEqual(json.dumps(uno), json.dumps(tres))

    def test_sobre_el_tope_el_sistema_sigue_estable(self):
        with mock.patch("zero.orchestrator.WHATSAPP_FICHA_MAX_CHARS", 2500):
            uno = self._payload("tienen pintura?")
            dos = self._payload("y tornillos para madera?")
        self.assertEqual(json.dumps(uno["system"]), json.dumps(dos["system"]))
        self.assertIn("Tornillos para madera 6x2",
                      json.loads(dos["messages"][0]["content"])["data"]["knowledge_extra"])


    def test_sin_ficha_el_sistema_es_el_prompt_base(self):
        claude = _claude()
        memory = SessionMemory(None)
        memory.register_client("sin_ficha", "STARTER")
        agente = Concierge(backend=claude)
        agente.prompt_file = "concierge-whatsapp-local.md"
        Zero({"CONCIERGE": agente}, memory=memory).converse_result("sin_ficha", "hola", lead={}, history=[])
        payload = claude.client.messages.create.call_args.kwargs
        self.assertEqual(len(payload["system"]), 1)
        self.assertNotIn("FICHA DEL NEGOCIO", payload["system"][0]["text"])
        self.assertNotEqual(json.loads(payload["messages"][0]["content"])["data"]["knowledge"],
                            FICHA_EN_SISTEMA_NOTA)


class RespaldoConFichaRecortada(unittest.TestCase):
    def test_si_claude_falla_el_respaldo_recibe_la_ficha_recortada(self):
        claude = _claude()
        claude.client.messages.create.side_effect = RuntimeError("overloaded")
        respaldo = mock.Mock(model="qwen/groq")
        respaldo.complete.return_value = RESPUESTA
        zero, memory = _zero(FallbackBackend(claude, secondary=respaldo))
        ficha = client_data(memory, CLIENTE).knowledge()
        historial = [{"role": "lead", "text": "quiero comprar tornillos para madera"},
                     {"role": "agent", "text": "¿Cuántas cajas necesitas?"}]
        out = zero.converse_result(CLIENTE, "ya, y cuánto serían 2 cajas?", lead={}, history=historial)
        system = respaldo.complete.call_args.args[0]
        self.assertNotIsInstance(system, SistemaConFicha)
        corte = system.split(SistemaConFicha.ENCABEZADO, 1)[1]
        self.assertLessEqual(len(corte), config.WHATSAPP_FICHA_RESPALDO_CHARS)
        self.assertLess(len(corte), len(ficha))
        self.assertIn("Tornillos para madera 6x2", corte)   # por relevancia con el turno anterior
        self.assertEqual(out["reply"], "Le ayudo con eso.")   # contesta, no deriva

    def test_un_motor_sin_respaldo_recibe_el_texto_completo(self):
        """Ollama u otro motor único: el `str` es base + ficha completa."""
        system = SistemaConFicha("BASE", "FICHA", "FI")
        self.assertEqual(str(system), "BASE" + SistemaConFicha.ENCABEZADO + "FICHA")
        self.assertEqual("".join(b["text"] for b in system.bloques()), str(system))


class PoolEdgeSinCambios(unittest.TestCase):
    def test_poolEdge_por_converse_result_sigue_con_la_ficha_en_el_mensaje(self):
        claude = _claude()
        zero, _ = _zero(claude, "losetaschile")
        zero.converse_result("losetaschile", "tienen garantía?", lead={}, history=[])
        payload = claude.client.messages.create.call_args.kwargs
        self.assertEqual(len(payload["system"]), 1)
        self.assertNotIn("FICHA DEL NEGOCIO", payload["system"][0]["text"])
        data = json.loads(payload["messages"][0]["content"])["data"]
        ficha = client_data(zero.memory, "losetaschile").knowledge()
        self.assertEqual(data["knowledge"],
                         select_knowledge(ficha, "tienen garantía?",
                                          max_chars=config.WHATSAPP_FICHA_RECORTE_CHARS))
        self.assertNotIn("knowledge_extra", data)
        self.assertNotIn("knowledge_respaldo", data)
        self.assertNotIn("ficha_en_sistema", data)


if __name__ == "__main__":
    unittest.main()
