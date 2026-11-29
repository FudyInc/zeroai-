"""Pedidos a Linear: demanda real (clientes distintos), envío manual y privacidad.

Nunca se llama a Linear real: se mockea `urllib.request.urlopen` o `zero.linear`.
"""
import io
import json
import os
import threading
import time
import unittest
import urllib.error
from unittest import mock

from fastapi import HTTPException

import api
from zero import linear
from zero.memory import SessionMemory, _gap_key

PEDIDO = "Quiero 40 m2 de pastelón para La Reina"
SECRETO = "lin_api_SECRETA123"
ISSUE = {"id": "iss-1", "identifier": "ZER-12", "url": "https://linear.app/zero/issue/ZER-12"}


def _memoria(tipo="pedido"):
    mem = SessionMemory(None)
    mem.register_client("losetaschile", "STARTER")
    mem.add_knowledge_gap("losetaschile", PEDIDO, "Hay que cotizar", chat_id="56911112222@c.us",
                          contacto="Maria Perez", lead_key="lead-maria", tipo=tipo)
    return mem, _gap_key(PEDIDO)


class DemandaReal(unittest.TestCase):
    def test_cuenta_clientes_distintos_no_mensajes(self):
        mem, clave = _memoria()
        mem.add_knowledge_gap("losetaschile", PEDIDO, chat_id="56911112222@c.us",
                              lead_key="lead-maria", tipo="pedido")
        mem.add_knowledge_gap("losetaschile", PEDIDO, chat_id="56933334444@c.us",
                              lead_key="lead-juan", tipo="pedido")
        h = mem.list_knowledge_gaps("losetaschile")[0]
        self.assertEqual((h["n_clientes"], h["veces"]), (2, 3))

    def test_sobrevive_a_resolver_y_atender(self):
        mem, clave = _memoria()
        mem.attend_knowledge_gap("losetaschile", clave)
        mem.add_knowledge_gap("losetaschile", PEDIDO, chat_id="c2", lead_key="lead-juan", tipo="pedido")
        mem.resolve_knowledge_gap("losetaschile", clave, "ok")
        h = mem.list_knowledge_gaps("losetaschile", incluir_resueltas=True)[0]
        self.assertEqual(h["n_clientes"], 2)

    def test_el_tope_recorta_la_lista_pero_el_contador_no_baja(self):
        mem, clave = _memoria()
        with mock.patch("zero.memory.GAP_MAX_CLIENTES_RECORDADOS", 2):
            for i in range(4):
                mem.add_knowledge_gap("losetaschile", PEDIDO, lead_key=f"otro{i}", tipo="pedido")
        item = mem.clients["losetaschile"]["knowledge_gaps"][clave]
        self.assertEqual(item["clientes"], ["otro2", "otro3"])
        self.assertEqual(item["n_clientes"], 5)

    def test_hueco_viejo_sin_clientes(self):
        mem, clave = _memoria()
        item = mem.clients["losetaschile"]["knowledge_gaps"][clave]
        item.pop("clientes")
        item.pop("n_clientes")
        self.assertEqual(mem.list_knowledge_gaps("losetaschile")[0]["n_clientes"], 1)
        mem.add_knowledge_gap("losetaschile", PEDIDO, lead_key="lead-juan", tipo="pedido")
        self.assertEqual(mem.list_knowledge_gaps("losetaschile")[0]["n_clientes"], 2)

    def test_mismo_cliente_con_y_sin_lead_key_cuenta_uno(self):
        mem, _ = _memoria()
        mem.add_knowledge_gap("losetaschile", PEDIDO, chat_id="56911112222@c.us", tipo="pedido")
        self.assertEqual(mem.list_knowledge_gaps("losetaschile")[0]["n_clientes"], 1)

    def test_orden_por_clientes_antes_que_mensajes(self):
        mem, _ = _memoria()
        for _ in range(5):                     # un solo cliente insistiendo
            mem.add_knowledge_gap("losetaschile", "Necesito flete a Maipú", chat_id="x",
                                  lead_key="uno", tipo="pedido")
        for k in ("a", "b"):
            mem.add_knowledge_gap("losetaschile", PEDIDO, lead_key=k, tipo="pedido")
        orden = [h["pregunta"] for h in mem.list_knowledge_gaps("losetaschile")]
        self.assertEqual(orden[0], PEDIDO)


