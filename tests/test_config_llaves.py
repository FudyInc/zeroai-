"""Contrato HTTP de la administración de llaves, con proveedores y almacenes simulados."""
import io
import json
import logging
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

try:
    from fastapi.testclient import TestClient
except ImportError:
    TestClient = None

from zero import config


RUTA = "/api/config/llaves"
LINEAR = "LINEAR_API_KEY"
VALOR = "lin_api_ficticia_para_tests_9abc"
PROVEEDORES = {
    LINEAR: ("lin_api_", "https://api.linear.app/graphql"),
    "ANTHROPIC_API_KEY": ("sk-ant-", "https://api.anthropic.com/v1/models"),
    "OPENROUTER_API_KEY": ("sk-or-", "https://openrouter.ai/api/v1/key"),
    "GROQ_API_KEY": ("gsk_", "https://api.groq.com/openai/v1/models"),
    "NVIDIA_API_KEY": ("nvapi-", "https://integrate.api.nvidia.com/v1/models"),
}


@unittest.skipIf(TestClient is None, "requiere fastapi/httpx")
class ConfigLlavesTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.urlopen = self.enterContext(patch("urllib.request.urlopen"))
        import api
        self.api = api
        self.set_env = self.enterContext(patch.object(api, "set_env"))
        self.backup = self.enterContext(patch.object(api, "save_secret", return_value=True))
        self.memory = self.enterContext(patch.object(api, "make_memory")).return_value
        self.auth = self.enterContext(patch("zero.auth.auth_enabled", return_value=True))
        self.identidad = self.enterContext(patch("zero.auth.token_identity", return_value={"role": "admin"}))
        self.enterContext(patch.object(api, "_touch_last_seen"))
        self.client = TestClient(api.app, headers={"Authorization": "Bearer token-de-prueba"})
        self.addCleanup(self.client.close)

    def test_listado_del_registro_solo_expone_el_final(self):
        os.environ[LINEAR] = VALOR
        registro = config.LLAVES_CONFIGURABLES
        antiguas = {"ELEVENLABS_API_KEY", "SUPABASE_KEY", "WHATSAPP_VERIFY_TOKEN",
                    "WHATSAPP_APP_SECRET", "AUTH_PASSWORD"}
        self.assertTrue((set(PROVEEDORES) | antiguas).issubset(registro))
        respuesta = self.client.get(RUTA)
        self.assertEqual(respuesta.status_code, 200)
        self.assertNotIn(VALOR, respuesta.text)
        filas = respuesta.json()
        self.assertCountEqual([fila["nombre"] for fila in filas], registro)
        for fila in filas:
            self.assertEqual(set(fila), {"nombre", "etiqueta", "ayuda", "configurada", "final"})
            self.assertTrue(fila["etiqueta"] and fila["ayuda"])
            es_linear = fila["nombre"] == LINEAR
            self.assertIs(fila["configurada"], es_linear)
            self.assertEqual(fila["final"], "9abc" if es_linear else None)
        os.environ["AUTH_PASSWORD"] = "cort"
        corta = next(f for f in self.client.get(RUTA).json() if f["nombre"] == "AUTH_PASSWORD")
        self.assertTrue(corta["configurada"])
        self.assertIsNone(corta["final"])

    def test_guardar_limpia_pegado_y_audita_solo_nombre(self):
        pegado = '  \x1b[200~"lin_api_ficticia_\r\npara_tests_9abc"\x1b[201~  '
        self.backup.return_value = False
        r = self.client.post(RUTA, json={"nombre": LINEAR, "valor": pegado})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertIs(r.json()["backed_up"], False)
        self.assertNotIn(VALOR, r.text)
        self.set_env.assert_called_once_with(LINEAR, VALOR)
        self.backup.assert_called_once_with(LINEAR, VALOR)
        self.memory.log.assert_called_once_with("llave_actualizada", nombre=LINEAR)
        self.memory.save.assert_called_once_with()
        self.assertNotIn(VALOR, str(self.memory.mock_calls))

    def test_prefijos_y_nombre_desconocido_se_rechazan_antes_de_guardar(self):
        for nombre in [*PROVEEDORES, "PATH", "SMTP_PASS"]:
            with self.subTest(nombre=nombre):
                r = self.client.post(RUTA, json={"nombre": nombre, "valor": "ficticia_invalida_9876"})
                self.assertEqual(r.status_code, 422)
                self.assertTrue(r.json()["detail"])
                self.assertNotIn("ficticia_invalida_9876", r.text)
        r = self.client.post(RUTA + "/probar", json={"nombre": "PATH"})
        self.assertEqual(r.status_code, 422)
        self.set_env.assert_not_called()
        self.backup.assert_not_called()
        self.memory.log.assert_not_called()
        self.urlopen.assert_not_called()

    def test_errores_de_formato_no_devuelven_el_cuerpo_recibido(self):
        for body in [{"valor": VALOR}, {"nombre": LINEAR, "valor": [VALOR]}]:
            r = self.client.post(RUTA, json=body)
            self.assertEqual(r.status_code, 422)
            self.assertNotIn(VALOR, r.text)
        self.set_env.assert_not_called()

    def test_guardado_con_fallo_de_auditoria_informa_sin_filtrar(self):
        self.memory.save.side_effect = RuntimeError(VALOR)
        r = self.client.post(RUTA, json={"nombre": LINEAR, "valor": VALOR})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"] and r.json()["aviso"])
        self.assertNotIn(VALOR, r.text)

    def test_config_anterior_conserva_respaldo_conjunto_y_errores_seguros(self):
        for body in [{"supabase_key": [VALOR]}, {"smtp_user": None, "supabase_key": VALOR + "\nOTRA=x"}]:
            r = self.client.post("/api/config", json=body)
            self.assertEqual(r.status_code, 422)
            self.assertNotIn(VALOR, r.text)
        self.set_env.assert_not_called()
        orden = []
        self.set_env.side_effect = lambda nombre, valor: orden.append(("local", nombre))
        self.backup.side_effect = lambda nombre, valor: orden.append(("nube", nombre)) is None
        r = self.client.post("/api/config", json={"supabase_url": "https://example.invalid", "supabase_key": VALOR})
        self.assertEqual(r.json(), {"ok": True, "saved": ["SUPABASE_URL", "SUPABASE_KEY"], "backed_up": True})
        self.assertEqual(orden, [("local", "SUPABASE_URL"), ("local", "SUPABASE_KEY"),
                                 ("nube", "SUPABASE_URL"), ("nube", "SUPABASE_KEY")])

    def test_autorizacion_en_las_tres_rutas(self):
        rutas = [("GET", RUTA, None), ("POST", RUTA, {"nombre": LINEAR, "valor": VALOR}),
                 ("POST", RUTA + "/probar", {"nombre": LINEAR})]
        for rol in [None, *self.api._ROLE_ALLOWED]:
            self.identidad.return_value = {"role": rol} if rol else None
            for metodo, ruta, body in rutas:
                with self.subTest(rol=rol, ruta=ruta, metodo=metodo):
                    r = self.client.request(metodo, ruta, json=body)
                    self.assertEqual(r.status_code, 403 if rol else 401)
        self.auth.return_value = False
        for metodo, ruta, body in rutas:
            self.assertIn(self.client.request(metodo, ruta, json=body).status_code, (401, 403))
        self.set_env.assert_not_called()
        self.urlopen.assert_not_called()

    def test_consultas_de_lectura_con_timeout_sin_filtrar_respuesta(self):
        for nombre, (prefijo, url) in PROVEEDORES.items():
            with self.subTest(nombre=nombre):
                valor = prefijo + "ficticia_9876"
                os.environ[nombre] = valor
                data = []
                if nombre == LINEAR:
                    data = {"viewer": {"id": "1"}}
                elif nombre == "OPENROUTER_API_KEY":
                    data = {"label": "prueba"}
                payload = {"data": data, "privado": valor}
                self.urlopen.return_value.__enter__.return_value.read.return_value = json.dumps(payload).encode()
                self.urlopen.return_value.__enter__.return_value.status = 200
                r = self.client.post(RUTA + "/probar", json={"nombre": nombre})
                self.assertEqual(r.status_code, 200)
                self.assertTrue(r.json()["ok"], r.text)
                self.assertTrue(r.json()["motivo"])
                self.assertNotIn(valor, r.text)
                args, kwargs = self.urlopen.call_args
                peticion = args[0]
                self.assertGreater(kwargs["timeout"], 0)
                self.assertLessEqual(kwargs["timeout"], 10)
                self.assertEqual(peticion.full_url.split("?")[0], url)
                self.assertNotIn(valor, peticion.full_url)
                cabeceras = {k.lower(): v for k, v in peticion.header_items()}
                if nombre == LINEAR:
                    self.assertEqual(peticion.get_method(), "POST")
                    self.assertEqual(cabeceras["authorization"], valor)
                    self.assertIn("viewer", json.loads(peticion.data)["query"])
                else:
                    self.assertEqual(peticion.get_method(), "GET")
                    if nombre == "ANTHROPIC_API_KEY":
                        self.assertEqual(cabeceras["x-api-key"], valor)
                    else:
                        self.assertEqual(cabeceras["authorization"], "Bearer " + valor)

    def test_errores_del_proveedor_no_revelan_la_llave(self):
        os.environ[LINEAR] = VALOR
        salida = io.StringIO()
        handler = logging.StreamHandler(salida)
        logger = logging.getLogger()
        logger.addHandler(handler)
        self.addCleanup(logger.removeHandler, handler)
        self.urlopen.side_effect = HTTPError(PROVEEDORES[LINEAR][1], 401, VALOR, {}, io.BytesIO(VALOR.encode()))
        r = self.client.post(RUTA + "/probar", json={"nombre": LINEAR})
        self.assertFalse(r.json()["ok"])
        self.assertTrue(r.json()["motivo"])
        self.assertNotIn(VALOR, r.text)
        self.urlopen.side_effect = None
        respuesta = self.urlopen.return_value.__enter__.return_value
        respuesta.status = 200
        respuesta.read.return_value = json.dumps({"errors": [{"message": VALOR}]}).encode()
        r = self.client.post(RUTA + "/probar", json={"nombre": LINEAR})
        self.assertFalse(r.json()["ok"])
        self.assertTrue(r.json()["motivo"])
        self.assertNotIn(VALOR, r.text)
        self.assertNotIn(VALOR, str(self.memory.mock_calls))
        self.assertNotIn(VALOR, salida.getvalue())

    def test_sin_llave_no_contacta_al_proveedor(self):
        r = self.client.post(RUTA + "/probar", json={"nombre": LINEAR})
        self.assertFalse(r.json()["ok"])
        self.assertTrue(r.json()["motivo"])
        self.urlopen.assert_not_called()
