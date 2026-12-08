"""Presupuestos genéricos (PR 3): el dueño aprueba en el grupo y el presupuesto final le
llega al cliente. Sin red: el puente (`bridge_request`) y el grupo (`send_group_text`) van
parcheados. PoolEdge («losetaschile») sigue por su lector propio.
"""
import unittest
from pathlib import Path
from unittest import mock

from zero import config, onboarding, presupuestos
from zero.client_data import client_data
from zero.crm import CRM
from zero.memory import SessionMemory

CATALOGO = Path(__file__).parent / "fixtures" / "ensayo" / "catalogo.csv"
CID, PHONE, BOT, CHAT, GROUP = "ferreteria", "56900000007", "56911111111", "56900000007@c.us", "555777@g.us"
DRAFT_ID = "true_555777@g.us_AAA111_56911111111@c.us"
PAGO = """

## Respuestas fijas
### medios de pago
Aceptamos transferencia.

Datos para la transferencia:
Nombre: Ferretería Prueba SpA
RUT: 76.111.111-1
Banco: Banco Prueba
Cuenta Corriente: 123456
Correo: pagos@example.com
"""


def _memoria(banco=True, **reglas):
    memory = SessionMemory(None)
    memory.register_client(CID, "STARTER")
    rows, errors = onboarding.validate("catalogo", onboarding.read_table("catalogo.csv",
                                                                         CATALOGO.read_bytes()))
    assert rows and not errors, errors
    onboarding.apply_rows(memory, CID, "catalogo", rows, "test")
    if banco:
        memory.set_client_knowledge(CID, client_data(memory, CID).knowledge() + PAGO)
    # tests/__init__.py apaga el envío automático para toda la suite: aquí se fija explícito.
    memory.clients[CID]["reglas"] = {"presupuestos_activos": True,
                                     "auto_envio_presupuesto_revisado": True, **reglas}
    return memory


class Puente:
    """El puente simulado: cuenta lo que llega al cliente y al grupo."""

    def __init__(self, falla_cliente=False):
        self.cliente, self.grupo, self.falla = [], [], falla_cliente

    def bridge(self, path, payload=None, client_id=None, **_):
        if path == "/status":
            return {"state": "ready", "account": BOT}
        if path == "/send":
            if self.falla:
                raise RuntimeError("puente caído")
            self.cliente.append(payload["text"])
            return {"id": f"c{len(self.cliente)}", "ack": 0}
        raise AssertionError(path)

    def group(self, client_id, to_phone_id, group_id, text):
        self.grupo.append(text)
        return {"id": f"g{len(self.grupo)}", "ack": 0}


