"""La ficha completa llega al agente de WhatsApp (2026-12-19).

En el ensayo el agente negó productos que sí estaban en el catálogo: la ficha se recortaba a
1600 caracteres por palabras del mensaje y los seguimientos o las cotizaciones de varios
ítems la perdían. Casos tomados del ensayo (k03 t2, c01, c02, k01 t2, g02) con el negocio
ficticio de `tests/fixtures/ensayo/`. PoolEdge conserva su recorte.
"""
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

from zero import config
from zero.client_data import client_data
from zero.contracts import AgentResponse
from zero.memory import SessionMemory
from zero.orchestrator import Zero
from zero.whatsapp_context import select_knowledge

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("ensayo_ficha", REPO / "scripts" / "ensayo_onboarding.py")
ensayo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ensayo)

CLIENTE = config.ENSAYO_CLIENTE


def _agente(client=CLIENTE):
    memory = SessionMemory(None)
    ensayo.dar_de_alta(memory, CLIENTE)
    if client != CLIENTE:
        memory.register_client(client, "STARTER")
        memory.set_client_knowledge(client, client_data(memory, CLIENTE).knowledge())
    zero = Zero({"CONCIERGE": mock.Mock(prompt_file="concierge-whatsapp-local.md")}, memory=memory)
    return zero, memory


def _ficha_enviada(zero, client, mensaje, historial=None):
    """La ficha que recibió el modelo (task.data["knowledge"])."""
    respuesta = AgentResponse("t", "CONCIERGE", "done", {"reply": "Le ayudo con eso.", "intent": "info"})
    with mock.patch.object(zero, "dispatch", return_value=respuesta) as dispatch:
        zero.converse_result(client, mensaje, lead={}, history=historial or [])
    return dispatch.call_args.args[1].data["knowledge"]


def _turnos(*pares):
    out = []
    for lead, agente in pares:
        out += [{"role": "lead", "text": lead}, {"role": "agent", "text": agente}]
    return out


class FichaCompleta(unittest.TestCase):
    def setUp(self):
        self.zero, self.memory = _agente()

    def test_la_ficha_del_ensayo_cabe_entera_bajo_el_tope(self):
        ficha = client_data(self.memory, CLIENTE).knowledge()
        self.assertLessEqual(len(ficha), config.WHATSAPP_FICHA_MAX_CHARS)
        self.assertEqual(_ficha_enviada(self.zero, CLIENTE, "hola"), ficha)

    def test_k03_seguimiento_sin_nombrar_el_producto(self):
        historial = _turnos(("quiero comprar tornillos para madera",
                             "Tenemos tornillos para madera 6x2 a $3.490 la caja. ¿Cuántas necesitas?"))
        ficha = _ficha_enviada(self.zero, CLIENTE, "ya, y cuánto serían 2 cajas?", historial)
        self.assertIn("Tornillos para madera 6x2", ficha)

    def test_c01_c02_cotizaciones_de_varios_items(self):
        for mensaje, productos in (
                ("cotízame 2 martillos de carpintero, 1 alicate universal y 3 cintas métricas",
                 ("Martillo de carpintero", "Alicate universal", "Cinta métrica 5 m")),
                ("necesito 4 galones de pintura látex blanco, 2 brochas de 3 pulgadas y 1 rodillo de lana",
                 ("Pintura látex blanco", "Brocha 3 pulgadas", "Rodillo de lana"))):
            ficha = _ficha_enviada(self.zero, CLIENTE, mensaje)
            for producto in productos:
                with self.subTest(producto=producto):
                    self.assertIn(producto, ficha)

    def test_k01_g02_preguntas_que_no_nombran_la_seccion(self):
        self.assertIn("Pintura látex blanco 1 galón",
                      _ficha_enviada(self.zero, CLIENTE, "necesito pintar mi pieza, qué me recomiendan?"))
        self.assertIn("Garantía",
                      _ficha_enviada(self.zero, CLIENTE, "compré un alicate y se me quebró, me lo cambian?"))

    def test_antes_el_recorte_perdia_estos_productos(self):
        """Demuestra el defecto: con el recorte de 1600 los productos no llegaban."""
        ficha = client_data(self.memory, CLIENTE).knowledge()
        recortada = select_knowledge(ficha, "ya, y cuánto serían 2 cajas?", max_chars=1600)
        self.assertNotIn("Tornillos para madera 6x2", recortada)


