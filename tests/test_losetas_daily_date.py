import unittest
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from zero import config
from zero import losetas_daily_date as dd
from zero.memory import SessionMemory

TZ = ZoneInfo(config.WHATSAPP_TIME_ZONE)


def memoria():
    m = SessionMemory()
    m.clients["losetaschile"] = {"agent_profile": {"whatsapp_number": "56964537891"}}
    m.save = lambda: None
    return m


class PreguntaDiariaTest(unittest.TestCase):
    def test_pregunta_a_las_11_una_vez_por_dia(self):
        m = memoria()
        envios = []
        def enviar(cliente, cuenta, grupo, texto):
            envios.append((grupo, texto))
            return {"id": "true_120363422290512708@g.us_ABC_1@lid"}
        with mock.patch("zero.whatsapp_web.send_group_text", side_effect=enviar), \
                mock.patch.object(m, "get_client_agent_profile", return_value={"whatsapp_number": "56964537891"}):
            self.assertIsNone(dd.ask_if_due(m, datetime(2026, 12, 21, 10, 59, tzinfo=TZ)))
            self.assertTrue(dd.ask_if_due(m, datetime(2026, 12, 21, 11, 0, tzinfo=TZ)))
            self.assertIsNone(dd.ask_if_due(m, datetime(2026, 12, 21, 15, 0, tzinfo=TZ)))
            self.assertTrue(dd.ask_if_due(m, datetime(2026, 12, 22, 11, 5, tzinfo=TZ)))
        self.assertEqual(envios, [(config.LOSETASCHILE_FACTORY_GROUP_ID,
                                   "¿Para cuándo estamos dando fechas?")] * 2)

    def test_envio_fallido_no_se_repite_el_mismo_dia(self):
        m = memoria()
        with mock.patch("zero.whatsapp_web.send_group_text", side_effect=RuntimeError("caído")) as s, \
                mock.patch.object(m, "get_client_agent_profile", return_value={}):
            dd.ask_if_due(m, datetime(2026, 12, 21, 11, 0, tzinfo=TZ))
            dd.ask_if_due(m, datetime(2026, 12, 21, 11, 2, tzinfo=TZ))
        self.assertEqual(s.call_count, 1)

    def test_no_pregunta_de_noche(self):
        self.assertFalse(dd.due({}, datetime(2026, 12, 21, 20, 0, tzinfo=TZ)))


class RespuestaTest(unittest.TestCase):
    def preparar(self):
        m = memoria()
        hoy = dd._now().date().isoformat()
        m.clients["losetaschile"]["daily_date"] = {
            "day": hoy, "status": "waiting", "question_id": "true_120363422290512708@g.us_ABC_1@lid"}
        return m, hoy

    def test_texto_que_cita_la_pregunta_queda_como_fecha_del_dia(self):
        m, hoy = self.preparar()
        tomado = dd.handle_reply(m, {"text": "sábado 2 o lunes 4 de enero",
                                     "quoted_id": "false_120363422290512708@g.us_ABC"})
        self.assertTrue(tomado)
        respuesta = dd.today_answer(m, hoy)
        self.assertEqual(respuesta["answer"], "sábado 2 o lunes 4 de enero")

    def test_sin_cita_o_audio_no_cuenta(self):
        m, hoy = self.preparar()
        self.assertFalse(dd.handle_reply(m, {"text": "vale", "quoted_id": ""}))
        self.assertFalse(dd.handle_reply(m, {"text": "", "quoted_id": "false_x_ABC"}))
        self.assertFalse(dd.handle_reply(m, {"text": "lunes", "quoted_id": "false_x_OTRO"}))
        self.assertIsNone(dd.today_answer(m, hoy))


class BorradorTest(unittest.TestCase):
    TEXTO = ("*PRESUPUESTO POOLEDGE · REVISIÓN INTERNA*\nCosto de envío: pendiente de confirmación del equipo.\n"
             "Fecha de entrega: pendiente de confirmación del equipo.")

    def test_fecha_del_dia_entra_al_borrador_y_queda_como_dato(self):
        draft = {}
        texto = dd.apply_to_draft(self.TEXTO, draft, {"answer": "4/1", "dates": ["2027-01-04"]})
        self.assertIn("Fecha de entrega (Losetas Diego, hoy): «4/1»", texto)
        self.assertNotIn("Fecha de entrega: pendiente", texto)
        self.assertIn("basta responder el despacho", texto)
        self.assertEqual(draft["partial"]["delivery"], ["2027-01-04"])

    def test_respuesta_sin_dias_legibles_va_textual_sin_dato(self):
        draft = {}
        texto = dd.apply_to_draft(self.TEXTO, draft, {"answer": "en dos semanas", "dates": []})
        self.assertIn("«en dos semanas»", texto)
        self.assertNotIn("partial", draft)

    def test_sin_respuesta_no_cambia_nada(self):
        self.assertEqual(dd.apply_to_draft(self.TEXTO, {}, None), self.TEXTO)

    def test_diego_solo_responde_el_despacho(self):
        from zero.losetas_review import read_owner_reply
        draft = {"issued": "2026-12-19", "partial": {"delivery": ["2027-01-04"]},
                 "quote": {"delivery_detail": "Despacho: Quilicura"}}
        lectura = read_owner_reply("Despacho $45.531", draft)
        self.assertEqual(lectura["missing"], [])
        self.assertEqual([d.isoformat() for d in lectura["fields"]["delivery"]], ["2027-01-04"])


if __name__ == "__main__":
    unittest.main()
