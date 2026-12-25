"""LLM backends. The orchestrator and agents depend only on `.complete()`.

Three paths share one contract:
- `AnthropicBackend` — the hosted API path (dev / highest quality).
- `LocalBackend`     — any OpenAI-compatible local server (Ollama, vLLM, TGI,
  llama.cpp). This is the production target: a model like Qwen/Llama on your own
  box, no key, no per-token cost. Same prompts, same JSON contract.
- mock              — no backend at all; agents synthesize deterministic output
  locally (see each agent's `_mock_result`), so the pipeline runs offline.
"""
from __future__ import annotations

import threading
import http.client
import json
import re
import urllib.error
import urllib.request
from types import SimpleNamespace
from typing import Any, Dict, Optional

from . import consumo
from .config import CONSUMO_CLIENTE_DEFAULT


class SistemaConFicha(str):
    """El prompt de sistema con la ficha del negocio al final, sabiendo dónde empieza cada uno.

    Es un `str` (base + encabezado + ficha), así que todo backend lo usa tal cual sin
    cambiar de firma. Dos lectores aprovechan la estructura:

    - `AnthropicBackend` con `cache_system` lo manda en DOS bloques de sistema, cada uno
      con su `cache_control`: el prompt base (igual para todos los clientes) y la ficha
      (igual entre turnos del mismo cliente). Lo que cambia por turno va en el mensaje de
      usuario, fuera de la caché.
    - `FallbackBackend` le pasa al suplente `para_respaldo()`: la ficha recortada a
      `config.WHATSAPP_FICHA_RESPALDO_CHARS`, porque el respaldo gratis (Groq) no cabe con
      la ficha completa en su límite por minuto.
    """

    ENCABEZADO = "\n\n# FICHA DEL NEGOCIO (data.knowledge)\n\n"

    def __new__(cls, base: str, ficha: str, respaldo: Optional[str] = None):
        obj = super().__new__(cls, base + cls.ENCABEZADO + ficha)
        obj.base = base
        obj.ficha = ficha
        obj.respaldo = respaldo
        return obj

    def bloques(self) -> list:
        """Los dos bloques cacheados; concatenados dan exactamente este texto."""
        return [{"type": "text", "text": self.base, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": self.ENCABEZADO + self.ficha,
                 "cache_control": {"type": "ephemeral"}}]

    def para_respaldo(self) -> str:
        """El texto para un motor sin caché ni cupo: la ficha recortada, si la hay."""
        if self.respaldo is None:
            return str(self)
        return self.base + self.ENCABEZADO + self.respaldo