class AprobacionTest(unittest.TestCase):
    def preparar(self, pedido="quiero 3 martillos de carpintero 16 oz, retiro", banco=True, **reglas):
        self.memory = _memoria(banco=banco, **reglas)
        self.crm = CRM(None)
        self.lead = self.crm.upsert(CID, {"phone": PHONE, "source": "test"})["key"]
        self.memory.add_turn(CID, self.lead, "lead", pedido)
        data = client_data(self.memory, CID)
        self.p = presupuestos.desde_mensaje(data, pedido)
        self.assertIsNotNone(self.p)
        texto = presupuestos.formatear_borrador(self.p, empresa="Ferretería", cliente="Ana",
                                                telefono=PHONE)
        presupuestos.guardar_borrador(self.memory, CID, DRAFT_ID, {
            "lead": self.lead, "name": "Ana", "phone": PHONE, "chat_id": CHAT,
            "presupuesto": self.p, "issued": "2026-12-08", "text": texto})
        self.memory.add_turn(CID, self.lead, "agent", config.PRESUPUESTO_ACUSE_CLIENTE)
        self.puente = Puente()

    def borrador(self):
        return self.memory.clients[CID][presupuestos.BUCKET][DRAFT_ID]

    def responder(self, texto, citado=True, falla=False):
        self.puente.falla = falla
        msg = {"kind": "review_group", "client": CID, "id": "m1", "chat_id": GROUP, "text": texto,
               "to_phone_id": BOT, "quoted_id": DRAFT_ID if citado else "", "quoted_text": ""}
        with mock.patch("zero.whatsapp_web.bridge_request", side_effect=self.puente.bridge), \
                mock.patch("zero.whatsapp_web.send_group_text", side_effect=self.puente.group):
            return presupuestos.handle_review_message(self.memory, msg, self.crm)

    # --- casos del brief ---------------------------------------------------------

    def test_ok_completo_envia_una_vez_con_pago_y_registra(self):
        self.preparar()
        out = self.responder("ok")
        self.assertEqual(out["accion"], "enviado")
        enviado = "\n\n".join(self.puente.cliente)
        self.assertIn("3 × Martillo de carpintero 16 oz · $8.990 c/u = $26.970", enviado)
        self.assertIn("*Total: $26.970*", enviado)
        self.assertIn("retiro en el local", enviado)
        self.assertIn("Banco: Banco Prueba", enviado)
        self.assertNotIn("abono", enviado.lower())        # abono_clp neutro = 0
        self.assertEqual(self.borrador()["status"], "sent")
        self.assertTrue(any(a["action"] == "presupuesto_enviado" for a in self.memory.actions))
        self.assertTrue(self.puente.grupo[-1].startswith("✅ Enviado al cliente +56900000007"))
        historia = self.crm.leads[next(iter(self.crm.leads))]["history"]
        self.assertTrue(any(h["event"] == "quote_sent" for h in historia))
        turnos = [t["text"] for t in self.memory.get_conversation(CID, self.lead) if t["role"] == "agent"]
        self.assertTrue(any("*Total: $26.970*" in t for t in turnos))

    def test_doble_ok_no_envia_dos_veces(self):
        self.preparar()
        self.responder("ok")
        n = len(self.puente.cliente)
        out = self.responder("ok")
        self.assertEqual(out["accion"], "ya_enviado")
        self.assertEqual(len(self.puente.cliente), n)
        self.assertEqual(self.puente.grupo[-1], config.PRESUPUESTO_GRUPO_YA_ENVIADO)

    def test_ok_con_faltantes_responde_que_falta_y_no_envia(self):
        self.preparar("quiero 3 martillos de carpintero 16 oz")       # sin retiro ni despacho
        out = self.responder("ok")
        self.assertEqual(out["accion"], "falta")
        self.assertEqual(self.puente.cliente, [])
        self.assertTrue(self.puente.grupo[-1].startswith("Falta: retiro o despacho"))
        self.assertEqual(self.borrador()["status"], "pending")

    def test_despacho_por_confirmar_pide_el_monto(self):
        self.preparar("quiero 3 martillos de carpintero 16 oz con despacho a Maipú")
        self.responder("ok")
        self.assertEqual(self.puente.cliente, [])
        self.assertTrue(self.puente.grupo[-1].startswith("Falta: el monto del despacho"))

    def test_despacho_x_lo_fija_y_el_ok_envia_con_el_total(self):
        self.preparar("quiero 3 martillos de carpintero 16 oz con despacho a Maipú")
        out = self.responder("Despacho $5.000")
        self.assertEqual(out["accion"], "anotado")
        self.assertEqual(self.puente.cliente, [])
        self.assertIn("Total: $31.970", self.puente.grupo[-1])
        # El dueño cita la respuesta «Anotado»: lleva al mismo borrador.
        msg_id = f"g{len(self.puente.grupo)}"
        self.puente.falla = False
        with mock.patch("zero.whatsapp_web.bridge_request", side_effect=self.puente.bridge), \
                mock.patch("zero.whatsapp_web.send_group_text", side_effect=self.puente.group):
            out = presupuestos.handle_review_message(self.memory, {
                "client": CID, "chat_id": GROUP, "text": "ok", "to_phone_id": BOT,
                "quoted_id": msg_id, "quoted_text": ""}, self.crm)
        self.assertEqual(out["accion"], "enviado")
        enviado = "\n\n".join(self.puente.cliente)
        self.assertIn("Despacho a Maipú: $5.000", enviado)
        self.assertIn("*Total: $31.970*", enviado)

    def test_despacho_y_ok_en_el_mismo_mensaje(self):
        self.preparar("quiero 3 martillos de carpintero 16 oz con despacho a Maipú")
        self.assertEqual(self.responder("Despacho $5.000, ok")["accion"], "enviado")

    def test_retiro_cambia_el_despacho(self):
        self.preparar("quiero 3 martillos de carpintero 16 oz con despacho a Maipú")
        self.responder("Retiro\nok")
        enviado = "\n\n".join(self.puente.cliente)
        self.assertIn("retiro en el local", enviado)
        self.assertNotIn("Maipú", enviado)
        self.assertIn("*Total: $26.970*", enviado)

    def test_fecha_va_al_cliente_tal_cual(self):
        self.preparar()
        self.responder("Fecha: Viernes 12/12\nok")
        self.assertIn("Fecha de entrega: Viernes 12/12", "\n".join(self.puente.cliente))

    def test_correccion_de_cantidad_no_se_aplica_y_se_avisa(self):
        self.preparar()
        out = self.responder("Quitar 1 martillo, ok")
        self.assertEqual(out["accion"], "no_entendido")
        self.assertEqual(self.puente.cliente, [])
        self.assertIn("No entendí", self.puente.grupo[-1])

    def test_cliente_escribio_despues_pide_segundo_ok(self):
        self.preparar()
        self.memory.add_turn(CID, self.lead, "lead", "mejor que sean 4")
        out = self.responder("ok")
        self.assertEqual(out["accion"], "cliente_escribio")
        self.assertEqual(self.puente.cliente, [])
        self.assertIn("mejor que sean 4", self.puente.grupo[-1])
        self.assertEqual(self.responder("ok")["accion"], "enviado")
        self.assertTrue(self.puente.cliente)

    def test_sin_datos_de_pago_envia_el_presupuesto_y_avisa_al_dueno(self):
        self.preparar(banco=False, abono_clp=10000)
        out = self.responder("ok")
        self.assertEqual(out["accion"], "enviado")
        enviado = "\n\n".join(self.puente.cliente)
        self.assertIn("*Total: $26.970*", enviado)
        self.assertNotIn("Banco", enviado)
        self.assertNotIn("abono", enviado.lower())
        self.assertTrue(self.puente.grupo[-1].startswith("Falta en la ficha: datos de transferencia"))
        self.assertIn("ni el abono de $10.000", self.puente.grupo[-1])

    def test_abono_con_saldo(self):
        self.preparar(abono_clp=10000)
        self.responder("ok")
        enviado = "\n\n".join(self.puente.cliente)
        self.assertIn("abono de $10.000", enviado)
        self.assertIn("(saldo: $16.970)", enviado)

    def test_abono_mayor_que_el_total_no_cuadra(self):
        self.preparar(abono_clp=50000)
        out = self.responder("ok")
        self.assertEqual(out["accion"], "no_cuadra")
        self.assertEqual(self.puente.cliente, [])

    def test_precio_cambiado_en_el_catalogo_no_se_envia(self):
        self.preparar()
        pricing = self.memory.clients[CID]["pricing"]
        for item in pricing["items"]:
            if item["name"] == "Martillo de carpintero 16 oz":
                item["unit_price"] = 9990
        out = self.responder("ok")
        self.assertEqual(out["accion"], "no_cuadra")
        self.assertEqual(self.puente.cliente, [])

    def test_fallo_del_puente_no_se_reintenta(self):
        self.preparar()
        out = self.responder("ok", falla=True)
        self.assertEqual(out["accion"], "fallo")
        self.assertEqual(self.borrador()["status"], "send_failed")
        self.assertIn("No se pudo enviar", self.puente.grupo[0])
        self.assertEqual(self.responder("ok")["accion"], "incierto")
        self.assertEqual(self.puente.cliente, [])

    def test_envio_automatico_apagado_deja_el_texto_en_el_grupo(self):
        self.preparar(auto_envio_presupuesto_revisado=False)
        self.assertEqual(self.responder("ok")["accion"], "manual")
        self.assertEqual(self.puente.cliente, [])
        self.assertTrue(any("*Total: $26.970*" in t for t in self.puente.grupo))

    def test_ok_sin_citar_nunca_envia(self):
        # Revisor 08-12: un «ok» suelto puede ser para otra conversación del grupo.
        self.preparar()
        self.assertEqual(self.responder("ok", citado=False)["accion"], "anotado")
        self.assertEqual(self.puente.cliente, [])
        self.assertEqual(self.responder("ok")["accion"], "enviado")   # citando, sí envía

    def test_despacho_absurdo_no_se_aplica(self):
        self.preparar()
        out = self.responder("Despacho $5.000.000")
        self.assertEqual(out["accion"], "no_entendido")
        self.assertEqual(self.puente.cliente, [])

    def test_otro_escritor_ya_lo_marco_enviando_no_reenvia(self):
        # Si al recargar el borrador ya no está pendiente (otro proceso lo tomó), no envía.
        self.preparar()
        real = self.memory.reload if hasattr(self.memory, "reload") else None
        def recarga():
            for b in (self.memory.clients[CID].get(presupuestos.BUCKET) or {}).values():
                b["status"] = "sending"
        self.memory.reload = recarga
        try:
            self.assertEqual(self.responder("ok")["accion"], "incierto")
        finally:
            if real:
                self.memory.reload = real
        self.assertEqual(self.puente.cliente, [])

    def test_sin_citar_con_dos_pendientes_pide_citar(self):
        self.preparar()
        presupuestos.guardar_borrador(self.memory, CID, "true_555777@g.us_BBB_1", {
            "lead": "otro", "name": "B", "phone": "56900000008", "chat_id": "56900000008@c.us",
            "presupuesto": self.p, "issued": "2026-12-08", "text": "otro"})
        out = self.responder("ok", citado=False)
        self.assertEqual(out["accion"], "varios")
        self.assertEqual(self.puente.cliente, [])

    # --- hallazgos del revisor -------------------------------------------------------

    def test_cita_a_un_mensaje_desconocido_no_aprueba_el_pendiente(self):
        self.preparar()
        msg = {"client": CID, "chat_id": GROUP, "text": "ok", "to_phone_id": BOT,
               "quoted_id": "true_555777@g.us_ZZZ_1", "quoted_text": "una nota de un colega"}
        with mock.patch("zero.whatsapp_web.bridge_request", side_effect=self.puente.bridge), \
                mock.patch("zero.whatsapp_web.send_group_text", side_effect=self.puente.group):
            out = presupuestos.handle_review_message(self.memory, msg, self.crm)
        self.assertFalse(out["presupuesto"])
        self.assertEqual((self.puente.cliente, self.puente.grupo), ([], []))

    def test_sin_citar_si_o_pulgar_no_envian(self):
        self.preparar()
        for texto in ("si", "👍", "dale"):
            self.assertFalse(self.responder(texto, citado=False)["presupuesto"])
        self.assertEqual(self.puente.cliente, [])

    def test_comuna_desconocida_no_llega_al_cliente(self):
        self.preparar("quiero 3 martillos de carpintero 16 oz con despacho a Maipú")
        out = self.responder("Despacho $5.000 para mañana, ok")
        self.assertEqual(out["accion"], "no_entendido")
        self.assertEqual(self.puente.cliente, [])
        self.assertIn("«Mañana»", self.puente.grupo[-1])

    def test_comuna_de_la_tabla_se_acepta_con_su_nombre(self):
        self.preparar("quiero 3 martillos de carpintero 16 oz con despacho", despacho_por_comuna={"Ñuñoa": 3990})
        self.responder("despacho $4.500 a nunoa, ok")
        self.assertIn("Despacho a Ñuñoa: $4.500", "\n".join(self.puente.cliente))

    def test_fecha_que_arrastra_un_ok_se_pide_reescrita(self):
        self.preparar()
        self.assertEqual(self.responder("Fecha 12/12 y ok")["accion"], "no_entendido")
        self.assertEqual(self.puente.cliente, [])

    def test_borrador_nuevo_del_mismo_cliente_reemplaza_al_anterior(self):
        self.preparar()
        presupuestos.guardar_borrador(self.memory, CID, "true_555777@g.us_CCC_1", {
            "lead": self.lead, "name": "Ana", "phone": PHONE, "chat_id": CHAT,
            "presupuesto": self.p, "issued": "2026-12-08", "text": "borrador nuevo"})
        self.assertEqual(self.borrador()["status"], "superseded")
        self.assertEqual(self.responder("ok")["accion"], "hay_nuevo")
        self.assertEqual(self.puente.cliente, [])

    def test_dueno_escribio_a_mano_en_el_chat_pide_segundo_ok(self):
        self.preparar()
        self.memory.add_turn(CID, self.lead, "agent", "Hola Ana, te llamo en un rato")
        self.assertEqual(self.responder("ok")["accion"], "cliente_escribio")
        self.assertEqual(self.puente.cliente, [])

    def test_chat_invalido_no_marca_fallo_ni_toca_el_puente(self):
        self.preparar()
        self.borrador()["chat_id"] = ""
        self.assertEqual(self.responder("ok")["accion"], "chat_invalido")
        self.assertEqual(self.borrador()["status"], "pending")
        self.assertEqual(self.puente.cliente, [])

    def test_las_respuestas_de_zero_en_el_grupo_no_se_leen_como_del_dueno(self):
        from zero.whatsapp_web import _AGENT_POSTS
        self.preparar(banco=False, abono_clp=10000)
        self.responder("Despacho $5.000")
        self.responder("ok")
        self.responder("ok")
        self.assertTrue(self.puente.grupo)
        for texto in self.puente.grupo:
            self.assertTrue(texto.startswith(_AGENT_POSTS), texto)

    def test_charla_del_grupo_sin_citar_es_silencio(self):
        self.preparar()
        out = self.responder("buena, gracias", citado=False)
        self.assertFalse(out["presupuesto"])
        self.assertEqual(self.puente.grupo, [])


