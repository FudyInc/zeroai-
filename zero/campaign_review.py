"""Análisis con Claude de los anuncios ya pagados, para decidir qué volver a publicar.

Las cuentas y comparaciones se hacen aquí; Claude interpreta, mira las portadas y propone.
Cualquier cifra suya que no venga de Meta se descarta antes de llegar a la pantalla. Cada
análisis gasta saldo: se guarda, y con los mismos datos se devuelve el guardado.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import statistics
import tempfile
import threading
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config
from .agents.mediabuyer import _NUM_RE, _coincide, _lecturas
from .backends import CampaignsBackend, MotorCaido, extract_json

_ROOT = Path(__file__).resolve().parents[1]
_PROMPT = _ROOT / "prompts" / "campaign_review.md"
_IMAGE_HOSTS = (".fbcdn.net", ".cdninstagram.com")
_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
_IMAGE_MAX_BYTES = 3_000_000
_TIPOS = {"VIDEO": "video", "IMAGE": "imagen", "CAROUSEL_ALBUM": "carrusel", "REELS": "video"}
_NOTAS = {"ABOVE_AVERAGE": "sobre el promedio", "AVERAGE": "promedio",
          "BELOW_AVERAGE_35": "bajo el promedio (35% inferior)",
          "BELOW_AVERAGE_20": "bajo el promedio (20% inferior)",
          "BELOW_AVERAGE_10": "bajo el promedio (10% inferior)"}
# Nombres de Meta en español; lo que no esté aquí se muestra tal cual.
_SEGMENTOS = {
    "facebook · feed": "Facebook, inicio", "facebook · facebook_reels": "Facebook, reels",
    "facebook · facebook_stories": "Facebook, historias", "facebook · search": "Facebook, búsqueda",
    "facebook · marketplace": "Facebook, Marketplace", "instagram · feed": "Instagram, inicio",
    "instagram · instagram_reels": "Instagram, reels", "instagram · instagram_stories": "Instagram, historias",
    "whatsapp · status": "WhatsApp, estados", "male": "hombres", "female": "mujeres", "unknown": "sin género",
}
_CAMPOS = {"inicio", "portada", "texto", "titulo", "llamado", "publico", "ubicacion"}
_COPY_FIELDS = {"texto", "titulo", "llamado"}   # su propuesta termina publicada tal cual
_PIECE_ID = re.compile(r"\bP\d+\b")
_QUOTED = re.compile(r"«[^»]*»|“[^”]*”|\"[^\"]*\"")
_TEMAS = {"ubicacion", "edad", "region"}
_locks: Dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


class ReviewError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


# --- guardado ---------------------------------------------------------------

def _path(client: str) -> Path:
    base = Path(os.environ.get("ZERO_CAMPAIGN_REVIEWS_DIR") or _ROOT / ".runtime" / "campaign-reviews")
    return base / (hashlib.sha256(client.encode()).hexdigest()[:24] + ".json")


def load(client: str) -> Optional[Dict[str, Any]]:
    try:
        saved = json.loads(_path(client).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return saved if isinstance(saved, dict) and saved.get("client") == client else None


def _save(client: str, review: Dict[str, Any]) -> None:
    path = _path(client)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(review, f, ensure_ascii=False)
    os.replace(tmp, path)


# --- cuentas ----------------------------------------------------------------

def _cost(spend: int, count: Optional[int]) -> Optional[int]:
    return round(spend / count) if count else None


def _clear(s1: int, n1: int, s2: int, n2: int) -> bool:
    """¿La diferencia de conversaciones por peso supera el azar? (dos tasas de Poisson)"""
    if not (s1 and s2 and n1 + n2):
        return False
    error = (n1 / s1 ** 2 + n2 / s2 ** 2) ** 0.5
    return abs(n1 / s1 - n2 / s2) / error >= config.CAMPAIGN_REVIEW_CLEAR_Z


def _name(text: str, kind: str) -> str:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return first[:80] or f"{kind.capitalize()} sin texto"


def pieces(ads: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Agrupa los anuncios por publicación: relanzar el mismo post no es otra pieza."""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for ad in ads:
        groups.setdefault(ad.get("post_id") or ad["ad_id"], []).append(ad)
    out = []
    for group in groups.values():
        total = lambda key: sum(int(a.get(key) or 0) for a in group)
        post = next((a["post"] for a in group if a.get("post")), None)
        creative = group[0].get("creative") or {}
        body = next((a["creative"]["body"] for a in group if (a.get("creative") or {}).get("body")), "")
        text = (post or {}).get("caption") or body or ""
        kind = _TIPOS.get((post or {}).get("media_type"), "publicación")
        spend, impressions, leads, deep = (total(k) for k in ("spend", "impressions", "leads", "deep_leads"))
        views = total("views_3s") if kind == "video" else None
        pct = lambda n, d: round(n / d * 100, 1) if n is not None and d else None
        notes = lambda key: sorted({_NOTAS[a[key]] for a in group if a.get(key) in _NOTAS})
        out.append({
            "nombre": _name(text, kind) if text or post else (group[0].get("ad_name") or "Publicación"),
            "tipo": kind, "texto_leido": bool(post or body), "texto": text,
            "titulo": creative.get("title"), "llamado": creative.get("call_to_action"),
            "veces_publicada": len(group), "gasto_clp": spend, "impresiones": impressions,
            "clics": total("clicks"), "pct_clic": pct(total("clicks"), impressions),
            "conversaciones": leads, "costo_conversacion_clp": _cost(spend, leads),
            "conversaciones_avanzadas": deep, "costo_conversacion_avanzada_clp": _cost(spend, deep),
            "costo_mil_impresiones_clp": round(spend / impressions * 1000) if impressions else None,
            "vistas_3s": views, "pct_vio_3s": pct(views, impressions),
            "pct_de_esas_llego_a_la_mitad": pct(total("views_half"), views) if views else None,
            "calidad_meta": notes("quality"), "interaccion_meta": notes("engagement"),
            "_thumb": next((a["thumb"] for a in group if a.get("thumb")), None),
        })
    out.sort(key=lambda p: p["gasto_clp"], reverse=True)
    out = out[:config.CAMPAIGN_REVIEW_MAX_PIECES]
    enough = [p for p in out if p["conversaciones"] >= config.CAMPAIGN_REVIEW_MIN_CONVERSATIONS]
    best = min(enough, key=lambda p: p["costo_conversacion_clp"], default=None)
    for i, p in enumerate(out, 1):
        p["id"] = f"P{i}"
    for p in out:
        if p not in enough:
            p["comparacion"] = "pocos datos"
        elif p is best:
            p["comparacion"] = "la más barata por conversación"
        else:
            clear = _clear(p["gasto_clp"], p["conversaciones"], best["gasto_clp"], best["conversaciones"])
            p["comparacion"] = (f"más cara que {best['id']}, diferencia clara" if clear
                                else f"más cara que {best['id']}, no concluyente")
    return out


