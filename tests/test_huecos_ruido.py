"""Saludos y fragmentos no son preguntas sin respuesta (15-12: la mayoría de los huecos)."""
import copy
import unittest

from zero.memory import SessionMemory, gap_no_es_vacio


class HuecosSinRuido(unittest.TestCase):
    def setUp(self):
        self.m = SessionMemory()
        self.m.register_client("acme", "GROWTH")

    def huecos(self):
        return [h["pregunta"] for h in self.m.list_knowledge_gaps("acme")]

    def test_saludos_y_fragmentos_no_se_registran(self):
        for texto in ("Hola", "Buenas tardes!", "Muchas gracias", "ok", "7", "6x3"):
            with self.subTest(texto=texto):
                self.assertIsNone(self.m.add_knowledge_gap("acme", texto))
        self.assertEqual(self.huecos(), [])

    def test_preguntas_reales_se_registran(self):
        for texto in ("¿Realizan despachos?", "Hola, ¿tienen bordes para piscina?", "precio 6x3"):
            self.assertIsNotNone(self.m.add_knowledge_gap("acme", texto))
        self.assertEqual(len(self.huecos()), 3)

    def test_un_pedido_corto_se_registra_igual(self):
        self.assertIsNotNone(self.m.add_knowledge_gap("acme", "6x3", tipo="pedido"))

    # --- segunda capa (22-12): intención genérica, medidas y respuestas al agente ---
    PREGUNTA = "Gracias. ¿Su terraza es cuadrada o de otra forma?"

    def test_intencion_generica_no_se_registra(self):
        for texto in ("¡Hola! Quiero más información", "Quisiera recibir más info, por favor",
                      "Hola, me gustaría obtener más información sobre esto.",
                      "¿Me puedes dar más información?", "Buenas tardes, información"):
            with self.subTest(texto=texto):
                self.assertIsNone(self.m.add_knowledge_gap("acme", texto))

    def test_medidas_con_palabras_no_se_registran(self):
        for texto in ("Hola 9,5 × 3", "Mi piscina mide 7x3,20", "7 metros por 3 metros",
                      "Buenas tardes, las medidas son 7x3", "12 * 5 mts aprox"):
            with self.subTest(texto=texto):
                self.assertIsNone(self.m.add_knowledge_gap("acme", texto))

    def test_respuesta_a_la_pregunta_del_agente_no_se_registra(self):
        for texto in ("Cuadrada", "Respondí que era cuadrada", "7x3 cuadrada"):
            with self.subTest(texto=texto):
                self.assertIsNone(self.m.add_knowledge_gap("acme", texto, turno_agente=self.PREGUNTA))
        opciones = "¿Qué prefiere?\n• Retiro en bodega\n• Despacho"
        self.assertIsNone(self.m.add_knowledge_gap("acme", "Retiro en bodega", turno_agente=opciones))

    def test_sin_pregunta_del_agente_la_misma_frase_se_registra(self):
        for turno in ("", "Tenemos terraza cuadrada y redonda."):
            self.assertEqual(gap_no_es_vacio("Cuadrada", turno), "")

    def test_lo_que_dijo_el_agente_fuera_de_su_pregunta_no_cuenta(self):
        self.assertEqual(gap_no_es_vacio("flete a regiones",
                                         "El flete a regiones se cotiza aparte. ¿Cuánto mide?"), "")

    def test_ante_la_duda_se_registra(self):
        for texto in ("Quiero más información del despacho", "Hola, quiero más información, ¿de dónde son?",
                      "No quiero más información", "¿Con borde de 40x40?", "precio 7x3", "7x3 en gris",
                      "Para el 15", "para el 912345678", "No es cuadrada", "Ya respondí que era cuadrada",
                      "cuánto mide", "Quiero 40 pastelones", "Algo económico",
                      "Mi piscina mide 7x3 " + "de largo y ancho " * 8 + "¿la instalan?"):
            with self.subTest(texto=texto):
                self.assertIsNotNone(self.m.add_knowledge_gap("acme", texto, turno_agente=self.PREGUNTA))

    def test_reclamo_o_pedido_de_persona_nunca_se_filtra(self):
        turno = ("¿Quiere hablar con una persona, hacer un reclamo, cancelar, que lo llamen "
                 "o que lo atienda un asesor? ¿Llegó quebrado, incompleto, atrasado, con daño "
                 "o sigue pendiente?")
        for texto in ("con una persona", "una persona", "reclamo", "un reclamo", "cancelar",
                      "que me llamen", "un asesor", "hablar", "Hola, sigo esperando",
                      "Nadie me respondió", "quebrado",
                      "llegó incompleto", "con daño", "atrasado", "sigue pendiente", "para el 2x1",
                      "la medida 7x3 llegó mal",
                      "Quiero más información, nunca me respondieron"):
            with self.subTest(texto=texto):
                self.assertIsNotNone(self.m.add_knowledge_gap("acme", texto, turno_agente=turno))

    def test_si_nadie_mas_lo_vera_se_registra(self):
        for texto in ("Quiero más información", "Mi piscina mide 7x3"):
            self.assertIsNotNone(self.m.add_knowledge_gap("acme", texto, sin_atender=True))

    def test_un_pedido_nunca_pasa_por_el_filtro(self):
        self.assertIsNotNone(self.m.add_knowledge_gap("acme", "Quiero más información", tipo="pedido"))

    def test_lo_ya_guardado_no_se_toca(self):
        self.m.add_knowledge_gap("acme", "Quiero más información", tipo="pedido")
        antes = copy.deepcopy(self.m.clients)
        self.m.add_knowledge_gap("acme", "Quiero más información")
        self.assertEqual(self.m.clients, antes)


if __name__ == "__main__":
    unittest.main()
