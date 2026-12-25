"""Análisis para volver a publicar: agrupa por pieza, no inventa cifras y no cobra dos veces."""
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

from zero import campaign_review as cr, config, consumo, metaads
from zero.backends import CampaignsBackend, MotorCaido


def ad(ad_id, post_id, spend, leads, **kw):
    return {"ad_id": ad_id, "ad_name": "Post", "post_id": post_id, "creative": {"title": None, "body": None, "call_to_action": None},
            "spend": spend, "impressions": 4000, "clicks": 200, "leads": leads, "deep_leads": leads // 2,
            "views_3s": 400, "views_half": 100, "quality": None, "engagement": None, "thumb": None,
            "post": {"caption": "Bordes 50×50 directo de fábrica", "media_type": "CAROUSEL_ALBUM"}, **kw}


VIDEO = {"id": "1", "media_type": "VIDEO"}


def raw():
    return {"missing": [], "ads": [ad("1", "A", 12000, 30), ad("2", "A", 12000, 30),
                                   ad("3", "B", 12000, 10, post=VIDEO, quality="BELOW_AVERAGE_35"),
                                   ad("4", "C", 1500, 3)],
            "breakdowns": {"region": [{"segmento": "Maule Region", "spend": 900, "leads": None}],
                           "ubicacion": [{"segmento": "facebook · feed", "spend": 30000, "leads": 50},
                                         {"segmento": "facebook · facebook_stories", "spend": 4000, "leads": 20},
                                         {"segmento": "otra · x", "spend": 10, "leads": 1}]}}


ANSWER = {"diagnostico": "P1 costó $400 por conversación. Conviene repetirla.",
          "repetir": [{"pieza": "P1", "por_que": "Costó $400."}, {"pieza": "P9", "por_que": "No existe."}],
          "cambios": [{"pieza": "P2", "campo": "portada", "problema": "No se entiende.",
                       "propuesta": "Muestra el borde en los primeros 3 segundos.", "por_que": "Costó $1.200."},
                      {"pieza": "P2", "campo": "texto", "problema": "Falta.", "propuesta": "Agrega texto.",
                       "por_que": "Subiría 47% las ventas."}],
          "segmentacion": [], "falta_saber": ["Cuántas ventas hubo."],
          "anuncio_nuevo": {"basado_en": "P1", "titulo": "Bordes 50×50", "texto": "Directo de fábrica.",
                            "primeros_3_segundos": "", "llamado": "Escríbenos"},
          "prueba": {"que_cambia": "La portada.", "version_a": "Actual.", "version_b": "Nueva."}}


class Fake:
    def __init__(self, answer=ANSWER):
        self.calls, self.answer = [], answer
        self.last_usage = {"input_tokens": 1000, "output_tokens": 1000}

    def complete(self, system, user, model):
        self.calls.append(user)
        return json.dumps(self.answer)


class PiecesTest(unittest.TestCase):
    def test_same_post_is_one_piece_and_comparisons_respect_sample_size(self):
        a, b, c = cr.pieces(raw()["ads"])
        self.assertEqual((a["veces_publicada"], a["gasto_clp"], a["conversaciones"], a["costo_conversacion_clp"]),
                         (2, 24000, 60, 400))
        self.assertEqual(a["comparacion"], "la más barata por conversación")
        self.assertEqual(b["comparacion"], "más cara que P1, diferencia clara")
        self.assertEqual(c["comparacion"], "pocos datos")
        self.assertEqual((b["nombre"], b["texto"], b["texto_leido"]), ("Video sin texto", "", True))
        self.assertEqual(b["calidad_meta"], ["bajo el promedio (35% inferior)"])
        self.assertIsNone(a["vistas_3s"])       # un carrusel no tiene retención de video

    def test_close_costs_are_not_a_winner(self):
        _, b = cr.pieces([ad("1", "A", 12000, 30), ad("2", "B", 12000, 27)])
        self.assertIn("no concluyente", b["comparacion"])

    def test_unread_post_is_not_reported_as_without_text(self):
        p, = cr.pieces([ad("1", "A", 12000, 30, post=None)])
        self.assertFalse(p["texto_leido"])
        self.assertNotIn("sin texto", p["nombre"])

    def test_breakdowns(self):
        d = cr.build(raw(), "2026-09-01", {})["desgloses"]
        self.assertEqual([r["segmento"] for r in d["ubicacion"]], ["Facebook, inicio", "Facebook, historias"])
        self.assertIn("más barata que el resto", d["ubicacion"][1]["comparacion"])
        self.assertEqual((d["region"][0]["segmento"], d["region"][0]["conversaciones"], d["region"][0]["comparacion"]),
                         ("Maule", None, "sin dato"))


