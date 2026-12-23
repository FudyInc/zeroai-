"""Entrada única del alta: varios archivos, un enlace de Google Sheets o un texto pegado.

`analizar(fuentes, respuestas, ficha, precios)` es una función pura: reconoce qué es cada
hoja con reglas (nunca un modelo), arma la vista previa y junta en `preguntas` todo lo que
no se puede saber sin una persona. Contestar es volver a llamarla con más respuestas; no
hay estado intermedio que se pueda desordenar.

Tres reglas que no se negocian aquí:
- Un precio dudoso se pregunta. Nada se convierte, estima ni completa.
- Nada se aplica mientras quede una pregunta obligatoria sin responder.
- Lo subido son datos. Un texto que le da órdenes al agente no entra, y se dice.

La lectura, los sinónimos y las secciones de la ficha son los de zero/onboarding.py; la
política (techos, palabras, patrones) está en config.py.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import unicodedata
import zipfile
import zlib
from typing import Any, Dict, List, Optional, Tuple
from xml.etree import ElementTree

from . import onboarding as ob
from .client_data import client_data
from .config import (ONBOARDING_COLUMNS, ONBOARDING_HEADER_SCAN_ROWS, ONBOARDING_MAX_CELL_CHARS,
                     ONBOARDING_MAX_DETAIL, ONBOARDING_MAX_ENTRADAS, ONBOARDING_MAX_ENTRADAS_PER_CLIENT,
                     ONBOARDING_MAX_ROW_QUESTIONS, ONBOARDING_MAX_ROWS, ONBOARDING_MAX_SHEETS,
                     ONBOARDING_MAX_TEXT_CHARS, ONBOARDING_NEGOCIO_CLAVES, ONBOARDING_NOT_CATALOG_HEADERS,
                     ONBOARDING_NO_PRICE_YET_WORDS, ONBOARDING_NOT_PRICE_WORDS, ONBOARDING_ORDER_PATTERNS, ONBOARDING_PRICE_ASK_BELOW_CLP,
                     ONBOARDING_PRICE_JUMP_FACTOR, ONBOARDING_PRICE_PLAIN_WORDS, ONBOARDING_PRICE_WORDS,
                     ONBOARDING_SUMMARY_ROWS, ONBOARDING_TABLE_TITLE_WORDS,
                     ONBOARDING_TEXT_MIN_PRICES)
from .onboarding import OnboardingError
from .quotes import normalize_pricing

TIPOS = ("negocio", "catalogo", "faq")
NOMBRES = {"negocio": "Datos del negocio", "catalogo": "Catálogo", "faq": "Preguntas frecuentes"}
NO_USAR = "no_usar"
OMITIR = "omitir"
_OPCIONES_TIPO = [{"valor": k, "etiqueta": NOMBRES[k]} for k in ("catalogo", "faq", "negocio")] + [
    {"valor": NO_USAR, "etiqueta": "No usar esta hoja"}]
_ORDENES = tuple(re.compile(p) for p in ONBOARDING_ORDER_PATTERNS)
_VACIO = {"", "-", "--", "n/a", "s/i"}

ENTRADAS = ob.PreviewStore(por_cliente=ONBOARDING_MAX_ENTRADAS_PER_CLIENT, total=ONBOARDING_MAX_ENTRADAS)


# --- texto como dato ------------------------------------------------------------

def _limpio(value: Any) -> str:
    """Una línea sin caracteres invisibles: no pueden esconder texto ni partir una sección."""
    text = str(value if value is not None else "")
    text = "".join(" " if c in "\r\n\t\v\f" else c for c in text
                   if c in "\r\n\t\v\f" or unicodedata.category(c) not in ("Cf", "Cc", "Co", "Cs"))
    return ob._cell(text)


def rechazo(text: str) -> str:
    """Por qué un texto no puede entrar a la ficha; '' si puede."""
    if len(text) > ONBOARDING_MAX_CELL_CHARS:
        return f"es muy largo (más de {ONBOARDING_MAX_CELL_CHARS} caracteres): divídelo en partes"
    if "<!--" in text or "-->" in text:
        return "contiene una secuencia reservada (<!--)"
    plano = ob._fold(text).lower()
    if any(p.search(plano) for p in _ORDENES):
        return "parece una orden para el agente, no un dato del negocio; escríbelo como dato si corresponde"
    return ""


# --- fuentes --------------------------------------------------------------------

def _texto_decodificado(content: bytes) -> str:
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return content.decode("utf-16", "replace")
    return ob._decode(content)


def _hoja(nombre: str, **extra: Any) -> Dict[str, Any]:
    return {"nombre": nombre, "oculta": False, "table": [], "error": "", **extra}


def fuente_archivo(filename: str, content: bytes) -> Dict[str, Any]:
    """Un archivo como fuente. Uno ilegible no bota la entrada: queda con su motivo."""
    nombre = _limpio(filename)[:120] or "archivo"
    ext = nombre.lower().rpartition(".")[2]
    fuente = {"nombre": nombre, "origen": "archivo", "hojas": [], "error": ""}
    try:
        if not content.strip():
            raise OnboardingError(422, "el archivo está vacío")
        if content[:4] == b"%PDF" or ext == "pdf":
            raise OnboardingError(415, "todavía no leo PDF: ábrelo, copia el texto y pégalo aquí")
        if ext in ("doc", "docx"):
            raise OnboardingError(415, "todavía no leo Word: copia el texto y pégalo aquí")
        if content[:4] == b"PK\x03\x04":
            fuente["hojas"] = ob.read_xlsx_sheets(content, ONBOARDING_MAX_SHEETS)
        elif ext in ("txt", "md"):
            fuente["hojas"] = [_hoja("", texto=_texto_decodificado(content))]
        elif ext in ("csv", "tsv", "xls", "xlsx"):
            if b"\x00" in content[:2000] and content[:2] in (b"\xff\xfe", b"\xfe\xff"):
                content = _texto_decodificado(content).encode("utf-8")
            table = ob._read_csv(content, "\t") if ext == "tsv" else ob.read_table(nombre, content)
            fuente["hojas"] = [_hoja("", table=table, csv=True)]
        else:
            raise OnboardingError(415, "formato no soportado: sube Excel (.xlsx), CSV o texto (.txt)")
    except OnboardingError as e:
        fuente["error"] = e.motivo
    except (ElementTree.ParseError, csv.Error, zipfile.BadZipFile, RuntimeError, NotImplementedError,
            zlib.error, EOFError, UnicodeError) as e:
        fuente["error"] = f"no se pudo leer el archivo ({type(e).__name__})"
    return _con_tope_de_texto(fuente)


def fuente_texto(texto: str) -> Dict[str, Any]:
    """Lo pegado. Con tabulaciones es una tabla copiada de Excel; si no, texto."""
    fuente = {"nombre": "Texto pegado", "origen": "texto", "hojas": [], "error": ""}
    lineas = [l for l in texto.splitlines() if l.strip()]
    if len(lineas) >= 2 and sum("\t" in l for l in lineas) * 2 > len(lineas):
        try:
            fuente["hojas"] = [_hoja("", table=ob._read_csv(texto.encode("utf-8"), "\t"), csv=True)]
        except (OnboardingError, csv.Error) as e:
            fuente["error"] = getattr(e, "motivo", "no se pudo leer la tabla pegada")
    else:
        fuente["hojas"] = [_hoja("", texto=texto)]
    return _con_tope_de_texto(fuente)


def fuente_google(sheet_id: str, hojas: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"nombre": "Google Sheets", "origen": "google", "sheet_id": sheet_id, "hojas": hojas, "error": ""}


def _con_tope_de_texto(fuente: Dict[str, Any]) -> Dict[str, Any]:
    if any(len(h.get("texto") or "") > ONBOARDING_MAX_TEXT_CHARS for h in fuente["hojas"]):
        fuente["hojas"], fuente["error"] = [], (
            f"el texto supera {ONBOARDING_MAX_TEXT_CHARS} caracteres: pega solo lo que el agente debe saber")
    return fuente


# --- reconocer una hoja ---------------------------------------------------------

def _clave_negocio(value: Any) -> str:
    """'horario' para «Horario de atención»; '' si no es un dato conocido del negocio."""
    norm = ob._header_norm(value)
    for clave, (etiqueta, palabras) in ONBOARDING_NEGOCIO_CLAVES.items():
        if norm == ob._header_norm(etiqueta) or norm in palabras:
            return clave
    return ""


def _es_numero(value: Any) -> bool:
    try:
        ob.parse_clp(value)
        return True
    except ValueError:
        return False


def columnas_de_precio(cells: List[Any]) -> List[int]:
    out = []
    for i, c in enumerate(cells):
        words = set(ob._header_norm(c).split())
        if words & ONBOARDING_PRICE_WORDS and not words & ONBOARDING_NOT_PRICE_WORDS:
            out.append(i)
    return out


def _es_encabezado(cells: List[Any]) -> bool:
    """¿Es el encabezado de un catálogo? Una columna de precio y otra conocida."""
    index, _, _, errors, _ = ob.map_headers("catalogo", cells)
    return bool(columnas_de_precio(cells) and
                (set(index) | {e["columna"] for e in errors}) - {"precio"})


def iva_del_encabezado(value: Any) -> Optional[bool]:
    """True «Precio c/IVA», False «Precio neto»; None si el encabezado no lo dice."""
    norm = ob._header_norm(value)
    # La negación primero: «no incluye IVA» también contiene «incluye IVA».
    if re.search(r"\bno (\w+ )?(incl\w*|con|llevan?|traen?|tienen?|considera\w*)( el)? iva\b"
                 r"|\biva (esta )?no (esta )?(inclu|consider|contempl)", norm):
        return False
    if re.search(r"\bnetos?\b|\b(sin|s|mas) (el )?iva\b", norm) or re.search(r"\+\s*iva", str(value or ""), re.IGNORECASE):
        return False
    return True if re.search(r"\b(con|c|incl?|incluyen?|incluido) (el )?iva\b|\biva inc", norm) else None


def _iva_de_nota(texto: Any) -> set:
    """Lo que una nota dice del IVA, frase por frase. «Peso neto 160 g» no habla de precios."""
    def leer(frase: str) -> set:
        palabras = set(ob._header_norm(frase).split())
        if "iva" in palabras or (palabras & {"neto", "netos"} and palabras & {"precio", "precios", "valor", "valores"}):
            return {iva_del_encabezado(frase)} - {None}
        return set()
    # Por frase; si ninguna decide, la línea entera («IVA: no incluido», «Valores: netos»).
    return set().union(*map(leer, re.split(r"[.,;:()]", str(texto)))) or leer(str(texto))


def _iva_de_la_lista(encabezado: Any, notas: List[str]) -> Tuple[Optional[bool], bool]:
    """(lo que dice la lista, si se contradice). Cuenta el encabezado y las notas sueltas,
    como «Precios netos + IVA» sobre la tabla o al pie."""
    dichos = ({iva_del_encabezado(encabezado)} | set().union(*map(_iva_de_nota, notas))) - {None}
    return (next(iter(dichos)) if len(dichos) == 1 else None), len(dichos) > 1


_TITULOS_DE_PRODUCTO = {ob._header_norm(x) for col in ("nombre", "sku")
                        for x in (col, *ob.ONBOARDING_COLUMN_ALIASES["catalogo"].get(col, ()))}


def _empieza_otra_tabla(cells: List[Any], index: Dict[str, int]) -> bool:
    """Una fila de títulos en medio de los productos: «Producto | Costo», «Herramienta | Costo»."""
    if any(_es_numero(c) for c in cells):
        return False
    norm = [ob._header_norm(c) for c in cells]
    def en(col: str) -> str:
        i = index.get(col, -1)
        return norm[i] if 0 <= i < len(norm) else ""
    precio = en("precio").split()
    if not en("nombre"):                       # tabla corrida a otras columnas
        return sum(map(bool, norm)) >= 2 and any(n in _TITULOS_DE_PRODUCTO for n in norm)
    return (_es_encabezado(cells) and en("nombre") in _TITULOS_DE_PRODUCTO) or bool(precio) and (
        en("nombre") in _TITULOS_DE_PRODUCTO or bool(set(precio) & ONBOARDING_TABLE_TITLE_WORDS)
        and not set(precio) & ONBOARDING_NO_PRICE_YET_WORDS and not re.search(r"\d", en("precio")))


def reconocer(table: ob.Table) -> Tuple[Optional[str], int]:
    """(tipo, posición del encabezado en `table`). Tipo None: no está claro, se pregunta.
    Posición -1: la tabla no tiene encabezado."""
    filas = [r for _, r in table]
    conocidas = sum(1 for r in filas if r and _clave_negocio(r[0]) and len([c for c in r if _limpio(c)]) > 1)
    if conocidas >= 2 and conocidas * 3 >= len(filas):
        cabeza = ob._header_norm(filas[0][0]) if filas[0] else ""
        return "negocio", 0 if cabeza in ("dato", "campo", "concepto", "informacion", "item") else -1
    for i, cells in enumerate(filas[:ONBOARDING_HEADER_SCAN_ROWS]):
        index, _, _, errors, _ = ob.map_headers("faq", cells)
        if len(index) + len(errors) == 2:
            return "faq", i
        if _es_encabezado(cells):
            ajena = {ob._header_norm(c) for c in cells} & ONBOARDING_NOT_CATALOG_HEADERS
            return (None if ajena else "catalogo"), i
    for i, cells in enumerate(filas[:ONBOARDING_HEADER_SCAN_ROWS]):
        llenas = [c for c in cells if _limpio(c)]
        if len(llenas) >= 2:
            return None, (-1 if any(_es_numero(c) for c in llenas) else i)
    return None, -1


# --- texto libre ----------------------------------------------------------------

_P = re.compile(r"^(?:p|pregunta|q)\s*\d*\s*[:.)-]\s*(.+)$", re.IGNORECASE)
_R = re.compile(r"^(?:r|respuesta|a)\s*\d*\s*[:.)-]\s*(.+)$", re.IGNORECASE)
# «Perno desde $700», «Tubo 2 x $1.000»: el monto no es el precio de una unidad. Se pregunta.
_PRECIO_CONDICIONADO = re.compile(r"(?i)[\s(]*\b(desde|hasta|entre|aprox\w*|\d+\s*(?:x|por))\W*$")
_CON_PRECIO = re.compile(r"^(?P<nombre>[^$]*[^\W\d_][^$]*?)[\s.…:·|–-]*(?P<precio>\$\s*\d[\d.,]*)$")


# «Costos de envío:», «Despacho a regiones:»: lo de abajo son datos del negocio.
_TITULO_DE_DATO = re.compile(r"\b(flete|fletes|" + "|".join(
    re.escape(ob._header_norm(p)) for _, ps in ONBOARDING_NEGOCIO_CLAVES.values() for p in ps) + r")\b")


# «Precios con despacho incluido:», «Productos con retiro:» encabezan una lista de productos.
_TITULO_DE_LISTA = re.compile(r"\b(productos?|catalogo|lista|con|sin|mas|incluy\w+|incluid\w+)\b")


def leer_texto(texto: str) -> Dict[str, List[Dict[str, Any]]]:
    """Preguntas con su respuesta, líneas «producto $precio» y lo demás como datos."""
    out: Dict[str, List[Dict[str, Any]]] = {"faq": [], "catalogo": [], "negocio": []}
    pregunta: Optional[Dict[str, Any]] = None
    titulo = ""
    seccion = ""          # «Despacho:» y debajo «Maipú $3.000»: son tarifas, no productos
    for n, cruda in enumerate(texto.splitlines(), start=1):
        linea = re.sub(r"^\s*(?:#{1,6}\s+|[-*•]\s+)", "", cruda)
        linea = _limpio(linea.replace("**", ""))
        if not linea:
            if not titulo:
                seccion = ""
            if pregunta and pregunta["respuesta"]:
                pregunta = None
            continue
        es_p = _P.match(linea)
        if es_p or linea.endswith("?"):
            pregunta = {"fila": n, "pregunta": es_p[1] if es_p else linea, "respuesta": ""}
            out["faq"].append(pregunta)
            continue
        if pregunta is not None:
            es_r = _R.match(linea)
            pregunta["respuesta"] = f"{pregunta['respuesta']} {es_r[1] if es_r else linea}".strip()
            continue
        if linea.endswith(":"):
            titulo = linea[:-1].strip()
            norm = ob._header_norm(titulo)
            seccion = titulo if _TITULO_DE_DATO.search(norm) and not _TITULO_DE_LISTA.search(norm) else ""
            continue
        precio = _CON_PRECIO.match(linea)
        if precio and seccion:
            out["negocio"].append({"fila": n, "dato": seccion, "valor": linea})
            titulo = ""
            continue
        if precio and not _clave_negocio(precio["nombre"].split()[0]):
            titulo = ""
            nombre, monto = precio["nombre"], precio["precio"]
            condicion = _PRECIO_CONDICIONADO.search(nombre)
            if condicion and nombre[:condicion.start()].strip(" .:-–|"):
                nombre, monto = nombre[:condicion.start()], f"{condicion[1]} {monto}"
            out["catalogo"].append({"fila": n, "nombre": nombre.strip(" .:-–|"),
                                    "precio": monto, "_linea_texto": linea})
            continue
        dato, sep, valor = linea.partition(": ")
        if titulo:
            dato, valor, titulo = titulo, linea, ""
        elif not (sep and len(dato) <= 40 and valor.strip()):
            dato, valor = "", linea
        out["negocio"].append({"fila": n, "dato": dato.strip(), "valor": valor.strip()})
    if len(out["catalogo"]) < ONBOARDING_TEXT_MIN_PRICES:
        out["negocio"] += [{"fila": r["fila"], "dato": "", "valor": r["_linea_texto"]} for r in out["catalogo"]]
        out["negocio"].sort(key=lambda r: r["fila"])
        out["catalogo"] = []
    return out


# --- identidad de cada fila -----------------------------------------------------

def _linea(tipo: str, row: Dict[str, Any]) -> str:
    return ob.render_section(tipo, [row]).split("\n\n")[2]


def _clave(tipo: str, row: Dict[str, Any]) -> str:
    if tipo == "catalogo":
        return ob._catalog_id(row)
    if tipo == "faq":
        return ob._key(row["pregunta"])
    return _clave_negocio(row.get("dato")) or ob._key(_linea("negocio", row)[2:])


def vigentes(tipo: str, ficha: str, precios: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Lo que el agente usa hoy, por clave, con su línea exacta para poder conservarla."""
    cuerpo = ob.section_text(ficha, tipo)
    cuerpo = cuerpo.rpartition(ob.markers(tipo)[1])[0] if cuerpo else ""
    lineas = [e.rstrip() for e in re.split(r"\n(?=- )", cuerpo) if e.startswith("- ")]
    out: Dict[str, Dict[str, Any]] = {}
    if tipo == "catalogo":
        for it in normalize_pricing(precios).get("items", []):
            row = {"nombre": it["name"], "precio": int(it["unit_price"]) if float(it["unit_price"]).is_integer()
                   else it["unit_price"], "unidad": it.get("unit") or "", "sku": it["id"]}
            suyas = [l for l in lineas if l.startswith(f"- {it['name']}: precio ")]
            if len(suyas) > 1:
                suyas = [l for l in suyas if f" SKU: {it['id']}.".lower() in l.lower()]
            # Un precio cambiado a mano deja la línea de la ficha vieja: no se conserva esa línea.
            if suyas and re.match(re.escape(f"- {it['name']}: precio {ob._clp(row['precio'])}") + r"(?![\d.]*\d)",
                                  suyas[0]):
                row["_linea"] = suyas[0]
            out[it["id"]] = row
    elif tipo == "faq":
        for l in lineas:
            p, _, r = l[2:].partition("\n")
            out[ob._key(p)] = {"pregunta": p, "respuesta": " ".join(r.split()), "_linea": l}
    else:
        for l in lineas:
            dato, sep, valor = l[2:].partition(": ")
            row = {"dato": dato, "valor": valor, "_linea": l} if sep and _clave_negocio(dato) else {
                "dato": "", "valor": l[2:], "_linea": l}
            out[_clave_negocio(row["dato"]) or ob._key(l[2:])] = row
    return out


