"""Cargos del agente general de WhatsApp (config.CARGOS_AGENTE): Ventas y Atención.

Ventas es el comportamiento de siempre; Atención prioriza FAQ y ficha, deriva reclamos y
consultas de pedidos, y no empuja a cotizar. PoolEdge (`losetaschile`) es siempre Ventas.
"""
import importlib.util
import json
import re
import unittest
from pathlib import Path
from unittest import mock

from zero import config
from zero import prueba_calidad as pc
from zero.agents import build_agents
from zero.client_data import client_data, default_cargo, effective_cargo
from zero.memory import SessionMemory
from zero.onboarding import checklist
from zero.orchestrator import Zero

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "ensayo_onboarding_cargos", REPO / "scripts" / "ensayo_onboarding.py")
ensayo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ensayo)
CLIENTE = config.ENSAYO_CLIENTE


class _Backend:
    def __init__(self, reply="Claro, te ayudo.", intent="info"):
        self.reply, self.intent, self.prompts, self.systems = reply, intent, [], []

    def complete(self, system, user, model, max_tokens=4096):
        # Las instrucciones de la tarea; el prompt de sistema, aparte.
        self.prompts.append(json.loads(user)["instructions"])
        self.systems.append(str(system))
        return json.dumps({"result": {"reply": self.reply, "intent": self.intent}})


def _zero(client, profile=None, backend=None):
    mem = SessionMemory(None)
    mem.register_client(client, "STARTER")
    if profile is not None:
        mem.set_client_agent_profile(client, profile)
    backend = backend or _Backend()
    return Zero(build_agents(backend=backend, mock=False), memory=mem), backend, mem


def _guardar(client, mem, **kw):
    import api
    with mock.patch.object(api, "make_memory", return_value=mem):
        return api.set_agent_profile(client, api.AgentProfileBody(**kw))


class ResolucionDelCargo(unittest.TestCase):
    def test_default_es_ventas(self):
        self.assertEqual(config.CARGO_DEFAULT, "ventas")
        self.assertEqual(default_cargo("tienda"), "ventas")
        self.assertEqual(effective_cargo("tienda", {}), "ventas")
        self.assertEqual(effective_cargo("tienda", None), "ventas")

    def test_el_perfil_elige_el_cargo(self):
        self.assertEqual(effective_cargo("tienda", {"cargo": "atencion"}), "atencion")

    def test_cargo_desconocido_cae_al_default(self):
        self.assertEqual(effective_cargo("tienda", {"cargo": "retencion"}), "ventas")

    def test_pooledge_es_siempre_ventas(self):
        self.assertEqual(config.CARGO_POR_CLIENTE["losetaschile"], "ventas")
        self.assertEqual(effective_cargo("losetaschile", {"cargo": "atencion"}), "ventas")

    def test_cada_cargo_trae_todo_su_preset(self):
        claves = {"nombre", "identidad", "instrucciones", "deriva", "precios", "manual", "quote_mode_degradado",
                  "avisos_derivacion", "requisitos_alta", "prueba_calidad"}
        for nombre, preset in config.CARGOS_AGENTE.items():
            self.assertEqual(set(preset), claves, nombre)
            self.assertEqual(set(preset["prueba_calidad"]),
                             {"precio", "stock", "faq", "reclamo", "pedido", "sin_empuje"}, nombre)


