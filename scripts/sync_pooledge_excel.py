#!/usr/bin/env python3
"""Sincroniza presupuestos del grupo Vendidos Diego con su libro privado.

Destinos: el Excel (`--book`), Google Sheets (`--sheet` o POOLEDGE_SHEET_ID) o ambos en
paralelo. Cada uno lleva su propio registro; si la hoja falla, el Excel sigue igual."""
import argparse
from contextlib import closing
from datetime import date, datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time
import urllib.parse
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zero._env import load_env
from zero.pooledge_excel import PieceCountMismatch, parse_sale, update_book
from zero.pooledge_hoja import sheet_id, update_sheet

STATE = Path.home() / '.local/state/pooledge-excel'
ORDER = re.compile(r'\bPE-\d{6}-\d+\b')


def read_group(source=None):
    secret = os.environ.get('WHATSAPP_WEB_BRIDGE_TOKEN', '')
    if len(secret) < 32:
        raise ValueError('Puente sin autenticación')
    bases = {os.environ.get('WHATSAPP_WEB_BRIDGE_URL', 'http://127.0.0.1:8810').rstrip('/')}
    bases.update('http://127.0.0.1:' + str(port) for port in
                 json.loads(os.environ.get('WHATSAPP_WEB_CLIENT_PORTS', '{}')).values())

    def read(base, path):
        if not re.fullmatch(r'http://(?:127\.0\.0\.1|localhost):\d+', base):
            raise ValueError('Puente no local')
        request = urllib.request.Request(base + path, headers={'Authorization': 'Bearer ' + secret})
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.load(response)

    if source:
        base, group = source['base'], source['group']
        if base not in bases or not re.fullmatch(r'[0-9][0-9-]{7,39}@g\.us', group):
            raise ValueError('Configuración de grupo inválida')
    else:
        groups = [(base, chat['id']) for base in sorted(bases) for chat in read(base, '/chats')['chats']
                  if chat.get('isGroup') and chat.get('name', '').strip().casefold() == 'vendidos diego']
        if len(groups) != 1:
            raise ValueError('Grupo ausente o ambiguo')
        base, group = groups[0]
    return read(base, '/chats/' + urllib.parse.quote(group, safe='') + '/messages?limit=100')['messages']


def setup(conn, now):
    conn.execute('CREATE TABLE IF NOT EXISTS orders (id TEXT PRIMARY KEY, body TEXT NOT NULL)')
    conn.execute('''CREATE TABLE IF NOT EXISTS revisions (
        pe TEXT NOT NULL, fingerprint TEXT NOT NULL, stamp INTEGER NOT NULL,
        body TEXT, reason TEXT, PRIMARY KEY(pe,fingerprint))''')
    conn.execute('CREATE TABLE IF NOT EXISTS legacy (pe TEXT PRIMARY KEY, cutoff INTEGER NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS applied_versions (pe TEXT PRIMARY KEY, fingerprint TEXT NOT NULL)')
    if 'applied_at' not in {row[1] for row in conn.execute('PRAGMA table_info(applied_versions)')}:
        conn.execute('ALTER TABLE applied_versions ADD COLUMN applied_at TEXT')
    if 'stamp' not in {row[1] for row in conn.execute('PRAGMA table_info(applied_versions)')}:
        conn.execute('ALTER TABLE applied_versions ADD COLUMN stamp INTEGER')
    if 'raw_hash' not in {row[1] for row in conn.execute('PRAGMA table_info(revisions)')}:
        conn.execute('ALTER TABLE revisions ADD COLUMN raw_hash TEXT')
    conn.execute('''UPDATE applied_versions SET stamp=COALESCE((SELECT r.stamp FROM revisions r
                    WHERE r.pe=applied_versions.pe AND r.fingerprint=applied_versions.fingerprint),0)
                    WHERE stamp IS NULL''')
    conn.execute('''CREATE TABLE IF NOT EXISTS rejected_amounts (
        pe TEXT NOT NULL, fingerprint TEXT NOT NULL, pieces INTEGER NOT NULL, total INTEGER NOT NULL,
        PRIMARY KEY(pe,fingerprint))''')
    # Solo los pedidos del importador antiguo carecen de una versión fechada.
    conn.execute('''INSERT OR IGNORE INTO legacy SELECT id, ? FROM orders
                    WHERE NOT EXISTS (SELECT 1 FROM revisions WHERE pe=orders.id)''', (now,))


