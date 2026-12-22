"""Importación de presupuestos vendidos a XLSX, sin regenerar el libro existente."""
from __future__ import annotations

import hashlib
import io
import os
import re
import tempfile
import unicodedata
from datetime import date, datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from .config import POOLEDGE_COMMISSION_RATE
from .pooledge_excel_usability import improve_usability, serialize

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
Q = '{' + NS + '}'
ET.register_namespace('', NS)


def plain(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text) if unicodedata.category(c) != 'Mn').lower()


class PieceCountMismatch(ValueError):
    def __init__(self, pieces, total):
        super().__init__('total de piezas distinto al detalle')
        self.pieces = pieces
        self.total = total


def place(text):
    """Destino de despacho solo si parece un lugar; ante la duda, vacío."""
    text = text.strip()
    if (not text or len(text) > 40 or re.search(r'[\d$]', text) or not re.search(r'[^\W\d_]', text)
            or re.search(r'\b(?:iva|incluy\w*|incluid\w*|pagar|pagad\w*|gratis|costo\w*|aprox\w*|impuesto\w*|contra|entrega|convenir|coordinar|confirmar|pendiente\w*)\b', plain(text))):
        return ''
    return text



def transport_shipping(text: str) -> tuple[int, int, str] | None:
    """Despacho por empresa de transporte (Diego, 2026-12-15).

    El presupuesto trae «Pallets …: $X», «Traslado a empresa de transporte: $Y» y
    «Flete a <ciudad> …: $Z». Para el Excel, el despacho es solo el traslado; pallets y
    flete quedan como notas, fuera del total del Excel y de la comisión.
    Devuelve (despacho, montos en nota, nota) o None si el presupuesto no usa este formato.
    """
    def amounts(label):
        return [(m[1].strip(), int(m[2].replace('.', ''))) for m in re.finditer(
            r'^\s*(' + label + r')\s*:\s*\$\s*(\d+(?:\.\d{3})*)\s*$', text, re.M | re.I)]
    transfer = amounts(r'Traslado a (?:la )?empresa de transporte')
    if not transfer:
        return None
    pallets = amounts(r'Pallets?\b[^:\n]*')
    freight = amounts(r'Flete\b[^:\n]*')
    if len(transfer) != 1 or len(pallets) > 1 or len(freight) > 1:
        raise ValueError('Despacho por transporte: montos repetidos o ambiguos')
    if re.search(r'^\s*Despacho(?: a [^:\n]+)?\s*:\s*\$', text, re.M | re.I):
        raise ValueError('Despacho por transporte: el presupuesto trae además una línea de despacho')
    notes = [f'{label}: {clp(amount)} (fuera del total del Excel)' for label, amount in pallets]
    notes += [f'{label}: {clp(amount)} (lo cobra la empresa de transporte; fuera del total del Excel)'
              for label, amount in freight]
    return transfer[0][1], sum(a for _, a in pallets + freight), '\n'.join(notes)

