"""El agente que conduce: el modelo decide, el código calcula, ejecuta y revisa.

Casos reales de la auditoría 2026-11-20 (anonimizados): el flujo fijo contestaba
«¿Qué producto está buscando?» a «¿cuánto sale enviar a Antofagasta?», y el modelo
solo inventó una dirección de la fábrica. Ninguna prueba llama a Claude.
"""
import os
import unittest
from unittest import mock

from zero.agents import build_agents
from zero.config import LOSETASCHILE_AGENT
from zero.crm import CRM
from zero.losetas_agent import UBICACION, responder, revisar_respuesta
from zero.memory import SessionMemory
from zero.orchestrator import Zero


# La pregunta de fecha del primer presupuesto del día (zero/losetas_daily_date.py) manda
# un mensaje aparte a «Losetas Diego»; aquí se cuentan solo los envíos al grupo de revisión.
_SIN_PREGUNTA_DE_FECHA = mock.patch("zero.losetas_daily_date.needs_question", return_value=False)


def setUpModule():
    _SIN_PREGUNTA_DE_FECHA.start()


def tearDownModule():
    _SIN_PREGUNTA_DE_FECHA.stop()


PRICING = {"currency": "CLP", "iva_rate": 0, "items": [
    {"id": "borde-recto-nariz-50x50", "name": "Borde recto con nariz 50x50", "unit_price": 6000, "unit": "unidad"},
    {"id": "borde-ballena-50x40", "name": "Borde ballena 50x40", "unit_price": 5500, "unit": "unidad"},
    {"id": "esquina-piscina-50x50", "name": "Esquina piscina 50x50", "unit_price": 3800, "unit": "unidad"},
    {"id": "pastelones-40x40", "name": "Pastelones 40x40", "unit_price": 1600, "unit": "unidad"}]}
FICHA = "Vendemos bordes y pastelones. No hacemos instalación. Compra mínima regiones $200.000."
PHONE, BOT, CHAT, GROUP = "56900000002", "56911111111", "56900000002@c.us", "123@g.us"


def modelo(*salidas):
    """Un Claude simulado que devuelve `salidas` en orden y anota lo que recibió."""
    llamadas = []

    def llamar(system, user):
        llamadas.append((system, user))
        return salidas[min(len(llamadas), len(salidas)) - 1]
    llamar.llamadas = llamadas
    return llamar


def res_de(salida, **kw):
    return responder(kw.pop("mensaje", "Hola"), kw.pop("historial", []), knowledge=FICHA,
                     pricing_raw=PRICING, nombres=kw.pop("nombres", ["Elizabeth"]),
                     llamar=modelo(*salida) if isinstance(salida, tuple) else modelo(salida))


class RevisionTest(unittest.TestCase):
    def revisar(self, texto):
        return revisar_respuesta(texto, knowledge=FICHA, pricing=PRICING, nombres=["Elizabeth"])

    def test_respuestas_normales_pasan(self):
        for texto in ("Buenas noches. ¿Cuáles son las medidas de su piscina?",
                      "El borde recto con nariz 50x50 vale $6.000 la unidad.",
                      "Para regiones la compra mínima es de $200.000."):
            with self.subTest(texto=texto):
                self.assertEqual(self.revisar(texto), [])

    def test_bloquea_lo_que_no_puede_salir(self):
        for texto in ("Buenas noches, Elizabeth. ¿Qué busca?",            # nombre
                      "Nuestra fábrica está en Av. Américo Vespucio Sur 3200",  # dirección inventada
                      "Le hacemos el borde a $4.900",                      # precio fuera de lista
                      "Estaría listo en 5 días hábiles",                    # plazo sin respaldo
                      "Necesita 42 bordes y 4 esquinas",                    # cantidad calculada por el modelo
                      "Lo reviso y le confirmo",                            # aviso de revisión
                      "Soy un bot de PoolEdge",
                      "1. Bordes\n2. Pastelones"):
            with self.subTest(texto=texto):
                self.assertTrue(self.revisar(texto))