def record(conn, message):
    body = message.get('body', '')
    match = ORDER.search(body)
    if not match or not re.search(r'^(?:[ *~_]*(?:N[°ºo]\.?\s*PE-|Cliente\s*$|Detalle\s*$|Totales\s*$|Productos\s*:|Total\s*:)|\s*\d+\s*[×x]\s+)', body, re.M | re.I):
        return
    stamp = int(message['timestamp'])
    if stamp <= 0:
        raise ValueError('Mensaje sin fecha')
    amounts = None
    raw_hash = hashlib.sha256(body.encode()).hexdigest()
    columns = 'fingerprint,stamp,body,reason,raw_hash'
    known = conn.execute(f'SELECT {columns} FROM revisions WHERE pe=? AND raw_hash=?',
                         (match[0], raw_hash)).fetchone()
    if known:
        # Reenviado después: conserva hora y payload del mensaje original; si llega uno más antiguo, lo sustituye.
        stamp = min(stamp, known[1])
    sale = None
    try:
        sale = parse_sale(body, stamp)
        if not sale:
            return
        sale['sold'] = sale['sold'].isoformat()
        payload = json.dumps(sale, ensure_ascii=False)
        # Reenviar un presupuesto anterior no lo vuelve vigente.
        canonical = json.dumps({k: v for k, v in sale.items() if k != 'sold'}, sort_keys=True)
        reason = None
    except ValueError as exc:
        payload, canonical, reason = None, body.strip(), str(exc)
        if isinstance(exc, PieceCountMismatch):
            amounts = exc.pieces, exc.total
    fingerprint = hashlib.sha256(canonical.encode()).hexdigest()
    # El mismo mensaje re-parseado con otro parser cambia de huella pero no de hora.
    if not known:
        # Filas anteriores a raw_hash: misma hora y mismo presupuesto = mismo mensaje.
        def same_quote(row):
            if row[0] == fingerprint:
                return True
            if not (row[2] and sale):
                return False
            saved = json.loads(row[2])
            return all(saved.get(k) == sale.get(k) for k in ('id', 'products', 'shipping', 'detail', 'phone'))
        old = [row for row in conn.execute(
            f'SELECT {columns} FROM revisions WHERE pe=? AND stamp=? AND raw_hash IS NULL',
            (match[0], stamp)) if same_quote(row)]
        known = next((row for row in old if row[0] == fingerprint), old[0] if len(old) == 1 else None)
    if known:
        if known == (fingerprint, stamp, payload, reason, raw_hash):
            return
        conn.execute('DELETE FROM revisions WHERE pe=? AND fingerprint=?', (match[0], known[0]))
        conn.execute('DELETE FROM rejected_amounts WHERE pe=? AND fingerprint=?', (match[0], known[0]))
    conn.execute('''INSERT INTO revisions (pe,fingerprint,stamp,body,reason,raw_hash) VALUES (?,?,?,?,?,?)
                    ON CONFLICT(pe,fingerprint) DO UPDATE SET stamp=excluded.stamp, body=excluded.body
                    WHERE excluded.stamp < revisions.stamp''',
                 (match[0], fingerprint, stamp, payload, reason, raw_hash))
    if amounts:
        conn.execute('INSERT OR IGNORE INTO rejected_amounts VALUES (?,?,?,?)',
                     (match[0], fingerprint, *amounts))


def unpack(body):
    sale = json.loads(body)
    sale['sold'] = date.fromisoformat(sale['sold'])
    return sale


