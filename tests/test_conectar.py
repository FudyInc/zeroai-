"""«Conecta tu agente»: el negocio se conecta solo y no ve ni toca nada ajeno. Sin red."""
import json
import os
import smtplib
import tempfile
import unittest
from unittest import mock

try:
    from fastapi.testclient import TestClient
    import api
    import api_conectar
except ImportError:          # sin httpx la suite del núcleo igual corre
    TestClient = None

from zero import auth, correo_cliente, meta_oauth, saldo
from zero._env import set_env
from zero.client_integrations import credentials, save_credentials, whatsapp_provider
from zero.metaads import client_token, client_token_key

NUMERO = "56911112222"


@unittest.skipIf(TestClient is None, "falta httpx")
class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        ruta = lambda n: os.path.join(d.name, n)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SUPABASE_", "META_APP", "SMTP_"))}
        env.update(ZERO_SALDO_PATH=ruta("s.sqlite3"), ZERO_ENV_PATH=ruta("env"),
                   AUTH_USERS_PATH=ruta("users.json"), ZERO_DATOS="pc",
                   WHATSAPP_WEB_BRIDGE_TOKEN="x" * 40, WHATSAPP_WEB_CLIENT_PORTS="{}")
        self.poner(mock.patch.dict(os.environ, env, clear=True))
        self.poner(mock.patch.object(api, "STATE_PATH", ruta("state.json")))
        self.poner(mock.patch.object(api, "CRM_PATH", ruta("crm.json")))
        self.poner(mock.patch.object(api, "ACTIVITY_PATH", ruta("activity.json")))
        self.poner(mock.patch.object(api, "_activity_log_instance", None))
        self.poner(mock.patch("zero.planes.notify_owner", return_value={"status": "sent"}))
        self.poner(mock.patch.object(api_conectar, "save_secret", return_value=False))
        self.poner(mock.patch("zero.client_integrations.save_secret", return_value=False))
        self.poner(mock.patch("zero.whatsapp_web.start_inbox_worker"))
        self.hilo = self.poner(mock.patch("zero.whatsapp_web._extra_bridge_loop"))
        self.puente = self.poner(mock.patch("zero.whatsapp_web.bridge_request", return_value={
            "state": "scan_qr", "qr": "data:image/png;base64,AA", "account": None}))
        correo_cliente._intentos.clear()
        saldo.olvidar_cache()
        memory = api.make_memory(api.STATE_PATH)
        for c in ("amigo", "otro", "losetaschile", "zeroai"):
            memory.register_client(c, "STARTER")
        memory.save()
        auth.add_user("diego", "clave-de-diego-1", iterations=1)
        self.http = TestClient(api.app)
        self.admin = self.entrar("diego")

    def poner(self, p):
        m = p.start()
        self.addCleanup(p.stop)
        return m

    def entrar(self, usuario):
        return {"Authorization": "Bearer " + auth.make_token(usuario)}

    def cliente(self, negocio="amigo", usuario="amigo"):
        r = self.http.post(f"/api/accesos?client={negocio}", json={"usuario": usuario}, headers=self.admin)
        self.assertEqual(r.status_code, 200, r.text)
        return self.entrar(usuario)

    def memoria(self):
        return api.make_memory(api.STATE_PATH)

    def listo(self, h):
        """WhatsApp vinculado y ficha escrita."""
        self.http.post("/api/conectar/whatsapp/iniciar?client=amigo", headers=h)
        self.puente.return_value = {"state": "ready", "qr": None, "account": NUMERO}
        self.http.post("/api/conectar/whatsapp/numero?client=amigo", headers=h)
        m = self.memoria()
        m.set_client_knowledge("amigo", "Vendemos plantas. Abrimos de 9 a 18.")
        m.save()


