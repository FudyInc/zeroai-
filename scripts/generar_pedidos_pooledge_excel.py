#!/usr/bin/env python3
"""Convierte una planilla vacía en un libro de ventas y cobranza para PoolEdge.

Usa solo la biblioteca estándar para no depender de una instalación de Excel ni
agregar paquetes. Las fórmulas se recalculan al abrir el archivo en Excel o Calc.
"""
from __future__ import annotations

import html
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


MAX_ROW = 501  # encabezado + 500 pedidos
RATE = 0.10   # POOLEDGE_COMMISSION_RATE en zero/config.py
OUT = Path(__file__).resolve().parents[1] / "entregables" / "PEDIDOS POOLEDGE Y VENTAS.xlsx"

SHEETS = [
    "INICIO", "INFO PEDIDOS POOLEDGE", "PLATAS 2026", "RESUMEN", "COBRANZA", "PRECIOS PRODUCTOS"
]

HEADERS = {
    "INFO PEDIDOS POOLEDGE": ["NOMBRE", "TELEFONO", "FECHA DESPACHO", "RETIRO", "DIRECCIÓN DESPACHO",
                              "DETALLES CLIENTES", "ENTREGADO", "PRECIO DESPACHO", "ABONO CLIENTE", "ID PEDIDO"],
    "PLATAS 2026": ["ID PEDIDO", "FECHA", "CLIENTE", "DETALLE", "VENTA NETA", "COMISIÓN", "ENTREGADO",
                    "ESTADO", "COBRADO", "FECHA COBRO"],
    "PRECIOS PRODUCTOS": ["PRODUCTO", "PRECIO UNITARIO (CLP)", "VIGENTE DESDE", "OBSERVACIÓN"],
}

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def x(value: object) -> str:
    return html.escape(str(value), quote=True)


def col_name(index: int) -> str:
    out = ""
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(65 + rem) + out
    return out


def cell(ref: str, value: object = "", style: int = 0, formula: str | None = None) -> str:
    if formula is not None:
        return f'<c r="{ref}" s="{style}"><f>{x(formula)}</f><v></v></c>'
    if isinstance(value, (int, float)):
        return f'<c r="{ref}" s="{style}"><v>{value}</v></c>'
    if value == "":
        return f'<c r="{ref}" s="{style}"/>'
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t>{x(value)}</t></is></c>'


def row_xml(number: int, cells: list[str], height: int | None = None) -> str:
    ht = f' ht="{height}" customHeight="1"' if height else ""
    return f'<row r="{number}"{ht}>' + "".join(cells) + "</row>"


def sheet_xml(name: str, rows: list[str], last_col: str, widths: list[int],
              *, freeze: str | None = "A2", auto_filter: str | None = None,
              validations: str = "") -> str:
    cols = "<cols>" + "".join(
        f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'
        for i, width in enumerate(widths, 1)
    ) + "</cols>"
    pane = ""
    if freeze:
        pane = f'<pane ySplit="1" topLeftCell="{freeze}" activePane="bottomLeft" state="frozen"/>'
    filt = f'<autoFilter ref="{auto_filter}"/>' if auto_filter else ""
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<worksheet xmlns="{NS}"><dimension ref="A1:{last_col}{MAX_ROW if name in HEADERS else max(1, len(rows))}"/>'
            f'<sheetViews><sheetView showGridLines="0" tabSelected="0" workbookViewId="0">{pane}</sheetView></sheetViews>'
            f'<sheetFormatPr defaultRowHeight="20"/>{cols}<sheetData>{"".join(rows)}</sheetData>{filt}{validations}</worksheet>')


