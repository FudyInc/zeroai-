"""End-to-end HTTP tests — the one layer test_core.py deliberately skips.

test_core.py calls Python functions/classes directly (Zero.run_pipeline, CRM.upsert,
...) — it never goes through a real HTTP request. That leaves a real gap: a request
could break at the FastAPI/Pydantic/auth-middleware/CORS layer while every function
underneath keeps working, and the 297 logic tests would stay green.

This file starts the real `api.py` server as a subprocess (uvicorn) and hits it with
real HTTP requests, using only stdlib (`subprocess` + `urllib`) — no `httpx`/TestClient,
so it adds zero new dependencies beyond what `api.py` already requires to run at all
(fastapi + uvicorn). Deliberately kept separate from test_core.py: that file's whole
point is running with no dependencies beyond stdlib, and this one can't make that
promise (it needs a working `uvicorn`, same as actually running the server would).

If fastapi/uvicorn aren't installed, this file skips itself instead of failing the
whole suite: `python3 -m unittest discover -s tests -t .` includes it automatically
if the imports are present, and just reports "skipped" cleanly if not.

Run alone:  python3 -m unittest tests.test_api_http -v
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from zero.config import PUBLIC_FORM_MAX_PER_HOUR_PER_IP, PUBLIC_FORM_MAX_PER_HOUR_TOTAL

try:
    import uvicorn  # noqa: F401
    _UVICORN_AVAILABLE = True
except ImportError:
    _UVICORN_AVAILABLE = False


def _free_port() -> int:
    """Ask the OS for an unused local port instead of hardcoding one — avoids
    clashing with a dev server (:8800) or another test run."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_until_up(proc: subprocess.Popen, base: str, timeout: float = 30.0) -> None:
    """Poll /api/health until the subprocess server answers, or raise. Shared by
    every test class in this file that spins up its own api.py subprocess."""
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"uvicorn murió antes de arrancar (exit {proc.returncode})")
        try:
            with urllib.request.urlopen(f"{base}/api/health", timeout=1) as r:
                if r.status == 200:
                    return
        except Exception as e:   # noqa: BLE001 — reintenta hasta el timeout
            last_err = e
        time.sleep(0.3)
    raise RuntimeError(f"el servidor no respondió a tiempo en {base}: {last_err}")


