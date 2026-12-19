"""Planes del agente de WhatsApp: cupos mensuales, tope diario y motor Opus (2026-12-19).

Sin red: el modelo, el aviso al dueño y la entrega se simulan.
"""
import copy
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from zero import config, consumo, planes
from zero.agents import build_agents
from zero.crm import CRM
from zero.memory import SessionMemory
from zero.orchestrator import Zero

UTC = timezone.utc
T0 = datetime(2026, 12, 10, 15, 0, tzinfo=UTC)


def _memoria(cliente="acme", perfil=None):
    m = SessionMemory(None)
    m.register_client(cliente, "STARTER")
    if perfil is not None:
        m.set_client_agent_profile(cliente, perfil)
    return m


def _plan_chico(**cupos):
    """PLANES_WHATSAPP con cupos chicos en pymes, para probar los bordes sin 200 mensajes."""
    planes_cfg = copy.deepcopy(config.PLANES_WHATSAPP)
    planes_cfg["pymes"].update(cupos)
    return mock.patch.object(planes, "PLANES_WHATSAPP", planes_cfg)


class PoliticaTest(unittest.TestCase):
    def test_cuatro_planes_con_las_cifras_de_diego(self):
        p = config.PLANES_WHATSAPP
        self.assertEqual(set(p), {"pymes", "esencial", "ventas", "a_medida"})
        self.assertEqual((p["pymes"]["precio_mensual_clp"], p["pymes"]["implementacion_clp"],
                          p["pymes"]["cupo_conversaciones"], p["pymes"]["cupo_respuestas"],
                          p["pymes"]["tope_diario_usd"]), (79_000, 99_000, 200, 1_000, 1.0))
        self.assertEqual((p["esencial"]["cupo_conversaciones"], p["esencial"]["tope_diario_usd"]),
                         (600, 1.5))
        self.assertEqual((p["ventas"]["cupo_respuestas"], p["ventas"]["tope_diario_usd"]),
                         (6_000, 2.5))
        self.assertEqual((p["a_medida"]["cupo_conversaciones"], p["a_medida"]["tope_diario_usd"]),
                         (None, 2.0))

    def test_tiers_de_leads_siguen_intactos(self):
        self.assertTrue({"STARTER", "GROWTH", "SCALE", "ENTERPRISE"} <= set(config.TIERS))

    def test_cliente_sin_plan_cae_al_default(self):
        self.assertEqual(planes.plan_efectivo(_memoria(), "acme")["plan"], config.PLAN_WHATSAPP_DEFAULT)
        self.assertEqual(planes.plan_efectivo(_memoria(perfil={"plan": "inventado"}), "acme")["plan"],
                         config.PLAN_WHATSAPP_DEFAULT)

    def test_plan_del_perfil(self):
        m = _memoria(perfil={"plan": "ventas"})
        self.assertEqual(planes.plan_efectivo(m, "acme")["tope_diario_usd"], 2.5)


class ConversacionesTest(unittest.TestCase):
    def test_ventana_de_24h_por_contacto(self):
        m = _memoria()
        self.assertIsNone(planes.admitir(m, "acme", "c1", controlar_tope=False, ahora=T0))
        # Dentro de la ventana no abre otra, ni con 23 h 59 min.
        planes.admitir(m, "acme", "c1", controlar_tope=False, ahora=T0 + timedelta(hours=23, minutes=59))
        self.assertEqual(m.clients["acme"]["uso_whatsapp"]["conversaciones"], 1)
        # A las 24 h exactas la ventana venció: abre otra.
        planes.admitir(m, "acme", "c1", controlar_tope=False, ahora=T0 + timedelta(hours=24))
        self.assertEqual(m.clients["acme"]["uso_whatsapp"]["conversaciones"], 2)
        # Otro contacto abre su propia ventana.
        planes.admitir(m, "acme", "c2", controlar_tope=False, ahora=T0 + timedelta(hours=24))
        self.assertEqual(m.clients["acme"]["uso_whatsapp"]["conversaciones"], 3)

    def test_cambio_de_mes_en_hora_de_chile(self):
        m = _memoria()
        # 02:30 UTC del 1 de enero = 23:30 del 31 de diciembre en Chile (UTC-3): sigue en diciembre.
        planes.admitir(m, "acme", "c1", controlar_tope=False,
                       ahora=datetime(2026, 1, 1, 2, 30, tzinfo=UTC))
        self.assertEqual(m.clients["acme"]["uso_whatsapp"]["mes"], "2025-12")
        # 03:30 UTC = 00:30 del 1 de enero en Chile: mes nuevo, contador en cero y 1 conversación.
        planes.admitir(m, "acme", "c2", controlar_tope=False,
                       ahora=datetime(2026, 1, 1, 3, 30, tzinfo=UTC))
        uso = m.clients["acme"]["uso_whatsapp"]
        self.assertEqual((uso["mes"], uso["conversaciones"]), ("2026-01", 1))

    def test_ventana_abierta_cruza_el_mes_sin_contarse_dos_veces(self):
        m = _memoria()
        planes.admitir(m, "acme", "c1", controlar_tope=False,
                       ahora=datetime(2026, 1, 1, 2, 30, tzinfo=UTC))
        planes.admitir(m, "acme", "c1", controlar_tope=False,
                       ahora=datetime(2026, 1, 1, 4, 0, tzinfo=UTC))
        self.assertEqual(m.clients["acme"]["uso_whatsapp"]["conversaciones"], 0)