class AccionesTest(unittest.TestCase):
    def test_saludo_de_anuncio_pide_medidas_y_manda_catalogo(self):
        res = res_de({"mensaje": "Buenas noches. ¿Cuáles son las medidas de su piscina?",
                      "acciones": [{"tipo": "catalogo_bordes"}]}, mensaje="¡Hola! Quiero más información")
        self.assertEqual(res["catalog_document"]["category"], "bordes")
        self.assertTrue(res["reply_after_document"])
        self.assertIn("medidas", res["reply"])

    def test_saludo_de_anuncio_sin_historial_no_llama_al_modelo(self):
        """Auditoría 2026-12-02: 39 de 62 primeros contactos son este texto. Sin saldo
        en Anthropic el cliente de un anuncio quedaba sin respuesta."""
        from datetime import datetime, timezone

        def sin_saldo(system, user):
            raise AssertionError("no debe llamar al modelo")
        for texto in ("¡Hola! Quiero más información", "Hola quiero mas informacion",
                      "hola, quiero más información."):
            with self.subTest(texto=texto):
                res = responder(texto, [], knowledge=FICHA, pricing_raw=PRICING, nombres=[],
                                llamar=sin_saldo,
                                ahora=datetime(2026, 12, 2, 16, 33, tzinfo=timezone.utc))
                self.assertEqual(res["catalog_document"]["category"], "bordes")
                self.assertTrue(res["reply_after_document"])
                self.assertEqual(res["reply"], "Hola, buenas tardes.\n\n¿Cuáles son las medidas de su piscina?")

    def test_saludo_humano_segun_la_hora_y_pregunta_aparte(self):
        """Diego, 2026-12-19: «hola buenas tardes o buenos días según el horario y después
        una pregunta asociada a cotizarle»; sin presentarse ni decir dónde estamos."""
        from datetime import datetime, timezone

        def sin_modelo(system, user):
            raise AssertionError("no debe llamar al modelo")
        for hora, saludo in ((13, "Hola, buenos días"), (19, "Hola, buenas tardes"),
                             (2, "Hola, buenas noches")):
            with self.subTest(hora=hora):
                res = responder("¡Hola! Quiero más información", [], knowledge=FICHA,
                                pricing_raw=PRICING, nombres=[], llamar=sin_modelo,
                                ahora=datetime(2026, 12, 2, hora, 0, tzinfo=timezone.utc))
                primero, segundo = res["reply"].split("\n\n")
                self.assertEqual(primero, saludo + ".")
                self.assertTrue(segundo.endswith("?"))
                self.assertNotIn("Pintana", res["reply"])
                self.assertNotIn("fábrica", res["reply"].lower())

    def test_saludo_de_ahora_va_con_hola(self):
        from datetime import datetime, timezone
        llamar = modelo({"mensaje": "Hola, buenas tardes.", "acciones": []})
        responder("Hola", [{"role": "user", "text": "Mi piscina es de 8 x 4"}], knowledge=FICHA,
                  pricing_raw=PRICING, nombres=[], llamar=llamar,
                  ahora=datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc))
        self.assertIn("SALUDO DE AHORA: «Hola, buenas tardes»", llamar.llamadas[0][1])

    def test_la_direccion_no_se_repite_en_el_mismo_chat(self):
        historial = [{"role": "user", "text": "¿De dónde son?"},
                     {"role": "assistant", "text": "Somos de Santiago.\n\n" + UBICACION}]
        res = res_de({"mensaje": "Somos de Santiago.", "acciones": [{"tipo": "ubicacion"}]},
                     mensaje="¿Dónde quedan?", historial=historial)
        self.assertNotIn(UBICACION, res["reply"])
        primera = res_de({"mensaje": "Somos de Santiago.", "acciones": [{"tipo": "ubicacion"}]},
                         mensaje="¿Dónde quedan?")
        self.assertIn(UBICACION, primera["reply"])

    def test_catalogo_va_en_la_primera_respuesta_aunque_el_modelo_no_lo_pida(self):
        """Diego, 2026-12-19: un cliente llegó desde la web con el modelo elegido y nunca
        recibió el catálogo. «Dale lo más pronto posible siempre el catálogo»."""
        res = res_de({"mensaje": "¿Es rectangular o romana?", "acciones": []},
                     mensaje="Hola, vi la web y quiero cotizar Borde recto con nariz. Piscina de 5.3 x 3")
        self.assertEqual(res["catalog_document"]["category"], "bordes")
        self.assertTrue(res["reply_after_document"])
        self.assertEqual(res["reply"], "¿Es rectangular o romana?")

    def test_catalogo_de_pastelones_si_habla_de_pastelones(self):
        res = res_de({"mensaje": "¿Cuántos m² necesita cubrir?", "acciones": []},
                     mensaje="Hola, necesito pastelones 40x40 para una terraza")
        self.assertEqual(res["catalog_document"]["category"], "pastelones")

    def test_catalogo_no_se_repite_ni_se_mete_en_un_presupuesto(self):
        ya = [{"role": "user", "text": "Hola"},
              {"role": "assistant", "text": "Catálogo Bordes de Piscina"}]
        res = res_de({"mensaje": "¿Es rectangular o romana?", "acciones": []},
                     mensaje="6 x 3", historial=ya)
        self.assertNotIn("catalog_document", res)
        a_mano = [{"role": "user", "text": "Hola"}, {"role": "assistant", "text": "[document]"}]
        res = res_de({"mensaje": "¿Es rectangular o romana?", "acciones": []},
                     mensaje="6 x 3", historial=a_mano)
        self.assertNotIn("catalog_document", res)
        res = res_de({"mensaje": "", "acciones": [{"tipo": "derivar", "motivo": "foto"}]},
                     mensaje="Es romana con escala")
        self.assertNotIn("catalog_document", res)

    def test_saludo_de_anuncio_con_historial_lo_decide_el_modelo(self):
        llamar = modelo({"mensaje": "Buenas tardes. ¿Le ayudo con el presupuesto anterior?",
                         "acciones": []})
        historial = [{"role": "user", "text": "Mi piscina es de 8 x 4", "at": "2026-11-20T15:00:00+00:00"}]
        responder("¡Hola! Quiero más información", historial, knowledge=FICHA,
                  pricing_raw=PRICING, nombres=[], llamar=llamar)
        self.assertEqual(len(llamar.llamadas), 1)

    def test_otro_texto_lo_decide_el_modelo(self):
        llamar = modelo({"mensaje": "Buenas tardes. ¿Qué medidas tiene?", "acciones": []})
        responder("Hola, quiero más información de los pastelones", [], knowledge=FICHA,
                  pricing_raw=PRICING, nombres=[], llamar=llamar)
        self.assertEqual(len(llamar.llamadas), 1)

    def test_la_direccion_la_pone_el_codigo(self):
        res = res_de({"mensaje": "Estamos en La Pintana.", "acciones": [{"tipo": "ubicacion"}]})
        self.assertIn(UBICACION, res["reply"])

    def test_presupuesto_de_bordes_lo_calcula_el_codigo(self):
        res = res_de({"mensaje": "", "acciones": [{
            "tipo": "presupuesto_bordes", "modelo": "Borde recto con nariz 50x50",
            "largo_m": 7, "ancho_m": 3.4, "forma": "rectangular", "color": "Gris", "entrega": "retiro"}]})
        lineas = {linea["id"]: linea["qty"] for linea in res["quote"]["lines"]}
        self.assertEqual(lineas, {"borde-recto-nariz-50x50": 42, "esquina-piscina-50x50": 4})
        self.assertIn("redondeadas", res["quote"]["review_notes"][0])
        self.assertTrue(res["quote"]["delivery_detail"].startswith("Retiro"))
        self.assertEqual(res["selected_tone"], "Gris")

    def test_piscina_no_rectangular_se_deriva(self):
        res = res_de({"mensaje": "", "acciones": [{
            "tipo": "presupuesto_bordes", "modelo": "Borde ballena 50x40",
            "largo_m": 8, "ancho_m": 4, "forma": "otra"}]})
        self.assertEqual(res["intent"], "handoff")
        self.assertNotIn("quote", res)

    def test_pastelones_van_al_grupo_con_su_precio(self):
        res = res_de({"mensaje": "", "acciones": [{
            "tipo": "presupuesto_pastelones", "modelo": "Laja española", "m2": 14}]})
        self.assertEqual(res["paver_order"]["area_m2"], "14")
        self.assertEqual(res["paver_order"]["unit_price"], 1600)

    def test_derivar_sin_respuesta_queda_en_silencio(self):
        res = res_de({"mensaje": "", "acciones": [{"tipo": "derivar", "motivo": "Flete a Antofagasta"}]})
        self.assertEqual((res["intent"], res["reply"]), ("handoff", ""))
        self.assertEqual(res["review_reason"], "Flete a Antofagasta")

    def test_responde_y_deriva_lo_que_falta(self):
        res = res_de({"mensaje": "Para regiones la compra mínima es de $200.000.",
                      "acciones": [{"tipo": "derivar", "motivo": "Costo de flete a Valdivia"}]})
        self.assertTrue(res["reply"])
        self.assertEqual(res["attention"], "Costo de flete a Valdivia")

    def test_respuesta_bloqueada_se_corrige_una_vez(self):
        mala = {"mensaje": "Buenas noches, Elizabeth.", "acciones": []}
        buena = {"mensaje": "Buenas noches. ¿Qué está buscando?", "acciones": []}
        llamar = modelo(mala, buena)
        res = responder("Hola", [], knowledge=FICHA, pricing_raw=PRICING, nombres=["Elizabeth"],
                        llamar=llamar)
        self.assertEqual(res["reply"], buena["mensaje"])
        self.assertIn("nombre del cliente", llamar.llamadas[1][1])

    def test_respuesta_larga_se_acorta_una_vez(self):
        larga = {"mensaje": "Buenas tardes. " + "Nuestros bordes son de hormigón vibrado. " * 9 +
                 "¿Qué medidas tiene su piscina?", "acciones": []}
        corta = {"mensaje": "Buenas tardes. ¿Qué medidas tiene su piscina?", "acciones": []}
        llamar = modelo(larga, corta)
        res = responder("Hola", [], knowledge=FICHA, pricing_raw=PRICING, nombres=[], llamar=llamar)
        self.assertEqual(res["reply"], corta["mensaje"])
        self.assertIn("demasiado larga", llamar.llamadas[1][1])

    def test_si_sigue_larga_sale_igual(self):
        # El largo no es un error de datos: el segundo intento se envía aunque siga largo.
        larga = {"mensaje": "Buenas tardes. " + "Nuestros bordes son de hormigón vibrado. " * 9,
                 "acciones": []}
        llamar = modelo(larga, larga)
        res = responder("Hola", [], knowledge=FICHA, pricing_raw=PRICING, nombres=[], llamar=llamar)
        self.assertEqual(res["reply"], larga["mensaje"].strip())
        self.assertEqual(len(llamar.llamadas), 2)

    def test_las_opciones_no_cuentan_para_el_largo(self):
        from zero.losetas_agent import demasiado_larga
        opciones = "\n".join(f"• Opción número {i} con su descripción" for i in range(12))
        self.assertFalse(demasiado_larga("¿Cuál prefiere?\n\n" + opciones))
        self.assertTrue(demasiado_larga("x " * 200))

    def test_si_sigue_mal_no_se_envia(self):
        mala = {"mensaje": "Le confirmo en 5 días", "acciones": []}
        res = res_de((mala, mala))
        self.assertEqual((res["intent"], res["reply"]), ("handoff", ""))

    def test_falla_del_modelo_no_llega_al_cliente(self):
        def roto(system, user):
            raise RuntimeError("sin saldo")
        res = responder("Hola", [], knowledge=FICHA, pricing_raw=PRICING, nombres=[], llamar=roto)
        self.assertEqual((res["intent"], res["reply"]), ("handoff", ""))

    def test_el_modelo_ve_el_chat_completo_y_la_ficha(self):
        historial = [{"role": "lead", "text": f"mensaje {i}"} for i in range(30)]
        llamar = modelo({"mensaje": "Ok.", "acciones": []})
        responder("¿y?", historial, knowledge=FICHA, pricing_raw=PRICING, nombres=[], llamar=llamar)
        system, user = llamar.llamadas[0]
        self.assertIn(FICHA, system)
        self.assertIn("mensaje 0", user)
        self.assertIn("$6.000", system)


