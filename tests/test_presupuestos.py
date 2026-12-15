"""Presupuestos genéricos (PR 2): cálculo desde el catálogo y borrador al grupo del dueño.

Sin red: el envío al grupo (`send_group_text`) y al cliente (`_deliver`) van parcheados.
Las reglas nuevas se leen por nombre; mientras el PR 1 no las registre, se parchean aquí.
"""
import os
import unittest
from pathlib import Path
from unittest import mock

from zero import config, onboarding, presupuestos
from zero.agents import build_agents
from zero.client_data import MemoryClientData, client_data
from zero.crm import CRM
from zero.memory import SessionMemory
from zero.orchestrator import Zero
from zero.whatsapp_web import parse_review_group_message

CATALOGO = Path(__file__).parent / "fixtures" / "ensayo" / "catalogo.csv"
CID, PHONE, BOT, CHAT, GROUP = "ferreteria", "56900000007", "56911111111", "56900000007@c.us", "555777@g.us"
ENV = {"FERRETERIA_REVIEW_GROUP_ID": GROUP}
# Reglas neutras del contrato: cada test sobrescribe solo lo que prueba.
NEUTRAS = {"presupuestos_activos": True, "precios_con_iva": True, "despacho_por_comuna": {},
           "despacho_gratis_desde_clp": 0, "compra_minima_clp": 0, "abono_clp": 0}


def reglas(**over):
    """Parchea `regla()` con los valores del contrato (+ `over`); el resto, lo de config."""
    valores = {**NEUTRAS, **over}
    original = MemoryClientData.regla

    def regla(self, nombre):
        return valores[nombre] if nombre in valores else original(self, nombre)
    return mock.patch.object(MemoryClientData, "regla", regla)


def _memoria(stock=True):
    memory = SessionMemory(None)
    memory.register_client(CID, "STARTER")
    content = CATALOGO.read_bytes()
    if not stock:
        content = b"\n".join(line.rsplit(b",", 1)[0] + b"," for line in content.splitlines())
    rows, errors = onboarding.validate("catalogo", onboarding.read_table("catalogo.csv", content))
    assert rows and not errors, errors
    onboarding.apply_rows(memory, CID, "catalogo", rows, "test")
    return memory


def _zero(memory=None, quote_mode="automatic"):
    memory = memory or _memoria()
    memory.set_client_agent_profile(CID, {"whatsapp_number": BOT, "response_mode": "automatic",
                                          "quote_mode": quote_mode})
    crm = CRM(None)
    crm.upsert(CID, {"phone": PHONE, "source": "test"})
    zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
    zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "t"})
    return zero


def presupuesto(msg, memory=None, history=None, **over):
    with reglas(**over):
        return presupuestos.desde_mensaje(client_data(memory or _memoria(), CID), msg, history=history)


