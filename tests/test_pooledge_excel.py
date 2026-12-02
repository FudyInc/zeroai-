import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from scripts.generar_pedidos_pooledge_excel import build
from zero.pooledge_excel import NS, parse_sale, update_book

SAMPLE = '''POOLEDGE
N° PE-131126-0001
Cliente
Cliente prueba
+56 9 1111 2222
Detalle
Color: Gris
50 × Borde de prueba · $6.000 c/u = $300.000
Total productos: $300.000
Totales
Productos: $300.000
Despacho: $100.000 (Destino)
Total: $400.000
Condiciones de pago
Abono: $10.000
Saldo contra entrega: $390.000
Entrega
Despacho: entre 25 y 30 de noviembre
📍 Destino
'''


class ExcelImportTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.book=build(Path(self.tmp.name)/'sales.xlsx')
        self.sale=parse_sale(SAMPLE,1794860000)

    def read(self, sheet):
        with ZipFile(self.book) as z:
            return ET.fromstring(z.read(f'xl/worksheets/sheet{sheet}.xml'))

    def test_products_exclude_shipping_and_pending_deposit(self):
        self.assertEqual(self.sale['products'],300000)
        self.assertEqual(self.sale['shipping'],100000)
        update_book(self.book,[self.sale],apply=True)
        q={'m':NS}
        cash=self.read(3)
        self.assertEqual(cash.find('.//m:c[@r="E2"]/m:v',q).text,'300000')
        self.assertIn('E2*0.1',cash.find('.//m:c[@r="F2"]/m:f',q).text)
        self.assertIsNone(self.read(2).find('.//m:c[@r="I2"]/m:v',q))
        self.assertIsNone(self.read(2).find('.//m:c[@r="C2"]/m:v',q))

    def test_idempotent_and_conflicting_revision_rejected(self):
        update_book(self.book,[self.sale],apply=True)
        original=self.book.read_bytes()
        result=update_book(self.book,[self.sale],apply=True)
        self.assertEqual(result['added'],0)
        self.assertEqual(self.book.read_bytes(),original)
        self.assertEqual(update_book(self.book,[dict(self.sale,products=400000)],apply=True)['conflicts'],1)
        self.assertEqual(self.book.read_bytes(),original)

    def test_open_book_is_preserved(self):
        self.book.with_name('~$'+self.book.name).touch()
        before=self.book.read_bytes()
        self.assertEqual(update_book(self.book,[self.sale],apply=True)['state'],'excel_open')
        self.assertEqual(self.book.read_bytes(),before)

    def test_preview_preserves_file_and_mismatched_totals_rejected(self):
        before=self.book.read_bytes()
        self.assertEqual(update_book(self.book,[self.sale])['added'],1)
        self.assertEqual(self.book.read_bytes(),before)
        with self.assertRaises(ValueError):
            parse_sale(SAMPLE.replace('Total: $400.000','Total: $490.000'),1794860000)

    def test_untouched_sheets_are_preserved(self):
        with ZipFile(self.book) as z: original=z.read('xl/worksheets/sheet4.xml')
        update_book(self.book,[self.sale],apply=True)
        with ZipFile(self.book) as z: self.assertEqual(original,z.read('xl/worksheets/sheet4.xml'))

    def test_map_address_becomes_real_link_and_source_guidance_is_visible(self):
        self.sale['address'] = 'Destino\nhttps://maps.app.goo.gl/example'
        update_book(self.book, [self.sale], apply=True)
        q = {'m': NS}
        info = self.read(2)
        link = info.find('m:hyperlinks/m:hyperlink[@ref="E2"]', q)
        self.assertIsNotNone(link)
        rid = link.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        with ZipFile(self.book) as z:
            rels = ET.fromstring(z.read('xl/worksheets/_rels/sheet2.xml.rels'))
        relation = next(r for r in rels if r.get('Id') == rid)
        self.assertEqual(relation.get('Target'), 'https://maps.app.goo.gl/example')
        self.assertEqual(relation.get('TargetMode'), 'External')
        from zero.pooledge_excel_usability import improve_usability
        with ZipFile(self.book) as z:
            linked_parts = {i.filename: z.read(i.filename) for i in z.infolist()}
        self.assertEqual(linked_parts, improve_usability(linked_parts))
        for dv in info.findall('m:dataValidations/m:dataValidation', q):
            self.assertEqual(dv.get('showDropDown'), '0')
            self.assertEqual(dv.get('showInputMessage'), '1')
        cash = self.read(3)
        self.assertIn('comisión', cash.find('m:dataValidations/m:dataValidation', q).get('prompt'))
        self.assertEqual(cash.find('m:hyperlinks/m:hyperlink[@ref="G1"]', q).get('location'), "'INFO PEDIDOS POOLEDGE'!G1")

    def test_usability_keeps_formulas_values_and_is_idempotent(self):
        from zero.pooledge_excel_usability import improve_usability
        with ZipFile(self.book) as z:
            content = {i.filename: z.read(i.filename) for i in z.infolist()}
        def data(parts):
            return {name: [(c.get('r'), c.findtext('{'+NS+'}f'), c.findtext('{'+NS+'}v'), ''.join(t.text or '' for t in c.iter('{'+NS+'}t'))) for c in ET.fromstring(body).iter('{'+NS+'}c')]
                    for name, body in parts.items() if name.startswith('xl/worksheets/sheet') and name.endswith('.xml')}
        improved = improve_usability(content)
        self.assertEqual(data(content), data(improved))
        self.assertEqual(improved, improve_usability(improved))

    def change_cells(self, sheet, changes):
        from zero.pooledge_excel_usability import serialize
        with ZipFile(self.book) as z:
            parts = {i.filename: z.read(i.filename) for i in z.infolist()}
        name = f'xl/worksheets/sheet{sheet}.xml'
        root = ET.fromstring(parts[name])
        for ref, new in changes.items():
            cell = root.find(f'.//{{{NS}}}c[@r="{ref}"]')
            for child in list(cell):
                cell.remove(child)
            if isinstance(new, int):
                cell.attrib.pop('t', None)
                ET.SubElement(cell, '{' + NS + '}v').text = str(new)
            else:
                cell.set('t', 'inlineStr')
                ET.SubElement(ET.SubElement(cell, '{' + NS + '}is'), '{' + NS + '}t').text = new
        parts[name] = serialize(root, parts[name])
        with ZipFile(self.book, 'w') as z:
            for part, data in parts.items():
                z.writestr(part, data)

    def test_revised_order_keeps_recorded_deposit_operational_data_and_sale_date(self):
        from zero.pooledge_excel import value
        update_book(self.book, [self.sale], apply=True)
        self.change_cells(2, {'I2': 10000, 'G2': 'Sí', 'C2': 46342, 'F2': 'Llamar antes de llegar'})
        self.change_cells(3, {'I2': 'Sí', 'J2': 46345})
        first_cash = self.read(3)
        revised = parse_sale(SAMPLE.replace('50 ×', '54 ×').replace('300.000', '324.000')
                            .replace('400.000', '424.000').replace('390.000','414.000'), 1795100000)
        baseline = {self.sale['id']: self.sale}
        result = update_book(self.book, [revised], apply=True, previous=baseline)
        self.assertEqual((result['updated'], result['added'], result['issues']), (1, 0, {}))
        info, cash = self.read(2), self.read(3)
        def get(root, ref):
            return value(root.find(f'.//{{{NS}}}c[@r="{ref}"]'), [])
        self.assertEqual([get(info, ref) for ref in ('I2','G2','C2')], ['10000','Sí','46342'])
        self.assertEqual([get(cash, ref) for ref in ('I2','J2','B2')], ['Sí','46345',get(first_cash,'B2')])
        self.assertEqual(get(cash, 'D2'), '54 × Borde de prueba · $6.000 c/u = $324.000')
        self.assertIn('Llamar antes de llegar', get(info, 'F2'))
        self.assertIn('54 piezas · Total del pedido: $424.000 · Saldo contra entrega: $414.000', get(info, 'F2'))
        self.assertEqual(cash.find('.//{*}c[@r="F2"]/{*}f').text, first_cash.find('.//{*}c[@r="F2"]/{*}f').text)
        before = self.book.read_bytes()
        self.assertEqual(update_book(self.book, [revised], apply=True, previous=baseline)['duplicates'], 1)
        self.assertEqual(self.book.read_bytes(), before)

    def test_manual_price_conflict_leaves_entire_order_intact(self):
        update_book(self.book, [self.sale], apply=True)
        self.change_cells(2, {'H2': 90000})
        before = self.book.read_bytes()
        revised = dict(self.sale, shipping=110000, notes='Color: Azul')
        result = update_book(self.book, [revised], apply=True, previous={self.sale['id']: self.sale})
        self.assertIn(self.sale['id'], result['issues'])
        self.assertEqual(self.book.read_bytes(), before)

    def test_rejects_wrong_pieces_partial_lines_and_inconsistent_payment_terms(self):
        for sample in (
            SAMPLE.replace('Total productos:', 'Total piezas: 49\nTotal productos:'),
            SAMPLE.replace('Total productos:', '2 × Esquina sin precio\nTotal productos:'),
            SAMPLE.replace('390.000','399.000'),
        ):
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                parse_sale(sample, 1794860000)
        sale = parse_sale(SAMPLE.replace('Total productos:', 'Total piezas: 50\nTotal productos:'), 1794860000)
        self.assertEqual(sale['pieces'], 50)

    def test_budget_generated_by_whatsapp_engine_with_delivery_and_pickup(self):
        from datetime import date
        from zero.losetas_budget import format_customer_budget
        quote = {'currency': 'CLP', 'total': 300000, 'lines': [
            {'name': 'Borde de prueba', 'qty': 50, 'unit_price': 6000, 'subtotal': 300000}]}
        data = dict(number='PE-131126-0001', customer='Cliente prueba', phone='56911112222',
                    issued=date(2026,11,13), address='Dirección de prueba', color='gris', pool=None,
                    shipping=100000, shipping_label='Despacho a destino', delivery=[], deposit=10000,
                    map_url='https://maps.app.goo.gl/prueba')
        sale = parse_sale(format_customer_budget(quote, **data), 1794860000)
        self.assertEqual(sale['detail'], self.sale['detail'])
        self.assertEqual(sale['pieces'], 50)
        self.assertEqual(sale['shipping'], 100000)
        self.assertEqual(sale['address'], data['address'] + '\n' + data['map_url'])
        pickup = parse_sale(format_customer_budget(quote, **data, pickup=True), 1794860000)
        self.assertTrue(pickup['pickup'])
        self.assertEqual(pickup['shipping'], 0)
        update_book(self.book, [pickup], apply=True)
        self.assertEqual(self.read(2).find('.//{*}c[@r="D2"]/{*}is/{*}t').text, 'Sí')

    def test_notes_keep_detail_labels_requested_deposit_and_dispatch_destination(self):
        from datetime import date
        from zero.losetas_budget import format_customer_budget
        quote = {'currency': 'CLP', 'total': 252000, 'lines': [
            {'name': 'Borde recto con nariz 50x50', 'qty': 42, 'unit_price': 6000, 'subtotal': 252000}]}
        data = dict(number='PE-131126-0001', customer='Cliente prueba', phone='56911112222',
                    issued=date(2026,11,13), address='Dirección de prueba', color='crema', pool='7 x 3 m rectangular',
                    shipping=100000, shipping_label='Despacho a destino', delivery=[], deposit=10000,
                    map_url=None)
        sale = parse_sale(format_customer_budget(quote, **data), 1794860000)
        lines = sale['notes'].splitlines()
        self.assertEqual(lines[:2], ['Color: Crema', 'Piscina: 7 x 3 m rectangular'])
        self.assertIn('Abono solicitado: $10.000', lines)
        self.assertFalse(any(l.startswith(('Despacho a', 'Total piezas')) for l in lines))
        old = parse_sale(SAMPLE, 1794860000)
        self.assertEqual(old['notes'].splitlines(), [
            'Color: Gris', 'Despacho: entre 25 y 30 de noviembre', 'Abono solicitado: $10.000'])
        self.assertEqual(old['address'], 'Destino')

    def test_dispatch_destination_only_without_address(self):
        no_address = SAMPLE.replace('📍 Destino\n', '').replace('Entrega\nDespacho: entre 25 y 30 de noviembre\n', '')
        sale = parse_sale(no_address, 1794860000)
        self.assertEqual(sale['address'], '')
        self.assertIn('Despacho a: Destino', sale['notes'].splitlines())
        named = parse_sale(no_address.replace('Despacho: $100.000 (Destino)', 'Despacho a San Bernardo: $100.000'), 1794860000)
        self.assertIn('Despacho a: San Bernardo', named['notes'].splitlines())
        self.assertNotIn('Despacho a:', self.sale['notes'])

    def test_invoice_notes_replace_previous_parse_lines_and_keep_manual_ones(self):
        from zero.pooledge_excel import invoice_notes
        previous = dict(self.sale, notes='Color: Gris\nPiscina: 5 x 2 m\nAbono solicitado: $10.000')
        new = dict(self.sale, notes='Color: Azul\nAbono solicitado: $20.000')
        existing = 'Color: Gris\nPiscina: 5 x 2 m\nLlamar antes de llegar\nAbono solicitado: $10.000'
        notes = invoice_notes(new, 0, existing, previous).splitlines()
        self.assertEqual(notes[:3], ['Color: Azul', 'Abono solicitado: $20.000', 'Llamar antes de llegar'])
        self.assertNotIn('Piscina: 5 x 2 m', notes)
        self.assertNotIn('Color: Gris', notes)

    def test_dispatch_destination_rejects_conditions_that_are_not_places(self):
        no_address = SAMPLE.replace('📍 Destino\n', '').replace('Entrega\nDespacho: entre 25 y 30 de noviembre\n', '')
        for text in ('incluye IVA', 'por pagar', 'gratis', 'aprox 3 días', 'contra entrega', 'a convenir',
                     'por coordinar', 'por confirmar'):
            sale = parse_sale(no_address.replace('(Destino)', f'({text})'), 1794860000)
            self.assertNotIn('Despacho a:', sale['notes'])
        sale = parse_sale(no_address.replace('Despacho: $100.000 (Destino)', 'Despacho a incluye IVA: $100.000'), 1794860000)
        self.assertNotIn('Despacho a:', sale['notes'])

