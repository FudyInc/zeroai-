"""La etiqueta interna «SALUDO DE AHORA» nunca llega al cliente."""
import unittest
from datetime import datetime, timezone

from zero import losetas_agent

TARDE = datetime(2026, 12, 22, 18, 0, tzinfo=timezone.utc)  # 15:00 en Chile


class EtiquetaSaludoTest(unittest.TestCase):
    def _responder(self, *mensajes):
        cola = list(mensajes)
        return losetas_agent.responder(
            "¿Qué colores hay?", [], knowledge="", pricing_raw={}, nombres=[], ahora=TARDE,
            llamar=lambda s, u: {"mensaje": cola.pop(0), "acciones": []})["reply"]

    def test_se_cambia_por_el_saludo_real(self):
        for crudo in ("SALUDO DE AHORA\nLos colores son varios.",
                      "«SALUDO DE AHORA»\nLos colores son varios.",
                      "SALUDO DE AHORA: «Hola, buenas tardes»\nLos colores son varios."):
            with self.subTest(crudo=crudo):
                reply = self._responder(crudo)
                self.assertNotIn("SALUDO DE AHORA", reply.upper())
                self.assertEqual(reply.lower().count("hola, buenas tardes"), 1)
                self.assertIn("Los colores son varios.", reply)

    def test_tambien_en_el_segundo_intento(self):
        reply = self._responder("Relleno. " * 200, "SALUDO DE AHORA\nLos colores son varios.")
        self.assertTrue(reply.startswith("Hola, buenas tardes"), reply)

    def test_un_mensaje_normal_no_cambia(self):
        salida = {"mensaje": "Hola, buenas tardes\n\n¿Qué medidas tiene?"}
        self.assertIs(losetas_agent._sin_etiqueta_saludo(salida, "Hola, buenas noches"), salida)


if __name__ == "__main__":
    unittest.main()
