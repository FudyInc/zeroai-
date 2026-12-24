"""Login con Google directo: valida el ID token sin Supabase y abre la sesión local.

Correr solo:  python3 -m unittest tests.test_login_google -v
"""
from __future__ import annotations

import base64
import json
import os
import tempfile
import time
import unittest
from unittest import mock

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from zero import auth

CID = "123-abc.apps.googleusercontent.com"
CLAVE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTRA = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def credencial(clave=CLAVE, alg="RS256", kid="k1", **cambios) -> str:
    p = {"iss": "https://accounts.google.com", "aud": CID, "email": "Dueno@Gmail.com",
         "email_verified": True, "exp": time.time() + 600, **cambios}
    cuerpo = b64(json.dumps({"alg": alg, "kid": kid}).encode()) + "." + b64(json.dumps(p).encode())
    return cuerpo + "." + b64(clave.sign(cuerpo.encode(), padding.PKCS1v15(), hashes.SHA256()))


class LoginGoogleTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = mock.patch.dict(os.environ, {"AUTH_USERS_PATH": os.path.join(tmp.name, "users.json"),
                                           "GOOGLE_CLIENT_ID": CID})
        env.start()
        self.addCleanup(env.stop)
        vacio = mock.patch.dict(auth._GOOGLE_KEYS, {"keys": {}, "fetched_at": 0.0, "tried_at": 0.0})
        vacio.start()
        self.addCleanup(vacio.stop)
        red = mock.patch.object(auth, "_fetch_google_keys", return_value={"k1": CLAVE.public_key()})
        self.red = red.start()
        self.addCleanup(red.stop)
        auth.add_user("diego", "contrasena-larga-1", iterations=1000)

    def test_credencial_valida_da_el_correo_normalizado(self):
        self.assertEqual(auth.verify_google_credential(credencial()), "dueno@gmail.com")

    def test_rechaza_lo_que_no_calza(self):
        for nombre, token in {
            "firma ajena": credencial(clave=OTRA), "otra app": credencial(aud="otra"),
            "otro emisor": credencial(iss="https://malo.cl"), "vencido": credencial(exp=time.time() - 1),
            "correo sin verificar": credencial(email_verified=False),
            "verificado como texto": credencial(email_verified="true"),
            "alg none": credencial(alg="none"), "alg HS256": credencial(alg="HS256"),
            "kid desconocido": credencial(kid="zz"), "basura": "a.b.c", "vacio": "",
        }.items():
            with self.subTest(nombre):
                self.assertIsNone(auth.verify_google_credential(token))

    def test_sin_client_id_no_acepta_nada(self):
        with mock.patch.dict(os.environ, {"GOOGLE_CLIENT_ID": ""}):
            self.assertIsNone(auth.verify_google_credential(credencial()))

    def test_google_inalcanzable_se_distingue(self):
        self.red.side_effect = OSError("sin red")
        with self.assertRaises(auth.GoogleUnavailable):
            auth.verify_google_credential(credencial())

    def test_kid_inventado_no_fuerza_bajadas(self):
        for _ in range(5):
            auth.verify_google_credential(credencial(kid="zz"))
        self.assertEqual(self.red.call_count, 1)

    def test_sin_claves_y_google_caido_no_encola_bajadas(self):
        self.red.side_effect = OSError("sin red")
        for _ in range(5):
            with self.assertRaises(auth.GoogleUnavailable):
                auth.verify_google_credential(credencial())
        self.assertEqual(self.red.call_count, 1)

    def test_vinculo(self):
        self.assertIsNone(auth.username_for_google_email("dueno@gmail.com"))
        auth.link_google_email("diego", "Dueno@gmail.com ")
        self.assertEqual(auth.username_for_google_email("dueno@gmail.com"), "diego")
        auth.add_user("ana", "contrasena-larga-2", iterations=1000, role="cco")
        with self.assertRaises(ValueError):
            auth.link_google_email("ana", "dueno@gmail.com")
        with self.assertRaises(ValueError):
            auth.link_google_email("nadie", "x@y.cl")
        auth.add_user("diego", "contrasena-nueva-3", iterations=1000)
        self.assertEqual(auth.username_for_google_email("dueno@gmail.com"), "diego")

    def test_endpoint(self):
        import api
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as c:
            api.login_google(api.GoogleLogin(credential=credencial()))
        self.assertEqual(c.exception.status_code, 403)
        auth.link_google_email("diego", "dueno@gmail.com")
        token = api.login_google(api.GoogleLogin(credential=credencial()))["token"]
        self.assertEqual(auth.token_identity(token)["role"], "admin")
        with self.assertRaises(HTTPException) as c:
            api.login_google(api.GoogleLogin(credential=credencial(clave=OTRA)))
        self.assertEqual(c.exception.status_code, 401)
        self.red.side_effect = OSError("sin red")
        auth._GOOGLE_KEYS.update(keys={})
        with self.assertRaises(HTTPException) as c:
            api.login_google(api.GoogleLogin(credential=credencial()))
        self.assertEqual(c.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
