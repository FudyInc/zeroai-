import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from scripts.generar_pedidos_pooledge_excel import build
from scripts import sync_pooledge_excel
from scripts.sync_pooledge_excel import record, setup, synchronize
from zero.pooledge_excel import parse_sale
from tests.test_pooledge_excel import SAMPLE


class ExcelSyncTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.book = build(Path(tmp.name) / 'ventas.xlsx')
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        setup(self.db, 10)
        self.new = SAMPLE.replace('50 ×', '51 ×').replace('300.000', '306.000').replace(
            '400.000', '406.000').replace('390.000', '396.000')

    def add(self, text, stamp):
        record(self.db, dict(body=text, timestamp=stamp))
        self.db.commit()

    def sync(self):
        return synchronize(self.db, self.book, True)

    def test_open_book_then_correction_replay_and_comment(self):
        lock = self.book.with_name('~$' + self.book.name)
        lock.touch()
        self.add(SAMPLE, 100)
        self.assertEqual(self.sync()[0]['state'], 'excel_open')
        self.add(self.new, 200)
        lock.unlink()
        result, issues = self.sync()
        self.assertEqual((result['added'], issues), (1, {}))
        self.add(SAMPLE, 300)
        self.add('gracias por PE-131126-0001', 400)
        before = self.book.read_bytes()
        self.sync()
        self.assertEqual(self.book.read_bytes(), before)
        body, = self.db.execute('select body from orders').fetchone()
        self.assertEqual(json.loads(body)['products'], 306000)

    def test_new_valid_then_invalid_then_repair(self):
        self.add(SAMPLE, 100)
        self.add(self.new + '\nTotal piezas: 50', 200)
        result, issues = self.sync()
        self.assertEqual(result['added'], 1)
        self.assertIn('piezas', issues['PE-131126-0001'])
        self.add(self.new, 300)
        result, issues = self.sync()
        self.assertEqual((result['updated'], issues), (1, {}))

    def test_identity_collision_before_first_write(self):
        self.add(SAMPLE, 100)
        self.add(self.new.replace('1111', '3333'), 200)
        result, issues = self.sync()
        self.assertTrue(issues)
        self.assertEqual(result['added'], 0)

    def test_ambiguous_same_second(self):
        self.add(SAMPLE, 100)
        self.add(self.new, 100)
        result, issues = self.sync()
        self.assertTrue(issues)
        self.assertEqual(result['added'], 0)

    def test_report_distinguishes_applied_queued_and_review(self):
        self.add(SAMPLE, 100)
        result, _ = self.sync()
        self.assertEqual(result['orders'][0]['current']['total'], 400000)
        self.assertEqual(result['orders'][0]['status'], 'applied')
        lock = self.book.with_name('~$' + self.book.name)
        lock.touch()
        self.add(self.new, 200)
        result, _ = self.sync()
        order = result['orders'][0]
        self.assertEqual(order['status'], 'queued')
        self.assertEqual(order['pending']['pieces'], 51)
        self.assertEqual(order['current']['pieces'], 50)
        lock.unlink()
        result, _ = self.sync()
        self.assertEqual(result['orders'][0]['status'], 'applied')
        self.add(self.new + '\nTotal piezas: 50', 300)
        result, _ = self.sync()
        order = result['orders'][0]
        self.assertEqual(order['status'], 'review')
        self.assertEqual(order['current']['total'], 406000)
        self.assertEqual(order['history'][0]['pieces'], 51)
        self.assertIn('piezas', order['history'][0]['reason'])
        self.assertTrue(order['current']['at'])
        self.assertNotIn('phone', json.dumps(order))

    def old_parser(self):
        def parse(body, stamp):
            sale = parse_sale(body, stamp)
            return dict(sale, notes='Color: Gris\nDespacho: entre 25 y 30 de noviembre')
        return mock.patch.object(sync_pooledge_excel, 'parse_sale', parse)

    def info_notes(self):
        from zipfile import ZipFile
        from xml.etree import ElementTree as ET
        with ZipFile(self.book) as z:
            root = ET.fromstring(z.read('xl/worksheets/sheet2.xml'))
        cell = root.find('.//{*}c[@r="F2"]')
        return ''.join(t.text or '' for t in cell.findall('.//{*}t'))

    def test_reparsed_same_message_is_one_version_updated_once(self):
        with self.old_parser():
            self.add(SAMPLE, 100)
            self.assertEqual(self.sync()[0]['added'], 1)
        self.assertNotIn('Abono solicitado', self.info_notes())
        self.add(SAMPLE, 100)
        result, issues = self.sync()
        self.assertEqual((result['updated'], issues), (1, {}))
        self.assertIn('Abono solicitado: $10.000', self.info_notes())
        self.assertEqual(self.db.execute('select count(*) from revisions').fetchone()[0], 1)
        before = self.book.read_bytes()
        self.add(SAMPLE, 100)
        result, issues = self.sync()
        self.assertEqual((result['updated'], result['added'], issues), (0, 0, {}))
        self.assertEqual(self.book.read_bytes(), before)

    def test_old_row_without_raw_hash_is_adopted(self):
        with self.old_parser():
            self.add(SAMPLE, 100)
        self.db.execute('update revisions set raw_hash=NULL')
        self.add(SAMPLE, 100)
        self.assertEqual(self.db.execute('select count(*), count(raw_hash) from revisions').fetchone(), (1, 1))
        self.assertEqual(self.sync()[1], {})

    def test_distinct_messages_same_second_still_warn_after_hashing(self):
        self.add(SAMPLE, 100)
        self.add(self.new, 100)
        self.add(SAMPLE, 100)
        self.assertEqual(self.db.execute('select count(*) from revisions').fetchone()[0], 2)
        self.assertIn('misma hora', self.sync()[1]['PE-131126-0001'])

    def test_old_unhashed_row_of_different_quote_is_not_adopted(self):
        self.add(SAMPLE, 100)
        self.db.execute('update revisions set raw_hash=NULL')
        self.add(self.new, 100)
        self.assertEqual(self.db.execute('select count(*) from revisions').fetchone()[0], 2)
        self.assertIn('misma hora', self.sync()[1]['PE-131126-0001'])

    def test_resent_body_later_keeps_row_stable(self):
        day = 3 * 86400
        self.add(SAMPLE, 1794860000)
        first = self.db.execute('select * from revisions').fetchall()
        for _ in range(3):
            self.add(SAMPLE, 1794860000 + day)
            self.assertEqual(self.db.execute('select * from revisions').fetchall(), first)
        before = self.db.total_changes
        self.add(SAMPLE, 1794860000 + day)
        self.assertEqual(self.db.total_changes, before)

    def test_applied_stamp_survives_reparse_and_blocks_older_version(self):
        self.add(SAMPLE, 100)
        self.sync()
        self.add(self.new, 200)
        self.sync()
        self.assertEqual(self.db.execute('select stamp from applied_versions').fetchone()[0], 200)
        with self.old_parser():
            self.add(self.new + '\nTotal piezas: 50', 300)
            self.add(self.new, 200)
        self.add(self.new, 200)
        self.sync()
        body, = self.db.execute('select body from orders').fetchone()
        self.assertEqual(json.loads(body)['products'], 306000)
        self.assertEqual(self.db.execute('select stamp from applied_versions').fetchone()[0], 200)