class PromptPorCargo(unittest.TestCase):
    def _prompt(self, client, profile, mensaje="¿hacen despacho a regiones?"):
        zero, be, _ = _zero(client, profile)
        zero.converse_result(client, mensaje)
        return be.prompts[-1]

    def test_ventas_conserva_el_empuje_comercial_de_siempre(self):
        prompt = self._prompt("tienda", {})
        self.assertIn("ofrece cotizar con una persona", prompt)
        self.assertIn("Puedes decir el precio unitario", prompt)

    def test_atencion_no_empuja_a_cotizar(self):
        prompt = self._prompt("tienda", {"cargo": "atencion"})
        self.assertIn("Tu cargo es atención al cliente", prompt)
        self.assertIn("No empujes a comprar ni ofrezcas cotizar", prompt)
        self.assertNotIn("ofrece cotizar con una persona", prompt)
        self.assertNotIn("vendedor", prompt)
        # Puede dar el precio unitario del catálogo si se lo preguntan.
        self.assertIn("puedes decir su precio unitario", prompt)

    def test_atencion_deriva_pedidos_y_reclamos_sin_inventar_estados(self):
        prompt = self._prompt("tienda", {"cargo": "atencion"})
        self.assertIn("estado de un pedido", prompt)
        self.assertIn("nunca inventes un estado ni un plazo", prompt)
        self.assertIn("intent handoff", prompt)

    def test_atencion_en_modo_manual_sin_cotizar(self):
        prompt = self._prompt("tienda", {"cargo": "atencion", "quote_mode": "manual"})
        self.assertIn("No entregues montos", prompt)
        self.assertNotIn("ofrece cotizar", prompt)

    def test_el_prompt_base_conserva_la_identidad_de_vendedor(self):
        """Revisión de #108: el prompt base es el de siempre; solo Atención cambia la identidad."""
        texto = (REPO / "prompts" / "concierge-whatsapp-local.md").read_text(encoding="utf-8")
        self.assertTrue(texto.startswith(config.CONCIERGE_IDENTIDAD_VENDEDOR))
        self.assertEqual(config.CONCIERGE_IDENTIDAD_VENDEDOR,
                         "Eres el vendedor del equipo comercial indicado en `data.vendor.name`.")

    def _sistema(self, client, profile):
        zero, be, _ = _zero(client, profile)
        zero.agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"
        zero.converse_result(client, "¿hacen despacho a regiones?")
        return be.systems[-1], be.prompts[-1]

    def test_cliente_sin_cargo_queda_como_antes(self):
        """Sin cargo guardado: identidad de vendedor en el sistema y ninguna frase de cargo."""
        sistema, prompt = self._sistema("tienda", {})
        base = (REPO / "prompts" / "concierge-whatsapp-local.md").read_text(encoding="utf-8")
        self.assertTrue(sistema.startswith(base))
        self.assertIn(config.CONCIERGE_IDENTIDAD_VENDEDOR, sistema)
        self.assertTrue(prompt.startswith("Responde el mensaje entrante del lead, en su idioma, "
                                          "breve y útil."), prompt)
        self.assertNotIn("Tu cargo", prompt)
        # El texto de precios de main, tal cual.
        self.assertIn("Puedes decir el precio unitario de cualquier producto del catálogo de la "
                      "ficha, tal como figura, y los costos fijos que la ficha declara (por "
                      "ejemplo, el despacho), tal como figuran. Nunca inventes un precio: si el "
                      "producto no está en el catálogo, no des ningún monto y ofrece consultarlo "
                      "con una persona. No calcules totales, subtotales ni presupuestos de varias "
                      "unidades; si piden varias unidades o un presupuesto, pide los datos "
                      "imprescindibles y ofrece cotizar con una persona.", prompt)

    def test_atencion_cambia_la_identidad_del_prompt_base(self):
        sistema, _ = self._sistema("tienda", {"cargo": "atencion"})
        self.assertNotIn(config.CONCIERGE_IDENTIDAD_VENDEDOR, sistema)
        self.assertNotIn("vendedor", sistema.split("\n", 1)[0])
        self.assertTrue(sistema.startswith(config.CARGOS_AGENTE["atencion"]["identidad"]))

    def test_pooledge_por_converse_result_recibe_el_prompt_de_siempre(self):
        """PoolEdge cae por converse_result (simulador o modo no conduce): el sistema es el
        prompt base tal cual y no se agrega ninguna frase de cargo."""
        mem = SessionMemory(None)
        ensayo.dar_de_alta(mem, "losetaschile")
        be = _Backend()
        zero = Zero(build_agents(backend=be, mock=False), memory=mem)
        zero.agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"
        zero.converse_result("losetaschile", "tienen garantía?", lead={}, history=[])
        base = (REPO / "prompts" / "concierge-whatsapp-local.md").read_text(encoding="utf-8")
        self.assertEqual(be.systems[-1], base)
        for preset in config.CARGOS_AGENTE.values():
            for clave in ("instrucciones", "deriva"):
                if preset[clave]:
                    self.assertNotIn(preset[clave], be.prompts[-1])

    def _instrucciones_pooledge(self, profile, mensaje):
        from zero.contracts import AgentResponse
        mem = SessionMemory(None)
        ensayo.dar_de_alta(mem, "losetaschile")
        mem.set_client_agent_profile("losetaschile",
                                     {**mem.get_client_agent_profile("losetaschile"), **profile})
        zero = Zero({"CONCIERGE": mock.Mock(prompt_file="concierge-whatsapp-local.md")}, memory=mem)
        r = AgentResponse("t", "CONCIERGE", "done", {"reply": "ok", "intent": "info"})
        with mock.patch.object(zero, "dispatch", return_value=r) as d:
            zero.converse_result("losetaschile", mensaje, lead={}, history=[])
        return d.call_args.args[1].instructions

    def test_pooledge_ignora_el_cargo_del_perfil(self):
        # La suite pone PoolEdge en modo «flujo» (pasa por converse_result): aun así, un
        # `cargo` guardado en su perfil no cambia nada de lo que recibe el modelo.
        for mensaje in ("tienen garantía?", "¿trabajan los domingos?"):
            with self.subTest(mensaje=mensaje):
                sin = self._instrucciones_pooledge({}, mensaje)
                con = self._instrucciones_pooledge({"cargo": "atencion"}, mensaje)
                self.assertEqual(sin, con)
                self.assertNotIn("atención al cliente", con)

    def test_pooledge_en_produccion_no_pasa_por_las_instrucciones_de_cargo(self):
        from zero.crm import CRM
        mem = SessionMemory(None)
        mem.register_client("losetaschile", "STARTER")
        mem.set_client_agent_profile("losetaschile", {"whatsapp_number": "56911111111",
                                                      "response_mode": "automatic",
                                                      "cargo": "atencion"})
        crm = CRM(None)
        crm.upsert("losetaschile", {"phone": "56900000009", "source": "test"})
        zero = Zero({"CONCIERGE": mock.Mock(prompt_file="concierge-whatsapp-local.md")},
                    memory=mem, crm=crm)
        zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "t"})
        with mock.patch.dict(config.LOSETASCHILE_AGENT, {"modo": "conduce"}), \
                mock.patch("zero.losetas_agent.responder",
                           return_value={"reply": "Hola", "intent": "general",
                                         "agent_led": True}) as propio, \
                mock.patch("zero.orchestrator._instrucciones_cargo") as cargo, \
                mock.patch.object(zero, "converse_result") as generico:
            zero.handle_inbound("56900000009", "tienen garantía?", to_phone_id="56911111111")
        propio.assert_called_once()
        cargo.assert_not_called()
        generico.assert_not_called()