class PermisosTest(Base):
    def test_ve_solo_su_negocio(self):
        h = self.cliente()
        self.assertEqual(self.http.get("/api/clients", headers=h).json()["clients"], ["amigo"])
        for metodo, ruta in (("get", "/api/conectar"), ("get", "/api/conectar/whatsapp"),
                             ("post", "/api/conectar/whatsapp/iniciar"), ("get", "/api/whatsapp/web/chats"),
                             ("get", "/api/conectar/meta/opciones"), ("post", "/api/conectar/meta/iniciar")):
            for ajeno in ("otro", "losetaschile", "no-existe"):
                r = getattr(self.http, metodo)(f"{ruta}?client={ajeno}", headers=h)
                self.assertEqual((r.status_code, r.json()["detail"]), (404, "cliente no encontrado"), ruta)

    def test_no_entra_a_lo_de_la_agencia(self):
        h = self.cliente()
        for metodo, ruta in (
                ("post", "/api/saldo?client=amigo"), ("get", "/api/accesos?client=amigo"),
                ("post", "/api/accesos?client=amigo"), ("post", "/api/accesos/quitar?client=amigo"),
                ("post", "/api/whatsapp-plan?client=amigo"), ("post", "/api/agent-profile?client=amigo"),
                ("post", "/api/whatsapp/response-mode?client=amigo"), ("get", "/api/config"),
                ("get", "/api/config/llaves"), ("get", "/api/accounts"), ("get", "/api/finance"),
                ("get", "/api/leads?client=amigo"), ("get", "/api/team"), ("post", "/api/pipeline/start"),
                ("post", "/api/integrations?client=amigo&channel=whatsapp"),
                ("post", "/api/campaigns/review?client=amigo"), ("post", "/api/onboarding/apply?client=amigo"),
                ("get", "/api/pooledge/claude-credit?client=amigo")):
            r = getattr(self.http, metodo)(ruta, headers=h, **({"json": {}} if metodo == "post" else {}))
            self.assertEqual(r.status_code, 403, ruta)

    def test_probar_el_agente_de_otro_en_el_cuerpo_da_404(self):
        h = self.cliente()
        with mock.patch.object(api, "_agents_whatsapp", side_effect=AssertionError("no debe llamar al modelo")):
            r = self.http.post("/api/whatsapp/simulate", json={"client": "otro", "message": "hola"}, headers=h)
        self.assertEqual(r.status_code, 404)

    def test_el_negocio_no_ve_quien_ni_por_que_se_cargo(self):
        h = self.cliente()
        saldo.cargar("amigo", 3, "diego", nota="nota interna")
        texto = self.http.get("/api/conectar?client=amigo", headers=h).text
        self.assertNotIn("nota interna", texto)
        self.assertEqual(json.loads(texto)["saldo"]["disponibles"], 3)

    def test_pooledge_y_la_agencia_no_se_tocan_ni_como_admin(self):
        for c in ("losetaschile", "zeroai"):
            for ruta, cuerpo in (("whatsapp/iniciar", None), ("whatsapp/numero", None),
                                 ("encender", {"activo": True}), ("meta/quitar", None),
                                 ("correo/quitar", None)):
                r = self.http.post(f"/api/conectar/{ruta}?client={c}", json=cuerpo, headers=self.admin)
                self.assertEqual(r.status_code, 409, (c, ruta))
            r = self.http.post(f"/api/accesos?client={c}", json={"usuario": "intruso"}, headers=self.admin)
            self.assertEqual(r.status_code, 409)
        self.assertNotIn("intruso", auth.list_users())
        self.hilo.assert_not_called()


