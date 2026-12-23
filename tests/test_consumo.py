"""Consumo del LLM: costo, registro JSONL, resumen, falta de saldo y su aviso."""
import importlib.util
import json
import os
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import mock

from zero import consumo, losetas_agent

OPUS = "claude-opus-5-6"


def _usage(i=0, w=0, r=0, o=0):
    return SimpleNamespace(input_tokens=i, cache_creation_input_tokens=w,
                           cache_read_input_tokens=r, output_tokens=o)


def _exc(status, tipo="", mensaje=""):
    return SimpleNamespace(status_code=status, type=tipo, message=mensaje)


class CostoTest(unittest.TestCase):
    def test_cuatro_contadores_a_su_precio(self):
        # 1M de cada uno: 4 + 5 + 0.20 + 20
        self.assertAlmostEqual(consumo.costo_usd(OPUS, _usage(10**6, 10**6, 10**6, 10**6)), 29.2)

    def test_modelo_desconocido_sin_costo_pero_se_registra(self):
        self.assertIsNone(consumo.costo_usd("otro", _usage(100)))
        with TemporaryDirectory() as d:
            ruta = Path(d) / "c.jsonl"
            consumo.registrar("x", "otro", _usage(100), ruta=ruta)
            fila = json.loads(ruta.read_text())
        self.assertIsNone(fila["costo_usd"])
        self.assertIn("aviso", fila)


class RegistroTest(unittest.TestCase):
    def test_escribe_jsonl_con_todos_los_campos(self):
        with TemporaryDirectory() as d:
            ruta = Path(d) / "sub" / "c.jsonl"
            consumo.registrar("losetaschile", OPUS, _usage(1, 2, 3, 4), ruta=ruta,
                              ahora=datetime(2026, 11, 20, 10, tzinfo=timezone.utc))
            fila = json.loads(ruta.read_text())
        self.assertEqual((fila["cliente"], fila["model"], fila["input_tokens"],
                          fila["cache_creation_input_tokens"], fila["cache_read_input_tokens"],
                          fila["output_tokens"]), ("losetaschile", OPUS, 1, 2, 3, 4))
        self.assertEqual(fila["ts"], "2026-11-20T10:00:00+00:00")

    def test_nunca_levanta_con_ruta_no_escribible(self):
        with TemporaryDirectory() as d:
            archivo = Path(d) / "es-archivo"
            archivo.write_text("x")
            with self.assertLogs(level="WARNING"):
                consumo.registrar("x", OPUS, _usage(1), ruta=archivo / "c.jsonl")

    def test_gasto_desde_suma_solo_lo_posterior(self):
        with TemporaryDirectory() as d:
            ruta = Path(d) / "c.jsonl"
            for dia in (18, 19, 20):
                consumo.registrar("a", OPUS, _usage(10**6), ruta=ruta,
                                  ahora=datetime(2026, 11, dia, 12, tzinfo=timezone.utc))
            consumo.registrar("b", OPUS, _usage(10**6), ruta=ruta,
                              ahora=datetime(2026, 11, 20, 12, tzinfo=timezone.utc))
            desde = datetime(2026, 11, 19, tzinfo=timezone.utc)
            self.assertAlmostEqual(consumo.gasto_desde("a", desde, ruta=ruta), 8.0)
            self.assertEqual(consumo.gasto_desde("a", desde, ruta=Path(d) / "no.jsonl"), 0)

    def test_registro_desde_es_la_primera_llamada_de_cualquier_cliente(self):
        with TemporaryDirectory() as d:
            ruta = Path(d) / "c.jsonl"
            self.assertIsNone(consumo.registro_desde(ruta=ruta))
            for cliente, dia in (("b", 5), ("a", 3)):
                consumo.registrar(cliente, OPUS, _usage(1), ruta=ruta,
                                  ahora=datetime(2026, 12, dia, tzinfo=timezone.utc))
            self.assertEqual(consumo.registro_desde(ruta=ruta),
                             datetime(2026, 12, 3, tzinfo=timezone.utc))

    def test_resumen_por_dia_y_mes(self):
        with TemporaryDirectory() as d:
            ruta = Path(d) / "c.jsonl"
            for dia in (18, 18, 20):
                consumo.registrar("a", OPUS, _usage(10**6, o=10**6), ruta=ruta,
                                  ahora=datetime(2026, 11, dia, 12, tzinfo=timezone.utc))
            res = consumo.resumen("a", 30, ruta=ruta,
                                  ahora=datetime(2026, 11, 21, tzinfo=timezone.utc))
        self.assertEqual(res["por_dia"]["2026-11-18"]["llamadas"], 2)
        self.assertAlmostEqual(res["por_dia"]["2026-11-18"]["costo_usd"], 48.0)
        self.assertAlmostEqual(res["por_mes"]["2026-11"]["costo_usd"], 72.0)