class MetaReadTest(unittest.TestCase):
    def test_review_data_merges_retention_caption_and_missing_breakdown(self):
        source = metaads.MetaAds("act_1", "token")
        paid = {k: v for k, v in ad("1", "A", 5000, 12).items()
                if k not in ("deep_leads", "views_3s", "views_half", "thumb", "post", "quality", "engagement")}

        def pages(path, token, params, **kw):
            if params.get("breakdowns") == "region":
                raise RuntimeError("sin permiso")
            if "breakdowns" in params:
                return [{"publisher_platform": "facebook", "platform_position": "feed", "spend": "10", "actions": []}]
            if path.endswith("/ads"):
                return [{"id": "1", "creative": {"thumbnail_url": "https://x.fbcdn.net/a", "effective_instagram_media_id": "77"}}]
            return [{"ad_id": "1", "video_p50_watched_actions": [{"value": "4"}], "quality_ranking": "AVERAGE",
                     "actions": [{"action_type": "video_view", "value": "9"},
                                 {"action_type": "onsite_conversion.messaging_user_depth_3_message_send", "value": "7"}]}]
        with mock.patch.object(source, "ads", return_value=[paid]), \
             mock.patch.object(metaads, "_graph_pages", side_effect=pages), \
             mock.patch.object(metaads, "_graph", return_value={"id": "77", "media_type": "VIDEO"}):
            out = source.review_data("2026-09-01")
        row, = out["ads"]
        self.assertEqual((row["deep_leads"], row["views_3s"], row["views_half"], row["quality"], row["post"]["media_type"]),
                         (7, 9, 4, "AVERAGE", "VIDEO"))
        self.assertEqual(out["missing"], ["region"])
        self.assertIsNone(out["breakdowns"]["ubicacion"][0]["leads"])


class NumbersTest(unittest.TestCase):
    def test_foreign_numbers(self):
        self.assertEqual(cr.foreign_numbers("Costó $400 en 3 segundos", [400.0]), [])
        for text in ("Costó $45", "Mejora 20%", "Llegó a 1500 personas"):
            self.assertTrue(cr.foreign_numbers(text, [400.0]), text)
        self.assertTrue(cr.foreign_numbers("Despacho en 24 horas", [400.0], strict=True))

    def test_clean_drops_only_what_is_not_backed(self):
        out = cr.clean(ANSWER, cr.build(raw(), "2026-09-01", {}))
        self.assertEqual([c["campo"] for c in out["cambios"]], ["portada"])
        self.assertEqual([r["pieza"] for r in out["repetir"]], ["P1"])
        self.assertEqual(out["descartadas"], 1)

    def test_invented_offer_never_reaches_the_ready_to_publish_text(self):
        answer = {**ANSWER, "anuncio_nuevo": {**ANSWER["anuncio_nuevo"], "texto": "Despacho en 24 horas."}}
        self.assertIsNone(cr.clean(answer, cr.build(raw(), "2026-09-01", {}))["anuncio_nuevo"])

    def test_published_copy_cannot_borrow_a_metric(self):
        data = cr.build(raw(), "2026-09-01", {})
        for claim in ("5% de descuento", "Garantía de 2 años", "Despacho en 9 días", "30% menos este 2026"):
            change = {**ANSWER["cambios"][0], "campo": "texto", "propuesta": claim}
            quoted = {**ANSWER["cambios"][0], "propuesta": f"Pon «{claim}» en la portada."}
            out = cr.clean({**ANSWER, "cambios": [change, quoted],
                            "anuncio_nuevo": {**ANSWER["anuncio_nuevo"], "texto": claim}}, data)
            self.assertEqual((out["cambios"], out["anuncio_nuevo"]), ([], None), claim)
        fine = {**ANSWER["cambios"][0], "campo": "texto", "propuesta": "Usa el texto de P1: «Bordes 50×50»."}
        self.assertEqual(len(cr.clean({**ANSWER, "cambios": [fine]}, data)["cambios"]), 1)

    def test_expected_conversations_ignore_pieces_with_little_data(self):
        data = raw()
        data["ads"].append(ad("5", "D", 100, 2))
        self.assertEqual(cr.build(data, "2026-09-01", {})["prueba_sugerida"]["conversaciones_esperadas"], 30)

    def test_malformed_answer_does_not_crash(self):
        for bad in ({}, {"repetir": "x", "cambios": [None, 3], "falta_saber": {"a": 1}, "prueba": []}):
            self.assertEqual(cr.clean(bad, cr.build(raw(), "2026-09-01", {}))["cambios"], [])


class RunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.dict(os.environ, {"ZERO_CAMPAIGN_REVIEWS_DIR": tmp.name})
        patch.start()
        self.addCleanup(patch.stop)
        self.source = mock.Mock()
        self.source.review_data.side_effect = lambda since: raw()

    def test_same_data_is_not_charged_twice(self):
        fake = Fake()
        first = cr.run("acme", self.source, {}, fake)
        with mock.patch.object(metaads, "today_chile", return_value=datetime(2030, 1, 1).date()):
            again = cr.run("acme", self.source, {}, fake)
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual((first["reused"], again["reused"]), (False, True))
        self.assertEqual(cr.load("acme")["diagnostico"], first["diagnostico"])
        self.assertIsNone(cr.load("otro"))
        self.assertGreater(first["cost_usd"], 0)

    def test_unusable_answer_keeps_the_previous_review(self):
        cr.run("acme", self.source, {}, Fake())
        with self.assertRaises(cr.ReviewError):
            cr.run("acme", self.source, {"nuevo": 1}, Fake({"diagnostico": ""}))
        self.assertTrue(cr.load("acme")["diagnostico"])

    def test_no_ads_or_meta_down_never_calls_claude(self):
        for effect, status in ((lambda s: {"ads": [], "breakdowns": {}, "missing": []}, 409), (RuntimeError("x"), 502)):
            fake = Fake()
            self.source.review_data.side_effect = effect
            with self.assertRaises(cr.ReviewError) as exc:
                cr.run("acme", self.source, {}, fake)
            self.assertEqual((exc.exception.status, fake.calls), (status, []))

    def test_without_key_says_so(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}), self.assertRaises(MotorCaido) as exc:
            cr.run("acme", self.source)
        self.assertEqual(exc.exception.kind, "claude_no_key")

    def test_images_only_from_meta(self):
        with mock.patch("urllib.request.urlopen") as net:
            for url in (None, "http://a.fbcdn.net/x", "https://localhost/x", "https://fbcdn.net.evil.com/x"):
                self.assertIsNone(cr._image(url))
        net.assert_not_called()