class OrquestadorTest(unittest.TestCase):
    """El agente reemplaza los pasos fijos; envío y grupo siguen igual."""

    def setUp(self):
        LOSETASCHILE_AGENT["modo"] = "conduce"
        self.addCleanup(LOSETASCHILE_AGENT.__setitem__, "modo", "flujo")

    def chat(self, salidas, mensajes):
        memory = SessionMemory(None)
        memory.register_client("losetaschile", "STARTER")
        memory.set_client_agent_profile("losetaschile", {"whatsapp_number": BOT, "response_mode": "automatic"})
        memory.set_client_pricing("losetaschile", PRICING)
        memory.set_client_knowledge("losetaschile", FICHA)
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": PHONE, "source": "test"})
        zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web"})
        sent = {"id": "x", "ack": 0}
        llamar = modelo(*salidas)
        with mock.patch("zero.losetas_agent._llamar_claude", llamar), \
                mock.patch("zero.whatsapp_web.send_catalog_document", return_value=sent) as doc, \
                mock.patch("zero.whatsapp_web.send_catalog_image", return_value=sent), \
                mock.patch("zero.whatsapp_web.send_group_text", return_value={"id": "g1", "ack": 0}) as group, \
                mock.patch.dict(os.environ, {"LOSETASCHILE_REVIEW_GROUP_ID": GROUP}), \
                mock.patch.object(zero, "dispatch"):
            for texto in mensajes:
                zero.handle_inbound(PHONE, texto, to_phone_id=BOT, whatsapp_chat_id=CHAT)
        bodies = [call.args[3]["body"] for call in zero._deliver.call_args_list]
        return bodies, doc, group, llamar

    def test_pregunta_de_despacho_se_responde_no_se_reinicia_el_menu(self):
        respuesta = "Para regiones la compra mínima es de $200.000; el flete se cotiza con transporte."
        bodies, _, _, llamar = self.chat(
            [{"mensaje": respuesta, "acciones": []}],
            ["¿Cuánto sale enviar a Antofagasta? La piscina es de 7,50 x 3,50"])
        self.assertEqual(bodies, [respuesta])
        self.assertEqual(len(llamar.llamadas), 1)

    def test_catalogo_y_pregunta(self):
        # Hora fija: el saludo del anuncio se arma con la hora real y el test fallaba
        # según la hora a la que corría la suite (de mañana decía «Buenos días»).
        with mock.patch("zero.losetas_agent.hola_greeting", return_value="Hola, buenas noches"), \
             mock.patch("zero.orchestrator.whatsapp_greeting", return_value="Buenas noches"):
            bodies, doc, _, _ = self.chat(
                [{"mensaje": "Buenas noches. ¿Cuáles son las medidas de su piscina?",
                  "acciones": [{"tipo": "catalogo_bordes"}]}],
                ["¡Hola! Quiero más información"])
        self.assertEqual(doc.call_count, 1)
        self.assertEqual(bodies, ["Hola, buenas noches.\n\n¿Cuáles son las medidas de su piscina?"])

    def test_presupuesto_va_al_grupo_y_no_al_cliente(self):
        bodies, _, group, _ = self.chat(
            [{"mensaje": "", "acciones": [{
                "tipo": "presupuesto_bordes", "modelo": "Borde recto con nariz 50x50",
                "largo_m": 7, "ancho_m": 3.5, "forma": "rectangular", "color": "Gris",
                "entrega": "retiro"}]}],
            ["Borde con nariz 50x50 gris, piscina 7 x 3,5, retiro yo"])
        self.assertEqual(group.call_count, 1)
        self.assertIn("42", group.call_args.args[3])
        self.assertEqual(bodies, [])

    def test_presupuesto_con_respuesta_manda_solo_la_respuesta(self):
        bodies, _, group, _ = self.chat(
            [{"mensaje": "Puede retirar en la fábrica.", "acciones": [{"tipo": "ubicacion"}, {
                "tipo": "presupuesto_bordes", "modelo": "Borde recto con nariz 50x50",
                "largo_m": 7, "ancho_m": 3.5, "forma": "rectangular", "entrega": "retiro"}]}],
            ["Presupuesto para eso y dónde se retira"])
        self.assertEqual(group.call_count, 1)
        self.assertEqual(len(bodies), 1)
        self.assertIn("Los Granados 029", bodies[0])
        self.assertNotIn("42", bodies[0])

    def test_no_repite_el_catalogo_ya_enviado(self):
        historial = [{"role": "agent", "text": "Catálogo Bordes de Piscina"}]
        res = res_de({"mensaje": "¿Qué modelo le interesa?", "acciones": [{"tipo": "catalogo_bordes"}]},
                     mensaje="7x4", historial=historial)
        self.assertNotIn("catalog_document", res)
        res = res_de({"mensaje": "Se lo reenvío.", "acciones": [{"tipo": "catalogo_bordes"}]},
                     mensaje="¿me manda el catálogo de nuevo?", historial=historial)
        self.assertEqual(res["catalog_document"]["category"], "bordes")

    def test_derivacion_no_avisa_al_cliente(self):
        bodies, _, _, _ = self.chat(
            [{"mensaje": "", "acciones": [{"tipo": "derivar", "motivo": "Garantía"}]}],
            ["¿Qué garantía tienen?"])
        self.assertEqual(bodies, [])

    def test_presupuesto_repetido_no_vuelve_al_grupo(self):
        # Prueba del 2026-11-21: «hola, quiero más información» días después del pedido.
        presupuesto = {"tipo": "presupuesto_bordes", "modelo": "Borde recto con nariz 50x50",
                       "largo_m": 7, "ancho_m": 3.5, "forma": "rectangular", "color": "Gris",
                       "entrega": "retiro"}
        bodies, _, group, _ = self.chat(
            [{"mensaje": "", "acciones": [presupuesto]},
             {"mensaje": "", "acciones": [presupuesto]},
             {"mensaje": "Buenas tardes. ¿En qué le puedo ayudar?", "acciones": [presupuesto]}],
            ["Borde con nariz gris, 7 x 3,5, retiro", "Hola quiero más información", "Hola"])
        self.assertEqual(group.call_count, 1)
        self.assertEqual(bodies, ["Buenas tardes. ¿En qué le puedo ayudar?"])

    def test_presupuesto_que_cambia_si_vuelve_al_grupo(self):
        base = {"tipo": "presupuesto_bordes", "modelo": "Borde recto con nariz 50x50",
                "forma": "rectangular", "color": "Gris", "entrega": "retiro"}
        _, _, group, _ = self.chat(
            [{"mensaje": "", "acciones": [{**base, "largo_m": 7, "ancho_m": 3.5}]},
             {"mensaje": "", "acciones": [{**base, "largo_m": 8, "ancho_m": 4}]}],
            ["7 x 3,5 gris retiro", "perdón, es 8 x 4"])
        self.assertEqual(group.call_count, 2)