def workbook_sheets() -> list[str]:
    all_sheets: list[str] = []

    rows = [row_xml(1, [cell("A1", "PEDIDOS POOLEDGE Y VENTAS", 1)], 38),
            row_xml(2, [cell("A2", "Control de pedidos, ventas netas y comisión", 2)]),
            row_xml(4, [cell("A4", "PARA EMPEZAR", 3)]),
            row_xml(5, [cell("A5", "1. Registra el pedido y su cliente en INFO PEDIDOS POOLEDGE. Asigna un ID único PE-0001, PE-0002…")]),
            row_xml(6, [cell("A6", "2. En PLATAS 2026 agrega una fila con ID, fecha, detalle y venta neta de productos. No incluyas despacho ni IVA.")]),
            row_xml(7, [cell("A7", "3. Marca ENTREGADO en la ficha del pedido cuando corresponda. Marca COBRADO y registra FECHA COBRO al recibir la comisión.")]),
            row_xml(8, [cell("A8", "4. RESUMEN y COBRANZA se calculan desde PLATAS 2026. Las columnas CLIENTE, COMISIÓN, ENTREGADO y ESTADO son automáticas.")]),
            row_xml(10, [cell("A10", "REGLAS", 3)]),
            row_xml(11, [cell("A11", "Comisión de referencia: 10% sobre VENTA NETA (configuración actual del repositorio).")]),
            row_xml(12, [cell("A12", "No hay IVA en el libro. No inventes ni ingreses precios de producto sin confirmarlos en el catálogo vigente.")]),
            row_xml(13, [cell("A13", "El libro no contiene pedidos previos ni catálogo de precios. Empieza agregando solo información confirmada.")]),
            row_xml(15, [cell("A15", "CAPACIDAD", 3)]),
            row_xml(16, [cell("A16", "Hay espacio preparado para 500 pedidos. Si necesitas más filas, copia las fórmulas de las columnas calculadas antes de continuar.")])]
    all_sheets.append(sheet_xml("INICIO", rows, "A", [130]))

    info = HEADERS["INFO PEDIDOS POOLEDGE"]
    rows = [row_xml(1, [cell(f"{col_name(i)}1", h, 4) for i, h in enumerate(info, 1)], 34)]
    for r in range(2, MAX_ROW + 1):
        cells = [cell(f"A{r}", style=5), cell(f"B{r}", style=5), cell(f"C{r}", style=7),
                 cell(f"D{r}", style=5), cell(f"E{r}", style=5), cell(f"F{r}", style=5),
                 cell(f"G{r}", "No", 5), cell(f"H{r}", style=6), cell(f"I{r}", style=6), cell(f"J{r}", style=5)]
        rows.append(row_xml(r, cells))
    validation = ('<dataValidations count="2">'
                  '<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="D2:D501"><formula1>"Sí,No"</formula1></dataValidation>'
                  '<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="G2:G501"><formula1>"Sí,No"</formula1></dataValidation>'
                  '</dataValidations>')
    all_sheets.append(sheet_xml("INFO PEDIDOS POOLEDGE", rows, "J", [24, 18, 18, 12, 36, 42, 14, 19, 18, 16],
                                auto_filter="A1:J501", validations=validation))

    headers = HEADERS["PLATAS 2026"]
    rows = [row_xml(1, [cell(f"{col_name(i)}1", h, 4) for i, h in enumerate(headers, 1)], 34)]
    for r in range(2, MAX_ROW + 1):
        rows.append(row_xml(r, [cell(f"A{r}", style=5), cell(f"B{r}", style=7),
                                cell(f"C{r}", style=8, formula=f'IF(A{r}="","",IFERROR(INDEX(\'INFO PEDIDOS POOLEDGE\'!$A$2:$A$501,MATCH(A{r},\'INFO PEDIDOS POOLEDGE\'!$J$2:$J$501,0)),"ID no existe"))'),
                                cell(f"D{r}", style=5), cell(f"E{r}", style=6),
                                cell(f"F{r}", style=9, formula=f'IF(A{r}="","",ROUND(E{r}*{RATE},0))'),
                                cell(f"G{r}", style=8, formula=f'IF(A{r}="","",IFERROR(INDEX(\'INFO PEDIDOS POOLEDGE\'!$G$2:$G$501,MATCH(A{r},\'INFO PEDIDOS POOLEDGE\'!$J$2:$J$501,0)),"No"))'),
                                cell(f"H{r}", style=8, formula=f'IF(A{r}="","",IF(I{r}="Sí","Cobrada",IF(G{r}="Sí","Por cobrar","Futura")))'),
                                cell(f"I{r}", "No", 5), cell(f"J{r}", style=7)]))
    validation = ('<dataValidations count="1"><dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="I2:I501">'
                  '<formula1>"Sí,No"</formula1></dataValidation></dataValidations>')
    all_sheets.append(sheet_xml("PLATAS 2026", rows, "J", [16, 16, 24, 40, 19, 17, 14, 18, 14, 18],
                                auto_filter="A1:J501", validations=validation))

    rows = [row_xml(1, [cell("B1", "Resumen 2026", 1)]),
            row_xml(2, [cell("B2", "Año de análisis", 3), cell("C2", 2026, 5)]),
            row_xml(4, [cell("B4", "COMISIÓN COBRADA", 3), cell("C4", "COMISIÓN POR COBRAR", 3),
                        cell("D4", "COMISIÓN FUTURA", 3), cell("E4", "VENTA NETA TOTAL", 3), cell("F4", "PEDIDOS", 3)]),
            row_xml(5, [cell("B5", style=10, formula='SUMIF(\'PLATAS 2026\'!$H$2:$H$501,"Cobrada",\'PLATAS 2026\'!$F$2:$F$501)'),
                        cell("C5", style=10, formula='SUMIF(\'PLATAS 2026\'!$H$2:$H$501,"Por cobrar",\'PLATAS 2026\'!$F$2:$F$501)'),
                        cell("D5", style=10, formula='SUMIF(\'PLATAS 2026\'!$H$2:$H$501,"Futura",\'PLATAS 2026\'!$F$2:$F$501)'),
                        cell("E5", style=10, formula="SUM('PLATAS 2026'!$E$2:$E$501)"),
                        cell("F5", style=11, formula='COUNTA(\'PLATAS 2026\'!$A$2:$A$501)')]),
            row_xml(8, [cell(f"{col_name(i)}8", h, 4) for i, h in enumerate(["Mes", "Pedidos", "Venta neta", "Comisión"], 2)])]
    months = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
    for month, label in enumerate(months, 1):
        r = 8 + month
        start = f'DATE($C$2,{month},1)'
        end = f'EDATE({start},1)'
        rows.append(row_xml(r, [cell(f"B{r}", label, 5),
                                cell(f"C{r}", style=11, formula=f'COUNTIFS(\'PLATAS 2026\'!$B$2:$B$501,">="&{start},\'PLATAS 2026\'!$B$2:$B$501,"<"&{end})'),
                                cell(f"D{r}", style=10, formula=f'SUMIFS(\'PLATAS 2026\'!$E$2:$E$501,\'PLATAS 2026\'!$B$2:$B$501,">="&{start},\'PLATAS 2026\'!$B$2:$B$501,"<"&{end})'),
                                cell(f"E{r}", style=10, formula=f'SUMIFS(\'PLATAS 2026\'!$F$2:$F$501,\'PLATAS 2026\'!$B$2:$B$501,">="&{start},\'PLATAS 2026\'!$B$2:$B$501,"<"&{end})')]))
    rows.append(row_xml(21, [cell("B21", "Total año", 4),
                             cell("C21", style=11, formula="SUM(C9:C20)"),
                             cell("D21", style=10, formula="SUM(D9:D20)"),
                             cell("E21", style=10, formula="SUM(E9:E20)")]))
    all_sheets.append(sheet_xml("RESUMEN", rows, "F", [4, 22, 20, 22, 22, 16], freeze=None))

    rows = [row_xml(1, [cell("B1", "Cobranza de comisión", 1)]),
            row_xml(2, [cell("B2", "Filtra por ESTADO o revisa los registros en PLATAS 2026.")]),
            row_xml(4, [cell(f"{col_name(i)}4", h, 4) for i, h in enumerate(headers, 1)])]
    for r in range(5, MAX_ROW + 4):
        src = r - 3
        rows.append(row_xml(r, [cell(f"A{r}", style=8, formula=f'IF(\'PLATAS 2026\'!A{src}="","",\'PLATAS 2026\'!A{src})'),
                                cell(f"B{r}", style=8, formula=f'IF(A{r}="","",\'PLATAS 2026\'!C{src})'),
                                cell(f"C{r}", style=8, formula=f'IF(A{r}="","",\'PLATAS 2026\'!B{src})'),
                                cell(f"D{r}", style=8, formula=f'IF(A{r}="","",\'PLATAS 2026\'!H{src})'),
                                cell(f"E{r}", style=10, formula=f'IF(A{r}="","",\'PLATAS 2026\'!F{src})'),
                                cell(f"F{r}", style=8, formula=f'IF(A{r}="","",\'PLATAS 2026\'!I{src})'),
                                cell(f"G{r}", style=7, formula=f'IF(OR(A{r}="",\'PLATAS 2026\'!J{src}=""),"",\'PLATAS 2026\'!J{src})')]))
    all_sheets.append(sheet_xml("COBRANZA", rows, "G", [16, 24, 18, 20, 18, 14, 18],
                                auto_filter=f"A4:G{MAX_ROW+3}"))

    rows = [row_xml(1, [cell(f"{col_name(i)}1", h, 4) for i, h in enumerate(HEADERS["PRECIOS PRODUCTOS"], 1)])]
    for r in range(2, MAX_ROW + 1):
        rows.append(row_xml(r, [cell(f"A{r}", style=5), cell(f"B{r}", style=6), cell(f"C{r}", style=7), cell(f"D{r}", style=5)]))
    all_sheets.append(sheet_xml("PRECIOS PRODUCTOS", rows, "D", [34, 24, 20, 52], auto_filter="A1:D501"))
    return all_sheets


