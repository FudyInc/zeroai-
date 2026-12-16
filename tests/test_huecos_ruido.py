"""Saludos y fragmentos no son preguntas sin respuesta (15-12: la mayoría de los huecos)."""
import unittest

from zero.memory import SessionMemory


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


if __name__ == "__main__":
    unittest.main()
