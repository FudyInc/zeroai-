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


class PreguntaEnElPrimerPresupuestoTest(unittest.TestCase):
    """Diego, 2026-12-21: sin pregunta suelta a las 11; va con el primer presupuesto del día."""
    ID = "true_120363422290512708@g.us_ABC_1@lid"

    def test_primer_presupuesto_del_dia_lleva_la_pregunta_y_luego_no(self):
        m = memoria()
        envios = []
        def enviar(cliente, cuenta, grupo, texto):
            envios.append((grupo, texto))
            return {"id": self.ID}
        lunes = datetime(2026, 12, 21, 16, 30, tzinfo=TZ)
        self.assertTrue(dd.needs_question(m, lunes))
        with mock.patch("zero.whatsapp_web.send_group_text", side_effect=enviar), \
                mock.patch.object(dd, "_now", return_value=lunes):
            self.assertEqual(dd.ask_with_budget(m, "56964537891", "*PRESUPUESTO*\nTotal: $1", "borrador-1"), self.ID)
        self.assertEqual(envios, [(config.LOSETASCHILE_FACTORY_GROUP_ID,
                                   "*PRESUPUESTO*\nTotal: $1\n\n¿Para cuándo estamos dando fecha para este?")])
        self.assertFalse(dd.needs_question(m, lunes))                      # mismo día: no se repite
        self.assertTrue(dd.needs_question(m, datetime(2026, 12, 22, 9, 0, tzinfo=TZ)))

    def test_envio_fallido_lo_intenta_el_siguiente_presupuesto(self):
        m = memoria()
        with mock.patch("zero.whatsapp_web.send_group_text", side_effect=RuntimeError("caído")):
            self.assertIsNone(dd.ask_with_budget(m, "", "presupuesto", "b"))
        self.assertTrue(dd.needs_question(m))

    def test_ya_no_hay_pregunta_suelta_a_una_hora_fija(self):
        self.assertFalse(hasattr(dd, "ask_if_due"))
        import api
        self.assertFalse(hasattr(api, "_losetas_daily_date_tick"))

    def test_respuesta_completa_la_fecha_del_borrador_que_pregunto(self):
        m = memoria()
        hoy = dd._now().date().isoformat()
        m.clients["losetaschile"]["review_drafts"] = {
            "borrador-1": {"status": "pending", "text": "x", "issued": hoy},
            "borrador-2": {"status": "pending", "text": "y", "issued": hoy},      # llegó antes de la respuesta
            "ayer": {"status": "pending", "text": "z", "issued": "2026-01-01"},
            "con-fecha": {"status": "pending", "issued": hoy, "partial": {"delivery": ["2027-02-01"]}}}
        dd.mark_asked(m, self.ID, "borrador-1")
        self.assertTrue(dd.handle_reply(m, {"text": "lunes 4 de enero",
                                            "quoted_id": "false_120363422290512708@g.us_ABC"}))
        drafts = m.clients["losetaschile"]["review_drafts"]
        self.assertEqual(len(drafts["borrador-1"]["partial"]["delivery"]), 1)
        self.assertEqual(drafts["borrador-2"]["partial"], drafts["borrador-1"]["partial"])
        self.assertNotIn("partial", drafts["ayer"])
        self.assertEqual(drafts["con-fecha"]["partial"]["delivery"], ["2027-02-01"])

    def test_la_fabrica_no_ve_el_numero_ni_las_instrucciones_de_revision(self):
        interno = ("*PRESUPUESTO POOLEDGE · REVISIÓN INTERNA*\nNúmero: +56900000000\n\n42 × Borde = $1\n"
                   "*Total productos: $1*\nFecha de entrega: pendiente de confirmación del equipo.\n\n"
                   "*¿Fecha de retiro?*\nResponde citando este mensaje, por ejemplo: «Fecha: 3/12».\n"
                   "Borrador interno. Revisar y enviar manualmente al cliente.")
        copia = dd.factory_copy(interno)
        self.assertEqual(copia, "*PRESUPUESTO POOLEDGE*\n\n42 × Borde = $1\n*Total productos: $1*")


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

    def test_retiro_con_fecha_ya_no_pregunta_la_fecha(self):
        texto = (self.TEXTO + "\n\n*¿Fecha de retiro?*\nResponde citando este mensaje, por ejemplo: «Fecha: 3/12».\n"
                 "Borrador interno. Revisar y enviar manualmente al cliente.")
        nuevo = dd.apply_to_draft(texto, {}, {"answer": "5 o 6 de enero", "dates": ["2027-01-05"]})
        self.assertNotIn("¿Fecha de retiro?", nuevo)
        self.assertIn("responde «ok» para enviarlo", nuevo)

    def test_despacho_con_fecha_solo_pregunta_el_costo(self):
        texto = (self.TEXTO + "\n\n*¿Costo y fecha de despacho?*\nResponde citando este mensaje, por ejemplo: "
                 "«Despacho $20.000» y «Fecha: 3/12» (o «Retiro» si lo retira en fábrica).")
        nuevo = dd.apply_to_draft(texto, {}, {"answer": "5/1", "dates": ["2027-01-05"]})
        self.assertIn("*¿Costo de despacho?*", nuevo)
        self.assertNotIn("«Fecha: 3/12»", nuevo)

    def test_sin_respuesta_no_cambia_nada(self):
        self.assertEqual(dd.apply_to_draft(self.TEXTO, {}, None), self.TEXTO)

    def test_diego_solo_responde_el_despacho(self):
        from zero.losetas_review import read_owner_reply
        draft = {"issued": "2026-12-19", "partial": {"delivery": ["2027-01-04"]},
                 "quote": {"delivery_detail": "Despacho: Quilicura"}}
        lectura = read_owner_reply("Despacho $45.531", draft)
        self.assertEqual(lectura["missing"], [])
        self.assertEqual([d.isoformat() for d in lectura["fields"]["delivery"]], ["2027-01-04"])