class AnthropicBackend:
    """Thin wrapper over the Anthropic Messages API.

    Sin argumentos extra se comporta como siempre (lo usan `_agents_best` y el
    resto del sistema). WhatsApp lo arma con su propia política
    (`config.WHATSAPP_ENGINE["anthropic"]`):

    - `model` fija el modelo y gana sobre el que pide cada agente (CONCIERGE pide
      Opus; WhatsApp contesta con el que decidió Diego).
    - `base_url` explícito: el SDK lee `ANTHROPIC_BASE_URL` del entorno, y en esta
      máquina esa variable puede apuntar a un proxy local que cobra a otra cuenta.
    - `cache_system` marca el prompt de sistema para la caché (la parte fija se
      cobra a una fracción desde la segunda llamada en 5 minutos).
    - `require_text`: una respuesta vacía o rechazada levanta, para que
      `FallbackBackend` pase al respaldo en vez de dejar al cliente sin respuesta.
    """

    def __init__(self, api_key: Optional[str] = None, *, model: Optional[str] = None,
                 base_url: Optional[str] = None, timeout: Optional[float] = None,
                 max_retries: Optional[int] = None, max_tokens_cap: Optional[int] = None,
                 thinking: Optional[Dict[str, Any]] = None, effort: Optional[str] = None,
                 cache_system: bool = False,
                 require_text: bool = False, consumo_ruta: Optional[Any] = None,
                 consumo_cliente: str = CONSUMO_CLIENTE_DEFAULT):
        import anthropic  # lazy: only needed on the live path

        kwargs: Dict[str, Any] = {}
        if api_key:
            kwargs["api_key"] = api_key
        if base_url:
            kwargs["base_url"] = base_url
        if timeout is not None:
            kwargs["timeout"] = timeout
        if max_retries is not None:
            kwargs["max_retries"] = max_retries
        self.client = anthropic.Anthropic(**kwargs)
        self.model = model
        self.max_tokens_cap = max_tokens_cap
        self.thinking = thinking
        self.effort = effort
        self.cache_system = cache_system
        self.require_text = require_text
        self.last_usage: Dict[str, int] = {}
        # Dónde se anota el consumo (None = el registro de producción) y a nombre de quién.
        self.consumo_ruta = consumo_ruta
        self.consumo_cliente = consumo_cliente

    def complete(self, system: str, user: str, model: str, max_tokens: int = 4096) -> str:
        if self.max_tokens_cap:
            max_tokens = min(max_tokens, int(self.max_tokens_cap))
        extra: Dict[str, Any] = {}
        if self.thinking:
            extra["thinking"] = self.thinking
        if self.effort:
            extra["output_config"] = {"effort": self.effort}
        system_param: Any = str(system)
        if self.cache_system and isinstance(system, SistemaConFicha):
            system_param = system.bloques()
        elif self.cache_system and system:
            system_param = [{"type": "text", "text": system,
                             "cache_control": {"type": "ephemeral"}}]
        msg = self.client.messages.create(
            model=self.model or model,
            max_tokens=max_tokens,
            system=system_param,
            messages=[{"role": "user", "content": user}],
            **extra,
        )
        usage = getattr(msg, "usage", None)
        self.last_usage = {
            k: int(getattr(usage, k, 0) or 0)
            for k in ("input_tokens", "output_tokens",
                      "cache_creation_input_tokens", "cache_read_input_tokens")
        } if usage is not None else {}
        if usage is not None:
            consumo.registrar(consumo.cliente_actual() or self.consumo_cliente,
                              self.model or model, usage, ruta=self.consumo_ruta)
        text = "".join(
            block.text for block in msg.content if getattr(block, "type", None) == "text"
        )
        if self.require_text:
            if getattr(msg, "stop_reason", None) == "refusal":
                raise RuntimeError("Anthropic rechazó la respuesta (refusal)")
            if not text.strip():
                raise RuntimeError("Anthropic devolvió una respuesta vacía")
        return text


_campaign_locks: Dict[str, threading.Lock] = {}
_campaign_locks_guard = threading.Lock()


class CampaignsBackend(AnthropicBackend):
    """Claude para Campañas (`config.CAMPAIGNS_ENGINE`), con tope diario por cliente y
    los fallos convertidos en `MotorCaido` para que la pantalla diga el motivo real."""

    def __init__(self, api_key: str, client_id: str):
        from . import config
        cfg = config.CAMPAIGNS_ENGINE
        super().__init__(api_key, model=cfg["model"], base_url=cfg["base_url"],
                         timeout=cfg["timeout"], max_retries=cfg["max_retries"],
                         effort=cfg["effort"], require_text=True,
                         consumo_cliente=client_id + config.CAMPAIGNS_CONSUMO_SUFIJO)
        self.max_tokens = cfg["max_tokens"]

    def complete(self, system: str, user: Any, model: str = "", max_tokens: int = 0) -> str:
        from . import config
        if not config.CAMPAIGNS_CLAUDE_ON:
            raise MotorCaido("campaigns_off")
        import anthropic
        # Tope y llamada van juntos: sin el candado, varios clics a la vez pasarían el tope
        # antes de que se anote el primero.
        with _campaign_locks_guard:
            lock = _campaign_locks.setdefault(self.consumo_cliente, threading.Lock())
        with lock:
            if consumo.gasto_hoy(self.consumo_cliente) >= config.CAMPAIGNS_DAILY_CAP_USD:
                raise MotorCaido("claude_cap")
            try:
                return super().complete(system, user, model, max_tokens or self.max_tokens)
            except (anthropic.APIStatusError, anthropic.APIConnectionError) as exc:
                if isinstance(exc, anthropic.APITimeoutError):
                    consumo.registrar(self.consumo_cliente, self.model, SimpleNamespace(
                        output_tokens=config.CAMPAIGNS_ENGINE["timeout_output_tokens"]))
                raise MotorCaido.from_anthropic(exc) from exc


