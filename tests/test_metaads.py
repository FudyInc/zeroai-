"""Tests de la ruta REAL de zero/metaads.py (Meta Graph API).

MockMetaAds ya está cubierto en tests/test_core.py::MetaAdsTest. Este archivo
cubre `MetaAds`, `_graph` y `list_ad_accounts` — hasta ahora sin ningún test —
mockeando urllib.request.urlopen. Foco: que una respuesta de Graph con forma
inesperada (no-JSON, no-dict, "data" que no es lista, items que no son dict)
nunca reviente con AttributeError/TypeError, sino que degrade a [] o lance un
RuntimeError con mensaje claro, igual que ya se hizo en zero/calls.py.
"""
import http.client
import json
import os
import unittest
import urllib.error
import urllib.parse
from unittest import mock

from zero import metaads


def _resp(body: str):
    cm = mock.MagicMock()
    cm.__enter__.return_value.read.return_value = body.encode("utf-8")
    cm.__exit__.return_value = False
    return cm


class MetaAdsCampaignsTest(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"META_ADS_TOKEN": "tok"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_campaigns_ok_mapea(self):
        campaigns = json.dumps({"data": [
            {"id": "1", "name": "Camp A", "objective": "OUTCOME_LEADS",
             "effective_status": "ACTIVE", "daily_budget": "5000"},
        ]})
        insights = json.dumps({"data": [{"campaign_id": "1", "spend": "12500.00", "account_currency": "CLP",
                                         "reach": "100", "frequency": "1.25",
                                         "actions": [{"action_type": "lead", "value": "5"}]}]})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[_resp(campaigns), _resp(insights),
            _resp(json.dumps({"data": [{"id": "s1", "campaign_id": "1", "effective_status": "ACTIVE"}]})),
            _resp(json.dumps({"data": [{"adset_id": "s1", "effective_status": "ACTIVE"}]}))]):
            out = metaads.MetaAds("act_1").campaigns("acme")
            self.assertEqual(out[0]["id"], "1")
            self.assertEqual(out[0]["status"], "active")
            self.assertEqual(out[0]["budget_clp"], 5000)
            self.assertEqual((out[0]["reach"], out[0]["frequency"]), (100, 1.25))
            self.assertEqual((out[0]["spent_clp"], out[0]["leads"], out[0]["cpl_clp"]), (12500, 5, 2500))

    def test_campaigns_no_muestra_usd_como_clp(self):
        campaigns = json.dumps({"data": [{"id": "1", "name": "Camp A"}]})
        insights = json.dumps({"data": [{"campaign_id": "1", "spend": "50",
                                         "account_currency": "USD"}]})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[_resp(campaigns), _resp(insights)]):
            with self.assertRaisesRegex(RuntimeError, "no usa CLP"):
                metaads.MetaAds("act_1").campaigns("acme")

    def test_campaigns_sin_insights_verifica_moneda_antes_de_mostrar_presupuesto(self):
        campaigns = json.dumps({"data": [{"id": "1", "name": "Camp A", "daily_budget": "5000"}]})
        empty_insights = json.dumps({"data": []})
        usd_account = json.dumps({"currency": "USD"})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[
            _resp(campaigns), _resp(empty_insights), _resp(usd_account),
        ]):
            with self.assertRaisesRegex(RuntimeError, "no usa CLP"):
                metaads.MetaAds("act_1").campaigns("acme")

    def test_campaigns_sin_moneda_conocida_no_asume_clp(self):
        campaigns = json.dumps({"data": [{"id": "1", "name": "Camp A", "daily_budget": "5000"}]})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[
            _resp(campaigns), _resp(json.dumps({"data": []})), _resp(json.dumps({})),
        ]):
            with self.assertRaisesRegex(RuntimeError, "no usa CLP"):
                metaads.MetaAds("act_1").campaigns("acme")

    def test_campaigns_sin_campanas_no_consulta_moneda(self):
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[
            _resp(json.dumps({"data": []})), _resp(json.dumps({"data": []})),
        ]) as urlopen:
            self.assertEqual(metaads.MetaAds("act_1").campaigns("acme"), [])
            self.assertEqual(urlopen.call_count, 2)

    def test_daily_spend_no_muestra_gasto_usd_como_clp(self):
        insights = json.dumps({"data": [{"date_start": "2026-10-13", "spend": "50"}]})
        usd_account = json.dumps({"currency": "USD"})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[
            _resp(insights), _resp(usd_account),
        ]):
            with self.assertRaisesRegex(RuntimeError, "no usa CLP"):
                metaads.MetaAds("act_1").daily_spend()

    def test_daily_spend_clp_se_muestra(self):
        insights = json.dumps({"data": [{"date_start": "2026-10-13", "spend": "4500"}]})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[
            _resp(insights), _resp(json.dumps({"currency": "CLP"})),
        ]):
            self.assertEqual(metaads.MetaAds("act_1").daily_spend(),
                             [{"date": "2026-10-13", "spent_clp": 4500}])

    def test_campaigns_respuesta_no_json_lanza_runtime_error(self):
        with mock.patch("zero.metaads.urllib.request.urlopen", return_value=_resp("<html>error</html>")):
            with self.assertRaises(RuntimeError) as cm:
                metaads.MetaAds("act_1").campaigns("acme")
            self.assertIn("no-JSON", str(cm.exception))

    def test_campaigns_data_no_es_lista_no_revienta(self):
        body = json.dumps({"data": "oops"})
        with mock.patch("zero.metaads.urllib.request.urlopen", return_value=_resp(body)):
            self.assertEqual(metaads.MetaAds("act_1").campaigns("acme"), [])

    def test_campaigns_ignora_items_no_dict(self):
        body = json.dumps({"data": ["oops", {"id": "1", "name": "Camp A"}]})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[
            _resp(body), _resp(json.dumps({"data": []})), _resp(json.dumps({"currency": "CLP"})), _resp(json.dumps({"data": []})),
        ]):
            out = metaads.MetaAds("act_1").campaigns("acme")
            self.assertEqual(len(out), 1)
            self.assertEqual(out[0]["id"], "1")

    def test_campaigns_top_level_no_es_dict_no_revienta(self):
        body = json.dumps(["oops"])
        with mock.patch("zero.metaads.urllib.request.urlopen", return_value=_resp(body)):
            self.assertEqual(metaads.MetaAds("act_1").campaigns("acme"), [])

    def test_campaigns_http_error_lanza_con_detalle(self):
        err = urllib.error.HTTPError("url", 401, "no autorizado", {}, mock.Mock())
        err.read = mock.Mock(return_value=b'{"error":{"message":"token vencido"}}')
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=err):
            with self.assertRaises(RuntimeError) as cm:
                metaads.MetaAds("act_1").campaigns("acme")
            self.assertIn("401", str(cm.exception))

    def test_campaigns_url_error_lanza(self):
        with mock.patch("zero.metaads.urllib.request.urlopen",
                        side_effect=urllib.error.URLError("sin red")):
            with self.assertRaises(RuntimeError) as cm:
                metaads.MetaAds("act_1").campaigns("acme")
            self.assertIn("no pude contactar", str(cm.exception))

    def test_lead_ads_paginacion_rota_no_avanza_el_cursor(self):
        # Meta anuncia otra página sin cursor: el formulario cuenta como fallido
        # (no se importa un resultado parcial ni se mueve su cursor).
        respuestas = {
            "1/leads": {"data": [{"id": "9", "created_time": "2026-10-15T10:00:00+0000",
                                  "ad_id": "7", "field_data": [
                                      {"name": "email", "values": ["a@b.cl"]}]}],
                        "paging": {"next": "otra-pagina"}},
            "2/leads": {"data": []},
        }
        with mock.patch("zero.metaads._graph", side_effect=lambda path, *a, **k: respuestas[path]):
            src = metaads.MetaAds("act_1")
            leads = src.lead_ads("acme", {"lead_form_ids": ["1", "2"]},
                                 since={"1": "2026-10-14T10:00:00+0000"})
        self.assertEqual(leads, [])
        self.assertEqual([f["form_id"] for f in src.failed_forms], ["1"])
        self.assertIn("sin cursor", src.failed_forms[0]["error"])
        self.assertNotIn("1", src.cursors)

    def test_lead_ads_cursor_repetido_no_importa_parcial(self):
        pagina = {"data": [], "paging": {"next": "mas", "cursors": {"after": "c1"}}}
        with mock.patch("zero.metaads._graph", return_value=pagina):
            with self.assertRaisesRegex(RuntimeError, "repitió el cursor"):
                metaads.MetaAds("act_1").lead_ads("acme", {"lead_form_ids": ["1"]})

    def test_lead_ads_paginacion_invalida_en_todos_lanza(self):
        with mock.patch("zero.metaads._graph", return_value={"data": [], "paging": "invalida"}):
            with self.assertRaisesRegex(RuntimeError, "paginación inválida"):
                metaads.MetaAds("act_1").lead_ads("acme", {"lead_form_ids": ["1"]})

    def test_lead_ads_lee_solo_formularios_asignados_y_normaliza(self):
        body = json.dumps({"data": [{"id": "lead-1", "ad_id": "ad-1", "ad_name": "Anuncio IG",
                                     "campaign_name": "Seguros", "platform": "ig", "field_data": [
            {"name": "full_name", "values": ["Ana Pérez"]},
            {"name": "phone_number", "values": ["+56912345678"]},
            {"name": "email", "values": ["ANA@EXAMPLE.CL"]},
        ]}]})
        account = json.dumps({"account_id": "1"})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[_resp(body), _resp(account)]) as fetch:
            leads = metaads.MetaAds("act_1").lead_ads("losetaschile", {"lead_form_ids": ["123"]})
        primera = fetch.call_args_list[0].args[0].full_url
        self.assertEqual(primera.split("?")[0].split("/")[-2:], ["123", "leads"])
        self.assertIn("ad_name%2Ccampaign_name%2Cplatform", primera)
        self.assertEqual(leads[0]["email"], "ana@example.cl")
        self.assertEqual(leads[0]["source"], "meta_ads")
        self.assertEqual(leads[0]["company"], "Ana Pérez")
        self.assertEqual(leads[0]["lead_origin"], {
            "platform": "ig", "form_id": "123", "ad_id": "ad-1", "ad_name": "Anuncio IG",
            "campaign_name": "Seguros", "lead_id": "lead-1"})

    def test_lead_ads_no_importa_anuncios_de_otra_cuenta(self):
        body = json.dumps({"data": [{"id": "lead-1", "ad_id": "ad-1", "field_data": [
            {"name": "email", "values": ["ana@example.cl"]}]}]})
        account = json.dumps({"account_id": "999"})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[_resp(body), _resp(account)]):
            self.assertEqual(metaads.MetaAds("act_1").lead_ads("losetaschile", {"lead_form_ids": ["123"]}), [])

    def _renta(self, field_data):
        body = json.dumps({"data": [{"id": "l", "ad_id": "ad-1", "field_data": field_data}]})
        account = json.dumps({"account_id": "1"})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[_resp(body), _resp(account)]):
            return metaads.MetaAds("act_1").lead_ads("c", {"lead_form_ids": ["123"]})[0]["income_range"]

    def test_lead_ads_detecta_la_renta_por_palabra_clave(self):
        self.assertEqual(self._renta([
            {"name": "phone_number", "values": ["+56911111111"]},
            {"name": "otra_pregunta", "values": ["x"]},
            {"name": "cual_es_su_renta_mensual", "values": ["Más de $3.000.000"]}]), "Más de $3.000.000")

    def test_lead_ads_la_unica_pregunta_propia_es_la_renta(self):
        self.assertEqual(self._renta([
            {"name": "phone_number", "values": ["+56911111111"]},
            {"name": "rango", "values": ["$1.000.000 - $2.000.000"]}]), "$1.000.000 - $2.000.000")

    def test_lead_ads_con_varias_preguntas_sin_palabra_clave_no_adivina(self):
        self.assertIsNone(self._renta([
            {"name": "phone_number", "values": ["+56911111111"]},
            {"name": "a", "values": ["1"]}, {"name": "b", "values": ["2"]}]))

    def test_mock_lead_ads_tiene_la_misma_forma_que_el_real(self):
        mock_lead = metaads.MockMetaAds().lead_ads("acme")[0]
        body = json.dumps({"data": [{"id": "l", "ad_id": "ad-1", "field_data": [
            {"name": "email", "values": ["a@b.cl"]}, {"name": "renta", "values": ["3M"]}]}]})
        with mock.patch("zero.metaads.urllib.request.urlopen",
                        side_effect=[_resp(body), _resp(json.dumps({"account_id": "1"}))]):
            real = metaads.MetaAds("act_1").lead_ads("acme", {"lead_form_ids": ["1"]})[0]
        self.assertEqual(set(real) - set(mock_lead), set())
        self.assertEqual(set(real["lead_origin"]), set(mock_lead["lead_origin"]))


