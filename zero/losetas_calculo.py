"""Cálculo de bordes, esquinas, curvas y extensión de PoolEdge.

Porta las reglas comerciales del cotizador del dueño (cotizador-losetas.pages.dev,
`engine.js`, lista «diego» del 02-12-2026) a Python sin dependencias. Las cifras se
calculan con fracciones exactas: no hay redondeos de coma flotante en las cantidades.

Qué cubre:

- Piscina rectangular: bordes por lado (cada lado se redondea hacia arriba a piezas de
  50 cm) y 4 esquinas del modelo.
- Piscina romana (escala romana en un extremo): regla comercial por proyección del
  dueño. Ballena: bordes por 2 largos + 1 ancho, 4 esquinas, 2 contraesquinas y curvas
  por el recorrido de la escala (por defecto, el ancho). Recto y ballena con nariz:
  bordes por los 4 lados más 2, y 4 terrazas para las esquinas.
- Piscina riñón: solo bordes de 50×50, perímetro del rectángulo que la contiene ÷ 0,5
  más 4.
- Extensión (terraza) alrededor de una piscina rectangular, en corridas de 50 cm:
  distribución de losetas alineada al borde exterior, igual que el cotizador, con
  todas las losetas del croquis; el ahorro posible juntando franjas cortadas (hasta 10 cm,
  3 por loseta; hasta 25 cm, 2) va como nota, igual que el cotizador desde el 2026-12-03.

Qué no cubre (devuelve None y el agente deriva): extensión en romana o riñón, otras
formas, medidas fuera de rango. Los precios no viven aquí: se leen de la lista.
"""
from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from math import ceil, floor
from typing import Any, Dict, List, Optional, Tuple

from .config import (LOSETASCHILE_BORDER_MODELS, LOSETASCHILE_CUT_REUSE_RULES,
                     LOSETASCHILE_PRICE_ID_CONTRAESQUINA, LOSETASCHILE_PRICE_ID_CURVA,
                     LOSETASCHILE_PRICE_ID_EXTENSION, LOSETASCHILE_CURVE_PIECE_M,
                     LOSETASCHILE_ROMAN_CONTRAESQUINAS, LOSETASCHILE_ROMAN_EXTRA_BORDERS,
                     LOSETASCHILE_ROMAN_CORNER_TERRACES, LOSETASCHILE_KIDNEY_EXTRA_BORDERS,
                     LOSETASCHILE_TILE_M)

FORMAS = ("rectangular", "romana", "romana simple", "riñon")
TILE = Fraction(LOSETASCHILE_TILE_M)
_CERO = Fraction(0)

Rect = Tuple[Fraction, Fraction, Fraction, Fraction]  # x0, y0, x1, y1


def _frac(valor: Any) -> Optional[Fraction]:
    try:
        numero = Fraction(Decimal(str(valor)))
    except Exception:
        return None
    return numero


def _piezas(largo: Fraction, pieza: Fraction) -> int:
    """Piezas para cubrir `largo`, hacia arriba."""
    return ceil(largo / pieza)


# --- bordes ----------------------------------------------------------------------

