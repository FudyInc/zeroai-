import os
import unittest
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from zero.agents import build_agents
from zero.config import (LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE,
                         LOSETASCHILE_WHATSAPP_CATALOG_URL,
                         WHATSAPP_REVIEW_NOTICES)
from zero.crm import CRM
from zero.losetas_color import color_question
from zero.losetas_polls import (BORDER_MODEL_QUESTION, PAVER_AREA_QUESTION, PAVER_MODEL_QUESTION,
                                DELIVERY_POLL_FACTORY_PICKUP,
                                DELIVERY_POLL_QUESTION, PRODUCT_POLL_QUESTION)
from zero.losetas_shipping import (DELIVERY_ADDRESS_PROMPT, DELIVERY_LOCATION_PROMPT,
                                   DELIVERY_POLL_ADDRESS, DELIVERY_POLL_LOCATION,
                                   SHIPPING_COVERAGE_REPLY, delivery_detail,
                                   shipping_delivery_followup, shipping_coverage_request)
from zero.memory import SessionMemory
from zero.orchestrator import Zero
from zero.pool_border import (POOL_PHOTO_MARKER, border_plan, delegates_piece_calculation,
                              measurement_followup, normalize_pool_border_terms,
                              pool_border_models_reply, roman_pool,
                              unquoted_piece_count,
                              wants_border_budget,
                              wants_product_quote)
from zero.whatsapp_inbound import parse_inbound as parse_meta


# La pregunta de fecha del primer presupuesto del día (zero/losetas_daily_date.py) manda
# un mensaje aparte a «Losetas Diego»; aquí se cuentan solo los envíos al grupo de revisión.
_SIN_PREGUNTA_DE_FECHA = mock.patch("zero.losetas_daily_date.needs_question", return_value=False)


def setUpModule():
    _SIN_PREGUNTA_DE_FECHA.start()


def tearDownModule():
    _SIN_PREGUNTA_DE_FECHA.stop()