class GraphHelpersTest(unittest.TestCase):
    def test_graph_respuesta_no_dict_lanza(self):
        with mock.patch("zero.metaads.urllib.request.urlopen", return_value=_resp("[1,2,3]")):
            with self.assertRaises(RuntimeError) as cm:
                metaads._graph("me/adaccounts", "tok")
            self.assertIn("forma de respuesta", str(cm.exception))

    def test_list_ad_accounts_mapea(self):
        body = json.dumps({"data": [{"id": "act_1", "name": "Cuenta 1", "account_status": 1}]})
        with mock.patch("zero.metaads.urllib.request.urlopen", return_value=_resp(body)):
            out = metaads.list_ad_accounts("tok")
            self.assertEqual(out[0]["id"], "act_1")

    def test_list_ad_accounts_data_no_lista_no_revienta(self):
        body = json.dumps({"data": None})
        with mock.patch("zero.metaads.urllib.request.urlopen", return_value=_resp(body)):
            self.assertEqual(metaads.list_ad_accounts("tok"), [])


class MakeMetaAdsRealTest(unittest.TestCase):
    def test_con_token_y_cuenta_usa_real(self):
        env = {"META_ADS_TOKEN": "tok", "META_AD_ACCOUNT_ID": "123"}
        with mock.patch.dict(os.environ, env):
            inst = metaads.make_metaads()
            self.assertIsInstance(inst, metaads.MetaAds)
            self.assertEqual(inst.account, "act_123")  # tolera pegar solo el número