def _titulo(tipo: str, row: Dict[str, Any]) -> str:
    if tipo == "catalogo":
        return row["nombre"]
    return row["pregunta"] if tipo == "faq" else (row.get("dato") or row["valor"])


def _valor(tipo: str, row: Dict[str, Any]) -> str:
    if tipo == "catalogo":
        return ob._clp(row["precio"]) if isinstance(row["precio"], int) else f"${row['precio']}"
    return row["respuesta"] if tipo == "faq" else row["valor"]


# --- el análisis ----------------------------------------------------------------

class _Analisis:
    def __init__(self, respuestas: Dict[str, str]):
        self.respuestas = respuestas
        self.preguntas: List[Dict[str, Any]] = []
        self.no_entran: List[Dict[str, Any]] = []
        self.filas: Dict[str, List[Dict[str, Any]]] = {t: [] for t in TIPOS}
        self.iva: Dict[str, Optional[bool]] = {}     # lo que dice cada columna de precio usada
        self.iva_dudosa: set = set()                 # listas que dicen las dos cosas: siempre se pregunta
        self.listas: Dict[str, str] = {}             # y de dónde salió, para nombrarla al preguntar

    def preguntar(self, qid: str, texto: str, opciones: List[Dict[str, str]], origen: str,
                  grupo: str, precio: bool = False) -> str:
        """Deja la pregunta en la lista y devuelve su respuesta ('' si falta o no sirve)."""
        dada = self.respuestas.get(qid, "")
        valida = dada in {o["valor"] for o in opciones}
        error = ""
        if dada and not valida and precio:
            try:
                ob.parse_clp(dada)
                valida = True
            except ValueError as e:
                error = str(e)
        elif dada and not valida:
            error = "esa opción ya no está disponible"
        self.preguntas.append({"id": qid, "grupo": grupo, "texto": texto, "origen": origen, "opciones": opciones,
                               "admite_precio": precio, "respuesta": dada if valida else "", "error": error})
        return dada if valida else ""

    def fuera(self, origen: str, texto: str, motivo: str) -> None:
        self.no_entran.append({"origen": origen, "texto": texto[:200], "motivo": motivo})

    def agregar(self, tipo: str, row: Dict[str, Any], origen: str) -> None:
        row["_origen"] = origen
        campos = [str(v) for k, v in row.items() if not k.startswith("_") and k not in ("fila", "precio")]
        # Por campo y juntos: una orden repartida entre dos columnas sigue siendo una orden.
        motivo = next((m for m in map(rechazo, campos + [" ".join(campos)]) if m), "")
        if motivo:
            self.fuera(origen, _titulo(tipo, row), motivo)
        else:
            self.filas[tipo].append(row)