class RespuestasTest(unittest.TestCase):
    def test_cuenta_una_por_turno(self):
        m = _memoria()
        for _ in range(3):
            planes.registrar_respuesta(m, "acme", ahora=T0)
        self.assertEqual(planes.estado(m, "acme", ahora=T0)["respuestas"],
                         {"usadas": 3, "cupo": 1_000, "porcentaje": 0.3})


class AvisoYAgotadoTest(unittest.TestCase):
    def test_aviso_al_80_por_ciento_una_sola_vez(self):
        m = _memoria()
        with _plan_chico(cupo_conversaciones=5, cupo_respuestas=None), \
                mock.patch.object(planes, "notify_owner", return_value={"status": "sent"}) as aviso:
            for i in range(5):
                self.assertIsNone(planes.admitir(m, "acme", f"c{i}", controlar_tope=False, ahora=T0))
            # 4 de 5 = 80%: un solo aviso, aunque siga llegando gente.
            self.assertEqual(aviso.call_count, 1)
            self.assertIn("4 de 5 conversaciones", aviso.call_args.args[0])
            # En el mes siguiente el umbral vuelve a avisar.
            planes.admitir(m, "acme", "x", controlar_tope=False, ahora=T0 + timedelta(days=30))
            for i in range(4):
                planes.admitir(m, "acme", f"d{i}", controlar_tope=False, ahora=T0 + timedelta(days=30))
            self.assertEqual(aviso.call_count, 2)

    def test_aviso_que_no_salio_no_marca_el_umbral(self):
        m = _memoria()
        with _plan_chico(cupo_conversaciones=5, cupo_respuestas=None), \
                mock.patch.object(planes, "notify_owner", return_value={"status": "error"}) as aviso:
            for i in range(5):
                planes.admitir(m, "acme", f"c{i}", controlar_tope=False, ahora=T0)
        self.assertEqual(m.clients["acme"]["uso_whatsapp"]["avisos"], [])
        self.assertEqual(aviso.call_count, 1)  # la 5.ª cae dentro del throttle de reintento

    def test_aviso_de_respuestas(self):
        m = _memoria()
        with _plan_chico(cupo_respuestas=10, cupo_conversaciones=None), \
                mock.patch.object(planes, "notify_owner", return_value={"status": "sent"}) as aviso:
            for _ in range(9):
                planes.registrar_respuesta(m, "acme", ahora=T0)
        self.assertEqual(aviso.call_count, 1)
        self.assertIn("8 de 10 respuestas", aviso.call_args.args[0])

    def test_cupo_de_conversaciones_agotado_pero_la_ventana_abierta_sigue(self):
        m = _memoria()
        with _plan_chico(cupo_conversaciones=2, cupo_respuestas=None), \
                mock.patch.object(planes, "notify_owner", return_value={"status": "sent"}):
            planes.admitir(m, "acme", "a", controlar_tope=False, ahora=T0)
            planes.admitir(m, "acme", "b", controlar_tope=False, ahora=T0)
            self.assertIn("conversaciones agotado",
                          planes.admitir(m, "acme", "c", controlar_tope=False, ahora=T0))
            self.assertIsNone(planes.admitir(m, "acme", "a", controlar_tope=False, ahora=T0))
            self.assertEqual(m.clients["acme"]["uso_whatsapp"]["conversaciones"], 2)

    def test_cupo_de_respuestas_agotado_bloquea_a_todos(self):
        m = _memoria()
        with _plan_chico(cupo_respuestas=2, cupo_conversaciones=None), \
                mock.patch.object(planes, "notify_owner", return_value={"status": "sent"}) as aviso:
            planes.admitir(m, "acme", "a", controlar_tope=False, ahora=T0)
            planes.registrar_respuesta(m, "acme", ahora=T0)
            planes.registrar_respuesta(m, "acme", ahora=T0)
            self.assertIn("respuestas agotado", planes.admitir(m, "acme", "a", controlar_tope=False, ahora=T0))
        self.assertEqual(aviso.call_args.kwargs["kind"], "cupo_agotado_acme")
        self.assertEqual(aviso.call_args.kwargs["throttle_minutes"], config.WHATSAPP_AVISO_CUPO_THROTTLE_MIN)


