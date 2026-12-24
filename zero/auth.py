"""Agency auth — per-person login, gitignored local users file.

Model: each teammate has their own account (username + password) in a local
JSON file (`AUTH_USERS_PATH`, default "users.json" — same pattern as
`crm.json`/`state.json`: plain data, gitignored, Diego edits it by hand,
never versioned, never self-service). No file (or an empty one) → the app is
open, exactly like the old "no AUTH_PASSWORD set" dev/mock behavior — never a
500, never an ambiguous state.

Tokens are per-user: `"<username>.<exp>.<sig>"`, HMAC-signed with THAT
user's stored password hash as the key (not a single shared secret). That's
the whole revocation mechanism: changing (or removing) one person's password
in the users file invalidates only THEIR outstanding tokens — everyone
else's keep working, because they're signed with a different, unchanged key.
No server-side session table or blocklist needed.

Passwords are never stored in the clear: PBKDF2-HMAC-SHA256 (stdlib —
`hashlib.pbkdf2_hmac`, no bcrypt/argon2 dependency) with a random salt per
user, iteration count stored alongside so it can be bumped later without
invalidating already-hashed passwords.

Replaces the old single-AUTH_PASSWORD model — that env var is no longer read
here. See the top of this repo's docs/roadmap.md if AUTH_PASSWORD is still
referenced anywhere outside this module (Config UI) after this change; that's
a separate, already-flagged follow-up, not something this module depends on.

--- Supabase Auth (Google login) + roles, 2026-07-16 ---------------------------
Second, PREFERRED login path on top of the per-person model above (added, not
replacing it — the per-person model stays as a transitional fallback, see
`token_identity()`). Diego turned on Google as a provider in Supabase Auth's
own panel (a manual step, already done); the frontend does the OAuth dance
with Supabase directly and hands this backend the resulting JWT.

Roles live in the token's `app_metadata` (never `user_metadata` — that one a
user can edit about themselves via the Supabase client API, so it can't be
trusted for authorization). Diego assigns `app_metadata.role` by hand from the
Supabase panel per person — no admin endpoint here for that yet. A JWT that
verifies but carries no role is authenticated with nobody home: fail closed,
never treated as "sees everything" (see `token_identity()`'s `role: None`
case, and `api.py::auth_guard`, which turns that into a 403, not a free pass).

**Dos algoritmos de firma soportados** (encontrado en vivo, 2026-07-17 —
Diego se logueaba de verdad con Google, Supabase lo confirmaba, pero este
backend igual lo rechazaba y lo mandaba de vuelta al login):
- `HS256` — el modelo original de esta sección, firma con `SUPABASE_JWT_SECRET`
  (Settings → API → JWT Secret), verificable 100% stdlib (hmac).
- `ES256` — lo que Supabase usa de VERDAD para los tokens que emite Google
  Auth en proyectos nuevos (confirmado vía el endpoint público
  `<SUPABASE_URL>/auth/v1/.well-known/jwks.json` de este proyecto: trae una
  clave `"kty":"EC","crv":"P-256"`, nunca HS256). `SUPABASE_JWT_SECRET`
  configurado no alcanza para estos tokens — ninguna cantidad de secreto
  compartido verifica una firma asimétrica.

Verificar ECDSA (P-256) no es viable en stdlib puro — Python no trae
primitivas de curva elíptica utilizables para esto. Única excepción
documentada a la disciplina "stdlib only" de zero/*.py: se suma `cryptography`
(ver requirements.txt) SOLO para este verify, nada más del módulo la usa.
Las claves públicas se traen del endpoint JWKS de Supabase (público, no es un
secreto) y se cachean en memoria (`_JWKS_CACHE`, 1h) — a diferencia de HS256,
esto sí puede hacer una llamada de red, pero como mucho una vez por hora, no
por request; nunca lanza (red caída → ese token no verifica hasta el próximo
refresh, no un crash).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from zero.config import (
    GOOGLE_CREDENTIAL_MAX_LEN, GOOGLE_ISSUERS, GOOGLE_JWKS_REINTENTO_S, GOOGLE_JWKS_TTL_S,
    GOOGLE_JWKS_URL, LOCAL_LOGIN_MIN_PASSWORD_LEN,
)
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

TTL = 7 * 24 * 3600   # a week
PBKDF2_ITERATIONS = 260_000   # OWASP 2023 minimum recommendation for PBKDF2-SHA256

# El token es "<username>.<exp>.<sig>", partido por punto — un username con
# puntos rompería ese parseo. Se valida acá, no en el caller.
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _users_path() -> Path:
    """Ruta relativa = relativa a la raíz del repo (no al cwd), así servidor y
    scripts apuntan siempre al mismo archivo."""
    p = Path(os.environ.get("AUTH_USERS_PATH") or "users.json")
    return p if p.is_absolute() else Path(__file__).resolve().parents[1] / p


def _read_users() -> Dict[str, Dict[str, Any]]:
    """{username: {"salt","hash","iterations", opcional "role","clients"}}.
    Archivo ausente -> {}. Archivo que existe pero no se puede leer como un
    objeto JSON -> ValueError: quien lo va a reescribir (add_user/remove_user)
    NUNCA debe pisar un users.json corrupto a ciegas."""
    path = _users_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text("utf-8"))
    except Exception as exc:
        raise ValueError(f"{path} está corrupto o ilegible ({exc.__class__.__name__}) — arréglalo a mano, no se sobrescribe") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{path} no es un objeto JSON — arréglalo a mano, no se sobrescribe")
    return data


def _load_users() -> Dict[str, Dict[str, Any]]:
    """Versión que nunca lanza, para el camino de cada request: archivo
    ausente o corrupto -> {} (nadie puede entrar por el modelo local). Si la
    app queda abierta o no lo decide `auth_enabled()`, no esta función."""
    try:
        return _read_users()
    except ValueError:
        return {}


def users_file_broken() -> bool:
    """True si users.json existe pero está corrupto/ilegible."""
    try:
        _read_users()
    except ValueError:
        return True
    return False


def _save_users(users: Dict[str, Dict[str, Any]]) -> None:
    """Escritura atómica con permisos 600 (el archivo trae hashes de login)."""
    path = _users_path()
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(users, indent=2, ensure_ascii=False))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def auth_enabled() -> bool:
    """Auth activa si EXISTE users.json (aunque esté vacío o corrupto: fail
    closed — quitar al último usuario no puede dejar la app abierta) o hay
    SUPABASE_JWT_SECRET. Sin ninguno de los dos -> abierta (modo dev/mock)."""
    return _users_path().exists() or bool(os.environ.get("SUPABASE_JWT_SECRET"))


def _hash_password(password: str, salt: bytes, iterations: int = PBKDF2_ITERATIONS) -> str:
    return hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"), salt, iterations).hex()


# --- account management (manual — Diego runs this, no HTTP endpoint) ---------
def add_user(username: str, password: str, iterations: int = PBKDF2_ITERATIONS,
             role: str = "admin", clients: Optional[List[str]] = None) -> None:
    """Crea o actualiza una cuenta (mismo username = resetea su password, lo
    que además invalida sus tokens viejos de un saque — nuevo salt+hash).

    Pensado para correrse una vez desde una consola, no un endpoint HTTP: dar
    de alta gente es una acción manual de Diego, no self-service.
        python3 -c "from zero.auth import add_user; add_user('lucas', 'lo-que-sea')"
    """
    username = (username or "").strip()
    if not _USERNAME_RE.match(username):
        raise ValueError(
            f"username inválido: {username!r} — solo letras, números, guion y guion bajo"
        )
    if not password or len(password) < LOCAL_LOGIN_MIN_PASSWORD_LEN:
        raise ValueError(f"la contraseña debe tener al menos {LOCAL_LOGIN_MIN_PASSWORD_LEN} caracteres")
    if not (role or "").strip():
        raise ValueError("rol vacío")
    users = _read_users()
    previo = users.get(username)
    google_email = previo.get("google_email") if isinstance(previo, dict) else None
    salt = secrets.token_bytes(16)
    users[username] = {
        "salt": salt.hex(),
        "hash": _hash_password(password, salt, iterations),
        "iterations": iterations,
        "role": role.strip(),
    }
    limpios = [c for c in (clients or []) if isinstance(c, str) and c]
    if limpios:
        users[username]["clients"] = limpios
    if google_email:   # cambiar la contraseña no desvincula la cuenta de Google
        users[username]["google_email"] = google_email
    _save_users(users)


def remove_user(username: str) -> bool:
    """Da de baja una cuenta. True si existía. Sus tokens vigentes quedan
    inválidos de inmediato — la firma se verifica contra el hash guardado,
    que deja de existir."""
    users = _read_users()
    if username not in users:
        return False
    del users[username]
    _save_users(users)
    return True


def link_google_email(username: str, email: str) -> None:
    """Deja que `email` entre con Google como `username` (hereda su rol y clientes).
    Un correo pertenece a un solo usuario. ValueError si algo no calza."""
    username, email = (username or "").strip(), _norm_email(email)
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise ValueError("correo inválido")
    users = _read_users()
    if not isinstance(users.get(username), dict):
        raise ValueError(f"no existe el usuario {username!r}")
    for otro, rec in users.items():
        if otro != username and isinstance(rec, dict) and _norm_email(rec.get("google_email")) == email:
            raise ValueError(f"ese correo ya está vinculado a {otro!r}")
    users[username]["google_email"] = email
    _save_users(users)


def _norm_email(email: object) -> str:
    return email.strip().lower() if isinstance(email, str) else ""


def username_for_google_email(email: str) -> Optional[str]:
    """Usuario local vinculado a ese correo; None si no hay o si es ambiguo."""
    email = _norm_email(email)
    if not email:
        return None
    hits = [u for u, rec in _load_users().items()
            if isinstance(rec, dict) and _norm_email(rec.get("google_email")) == email]
    return hits[0] if len(hits) == 1 else None


def list_users() -> list:
    """Nombres de usuario dados de alta — nunca expone salt/hash."""
    return sorted(_load_users())


# --- login/session -------------------------------------------------------------
# Registro ficticio para que un usuario inexistente cueste el mismo PBKDF2 que
# uno real (sin esto, responder al instante delata qué usuarios existen).
_DUMMY_SALT = bytes(16)
_DUMMY_HASH = "00" * 32


def _same(a: object, b: object) -> bool:
    """compare_digest en bytes: con str no-ASCII lanzaría TypeError (500)."""
    if not isinstance(a, str) or not isinstance(b, str):
        return False
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def verify_password(username: str, password: str) -> bool:
    rec = _load_users().get((username or "").strip())
    salt, iterations, stored, known = _DUMMY_SALT, PBKDF2_ITERATIONS, _DUMMY_HASH, False
    if isinstance(rec, dict):
        try:
            salt = bytes.fromhex(rec.get("salt", ""))
            iterations = int(rec.get("iterations") or PBKDF2_ITERATIONS)
            stored, known = rec.get("hash", ""), True
        except (TypeError, ValueError):
            salt, iterations, stored = _DUMMY_SALT, PBKDF2_ITERATIONS, _DUMMY_HASH
    expected = _hash_password(password, salt, iterations)
    return _same(expected, stored) and known


def _user_secret(username: str) -> Optional[bytes]:
    rec = _load_users().get((username or "").strip())
    if not rec or not rec.get("hash"):
        return None
    try:
        return bytes.fromhex(rec["hash"])
    except ValueError:
        return None


def make_token(username: str, ttl: int = TTL) -> Optional[str]:
    """None si el usuario no existe (nada con qué firmar) — en la práctica
    `login()` ya llamó a verify_password antes, así que esto solo pasaría en
    una carrera rarísima con remove_user entremedio."""
    username = (username or "").strip()
    secret = _user_secret(username)
    if secret is None:
        return None
    exp = str(int(time.time()) + ttl)
    sig = hmac.new(secret, f"{username}.{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{username}.{exp}.{sig}"


def token_username(token: str) -> Optional[str]:
    """Username del token si es válido (firma + no vencido); None si no.
    `valid_token` es el atajo booleano para el gate; esto es para quien
    necesite saber QUIÉN es (ej. /api/auth/status)."""
    try:
        username, exp, sig = (token or "").split(".", 2)
    except ValueError:
        return None
    secret = _user_secret(username)
    if secret is None:
        return None
    good = hmac.new(secret, f"{username}.{exp}".encode("utf-8"), hashlib.sha256).hexdigest()
    if not _same(sig, good):
        return None
    try:
        if int(exp) <= time.time():
            return None
    except ValueError:
        return None
    return username


def valid_token(token: str) -> bool:
    return token_username(token) is not None


# --- Supabase Auth (Google login) — JWT verification (HS256 y ES256) ---------
def _b64url_decode(seg: str) -> bytes:
    return base64.urlsafe_b64decode(seg + "=" * (-len(seg) % 4))


def _supabase_jwt_secret() -> Optional[bytes]:
    s = os.environ.get("SUPABASE_JWT_SECRET")
    return s.encode("utf-8") if s else None


# Claves públicas ES256 del proyecto, por kid — traídas del JWKS de Supabase
# (endpoint público, no un secreto) y cacheadas para no pedirlas en cada
# request. `fetched_at = 0.0` fuerza un primer fetch real la primera vez.
_JWKS_CACHE: Dict[str, Any] = {"keys": {}, "fetched_at": 0.0}
_JWKS_CACHE_TTL = 3600.0   # 1h — las claves rotan poco


def _jwks_url() -> Optional[str]:
    base = os.environ.get("SUPABASE_URL")
    return base.rstrip("/") + "/auth/v1/.well-known/jwks.json" if base else None


def _fetch_jwks() -> Dict[str, Any]:
    """{kid: EllipticCurvePublicKey}. Nunca lanza: sin SUPABASE_URL, red
    caída, o forma inesperada del JWKS -> {} (ese/esos kid simplemente no
    verifican hasta el próximo fetch que sí funcione)."""
    url = _jwks_url()
    if not url:
        return {}
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return {}
    keys: Dict[str, Any] = {}
    for jwk in (data.get("keys") if isinstance(data, dict) else None) or []:
        if not isinstance(jwk, dict) or jwk.get("kty") != "EC" or jwk.get("crv") != "P-256":
            continue
        kid = jwk.get("kid")
        if not kid:
            continue
        try:
            x = int.from_bytes(_b64url_decode(jwk["x"]), "big")
            y = int.from_bytes(_b64url_decode(jwk["y"]), "big")
            keys[kid] = ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key()
        except Exception:
            continue   # una clave con forma rara no debe tirar abajo las demás
    return keys


def _get_jwks(force_refresh: bool = False) -> Dict[str, Any]:
    stale = time.time() - _JWKS_CACHE["fetched_at"] > _JWKS_CACHE_TTL
    if force_refresh or stale or not _JWKS_CACHE["keys"]:
        fresh = _fetch_jwks()
        if fresh:   # solo pisa el cache si de verdad trajo algo — una red
            _JWKS_CACHE["keys"] = fresh   # caída momentánea no borra lo que ya andaba
            _JWKS_CACHE["fetched_at"] = time.time()
    return _JWKS_CACHE["keys"]


def _verify_hs256(header_b64: str, payload_b64: str, sig_b64: str) -> bool:
    secret = _supabase_jwt_secret()
    if not secret:
        return False
    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception:
        return False
    expected_sig = hmac.new(secret, f"{header_b64}.{payload_b64}".encode("ascii"),
                            hashlib.sha256).digest()
    return hmac.compare_digest(expected_sig, actual_sig)


def _verify_es256(header_b64: str, payload_b64: str, sig_b64: str, kid: Optional[str]) -> bool:
    """La firma JWS de un ES256 viene como R||S crudo (64 bytes, RFC 7518
    §3.4) — cryptography espera DER, hay que convertirla antes de verify()."""
    try:
        raw_sig = _b64url_decode(sig_b64)
        if len(raw_sig) != 64:
            return False
        r = int.from_bytes(raw_sig[:32], "big")
        s = int.from_bytes(raw_sig[32:], "big")
        der_sig = encode_dss_signature(r, s)
    except Exception:
        return False

    pubkey = _get_jwks().get(kid) if kid else None
    if pubkey is None:
        # kid no está en cache — puede ser una rotación reciente de claves;
        # un único refresh forzado antes de rendirse (no en cada intento).
        pubkey = _get_jwks(force_refresh=True).get(kid) if kid else None
    if pubkey is None:
        return False
    try:
        pubkey.verify(der_sig, f"{header_b64}.{payload_b64}".encode("ascii"), ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False
    except Exception:
        return False


def verify_supabase_jwt(token: str) -> Optional[Dict[str, Any]]:
    """Firma + `exp` de un JWT de Supabase Auth. Soporta HS256 (verificable
    100% en el proceso, con SUPABASE_JWT_SECRET) y ES256 (firma asimétrica —
    lo que Supabase usa de verdad para Google Auth en proyectos nuevos;
    verifica contra las claves públicas del JWKS del proyecto). Devuelve el
    payload decodificado si es válido; None ante CUALQUIER problema (formato
    raro, firma mala, `alg` que no sea uno de los dos soportados, vencido,
    sin cómo verificar) — nunca lanza, el caller (`token_identity`) lo trata
    igual que "no es este tipo de token" y sigue probando el modelo local."""
    if not token:
        return None
    try:
        header_b64, payload_b64, sig_b64 = token.split(".")
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
    except Exception:
        return None
    if not isinstance(header, dict) or not isinstance(payload, dict):
        return None

    alg = header.get("alg")
    if alg == "HS256":
        ok = _verify_hs256(header_b64, payload_b64, sig_b64)
    elif alg == "ES256":
        ok = _verify_es256(header_b64, payload_b64, sig_b64, header.get("kid"))
    else:
        ok = False   # nunca aceptar "none" ni ningún otro algoritmo
    if not ok:
        return None

    try:
        if float(payload.get("exp")) <= time.time():
            return None
    except (TypeError, ValueError):
        return None
    return payload


def supabase_role(payload: Dict[str, Any]) -> Optional[str]:
    """`app_metadata.role`, asignado a mano por Diego desde el panel de
    Supabase — nunca `user_metadata` (eso lo puede editar el propio usuario,
    no sirve para autorización)."""
    app_meta = payload.get("app_metadata")
    role = app_meta.get("role") if isinstance(app_meta, dict) else None
    return role if isinstance(role, str) and role else None


def supabase_clients(payload: Dict[str, Any]) -> List[str]:
    """`app_metadata.clients`: los client_id a los que el usuario está acotado
    (rol "operador"). Solo `app_metadata`, nunca `user_metadata` (lo edita el
    propio usuario). Cualquier forma que no sea lista de strings no vacías
    -> [] (y un rol con alcance sin clientes es un 403, fail closed)."""
    app_meta = payload.get("app_metadata")
    raw = app_meta.get("clients") if isinstance(app_meta, dict) else None
    if not isinstance(raw, list):
        return []
    return [c for c in raw if isinstance(c, str) and c]


def supabase_full_name(payload: Dict[str, Any]) -> Optional[str]:
    """Nombre real de la persona (`user_metadata.full_name`, o `.name` si
    Google no mandó el primero — confirmado en vivo, 2026-07-17, contra una
    cuenta real: Google manda AMBOS, idénticos, pero no hay garantía de que
    siempre sea así). A diferencia de `supabase_role`, esto SÍ lee
    `user_metadata` a propósito — es solo para mostrar un nombre en la UI,
    nunca para autorización, así que el riesgo de que el usuario lo edite él
    mismo (vía la API de Supabase) no aplica acá: en el peor caso, alguien
    cambia cómo se ve SU PROPIO nombre en pantalla."""
    user_meta = payload.get("user_metadata")
    if not isinstance(user_meta, dict):
        return None
    name = user_meta.get("full_name") or user_meta.get("name")
    return name if isinstance(name, str) and name else None


def token_identity(token: str) -> Optional[Dict[str, Any]]:
    """Identidad para un token de CUALQUIER mecanismo soportado — el punto
    único que usa api.py::auth_guard. None si la autenticación en sí falla
    (token vencido/mal firmado/con formato raro/usuario local desconocido):
    eso es un 401 para el caller. Si la autenticación es válida pero no trae
    rol utilizable (JWT de Supabase sin app_metadata.role), igual devuelve
    una identidad — con `role: None` — para que el caller pueda distinguir
    "no sé quién eres" (401) de "sé quién eres, pero no tienes permiso
    asignado" (403, fail closed, nunca 've todo por defecto').

    Prueba primero Supabase (el camino real, con roles); si el token no es
    un JWT de Supabase válido, cae al modelo local por-persona (users.json)
    como fallback transicional — ese modelo no tiene roles, así que se le
    asigna "admin" (ve todo) salvo que el registro traiga "role" (y "clients" para
    "operador"; ver scripts/crear-usuario-local.py). Es un hueco a propósito, documentado: mientras
    dure la transición, cualquier cuenta local dada de alta con add_user()
    tiene acceso total, sin restricción de "cro" — no uses el modelo local
    para alguien a quien de verdad quieras limitar a un rol acotado; dale
    login real de Google en Supabase en cambio."""
    payload = verify_supabase_jwt(token)
    if payload is not None:
        email = payload.get("email")
        return {"email": email, "username": email, "role": supabase_role(payload),
                "full_name": supabase_full_name(payload),
                "clients": supabase_clients(payload), "source": "supabase"}
    username = token_username(token)
    if username is not None:
        rec = _load_users().get(username) or {}
        # Registros viejos sin "role" = admin (compatibilidad). Un "role" que
        # no sea string o esté vacío -> None -> 403 (fail closed).
        role = rec.get("role", "admin")
        role = role if isinstance(role, str) and role else None
        raw = rec.get("clients")
        clients = [c for c in raw if isinstance(c, str) and c] if isinstance(raw, list) else []
        return {"email": None, "username": username, "role": role,
                "full_name": None, "clients": clients, "source": "local"}
    return None


# --- Google directo (sin Supabase), 2026-12-24 ----------------------------------
class GoogleUnavailable(RuntimeError):
    """No se pudieron traer las claves públicas de Google: no es culpa del usuario."""


_GOOGLE_KEYS: Dict[str, Any] = {"keys": {}, "fetched_at": 0.0, "tried_at": 0.0}
_google_lock = threading.Lock()


def google_client_id() -> Optional[str]:
    """Client ID de OAuth (público, no es un secreto). None = Google directo apagado."""
    return (os.environ.get("GOOGLE_CLIENT_ID") or "").strip() or None


def _fetch_google_keys() -> Dict[str, Any]:
    with urllib.request.urlopen(GOOGLE_JWKS_URL, timeout=5) as r:
        data = json.loads(r.read().decode("utf-8"))
    keys = {}
    for jwk in data.get("keys") or []:
        if jwk.get("kty") == "RSA" and jwk.get("kid"):
            n = int.from_bytes(_b64url_decode(jwk["n"]), "big")
            e = int.from_bytes(_b64url_decode(jwk["e"]), "big")
            keys[jwk["kid"]] = rsa.RSAPublicNumbers(e, n).public_key()
    return keys


def _google_key(kid: str) -> Optional[Any]:
    """Clave pública de Google por `kid`. GoogleUnavailable si no hay ninguna."""
    with _google_lock:
        now = time.time()
        vieja = now - _GOOGLE_KEYS["fetched_at"] > GOOGLE_JWKS_TTL_S
        puede = now - _GOOGLE_KEYS["tried_at"] > GOOGLE_JWKS_REINTENTO_S
        if not _GOOGLE_KEYS["keys"] or ((vieja or kid not in _GOOGLE_KEYS["keys"]) and puede):
            _GOOGLE_KEYS["tried_at"] = now
            try:
                fresh = _fetch_google_keys()
            except Exception:
                fresh = {}
            if fresh:
                _GOOGLE_KEYS.update(keys=fresh, fetched_at=now)
        if not _GOOGLE_KEYS["keys"]:
            raise GoogleUnavailable("no se pudo contactar a Google")
        return _GOOGLE_KEYS["keys"].get(kid)


def verify_google_credential(token: str) -> Optional[str]:
    """Correo verificado de un ID token de Google emitido PARA esta app; None si algo no
    calza (firma, `aud`, `iss`, vencimiento, correo sin verificar)."""
    client_id = google_client_id()
    if not client_id or not isinstance(token, str) or len(token) > GOOGLE_CREDENTIAL_MAX_LEN:
        return None
    try:
        header_b64, payload_b64, sig_b64 = token.split(".")
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
        firma = _b64url_decode(sig_b64)
        firmado = f"{header_b64}.{payload_b64}".encode("ascii")
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            return None
        if (payload.get("aud") != client_id or payload.get("iss") not in GOOGLE_ISSUERS
                or payload.get("email_verified") is not True
                or float(payload.get("exp")) <= time.time()):
            return None
    except Exception:
        return None
    key = _google_key(header["kid"])
    if key is None:
        return None
    try:
        key.verify(firma, firmado, padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        return None
    return _norm_email(payload.get("email")) or None


# --- Panel de equipo (admin-only), 2026-07-20 -----------------------------------
# Diego pidió ver, SOLO él, quién tiene cuenta (Supabase Auth), qué rol tiene cada
# uno (o ninguno todavía — alguien que entró con Google pero nadie le asignó rol)
# y aproximar "quién está conectado". Usa la Admin API de Supabase Auth
# (`/auth/v1/admin/users`), que exige la key `service_role` (SUPABASE_KEY, la
# misma que ya usa el backend para todo — nunca la key pública/anon). Ningún
# endpoint de esto existía hasta ahora (ver nota en token_identity más arriba).

def _admin_api_base() -> Optional[str]:
    base = os.environ.get("SUPABASE_URL")
    return base.rstrip("/") + "/auth/v1/admin" if base else None


def _admin_headers() -> Optional[Dict[str, str]]:
    key = os.environ.get("SUPABASE_KEY")
    if not key:
        return None
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def list_supabase_users() -> List[Dict[str, Any]]:
    """Todas las cuentas de Supabase Auth de este proyecto, con su rol (o None
    si nadie se lo asignó todavía) y últimas fechas de acceso. Nunca lanza:
    sin SUPABASE_URL/KEY, red caída, o forma inesperada -> lista vacía (el
    caller lo trata como 'no se pudo cargar', no como 'no hay nadie')."""
    base, headers = _admin_api_base(), _admin_headers()
    if not base or not headers:
        return []
    req = urllib.request.Request(f"{base}/users", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception:
        return []
    raw_users = data.get("users") if isinstance(data, dict) else data
    if not isinstance(raw_users, list):
        return []
    out = []
    for u in raw_users:
        if not isinstance(u, dict):
            continue
        app_meta = u.get("app_metadata") if isinstance(u.get("app_metadata"), dict) else {}
        out.append({
            "id": u.get("id"),
            "email": u.get("email"),
            "full_name": supabase_full_name({"user_metadata": u.get("user_metadata")}),
            "role": app_meta.get("role"),
            "clients": supabase_clients({"app_metadata": app_meta}),
            "created_at": u.get("created_at"),
            "last_sign_in_at": u.get("last_sign_in_at"),
        })
    return out


def set_user_role(user_id: str, role: Optional[str]) -> bool:
    """Asigna (o quita, con role=None) el rol de una cuenta — lo único que
    antes había que hacer a mano en el panel de Supabase. Lee el app_metadata
    actual primero y solo pisa la clave `role`, para no perder otras claves
    que pueda tener ese objeto en el futuro. True si Supabase confirmó el
    cambio; False ante cualquier problema (nunca lanza)."""
    base, headers = _admin_api_base(), _admin_headers()
    if not base or not headers or not user_id:
        return False
    try:
        get_req = urllib.request.Request(f"{base}/users/{user_id}", headers=headers)
        with urllib.request.urlopen(get_req, timeout=10) as r:
            current = json.loads(r.read().decode("utf-8"))
        app_meta = dict(current.get("app_metadata") or {}) if isinstance(current, dict) else {}
        if role:
            app_meta["role"] = role
        else:
            app_meta.pop("role", None)
        body = json.dumps({"app_metadata": app_meta}).encode("utf-8")
        put_req = urllib.request.Request(f"{base}/users/{user_id}", data=body,
                                         headers=headers, method="PUT")
        with urllib.request.urlopen(put_req, timeout=10):
            return True
    except Exception:
        return False


def set_user_clients(user_id: str, clients: List[str]) -> bool:
    """Asigna los clientes a los que queda acotado un usuario (rol "operador"),
    en `app_metadata.clients`. Igual que set_user_role: lee el app_metadata
    actual y solo pisa la clave `clients` (el `role` y lo demás se conservan).
    Lista vacía -> quita la clave. True si Supabase confirmó; False ante
    cualquier problema (nunca lanza)."""
    base, headers = _admin_api_base(), _admin_headers()
    if not base or not headers or not user_id:
        return False
    try:
        get_req = urllib.request.Request(f"{base}/users/{user_id}", headers=headers)
        with urllib.request.urlopen(get_req, timeout=10) as r:
            current = json.loads(r.read().decode("utf-8"))
        app_meta = dict(current.get("app_metadata") or {}) if isinstance(current, dict) else {}
        limpios = [c for c in clients if isinstance(c, str) and c]
        if limpios:
            app_meta["clients"] = limpios
        else:
            app_meta.pop("clients", None)
        body = json.dumps({"app_metadata": app_meta}).encode("utf-8")
        put_req = urllib.request.Request(f"{base}/users/{user_id}", data=body,
                                         headers=headers, method="PUT")
        with urllib.request.urlopen(put_req, timeout=10):
            return True
    except Exception:
        return False
