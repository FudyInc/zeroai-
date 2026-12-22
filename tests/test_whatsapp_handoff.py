"""Conversation level WhatsApp handoff without live delivery."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zero.agents import build_agents
from zero.crm import CRM
from zero.config import (LOSETASCHILE_FALLBACK_GREETINGS as WHATSAPP_FALLBACK_GREETINGS,
                         LOSETASCHILE_FALLBACK_GREETINGS_NAMED as WHATSAPP_FALLBACK_GREETINGS_NAMED,
                         WHATSAPP_HUMAN_REQUEST_ACK, WHATSAPP_REVIEW_NOTICES,
                         WHATSAPP_DERIVACION_NOTICES)
from zero.contracts import AgentResponse
from zero.memory import SessionMemory
from zero.losetas_shipping import (DELIVERY_LOCATION_PROMPT, DELIVERY_POLL_LOCATION,
                                   SHIPPING_COVERAGE_REPLY, SHIPPING_PRICE_REPLY)
from zero.orchestrator import Zero, _unverified_quote_review_claim


class WhatsAppHandoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "state.json")
        self.memory = SessionMemory(self.path)
        self.memory.register_client("losetaschile", "STARTER")
        self.memory.register_client("petlabs", "STARTER")
        self.memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        self.memory.set_client_agent_profile("petlabs", {
            "whatsapp_number": "56922222222", "response_mode": "automatic"})
        self.crm = CRM(None)
        self.crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        self.crm.upsert("petlabs", {"phone": "56933333333", "source": "test"})
        self.zero = Zero(build_agents(mock=True), memory=self.memory, crm=self.crm)
        self.zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web"})

    def inbound(self, text, client="losetaschile", chat="56933333333@c.us"):
        number = "56911111111" if client == "losetaschile" else "56922222222"
        return self.zero.handle_inbound("56933333333", text, to_phone_id=number,
                                        whatsapp_chat_id=chat)

    def test_request_for_human_stops_bot_and_survives_reload(self):
        first = self.inbound("Necesito hablar con una persona")
        self.assertTrue(first["manual_review"])
        self.zero._deliver.assert_not_called()
        gaps = self.memory.list_knowledge_gaps("losetaschile")
        self.assertEqual([g["tipo"] for g in gaps], ["pedido"])
        self.assertIsNotNone(SessionMemory(self.path).get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))
        second = self.inbound("Hola, sigo esperando")
        self.assertTrue(second["manual_review"])
        self.zero._deliver.assert_not_called()
        self.assertIsNone(self.memory.get_whatsapp_handoff("petlabs", "56933333333@c.us"))

    def test_model_uncertainty_hands_off_and_another_business_still_responds(self):
        with mock.patch.object(self.zero, "converse_result", return_value={
            "reply": "Voy a pedir apoyo al equipo.", "intent": "handoff"}):
            result = self.inbound("No sé explicar bien lo que necesito")
        self.assertTrue(result["manual_review"])
        self.assertEqual(result["delivery"]["status"], "not_sent")
        self.assertIsNone(self.memory.get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))
        with mock.patch.object(self.zero, "converse_result", return_value={
            "reply": "Te cuento las opciones.", "intent": "explain"}):
            other = self.inbound("¿Qué venden?", client="petlabs")
        self.assertFalse(other.get("manual_review", False))
        self.assertEqual(self.zero._deliver.call_count, 1)

    def test_repeated_answer_reviews_one_message_without_blocking_next(self):
        with mock.patch.object(self.zero, "converse_result", return_value={
            "reply": "Necesito la comuna de entrega.", "intent": "general"}):
            first = self.inbound("¿Pueden despachar?")
            second = self.inbound("Estoy en La Florida")
        self.assertEqual(first["delivery"]["status"], "sent")
        self.assertTrue(second["manual_review"])
        self.assertEqual(second["delivery"]["status"], "not_sent")
        self.assertEqual(self.zero._deliver.call_count, 1)
        self.assertIsNone(self.zero.memory.get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))
        with mock.patch.object(self.zero, "converse_result", return_value={
            "reply": "Gracias, revisaré el despacho a La Florida.", "intent": "general"}):
            resumed = self.inbound("¿Y el despacho?")
        self.assertEqual(resumed["delivery"]["status"], "sent")
        self.assertEqual(self.zero._deliver.call_count, 2)

    def test_empty_agent_reply_hands_off(self):
        with mock.patch.object(self.zero, "converse_result", return_value={}):
            result = self.inbound("[audio]")
        self.assertTrue(result["manual_review"])
        self.zero._deliver.assert_not_called()

    def test_repeated_greeting_still_gets_a_reply(self):
        self.memory.add_turn("losetaschile", "56933333333", "agent", "Necesito las medidas")
        self.memory.save()
        with mock.patch("zero.orchestrator.whatsapp_greeting", return_value="Buenas noches"), \
             mock.patch.object(self.zero, "converse_result", return_value={
            "reply": "Necesito las medidas", "intent": "general"}) as draft:
            result = self.inbound("Hola")
        self.assertFalse(result.get("manual_review", False))
        self.assertEqual(result["delivery"]["status"], "sent")
        self.assertEqual(draft.call_count, 1)
        self.assertIn(self.zero._deliver.call_args.args[3]["body"],
                      [v.format(greeting="Buenas noches") for v in WHATSAPP_FALLBACK_GREETINGS])
        self.assertIsNone(self.memory.get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))

    def test_introduction_is_saved_and_repeated_draft_does_not_silence_chat(self):
        self.memory.add_turn("losetaschile", "56933333333", "agent",
                             "¡Hola! Estoy aquí para ayudarte. ¿Qué necesitas hoy?")
        self.memory.save()
        detached = dict(self.crm.find_by_contact(phone="56933333333", client_id="losetaschile"))
        with mock.patch("zero.orchestrator.whatsapp_greeting", return_value="Buenas noches"), \
             mock.patch.object(self.crm, "find_by_contact", return_value=detached), \
             mock.patch.object(self.zero, "converse_result", return_value={
            "reply": "¡Hola! Estoy aquí para ayudarte. ¿Qué necesitas hoy?",
            "intent": "general"}) as draft:
            result = self.inbound("Hola me llamo diego")
        self.assertFalse(result.get("manual_review", False))
        self.assertEqual(draft.call_count, 1)
        self.assertEqual(result["delivery"]["status"], "sent")
        self.assertIn(self.zero._deliver.call_args.args[3]["body"],
                      [v.format(greeting="Buenas noches", name="Diego")
                       for v in WHATSAPP_FALLBACK_GREETINGS_NAMED])
        self.assertEqual(self.crm.get("losetaschile", "56933333333")["name"], "Diego")
        self.assertIsNone(self.memory.get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))

    def test_unreadable_text_skips_model_and_hands_off(self):
        with mock.patch.object(self.zero, "converse_result") as draft:
            result = self.inbound("asdgfhj 123 ??")
        self.assertTrue(result["manual_review"])
        draft.assert_not_called()

    def test_unreadable_message_pause_expires(self):
        chat = "56933333333@c.us"
        self.inbound("[audio]", chat=chat)
        handoff = self.memory.get_whatsapp_handoff("losetaschile", chat)
        self.assertIn("expires", handoff)
        # Within the window the agent stays silent and does not draft.
        with mock.patch.object(self.zero, "converse_result") as draft:
            self.assertTrue(self.inbound("Hola, quiero bordes", chat=chat)["manual_review"])
        draft.assert_not_called()
        # Past the window the chat is back with the agent, also after a reload.
        self.memory.clients["losetaschile"]["whatsapp_handoffs"][chat]["expires"] = (
            "2000-01-01T00:00:00+00:00")
        self.memory.save()
        self.assertIsNone(SessionMemory(self.path).get_whatsapp_handoff("losetaschile", chat))
        self.assertIsNone(self.memory.get_whatsapp_handoff("losetaschile", chat))

    def test_human_request_and_team_pauses_do_not_expire(self):
        self.inbound("Quiero hablar con una persona", chat="a@c.us")
        self.assertNotIn("expires", self.memory.get_whatsapp_handoff("losetaschile", "a@c.us"))
        self.memory.set_whatsapp_handoff("losetaschile", "b@c.us", "El equipo tomó la conversación")
        self.assertNotIn("expires", self.memory.get_whatsapp_handoff("losetaschile", "b@c.us"))

    def test_unreadable_expiry_with_bad_date_keeps_pause(self):
        self.memory.set_whatsapp_handoff("losetaschile", "c@c.us", "x", ttl_hours=2)
        self.memory.clients["losetaschile"]["whatsapp_handoffs"]["c@c.us"]["expires"] = "basura"
        self.assertIsNotNone(self.memory.get_whatsapp_handoff("losetaschile", "c@c.us"))

    def test_unreadable_meta_placeholders_skip_model(self):
        for marker in ("[interactive]", "[contacts]", "[image]"):
            with self.subTest(marker=marker), mock.patch.object(self.zero, "converse_result") as draft:
                result = self.inbound(marker, chat=f"{marker}@c.us")
            self.assertTrue(result["manual_review"])
            draft.assert_not_called()
        with mock.patch.object(self.zero, "converse_result") as draft:
            result = self.inbound("[location] https://www.google.com/maps?q=-33.61,-70.64",
                                  client="petlabs", chat="other-location@c.us")
        self.assertTrue(result["manual_review"])
        draft.assert_not_called()

    def test_invalid_generated_reply_sends_review_notice_instead(self):
        self.zero.agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"
        unsafe = AgentResponse("test", "CONCIERGE", "done",
                               {"reply": "Sale $99.000 al mes.", "intent": "pricing"})
        with mock.patch.object(self.zero, "dispatch", return_value=unsafe) as dispatch:
            result = self.inbound("¿Cuánto cuesta el servicio?", client="petlabs")
        self.assertEqual(dispatch.call_count, 2)
        self.assertTrue(result["manual_review"])
        body = self.zero._deliver.call_args.args[3]["body"]
        # Derivación genérica (2026-12-19): el chat queda pausado y el cliente sabe que le
        # responde una persona.
        self.assertIn(body, WHATSAPP_DERIVACION_NOTICES)
        self.assertNotIn("$99.000", body)
        self.assertTrue(self.zero.memory.clients["petlabs"].get("whatsapp_handoffs"))

    def test_supplied_measurements_are_not_requested_again(self):
        self.memory.add_turn("losetaschile", "56933333333", "lead", "Mi piscina mide 7 por 3 metros")
        self.memory.set_client_knowledge("losetaschile", "Cotizaciones y despacho requieren revisión humana.")
        with mock.patch.object(self.zero, "converse_result", side_effect=[
            {"reply": "¿Me das las medidas de la piscina?", "intent": "info"},
            {"reply": "Hacemos despacho a La Florida.", "intent": "info"},
        ]) as draft:
            result = self.inbound("¿Hacen despacho a La Florida?")
        self.assertEqual(draft.call_count, 2)
        self.assertTrue(result["manual_review"])
        self.assertEqual(result["delivery"]["status"], "not_sent")
        self.zero._deliver.assert_not_called()

    @mock.patch("zero.orchestrator.LOSETASCHILE_CHOICE_STYLE", "poll")
    def test_verified_shipping_coverage_is_sent_without_handoff(self):
        from zero.whatsapp_format import format_whatsapp_reply
        self.memory.set_client_knowledge(
            "losetaschile", "Cotizaciones y despacho requieren revisión humana.")
        with mock.patch("zero.whatsapp_web.send_delivery_poll", return_value={
                "status": "sent", "id": "poll-1"}) as send_poll:
            result = self.inbound("¿Despachan a Los Andes?")
        self.assertFalse(result.get("manual_review", False))
        body = self.zero._deliver.call_args.args[3]["body"]
        self.assertEqual(body, result["reply"])
        self.assertIn("\n\n¿Dónde sería la entrega?\n\n", body)
        self.assertEqual(body.replace("\n\n", " "), SHIPPING_COVERAGE_REPLY)
        self.assertEqual(body, format_whatsapp_reply(SHIPPING_COVERAGE_REPLY))
        self.assertEqual(result["poll_delivery"]["id"], "poll-1")
        send_poll.assert_called_once()

    def test_coverage_reply_survives_old_shipping_answer_and_location_aside(self):
        for message in ("Despachan a arica?", "¿Tienen despachos a Antofagasta?",
                        "¿Cuánto cuesta el envío a Arica?"):
            with self.subTest(message=message):
                self.memory.add_turn("losetaschile", "56933333333", "agent", SHIPPING_COVERAGE_REPLY + " ¿Cómo prefiere recibir su pedido?")
                self.memory.add_turn("losetaschile", "56933333333", "agent",
                                     "Nuestra fábrica está en Los Granados 029, La Pintana.\n\n"
                                     "Para seguir con su pedido:\n¿Cómo prefiere recibir su pedido?")
                answer = AgentResponse("test", "CONCIERGE", "done", {"reply":"", "intent":"handoff"})
                with mock.patch.object(self.zero, "dispatch", return_value=answer) as dispatch:
                    result = self.inbound(message)
                self.assertEqual(result.get("delivery", {}).get("status"), "sent")
                self.assertFalse(result.get("manual_review", False))
                body = self.zero._deliver.call_args.args[3]["body"]
                self.assertIn("empresa de transporte", body)
                self.assertIn("valor del flete por pallet", body)
                self.assertIn("$200.000", body)
                self.assertNotIn("?", body)
                self.assertFalse(result.get("poll_delivery"))
                self.assertNotIn("Recibí", body)
                dispatch.assert_not_called()

    def test_shipping_price_reply_is_not_replaced_by_a_menu_redraft(self):
        self.memory.add_turn("losetaschile", "56933333333", "agent", SHIPPING_PRICE_REPLY)
        self.memory.add_turn("losetaschile", "56933333333", "agent",
                             "Nuestra fábrica está en Los Granados 029, La Pintana.\n\n"
                             "Para seguir con su pedido:\n¿Cómo prefiere recibir su pedido?")
        answer = AgentResponse("test", "CONCIERGE", "done", {"reply":"", "intent":"handoff"})
        with mock.patch.object(self.zero, "dispatch", return_value=answer) as dispatch:
            result = self.inbound("¿Cuánto cuesta el despacho?")
        self.assertEqual(result.get("delivery", {}).get("status"), "sent")
        self.assertIn("El despacho se cotiza por separado", self.zero._deliver.call_args.args[3]["body"])
        dispatch.assert_not_called()

    def test_second_coverage_question_remains_answerable(self):
        self.memory.set_client_knowledge(
            "losetaschile", "Cotizaciones y despacho requieren revisión humana.")
        with mock.patch("zero.whatsapp_web.send_delivery_poll", return_value={
                "status": "sent", "id": "poll-1"}):
            first = self.inbound("¿Tienen despachos?")
            second = self.inbound("¿Despachan a Los Andes?")
        self.assertFalse(first.get("manual_review", False))
        self.assertFalse(second.get("manual_review", False))
        self.assertEqual(self.zero._deliver.call_count, 2)

    @mock.patch("zero.orchestrator.LOSETASCHILE_CHOICE_STYLE", "poll")
    def test_poll_failure_keeps_text_answer_and_direct_location_option(self):
        with mock.patch("zero.whatsapp_web.send_delivery_poll",
                        side_effect=RuntimeError("resultado incierto")):
            result = self.inbound("¿Hacen despachos?")
        self.assertFalse(result.get("manual_review", False))
        self.assertEqual(result["delivery"]["status"], "sent")
        self.assertEqual(result["poll_delivery"]["status"], "error")
        self.assertIn("compartir su ubicación aquí", result["reply"])

    def test_poll_choice_gets_one_instruction_without_new_poll(self):
        result = self.inbound(DELIVERY_POLL_LOCATION)
        self.assertFalse(result.get("manual_review", False))
        self.assertEqual(result["reply"], DELIVERY_LOCATION_PROMPT)
        self.assertIsNone(result["poll_delivery"])

    def test_human_takeover_during_draft_prevents_send(self):
        def draft(*args, **kwargs):
            concurrent = SessionMemory(self.path)
            concurrent.set_whatsapp_handoff("losetaschile", "56933333333@c.us",
                                            "El equipo tomó la conversación")
            concurrent.save()
            return {"reply": "Podemos ayudarte con eso.", "intent": "general"}

        with mock.patch.object(self.zero, "converse_result", side_effect=draft):
            result = self.inbound("¿Me pueden ayudar?")
        self.assertTrue(result["manual_review"])
        self.zero._deliver.assert_not_called()
        self.assertIsNotNone(SessionMemory(self.path).get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))

    def test_live_chat_must_contain_the_inbound_event_before_drafting(self):
        with mock.patch("zero.whatsapp_web.read_chat_messages", return_value={"messages": [
                {"id": "false_56933333333@c.us_OLD", "body": "Hola", "fromMe": False,
                 "timestamp": 1700000000}]}), \
             mock.patch.object(self.zero, "converse_result") as draft:
            result = self.zero.handle_inbound(
                "56933333333", "¿Qué venden?", to_phone_id="56911111111",
                whatsapp_chat_id="56933333333@c.us",
                whatsapp_message_id="losetaschile:false_56933333333@c.us_NEW")
        self.assertTrue(result["manual_review"])
        draft.assert_not_called()
        self.zero._deliver.assert_not_called()

    def _held(self, text, **bridge):
        with mock.patch("zero.whatsapp_web.read_chat_messages", **bridge), \
             mock.patch.object(self.zero, "converse_result") as draft:
            result = self.zero.handle_inbound(
                "56933333333", text, to_phone_id="56911111111",
                whatsapp_chat_id="56933333333@c.us",
                whatsapp_message_id="losetaschile:false_56933333333@c.us_NEW")
        # Con o sin entrada en Atención, la derivación es la misma.
        self.assertTrue(result["manual_review"])
        self.assertEqual(result["intent"], "handoff")
        draft.assert_not_called()
        self.zero._deliver.assert_not_called()
        return [g["pregunta"] for g in self.memory.list_knowledge_gaps("losetaschile")]

    def test_superseded_message_only_opens_a_gap_when_it_asks_something(self):
        superseded = {"return_value": {"messages": [
            {"id": "false_56933333333@c.us_LATER", "body": "Hola", "fromMe": False,
             "timestamp": 1700000000}]}}
        self.assertEqual(self._held("Mi piscina mide 7x3", **superseded), [])
        self.assertEqual(self._held("Hola, quiero más información", **superseded), [])
        self.memory.add_turn("losetaschile", "56933333333", "agent", "¿Es rectangular o romana?")
        self.assertEqual(self._held("Respondí que era rectangular", **superseded), [])
        self.assertEqual(self._held("¿Hacen boleta?", **superseded), ["¿Hacen boleta?"])

    def test_unverified_chat_keeps_the_gap_because_nobody_else_sees_it(self):
        self.assertEqual(self._held("Quiero más información", side_effect=RuntimeError("caído")),
                         ["Quiero más información"])

    def test_customer_left_waiting_for_a_person_always_opens_a_gap(self):
        for client in ("losetaschile", "petlabs"):
            for text in ("Mi piscina mide 7x3", "Quiero más información"):
                with self.subTest(client=client, text=text), \
                     mock.patch.object(self.zero, "_notify_review_group"), \
                     mock.patch.object(self.zero, "converse_result", return_value={
                         "reply": "", "intent": "handoff"}):
                    self.zero.memory.clients[client].pop("whatsapp_handoffs", None)
                    self.zero.memory.save()
                    self.assertTrue(self.inbound(text, client=client)["manual_review"])
                    self.assertIn(text, [g["pregunta"] for g in
                                         self.zero.memory.list_knowledge_gaps(client)])

    def test_recent_live_messages_are_added_to_the_draft_context(self):
        older = {"id": "false_56933333333@c.us_OLD", "body": "Busco bordes para piscina",
                 "fromMe": False, "type": "chat", "timestamp": 1700000000}
        current = {"id": "false_56933333333@c.us_IN", "body": "¿Qué modelos tienen?",
                   "fromMe": False, "type": "chat", "timestamp": 1700000001}
        with mock.patch("zero.whatsapp_web.read_chat_messages", return_value={
                "messages": [older, current]}), \
             mock.patch.object(self.zero, "converse_result", return_value={
                 "reply": "Le comparto el catálogo.", "intent": "general"}) as draft:
            result = self.zero.handle_inbound(
                "56933333333", "¿Qué modelos tienen?", to_phone_id="56911111111",
                whatsapp_chat_id="56933333333@c.us",
                whatsapp_message_id="losetaschile:false_56933333333@c.us_IN")
        self.assertEqual(result["delivery"]["status"], "sent")
        history = draft.call_args.kwargs["history"]
        self.assertIn({"role": "lead", "text": "Busco bordes para piscina",
                       "at": "2023-11-14T22:13:20+00:00"}, history)

    def test_owner_message_appearing_during_draft_cancels_reply(self):
        current = {"id": "false_56933333333@c.us_IN", "body": "¿Qué venden?",
                   "fromMe": False, "timestamp": 1700000000}
        owner = {"id": "true_56933333333@c.us_OUT", "body": "Ya le envié el catálogo",
                 "fromMe": True, "timestamp": 1700000001}
        with mock.patch("zero.whatsapp_web.read_chat_messages", side_effect=[
                {"messages": [current]}, {"messages": [current, owner]}]), \
             mock.patch.object(self.zero, "converse_result", return_value={
                 "reply": "Le comparto el catálogo.", "intent": "general"}):
            result = self.zero.handle_inbound(
                "56933333333", "¿Qué venden?", to_phone_id="56911111111",
                whatsapp_chat_id="56933333333@c.us",
                whatsapp_message_id="losetaschile:false_56933333333@c.us_IN")
        self.assertTrue(result["manual_review"])
        self.zero._deliver.assert_not_called()
        self.assertIsNotNone(SessionMemory(self.path).get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))

    def test_switch_to_manual_during_draft_cancels_reply(self):
        def draft(*args, **kwargs):
            fresh = SessionMemory(self.path)
            profile = fresh.get_client_agent_profile("losetaschile")
            profile["response_mode"] = "manual"
            fresh.set_client_agent_profile("losetaschile", profile)
            fresh.save()
            return {"reply": "Le comparto el catálogo.", "intent": "general"}

        with mock.patch.object(self.zero, "converse_result", side_effect=draft):
            result = self.inbound("¿Qué venden?")
        self.assertTrue(result["manual_review"])
        self.zero._deliver.assert_not_called()

    def test_unverified_quote_review_is_not_sent(self):
        with mock.patch.object(self.zero, "converse_result", side_effect=[
            {"reply": "Ya revisé tu cotización; está aprobada.", "intent": "pricing"},
            {"reply": "Confirmé tu presupuesto y podemos seguir.", "intent": "pricing"},
        ]):
            result = self.inbound("¿Qué pasó con mi cotización?")
        self.assertTrue(result["manual_review"])
        self.assertEqual(result["delivery"]["status"], "not_sent")
        self.zero._deliver.assert_not_called()
        self.assertIsNone(self.memory.get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))

    def test_unverified_consulta_draft_is_silent_then_next_greeting_is_answered(self):
        draft = "¡Hola Diego! Ya revisé tu consulta. ¿Cuál modelo y medidas necesitas?"
        self.assertTrue(_unverified_quote_review_claim(draft))
        self.assertFalse(_unverified_quote_review_claim(
            "Voy a revisar tu consulta antes de responder."))
        with mock.patch.object(self.zero, "converse_result", side_effect=[
            {"reply": draft, "intent": "info"},
            {"reply": draft, "intent": "info"},
        ]) as generated:
            first = self.inbound("¿Qué pasó con mi pedido?")
        self.assertEqual(generated.call_count, 2)
        self.assertTrue(first["manual_review"])
        self.assertEqual(first["delivery"]["status"], "not_sent")
        self.zero._deliver.assert_not_called()
        self.assertIsNone(SessionMemory(self.path).get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))
        with mock.patch.object(self.zero, "converse_result", return_value={
            "reply": "¡Hola! ¿En qué puedo ayudarle?", "intent": "general"}):
            second = self.inbound("Hola")
        self.assertFalse(second.get("manual_review", False))
        self.assertEqual(second["delivery"]["status"], "sent")
        self.assertEqual(self.zero._deliver.call_count, 1)

    def test_silent_review_does_not_use_delivery_before_next_real_reply(self):
        self.zero._deliver = mock.Mock(side_effect=[
            {"status": "sent", "via": "whatsapp_web"},
        ])
        with mock.patch.object(self.zero, "converse_result", side_effect=[
            {"reply": "Ya revisé tu consulta.", "intent": "info"},
            {"reply": "Ya revisé tu consulta.", "intent": "info"},
        ]):
            first = self.inbound("¿Qué pasó con mi pedido?")
        self.assertEqual(first["delivery"]["status"], "not_sent")
        self.assertIsNone(self.memory.get_whatsapp_handoff(
            "losetaschile", "56933333333@c.us"))
        with mock.patch.object(self.zero, "converse_result", return_value={
            "reply": "¡Hola! ¿En qué puedo ayudarle?", "intent": "general"}):
            second = self.inbound("Hola")
        self.assertEqual(second["delivery"]["status"], "sent")
        self.assertEqual(self.zero._deliver.call_count, 1)

    def test_inbox_handoff_control_is_scoped_to_selected_business(self):
        import api
        from fastapi import HTTPException
        chat = "56933333333@c.us"
        self.crm.upsert("solo-crm", {"phone": "56944444444", "source": "test"})
        with mock.patch.object(api, "make_memory", return_value=self.memory), \
             mock.patch.object(api, "_crm", return_value=self.crm):
            # A business known only to the CRM can still stop its agent.
            api.whatsapp_web_handoff(chat, api.WhatsAppHandoffBody(active=True),
                                     client="solo-crm")
            self.assertIsNotNone(self.memory.get_whatsapp_handoff("solo-crm", chat))
            result = api.whatsapp_web_handoff(chat, api.WhatsAppHandoffBody(active=True),
                                              client="losetaschile")
            self.assertIsNotNone(result["handoff"])
            self.assertIsNone(self.memory.get_whatsapp_handoff("petlabs", chat))
            # Releasing one business never touches the other's pause.
            api.whatsapp_web_handoff(chat, api.WhatsAppHandoffBody(active=False),
                                     client="petlabs")
            self.assertIsNotNone(self.memory.get_whatsapp_handoff("losetaschile", chat))
            for bad_chat, client, code in (("no-es-un-chat", "losetaschile", 400),
                                           (chat + "\n", "losetaschile", 400),
                                           (chat, "no-existe", 404)):
                with self.assertRaises(HTTPException) as rejected:
                    api.whatsapp_web_handoff(bad_chat, api.WhatsAppHandoffBody(active=True),
                                             client=client)
                self.assertEqual(rejected.exception.status_code, code)
            api.whatsapp_web_handoff(chat, api.WhatsAppHandoffBody(active=False),
                                     client="losetaschile")
            self.assertIsNone(self.memory.get_whatsapp_handoff("losetaschile", chat))

    def test_emergency_stop_works_with_the_bridge_down(self):
        # The button must pause the agent even when the bridge is down, stuck in
        # «connecting», or the chat is older than its 200-chat list.
        import api
        chat = "56933333333@c.us"
        with mock.patch.object(api, "make_memory", return_value=self.memory), \
             mock.patch.object(api, "_whatsapp_web_inbox_request",
                               side_effect=AssertionError("no debe consultar el puente")):
            api.whatsapp_web_handoff(chat, api.WhatsAppHandoffBody(active=True),
                                     client="losetaschile")
        self.assertIsNotNone(SessionMemory(self.path).get_whatsapp_handoff("losetaschile", chat))
        # And the paused chat gets no automatic reply.
        self.zero.memory = SessionMemory(self.path)
        before = self.zero._deliver.call_count
        result = self.inbound("hola, me pueden cotizar?")
        self.assertTrue(result["manual_review"])
        self.assertEqual(self.zero._deliver.call_count, before)


if __name__ == "__main__":
    unittest.main()