class AccesosTest(Base):
    def test_crea_el_acceso_con_saldo_cero_y_la_clave_abre(self):
        r = self.http.post("/api/accesos?client=amigo", json={"usuario": "Amigo"}, headers=self.admin).json()
        self.assertEqual((r["usuario"], r["saldo"]["disponibles"], r["saldo"]["prepago"]), ("amigo", 0, True))
        self.assertTrue(auth.verify_password("amigo", r["clave"]))
        self.assertEqual(self.http.get("/api/auth/status", headers=self.entrar("amigo")).json()["role"], "cliente")

    def test_avisa_antes_de_cortar_a_un_agente_que_ya_atiende(self):
        m = self.memoria()
        m.clients["otro"]["agent_profile"] = {"whatsapp_number": NUMERO, "response_mode": "automatic"}
        m.save()
        pedir = lambda **k: self.http.post("/api/accesos?client=otro", json={"usuario": "otro1", **k},
                                           headers=self.admin).json()
        self.assertFalse(pedir()["creado"])
        self.assertFalse(saldo.es_prepago("otro"))
        self.assertNotIn("otro1", auth.list_users())
        self.assertTrue(pedir(confirmar=True)["creado"])
        self.assertTrue(self.memoria().clients["otro"]["prepago"])

    def test_si_no_se_guarda_el_usuario_el_negocio_sigue_igual(self):
        with mock.patch.object(auth, "add_user", side_effect=ValueError("roto")):
            r = self.http.post("/api/accesos?client=otro", json={"usuario": "otro1"}, headers=self.admin)
        self.assertEqual(r.status_code, 409)
        self.assertFalse(saldo.es_prepago("otro"))

    def test_una_cuenta_de_cliente_no_abre_pooledge(self):
        auth.add_user("intruso", "clave-intrusa-1", role="cliente", clients=["losetaschile"], iterations=1)
        r = self.http.get("/api/whatsapp/web/chats?client=losetaschile", headers=self.entrar("intruso"))
        self.assertEqual(r.status_code, 403)

    def test_no_pisa_una_cuenta_existente(self):
        antes = auth._read_users()["diego"]
        for negocio, usuario in (("amigo", "diego"), ("amigo", "DIEGO")):
            r = self.http.post(f"/api/accesos?client={negocio}", json={"usuario": usuario}, headers=self.admin)
            self.assertEqual(r.status_code, 409)
        self.cliente()
        r = self.http.post("/api/accesos?client=otro", json={"usuario": "amigo"}, headers=self.admin)
        self.assertEqual(r.status_code, 409)
        self.assertEqual(auth._read_users()["diego"], antes)

    def test_sin_login_activo_no_deja_fuera_al_administrador(self):
        os.remove(os.environ["AUTH_USERS_PATH"])
        r = self.http.post("/api/accesos?client=amigo", json={"usuario": "amigo"})
        self.assertEqual(r.status_code, 409)
        self.assertFalse(auth.auth_enabled())

    def test_quitar_corta_la_sesion_y_solo_quita_clientes(self):
        h = self.cliente()
        r = self.http.post("/api/accesos/quitar?client=amigo", json={"usuario": "diego"}, headers=self.admin)
        self.assertEqual(r.status_code, 404)
        self.http.post("/api/accesos/quitar?client=amigo", json={"usuario": "amigo"}, headers=self.admin)
        self.assertEqual(self.http.get("/api/conectar?client=amigo", headers=h).status_code, 401)

    def test_recarga_sin_respaldo_conocido_pide_confirmar(self):
        self.cliente()
        cuerpo = {"cantidad": 40, "clave": "recarga-1"}
        r = self.http.post("/api/saldo?client=amigo", json=cuerpo, headers=self.admin).json()
        self.assertFalse(r["aplicada"])
        self.assertEqual(saldo.estado("amigo")["disponibles"], 0)
        for _ in range(2):
            r = self.http.post("/api/saldo?client=amigo", json={**cuerpo, "confirmar": True},
                               headers=self.admin).json()
        self.assertEqual((r["aplicada"], r["saldo"]["disponibles"]), (True, 40))


class ContrasenaTest(Base):
    def setUp(self):
        super().setUp()
        self.poner(mock.patch.object(api, "_login_fails", {}))
        self.poner(mock.patch.object(api, "_login_trusted", {}))
        self.actual = self.http.post("/api/accesos?client=amigo", json={"usuario": "amigo"},
                                     headers=self.admin).json()["clave"]
        self.h = self.entrar("amigo")

    def cambiar(self, actual, nueva, h=None):
        return self.http.post("/api/conectar/contrasena", json={"actual": actual, "nueva": nueva},
                              headers=self.h if h is None else h)

    def test_cambia_la_suya_y_conserva_rol_negocio_y_google(self):
        auth.link_google_email("amigo", "a@ejemplo.cl")
        r = self.cambiar(self.actual, "mi-clave-nueva-1")
        self.assertEqual(r.status_code, 200, r.text)
        self.assertFalse(auth.verify_password("amigo", self.actual))
        self.assertTrue(auth.verify_password("amigo", "mi-clave-nueva-1"))
        self.assertEqual(self.http.get("/api/conectar?client=amigo", headers=self.h).status_code, 401)
        nueva = {"Authorization": "Bearer " + r.json()["token"]}
        self.assertEqual(self.http.get("/api/conectar?client=amigo", headers=nueva).status_code, 200)
        self.assertEqual(self.http.get("/api/conectar?client=otro", headers=nueva).status_code, 404)
        self.assertEqual(auth.username_for_google_email("a@ejemplo.cl"), "amigo")
        self.assertTrue(auth.verify_password("diego", "clave-de-diego-1"))

    def test_rechaza_sin_cambiar_nada(self):
        for actual, nueva in (("no-es-la-actual", "mi-clave-nueva-1"), (self.actual, "corta"),
                              (self.actual, self.actual)):
            self.assertEqual(self.cambiar(actual, nueva).status_code, 400)
        self.assertTrue(auth.verify_password("amigo", self.actual))

    def test_frena_a_quien_adivina_con_la_sesion_abierta(self):
        codigos = [self.cambiar("adivino", "mi-clave-nueva-1").status_code for _ in range(30)]
        self.assertEqual((codigos[0], codigos[-1]), (400, 429))
        self.assertEqual(self.cambiar(self.actual, "mi-clave-nueva-1").status_code, 429)

    def test_acertar_borra_los_fallos(self):
        for _ in range(3):
            self.cambiar("adivino", "mi-clave-nueva-1")
        self.assertEqual(self.cambiar(self.actual, "mi-clave-nueva-1").status_code, 200)
        self.assertFalse([k for k in api._login_fails if k.startswith("p:")])

    def test_solo_la_cuenta_de_un_negocio(self):
        self.assertEqual(self.cambiar("clave-de-diego-1", "mi-clave-nueva-1", self.admin).status_code, 403)
        self.assertEqual(self.cambiar(self.actual, "mi-clave-nueva-1", {}).status_code, 401)