def parse_sale(body: str, timestamp: int) -> dict | None:
    """Solo presupuestos completos. Condiciones de abono no son pago recibido."""
    text = re.sub(r'[*_~]', '', body)
    ident = re.search(r'\bPE-\d{6}-\d+\b', text)
    if not ident:
        return None
    def money(label, field):
        found = re.findall(r'^\s*' + label + r'\s*:\s*\$\s*([\d.]+)\s*(?:\([^\n]*\))?\s*$', text, re.M | re.I)
        values = {int(v.replace('.', '')) for v in found}
        if len(values) != 1:
            raise ValueError(f'{field}: monto ausente o ambiguo')
        return values.pop()
    if len(set(re.findall(r'\bPE-\d{6}-\d+\b', text))) != 1:
        raise ValueError('varios numeros de pedido')
    gross_products = money(r'(?:Subtotal productos|Total productos|Productos)', 'Productos')
    # La revisión comercial calcula el descuento sobre las líneas elegibles. Aquí
    # se concilia el importe confirmado, sin aplicarlo otra vez a todos los productos.
    discount_lines = re.findall(r'^\s*(Descuento\b[^\n]*)$', text, re.M | re.I)
    discount = 0
    if discount_lines:
        line = re.fullmatch(r'Descuento\s+\d+(?:[.,]\d+)?\s*%\s*:\s*-\$\s*(\d+(?:\.\d{3})*)\s*',
                            discount_lines[0], re.I)
        if len(discount_lines) != 1 or not line:
            raise ValueError('descuento ausente o ambiguo')
        discount = int(line[1].replace('.', ''))
    products = gross_products - discount
    pickup = bool(re.search(r'^Retiro en fábrica:\s*sin costo\s*$', text, re.M | re.I))
    transport = None if pickup else transport_shipping(text)
    if transport:
        shipping, freight, freight_note = transport
    else:
        shipping = 0 if pickup else money(r'Despacho(?: a [^:\n]+)?', 'Despacho')
        freight, freight_note = 0, ''
    if pickup and re.search(r'^Despacho(?: a [^:\n]+)?\s*:\s*\$', text, re.M | re.I):
        raise ValueError('El presupuesto incluye retiro y despacho')
    total = money('Total', 'Total')
    if products <= 0 or shipping < 0 or products + shipping + freight != total:
        raise ValueError('total inconsistente')
    customer = re.search(r'^Cliente\s*\n([^\n]+)\n([^\n]+)', text, re.M | re.I)
    if not customer:
        raise ValueError('cliente incompleto')
    lines = [line.strip() for line in text.splitlines()]
    items = []
    for index, line in enumerate(lines):
        if re.match(r'^\d+\s*[×x]', line):
            match = re.fullmatch(r'(\d+)\s*[×x]\s*(.+?)\s*[·•]\s*\$([\d.]+)\s*c/u\s*=\s*\$([\d.]+)', line)
            if not match:
                raise ValueError('Detalle: línea sin cantidad, precio unitario o subtotal válido')
            quantity, name, unit, subtotal = match.groups()
        elif re.match(r'^\d+\s+un\.', line):
            title = re.fullmatch(r'\d+\. (.+)', lines[index - 1]) if index else None
            match = re.fullmatch(r'(\d+) un\. [×x] \$([\d.]+) = \$([\d.]+)', line)
            if not title or not match:
                raise ValueError('Detalle: línea numerada incompleta')
            name, (quantity, unit, subtotal) = title[1], match.groups()
        else:
            continue
        qty, price, amount = (int(v.replace('.', '')) for v in (quantity, unit, subtotal))
        if qty <= 0 or qty * price != amount:
            raise ValueError('lineas incompletas o inconsistentes')
        items.append((qty, name, price, amount))
    if not items or sum(amount for _, _, _, amount in items) != gross_products:
        raise ValueError('subtotal de productos inconsistente')
    pieces = sum(qty for qty, _, _, _ in items)
    stated = re.findall(r'^\s*Total piezas\s*:[ \t]*(.*)$', text, re.M | re.I)
    if any(not n.strip().isdigit() or int(n) != pieces for n in stated):
        raise PieceCountMismatch(pieces, total)
    if re.search(r'^\s*Saldo contra entrega\s*:', text, re.M | re.I):
        if money('Saldo contra entrega', 'Saldo') + money('Abono(?: para confirmar)?', 'Abono') != total:
            raise ValueError('abono y saldo presupuestados no coinciden con el total')
    phone = re.sub(r'\D', '', customer[2])
    if not 8 <= len(phone) <= 15:
        raise ValueError('telefono invalido')
    delivery = re.search(r'^Entrega[ \t]*\n([^\n]+)', text, re.M | re.I)
    delivery_text = delivery[1].strip() if delivery else ''
    address = re.search(r'^(?:📍\s*|Dirección:\s*)([^\n]+)', text, re.M | re.I)
    address_text = address[1].strip() if address else ''
    if delivery_text.startswith(('📍', 'Dirección:', 'Ubicación:', 'https://')):
        delivery_text = ''
    elif delivery and not address:
        # El formato del motor coloca la dirección sin etiqueta después de la fecha.
        rest = text[delivery.end():].splitlines()
        if len(rest) >= 2 and rest[1].strip() and not rest[1].startswith(('Ubicación:', 'https://')):
            address_text = rest[1].strip()
    if delivery_text and not delivery_text.casefold().startswith(('despacho:', 'entrega:')):
        delivery_text = 'Entrega: ' + delivery_text
    link = re.search(r'https://(?:maps\.|(?:www\.)?google\.[^/\s]+/maps)[^\s]+', text)
    if link and link[0] not in address_text:
        address_text = '\n'.join(filter(None, (address_text, link[0])))
    color = re.search(r'^Color:\s*(.+)', text, re.M | re.I)
    # Etiquetas del bloque Detalle (color, piscina, ...) hasta el primer ítem.
    labelled = []
    in_detail = False
    for line in lines:
        if re.fullmatch(r'Detalle', line, re.I):
            in_detail = True
        elif in_detail:
            if re.match(r'^\d+(?:\.\s|\s*[×x]|\s+un\.)', line):
                break
            if re.match(r'^[^\W\d][^:\n]{0,40}:\s*\S', line):
                labelled.append(line)
    if color and color[0].strip() not in labelled:
        labelled.insert(0, color[0])
    requested = {int(v.replace('.', '')) for v in re.findall(
        r'^\s*Abono(?: para confirmar)?\s*:\s*\$\s*([\d.]+)\s*$', text, re.M | re.I)}
    destination = ''
    if not address_text and not pickup:
        found = (re.search(r'^\s*Despacho\s*:\s*\$\s*[\d.]+\s*\(([^)\n]+)\)\s*$', text, re.M | re.I)
                 or re.search(r'^\s*Despacho a ([^:\n]+):\s*\$', text, re.M | re.I))
        destination = place(found[1]) if found else ''
    # Fecha de venta = publicación del grupo; fecha de despacho no se inventa a partir del ID.
    from zoneinfo import ZoneInfo
    sold = datetime.fromtimestamp(timestamp, ZoneInfo('America/Santiago')).date()
    detail = [f'{qty} × {name} · {clp(price)} c/u = {clp(amount)}' for qty, name, price, amount in items]
    if discount:
        detail.append(discount_lines[0].strip())
    return {'id': ident[0], 'name': customer[1].strip(), 'phone': phone,
            'products': products, 'shipping': shipping, 'sold': sold,
            'pieces': pieces, 'detail': '\n'.join(detail),
            'notes': '\n'.join(v for v in (
                *labelled, delivery_text,
                f'Abono solicitado: {clp(next(iter(requested)))}' if len(requested) == 1 else '',
                f'Despacho a: {destination}' if destination else '', freight_note) if v),
            'address': address_text, **({'pickup': True} if pickup else {})}


