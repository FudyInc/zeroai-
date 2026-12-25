"""Grupo de revisión por cliente: un cliente nuevo recibe sus avisos en su grupo."""
import os
import unittest
from unittest import mock

from zero import config
from zero.client_data import client_data
from zero.crm import CRM
from zero.memory import SessionMemory
from zero.agents import build_agents
from zero.orchestrator import Zero
from zero.whatsapp_web import parse_review_group_message

PHONE, BOT, CHAT, GROUP = "56900000009", "56911111111", "56900000009@c.us", "555123@g.us"
ENV = {"ACME_REVIEW_GROUP_ID": GROUP}


def _acme():
    memory = SessionMemory(None)
    memory.register_client("acme", "STARTER")
    memory.set_client_agent_profile("acme", {"whatsapp_number": BOT, "response_mode": "automatic"})
    crm = CRM(None)
    crm.upsert("acme", {"phone": PHONE, "source": "test"})
    zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
    zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "t"})
    return zero


class GrupoRevisionClienteTest(unittest.TestCase):
    def setUp(self):
        self.zero = _acme()
        self.answer = {"reply": "", "intent": "handoff", "review_reason": "Pide una persona"}

    def inbound(self, text="¿Cuánto cuesta el envío?", env=ENV, send=None):
        send = send or mock.Mock(return_value={"id": "g1", "ack": 0})
        with mock.patch.dict(os.environ, env), \
                mock.patch("zero.whatsapp_web.send_group_text", send), \
                mock.patch.object(self.zero, "converse_result", return_value=dict(self.answer)):
            self.zero.handle_inbound(PHONE, text, to_phone_id=BOT, profile_name="Ana Pérez",
                                     whatsapp_chat_id=CHAT)
        for thread in getattr(self.zero, "_review_threads", []):
            thread.join(5)
        return send

    def test_derivacion_envia_un_aviso_generico_al_grupo_correcto(self):
        send = self.inbound()
        send.assert_called_once()
        client, account, group, text = send.call_args.args
        self.assertEqual((client, account, group), ("acme", BOT, GROUP))
        self.assertTrue(text.startswith(config.REVIEW_GROUP_NOTICE_PREFIX))
        for part in ("Ana Pérez", "¿Cuánto cuesta el envío?", "Pide una persona", f"wa.me/{PHONE}"):
            self.assertIn(part, text)
        self.assertNotIn("PoolEdge", text)

    def test_pedir_una_persona_avisa_una_sola_vez(self):
        send = mock.Mock(return_value={"id": "g1", "ack": 0})
        with mock.patch.object(self.zero, "_alert_owner_handoff"):
            self.inbound("Quiero hablar con una persona", send=send)
            self.inbound("Quiero hablar con una persona", send=send)
        send.assert_called_once()
        self.assertIn("El contacto pidió atención humana", send.call_args.args[3])

    def test_repetir_el_evento_no_duplica(self):
        send = mock.Mock(return_value={"id": "g1", "ack": 0})
        self.inbound(send=send)
        self.inbound("Sigo esperando", send=send)
        self.assertEqual(send.call_count, 1)

    def sin_pausa(self):
        """Sin la pausa de derivación, para probar el antirrebote del aviso por sí solo."""
        perfil = dict(self.zero.memory.get_client_agent_profile("acme"), derivacion_pausa_horas=0)
        self.zero.memory.set_client_agent_profile("acme", perfil)

    def test_otro_motivo_en_el_mismo_chat_si_avisa(self):
        self.sin_pausa()
        send = mock.Mock(return_value={"id": "g1", "ack": 0})
        self.inbound(send=send)
        self.answer = {"reply": "", "intent": "handoff", "review_reason": "Pide un descuento"}
        self.inbound("¿Me hace descuento?", send=send)
        self.assertEqual(send.call_count, 2)

    def test_sin_grupo_no_envia_y_queda_en_atencion(self):
        send = self.inbound(env={"ACME_REVIEW_GROUP_ID": ""})
        send.assert_not_called()
        self.assertTrue(self.zero.memory.list_knowledge_gaps("acme"))

    def test_fallo_de_envio_se_registra_no_reintenta_en_la_ventana_y_luego_si(self):
        self.sin_pausa()
        send = mock.Mock(side_effect=RuntimeError("sin puente"))
        self.inbound(send=send)
        self.assertTrue(self.zero.memory.list_knowledge_gaps("acme"))
        self.assertTrue(any(a["action"] == "review_group_notice_failed"
                            for a in self.zero.memory.actions))
        self.inbound("Otra vez", send=send)
        self.assertEqual(send.call_count, 1)
        notices = self.zero.memory.clients["acme"]["review_group_notices"]
        for sig in notices:
            notices[sig] = "2000-01-01T00:00:00+00:00"
        ok = mock.Mock(return_value={"id": "g1", "ack": 0})
        self.inbound("Y otra", send=ok)
        ok.assert_called_once()

    def test_excepcion_inesperada_no_rompe_la_derivacion(self):
        for exc in (OSError("reset"), TimeoutError("lento")):
            with self.subTest(exc=type(exc).__name__):
                self.zero = _acme()
                self.inbound(send=mock.Mock(side_effect=exc))
                self.assertTrue(self.zero.memory.get_whatsapp_handoff("acme", CHAT) or
                                self.zero.memory.list_knowledge_gaps("acme"))
                self.assertTrue(self.zero.memory.list_knowledge_gaps("acme"))
                self.assertTrue(any(a["action"] == "review_group_notice_failed"
                                    for a in self.zero.memory.actions))

    def test_pedir_persona_pausa_el_chat_aunque_el_aviso_falle(self):
        with mock.patch.object(self.zero, "_alert_owner_handoff"):
            self.inbound("Quiero hablar con una persona", send=mock.Mock(side_effect=OSError("x")))
        self.assertTrue(self.zero.memory.get_whatsapp_handoff("acme", CHAT))
        self.assertTrue(self.zero.memory.list_knowledge_gaps("acme"))

    def test_el_aviso_sale_despues_del_acuse_al_cliente(self):
        orden = []
        self.zero._deliver.side_effect = lambda *a, **k: (orden.append("acuse"),
                                                           {"status": "sent", "id": "t"})[1]
        send = mock.Mock(side_effect=lambda *a: (orden.append("aviso"), {"id": "g", "ack": 0})[1])
        self.inbound(send=send)
        self.assertEqual(orden, ["acuse", "aviso"])

    def test_envio_sin_confirmacion_no_se_duplica(self):
        send = mock.Mock(side_effect=RuntimeError(
            "Envío al grupo sin confirmación; revisar antes de reintentar"))
        self.inbound(send=send)
        notices = self.zero.memory.clients["acme"]["review_group_notices"]
        self.assertEqual(len(notices), 1)
        self.inbound("Otra vez", send=send)
        self.assertEqual(send.call_count, 1)
        # la ventana larga (no la corta de reintento) sigue vigente
        until = next(iter(notices.values()))
        from datetime import datetime, timedelta, timezone
        self.assertGreater(datetime.fromisoformat(until), datetime.now(timezone.utc) + timedelta(
            hours=config.REVIEW_GROUP_NOTICE_DEBOUNCE_HOURS - 1))

    def test_poolEdge_no_usa_el_aviso_generico(self):
        send = mock.Mock(return_value={"id": "g1", "ack": 0})
        with mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": GROUP}), \
                mock.patch("zero.whatsapp_web.send_group_text", send):
            self.zero._notify_review_group("losetaschile", PHONE, {"phone": PHONE}, "hola",
                                           "motivo", BOT, PHONE, None)
        send.assert_not_called()

    def test_poolEdge_pidiendo_una_persona_no_publica_en_su_grupo(self):
        from tests.test_paver_order_review import _chat, PHONE as P, BOT as B, CHAT as C, GROUP as G
        zero = _chat()
        send = mock.Mock(return_value={"id": "g1", "ack": 0})
        with mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": G}), \
                mock.patch("zero.whatsapp_web.send_group_text", send), \
                mock.patch.object(zero, "_alert_owner_handoff"):
            zero.handle_inbound(P, "Quiero hablar con una persona", to_phone_id=B,
                                whatsapp_chat_id=C)
        send.assert_not_called()

    def test_el_aviso_propio_no_se_procesa_como_mensaje_del_grupo(self):
        text = config.REVIEW_GROUP_NOTICE_TEMPLATE.format(
            prefix=config.REVIEW_GROUP_NOTICE_PREFIX, empresa="Acme", cliente="Ana", pidio="x",
            motivo="y", chat="z")
        payload = {"id": "1234567890", "chat_id": "555123456@g.us", "to_phone_id": BOT, "text": text}
        with mock.patch.dict(os.environ, {"ACME_REVIEW_GROUP_ID": payload["chat_id"]}):
            self.assertIsNone(parse_review_group_message(payload, ["acme"]))
            payload["text"] = text.replace("ASXUM", "ZERO")      # avisos previos al cambio de marca
            self.assertIsNone(parse_review_group_message(payload, ["acme"]))
            payload["text"] = "Ya lo vi, le escribo yo"
            self.assertEqual(parse_review_group_message(payload, ["acme"])["client"], "acme")

    def test_review_group_id_lee_la_variable_del_cliente(self):
        data = client_data(self.zero.memory, "acme")
        with mock.patch.dict(os.environ, {"ACME_REVIEW_GROUP_ID": f" {GROUP} "}):
            self.assertEqual(data.review_group_id(), GROUP)
        with mock.patch.dict(os.environ, {"ACME_REVIEW_GROUP_ID": ""}):
            self.assertEqual(data.review_group_id(), "")


if __name__ == "__main__":
    unittest.main()
