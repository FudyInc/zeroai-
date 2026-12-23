"""La vista previa cuenta y no escribe."""
import contextlib
import io
import json
import os
import tempfile
import unittest

from scripts.vista_previa_huecos import main

ESTADO = {"clients": {"acme": {
    "conversations": {"k1": [{"role": "agent", "text": "¿Es cuadrada o redonda?"},
                             {"role": "lead", "text": "Cuadrada"}]},
    "knowledge_gaps": {
        "hola": {"pregunta": "Hola", "estado": "abierta", "tipo": "pregunta"},
        "quiero mas informacion": {"pregunta": "Quiero más información", "estado": "abierta"},
        "cuadrada": {"pregunta": "Cuadrada", "estado": "abierta", "lead_key": "K1"},
        "redonda": {"pregunta": "Redonda", "estado": "abierta", "lead_key": "otro"},
        "hacen boleta": {"pregunta": "¿Hacen boleta?", "estado": "abierta", "tipo": "pregunta"},
        "mide 7x3": {"pregunta": "Mide 7x3", "estado": "abierta", "tipo": "pedido"},
        "mide 8x3": {"pregunta": "Mide 8x3", "estado": "descartada"}}}}}


class VistaPrevia(unittest.TestCase):
    def correr(self, *extra):
        with tempfile.TemporaryDirectory() as carpeta:
            ruta = os.path.join(carpeta, "copia.json")
            with open(ruta, "w", encoding="utf-8") as f:
                json.dump(ESTADO, f)
            with open(ruta, "rb") as f:
                antes = f.read()
            salida = io.StringIO()
            with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(salida):
                codigo = main(["--estado", ruta, *extra])
            with open(ruta, "rb") as f:
                self.assertEqual(f.read(), antes)
            self.assertEqual(os.listdir(carpeta), ["copia.json"])
        return codigo, salida.getvalue()

    def test_cuenta_sin_mostrar_textos_ni_escribir(self):
        codigo, salida = self.correr("--cliente", "acme")
        self.assertEqual(codigo, 0)
        self.assertIn("Entradas abiertas: 6 (5 preguntas, 1 pedidos)", salida)
        self.assertIn("calzan con el filtro: 3", salida)
        self.assertIn("se conservan siempre): 1", salida)
        self.assertNotIn("Cuadrada", salida)

    def test_textos_y_cliente_inexistente(self):
        self.assertIn("'Cuadrada'", self.correr("--cliente", "acme", "--textos")[1])
        self.assertEqual(self.correr("--cliente", "nadie")[0], 1)


if __name__ == "__main__":
    unittest.main()