class WhatsAppTest(Base):
    def test_iniciar_asigna_puerto_propio_y_deja_el_agente_apagado(self):
        h = self.cliente()
        r = self.http.post("/api/conectar/whatsapp/iniciar?client=amigo", headers=h)
        self.assertEqual((r.status_code, r.json()["state"]), (200, "scan_qr"))
        puertos = json.loads(os.environ["WHATSAPP_WEB_CLIENT_PORTS"])
        self.assertEqual(list(puertos), ["amigo"])
        self.assertNotEqual(puertos["amigo"], 8810)
        with open(os.environ["ZERO_ENV_PATH"]) as f:      # sobrevive al reinicio
            self.assertIn("WHATSAPP_WEB_CLIENT_PORTS=", f.read())
        self.assertEqual(whatsapp_provider("amigo"), "web")
        self.assertEqual(self.memoria().get_client_agent_profile("amigo")["response_mode"], "manual")
        self.http.post("/api/conectar/whatsapp/iniciar?client=amigo", headers=h)
        self.assertEqual(json.loads(os.environ["WHATSAPP_WEB_CLIENT_PORTS"]), puertos)

    def test_no_pasa_del_maximo_de_puentes(self):
        os.environ["WHATSAPP_WEB_CLIENT_PORTS"] = json.dumps({f"c{i}": 9000 + i for i in range(6)})
        r = self.http.post("/api/conectar/whatsapp/iniciar?client=amigo", headers=self.cliente())
        self.assertEqual(r.status_code, 503)
        self.assertEqual(whatsapp_provider("amigo"), "meta")

    def test_el_numero_lo_dice_whatsapp_y_no_puede_ser_de_otro(self):
        h = self.cliente()
        url = "/api/conectar/whatsapp/numero?client=amigo"
        self.http.post("/api/conectar/whatsapp/iniciar?client=amigo", headers=h)
        self.assertEqual(self.http.post(url, headers=h).status_code, 409)      # aún sin escanear
        self.puente.return_value = {"state": "ready", "account": NUMERO}
        m = self.memoria()
        m.set_client_agent_profile("otro", {"whatsapp_number": "+56 9 1111 2222"})
        m.save()
        r = self.http.post(url, headers=h)
        self.assertEqual(r.status_code, 409)
        self.assertIn("en otra cuenta", r.json()["detail"])      # sin decir en cuál
        m = self.memoria()
        m.set_client_agent_profile("otro", {})
        m.save()
        self.assertEqual(self.http.post(url, headers=h).json(), {"numero": NUMERO})

    def test_no_enciende_sin_conversaciones(self):
        h = self.cliente()
        self.listo(h)
        r = self.http.post("/api/conectar/encender?client=amigo", json={"activo": True}, headers=h)
        self.assertEqual(r.status_code, 409)
        self.assertIn("conversaciones", r.json()["detail"])
        saldo.cargar("amigo", 1, "diego")
        self.puente.side_effect = lambda ruta, *a, **k: (
            {"chats": []} if ruta == "/chats" else {"state": "ready", "account": NUMERO})
        r = self.http.post("/api/conectar/encender?client=amigo", json={"activo": True}, headers=h)
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(self.http.get("/api/conectar?client=amigo", headers=h).json()["encendido"])