class TopeDiarioTest(unittest.TestCase):
    def test_tope_por_plan(self):
        for plan, tope in (("pymes", 1.0), ("esencial", 1.5), ("ventas", 2.5), ("a_medida", 2.0)):
            m = _memoria(perfil={"plan": plan})
            with mock.patch.object(consumo, "gasto_hoy", return_value=tope - 0.01):
                planes.verificar_tope("acme", m)
            with mock.patch.object(consumo, "gasto_hoy", return_value=tope):
                with self.assertRaises(planes.TopeDiarioAlcanzado):
                    planes.verificar_tope("acme", m)

    def test_admitir_con_tope_alcanzado_avisa_y_no_registra(self):
        m = _memoria()
        with mock.patch.object(consumo, "gasto_hoy", return_value=1.0), \
                mock.patch.object(planes, "notify_owner", return_value={"status": "sent"}) as aviso:
            self.assertIn("Tope diario", planes.admitir(m, "acme", "a", ahora=T0))
        self.assertEqual(aviso.call_args.kwargs["kind"], "tope_diario_plan_acme")
        self.assertEqual(m.clients["acme"]["uso_whatsapp"]["conversaciones"], 0)

    def test_override_de_a_medida(self):
        m = _memoria(perfil={"plan": "a_medida", "plan_override": {
            "cupo_conversaciones": 50, "cupo_respuestas": None, "tope_diario_usd": 4.0}})
        plan = planes.plan_efectivo(m, "acme")
        self.assertEqual((plan["cupo_conversaciones"], plan["cupo_respuestas"], plan["tope_diario_usd"]),
                         (50, None, 4.0))

    def test_override_se_ignora_fuera_de_a_medida(self):
        m = _memoria(perfil={"plan": "pymes", "plan_override": {"tope_diario_usd": 99}})
        self.assertEqual(planes.plan_efectivo(m, "acme")["tope_diario_usd"], 1.0)

    def test_a_medida_sin_override_no_tiene_cupo_y_usa_su_tope(self):
        plan = planes.plan_efectivo(_memoria(perfil={"plan": "a_medida"}), "acme")
        self.assertEqual((plan["cupo_conversaciones"], plan["cupo_respuestas"], plan["tope_diario_usd"]),
                         (None, None, 2.0))


class PoolEdgeTest(unittest.TestCase):
    def test_sigue_a_medida_sin_cupo_y_con_su_tope(self):
        plan = planes.plan_efectivo(_memoria("losetaschile"), "losetaschile")
        self.assertEqual(plan["plan"], "a_medida")
        self.assertIsNone(plan["cupo_conversaciones"])
        self.assertIsNone(plan["cupo_respuestas"])
        self.assertEqual(plan["tope_diario_usd"], config.LOSETASCHILE_AGENT["tope_diario_usd"])
        self.assertEqual(plan["tope_diario_usd"], 1.0)

    def test_el_perfil_no_pisa_el_plan_fijo(self):
        m = _memoria("losetaschile", perfil={"plan": "ventas"})
        self.assertEqual(planes.plan_efectivo(m, "losetaschile")["plan"], "a_medida")

    def test_nunca_se_bloquea_por_cupo(self):
        m = _memoria("losetaschile")
        for i in range(500):
            self.assertIsNone(planes.admitir(m, "losetaschile", f"c{i}", controlar_tope=False, ahora=T0))

    def test_su_tope_sigue_lanzando_la_misma_excepcion(self):
        from zero.losetas_agent import TopeDiarioAlcanzado
        self.assertIs(TopeDiarioAlcanzado, planes.TopeDiarioAlcanzado)