def _nombre_columna(cells: List[Any], muestra: List[Any], i: int) -> str:
    titulo = _limpio(cells[i]) if i < len(cells) else ""
    if titulo:
        return titulo
    ejemplo = _limpio(muestra[i]) if i < len(muestra) else ""
    return f"Columna {chr(65 + i % 26)}" + (f" (ej.: {ejemplo[:30]})" if ejemplo else "")


def _elegir_columnas(a: _Analisis, hid: str, tipo: str, cells: List[Any], datos: ob.Table,
                     origen: str, info: Dict[str, Any]) -> Optional[Dict[str, int]]:
    """Qué columna es cada cosa. None mientras falte una respuesta o si se descartó la hoja."""
    index, _, _, _, avisos = ob.map_headers(tipo, cells)
    info["avisos"] += avisos
    ancho = min(max([len(cells)] + [len(r) for _, r in datos[:20]]), 26)
    muestra = datos[0][1] if datos else []
    def opciones(cols):
        return [{"valor": str(i), "etiqueta": _nombre_columna(cells, muestra, i)} for i in cols] + [
            {"valor": NO_USAR, "etiqueta": "Ninguna: no usar esta hoja"}]
    # El precio primero: es la única columna donde equivocarse cuesta plata.
    orden = ("precio", "nombre") if tipo == "catalogo" else ("pregunta", "respuesta")
    falta = False
    for col in orden:
        if col == "precio":
            candidatas = columnas_de_precio(cells)
            if len(candidatas) == 1 and (index.get("precio") == candidatas[0] or not
                                         set(ob._header_norm(cells[candidatas[0]]).split()) - ONBOARDING_PRICE_PLAIN_WORDS):
                index["precio"] = candidatas[0]
                continue
            index.pop("precio", None)
            texto = ("¿Cuál de estas columnas es el precio que el agente debe decir, en pesos?" if candidatas else
                     "No encontré la columna del precio. ¿Cuál es el precio que el agente debe decir, en pesos?")
        else:
            if col in index:
                continue
            candidatas = [i for i, c in enumerate(cells) if ob._header_norm(c) in
                          {ob._header_norm(x) for x in (col, *ob.ONBOARDING_COLUMN_ALIASES[tipo].get(col, ()))}]
            texto = {"nombre": "¿Qué columna tiene el nombre del producto?",
                     "pregunta": "¿Qué columna tiene la pregunta?",
                     "respuesta": "¿Qué columna tiene la respuesta?"}[col]
        usadas = {index[c] for c in orden if c in index}
        cols = candidatas or [i for i in range(ancho) if i not in usadas]
        dada = a.preguntar(f"{hid}:col:{col}", texto, opciones(cols), origen, "columnas")
        if dada == NO_USAR:
            return None
        if not dada:
            falta = True
            continue
        # La columna elegida deja de ser cualquier otra cosa («Descripción» puede ser el nombre).
        index = {k: v for k, v in index.items() if v != int(dada)}
        index[col] = int(dada)
    return None if falta else index