def synchronize(conn, book, apply, update=None):
    applied = {pe: unpack(body) for pe, body in conn.execute('SELECT id,body FROM orders')}
    legacy = dict(conn.execute('SELECT pe,cutoff FROM legacy'))
    versions = dict(conn.execute('SELECT pe,fingerprint FROM applied_versions'))
    applied_stamps = dict(conn.execute('SELECT pe,stamp FROM applied_versions'))
    applied_at = dict(conn.execute('SELECT pe,applied_at FROM applied_versions'))
    received_at = {}
    issues, desired, selected, selected_stamp = {}, {}, {}, {}
    for pe, in conn.execute('SELECT DISTINCT pe FROM revisions'):
        history = conn.execute(
            'SELECT stamp,body,reason,fingerprint FROM revisions WHERE pe=? ORDER BY stamp', (pe,)
        ).fetchall()
        applied_stamp = applied_stamps.get(pe) or 0
        newest = history[-1][0]
        if len(history) > 1 and history[-2][0] == newest:
            issues[pe] = 'Dos versiones distintas tienen la misma hora. Revisar cuál está vigente.'
            history = [row for row in history if row[0] < newest]
        elif history[-1][2]:
            issues[pe] = history[-1][2]
        valid = [row for row in history if row[1]]
        if not valid:
            continue
        phones = {json.loads(row[1])['phone'] for row in valid}
        if pe in applied:
            phones.add(applied[pe]['phone'])
        if len(phones) > 1:
            issues[pe] = 'El mismo número de pedido aparece con teléfonos distintos. Revisar el cliente.'
            continue
        stamp, body, _, fingerprint = valid[-1]
        if stamp < applied_stamp or sum(row[0] == stamp for row in history) > 1 or versions.get(pe) == fingerprint:
            continue
        sale = unpack(body)
        if pe in legacy and stamp <= legacy[pe]:
            # Mantener el registro manual previo, incluidas las notas de pago.
            prior = applied[pe]
            def detail_lines(value):
                lines = value.splitlines()
                if ' · ' not in prior['detail']:
                    return [line.split(' · ', 1)[0] for line in lines]
                return lines
            if any(sale[k] != prior[k] for k in ('products', 'shipping', 'phone')) or (
                    detail_lines(sale['detail']) != detail_lines(prior['detail'])):
                issues.setdefault(pe, 'El presupuesto histórico difiere del registro previo. Revisar la versión vigente.')
            continue
        sale['sold'] = applied[pe]['sold'] if pe in applied else unpack(valid[0][1])['sold']
        desired[pe] = sale
        selected[pe] = fingerprint
        selected_stamp[pe] = stamp
        received_at[pe] = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
    result = (update or update_book)(book, list(desired.values()), apply=apply, previous=applied)
    conflicts = result.get('issues', {})
    issues.update(conflicts)
    if apply and result['state'] != 'excel_open':
        now = datetime.now(timezone.utc).isoformat()
        for pe, sale in desired.items():
            if pe not in conflicts:
                conn.execute('INSERT OR REPLACE INTO applied_versions VALUES (?,?,?,?)',
                             (pe, selected[pe], now, selected_stamp[pe]))
                applied[pe], applied_at[pe] = sale, now
                conn.execute('INSERT OR REPLACE INTO orders VALUES (?,?)',
                             (pe, json.dumps(dict(sale, sold=sale['sold'].isoformat()), ensure_ascii=False)))
        conn.commit()
    if apply:
        pending = desired if result['state'] == 'excel_open' else {}
        result['orders'] = order_report(conn, applied, applied_at, pending, received_at, issues)
    return result, issues


def snapshot(sale, at):
    quantities = re.findall(r'^\s*(\d+)\s*×', sale['detail'], re.M)
    items = sale.get('pieces', sum(map(int, quantities)) or None)
    return dict(at=at, pieces=items, total=sale['products'] + sale['shipping'])


def order_report(conn, applied, applied_at, pending, received_at, issues):
    revisions = {}
    for pe, stamp, body, reason, pieces, total in conn.execute('''
        SELECT r.pe,r.stamp,r.body,r.reason,a.pieces,a.total
        FROM revisions r LEFT JOIN rejected_amounts a USING (pe,fingerprint)
        ORDER BY r.stamp DESC,r.fingerprint
    '''):
        at = datetime.fromtimestamp(stamp, timezone.utc).isoformat()
        data = snapshot(json.loads(body), at) if body else dict(at=at, pieces=pieces, total=total)
        revisions.setdefault(pe, []).append(dict(data, reason=reason))
    orders = []
    for pe in sorted(applied.keys() | pending.keys() | issues.keys()):
        orders.append(dict(
            order_id=pe,
            status='review' if pe in issues else 'queued' if pe in pending else 'applied',
            current=snapshot(applied[pe], applied_at.get(pe)) if pe in applied else None,
            pending=snapshot(pending[pe], received_at[pe]) if pe in pending else None,
            reason=issues.get(pe),
            history=revisions.get(pe, []),
        ))
    return orders


def save_report(path, issues, orders):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    report = {'updated_at': datetime.now(timezone.utc).isoformat(),
              'issues': [dict(order_id=pe, reason=reason) for pe, reason in sorted(issues.items())],
              'orders': orders}
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as out:
        json.dump(report, out, ensure_ascii=False)
    os.replace(out.name, path)