class FichaSobreElTope(unittest.TestCase):
    def _enviado(self, zero, mensaje, historial):
        respuesta = AgentResponse("t", "CONCIERGE", "done", {"reply": "Le ayudo.", "intent": "info"})
        with mock.patch("zero.orchestrator.WHATSAPP_FICHA_MAX_CHARS", 2500), \
                mock.patch.object(zero, "dispatch", return_value=respuesta) as dispatch:
            zero.converse_result(CLIENTE, mensaje, lead={}, history=historial)
        return dispatch.call_args.args[1].data

    def test_sobre_el_tope_la_parte_fija_no_cambia_y_lo_relevante_va_aparte(self):
        """La parte que va al sistema (cacheada) es la misma en cada turno; lo de fuera del
        tope que viene al caso llega por turno en knowledge_extra, con los últimos turnos."""
        zero, memory = _agente()
        ficha = client_data(memory, CLIENTE).knowledge()
        historial = _turnos(("quiero comprar tornillos para madera", "¿Cuántas cajas necesitas?"))
        data = self._enviado(zero, "ya, y cuánto serían 2 cajas?", historial)
        otro = self._enviado(zero, "tienen pintura?", [])
        self.assertLessEqual(len(data["knowledge"]), 2500)
        self.assertLess(len(data["knowledge"]), len(ficha))
        self.assertEqual(data["knowledge"], otro["knowledge"])          # estable entre turnos
        self.assertNotIn("Tornillos para madera 6x2", data["knowledge"])
        self.assertIn("Tornillos para madera 6x2", data["knowledge_extra"])  # por el turno anterior
        self.assertLessEqual(len(data["knowledge_extra"]), config.WHATSAPP_FICHA_EXTRA_CHARS)


    def test_sin_nada_afin_fuera_del_tope_no_va_extra(self):
        zero, _ = _agente()
        data = self._enviado(zero, "hola", [])
        self.assertNotIn("knowledge_extra", data)

    def test_un_monto_que_solo_esta_fuera_del_tope_se_puede_citar(self):
        """En modo «precios» un costo de la ficha es dato, no invento, aunque llegue por
        knowledge_extra (revisión de #106)."""
        memory = SessionMemory(None)
        memory.register_client("ficha_larga", "STARTER")
        relleno = "\n\n".join(f"Dato general {i}: texto de relleno sin montos." for i in range(40))
        memory.set_client_knowledge("ficha_larga", relleno + "\n\nArmado a domicilio: cuesta $12.345.")
        memory.set_client_agent_profile("ficha_larga", {"quote_mode": "precios"})
        zero = Zero({"CONCIERGE": mock.Mock(prompt_file="concierge-whatsapp-local.md")}, memory=memory)
        respuesta = AgentResponse("t", "CONCIERGE", "done",
                                  {"reply": "El armado a domicilio cuesta $12.345.", "intent": "info"})
        with mock.patch("zero.orchestrator.WHATSAPP_FICHA_MAX_CHARS", 1500), \
                mock.patch.object(zero, "dispatch", return_value=respuesta) as dispatch:
            out = zero.converse_result("ficha_larga", "cuánto cuesta el armado a domicilio?",
                                       lead={}, history=[])
        data = dispatch.call_args.args[1].data
        self.assertNotIn("12.345", data["knowledge"])
        self.assertIn("12.345", data["knowledge_extra"])
        self.assertEqual(dispatch.call_count, 1)                 # sin reintento
        self.assertEqual(out["reply"], "El armado a domicilio cuesta $12.345.")


class PoolEdgeConservaSuRecorte(unittest.TestCase):
    def test_poolEdge_recibe_el_mismo_recorte_de_antes(self):
        """Si PoolEdge cae en converse_result (modo «flujo», tope del plan, simulador), la
        ficha se recorta exactamente como antes."""
        zero, memory = _agente("losetaschile")
        ficha = client_data(memory, "losetaschile").knowledge()
        for mensaje in ("¿trabajan los domingos?", "tienen garantía?", "qué formas de pago aceptan?"):
            with self.subTest(mensaje=mensaje):
                enviada = _ficha_enviada(zero, "losetaschile", mensaje)
                self.assertEqual(enviada, select_knowledge(ficha, mensaje, max_chars=1600))
                self.assertLess(len(enviada), len(ficha))

    def test_poolEdge_en_modo_conduce_responde_con_su_agente_y_no_con_converse_result(self):
        """En producción PoolEdge está en «conduce» (la suite lo pone en «flujo» en
        tests/__init__.py para los tests heredados): responde losetas_agent."""
        from zero.crm import CRM
        memory = SessionMemory(None)
        memory.register_client("losetaschile", "STARTER")
        memory.set_client_agent_profile("losetaschile", {"whatsapp_number": "56911111111",
                                                         "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": "56900000009", "source": "test"})
        zero = Zero({"CONCIERGE": mock.Mock(prompt_file="concierge-whatsapp-local.md")},
                    memory=memory, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "t"})
        with mock.patch.dict(config.LOSETASCHILE_AGENT, {"modo": "conduce"}), \
                mock.patch("zero.losetas_agent.responder",
                           return_value={"reply": "Hola", "intent": "general", "agent_led": True}) as propio, \
                mock.patch.object(zero, "converse_result") as generico:
            zero.handle_inbound("56900000009", "¿trabajan los domingos?", to_phone_id="56911111111")
        propio.assert_called_once()
        generico.assert_not_called()


if __name__ == "__main__":
    unittest.main()