class FlujoCompletoTest(unittest.TestCase):
    """Presupuesto real por el orquestador: retiro → borrador a revisión y pregunta a Losetas Diego."""

    def test_primer_presupuesto_del_dia_va_tambien_a_losetas_diego_con_la_pregunta(self):
        from tests import test_losetas_agent as t
        caso = t.OrquestadorTest("test_presupuesto_va_al_grupo_y_no_al_cliente")
        caso.setUp()
        salida = [{"mensaje": "", "acciones": [{
            "tipo": "presupuesto_bordes", "modelo": "Borde recto con nariz 50x50",
            "largo_m": 7, "ancho_m": 3.5, "forma": "rectangular", "color": "Gris",
            "entrega": "retiro"}]}]
        _, _, group, _ = caso.chat(salida, ["Borde con nariz 50x50 gris, piscina 7 x 3,5, retiro yo"])
        caso.doCleanups()
        destinos = [c.args[2] for c in group.call_args_list]
        self.assertEqual(destinos, [t.GROUP, config.LOSETASCHILE_FACTORY_GROUP_ID])
        pregunta = group.call_args_list[1].args[3]
        self.assertIn("42", pregunta)                       # es el mismo presupuesto
        self.assertTrue(pregunta.endswith("¿Para cuándo estamos dando fecha para este?"))

    def test_transporte_sin_fecha_en_la_respuesta_no_cuenta_como_fecha(self):
        m = memoria()
        dd.mark_asked(m, "true_x_Q1", transport=True)
        self.assertFalse(dd.handle_reply(m, {"text": "Aprx 200 mil", "quoted_id": "false_x_Q1"}))
        self.assertTrue(dd.handle_reply(m, {"text": "200 mil, sale el lunes 4 de enero",
                                            "quoted_id": "false_x_Q1"}))


if __name__ == "__main__":
    unittest.main()