def value(cell, strings):
    if cell is None:
        return ''
    if cell.get('t') == 'inlineStr':
        return ''.join(n.text or '' for n in cell.iter(Q+'t'))
    v = cell.find(Q+'v')
    if v is None or v.text is None:
        return ''
    return strings[int(v.text)] if cell.get('t') == 's' else v.text


def clp(amount):
    return f'${amount:,}'.replace(',', '.')


def invoice_notes(sale, deposit, existing='', previous=None):
    """Conserva notas operativas y sustituye las cifras del presupuesto anterior."""
    lines = existing.splitlines()
    if previous:
        for line in previous['notes'].splitlines():
            if line not in lines:
                continue
            # Toda línea que vino del presupuesto anterior se sustituye; las manuales se conservan.
            lines.remove(line)
    notes = list(dict.fromkeys(sale['notes'].splitlines() + lines))
    preserved = []
    for line in notes:
        if line == 'Abono y entrega: pendientes de confirmar':
            continue
        if re.fullmatch(r'(?:\d+ piezas · )?Total del pedido: \$[\d.]+ · Saldo contra entrega: \$[\d.]+', line):
            continue
        # Formato de los pedidos ya anotados a mano el 17 y el 20 de noviembre.
        if line.startswith('Abono recibido:'):
            line = re.sub(r' Saldo contra entrega: \$[\d.]+\. Total: \$[\d.]+\.$', '', line)
        if re.fullmatch(r'Detalle: \d+ bordes \+ \d+ esquinas = \d+ piezas[.;].*Entrega pendiente\.', line):
            line = 'Entrega pendiente.'
        if line and line not in preserved:
            preserved.append(line)
    total = sale['products'] + sale['shipping']
    pieces = f"{sale['pieces']} piezas · " if 'pieces' in sale else ''
    preserved.append(f'{pieces}Total del pedido: {clp(total)} · Saldo contra entrega: {clp(total - deposit)}')
    return '\n'.join(preserved)


EXPECTED_INFO = {'A':'NOMBRE','B':'TELEFONO','C':'FECHA DESPACHO','D':'RETIRO','E':'DIRECCIÓN DESPACHO','F':'DETALLES CLIENTES','G':'ENTREGADO','H':'PRECIO DESPACHO','I':'ABONO CLIENTE','J':'ID PEDIDO'}
EXPECTED_CASH = {'A':'ID PEDIDO','B':'FECHA','C':'CLIENTE','D':'DETALLE','E':'VENTA NETA','F':'COMISIÓN'}


