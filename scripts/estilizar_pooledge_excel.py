#!/usr/bin/env python3
"""Aplica el diseño aprobado al libro existente, conservando datos y fórmulas.

Herramienta de edición puntual: requiere openpyxl; el importador automático
continúa usando solo stdlib. Siempre escribe una copia diferente del original.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

INK = '243747'
PAPER = 'FFFFFF'
SAND = 'EDF1F4'
BRONZE = '946118'
PINE = '146356'
MUTED = '596976'
MONEY = '"$"#,##0;[Red]-"$"#,##0;"—"'
DATE = 'dd-mm-yyyy'
LINE = Side(style='hair', color=SAND)


def font(size=11, bold=False, color=INK, title=False, italic=False):
    return Font(name='Bahnschrift' if title else 'Segoe UI', size=size,
                bold=bold, color=color, italic=italic)


def fill(color):
    return PatternFill('solid', fgColor=color)


def header(ws, row, columns):
    ws.row_dimensions[row].height = 36
    for col in range(1, columns+1):
        c = ws.cell(row, col)
        c.font = font(10, True, PAPER)
        c.fill = fill(INK)
        c.alignment = Alignment(vertical='center', wrap_text=True, indent=1)
        c.border = Border(bottom=Side(style='medium', color=BRONZE))


def clear_own_rules(ws, ranges):
    for target in ranges:
        try:
            del ws.conditional_formatting[target]
        except KeyError:
            pass


def table(ws, start, end, columns, calculated=(), money=(), dates=()):
    for row in ws.iter_rows(min_row=start, max_row=end, max_col=columns):
        n=row[0].row
        ws.row_dimensions[n].height=29
        for c in row:
            c.font=font(bold=c.column==1)
            c.fill=fill(SAND if c.column in calculated else PAPER)
            c.border=Border(bottom=LINE)
            c.alignment=Alignment(vertical='center', horizontal='right' if c.column in money else 'left',indent=1)
            if c.column in money: c.number_format=MONEY
            if c.column in dates: c.number_format=DATE


def apply_design(source: Path, output: Path):
    if source.resolve()==output.resolve():
        raise ValueError('Usa un archivo de salida distinto; conserva el original.')
    wb=load_workbook(source)
    original_heights={s.title:{n:d.height for n,d in s.row_dimensions.items() if d.height} for s in wb}
    expected={'INICIO','INFO PEDIDOS POOLEDGE','PLATAS 2026','RESUMEN','COBRANZA','PRECIOS PRODUCTOS'}
    if not expected.issubset(wb.sheetnames):
        raise ValueError('Faltan pestañas operativas; no se aplicó el diseño.')
    for ws in wb:
        ws.sheet_view.showGridLines=False
        ws.sheet_view.zoomScale=100
        ws.sheet_properties.pageSetUpPr.fitToPage=True
        ws.sheet_properties.tabColor=INK
        ws.sheet_format.defaultRowHeight=24
        ws.print_options.horizontalCentered=True
        ws.page_setup.orientation='landscape'
        ws.page_setup.paperSize=ws.PAPERSIZE_A4
        ws.page_setup.fitToWidth=1
        ws.page_setup.fitToHeight=0

    ws=wb['PLATAS 2026']
    widths=[21,16,27,43,21,20,16,20,14,18]
    for i,width in enumerate(widths,1): ws.column_dimensions[chr(64+i)].width=width
    header(ws,1,10)
    table(ws,2,max(501,ws.max_row),10,calculated=(3,6,7,8),money=(5,6),dates=(2,10))
    for row in range(2,max(501,ws.max_row)+1):
        ws.cell(row,6).font=font(bold=True)
        ws.cell(row,9).font=font(color=PINE)
        ws.cell(row,4).alignment=Alignment(vertical='center',wrap_text=True)
        ws.row_dimensions[row].height=max(44,original_heights[ws.title].get(row,0))
    ws.freeze_panes='C2'
    ws.auto_filter.ref=f'A1:J{max(501,ws.max_row)}'
    ws.print_title_rows='1:1'
    clear_own_rules(ws,('H2:H501','J2:J501'))
    ws.conditional_formatting.add('H2:H501',FormulaRule(formula=['H2="Cobrada"'],font=font(bold=True,color=PINE)))
    ws.conditional_formatting.add('H2:H501',FormulaRule(formula=['H2="Por cobrar"'],fill=fill(BRONZE),font=font(bold=True,color=PAPER)))
    ws.conditional_formatting.add('H2:H501',FormulaRule(formula=['H2="Futura"'],font=font(color=MUTED,italic=True)))
    ws.conditional_formatting.add('J2:J501',FormulaRule(formula=['AND(I2="Sí",J2="")'],fill=fill(SAND),font=font(color=BRONZE,bold=True)))

    ws=wb['INFO PEDIDOS POOLEDGE']
    for i,width in enumerate([26,20,20,13,34,44,16,22,20,21],1): ws.column_dimensions[chr(64+i)].width=width
    header(ws,1,10)
    table(ws,2,max(501,ws.max_row),10,money=(8,9),dates=(3,))
    for row in range(2,max(501,ws.max_row)+1):
        ws.cell(row,2).number_format='@'
        ws.cell(row,10).font=font(bold=True,color=BRONZE)
        ws.cell(row,5).font=font(color=PINE)
        for col in (5,6): ws.cell(row,col).alignment=Alignment(vertical='center',wrap_text=True)
        # Preparar también las filas vacías para notas de futuras importaciones.
        ws.row_dimensions[row].height=max(original_heights[ws.title].get(row,0),58 if any(ws.cell(row,c).value for c in (1,5,6)) else 48)
        for col in (8,9): ws.cell(1,col).alignment=Alignment(horizontal='right',vertical='center',wrap_text=True,indent=1)
    ws.freeze_panes='C2'
    ws.print_title_rows='1:1'

    ws=wb['PRECIOS PRODUCTOS']
    header(ws,1,4)
    table(ws,2,max(501,ws.max_row),4,money=(2,),dates=(3,))
    for row in range(2,max(501,ws.max_row)+1):
        if row%2==0:
            for c in ws[row][:4]: c.fill=fill(SAND)
    for col,width in {'A':40,'B':26,'C':22,'D':56}.items(): ws.column_dimensions[col].width=width
    ws.freeze_panes='A2'
    ws.print_title_rows='1:1'

    ws=wb['RESUMEN']
    ws.sheet_properties.tabColor=PINE
    for col,width in {'B':29,'C':29,'D':27,'E':28,'F':17}.items(): ws.column_dimensions[col].width=width
    ws.column_dimensions['A'].width=4
    for row in ws.iter_rows(min_row=1,max_row=25,max_col=6):
        for c in row:
            c.fill=fill(PAPER); c.font=font(); c.border=Border()
            c.alignment=Alignment(vertical='center')
    ws['B1'].font=font(28,bold=True,title=True)
    if all(ws.cell(1,c).value is None for c in range(3,7)): ws.merge_cells('B1:F1')
    ws.row_dimensions[1].height=46
    ws.row_dimensions[2].height=27
    ws['B2'].font=font(11,color=MUTED)
    ws['C2'].font=font(11,bold=True,color=BRONZE)
    for i,color in enumerate((PINE,BRONZE,INK,INK,INK),2):
        c=ws.cell(4,i)
        c.font=font(10,True,color)
        c.alignment=Alignment(wrap_text=True,vertical='center')
        c.border=Border(top=Side(style='medium',color=color))
        c=ws.cell(5,i)
        c.font=font(24,bold=True,color=color,title=True)
        c.alignment=Alignment(horizontal='left',vertical='center',indent=0,shrink_to_fit=True)
        c.number_format=MONEY if i<6 else '0'
        c.border=Border(bottom=Side(style='thin',color=SAND))
    ws.row_dimensions[4].height=32
    ws.row_dimensions[5].height=44
    ws.row_dimensions[7].height=32
    if ws['B7'].value is None: ws['B7']='Por mes'
    ws['B7'].font=font(16,bold=True,title=True)
    for c in ws[8][1:5]:
        c.font=font(10,True,PAPER); c.fill=fill(INK)
        c.alignment=Alignment(vertical='center',horizontal='left' if c.column==2 else 'right',indent=1)
    ws.row_dimensions[8].height=32
    for n in range(9,22):
        ws.row_dimensions[n].height=30
        for i in range(2,6):
            c=ws.cell(n,i); c.font=font(bold=i==5 or n==21)
            c.fill=fill(SAND if n%2==0 and n!=21 else PAPER)
            c.number_format=MONEY if i>3 else 'General'
            c.alignment=Alignment(horizontal='left' if i==2 else 'right',vertical='center',indent=1)
            if n==21: c.border=Border(top=Side(style='medium',color=INK))
    # Extender comisión al ancho completo del panel sin desplazar sus fórmulas.
    for n in range(8,22):
        if ws.cell(n,6).value is None: ws.merge_cells(start_row=n,start_column=5,end_row=n,end_column=6)
    ws.freeze_panes=None
    ws.print_area='B1:F21'

    ws=wb['COBRANZA']
    # Las fórmulas existentes muestran siete columnas. Corregir sus rótulos.
    labels=['ID PEDIDO','CLIENTE','FECHA','ESTADO','COMISIÓN','COBRADO','FECHA COBRO']
    for i,label in enumerate(labels,1): ws.cell(4,i,label)
    for i in range(8,11): ws.cell(4,i).value=None
    for row in ws.iter_rows(min_row=1,max_row=3,max_col=7):
        for c in row: c.fill=fill(PAPER); c.font=font()
    ws['B1'].font=font(28,bold=True,title=True)
    ws['B2'].font=font(11,color=MUTED)
    if all(ws.cell(1,c).value is None for c in range(3,8)): ws.merge_cells('B1:G1')
    if all(ws.cell(2,c).value is None for c in range(3,8)): ws.merge_cells('B2:G2')
    ws.row_dimensions[1].height=46
    ws.row_dimensions[2].height=26
    header(ws,4,7)
    table(ws,5,max(504,ws.max_row),7,calculated=range(1,8),money=(5,),dates=(3,7))
    for row in range(5,max(504,ws.max_row)+1):
        for c in ws[row][:7]: c.fill=fill(SAND if row%2==0 else PAPER)
        for col in (3,4,6,7): ws.cell(row,col).alignment=Alignment(horizontal='center',vertical='center')
        # Una referencia a fecha vacía devuelve 0 en Excel y aparenta ser 1900.
        src=row-3
        expected=f'=IF(A{row}="","",\'PLATAS 2026\'!J{src})'
        corrected=f'=IF(OR(A{row}="",\'PLATAS 2026\'!J{src}=""),"",\'PLATAS 2026\'!J{src})'
        if ws.cell(row,7).value==expected: ws.cell(row,7,corrected)
    ws['E4'].alignment=Alignment(horizontal='right',vertical='center',wrap_text=True,indent=1)
    for col in (3,4,6,7): ws.cell(4,col).alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    for col,width in {'A':22,'B':30,'C':18,'D':21,'E':20,'F':15,'G':20}.items(): ws.column_dimensions[col].width=width
    ws.freeze_panes='C5'
    ws.auto_filter.ref=f'A4:G{max(504,ws.max_row)}'
    ws.print_title_rows='1:4'
    clear_own_rules(ws,('D5:D504',))
    ws.conditional_formatting.add('D5:D504',FormulaRule(formula=['D5="Por cobrar"'],font=font(bold=True,color=BRONZE)))
    ws.conditional_formatting.add('D5:D504',FormulaRule(formula=['D5="Cobrada"'],font=font(bold=True,color=PINE)))

    ws=wb['INICIO']
    ws.column_dimensions['A'].width=120
    for row in ws:
        for c in row:
            c.font=font(11); c.fill=fill(PAPER)
            c.alignment=Alignment(vertical='center',wrap_text=True)
            ws.row_dimensions[c.row].height=36
    ws['A1'].font=font(26,bold=True,title=True)
    ws.row_dimensions[1].height=52
    ws['A2'].font=font(12,color=MUTED)
    for r in (4,10,15):
        ws.cell(r,1).font=font(10,True,PAPER); ws.cell(r,1).fill=fill(INK)
    # Instrucciones vigentes, sin datos ficticios del PDF.
    ws['A5']='Las ventas de VENDIDOS DIEGO se importan cada minuto mientras el equipo y WhatsApp estén disponibles. Mantén cerrado este archivo durante la carga.'
    ws['A6']='Para ingreso manual: registra el cliente y su ID en INFO PEDIDOS POOLEDGE; luego usa ese mismo ID en PLATAS 2026 y completa fecha, detalle y venta de productos.'
    ws['A7']='Marca ENTREGADO en la ficha del pedido al realizar la entrega. Marca COBRADO y FECHA COBRO en PLATAS 2026 cuando recibas tu comisión.'
    ws['A8']='RESUMEN y COBRANZA se calculan solos. Los campos en arena de PLATAS 2026 contienen fórmulas; usa los campos claros para ingresar datos.'
    ws['A11']='Comisión = 10% del total de productos. Ejemplo: $300.000 de productos + $100.000 de envío = $30.000 de comisión.'
    ws['A12']='El despacho no genera comisión. Un abono solicitado no equivale a un pago recibido; confirma los pagos antes de registrarlos.'
    ws['A13']='Las ventas antiguas ausentes deben reenviarse como texto al grupo. El catálogo se completa únicamente con precios confirmados.'
    ws.freeze_panes=None
    wb.active=wb.sheetnames.index('RESUMEN')
    output.parent.mkdir(parents=True,exist_ok=True)
    wb.save(output)
    return output


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path)
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    print(apply_design(args.source,args.output))