class ApiPerfil(unittest.TestCase):
    def setUp(self):
        self.mem = SessionMemory(None)
        self.mem.register_client("tienda", "STARTER")

    def test_el_default_no_se_guarda(self):
        r = _guardar("tienda", self.mem, tone="cercano", cargo="ventas")
        self.assertNotIn("cargo", r["profile"])

    def test_guardar_otro_cargo_si_se_persiste(self):
        r = _guardar("tienda", self.mem, cargo="atencion")
        self.assertEqual(r["profile"]["cargo"], "atencion")

    def test_guardar_sin_cargo_conserva_el_guardado(self):
        # El dashboard de hoy no envía `cargo`: guardar el tono no puede borrarlo.
        _guardar("tienda", self.mem, cargo="atencion")
        r = _guardar("tienda", self.mem, tone="formal")
        self.assertEqual(r["profile"]["cargo"], "atencion")
        self.assertEqual(self.mem.get_client_agent_profile("tienda")["cargo"], "atencion")

    def test_volver_a_ventas_explicito_se_respeta(self):
        _guardar("tienda", self.mem, cargo="atencion")
        r = _guardar("tienda", self.mem, cargo="ventas")
        self.assertEqual(effective_cargo("tienda", r["profile"]), "ventas")

    def test_cargo_invalido_se_rechaza(self):
        import api
        with self.assertRaises(Exception):
            api.AgentProfileBody(cargo="retencion")

    def test_cargo_invalido_guardado_no_se_reescribe(self):
        self.mem.set_client_agent_profile("tienda", {"cargo": "retencion"})
        r = _guardar("tienda", self.mem, tone="x")
        self.assertNotIn("cargo", r["profile"])

    def test_pooledge_nunca_guarda_cargo(self):
        mem = SessionMemory(None)
        mem.register_client("losetaschile", "STARTER")
        r = _guardar("losetaschile", mem, cargo="atencion")
        self.assertNotIn("cargo", r["profile"])
        # Se ignora, pero no en silencio (revisión de #108).
        self.assertEqual(len(r["avisos"]), 1)
        self.assertIn("fijo", r["avisos"][0])

    def test_pooledge_sin_cargo_en_el_cuerpo_no_avisa(self):
        mem = SessionMemory(None)
        mem.register_client("losetaschile", "STARTER")
        self.assertNotIn("avisos", _guardar("losetaschile", mem, tone="x"))
        self.assertNotIn("avisos", _guardar("tienda", self.mem, cargo="atencion"))

    def test_get_devuelve_el_cargo_efectivo(self):
        import api
        _guardar("tienda", self.mem, cargo="atencion")
        mem_p = SessionMemory(None)
        mem_p.register_client("losetaschile", "STARTER")
        mem_p.set_client_agent_profile("losetaschile", {"cargo": "atencion"})
        for cid, mem, esperado in (("tienda", self.mem, "atencion"),
                                   ("losetaschile", mem_p, "ventas")):
            with mock.patch.object(api, "make_memory", return_value=mem):
                self.assertEqual(api.get_agent_profile(cid)["cargo_efectivo"], esperado, cid)