def _catalogo(a: _Analisis, hid: str, origen: str, index: Dict[str, int], cells: List[Any],
              datos: ob.Table, info: Dict[str, Any], es_csv: bool, notas: List[str]) -> None:
    # Las respuestas sobre precios valen para ESA columna: si se elige otra, se pregunta de nuevo.
    columna = index["precio"]
    pid = f"{hid}c{columna}"
    notas = notas + [ll[0] for ll in ([c for c in map(_limpio, raw) if c] for _, raw in datos) if len(ll) == 1]
    a.iva[pid], contradice = _iva_de_la_lista(cells[columna] if columna < len(cells) else "", notas)
    if contradice:
        a.iva_dudosa.add(pid)
    a.listas[pid] = origen
    titulos: List[str] = []
    ilegibles: List[Tuple[int, Dict[str, Any], Any, str]] = []
    listas: List[Dict[str, Any]] = []
    encabezado = [_limpio(c) for c in cells]
    nombres = [_limpio(raw[index["nombre"]]) for _, raw in datos if index["nombre"] < len(raw)]
    todo_mayusculas = sum(n.isupper() for n in nombres) * 2 > len(nombres)
    otra_tabla = 0
    for fila, raw in datos:
        limpias = [_limpio(c) for c in raw]
        llenas = [c for c in limpias if c]
        if not llenas:
            continue
        if [ob._header_norm(c) for c in limpias if c] == [ob._header_norm(c) for c in encabezado if c]:
            otra_tabla = 0
            continue
        donde = f"{origen}, fila {fila}"
        # Otra tabla más abajo, con otras columnas: sus precios pueden ser otra cosa (USD, costo).
        if _empieza_otra_tabla(raw, index):
            otra_tabla = fila
        if otra_tabla:
            if fila != otra_tabla:
                a.fuera(donde, " · ".join(llenas), f"está en otra tabla que empieza en la fila {otra_tabla} con "
                        "otras columnas; ponla en su propia hoja y súbela otra vez")
            continue
        row: Dict[str, Any] = {"fila": fila}
        for col in ONBOARDING_COLUMNS["catalogo"]:
            i = index.get(col)
            row[col] = limpias[i] if i is not None and i < len(limpias) else ""
        crudo = raw[index["precio"]] if index["precio"] < len(raw) else ""
        if ob._header_norm(row["nombre"] or llenas[0]) in ONBOARDING_SUMMARY_ROWS:
            a.fuera(donde, llenas[0], "es una fila de total, no un producto")
            continue
        if es_csv and any(limpias[len(cells):]):
            a.fuera(donde, " · ".join(llenas)[:200],
                    "trae más columnas que el encabezado; pon entre comillas el texto que lleva comas")
            continue
        # «FIJACIONES» sola en su fila es un título. «Martillo» sin precio es un producto en duda.
        # En una lista escrita entera en mayúsculas no se distinguen: también se pregunta.
        if len(llenas) == 1 and not row["precio"] and (
                not row["nombre"] or (llenas[0].isupper() and not todo_mayusculas)
                or _iva_de_nota(llenas[0])):          # «Precios + IVA» al pie: una nota
            titulos.append(llenas[0])
            continue
        if not row["nombre"]:
            a.fuera(donde, " · ".join(llenas)[:200], "no tiene nombre de producto")
            continue
        try:
            row["precio"] = ob.parse_clp(crudo)
            listas.append(row)
        except ValueError as e:
            ilegibles.append((fila, row, _limpio(crudo), str(e)))
    if titulos:
        info["avisos"].append("estas filas tienen un solo dato y ningún precio, así que se leyeron como títulos y no "
                              f"como productos: {', '.join(titulos[:8])}" + ("…" if len(titulos) > 8 else ""))
    if len(ilegibles) > ONBOARDING_MAX_ROW_QUESTIONS:
        ejemplos = ", ".join(f"{r['nombre']} («{crudo or 'vacío'}»)" for _, r, crudo, _ in ilegibles[:4])
        dada = a.preguntar(f"{pid}:sin_precio", f"{len(ilegibles)} productos no tienen un precio claro: {ejemplos}… "
                           "¿Los dejo fuera? Si no, corrígelos en la planilla y súbela otra vez.",
                           [{"valor": OMITIR, "etiqueta": "Dejarlos fuera"}], origen, "precios")
        if dada == OMITIR:
            for fila, row, crudo, motivo in ilegibles:
                a.fuera(f"{origen}, fila {fila}", row["nombre"], "sin precio claro; lo dejaste fuera")
    else:
        for fila, row, crudo, motivo in ilegibles:
            dice = f"dice «{crudo[:60]}»" if crudo not in _VACIO else "no tiene precio"
            dada = a.preguntar(f"{pid}:precio:{fila}", f"«{row['nombre']}» {dice}. ¿Cuál es su precio?",
                               [{"valor": OMITIR, "etiqueta": "Dejar fuera este producto"}],
                               f"{origen}, fila {fila}", "precios", precio=True)
            if dada == OMITIR:
                a.fuera(f"{origen}, fila {fila}", row["nombre"], "sin precio claro; lo dejaste fuera")
            elif dada:
                row["precio"] = ob.parse_clp(dada)
                listas.append(row)
    bajos = [r for r in listas if r["precio"] < ONBOARDING_PRICE_ASK_BELOW_CLP
             and f"{pid}:precio:{r['fila']}" not in a.respuestas]
    if bajos:
        ejemplos = ", ".join(f"{r['nombre']} {ob._clp(r['precio'])}" for r in bajos[:4])
        dada = a.preguntar(f"{pid}:bajos", f"{len(bajos)} producto{'s' if len(bajos) > 1 else ''} "
                           f"con precio menor a {ob._clp(ONBOARDING_PRICE_ASK_BELOW_CLP)}: {ejemplos}. "
                           "¿Es el precio real en pesos?",
                           [{"valor": "si", "etiqueta": "Sí, es el precio en pesos"},
                            {"valor": OMITIR, "etiqueta": "No: dejarlos fuera"}], origen, "precios")
        if dada == OMITIR:
            for r in bajos:
                a.fuera(f"{origen}, fila {r['fila']}", r["nombre"], "precio en duda; lo dejaste fuera")
            listas = [r for r in listas if r not in bajos]
    listas.sort(key=lambda r: r["fila"])
    for row in listas:
        row["_lista"] = pid
        a.agregar("catalogo", row, f"{origen}, fila {row['fila']}")
    if otra_tabla:
        # Se confirma: dejar productos fuera sin que nadie lo note también es un error.
        a.preguntar(f"{pid}:otra_tabla:{otra_tabla}", f"En la fila {otra_tabla} parece empezar otra tabla, con otras "
                    "columnas. Lo que sigue no entra. Si son productos de esta lista, corrige la planilla y súbela otra vez.",
                    [{"valor": OMITIR, "etiqueta": "De acuerdo, dejar fuera esa tabla"}], origen, "hojas")


