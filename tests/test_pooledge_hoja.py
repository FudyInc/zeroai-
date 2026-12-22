"""Google Sheets de PoolEdge: mismas reglas que el Excel, contra una API simulada."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unittest
from unittest import mock
import urllib.parse

from scripts import sync_pooledge_excel
from scripts.generar_pedidos_pooledge_excel import build
from tests.test_pooledge_excel import SAMPLE
from zero import pooledge_hoja, sheets
from zero.pooledge_excel import parse_sale, update_book
from zero.pooledge_hoja import CASH, INFO, _book_cells, _column, _letters, compare, sheet_id, update_sheet

ID = 'hoja_de_prueba_1234567890'


class HojaFalsa:
    """Lo mínimo de la Sheets API: leer rangos, escribir celdas y copiar fórmulas."""

    def __init__(self, book):
        self.tabs, self.writes, self.before_read = {}, 0, None
        for gid, (title, cells) in enumerate(_book_cells(book).items()):
            grid = {}
            for ref, (text, formula, _) in cells.items():
                col, n = re.fullmatch(r'([A-Z]+)(\d+)', ref).groups()
                number = not formula and re.fullmatch(r'-?\d+(\.\d+)?', text)
                grid[int(n), _column(col)] = ('=F' if formula else None,
                                              float(text) if number else text)
            self.tabs[title] = [gid, grid]

    def request(self, method, path, token, body=None):
        if method == 'GET' and 'values:batchGet' in path:
            if self.before_read:
                self.before_read()
            query = urllib.parse.parse_qs(path.split('?', 1)[1])
            formula = query['valueRenderOption'] == ['FORMULA']
            return {'valueRanges': [{'values': self.rows(r, formula)} for r in query['ranges']]}
        if method == 'GET':
            return {'sheets': [{'properties': {'title': t, 'sheetId': g, 'gridProperties': {'rowCount': 501}}}
                               for t, (g, _) in self.tabs.items()]}
        assert method == 'POST' and path == f'{ID}:batchUpdate', path
        self.writes += 1
        grids = {g: grid for g, grid in self.tabs.values()}
        for request in body['requests']:
            (kind, data), = request.items()
            if kind == 'updateCells':
                r = data['range']
                entered = data['rows'][0]['values'][0].get('userEnteredValue', {})
                grids[r['sheetId']][r['startRowIndex'] + 1, r['startColumnIndex']] = (
                    None, next(iter(entered.values()), ''))
            else:
                a, b = data['source'], data['destination']
                grids[b['sheetId']][b['startRowIndex'] + 1, b['startColumnIndex']] = (
                    grids[a['sheetId']][a['startRowIndex'] + 1, a['startColumnIndex']])

    def rows(self, range_, formula):
        title = re.match(r"'(.+)'", range_)[1]
        grid = self.tabs[title][1]
        out = []
        for n in range(1, 502):
            row = [(grid.get((n, c), (None, ''))[0] or grid.get((n, c), (None, ''))[1]) if formula
                   else grid.get((n, c), (None, ''))[1] for c in range(14)]
            while row and row[-1] == '':
                row.pop()
            out.append(row)
        while out and not out[-1]:
            out.pop()
        return out

    def cell(self, title, ref):
        col, n = re.fullmatch(r'([A-Z]+)(\d+)', ref).groups()
        return self.tabs[title][1].get((int(n), _column(col)), (None, ''))


class HojaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.book = build(self.dir / 'ventas.xlsx')
        self.hoja = HojaFalsa(self.book)
        for target, new in (('_request', self.hoja.request), ('get_access_token', lambda *a, **k: 't')):
            patch = mock.patch.object(sheets, target, new)
            patch.start()
            self.addCleanup(patch.stop)
        self.sale = parse_sale(SAMPLE, 1_700_000_000)
        fixed = SAMPLE.replace('50 ×', '51 ×').replace('300.000', '306.000').replace(
            '400.000', '406.000').replace('390.000', '396.000')
        self.fixed = dict(parse_sale(fixed, 1_700_000_000))

    def both(self, sales, previous=None):
        a = update_book(self.book, sales, apply=True, previous=previous)
        b = update_sheet(ID, sales, apply=True, previous=previous)
        self.assertEqual(a, b)
        # Lo escrito es idéntico celda por celda en las dos pestañas.
        cells = _book_cells(self.book)
        for title in (INFO, CASH):
            for ref, (text, formula, _) in cells[title].items():
                got = self.hoja.cell(title, ref)
                self.assertEqual(bool(got[0]), formula, (title, ref))
                if not formula:
                    self.assertEqual(pooledge_hoja._text(got[1]), text, (title, ref))
        return b

    def test_alta_repeticion_y_correccion_iguales_al_excel(self):
        sid = self.sale['id']
        self.assertEqual(self.both([self.sale])['added'], 1)
        self.assertEqual(self.both([self.sale], {sid: self.sale})['duplicates'], 1)
        self.assertEqual(self.both([self.fixed], {sid: self.sale})['updated'], 1)

    def test_no_pisa_una_edicion_manual(self):
        update_sheet(ID, [self.sale], apply=True)
        writes = self.hoja.writes
        self.hoja.tabs[CASH][1][2, _column('E')] = (None, 999)
        result = update_sheet(ID, [self.fixed], apply=True, previous={self.sale['id']: self.sale})
        self.assertIn(self.sale['id'], result['issues'])
        self.assertEqual(self.hoja.writes, writes)

    def test_sin_apply_no_escribe(self):
        self.assertEqual(update_sheet(ID, [self.sale])['state'], 'preview')
        self.assertEqual(self.hoja.writes, 0)

    def test_si_alguien_edita_durante_la_importacion_no_escribe(self):
        reads = []

        def edit():
            reads.append(1)
            if len(reads) == 3:
                self.hoja.tabs[INFO][1][9, 0] = (None, 'fila nueva')
        self.hoja.before_read = edit
        with self.assertRaises(RuntimeError):
            update_sheet(ID, [self.sale], apply=True)
        self.assertEqual(self.hoja.writes, 0)

    def test_texto_del_cliente_nunca_es_formula(self):
        update_sheet(ID, [dict(self.sale, name='=IMPORTXML("x")')], apply=True)
        self.assertEqual(self.hoja.cell(INFO, 'A2'), (None, '=IMPORTXML("x")'))

    def test_repone_la_formula_de_comision_copiandola(self):
        self.hoja.tabs[CASH][1].pop((2, _column('F')), None)
        update_sheet(ID, [self.sale], apply=True)
        self.assertEqual(self.hoja.cell(CASH, 'F2')[0], '=F')

    def test_comparador(self):
        for title, (_, grid) in self.hoja.tabs.items():     # la hoja calcula; el Excel nuevo no
            for key, (formula, val) in list(grid.items()):
                grid[key] = (formula, val)
        self.assertTrue(compare(self.book, ID)['ok'])
        self.hoja.tabs[INFO][1][3, 0] = (None, 'distinto')
        self.hoja.tabs[CASH][1][2, _column('F')] = ('=F', '#ERROR!')
        tabs = compare(self.book, ID)['tabs']
        self.assertEqual(tabs[INFO]['different'], ['A3'])
        self.assertEqual(tabs[CASH]['errors'], ['F2'])
        del self.hoja.tabs['RESUMEN']
        self.assertEqual(compare(self.book, ID)['missing_tabs'], ['RESUMEN'])

    def test_id_y_columnas(self):
        self.assertEqual(sheet_id(f'https://docs.google.com/spreadsheets/d/{ID}/edit#gid=0'), ID)
        with self.assertRaises(ValueError):
            sheet_id('')
        self.assertEqual([_letters(_column(c)) for c in ('A', 'Z', 'AA', 'AZ')], ['A', 'Z', 'AA', 'AZ'])

    # --- el proceso completo ---
    def run_main(self, *destinos):
        inbox = self.dir / 'inbox'
        inbox.mkdir(exist_ok=True)
        (inbox / 'm.json').write_text(json.dumps(
            dict(chat_id='g', body=SAMPLE, timestamp=1_700_000_000)))
        (self.dir / 'source.json').write_text(json.dumps(dict(group='g', base='b')))
        env = {'POOLEDGE_EXCEL_INBOX': str(inbox), 'POOLEDGE_EXCEL_SOURCE': str(self.dir / 'source.json'),
               'POOLEDGE_EXCEL_REVIEW_FILE': str(self.dir / 'revision.json'),
               'POOLEDGE_SHEET_QUEUE': str(self.dir / 'cola' / 'hoja.sqlite3'), 'POOLEDGE_SHEET_ID': ''}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(sync_pooledge_excel, 'load_env'), \
                mock.patch.object(sync_pooledge_excel, 'read_group', return_value=[]), \
                mock.patch('sys.argv', ['x', '--env', 'x', '--apply', *destinos]), \
                contextlib.redirect_stdout(out):
            code = sync_pooledge_excel.main()
        return code, json.loads(out.getvalue()), list(inbox.glob('*.json'))

    def test_en_paralelo_llena_los_dos(self):
        code, out, left = self.run_main('--book', str(self.book), '--sheet', ID)
        self.assertEqual((code, out['added'], out['sheet']['added'], left), (0, 1, 1, []))
        code, out, _ = self.run_main('--book', str(self.book), '--sheet', ID)
        self.assertEqual((code, out['added'], out['sheet']['added'], self.hoja.writes), (0, 0, 0, 1))

    def test_hoja_caida_no_frena_el_excel_y_se_recupera(self):
        with mock.patch.object(sheets, '_request', side_effect=sheets.SheetsError('503')):
            code, out, _ = self.run_main('--book', str(self.book), '--sheet', ID)
        self.assertEqual((code, out['added'], out['sheet_error']), (1, 1, 'SheetsError'))
        code, out, _ = self.run_main('--book', str(self.book), '--sheet', ID)
        self.assertEqual((code, out['added'], out['sheet']['added']), (0, 0, 1))

    def test_solo_hoja_como_en_el_servidor(self):
        code, out, _ = self.run_main('--sheet', ID)
        self.assertEqual((code, out['added']), (0, 1))
        self.assertEqual(json.loads((self.dir / 'revision.json').read_text())['orders'][0]['status'], 'applied')


if __name__ == '__main__':
    unittest.main()