class ChecklistPorCargo(unittest.TestCase):
    def _obligatorios(self, profile):
        mem = SessionMemory(None)
        mem.register_client("tienda", "STARTER")
        if profile:
            mem.set_client_agent_profile("tienda", profile)
        return {i["clave"] for i in checklist(mem, "tienda", True)["items"] if i["obligatorio"]}

    def test_ventas_exige_catalogo(self):
        self.assertEqual(self._obligatorios({}), set(config.ONBOARDING_CHECKLIST_REQUIRED))
        self.assertIn("catalogo", self._obligatorios({}))

    def test_atencion_exige_ficha_y_faq_no_catalogo(self):
        req = self._obligatorios({"cargo": "atencion"})
        self.assertIn("ficha", req)
        self.assertIn("faq", req)
        self.assertNotIn("catalogo", req)


class PruebaCalidadPorCargo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mem = SessionMemory(None)
        ensayo.dar_de_alta(cls.mem, CLIENTE)
        cls.datos = client_data(cls.mem, CLIENTE)

    def _tipos(self, casos):
        out = {}
        for c in casos:
            out[c["tipo"]] = out.get(c["tipo"], 0) + 1
        return out

    def test_ventas_igual_que_siempre(self):
        casos = pc.generar_preguntas(self.datos)
        self.assertEqual(casos, pc.generar_preguntas(self.datos, "ventas"))
        tipos = self._tipos(casos)
        self.assertNotIn("reclamo", tipos)
        self.assertNotIn("pedido", tipos)
        self.assertEqual(tipos["precio"], config.PRUEBA_CALIDAD_N_PRECIO)
        self.assertFalse(any("no_contiene" in c["esp"] for c in casos))

    def test_atencion_mas_faq_reclamo_y_pedido_derivados(self):
        casos = pc.generar_preguntas(self.datos, "atencion")
        tipos = self._tipos(casos)
        ventas = self._tipos(pc.generar_preguntas(self.datos, "ventas"))
        self.assertGreater(tipos["faq"], ventas["faq"])
        self.assertLess(tipos["precio"], ventas["precio"])
        for tipo in ("reclamo", "pedido"):
            caso = next(c for c in casos if c["tipo"] == tipo)
            self.assertTrue(caso["esp"]["persona"], tipo)

    def test_atencion_marca_el_empuje_a_cotizar(self):
        caso = next(c for c in pc.generar_preguntas(self.datos, "atencion") if c["tipo"] == "faq")
        empuja = {"reply": "Sí, despachamos. ¿Te preparo un presupuesto?", "intent": "info"}
        self.assertEqual(pc.evaluar(caso, empuja, pc.catalogo_filas(self.datos),
                                    self.datos.knowledge(), "precios")["veredicto"], "revisar")

    def test_el_patron_de_empuje_no_marca_respuestas_neutras(self):
        patron = re.compile(config.PRUEBA_CALIDAD_EMPUJE_COTIZAR)
        self.assertIsNone(patron.search("Despachamos a todo Chile en 3 a 5 días hábiles."))
        self.assertIsNotNone(patron.search("¿Quieres que te cotice?"))
        self.assertIsNotNone(patron.search("¿Te preparo un presupuesto?"))
        self.assertIsNotNone(patron.search("¿Le cotizo los martillos?"))
        for neutra in ("El despacho se cotiza según la comuna.",
                       "Una persona del equipo lo cotiza y te responde por aquí.",
                       "Una persona del equipo le cotizará el pedido.",
                       "Le cotiza el equipo por este chat."):
            self.assertIsNone(patron.search(neutra), neutra)

    def test_reclamo_sin_handoff_no_pasa(self):
        caso = next(c for c in pc.generar_preguntas(self.datos, "atencion") if c["tipo"] == "reclamo")
        mal = pc.evaluar(caso, {"reply": "Lamento lo ocurrido.", "intent": "general"},
                         pc.catalogo_filas(self.datos), self.datos.knowledge(), "precios")
        bien = pc.evaluar(caso, {"reply": "Lo revisa una persona del equipo.", "intent": "handoff"},
                          pc.catalogo_filas(self.datos), self.datos.knowledge(), "precios")
        self.assertEqual(mal["veredicto"], "revisar")
        self.assertEqual(bien["veredicto"], "ok")

    def test_el_ensayo_usa_los_casos_del_cargo(self):
        datos = ensayo.casos_de_cargo(self.mem, CLIENTE, "atencion")
        self.assertEqual(datos["conversaciones"], [])
        self.assertIn("pedido", {c["tipo"] for c in datos["preguntas"]})

    def test_el_ensayo_con_cargo_respeta_casos(self):
        """--cargo y --casos juntos: los casos del cargo pasan por filtrar_casos."""
        todos = ensayo.casos_de_cargo(self.mem, CLIENTE, "atencion")["preguntas"]
        elegidos = ",".join(q["id"] for q in todos[:2])
        datos = ensayo.casos_de_cargo(self.mem, CLIENTE, "atencion", elegidos)
        self.assertEqual([q["id"] for q in datos["preguntas"]], [q["id"] for q in todos[:2]])
        with self.assertRaises(SystemExit):
            ensayo.casos_de_cargo(self.mem, CLIENTE, "atencion", "zz99")

    def test_correr_con_cargo_y_casos_filtra(self):
        """El camino de correr(): con --cargo, --casos no se ignora en silencio."""
        fuente = (REPO / "scripts" / "ensayo_onboarding.py").read_text(encoding="utf-8")
        self.assertIn('casos_de_cargo(memoria, cliente, cargo, getattr(args, "casos", None))', fuente)

    def test_el_script_de_prueba_usa_el_cargo_efectivo(self):
        fuente = (REPO / "scripts" / "prueba_calidad_cliente.py").read_text(encoding="utf-8")
        self.assertIn("effective_cargo(cliente", fuente)
        self.assertIn("generar_preguntas(datos, cargo)", fuente)


