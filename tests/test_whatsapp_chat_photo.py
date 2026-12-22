"""Fotos del chat en el panel: GET /api/whatsapp/web/chats/{chat_id}/media.

Cada cliente tiene aquí un puente HTTP de mentira en su propio puerto local; el
real nunca se toca. Que un mensaje sea de su chat lo decide el puente y se prueba
en whatsapp-web-bridge/test-chat-media.js; aquí se fija que la API pregunte al
puente correcto, con el chat pedido, y que no entregue nada que no sea una foto.
"""
import asyncio
import json
import os
import socket
import threading
import time
import unittest
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, quote, unquote, urlsplit

try:
    import httpx
    from fastapi.testclient import TestClient
except ImportError:
    TestClient = None

from zero import config

SECRETO = "secreto-ficticio-del-puente-para-tests-0123"
JPEG = b"\xff\xd8\xff\xe0" + b"foto de alfa"
PNG = b"\x89PNG\r\n\x1a\n" + b"foto de beta"
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 datos"
CHAT_A, CHAT_A2, CHAT_B = "100000001@lid", "100000002@lid", "100000003@c.us"
CUENTAS = {"alfa": "56900000001", "beta": "56900000002"}


def msg(chat, clave="ABC123"):
    return f"false_{chat}_{clave}"