class FlujoEntranteTest(unittest.TestCase):
    """handle_inbound: con el cupo agotado el modelo no se llama y el mensaje va a atención."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.memory = SessionMemory(str(Path(self.tmp.name) / "state.json"))
        self.memory.register_client("petlabs", "STARTER")
        self.memory.set_client_agent_profile("petlabs", {
            "whatsapp_number": "56922222222", "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("petlabs", {"phone": "56933333333", "source": "test"})
        self.zero = Zero(build_agents(mock=True), memory=self.memory, crm=crm)
        self.zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web"})

    def inbound(self, text):
        return self.zero.handle_inbound("56933333333", text, to_phone_id="56922222222",
                                        whatsapp_chat_id="56933333333@c.us")

    def test_cupo_agotado_pasa_a_atencion_sin_llamar_al_modelo(self):
        with _plan_chico(cupo_respuestas=1, cupo_conversaciones=None), \
                mock.patch.object(planes, "notify_owner", return_value={"status": "sent"}) as aviso, \
                mock.patch.object(self.zero, "converse_result",
                                  return_value={"reply": "Hola, soy el agente.", "intent": "general"}) as modelo:
            primero = self.inbound("Hola")
            self.assertEqual(primero["delivery"]["status"], "sent")
            self.assertEqual(self.zero.memory.clients["petlabs"]["uso_whatsapp"]["respuestas"], 1)
            self.assertEqual(modelo.call_count, 1)
            segundo = self.inbound("¿Y los precios?")
        self.assertEqual(modelo.call_count, 1)          # el segundo mensaje no llegó al modelo
        self.assertTrue(segundo["manual_review"])
        self.assertEqual(segundo["intent"], "handoff")
        gaps = self.zero.memory.list_knowledge_gaps("petlabs")
        self.assertEqual(len(gaps), 1)
        self.assertIn("Cupo mensual de respuestas agotado", str(gaps[0]))
        self.assertTrue(aviso.called)

    def test_el_contador_sobrevive_a_recargar_la_memoria(self):
        with mock.patch.object(self.zero, "converse_result",
                               return_value={"reply": "Hola.", "intent": "general"}):
            self.inbound("Hola")
        recargada = SessionMemory(self.memory.path)
        uso = recargada.clients["petlabs"]["uso_whatsapp"]
        self.assertEqual((uso["conversaciones"], uso["respuestas"]), (1, 1))


class MotorOpusTest(unittest.TestCase):
    def test_el_agente_general_contesta_con_opus(self):
        import api
        creado = {}

        class Falso:
            def __init__(self, **kw):
                creado.update(kw)
                self.messages = SimpleNamespace(create=lambda **k: creado.setdefault("req", k))

        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "sk-falsa"}), \
                mock.patch("anthropic.Anthropic", Falso):
            agents, modo = api._agents_whatsapp()
        self.assertEqual(modo, "anthropic")
        self.assertEqual(agents["CONCIERGE"].backend.primary.model, "claude-opus-5-5")
        self.assertEqual(config.WHATSAPP_ENGINE["anthropic"]["model"], "claude-opus-5-5")
        self.assertIn("claude-opus-5-5", config.LLM_PRECIOS_USD_POR_MTOK)

    def test_el_consumo_se_anota_a_nombre_del_cliente_del_mensaje(self):
        from zero.backends import AnthropicBackend
        uso = SimpleNamespace(input_tokens=1000, output_tokens=10, cache_creation_input_tokens=0,
                              cache_read_input_tokens=0)
        msg = SimpleNamespace(content=[SimpleNamespace(type="text", text="{}")], usage=uso,
                              stop_reason="end_turn")
        with tempfile.TemporaryDirectory() as d, mock.patch("anthropic.Anthropic") as api:
            api.return_value.messages.create.return_value = msg
            b = AnthropicBackend(api_key="x", model="claude-opus-5-5",
                                 consumo_ruta=Path(d) / "c.jsonl")
            with consumo.a_nombre_de("petlabs"):
                b.complete("s", "u", "claude-opus-5-5")
            b.complete("s", "u", "claude-opus-5-5")
            clientes = [f["cliente"] for f in consumo._filas(None, Path(d) / "c.jsonl")]
        self.assertEqual(clientes, ["petlabs", config.CONSUMO_CLIENTE_DEFAULT])


class FallaAbiertaTest(unittest.TestCase):
    """Un contador roto nunca deja al cliente sin respuesta."""

    def test_estructuras_corruptas_se_reparan(self):
        for roto in ({}, {"mes": "2026-12"}, {"mes": "2026-12", "ventanas": [], "avisos": {},
                                              "conversaciones": "x", "respuestas": -3},
                     "basura", None, {"ventanas": {"c": "no-es-fecha"}}):
            m = _memoria()
            m.clients["acme"]["uso_whatsapp"] = roto
            self.assertIsNone(planes.admitir(m, "acme", "c", controlar_tope=False, ahora=T0))
            planes.registrar_respuesta(m, "acme", ahora=T0)
            uso = m.clients["acme"]["uso_whatsapp"]
            self.assertEqual((uso["conversaciones"], uso["respuestas"]), (1, 1), roto)

    def test_cliente_que_no_es_dict(self):
        m = _memoria()
        m.clients["acme"] = "roto"
        self.assertIsNone(planes.admitir(m, "acme", "c", controlar_tope=False, ahora=T0))

    def test_admitir_que_levanta_deja_pasar(self):
        with mock.patch.object(planes, "_uso", side_effect=RuntimeError("supabase")):
            self.assertIsNone(planes.admitir(_memoria(), "acme", "c", ahora=T0))
            planes.registrar_respuesta(_memoria(), "acme", ahora=T0)  # no levanta

    def test_gasto_que_levanta_deja_pasar(self):
        with mock.patch.object(consumo, "gasto_hoy", side_effect=OSError("disco")):
            self.assertIsNone(planes.admitir(_memoria(), "acme", "c", ahora=T0))

    def test_handle_inbound_responde_aunque_falle_el_plan(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        m = SessionMemory(str(Path(tmp.name) / "state.json"))
        m.register_client("petlabs", "STARTER")
        m.set_client_agent_profile("petlabs", {"whatsapp_number": "56922222222",
                                               "response_mode": "automatic"})
        crm = CRM(None)
        crm.upsert("petlabs", {"phone": "56933333333", "source": "test"})
        z = Zero(build_agents(mock=True), memory=m, crm=crm)
        z._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web"})
        with mock.patch.object(planes, "_uso", side_effect=RuntimeError("roto")), \
                mock.patch.object(z, "converse_result",
                                  return_value={"reply": "Hola.", "intent": "general"}):
            out = z.handle_inbound("56933333333", "Hola", to_phone_id="56922222222",
                                   whatsapp_chat_id="56933333333@c.us")
        self.assertEqual(out["delivery"]["status"], "sent")


class OverrideInvalidoTest(unittest.TestCase):
    def test_invalidos_caen_al_valor_del_plan(self):
        for malo in (-1, "x", float("nan"), float("inf"), True, [1]):
            m = _memoria(perfil={"plan": "a_medida", "plan_override": {
                "cupo_conversaciones": malo, "cupo_respuestas": malo, "tope_diario_usd": malo}})
            plan = planes.plan_efectivo(m, "acme")
            self.assertEqual((plan["cupo_conversaciones"], plan["cupo_respuestas"],
                              plan["tope_diario_usd"]), (None, None, 2.0), malo)

    def test_override_que_no_es_dict(self):
        m = _memoria(perfil={"plan": "a_medida", "plan_override": "basura"})
        self.assertEqual(planes.plan_efectivo(m, "acme")["tope_diario_usd"], 2.0)

    def test_api_rechaza_no_finitos_y_clientes_inexistentes(self):
        import api
        from fastapi import HTTPException
        m = _memoria()
        with mock.patch.object(api, "make_memory", return_value=m):
            for v in (float("nan"), float("inf"), -1.0):
                with self.assertRaises(HTTPException) as e:
                    api.set_whatsapp_plan("acme", api.WhatsappPlanBody(
                        plan="a_medida", plan_override={"tope_diario_usd": v}))
                self.assertEqual(e.exception.status_code, 400)
            with self.assertRaises(HTTPException) as e:
                api.set_whatsapp_plan("fantasma", api.WhatsappPlanBody(plan="pymes"))
            self.assertEqual(e.exception.status_code, 404)
        self.assertNotIn("fantasma", m.clients)


class ClientesDeLaAgenciaTest(unittest.TestCase):
    def test_zeroai_a_medida_sin_cupo_con_tope_2(self):
        plan = planes.plan_efectivo(_memoria(config.DEFAULT_INBOUND_CLIENT_ID),
                                    config.DEFAULT_INBOUND_CLIENT_ID)
        self.assertEqual((plan["plan"], plan["cupo_conversaciones"], plan["cupo_respuestas"],
                          plan["tope_diario_usd"]), ("a_medida", None, None, 2.0))

    def test_modo_manual_no_consume_cupo(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        m = SessionMemory(str(Path(tmp.name) / "state.json"))
        m.register_client("seguros", "STARTER")
        m.set_client_agent_profile("seguros", {"whatsapp_number": "56922222222",
                                               "response_mode": "manual"})
        crm = CRM(None)
        crm.upsert("seguros", {"phone": "56933333333", "source": "test"})
        z = Zero(build_agents(mock=True), memory=m, crm=crm)
        z._deliver = mock.Mock()
        z.handle_inbound("56933333333", "Hola", to_phone_id="56922222222",
                         whatsapp_chat_id="56933333333@c.us")
        z._deliver.assert_not_called()
        self.assertNotIn("uso_whatsapp", z.memory.clients["seguros"])


class ReintentoAvisoTest(unittest.TestCase):
    def test_aviso_fallido_no_se_reintenta_en_cada_mensaje(self):
        m = _memoria()
        with _plan_chico(cupo_conversaciones=5, cupo_respuestas=None), \
                mock.patch.object(planes, "notify_owner", return_value={"status": "error"}) as aviso:
            for i in range(5):
                planes.admitir(m, "acme", f"c{i}", controlar_tope=False, ahora=T0)
            self.assertEqual(aviso.call_count, 1)
            planes.admitir(m, "acme", "z", controlar_tope=False,
                           ahora=T0 + timedelta(minutes=config.WHATSAPP_AVISO_UMBRAL_REINTENTO_MIN + 1))
            self.assertEqual(aviso.call_count, 2)

    def test_zona_horaria_unica(self):
        self.assertEqual(config.WHATSAPP_TIME_ZONE, "America/Santiago")
        import inspect
        self.assertNotIn("America/Santiago", inspect.getsource(consumo))
        self.assertNotIn("America/Santiago", inspect.getsource(planes))


class EndpointTest(unittest.TestCase):
    def test_get_y_post_del_plan(self):
        import api
        from fastapi import HTTPException
        m = _memoria()
        with mock.patch.object(api, "make_memory", return_value=m):
            self.assertEqual(api.get_whatsapp_plan("acme")["plan"]["plan"], "pymes")
            out = api.set_whatsapp_plan("acme", api.WhatsappPlanBody(
                plan="a_medida", plan_override={"cupo_conversaciones": 50}))
            self.assertEqual(out["plan"]["cupo_conversaciones"], 50)
            with self.assertRaises(HTTPException) as e:
                api.set_whatsapp_plan("acme", api.WhatsappPlanBody(
                    plan="pymes", plan_override={"tope_diario_usd": 9}))
            self.assertEqual(e.exception.status_code, 400)
            with self.assertRaises(HTTPException) as e:
                api.set_whatsapp_plan("losetaschile", api.WhatsappPlanBody(plan="pymes"))
            self.assertEqual(e.exception.status_code, 409)

    def test_guardar_el_perfil_conserva_el_plan(self):
        import api
        m = _memoria(perfil={"plan": "ventas"})
        with mock.patch.object(api, "make_memory", return_value=m):
            api.set_agent_profile("acme", api.AgentProfileBody(response_mode="automatic"))
        self.assertEqual(m.get_client_agent_profile("acme")["plan"], "ventas")


class EstadoTest(unittest.TestCase):
    def test_estado_incluye_plan_consumo_y_porcentajes(self):
        m = _memoria(perfil={"plan": "esencial"})
        with mock.patch.object(planes, "notify_owner", return_value={"status": "sent"}), \
                mock.patch.object(consumo, "gasto_desde", return_value=3.5), \
                mock.patch.object(consumo, "gasto_hoy", return_value=0.25):
            planes.admitir(m, "acme", "a", controlar_tope=False, ahora=T0)
            planes.registrar_respuesta(m, "acme", ahora=T0)
            e = planes.estado(m, "acme", ahora=T0)
        self.assertEqual(e["plan"]["plan"], "esencial")
        self.assertEqual(e["mes"], "2026-12")
        self.assertEqual(e["conversaciones"], {"usadas": 1, "cupo": 600, "porcentaje": 0.2})
        self.assertEqual(e["respuestas"], {"usadas": 1, "cupo": 3_000, "porcentaje": 0.0})
        self.assertEqual((e["gasto_mes_usd"], e["gasto_hoy_usd"], e["tope_diario_usd"]), (3.5, 0.25, 1.5))

    def test_estado_no_modifica_la_memoria(self):
        m = _memoria()
        planes.estado(m, "acme", ahora=T0)
        self.assertNotIn("uso_whatsapp", m.clients["acme"])


if __name__ == "__main__":
    unittest.main()