def _breakdown(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    spend, leads = sum(r["spend"] for r in rows), sum(r["leads"] or 0 for r in rows)
    out = []
    for r in rows:
        if r["spend"] < spend * config.CAMPAIGN_REVIEW_MIN_SEGMENT_SHARE:
            continue    # centavos de gasto: ruido que solo gasta tokens
        n, label = r["leads"], "sin dato"
        if n is not None:
            rest_spend, rest_leads = spend - r["spend"], leads - n
            if n < config.CAMPAIGN_REVIEW_MIN_CONVERSATIONS or not rest_spend:
                label = "pocos datos"
            elif _clear(r["spend"], n, rest_spend, rest_leads):
                cheaper = n / r["spend"] > rest_leads / rest_spend
                label = ("más barata" if cheaper else "más cara") + " que el resto, diferencia clara"
            else:
                label = "no concluyente"
        name = _SEGMENTOS.get(r["segmento"]) or " · ".join(
            _SEGMENTOS.get(x, x) for x in r["segmento"].removesuffix(" Region").split(" · "))
        out.append({"segmento": name, "gasto_clp": r["spend"], "conversaciones": n,
                    "costo_conversacion_clp": _cost(r["spend"], n), "comparacion": label})
    return out


def build(raw: Dict[str, Any], since: str, icp: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    items = pieces(raw["ads"])
    per_ad = round(statistics.median(a["spend"] for a in raw["ads"]) / 500) * 500 or 500
    best = min((p["costo_conversacion_clp"] for p in items
                if p["conversaciones"] >= config.CAMPAIGN_REVIEW_MIN_CONVERSATIONS), default=None)
    return {"desde": since, "moneda": "CLP", "negocio": icp or {}, "piezas": items,
            "desgloses": {k: _breakdown(v) for k, v in raw["breakdowns"].items()},
            "sin_leer": raw["missing"],
            "prueba_sugerida": {"gasto_por_version_clp": per_ad,
                                "conversaciones_esperadas": round(per_ad / best) if best else None}}


# --- cifras inventadas ------------------------------------------------------

def _allowed(value: Any) -> List[float]:
    if isinstance(value, bool) or value is None:
        return []
    if isinstance(value, (int, float)):
        return [float(value)]
    if isinstance(value, str):
        return [n for tok in _NUM_RE.findall(value) for n in _lecturas(tok)]
    values = value.values() if isinstance(value, dict) else value
    return [n for v in values for n in _allowed(v)]


def foreign_numbers(text: str, allowed: List[float], strict: bool = False) -> List[str]:
    """Cifras que no salen de los datos. En texto publicable (`strict`) cuentan todas; en la
    explicación, montos, porcentajes y números de tres cifras o más («3 segundos» pasa)."""
    out = []
    for m in _NUM_RE.finditer(text):
        values = _lecturas(m.group())
        metric = (text[:m.start()].rstrip().endswith("$") or re.match(r"\s*(%|CLP|pesos|mil\b)", text[m.end():])
                  or max(values) >= 100)
        if (strict or metric) and not _coincide(values, allowed):
            out.append(m.group())
    return out


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def clean(answer: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
    """Lleva la respuesta al contrato y quita lo que cite cifras ajenas a los datos."""
    allowed = _allowed(data)
    # Lo que se publica solo puede repetir cifras del propio negocio: contra las métricas,
    # «5% de descuento» pasaría por coincidir con un 5% de clics.
    own = _allowed([data["negocio"], [[p["texto"], p["titulo"]] for p in data["piezas"]]])
    ids = {p["id"] for p in data["piezas"]}
    removed = 0

    def ok(*texts: str, strict: bool = False) -> bool:
        nonlocal removed
        bad = False
        for t in texts:
            t = _PIECE_ID.sub("", t)
            publishable = [t] if strict else _QUOTED.findall(t)
            bad = (bad or any(foreign_numbers(x, own, True) for x in publishable)
                   or (not strict and bool(foreign_numbers(_QUOTED.sub("", t), allowed))))
        removed += bad
        return not bad

    def rows(key: str, fields: tuple, valid) -> List[Dict[str, str]]:
        out = []
        for row in answer.get(key) if isinstance(answer.get(key), list) else []:
            if not isinstance(row, dict):
                continue
            item = {f: _text(row.get(f)) for f in fields}
            if not all(item.values()) or not valid(item):
                continue
            copy = [item["propuesta"]] if item.get("campo") in _COPY_FIELDS else []
            if ok(*item.values()) and (not copy or ok(*copy, strict=True)):
                out.append(item)
        return out

    diagnosis = " ".join(s for s in re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡«])", _text(answer.get("diagnostico")))
                         if s and ok(s))
    new = answer.get("anuncio_nuevo") if isinstance(answer.get("anuncio_nuevo"), dict) else {}
    new = {k: _text(new.get(k)) for k in ("basado_en", "titulo", "texto", "primeros_3_segundos", "llamado")}
    if new["basado_en"] not in ids or not new["texto"] or not (
            ok(new["titulo"], new["texto"], new["llamado"], strict=True) and ok(new["primeros_3_segundos"])):
        new = None
    test = answer.get("prueba") if isinstance(answer.get("prueba"), dict) else {}
    test = {k: _text(test.get(k)) for k in ("que_cambia", "version_a", "version_b")}
    if not all(test.values()) or not ok(*test.values()):
        test = None
    missing = [_text(x) for x in answer.get("falta_saber") or [] if _text(x)] \
        if isinstance(answer.get("falta_saber"), list) else []
    return {
        "diagnostico": diagnosis,
        "repetir": rows("repetir", ("pieza", "por_que"), lambda r: r["pieza"] in ids),
        "cambios": rows("cambios", ("pieza", "campo", "problema", "propuesta", "por_que"),
                        lambda r: r["pieza"] in ids and r["campo"] in _CAMPOS),
        "segmentacion": rows("segmentacion", ("tema", "recomendacion", "por_que"),
                             lambda r: r["tema"] in _TEMAS),
        "anuncio_nuevo": new, "prueba": test,
        "falta_saber": [m for m in missing if ok(m)][:5],
        "descartadas": removed,
    }


# --- llamada ----------------------------------------------------------------

def _image(url: Optional[str]) -> Optional[Dict[str, Any]]:
    """Portada en base64, solo desde los servidores de imágenes de Meta."""
    parsed = urllib.parse.urlparse(url or "")
    if parsed.scheme != "https" or not (parsed.hostname or "").endswith(_IMAGE_HOSTS):
        return None
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            kind, body = r.headers.get_content_type(), r.read(_IMAGE_MAX_BYTES + 1)
    except (OSError, ValueError):
        return None
    if kind not in _IMAGE_TYPES or not body or len(body) > _IMAGE_MAX_BYTES:
        return None
    return {"type": "image", "source": {"type": "base64", "media_type": kind,
                                        "data": base64.b64encode(body).decode()}}


def run(client: str, source: Any, icp: Optional[Dict[str, Any]] = None,
        backend: Any = None) -> Dict[str, Any]:
    with _locks_guard:
        lock = _locks.setdefault(client, threading.Lock())
    if not lock.acquire(blocking=False):
        raise ReviewError(409, "Ya hay un análisis en curso para este negocio. Espera a que termine.")
    try:
        return _run(client, source, icp, backend)
    finally:
        lock.release()


def _run(client: str, source: Any, icp: Optional[Dict[str, Any]], backend: Any) -> Dict[str, Any]:
    from .metaads import today_chile
    since = (today_chile() - timedelta(days=config.CAMPAIGN_REVIEW_DAYS)).isoformat()
    try:
        raw = source.review_data(since)
    except RuntimeError as exc:
        raise ReviewError(502, f"Meta falló: {str(exc)[:300]}") from exc
    if not raw["ads"]:
        raise ReviewError(409, f"No hay anuncios con gasto en los últimos {config.CAMPAIGN_REVIEW_DAYS} días para analizar.")
    data = build(raw, since, icp)
    thumbs = {p["id"]: p.pop("_thumb") for p in data["piezas"]}
    prompt = _PROMPT.read_text("utf-8")
    # `desde` avanza cada día: queda fuera de la huella para no cobrar por lo mismo.
    stable = json.dumps({k: v for k, v in data.items() if k != "desde"}, ensure_ascii=False, sort_keys=True)
    model = config.CAMPAIGNS_ENGINE["model"]
    fingerprint = hashlib.sha256("\n".join((model, prompt, stable)).encode()).hexdigest()
    saved = load(client)
    if saved and saved.get("fingerprint") == fingerprint:
        return {**saved, "reused": True}

    if backend is None:
        key = (os.environ.get("ANTHROPIC_API_KEY") or "").strip()
        if not key:
            raise MotorCaido("claude_no_key")
        backend = CampaignsBackend(key, client)
    content: List[Dict[str, Any]] = [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]
    for pid, url in thumbs.items():
        image = _image(url)
        if image:
            content += [{"type": "text", "text": f"Portada de {pid}:"}, image]
    answer = extract_json(backend.complete(prompt, content, model))
    result = clean(answer, data) if isinstance(answer, dict) else None
    if not result or not (result["cambios"] or result["repetir"]):
        raise ReviewError(502, "Claude respondió, pero no entregó un análisis utilizable. Reintenta en unos minutos.")
    from . import consumo
    from types import SimpleNamespace
    usage = getattr(backend, "last_usage", None)
    review = {"client": client, "at": datetime.now(timezone.utc).isoformat(), "since": since,
              "model": model, "fingerprint": fingerprint, "reused": False,
              "cost_usd": consumo.costo_usd(model, SimpleNamespace(**usage)) if isinstance(usage, dict) and usage else None,
              "pieces": [{**{k: v for k, v in p.items() if k != "texto"}, "thumb": thumbs[p["id"]]}
                         for p in data["piezas"]],
              "breakdowns": data["desgloses"], "missing": data["sin_leer"],
              "test_budget": data["prueba_sugerida"], **result}
    _save(client, review)
    return review