def _bordes(forma: str, modelo: Dict[str, Any], largo: Fraction, ancho: Fraction,
            curva_ml: Optional[Fraction]) -> Optional[Tuple[List[Dict[str, Any]], List[str]]]:
    borde, esquina = modelo["borde"], modelo["esquina"]
    pieza = Fraction(modelo["largo_util_m"])
    notas: List[str] = []
    if forma == "rectangular":
        cantidad = sum(_piezas(lado, pieza) for lado in (largo, ancho, largo, ancho))
        lineas = [{"id": borde, "qty": cantidad}, {"id": esquina, "qty": 4}]
        if any((lado / pieza).denominator != 1 for lado in (largo, ancho)):
            arriba = [_piezas(lado, pieza) * pieza for lado in (largo, ancho)]
            notas.append(f"Medidas {_m(largo)} × {_m(ancho)} m redondeadas a {_m(arriba[0])} × "
                         f"{_m(arriba[1])} m para el cálculo: revisar cortes.")
        return lineas, notas
    if forma == "romana":
        recorrido = curva_ml if curva_ml is not None else ancho
        notas.append("Romana: compra por proyección (regla del cotizador); las medidas de la "
                     "piscina no cambian. Confirmar radio y escala con foto.")
        if modelo["sigue_curvas"]:
            curva = Fraction(LOSETASCHILE_CURVE_PIECE_M)
            lineas = [{"id": borde, "qty": _piezas(2 * largo + ancho, pieza)},
                      {"id": esquina, "qty": 4},
                      {"id": LOSETASCHILE_PRICE_ID_CONTRAESQUINA,
                       "qty": LOSETASCHILE_ROMAN_CONTRAESQUINAS},
                      {"id": LOSETASCHILE_PRICE_ID_CURVA, "qty": _piezas(recorrido, curva)}]
            notas.append(f"Curvas por {_m(recorrido)} m de recorrido de escala"
                         f"{'' if curva_ml is not None else ' (se usó el ancho)'}; "
                         "2 contraesquinas por las uniones de escala y borde recto.")
            return lineas, notas
        lineas = [{"id": borde, "qty": _piezas(2 * largo + 2 * ancho, pieza) +
                   LOSETASCHILE_ROMAN_EXTRA_BORDERS},
                  {"id": LOSETASCHILE_PRICE_ID_EXTENSION, "qty": LOSETASCHILE_ROMAN_CORNER_TERRACES}]
        notas.append(f"Romana {modelo['nombre']}: 4 lados más {LOSETASCHILE_ROMAN_EXTRA_BORDERS} "
                     f"bordes para contraesquinas y {LOSETASCHILE_ROMAN_CORNER_TERRACES} "
                     "terrazas/extensiones para las esquinas.")
        return lineas, notas
    if forma == "romana simple":
        # Un extremo redondeado (radio = medio ancho), sin escala: regla «simple» del cotizador.
        curva_ml = ancho + Fraction(1, 2)
        notas.append("Romana simple (un extremo redondeado, sin escala): compra por proyección "
                     "(regla del cotizador). Confirmar la forma con foto.")
        if modelo["sigue_curvas"]:
            if largo < 1:
                return None
            curva = Fraction(LOSETASCHILE_CURVE_PIECE_M)
            lineas = [{"id": borde, "qty": _piezas(2 * (largo - 1) + ancho, pieza)},
                      {"id": esquina, "qty": 2},
                      {"id": LOSETASCHILE_PRICE_ID_CURVA, "qty": _piezas(curva_ml, curva)}]
            notas.append(f"2 esquinas y curvas por {_m(curva_ml)} m (ancho + 0,5); se descuenta "
                         "1 m por lado del tramo recto.")
            return lineas, notas
        lineas = [{"id": borde, "qty": _piezas(2 * largo + ancho + curva_ml, pieza)},
                  {"id": LOSETASCHILE_PRICE_ID_EXTENSION, "qty": 2}]
        notas.append(f"{modelo['nombre']}: bordes por 2 largos, el ancho y {_m(curva_ml)} m de "
                     "curva; 2 terrazas/extensiones para los encuentros.")
        return lineas, notas
    if forma == "riñon":
        if modelo["sigue_curvas"]:
            return None  # el ballena 50x40 no corresponde en riñón
        lineas = [{"id": borde, "qty": _piezas(2 * largo + 2 * ancho, pieza) +
                   LOSETASCHILE_KIDNEY_EXTRA_BORDERS}]
        notas.append("Riñón: bordes de 50×50 que el maestro corta en franjas de unos 15 cm "
                     "(unas 3 piezas por loseta) para seguir la curva; los cortes van en obra.")
        return lineas, notas
    return None