class BackendTest(unittest.TestCase):
    def setUp(self):
        on = mock.patch.object(config, "CAMPAIGNS_CLAUDE_ON", True)
        on.start()
        self.addCleanup(on.stop)

    def test_off_never_calls_claude(self):
        create = mock.Mock()
        backend = self._backend(create)
        with mock.patch.object(config, "CAMPAIGNS_CLAUDE_ON", False), self.assertRaises(MotorCaido) as exc:
            backend.complete("s", "u")
        self.assertEqual(exc.exception.kind, "campaigns_off")
        create.assert_not_called()

    def _backend(self, create):
        with mock.patch("anthropic.Anthropic") as sdk:
            sdk.return_value.messages.create = create
            backend = CampaignsBackend("sk-falsa", "acme")
            self.sdk = sdk
        return backend

    def test_spend_is_recorded_apart_from_whatsapp_and_counts_for_the_balance(self):
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.dict(os.environ, {"ZERO_CONSUMO_LLM_PATH": os.path.join(tmp, "c.jsonl")}):
            message = SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text="{}")],
                                      usage=SimpleNamespace(input_tokens=1_000_000, output_tokens=0))
            create = mock.Mock(return_value=message)
            backend = self._backend(create)
            backend.complete("s", "u")
            self.assertEqual(self.sdk.call_args.kwargs["base_url"], "https://api.anthropic.com")
            self.assertEqual(create.call_args.kwargs["model"], config.CAMPAIGNS_ENGINE["model"])
            start = datetime(2020, 1, 1, tzinfo=timezone.utc)
            self.assertEqual(consumo.gasto_desde("acme", start), 0)
            self.assertAlmostEqual(consumo.gasto_desde("acme", start, campanas=True), 4.0)
            with self.assertRaises(MotorCaido) as exc:      # ya pasó el tope diario
                backend.complete("s", "u")
            self.assertEqual((exc.exception.kind, create.call_count), ("claude_cap", 1))

    def test_timeout_counts_against_the_cap(self):
        import anthropic
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.dict(os.environ, {"ZERO_CONSUMO_LLM_PATH": os.path.join(tmp, "c.jsonl")}):
            error = anthropic.APITimeoutError(request=mock.Mock())
            backend = self._backend(mock.Mock(side_effect=error))
            with self.assertRaises(MotorCaido) as exc:
                backend.complete("s", "u")
            self.assertEqual(exc.exception.kind, "claude_connection")
            self.assertAlmostEqual(consumo.gasto_hoy(backend.consumo_cliente), 0.1)

    def test_provider_failures_state_the_reason_without_the_body(self):
        def err(code, msg="privado"):
            e = Exception(msg)
            e.status_code, e.message = code, msg
            return e
        for exc, kind in ((err(400, "Your credit balance is too low"), "claude_credits"), (err(401), "claude_auth"),
                          (err(429), "claude_rate"), (err(529), "claude_provider"), (err(400), "claude_rejected"),
                          (TimeoutError("privado"), "claude_connection")):
            out = MotorCaido.from_anthropic(exc)
            self.assertEqual(out.kind, kind)
            self.assertNotIn("privado", str(out) + out.motivo)


class ApiTest(unittest.TestCase):
    def test_claude_is_off_in_campaigns_by_default(self):
        import api
        self.assertFalse(config.CAMPAIGNS_CLAUDE_ON)
        with mock.patch.object(api, "_require_client"), mock.patch.object(cr, "load", return_value={"x": 1}):
            out = api.get_campaign_review(mock.Mock(), "acme")
        self.assertEqual(out["review"], {"x": 1})       # lo guardado se sigue viendo
        self.assertIn("apagado", out["paused"])

    def test_campaigns_use_claude_and_nothing_else_does(self):
        import api
        env = {"ANTHROPIC_API_KEY": "sk-falsa", "OPENAI_API_KEY": "", "LOCAL_MODEL": "local"}
        with mock.patch.dict(os.environ, env), mock.patch("anthropic.Anthropic"), \
             mock.patch.object(config, "CAMPAIGNS_CLAUDE_ON", True):
            self.assertIsInstance(api._agents_campaigns("acme")[0]["MEDIABUYER"].backend, CampaignsBackend)
            self.assertNotIsInstance(api._agents_best()[0]["MEDIABUYER"].backend, CampaignsBackend)

    def test_off_does_not_fall_back_to_another_paid_engine(self):
        import api
        for key in ("sk-falsa", ""):
            env = {"ANTHROPIC_API_KEY": key, "OPENAI_API_KEY": "sk-falsa"}
            with mock.patch.dict(os.environ, env), self.assertRaises(MotorCaido) as exc:
                api._agents_campaigns("acme")
            self.assertEqual(exc.exception.kind, "campaigns_off")

    def test_client_outside_scope_or_without_meta_never_runs(self):
        import api
        from zero.memory import SessionMemory
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(cr, "run") as run:
            memory = SessionMemory(os.path.join(tmp, "s.json"))
            with mock.patch.object(api, "make_memory", return_value=memory), \
                 mock.patch.object(api, "_client_scope", return_value=["otro"]):
                for call in (api.get_campaign_review, api.run_campaign_review):
                    with self.assertRaises(api.HTTPException) as exc:
                        call(mock.Mock(), "acme")
                    self.assertEqual(exc.exception.status_code, 404)
            memory.clients["acme"] = {}
            with mock.patch.object(api, "make_memory", return_value=memory), \
                 mock.patch.object(api, "_client_scope", return_value=None), \
                 self.assertRaises(api.HTTPException) as exc:
                api.run_campaign_review(mock.Mock(), "acme")
            self.assertEqual(exc.exception.status_code, 409)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
