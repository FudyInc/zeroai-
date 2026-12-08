"""Cálculo de bordes portado del cotizador del dueño (cotizador-losetas.pages.dev).

Los valores esperados salen de correr su `engine.js` original (lista «diego», 02-12-2026)
con los mismos datos; el port coincidió en 368 casos aleatorios sin diferencias.
"""
import unittest
from fractions import Fraction

from zero.losetas_agent import motivo_sin_presupuesto, responder
from zero.losetas_calculo import calcular_bordes, extension_rectangular

RECTO, BALLENA, NARIZ = ("Borde recto con nariz 50x50", "Borde ballena 50x40",
                         "Borde ballena nariz 50x50")


def lineas(modelo, forma, largo, ancho, corridas=0, curva=None):
    r = calcular_bordes(modelo=modelo, forma=forma, largo_m=largo, ancho_m=ancho,
                        corridas_extension=corridas, recorrido_curva_m=curva)
    return None if r is None else {l["id"]: l["qty"] for l in r["lineas"]}


class ComoElCotizadorTest(unittest.TestCase):
    def test_rectangular(self):
        self.assertEqual(lineas(RECTO, "rectangular", 6, 3),
                         {"borde-recto-nariz-50x50": 36, "esquina-piscina-50x50": 4})
        self.assertEqual(lineas(NARIZ, "rectangular", 6, 3),
                         {"borde-ballena-nariz-50x50": 36, "esquina-ballena-nariz-50x50": 4})

    def test_lado_no_multiplo_redondea_por_lado(self):
        self.assertEqual(lineas(RECTO, "rectangular", 9.6, 4)["borde-recto-nariz-50x50"], 56)

    def test_romana_ballena(self):
        self.assertEqual(lineas(BALLENA, "romana", 6, 3),
                         {"borde-ballena-50x40": 30, "esquina-borde-ballena-50x40": 4,
                          "contraesquina-borde-ballena": 2, "borde-ballena-curvo-23x40": 14})

    def test_romana_con_recorrido_de_escala(self):
        self.assertEqual(lineas(BALLENA, "romana", 6, 3, curva=4.2)["borde-ballena-curvo-23x40"], 19)

    def test_romana_recto(self):
        self.assertEqual(lineas(RECTO, "romana", 6, 3),
                         {"borde-recto-nariz-50x50": 38, "extension-borde-piscina": 4})

    def test_rinon_solo_50x50(self):
        self.assertEqual(lineas(RECTO, "riñon", 6, 3), {"borde-recto-nariz-50x50": 40})
        self.assertIsNone(lineas(BALLENA, "riñon", 6, 3))

    def test_extension_compra_todo_el_croquis(self):
        # Desde el 2026-12-03 el cotizador no junta franjas por defecto: se compran las 120
        # del croquis y las 2 que se ahorrarían quedan como nota.
        self.assertEqual(lineas(BALLENA, "rectangular", 7.3, 3.2, corridas=2),
                         {"borde-ballena-50x40": 44, "esquina-borde-ballena-50x40": 4,
                          "extension-borde-piscina": 120})
        ext = extension_rectangular(Fraction("7.3"), Fraction("3.2"), Fraction("0.4"), 2)
        self.assertEqual((ext["piezas"], ext["cortadas"], ext["ahorro_posible"]), (120, 24, 2))
        r = calcular_bordes(modelo=BALLENA, forma="rectangular", largo_m=7.3, ancho_m=3.2,
                            corridas_extension=2)
        self.assertIn("se podrían comprar 118", " ".join(r["notas"]))

    def test_romana_simple(self):
        # Diego, 2026-12-03: la romana simple lleva 2 esquinas, no 4.
        self.assertEqual(lineas(BALLENA, "romana simple", 6, 3),
                         {"borde-ballena-50x40": 26, "esquina-borde-ballena-50x40": 2,
                          "borde-ballena-curvo-23x40": 16})
        self.assertEqual(lineas(RECTO, "romana simple", 6, 3),
                         {"borde-recto-nariz-50x50": 37, "extension-borde-piscina": 2})

    def test_extension_recto(self):
        self.assertEqual(lineas(RECTO, "rectangular", 8.5, 3, corridas=1)["extension-borde-piscina"], 58)


class LimitesTest(unittest.TestCase):
    def test_no_calcula_lo_que_no_sabe(self):
        self.assertIsNone(lineas(BALLENA, "romana", 6, 3, corridas=1))   # extensión curva
        self.assertIsNone(lineas(BALLENA, "otra", 6, 3))
        self.assertIsNone(lineas("Borde inventado", "rectangular", 6, 3))
        self.assertIsNone(lineas(RECTO, "rectangular", 200, 150))
        self.assertIsNone(lineas(RECTO, "rectangular", 6, 3, corridas=4))
        self.assertIsNone(lineas(RECTO, "rectangular", 6, 3, corridas=True))

    def test_motivo_dice_que_precio_falta(self):
        pricing = {"currency": "CLP", "iva_rate": 0, "items": [
            {"id": "borde-ballena-50x40", "name": "Borde", "unit_price": 5500},
            {"id": "esquina-borde-ballena-50x40", "name": "Esquina", "unit_price": 5500}]}
        motivo = motivo_sin_presupuesto({"modelo": BALLENA, "forma": "romana", "largo_m": 6,
                                         "ancho_m": 3}, pricing)
        self.assertIn("borde-ballena-curvo-23x40", motivo)
        self.assertIn("contraesquina-borde-ballena", motivo)

    def test_romana_sin_precio_de_curva_deriva_sin_presupuesto(self):
        pricing = {"currency": "CLP", "iva_rate": 0, "items": [
            {"id": "borde-ballena-50x40", "name": "Borde", "unit_price": 5500, "unit": "unidad"},
            {"id": "esquina-borde-ballena-50x40", "name": "Esquina", "unit_price": 5500, "unit": "unidad"}]}
        salida = {"mensaje": "Perfecto, con esto le preparamos el presupuesto.", "acciones": [{
            "tipo": "presupuesto_bordes", "modelo": BALLENA, "largo_m": 6, "ancho_m": 3,
            "forma": "romana", "color": "Blanco", "entrega": "retiro"}]}
        res = responder("romana 6x3 ballena blanco retiro", [], knowledge="Vendemos bordes.",
                        pricing_raw=pricing, nombres=[], llamar=lambda *_: salida)
        self.assertNotIn("quote", res)
        self.assertIn("borde-ballena-curvo-23x40", res.get("attention") or res.get("review_reason") or "")


if __name__ == "__main__":
    unittest.main()