class InstalacionTest(unittest.TestCase):
    def test_solo_servicio(self):
        for mensaje in ("¿Hacen instalación?", "Hola, ustedes instalan?", "incluye instalacion",
                        "¿Ustedes también ponen los bordes?",
                        "¿Ofrecen servicio de instalación de bordes?"):
            res = res_de({"mensaje": "Texto de venta."}, mensaje=mensaje)
            self.assertEqual(res["reply"], "No ofrecemos instalación.")
            self.assertFalse(res.get("media"))

    def test_preserva_otras_preguntas(self):
        for mensaje, respuesta in (
            ("¿Cómo se instalan?", "Sobre un radier."),
            ("¿Hacen instalación y despacho?", "No ofrecemos instalación. Sí despachamos."),
        ):
            self.assertEqual(res_de({"mensaje": respuesta}, mensaje=mensaje)["reply"], respuesta)


class AjustesConversacionTest(unittest.TestCase):
    def test_ubicacion_va_antes_de_la_pregunta(self):
        res = res_de({"mensaje": "Somos de Santiago.\n\n¿De qué comuna es usted?",
                      "acciones": [{"tipo": "ubicacion"}]}, mensaje="¿De dónde son?")
        self.assertEqual(res["reply"], "Somos de Santiago.\n\n" + UBICACION + "\n\n¿De qué comuna es usted?")

    def test_pedido_grande_no_menciona_compra_minima(self):
        res = res_de({"mensaje": "Perfecto. Para regiones la compra mínima es de $200.000. "
                                 "Con esto le preparamos el presupuesto.",
                      "acciones": [{"tipo": "presupuesto_bordes", "modelo": "Borde recto con nariz 50x50",
                                    "largo_m": 7.5, "ancho_m": 4.5, "forma": "rectangular",
                                    "color": "Gris", "entrega": "despacho a Litueche"}]},
                     mensaje="Litueche")
        self.assertNotIn("mínima", res["reply"])
        self.assertIn("le preparamos el presupuesto", res["reply"])

    def test_pedido_chico_conserva_compra_minima(self):
        res = res_de({"mensaje": "Para regiones la compra mínima es de $200.000.", "acciones": []},
                     mensaje="¿despachan a Arica?")
        self.assertIn("mínima", res["reply"])

    def test_opciones_una_por_linea_pasan_la_revision(self):
        texto = ("¿Qué modelo de borde le interesa?\n\n• Recto con nariz 50x50\n"
                 "• Ballena 50x40\n• Ballena nariz 50x50")
        self.assertEqual(revisar_respuesta(texto, knowledge=FICHA, pricing=PRICING, nombres=[]), [])