class ClienteLinear(unittest.TestCase):
    def _resp(self, data):
        r = mock.MagicMock()
        r.__enter__.return_value.read.return_value = json.dumps(data).encode()
        return r

    def test_sin_key_no_llama(self):
        with mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch("urllib.request.urlopen") as uo:
            self.assertFalse(linear.configurado())
            with self.assertRaises(linear.LinearError):
                linear._gql("query { x }")
            uo.assert_not_called()

    def test_envia_key_sin_bearer(self):
        with mock.patch.dict(os.environ, {"LINEAR_API_KEY": SECRETO}, clear=True), \
                mock.patch("urllib.request.urlopen", return_value=self._resp({"data": {"a": 1}})) as uo:
            self.assertEqual(linear._gql("query { a }"), {"a": 1})
            self.assertEqual(uo.call_args[0][0].get_header("Authorization"), SECRETO)

    def test_errores_no_filtran_la_key(self):
        casos = [urllib.error.HTTPError("u", 401, "x", {}, io.BytesIO(SECRETO.encode())),
                 urllib.error.URLError(SECRETO)]
        for exc in casos:
            with mock.patch.dict(os.environ, {"LINEAR_API_KEY": SECRETO}, clear=True), \
                    mock.patch("urllib.request.urlopen", side_effect=exc):
                with self.assertRaises(linear.LinearError) as cm:
                    linear._gql("query { a }")
                self.assertNotIn(SECRETO, str(cm.exception))
        eco = self._resp({"errors": [{"message": f"bad {SECRETO}"}]})
        with mock.patch.dict(os.environ, {"LINEAR_API_KEY": SECRETO}, clear=True), \
                mock.patch("urllib.request.urlopen", return_value=eco):
            with self.assertRaises(linear.LinearError) as cm:
                linear._gql("query { a }")
            self.assertNotIn(SECRETO, str(cm.exception))

    def test_crear_sin_etiqueta_si_no_existe(self):
        with mock.patch.object(linear, "team_id", return_value="t1"), \
                mock.patch.object(linear, "label_id", return_value=None), \
                mock.patch.object(linear, "_gql", return_value={"issueCreate": {"success": True, "issue": ISSUE}}) as g:
            self.assertEqual(linear.crear_issue("t", "d"), ISSUE)
            self.assertNotIn("labelIds", g.call_args[0][1]["input"])


    def test_success_false_es_error(self):
        with mock.patch.object(linear, "team_id", return_value="t1"), \
                mock.patch.object(linear, "label_id", return_value=None), \
                mock.patch.object(linear, "_gql", return_value={"issueCreate": {"success": False, "issue": ISSUE}}):
            with self.assertRaises(linear.LinearError):
                linear.crear_issue("t", "d")

    def test_label_id_se_cachea_tambien_la_ausencia(self):
        linear._LABEL_ID_CACHE.clear()
        self.addCleanup(linear._LABEL_ID_CACHE.clear)
        with mock.patch.object(linear, "_gql", return_value={"issueLabels": {"nodes": []}}) as g:
            self.assertIsNone(linear.label_id("Feature"))
            self.assertIsNone(linear.label_id("Feature"))
        self.assertEqual(g.call_count, 1)


class Enmascarado(unittest.TestCase):
    def test_oculta_datos_personales(self):
        for dato in ("+56 9 1234 5678", "912345678", "juan@x.cl", "12.345.678-9", "(2) 2345-6789"):
            out = linear.enmascarar(f"escribir a {dato} por favor")
            self.assertNotIn(dato, out)
            self.assertIn("[dato oculto]", out)

    def test_no_toca_medidas_ni_precios(self):
        for txt in ("120 m2", "3x4", "$1.250.000", "$45.000", "45.000 CLP", "borde 50x50", "40 m2 para 2026"):
            self.assertEqual(linear.enmascarar(txt), txt)