def reconcile(info, cash, sales, previous=None):
    """Reglas únicas para Excel y Google Sheets: qué celdas cambia cada venta.

    `info` y `cash` son tablas con `numbers()`, `get(fila, col)`, `has_formula(fila, col)` y
    `put(fila, col, dato, formula=False)`. No se tocan pagos ni datos editados a mano.
    """
    for table, expected in ((info, EXPECTED_INFO), (cash, EXPECTED_CASH)):
        if any(table.get(1, col) != label for col, label in expected.items()):
            raise ValueError('encabezados cambiados; requiere revision')

    def index_rows(table, column):
        index = {}
        for number in table.numbers():
            key = table.get(number, column)
            if number > 1 and key:
                index.setdefault(key, []).append(number)
        return index

    def free(table, cols):
        numbers = set(table.numbers())
        for n in range(2, 502):
            if n in numbers and not any(table.get(n, c) for c in cols):
                return n
        raise ValueError('capacidad agotada o estructura no compatible')

    info_rows, cash_rows = index_rows(info, 'J'), index_rows(cash, 'A')
    count = duplicates = updated = 0
    issues = {}
    previous = previous or {}
    for sale in sales:
        sid = sale['id']
        if sid in info_rows or sid in cash_rows:
            if len(info_rows.get(sid, [])) != 1 or len(cash_rows.get(sid, [])) != 1:
                issues[sid] = 'El número de pedido debe aparecer una vez en INFO y una vez en PLATAS'
                continue
            i, c = info_rows[sid][0], cash_rows[sid][0]
            if info.get(i, 'B') != sale['phone'] or plain(info.get(i, 'A')).strip() != plain(sale['name']).strip():
                issues[sid] = 'El cliente del presupuesto difiere del registrado en la planilla'
                continue
            prior = previous.get(sid)
            if prior and bool(prior.get('pickup')) != bool(sale.get('pickup')):
                if info.get(i, 'D') != ('Sí' if sale.get('pickup') else 'No'):
                    issues[sid] = 'El presupuesto cambia entre retiro y despacho. Revisar el campo RETIRO en INFO.'
                    continue
            fields = [(cash, c, 'D', 'detail'), (cash, c, 'E', 'products'), (info, i, 'H', 'shipping')]
            # Dirección vacía en un presupuesto corregido conserva los datos de entrega.
            if sale['address']:
                fields.append((info, i, 'E', 'address'))
            edits = [(t, n, col, key) for t, n, col, key in fields if t.get(n, col) != str(sale[key])]
            notes_changed = prior and prior['notes'] != sale['notes']
            if not edits and not notes_changed:
                duplicates += 1
                continue
            if not prior or any(t.get(n, col) != str(prior[key]) or t.has_formula(n, col)
                                for t, n, col, key in edits):
                issues[sid] = 'Revisar los datos editados en la planilla antes de aplicar la corrección'
                continue
            try:
                deposit = int(info.get(i, 'I') or 0)
            except ValueError:
                deposit = -1
            if deposit < 0 or deposit > sale['products'] + sale['shipping']:
                issues[sid] = 'Revisar el abono registrado frente al nuevo total'
                continue
            notes = invoice_notes(sale, deposit, info.get(i, 'F'), prior)
            if not edits and info.get(i, 'F') == notes:
                duplicates += 1
                continue
            for t, n, col, key in edits:
                t.put(n, col, sale[key])
            info.put(i, 'F', notes)
            updated += 1
            continue
        if sid in previous:
            issues[sid] = 'El pedido previamente registrado ya no figura en la planilla'
            continue
        i, c = free(info, 'ABCDEFHIJ'), free(cash, 'ABDE')
        for col, data in {'A':sale['name'],'B':sale['phone'],'D':'Sí' if sale.get('pickup') else 'No','E':sale['address'],
                          'F':invoice_notes(sale, 0),'G':'No','H':sale['shipping'],'J':sid}.items():
            info.put(i, col, data)
        # I ABONO y C FECHA DESPACHO quedan vacíos: el presupuesto no confirma pago ni fecha exacta.
        serial = (sale['sold']-date(1899,12,30)).days
        for col, data in {'A':sid,'B':serial,'D':sale['detail'],'E':sale['products']}.items():
            cash.put(c, col, data)
        if not cash.has_formula(c, 'F'):
            cash.put(c, 'F', f'IF(A{c}="","",ROUND(E{c}*{POOLEDGE_COMMISSION_RATE},0))', True)
        info_rows[sid], cash_rows[sid] = [i], [c]
        count += 1
    return {'added': count, 'updated': updated, 'duplicates': duplicates,
            'conflicts': len(issues), 'issues': issues}