class ProbarTest(Base):
    def test_sin_saldo_no_llama_al_modelo(self):
        h = self.cliente()
        with mock.patch.object(api, "_agents_whatsapp", side_effect=AssertionError("no debe llamar al modelo")):
            r = self.http.post("/api/whatsapp/simulate", json={"client": "amigo", "message": "hola"}, headers=h)
        self.assertEqual((r.status_code, r.json()["detail"]), (409, saldo.SIN_SALDO))

    def test_probar_descuenta_una_conversacion_y_recorta_lo_enviado(self):
        h = self.cliente()
        saldo.cargar("amigo", 2, "diego")
        zero = mock.Mock()
        zero.converse_result.return_value = {"reply": "Hola"}
        with mock.patch.object(api, "_agents_whatsapp", return_value=({}, "live")), \
             mock.patch.object(api, "Zero", return_value=zero):
            for _ in range(3):
                r = self.http.post("/api/whatsapp/simulate", headers=h, json={
                    "client": "amigo", "message": "x" * 99999, "lead": {"nota": "y" * 9999},
                    "history": [{"role": "lead", "text": "z"}] * 500})
                self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(saldo.estado("amigo")["disponibles"], 1)
        args, kw = zero.converse_result.call_args
        self.assertEqual((len(args[1]), len(kw["history"]), kw["lead"]), (4096, 20, {}))


    def test_sin_saldo_asignado_un_cliente_no_prueba(self):
        auth.add_user("suelto", "clave-suelta-1", role="cliente", clients=["amigo"], iterations=1)
        with mock.patch.object(api, "_agents_whatsapp", side_effect=AssertionError("no debe llamar al modelo")):
            r = self.http.post("/api/whatsapp/simulate", json={"client": "amigo", "message": "hola"},
                               headers=self.entrar("suelto"))
        self.assertEqual(r.status_code, 409)


class CorreoTest(Base):
    def conectar(self, h, **cambios):
        cuerpo = {"correo": "yo@gmail.com", "clave": "abcd efgh ijkl mnop", **cambios}
        return self.http.post("/api/conectar/correo?client=amigo", json=cuerpo, headers=h)

    def test_prueba_la_clave_y_recien_ahi_guarda(self):
        h = self.cliente()
        with mock.patch.object(correo_cliente, "_probar",
                               side_effect=smtplib.SMTPAuthenticationError(535, b"no")):
            r = self.conectar(h)
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("abcdefgh", r.text)
        self.assertFalse(credentials("amigo", "email")["SMTP_PASS"])
        with mock.patch.object(correo_cliente, "_probar") as probar:
            r = self.conectar(h)
        probar.assert_called_once_with("smtp.gmail.com", 587, "yo@gmail.com", "abcdefghijklmnop")
        self.assertEqual(r.json(), {"conectado": True, "cuenta": "yo@gmail.com"})
        self.assertNotIn("abcdefgh", self.http.get("/api/conectar?client=amigo", headers=h).text)
        self.http.post("/api/conectar/correo/quitar?client=amigo", headers=h)
        self.assertFalse(self.http.get("/api/conectar?client=amigo", headers=h).json()["correo"]["conectado"])

    def test_rechaza_lo_que_no_sirve(self):
        h = self.cliente()
        save_credentials("otro", "email", {"SMTP_FROM": "ventas@negocio.cl"})
        with mock.patch.object(correo_cliente, "_probar") as probar:
            for cambios in ({"correo": "yo@hotmail.com"}, {"correo": "a@b"}, {"correo": "yo@gmail.com\nX=1"},
                            {"correo": "yo@negocio.cl"}, {"correo": "yo@negocio.cl", "proveedor": "10.0.0.1"},
                            {"clave": "clavé"}, {"clave": " "}):
                self.assertEqual(self.conectar(h, **cambios).status_code, 400, cambios)
            probar.assert_not_called()
            # El correo de otro negocio: con clave mala, la misma respuesta que cualquier correo.
            ajeno = {"correo": "ventas@negocio.cl", "proveedor": "google"}
            probar.side_effect = smtplib.SMTPAuthenticationError(535, b"no")
            self.assertNotIn("en uso", self.conectar(h, **ajeno).json()["detail"])
            probar.side_effect = None
            self.assertIn("en uso", self.conectar(h, **ajeno).json()["detail"])

    def test_limita_los_intentos(self):
        h = self.cliente()
        with mock.patch.object(correo_cliente, "_probar", side_effect=OSError) as probar:
            for _ in range(8):
                self.conectar(h)
        self.assertEqual(probar.call_count, 5)

    def test_env_no_acepta_una_linea_extra(self):
        with self.assertRaises(ValueError):
            set_env("SMTP_PASS_X", "a\nANTHROPIC_API_KEY=robada")