# --- extensión (terraza) -----------------------------------------------------------

def _menos(a: Rect, b: Rect) -> List[Rect]:
    """a − b como rectángulos disjuntos."""
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    if bx0 >= bx1 or by0 >= by1:
        return [a]
    partes = [(ax0, ay0, ax1, by0), (ax0, by1, ax1, ay1),
              (ax0, by0, bx0, by1), (bx1, by0, ax1, by1)]
    return [r for r in partes if r[0] < r[2] and r[1] < r[3]]


def _cruce(a: Rect, b: Rect) -> Optional[Rect]:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return (x0, y0, x1, y1) if x0 < x1 and y0 < y1 else None


def _celdas(zona: List[Rect], ox: Fraction, oy: Fraction) -> List[Dict[str, Any]]:
    """Losetas de una zona con la malla anclada en (ox, oy), fila por fila."""
    if not zona:
        return []
    x0 = min(r[0] for r in zona); x1 = max(r[2] for r in zona)
    y0 = min(r[1] for r in zona); y1 = max(r[3] for r in zona)
    piezas = []
    for j in range(floor((y0 - oy) / TILE), ceil((y1 - oy) / TILE)):
        for i in range(floor((x0 - ox) / TILE), ceil((x1 - ox) / TILE)):
            celda = (ox + i * TILE, oy + j * TILE, ox + (i + 1) * TILE, oy + (j + 1) * TILE)
            trozos = [c for c in (_cruce(celda, r) for r in zona) if c]
            area = sum((c[2] - c[0]) * (c[3] - c[1]) for c in trozos)
            if area <= 0:
                continue
            dx = max(c[2] for c in trozos) - min(c[0] for c in trozos)
            dy = max(c[3] for c in trozos) - min(c[1] for c in trozos)
            piezas.append({"area": area, "cortada": area != TILE * TILE,
                           "ancho": min(dx, dy), "largo": max(dx, dy)})
    return piezas


def _aprovechar(piezas: List[Dict[str, Any]]) -> Tuple[int, int]:
    """(losetas a comprar, losetas ahorradas) juntando franjas cortadas en una loseta."""
    candidatas = sorted((p for p in piezas if p["cortada"] and
                         p["ancho"] <= Fraction(LOSETASCHILE_CUT_REUSE_RULES[-1][0]) / 100 and
                         p["largo"] <= TILE), key=lambda p: p["ancho"])
    grupos = 0
    limite_previo = _CERO
    for limite_cm, _ in LOSETASCHILE_CUT_REUSE_RULES:
        limite = Fraction(limite_cm) / 100
        tramo = [p for p in candidatas if limite_previo < p["ancho"] <= limite]
        limite_previo = limite
        grupo: List[Fraction] = []
        for pieza in tramo:
            capacidad = _capacidad(pieza["ancho"])
            if grupo and (len(grupo) >= capacidad or sum(grupo) + pieza["ancho"] > TILE):
                grupos += 1
                grupo = []
            grupo.append(pieza["ancho"])
        if grupo:
            grupos += 1
    usadas = len(candidatas)
    return len(piezas) - usadas + grupos, usadas - grupos


def _capacidad(ancho: Fraction) -> int:
    ancho_cm = ancho * 100
    regla = next((n for limite, n in LOSETASCHILE_CUT_REUSE_RULES if ancho_cm <= limite), 1)
    return max(1, min(regla, floor(TILE * 100 / ancho_cm)))


