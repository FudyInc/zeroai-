#!/usr/bin/env python3
"""Compara el Excel de PoolEdge con su copia en Google Sheets. Solo lee; no muestra datos."""
import argparse
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from zero._env import load_env
from zero.pooledge_hoja import compare, sheet_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env', default='.env')
    parser.add_argument('--book', type=Path, required=True)
    parser.add_argument('--sheet', help='ID o enlace (por defecto POOLEDGE_SHEET_ID)')
    args = parser.parse_args()
    load_env(args.env)
    report = compare(args.book, sheet_id(args.sheet or os.environ.get('POOLEDGE_SHEET_ID', '')))
    for tab in report['missing_tabs']:
        print(f'FALTA la pestaña {tab}')
    for tab, r in report['tabs'].items():
        def refs(items):
            return ', '.join(items[:12]) + (f' y {len(items) - 12} más' if len(items) > 12 else '')
        print(f"{tab}: {len(r['different'])} distintas, {len(r['errors'])} con error"
              + (f", {r['not_calculated']} sin calcular en Excel" if r['not_calculated'] else ''))
        if r['errors']:
            print('   error en la hoja:', refs(r['errors']))
        if r['different']:
            print('   distintas:', refs(r['different']))
    print('IGUALES' if report['ok'] else 'HAY DIFERENCIAS')
    return int(not report['ok'])


if __name__ == '__main__':
    raise SystemExit(main())