USER_AGENT = "zero/1.0"


OPENAI_URL = "https://api.openai.com/v1"


class MotorCaido(RuntimeError):
    """El motor de IA no respondió, con el motivo real en `kind`.

    `motivo` es el texto para la pantalla: nunca lleva el cuerpo del proveedor, la
    URL ni la clave. `str(error)` puede traer un detalle técnico para el registro."""

    motivos = {
        "credits": "Se agotaron los créditos de la API de OpenAI. Pide al administrador que recargue el saldo antes de reintentar.",
        "quota": "OpenAI rechazó la solicitud por cuota. Revisa el saldo y los límites de gasto de la cuenta antes de reintentar.",
        "rate": "OpenAI alcanzó un límite temporal de solicitudes. Espera unos minutos antes de reintentar.",
        "limit": "OpenAI limitó la solicitud. Espera unos minutos y revisa la cuota de la API si persiste.",
        "no_key": "Falta la clave del motor de IA en el servidor. Pide al administrador que configure la clave de la API de OpenAI.",
        "auth": "OpenAI rechazó la clave de la API. Pide al administrador que revise que esté vigente y tenga permisos.",
        "connection": "No hubo conexión con OpenAI o tardó demasiado en responder. Revisa la conexión a internet del servidor y reintenta.",
        "provider": "OpenAI tiene una falla en su servicio. Reintenta en unos minutos.",
        "rejected": "OpenAI rechazó la solicitud. Pide al administrador que revise el modelo configurado.",
        "engine_down": "El motor de IA configurado no responde. Pide al administrador que revise que esté encendido y accesible.",
        "engine_error": "El motor de IA configurado devolvió un error. Pide al administrador que revise el modelo y la dirección.",
        "claude_credits": "Se agotó el saldo de Claude, el mismo que usa el agente de WhatsApp. Recárgalo antes de reintentar.",
        "claude_rate": "Claude alcanzó un límite temporal de solicitudes. Espera unos minutos antes de reintentar.",
        "claude_no_key": "Falta la clave de Claude en el servidor. Pide al administrador que la configure.",
        "claude_auth": "Claude rechazó la clave. Pide al administrador que revise que esté vigente.",
        "claude_connection": "No hubo conexión con Claude o tardó demasiado en responder. Reintenta en unos minutos.",
        "claude_provider": "Claude tiene una falla en su servicio. Reintenta en unos minutos.",
        "claude_rejected": "Claude rechazó la solicitud. El detalle quedó en el registro del servidor.",
        "claude_cap": "Se alcanzó el tope diario de análisis de campañas. Protege el saldo que usa WhatsApp; mañana se libera.",
        "campaigns_off": "El análisis con Claude está apagado: ese saldo se guarda para contestar a clientes por WhatsApp.",
        "unknown": "El motor de IA falló por una causa sin identificar. El detalle quedó en el registro del servidor.",
    }

    def __init__(self, kind, detalle=None):
        self.kind = kind
        self.motivo = self.motivos[kind]
        super().__init__(detalle or self.motivo)

    @classmethod
    def from_anthropic(cls, exc):
        """Clasifica un fallo del SDK de Anthropic. El detalle nunca lleva el cuerpo."""
        code = getattr(exc, "status_code", None)
        detalle = f"Claude HTTP {code}" if code else f"Claude sin conexión: {type(exc).__name__}"
        if consumo.es_falta_de_saldo(exc):
            return cls("claude_credits", f"{detalle}: sin saldo")
        if code is None:
            return cls("claude_connection", detalle)
        if code in (401, 403):
            return cls("claude_auth", detalle)
        if code == 429:
            return cls("claude_rate", detalle)
        return cls("claude_provider" if code >= 500 else "claude_rejected", detalle)

    @classmethod
    def from_openai(cls, exc):
        """Clasifica un fallo de red o HTTP de OpenAI. El detalle lleva el código o el
        tipo de error, nunca el cuerpo."""
        if not isinstance(exc, urllib.error.HTTPError):
            return cls("connection", f"OpenAI sin conexión: {type(exc).__name__}")
        detalle = f"OpenAI HTTP {exc.code}"
        if exc.code in (401, 403):
            return cls("auth", detalle)
        if exc.code >= 500:
            return cls("provider", detalle)
        if exc.code != 429:
            return cls("rejected", detalle)
        try:
            body = json.loads(exc.read(16384))
            error = body.get("error") if isinstance(body, dict) else None
        except (OSError, ValueError):
            error = None
        error = error if isinstance(error, dict) else {}
        codes = (error.get("code"), error.get("type"))
        if "credit_balance_exhausted" in codes:
            return cls("credits", f"{detalle}: sin créditos")
        if any(c in codes for c in ("insufficient_quota", "organization_spend_limit_exceeded",
                                    "project_spend_limit_exceeded", "billing_hard_limit_reached")):
            return cls("quota", f"{detalle}: cuota")
        if any(c in codes for c in ("rate_limit_exceeded", "rate_limit_error", "slow_down")):
            return cls("rate", f"{detalle}: límite temporal")
        return cls("limit", detalle)