class Puente:
    """Puente falso: solo conoce las fotos de su cuenta, por (chat, mensaje)."""

    def __init__(self, cuenta, fotos):
        self.cuenta, self.fotos, self.estado, self.pedidos = cuenta, fotos, "ready", []
        self.respuesta = None
        self.antes = lambda: None
        self.cortar = False
        puente = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def responder(self, codigo, cuerpo, largo=None):
                self.send_response(codigo)
                self.send_header("Content-Length", str(largo or len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def do_GET(self):
                if self.headers["Authorization"] != f"Bearer {SECRETO}":
                    return self.responder(401, b"{}")
                if self.path == "/status":
                    return self.responder(200, json.dumps(
                        {"state": puente.estado, "account": puente.cuenta}).encode())
                url = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                chat = unquote(url.path.split("/")[2])
                puente.pedidos.append((chat, query))
                puente.antes()
                if puente.respuesta:
                    codigo, cuerpo = puente.respuesta
                    return self.responder(codigo, json.dumps(cuerpo).encode())
                foto = puente.fotos.get((chat, query["message_id"]))
                if foto is None:
                    return self.responder(404, b'{"error": "Esta foto ya no esta"}')
                self.responder(200, foto, len(foto) + 50 if puente.cortar else None)

        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.puerto = self.servidor.server_port
        threading.Thread(target=self.servidor.serve_forever, kwargs={"poll_interval": 0.01},
                         daemon=True).start()

    def cerrar(self):
        self.servidor.shutdown()
        self.servidor.server_close()


@unittest.skipIf(TestClient is None, "requiere fastapi/httpx")
class FotosDelChatTest(unittest.TestCase):
    def setUp(self):
        self.alfa = Puente(CUENTAS["alfa"], {(CHAT_A, msg(CHAT_A)): JPEG, (CHAT_A2, msg(CHAT_A2)): WEBP})
        self.beta = Puente(CUENTAS["beta"], {(CHAT_B, msg(CHAT_B)): PNG})
        self.addCleanup(self.alfa.cerrar)
        self.addCleanup(self.beta.cerrar)
        self.enterContext(patch.dict(os.environ, {
            "WHATSAPP_WEB_BRIDGE_TOKEN": SECRETO,
            "WHATSAPP_WEB_BRIDGE_URL": "http://127.0.0.1:1",
            "WHATSAPP_WEB_CLIENT_PORTS": json.dumps(
                {"alfa": self.alfa.puerto, "beta": self.beta.puerto})}, clear=True))
        import api
        self.api = api
        memoria = self.enterContext(patch.object(api, "make_memory")).return_value
        memoria.get_client_agent_profile.side_effect = (
            lambda c: {"whatsapp_number": CUENTAS.get(c, "")})
        self.enterContext(patch("zero.client_integrations.whatsapp_provider",
                                side_effect=lambda c: "web" if c in CUENTAS else "meta"))
        self.enterContext(patch("zero.auth.auth_enabled", return_value=True))
        self.identidad = self.enterContext(
            patch("zero.auth.token_identity", return_value={"role": "admin"}))
        self.enterContext(patch.object(api, "_touch_last_seen"))
        # Un semáforo por test: cada TestClient corre en su propio bucle.
        self.enterContext(patch.object(api, "_chat_photo_slots", asyncio.Semaphore(2)))
        self.http = TestClient(api.app, headers={"Authorization": "Bearer token-de-prueba"})
        self.addCleanup(self.http.close)

    def pedir(self, cliente="alfa", chat=CHAT_A, mensaje=None):
        return self.http.get(f"/api/whatsapp/web/chats/{quote(chat, safe='')}/media",
                             params={"client": cliente, "message_id": mensaje or msg(chat)})

    def error(self, respuesta, codigo, texto=""):
        self.assertEqual(respuesta.status_code, codigo, respuesta.text)
        self.assertIn(texto, respuesta.json()["detail"])

    def limites(self, **cambios):
        return patch.dict(config.WHATSAPP_CHAT_PHOTO, cambios)

    def test_entrega_los_bytes_con_su_tipo_real_y_sin_cache(self):
        for cliente, chat, datos, tipo in (("alfa", CHAT_A, JPEG, "image/jpeg"),
                                           ("alfa", CHAT_A2, WEBP, "image/webp"),
                                           ("beta", CHAT_B, PNG, "image/png")):
            r = self.pedir(cliente, chat)
            self.assertEqual((r.status_code, r.content), (200, datos))
            self.assertEqual(r.headers["content-type"], tipo)
            self.assertEqual(r.headers["cache-control"], "private, no-store")
            self.assertEqual(r.headers["x-content-type-options"], "nosniff")

    def test_no_entrega_la_foto_de_otro_chat(self):
        self.error(self.pedir(chat=CHAT_A, mensaje=msg(CHAT_A2)), 404, "ya no está disponible")
        # El puente recibió el chat de la ruta: es lo que le permite rechazarla.
        chat, query = self.alfa.pedidos[-1]
        self.assertEqual((chat, query["message_id"]), (CHAT_A, msg(CHAT_A2)))

    def test_no_entrega_la_foto_de_otro_cliente(self):
        self.error(self.pedir("alfa", CHAT_B), 404)
        self.assertEqual(self.beta.pedidos, [])
        self.error(self.pedir("desconocido", CHAT_A), 409)

    def test_puente_conectado_a_otro_numero_no_entrega_nada(self):
        self.alfa.cuenta = CUENTAS["beta"]
        self.error(self.pedir(), 409, "no corresponde")
        self.assertEqual(self.alfa.pedidos, [])

    def test_ids_invalidos_no_llegan_al_puente(self):
        for chat, mensaje in ((CHAT_A, "x"), (CHAT_A, msg(CHAT_A) + "&max_bytes=9 9"),
                              (CHAT_A, msg(CHAT_A, "A" * 300)), (CHAT_A, msg(CHAT_A) + "\n"),
                              ("sin-servidor", msg(CHAT_A))):
            self.error(self.pedir(chat=chat, mensaje=mensaje), 400, "inválido")
        self.error(self.http.get(f"/api/whatsapp/web/chats/{CHAT_A}/media?client=alfa"), 400)
        self.assertEqual(self.alfa.pedidos, [])

    def test_exige_sesion_y_rol_con_acceso_a_whatsapp(self):
        for rol, codigo in (("cco", 200), ("cro", 403), ("cto", 403), (None, 403)):
            self.identidad.return_value = {"role": rol}
            self.assertEqual(self.pedir().status_code, codigo, rol)
        self.identidad.return_value = {"role": "operador", "clients": ["alfa"]}
        self.assertEqual(self.pedir().status_code, 403)
        self.identidad.return_value = None
        self.assertEqual(self.pedir().status_code, 401)

    def test_contenido_que_no_es_foto_se_rechaza(self):
        for datos in (b"<svg xmlns='http://www.w3.org/2000/svg'><script/></svg>",
                      b"<!doctype html><script>1</script>", b"GIF89a....", b"%PDF-1.7", b"RIFF1234WAVE", b""):
            self.alfa.fotos[(CHAT_A, msg(CHAT_A))] = datos
            self.error(self.pedir(), 415, "no es una foto")

    def test_tope_de_tamano(self):
        with self.limites(max_bytes=len(JPEG)):
            self.assertEqual(self.pedir().status_code, 200)
        with self.limites(max_bytes=len(JPEG) - 1):
            self.error(self.pedir(), 413, "tamaño")
        query = self.alfa.pedidos[-1][1]
        self.assertEqual((query["max_bytes"], query["timeout_ms"]), (str(len(JPEG) - 1), "20000"))

    def test_errores_del_puente(self):
        for codigo, motivo, esperado in ((404, "x", 404), (413, "x", 413), (415, "x", 415), (400, "x", 400),
                                         (504, "x", 503), (502, "x", 503), (503, "x", 503),
                                         (404, "not found", 503)):   # puente sin esta ruta
            self.alfa.respuesta = (codigo, {"error": motivo})
            self.error(self.pedir(), esperado)

    def test_puente_sin_conexion(self):
        self.alfa.estado = "scan_qr"
        self.error(self.pedir(), 503, "no está conectado")
        with socket.socket() as libre:
            libre.bind(("127.0.0.1", 0))
            puertos = json.dumps({"alfa": libre.getsockname()[1]})
        with patch.dict(os.environ, {"WHATSAPP_WEB_CLIENT_PORTS": puertos}):
            self.error(self.pedir(), 503, "sin conexión")
        with patch("zero.whatsapp_web.bridge_request", side_effect=TimeoutError):
            self.error(self.pedir(), 503, "sin conexión")
        with patch("zero.whatsapp_web.bridge_request", side_effect=IncompleteRead(b"")):
            self.error(self.pedir(), 503, "sin conexión")

    def test_foto_cortada_a_medio_camino(self):
        self.alfa.cortar = True
        self.error(self.pedir(), 503)

    def test_limita_las_descargas_simultaneas_y_no_pierde_turnos(self):
        candado, activos, maximo = threading.Lock(), [0], [0]

        def antes():
            with candado:
                activos[0] += 1
                maximo[0] = max(maximo[0], activos[0])
            time.sleep(0.05)
            with candado:
                activos[0] -= 1

        self.alfa.antes = antes

        async def seis():
            # Un solo bucle de eventos, como en producción. ASGITransport no ejecuta el
            # arranque de la API: `with TestClient` levantaría puentes y workers reales.
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.api.app),
                                         base_url="http://test", timeout=10,
                                         headers={"Authorization": "Bearer token-de-prueba"}) as c:
                ruta = f"/api/whatsapp/web/chats/{quote(CHAT_A, safe='')}/media"
                params = {"client": "alfa", "message_id": msg(CHAT_A)}
                return await asyncio.gather(*(c.get(ruta, params=params) for _ in range(6)))

        self.assertEqual([r.status_code for r in asyncio.run(seis())], [200] * 6)
        self.assertEqual(maximo[0], 2)

    def test_sin_turno_disponible_pide_reintentar(self):
        with patch.object(self.api, "_chat_photo_slots", asyncio.Semaphore(0)), \
             self.limites(queue_wait_s=0.01):
            self.error(self.pedir(), 503, "intenta de nuevo")
        self.assertEqual(self.alfa.pedidos, [])


if __name__ == "__main__":
    unittest.main()