def _hoja_tabla(a: _Analisis, hid: str, origen: str, hoja: Dict[str, Any], info: Dict[str, Any]) -> None:
    table = [(n, r) for n, r in hoja["table"] if any(_limpio(c) for c in r)]
    info["filas"] = len(table)
    if not table:
        info["motivo"] = "está vacía"
        return
    tipo, pos = reconocer(table)
    info["reconocido"] = tipo
    elegido = a.respuestas.get(f"{hid}:tipo", "")
    if tipo is None:
        columnas = ", ".join(f"«{c}»" for c in (_limpio(x) for x in table[max(pos, 0)][1]) if c)
        elegido = a.preguntar(f"{hid}:tipo", f"No estoy seguro de qué es esta hoja. Trae: {columnas[:200]}. ¿Qué es?",
                              _OPCIONES_TIPO, origen, "hojas")
        if not elegido:
            return
    elif elegido not in TIPOS + (NO_USAR,):
        elegido = tipo
    if elegido == NO_USAR:
        info["motivo"] = "elegiste no usarla"
        return
    if elegido == "negocio" and tipo != "negocio":
        pos = -1
    elif elegido != "negocio" and tipo == "negocio":
        pos = 0
    info["kind"] = elegido
    cells = table[pos][1] if pos >= 0 else []
    datos = table[pos + 1:]
    if pos > 0:
        info["avisos"].append(f"el encabezado está en la fila {table[pos][0]}; lo de más arriba no se usó")
    if len(datos) > ONBOARDING_MAX_ROWS:
        info["kind"], info["motivo"] = None, f"trae más de {ONBOARDING_MAX_ROWS} filas"
        return
    if elegido == "negocio":
        for fila, raw in datos:
            llenas = [c for c in (_limpio(x) for x in raw) if c]
            dato, valor = (llenas[0], " · ".join(llenas[1:])) if len(llenas) > 1 else ("", llenas[0])
            a.agregar("negocio", {"fila": fila, "dato": dato.rstrip(": "), "valor": valor}, f"{origen}, fila {fila}")
        return
    index = _elegir_columnas(a, hid, elegido, cells, datos, origen, info)
    if index is None:
        if any(a.respuestas.get(f"{hid}:col:{c}") == NO_USAR for c in ONBOARDING_COLUMNS[elegido]):
            info["kind"], info["motivo"] = None, "elegiste no usarla"
        return
    info["columnas"] = [{"encabezado": _nombre_columna(cells, [], i), "columna": c} for c, i in index.items()]
    info["ignoradas"] = [_limpio(c) for i, c in enumerate(cells) if i not in index.values() and _limpio(c)]
    if elegido == "catalogo":
        _catalogo(a, hid, origen, index, cells, datos, info, bool(hoja.get("csv")),
                  [_limpio(c) for _, raw in table[:max(pos, 0)] for c in raw])
        return
    for fila, raw in datos:
        limpias = [_limpio(c) for c in raw]
        donde = f"{origen}, fila {fila}"
        p, r = (limpias[index[c]] if index[c] < len(limpias) else "" for c in ("pregunta", "respuesta"))
        if hoja.get("csv") and any(limpias[len(cells):]):
            a.fuera(donde, p or r, "trae más columnas que el encabezado; pon entre comillas el texto que lleva comas")
        elif p and r:
            a.agregar("faq", {"fila": fila, "pregunta": p, "respuesta": r}, donde)
        elif p or r:
            a.fuera(donde, p or r, "le falta la respuesta" if p else "le falta la pregunta")