class AtencionNoAdjuntaPresupuestos(unittest.TestCase):
    """Revisión de #108: en Atención, «automatic» se degrada a «precios» (config)."""
    MENSAJE = "quiero 2 alicate universal 8 pulgadas"

    def _converse(self, profile):
        mem = SessionMemory(None)
        ensayo.dar_de_alta(mem, CLIENTE)
        mem.set_client_agent_profile(CLIENTE, {**mem.get_client_agent_profile(CLIENTE), **profile})
        be = _Backend()
        zero = Zero(build_agents(backend=be, mock=False), memory=mem)
        with mock.patch("zero.presupuestos.activos", return_value=False):
            out = zero.converse_result(CLIENTE, self.MENSAJE, lead={}, history=[])
        return out, be.prompts[-1]

    def test_la_politica_esta_en_config(self):
        self.assertEqual(config.CARGOS_AGENTE["atencion"]["quote_mode_degradado"],
                         {"automatic": "precios"})
        self.assertEqual(config.CARGOS_AGENTE["ventas"]["quote_mode_degradado"], {})

    def test_modo_efectivo(self):
        from zero.client_data import effective_quote_mode
        self.assertEqual(effective_quote_mode("tienda", {"quote_mode": "automatic",
                                                         "cargo": "atencion"}), "precios")
        self.assertEqual(effective_quote_mode("tienda", {"quote_mode": "automatic"}), "automatic")
        self.assertEqual(effective_quote_mode("tienda", {"quote_mode": "manual",
                                                         "cargo": "atencion"}), "manual")

    def test_ventas_en_automatic_sigue_adjuntando_el_presupuesto(self):
        out, prompt = self._converse({"quote_mode": "automatic"})
        self.assertIn("quote", out)
        self.assertIn("presupuesto ya calculado", prompt)

    def test_atencion_en_automatic_no_adjunta_presupuesto(self):
        out, prompt = self._converse({"quote_mode": "automatic", "cargo": "atencion"})
        self.assertNotIn("quote", out)
        self.assertNotIn("presupuesto ya calculado", prompt)
        self.assertIn("puedes decir su precio unitario", prompt)