class ExtensionYPesoTest(unittest.TestCase):
    def test_extension_como_el_cotizador(self):
        # El cotizador del dueño corta 2 piezas de 40 cm por esquina con ballena 50x40:
        # 58, no las 57 del anillo simple que se usaba antes (2026-12-02).
        from fractions import Fraction
        from zero.losetas_calculo import extension_rectangular
        self.assertEqual(extension_rectangular(Fraction(17, 2), Fraction(3), Fraction(2, 5), 1)["comprar"], 58)
        self.assertEqual(extension_rectangular(Fraction(17, 2), Fraction(3), Fraction(2, 5), 0)["comprar"], 0)

    def test_presupuesto_ballena_con_extension_y_peso(self):
        pricing = {**PRICING, "items": PRICING["items"] + [
            {"id": "esquina-borde-ballena-50x40", "name": "Esquina borde ballena 50x40", "unit_price": 5500, "unit": "unidad"},
            {"id": "extension-borde-piscina", "name": "Extensión borde piscina", "unit_price": 3800, "unit": "unidad"}]}
        res = responder("Ballena, 8,5 x 3, una corrida, blanco, retiro", [], knowledge=FICHA,
                        pricing_raw=pricing, nombres=[], llamar=modelo({"mensaje": "", "acciones": [{
                            "tipo": "presupuesto_bordes", "modelo": "Borde ballena 50x40", "largo_m": 8.5,
                            "ancho_m": 3, "forma": "rectangular", "color": "Blanco", "entrega": "retiro",
                            "corridas_extension": 1}]}))
        lineas = {l["id"]: l["qty"] for l in res["quote"]["lines"]}
        self.assertEqual(lineas, {"borde-ballena-50x40": 46, "esquina-borde-ballena-50x40": 4,
                                  "extension-borde-piscina": 58})
        self.assertEqual(res["quote"]["total"], 46 * 5500 + 4 * 5500 + 58 * 3800)
        self.assertIn("Peso estimado: 1.400 kg.", " ".join(res["quote"]["review_notes"]))