class CalculoTest(unittest.TestCase):
    def test_precios_con_iva_no_suma_iva(self):
        p = presupuesto("quiero 3 martillos de carpintero 16 oz, retiro")
        self.assertEqual(p["lineas"][0]["unit_price"], 8990)
        self.assertEqual((p["subtotal"], p["iva"], p["total_productos"], p["total"]),
                         (26970, 0, 26970, 26970))
        self.assertTrue(p["precios_con_iva"])

    def test_precios_sin_iva_suma_el_iva_del_catalogo(self):
        p = presupuesto("quiero 1 martillo de carpintero 16 oz, retiro", precios_con_iva=False)
        self.assertEqual((p["subtotal"], p["iva"], p["total_productos"]), (8990, 1708, 10698))
        texto = presupuestos.formatear_borrador(p, empresa="F", cliente="Ana", telefono="569")
        self.assertIn("+ IVA 19% $1.708 = $10.698", texto)

    def test_despacho_por_comuna_de_la_tabla_sin_tildes_ni_mayusculas(self):
        p = presupuesto("2 alicates universal 8 pulgadas con despacho a maipu",
                        despacho_por_comuna={"Maipú": 4990, "Ñuñoa": 3990})
        self.assertEqual(p["despacho"], {"estado": "tabla", "clp": 4990, "comuna": "Maipú"})
        self.assertEqual(p["total"], 2 * 5990 + 4990)

    def test_comuna_fuera_de_tabla_queda_por_confirmar_nunca_un_monto_parecido(self):
        p = presupuesto("2 alicates universal 8 pulgadas, despacho a Ñuñoa por favor",
                        despacho_por_comuna={"Maipú": 4990})
        self.assertEqual(p["despacho"]["estado"], "por_confirmar")
        self.assertEqual(p["despacho"]["comuna"], "Ñuñoa")
        self.assertIsNone(p["total"])
        self.assertIn("despacho", p["faltan"])
        texto = presupuestos.formatear_borrador(p, empresa="F", cliente="", telefono="")
        self.assertIn("Despacho a Ñuñoa: por confirmar", texto)
        self.assertIn("+ despacho por confirmar", texto)

    def test_sin_tabla_el_despacho_queda_por_confirmar(self):
        p = presupuesto("2 alicates universal 8 pulgadas con despacho a Maipú")
        self.assertEqual(p["despacho"]["estado"], "por_confirmar")

    def test_despacho_gratis_desde_el_umbral(self):
        over = {"despacho_por_comuna": {"Maipú": 4990}, "despacho_gratis_desde_clp": 50000}
        gratis = presupuesto("2 taladros percutor 650 W, despacho a Maipú", **over)
        self.assertEqual((gratis["despacho"]["estado"], gratis["total"]), ("gratis", 79980))
        bajo = presupuesto("1 taladro percutor 650 W, despacho a Maipú", **over)
        self.assertEqual((bajo["despacho"]["estado"], bajo["total"]), ("tabla", 39990 + 4990))

    def test_retiro_y_entrega_sin_dato(self):
        self.assertEqual(presupuesto("2 TAL-001, lo paso a buscar")["despacho"]["estado"], "retiro")
        p = presupuesto("2 TAL-001")
        self.assertEqual(p["despacho"]["estado"], "sin_dato")
        self.assertIn("entrega", p["faltan"])

    def test_la_entrega_se_lee_tambien_del_historial_del_cliente(self):
        historia = [{"role": "lead", "text": "hola, necesito despacho a Maipú"},
                    {"role": "agent", "text": "¿Qué productos necesita?"}]
        p = presupuesto("2 TAL-001", history=historia, despacho_por_comuna={"Maipú": 4990})
        self.assertEqual(p["despacho"]["estado"], "tabla")

    def test_compra_minima(self):
        p = presupuesto("1 cinta métrica 5 m, retiro", compra_minima_clp=20000)
        self.assertTrue(p["bajo_minimo"])
        self.assertIn("minimo", p["faltan"])
        texto = presupuestos.formatear_borrador(p, empresa="F", cliente="Ana", telefono="569")
        self.assertIn("Compra mínima $20.000", texto)
        self.assertFalse(presupuesto("1 cinta métrica 5 m, retiro")["bajo_minimo"])

    def test_abono(self):
        p = presupuesto("1 taladro percutor 650 W, retiro", abono_clp=10000)
        self.assertEqual(p["abono_clp"], 10000)
        texto = presupuestos.formatear_borrador(p, empresa="F", cliente="Ana", telefono="569")
        self.assertIn("Total: $39.990 · Abono: $10.000", texto)
        sin = presupuesto("1 taladro percutor 650 W, retiro")
        self.assertNotIn("Abono", presupuestos.formatear_borrador(sin, empresa="F", cliente="", telefono=""))

    def test_sin_stock_y_stock_insuficiente_se_marcan_para_el_dueno(self):
        p = presupuesto("1 serrucho 20 pulgadas y 10 llaves inglesa 10 pulgadas, retiro")
        estados = {l["name"]: l["stock_estado"] for l in p["lineas"]}
        self.assertEqual(estados, {"Serrucho 20 pulgadas": "agotado",
                                   "Llave inglesa 10 pulgadas": "insuficiente"})
        self.assertIn("stock", p["faltan"])
        texto = presupuestos.formatear_borrador(p, empresa="F", cliente="Ana", telefono="569")
        self.assertIn("⚠️ Stock: 0", texto)
        self.assertIn("⚠️ Stock: 9 (pidió 10)", texto)

    def test_stock_ausente_se_marca_por_confirmar(self):
        p = presupuesto("1 taladro percutor 650 W, retiro", memory=_memoria(stock=False))
        self.assertEqual(p["lineas"][0]["stock_estado"], "sin_dato")
        self.assertIn("stock", p["faltan"])

    def test_stock_suficiente_no_marca(self):
        p = presupuesto("2 taladros percutor 650 W, retiro")
        self.assertEqual(p["lineas"][0]["stock_estado"], "ok")
        self.assertEqual(p["faltan"], [])

    def test_lo_que_no_esta_en_el_catalogo_va_a_unmatched_nunca_como_linea(self):
        p = presupuesto("quiero 2 taladros percutor 650 W y una motosierra, retiro")
        self.assertEqual([l["name"] for l in p["lineas"]], ["Taladro percutor 650 W"])
        self.assertEqual(p["unmatched"], ["motosierra"])
        self.assertIn("no_encontrado", p["faltan"])
        texto = presupuestos.formatear_borrador(p, empresa="F", cliente="Ana", telefono="569")
        self.assertIn("No se identificó en el catálogo: «motosierra»", texto)

    def test_nada_del_catalogo_no_es_presupuesto(self):
        self.assertIsNone(presupuesto("quiero 2 motosierras"))
        self.assertIsNone(presupuesto("hola, ¿tienen martillos?"))   # mención suelta, ambigua