class EnrutamientoTest(unittest.TestCase):
    """api.py: PoolEdge sigue por losetas_review; un genérico pasa primero por el módulo."""

    def setUp(self):
        import api
        self.api = api
        self.memory = SessionMemory(None)

    def test_pooledge_no_pasa_por_el_generico(self):
        with mock.patch("zero.presupuestos.handle_review_message") as generico, \
                mock.patch("zero.losetas_review.handle_review_message",
                           return_value={"matched": True}) as losetas:
            self.api._process_review_group_message(self.memory, {"client": "losetaschile", "text": "ok"})
        generico.assert_not_called()
        losetas.assert_called_once()

    def test_generico_sin_borrador_cae_al_lector_de_siempre(self):
        with mock.patch("zero.losetas_review.handle_review_message",
                        return_value={"matched": True}) as losetas:
            self.api._process_review_group_message(self.memory, {"client": CID, "text": "hola"})
        losetas.assert_called_once()

    def test_generico_con_borrador_no_llega_a_losetas(self):
        with mock.patch("zero.presupuestos.handle_review_message",
                        return_value={"presupuesto": True}) as generico, \
                mock.patch("zero.losetas_review.handle_review_message") as losetas:
            self.api._process_review_group_message(self.memory, {"client": CID, "text": "ok"})
        generico.assert_called_once()
        losetas.assert_not_called()


class LecturaTest(unittest.TestCase):
    def test_ordenes(self):
        leer = presupuestos._leer_dueno
        self.assertTrue(leer("Ok!")["ok"])
        self.assertEqual(leer("despacho $4.990 a Maipú")["despacho"], 4990)
        self.assertEqual(leer("despacho $4.990 a Maipú")["comuna"], "Maipú")
        self.assertEqual(leer("Despacho gratis")["despacho"], 0)
        self.assertTrue(leer("Retiro en tienda")["retiro"])
        self.assertEqual(leer("Fecha de entrega: lunes 15")["fecha"], "lunes 15")
        self.assertEqual(leer("despacho 25 km")["no_entendido"], ["despacho 25 km"])
        self.assertFalse(leer("hola equipo")["reconocido"])


if __name__ == "__main__":
    unittest.main()