def _spawn_uvicorn(argv: list[str], cwd: str, env: dict) -> subprocess.Popen:
    return subprocess.Popen(
        argv, cwd=cwd, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def _start_and_wait(argv: list[str], cwd: str, env: dict, base: str) -> subprocess.Popen:
    """Arranca el subproceso uvicorn y espera a que conteste /api/health, con UN
    reintento completo (matar y relanzar) si el primer arranque no llega a tiempo.

    Encontrado corriendo esta suite completa varias veces seguidas (2026-07-09):
    en aislado, ApiHttpTest/ApiAuthHttpTest siempre arrancan en ~1-2s; pero dentro
    de `unittest discover` completo (36 archivos, algunos con sus propios
    subprocesos) el arranque de ESTE proceso puntual a veces se pasaba de 30s —
    contención de CPU/proceso del entorno, no un problema de api.py. Subir el
    timeout a mano no alcanzaba de forma confiable; un reintento sí, porque un
    segundo arranque casi nunca compite con el mismo pico de carga que tumbó al
    primero."""
    proc = _spawn_uvicorn(argv, cwd, env)
    try:
        _wait_until_up(proc, base)
        return proc
    except Exception:
        proc.kill()
        proc.wait(timeout=5)
    proc = _spawn_uvicorn(argv, cwd, env)
    try:
        _wait_until_up(proc, base)
    except Exception:
        proc.kill()
        raise
    return proc


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _make_supabase_jwt(secret: str, *, email: str = "test@zeroai.cl",
                       role: str | None = "admin", exp_delta: int = 3600,
                       full_name: str | None = None, clients=None,
                       user_clients=None) -> str:
    """Arma un JWT con la misma forma/firma que produce Supabase Auth (HS256,
    base64url, app_metadata.role, user_metadata.full_name) — sin pyjwt, para
    probar zero/auth.py y el auth_guard de api.py sin depender de una cuenta
    real de Supabase."""
    header = {"alg": "HS256", "typ": "JWT"}
    app_metadata = {"role": role} if role is not None else {}
    if clients is not None:
        app_metadata["clients"] = clients
    user_metadata = {"full_name": full_name} if full_name is not None else {}
    if user_clients is not None:   # trampa: NO debe contar para el alcance
        user_metadata["clients"] = user_clients
    payload = {"email": email, "exp": int(time.time()) + exp_delta,
              "app_metadata": app_metadata, "user_metadata": user_metadata}
    header_b64 = _b64url(json.dumps(header).encode())
    payload_b64 = _b64url(json.dumps(payload).encode())
    sig = hmac.new(secret.encode("utf-8"), f"{header_b64}.{payload_b64}".encode("ascii"),
                   hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url(sig)}"


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class ApiHttpTest(unittest.TestCase):
    """Levanta api.py real y prueba de punta a punta: petición -> FastAPI ->
    middleware de auth -> handler -> respuesta JSON. Solo lectura — no manda
    ningún mensaje ni corre el pipeline, así que no ensucia crm.json/state.json
    reales (mismo tipo de chequeo que se hizo a mano varias veces hoy)."""

    WHATSAPP_APP_SECRET = "test-secret-para-el-webhook"

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        repo_root = Path(__file__).resolve().parent.parent
        cls._tmpdir = tempfile.mkdtemp()
        env = dict(os.environ)
        env["STATE_PATH"] = os.path.join(cls._tmpdir, "state.json")
        env["CRM_PATH"] = os.path.join(cls._tmpdir, "crm.json")
        env["SUPABASE_URL"] = ""
        env["SUPABASE_KEY"] = ""
        from zero.memory import SessionMemory
        from zero.client_integrations import secret_key
        memory = SessionMemory(env["STATE_PATH"])
        memory.register_client("acme", "GROWTH")
        memory.save()
        env[secret_key("acme", "WHATSAPP_APP_SECRET")] = cls.WHATSAPP_APP_SECRET
        # Vacío, no ausente: zero/_env.py::load_env usa os.environ.setdefault, así
        # que si la key falta del todo y existe un .env real en el repo (como en
        # producción) con AUTH_PASSWORD configurada, el subproceso la vuelve a
        # levantar de ahí y este test class deja de estar realmente "sin auth" —
        # encontrado corriendo esta suite en el Ubuntu de producción, donde esto
        # causaba 401 en vez de 200/404 en tres tests. Un valor vacío sí queda
        # "presente" para setdefault, y auth_enabled() lo trata como deshabilitado
        # (bool('') es False) — sin auth de verdad, sin importar qué haya en el
        # .env del repo.
        env["AUTH_PASSWORD"] = ""  # legado, zero/auth.py ya no lo lee — inofensivo, se deja
        # Mismo problema que describe el comentario de arriba, ahora para el modelo
        # por-persona: si alguna vez existe un users.json REAL en la raíz del repo
        # (una vez Diego dé de alta cuentas de verdad), este subproceso no debe
        # heredarlo — apunta a un archivo que a propósito no existe, así
        # auth_enabled() da False sin importar qué haya en el repo real.
        env["AUTH_USERS_PATH"] = os.path.join(tempfile.mkdtemp(), "users.json")
        # Escotilla de la suite, no de producción. Estos tests levantan uvicorn sin
        # ANTHROPIC_API_KEY ni LOCAL_MODEL porque prueban PLOMERÍA —auth, rutas, formas
        # de respuesta—, no calidad de agente. Desde que ZERO dejó de ser mock-first
        # (2026-09-08) el backend responde 503 sin motor real, así que sin esto la
        # plomería no se puede probar. Ver api.py::_mock_permitido.
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        # Mismo gotcha otra vez, ahora para el tercer mecanismo de auth_enabled():
        # en el Ubuntu de producción SUPABASE_JWT_SECRET SÍ está configurado de
        # verdad — sin vaciarlo acá, este subproceso "sin auth" deja de estarlo.
        env["SUPABASE_JWT_SECRET"] = ""
        env["WHATSAPP_APP_SECRET"] = cls.WHATSAPP_APP_SECRET
        # Mismo problema que AUTH_PASSWORD arriba: en el Ubuntu real, el .env
        # del repo trae LOCAL_MODEL configurado — sin fijarlo vacío acá, este
        # test se comporta distinto según en qué máquina corra (mock en el Mac,
        # "live" en producción) en vez de un mock determinista y predecible.
        env["LOCAL_MODEL"] = ""
        env["ANTHROPIC_API_KEY"] = ""
        # También OpenAI: desde el 2026-09-08 hay una OPENAI_API_KEY real en el
        # .env del repo, y `_agents_best` la lee. Sin apagarla acá, estos tests
        # heredan un motor de verdad y dejan de probar el caso "sin motor".
        env["OPENAI_API_KEY"] = ""
        cls.proc = _start_and_wait(
            [sys.executable, "-m", "uvicorn", "api:app", "--port", str(cls.port),
             "--log-level", "warning"],
            str(repo_root), env, cls.base,
        )

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is None:
            return
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        shutil.rmtree(getattr(cls, "_tmpdir", "") or "", ignore_errors=True)

    def _get(self, path: str):
        with urllib.request.urlopen(f"{self.base}{path}", timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def test_health(self):
        status, body = self._get("/api/health")
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])

    def test_campaign_ads_sin_meta_es_unavailable_sin_items(self):
        status, body = self._get("/api/campaigns/ads?client=acme")
        self.assertEqual(status, 200)
        self.assertEqual((body["source"], body["items"], body["currency"]), ("unavailable", [], "CLP"))
        self.assertTrue(body["reason"])
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._get("/api/campaigns/ads?client=acme&since=ayer")
        self.assertEqual(caught.exception.code, 400)

    def test_pooledge_direct_quote_requires_shipping_review(self):
        # PoolEdge opera con el id `losetaschile`; "pooledge" no es un cliente.
        request = urllib.request.Request(
            f"{self.base}/api/quote",
            data=json.dumps({"client": "losetaschile", "items": [
                {"id": "borde-recto", "qty": 2}]}).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(caught.exception.code, 409)
        self.assertIn("despacho", json.loads(caught.exception.read())["detail"])

    def test_vendors_shape_over_real_http(self):
        """Mismo contrato que GET /api/vendors — pero probado sobre HTTP real,
        no solo llamando a vendor_summary/clients_count_for en Python."""
        status, body = self._get("/api/vendors")
        self.assertEqual(status, 200)
        self.assertIn("vendors", body)
        self.assertGreaterEqual(len(body["vendors"]), 2)
        for v in body["vendors"]:
            self.assertEqual(
                set(v),
                {"id", "name", "photo", "tone", "phone", "whatsapp_phone_id", "clients_count"},
            )

    def test_clients_endpoint_over_real_http(self):
        """Nunca debe dar 500 — ni con CRM local ni con Supabase caído/mal
        configurado. Supabase carga perezoso (por diseño), así que un fallo real
        solo aparece en el primer query, no al construir el cliente — de ahí que
        este chequeo tenga que ser sobre HTTP real, no sobre la función en Python.
        Regresión directa de un bug encontrado el 2026-07-04: SupabaseError sin
        capturar tiraba un 500 crudo en vez de un 503 claro."""
        try:
            status, body = self._get("/api/clients")
            self.assertEqual(status, 200)
            self.assertIn("clients", body)
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 503, "un fallo de Supabase debe degradar a 503, nunca a 500")
            detail = json.loads(e.read().decode("utf-8"))
            self.assertIn("no disponible", detail["detail"])

    def test_leads_search_short_query_is_400(self):
        """La validación de largo mínimo vive en api.py (HTTPException), no en
        CRM.search() — por eso este chequeo tiene que ser sobre HTTP real, no
        sobre la función en Python (igual razón que test_clients_endpoint arriba)."""
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self._get("/api/leads/search?client=acme&q=a")
        self.assertEqual(cm.exception.code, 400)

    def test_leads_search_shape_over_real_http(self):
        """Nunca debe dar 500 — con CRM local o con Supabase (cuando está
        configurado, esto pega de verdad, solo lectura, cero riesgo de
        ensuciar datos). No se afirma contenido real: los datos de producción
        cambian; solo se confirma el contrato de la respuesta. Mismo patrón que
        test_clients_endpoint_over_real_http: un Supabase caído/pausado degrada
        a 503 claro, nunca a un 500 crudo."""
        try:
            _, clients_body = self._get("/api/clients")
            if not clients_body.get("clients"):
                self.skipTest("sin negocios registrados")
            client = urllib.parse.quote(clients_body["clients"][0], safe="")
            status, body = self._get(f"/api/leads/search?client={client}&q=zzz-no-deberia-matchear-nada-real")
            self.assertEqual(status, 200)
            self.assertEqual(set(body), {"results", "q", "limit"})
            self.assertEqual(body["results"], [])
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 503, "un fallo de Supabase debe degradar a 503, nunca a 500")
            detail = json.loads(e.read().decode("utf-8"))
            self.assertIn("no disponible", detail["detail"])

    def test_auth_status_endpoint(self):
        status, body = self._get("/api/auth/status")
        self.assertEqual(status, 200)
        self.assertIn("enabled", body)
        self.assertIn("authenticated", body)

    def test_config_exposes_explicit_engine_mode(self):
        """Antes había que inferir si el motor corría real o mock combinando
        los campos `anthropic`/`local_model` a mano — ahora /api/config lo dice
        directo, calculado con la misma función que decide el backend en cada
        request real (_agents_best), no solo mirando qué keys están seteadas."""
        status, body = self._get("/api/config")
        self.assertEqual(status, 200)
        self.assertIn("engine_mode", body)
        self.assertIn("engine", body)
        # Sin LOCAL_MODEL/ANTHROPIC_API_KEY (ver setUpClass) → mock, sin motor.
        self.assertEqual(body["engine_mode"], "mock")
        self.assertIsNone(body["engine"])

    def test_unknown_route_is_404_not_500(self):
        """Si esto alguna vez devuelve 500 en vez de 404, algo se rompió en el
        manejo de errores de FastAPI/la app — señal de alarma real."""
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/esto-no-existe")
        self.assertEqual(ctx.exception.code, 404)

    def test_leads_clear_requires_confirm_to_match_client(self):
        """DELETE /api/leads exige repetir el nombre del cliente en `confirm` —
        segunda barrera contra un click/curl accidental, además del gate
        admin-only. Deliberadamente NO se prueba el borrado real acá: esta clase
        puede correr contra Supabase real si la máquina tiene SUPABASE_URL/KEY en
        su .env (ver otros tests de esta clase que degradan a 503) — la lógica
        de borrado en sí ya está cubierta sin red en CRMTest.test_clear_*."""
        req = urllib.request.Request(
            f"{self.base}/api/leads?client=acme&confirm=otro-nombre", method="DELETE")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 400)

    def test_send_outreach_on_unknown_lead_is_400_not_500(self):
        """POST /api/leads/{key}/send sobre una key que no existe (para nada
        cerca de un lead real) debe degradar a un 400 claro, nunca un 500 —
        misma cautela de la clase: solo lectura, cero riesgo de escribir en
        Supabase real si esta máquina tiene credenciales configuradas. Mismo
        patrón que test_clients_endpoint_over_real_http: si esta máquina tiene
        SUPABASE_URL/KEY reales pero Supabase no responde bien, el handler
        global de SupabaseError degrada a 503 en vez de un 500 crudo — eso
        también es un resultado válido acá, no un fallo de este test."""
        data = json.dumps({}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/leads/zzz-no-deberia-existir-nunca/send?client=acme",
            data=data, method="POST", headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertIn(ctx.exception.code, (400, 503))

    def _post_webhook(self, body: bytes, signature: str | None):
        headers = {"Content-Type": "application/json"}
        if signature is not None:
            headers["X-Hub-Signature-256"] = signature
        req = urllib.request.Request(
            f"{self.base}/api/webhooks/whatsapp", data=body, method="POST", headers=headers,
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def test_webhook_rejects_unsigned_request(self):
        """Sobre HTTP real: sin firma, o con una firma que no cuadra, el webhook
        rechaza con 403 — nunca procesa el payload. Prueba la conexión real
        api.py -> verify_meta_signature, no solo la función aislada."""
        body = b'{"entry": [{"changes": [{"value": {"messages": []}}]}]}'
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post_webhook(body, signature=None)
        self.assertEqual(ctx.exception.code, 403)

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post_webhook(body, signature="sha256=firma-que-no-cuadra")
        self.assertEqual(ctx.exception.code, 403)

    def test_webhook_accepts_correctly_signed_request(self):
        import hashlib
        import hmac
        body = b'{"entry": [{"changes": [{"value": {"messages": []}}]}]}'
        sig = "sha256=" + hmac.new(
            self.WHATSAPP_APP_SECRET.encode("utf-8"), body, hashlib.sha256
        ).hexdigest()
        status, resp = self._post_webhook(body, signature=sig)
        self.assertEqual(status, 200)
        self.assertEqual(resp["received"], 0)   # payload vacío, pero se procesó

    def test_webhook_signature_cannot_inject_another_business_phone(self):
        body = json.dumps({"entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": "other-business-phone"},
            "messages": [{"from": "56911111111", "type": "text", "text": {"body": "hola"}}],
        }}]}]}).encode()
        sig = "sha256=" + hmac.new(self.WHATSAPP_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
        status, response = self._post_webhook(body, signature=sig)
        self.assertEqual(status, 200)
        self.assertEqual(response["received"], 0)


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class ApiAuthHttpTest(unittest.TestCase):
    """Prueba el login por-persona de punta a punta, sobre HTTP real —
    zero/auth.py ya tiene tests unitarios de valid_token()/token_username(),
    pero eso no prueba que el middleware de api.py (auth_guard) realmente lo
    aplique en cada request. Corre en un subproceso PROPIO (con una cuenta
    real dada de alta en un users.json temporal) separado de ApiHttpTest de
    arriba, que corre a propósito sin cuentas para poder probar los demás
    endpoints libremente."""

    USERNAME = "diego"
    PASSWORD = "s3cret-para-el-test"

    @classmethod
    def setUpClass(cls):
        from zero import auth
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        repo_root = Path(__file__).resolve().parent.parent
        cls._tmpdir = tempfile.mkdtemp()
        cls.users_path = os.path.join(cls._tmpdir, "users.json")
        # auth.add_user() lee/escribe AUTH_USERS_PATH en vivo — se lo apunta
        # acá (este proceso) solo para crear el archivo; después se le pasa
        # el MISMO path al subproceso de abajo, para que lea la misma cuenta.
        prev = os.environ.get("AUTH_USERS_PATH")
        os.environ["AUTH_USERS_PATH"] = cls.users_path
        try:
            auth.add_user(cls.USERNAME, cls.PASSWORD)
        finally:
            if prev is None:
                os.environ.pop("AUTH_USERS_PATH", None)
            else:
                os.environ["AUTH_USERS_PATH"] = prev
        env = dict(os.environ)
        env["AUTH_USERS_PATH"] = cls.users_path
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        # Vacío, no ausente: si falta del todo, zero/_env.py::load_env() (usa
        # os.environ.setdefault) lo vuelve a levantar del .env real del repo
        # — mismo gotcha ya documentado arriba para AUTH_PASSWORD/LOCAL_MODEL.
        # En el Mac de desarrollo SUPABASE_URL apunta a un proyecto roto; en
        # el Ubuntu de producción LOCAL_MODEL apunta a un Ollama real —
        # cualquiera de los dos deja este test class a merced de una red o un
        # modelo real (encontrado corriendo esta suite en producción por
        # primera vez: /api/forecast entero se puso a esperar a Ollama de
        # verdad y voló el timeout de 5s del test).
        env["SUPABASE_URL"] = ""
        env["SUPABASE_KEY"] = ""
        env["LOCAL_MODEL"] = ""
        env["ANTHROPIC_API_KEY"] = ""
        # También OpenAI: desde el 2026-09-08 hay una OPENAI_API_KEY real en el
        # .env del repo, y `_agents_best` la lee. Sin apagarla acá, estos tests
        # heredan un motor de verdad y dejan de probar el caso "sin motor".
        env["OPENAI_API_KEY"] = ""
        cls.proc = _start_and_wait(
            [sys.executable, "-m", "uvicorn", "api:app", "--port", str(cls.port),
             "--log-level", "warning"],
            str(repo_root), env, cls.base,
        )

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        shutil.rmtree(getattr(cls, "_tmpdir", "") or "", ignore_errors=True)

    def _get(self, path: str, token: str | None = None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        req = urllib.request.Request(f"{self.base}{path}", headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _login(self, username: str, password: str) -> str:
        req = urllib.request.Request(
            f"{self.base}/api/login", method="POST",
            data=json.dumps({"username": username, "password": password}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))["token"]

    def test_protected_endpoint_without_token_is_401(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/vendors")
        self.assertEqual(ctx.exception.code, 401)

    def test_protected_endpoint_with_garbage_token_is_401(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/vendors", token="esto-no-es-un-token-valido")
        self.assertEqual(ctx.exception.code, 401)

    def test_login_with_wrong_password_is_401(self):
        req = urllib.request.Request(
            f"{self.base}/api/login", method="POST",
            data=json.dumps({"username": self.USERNAME, "password": "password-incorrecta"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_login_with_unknown_username_is_401(self):
        req = urllib.request.Request(
            f"{self.base}/api/login", method="POST",
            data=json.dumps({"username": "nadie-dado-de-alta", "password": self.PASSWORD}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_login_then_protected_endpoint_with_valid_token_works(self):
        token = self._login(self.USERNAME, self.PASSWORD)
        status, body = self._get("/api/vendors", token=token)
        self.assertEqual(status, 200)
        self.assertIn("vendors", body)

    def test_auth_status_reports_username_when_authenticated(self):
        token = self._login(self.USERNAME, self.PASSWORD)
        status, body = self._get("/api/auth/status", token=token)
        self.assertEqual(status, 200)
        self.assertEqual(body["username"], self.USERNAME)

    def test_expired_token_is_rejected_over_real_http(self):
        """El corazón de 'expiración de sesión probada': un token vencido —
        firmado con el MISMO hash de password real que el subproceso ya tiene
        guardado en users.json, así que la firma es válida — debe ser
        rechazado igual, porque ya pasó su tiempo de vida. Se firma con
        zero.auth directamente (no hay forma de esperar 7 días en un test)
        apuntando al mismo AUTH_USERS_PATH que usa el subproceso, para
        producir un token con firma legítima pero `exp` en el pasado."""
        prev = os.environ.get("AUTH_USERS_PATH")
        os.environ["AUTH_USERS_PATH"] = self.users_path
        try:
            from zero import auth
            expired = auth.make_token(self.USERNAME, ttl=-10)
        finally:
            if prev is None:
                os.environ.pop("AUTH_USERS_PATH", None)
            else:
                os.environ["AUTH_USERS_PATH"] = prev
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/vendors", token=expired)
        self.assertEqual(ctx.exception.code, 401)

    def test_open_endpoints_never_require_a_token(self):
        for path in ("/api/health", "/api/auth/status", "/api/public/plans"):
            status, _ = self._get(path)
            self.assertEqual(status, 200, path)

    def test_public_plans_accessible_without_token_and_shape(self):
        """La landing pública consume esto sin login — tiene que responder
        incluso con una cuenta real configurada (este test class corre con
        una de verdad, a diferencia de ApiHttpTest de arriba). Nunca debe
        filtrar MRR ni datos de clientes reales — solo
        segment/price_clp/leads_per_mo, por tier."""
        status, body = self._get("/api/public/plans")
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"plans"})
        plans = body["plans"]
        self.assertEqual(set(plans), {"STARTER", "GROWTH", "SCALE", "ENTERPRISE"})
        for tier, info in plans.items():
            self.assertEqual(set(info), {"segment", "price_clp", "leads_per_mo"}, tier)
        # ENTERPRISE es a medida: se expone tal cual (None), la landing decide
        # cómo mostrarlo (ej. "Hablar con nosotros").
        self.assertIsNone(plans["ENTERPRISE"]["price_clp"])
        self.assertIsNone(plans["ENTERPRISE"]["leads_per_mo"])
        # Nunca debe verse nada de "mrr" ni pinta de dato de cliente real.
        self.assertNotIn("mrr_clp", body)


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class ApiSupabaseAuthHttpTest(unittest.TestCase):
    """Login vía Supabase Auth (Google) + roles, sobre HTTP real — el
    auth_guard de api.py tiene que aplicar el rol en cada request, no basta
    con que zero/auth.py lo calcule bien aislado (ver SupabaseJWTAuthTest en
    test_core.py para esos). Subproceso PROPIO con SUPABASE_JWT_SECRET
    configurado y SIN cuentas locales (AUTH_USERS_PATH apunta a un archivo
    que a propósito no existe) — así el único camino de auth activo es el
    JWT; el fallback local (que da "admin" gratis) no debe contaminar las
    pruebas de restricción por rol."""

    JWT_SECRET = "otro-jwt-secret-de-prueba-para-http"

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        repo_root = Path(__file__).resolve().parent.parent
        cls._tmpdir = tempfile.mkdtemp()
        env = dict(os.environ)
        env["STATE_PATH"] = os.path.join(cls._tmpdir, "state.json")
        env["CRM_PATH"] = os.path.join(cls._tmpdir, "crm.json")
        from zero.memory import SessionMemory
        memory = SessionMemory(env["STATE_PATH"])
        memory.register_client("acme", "GROWTH")
        memory.save()
        cls.excel_review = Path(cls._tmpdir) / "revision.json"
        env["POOLEDGE_EXCEL_REVIEW_FILE"] = str(cls.excel_review)
        env["SUPABASE_JWT_SECRET"] = cls.JWT_SECRET
        env["AUTH_USERS_PATH"] = os.path.join(tempfile.mkdtemp(), "users.json")
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        # Vacío, no ausente: si falta del todo, zero/_env.py::load_env() (usa
        # os.environ.setdefault) lo vuelve a levantar del .env real del repo
        # — mismo gotcha ya documentado arriba para AUTH_PASSWORD/LOCAL_MODEL.
        # En el Mac de desarrollo SUPABASE_URL apunta a un proyecto roto; en
        # el Ubuntu de producción LOCAL_MODEL apunta a un Ollama real —
        # cualquiera de los dos deja este test class a merced de una red o un
        # modelo real (encontrado corriendo esta suite en producción por
        # primera vez: /api/forecast entero se puso a esperar a Ollama de
        # verdad y voló el timeout de 5s del test).
        env["SUPABASE_URL"] = ""
        env["SUPABASE_KEY"] = ""
        env["LOCAL_MODEL"] = ""
        env["ANTHROPIC_API_KEY"] = ""
        # También OpenAI: desde el 2026-09-08 hay una OPENAI_API_KEY real en el
        # .env del repo, y `_agents_best` la lee. Sin apagarla acá, estos tests
        # heredan un motor de verdad y dejan de probar el caso "sin motor".
        env["OPENAI_API_KEY"] = ""
        cls.proc = _start_and_wait(
            [sys.executable, "-m", "uvicorn", "api:app", "--port", str(cls.port),
             "--log-level", "warning"],
            str(repo_root), env, cls.base,
        )

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        shutil.rmtree(cls._tmpdir, ignore_errors=True)

    def _get(self, path: str, token: str | None = None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        req = urllib.request.Request(f"{self.base}{path}", headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _jwt(self, **kw) -> str:
        return _make_supabase_jwt(self.JWT_SECRET, **kw)

    def test_excel_review_requires_assigned_business_and_reports_missing_file(self):
        path = "/api/pooledge/excel-review?client=losetaschile"
        for token, code in ((None, 401), (self._jwt(role="cco"), 403),
                            (self._jwt(role="operador", clients=["acme"]), 404)):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self._get(path, token)
            self.assertEqual(caught.exception.code, code)
        operator = self._jwt(role="operador", clients=["losetaschile"])
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._get(path, operator)
        self.assertEqual(caught.exception.code, 503)
        issue = {"order_id": "PE-201126-0000", "reason": "Total de piezas inconsistente"}
        self.excel_review.write_text(json.dumps({
            "updated_at": "2026-11-20T12:00:00Z", "issues": [dict(issue, raw="dato privado")],
        }))
        for token in (operator, self._jwt(role="admin")):
            status, body = self._get(path, token)
            self.assertEqual(status, 200)
            self.assertEqual(body["issues"], [issue])
            self.assertNotIn("orders", body)
        self.excel_review.write_text("{}")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._get(path, operator)
        self.assertEqual(caught.exception.code, 503)

    def test_excel_review_exposes_only_safe_order_history_to_assigned_roles(self):
        path = "/api/pooledge/excel-review?client=losetaschile"
        current = {"at": None, "pieces": 64, "total": 524000}
        pending = {"at": "2026-11-20T12:00:00+00:00", "pieces": 68, "total": 548000}
        revision = dict(pending, reason=None)
        rejected = {"at": "2026-11-19T12:00:00+00:00", "pieces": None, "total": None,
                    "reason": "Total de piezas inconsistente"}
        expected = {"order_id": "PE-201126-0000", "status": "queued", "reason": None,
                    "current": current, "pending": pending, "history": [rejected, revision]}
        order = dict(expected, name="Cliente privado",
                     current=dict(current, phone="dato privado"),
                     pending=dict(pending, address="dato privado"),
                     history=[dict(rejected, raw="dato privado"), dict(revision, notes="dato privado")])
        report = {"updated_at": pending["at"], "issues": [], "orders": [order]}
        self.excel_review.write_text(json.dumps(report), encoding="utf-8")
        self.addCleanup(self.excel_review.unlink, missing_ok=True)

        operator = self._jwt(role="operador", clients=["losetaschile"])
        for token in (operator, self._jwt(role="admin")):
            status, body = self._get(path, token)
            self.assertEqual(status, 200)
            self.assertEqual(body["orders"], [expected])
        for token, code in ((None, 401), (self._jwt(role="cco"), 403),
                            (self._jwt(role="operador", clients=["acme"]), 404)):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self._get(path, token)
            self.assertEqual(caught.exception.code, code)

        order["history"][0]["total"] = {"phone": "dato privado"}
        self.excel_review.write_text(json.dumps(report), encoding="utf-8")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._get(path, operator)
        self.assertEqual(caught.exception.code, 503)

    def test_admin_jwt_passes_any_route(self):
        # /api/vendors no está en la lista de rutas permitidas para "cro" —
        # solo un admin debería poder verla.
        status, body = self._get("/api/vendors", token=self._jwt(role="admin"))
        self.assertEqual(status, 200)
        self.assertIn("vendors", body)

    def test_team_panel_is_admin_only(self):
        """Panel de Equipo — sin entrada en _ROLE_ALLOWED, admin-only por
        default fail-closed (mismo patrón que /api/vendors)."""
        status, body = self._get("/api/team", token=self._jwt(role="admin"))
        self.assertEqual(status, 200)
        self.assertIn("users", body)
        self.assertIn("configured", body)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/team", token=self._jwt(role="cro"))
        self.assertEqual(ctx.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/team", token=self._jwt(role="cto"))
        self.assertEqual(ctx.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/team", token=self._jwt(role="cco"))
        self.assertEqual(ctx.exception.code, 403)

    def test_cro_jwt_passes_allowed_route(self):
        status, body = self._get("/api/clients", token=self._jwt(role="cro", email="lucas@zeroai.cl"))
        self.assertEqual(status, 200)
        self.assertIn("clients", body)

    def test_cro_jwt_gets_403_outside_allowed_routes(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/vendors", token=self._jwt(role="cro"))
        self.assertEqual(ctx.exception.code, 403)

    def test_cro_jwt_gets_403_on_config(self):
        # el caso "dudoso" reportado a Diego: /api/config queda SOLO admin,
        # aunque Vender.jsx lea una parte de ahí — ver REPORT.
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/config", token=self._jwt(role="cro"))
        self.assertEqual(ctx.exception.code, 403)

    def test_cto_jwt_passes_allowed_route(self):
        status, body = self._get("/api/forecast?client=acme",
                                 token=self._jwt(role="cto", email="alejandro@zeroai.cl"))
        self.assertEqual(status, 200)

    def test_cto_jwt_gets_403_outside_allowed_routes(self):
        # Campañas/Vender/Clientes son de "cro" — cto (Alejandro) queda
        # dedicado a Leads/Pipeline/Forecast, sin esto.
        for path in ("/api/accounts", "/api/campaigns?client=acme", "/api/emails"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._get(path, token=self._jwt(role="cto"))
            self.assertEqual(ctx.exception.code, 403, path)

    def test_cto_jwt_gets_403_on_finance(self):
        # /api/finance es EXCLUSIVO de cro — ni siquiera cto lo tiene.
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/finance", token=self._jwt(role="cto"))
        self.assertEqual(ctx.exception.code, 403)

    def test_cro_and_cto_share_dashboard_pipeline_and_forecast(self):
        # Vista operativa común de ambos roles — el home (KPIs), el board de
        # Pipeline y Forecast. cro además tiene su propio set exclusivo
        # (Clientes/Campañas/Vender/Finanzas) probado en los tests de arriba.
        for role in ("cro", "cto"):
            status, _ = self._get("/api/kpis?client=acme", token=self._jwt(role=role))
            self.assertEqual(status, 200, role)
            status, _ = self._get("/api/board?client=acme", token=self._jwt(role=role))
            self.assertEqual(status, 200, role)
            status, _ = self._get("/api/forecast?client=acme", token=self._jwt(role=role))
            self.assertEqual(status, 200, role)

    def test_cco_jwt_passes_allowed_route(self):
        status, body = self._get("/api/vendors", token=self._jwt(role="cco", email="maureen@zeroai.cl"))
        self.assertEqual(status, 200)
        self.assertIn("vendors", body)

    def test_cco_jwt_gets_403_outside_allowed_routes(self):
        # Forecast/Clientes/Finanzas/Configuración son terreno de plata/técnico,
        # no de contenido — cco (Maureen) no los tiene.
        for path in ("/api/forecast?client=acme", "/api/accounts", "/api/finance", "/api/config"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._get(path, token=self._jwt(role="cco"))
            self.assertEqual(ctx.exception.code, 403, path)

    def test_cco_jwt_can_review_and_send_outreach(self):
        # El caso de uso central del rol: ver el board/leads y poder mandar un
        # borrador aprobado (POST /api/leads/{key}/send cae bajo el mismo
        # prefijo que POST /api/leads).
        status, _ = self._get("/api/board?client=acme", token=self._jwt(role="cco"))
        self.assertEqual(status, 200)
        status, _ = self._get("/api/leads?client=acme", token=self._jwt(role="cco"))
        self.assertEqual(status, 200)

    def test_expired_jwt_is_401(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/vendors", token=self._jwt(role="admin", exp_delta=-10))
        self.assertEqual(ctx.exception.code, 401)

    def test_tampered_jwt_is_401(self):
        tok = self._jwt(role="admin")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/vendors", token=tok[:-4] + "xxxx")
        self.assertEqual(ctx.exception.code, 401)

    def test_jwt_without_role_is_403(self):
        # fail closed: autenticado (firma OK) pero sin app_metadata.role → 403,
        # nunca "ve todo por defecto".
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/clients", token=self._jwt(role=None))
        self.assertEqual(ctx.exception.code, 403)

    def test_auth_status_reports_role(self):
        status, body = self._get("/api/auth/status",
                                 token=self._jwt(role="cro", email="lucas@zeroai.cl"))
        self.assertEqual(status, 200)
        self.assertEqual(body["role"], "cro")
        self.assertEqual(body["username"], "lucas@zeroai.cl")

    def test_auth_status_reports_full_name(self):
        status, body = self._get("/api/auth/status", token=self._jwt(
            role="admin", email="diego@zeroai.cl", full_name="Diego Mardones"))
        self.assertEqual(status, 200)
        self.assertEqual(body["full_name"], "Diego Mardones")

    def test_auth_status_full_name_none_without_user_metadata(self):
        status, body = self._get("/api/auth/status", token=self._jwt(role="admin"))
        self.assertEqual(status, 200)
        self.assertIsNone(body["full_name"])


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class ProgrammedFunctionsHttpTest(unittest.TestCase):
    """Fase 2 (registro de funciones programadas) — CRUD + /run sobre HTTP
    real, admin-only. Subproceso PROPIO con STATE_PATH/CRM_PATH apuntando a un
    tempdir (nunca toca el state.json/crm.json real del repo — ver el override
    por env var que se agregó en api.py junto con esto) y auth JWT habilitada,
    mismo patrón que ApiSupabaseAuthHttpTest.

    No mockea Docker: en una máquina sin Docker (como la de desarrollo),
    run_sandboxed ya devuelve un error determinista ("Docker no disponible")
    en vez de lanzar — sirve igual para confirmar que /run arma el ctx, llama
    a run_sandboxed y persiste last_run de verdad. La ejecución real dentro de
    Docker ya está cubierta en tests/test_sandbox.py — no se duplica acá,
    según pide el prompt de fase 2."""

    JWT_SECRET = "jwt-secret-para-funciones"

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        repo_root = Path(__file__).resolve().parent.parent
        cls._tmpdir = tempfile.mkdtemp()
        env = dict(os.environ)
        env["SUPABASE_JWT_SECRET"] = cls.JWT_SECRET
        env["AUTH_USERS_PATH"] = os.path.join(tempfile.mkdtemp(), "users.json")
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        env["STATE_PATH"] = os.path.join(cls._tmpdir, "state.json")
        env["CRM_PATH"] = os.path.join(cls._tmpdir, "crm.json")
        from zero.memory import SessionMemory
        memory = SessionMemory(env["STATE_PATH"])
        memory.register_client("acme", "GROWTH")
        memory.save()
        # Mismos gotchas ya documentados arriba (ApiSupabaseAuthHttpTest): sin
        # esto, el subproceso puede heredar Supabase/Ollama/Anthropic reales
        # del .env del repo y dejar de ser un entorno de test aislado.
        env["SUPABASE_URL"] = ""
        env["SUPABASE_KEY"] = ""
        env["LOCAL_MODEL"] = ""
        env["ANTHROPIC_API_KEY"] = ""
        # También OpenAI: desde el 2026-09-08 hay una OPENAI_API_KEY real en el
        # .env del repo, y `_agents_best` la lee. Sin apagarla acá, estos tests
        # heredan un motor de verdad y dejan de probar el caso "sin motor".
        env["OPENAI_API_KEY"] = ""
        cls.proc = _start_and_wait(
            [sys.executable, "-m", "uvicorn", "api:app", "--port", str(cls.port),
             "--log-level", "warning"],
            str(repo_root), env, cls.base,
        )

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        shutil.rmtree(getattr(cls, "_tmpdir", "") or "", ignore_errors=True)

    def _get(self, path: str, token: str | None = None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        req = urllib.request.Request(f"{self.base}{path}", headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _send(self, path: str, body: dict, token: str | None = None, method: str = "POST"):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=20) as r:   # /run puede correr Docker real en CI
            return r.status, json.loads(r.read().decode("utf-8"))

    def _delete(self, path: str, token: str | None = None):
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        req = urllib.request.Request(f"{self.base}{path}", headers=headers, method="DELETE")
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _jwt(self, **kw) -> str:
        return _make_supabase_jwt(self.JWT_SECRET, **kw)

    def test_non_admin_gets_403_on_every_functions_endpoint(self):
        cro = self._jwt(role="cro")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/functions?client=acme", token=cro)
        self.assertEqual(ctx.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._send("/api/functions", {"name": "x", "code": "result=1",
                                          "lookup_scope": {"client_id": "acme"}}, token=cro)
        self.assertEqual(ctx.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._delete("/api/functions/algo?client=acme", token=cro)
        self.assertEqual(ctx.exception.code, 403)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._send("/api/functions/algo/run?client=acme", {}, token=cro)
        self.assertEqual(ctx.exception.code, 403)

    def test_admin_create_run_and_delete_lifecycle(self):
        admin = self._jwt(role="admin", email="diego@zeroai.cl")
        status, body = self._send("/api/functions", {
            "name": "Contar leads nuevos",
            "code": "result = len(ctx['leads'])",
            "lookup_scope": {"client_id": "acme", "stage": "new"},
        }, token=admin)
        self.assertEqual(status, 200)
        fn = body["function"]
        self.assertEqual(fn["name"], "Contar leads nuevos")
        self.assertEqual(fn["lookup_scope"], {"client_id": "acme", "stage": "new"})
        self.assertTrue(fn["enabled"])
        self.assertEqual(fn["created_by"], "diego@zeroai.cl")
        self.assertIsNone(fn["last_run"])
        fid = fn["id"]

        status, body = self._get("/api/functions?client=acme", token=admin)
        self.assertEqual(status, 200)
        self.assertIn(fid, {f["id"] for f in body["functions"]})

        status, body = self._send(f"/api/functions/{fid}/run?client=acme", {}, token=admin)
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {"function", "run"})
        # `actions` (el reporte de acciones pedidas) solo aparece si la corrida
        # terminó sin error — sin Docker en esta máquina, no está.
        self.assertLessEqual({"result", "stdout", "error"}, set(body["run"]))
        last_run = body["function"]["last_run"]
        self.assertIsNotNone(last_run)
        self.assertEqual(set(last_run), {"at", "ok", "result_summary", "error", "actions"})

        # quedó guardado de verdad — no solo en la respuesta de /run
        status, body = self._get("/api/functions?client=acme", token=admin)
        saved = next(f for f in body["functions"] if f["id"] == fid)
        self.assertIsNotNone(saved["last_run"])

        status, _ = self._delete(f"/api/functions/{fid}?client=acme", token=admin)
        self.assertEqual(status, 200)
        status, body = self._get("/api/functions?client=acme", token=admin)
        self.assertNotIn(fid, {f["id"] for f in body["functions"]})

    def test_run_unknown_function_is_404(self):
        admin = self._jwt(role="admin")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._send("/api/functions/no-existe-nunca/run?client=acme", {}, token=admin)
        self.assertEqual(ctx.exception.code, 404)

    def test_disabled_function_cannot_be_run(self):
        admin = self._jwt(role="admin")
        _, body = self._send("/api/functions", {
            "name": "Deshabilitada", "code": "result = 1",
            "lookup_scope": {"client_id": "acme"}, "enabled": False,
        }, token=admin)
        fid = body["function"]["id"]
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._send(f"/api/functions/{fid}/run?client=acme", {}, token=admin)
        self.assertEqual(ctx.exception.code, 409)

    def test_create_without_name_is_400(self):
        admin = self._jwt(role="admin")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._send("/api/functions", {"name": "   ", "code": "",
                                          "lookup_scope": {"client_id": "acme"}}, token=admin)
        self.assertEqual(ctx.exception.code, 400)

    def test_create_with_schedule_sets_next_run(self):
        admin = self._jwt(role="admin")
        _, body = self._send("/api/functions", {
            "name": "Nudge diario", "code": "result = len(ctx['leads'])",
            "lookup_scope": {"client_id": "acme"},
            "schedule": {"interval_minutes": 5},
        }, token=admin)
        fn = body["function"]
        self.assertEqual(fn["schedule"], {"interval_minutes": 5})
        self.assertIsNotNone(fn["next_run"])
        next_run = datetime.fromisoformat(fn["next_run"])
        self.assertGreater(next_run, datetime.now(timezone.utc))

    def test_create_without_schedule_has_no_next_run(self):
        """Comportamiento de siempre, sin cambios — una función sin `schedule`
        nunca se auto-dispara (queda 100% manual, igual que antes de este
        prompt)."""
        admin = self._jwt(role="admin")
        _, body = self._send("/api/functions", {
            "name": "Solo manual", "code": "result = 1",
            "lookup_scope": {"client_id": "acme"},
        }, token=admin)
        fn = body["function"]
        self.assertIsNone(fn["schedule"])
        self.assertIsNone(fn["next_run"])

    def test_invalid_schedule_interval_is_400(self):
        admin = self._jwt(role="admin")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._send("/api/functions", {
                "name": "Intervalo inválido", "code": "result = 1",
                "lookup_scope": {"client_id": "acme"},
                "schedule": {"interval_minutes": 0},
            }, token=admin)
        self.assertEqual(ctx.exception.code, 400)

    def test_manual_run_pushes_next_run_forward_when_scheduled(self):
        """Correr "/run" a mano una función CON schedule igual empuja su
        next_run hacia adelante — así una prueba manual justo antes de que
        tocara el tick automático no dispara dos veces seguidas."""
        admin = self._jwt(role="admin")
        _, body = self._send("/api/functions", {
            "name": "Con horario", "code": "result = 1",
            "lookup_scope": {"client_id": "acme"},
            "schedule": {"interval_minutes": 5},
        }, token=admin)
        fid = body["function"]["id"]

        status, run_body = self._send(f"/api/functions/{fid}/run?client=acme", {}, token=admin)
        self.assertEqual(status, 200)
        after = datetime.fromisoformat(run_body["function"]["next_run"])
        # Se recalculó desde ahora (intervalo 5 min), no quedó atrás. Sin comparar contra
        # `before` ni exigir milisegundos: solo un margen holgado de 1 min.
        self.assertGreater(after, datetime.now(timezone.utc) + timedelta(minutes=4))

    def test_registered_client_without_leads_appears_in_clients_and_accounts(self):
        """Antes: /api/clients y /api/accounts solo miraban el CRM — un cliente
        recién registrado (plan asignado, cero leads) no aparecía en ningún
        lado hasta correr un pipeline. Fricción reportada por Diego
        (2026-07-23) — ahora debe aparecer de inmediato en ambos."""
        admin = self._jwt(role="admin")
        client_id = "clientenuevosinleads"
        status, _ = self._send(f"/api/accounts/{client_id}/plan", {"tier": "GROWTH"}, token=admin)
        self.assertEqual(status, 200)

        _, clients_body = self._get("/api/clients", token=admin)
        self.assertIn(client_id, clients_body["clients"])

        _, accounts_body = self._get("/api/accounts", token=admin)
        ids = [a["client"] for a in accounts_body["accounts"]]
        self.assertIn(client_id, ids)
        acc = next(a for a in accounts_body["accounts"] if a["client"] == client_id)
        self.assertEqual(acc["tier"], "GROWTH")

    def test_clients_carry_display_labels_without_renaming_ids(self):
        """El dashboard muestra `losetaschile` como "Pooledge" (pedido de Diego,
        2026-11-09). El nombre es solo un rótulo: el id sigue en `clients` tal
        cual, y un cliente sin nombre propio no aparece en `labels`."""
        admin = self._jwt(role="admin")
        for client_id in ("zeroai", "losetaschile", "clientesinrotulo"):
            status, _ = self._send(f"/api/accounts/{client_id}/plan", {"tier": "GROWTH"}, token=admin)
            self.assertEqual(status, 200)

        _, body = self._get("/api/clients", token=admin)
        self.assertIn("losetaschile", body["clients"])
        self.assertIn("clientesinrotulo", body["clients"])
        self.assertIn("zeroai", body["clients"])
        self.assertEqual(body["labels"]["zeroai"], "ASXUM")
        self.assertEqual(body["labels"]["losetaschile"], "Pooledge")
        self.assertNotIn("clientesinrotulo", body["labels"])
        self.assertTrue(set(body["labels"]) <= set(body["clients"]),
                        "labels no puede nombrar clientes fuera del alcance del usuario")


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class _WaitlistApiBase(unittest.TestCase):
    """Subproceso propio de api.py para probar el formulario público de la landing
    (POST /api/public/waitlist). Los dos formularios de web/ guardaban el lead en el
    localStorage del propio visitante: quien dejaba sus datos en zeroai.cl no
    llegaba a ninguna parte. Este endpoint es la otra mitad.

    Sin tests propios: existe para que cada clase de abajo tenga SU PROPIO servidor.
    Los topes de envíos viven en memoria del proceso, así que dos clases que
    compartieran servidor se gastarían la cuota entre ellas y el resultado
    dependería del orden en que unittest corriera los métodos.

    Auth ENCENDIDA (una cuenta en un users.json temporal): que la waitlist responda
    sin token solo significa algo si el resto del API sí lo exige — con auth
    apagada, el test pasaría igual aunque la ruta no estuviera en _OPEN_PATHS.
    CRM_PATH en un tempdir: esto escribe leads de verdad y jamás debe tocar el
    crm.json del repo.
    """

    USERNAME = "diego-waitlist"
    PASSWORD = "s3cret-para-el-test"

    @classmethod
    def setUpClass(cls):
        from zero import auth
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        repo_root = Path(__file__).resolve().parent.parent
        cls._tmpdir = tempfile.mkdtemp()
        cls.crm_path = os.path.join(cls._tmpdir, "crm.json")
        users_path = os.path.join(cls._tmpdir, "users.json")
        prev = os.environ.get("AUTH_USERS_PATH")
        os.environ["AUTH_USERS_PATH"] = users_path
        try:
            auth.add_user(cls.USERNAME, cls.PASSWORD)
        finally:
            if prev is None:
                os.environ.pop("AUTH_USERS_PATH", None)
            else:
                os.environ["AUTH_USERS_PATH"] = prev
        env = dict(os.environ)
        env["AUTH_USERS_PATH"] = users_path
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        env["CRM_PATH"] = cls.crm_path
        env["STATE_PATH"] = os.path.join(cls._tmpdir, "state.json")
        # Vacío, no ausente (mismo gotcha de load_env ya documentado arriba): sin
        # esto el subproceso hereda el Supabase/Ollama real del .env del repo y
        # los leads del test se irían a la nube de verdad.
        env["SUPABASE_URL"] = ""
        env["SUPABASE_KEY"] = ""
        env["LOCAL_MODEL"] = ""
        env["ANTHROPIC_API_KEY"] = ""
        # También OpenAI: desde el 2026-09-08 hay una OPENAI_API_KEY real en el
        # .env del repo, y `_agents_best` la lee. Sin apagarla acá, estos tests
        # heredan un motor de verdad y dejan de probar el caso "sin motor".
        env["OPENAI_API_KEY"] = ""
        cls.proc = _start_and_wait(
            [sys.executable, "-m", "uvicorn", "api:app", "--port", str(cls.port),
             "--log-level", "warning"],
            str(repo_root), env, cls.base,
        )

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        shutil.rmtree(getattr(cls, "_tmpdir", "") or "", ignore_errors=True)

    # Cada test manda su propia X-Forwarded-For: el tope es POR IP, y sin esto
    # los tests se comerían la cuota entre ellos y el orden importaría.
    def _post(self, body: dict, ip: str = "203.0.113.1"):
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}/api/public/waitlist", data=data,
            headers={"Content-Type": "application/json", "X-Forwarded-For": ip},
            method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _ip(self, i: int) -> str:
        return f"198.51.{100 + i // 250}.{i % 250}"

    def _llenar_el_techo(self, desde: int = 0) -> int:
        """Manda altas desde IPs SIEMPRE distintas —una sola por IP, así ninguna
        gasta su cuota propia— hasta que el techo total contesta 429. Devuelve
        cuántas alcanzaron a entrar."""
        aceptadas = 0
        for i in range(desde, desde + PUBLIC_FORM_MAX_PER_HOUR_TOTAL + 5):
            try:
                self._post({"email": f"masivo{i}@empresa.cl"}, ip=self._ip(i))
                aceptadas += 1
            except urllib.error.HTTPError as e:
                self.assertEqual(e.code, 429)
                return aceptadas
        self.fail("el techo total nunca frenó: el endpoint sigue siendo ilimitado")

    def _leads(self) -> list:
        """Los leads tal como quedaron en el crm.json temporal."""
        if not os.path.exists(self.crm_path):
            return []
        return list(json.loads(Path(self.crm_path).read_text("utf-8"))["leads"].values())

    def _lead(self, email: str) -> dict:
        return next(r for r in self._leads() if r.get("email") == email)

@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class PublicWaitlistHttpTest(_WaitlistApiBase):
    """Qué hace el endpoint con un envío: dónde queda el lead y qué se responde.
    Los topes de envíos se prueban en las dos clases de abajo, con servidor propio.
    """

    def test_un_alta_valida_entra_al_crm_como_new(self):
        status, body = self._post({
            "email": "ana@empresa.cl", "nombre": "Ana", "empresa": "Empresa SpA",
            "que_vende": "software contable", "segmento": "pyme", "origen": "waitlist",
        }, ip="203.0.113.10")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True})
        rec = self._lead("ana@empresa.cl")
        self.assertEqual(rec["client_id"], "zeroai")
        self.assertEqual(rec["stage"], "new")
        self.assertEqual(rec["name"], "Ana")
        self.assertEqual(rec["company"], "Empresa SpA")
        self.assertEqual(rec["activity"], "software contable")
        self.assertEqual(rec["segment"], "pyme")
        self.assertEqual(rec["source"], "waitlist")

    def test_responde_sin_token_de_sesion(self):
        """La landing no tiene con qué autenticarse. Y la auth está encendida:
        cualquier otra ruta del API contesta 401 desde este mismo servidor."""
        status, _ = self._post({"email": "sin-token@empresa.cl"}, ip="203.0.113.11")
        self.assertEqual(status, 200)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"{self.base}/api/clients", timeout=5)
        self.assertEqual(ctx.exception.code, 401)

    def test_el_chat_usa_el_mismo_endpoint(self):
        status, _ = self._post({"email": "chat@empresa.cl", "origen": "chat",
                                "mensaje": "quiero saber precios"}, ip="203.0.113.12")
        self.assertEqual(status, 200)
        rec = self._lead("chat@empresa.cl")
        self.assertEqual(rec["source"], "chat")
        self.assertIn("quiero saber precios",
                      " ".join(e.get("detail") or "" for e in rec["history"]))

    def test_email_invalido_es_4xx_y_no_deja_lead(self):
        for malo in ("", "no-es-un-email", "arroba@", "usuario@ejemplo.com"):
            with self.subTest(email=malo):
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    self._post({"email": malo}, ip="203.0.113.13")
                self.assertEqual(ctx.exception.code, 400)
        self.assertEqual([r for r in self._leads() if not r.get("email")], [])

    def test_origen_desconocido_es_4xx(self):
        """Mejor un 400 visible que un CRM con etiquetas inventadas por un
        formulario mal desplegado."""
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post({"email": "raro@empresa.cl", "origen": "formulario-x"},
                       ip="203.0.113.14")
        self.assertEqual(ctx.exception.code, 400)

    def test_el_mismo_email_dos_veces_deja_un_registro_con_dos_eventos(self):
        """Reenviar el formulario no crea un segundo lead ni pisa lo anterior."""
        for empresa in ("Primera", "Primera SpA"):
            status, body = self._post({"email": "repite@empresa.cl", "empresa": empresa},
                                      ip="203.0.113.15")
            self.assertEqual((status, body), (200, {"ok": True}))
        iguales = [r for r in self._leads() if r.get("email") == "repite@empresa.cl"]
        self.assertEqual(len(iguales), 1)
        rec = iguales[0]
        self.assertEqual(rec["company"], "Primera SpA")     # refresca, no duplica
        self.assertEqual(len([e for e in rec["history"] if e["event"] == "waitlist"]), 2)


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class PublicWaitlistLimitePorIpHttpTest(_WaitlistApiBase):
    """El tope por IP, con servidor propio para no compartir cuota con nadie."""

    def test_una_ip_no_puede_inundar_el_crm(self):
        """Endpoint sin login: sin tope, un script deja el CRM inservible."""
        ip = "203.0.113.99"
        for i in range(PUBLIC_FORM_MAX_PER_HOUR_PER_IP):
            status, _ = self._post({"email": f"masivo{i}@empresa.cl"}, ip=ip)
            self.assertEqual(status, 200)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post({"email": "uno-mas@empresa.cl"}, ip=ip)
        self.assertEqual(ctx.exception.code, 429)
        # El tope es POR IP: otro visitante no paga la fiesta del anterior.
        status, _ = self._post({"email": "otra-ip@empresa.cl"}, ip="203.0.113.100")
        self.assertEqual(status, 200)


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class PublicWaitlistTechoTotalHttpTest(_WaitlistApiBase):
    """El techo total, que es el que convierte "ilimitado" en "acotado".

    El tope por IP se evade de tres maneras y las tres son baratas: X-Forwarded-For
    se falsifica (y el elemento que se lee es justo el que escribe el cliente), las
    IPs se rotan, y con el CORS abierto cualquier página puede disparar altas con
    las IPs reales de sus visitantes. Sin techo total, el peor caso no es "muchas
    altas": es ilimitadas, y cada alta reescribe crm.json entero.

    Servidor propio: estos tests agotan la cuota global del proceso a propósito.
    """

    def test_el_techo_total_frena_a_una_ip_que_no_gasto_su_cuota(self):
        aceptadas = self._llenar_el_techo()
        self.assertLessEqual(aceptadas, PUBLIC_FORM_MAX_PER_HOUR_TOTAL)
        # Una IP nueva, con sus envíos propios intactos, igual recibe 429: el techo
        # es del endpoint, no del visitante. Es lo que hace inútil rotar la IP.
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post({"email": "recien-llegada@empresa.cl"}, ip="192.0.2.77")
        self.assertEqual(ctx.exception.code, 429)


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class PublicWaitlistMensaje429HttpTest(_WaitlistApiBase):
    """Servidor propio también acá: este test necesita pegarle primero al tope por
    IP con la cuota global INTACTA, y después al techo total. Compartir servidor
    con la clase de arriba haría que el resultado dependiera del orden."""

    def test_los_dos_429_son_indistinguibles(self):
        """Decirle a quien está probando CUÁL de los dos topes pegó le dice si vale
        la pena rotar la IP. Los dos mensajes tienen que ser el mismo."""
        ip = "192.0.2.50"
        for i in range(PUBLIC_FORM_MAX_PER_HOUR_PER_IP):
            self._post({"email": f"cuota{i}@empresa.cl"}, ip=ip)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post({"email": "pasada@empresa.cl"}, ip=ip)
        por_ip = json.loads(ctx.exception.read().decode("utf-8"))

        self._llenar_el_techo(desde=1000)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post({"email": "otra@empresa.cl"}, ip="192.0.2.51")
        por_techo = json.loads(ctx.exception.read().decode("utf-8"))

        self.assertEqual(por_ip, por_techo)
        self.assertNotIn("total", json.dumps(por_techo).lower())


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class FichaYCasosHttpTest(unittest.TestCase):
    """Historial de la ficha y banco de casos, sobre HTTP real.

    zero/memory.py ya tiene los tests unitarios (tests/test_knowledge.py); esto
    prueba la otra mitad: que el contrato que va a consumir el dashboard sea el
    que se documentó — nombres de campo, códigos de error y permisos por rol
    incluidos. Subproceso propio con STATE_PATH en un tempdir: esto ESCRIBE
    fichas, y jamás debe tocar el state.json real (con Supabase activo, además,
    esas escrituras se irían a la nube).
    """

    JWT_SECRET = "jwt-secret-para-la-ficha"

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        repo_root = Path(__file__).resolve().parent.parent
        cls._tmpdir = tempfile.mkdtemp()
        env = dict(os.environ)
        env["SUPABASE_JWT_SECRET"] = cls.JWT_SECRET
        env["AUTH_USERS_PATH"] = os.path.join(cls._tmpdir, "users.json")
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        env["STATE_PATH"] = os.path.join(cls._tmpdir, "state.json")
        env["CRM_PATH"] = os.path.join(cls._tmpdir, "crm.json")
        # Vacío, no ausente (gotcha de load_env ya documentado arriba): si no, el
        # subproceso hereda el Supabase/Ollama real del .env y las fichas del test
        # se guardarían en la nube de producción.
        env["SUPABASE_URL"] = ""
        env["SUPABASE_KEY"] = ""
        env["LOCAL_MODEL"] = ""
        env["ANTHROPIC_API_KEY"] = ""
        # También OpenAI: desde el 2026-09-08 hay una OPENAI_API_KEY real en el
        # .env del repo, y `_agents_best` la lee. Sin apagarla acá, estos tests
        # heredan un motor de verdad y dejan de probar el caso "sin motor".
        env["OPENAI_API_KEY"] = ""
        cls.proc = _start_and_wait(
            [sys.executable, "-m", "uvicorn", "api:app", "--port", str(cls.port),
             "--log-level", "warning"],
            str(repo_root), env, cls.base,
        )

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        shutil.rmtree(getattr(cls, "_tmpdir", "") or "", ignore_errors=True)

    def _jwt(self, **kw) -> str:
        return _make_supabase_jwt(self.JWT_SECRET, **kw)

    def _get(self, path: str, token: str | None = None):
        headers = {"Authorization": f"Bearer {token or self._jwt(role='admin')}"}
        req = urllib.request.Request(f"{self.base}{path}", headers=headers)
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _post(self, path: str, body: dict, token: str | None = None):
        headers = {"Authorization": f"Bearer {token or self._jwt(role='admin')}",
                   "Content-Type": "application/json"}
        req = urllib.request.Request(f"{self.base}{path}", data=json.dumps(body).encode("utf-8"),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def test_guardar_listar_y_volver_atras(self):
        """La secuencia completa: v1 → v2 → historial → rollback → la ficha vigente
        vuelve a decir lo de v1, pero como versión nueva."""
        c = "?client=ficha-secuencia"
        _, v1 = self._post(f"/api/knowledge{c}", {"knowledge": "Horario: 9 a 18",
                                                  "motivo": "carga inicial"})
        self.assertEqual(v1["version"], 1)
        _, v2 = self._post(f"/api/knowledge{c}", {"knowledge": "Horario: 10 a 19",
                                                  "motivo": "cambio de horario"})
        self.assertEqual(v2["version"], 2)

        _, hist = self._get(f"/api/knowledge/versions{c}")
        self.assertEqual(hist["current"], 2)
        self.assertEqual([v["version"] for v in hist["versions"]], [2, 1])
        self.assertTrue(hist["versions"][0]["vigente"])
        self.assertFalse(hist["versions"][1]["vigente"])
        self.assertEqual(hist["versions"][1]["motivo"], "carga inicial")

        _, vuelta = self._post(f"/api/knowledge/rollback{c}&version=1", {})
        self.assertEqual((vuelta["restored_from"], vuelta["version"]), (1, 3))

        _, ficha = self._get(f"/api/knowledge{c}")
        self.assertEqual(ficha["knowledge"], "Horario: 9 a 18")
        self.assertEqual(ficha["version"], 3)      # el texto vuelve; el número avanza
        self.assertEqual(ficha["versions"], 3)     # y el intento de v2 sigue guardado

    def test_una_version_puntual_trae_su_texto_completo(self):
        """La lista solo trae `preview`; el texto entero se pide por versión."""
        c = "?client=ficha-puntual"
        largo = "x" * 500
        self._post(f"/api/knowledge{c}", {"knowledge": largo})
        self._post(f"/api/knowledge{c}", {"knowledge": "otra cosa"})
        _, hist = self._get(f"/api/knowledge/versions{c}")
        self.assertEqual(len(hist["versions"][1]["preview"]), 160)
        _, una = self._get(f"/api/knowledge/versions{c}&version=1")
        self.assertEqual(una["version"]["knowledge"], largo)
        self.assertEqual(una["current"], 2)

    def test_una_version_inexistente_es_404(self):
        c = "?client=ficha-404"
        self._post(f"/api/knowledge{c}", {"knowledge": "algo"})
        for path in (f"/api/knowledge/versions{c}&version=99", ):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._get(path)
            self.assertEqual(ctx.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(f"/api/knowledge/rollback{c}&version=99", {})
        self.assertEqual(ctx.exception.code, 404)

    def test_un_cliente_sin_ficha_no_es_un_error(self):
        """El dashboard abre la página de una empresa nueva antes de que exista
        ficha: eso es un estado válido, no un 404."""
        _, ficha = self._get("/api/knowledge?client=recien-creada")
        self.assertEqual((ficha["knowledge"], ficha["version"], ficha["versions"]), ("", 0, 0))
        _, casos = self._get("/api/cases?client=recien-creada")
        self.assertEqual(casos["cases"], [])

    def test_el_banco_de_casos_va_y_vuelve(self):
        c = "?client=ficha-casos"
        _, guardado = self._post(f"/api/cases{c}", {"cases": [
            {"pregunta": "¿hacen despacho a regiones?",
             "respuesta_esperada": "Sí, con costo según comuna", "nota": "se rompió en la v3"},
            {"pregunta": "  ", "nota": "sin pregunta, se descarta"},
        ]})
        self.assertEqual(len(guardado["cases"]), 1)
        caso = guardado["cases"][0]
        self.assertEqual(sorted(caso), ["creado", "id", "nota", "pregunta", "respuesta_esperada"])
        _, leido = self._get(f"/api/cases{c}")
        self.assertEqual(leido["cases"], guardado["cases"])

    def test_la_ficha_y_los_casos_son_de_quien_escribe_el_contenido(self):
        """cco (Maureen) es la dueña de la palabra escrita del negocio; cto no
        tiene la ficha, así que tampoco su banco de casos — fail-closed."""
        cco, cto = self._jwt(role="cco"), self._jwt(role="cto")
        self.assertEqual(self._get("/api/cases?client=acme", token=cco)[0], 200)
        self.assertEqual(self._get("/api/knowledge/versions?client=acme", token=cco)[0], 200)
        for path in ("/api/cases?client=acme", "/api/knowledge/versions?client=acme"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._get(path, token=cto)
            self.assertEqual(ctx.exception.code, 403, path)


@unittest.skipUnless(_UVICORN_AVAILABLE, "uvicorn no instalado — este test es opcional, no núcleo")
class PipelineEnVivoHttpTest(unittest.TestCase):
    """Arrancar una corrida y mirarla mientras pasa, sobre HTTP real.

    Es el contrato que consume el dashboard para la celda por empresa: sin esto solo
    podía mostrar el resultado final, porque POST /api/pipeline no responde hasta que
    todo terminó.

    Subproceso propio, TODO en mock y sin red: DISCOVER=none evita DuckDuckGo real y
    las claves vacías dejan a _agents_best en el camino mock. STATE_PATH/CRM_PATH en
    un tempdir: esto corre un pipeline de verdad y escribe leads.
    """

    JWT_SECRET = "jwt-secret-para-el-pipeline"

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        repo_root = Path(__file__).resolve().parent.parent
        cls._tmpdir = tempfile.mkdtemp()
        env = dict(os.environ)
        env["SUPABASE_JWT_SECRET"] = cls.JWT_SECRET
        env["AUTH_USERS_PATH"] = os.path.join(cls._tmpdir, "users.json")
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        env["STATE_PATH"] = os.path.join(cls._tmpdir, "state.json")
        env["CRM_PATH"] = os.path.join(cls._tmpdir, "crm.json")
        env["DISCOVER"] = "none"          # sin DuckDuckGo real
        env["SUPABASE_URL"] = ""
        env["SUPABASE_KEY"] = ""
        env["LOCAL_MODEL"] = ""
        env["ANTHROPIC_API_KEY"] = ""
        # También OpenAI: desde el 2026-09-08 hay una OPENAI_API_KEY real en el
        # .env del repo, y `_agents_best` la lee. Sin apagarla acá, estos tests
        # heredan un motor de verdad y dejan de probar el caso "sin motor".
        env["OPENAI_API_KEY"] = ""
        # Sin esto la API se niega a correr el pipeline en mock (guardia
        # `_exigir_motor_real`, para que el dashboard no invente leads). Acá el
        # mock ES el punto: se prueba el contrato de progreso, no el cerebro.
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        cls.proc = _start_and_wait(
            [sys.executable, "-m", "uvicorn", "api:app", "--port", str(cls.port),
             "--log-level", "warning"],
            str(repo_root), env, cls.base,
        )

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        shutil.rmtree(getattr(cls, "_tmpdir", "") or "", ignore_errors=True)

    def _jwt(self, **kw) -> str:
        return _make_supabase_jwt(self.JWT_SECRET, **kw)

    def _get(self, path: str, token: str | None = None):
        headers = {"Authorization": f"Bearer {token or self._jwt(role='admin')}"}
        req = urllib.request.Request(f"{self.base}{path}", headers=headers)
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _post(self, path: str, body: dict, token: str | None = None):
        headers = {"Authorization": f"Bearer {token or self._jwt(role='admin')}",
                   "Content-Type": "application/json"}
        req = urllib.request.Request(f"{self.base}{path}", data=json.dumps(body).encode("utf-8"),
                                     headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode("utf-8"))

    def _correr_hasta_el_final(self, cliente: str, timeout: float = 30.0) -> dict:
        _, arranque = self._post("/api/pipeline/start",
                                 {"client": cliente, "tier": "GROWTH",
                                  "query": "piscinas en Santiago", "count": 5,
                                  "auto_send": False})
        self.assertTrue(arranque["run"].startswith("r_"))
        limite = time.time() + timeout
        ultimo = None
        while time.time() < limite:
            _, ultimo = self._get(f"/api/pipeline/progress?run={arranque['run']}")
            if ultimo["estado"] != "corriendo":
                return ultimo
            time.sleep(0.2)
        self.fail(f"la corrida no terminó en {timeout}s: {ultimo}")

    def test_arrancar_devuelve_el_id_sin_esperar_a_que_termine(self):
        """El punto entero: responde al instante y el trabajo sigue atrás."""
        t0 = time.time()
        status, arranque = self._post("/api/pipeline/start",
                                      {"client": "veloz", "tier": "GROWTH",
                                       "query": "piscinas", "count": 5, "auto_send": False})
        self.assertEqual(status, 200)
        self.assertLess(time.time() - t0, 5.0, "start no debería esperar al pipeline")
        _, p = self._get(f"/api/pipeline/progress?run={arranque['run']}")
        self.assertIn(p["estado"], ("corriendo", "terminada"))

    def test_el_progreso_trae_las_empresas_con_su_etapa(self):
        final = self._correr_hasta_el_final("acme")
        self.assertEqual(final["estado"], "terminada")
        self.assertEqual(final["fase"], "listo")
        self.assertTrue(final["leads"], "la corrida no reportó ninguna empresa")
        for fila in final["leads"]:
            self.assertTrue(fila["empresa"])
            self.assertIn(fila["etapa"], final["etapas"])
            self.assertIn("desde", fila)          # con esto el dashboard anima
        self.assertEqual(final["encontradas"], len(final["leads"]))
        self.assertIsNotNone(final["resumen"])

    def test_el_vocabulario_de_etapas_viaja_en_la_respuesta(self):
        """Para que el dashboard pinte la barra sin hardcodear los nombres del backend."""
        final = self._correr_hasta_el_final("vocabulario")
        self.assertEqual(final["etapas"],
                         ["descubierta", "calificada", "aprobada", "descartada", "lista"])

    def test_una_corrida_desconocida_es_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/pipeline/progress?run=r_no-existe")
        self.assertEqual(ctx.exception.code, 404)

    def test_las_corridas_recientes_se_pueden_listar(self):
        """Para reenganchar la pantalla tras un F5 sin guardar el id en el navegador."""
        self._correr_hasta_el_final("listable")
        _, body = self._get("/api/pipeline/runs?limit=5")
        self.assertTrue(any(r["cliente"] == "listable" for r in body["runs"]))

    def test_quien_opera_el_pipeline_puede_ver_su_avance(self):
        """cto opera el pipeline; sería absurdo que no pudiera mirarlo correr."""
        self.assertEqual(self._get("/api/pipeline/runs", token=self._jwt(role="cto"))[0], 200)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/pipeline/runs", token=self._jwt(role="cco"))
        self.assertEqual(ctx.exception.code, 403)


class OperadorAislamientoHttpTest(unittest.TestCase):
    """Rol "operador": acotado a app_metadata.clients, sin poder ni inferir que
    existen otros clientes. Subproceso propio con DOS clientes sembrados
    ("Augustar Seguros", con espacio, y "acme"), cada uno con un lead, todo en
    un tempdir y con Supabase/motores vaciados (nunca ausentes: load_env() los
    repondría desde el .env real)."""

    JWT_SECRET = "jwt-secret-para-el-operador"
    PROPIO = "Augustar Seguros"
    AJENO = "acme"

    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        repo_root = Path(__file__).resolve().parent.parent
        cls._tmpdir = tempfile.mkdtemp()
        env = dict(os.environ)
        env["STATE_PATH"] = os.path.join(cls._tmpdir, "state.json")
        env["CRM_PATH"] = os.path.join(cls._tmpdir, "crm.json")
        from zero.crm import CRM
        from zero.memory import SessionMemory
        memory = SessionMemory(env["STATE_PATH"])
        memory.register_client(cls.PROPIO, "STARTER")
        memory.register_client(cls.AJENO, "GROWTH")
        memory.set_client_meta(cls.AJENO, {"lead_form_ids": ["999"], "ad_account": "act_777"})
        memory.save()
        crm = CRM(env["CRM_PATH"])
        crm.upsert(cls.PROPIO, {"company": "Propia SA", "email": "a@propia.cl"})
        crm.upsert(cls.AJENO, {"company": "Ajena SA", "email": "a@ajena.cl"})
        crm.save()
        env["SUPABASE_JWT_SECRET"] = cls.JWT_SECRET
        env["AUTH_USERS_PATH"] = os.path.join(cls._tmpdir, "users.json")
        env["ZERO_PIPELINE_MOCK_OK"] = "1"
        env["DISCOVER"] = "none"
        for k in ("SUPABASE_URL", "SUPABASE_KEY", "LOCAL_MODEL", "ANTHROPIC_API_KEY",
                  "OPENAI_API_KEY"):
            env[k] = ""
        cls.proc = _start_and_wait(
            [sys.executable, "-m", "uvicorn", "api:app", "--port", str(cls.port),
             "--log-level", "warning"],
            str(repo_root), env, cls.base,
        )

    @classmethod
    def tearDownClass(cls):
        proc = getattr(cls, "proc", None)
        if proc is not None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        shutil.rmtree(getattr(cls, "_tmpdir", "") or "", ignore_errors=True)

    def _tok(self, **kw) -> str:
        kw.setdefault("role", "operador")
        kw.setdefault("clients", [self.PROPIO])
        return _make_supabase_jwt(self.JWT_SECRET, **kw)

    def _call(self, method: str, path: str, token: str | None = None, body=None):
        """(status, json) sin lanzar: los 4xx también son lo que se prueba."""
        headers = {"Authorization": f"Bearer {token or self._tok()}"}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode("utf-8"))

    @staticmethod
    def _q(client: str) -> str:
        return urllib.parse.quote(client)

    def test_rutas_propias_dan_200(self):
        q = self._q(self.PROPIO)
        key = "a@propia.cl"
        for path in (f"/api/board?client={q}", f"/api/leads?client={q}",
                     f"/api/leads/pending?client={q}", f"/api/leads/search?q=Propia&client={q}",
                     f"/api/leads/{key}?client={q}", f"/api/icp?client={q}",
                     f"/api/conversation?client={q}&lead={key}", "/api/pipeline/runs"):
            self.assertEqual(self._call("GET", path)[0], 200, path)
        status, body = self._call("POST", f"/api/leads/{key}/stage?client={q}", body={"stage": "contacted"})
        self.assertEqual((status, body["stage"]), (200, "contacted"))
        self.assertEqual(self._call("POST", f"/api/leads/{key}/reply?client={q}", body={"text": "hola"})[0], 200)

    def test_clients_y_auth_status_solo_muestran_su_alcance(self):
        status, body = self._call("GET", "/api/clients")
        self.assertEqual((status, body), (200, {"clients": [self.PROPIO], "labels": {}}))
        status, body = self._call("GET", "/api/auth/status")
        self.assertEqual(body["clients"], [self.PROPIO])
        self.assertEqual(body["role"], "operador")

    def test_clients_ajeno_o_inexistente_no_aparecen_ni_con_alcance_a_inexistente(self):
        tok = self._tok(clients=[self.PROPIO, "fantasma"])
        self.assertEqual(self._call("GET", "/api/clients", tok)[1], {"clients": [self.PROPIO], "labels": {}})

    def test_rutas_fuera_de_su_lista_dan_403(self):
        q = self._q(self.PROPIO)
        casos = [("GET", f"/api/kpis?client={q}"), ("GET", f"/api/forecast?client={q}"),
                 ("GET", "/api/accounts"), ("GET", "/api/team"), ("GET", "/api/vendors"),
                 ("GET", f"/api/campaigns?client={q}"), ("GET", "/api/finance"),
                 ("DELETE", f"/api/leads?client={q}&confirm={q}"),
                 ("POST", "/api/pipeline"),
                 ("POST", f"/api/leads?client={q}"),
                 ("POST", f"/api/leads/a@propia.cl/otra?client={q}"),
                 ("POST", "/api/team/u1/role"), ("POST", "/api/team/u1/clients"),
                 ("POST", "/api/followups")]
        for method, path in casos:
            body = {} if method == "POST" else None
            self.assertEqual(self._call(method, path, body=body)[0], 403, f"{method} {path}")

    def test_cliente_ajeno_responde_identico_al_inexistente(self):
        key = "a@ajena.cl"
        for cliente in (self.AJENO, "no-existe-nunca"):
            q = self._q(cliente)
            reales = {}
            for method, path, body in (
                ("GET", f"/api/board?client={q}", None),
                ("GET", f"/api/leads?client={q}", None),
                ("GET", f"/api/leads/pending?client={q}", None),
                ("GET", f"/api/leads/search?q=Ajena&client={q}", None),
                ("GET", f"/api/leads/{key}?client={q}", None),
                ("GET", f"/api/icp?client={q}", None),
                ("POST", f"/api/icp?client={q}", {"icp": {"sells": "x"}}),
                ("GET", f"/api/conversation?client={q}&lead={key}", None),
                ("POST", f"/api/leads/{key}/stage?client={q}", {"stage": "won"}),
                ("POST", f"/api/leads/{key}/reply?client={q}", {"text": "x"}),
                ("POST", f"/api/leads/{key}/send?client={q}", {}),
            ):
                reales[path.split("?")[0]] = self._call(method, path, body=body)
            for ruta, resp in reales.items():
                self.assertEqual(resp, (404, {"detail": "cliente no encontrado"}), f"{cliente} {ruta}")
        # y con el parámetro repetido, el propio no tapa al ajeno
        q = self._q(self.PROPIO)
        self.assertEqual(self._call("GET", f"/api/board?client={q}&client={self.AJENO}")[0], 404)
        # el lead ajeno no cambió de etapa
        admin = _make_supabase_jwt(self.JWT_SECRET, role="admin")
        self.assertEqual(self._call("GET", f"/api/leads/{key}?client={self.AJENO}", admin)[1]["stage"], "new")

    def test_pipeline_start_ajeno_o_inexistente_da_404_y_no_crea_cliente(self):
        for ruta in ("/api/pipeline/start", "/api/pipeline/start-selected"):
            for cliente in (self.AJENO, "cliente-nuevo"):
                resp = self._call("POST", ruta, body={"client": cliente, "query": "x", "count": 2})
                self.assertEqual(resp, (404, {"detail": "cliente no encontrado"}), f"{ruta} {cliente}")
        admin = _make_supabase_jwt(self.JWT_SECRET, role="admin")
        self.assertEqual(self._call("GET", "/api/clients", admin)[1]["clients"],
                         sorted([self.PROPIO, self.AJENO]))

    def test_pipeline_start_usa_el_tier_registrado_e_ignora_el_del_body(self):
        status, arranque = self._call("POST", "/api/pipeline/start",
                                      body={"client": self.PROPIO, "query": "seguros", "count": 2,
                                            "tier": "ENTERPRISE"})
        self.assertEqual(status, 200)
        limite = time.time() + 30
        while time.time() < limite:   # la corrida registraba el tier al correr
            _, p = self._call("GET", f"/api/pipeline/progress?run={arranque['run']}")
            if p["estado"] != "corriendo":
                break
            time.sleep(0.2)
        self.assertEqual(p["cliente"], self.PROPIO)
        self.assertEqual(p["estado"], "terminada")
        # el tier no se expone en progress: se comprueba en el registro del cliente
        from zero.memory import SessionMemory
        mem = SessionMemory(os.path.join(self._tmpdir, "state.json"))
        self.assertEqual(mem.clients[self.PROPIO]["tier"], "STARTER")

    def test_runs_y_progress_filtrados_al_alcance(self):
        admin = _make_supabase_jwt(self.JWT_SECRET, role="admin")
        _, ajena = self._call("POST", "/api/pipeline/start", admin,
                              body={"client": self.AJENO, "query": "x", "count": 2})
        _, propia = self._call("POST", "/api/pipeline/start",
                               body={"client": self.PROPIO, "query": "x", "count": 2})
        _, body = self._call("GET", "/api/pipeline/runs?limit=20")
        runs_ids = {r["run"] for r in body["runs"]}
        self.assertIn(propia["run"], runs_ids)
        self.assertNotIn(ajena["run"], runs_ids)
        self.assertTrue(all(r["cliente"] == self.PROPIO for r in body["runs"]))
        ajeno = self._call("GET", f"/api/pipeline/progress?run={ajena['run']}")
        inexistente = self._call("GET", "/api/pipeline/progress?run=r_no-existe")
        self.assertEqual(ajeno[0], 404)
        self.assertEqual(ajeno, inexistente)
        self.assertEqual(self._call("GET", f"/api/pipeline/progress?run={propia['run']}")[0], 200)

    def _esperar_corrida(self, run: str) -> dict:
        limite = time.time() + 30
        while time.time() < limite:
            _, p = self._call("GET", f"/api/pipeline/progress?run={run}")
            if p["estado"] != "corriendo":
                return p
            time.sleep(0.2)
        self.fail("la corrida no terminó")

    def test_operador_no_puede_forzar_auto_send(self):
        """auto_send=true del operador se ignora: el primer mensaje queda en
        borrador (observable: bandeja de pendientes, ningún lead 'sent')."""
        for ruta in ("/api/pipeline/start", "/api/pipeline/start-selected"):
            _, arranque = self._call("POST", ruta, body={"client": self.PROPIO, "query": "seguros",
                                                         "count": 3, "auto_send": True})
            self.assertEqual(self._esperar_corrida(arranque["run"])["estado"], "terminada", ruta)
        from zero.crm import CRM
        crm = CRM(os.path.join(self._tmpdir, "crm.json"))
        estados = [(r.get("outreach") or {}).get("status") for r in crm.query(self.PROPIO, limit=500)]
        self.assertIn("draft", estados)
        self.assertNotIn("sent", estados)

    def test_operador_guarda_icp_de_su_cliente_pero_no_de_otro(self):
        q = self._q(self.PROPIO)
        status, body = self._call("POST", f"/api/icp?client={q}", body={"icp": {"sells": "seguros"}})
        self.assertEqual(status, 200)
        self.assertEqual(self._call("GET", f"/api/icp?client={q}")[1]["icp"]["sells"], "seguros")
        ajeno = self._call("POST", f"/api/icp?client={self.AJENO}", body={"icp": {"sells": "x"}})
        inexistente = self._call("POST", "/api/icp?client=no-existe-nunca", body={"icp": {"sells": "x"}})
        self.assertEqual(ajeno, (404, {"detail": "cliente no encontrado"}))
        self.assertEqual(ajeno, inexistente)

    def test_instagram_rutas_propias_responden(self):
        q = self._q(self.PROPIO)
        status, body = self._call("GET", f"/api/instagram/status?client={q}")
        self.assertEqual(status, 200)
        self.assertEqual(body["client"], self.PROPIO)
        self.assertIs(body["connected"], False)
        self.assertEqual(body["min_income_clp"], 3_000_000)
        # sin formularios ni Meta conectado: 400 con el motivo, no 403 ni mock
        status, body = self._call("POST", f"/api/campaigns/sync-leads?client={q}")
        self.assertEqual(status, 400)
        self.assertNotEqual(body["detail"], "sin permiso para este recurso")
        status, body = self._call("POST", f"/api/instagram/forms?client={q}",
                                  body={"lead_form_ids": ["111", "222"]})
        self.assertEqual((status, body["lead_form_ids"]), (200, ["111", "222"]))
        self.assertEqual(self._call("GET", f"/api/instagram/status?client={q}")[1]["lead_form_ids"],
                         ["111", "222"])
        status, body = self._call("POST", f"/api/campaigns/sync-leads?client={q}")
        self.assertEqual(status, 400)
        self.assertIn("Meta Ads no está conectado", body["detail"])
        self.assertIn("error", self._call("GET", f"/api/instagram/status?client={q}")[1]["last_sync"])

    def test_instagram_cliente_ajeno_es_404_identico_al_inexistente(self):
        for cliente in (self.AJENO, "no-existe-nunca"):
            q = self._q(cliente)
            for method, path, body in (
                ("GET", f"/api/instagram/status?client={q}", None),
                ("POST", f"/api/instagram/forms?client={q}", {"lead_form_ids": ["1"]}),
                ("POST", f"/api/campaigns/sync-leads?client={q}", {}),
            ):
                self.assertEqual(self._call(method, path, body=body),
                                 (404, {"detail": "cliente no encontrado"}), f"{cliente} {path}")

    def test_operador_no_obtiene_marketing_ni_metaads(self):
        q = self._q(self.PROPIO)
        for method, path in (("GET", f"/api/marketing?client={q}"), ("POST", f"/api/marketing?client={q}"),
                             ("GET", f"/api/metaads/accounts?client={q}"),
                             ("POST", f"/api/metaads/token?client={q}"),
                             ("GET", f"/api/campaigns?client={q}"),
                             ("GET", f"/api/campaigns/optimize?client={q}")):
            body = {} if method == "POST" else None
            self.assertEqual(self._call(method, path, body=body)[0], 403, f"{method} {path}")

    def test_instagram_status_no_filtra_token_ni_cuenta(self):
        admin = _make_supabase_jwt(self.JWT_SECRET, role="admin")
        self._call("POST", f"/api/marketing?client={self._q(self.PROPIO)}", admin,
                   body={"ad_account": "act_123456"})
        crudo = json.dumps(self._call("GET", f"/api/instagram/status?client={self._q(self.PROPIO)}")[1])
        for secreto in ("act_123456", "123456", "ad_account"):
            self.assertNotIn(secreto, crudo)
        self.assertEqual(set(json.loads(crudo)),
                         {"client", "connected", "lead_form_ids", "last_sync", "min_income_clp"})

    def test_instagram_forms_valida_y_el_409_no_revela_al_otro_cliente(self):
        q = self._q(self.PROPIO)
        for invalidos in (["abc"], ["1", "1"], [str(n) for n in range(21)], ["12 3"]):
            self.assertEqual(self._call("POST", f"/api/instagram/forms?client={q}",
                                        body={"lead_form_ids": invalidos})[0], 400, invalidos)
        status, body = self._call("POST", f"/api/instagram/forms?client={q}", body={"lead_form_ids": ["999"]})
        self.assertEqual(status, 409)
        self.assertNotIn(self.AJENO, body["detail"])
        # admin puede seguir viendo cuál es el negocio en conflicto
        admin = _make_supabase_jwt(self.JWT_SECRET, role="admin")
        status, body = self._call("POST", f"/api/instagram/forms?client={q}", admin,
                                  body={"lead_form_ids": ["999"]})
        self.assertEqual(status, 409)
        self.assertIn(self.AJENO, body["detail"])

    def test_sin_clients_es_403(self):
        for clients in (None, [], "Augustar Seguros", [""], [1, None]):
            tok = _make_supabase_jwt(self.JWT_SECRET, role="operador", clients=clients)
            self.assertEqual(self._call("GET", "/api/clients", tok)[0], 403, repr(clients))

    def test_clients_en_user_metadata_no_cuenta(self):
        tok = _make_supabase_jwt(self.JWT_SECRET, role="operador", user_clients=[self.PROPIO])
        self.assertEqual(self._call("GET", "/api/clients", tok)[0], 403)

    def test_roles_sin_alcance_siguen_viendo_todo(self):
        for role in ("admin", "cro", "cto", "cco"):
            tok = _make_supabase_jwt(self.JWT_SECRET, role=role)
            status, body = self._call("GET", "/api/clients", tok)
            self.assertEqual(sorted(body["clients"]), sorted([self.PROPIO, self.AJENO]), role)

    def test_asignar_clientes_es_solo_admin(self):
        for role in ("operador", "cro", "cto", "cco"):
            tok = _make_supabase_jwt(self.JWT_SECRET, role=role, clients=[self.PROPIO])
            self.assertEqual(self._call("POST", "/api/team/u1/clients", tok,
                                        body={"clients": [self.PROPIO]})[0], 403, role)
        admin = _make_supabase_jwt(self.JWT_SECRET, role="admin")
        status, body = self._call("POST", "/api/team/u1/clients", admin,
                                  body={"clients": ["no-existe"]})
        self.assertEqual(status, 400)
        self.assertIn("no-existe", body["detail"])
        # cliente válido pero sin Supabase configurado: 502, nunca un 200 falso
        self.assertEqual(self._call("POST", "/api/team/u1/clients", admin,
                                    body={"clients": [self.PROPIO]})[0], 502)


if __name__ == "__main__":
    unittest.main()