class RevisorTest(unittest.TestCase):
    """Hallazgos del revisor: ninguno puede dar un total firme equivocado."""
    T = {"Maipú": 4990}

    def test_negacion_y_ambiguedad_de_entrega(self):
        p = presupuesto("2 TAL-001, no retiro, mejor despacho a Maipu", despacho_por_comuna=self.T)
        self.assertEqual(p["despacho"]["estado"], "tabla")
        self.assertEqual(presupuesto("2 TAL-001, retiro en tienda o despachan?")["despacho"]["estado"],
                         "sin_dato")
        self.assertEqual(presupuesto("2 TAL-001, no quiero despacho")["despacho"]["estado"], "sin_dato")

    def test_entrega_del_historial_se_marca_y_no_cruza_pedidos(self):
        historia = [{"role": "lead", "text": "despacho a Maipú"}]
        p = presupuesto("2 TAL-001", history=historia, despacho_por_comuna=self.T)
        self.assertIn("entrega_historial", p["faltan"])
        viejo = historia + [{"role": "agent", "text": config.PRESUPUESTO_ACUSE_CLIENTE}]
        self.assertEqual(presupuesto("2 TAL-001", history=viejo, despacho_por_comuna=self.T)
                         ["despacho"]["estado"], "sin_dato")

    def test_gratis_no_aplica_fuera_de_la_tabla(self):
        p = presupuesto("2 TAL-001, despacho a Rancagua", despacho_por_comuna=self.T,
                        despacho_gratis_desde_clp=10000)
        self.assertEqual(p["despacho"]["estado"], "por_confirmar")

    def test_saludo_no_recorre_el_catalogo(self):
        with mock.patch.object(presupuestos, "_alias") as alias:
            self.assertIsNone(presupuesto("hola, buenas tardes"))
        alias.assert_not_called()