class EndpointLinear(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"LINEAR_API_KEY": SECRETO}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.mem, self.clave = _memoria()
        mm = mock.patch.object(api, "make_memory", return_value=self.mem)
        mm.start()
        self.addCleanup(mm.stop)

    def _enviar(self, clave=None):
        return api.whatsapp_attention_linear(api.AttentionLinear(clave=clave or self.clave),
                                             client="losetaschile")

    def _error(self, clave=None):
        with self.assertRaises(HTTPException) as cm:
            self._enviar(clave)
        return cm.exception

    def test_503_sin_key(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            e = self._error()
        self.assertEqual(e.status_code, 503)
        self.assertIn("LINEAR_API_KEY", e.detail)

    def test_404_y_409(self):
        self.assertEqual(self._error("no-existe").status_code, 404)
        self.mem.add_knowledge_gap("losetaschile", "¿Hacen boleta?", tipo="pregunta", lead_key="z")
        self.assertEqual(self._error(_gap_key("¿Hacen boleta?")).status_code, 409)

    def test_crea_guarda_y_registra(self):
        with mock.patch.object(linear, "crear_issue", return_value=ISSUE) as c:
            r = self._enviar()
        self.assertEqual((r["accion"], r["identifier"]), ("creado", "ZER-12"))
        h = self.mem.clients["losetaschile"]["knowledge_gaps"][self.clave]
        self.assertEqual((h["linear_id"], h["linear_identifier"], h["linear_url"]),
                         ("iss-1", "ZER-12", ISSUE["url"]))
        self.assertTrue(h["linear_enviado"])
        self.assertTrue(c.call_args[0][0].startswith("[Pooledge] "))
        log = [a for a in self.mem.actions if a["action"] == "linear_issue"]
        self.assertEqual((log[0]["identifier"], log[0]["accion"]), ("ZER-12", "creado"))

    def test_segunda_vez_actualiza_y_no_duplica(self):
        with mock.patch.object(linear, "crear_issue", return_value=ISSUE):
            self._enviar()
        self.mem.add_knowledge_gap("losetaschile", PEDIDO, lead_key="otro", tipo="pedido")
        with mock.patch.object(linear, "crear_issue") as c, \
                mock.patch.object(linear, "actualizar_issue", return_value=ISSUE) as a:
            r = self._enviar()
        c.assert_not_called()
        self.assertEqual(r["accion"], "actualizado")
        self.assertEqual(a.call_args[0][0], "iss-1")
        self.assertIn("distintos que lo pidieron: 2", a.call_args[0][1])

    def test_privacidad_en_titulo_y_descripcion(self):
        with mock.patch.object(linear, "crear_issue", return_value=ISSUE) as c:
            self._enviar()
        enviado = " ".join(c.call_args[0])
        for dato in ("56911112222", "c.us", "lead-maria", "Maria Perez"):
            self.assertNotIn(dato, enviado)
        self.assertIn("distintos que lo pidieron: 1", enviado)

    def test_privacidad_enmascara_pedido_y_motivo(self):
        self.mem.add_knowledge_gap("losetaschile", "Cotizar 50 m2, llamar al 912345678",
                                   "Pidió escribir a juan@x.cl", lead_key="q", tipo="pedido")
        with mock.patch.object(linear, "crear_issue", return_value=ISSUE) as c:
            self._enviar(_gap_key("Cotizar 50 m2, llamar al 912345678"))
        enviado = " ".join(c.call_args[0])
        self.assertNotIn("912345678", enviado)
        self.assertNotIn("juan@x.cl", enviado)
        self.assertIn("50 m2", enviado)

    def test_dos_envios_concurrentes_crean_una_sola_vez(self):
        def lento(*a):
            time.sleep(0.2)
            return ISSUE
        resultados = []
        with mock.patch.object(linear, "crear_issue", side_effect=lento) as c, \
                mock.patch.object(linear, "actualizar_issue", return_value=ISSUE) as a:
            hilos = [threading.Thread(target=lambda: resultados.append(self._enviar()["accion"]))
                     for _ in range(2)]
            for h in hilos:
                h.start()
            for h in hilos:
                h.join()
        self.assertEqual(c.call_count, 1)
        self.assertEqual(a.call_count, 1)
        self.assertEqual(sorted(resultados), ["actualizado", "creado"])

    def test_recarga_sin_cache_antes_de_escribir(self):
        with mock.patch.object(linear, "crear_issue", return_value=ISSUE):
            self._enviar()
        self.assertEqual(api.make_memory.call_args.kwargs, {"fresh": True})

    def test_caso_desaparecido_no_pierde_el_issue(self):
        def borra(*a):
            self.mem.clients["losetaschile"]["knowledge_gaps"].pop(self.clave)
            return ISSUE
        with mock.patch.object(linear, "crear_issue", side_effect=borra), \
                self.assertLogs(level="WARNING"):
            r = self._enviar()
        self.assertEqual((r["ok"], r["huerfano"], r["identifier"], r["url"]), (True, True, "ZER-12", ISSUE["url"]))
        self.assertTrue(any(a["action"] == "linear_issue" and a["identifier"] == "ZER-12"
                            for a in self.mem.actions))

    def test_502_ante_error_de_linear(self):
        with mock.patch.object(linear, "crear_issue", side_effect=linear.LinearError("Linear HTTP 500")):
            e = self._error()
        self.assertEqual((e.status_code, e.detail), (502, "Linear HTTP 500"))
        self.assertNotIn("linear_id", self.mem.clients["losetaschile"]["knowledge_gaps"][self.clave])

    def test_listado_expone_linear_y_n_clientes(self):
        r = api.whatsapp_attention(client="losetaschile")
        self.assertTrue(r["linear"])
        self.assertEqual(r["items"][0]["n_clientes"], 1)


if __name__ == "__main__":
    unittest.main()
