"""Pedidos de PoolEdge en Google Sheets, con las mismas reglas que el Excel.

La hoja es el libro de Excel convertido por Google («Guardar como Hojas de cálculo») y
compartido como Editor con la cuenta de servicio de `zero/sheets.py`. Aquí solo se leen y
escriben celdas: qué se escribe lo decide `pooledge_excel.reconcile`.
"""
from __future__ import annotations

import io
import re
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from . import sheets
from .pooledge_excel import Q, reconcile, value

INFO, CASH = 'INFO PEDIDOS POOLEDGE', 'PLATAS 2026'
_REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'


def sheet_id(text: str) -> str:
    """Acepta el ID o el enlace completo de la hoja."""
    found = re.search(r'/spreadsheets/d/([\w-]{20,})', text) or re.fullmatch(r'\s*([\w-]{20,})\s*', text)
    if not found:
        raise ValueError('ID de Google Sheets inválido')
    return found[1]


def _text(data: Any) -> str:
    """El mismo texto que entrega el .xlsx: enteros sin decimales, vacío como ''."""
    if data is None:
        return ''
    if isinstance(data, bool):
        return '1' if data else '0'
    if isinstance(data, float) and data.is_integer():
        data = int(data)
    return str(data)


def _column(col: str) -> int:
    number = 0
    for letter in col:
        number = number * 26 + ord(letter) - 64
    return number - 1


def _letters(index: int) -> str:
    out = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        out = chr(65 + rest) + out
    return out


def _at(rows: List[List[Any]], number: int, col: int) -> Any:
    row = rows[number - 1] if number <= len(rows) else []
    return row[col] if col < len(row) else None


def _read(spreadsheet: str, ranges: List[str], token: str, render: str) -> List[List[List[Any]]]:
    query = urllib.parse.urlencode([('ranges', r) for r in ranges] + [
        ('valueRenderOption', render), ('dateTimeRenderOption', 'SERIAL_NUMBER')])
    data = sheets._request('GET', f'{spreadsheet}/values:batchGet?{query}', token) or {}
    found = [r.get('values', []) for r in data.get('valueRanges', [])]
    if len(found) != len(ranges):
        raise sheets.SheetsError('respuesta incompleta de Google Sheets')
    return found


class _SheetTable:
    """Una pestaña de la hoja como tabla para `reconcile`; junta los cambios sin escribirlos."""

    def __init__(self, gid: int, size: int, values, formulas):
        self.gid, self.size, self.values, self.formulas = gid, size, values, formulas
        self.changes: Dict[tuple, Any] = {}
        self.copies: List[Dict[str, Any]] = []

    def numbers(self):
        return range(1, self.size + 1)

    def get(self, number, col):
        if (number, col) in self.changes:
            return _text(self.changes[number, col])
        return _text(_at(self.values, number, _column(col)))

    def has_formula(self, number, col):
        return str(_at(self.formulas, number, _column(col)) or '').startswith('=')

    def put(self, number, col, data, formula=False):
        if number > self.size:
            raise ValueError('estructura no compatible')
        if not formula:
            self.changes[number, col] = data
            return
        # Se copia la fórmula de otra fila: el texto depende del idioma de la hoja (, o ;).
        source = next((n for n in range(2, self.size + 1) if self.has_formula(n, col)), None)
        if source is None:
            raise ValueError(f'la columna {col} no tiene fórmula que copiar; requiere revision')
        self.copies.append({'copyPaste': {'source': self._range(source, col),
                                          'destination': self._range(number, col),
                                          'pasteType': 'PASTE_FORMULA'}})

    def _range(self, number, col):
        c = _column(col)
        return {'sheetId': self.gid, 'startRowIndex': number - 1, 'endRowIndex': number,
                'startColumnIndex': c, 'endColumnIndex': c + 1}

    def requests(self):
        out = []
        for (number, col), data in self.changes.items():
            # Siempre literal: un texto del cliente que empiece con «=» no se vuelve fórmula.
            kind = 'numberValue' if isinstance(data, (int, float)) else 'stringValue'
            cell = {'userEnteredValue': {kind: data}} if data != '' else {}
            out.append({'updateCells': {'range': self._range(number, col), 'fields': 'userEnteredValue',
                                        'rows': [{'values': [cell]}]}})
        return out + self.copies


def _tabs(spreadsheet: str, token: str) -> Dict[str, Dict[str, Any]]:
    meta = sheets._request('GET', f'{spreadsheet}?fields=sheets(properties)', token) or {}
    return {s['properties']['title']: s['properties'] for s in meta.get('sheets', [])}


def _token(token: Optional[str]) -> str:
    token = token or sheets.get_access_token()
    if not token:
        raise sheets.SheetsError('sin acceso a Google Sheets (revisar GOOGLE_SHEETS_KEY_PATH)')
    return token


