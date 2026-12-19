"""Contratos locales del puente Web; nunca inicia WhatsApp ni envía mensajes."""
import unittest
from unittest import mock

from zero.config import LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE
from zero.whatsapp_web import (parse_message, send_catalog_document, send_catalog_image,
                               read_chat_messages, send_delivery_poll, send_group_text,
                               WhatsAppWebSender)


class WhatsAppWebCatalogTest(unittest.TestCase):
    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_read_chat_messages_verifies_account_and_encodes_chat_id(self, bridge):
        bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                              {"messages": [{"id": "false_56912345678@c.us_1"}]}]
        result = read_chat_messages("losetaschile", "56987654321",
                                    "56912345678@c.us", limit=100)
        self.assertEqual(result["messages"][0]["id"], "false_56912345678@c.us_1")
        self.assertEqual(bridge.call_args.args[0],
                         "/chats/56912345678%40c.us/messages?limit=100")

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_read_chat_messages_rejects_unverified_account(self, bridge):
        bridge.return_value = {"state": "ready", "account": "56900000000"}
        with self.assertRaisesRegex(RuntimeError, "no coincide"):
            read_chat_messages("losetaschile", "56987654321", "56912345678@c.us")
        self.assertEqual(bridge.call_count, 1)

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_catalog_text_disables_link_preview(self, bridge):
        bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                              {"id": "message-1", "ack": 0}]
        result = WhatsAppWebSender().send({
            "client_id": "losetaschile", "whatsapp_from": "56987654321",
            "to": "56912345678", "body": LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE,
            "whatsapp_chat_id": "56912345678@c.us",
        })
        self.assertEqual(result["status"], "sent")
        self.assertEqual(bridge.call_args.args[0], "/send")
        self.assertEqual(bridge.call_args.args[1]["text"],
                         LOSETASCHILE_WHATSAPP_CATALOG_MESSAGE)
        self.assertIs(bridge.call_args.args[1]["link_preview"], False)

    def test_profile_name_is_optional_and_requires_letters(self):
        base = {"id": "event", "from": "56912345678", "to_phone_id": "56987654321",
                "chat_id": "56912345678@c.us", "text": "Hola"}
        self.assertNotIn("profile_name", parse_message(base))
        self.assertNotIn("profile_name", parse_message({**base, "profile_name": " 1234 "}))
        self.assertEqual(parse_message({**base, "profile_name": "  María  Pérez "})["profile_name"],
                         "María Pérez")

    def test_broken_bridge_message_id_is_rejected(self):
        base = {"from": "56912345678", "to_phone_id": "56987654321",
                "chat_id": "56912345678@c.us", "text": "Hola"}
        for bad in ("[object Object]", "losetaschile:[object Object]",
                    "losetaschile:undefined", "losetaschile:null"):
            self.assertIsNone(parse_message({**base, "id": bad}))
        good = "losetaschile:false_56912345678@c.us_3A0F00AABBCCDDEEFF00"
        self.assertEqual(parse_message({**base, "id": good})["id"], good)

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_group_send_checks_account_and_group_id(self, bridge):
        bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                              {"id": "message-1", "ack": 0}]
        result = send_group_text("losetaschile", "56987654321", "123456789@g.us", "Pedido")
        self.assertEqual(result["id"], "message-1")
        self.assertEqual(bridge.call_args.args[0], "/send-group")
        bridge.reset_mock()
        with self.assertRaises(ValueError):
            send_group_text("losetaschile", "56987654321", "56912345678@c.us", "Pedido")
        bridge.assert_not_called()
        with self.assertRaisesRegex(ValueError, "no coincide"):
            send_catalog_image("losetaschile", "56987654321", "56912345678",
                               "gama-bordes-piscina.jpeg", "Foto",
                               chat_id="56900000000@c.us")
        bridge.assert_not_called()

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_image_send_allowlist_and_uncertain_result(self, bridge):
        with self.assertRaises(ValueError):
            send_catalog_image("losetaschile", "56987654321", "56912345678",
                               "../../secrets.txt", "Foto")
        bridge.assert_not_called()
        bridge.side_effect = [{"state": "ready", "account": "56987654321"}, {}]
        with self.assertRaisesRegex(RuntimeError, "sin confirmación"):
            send_catalog_image("losetaschile", "56987654321", "56912345678",
                               "borde-recto-nariz-50x50.png", "Modelo de borde")
        self.assertEqual(bridge.call_args.args[0], "/send-catalog-image")

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_color_image_sends_video_first(self, bridge):
        bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                              {"id": "video-1", "ack": 0}, {"id": "image-1", "ack": 0}]
        result = send_catalog_image("losetaschile", "56987654321", "56912345678",
                                    "gama-bordes-piscina.jpeg", "¿Qué color prefiere?")
        self.assertEqual(result["id"], "image-1")
        paths = [c.args[0] for c in bridge.call_args_list]
        self.assertEqual(paths, ["/status", "/send-catalog-video", "/send-catalog-image"])
        body = bridge.call_args_list[1].args[1]
        self.assertEqual(body["video"], "colores-borde-vertical.mp4")
        self.assertTrue(body["caption"])

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_color_video_failure_still_sends_image(self, bridge):
        for video_outcome in (RuntimeError("Puente WhatsApp Web: HTTP 502"), {}):
            bridge.reset_mock()
            bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                                  video_outcome, {"id": "image-1", "ack": 0}]
            result = send_catalog_image("losetaschile", "56987654321", "56912345678",
                                        "gama-bordes-piscina.jpeg", "¿Qué color prefiere?")
            self.assertEqual(result["id"], "image-1")
            self.assertEqual(bridge.call_count, 3)

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_other_images_send_no_video(self, bridge):
        bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                              {"id": "image-1", "ack": 0}]
        send_catalog_image("losetaschile", "56987654321", "56912345678",
                           "borde-recto-nariz-50x50.png", "Modelo de borde")
        self.assertNotIn("/send-catalog-video", [c.args[0] for c in bridge.call_args_list])

    def test_color_video_file_is_in_catalog_and_bridge_allowlist(self):
        from pathlib import Path
        from zero import config
        root = Path(__file__).resolve().parents[1]
        video = root / "frontend/public/catalog/losetaschile" / config.LOSETASCHILE_COLOR_VIDEO
        self.assertTrue(video.is_file())
        bridge = (root / "whatsapp-web-bridge/index.js").read_text(encoding="utf-8")
        self.assertIn(f"'{config.LOSETASCHILE_COLOR_VIDEO}'", bridge)

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_account_mismatch_never_sends(self, bridge):
        bridge.return_value = {"state": "ready", "account": "56911111111"}
        with self.assertRaisesRegex(RuntimeError, "no coincide"):
            send_group_text("losetaschile", "56987654321", "123456789@g.us", "Pedido")
        self.assertEqual(bridge.call_count, 1)

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_document_send_uses_structured_prices_and_verifies_account(self, bridge):
        pricing = {"items": [
            {"id": "borde-ballena-50x40", "unit_price": 5500},
            {"id": "borde-recto-nariz-50x50", "unit_price": 6000},
        ]}
        bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                              {"id": "document-1", "ack": 0}]
        result = send_catalog_document("losetaschile", "56987654321", "56912345678",
                                       "bordes", pricing, chat_id="56912345678@c.us")
        self.assertEqual(result["id"], "document-1")
        self.assertEqual(bridge.call_args.args[0], "/send-catalog-document")
        self.assertEqual(bridge.call_args.args[1]["prices"]["borde-ballena-50x40"], 5500)
        bridge.reset_mock()
        with self.assertRaises(ValueError):
            send_catalog_document("losetaschile", "56987654321", "56912345678",
                                  "otros", pricing)
        bridge.assert_not_called()

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_designed_pdf_sent_only_when_printed_prices_match(self, bridge):
        from zero import config
        for category, printed in config.LOSETASCHILE_CATALOG_PDF_PRICES.items():
            pricing = {"items": [{"id": k, "unit_price": v} for k, v in printed.items()]}
            bridge.reset_mock()
            bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                                  {"id": "document-1", "ack": 0}]
            send_catalog_document("losetaschile", "56987654321", "56912345678",
                                  category, pricing, chat_id="56912345678@c.us")
            self.assertIs(bridge.call_args.args[1]["static_pdf"], True, category)
            # One changed or missing price falls back to the generated catalog.
            changed = {"items": [dict(item) for item in pricing["items"]]}
            changed["items"][0]["unit_price"] += 100
            for variant in (changed, {"items": pricing["items"][1:]}):
                bridge.reset_mock()
                bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                                      {"id": "document-2", "ack": 0}]
                with self.assertLogs(level="WARNING"):
                    send_catalog_document("losetaschile", "56987654321", "56912345678",
                                          category, variant, chat_id="56912345678@c.us")
                self.assertIs(bridge.call_args.args[1]["static_pdf"], False, category)

    def test_printed_prices_match_catalogs_of_2026_11_21(self):
        # Precios leídos a mano de los PDF del 2026-11-21 (solo imágenes, sin texto).
        from zero import config
        self.assertEqual(config.LOSETASCHILE_CATALOG_PDF_PRICES, {
            "bordes": {"borde-ballena-50x40": 5500, "borde-recto-nariz-50x50": 6000,
                       "extension-borde-piscina": 3800, "esquina-piscina-50x50": 3600},
            "pastelones": {"pastelones-40x40": 1600, "pastelones-50x50": 2600,
                           "pastelon-liso-50x50": 2600, "deck-madera-50x50": 3800,
                           "extension-borde-piscina": 3800},
        })

    def test_accepted_diffs_do_not_block_designed_pdf(self):
        # Lista vigente al 2026-12-03: esquina $3.800 y liso $2.800; los PDF dicen $3.600 y $2.600.
        from zero import config
        from zero.whatsapp_web import catalog_pdf_matches_prices
        self.assertEqual(config.LOSETASCHILE_CATALOG_PDF_ACCEPTED_DIFFS,
                         {"esquina-piscina-50x50", "pastelon-liso-50x50"})
        for category, printed in config.LOSETASCHILE_CATALOG_PDF_PRICES.items():
            live = dict(printed, **{"esquina-piscina-50x50": 3800, "pastelon-liso-50x50": 2800})
            self.assertTrue(catalog_pdf_matches_prices(category, live), category)
            # Cualquier otro precio distinto sigue bloqueando el PDF de diseño.
            other = next(k for k in printed if k not in config.LOSETASCHILE_CATALOG_PDF_ACCEPTED_DIFFS)
            self.assertFalse(catalog_pdf_matches_prices(category, dict(live, **{other: printed[other] + 100})),
                             category)

    def test_designed_pdf_files_exist(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent / "frontend/public/catalog/losetaschile"
        for name in ("catalogo-bordes-pooledge.pdf", "catalogo-pastelones-pooledge.pdf"):
            data = (root / name).read_bytes()
            self.assertTrue(data.startswith(b"%PDF"), name)

    @mock.patch("zero.whatsapp_web.bridge_request")
    def test_delivery_poll_uses_verified_losetas_account(self, bridge):
        bridge.side_effect = [{"state": "ready", "account": "56987654321"},
                              {"id": "poll-1", "ack": 0}]
        result = send_delivery_poll("losetaschile", "56987654321", "56912345678",
                                    "56912345678@c.us")
        self.assertEqual(result["status"], "sent")
        self.assertEqual(bridge.call_args.args[0], "/send-delivery-poll")
        bridge.reset_mock()
        with self.assertRaises(ValueError):
            send_delivery_poll("otro", "56987654321", "56912345678",
                               "56912345678@c.us")
        bridge.assert_not_called()


if __name__ == "__main__":
    unittest.main()