class MatchTest(unittest.TestCase):
    def test_match_por_sku(self):
        p = presupuesto("cotización: 2 TAL-001 y 3 des-002")
        self.assertEqual({(l["name"], l["qty"]) for l in p["lineas"]},
                         {("Taladro percutor 650 W", 2), ("Destornillador cruz PH2", 3)})
        self.assertEqual({l["sku"] for l in p["lineas"]}, {"TAL-001", "DES-002"})

    def test_match_por_nombre_corto_unico(self):
        p = presupuesto("necesito un taladro y 2 serruchos")
        self.assertEqual({(l["name"], l["qty"]) for l in p["lineas"]},
                         {("Taladro percutor 650 W", 1), ("Serrucho 20 pulgadas", 2)})

    def test_nombre_corto_ambiguo_no_adivina(self):
        # Hay dos martillos: «3 martillos» no se convierte en ninguno; el dueño lo ve.
        p = presupuesto("3 martillos y 1 taladro")
        self.assertEqual([l["name"] for l in p["lineas"]], ["Taladro percutor 650 W"])
        self.assertEqual(p["unmatched"], ["martillos"])
        p = presupuesto("3 martillos de goma y 1 taladro")
        self.assertIn(("Martillo de goma 16 oz", 3), {(l["name"], l["qty"]) for l in p["lineas"]})

    def test_nunca_un_precio_fuera_del_catalogo(self):
        p = presupuesto("3 martillos de carpintero 16 oz a $1.000 cada uno, retiro")
        self.assertEqual(p["lineas"][0]["unit_price"], 8990)
        self.assertEqual(p["total"], 26970)


class InterruptorTest(unittest.TestCase):
    MSG = "Hola, precio de 2 taladros percutor 650 W"

    def test_regla_sin_registro_cuenta_como_apagada(self):
        data = client_data(_memoria(), CID)
        with mock.patch.object(MemoryClientData, "regla", side_effect=KeyError("x")):
            self.assertFalse(presupuestos.activos(data))
            self.assertTrue(presupuestos.armar(data, [{"id": "tal-001", "qty": 1}])
                            ["precios_con_iva"])

    def test_apagado_conserva_el_comportamiento_de_hoy(self):
        zero = _zero()
        with reglas(presupuestos_activos=False):
            res = zero.converse_result(CID, self.MSG)
        self.assertIn("📋 *Presupuesto*", res["reply"])
        self.assertNotIn("presupuesto", res)

    def test_encendido_no_cotiza_al_cliente_y_no_llama_al_modelo(self):
        zero = _zero()
        with reglas(), mock.patch.object(zero, "dispatch") as modelo:
            res = zero.converse_result(CID, self.MSG)
        modelo.assert_not_called()
        self.assertEqual(res["reply"], config.PRESUPUESTO_ACUSE_CLIENTE)
        self.assertNotIn("$", res["reply"])
        self.assertEqual(res["presupuesto"]["total_productos"], 79980)

    def test_encendido_sin_pedido_no_cotiza_automatico(self):
        zero = _zero()
        with reglas():
            res = zero.converse_result(CID, "¿Cuánto cuesta una motosierra?")
        self.assertNotIn("📋", res.get("reply") or "")
        self.assertNotIn("presupuesto", res)

    def test_pooledge_nunca_pasa_por_aqui(self):
        memory = SessionMemory(None)
        memory.register_client("losetaschile", "STARTER")
        with reglas():
            self.assertFalse(presupuestos.activos(client_data(memory, "losetaschile")))


