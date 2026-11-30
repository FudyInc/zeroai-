"""Ayudas y enlaces del libro, sin cambiar datos ni fórmulas."""
from __future__ import annotations

import io
import posixpath
import re
from xml.etree import ElementTree as ET

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
Q = '{' + NS + '}'


def serialize(root, original):
    namespaces = dict(item for _, item in ET.iterparse(io.BytesIO(original), events=('start-ns',)))
    for prefix, uri in namespaces.items():
        if prefix != 'xml' and not re.fullmatch(r'ns\d+', prefix):
            ET.register_namespace(prefix, uri)
    text = ET.tostring(root, encoding='unicode')
    opening = text[:text.index('>')]
    missing = ''.join(' xmlns:' + p + '="' + u + '"' for p, u in namespaces.items()
                      if p and p != 'xml' and 'xmlns:' + p + '=' not in opening)
    text = text[:text.index('>')] + missing + text[text.index('>'):]
    return ('<?xml version="1.0" encoding="UTF-8"?>' + text).encode()


def improve_usability(content):
    """Return XLSX parts with real map links and explicit editable-field guidance."""
    content = dict(content)
    workbook = ET.fromstring(content['xl/workbook.xml'])
    relationships = ET.fromstring(content['xl/_rels/workbook.xml.rels'])
    targets = {r.get('Id'): r.get('Target') for r in relationships}
    paths = {}
    for sheet in workbook.find(Q + 'sheets'):
        target = targets[sheet.get('{' + REL + '}id')]
        paths[sheet.get('name')] = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
    strings = []
    if 'xl/sharedStrings.xml' in content:
        strings = [''.join(t.text or '' for t in s.iter(Q + 't')) for s in ET.fromstring(content['xl/sharedStrings.xml'])]
    rules = {
        'INFO PEDIDOS POOLEDGE': {
            'D2:D501': ('Retiro', 'Elige Sí o No con la flecha. Alt+flecha abajo abre la lista.'),
            'G2:G501': ('Entrega del pedido', 'Marca Sí cuando entregues el pedido. PLATAS y COBRANZA se actualizan solas.')},
        'PLATAS 2026': {'I2:I501': ('Comisión cobrada', 'Marca Sí solo al recibir la comisión y completa FECHA COBRO. No corresponde al abono del cliente.')}}
    navigation = {
        'PLATAS 2026': [('G1', "'INFO PEDIDOS POOLEDGE'!G1", 'Clic para cambiar ENTREGADO en INFO PEDIDOS POOLEDGE.')],
        'COBRANZA': [('F4', "'PLATAS 2026'!I1", 'Clic para cambiar COBRADO en PLATAS 2026.'),
                     ('G4', "'PLATAS 2026'!J1", 'Clic para registrar FECHA COBRO en PLATAS 2026.')]}
    for name, path in paths.items():
        if name not in rules and name not in navigation:
            continue
        original = content[path]
        root = ET.fromstring(original)
        for validation in root.findall('.//' + Q + 'dataValidation'):
            help_text = rules.get(name, {}).get(validation.get('sqref'))
            if help_text:
                validation.set('showDropDown', '0')  # OOXML 0 means the arrow is visible.
                validation.set('showInputMessage', '1')
                validation.set('showErrorMessage', '1')
                validation.set('errorStyle', 'stop')
                validation.set('promptTitle', help_text[0])
                validation.set('prompt', help_text[1])
                validation.set('errorTitle', 'Elige Sí o No')
                validation.set('error', 'Selecciona una opción de la lista: Sí o No.')
        links = root.find(Q + 'hyperlinks')
        if links is None:
            links = ET.Element(Q + 'hyperlinks')
            # hyperlinks follows validations and precedes print/page/drawing elements.
            following = {'printOptions','pageMargins','pageSetup','headerFooter','rowBreaks','colBreaks','customProperties','cellWatches','ignoredErrors','smartTags','drawing','legacyDrawing','legacyDrawingHF','picture','oleObjects','controls','webPublishItems','tableParts','extLst'}
            index = next((i for i, c in enumerate(root) if c.tag.removeprefix(Q) in following), len(root))
            root.insert(index, links)
        for ref, location, tip in navigation.get(name, []):
            link = next((x for x in links if x.get('ref') == ref), None)
            if link is None:
                link = ET.SubElement(links, Q + 'hyperlink', ref=ref)
            link.attrib.pop('{' + REL + '}id', None)
            link.set('location', location)
            link.set('tooltip', tip)
        if name == 'INFO PEDIDOS POOLEDGE':
            relpath = posixpath.dirname(path) + '/_rels/' + posixpath.basename(path) + '.rels'
            relroot = ET.fromstring(content[relpath]) if relpath in content else ET.Element('{' + PKG + '}Relationships')
            for cell in root.findall('.//' + Q + 'c'):
                if not re.fullmatch(r'E[2-9]\d*|E1\d+', cell.get('r', '')):
                    continue
                text = ''.join(t.text or '' for t in cell.iter(Q + 't'))
                if cell.get('t') == 's':
                    text = strings[int(cell.findtext(Q + 'v'))]
                match = re.search(r'https://maps\.[^\s<>]+', text)
                if not match:
                    continue
                ref = cell.get('r')
                link = next((x for x in links if x.get('ref') == ref), None)
                if link is not None:
                    continue  # Preserve a link entered by the operator.
                ids = {r.get('Id') for r in relroot}
                number = 1
                while 'rId' + str(number) in ids:
                    number += 1
                rid = 'rId' + str(number)
                ET.SubElement(relroot, '{' + PKG + '}Relationship', Id=rid, Type=REL + '/hyperlink', Target=match[0], TargetMode='External')
                ET.SubElement(links, Q + 'hyperlink', {'ref': ref, '{' + REL + '}id': rid, 'tooltip': 'Abrir ubicación en Google Maps. Para editar la dirección, pulsa F2.'})
            if len(relroot):
                if relpath in content:
                    content[relpath] = serialize(relroot, content[relpath])
                else:
                    template = ('<Relationships xmlns="' + PKG + '"/>').encode()
                    content[relpath] = serialize(relroot, template)
        if not len(links):
            root.remove(links)
        content[path] = serialize(root, original)
    return content