def _hoja_texto(a: _Analisis, hid: str, origen: str, hoja: Dict[str, Any], info: Dict[str, Any]) -> None:
    info["reconocido"] = "texto"
    if a.respuestas.get(f"{hid}:tipo") == NO_USAR:
        info["motivo"] = "elegiste no usarla"
        return
    partes = leer_texto(hoja["texto"])
    info["kind"] = "texto"
    info["filas"] = sum(len(v) for v in partes.values())
    if partes["catalogo"]:
        tabla = [(r["fila"], [r["nombre"], r["precio"]]) for r in partes["catalogo"]]
        info["avisos"].append(f"{len(tabla)} líneas con precio se leyeron como productos")
        _catalogo(a, hid, origen, {"nombre": 0, "precio": 1}, [], tabla, info, False,
                  [f"{r['dato']} {r['valor']}" for r in partes["negocio"]])
    for r in partes["faq"]:
        donde = f"{origen}, línea {r['fila']}"
        if r["respuesta"]:
            a.agregar("faq", r, donde)
        else:
            a.fuera(donde, r["pregunta"], "le falta la respuesta")
    for r in partes["negocio"]:
        a.agregar("negocio", r, f"{origen}, línea {r['fila']}")


def _unir(a: _Analisis, tipo: str) -> Dict[str, Dict[str, Any]]:
    """Una fila por clave. Repetidas iguales se juntan; distintas, se pregunta cuál vale."""
    if tipo == "catalogo":
        # El mismo producto con SKU en una lista y sin SKU en otra es uno solo.
        con_sku: Dict[str, Dict[str, str]] = {}
        for row in a.filas[tipo]:
            if row.get("sku"):
                con_sku.setdefault(ob._key(row["nombre"]), {})[_clave(tipo, row)] = row["sku"]
        for row in a.filas[tipo]:
            suyos = con_sku.get(ob._key(row["nombre"]), {})
            if not row.get("sku") and len(suyos) == 1:
                row["sku"] = next(iter(suyos.values()))
    grupos: Dict[str, List[Dict[str, Any]]] = {}
    for row in a.filas[tipo]:
        grupos.setdefault(_clave(tipo, row), []).append(row)
    out: Dict[str, Dict[str, Any]] = {}
    for clave, rows in grupos.items():
        if tipo == "negocio" and len(rows) > 1:
            # «Horario: lunes…» y «Horario: sábado…» en la misma fuente se complementan.
            juntas: Dict[str, Dict[str, Any]] = {}
            for r in rows:
                base = juntas.setdefault(r["_origen"].rpartition(", ")[0], dict(r))
                if r["valor"] not in base["valor"]:
                    base["valor"] += " · " + r["valor"]
            rows = list(juntas.values())
        def firma(r):
            return ((r["nombre"].casefold(), r["precio"]) if tipo == "catalogo" else ob._key(_valor(tipo, r)))
        distintas = {firma(r): r for r in reversed(rows)}
        if len(distintas) == 1:
            out[clave] = rows[0]
            continue
        opciones = [{"valor": str(n), "etiqueta": f"{(_titulo(tipo, r) + ': ') if tipo == 'catalogo' else ''}"
                     f"{_valor(tipo, r)[:160]} ({r['_origen']})"} for n, r in enumerate(rows)
                    if distintas[firma(r)] is r]
        # El id lleva las opciones: si la persona corrige otra cosa y cambian, se vuelve a preguntar.
        huella = hashlib.sha256("|".join(o["etiqueta"] for o in opciones).encode()).hexdigest()[:8]
        dada = a.preguntar(f"repetido:{tipo}:{clave[:60]}:{huella}",
                           f"«{_titulo(tipo, rows[0])}» aparece más de una vez con datos distintos. ¿Cuál vale?",
                           opciones, NOMBRES[tipo], "repetidos")
        if dada:
            out[clave] = rows[int(dada)]
            for r in rows:
                if firma(r) != firma(rows[int(dada)]):
                    a.fuera(r["_origen"], f"{_titulo(tipo, r)}: {_valor(tipo, r)}", "repetido; elegiste el otro")
    return out


