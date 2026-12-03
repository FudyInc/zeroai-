"""Despacho por km y descuento manual en la respuesta de Diego al grupo de revisión.

Fórmula de despacho del cotizador del dueño (cotizador-losetas.pages.dev): ida y vuelta,
diésel a 7 km/l y $1.510/l, chofer $20.000 dentro de la zona o $40.000 fuera, peajes.
"""
import unittest

from zero.quotes import compute_dispatch_cost
from zero.losetas_review import final_messages, read_owner_reply

KNOWLEDGE = ("# Ficha\n\n## Respuestas fijas\n### medios de pago\nTransferencia.\n"
             "Nombre: Pool Edge SpA\nRUT: 76.111.222-3\nBanco: Banco Estado\n"
             "Cuenta corriente: 123456789\nCorreo: pagos@example.cl\n")
QUOTE = {"currency": "CLP", "total": 370000, "lines": [
    {"id": "borde-recto-nariz-50x50", "name": "Borde recto con nariz 50x50", "qty": 36,
     "unit_price": 6000, "subtotal": 216000},
    {"id": "esquina-piscina-50x50", "name": "Esquina piscina 50x50", "qty": 4,
     "unit_price": 3600, "subtotal": 14400},
    {"id": "pastelones-40x40", "name": "Pastelones 40x40", "qty": 87, "unit_price": 1600,
     "subtotal": 139200},
]}
QUOTE["total"] = sum(line["subtotal"] for line in QUOTE["lines"])
SOLO_PASTELONES = {"currency": "CLP", "total": 16000, "lines": [
    {"id": "pastelones-40x40", "name": "Pastelones 40x40", "qty": 10, "unit_price": 1600,
     "subtotal": 16000}]}


def draft(quote=QUOTE):
    return {"lead": "k1", "name": "cliente", "phone": "56900000002", "color": "blanco",
            "quote": quote, "issued": "2026-12-02", "text": "*PRESUPUESTO ... REVISIÓN*"}


def plan(text, quote=QUOTE):
    d = draft(quote)
    return final_messages(d, read_owner_reply(text, d), KNOWLEDGE)


class DespachoPorKmTest(unittest.TestCase):
    def test_formula_del_cotizador(self):
        self.assertEqual(compute_dispatch_cost(25)["total"], 40786)
        self.assertEqual(compute_dispatch_cost("60", outside=True, tolls=15000)["total"], 80886)
        for malo in (0, -3, "x", None, 5000):
            self.assertIsNone(compute_dispatch_cost(malo))

    def test_km_muestra_desglose_y_no_arma_presupuesto(self):
        out = plan("despacho 25 km\ndirección Calle 1, Puente Alto\nfecha 10/12")
        self.assertFalse(out["budget"])
        texto = out["messages"][0]
        self.assertIn("*Total despacho: $40.786*", texto)
        self.assertIn("Chofer (dentro de la zona): $20.000", texto)
        self.assertIn("Despacho $40.786", texto)

    def test_fuera_y_peajes(self):
        texto = plan("despacho 60 km fuera peajes 15000\nfecha 10/12")["messages"][0]
        self.assertIn("Chofer (fuera de la zona): $40.000", texto)
        self.assertIn("Peajes: $15.000", texto)
        self.assertIn("*Total despacho: $80.886*", texto)

    def test_monto_confirmado_sigue_el_flujo_normal(self):
        out = plan("despacho $40.786\ndirección Calle 1, Puente Alto\nfecha 10/12")
        self.assertTrue(out["budget"])
        self.assertIn("*TOTAL: $410.386*", out["messages"][0])


class DescuentoManualTest(unittest.TestCase):
    def test_solo_sobre_bordes_y_esquinas(self):
        out = plan("retiro\nfecha 10/12\ndescuento 5%")
        budget = out["messages"][0]
        # 5 % de 216.000 + 14.400 = 11.520; los pastelones no llevan descuento.
        self.assertIn("Descuento 5 %: -$11.520", budget)
        self.assertIn(f"*TOTAL: $358.080*", budget)
        self.assertIn("el resto ($348.080)", out["messages"][1])

    def test_sin_descuento_no_cambia_nada(self):
        budget = plan("retiro\nfecha 10/12")["messages"][0]
        self.assertNotIn("Descuento", budget)
        self.assertIn("*TOTAL: $369.600*", budget)

    def test_fuera_de_rango_no_arma_presupuesto(self):
        out = plan("retiro\nfecha 10/12\ndescuento 50%")
        self.assertFalse(out["budget"])
        self.assertIn("descuento entre 0 y 30 %", out["messages"][0])

    def test_sin_productos_de_borde(self):
        out = plan("retiro\nfecha 10/12\ndescuento 5%", quote=SOLO_PASTELONES)
        self.assertFalse(out["budget"])
        self.assertIn("No cuadra: el descuento", out["messages"][0])


if __name__ == "__main__":
    unittest.main()