if __name__ == "__main__":
    unittest.main()


class MetaAccountsCheckTest(unittest.TestCase):
    """GET /api/metaads/accounts: además de listar cuentas, diagnostica la asignada."""

    def setUp(self):
        import api
        from zero.memory import SessionMemory
        self.api = api
        self.memory = SessionMemory()
        self.memory.register_client("acme", "GROWTH")
        patches = [
            mock.patch.object(api, "make_memory", return_value=self.memory),
            mock.patch("zero.metaads.client_token", return_value="tok"),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _check(self, accounts, assigned="act_1", spend=None):
        self.memory.set_client_meta("acme", {"ad_account": assigned} if assigned else {})
        spend = spend if spend is not None else mock.Mock(return_value=[])
        with mock.patch("zero.metaads.list_ad_accounts", return_value=accounts), \
             mock.patch("zero.metaads.MetaAds.daily_spend", spend):
            return self.api.metaads_accounts("acme")

    def test_cuenta_lista(self):
        out = self._check([{"id": "act_1", "name": "A", "status": 1, "currency": "CLP"}])
        self.assertTrue(out["check"]["ready"])
        self.assertTrue(out["check"]["insights_readable"])
        self.assertEqual(out["accounts"][0]["id"], "act_1")

    def test_sin_cuenta_asignada_no_esta_lista(self):
        out = self._check([{"id": "act_1", "status": 1, "currency": "CLP"}], assigned=None)
        self.assertFalse(out["check"]["ready"])
        self.assertIsNone(out["check"]["assigned_account"])

    def test_token_no_ve_la_cuenta_asignada(self):
        out = self._check([{"id": "act_9", "status": 1, "currency": "CLP"}])
        self.assertFalse(out["check"]["account_found"])
        self.assertFalse(out["check"]["ready"])

    def test_cuenta_inactiva_no_esta_lista(self):
        out = self._check([{"id": "act_1", "status": 2, "currency": "CLP"}])
        self.assertFalse(out["check"]["account_active"])
        self.assertFalse(out["check"]["ready"])

    def test_cuenta_en_usd_reporta_el_motivo(self):
        spend = mock.Mock(side_effect=RuntimeError(metaads._NOT_CLP))
        out = self._check([{"id": "act_1", "status": 1, "currency": "USD"}], spend=spend)
        self.assertFalse(out["check"]["ready"])
        self.assertIn("no usa CLP", out["check"]["error"])

    def test_cuenta_guardada_sin_prefijo_act_se_reconoce(self):
        out = self._check([{"id": "act_1", "status": 1, "currency": "CLP"}], assigned="1")
        self.assertTrue(out["check"]["account_found"])
        self.assertTrue(out["check"]["ready"])

    def test_status_como_texto_cuenta_como_activa(self):
        out = self._check([{"id": "act_1", "status": "1", "currency": "CLP"}])
        self.assertTrue(out["check"]["account_active"])

    def test_error_inesperado_en_insights_no_revienta(self):
        out = self._check([{"id": "act_1", "status": 1, "currency": "CLP"}],
                          spend=mock.Mock(side_effect=ValueError("raro")))
        self.assertFalse(out["check"]["ready"])
        self.assertIn("raro", out["check"]["error"])


_AD_INSIGHTS = json.dumps({"data": [
    {"ad_id": "11", "ad_name": "Post A", "campaign_id": "1", "campaign_name": "Camp A",
     "spend": "12000", "impressions": "4000", "reach": "3000", "clicks": "80", "ctr": "2.0",
     "account_currency": "CLP", "actions": [{"action_type": "lead", "value": "4"}]},
    {"ad_id": "12", "ad_name": "Post B", "campaign_id": "1", "campaign_name": "Camp A",
     "spend": "5000", "impressions": "900", "reach": "800", "clicks": "9", "ctr": "1.0",
     "account_currency": "CLP", "actions": []},
    {"ad_id": "13", "ad_name": "Sin gasto", "spend": "0", "account_currency": "CLP"},
]})
_ADS = json.dumps({"data": [
    {"id": "11", "name": "Post A", "campaign_id": "1", "campaign": {"name": "Camp A"},
     "effective_status": "ACTIVE",
     "creative": {"title": "Pisos para piscina", "body": "Cotiza hoy", "image_url": "https://img/a.jpg",
                  "thumbnail_url": "https://img/a_t.jpg", "call_to_action_type": "LEARN_MORE",
                  "effective_object_story_id": "page_post11"}},
]})


class MetaAdsAdsTest(unittest.TestCase):
    """Anuncios pagados: Insights a nivel anuncio unidos con la creatividad de /ads."""

    def _ads(self, *bodies, since=None):
        with mock.patch("zero.metaads.urllib.request.urlopen",
                        side_effect=[_resp(b) for b in bodies]) as urlopen:
            out = metaads.MetaAds("act_1", token="tok").ads("acme", since=since)
        return out, [c.args[0].full_url for c in urlopen.call_args_list]

    def test_une_insights_con_creatividad_por_ad_id(self):
        out, _urls = self._ads(_AD_INSIGHTS, _ADS)
        a = out[0]
        self.assertEqual((a["ad_id"], a["status"], a["post_id"]), ("11", "active", "page_post11"))
        self.assertEqual(a["creative"], {"title": "Pisos para piscina", "body": "Cotiza hoy",
                                         "image_url": "https://img/a.jpg",
                                         "thumbnail_url": "https://img/a_t.jpg",
                                         "call_to_action": "LEARN_MORE"})
        self.assertEqual((a["spend"], a["impressions"], a["reach"], a["clicks"], a["ctr"],
                          a["leads"], a["cpl"]), (12000, 4000, 3000, 80, 2.0, 4, 3000))
        self.assertEqual(set(a), set(metaads.MockMetaAds().ads("acme")[0]))   # mock fiel al contrato

    def test_cpl_none_con_cero_leads_y_anuncio_fuera_de_ads_no_se_pierde(self):
        out, _urls = self._ads(_AD_INSIGHTS, _ADS)
        self.assertEqual([a["ad_id"] for a in out], ["11", "12"])     # el de gasto 0 no es pagado
        b = out[1]
        self.assertEqual((b["leads"], b["cpl"]), (0, None))
        self.assertEqual((b["ad_name"], b["campaign_name"], b["status"], b["post_id"]),
                         ("Post B", "Camp A", None, None))
        self.assertEqual(set(b["creative"].values()), {None})

    def test_cuenta_en_usd_se_declara(self):
        usd = json.dumps({"data": [{"ad_id": "11", "spend": "50", "account_currency": "USD"}]})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[_resp(usd)]):
            with self.assertRaisesRegex(RuntimeError, "no usa CLP"):
                metaads.MetaAds("act_1", token="tok").ads("acme")

    def test_since_usa_time_range_y_sin_since_todo_el_historial(self):
        _out, urls = self._ads(json.dumps({"data": []}))
        self.assertIn("date_preset=maximum", urls[0])
        self.assertIn("level=ad", urls[0])
        _out, urls = self._ads(json.dumps({"data": []}), since="2026-10-01")
        self.assertIn("time_range=", urls[0])
        self.assertIn("2026-10-01", urllib.parse.unquote(urls[0]))
        self.assertEqual(len(urls), 1)                  # sin anuncios pagados no pide /ads


    def test_lee_todas_las_paginas_de_insights_y_pide_archivados(self):
        page1 = json.dumps({"data": [{"ad_id": "11", "spend": "100", "account_currency": "CLP"}],
                            "paging": {"next": "https://x", "cursors": {"after": "c1"}}})
        page2 = json.dumps({"data": [{"ad_id": "12", "spend": "300", "account_currency": "CLP"}]})
        out, urls = self._ads(page1, page2, _ADS)
        self.assertEqual([a["ad_id"] for a in out], ["12", "11"])      # mayor gasto primero
        self.assertIn("after=c1", urls[1])
        self.assertIn("ARCHIVED", urllib.parse.unquote(urls[2]))

    def test_since_formato_raro_es_400(self):
        import api
        from fastapi import HTTPException
        for since in ("20261001", "2026-W40-1", "2999-01-01"):
            with mock.patch.object(api, "_require_client"), self.assertRaises(HTTPException) as caught:
                api.campaign_ads(mock.Mock(), "acme", since=since)
            self.assertEqual(caught.exception.status_code, 400, since)