def styles_xml() -> str:
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="{NS}">
<numFmts count="2"><numFmt numFmtId="164" formatCode="&quot;$&quot;#,##0;[Red]-&quot;$&quot;#,##0;–"/><numFmt numFmtId="165" formatCode="dd-mm-yyyy"/></numFmts>
<fonts count="4"><font><sz val="10"/><name val="Aptos"/><color rgb="FF1F2A2E"/></font><font><b/><sz val="21"/><name val="Playfair Display"/><color rgb="FF1F2A2E"/></font><font><sz val="10"/><name val="Aptos"/><color rgb="FF59615E"/></font><font><b/><sz val="10"/><name val="Aptos"/><color rgb="FFFAF8F4"/></font></fonts>
<fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFFAF8F4"/><bgColor indexed="64"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FF1F2A2E"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="thin"><color rgb="FFECE7DD"/></left><right style="thin"><color rgb="FFECE7DD"/></right><top style="thin"><color rgb="FFECE7DD"/></top><bottom style="thin"><color rgb="FFECE7DD"/></bottom><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="12"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/><xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="0" fontId="3" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/><xf numFmtId="0" fontId="3" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1"/><xf numFmtId="0" fontId="0" fillId="2" borderId="1" xfId="0" applyFill="1" applyBorder="1"/><xf numFmtId="164" fontId="0" fillId="2" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1"/><xf numFmtId="165" fontId="0" fillId="2" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1"/><xf numFmtId="0" fontId="0" fillId="2" borderId="1" xfId="0" applyFill="1" applyBorder="1"/><xf numFmtId="164" fontId="0" fillId="2" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1"/><xf numFmtId="164" fontId="1" fillId="2" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyFill="1" applyBorder="1"/><xf numFmtId="0" fontId="0" fillId="2" borderId="1" xfId="0" applyNumberFormat="1" applyFill="1" applyBorder="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'''