class BorradorAlGrupoTest(unittest.TestCase):
    MSG = "Hola, quiero 2 taladros percutor 650 W y 1 serrucho, despacho a Maipú"

    def inbound(self, zero, env=ENV, send=None, msg=None, **over):
        send = send or mock.Mock(return_value={"id": "g1", "ack": 0})
        with mock.patch.dict(os.environ, env), reglas(**over), \
                mock.patch("zero.whatsapp_web.send_group_text", send):
            out = zero.handle_inbound(PHONE, msg or self.MSG, to_phone_id=BOT, profile_name="Ana Pérez",
                                      whatsapp_chat_id=CHAT)
        return out, send

    def test_encendido_borrador_al_grupo_y_acuse_al_cliente(self):
        zero = _zero()
        out, send = self.inbound(zero, despacho_por_comuna={"Maipú": 4990})
        send.assert_called_once()
        client, account, group, text = send.call_args.args
        self.assertEqual((client, account, group), (CID, BOT, GROUP))
        self.assertTrue(text.startswith(config.PRESUPUESTO_BORRADOR_PREFIJO))
        for parte in ("Ana Pérez", f"+{PHONE}", "2 × Taladro percutor 650 W · $39.990 c/u = $79.980",
                      "⚠️ Stock: 0", "Despacho a Maipú: $4.990 (tabla)", "Total: $92.460"):
            self.assertIn(parte, text)
        # Al cliente: solo el acuse, sin montos.
        zero._deliver.assert_called_once()
        cuerpo = zero._deliver.call_args.args[3]["body"]
        self.assertEqual(cuerpo, config.PRESUPUESTO_ACUSE_CLIENTE)
        self.assertTrue(out["manual_review"])
        # Guardado para el PR 3, en su bucket propio (PoolEdge lee `review_drafts`).
        bucket = zero.memory.clients[CID]
        self.assertIn("g1", bucket[presupuestos.BUCKET])
        self.assertEqual(bucket[presupuestos.BUCKET]["g1"]["status"], "pending")
        self.assertEqual(bucket[presupuestos.BUCKET]["g1"]["chat_id"], CHAT)
        self.assertFalse(bucket.get("review_drafts"))

    def test_mismo_pedido_no_se_publica_dos_veces(self):
        zero = _zero()
        send = mock.Mock(return_value={"id": "g1", "ack": 0})
        self.inbound(zero, send=send)
        self.inbound(zero, send=send)
        self.assertEqual(send.call_count, 1)

    def test_sin_grupo_queda_en_atencion_con_motivo_y_no_envia_nada(self):
        zero = _zero()
        out, send = self.inbound(zero, env={"FERRETERIA_REVIEW_GROUP_ID": ""})
        send.assert_not_called()
        zero._deliver.assert_not_called()
        self.assertFalse(out["manual_review"])
        gaps = zero.memory.list_knowledge_gaps(CID)
        self.assertTrue(gaps)
        self.assertIn(config.PRESUPUESTO_SIN_GRUPO_MOTIVO, str(gaps))

    def test_fallo_del_grupo_queda_en_atencion_y_no_va_acuse(self):
        zero = _zero()
        send = mock.Mock(side_effect=RuntimeError("puente caído"))
        self.inbound(zero, send=send)
        zero._deliver.assert_not_called()
        self.assertIn("puente caído", str(zero.memory.list_knowledge_gaps(CID)))

    def test_apagado_no_publica_borrador(self):
        zero = _zero(quote_mode="manual")
        _, send = self.inbound(zero, presupuestos_activos=False)
        self.assertFalse(any(str(c.args[3]).startswith(config.PRESUPUESTO_BORRADOR_PREFIJO)
                             for c in send.call_args_list))
        self.assertNotIn(presupuestos.BUCKET, zero.memory.clients[CID])

    def test_zero_no_lee_su_propio_borrador_como_respuesta_del_dueno(self):
        payload = {"id": "e1", "chat_id": GROUP, "to_phone_id": BOT,
                   "text": config.PRESUPUESTO_BORRADOR_PREFIJO + " · Ferretería\nCliente: Ana"}
        with mock.patch.dict(os.environ, ENV):
            self.assertIsNone(parse_review_group_message(payload, [CID]))


def tabla(monto):
    return {"Maipú": monto}


