"""Ahorro del agente de PoolEdge (Diego, 2026-12-19): que el saldo dure.

- Caché de 1 hora para el manual del agente, con su costo bien registrado.
- Tope de gasto diario: al alcanzarlo no se llama al modelo y el mensaje pasa a Atención.
- «Gracias», 👍 o stickers al cierre no pagan una respuesta.
- Ráfagas: se espera a que el cliente termine y se responde una vez.
- Fallas pasajeras: el mensaje vuelve a la cola en vez de quedar sin respuesta.
"""
import os
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

from zero import consumo, losetas_agent
from zero import whatsapp_web as web
from zero.losetas_agent import TopeDiarioAlcanzado, es_cierre_sin_respuesta, responder

POOLEDGE = '56964537891'
AGENTE = [{"role": "lead", "text": "8x4"}, {"role": "agent", "text": "Le envío el presupuesto."}]


class CacheYCostoTest(unittest.TestCase):
    def test_manual_del_agente_con_cache_de_una_hora(self):
        bloque = losetas_agent._system_con_cache("manual")[0]
        self.assertEqual(bloque["cache_control"], {"type": "ephemeral", "ttl": "1h"})

    def test_escritura_de_una_hora_se_cobra_a_su_precio(self):
        usage = SimpleNamespace(input_tokens=0, cache_creation_input_tokens=1_000_000,
                                cache_read_input_tokens=0, output_tokens=0,
                                cache_creation=SimpleNamespace(ephemeral_1h_input_tokens=1_000_000))
        self.assertEqual(consumo.costo_usd("claude-opus-5-5", usage), 8.0)
        usage.cache_creation = SimpleNamespace(ephemeral_1h_input_tokens=0)
        self.assertEqual(consumo.costo_usd("claude-opus-5-5", usage), 5.0)

    def test_gasto_de_hoy_se_corta_a_medianoche_de_chile(self):
        with tempfile.TemporaryDirectory() as tmp:
            ruta = tmp + "/consumo.jsonl"
            uso = SimpleNamespace(input_tokens=1_000_000, cache_creation_input_tokens=0,
                                  cache_read_input_tokens=0, output_tokens=0)
            # 02:00 UTC del 19 = 23:00 del 18 en Chile (verano, UTC-3): cuenta para el día 18.
            consumo.registrar("losetaschile", "claude-opus-5-5", uso, ruta=ruta,
                              ahora=datetime(2026, 12, 19, 2, 0, tzinfo=timezone.utc))
            consumo.registrar("losetaschile", "claude-opus-5-5", uso, ruta=ruta,
                              ahora=datetime(2026, 12, 19, 13, 0, tzinfo=timezone.utc))
            hoy = consumo.gasto_hoy("losetaschile", ruta=ruta,
                                    ahora=datetime(2026, 12, 19, 15, 0, tzinfo=timezone.utc))
            self.assertEqual(hoy, 4.0)


class TopeDiarioTest(unittest.TestCase):
    def test_con_el_tope_alcanzado_no_se_llama_a_la_api(self):
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x"}), \
                mock.patch.object(consumo, "gasto_hoy", return_value=1.0), \
                mock.patch("anthropic.Anthropic") as api:
            with self.assertRaises(TopeDiarioAlcanzado):
                losetas_agent._llamar_claude("manual", "hola")
            api.assert_not_called()

    def test_el_mensaje_pasa_a_atencion_y_se_avisa(self):
        def sin_tope(*_):
            raise TopeDiarioAlcanzado("tope")
        with mock.patch.object(losetas_agent, "notify_owner") as aviso:
            res = responder("¿Cuánto cuesta el despacho a Maipú?", AGENTE, knowledge="Vendemos bordes.",
                            pricing_raw={"items": []}, nombres=[], llamar=sin_tope)
        self.assertEqual(res["intent"], "handoff")
        self.assertIn("Tope diario", res["review_reason"])
        self.assertEqual(aviso.call_args.kwargs["kind"], "tope_diario_claude")


class CierresSinRespuestaTest(unittest.TestCase):
    def test_gracias_y_emojis_despues_del_agente_no_llaman_al_modelo(self):
        for texto in ("Gracias", "muchas gracias!", "Gracias de todos modos", "👍", "👍🏼🙏", "[sticker]"):
            with self.subTest(texto=texto):
                llamar = mock.Mock()
                res = responder(texto, AGENTE, knowledge="", pricing_raw={"items": []},
                                nombres=[], llamar=llamar)
                self.assertTrue(res.get("wait"))
                llamar.assert_not_called()

    def test_lo_que_puede_pedir_algo_se_responde(self):
        for texto in ("ok", "si", "Gracias, ¿y el despacho?", "gracias. cuanto sale", "?"):
            with self.subTest(texto=texto):
                self.assertFalse(es_cierre_sin_respuesta(texto, AGENTE))

    def test_sin_conversacion_previa_del_agente_se_responde(self):
        self.assertFalse(es_cierre_sin_respuesta("Gracias", [{"role": "lead", "text": "hola"}]))


class ColaTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = temp.name + '/events.sqlite3'
        patch = mock.patch.dict(os.environ, {'WHATSAPP_WEB_EVENT_DB': self.db})
        patch.start()
        self.addCleanup(patch.stop)

    def queue(self, event_id, ago=0.0, **extra):
        payload = {'id': event_id, 'from': '56900000001', 'text': 'consulta',
                   'timestamp': time.time() - ago, 'to_phone_id': POOLEDGE, 'chat_id': '111@lid', **extra}
        web.claim_event(event_id, payload)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE received SET created=datetime('now', ?) WHERE id=?", (f'-{ago} seconds', event_id))

    def row(self, event_id):
        with sqlite3.connect(self.db) as db:
            db.row_factory = sqlite3.Row
            return dict(db.execute('SELECT * FROM received WHERE id=?', (event_id,)).fetchone())

    def test_rafaga_se_espera_y_se_responde_una_vez(self):
        self.queue('uno', ago=8)
        self.queue('dos', ago=3)
        self.assertIsNone(web._next_pending())          # el cliente sigue escribiendo
        with mock.patch.object(web.time, 'time', return_value=time.time() + 25):
            self.assertEqual(web._next_pending()['id'], 'dos')
        self.assertEqual(self.row('uno')['status'], 'completed')
        self.assertIn('posterior', self.row('uno')['error'])

    def test_otras_cuentas_no_esperan(self):
        self.queue('otra', to_phone_id='56900000002')
        self.assertEqual(web._next_pending()['id'], 'otra')

    def test_falla_pasajera_vuelve_a_la_cola_con_tope_de_intentos(self):
        self.queue('m', ago=30)
        self.assertEqual(web._next_pending()['id'], 'm')
        web._finish_or_retry('m', 'no pude contactar a Supabase: Temporary failure in name resolution')
        fila = self.row('m')
        self.assertEqual((fila['status'], fila['attempts']), ('pending', 1))
        self.assertIsNone(web._next_pending())          # espera antes de reintentar
        with mock.patch.object(web.time, 'time', return_value=time.time() + 130):
            self.assertEqual(web._next_pending()['id'], 'm')
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE received SET attempts=3 WHERE id='m'")
        web._finish_or_retry('m', 'timed out')
        self.assertEqual(self.row('m')['status'], 'needs_review')

    def test_error_que_no_es_pasajero_va_a_revision(self):
        self.queue('m', ago=30)
        web._next_pending()
        web._finish_or_retry('m', 'Respuesta bloqueada: precio inventado')
        self.assertEqual(self.row('m')['status'], 'needs_review')


if __name__ == '__main__':
    unittest.main()