def build(destination: Path) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    sheets = workbook_sheets()
    with ZipFile(destination, "w", ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>{''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1,len(SHEETS)+1))}</Types>''')
        z.writestr("_rels/.rels", f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{PKG_REL_NS}"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>''')
        z.writestr("xl/workbook.xml", f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="{NS}" xmlns:r="{REL_NS}"><bookViews><workbookView activeTab="0"/></bookViews><sheets>{''.join(f'<sheet name="{x(n)}" sheetId="{i}" r:id="rId{i}"/>' for i,n in enumerate(SHEETS,1))}</sheets><calcPr calcId="191029" calcMode="auto" fullCalcOnLoad="1" forceFullCalc="1"/></workbook>''')
        z.writestr("xl/_rels/workbook.xml.rels", f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{PKG_REL_NS}">{''.join(f'<Relationship Id="rId{i}" Type="{REL_NS}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(SHEETS)+1))}<Relationship Id="rId{len(SHEETS)+1}" Type="{REL_NS}/styles" Target="styles.xml"/></Relationships>''')
        z.writestr("xl/styles.xml", styles_xml())
        for i, xml in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", xml)
    # Add the same field guidance used when importing new sales.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from zero.pooledge_excel_usability import improve_usability
    with ZipFile(destination) as z:
        content = {i.filename: z.read(i.filename) for i in z.infolist()}
    with ZipFile(destination, "w", ZIP_DEFLATED) as z:
        for name, data in improve_usability(content).items():
            z.writestr(name, data)
    return destination


if __name__ == "__main__":
    target = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else OUT
    print(build(target))