class CampaignAdsEndpointTest(unittest.TestCase):
    """GET /api/campaigns/ads: nunca mock, y nunca el token de otro cliente."""

    def setUp(self):
        import api
        self.api = api
        patches = [mock.patch.object(api, "_require_client"),
                   mock.patch.object(api, "_client_meta_cfg", return_value={"ad_account": "act_1"}),
                   mock.patch.dict(os.environ, {"META_ADS_TOKEN": "global-tok",
                                                metaads.client_token_key("otro"): "tok-otro",
                                                metaads.client_token_key("acme"): ""})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_sin_token_propio_es_unavailable_sin_items_aunque_otro_cliente_tenga(self):
        with mock.patch("zero.metaads.urllib.request.urlopen") as urlopen:
            out = self.api.campaign_ads(mock.Mock(), "acme")
        urlopen.assert_not_called()
        self.assertEqual((out["source"], out["items"]), ("unavailable", []))
        self.assertIn("Meta no conectado", out["reason"])

    def test_usa_el_token_del_cliente_pedido(self):
        with mock.patch.dict(os.environ, {metaads.client_token_key("acme"): "tok-acme"}), \
             mock.patch("zero.metaads.urllib.request.urlopen",
                        side_effect=[_resp(_AD_INSIGHTS), _resp(_ADS)]) as urlopen:
            out = self.api.campaign_ads(mock.Mock(), "acme")
        self.assertEqual((out["source"], out["reason"], out["currency"]), ("live", None, "CLP"))
        self.assertEqual(len(out["items"]), 2)
        auth = {c.args[0].get_header("Authorization") for c in urlopen.call_args_list}
        self.assertEqual(auth, {"Bearer tok-acme"})

    def test_error_de_graph_es_unavailable_con_el_motivo(self):
        err = urllib.error.HTTPError("u", 400, "bad", {}, mock.Mock(read=lambda: json.dumps(
            {"error": {"message": "Invalid OAuth access token"}}).encode()))
        with mock.patch.dict(os.environ, {metaads.client_token_key("acme"): "tok-acme"}), \
             mock.patch("zero.metaads.urllib.request.urlopen", side_effect=err):
            out = self.api.campaign_ads(mock.Mock(), "acme")
        self.assertEqual((out["source"], out["items"]), ("unavailable", []))
        self.assertIn("Invalid OAuth access token", out["reason"])

    def test_sin_cuenta_asignada_es_unavailable(self):
        with mock.patch.object(self.api, "_client_meta_cfg", return_value={}):
            out = self.api.campaign_ads(mock.Mock(), "acme")
        self.assertEqual((out["source"], out["items"]), ("unavailable", []))
        self.assertIn("cuenta publicitaria", out["reason"])


_ADS_POST = json.dumps({"data": [
    {"id": "11", "name": "Post A", "campaign_id": "1", "campaign": {"name": "Camp A"},
     "effective_status": "ACTIVE",
     "creative": {"thumbnail_url": "https://img/a_1080.jpg", "effective_object_story_id": "pg_1"}},
    {"id": "12", "name": "Post B", "campaign_id": "1", "campaign": {"name": "Camp A"},
     "effective_status": "ACTIVE",
     "creative": {"body": "Texto propio del anuncio", "effective_object_story_id": "pg_2"}},
]})
_POST_1 = json.dumps({"id": "pg_1", "message": "Pastelones para tu terraza",
                      "full_picture": "https://img/pg_1_full.jpg", "permalink_url": "https://fb/pg_1"})


def _http_error(code: int, message: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("u", code, "bad", {}, mock.Mock(read=lambda: json.dumps(
        {"error": {"message": message}}).encode()))


class MetaAdsPostTest(unittest.TestCase):
    """Texto e imagen del post: se leen por post_id solo cuando la creatividad no los trae."""

    def _run(self, *effects):
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=list(effects)) as urlopen:
            out = metaads.MetaAds("act_1", token="tok").ads("acme")
        return {a["ad_id"]: a for a in out}, [c.args[0].full_url for c in urlopen.call_args_list]

    def test_completa_lo_que_falta_desde_el_post_sin_pisar_lo_que_ya_viene(self):
        post_2 = json.dumps({"id": "pg_2", "message": "NO debe pisar", "full_picture": "https://img/pg_2.jpg"})
        out, urls = self._run(_resp(_AD_INSIGHTS), _resp(_ADS_POST), _resp(_POST_1), _resp(post_2))
        a, b = out["11"]["creative"], out["12"]["creative"]
        self.assertEqual((a["body"], a["image_url"]), ("Pastelones para tu terraza", "https://img/pg_1_full.jpg"))
        self.assertEqual(a["thumbnail_url"], "https://img/a_1080.jpg")
        self.assertEqual((b["body"], b["image_url"]), ("Texto propio del anuncio", "https://img/pg_2.jpg"))
        post_urls = [urllib.parse.unquote(u) for u in urls[2:]]
        self.assertTrue(post_urls[0].split("?")[0].endswith("/pg_1"))
        self.assertIn("fields=message,full_picture,permalink_url", post_urls[0])
        self.assertTrue(all("ids=" not in u for u in post_urls))     # ?ids= está obsoleto en Graph

    def test_pide_la_miniatura_en_tamano_legible(self):
        _out, urls = self._run(_resp(_AD_INSIGHTS), _resp(_ADS), _resp("{}"))
        self.assertIn("creative.thumbnail_width(1080).thumbnail_height(1080){", urllib.parse.unquote(urls[1]))

    def test_post_ilegible_deja_null_y_no_rompe_la_lista(self):
        out, urls = self._run(_resp(_AD_INSIGHTS), _resp(_ADS_POST),
                              _http_error(400, "Unsupported get request"), _resp(json.dumps({"message": "B"})))
        self.assertEqual((out["11"]["creative"]["body"], out["11"]["creative"]["image_url"]), (None, None))
        self.assertEqual(out["11"]["spend"], 12000)                 # las métricas siguen ahí
        self.assertEqual(len(urls), 4)                               # un error común no corta: lee el siguiente

    def test_tres_fallos_seguidos_dejan_de_leer(self):
        errs = [_http_error(500, "Service temporarily unavailable")] * 4
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=errs) as urlopen:
            self.assertEqual(metaads._read_posts(["p1", "p2", "p3", "p4"], "tok"), {})
        self.assertEqual(urlopen.call_count, 3)

    def test_sin_permiso_de_pagina_corta_al_primer_post(self):
        out, urls = self._run(_resp(_AD_INSIGHTS), _resp(_ADS_POST), _http_error(
            400, "(#10) Object does not exist ... requires the 'pages_read_engagement' permission"))
        self.assertEqual(len(urls), 3)                               # no insiste post por post
        self.assertEqual(set(out), {"11", "12"})
        self.assertIsNone(out["11"]["creative"]["body"])
        self.assertEqual(out["12"]["creative"]["body"], "Texto propio del anuncio")