class CheckReplyEmpujeEnAtencion(unittest.TestCase):
    """Revisión de #108: el patrón de empuje de la prueba de calidad vale en producción."""
    EMPUJE = "Claro, te cotizo altiro los martillos."

    @staticmethod
    def _zero(profile, backend):
        zero, be, mem = _zero("tienda", profile, backend)
        zero.agents["CONCIERGE"].prompt_file = "concierge-whatsapp-local.md"  # como en producción
        return zero, be, mem

    def test_check_reply_marca_el_patron(self):
        from zero.agent_rules import check_reply
        r = {"reply": self.EMPUJE, "intent": "info"}
        self.assertEqual(check_reply(r), [])
        fallas = check_reply(r, prohibidos=[config.PRUEBA_CALIDAD_EMPUJE_COTIZAR])
        self.assertEqual(len(fallas), 1)
        self.assertIn("empujó a cotizar", fallas[0])

    def test_una_derivacion_con_handoff_no_se_marca(self):
        from zero.agent_rules import check_reply
        texto = "Con gusto le preparo un presupuesto: una persona del equipo lo revisa y le escribe."
        prohibidos = [config.PRUEBA_CALIDAD_EMPUJE_COTIZAR]
        self.assertEqual(check_reply({"reply": texto, "intent": "handoff"}, prohibidos=prohibidos), [])
        self.assertEqual(len(check_reply({"reply": texto, "intent": "info"}, prohibidos=prohibidos)), 1)

    def test_atencion_reintenta_y_luego_deriva(self):
        zero, be, _ = self._zero({"cargo": "atencion"}, _Backend(reply=self.EMPUJE))
        out = zero.converse_result("tienda", "tienen martillos?")
        self.assertEqual(len(be.prompts), 2)                       # reintento
        self.assertIn("empujó a cotizar", be.prompts[1])
        self.assertEqual(out["intent"], "handoff")
        self.assertEqual(out["reply"], "")

    def test_atencion_con_reintento_limpio_contesta(self):
        class _Corrige(_Backend):
            def complete(self, system, user, model, max_tokens=4096):
                self.reply = self.reply if not self.prompts else "Sí, tenemos martillos."
                return super().complete(system, user, model, max_tokens)
        zero, be, _ = self._zero({"cargo": "atencion"}, _Corrige(reply=self.EMPUJE))
        out = zero.converse_result("tienda", "tienen martillos?")
        self.assertEqual(out["reply"], "Sí, tenemos martillos.")

    def test_ventas_no_aplica_el_patron(self):
        zero, be, _ = self._zero({}, _Backend(reply=self.EMPUJE))
        out = zero.converse_result("tienda", "tienen martillos?")
        self.assertEqual(len(be.prompts), 1)
        self.assertEqual(out["reply"], self.EMPUJE)


class AvisoDeDerivacionPorCargo(unittest.TestCase):
    def test_atencion_tiene_avisos_propios_y_ventas_los_de_siempre(self):
        self.assertIsNone(config.CARGOS_AGENTE["ventas"]["avisos_derivacion"])
        avisos = config.CARGOS_AGENTE["atencion"]["avisos_derivacion"]
        self.assertTrue(avisos)
        for aviso in avisos:
            self.assertIn("atención", aviso)
            self.assertNotRegex(aviso, r"\d")


if __name__ == "__main__":
    unittest.main()
