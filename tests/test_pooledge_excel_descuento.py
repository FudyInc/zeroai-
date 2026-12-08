import unittest

from tests.test_pooledge_excel import SAMPLE
from zero.pooledge_excel import parse_sale


class DescuentoConfirmadoTest(unittest.TestCase):
    def setUp(self):
        # Los bordes tienen descuento, la segunda línea (pastelones) conserva su precio.
        self.budget = SAMPLE.replace(
            'Total productos: $300.000',
            '5 × Pastelón · $10.000 c/u = $50.000\nSubtotal productos: $350.000\nDescuento 2,5 %: -$7.500',
        ).replace('Productos: $300.000\n', '').replace(
            'Total: $400.000', 'Total: $442.500'
        ).replace('Saldo contra entrega: $390.000', 'Saldo contra entrega: $432.500')

    def test_venta_descuenta_solo_el_importe_confirmado(self):
        sale = parse_sale(self.budget, 1794860000)
        self.assertEqual((sale['products'], sale['shipping'], sale['pieces']), (342500, 100000, 55))
        self.assertIn('Descuento 2,5 %: -$7.500', sale['detail'])

    def test_descuento_inconsistente_queda_para_revision(self):
        for old, new in (
            ('-$7.500', '$7.500'),
            ('-$7.500', '-$8.000'),
            ('-$7.500', '-$7.500\nDescuento 2,5 %: -$7.500'),
            ('Subtotal productos: $350.000', 'Subtotal productos: $351.000'),
        ):
            with self.subTest(new=new), self.assertRaises(ValueError):
                parse_sale(self.budget.replace(old, new), 1794860000)