@mock.patch("zero.config.CAMPAIGNS_CLAUDE_ON", True)   # apagado por defecto
class CampaignAdSuggestTest(unittest.TestCase):
    """GET /api/campaigns/ads/suggest: el anuncio real del cliente pedido → MEDIABUYER.

    Contrato de estados, a propósito:
    - cliente sin Meta disponible → 409 con el motivo (no 200 vacío: sin el anuncio real
      no hay nada que mejorar, y la pantalla debe decir por qué);
    - ad_id que no está en la cuenta del cliente → 404;
    - sin motor de IA real → 503; el mock solo existe con ZERO_PIPELINE_MOCK_OK=1 (suite).
    """

    _SIN_MOTOR = {"ANTHROPIC_API_KEY": "", "OPENAI_API_KEY": "", "LOCAL_MODEL": "", "ZERO_PIPELINE_MOCK_OK": ""}

    def setUp(self):
        import tempfile
        import api
        from zero.memory import SessionMemory
        self.api = api
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patches = [mock.patch.object(api, "_require_client"),
                   mock.patch.object(api, "_client_meta_cfg", return_value={"ad_account": "act_1"}),
                   mock.patch.object(api, "make_memory", return_value=SessionMemory(os.path.join(tmp.name, "s.json"))),
                   mock.patch.dict(os.environ, {"META_ADS_TOKEN": "global-tok",
                                                metaads.client_token_key("otro"): "tok-otro",
                                                metaads.client_token_key("acme"): "tok-acme",
                                                **self._SIN_MOTOR})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _call(self, ad_id, env=None, effects=None):
        from fastapi import HTTPException
        with mock.patch.dict(os.environ, env or {}), \
             mock.patch("zero.metaads.urllib.request.urlopen",
                        side_effect=effects or [_resp(_AD_INSIGHTS), _resp(_ADS)]) as urlopen:
            try:
                out, err = self.api.suggest_ad(mock.Mock(), "acme", ad_id), None
            except HTTPException as e:
                out, err = None, e
        self.urlopen = urlopen
        return out, err

    def test_sin_motor_real_es_503_y_nunca_plantilla(self):
        out, err = self._call("11")
        self.assertIsNone(out)
        self.assertEqual(err.status_code, 503)

    def test_anuncio_ajeno_o_inexistente_es_404(self):
        out, err = self._call("999", env={"ZERO_PIPELINE_MOCK_OK": "1"})
        self.assertIsNone(out)
        self.assertEqual(err.status_code, 404)
        self.assertIn("este cliente", err.detail)

    def test_lee_el_anuncio_con_el_token_del_cliente_pedido(self):
        self._call("11", env={"ZERO_PIPELINE_MOCK_OK": "1"})
        auth = {c.args[0].get_header("Authorization") for c in self.urlopen.call_args_list}
        self.assertEqual(auth, {"Bearer tok-acme"})

    def test_cliente_sin_meta_es_409_con_el_motivo(self):
        with mock.patch.dict(os.environ, {metaads.client_token_key("acme"): ""}):
            out, err = self._call("11", env={"ZERO_PIPELINE_MOCK_OK": "1"})
        self.assertEqual(err.status_code, 409)
        self.assertIn("Meta no conectado", err.detail)
        self.urlopen.assert_not_called()

    def test_forma_de_la_respuesta(self):
        out, err = self._call("11", env={"ZERO_PIPELINE_MOCK_OK": "1"})
        self.assertIsNone(err)
        self.assertTrue({"diagnostico", "pocos_datos", "sugerencias", "metricas_usadas"} <= set(out))
        self.assertEqual((out["ad_id"], out["mode"]), ("11", "mock"))   # el modo llega a la pantalla
        self.assertIsInstance(out["diagnostico"], str)
        self.assertIsInstance(out["pocos_datos"], bool)
        for s in out["sugerencias"]:
            self.assertEqual(set(s), {"campo", "actual", "propuesta", "por_que"})

    def test_motor_real_que_falla_es_502_con_el_motivo_no_mock(self):
        with mock.patch.object(self.api, "_agents_best", return_value=({}, "live")), \
             mock.patch("zero.agents.mediabuyer.improve_ad",
                        side_effect=RuntimeError("el modelo no entregó sugerencias válidas")):
            out, err = self._call("11")
        self.assertEqual(err.status_code, 502)
        self.assertIn("no entregó sugerencias válidas", err.detail)

    def test_graph_conectado_que_falla_es_502_no_409(self):
        out, err = self._call("11", env={"ZERO_PIPELINE_MOCK_OK": "1"},
                              effects=[_http_error(500, "Service temporarily unavailable")])
        self.assertEqual(err.status_code, 502)
        self.assertIn("Meta falló", err.detail)

    def test_lee_solo_el_post_del_anuncio_pedido(self):
        out, err = self._call("11", env={"ZERO_PIPELINE_MOCK_OK": "1"},
                              effects=[_resp(_AD_INSIGHTS), _resp(_ADS_POST), _resp(_POST_1)])
        self.assertIsNone(err)
        urls = [c.args[0].full_url for c in self.urlopen.call_args_list]
        self.assertEqual(len(urls), 3)                                # no lee el post de "12"
        self.assertTrue(urls[2].split("?")[0].endswith("/pg_1"))
        auth = {c.args[0].get_header("Authorization") for c in self.urlopen.call_args_list}
        self.assertEqual(auth, {"Bearer tok-acme"})

    def test_operador_no_tiene_acceso(self):
        self.assertFalse(self.api._role_may_access("operador", "GET", "/api/campaigns/ads/suggest"))


class LeadDefinitionTest(unittest.TestCase):
    """Lead = formulario O conversación iniciada (Diego, 2026-11-03; regla en zero/config.py)."""

    def _ad(self, actions, spend="25000"):
        ins = json.dumps({"data": [{"ad_id": "11", "spend": spend, "impressions": "19234",
                                    "account_currency": "CLP", "actions": actions}]})
        with mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[_resp(ins), _resp(_ADS)]):
            return metaads.MetaAds("act_1", token="tok").ads("acme")[0]

    def test_conversaciones_iniciadas_cuentan_como_leads_y_dan_cpl(self):
        a = self._ad([{"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "30"},
                      # etapas más profundas de la misma conversación: no se suman
                      {"action_type": "onsite_conversion.messaging_first_reply", "value": "12"},
                      {"action_type": "onsite_conversion.messaging_user_depth_2_message_send", "value": "9"}])
        self.assertEqual((a["leads"], a["cpl"]), (30, 833))        # 25000 / 30

    def test_formulario_y_conversacion_se_suman_pero_sin_duplicar_dentro_del_grupo(self):
        a = self._ad([{"action_type": "lead", "value": "4"},
                      {"action_type": "onsite_conversion.lead_grouped", "value": "4"},
                      {"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "6"}],
                     spend="10000")
        self.assertEqual((a["leads"], a["cpl"]), (10, 1000))

    def test_sin_conversaciones_ni_formularios_cpl_none(self):
        a = self._ad([{"action_type": "link_click", "value": "666"}])
        self.assertEqual((a["leads"], a["cpl"]), (0, None))

    def test_la_regla_se_lee_desde_config(self):
        from zero import config
        acts = [{"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "30"}]
        with mock.patch.object(config, "LEAD_DEFINITION", (("formulario", ("lead",)),)):
            self.assertEqual(metaads._lead_count(acts), 0)
        self.assertEqual(metaads._lead_count(acts), 30)
        self.assertNotIn("_LEAD_ACTION_TYPES", vars(metaads))     # una sola fuente de verdad

    def _campaign(self, actions):
        camps = json.dumps({"data": [{"id": "1", "name": "WhatsApp", "objective": "OUTCOME_ENGAGEMENT",
                                      "effective_status": "ACTIVE", "daily_budget": "5000"}]})
        ins = json.dumps({"data": [{"campaign_id": "1", "spend": "7000", "account_currency": "CLP",
                                    "actions": actions}]})
        with mock.patch.dict(os.environ, {"META_ADS_TOKEN": "tok"}), \
             mock.patch("zero.metaads.urllib.request.urlopen", side_effect=[_resp(camps), _resp(ins), _resp(json.dumps({"data": []}))]):
            return metaads.MetaAds("act_1").campaigns("acme")[0]

    def test_campanas_tambien_cuentan_conversaciones(self):
        c = self._campaign([{"action_type": "onsite_conversion.messaging_conversation_started_7d", "value": "7"}])
        self.assertEqual((c["leads"], c["cpl_clp"]), (7, 1000))

    def test_campanas_sin_leads_mantienen_cpl_cero_y_anuncios_none(self):
        # Asimetría deliberada: campaigns() conserva su contrato previo (cpl_clp=0);
        # ads() es nuevo y nunca muestra un CPL que no se midió (cpl=None).
        self.assertEqual(self._campaign([])["cpl_clp"], 0)
        self.assertIsNone(self._ad([])["cpl"])


class AdVerdictTest(unittest.TestCase):
    """Veredicto en lenguaje simple: la vara vive en config, no en la pantalla."""

    def test_con_consultas_compara_el_costo_por_consulta_con_el_objetivo(self):
        self.assertEqual(metaads.ad_verdict(6000, 1, target=6000)["code"], "good")
        self.assertEqual(metaads.ad_verdict(9000, 1, target=6000)["code"], "ok")
        self.assertEqual(metaads.ad_verdict(9001, 1, target=6000)["code"], "expensive")

    def test_sin_consultas_aprende_hasta_gastar_el_objetivo(self):
        self.assertEqual(metaads.ad_verdict(5999, 0, target=6000),
                         {"code": "learning", "label": "Aprendiendo"})
        self.assertEqual(metaads.ad_verdict(6000, 0, target=6000),
                         {"code": "no_results", "label": "Sin resultados"})

    def test_la_vara_se_lee_de_config(self):
        from zero import config
        with mock.patch.object(config, "ADS_VERDICT_EXPENSIVE_FACTOR", 3):
            self.assertEqual(metaads.ad_verdict(15000, 1, target=6000)["code"], "ok")

    def test_cada_anuncio_trae_su_veredicto(self):
        with mock.patch("zero.metaads.urllib.request.urlopen",
                        side_effect=[_resp(_AD_INSIGHTS), _resp(_ADS)]):
            out = metaads.MetaAds("act_1", token="tok").ads("acme", fill_posts=False)
        self.assertEqual([a["verdict"]["code"] for a in out], ["good", "learning"])


class CampaignsBudgetTest(unittest.TestCase):
    """GET /api/campaigns: el presupuesto del mes sale de la config, nunca inventado."""

    def _summary(self, cfg):
        import api
        with mock.patch.object(api, "_client_meta_cfg", return_value=cfg), \
             mock.patch.object(api, "_safe_campaigns", return_value=([], "sin_datos", None)):
            return api.campaigns("acme")["summary"]

    def test_presupuesto_configurado(self):
        self.assertEqual(self._summary({"monthly_budget_clp": 150000})["budget_clp"], 150000)

    def test_sin_presupuesto_es_none(self):
        for cfg in ({}, {"monthly_budget_clp": 0}, {"monthly_budget_clp": "x"}):
            self.assertIsNone(self._summary(cfg)["budget_clp"], cfg)

    def test_anuncios_traen_el_objetivo_de_costo(self):
        import api
        with mock.patch.object(api, "_require_client"), \
             mock.patch.object(api, "_client_meta_cfg", return_value={}):
            out = api.campaign_ads(mock.Mock(), "acme")
        self.assertEqual(out["target_cpl"], metaads.CHILE["good_cpl_clp"])


@mock.patch("zero.config.CAMPAIGNS_CLAUDE_ON", True)   # apagado por defecto
class CampaignPlanTest(unittest.TestCase):
    active = {"id": "11", "name": "Consultas", "status": "active"}
    recommendation = {"campaign_id": "11", "name": "Consultas", "action": "keep",
                      "reason": "Faltan consultas para evaluar el costo."}
    valid = {"plan": "Comparar dos llamados a la acción.", "recommendations": [recommendation]}

    def _analyze(self, response, mode="live", mock_ok=""):
        import tempfile
        import api
        from zero.agents import build_agents
        from zero.memory import SessionMemory

        self.backend = mock.Mock()
        if isinstance(response, Exception):
            self.backend.complete.side_effect = response
        else:
            self.backend.complete.return_value = json.dumps(response)
        agents = build_agents(backend=self.backend, mock=mode == "mock")
        items = [self.active, {"status": "completed"}, {"status": "scheduled"}]
        with tempfile.TemporaryDirectory() as tmp, \
             mock.patch.object(api, "make_memory", return_value=SessionMemory(os.path.join(tmp, "s.json"))), \
             mock.patch.object(api, "_client_meta_cfg", return_value={}), \
             mock.patch.object(api, "_safe_campaigns", return_value=(items, "live", None)), \
             mock.patch.object(api, "_agents_best", return_value=(agents, mode)), \
             mock.patch.dict(os.environ, {"ZERO_PIPELINE_MOCK_OK": mock_ok}), \
             mock.patch("zero.telemetry.registrar"):
            return api.optimize_campaigns("acme")

    def test_only_active_campaigns_reach_agent(self):
        self.assertEqual(self._analyze(self.valid), {**self.valid, "mode": "live"})
        task = json.loads(self.backend.complete.call_args.args[1])
        self.assertEqual(task["data"]["campaigns"], [self.active])
        self.assertEqual(task["data"]["good_cpl_clp"], metaads.CHILE["good_cpl_clp"])

    def test_engine_error_is_not_a_plan(self):
        import api
        for flag in ("", "1"):
            with self.subTest(mock_ok=flag), mock.patch.object(api, "build_agents") as fallback, \
                 self.assertRaises(api.HTTPException) as exc:
                self._analyze(RuntimeError("detalle interno del proveedor"), mock_ok=flag)
            self.assertEqual(exc.exception.status_code, 503)
            self.assertNotIn("detalle interno", exc.exception.detail)
            fallback.assert_not_called()

    def test_incomplete_or_malformed_plan_is_unavailable(self):
        import api
        for response in ({}, {**self.valid, "plan": " "}, {**self.valid, "recommendations": []},
                         {**self.valid, "recommendations": [None]},
                         {**self.valid, "recommendations": [{**self.recommendation, "campaign_id": "99"}]}):
            with self.subTest(response=response), self.assertRaises(api.HTTPException) as exc:
                self._analyze(response)
            self.assertEqual(exc.exception.status_code, 503)

    def test_openai_429_is_never_a_plan_or_automatically_retried(self):
        import io
        import api
        from zero.memory import SessionMemory

        env = {"OPENAI_API_KEY": "test", "LOCAL_MODEL": "qwen3:14b"}
        for code, kind, message in (
            ("credit_balance_exhausted", "insufficient_quota", "recargue el saldo"),
            ("insufficient_quota", "insufficient_quota", "cuota"),
            ("rate_limit_exceeded", "tokens", "temporal"),
            (None, None, "si persiste"),
        ):
            body = json.dumps({"error": {"code": code, "type": kind, "message": "privado"}})
            error = urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", 429,
                                           "Too Many Requests", {}, io.BytesIO(body.encode()))
            with self.subTest(code=code), mock.patch.dict(os.environ, env, clear=True), \
                 mock.patch.object(api, "make_memory", return_value=SessionMemory()), \
                 mock.patch.object(api, "_client_meta_cfg", return_value={}), \
                 mock.patch.object(api, "_safe_campaigns", return_value=([self.active], "live", None)), \
                 mock.patch("zero.telemetry.registrar"), \
                 mock.patch("urllib.request.urlopen", side_effect=error) as request, \
                 self.assertRaises(api.HTTPException) as exc:
                api.optimize_campaigns("acme")
            self.assertEqual(exc.exception.status_code, 503)
            self.assertIn(message, exc.exception.detail)
            self.assertNotIn("privado", exc.exception.detail)
            self.assertNotIn("https://", exc.exception.detail)
            request.assert_called_once()
            self.assertEqual(request.call_args.args[0].full_url, error.url)
            self.assertEqual(json.loads(request.call_args.args[0].data)["model"], "gpt-4o-mini")

    def _detail_with_env(self, env, **urlopen):
        """Recorre la ruta real (motor elegido por entorno) con la red simulada."""
        import api
        from zero.memory import SessionMemory
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(api, "make_memory", return_value=SessionMemory()), \
             mock.patch.object(api, "_client_meta_cfg", return_value={}), \
             mock.patch.object(api, "_safe_campaigns", return_value=([self.active], "live", None)), \
             mock.patch("zero.telemetry.registrar"), \
             mock.patch("urllib.request.urlopen", **urlopen) as request, \
             self.assertRaises(api.HTTPException) as exc:
            api.optimize_campaigns("acme")
        self.assertEqual(exc.exception.status_code, 503)
        self.assertNotIn("http", exc.exception.detail)
        return exc.exception.detail, request

    def test_each_openai_failure_states_its_real_reason(self):
        import io

        def http(code):
            return urllib.error.HTTPError("https://api.openai.com/v1/chat/completions", code, "x", {},
                                          io.BytesIO(b'{"error": {"message": "privado"}}'))
        for error, reason in (
            (http(401), "rechazó la clave"), (http(403), "rechazó la clave"),
            (http(404), "modelo configurado"), (http(500), "falla en su servicio"),
            (urllib.error.URLError("sin red"), "No hubo conexión"),
            (TimeoutError("lento"), "No hubo conexión"),
            (ConnectionResetError("corte"), "No hubo conexión"),
        ):
            with self.subTest(error=repr(error)):
                detail, request = self._detail_with_env({"OPENAI_API_KEY": "test"}, side_effect=error)
                self.assertIn(reason, detail)
                self.assertNotIn("privado", detail)
                request.assert_called_once()

    def test_read_timeout_after_headers_is_a_connection_failure(self):
        response = mock.MagicMock()
        for error in (TimeoutError("lento"), http.client.IncompleteRead(b"")):
            with self.subTest(error=repr(error)):
                response.__enter__.return_value.read.side_effect = error
                detail, _ = self._detail_with_env({"OPENAI_API_KEY": "test"}, return_value=response)
                self.assertIn("No hubo conexión", detail)

    def test_local_engine_down_does_not_blame_openai(self):
        detail, _ = self._detail_with_env({"LOCAL_MODEL": "qwen3:14b"},
                                          side_effect=urllib.error.URLError("rechazada"))
        self.assertIn("no responde", detail)
        self.assertNotIn("OpenAI", detail)

    def test_local_engine_that_answers_an_error_is_not_reported_as_off(self):
        import io
        error = urllib.error.HTTPError("http://localhost:11434/v1", 404, "x", {}, io.BytesIO(b"{}"))
        detail, _ = self._detail_with_env({"LOCAL_MODEL": "sin-descargar"}, side_effect=error)
        self.assertIn("devolvió un error", detail)
        self.assertNotIn("encendido", detail)

    def test_unclassified_engine_failure_does_not_claim_it_answered(self):
        import api
        with self.assertRaises(api.HTTPException) as exc:
            self._analyze(RuntimeError("proveedor sin clasificar"))
        self.assertIn("causa sin identificar", exc.exception.detail)

    def test_reason_is_logged_with_the_http_code(self):
        import io
        error = urllib.error.HTTPError("https://api.openai.com/v1", 400, "x", {},
                                       io.BytesIO(b'{"error": {"message": "privado"}}'))
        with self.assertLogs(level="WARNING") as logs:
            self._detail_with_env({"OPENAI_API_KEY": "test"}, side_effect=error)
        self.assertIn("OpenAI HTTP 400", "".join(logs.output))
        self.assertNotIn("privado", "".join(logs.output))

    def test_missing_key_is_stated_even_when_tests_allow_mock(self):
        for env in ({}, {"OPENAI_API_KEY": " "}, {"ZERO_PIPELINE_MOCK_OK": "1"}, {"ANTHROPIC_API_KEY": " "}):
            with self.subTest(env=env):
                detail, request = self._detail_with_env(env)
                self.assertIn("Falta la clave", detail)
                request.assert_not_called()

    def test_internal_error_is_logged_and_not_blamed_on_the_engine(self):
        import api
        from zero.orchestrator import Zero
        with mock.patch.object(Zero, "optimize_campaigns", side_effect=KeyError("bug")), \
             self.assertLogs(level="ERROR"), self.assertRaises(api.HTTPException) as exc:
            self._analyze(self.valid)
        self.assertEqual(exc.exception.status_code, 503)
        self.assertIn("error interno", exc.exception.detail)

    def test_mock_is_never_a_campaign_plan(self):
        import api
        with self.assertRaises(api.HTTPException) as exc:
            self._analyze(self.valid, mode="mock")
        self.assertEqual(exc.exception.status_code, 503)

    def test_unavailable_or_empty_account_skips_agent(self):
        import api
        for source, error, status in (("live", None, 409), ("sin_datos", None, 400), ("sin_datos", "error", 502)):
            with self.subTest(source=source, error=error), \
                 mock.patch.object(api, "_client_meta_cfg", return_value={}), \
                 mock.patch.object(api, "_safe_campaigns", return_value=([], source, error)), \
                 mock.patch.object(api, "_agent_op") as agent, self.assertRaises(api.HTTPException) as exc:
                api.optimize_campaigns("acme")
            self.assertEqual(exc.exception.status_code, status)
            agent.assert_not_called()


class CampaignDailySpendAvailabilityTest(unittest.TestCase):
    def _campaigns(self, daily):
        import api
        items = [{"status": "active", "spent_clp": 100, "leads": 2}]
        with mock.patch.object(api, "_client_meta_cfg", return_value={}), \
             mock.patch.object(api, "_safe_campaigns", return_value=(items, "live", None)), \
             mock.patch("zero.metaads.MetaAds.daily_spend", daily), \
             mock.patch("zero.metaads.make_metaads", return_value=metaads.MetaAds("act_test", "test")):
            return api.campaigns("acme")

    def test_daily_failure_preserves_summary_and_reports_unavailable(self):
        result = self._campaigns(mock.Mock(side_effect=RuntimeError("private upstream detail")))
        self.assertEqual(result["summary"]["spent_clp"], 100)
        self.assertEqual(result["summary"]["leads"], 2)
        self.assertEqual(result["daily_spend"], [])
        self.assertTrue(result["daily_spend_error"])
        self.assertNotIn("private upstream detail", result["daily_spend_error"])

    def test_empty_daily_series_is_not_an_error(self):
        result = self._campaigns(mock.Mock(return_value=[]))
        self.assertEqual(result["daily_spend"], [])
        self.assertIsNone(result["daily_spend_error"])

class CampaignDeliveryTest(unittest.TestCase):
    def _read(self, sets, ads, campaign_status="ACTIVE"):
        def pages(path, token, params, **kwargs):
            if path.endswith('/campaigns'):
                return [{"id": "c1", "effective_status": campaign_status}]
            if path.endswith('/insights'):
                return [{"campaign_id": "c1", "spend": "100", "account_currency": "CLP"}]
            if path.endswith('/adsets'):
                return sets
            if path.endswith('/ads'):
                return ads
            raise AssertionError(path)
        with mock.patch("zero.metaads._graph_pages", side_effect=pages):
            return metaads.MetaAds("act_test", "test").campaigns("acme")[0]

    def test_enabled_campaign_with_expired_adset_is_completed(self):
        item = self._read([{"id": "s1", "campaign_id": "c1", "effective_status": "ACTIVE", "end_time": "2000-01-01T00:00:00+0000"}], [{"adset_id": "s1", "effective_status": "ACTIVE"}])
        self.assertEqual(item["status"], "completed")
        self.assertEqual(item["spent_clp"], 100)

    def test_active_requires_current_adset_and_active_ad(self):
        sets = [{"id": "s1", "campaign_id": "c1", "effective_status": "ACTIVE"}]
        self.assertEqual(self._read(sets, [{"adset_id": "s1", "effective_status": "ACTIVE"}])["status"], "active")
        self.assertEqual(self._read(sets, [{"adset_id": "s1", "effective_status": "PAUSED"}])["status"], "inactive")
        self.assertEqual(self._read(sets, [{"adset_id": "other", "effective_status": "ACTIVE"}])["status"], "inactive")

    def test_future_adset_is_scheduled(self):
        self.assertEqual(self._read([{"id": "s1", "campaign_id": "c1", "effective_status": "ACTIVE", "start_time": "2999-01-01T00:00:00+0000"}], [])["status"], "scheduled")

    def test_paused_campaign_stays_paused_with_current_ad(self):
        self.assertEqual(self._read([{"id": "s1", "campaign_id": "c1", "effective_status": "ACTIVE"}], [{"adset_id": "s1", "effective_status": "ACTIVE"}], "PAUSED")["status"], "paused")

    def test_invalid_schedule_is_not_counted_active(self):
        self.assertEqual(self._read([{"id": "s1", "campaign_id": "c1", "effective_status": "ACTIVE", "end_time": "broken"}], [{"adset_id": "s1", "effective_status": "ACTIVE"}])["status"], "inactive")

    def test_missing_adsets_is_inactive(self):
        self.assertEqual(self._read([], [])["status"], "inactive")

    def test_active_ids_exclude_expired_adset_in_same_campaign(self):
        sets = [{"id": "current", "campaign_id": "c1", "effective_status": "ACTIVE"},
                {"id": "ended", "campaign_id": "c1", "effective_status": "ACTIVE", "end_time": "2000-01-01T00:00:00+0000"}]
        ads = [{"id": "live", "adset_id": "current", "effective_status": "ACTIVE"},
               {"id": "old", "adset_id": "ended", "effective_status": "ACTIVE"}]
        item = self._read(sets, ads)
        self.assertEqual(item["status"], "active")
        self.assertEqual(item.get("active_ad_ids"), ["live"])
