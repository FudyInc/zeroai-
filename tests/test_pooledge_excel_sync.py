import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.generar_pedidos_pooledge_excel import build
from scripts.sync_pooledge_excel import record, setup, synchronize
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