class BurbujasTest(unittest.TestCase):
    def test_chat_separa_pregunta_aunque_el_modelo_la_pegue(self):
        from zero.orchestrator import _agent_sent_texts
        from zero.whatsapp_format import agent_bubbles
        for respuesta, pregunta in (
            ("Buenas tardes.", "¿Cuáles son las medidas de su piscina?"),
            ("Sí, hacemos despachos.", "¿Cuál sería su ubicación?"),
            ("Vale $6.000 la unidad.", "¿Cuántos necesita?"),
        ):
            for separador in (" ", "\n", "\n\n"):
                texto = respuesta + separador + pregunta
                partes = agent_bubbles(texto, LOSETASCHILE_AGENT["max_burbujas"])
                self.assertEqual(partes, [respuesta, pregunta])
                enviados = _agent_sent_texts([{"role": "agent", "text": texto}])
                for parte in partes:
                    self.assertIn(parte, enviados)

    def test_dos_dudas_y_una_pregunta_con_opciones(self):
        from zero.whatsapp_format import agent_bubbles
        self.assertEqual(agent_bubbles("No ofrecemos instalación.\n\nSí hacemos despachos.", 2),
                         ["No ofrecemos instalación.", "Sí hacemos despachos."])
        opciones = "¿Qué modelo prefiere?\n\n• Recto\n• Ballena"
        self.assertEqual(agent_bubbles("Sí. " + opciones, 2), ["Sí.", opciones])

    def test_ubicacion_antes_de_pregunta_incluso_si_vienen_juntas(self):
        from zero.whatsapp_format import agent_bubbles
        res = res_de({"mensaje": "Somos de Santiago. ¿Dónde sería el despacho?",
                      "acciones": [{"tipo": "ubicacion"}]})
        self.assertEqual(agent_bubbles(res["reply"], 2),
                         ["Somos de Santiago.\n\n" + UBICACION, "¿Dónde sería el despacho?"])

    def test_parrafo_comercial_se_pide_reescribir(self):
        texto = ("No ofrecemos instalación, estimado; solo vendemos bordes de piscina y pastelones, "
                 "con retiro en fábrica o despacho. La instalación es sencilla y la puede hacer "
                 "cualquier maestro. ¿Qué modelo de borde le interesa?")
        llamar = modelo({"mensaje": texto}, {"mensaje": "No ofrecemos instalación."})
        res = responder("Quiero saber si también ponen los bordes", [], knowledge=FICHA,
                        pricing_raw=PRICING, nombres=[], llamar=llamar)
        self.assertEqual(len(llamar.llamadas), 2)
        self.assertEqual(res["reply"], "No ofrecemos instalación.")


    def test_saludo_va_con_la_respuesta_y_la_pregunta_aparte(self):
        from zero.whatsapp_format import agent_bubbles
        texto = ("Buenas noches.\n\nLe envío nuestro catálogo de bordes.\n\n"
                 "¿Qué modelo le interesa?\n\n• Borde recto con nariz 50x50\n• Borde ballena 50x40")
        self.assertEqual(agent_bubbles(texto), [
            "Buenas noches.\nLe envío nuestro catálogo de bordes.",
            "¿Qué modelo le interesa?\n\n• Borde recto con nariz 50x50\n• Borde ballena 50x40"])

    def test_informacion_junta_en_el_medio(self):
        from zero.whatsapp_format import agent_bubbles
        texto = ("Buenas noches.\n\nSomos de Santiago.\n\nAtendemos de lunes a viernes.\n\n"
                 + UBICACION + "\n\n¿De qué comuna es usted?")
        partes = agent_bubbles(texto)
        self.assertEqual(len(partes), 3)
        self.assertEqual(partes[0], "Buenas noches.\nSomos de Santiago.")
        self.assertIn(UBICACION, partes[1])
        self.assertEqual(partes[2], "¿De qué comuna es usted?")

    def test_burbujas_se_reconocen_como_del_agente(self):
        from zero.orchestrator import _agent_sent_texts
        from zero.whatsapp_format import agent_bubbles
        texto = "Buenas noches.\n\nUno.\n\nDos.\n\nTres.\n\n¿Algo más?"
        conocidos = _agent_sent_texts([{"role": "agent", "text": texto}])
        for parte in agent_bubbles(texto):
            self.assertIn(" ".join(parte.split()), conocidos)

    def test_perfecto_va_con_lo_que_sigue_y_la_pregunta_con_sus_opciones(self):
        from zero.whatsapp_format import agent_bubbles
        self.assertEqual(agent_bubbles("Perfecto.\n\n¿Lo retira en fábrica o necesita despacho?"),
                         ["Perfecto.\n¿Lo retira en fábrica o necesita despacho?"])
        self.assertEqual(agent_bubbles("¿Qué modelo le interesó?\n\n• Recto\n• Ballena"),
                         ["¿Qué modelo le interesó?\n\n• Recto\n• Ballena"])

    def test_una_sola_frase_es_una_burbuja(self):
        from zero.whatsapp_format import agent_bubbles
        self.assertEqual(agent_bubbles("Los colores no cambian el precio."), ["Los colores no cambian el precio."])