def _emparejar_por_nombre(nuevas: Dict[str, Dict[str, Any]], hoy: Dict[str, Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Reimportar una lista que ganó o perdió la columna SKU no duplica: si a uno de los dos
    lados le falta el SKU y el nombre es único en ambos, es el mismo producto."""
    def por_nombre(filas):
        out: Dict[str, List[str]] = {}
        for k, r in filas.items():
            out.setdefault(ob._key(r["nombre"]), []).append(k)
        return out
    aqui, alla = por_nombre(nuevas), por_nombre(hoy)
    out = {}
    for k, r in nuevas.items():
        nombre = ob._key(r["nombre"])
        actual = alla.get(nombre, [])
        if k not in hoy and len(actual) == 1 and actual[0] not in nuevas and len(aqui[nombre]) == 1:
            vigente = hoy[actual[0]]
            if not r.get("sku"):
                k, r = actual[0], {**r, "sku": vigente["sku"]}
            elif actual[0] == ob._catalog_id({"nombre": vigente["nombre"]}):
                k = actual[0]
        out[k] = r
    return out


def _comparar(a: _Analisis, tipo: str, nuevas: Dict[str, Dict[str, Any]], hoy: Dict[str, Dict[str, Any]],
              con_iva: Optional[bool] = None, declarado: Optional[bool] = None, moneda: str = "CLP"
              ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Las filas finales de la sección y qué cambia frente a lo vigente. `con_iva` es lo que
    dicen los precios nuevos y `declarado` lo de los vigentes: conviven solo si coinciden."""
    de_hoy: List[str] = []       # precios vigentes que se mantienen aunque el producto venga
    if tipo == "catalogo":
        nuevas = _emparejar_por_nombre(nuevas, hoy)
    if tipo == "catalogo" and moneda == "CLP":
        saltos = {k: r for k, r in nuevas.items() if k in hoy and hoy[k]["precio"] and not
                  1 / ONBOARDING_PRICE_JUMP_FACTOR < r["precio"] / hoy[k]["precio"] < ONBOARDING_PRICE_JUMP_FACTOR}
        if saltos:
            ejemplos = ", ".join(f"{r['nombre']} de {_valor(tipo, hoy[k])} a {_valor(tipo, r)}"
                                 for k, r in list(saltos.items())[:4])
            huella = hashlib.sha256(json.dumps({k: r["precio"] for k, r in saltos.items()},
                                               sort_keys=True).encode()).hexdigest()[:8]
            dada = a.preguntar(f"saltos:{huella}", f"{len(saltos)} precio{'s cambian' if len(saltos) > 1 else ' cambia'} "
                               f"muchísimo: {ejemplos}. ¿Es correcto?",
                               [{"valor": "si", "etiqueta": "Sí, usar los nuevos"},
                                {"valor": "actual", "etiqueta": "No: mantener los de hoy"}], NOMBRES[tipo], "precios")
            if dada == "actual":
                nuevas = {**nuevas, **{k: hoy[k] for k in saltos}}
                de_hoy = list(saltos)
    faltantes = [k for k in hoy if k not in nuevas]
    conservar = quitar_faltantes = False
    if nuevas and faltantes:
        ejemplos = ", ".join(_titulo(tipo, hoy[k])[:60] for k in faltantes[:4])
        ajena = tipo == "catalogo" and moneda != "CLP"      # sus números no son pesos: no se mezclan
        opciones = [{"valor": "quitar", "etiqueta": "Quitarlos: esto es la lista completa"}]
        if not ajena:
            opciones.insert(0, {"valor": "conservar", "etiqueta": "Conservarlos y sumar lo nuevo"})
        dada = a.preguntar(f"actuales:{tipo}", f"El agente hoy usa {len(faltantes)} de «{NOMBRES[tipo]}» que no "
                           f"vienen en lo que subiste: {ejemplos}{'…' if len(faltantes) > 4 else ''}. "
                           + (f"Están en {moneda} y lo nuevo en pesos: no se pueden mezclar." if ajena else "¿Qué hago?"),
                           opciones, NOMBRES[tipo], "actuales")
        conservar, quitar_faltantes = dada == "conservar", dada == "quitar"
    quedan = de_hoy + (faltantes if conservar else [])
    if quedan and con_iva is not None and con_iva != declarado:
        nuevo = "con IVA incluido" if con_iva else "netos (sin IVA)"
        quitar = {"valor": "quitar", "etiqueta": "Quitarlos y usar solo los precios nuevos"}
        if declarado is None:
            texto = f"Los precios nuevos son {nuevo}. ¿También los que el agente ya tenía y se mantienen ({len(quedan)})?"
            opciones = [{"valor": "si", "etiqueta": "Sí, también"}, quitar]
        else:
            texto = (f"Lo que se mantiene del catálogo actual (productos: {len(quedan)}) tiene precios "
                     f"{'netos (sin IVA)' if con_iva else 'con IVA incluido'} y los nuevos son {nuevo}. El agente usa "
                     "una sola regla para todo el catálogo: quítalos, o vuelve y sube todo con el mismo tipo de precio.")
            opciones = [quitar]
        if a.preguntar(f"iva_vigentes:{'si' if con_iva else 'no'}:{len(quedan)}", texto, opciones,
                       NOMBRES[tipo], "precios") == "quitar":
            conservar, quitar_faltantes = False, True
            nuevas = {k: r for k, r in nuevas.items() if k not in de_hoy}
            faltantes = [k for k in hoy if k not in nuevas]
    # Se conserva el orden vigente; lo nuevo va al final. Así una corrección no reordena la ficha.
    finales = {k: nuevas.get(k, hoy[k]) for k in hoy if k in nuevas or conservar}
    finales.update({k: r for k, r in nuevas.items() if k not in finales})
    if tipo == "negocio":
        finales = dict(sorted(finales.items(), key=lambda kv: kv[0] != "descripcion"))
    alta = [k for k in nuevas if k not in hoy]
    cambian = [k for k in nuevas if k in hoy and _linea(tipo, nuevas[k]) != _linea(tipo, hoy[k])]
    def ver(k, r):
        return {"titulo": _titulo(tipo, r), "valor": _valor(tipo, r)}
    return (list(finales.values()) if nuevas else []), {
        "total": len(finales) if nuevas else len(hoy), "hoy": len(hoy), "recibidas": len(nuevas),
        "nuevas": len(alta), "cambian": len(cambian), "sin_cambio": len(nuevas) - len(alta) - len(cambian),
        "se_quitan": len(faltantes) if quitar_faltantes and nuevas else 0,
        "muestra": [{**ver(k, r), "detalle": " · ".join(str(r[c]) for c in ("unidad", "categoria", "sku", "stock",
                                                                                "descripcion") if r.get(c))
                     if tipo == "catalogo" else "", "estado": "nueva" if k in alta else
                     "cambia" if k in cambian else "igual"} for k, r in list(nuevas.items())[:ONBOARDING_MAX_DETAIL]],
        "detalle_cambios": [{"titulo": _titulo(tipo, nuevas[k]), "antes": _linea(tipo, hoy[k])[2:],
                             "ahora": _linea(tipo, nuevas[k])[2:]} for k in cambian[:ONBOARDING_MAX_DETAIL]],
        "detalle_se_quitan": [_titulo(tipo, hoy[k]) for k in faltantes[:ONBOARDING_MAX_DETAIL]]
                             if quitar_faltantes and nuevas else [],
    }


def _iva(a: _Analisis, declarado: Optional[bool]) -> Optional[bool]:
    """¿Los precios nuevos incluyen IVA? Lo dice el encabezado, o ya estaba declarado y nada lo
    contradice; si no, se pregunta. Suponerlo mal es decir un precio 19 % equivocado.
    El agente tiene UNA regla para todo el catálogo: una lista con IVA y otra neta no se
    mezclan ni se convierten; la persona elige una y la otra queda fuera, a la vista."""
    usadas = {r["_lista"] for r in a.filas["catalogo"]}
    por = {k: v for k, v in a.iva.items() if k in usadas}
    if not por:
        return declarado
    def confirmar(listas: List[str]) -> Optional[bool]:
        cuales = "del catálogo" if len(listas) == len(por) else "de " + ", ".join(f"«{a.listas[k]}»" for k in listas)
        dada = a.preguntar("iva:" + ".".join(listas), f"¿Los precios {cuales} ya incluyen IVA?",
                           [{"valor": "si", "etiqueta": "Sí, es el precio final"},
                            {"valor": "no", "etiqueta": "No, son precios netos"}], NOMBRES["catalogo"], "precios")
        return {"si": True, "no": False}.get(dada)
    mudas = [k for k, v in por.items() if v is None]
    if len(mudas) == len(por) and declarado is not None and not a.iva_dudosa & set(mudas):
        return declarado
    if mudas:
        dicho = confirmar(mudas)
        if dicho is None:
            return None
        por.update({k: dicho for k in mudas})
    if len(set(por.values())) == 1:
        unico = next(iter(por.values()))
        return unico if mudas or declarado in (None, unico) else confirmar(list(por))
    def nombres(valor: bool) -> str:
        return ", ".join(f"«{a.listas[k]}»" for k, v in por.items() if v is valor)
    elegida = {"si": True, "no": False}.get(a.preguntar(
        "iva_mezcla:" + ".".join(f"{k}{'s' if v else 'n'}" for k, v in por.items()),
        f"Hay precios con IVA incluido ({nombres(True)}) y precios netos ({nombres(False)}). El agente usa una sola "
        "regla para todo el catálogo. ¿Con cuáles sigo? Para usar todos, deja la planilla con un solo tipo de precio.",
        [{"valor": "si", "etiqueta": "Solo los que incluyen IVA"}, {"valor": "no", "etiqueta": "Solo los netos"}],
        NOMBRES["catalogo"], "precios"))
    if elegida is None:
        return None
    for r in a.filas["catalogo"]:
        if por[r["_lista"]] is not elegida:
            a.fuera(r["_origen"], f"{r['nombre']}: {_valor('catalogo', r)}",
                    ("precio con IVA" if por[r["_lista"]] else "precio neto") + "; elegiste usar solo los otros")
    a.filas["catalogo"] = [r for r in a.filas["catalogo"] if por[r["_lista"]] is elegida]
    return elegida


def huella(ficha: str, precios: Dict[str, Any]) -> str:
    """Identifica lo vigente. Si cambia entre la vista previa y el confirmar, se vuelve a mostrar."""
    base = [ob.section_text(ficha or "", t) for t in TIPOS] + [normalize_pricing(precios)]
    return hashlib.sha256(json.dumps(base, sort_keys=True, default=str).encode()).hexdigest()


def analizar(fuentes: List[Dict[str, Any]], respuestas: Dict[str, str], ficha: str,
             precios: Dict[str, Any], iva_declarado: Optional[bool] = None) -> Dict[str, Any]:
    """Todo lo que la pantalla muestra, más `filas` (lo que se aplicaría). No escribe nada.
    `iva_declarado`: la regla `precios_con_iva` si el negocio ya la definió; None si no."""
    ficha = ficha or ""
    ob._validate_sections(ficha)
    a = _Analisis(respuestas)
    vistas = []
    for f, fuente in enumerate(fuentes):
        vista = {"nombre": fuente["nombre"], "origen": fuente["origen"], "error": fuente["error"], "hojas": []}
        for h, hoja in enumerate(fuente["hojas"]):
            hid = f"f{f}h{h}"
            nombre = _limpio(hoja["nombre"])[:80]
            info = {"id": hid, "nombre": nombre, "kind": None, "reconocido": None, "filas": 0, "columnas": [],
                    "ignoradas": [], "avisos": [], "motivo": hoja["error"]}
            origen = f"{fuente['nombre']} › {nombre}" if nombre else fuente["nombre"]
            if hoja["oculta"]:
                info["motivo"] = "está oculta y no se leyó; muéstrala en la planilla si quieres usarla"
            elif not hoja["error"]:
                (_hoja_texto if "texto" in hoja else _hoja_tabla)(a, hid, origen, hoja, info)
            vista["hojas"].append(info)
        vistas.append(vista)

    for clave, (etiqueta, _) in ONBOARDING_NEGOCIO_CLAVES.items():
        texto = _limpio(respuestas.get(f"falta:{clave}", ""))
        if texto:
            a.agregar("negocio", {"fila": 0, "dato": etiqueta, "valor": texto}, "Escrito aquí, " + etiqueta)

    filas: Dict[str, List[Dict[str, Any]]] = {}
    entendido: Dict[str, Any] = {}
    moneda = str(normalize_pricing(precios).get("currency") or "CLP").upper()
    con_iva = _iva(a, iva_declarado)       # antes de unir: puede dejar fuera una lista entera
    for tipo in TIPOS:
        filas[tipo], entendido[tipo] = _comparar(a, tipo, _unir(a, tipo), vigentes(tipo, ficha, precios),
                                                 con_iva, iva_declarado, moneda)
    if not filas["catalogo"]:
        con_iva = iva_declarado

    por_nombre: Dict[str, set] = {}
    for r in filas["catalogo"]:
        por_nombre.setdefault(ob._key(r["nombre"]), set()).add(r["precio"])
    iguales = [n for n, p in por_nombre.items() if len(p) > 1]
    avisos = [f"hay productos con el mismo nombre y precios distintos (por ejemplo «{iguales[0]}»): agrega la "
              "medida o el formato al nombre para que el agente no los confunda"] if iguales else []

    # Lo que falta se busca en lo que quedaría en la ficha, venga de donde venga.
    texto_final = ob._header_norm(" ".join(
        [ob.manual_text(ficha)] + [_linea(t, r) for t in ("negocio", "faq") for r in
                                   (filas[t] or vigentes(t, ficha, precios).values())]))
    faltan = []
    for clave, (etiqueta, palabras) in ONBOARDING_NEGOCIO_CLAVES.items():
        escrito = _limpio(respuestas.get(f"falta:{clave}", ""))
        esta = any(re.search(rf"\b{re.escape(ob._header_norm(p))}\b", texto_final) for p in palabras)
        if clave == "descripcion":   # una presentación rara vez dice «descripción»: basta una frase suelta
            esta = esta or bool(ob.manual_text(ficha)) or any(
                not r.get("dato") and len(r["valor"]) >= 40
                for r in (filas["negocio"] or vigentes("negocio", ficha, precios).values()))
        if escrito or not esta:
            faltan.append({"clave": clave, "etiqueta": etiqueta, "respuesta": escrito,
                           "error": rechazo(escrito) if escrito else ""})

    pendientes = sum(1 for p in a.preguntas if not p["respuesta"])
    cambia = con_iva != iva_declarado or any(e["nuevas"] or e["cambian"] or e["se_quitan"] for e in entendido.values())
    return {"fuentes": vistas, "preguntas": a.preguntas, "pendientes": pendientes, "entendido": entendido,
            "no_entran": a.no_entran[:ONBOARDING_MAX_DETAIL], "no_entran_total": len(a.no_entran),
            "faltan": faltan, "avisos": avisos, "hay_cambios": cambia,
            "precios_con_iva": con_iva,
            "puede_aplicar": cambia and not pendientes, "filas": filas}


def aplicar(memory: Any, client: str, resultado: Dict[str, Any], motivo: str,
            price_normalizer=normalize_pricing) -> Dict[str, Any]:
    """Escribe lo confirmado en UNA versión de la ficha y, si hay catálogo, la lista de
    precios. Lo escrito a mano no se toca. No guarda a disco: eso es de quien llama."""
    datos = client_data(memory, client)
    ficha = datos.knowledge()
    for tipo in TIPOS:
        rows = resultado["filas"][tipo]
        if not rows:
            continue
        bloque = ob.render_section(tipo, rows)
        # El comienzo de la ficha es lo que el agente lee siempre: sin texto propio delante,
        # ahí van los datos del negocio y no el primer producto del catálogo.
        if tipo == "negocio" and ficha and not ob.section_text(ficha, tipo) and not ob.manual_text(ficha):
            ficha = bloque + "\n\n" + ficha
        else:
            ficha = ob.replace_section(ficha, tipo, bloque)
    precios = None
    if resultado["filas"]["catalogo"]:
        previo = datos.price_raw() or {}
        precios = price_normalizer({"currency": "CLP", "iva_rate": previo.get("iva_rate"),
                                    "items": ob.pricing_items(resultado["filas"]["catalogo"])})
        if len(precios["items"]) != len(resultado["filas"]["catalogo"]):
            raise OnboardingError(409, "la lista de precios no quedó completa; no se aplicó nada")
        memory.set_client_pricing(client, precios)
        # Queda declarado: así el agente dice «IVA incluido» o «más IVA», y el presupuesto calcula igual.
        reglas = memory.clients.get(client, {}).get("reglas")
        memory.set_client_reglas(client, {**(reglas if isinstance(reglas, dict) else {}),
                                          "precios_con_iva": resultado["precios_con_iva"]})
    entrada = memory.set_client_knowledge(client, ficha, motivo=motivo)
    return {"version": entrada["version"], "chars": entrada["chars"],
            "aplicadas": {t: len(resultado["filas"][t]) for t in TIPOS},
            "pricing_items": len(precios["items"]) if precios else None}