def collect(conn, cached, captured, source):
    with conn:
        setup(conn, int(time.time()))
        for message in cached:
            record(conn, message)
        for message in captured:
            if not source or message.get('chat_id') != source['group']:
                raise ValueError('Grupo de captura inesperado')
            record(conn, message)


def open_queue(conn, queue, apply):
    """Con --apply la conexión ya es la cola real; sin él se trabaja sobre una copia en memoria."""
    if apply:
        queue.chmod(0o600)
    elif queue.exists():
        with closing(sqlite3.connect(queue.resolve().as_uri() + '?mode=ro', uri=True)) as source:
            source.backup(conn)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env', required=True)
    parser.add_argument('--book', type=Path)
    parser.add_argument('--sheet', help='ID o enlace de Google Sheets (por defecto POOLEDGE_SHEET_ID)')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    load_env(args.env)
    target = args.sheet or os.environ.get('POOLEDGE_SHEET_ID', '').strip()
    if not args.book and not target:
        parser.error('falta un destino: --book o --sheet')
    inbox = Path(os.environ.get('POOLEDGE_EXCEL_INBOX', STATE / 'inbox'))
    report = Path(os.environ.get('POOLEDGE_EXCEL_REVIEW_FILE', STATE / 'revision.json'))
    sheet_queue = Path(os.environ.get('POOLEDGE_SHEET_QUEUE', STATE / 'hoja.sqlite3'))
    source_file = Path(os.environ.get('POOLEDGE_EXCEL_SOURCE', STATE / 'source.json'))
    # Un solo proceso a la vez: los dos destinos comparten la bandeja de capturas.
    lock_file = str(args.book) + '.sync.lock' if args.book else str(sheet_queue) + '.lock'
    if not args.apply:
        return import_sales(args, target, inbox, report, sheet_queue, source_file)
    Path(lock_file).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(lock_file, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return import_sales(args, target, inbox, report, sheet_queue, source_file)


def import_sales(args, target, inbox, report, sheet_queue, source_file):
    source = json.loads(source_file.read_text()) if source_file.exists() else None
    try:
        cached, poll_error = read_group(source), None
    except (OSError, ValueError, KeyError) as exc:
        cached, poll_error = [], type(exc).__name__
    files = sorted(inbox.glob('*.json'))
    captured = [json.loads(path.read_text()) for path in files]
    result, issues, sheet_error = {}, {}, None

    def run(queue, destination, update=None):
        if args.apply:
            queue.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with closing(sqlite3.connect(queue if args.apply else ':memory:')) as conn:
            open_queue(conn, queue, args.apply)
            collect(conn, cached, captured, source)
            yield
            yield synchronize(conn, destination, args.apply, update)

    # Primero todos guardan lo recibido; recién entonces se vacía la bandeja.
    book_run = run(args.book.parent / '.pooledge-pendientes.sqlite3', args.book) if args.book else None
    if book_run:
        next(book_run)
    sheet_run = None
    if target:
        try:
            sheet_run = run(sheet_queue, sheet_id(target), update_sheet)
            next(sheet_run)
        except Exception as exc:
            if not args.book:
                raise
            sheet_run, sheet_error = None, type(exc).__name__
    if args.apply and not sheet_error:
        for path in files:
            path.unlink(missing_ok=True)
    if book_run:
        result, issues = next(book_run)
        book_run.close()
        if args.apply:
            save_report(report, issues, result['orders'])
    sheet = None
    if sheet_run:
        try:
            sheet, sheet_issues = next(sheet_run)
            if not args.book:
                result, issues = sheet, sheet_issues
                if args.apply:
                    save_report(report, issues, result['orders'])
        except Exception as exc:
            if not args.book:
                raise
            sheet_error = type(exc).__name__
        finally:
            sheet_run.close()
    summary = dict(result, cached=len(cached), captured=len(files),
                   poll_error=poll_error, needs_review=len(issues))
    if args.book and target:
        summary['sheet'] = {k: v for k, v in (sheet or {}).items() if k not in ('issues', 'orders')}
        summary['sheet_error'] = sheet_error
    print(json.dumps({k: v for k, v in summary.items() if k not in ('issues', 'orders')}))
    return int(bool(poll_error or sheet_error))   # la unit falla y avisa; el Excel ya quedó al día


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(json.dumps({'state': 'failed', 'error_type': type(exc).__name__}))
        raise SystemExit(1)