class FechasTest(unittest.TestCase):
    def test_el_modelo_ve_la_fecha_de_cada_mensaje(self):
        from datetime import datetime, timezone
        llamar = modelo({"mensaje": "Buenas tardes.", "acciones": []})
        responder("Hola", [{"role": "lead", "text": "7x3 gris", "at": "2026-11-19T00:50:00+00:00"}],
                  knowledge=FICHA, pricing_raw=PRICING, nombres=[], llamar=llamar,
                  ahora=datetime(2026, 11, 21, 15, 20, tzinfo=timezone.utc))
        user = llamar.llamadas[0][1]
        self.assertIn("[18/11 21:50] CLIENTE: 7x3 gris", user)
        self.assertIn("NUEVO MENSAJE DEL CLIENTE (sábado 21/11 12:20)", user)


class PartesPropiasTest(unittest.TestCase):
    def test_partes_de_una_respuesta_dividida_son_del_agente(self):
        # Prueba del 2026-11-21: «Buenas tardes.» enviado en partes pausó el chat.
        from zero.config import WHATSAPP_HUMAN_DELIVERY as cfg
        from zero.orchestrator import _agent_sent_texts
        from zero.whatsapp_format import format_whatsapp_reply, split_whatsapp_parts
        texto = ("Buenas tardes.\n\nLe envío nuestro catálogo de bordes de piscina.\n\n"
                 "¿Qué medidas tiene su piscina (largo y ancho)? Así le preparamos el presupuesto.")
        conocidos = _agent_sent_texts([{"role": "agent", "text": texto}])
        partes = split_whatsapp_parts(format_whatsapp_reply(texto), cfg["max_parts"], cfg["min_split_chars"])
        self.assertEqual(len(partes), 3)
        for parte in partes:
            self.assertIn(" ".join(parte.split()), conocidos)
        self.assertNotIn("Sí, se lo envío hoy", conocidos)
        self.assertEqual(_agent_sent_texts([{"role": "lead", "text": texto}]), set())


if __name__ == "__main__":
    unittest.main()