class PoolBorderCountTest(unittest.TestCase):
    def priced_memory(self, include_corner=True, include_tone=True, include_whale=False):
        memory = SessionMemory(None)
        memory.register_client("losetaschile", "STARTER")
        items = [{"id": "borde-recto-nariz-50x50", "name": "Borde recto con nariz 50x50",
                  "unit_price": 6000, "unit": "unidad"}]
        if include_whale:
            items.append({"id": "borde-ballena-50x40", "name": "Borde ballena 50x40",
                          "unit_price": 5500, "unit": "unidad"})
        if include_corner:
            items.append({"id": "esquina-piscina-50x50", "name": "Esquina piscina 50x50",
                          "unit_price": 3600, "unit": "unidad"})
        memory.set_client_pricing("losetaschile", {"currency": "CLP", "iva_rate": 0,
                                                   "items": items})
        for text in ("Mi piscina es rectangular de 6x3", "Borde recto con nariz",
                     "Ñuñoa"):
            memory.add_turn("losetaschile", "test-lead", "lead", text)
        memory.add_turn("losetaschile", "test-lead", "agent", DELIVERY_ADDRESS_PROMPT)
        memory.add_turn("losetaschile", "test-lead", "lead", "Mi comuna es Ñuñoa")
        if include_tone:
            memory.add_turn("losetaschile", "test-lead", "agent", color_question())
            memory.add_turn("losetaschile", "test-lead", "lead", "beige")
        return memory

    def test_asks_for_tone_before_budget(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory(include_tone=False))
        history = [{"role": "lead", "text": "Pastelones"},
                   {"role": "agent", "text": PAVER_AREA_QUESTION},
                   {"role": "lead", "text": "20"},
                   {"role": "agent", "text": "Catálogo Pastelones"},
                   {"role": "agent", "text": "Anoté 20 m². " + PAVER_MODEL_QUESTION}]
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "Laja española", lead={"key": "test-lead"},
                channel="whatsapp", history=history)
        dispatch.assert_not_called()
        self.assertIn("¿Qué color prefiere?", result["reply"])
        self.assertIn("media_asset", result)
        self.assertNotIn("quote", result)

    def test_confirmed_six_by_three_rule(self):
        history = [
            {"role": "lead", "text": "Es rectangular de 6x3"},
            {"role": "lead", "text": "Borde recto con nariz"},
        ]
        plan, _ = border_plan(
            "¿Cuántos pastelones caben en una piscina de 6x3 rectangular?", history)
        self.assertEqual((plan["straight"], plan["corners"]), (36, 4))

    def test_newer_measurement_replaces_old_one(self):
        history = [
            {"role": "lead", "text": "Mi piscina mide 7x3"},
            {"role": "lead", "text": "Es rectangular de 6x3"},
            {"role": "lead", "text": "Borde recto con nariz"},
        ]
        plan, _ = border_plan("¿Cuántos bordes necesito?", history)
        self.assertEqual(plan["straight"], 36)

    def test_product_size_does_not_replace_pool_size(self):
        history = [
            {"role": "lead", "text": "Mi piscina es rectangular de 6x3"},
            {"role": "lead", "text": "Borde recto con nariz"},
        ]
        plan, _ = border_plan("¿Cuánto cuestan los bordes rectos 50x50?", history)
        self.assertEqual((plan["straight"], plan["corners"]), (36, 4))

    def test_piece_size_after_any_border_wording_is_not_the_pool(self):
        # Real chat 2026-11-20: «Borde con nariz de 50x50 … piscina es de 7 x 3.50»
        # was read as a 50×50 m pool: 400 borders instead of 42.
        for text in ("Borde con nariz de 50x50 gris y la piscina  es de 7 x 3.50 rectangular",
                     "Borde nariz 50x50 gris, piscina de 7 x 3.50 rectangular",
                     "Quiero el borde con nariz gris de 50x50 para piscina rectangular de 7 x 3.50",
                     "La piscina es rectangular de 7 x 3.50 y quiero borde con nariz de 50x50"):
            with self.subTest(text=text):
                plan, _ = border_plan(text, [])
                self.assertEqual((plan["straight"], plan["corners"]), (42, 4))

    def test_piece_size_alone_still_asks_for_the_pool(self):
        plan, reply = border_plan("Borde con nariz de 50x50 gris", [])
        self.assertIsNone(plan)
        self.assertTrue(reply)

    def test_rejected_pastelones_do_not_trigger_order_budget(self):
        self.assertFalse(wants_border_budget("No quiero pastelones"))
        self.assertFalse(wants_border_budget("No quiero pastelones, ¿cuánto cuestan?"))

    def test_pool_border_request_triggers_color_flow(self):
        self.assertTrue(wants_border_budget("Necesito bordes de piscina"))
        self.assertTrue(wants_border_budget("Busco bordes para mi piscina"))

    def test_single_typo_in_bordes_still_asks_pool_measurements(self):
        for question in ("necesito pordes para mi piscina",
                         "quiero bordez para piscina", "busco bodes para mi piscina"):
            with self.subTest(question=question):
                self.assertTrue(wants_border_budget(question))
                plan, reply = border_plan(question, [])
                self.assertIsNone(plan)
                self.assertIn("largo y ancho en metros", reply)
        self.assertEqual(normalize_pool_border_terms("necesito pordes para mi piscina"),
                         "necesito bordes para mi piscina")

    def test_typo_request_routes_without_model_or_long_question_list(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result("losetaschile",
                                          "necesito pordes para mi piscina",
                                          lead={"key": "new-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("largo y ancho en metros", result["reply"])
        self.assertNotIn("comuna", result["reply"])

    def test_model_question_uses_active_pricing_and_pool_context(self):
        memory = self.priced_memory(include_tone=False)
        memory.set_client_pricing("losetaschile", {"currency": "CLP", "iva_rate": 0,
            "items": [
                {"id": "borde-recto-nariz-50x50", "name": "Borde recto con nariz 50x50", "unit_price": 6000},
                {"id": "borde-ballena-50x40", "name": "Borde ballena 50x40", "unit_price": 6800},
                {"id": "esquina-piscina-50x50", "name": "Esquina piscina 50x50", "unit_price": 3600},
            ]})
        memory.clients["losetaschile"]["conversations"]["test-lead"] = [
            {"role": "lead", "text": "necesito pordes para mi piscina"},
            {"role": "agent", "text": "¿Cuáles son las medidas de su piscina?"},
        ]
        zero = Zero(build_agents(mock=True), memory=memory)
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result("losetaschile", "¿Qué modelos hay?",
                                          lead={"key": "test-lead"}, channel="whatsapp")
            catalog_result = zero.converse_result(
                "losetaschile", "¿Me mandas el catálogo?",
                lead={"key": "test-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertEqual(catalog_result["intent"], "catalog")
        self.assertEqual(catalog_result["reply"], LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        mixed_result = zero.converse_result(
            "losetaschile", "¿Tienen catálogo y hacen despacho?",
            lead={"key": "test-lead"}, channel="whatsapp")
        self.assertEqual(mixed_result["reply"], LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        self.assertNotIn("delivery_poll", mixed_result)
        quote_result = zero.converse_result(
            "losetaschile", "Quisiera cotizar bordes de piscina, ¿tienes catálogo?",
            lead={"key": "test-lead"}, channel="whatsapp")
        self.assertEqual(quote_result["intent"], "catalog")
        self.assertEqual(quote_result["reply"], "Catálogo Bordes de Piscina")
        self.assertEqual(quote_result["catalog_document"]["category"], "bordes")
        self.assertNotIn("quote", quote_result)
        self.assertIn("Borde recto con nariz 50x50", result["reply"])
        self.assertIn("Borde ballena 50x40", result["reply"])
        self.assertIn("¿Cuál modelo le interesa?", result["reply"])
        self.assertIn(LOSETASCHILE_WHATSAPP_CATALOG_URL, result["reply"])
        self.assertNotIn("medidas de su piscina", result["reply"])
        self.assertNotIn("$", result["reply"])
        first_contact = pool_border_models_reply("¿Qué modelos hay?", [], {"items": []})
        self.assertIn(LOSETASCHILE_WHATSAPP_CATALOG_URL, first_contact)
        self.assertIn("¿Qué producto busca?", first_contact)
        self.assertIsNone(pool_border_models_reply("¿Qué modelos de pago hay?", [],
                                                  {"items": []}))
        no_priced_models = pool_border_models_reply(
            "¿Qué modelos hay?", [{"role": "lead", "text": "Necesito bordes de piscina"}],
            {"items": []})
        self.assertIn(LOSETASCHILE_WHATSAPP_CATALOG_URL, no_priced_models)
        self.assertNotIn("precio", no_priced_models)
        other_borders = pool_border_models_reply(
            "¿Qué bordes tienen?", [], {"items": [
                {"id": "borde-ballena-50x40", "name": "Borde ballena 50x40"}]})
        self.assertIn("Borde ballena 50x40", other_borders)
        self.assertIn(LOSETASCHILE_WHATSAPP_CATALOG_URL, other_borders)
        for request in ("¿Tienen catálogo?", "¿Me mandas el catálogo?",
                        "Catalogo", "Catálogo", "catálogo!",
                        "Me puedes mandar el catálogo de bordes",
                        "Podrías mandarme el catálogo de bordes",
                        "Envíame el catálogo de bordes de piscina",
                        "Solo envía el catálogo",
                        "No me mandes precios, solo el catálogo por favor",
                        "No me mandes presupuesto, mándame el catálogo",
                        "Todavía no me mandes presupuesto; envíame el catálogo",
                        "Quisiera cotizar bordes de piscina, ¿tienes catalogo?"):
            with self.subTest(request=request):
                catalog_reply = pool_border_models_reply(request, [], {"items": [
                    {"id": "borde-ballena-50x40", "name": "Borde ballena 50x40"}]})
                self.assertEqual(catalog_reply, LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        for mention in ("Ya vi el catálogo, quiero cotizar", "Ya vi el catálogo?",
                        "¿Está actualizado el catálogo?", "¿Ese es su catálogo?",
                        "No quiero ver el catálogo", "No me mandes el catálogo",
                        "No me mandes catálogos por favor",
                        "No quiero catálogos por favor",
                        "¿Tienen catálogo? No me mandes nada todavía",
                        "¿Tienen catálogo? Solo quería saber, no me envíes el enlace",
                        "Quiero ver el catálogo pero todavía no lo mandes",
                        "Envíame el catálogo, pero no ahora",
                        "Quiero ver el catálogo, pero no me lo mandes hasta mañana",
                        "No me mandes catálogo, ¿qué modelos hay?"):
            with self.subTest(mention=mention):
                self.assertIsNone(pool_border_models_reply(mention, [], {"items": []}))
        self.assertIsNone(pool_border_models_reply(
            "¿Qué modelos de pastelones hay?",
            [{"role": "lead", "text": "Necesito bordes para piscina"}],
            {"items": [{"id": "borde-ballena-50x40", "name": "Borde ballena 50x40"}]}))

    def test_category_catalogs_route_to_separate_documents(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        borders = zero.converse_result("losetaschile", "Envíame el catálogo de bordes",
                                       channel="whatsapp")
        pavers = zero.converse_result("losetaschile", "Catálogo de pastelones",
                                      channel="whatsapp")
        generic = zero.converse_result("losetaschile", "Catálogo", channel="whatsapp")
        self.assertEqual(borders["reply"], "Catálogo Bordes de Piscina")
        self.assertEqual(pavers["reply"], "Catálogo Pastelones")
        self.assertEqual(borders["catalog_document"]["category"], "bordes")
        self.assertEqual(pavers["catalog_document"]["category"], "pastelones")
        self.assertEqual(borders["catalog_document"]["pricing"]["items"][0]["unit_price"], 6000)
        self.assertEqual(generic["reply"], LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        self.assertNotIn("catalog_document", generic)
        postponed = zero.converse_result(
            "losetaschile", "Envíame el catálogo de bordes, pero no ahora",
            channel="whatsapp")
        self.assertNotIn("catalog_document", postponed)

    def test_recent_catalog_messages_route_to_documents_despite_typo(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for message, category in (("Catalogo bordes", "bordes"),
                                  ("Cagalogo de pastelones", "pastelones")):
            with self.subTest(message=message):
                result = zero.converse_result("losetaschile", message,
                                              channel="whatsapp")
                self.assertEqual(result["catalog_document"]["category"], category)
        postponed = zero.converse_result(
            "losetaschile", "Cagalogo de pastelones, pero no ahora",
            channel="whatsapp")
        self.assertNotIn("catalog_document", postponed)

    def test_category_catalog_waits_when_customer_postpones_or_only_asks_availability(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for message in ("Mándame el catálogo de bordes mañana",
                        "¿Tienen catálogo de bordes? No me lo envíen todavía",
                        "No tienen catálogo de bordes, ¿verdad?"):
            with self.subTest(message=message):
                result = zero.converse_result("losetaschile", message,
                                              channel="whatsapp")
                self.assertNotIn("catalog_document", result)

    def test_category_catalog_uncertain_document_result_stops_without_text(self):
        memory = self.priced_memory()
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=CRM(None))
        zero._deliver = mock.Mock()
        with mock.patch("zero.whatsapp_web.send_catalog_document",
                        side_effect=RuntimeError("resultado incierto")) as send_document:
            result = zero.handle_inbound(
                "56933333333", "Envíame el catálogo de bordes",
                to_phone_id="56911111111", whatsapp_chat_id="56933333333@c.us")
        send_document.assert_called_once()
        zero._deliver.assert_not_called()
        self.assertEqual(result["delivery"]["status"], "error")
        self.assertIn("resultado incierto", result["delivery"]["error"])

    def test_category_catalog_sends_one_document_without_text_reply(self):
        memory = self.priced_memory()
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=CRM(None))
        zero._deliver = mock.Mock()
        with mock.patch("zero.whatsapp_web.send_catalog_document",
                        return_value={"id": "catalog-1", "ack": 0}) as send_document:
            result = zero.handle_inbound(
                "56933333333", "Envíame el catálogo de pastelones",
                to_phone_id="56911111111", whatsapp_chat_id="56933333333@c.us")
        send_document.assert_called_once()
        zero._deliver.assert_not_called()
        self.assertEqual(result["delivery"]["status"], "sent")
        self.assertEqual(result["delivery"]["id"], "catalog-1")
        self.assertEqual(send_document.call_args.args[3], "pastelones")

    def test_simple_greeting_does_not_dispatch_model(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        with mock.patch("zero.orchestrator.whatsapp_greeting", return_value="Buenas noches"), \
             mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result("losetaschile", "hola buenas",
                                          lead={"key": "new-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertEqual(result["reply"], "¡Buenas noches!")

    def test_live_greetings_open_the_product_poll_without_model(self):
        # Seen live 2026-10-15: «Hola buenas tardes» reached the model and no poll was sent.
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for text in ("Hola buenas tardes", "Hola, buenas noches", "hola buenos días",
                     "Buenas tardes, ¿cómo están?", "Hola buenas tardes soy Diego"):
            with self.subTest(text=text), \
                 mock.patch("zero.orchestrator.whatsapp_greeting", return_value="Buenas noches"), \
                 mock.patch.object(zero, "dispatch") as dispatch:
                result = zero.converse_result("losetaschile", text,
                                              lead={"key": "new-lead"}, channel="whatsapp")
                dispatch.assert_not_called()
                self.assertEqual(result["customer_poll"], "product")
        self.assertIn("Diego", result["reply"])

    def test_greeting_with_a_question_is_not_a_simple_greeting(self):
        from zero.orchestrator import _simple_greeting
        for text in ("Hola, realizan despachos?", "Buenas tardes necesito bordes",
                     "hola quiero cotizar"):
            with self.subTest(text=text):
                self.assertFalse(_simple_greeting(text))

    def test_typed_product_name_asks_size_first(self):
        # Seen live 2026-10-15: «Bordes de piscina» typed instead of voted got a model reply.
        from zero.pool_border import _MEASUREMENT_QUESTION
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for text, question in (("Bordes de piscina", _MEASUREMENT_QUESTION),
                               ("bordes", _MEASUREMENT_QUESTION),
                               ("Pastelones", PAVER_AREA_QUESTION),
                               ("pastelón", PAVER_AREA_QUESTION),
                               ("Necesito bordes de piscina", _MEASUREMENT_QUESTION)):
            with self.subTest(text=text), mock.patch.object(zero, "dispatch") as dispatch:
                result = zero.converse_result("losetaschile", text,
                                              lead={"key": "new-lead"}, channel="whatsapp")
                dispatch.assert_not_called()
                self.assertEqual(result["reply"], question)
                self.assertNotIn("catalog_document", result)

    def test_self_description_is_not_taken_as_a_name(self):
        from zero.orchestrator import _introduced_name
        self.assertIsNone(_introduced_name("Hola soy nuevo"))
        self.assertIsNone(_introduced_name("soy arquitecto"))
        self.assertEqual(_introduced_name("hola buenas tardes soy diego"), "Diego")

    def test_repeated_typed_category_does_not_resend_catalog(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        history = [{"role": "lead", "text": "Bordes de piscina"},
                   {"role": "agent", "text": "Catálogo Bordes de Piscina"},
                   {"role": "agent", "text": color_question()}]
        draft = SimpleNamespace(result={"reply": "¿Qué color prefiere?", "intent": "info"},
                                status="ok")
        with mock.patch.object(zero, "dispatch", return_value=draft):
            result = zero.converse_result("losetaschile", "bordes", lead={"key": "k"},
                                          channel="whatsapp", history=history)
        self.assertNotIn("catalog_document", result)
        with mock.patch.object(zero, "dispatch") as dispatch:
            switched = zero.converse_result("losetaschile", "Pastelones", lead={"key": "k"},
                                            channel="whatsapp", history=history)
        dispatch.assert_not_called()
        self.assertEqual(switched["reply"], PAVER_AREA_QUESTION)

    def test_factory_pickup_budget_includes_map_pin(self):
        from zero.losetas_budget import format_internal_budget
        from zero.losetas_polls import FACTORY_MAP_URL
        quote = {"currency": "CLP", "total": 6000, "delivery_detail":
                 "Retiro en fábrica: Los Granados 029, La Pintana",
                 "lines": [{"qty": 1, "name": "Borde", "unit_price": 6000, "subtotal": 6000}]}
        text = format_internal_budget(quote, profile_name="Diego", phone="56912345678",
                                      tone="gris")
        self.assertIn(FACTORY_MAP_URL, text)
        self.assertTrue(FACTORY_MAP_URL.startswith("https://maps.app.goo.gl/"))

    def test_stefano_repeated_model_question_reaches_customer(self):
        memory = self.priced_memory(include_tone=False)
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        crm = CRM(None)
        rec = crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        for role, text in (("lead", "necesito pordes para mi piscina"),
                           ("agent", "¿Cuáles son las medidas de su piscina?"),
                           ("lead", "mi piscina mide 10 x 200 metros")):
            memory.add_turn("losetaschile", rec["key"], role, text)
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web",
                                                "id": "reply-1"})
        with mock.patch.object(zero, "dispatch") as dispatch:
            first = zero.handle_inbound("56933333333", "que modelos hay?",
                                        to_phone_id="56911111111",
                                        whatsapp_chat_id="56933333333@c.us")
            second = zero.handle_inbound("56933333333", "que modelos tienen?",
                                         to_phone_id="56911111111",
                                         whatsapp_chat_id="56933333333@c.us")
        dispatch.assert_not_called()
        self.assertEqual(first["delivery"]["status"], "sent")
        self.assertEqual(second["delivery"]["status"], "sent")
        self.assertIn("Borde recto con nariz", first["reply"])
        self.assertIn("Borde recto con nariz", second["reply"])
        self.assertIn(LOSETASCHILE_WHATSAPP_CATALOG_URL, first["reply"])
        self.assertIn("\n\n", first["reply"])
        self.assertIn(LOSETASCHILE_WHATSAPP_CATALOG_URL, second["reply"])
        self.assertIn(LOSETASCHILE_WHATSAPP_CATALOG_URL,
                      zero._deliver.call_args.args[3]["body"])
        self.assertFalse(any(n in second["reply"] for n in WHATSAPP_REVIEW_NOTICES))

    def test_repeated_catalog_request_sends_only_link(self):
        for question in ("Catalogo", "¿Tienen catálogo y hacen despacho?",
                         "¿Cuánto cuesta el despacho y tienen catálogo?"):
            with self.subTest(question=question):
                memory = self.priced_memory(include_tone=False)
                memory.set_client_agent_profile("losetaschile", {
                    "whatsapp_number": "56911111111", "response_mode": "automatic"})
                crm = CRM(None)
                crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
                zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
                zero._deliver = mock.Mock(return_value={
                    "status": "sent", "via": "whatsapp_web", "id": "reply-1"})
                with mock.patch("zero.whatsapp_web.send_delivery_poll") as send_poll, \
                     mock.patch.object(zero, "dispatch") as dispatch:
                    first = zero.handle_inbound(
                        "56933333333", question, to_phone_id="56911111111",
                        whatsapp_chat_id="56933333333@c.us")
                    second = zero.handle_inbound(
                        "56933333333", question, to_phone_id="56911111111",
                        whatsapp_chat_id="56933333333@c.us")
                dispatch.assert_not_called()
                send_poll.assert_not_called()
                for result in (first, second):
                    self.assertEqual(result["delivery"]["status"], "sent")
                    self.assertEqual(result["reply"], LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
                    self.assertFalse(result.get("manual_review", False))

    def test_catalog_request_wins_over_pending_offer(self):
        memory = self.priced_memory(include_tone=False)
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic",
            "offer_flow": True})
        crm = CRM(None)
        rec = crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        memory.set_pending_offer("losetaschile", rec["key"], "summary")
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={
            "status": "sent", "via": "whatsapp_web", "id": "reply-1"})
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.handle_inbound(
                "56933333333", "Sí, me mandas el catálogo?",
                to_phone_id="56911111111", whatsapp_chat_id="56933333333@c.us")
        dispatch.assert_not_called()
        self.assertEqual(result["intent"], "catalog")
        self.assertEqual(result["reply"], LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        self.assertEqual(zero._deliver.call_args.args[3]["body"],
                         LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        self.assertIsNotNone(memory.get_pending_offer("losetaschile", rec["key"]))

    def test_outlier_pool_measurements_are_confirmed_before_other_questions(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory(include_tone=False))
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result("losetaschile", "mi piscina mide 10 x 200 metros",
                                          lead={"key": "new-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("confirmar el largo y ancho", result["reply"])
        self.assertNotIn("modelo", result["reply"])

    def test_unverified_payment_and_discount_are_not_invented(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory(include_tone=False))
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result("losetaschile", "como se paga?",
                                          lead={"key": "new-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertEqual(result["intent"], "handoff")   # a person answers it once, then it is learned
        self.assertIn("medios de pago", result["gap_reason"])
        for question, expected in (("tienen algun descuento?", "descuento confirmado"),):
            with self.subTest(question=question), mock.patch.object(zero, "dispatch") as dispatch:
                result = zero.converse_result("losetaschile", question,
                                              lead={"key": "new-lead"}, channel="whatsapp")
                dispatch.assert_not_called()
                self.assertIn(expected, result["reply"])

    def test_pool_order_asks_measurements_before_model(self):
        plan, question = border_plan("Necesito bordes de piscina", [])
        self.assertIsNone(plan)
        self.assertIn("medidas de su piscina", question)
        self.assertIn("largo y ancho en metros", question)
        self.assertNotIn("modelo", question)

    def test_measurement_answer_continues_without_model(self):
        memory = self.priced_memory(include_tone=False)
        memory.clients["losetaschile"]["conversations"]["test-lead"] = [
            {"role": "lead", "text": "Necesito bordes de piscina rectangular"},
            {"role": "lead", "text": "Borde recto con nariz"},
            {"role": "agent", "text": "¿Cuáles son las medidas de su piscina? Necesito largo y ancho en metros."},
        ]
        zero = Zero(build_agents(mock=True), memory=memory)
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result("losetaschile", "6x3 m",
                                          lead={"key": "test-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("¿Qué color prefiere?", result["reply"])
        self.assertIn("media_asset", result)

    def test_measurements_already_supplied_are_not_requested_again(self):
        plan, question = border_plan("Necesito bordes de piscina rectangular de 6x3 m", [])
        self.assertIsNone(plan)
        self.assertIn("modelo", question)
        self.assertNotIn("medidas", question)

    def test_unknown_product_asks_instead_of_guessing(self):
        plan, clarification = border_plan("¿Cuántos pastelones para piscina 6x3?", [])
        self.assertIsNone(plan)
        self.assertIn("Qué modelo", clarification)

    def test_non_half_metre_sides_round_up_with_a_review_note(self):
        # Cliente del anuncio, 2026-11-10: «9,60 x 4» dejaba al cliente sin cantidad.
        plan, clarification = border_plan("¿Cuántos bordes para piscina rectangular 6,2x3?",
                                          [{"role": "lead", "text": "Borde recto con nariz"}])
        self.assertEqual(clarification, "")
        self.assertEqual((plan["width"], plan["length"]), (Decimal("6.5"), Decimal("3")))
        self.assertEqual(plan["review_notes"],
                         ["Medidas 6,2 × 3 m redondeadas a 6,5 × 3 m para el cálculo: revisar cortes."])

    def test_conversation_uses_verified_count_without_model(self):
        memory = self.priced_memory()
        memory.add_turn("losetaschile", "test-lead", "lead", "Borde recto con nariz")
        zero = Zero(build_agents(mock=True), memory=memory)
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "¿Cuántos pastelones para una piscina rectangular de 6x3?",
                lead={"key": "test-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("*Presupuesto de productos*", result["reply"])
        self.assertIn("*Total productos: $230.400*", result["reply"])
        self.assertNotIn("necesitarás", result["reply"].lower())

    def test_generic_pastelon_request_asks_area_before_catalog(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for request in ("Necesito pastelones", "Hola, necesito pastelones",
                        "Necesito pastelones para mi piscina de 6x3",
                        "Necesito pastelones de 50x50", "Quiero precio de pastelones"):
            with self.subTest(request=request), mock.patch.object(zero, "dispatch") as dispatch:
                result = zero.converse_result(
                    "losetaschile", request,
                    lead={"key": "test-lead"}, channel="whatsapp")
                dispatch.assert_not_called()
                self.assertEqual(result["reply"], PAVER_AREA_QUESTION)
                self.assertNotIn("catalog_document", result)
                self.assertNotIn("necesitarás", result["reply"].lower())

    def test_pastelon_delivery_waits_for_both_model_and_area(self):
        memory = self.priced_memory()
        memory.clients["losetaschile"]["conversations"]["test-lead"] = [
            {"role": "agent", "text": PRODUCT_POLL_QUESTION},
            {"role": "lead", "text": "Pastelones"},
            {"role": "agent", "text": color_question()},
            {"role": "lead", "text": "beige"},
            {"role": "agent", "text": "¿Qué modelo del catálogo te interesa y cuántos m² necesitas cubrir?"},
        ]
        zero = Zero(build_agents(mock=True), memory=memory)
        with mock.patch.object(zero, "dispatch") as dispatch:
            only_model = zero.converse_result("losetaschile", "Laja española",
                                               lead={"key": "test-lead"}, channel="whatsapp")
            memory.add_turn("losetaschile", "test-lead", "lead", "Laja española")
            memory.add_turn("losetaschile", "test-lead", "agent", only_model["reply"])
            both = zero.converse_result("losetaschile", "18 m²",
                                        lead={"key": "test-lead"}, channel="whatsapp")
            memory.add_turn("losetaschile", "test-lead", "lead", "18 m²")
            memory.add_turn("losetaschile", "test-lead", "agent", DELIVERY_POLL_QUESTION)
            pickup = zero.converse_result("losetaschile", DELIVERY_POLL_FACTORY_PICKUP,
                                          lead={"key": "test-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("¿Cuántos m²", only_model["reply"])
        self.assertNotIn("delivery_poll", only_model)
        self.assertTrue(both.get("delivery_poll"))
        self.assertIn("retiro en fábrica", pickup["reply"])
        self.assertNotIn("tamaño del modelo", pickup["reply"])

    def test_negated_product_does_not_get_straight_border_count(self):
        plan, _ = border_plan(
            "No quiero borde recto con nariz; ¿cuántos pastelones para piscina rectangular 6x3?", [])
        self.assertIsNone(plan)

    def test_oval_pool_does_not_get_rectangle_count(self):
        plan, _ = border_plan(
            "Bordes ballena para piscina ovalada de 6x3", [])
        self.assertIsNone(plan)

    def test_rectangle_shape_must_be_confirmed_for_whale_borders(self):
        plan, clarification = border_plan(
            "Bordes ballena para piscina 6x3", [])
        self.assertIsNone(plan)
        self.assertIn("rectangular", clarification)

    def test_straight_borders_never_ask_for_shape_or_photo(self):
        # Diego, 2026-10-26: the photo is only for whale borders on a Roman pool.
        plan, _ = border_plan("¿Cuántos bordes rectos con nariz para piscina 6x3?", [])
        self.assertEqual(plan["straight"], 36)
        plan, _ = border_plan("es romana", [
            {"role": "lead", "text": "Borde recto con nariz 50×50"},
            {"role": "lead", "text": "6x3"},
            {"role": "agent", "text": "¿Qué color prefiere?"}])
        self.assertEqual(plan["straight"], 36)

    def test_number_after_an_answered_question_is_not_reread_as_that_answer(self):
        # Marcia, 2026-10-26: the color question went out with the image but was not
        # recorded; her «2» (white) was read as «No es rectangular».
        from zero.losetas_polls import POOL_SHAPE_QUESTION, canonical_choice
        history = [{"role": "agent", "text": POOL_SHAPE_QUESTION},
                   {"role": "lead", "text": "Sí, es rectangular"}]
        self.assertIsNone(canonical_choice("2", history))

    def test_latest_shape_overrides_old_rectangle(self):
        history = [
            {"role": "lead", "text": "Mi piscina es rectangular 6x3"},
            {"role": "lead", "text": "Perdón, es ovalada 6x3"},
            {"role": "lead", "text": "Borde ballena 50x40"},
        ]
        plan, _ = border_plan("¿Cuántos bordes necesito?", history)
        self.assertIsNone(plan)

    def test_latest_product_overrides_old_straight_border(self):
        for whale in ("Mejor quiero borde ballena", "Ahora quiero bordes ballena"):
            with self.subTest(whale=whale):
                history = [
                    {"role": "lead", "text": "Borde recto con nariz"},
                    {"role": "lead", "text": whale},
                    {"role": "lead", "text": "Mi piscina es rectangular 6x3"},
                ]
                plan, _ = border_plan("¿Cuántos bordes necesito?", history)
                # Same piece rule as the straight border, owner-confirmed 2026-10-26.
                self.assertEqual((plan["border_id"], plan["straight"], plan["corners"]),
                                 ("borde-ballena-50x40", 36, 4))

    def test_latest_straight_border_overrides_old_whale(self):
        history = [{"role": "lead", "text": "Borde ballena 50×40"},
                   {"role": "lead", "text": "Mi piscina es rectangular 6x3"}]
        plan, _ = border_plan("Perdon borde recto con nariz", history)
        self.assertEqual(plan["border_id"], "borde-recto-nariz-50x50")

    def test_model_size_is_never_read_as_the_pool(self):
        # Real chat 2026-10-26: «Borde ballena 50×40» was read as a 50×40 m pool
        # and the budget said 360 borders for an 8×4 pool.
        history = [{"role": "lead", "text": "8x4"},
                   {"role": "lead", "text": "Borde ballena 50×40"},
                   {"role": "lead", "text": "Perdon borde recto con nariz"},
                   {"role": "lead", "text": "Presupuesto"}]
        plan, _ = border_plan("Sí, es rectangular", history)
        self.assertEqual((plan["width"], plan["length"], plan["straight"]), (8, 4, 48))

    def test_pool_size_after_a_model_word_is_still_the_pool(self):
        for text in ("Bordes con 8x4 para mi piscina rectangular",
                     "Piscina rectangular, bordes recto 8x4"):
            with self.subTest(text=text):
                plan, _ = border_plan(text, [{"role": "lead", "text": "Borde recto con nariz"}])
                self.assertEqual(plan["straight"], 48)

    def test_romana_that_is_not_the_pool_asks_nothing(self):
        from zero.pool_border import POOL_PHOTO_REQUEST, roman_pool
        history = [{"role": "agent", "text": "¿La piscina es rectangular?"}]
        for text in ("no es romana, es rectangular", "Mi dirección es Plaza Romana 123",
                     "¿venden lechuga romana?"):
            with self.subTest(text=text):
                self.assertFalse(roman_pool(text, history))
        self.assertFalse(roman_pool("es romana", [{"role": "agent", "text": "¿Algo más?"}]))
        _, ask = border_plan("Mi dirección es Plaza Romana 123",
                             [{"role": "lead", "text": "8x4 rectangular borde recto"}])
        self.assertNotEqual(ask, POOL_PHOTO_REQUEST)

    def test_roman_pool_asks_for_a_photo_right_away(self):
        from zero.pool_border import POOL_PHOTO_REQUEST
        history = [{"role": "lead", "text": "Borde ballena 50x40"},
                   {"role": "agent", "text": "¿Cuáles son las medidas de su piscina?"}]
        for text in ("Es romana", "mi piscina es romana de 8x4", "No es rectangular", "no"):
            with self.subTest(text=text):
                previous = [*history, {"role": "agent", "text": "¿La piscina es rectangular?"}]
                plan, ask = border_plan(text, previous)
                self.assertIsNone(plan)
                self.assertEqual(ask, POOL_PHOTO_REQUEST)
        plan, ask = border_plan("Presupuesto", [{"role": "lead", "text": "8x4"},
                                                {"role": "lead", "text": "es romana"},
                                                {"role": "lead", "text": "Borde ballena 50x40"}])
        self.assertIsNone(plan)
        self.assertEqual(ask, POOL_PHOTO_REQUEST)

    def test_dimensions_in_feet_are_not_treated_as_metres(self):
        plan, clarification = border_plan(
            "¿Cuántos bordes rectos con nariz para piscina rectangular 6x3 pies?", [])
        self.assertIsNone(plan)
        self.assertIn("metros", clarification)

    def test_real_followup_with_typo_uses_previous_pool_details(self):
        history = [
            {"role": "lead", "text": "Es de 6x3"},
            {"role": "lead", "text": "Borde recto con nariz"},
            {"role": "lead", "text": "Si cuantos pastelones caben en una piscina de 6x3 rectangular?"},
        ]
        plan, _ = border_plan(
            "Cuantos bordea necesito entonces para es piscina?", history)
        self.assertEqual((plan["straight"], plan["corners"]), (36, 4))

    def test_calculation_instructions_are_rejected_for_quantity_question(self):
        self.assertTrue(delegates_piece_calculation(
            "¿Cuántos bordes para mi piscina?",
            "Para calcular los bordes, divide el perímetro entre el largo de la pieza."))
        self.assertFalse(delegates_piece_calculation(
            "¿Cómo calculo el perímetro?",
            "Divide el perímetro entre el largo de la pieza."))

    def test_typo_quantity_question_never_asks_customer_to_calculate(self):
        memory = SessionMemory(None)
        memory.register_client("losetaschile", "STARTER")
        zero = Zero(build_agents(mock=True), memory=memory)
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "¿Cuántos bords para mi piscina?", channel="whatsapp")
        dispatch.assert_not_called()
        self.assertNotIn("divide", result["reply"])
        self.assertIn("largo y ancho", result["reply"])

    def test_unquoted_model_piece_count_is_not_delivered(self):
        memory = self.priced_memory()
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web"})
        draft = SimpleNamespace(result={"reply": "Necesitas alrededor de 18 pastelones.",
                                        "intent": "info"}, status="ok")
        with mock.patch.object(zero, "dispatch", return_value=draft):
            result = zero.handle_inbound(
                "56933333333", "Pastelones?", to_phone_id="56911111111",
                whatsapp_chat_id="56933333333@c.us")
        self.assertTrue(result["manual_review"])
        zero._deliver.assert_not_called()
        self.assertTrue(unquoted_piece_count("alrededor de 18 pastelones", None))
        self.assertTrue(unquoted_piece_count("alrededor de 18 unidades", None))
        self.assertTrue(unquoted_piece_count("unos dieciocho pastelones", None))
        self.assertFalse(unquoted_piece_count("36 bordes", {"total": 230400}))

    def test_location_completes_product_subtotal_without_shipping(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "[location]", lead={"key": "test-lead"},
                channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("Borde recto con nariz 50x50: 36 × $6.000 = $216.000", result["reply"])
        self.assertIn("Esquina piscina 50x50: 4 × $3.600 = $14.400", result["reply"])
        self.assertIn("*Total productos: $230.400*", result["reply"])
        self.assertIn("Despacho: por cotizar", result["reply"])
        self.assertEqual(result["quote"]["total"], 230400)
        self.assertTrue(result["quote"]["shipping_pending"])
        self.assertNotIn("shipping", result["quote"])

    def test_list_saved_with_default_iva_still_quotes_final_prices(self):
        # PoolEdge prices are final per unit: a list stored with 19 % (or no
        # rate at all, which defaults to 19 %) must not drop the subtotal.
        for rate in (0.19, None):
            with self.subTest(rate=rate):
                memory = self.priced_memory()
                stored = memory.get_client_pricing("losetaschile")
                if rate is None:
                    stored.pop("iva_rate")
                else:
                    stored["iva_rate"] = rate
                zero = Zero(build_agents(mock=True), memory=memory)
                with mock.patch.object(zero, "dispatch"):
                    result = zero.converse_result(
                        "losetaschile", "[location]", lead={"key": "test-lead"},
                        channel="whatsapp")
                self.assertIn("*Total productos: $230.400*", result["reply"])
                self.assertEqual(result["quote"]["iva"], 0)
                self.assertEqual(result["quote"]["total"], 230400)

    def test_price_and_quantity_question_gets_subtotal(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "¿Cuántos bordes y cuánto cuesta para mi piscina?",
                lead={"key": "test-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("*Total productos: $230.400*", result["reply"])

    def test_plural_price_question_uses_confirmed_order(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "¿Cuánto cuestan los bordes?",
                lead={"key": "test-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("*Total productos: $230.400*", result["reply"])

    def test_shipping_price_does_not_repeat_product_subtotal(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "¿Cuál es el precio del despacho?",
                lead={"key": "test-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertNotIn("quote", result)
        self.assertNotIn("$230.400", result["reply"])
        self.assertIn("compartir su ubicación", result["reply"])
        self.assertTrue(result["delivery_poll"])

    def test_shipping_coverage_questions_use_one_verified_reply(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for question in ("¿Tienen despachos?", "¿Despachan a Los Andes?",
                         "¿Hay flete a mi comuna?"):
            with self.subTest(question=question), mock.patch.object(zero, "dispatch") as dispatch:
                result = zero.converse_result(
                    "losetaschile", question, lead={"key": "test-lead"},
                    channel="whatsapp")
                dispatch.assert_not_called()
                self.assertEqual(result["reply"], SHIPPING_COVERAGE_REPLY)
                self.assertTrue(result["delivery_poll"])
                self.assertNotIn("quote", result)
        self.assertFalse(shipping_coverage_request("¿Llegan los bordes dañados?"))

    def test_regional_transport_is_quoted_by_the_carrier(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for question, place in (("¿Hacen envíos a regiones?", "regiones"),
                                ("le llegan a arika?", "Arica")):
            with self.subTest(question=question):
                result = zero.converse_result(
                    "losetaschile", question, lead={"key": "test-lead"}, channel="whatsapp")
                self.assertIn(f"a {place} enviamos por empresa de transporte", result["reply"])
                self.assertIn("flete por pallet", result["reply"])
                self.assertFalse(result.get("delivery_poll"))

    def test_poll_choice_gets_one_short_instruction(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for choice, expected in ((DELIVERY_POLL_LOCATION, DELIVERY_LOCATION_PROMPT),
                                 (DELIVERY_POLL_ADDRESS, DELIVERY_ADDRESS_PROMPT)):
            with self.subTest(choice=choice), mock.patch.object(zero, "dispatch") as dispatch:
                result = zero.converse_result(
                    "losetaschile", choice, lead={"key": "test-lead"},
                    channel="whatsapp")
                dispatch.assert_not_called()
                self.assertEqual(result["reply"], expected)
                self.assertNotIn("delivery_poll", result)

    def test_shared_location_is_in_internal_quote(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        location = "[location] https://www.google.com/maps?q=-33.610397,-70.643376"
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", location, lead={"key": "test-lead"},
                channel="whatsapp")
        dispatch.assert_not_called()
        self.assertEqual(result["quote"]["delivery_detail"],
                         "Ubicación compartida: https://www.google.com/maps?q=-33.610397,-70.643376")

    def test_delivery_prompt_accepts_city_and_written_address(self):
        history = [{"role": "agent", "text": SHIPPING_COVERAGE_REPLY}]
        self.assertTrue(shipping_delivery_followup("Los Andes", history))
        self.assertTrue(shipping_delivery_followup("¿Los Andes?", history))
        self.assertEqual(delivery_detail("Los Andes", history), "Destino indicado: Los Andes")
        self.assertEqual(delivery_detail("Mi comuna es La Florida", []),
                         "Dirección indicada: La Florida")
        self.assertEqual(delivery_detail("Av. Central 123", history),
                         "Destino indicado: Av. Central 123")
        address_poll_history = [{"role": "agent", "text": DELIVERY_ADDRESS_PROMPT}]
        self.assertTrue(shipping_delivery_followup("Av. Central 123", address_poll_history))
        self.assertEqual(delivery_detail("Av. Central 123", address_poll_history),
                         "Destino indicado: Av. Central 123")
        self.assertFalse(shipping_delivery_followup("gris", history))
        self.assertTrue(shipping_delivery_followup(
            "Los Andes", [{"role": "agent", "text": DELIVERY_LOCATION_PROMPT}]))
        for question in ("¿Qué modelos hay?", "¿Tienen otros bordes?",
                         "necesito pordes para mi piscina", "gracias",
                         "Estoy en duda sobre los modelos"):
            with self.subTest(question=question):
                self.assertFalse(shipping_delivery_followup(question, history))
                self.assertIsNone(delivery_detail(question, history))

    def test_mixed_product_question_does_not_define_shipping_destination(self):
        history = [{"role": "agent", "text": (
            "Indícame el modelo, las medidas de su piscina, las esquinas y "
            "la comuna de entrega para revisar despacho.")}]
        self.assertFalse(shipping_delivery_followup("¿Qué modelos hay?", history))
        self.assertFalse(shipping_delivery_followup("Los Andes", history))

    def test_shipping_price_of_existing_order_does_not_repeat_subtotal(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for question in ("¿Cuánto cuesta el despacho de los bordes?",
                         "¿Cuál es el total del despacho?",
                         "¿Me cotizas el despacho de mi pedido?"):
            with self.subTest(question=question), mock.patch.object(zero, "dispatch") as dispatch:
                result = zero.converse_result(
                    "losetaschile", question,
                    lead={"key": "test-lead"}, channel="whatsapp")
                dispatch.assert_not_called()
                self.assertNotIn("quote", result)
                self.assertNotIn("$230.400", result["reply"])
                self.assertIn("compartir su ubicación", result["reply"])

    def test_product_and_shipping_request_keeps_product_subtotal_separate(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        for question in ("¿Precio de los bordes y del despacho?",
                         "¿Cuánto cuesta el despacho y los bordes?"):
            with self.subTest(question=question), mock.patch.object(zero, "dispatch") as dispatch:
                result = zero.converse_result(
                    "losetaschile", question,
                    lead={"key": "test-lead"}, channel="whatsapp")
                dispatch.assert_not_called()
                self.assertIn("*Total productos: $230.400*", result["reply"])
                self.assertIn("Despacho: por cotizar", result["reply"])

    def test_without_installation_keeps_requested_border_subtotal(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "¿Qué precio tienen los bordes rectos, sin instalación?",
                lead={"key": "test-lead"}, channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("*Total productos: $230.400*", result["reply"])

    def test_long_chat_uses_confirmed_order_before_model_context_is_trimmed(self):
        memory = self.priced_memory()
        for index in range(30):
            memory.add_turn("losetaschile", "test-lead", "agent", f"Turno anterior {index}")
        agents = build_agents(mock=True)
        agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"
        zero = Zero(agents, memory=memory)
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "¿Me das el presupuesto?", lead={"key": "test-lead"},
                channel="whatsapp")
        dispatch.assert_not_called()
        self.assertIn("*Total productos: $230.400*", result["reply"])

    def test_delivery_questions_do_not_trigger_unsolicited_subtotal(self):
        self.assertFalse(wants_product_quote("¿Cuál es su dirección?"))
        self.assertFalse(wants_product_quote("¿Despachan a mi comuna?"))
        self.assertTrue(wants_product_quote("[location]"))
        self.assertTrue(wants_product_quote("Mi dirección es Avenida Central 123"))
        self.assertFalse(wants_product_quote("¿Qué valor tiene la instalación?"))
        self.assertFalse(wants_product_quote("¿Cuánto vale el despacho?"))

    def test_missing_corner_price_does_not_send_partial_subtotal(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory(False))
        with mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.converse_result(
                "losetaschile", "¿Me das el presupuesto?", lead={"key": "test-lead"},
                channel="whatsapp")
        dispatch.assert_not_called()
        self.assertNotIn("quote", result)
        self.assertNotIn("$216.000", result["reply"])

    def test_location_inbound_sends_budget_to_group_for_manual_review(self):
        memory = self.priced_memory()
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic",
            "quote_mode": "manual"})
        crm = CRM(None)
        rec = crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        for text in ("Mi piscina es rectangular de 6x3", "Borde recto con nariz"):
            memory.add_turn("losetaschile", rec["key"], "lead", text)
        memory.add_turn("losetaschile", rec["key"], "agent", color_question())
        memory.add_turn("losetaschile", rec["key"], "lead", "beige")
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web",
                                                "id": "ack-1"})
        meta = {"entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": "56911111111"},
            "messages": [{"from": "56933333333", "type": "location",
                          "location": {"latitude": -33.610397,
                                       "longitude": -70.643376}}],
        }}]}]}
        inbound = parse_meta(meta)[0]
        with mock.patch.object(zero, "dispatch") as dispatch, \
                mock.patch("zero.whatsapp_web.send_group_text",
                           return_value={"id": "internal-1", "ack": 0}) as send_group, \
                mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": "123456789@g.us"}):
            result = zero.handle_inbound(
                inbound["from"], inbound["text"], to_phone_id=inbound["to_phone_id"],
                profile_name="Diego", whatsapp_chat_id="56933333333@c.us")
        dispatch.assert_not_called()
        self.assertEqual(result["delivery"]["status"], "accepted")
        self.assertTrue(result["manual_review"])
        self.assertIsNone(result["customer_ack"])
        zero._deliver.assert_not_called()
        self.assertEqual(send_group.call_args.args[:3],
                         ("losetaschile", "56911111111", "123456789@g.us"))
        internal = send_group.call_args.args[3]
        self.assertIn("Cliente: Diego\nNúmero: +56933333333", internal)
        self.assertIn("Color indicado por cliente: beige", internal)
        self.assertIn("https://www.google.com/maps?q=-33.610397,-70.643376", internal)
        self.assertIn("*Total productos: $230.400*", internal)

    def test_pastelon_selection_does_not_create_budget_without_model_and_area(self):
        memory = self.priced_memory()
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web",
                                                "id": "ack-1"})
        with mock.patch("zero.whatsapp_web.send_catalog_document") as send_document, \
             mock.patch("zero.whatsapp_web.send_group_text") as send_group, \
             mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": "123456789@g.us"}):
            result = zero.handle_inbound(
                "56933333333", "Necesito pastelones", to_phone_id="56911111111",
                whatsapp_chat_id="56933333333@c.us")
        send_document.assert_not_called()
        send_group.assert_not_called()
        self.assertEqual(zero._deliver.call_args.args[3]["body"], PAVER_AREA_QUESTION)
        self.assertNotIn("quote", result)

    def test_catalog_request_sends_only_link_without_budget(self):
        memory = self.priced_memory()
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        crm = CRM(None)
        rec = crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        for text in ("Mi piscina es rectangular de 6x3", "Borde recto con nariz"):
            memory.add_turn("losetaschile", rec["key"], "lead", text)
        memory.add_turn("losetaschile", rec["key"], "agent", color_question())
        memory.add_turn("losetaschile", rec["key"], "lead", "beige")
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={
            "status": "sent", "via": "whatsapp_web", "id": "ack-1"})
        with mock.patch("zero.whatsapp_web.send_group_text") as send_group, \
             mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": "123456789@g.us"}), \
             mock.patch.object(zero, "dispatch") as dispatch:
            result = zero.handle_inbound(
                "56933333333", "Me mandas el catálogo y el presupuesto?",
                to_phone_id="56911111111", whatsapp_chat_id="56933333333@c.us")
        dispatch.assert_not_called()
        send_group.assert_not_called()
        self.assertEqual(result["delivery"]["status"], "sent")
        self.assertEqual(result["reply"], LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        self.assertEqual(zero._deliver.call_args.args[3]["body"],
                         LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        self.assertNotIn("customer_ack", result)

    def test_pastelon_catalog_does_not_submit_budget_before_model_and_area(self):
        memory = self.priced_memory()
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "t"})
        with mock.patch("zero.whatsapp_web.send_catalog_document",
                        return_value={"id": "document-1", "ack": 0}) as send_document, \
                mock.patch("zero.whatsapp_web.send_group_text") as send_group, \
                mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": "123456789@g.us"}):
            for text in ("Necesito pastelones", "20"):
                result = zero.handle_inbound(
                    "56933333333", text, to_phone_id="56911111111",
                    whatsapp_chat_id="56933333333@c.us")
        send_group.assert_not_called()
        self.assertEqual(send_document.call_args.args[3], "pastelones")
        self.assertIn(PAVER_MODEL_QUESTION, zero._deliver.call_args.args[3]["body"])
        self.assertNotIn("1.", zero._deliver.call_args.args[3]["body"])
        self.assertEqual(result["delivery"]["status"], "sent")

    def test_conversational_questions_drive_the_flow_without_polls(self):
        memory = SessionMemory(None)
        memory.register_client("losetaschile", "STARTER")
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "t-1"})
        with mock.patch("zero.whatsapp_web.send_catalog_document",
                        return_value={"id": "document-1", "ack": 0}) as send_document, \
                mock.patch("zero.whatsapp_web.send_catalog_image",
                           return_value={"id": "image-1", "ack": 0}) as send_image, \
                mock.patch("zero.whatsapp_web.send_choice_poll") as send_poll, \
                mock.patch.object(zero, "dispatch") as dispatch:
            zero.handle_inbound("56933333333", "Hola buenas noches", to_phone_id="56911111111",
                                whatsapp_chat_id="56933333333@c.us")
            greeting = zero._deliver.call_args.args[3]["body"]
            zero.handle_inbound("56933333333", "1", to_phone_id="56911111111",
                                whatsapp_chat_id="56933333333@c.us")
            measures = zero._deliver.call_args.args[3]["body"]
            zero.handle_inbound("56933333333", "6x3", to_phone_id="56911111111",
                                whatsapp_chat_id="56933333333@c.us")
        send_poll.assert_not_called()
        send_image.assert_not_called()
        dispatch.assert_not_called()
        self.assertIn(PRODUCT_POLL_QUESTION, greeting)
        self.assertNotIn("1.", greeting)
        self.assertIn("medidas de su piscina", measures)
        self.assertEqual(send_document.call_args.args[3], "bordes")
        self.assertIn(BORDER_MODEL_QUESTION, zero._deliver.call_args.args[3]["body"])
        self.assertNotIn("1.", zero._deliver.call_args.args[3]["body"])
        turns = memory.get_conversation("losetaschile", crm.find_by_contact(
            phone="56933333333", client_id="losetaschile")["key"])
        lead_turns = [t["text"] for t in turns if t["role"] == "lead"]
        self.assertEqual(lead_turns[1:], ["Bordes de piscina", "6x3"])

    def _numbered_chat(self, answers, include_whale=False, full_history=False):
        memory = self.priced_memory(include_tone=False, include_whale=include_whale)
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": "56944444444", "source": "test"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "t"})
        if full_history:
            # As api.py runs it: the WhatsApp prompt reads the whole chat, not 12 turns.
            zero.agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"
        self._last_zero = zero
        results = []
        with mock.patch("zero.whatsapp_web.send_catalog_document",
                        return_value={"id": "document-1", "ack": 0}), \
                mock.patch("zero.whatsapp_web.send_catalog_image",
                           return_value={"id": "image-1", "ack": 0}), \
                mock.patch("zero.whatsapp_web.send_group_text",
                           return_value={"id": "group-1", "ack": 0}) as send_group, \
                mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": "123456789@g.us"}), \
                mock.patch.object(zero, "dispatch") as dispatch:
            for answer in answers:
                results.append(zero.handle_inbound(
                    "56944444444", answer, to_phone_id="56911111111",
                    whatsapp_chat_id="56944444444@c.us"))
        dispatch.assert_not_called()
        return results, send_group

    def test_numbered_border_flow_reaches_group_budget_with_pickup_pin(self):
        from zero.losetas_polls import FACTORY_MAP_URL
        results, send_group = self._numbered_chat(["Hola", "1", "6x3", "1", "5", "3"])
        budget = send_group.call_args.args[3]
        self.assertIn("36 × Borde recto con nariz", budget)
        self.assertIn("4 × Esquina piscina", budget)
        self.assertIn("beige", budget)
        self.assertIn(FACTORY_MAP_URL, budget)
        self.assertTrue(results[-1]["manual_review"])

    def test_customer_asking_for_time_gets_no_reply_and_the_flow_resumes(self):
        # Seen live: «Veo catálogo y respondo» got the model question repeated.
        results, send_group = self._numbered_chat(
            ["Hola", "1", "6x3", "Veo catálogo y respondo", "1", "5", "3"])
        self.assertTrue(results[3]["waiting"])
        sent = [call.args[3]["body"] for call in self._last_zero._deliver.call_args_list]
        self.assertEqual(sum("modelo de borde" in body for body in sent), 1)
        self.assertIn("36 × Borde recto con nariz", send_group.call_args.args[3])

    def test_sizes_in_a_sentence_still_reach_the_budget_on_factory_pickup(self):
        results, send_group = self._numbered_chat(
            ["Hola", "quiero bordes para una piscina de 7 por 3,5", "1", "gris", "3"],
            full_history=True)
        budget = send_group.call_args.args[3]
        self.assertIn("42 × Borde recto con nariz", budget)
        self.assertIn("4 × Esquina piscina", budget)
        self.assertTrue(results[-1]["manual_review"])

    def test_sizes_in_centimetres_are_read_as_metres(self):
        results, send_group = self._numbered_chat(
            ["Hola", "1", "600x300", "1", "5", "3"])
        self.assertIn("36 × Borde recto con nariz", send_group.call_args.args[3])
        plan, _ = border_plan("350 x 200 cm", [
            {"role": "lead", "text": "Borde recto con nariz"},
            {"role": "lead", "text": "Sí, es rectangular"}])
        self.assertEqual(plan["straight"], 22)
        self.assertEqual(border_plan("6x3 pies", [])[1],
                         "¿Las medidas de la piscina están en metros?")

    def test_metres_written_as_mts_are_read(self):
        history = [{"role": "lead", "text": "Borde recto con nariz"},
                   {"role": "lead", "text": "Sí, es rectangular"}]
        for text in ("Piscina de 4 mts x 8 app..", "4 mt. x 8 mtrs", "4 mts por 8 mts"):
            plan, _ = border_plan(text, history)
            self.assertEqual((plan["width"], plan["length"], plan["straight"]),
                             (4, 8, 48), text)

    def test_price_question_asks_measurements_and_no_shape_for_straight_borders(self):
        # Straight borders go on rectangular pools: the shape is a whale-border question.
        results, send_group = self._numbered_chat(
            ["Hola", "cuanto vale el borde recto?", "6x3", "gris", "3"])
        self.assertIn("medidas de su piscina", results[1]["reply"])
        self.assertNotIn("rectangular", results[2]["reply"])
        self.assertIn("36 × Borde recto con nariz", send_group.call_args.args[3])

    def test_oval_pool_answer_asks_for_the_photo(self):
        results, _ = self._numbered_chat(["Hola", "1", "6x3", "2", "es ovalada"],
                                         include_whale=True)
        self.assertIn(POOL_PHOTO_MARKER, results[-1]["reply"])
        self.assertFalse(roman_pool("quiero un pastelón redondo", [
            {"role": "agent", "text": "¿Qué pastelón del catálogo le interesó más?"}]))

    def test_color_typed_before_the_color_question_is_not_asked_again(self):
        results, _ = self._numbered_chat(["Hola", "2", "20 m2", "gris", "3"])
        self.assertNotIn("¿Qué color prefiere?", results[-1]["reply"])
        self.assertIn("¿Cómo prefiere recibir su pedido?", results[-1]["reply"])

    def test_whale_border_is_quoted_with_the_same_rule(self):
        results, send_group = self._numbered_chat(
            ["Hola", "1", "6x3", "2", "Sí", "5", "3"], include_whale=True)
        budget = send_group.call_args.args[3]
        self.assertIn("36 × Borde ballena 50x40", budget)
        self.assertIn("4 × Esquina piscina", budget)
        self.assertTrue(results[-1]["manual_review"])

    def test_customer_corrects_the_model_and_the_quote_continues(self):
        # Real chat 2026-10-26, 8×4 pool: whale first, then «Perdon borde recto con nariz».
        results, send_group = self._numbered_chat(
            ["Hola", "1", "8x4", "2", "Perdon borde recto con nariz", "5", "3"],
            include_whale=True, full_history=True)
        budget = send_group.call_args.args[3]
        self.assertIn("48 × Borde recto con nariz", budget)
        self.assertNotIn("ballena", budget)
        self.assertNotIn("360", budget)

    def test_roman_pool_photo_request_alerts_the_owner(self):
        from zero.pool_border import POOL_PHOTO_REQUEST
        with mock.patch("zero.alerts.notify_owner", return_value={"status": "sent"}) as alert:
            results, send_group = self._numbered_chat(
                ["Hola", "1", "8x4", "2", "es romana", "[image]"], include_whale=True)
        send_group.assert_not_called()
        alert.assert_called_once()
        self.assertIn("+56944444444", alert.call_args.args[0])
        self.assertEqual(results[-1]["intent"], "handoff")
        self.assertTrue(results[-1]["manual_review"])
        self.assertTrue(self._last_zero.memory.get_whatsapp_handoff(
            "losetaschile", "56944444444@c.us"))
        bodies = [c.args[3]["body"] for c in self._last_zero._deliver.call_args_list]
        self.assertIn("foto de la piscina", bodies[-1])
        self.assertNotIn("recibí la foto", bodies[-1])
        [caso] = self._last_zero.memory.list_knowledge_gaps("losetaschile")
        self.assertIn("foto", caso["reason"])

    def test_photo_request_and_alert_are_not_repeated(self):
        with mock.patch("zero.alerts.notify_owner", return_value={"status": "sent"}) as alert:
            results, _ = self._numbered_chat(
                ["Hola", "1", "8x4", "2", "es romana", "Presupuesto", "[image]"],
                include_whale=True)
        alert.assert_called_once()
        bodies = [c.args[3]["body"] for c in self._last_zero._deliver.call_args_list]
        self.assertIn("Quedo atento a la foto", bodies[-1])
        self.assertNotIn("recibí la foto", bodies[-1])
        self.assertEqual(len(self._last_zero.memory.list_knowledge_gaps("losetaschile")), 1)

    def test_question_about_whale_border_is_not_a_selection(self):
        plan, ask = border_plan("¿Tienen borde ballena?", [{"role": "lead", "text": "6x3"}])
        self.assertIsNone(plan)
        self.assertNotEqual(ask, "")

    def test_pastelon_catalog_is_not_resent_when_model_is_still_missing(self):
        zero = Zero(build_agents(mock=True), memory=self.priced_memory())
        history = [{"role": "lead", "text": "Pastelones"},
                   {"role": "agent", "text": PAVER_AREA_QUESTION},
                   {"role": "lead", "text": "20"},
                   {"role": "agent", "text": "Catálogo Pastelones"},
                   {"role": "agent", "text": "Anoté 20 m². " + PAVER_MODEL_QUESTION}]
        with mock.patch.object(zero, "dispatch", return_value=SimpleNamespace(
                result={"reply": "¿Te ayudo a elegir?", "intent": "info"}, status="ok")):
            result = zero.converse_result("losetaschile", "20 m2", lead={"key": "k"},
                                          channel="whatsapp", history=history)
        self.assertNotIn("catalog_document", result)

    def test_pastelon_flow_area_catalog_model_color_then_delivery(self):
        memory = self.priced_memory(include_tone=False)
        memory.set_client_agent_profile("losetaschile", {
            "whatsapp_number": "56911111111", "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": "56933333333", "source": "test"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web",
                                                "id": "ack-1"})
        with mock.patch("zero.whatsapp_web.send_catalog_document",
                        return_value={"id": "document-1", "ack": 0}) as send_document, \
                mock.patch("zero.whatsapp_web.send_catalog_image",
                        return_value={"id": "image-1", "ack": 0}) as send_image, \
                mock.patch("zero.whatsapp_web.send_group_text") as send_group, \
                mock.patch.object(zero, "dispatch") as dispatch, \
                mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": "123456789@g.us"}):
            replies = [zero.handle_inbound(
                "56933333333", text, to_phone_id="56911111111", profile_name="Diego",
                whatsapp_chat_id="56933333333@c.us") for text in
                ("Necesito pastelones", "20", "1", "beige")]
        dispatch.assert_not_called()
        send_group.assert_not_called()
        self.assertEqual(send_document.call_args.args[3], "pastelones")
        self.assertIn("gama-bordes-piscina.jpeg", send_image.call_args.args)
        self.assertEqual(replies[2]["delivery"]["id"], "image-1")
        self.assertIn(DELIVERY_POLL_QUESTION, zero._deliver.call_args.args[3]["body"])

if __name__ == "__main__":
    unittest.main()