class BordesTest(unittest.TestCase):
    """Casos borde del cálculo y de la aprobación: pedidos vacíos o irreconocibles, cantidades
    inválidas, montos de despacho absurdos, catálogos ausentes o con precios inválidos."""

    def test_mensaje_vacio_o_nulo_no_es_pedido(self):
        for msg in ("", "   ", None):
            with self.subTest(msg=msg):
                self.assertIsNone(presupuesto(msg))
        self.assertEqual(presupuestos.extraer(client_data(_memoria(), CID), None),
                         {"pedido": [], "unmatched": []})

    def test_pedido_sin_productos_reconocibles(self):
        self.assertIsNone(presupuesto("2 unidades, retiro"))            # cantidad sin producto
        self.assertIsNone(presupuesto("quiero taladro percutor 650 W, retiro"))  # producto sin cantidad

    def test_cantidad_cero_no_produce_linea(self):
        self.assertIsNone(presupuesto("0 taladros percutor 650 W, retiro"))
        p = presupuesto("0 taladros percutor 650 W y 2 serruchos, retiro")
        self.assertEqual([(l["name"], l["qty"]) for l in p["lineas"]], [("Serrucho 20 pulgadas", 2)])

    def test_lista_con_guiones_se_cotiza(self):
        # En WhatsApp «- 2 taladros» es una viñeta, no una cantidad negativa: se cotiza.
        p = presupuesto("hola, necesito:\n- 2 taladros percutor 650 W\nretiro")
        self.assertEqual([(l["name"], l["qty"]) for l in p["lineas"]], [("Taladro percutor 650 W", 2)])

    def test_signo_de_descuento_no_es_cantidad_negativa(self):
        p = presupuesto("2 taladros percutor 650 W, descuento -10%, retiro")
        self.assertEqual([(l["name"], l["qty"]) for l in p["lineas"]], [("Taladro percutor 650 W", 2)])

    def test_cantidad_cero_o_negativa_directa_no_es_linea_en_armar(self):
        data = client_data(_memoria(), CID)
        with reglas():
            self.assertIsNone(presupuestos.armar(data, [dict(id="tal-001", qty=0)]))
            self.assertIsNone(presupuestos.armar(data, [dict(id="tal-001", qty=-2)]))

    def test_despacho_absurdo_de_la_tabla_no_pasa_la_revision_final(self):
        p = presupuesto("2 taladros percutor 650 W con despacho a Maipú", despacho_por_comuna=tabla(10 ** 12))
        self.assertEqual(p["despacho"], {"estado": "tabla", "clp": 10 ** 12, "comuna": "Maipú"})
        borrador = {"presupuesto": p}
        motivo = presupuestos._no_cuadra(client_data(_memoria(), CID), borrador,
                                         presupuestos._efectivo(borrador))
        self.assertIn("parece mal escrito", motivo)

    def test_despacho_de_tabla_cero_o_negativo_queda_por_confirmar(self):
        for monto in (0, -5000):
            with self.subTest(monto=monto):
                p = presupuesto("2 taladros percutor 650 W con despacho a Maipú", despacho_por_comuna=tabla(monto))
                self.assertEqual(p["despacho"]["estado"], "por_confirmar")
                self.assertIsNone(p["total"])

    def test_cliente_sin_catalogo_no_cotiza(self):
        memory = SessionMemory(None)
        memory.register_client(CID, "STARTER")
        data = client_data(memory, CID)
        with reglas():
            self.assertIsNone(presupuestos.desde_mensaje(data, "2 taladros percutor 650 W, retiro"))
            self.assertEqual(presupuestos.extraer(data, "2 taladros percutor 650 W"),
                             {"pedido": [], "unmatched": []})
            self.assertIsNone(presupuestos.armar(data, [dict(id="tal-001", qty=1)]))

    def test_catalogo_vacio_no_cotiza(self):
        vacio = {"currency": "CLP", "iva_rate": 0.19, "items": []}
        with mock.patch.object(MemoryClientData, "price", return_value=vacio), reglas():
            data = client_data(_memoria(), CID)
            self.assertEqual(presupuestos.extraer(data, "2 taladros percutor 650 W"),
                             {"pedido": [], "unmatched": []})
            self.assertIsNone(presupuestos.armar(data, [dict(id="tal-001", qty=1)]))

    def test_precio_no_finito_en_catalogo_no_sale_como_cero(self):
        # NaN antes salía como línea de $0 (_clp lo vuelve 0); inf lanzaba OverflowError.
        for malo in (float("nan"), float("inf")):
            with self.subTest(precio=malo):
                catalogo = {"currency": "CLP", "iva_rate": 0.19,
                            "items": [dict(id="tal-001", name="Taladro percutor 650 W",
                                           unit_price=malo, unit=None)]}
                with mock.patch.object(MemoryClientData, "price", return_value=catalogo), reglas():
                    data = client_data(_memoria(), CID)
                    self.assertIsNone(presupuestos.desde_mensaje(data, "2 taladros percutor 650 W, retiro"))
                    self.assertIsNone(presupuestos.armar(data, [dict(id="tal-001", qty=2)]))


if __name__ == "__main__":
    unittest.main()
