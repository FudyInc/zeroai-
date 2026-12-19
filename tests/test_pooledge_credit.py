import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from zero.pooledge_credit import credit_status

class CreditTest(unittest.TestCase):
    record = {"available": 15, "capacity": 20, "at": "2026-11-18T13:32:46+00:00"}
    now = datetime(2026, 11, 18, 15, 10, tzinfo=timezone.utc)

    @patch("zero.pooledge_credit.consumo.hay_registro", return_value=False)
    @patch("zero.pooledge_credit.source", return_value=(None, None))
    def test_missing_credentials_show_manual_balance(self, _, __):
        self.assertEqual(credit_status(self.record, self.now)["state"], "recorded")
        self.assertEqual(credit_status(None)["state"], "empty")

    @patch("zero.pooledge_credit.source", return_value=("test", "key"))
    @patch("zero.pooledge_credit.cost")
    def test_deduct_and_distinguish_provider_outage(self, cost, _):
        cost.return_value = 7
        self.assertEqual(credit_status(self.record, self.now)["available"], 8)
        cost.return_value = 30
        self.assertEqual(credit_status(self.record, self.now)["available"], 0)
        cost.side_effect = OSError()
        self.assertEqual(credit_status(self.record, self.now)["state"], "unavailable")

    @patch("zero.pooledge_credit.consumo.gasto_desde", return_value=3)
    @patch("zero.pooledge_credit.consumo.hay_registro", return_value=True)
    @patch("zero.pooledge_credit.source", return_value=("test", "key"))
    @patch("zero.pooledge_credit.cost", side_effect=OSError())
    def test_admin_api_que_falla_no_se_tapa_con_el_consumo_local(self, *_):
        # Con Admin API configurada y caída, la señal "unavailable" se mantiene.
        self.assertEqual(credit_status(self.record, self.now)["state"], "unavailable")

    @patch("zero.pooledge_credit.consumo.gasto_desde", side_effect=PermissionError())
    @patch("zero.pooledge_credit.consumo.hay_registro", return_value=True)
    @patch("zero.pooledge_credit.source", return_value=(None, None))
    def test_registro_ilegible_cae_al_saldo_anotado(self, *_):
        result = credit_status(self.record, self.now)
        self.assertEqual(result["state"], "recorded")
        self.assertEqual(result["available"], 15)

    @patch("zero.pooledge_credit.urlopen")
    def test_provider_filter_and_cents_across_partial_hours(self, request):
        import io
        from decimal import Decimal
        from urllib.parse import parse_qs, urlparse
        from zero.pooledge_credit import cost
        payload = b'{"has_more":false,"data":[{"cost":{"amount":"25.5","currency":"USD"}}]}'
        request.side_effect = lambda *args, **kwargs: io.BytesIO(payload)
        spent = cost(self.now.replace(hour=13, minute=33), self.now, "test", "apikey_test")
        self.assertEqual(spent, Decimal("0.765"))
        queries = [parse_qs(urlparse(call.args[0].full_url).query) for call in request.call_args_list]
        self.assertTrue(all(q["api_key_ids[]"] == ["apikey_test"] for q in queries))
        self.assertEqual([q.get("time_bucket_width") for q in queries], [["1m"], None, ["1m"]])

    @patch("zero.pooledge_credit.consumo.registro_desde", return_value=None)
    def test_verified_and_stale_billing_override_manual_reference(self, _):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        with TemporaryDirectory() as folder:
            file = Path(folder) / "billing.json"
            with patch("zero.pooledge_credit.BILLING_FILE", file):
                for time, state in (("15:09", "billing"), ("14:30", "billing_stale")):
                    file.write_text(json.dumps({"at": f"2026-11-18T{time}:00+00:00", "available": 0}))
                    result = credit_status(self.record, self.now)
                    self.assertEqual(result["state"], state)
                    self.assertEqual(result["available"], 0)

    @patch("zero.pooledge_credit.consumo.gasto_desde", return_value=0.4)
    @patch("zero.pooledge_credit.consumo.registro_desde")
    def test_stale_billing_deducts_agent_consumption_since_reading(self, inicio, gasto):
        inicio.return_value = datetime(2026, 11, 1, tzinfo=timezone.utc)
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import json
        with TemporaryDirectory() as folder:
            file = Path(folder) / "billing.json"
            file.write_text(json.dumps({"at": "2026-11-18T14:30:00+00:00", "available": 3.36}))
            with patch("zero.pooledge_credit.BILLING_FILE", file):
                result = credit_status(self.record, self.now)
        self.assertEqual(result["state"], "billing_local")
        self.assertEqual(result["available"], 2.96)
        self.assertEqual(gasto.call_args.args[1], datetime(2026, 11, 18, 14, 30, tzinfo=timezone.utc))
        # Registro que empezó después de la lectura: hay un tramo sin anotar, no se estima.
        inicio.return_value = datetime(2026, 11, 18, 15, 0, tzinfo=timezone.utc)
        with TemporaryDirectory() as folder:
            file = Path(folder) / "billing.json"
            file.write_text(json.dumps({"at": "2026-11-18T14:30:00+00:00", "available": 3.36}))
            with patch("zero.pooledge_credit.BILLING_FILE", file):
                self.assertEqual(credit_status(self.record, self.now)["state"], "billing_stale")
        inicio.return_value = datetime(2026, 11, 1, tzinfo=timezone.utc)
        gasto.side_effect = PermissionError()
        with TemporaryDirectory() as folder:
            file = Path(folder) / "billing.json"
            file.write_text(json.dumps({"at": "2026-11-18T14:30:00+00:00", "available": 3.36}))
            with patch("zero.pooledge_credit.BILLING_FILE", file):
                self.assertEqual(credit_status(self.record, self.now)["state"], "billing_stale")

    @patch("zero.pooledge_credit.source", return_value=(None, None))
    def test_without_admin_key_deducts_local_consumption(self, _):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from zero import consumo
        usage = SimpleNamespace(input_tokens=1_000_000, output_tokens=0,
                                cache_creation_input_tokens=0, cache_read_input_tokens=0)
        with TemporaryDirectory() as folder:
            ruta = Path(folder) / "consumo.jsonl"
            consumo.registrar("losetaschile", "claude-opus-5-5", usage, ruta=ruta,
                              ahora=datetime(2026, 11, 18, 14, 0, tzinfo=timezone.utc))  # US$ 4
            consumo.registrar("losetaschile", "claude-opus-5-5", usage, ruta=ruta,
                              ahora=datetime(2026, 11, 18, 12, 0, tzinfo=timezone.utc))  # antes de anotar
            with patch("zero.consumo._ruta", lambda r=None: ruta):
                result = credit_status(self.record, self.now)
        self.assertEqual(result["state"], "estimated_local")
        self.assertEqual(result["available"], 11)
        self.assertEqual(result["through"], self.now.isoformat())