def extension_rectangular(largo: Fraction, ancho: Fraction, borde_m: Fraction,
                          corridas: int) -> Dict[str, int]:
    """Losetas 50×50 de `corridas` alrededor de una piscina rectangular.

    Réplica de `lay` del cotizador en modo «desde el borde»: la terraza se divide en 8
    zonas (4 esquinas y 4 lados); las esquinas se alinean al vértice exterior y los
    lados, a la orilla de la piscina en su largo y al borde exterior en su ancho.
    """
    if corridas <= 0:
        return {"piezas": 0, "cortadas": 0, "comprar": 0, "ahorro_posible": 0}
    franja = corridas * TILE
    base: Rect = (-borde_m, -borde_m, largo + borde_m, ancho + borde_m)
    X0, Y0 = -borde_m - franja, -borde_m - franja
    X1, Y1 = largo + borde_m + franja, ancho + borde_m + franja
    xs, ys = (X0, _CERO, largo, X1), (Y0, _CERO, ancho, Y1)
    origen_x, origen_y = (X0, _CERO, X1), (Y0, _CERO, Y1)
    piezas: List[Dict[str, Any]] = []
    for yi in range(3):
        for xi in range(3):
            if xi == 1 and yi == 1:
                continue
            zona = _menos((xs[xi], ys[yi], xs[xi + 1], ys[yi + 1]), base)
            piezas.extend(_celdas(zona, origen_x[xi], origen_y[yi]))
    # Desde el 2026-12-03 el cotizador solo junta franjas si el vendedor lo marca: se compran
    # todas las losetas del croquis y el ahorro posible queda como nota para el equipo.
    _, posibles = _aprovechar(piezas)
    return {"piezas": len(piezas), "cortadas": sum(p["cortada"] for p in piezas),
            "comprar": len(piezas), "ahorro_posible": posibles}


# --- entrada pública ------------------------------------------------------------------

def _m(valor: Fraction) -> str:
    texto = format(Decimal(valor.numerator) / Decimal(valor.denominator), "f")
    texto = texto.rstrip("0").rstrip(".") if "." in texto else texto
    return texto.replace(".", ",")


def calcular_bordes(*, modelo: str, forma: str, largo_m: Any, ancho_m: Any,
                    corridas_extension: Any = 0,
                    recorrido_curva_m: Any = None) -> Optional[Dict[str, Any]]:
    """Líneas {id, qty} y notas para el equipo; None si el caso no se calcula solo."""
    datos = LOSETASCHILE_BORDER_MODELS.get(modelo)
    largo, ancho = _frac(largo_m), _frac(ancho_m)
    if datos is None or forma not in FORMAS or largo is None or ancho is None:
        return None
    if not (Fraction(1, 2) <= largo <= 40 and Fraction(1, 2) <= ancho <= 40):
        return None
    if forma in ("romana", "romana simple") and largo < ancho:
        largo, ancho = ancho, largo  # la escala va en el ancho
    corridas = corridas_extension or 0
    if isinstance(corridas, bool) or not isinstance(corridas, int) or not 0 <= corridas <= 3:
        return None
    curva = None
    if recorrido_curva_m not in (None, "", 0):
        curva = _frac(recorrido_curva_m)
        if curva is None or not 0 < curva <= 40:
            return None
    if corridas and forma != "rectangular":
        return None  # el cotizador la resuelve con el contorno curvo: va a revisión humana
    resultado = _bordes(forma, datos, largo, ancho, curva)
    if resultado is None:
        return None
    lineas, notas = resultado
    extension = extension_rectangular(largo, ancho, Fraction(datos["ancho_m"]), corridas)
    if extension["comprar"]:
        lineas.append({"id": LOSETASCHILE_PRICE_ID_EXTENSION, "qty": extension["comprar"]})
        nota = (f"Extensión: {corridas} corrida(s), {extension['piezas']} losetas en el "
                f"croquis ({extension['cortadas']} cortadas)")
        if extension["ahorro_posible"]:
            nota += (f"; juntando franjas cortadas se podrían comprar "
                     f"{extension['comprar'] - extension['ahorro_posible']} (a criterio del equipo)")
        notas.append(nota + ". Distribución alineada al borde exterior, como el cotizador.")
    return {"forma": forma, "modelo": modelo, "largo": largo, "ancho": ancho,
            "lineas": lineas, "notas": notas, "extension": extension}