class MetaTest(Base):
    def setUp(self):
        super().setUp()
        self.h = self.cliente()

    def habilitar(self):
        os.environ.update(META_APP_ID="123", META_APP_SECRET="muy-secreto")

    def test_sin_app_lo_dice_y_no_abre_nada(self):
        self.assertFalse(self.http.get("/api/conectar?client=amigo", headers=self.h).json()["meta"]["disponible"])
        r = self.http.post("/api/conectar/meta/iniciar?client=amigo", headers=self.h)
        self.assertEqual(r.status_code, 409)

    def _estado(self, h, negocio="amigo"):
        url = self.http.post(f"/api/conectar/meta/iniciar?client={negocio}", headers=h).json()["url"]
        self.assertNotIn("muy-secreto", url)
        return url.split("state=")[1].split("&")[0]

    def terminar(self, h, estado, negocio="amigo"):
        return self.http.post(f"/api/conectar/meta/terminar?client={negocio}",
                              json={"code": "cod", "state": estado}, headers=h)

    def test_el_estado_es_de_un_usuario_y_sirve_una_vez(self):
        self.habilitar()
        otro = self.cliente("otro", "otro")
        with mock.patch.object(meta_oauth, "_pedir_token",
                               return_value={"access_token": "tok-meta", "expires_in": 5184000}):
            self.assertEqual(self.terminar(otro, self._estado(self.h), "otro").status_code, 400)
            self.assertEqual(self.terminar(self.h, "inventado").status_code, 400)
            estado = self._estado(self.h)
            r = self.terminar(self.h, estado)
            self.assertEqual((r.status_code, r.json()), (200, {"autorizado": True}))
            self.assertEqual(self.terminar(self.h, estado).status_code, 400)
        self.assertEqual(client_token("amigo"), "tok-meta")
        self.assertFalse(client_token("otro"))
        r = self.http.get("/api/conectar?client=amigo", headers=self.h)
        self.assertNotIn("tok-meta", r.text)
        self.assertTrue(r.json()["meta"]["vence"])

    def test_un_error_de_meta_no_muestra_el_secreto(self):
        self.habilitar()
        with mock.patch("urllib.request.urlopen", side_effect=OSError("https://x?client_secret=muy-secreto")):
            r = self.terminar(self.h, self._estado(self.h))
        self.assertEqual(r.status_code, 400)
        self.assertNotIn("muy-secreto", r.text)

    def test_solo_elige_lo_que_ve_su_facebook_y_nadie_mas_usa(self):
        set_env(client_token_key("amigo"), "tok")
        m = self.memoria()
        m.set_client_meta("otro", {"ad_account": "act_222", "lead_form_ids": ["92"]})
        m.save()
        url = "/api/conectar/meta/elegir?client=amigo"
        with mock.patch("zero.metaads.list_ad_accounts", return_value=[{"id": "act_111"}, {"id": "act_222"}]), \
             mock.patch.object(meta_oauth, "formularios", return_value=[{"id": "91"}, {"id": "92"}]):
            for cuerpo, espera in (({"cuenta": "act_999"}, 400), ({"cuenta": "act_222"}, 409),
                                   ({"formularios": ["77"]}, 400), ({"formularios": ["92"]}, 409)):
                r = self.http.post(url, json=cuerpo, headers=self.h)
                self.assertEqual(r.status_code, espera, cuerpo)
                self.assertNotIn("asignada a otro", r.text)
            r = self.http.post(url, json={"cuenta": "act_111", "formularios": ["91"]}, headers=self.h)
        self.assertEqual((r.json()["meta"]["cuenta"], r.json()["instagram"]["formularios"]), ("act_111", 1))
        self.http.post("/api/conectar/meta/quitar?client=amigo", headers=self.h)
        self.assertFalse(client_token("amigo"))
        self.assertNotIn("ad_account", self.memoria().get_client_meta("amigo"))


if __name__ == "__main__":
    unittest.main()
