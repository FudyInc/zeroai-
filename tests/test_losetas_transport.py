import os
import unittest
from unittest import mock

from zero import config
from zero.agents import build_agents
from zero.crm import CRM
from zero.losetas_color import color_question
from zero.losetas_transport import handle_factory_reply, outside_own_zone, transport_destination
from zero.memory import SessionMemory
from zero.orchestrator import Zero
from zero.whatsapp_inbound import parse_inbound as parse_meta
from zero.whatsapp_web import _main_bridge_env, parse_review_group_message

FACTORY = config.LOSETASCHILE_FACTORY_GROUP_ID
REVIEW = "123456789@g.us"


def priced_memory():
    memory = SessionMemory(None)
    memory.register_client("losetaschile", "STARTER")
    memory.set_client_pricing("losetaschile", {"currency": "CLP", "iva_rate": 0, "items": [
        {"id": "borde-recto-nariz-50x50", "name": "Borde recto con nariz 50x50",
         "unit_price": 6000, "unit": "unidad"},
        {"id": "esquina-piscina-50x50", "name": "Esquina piscina 50x50",
         "unit_price": 3600, "unit": "unidad"}]})
    memory.set_client_agent_profile("losetaschile", {
        "whatsapp_number": "56911111111", "response_mode": "automatic", "quote_mode": "manual"})
    return memory


class ZoneTest(unittest.TestCase):
    def test_band_catapilco_to_talca_with_margin_south(self):
        self.assertFalse(outside_own_zone(-33.45))        # Santiago
        self.assertFalse(outside_own_zone(-32.5745))      # Catapilco
        self.assertTrue(outside_own_zone(-32.45))         # La Ligua
        self.assertFalse(outside_own_zone(-35.4232))      # Talca
        self.assertFalse(outside_own_zone(-35.53))        # alrededores de Talca
        self.assertTrue(outside_own_zone(-35.85))         # Linares
        self.assertTrue(outside_own_zone(-36.6))          # Chillán

    def test_destination_from_location_or_place(self):
        self.assertIn("-36.6", transport_destination(
            "Ubicación compartida: https://www.google.com/maps?q=-36.6,-72.1"))
        self.assertIsNone(transport_destination(
            "Ubicación compartida: https://www.google.com/maps?q=-33.61,-70.64"))
        self.assertEqual(transport_destination("Destino indicado: chillan"), "Chillán")
        self.assertEqual(transport_destination("Dirección indicada: Los Robles 45, Concepción"),
                         "Concepción")
        for inside in ("Dirección indicada: Av. Concepción 123, Providencia",
                       "Destino indicado: Talca", "Destino indicado: Rancagua",
                       "Retiro en fábrica: Los Granados 029, La Pintana", "", None):
            self.assertIsNone(transport_destination(inside), inside)


class FactoryGroupTest(unittest.TestCase):
    def test_parser_marks_factory_group_and_bridge_forwards_it(self):
        parsed = parse_review_group_message({
            "id": "m1", "chat_id": FACTORY, "to_phone_id": "56911111111",
            "text": "Aprx 200 mil", "quoted_id": "q1"}, ["losetaschile"])
        self.assertEqual(parsed["client"], "losetaschile")
        self.assertTrue(parsed["factory"])
        with mock.patch.dict(os.environ, {"WHATSAPP_WEB_REVIEW_GROUP_IDS": "1-2@g.us"}):
            ids = _main_bridge_env()["WHATSAPP_WEB_REVIEW_GROUP_IDS"].split(",")
        self.assertEqual(ids, ["1-2@g.us", FACTORY])

    def test_out_of_zone_budget_asks_factory_then_goes_to_review(self):
        memory = priced_memory()
        crm = CRM(None)
        rec = crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        for text in ("Mi piscina es rectangular de 6x3", "Borde recto con nariz"):
            memory.add_turn("losetaschile", rec["key"], "lead", text)
        memory.add_turn("losetaschile", rec["key"], "agent", color_question())
        memory.add_turn("losetaschile", rec["key"], "lead", "beige")
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "a"})
        inbound = parse_meta({"entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": "56911111111"},
            "messages": [{"from": "56933333333", "type": "location",
                          "location": {"latitude": -36.606, "longitude": -72.103}}]}}]}]})[0]
        with mock.patch.object(zero, "dispatch"), \
                mock.patch("zero.whatsapp_web.send_group_text",
                           return_value={"id": "true_x_FACTORYQ1", "ack": 0}) as send_group, \
                mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": REVIEW}):
            result = zero.handle_inbound(
                inbound["from"], inbound["text"], to_phone_id=inbound["to_phone_id"],
                profile_name="Cliente", whatsapp_chat_id="56933333333@c.us")
        self.assertEqual(result["delivery"]["status"], "accepted")
        self.assertEqual(send_group.call_count, 1)
        self.assertEqual(send_group.call_args.args[2], FACTORY)
        asked = send_group.call_args.args[3]
        self.assertIn("*Total productos:", asked)
        self.assertTrue(asked.rstrip().endswith("?"))
        self.assertIn("empresa de transporte", asked.splitlines()[-1])
        # Primer presupuesto del día: la pregunta de fecha va en la misma línea (Diego, 2026-12-21).
        self.assertTrue(asked.rstrip().endswith("¿Y para cuándo estamos dando fecha?"))
        self.assertEqual(memory.clients["losetaschile"]["daily_date"]["question_id"], "true_x_FACTORYQ1")
        self.assertNotIn("review_drafts", memory.clients["losetaschile"])
        zero._deliver.assert_not_called()

        reply = {"client": "losetaschile", "factory": True, "id": "r1", "chat_id": FACTORY,
                 "text": "Aprx 200 mil", "to_phone_id": "56911111111",
                 "quoted_id": "false_x_FACTORYQ1"}
        with mock.patch("zero.whatsapp_web.send_group_text",
                        return_value={"id": "review-1", "ack": 0}) as send_review, \
                mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": REVIEW}):
            out = handle_factory_reply(memory, reply)
            again = handle_factory_reply(memory, dict(reply, id="r2"))
        self.assertEqual(out["posted"], "review-1")
        self.assertNotIn("posted", again)
        self.assertEqual(send_review.call_count, 1)
        self.assertEqual(send_review.call_args.args[2], REVIEW)
        text = send_review.call_args.args[3]
        self.assertTrue(text.startswith("*PRESUPUESTO POOLEDGE · REVISIÓN INTERNA*"))
        self.assertIn("Costo de envío por empresa de transporte (Losetas Diego): «Aprx 200 mil»", text)
        self.assertNotIn(config.LOSETASCHILE_TRANSPORT_PENDING_LINE, text)
        self.assertNotIn("¿Cuánto saldría", text)
        draft = memory.clients["losetaschile"]["review_drafts"]["review-1"]
        self.assertEqual(draft["text"], text)
        self.assertEqual(draft["chat_id"], "56933333333@c.us")

    def test_unrelated_factory_messages_are_ignored(self):
        memory = priced_memory()
        with mock.patch("zero.whatsapp_web.send_group_text") as send_group:
            out = handle_factory_reply(memory, {"client": "losetaschile", "factory": True,
                                                "text": "Hola", "quoted_id": ""})
        send_group.assert_not_called()
        self.assertNotIn("posted", out)


if __name__ == "__main__":
    unittest.main()