class FaltaDeSaldoTest(unittest.TestCase):
    def test_positivos(self):
        self.assertTrue(consumo.es_falta_de_saldo(_exc(402, "billing_error")))
        self.assertTrue(consumo.es_falta_de_saldo(_exc(400, "invalid_request_error",
                                                       "Your Credit Balance is too low")))
        self.assertTrue(consumo.es_falta_de_saldo(_exc(429, "rate_limit_error",
                                                       "You have reached your monthly spend limit")))

    def test_negativos(self):
        self.assertFalse(consumo.es_falta_de_saldo(_exc(429, "rate_limit_error", "Too many requests")))
        self.assertFalse(consumo.es_falta_de_saldo(_exc(500, "api_error", "boom")))
        self.assertFalse(consumo.es_falta_de_saldo(_exc(401, "authentication_error", "bad key")))
        self.assertFalse(consumo.es_falta_de_saldo(RuntimeError("x")))


class LlamarClaudeTest(unittest.TestCase):
    def _cliente(self, create):
        anthropic = SimpleNamespace(Anthropic=lambda **kw: SimpleNamespace(
            messages=SimpleNamespace(create=create)))
        return mock.patch.dict("sys.modules", {"anthropic": anthropic})

    def test_402_avisa_y_propaga(self):
        class Err(Exception):
            status_code, type, message = 402, "billing_error", "sin saldo"

        def create(**kw):
            raise Err()
        with self._cliente(create), mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}), \
                mock.patch.object(losetas_agent, "notify_owner") as aviso:
            with self.assertRaises(Err):
                losetas_agent._llamar_claude("s", "u")
            aviso.assert_called_once()
            self.assertEqual(aviso.call_args.kwargs["kind"], "sin_saldo_claude")
            res = losetas_agent.responder("hola", [], knowledge="", pricing_raw={}, nombres=[])
        self.assertEqual(res["review_reason"], "Sin saldo en Anthropic")
        self.assertEqual(res["intent"], "handoff")

    def test_respuesta_normal_registra_usage(self):
        msg = SimpleNamespace(stop_reason="end_turn", usage=_usage(5, 6, 7, 8),
                              content=[SimpleNamespace(type="text", text='{"a": 1}')])
        with self._cliente(lambda **kw: msg), mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}), \
                mock.patch.object(losetas_agent.consumo, "registrar") as reg:
            self.assertEqual(losetas_agent._llamar_claude("s", "u"), {"a": 1})
        reg.assert_called_once_with("losetaschile", OPUS, msg.usage)


    def test_esquema_incumplido_no_se_parsea(self):
        # Opus 5.6 puede cortar con schema_enforcement_failed: no se intenta leer el JSON.
        msg = SimpleNamespace(stop_reason="schema_enforcement_failed", usage=_usage(5, 6, 7, 8),
                              content=[SimpleNamespace(type="text", text='{"a": ')])
        with self._cliente(lambda **kw: msg), mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k"}):
            with self.assertRaisesRegex(RuntimeError, "schema_enforcement_failed"):
                losetas_agent._llamar_claude("s", "u")

class AvisoPreventivoTest(unittest.TestCase):
    def setUp(self):
        ruta = Path(__file__).resolve().parent.parent / "scripts" / "revisar-salud.py"
        spec = importlib.util.spec_from_file_location("revisar_salud_saldo", ruta)
        self.salud = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.salud)
        os.environ.pop("HEALTHCHECK_PING_URL", None)

    def _memoria(self, registro):
        clientes = {"losetaschile": {"whatsapp_claude_credit": registro} if registro else {}}
        return mock.patch("zero.store.make_memory", return_value=SimpleNamespace(clients=clientes))

    def test_bajo_el_umbral_avisa(self):
        with self._memoria({"available": 3}), mock.patch(
                "zero.pooledge_credit.credit_status",
                return_value={"state": "estimated_local", "available": 2.5}):
            fallas = self.salud._saldo_claude()
        self.assertEqual(len(fallas), 1)
        self.assertFalse(fallas[0].startswith(self.salud.NO_URGENTE))

    def test_sobre_el_umbral_o_sin_registro_no_avisa(self):
        with self._memoria({"available": 30}), mock.patch(
                "zero.pooledge_credit.credit_status",
                return_value={"state": "recorded", "available": 30.0}):
            self.assertEqual(self.salud._saldo_claude(), [])
        with self._memoria(None):
            self.assertEqual(self.salud._saldo_claude(), [])


if __name__ == "__main__":
    unittest.main()