def update_sheet(spreadsheet: str, sales: List[dict], apply=False, *, previous=None,
                 token: Optional[str] = None) -> dict:
    """Mismo contrato que `update_book`. Una sola escritura atómica por corrida."""
    if not sales:
        return {'state': 'unchanged' if apply else 'preview', 'added': 0, 'updated': 0,
                'duplicates': 0, 'conflicts': 0, 'issues': {}}
    token = _token(token)
    tabs = _tabs(spreadsheet, token)
    if INFO not in tabs or CASH not in tabs:
        raise ValueError('faltan pestañas; requiere revision')
    sizes = {t: tabs[t]['gridProperties']['rowCount'] for t in (INFO, CASH)}
    ranges = [f"'{t}'!A1:J{sizes[t]}" for t in (INFO, CASH)]
    before = _read(spreadsheet, ranges, token, 'UNFORMATTED_VALUE')
    formulas = _read(spreadsheet, ranges, token, 'FORMULA')
    info, cash = (_SheetTable(tabs[t]['sheetId'], sizes[t], before[i], formulas[i])
                  for i, t in enumerate((INFO, CASH)))
    outcome = reconcile(info, cash, sales, previous)
    result = {'state': 'unchanged' if apply else 'preview', **outcome}
    requests = info.requests() + cash.requests()
    if not apply or not requests:
        return result
    # Si alguien editó u ordenó la hoja mientras tanto, las filas ya no son las mismas.
    if _read(spreadsheet, ranges, token, 'UNFORMATTED_VALUE') != before:
        raise RuntimeError('hoja modificada durante la importacion')
    sheets._batch_update(spreadsheet, requests, token)
    result['state'] = 'updated'
    return result


# --- comparación Excel ↔ hoja ---------------------------------------------------------

def _book_cells(path: Path) -> Dict[str, Dict[str, tuple]]:
    """{pestaña: {celda: (texto, es_fórmula)}} con los valores que Excel dejó calculados."""
    with ZipFile(io.BytesIO(Path(path).read_bytes())) as z:
        wb = ET.fromstring(z.read('xl/workbook.xml'))
        targets = {r.get('Id'): r.get('Target') for r in ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))}
        strings = []
        if 'xl/sharedStrings.xml' in z.namelist():
            strings = [''.join(n.text or '' for n in si.iter(Q+'t'))
                       for si in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        out = {}
        for s in wb.find(Q+'sheets'):
            target = targets[s.get(_REL)]
            root = ET.fromstring(z.read(target.lstrip('/') if target.startswith('/') else 'xl/'+target))
            out[s.get('name')] = {
                c.get('r'): (value(c, strings), c.find(Q+'f') is not None, c.find(Q+'v') is not None
                             and c.find(Q+'v').text is not None or c.get('t') in ('inlineStr', 'str'))
                for c in root.iter(Q+'c')}
    return out


def _same(a: str, b: str) -> bool:
    if a.replace('\r\n', '\n').strip() == b.replace('\r\n', '\n').strip():
        return True
    try:
        return abs(float(a) - float(b)) < 1e-6
    except ValueError:
        return False


def compare(path: Path, spreadsheet: str, token: Optional[str] = None) -> Dict[str, Any]:
    """Diferencias celda por celda. Devuelve ubicaciones, nunca contenido (hay datos de clientes)."""
    token = _token(token)
    book, tabs = _book_cells(path), _tabs(spreadsheet, token)
    common = [t for t in book if t in tabs]
    quoted = ["'" + t.replace("'", "''") + "'" for t in common]
    values = _read(spreadsheet, quoted, token, 'UNFORMATTED_VALUE') if common else []
    report: Dict[str, Any] = {'missing_tabs': [t for t in book if t not in tabs], 'tabs': {}}
    for title, rows in zip(common, values):
        hoja = {f'{_letters(c)}{n}': _text(v) for n, row in enumerate(rows, 1)
                for c, v in enumerate(row) if _text(v)}
        different, errors, pending = [], [], 0
        for ref in book[title].keys() | hoja.keys():
            text, formula, calculated = book[title].get(ref, ('', False, True))
            other = hoja.get(ref, '')
            if other.startswith('#') and not text.startswith('#'):
                errors.append(ref)
            elif formula and not calculated:
                pending += 1          # Excel aún no recalcula: no hay con qué comparar
            elif not _same(text, other):
                different.append(ref)
        order = lambda ref: (int(re.sub(r'\D', '', ref)), ref)
        report['tabs'][title] = {'different': sorted(different, key=order),
                                 'errors': sorted(errors, key=order), 'not_calculated': pending}
    report['ok'] = not report['missing_tabs'] and not any(
        t['different'] or t['errors'] for t in report['tabs'].values())
    return report