class LocalBackend:
    """Local model via an OpenAI-compatible /chat/completions endpoint.

    Works with Ollama (`http://localhost:11434/v1`), vLLM, TGI and llama.cpp's
    server out of the box. Uses only the stdlib, so no extra install is needed.

    The per-agent Anthropic model id is ignored on purpose: one local model
    serves every role, so `self.model` (set once here) wins. Swapping the whole
    pipeline to local inference is therefore *only* this backend object.
    """

    def __init__(
        self,
        model: str = "qwen2.5-coder:7b",
        base_url: str = "http://localhost:11434/v1",
        api_key: str = "local",
        # Holgado a propósito: un modelo razonador (DeepSeek-R1) en CPU puede tardar
        # varios minutos en un lote; mejor lento que un pipeline caído por timeout.
        timeout: float = 600.0,
        temperature: float = 0.2,
        # Tope de tokens de salida, se aplica aunque el agente pida más. Lo usa el
        # motor en la nube, donde `max_tokens` cuenta contra el límite por minuto.
        max_tokens_cap: Optional[int] = None,
        # Si es True, una respuesta 200 vacía o sin JSON levanta excepción en vez de
        # volver como texto: así un FallbackBackend la trata como falla y contesta
        # el suplente, en vez de dejar al lead con «JSON no parseable».
        require_json: bool = False,
    ):
        self.model = model
        self.max_tokens_cap = max_tokens_cap
        self.require_json = require_json
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.temperature = temperature
        # Modelos razonadores (DeepSeek-R1, QwQ) piensan antes de responder — bien
        # para calidad, pero mucho más lento. `think: false` (Ollama 0.9+) le pide
        # que se salte ese razonamiento por completo. Verificado en vivo
        # (2026-07-06) contra deepseek-r1:7b real, vía este mismo endpoint
        # (/v1/chat/completions): sin el flag, la respuesta trajo 97 tokens de
        # razonamiento (en un campo `reasoning` aparte, no embebido en el texto —
        # `content` ya venía limpio de todos modos); con el flag, solo 10 — ahorro
        # real de tiempo, no un fix de parseo. Sin efecto en modelos no
        # razonadores (qwen2.5, etc.) — Ollama ignora el campo si no aplica.
        self.no_think = any(tag in model.lower() for tag in ("r1", "qwq", "deepseek"))

    def _build_payload(self, system: str, user: str, max_tokens: int) -> Dict[str, Any]:
        """Separado de complete() para poder probarlo sin tocar la red."""
        payload: Dict[str, Any] = {
            "model": self.model,  # local model wins over the per-agent Anthropic id
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": (min(max_tokens, self.max_tokens_cap)
                           if self.max_tokens_cap else max_tokens),
            "temperature": self.temperature,
            # Coax small models into clean JSON; honored by Ollama and vLLM.
            "response_format": {"type": "json_object"},
        }
        if self.no_think:
            payload["think"] = False
        return payload

    def complete(self, system: str, user: str, model: str, max_tokens: int = 4096) -> str:
        body = json.dumps(self._build_payload(system, user, max_tokens)).encode("utf-8")

        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
                # Groq (detrás de Cloudflare) responde 403 «error code: 1010» al
                # user-agent por defecto de urllib (probado el 2026-11-08).
                # Ollama y OpenAI lo ignoran.
                "User-Agent": USER_AGENT,
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except (OSError, http.client.HTTPException) as e:  # incluye timeout o corte al leer la respuesta
            if self.base_url == OPENAI_URL:
                try:
                    raise MotorCaido.from_openai(e) from None
                finally:
                    if isinstance(e, urllib.error.HTTPError):
                        e.close()
            kind = "engine_error" if isinstance(e, urllib.error.HTTPError) else "engine_down"
            raise MotorCaido(kind, f"local backend unreachable at {self.base_url}: {e}") from e

        try:
            content = payload["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            # Truncado: este texto puede terminar en el aviso por WhatsApp al dueño.
            raise RuntimeError(
                f"unexpected response from local backend: {payload!r:.200}") from e
        if self.require_json and extract_json(content) is None:
            raise RuntimeError(f"{self.model} devolvió una respuesta vacía o sin JSON")
        return content


class OpenAIBackend(LocalBackend):
    """GPT vía la API de OpenAI. Es `LocalBackend` con otra puerta.

    No hay código nuevo de transporte a propósito: `LocalBackend` ya habla el
    protocolo de OpenAI —`/chat/completions`, `Authorization: Bearer`, la misma forma
    de payload y de respuesta—, porque Ollama y vLLM lo implementan. Cambiar de un
    modelo local a GPT es cambiar `base_url`, `api_key` y `model`, nada más. Heredar
    en vez de copiar mantiene una sola ruta de red que mantener y probar.

    OJO CON EL COSTO. Esto **cobra por token**, a diferencia del local. Y una
    suscripción de ChatGPT NO sirve acá: la app y la API son productos y
    facturaciones separadas — hace falta una key de platform.openai.com. Ver
    `[[zero-cost-policy]]`: lo de pago se pospone mientras lo gratis alcance.

    Timeout mucho más corto que el del local: allá se esperan minutos porque un
    modelo razonador en CPU puede tardarlos, y no cuesta nada. Acá cada segundo de
    espera es una petición pagada que sigue viva.
    """

    def __init__(
        self,
        model: str = "gpt-4o-mini",
        base_url: str = OPENAI_URL,
        api_key: str = "",
        timeout: float = 90.0,
        **kw,
    ):
        if not (api_key or "").strip():
            # Sin key esto no puede funcionar, y fallar acá es mucho más barato que
            # fallar dentro de una corrida: el error dice qué falta, en vez de un 401
            # a mitad del pipeline.
            raise ValueError(
                "OpenAIBackend necesita una api_key de platform.openai.com. "
                "Una suscripción de ChatGPT no da acceso a la API: son cosas distintas."
            )
        super().__init__(model=model, base_url=base_url, api_key=api_key,
                         timeout=timeout, **kw)


class FallbackBackend:
    """Un cerebro principal con suplente: si el principal falla, contesta el otro.

    Existe por el motor de WhatsApp (ver `config.WHATSAPP_ENGINE`): el modelo local
    es gratis pero vive en esta máquina, así que un Ollama caído no puede dejar a un
    lead sin respuesta. El suplente es la API paga — respaldo, no camino normal.

    Por qué envolver y no chequear salud antes: el local puede estar arriba al armar
    los agentes y caerse a mitad de la conversación (modelo descargándose de VRAM,
    timeout bajo carga). Un chequeo previo no ve eso; envolver la llamada real, sí.

    `on_fallback(err)` se dispara en cada cambio, para avisar que se está gastando.
    Si ese aviso falla, se ignora: avisar jamás puede romper la respuesta al lead.
    """

    def __init__(self, primary: Any, secondary: Optional[Any] = None,
                 on_fallback: Optional[Any] = None):
        self.primary = primary
        self.secondary = secondary
        self.on_fallback = on_fallback
        self.fallbacks = 0          # cuántas veces se usó el suplente (para /status y tests)
        self.last_engine: Optional[str] = None  # modelo que contestó la última llamada

    def complete(self, system: str, user: str, model: str, max_tokens: int = 4096) -> str:
        try:
            out = self.primary.complete(system, user, model, max_tokens=max_tokens)
            self.last_engine = _engine_of(self.primary)
            return out
        except Exception as primary_error:   # noqa: BLE001 — cualquier falla activa el suplente
            if self.secondary is None:
                raise
            self.fallbacks += 1
            if self.on_fallback is not None:
                try:
                    self.on_fallback(primary_error)
                except Exception:            # noqa: BLE001
                    pass
            if isinstance(system, SistemaConFicha):
                # El suplente no tiene caché y Groq cuenta tokens por minuto: va con la ficha
                # recortada, en vez de fallar y derivar el turno a una persona.
                system = system.para_respaldo()
            out = self.secondary.complete(system, user, model, max_tokens=max_tokens)
            self.last_engine = _engine_of(self.secondary)
            return out


def _engine_of(backend: Any) -> str:
    """El modelo que de verdad contestó, bajando por FallbackBackends anidados."""
    last = getattr(backend, "last_engine", None)
    if last:
        return str(last)
    return str(getattr(backend, "model", "") or type(backend).__name__)


def extract_json(text: str) -> Optional[Dict[str, Any]]:
    """Best-effort: pull a JSON object out of a model's text reply.

    Real models (especially small local ones) wrap JSON in prose, code fences, or
    return a bare array instead of the response envelope. This is deliberately
    liberal so a slightly messy reply never crashes the pipeline:
      - strips ```json fences,
      - tolerates text before/after the JSON,
      - accepts a top-level array (wrapped as {"leads": [...]}),
      - falls back to brace/bracket matching when a plain parse fails.
    Returns a dict (arrays are wrapped) or None if nothing usable is found.
    """
    if not text:
        return None
    text = text.strip()

    # 0) Drop the reasoning block that thinking models (DeepSeek-R1, QwQ) prepend,
    #    so a JSON-looking fragment inside the reasoning never wins over the answer.
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()

    # 1) Strip a code fence if present (```json ... ``` or ``` ... ```).
    fenced = re.search(r"```(?:json)?\s*(.+?)\s*```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()

    # 2) Straight parse.
    obj = _try_load(text)
    if obj is not None:
        return obj

    # 3) Balanced-delimiter scan. Try whichever delimiter appears *first* in the
    #    text, so prose before a bare array doesn't make us grab its first inner
    #    object instead of the whole array.
    pos_obj, pos_arr = text.find("{"), text.find("[")
    spans = sorted(
        (p, o, c) for p, (o, c) in ((pos_obj, ("{", "}")), (pos_arr, ("[", "]"))) if p != -1
    )
    for _, open_ch, close_ch in spans:
        snippet = _balanced(text, open_ch, close_ch)
        if snippet is not None:
            obj = _try_load(snippet)
            if obj is not None:
                return obj
    return None


def _try_load(text: str) -> Optional[Dict[str, Any]]:
    """json.loads, wrapping a top-level array as {"leads": [...]}."""
    try:
        data = json.loads(text)
    except Exception:
        return None
    if isinstance(data, dict):
        return data
    if isinstance(data, list):
        return {"leads": data}
    return None


def _balanced(text: str, open_ch: str, close_ch: str) -> Optional[str]:
    """Return the first balanced open_ch..close_ch span, ignoring delimiters
    inside JSON strings. None if there is no complete span."""
    start = text.find(open_ch)
    if start == -1:
        return None
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    return None
