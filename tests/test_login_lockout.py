"""Límite de intentos de POST /api/login: que un atacante no pueda dejar fuera al dueño.

Bug reproducido (2026-11-29): 5 contraseñas malas desde IPs distintas bloqueaban
la cuenta para TODAS las IPs (contador solo por usuario), y la contraseña buena
desde cualquier otra IP recibía 429 mientras el atacante siguiera intentando.

Usa TestClient en proceso; la verificación de contraseña se sustituye por un doble
(la parte PBKDF2 ya la cubren tests/test_login_local.py) y el reloj se controla
con `api._login_now` para probar que el bloqueo vence.

Correr solo:  python3 -m unittest tests.test_login_lockout -v
"""
from __future__ import annotations

import unittest
import warnings
from unittest import mock

try:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from fastapi.testclient import TestClient
    import api
except ImportError:   # fastapi/httpx no instalados: el resto de la suite sigue
    api = None

from zero.config import (LOGIN_LOCK_BASE_SECONDS, LOGIN_MAX_FAILS_PER_PAIR,
                         LOGIN_MAX_FAILS_PER_USER, LOGIN_WINDOW_SECONDS)

OWNER, PASSWORD = "diego", "contrasena-larga-1"


@unittest.skipIf(api is None, "fastapi/httpx no instalados")
class LoginLockoutTest(unittest.TestCase):
    def setUp(self):
        self.t = 1_000_000.0
        api._login_fails.clear()
        api._login_trusted.clear()
        self.addCleanup(api._login_fails.clear)
        self.addCleanup(api._login_trusted.clear)
        for p in (
            mock.patch.object(api, "_login_now", lambda: self.t),
            mock.patch("zero.auth.verify_password", lambda u, pw: u == OWNER and pw == PASSWORD),
            mock.patch("zero.auth.make_token", lambda u: f"token-{u}"),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(api.app)

    def _login(self, password, ip, username=OWNER):
        r = self.client.post("/api/login", json={"username": username, "password": password},
                             headers={"X-Forwarded-For": ip})
        return r.status_code

    def test_repro_owner_from_another_ip_is_not_locked_out(self):
        """El repro del bug: 5 fallos desde IPs distintas no bloquean al dueño."""
        for i in range(5):
            self.assertEqual(self._login("mala", f"203.0.113.{i}"), 401)
        self.assertEqual(self._login(PASSWORD, "198.51.100.7"), 200)

    def test_owner_on_new_ip_survives_attacker_hammering_from_one_ip(self):
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR * 4):
            self._login("mala", "203.0.113.9")
            self.t += 1
        self.assertEqual(self._login(PASSWORD, "198.51.100.7"), 200)

    def test_attacker_ip_is_throttled(self):
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR):
            self.assertEqual(self._login("mala", "203.0.113.9"), 401)
        # bloqueado aunque ahora acierte: el 429 va antes de mirar la contraseña
        self.assertEqual(self._login(PASSWORD, "203.0.113.9"), 429)
        self.assertEqual(self._login("mala", "203.0.113.9"), 429)

    def test_429_carries_retry_after(self):
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR):
            self._login("mala", "203.0.113.9")
        r = self.client.post("/api/login", json={"username": OWNER, "password": "x"},
                             headers={"X-Forwarded-For": "203.0.113.9"})
        self.assertEqual(r.status_code, 429)
        self.assertEqual(int(r.headers["retry-after"]), LOGIN_LOCK_BASE_SECONDS)

    def test_lock_expires(self):
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR):
            self._login("mala", "203.0.113.9")
        self.assertEqual(self._login(PASSWORD, "203.0.113.9"), 429)
        self.t += LOGIN_LOCK_BASE_SECONDS - 1
        self.assertEqual(self._login(PASSWORD, "203.0.113.9"), 429)
        self.t += 2
        self.assertEqual(self._login(PASSWORD, "203.0.113.9"), 200)

    def test_backoff_grows_exponentially_and_is_capped(self):
        ip = "203.0.113.9"
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR):
            self._login("mala", ip)
        esperas = []
        for _ in range(3):
            r = self.client.post("/api/login", json={"username": OWNER, "password": "x"},
                                 headers={"X-Forwarded-For": ip})
            self.assertEqual(r.status_code, 429)
            espera = int(r.headers["retry-after"])
            esperas.append(espera)
            self.t += espera   # vence el bloqueo: un intento más, que vuelve a fallar
            self.assertEqual(self._login("mala", ip), 401)
        self.assertEqual(esperas, [LOGIN_LOCK_BASE_SECONDS * k for k in (1, 2, 4)])
        # tope: con muchos fallos dentro de la ventana, la espera no pasa de ella
        pair = next(k for k in api._login_fails if k.startswith("p:"))
        api._login_fails[pair] += [self.t] * 40
        self.assertEqual(api._login_lock_remaining(pair, LOGIN_MAX_FAILS_PER_PAIR, self.t),
                         LOGIN_WINDOW_SECONDS)

    def test_blocked_attempts_do_not_extend_the_lock(self):
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR):
            self._login("mala", "203.0.113.9")
        for _ in range(50):   # martillar durante el bloqueo no lo alarga
            self._login("mala", "203.0.113.9")
        self.t += LOGIN_LOCK_BASE_SECONDS + 1
        self.assertEqual(self._login(PASSWORD, "203.0.113.9"), 200)

    def test_ip_rotation_still_hits_the_per_user_backstop(self):
        """X-Forwarded-For es falsificable: rotar IPs no da intentos infinitos."""
        for i in range(LOGIN_MAX_FAILS_PER_USER):
            self.assertEqual(self._login("mala", f"10.1.{i // 250}.{i % 250}"), 401)
        self.assertEqual(self._login("mala", "10.2.0.1"), 429)

    def test_trusted_ip_of_owner_is_exempt_from_per_user_backstop(self):
        self.assertEqual(self._login(PASSWORD, "198.51.100.7"), 200)   # IP conocida del dueño
        for i in range(LOGIN_MAX_FAILS_PER_USER):
            self._login("mala", f"10.1.{i // 250}.{i % 250}")
        self.assertEqual(self._login("mala", "10.2.0.1"), 429)        # IP nueva: tope global
        self.assertEqual(self._login(PASSWORD, "198.51.100.7"), 200)   # la conocida entra

    def test_trusted_ip_is_still_throttled_per_pair(self):
        self.assertEqual(self._login(PASSWORD, "198.51.100.7"), 200)
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR):
            self._login("mala", "198.51.100.7")
        self.assertEqual(self._login(PASSWORD, "198.51.100.7"), 429)

    def test_trust_expires(self):
        self.assertEqual(self._login(PASSWORD, "198.51.100.7"), 200)
        self.t += api.LOGIN_TRUSTED_IP_SECONDS + 1
        for i in range(LOGIN_MAX_FAILS_PER_USER):
            self._login("mala", f"10.1.{i // 250}.{i % 250}")
        self.assertEqual(self._login(PASSWORD, "198.51.100.7"), 429)

    def test_success_clears_only_that_pair(self):
        ip = "198.51.100.7"
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR - 1):
            self._login("mala", ip)
        self.assertEqual(self._login(PASSWORD, ip), 200)
        for _ in range(LOGIN_MAX_FAILS_PER_PAIR - 1):   # contador del par reiniciado
            self.assertEqual(self._login("mala", ip), 401)


if __name__ == "__main__":
    unittest.main()
