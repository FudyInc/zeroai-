"""Despacho por empresa de transporte (Diego, 2026-12-15).

Para el Excel el despacho es solo el traslado a la empresa de transporte ($35.000).
Pallets y flete quedan como notas, fuera del total y de la comisión.
"""
import unittest

from zero.pooledge_excel import parse_sale

BUDGET = """*POOLEDGE*
━━━━━━━━━━━━━━━━
*PRESUPUESTO N° PE-151226-0000*
Emitido el 15 de diciembre de 2026

*Cliente*
Cliente Prueba
+56 9 0000 0000
━━━━━━━━━━━━━━━━
*Detalle*
Color: Gris
Piscina: rectangular, 8 × 3,5 m

*1. Borde recto con nariz 50x50*
50 un. × $6.000 = *$300.000*

*2. Esquina piscina 50x50*
4 un. × $3.800 = *$15.200*

Total piezas: 54
━━━━━━━━━━━━━━━━
Subtotal productos: $315.200
Pallets (2 × $5.000): $10.000
Traslado a empresa de transporte: $35.000
Flete a Ciudad (2 pallets, aprox.): $240.000
*TOTAL: $600.200*

Abono para confirmar: $10.000
Saldo contra entrega: $590.200
━━━━━━━━━━━━━━━━
*Entrega*
Fecha por confirmar
Ciudad, sucursal de la empresa de transporte (por confirmar)
"""
STAMP = 1797362819


class DespachoPorTransporteTest(unittest.TestCase):
    def test_despacho_es_solo_el_traslado(self):
        sale = parse_sale(BUDGET, STAMP)
        self.assertEqual((sale['products'], sale['shipping'], sale['pieces']), (315200, 35000, 54))

    def test_pallets_y_flete_quedan_como_nota(self):
        notes = parse_sale(BUDGET, STAMP)['notes']
        self.assertIn('Pallets (2 × $5.000): $10.000 (fuera del total del Excel)', notes)
        self.assertIn('Flete a Ciudad (2 pallets, aprox.): $240.000', notes)
        self.assertIn('fuera del total del Excel', notes)

    def test_sin_flete_ni_pallets(self):
        budget = (BUDGET.replace('Pallets (2 × $5.000): $10.000\n', '')
                  .replace('Flete a Ciudad (2 pallets, aprox.): $240.000\n', '')
                  .replace('$600.200', '$350.200').replace('$590.200', '$340.200'))
        sale = parse_sale(budget, STAMP)
        self.assertEqual(sale['shipping'], 35000)
        self.assertNotIn('Flete', sale['notes'])
        self.assertNotIn('Pallets', sale['notes'])

    def test_inconsistencias_quedan_para_revision(self):
        for old, new in (
            ('*TOTAL: $600.200*', '*TOTAL: $600.000*'),
            ('Traslado a empresa de transporte: $35.000',
             'Traslado a empresa de transporte: $35.000\nTraslado a empresa de transporte: $30.000'),
            ('Pallets (2 × $5.000): $10.000', 'Pallets (2 × $5.000): $10.000\nDespacho: $10.000'),
        ):
            with self.subTest(new=new), self.assertRaises(ValueError):
                parse_sale(BUDGET.replace(old, new), STAMP)


if __name__ == '__main__':
    unittest.main()