class _XmlTable:
    """Una pestaña del .xlsx vista como tabla para `reconcile`."""

    def __init__(self, root, strings):
        self.root, self.strings = root, strings
        self.rows = {int(r.get('r')): r for r in root.find(Q+'sheetData')}

    def numbers(self):
        return list(self.rows)

    def _cell(self, number, col):
        row = self.rows.get(number)
        return None if row is None else row.find(f"{Q}c[@r='{col}{number}']")

    def get(self, number, col):
        return value(self._cell(number, col), self.strings)

    def has_formula(self, number, col):
        cell = self._cell(number, col)
        return cell is not None and cell.find(Q+'f') is not None

    def put(self, number, col, data, formula=False):
        c = self._cell(number, col)
        if c is None:
            raise ValueError('estructura no compatible')
        for child in list(c):
            c.remove(child)
        c.attrib.pop('t', None)
        if formula:
            ET.SubElement(c,Q+'f').text = data
            ET.SubElement(c,Q+'v')
        elif isinstance(data,(int,float)):
            ET.SubElement(c,Q+'v').text = str(data)
        else:
            c.set('t','inlineStr')
            ET.SubElement(ET.SubElement(c,Q+'is'),Q+'t').text = str(data)


class _InfoXmlTable(_XmlTable):
    def put(self, number, col, data, formula=False):
        existed = bool(self.get(number, 'J'))
        super().put(number, col, data, formula)
        links = self.root.find(Q+'hyperlinks')
        if col == 'E' and existed and links is not None:
            # Una dirección corregida no puede conservar el enlace de la anterior.
            for link in list(links):
                if link.get('ref') == f'E{number}':
                    links.remove(link)


def update_book(path: Path, sales: list[dict], apply=False, *, previous=None) -> dict:
    """Preserva todas las pestañas y fórmulas; deduplica por ID. No modifica pagos."""
    if path.with_name('~$'+path.name).exists():
        return {'state': 'excel_open', 'added': 0}
    before = path.read_bytes()
    with ZipFile(io.BytesIO(before)) as z:
        entries = [(i, z.read(i.filename)) for i in z.infolist()]
    content = {i.filename: data for i, data in entries}
    wb = ET.fromstring(content['xl/workbook.xml'])
    relationships = ET.fromstring(content['xl/_rels/workbook.xml.rels'])
    targets = {r.get('Id'): r.get('Target') for r in relationships}
    paths = {}
    for s in wb.find(Q+'sheets'):
        target = targets[s.get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')]
        paths[s.get('name')] = target.lstrip('/') if target.startswith('/') else 'xl/'+target
    strings = []
    if 'xl/sharedStrings.xml' in content:
        strings = [''.join(n.text or '' for n in si.iter(Q+'t')) for si in ET.fromstring(content['xl/sharedStrings.xml'])]
    info_path, cash_path = (paths[t] for t in ('INFO PEDIDOS POOLEDGE','PLATAS 2026'))
    info, cash = (ET.fromstring(content[p]) for p in (info_path,cash_path))
    outcome = reconcile(_InfoXmlTable(info, strings), _XmlTable(cash, strings), sales, previous)
    count, updated = outcome['added'], outcome['updated']
    result = {'state': 'preview' if not apply else 'unchanged', **outcome}
    if not apply or not (count or updated):
        return result
    content[info_path] = serialize(info,content[info_path])
    content[cash_path] = serialize(cash,content[cash_path])
    calc = wb.find(Q+'calcPr')
    if calc is None: calc=ET.SubElement(wb,Q+'calcPr')
    calc.set('fullCalcOnLoad','1'); calc.set('forceFullCalc','1'); calc.set('calcMode','auto')
    content['xl/workbook.xml'] = serialize(wb,content['xl/workbook.xml'])
    content = improve_usability(content)
    backup = path.parent/'.pooledge-respaldos'
    backup.mkdir(mode=0o700,exist_ok=True)
    target = backup/('pedidos-'+hashlib.sha256(before).hexdigest()[:16]+'.xlsx')
    if not target.exists():
        with target.open('xb') as out: out.write(before)
        target.chmod(0o600)
    fd,tmp = tempfile.mkstemp(prefix='.pooledge-',suffix='.xlsx',dir=path.parent)
    os.close(fd)
    try:
        with ZipFile(tmp,'w') as z:
            for entry,_ in entries: z.writestr(entry,content[entry.filename])
            original_names = {entry.filename for entry, _ in entries}
            for name, data in content.items():
                if name not in original_names: z.writestr(name, data)
        if path.with_name('~$'+path.name).exists() or path.read_bytes()!=before:
            raise RuntimeError('libro abierto o modificado durante la importacion')
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)
    result['state']='updated'
    return result
