"""Derivación a una persona para CUALQUIER negocio (pedido de Diego, 2026-12-19).

Cuando el cliente pide una persona o el agente no sabe responder: alguien del negocio se
entera (grupo y/o WhatsApp del dueño; si no hay ninguno, ZeroAI), el agente calla en ese chat
y el cliente lee algo honesto. PoolEdge (`losetaschile`) no cambia.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zero import config
from zero.agents import build_agents
from zero.client_data import client_data
from zero.crm import CRM
from zero.memory import SessionMemory
from zero.onboarding import checklist
from zero.orchestrator import Zero

PHONE, BOT, CHAT, GROUP = "56900000009", "56911111111", "56900000009@c.us", "555123@g.us"
DUENO = "56977777777"
SIN_GRUPO = {"ACME_REVIEW_GROUP_ID": "", "LOSETASCHILE_REVIEW_GROUP_ID": ""}


def _zero(client="acme", perfil=None, path=None):
    memory = SessionMemory(path)
    memory.register_client(client, "STARTER")
    memory.set_client_agent_profile(client, {"whatsapp_number": BOT, "response_mode": "automatic",
                                             **(perfil or {})})
    crm = CRM(None)
    crm.upsert(client, {"phone": PHONE, "source": "test"})
    zero = Zero(build_agents(mock=True), memory=memory, crm=crm)
    zero._deliver = mock.Mock(return_value={"status": "sent", "via": "whatsapp_web", "id": "t"})
    return zero


class Base(unittest.TestCase):
    answer = {"reply": "", "intent": "handoff", "gap_reason": "El agente no logró una respuesta válida"}

    def inbound(self, zero, text="¿Tienen despacho a Talca?", env=SIN_GRUPO, client="acme"):
        group = mock.Mock(return_value={"id": "g1", "ack": 0})
        owner = mock.Mock(return_value={"id": "o1", "ack": 0})
        alerta = mock.Mock(return_value={"status": "sent"})
        converse = mock.Mock(return_value=dict(self.answer))
        with mock.patch.dict(os.environ, env), \
                mock.patch("zero.whatsapp_web.send_group_text", group), \
                mock.patch("zero.whatsapp_web.send_owner_text", owner), \
                mock.patch("zero.alerts.notify_owner", alerta), \
                mock.patch.object(zero, "converse_result", converse):
            zero.handle_inbound(PHONE, text, to_phone_id=BOT, profile_name="Ana Pérez",
                                whatsapp_chat_id=CHAT)
        for thread in getattr(zero, "_review_threads", []):
            thread.join(5)
        return {"grupo": group, "dueno": owner, "zeroai": alerta, "converse": converse}

    def cliente_leyo(self, zero):
        return [c.args[3]["body"] for c in zero._deliver.call_args_list]


class AgenteNoSabeResponder(Base):
    def test_avisa_al_whatsapp_del_dueno_desde_el_numero_del_negocio(self):
        zero = _zero(perfil={"derivacion_whatsapp_dueno": "+56 9 7777 7777"})
        envios = self.inbound(zero)
        envios["grupo"].assert_not_called()
        envios["dueno"].assert_called_once()
        cliente, cuenta, telefono, texto = envios["dueno"].call_args.args
        self.assertEqual((cliente, cuenta, telefono), ("acme", BOT, DUENO))
        for parte in ("Ana Pérez", "¿Tienen despacho a Talca?", f"wa.me/{PHONE}",
                      "El agente no logró una respuesta válida"):
            self.assertIn(parte, texto)
        envios["zeroai"].assert_not_called()

    def test_pausa_el_chat_y_el_siguiente_mensaje_no_llega_al_agente(self):
        zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO})
        self.inbound(zero)
        pausa = zero.memory.get_whatsapp_handoff("acme", CHAT)
        self.assertIsNotNone(pausa)
        self.assertIn("expires", pausa)            # plazo de config, no para siempre
        segundo = self.inbound(zero, "¿Y entonces?")
        segundo["converse"].assert_not_called()

    def test_el_cliente_lee_que_le_responde_una_persona(self):
        zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO})
        self.inbound(zero)
        self.assertEqual(len(self.cliente_leyo(zero)), 1)
        self.assertIn(self.cliente_leyo(zero)[0], config.WHATSAPP_DERIVACION_NOTICES)

    def test_pausa_configurable_por_cliente_cero_no_pausa(self):
        zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO, "derivacion_pausa_horas": 0})
        self.inbound(zero)
        self.assertIsNone(zero.memory.get_whatsapp_handoff("acme", CHAT))
        self.assertIn(self.cliente_leyo(zero)[0], config.WHATSAPP_REVIEW_NOTICES)

    def test_grupo_y_dueno_reciben_los_dos_y_un_fallo_no_duplica_al_que_llego(self):
        zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO, "derivacion_pausa_horas": 0})
        env = {"ACME_REVIEW_GROUP_ID": GROUP}
        group = mock.Mock(return_value={"id": "g1", "ack": 0})
        owner = mock.Mock(side_effect=RuntimeError("puente caído"))
        with mock.patch.dict(os.environ, env), \
                mock.patch("zero.whatsapp_web.send_group_text", group), \
                mock.patch("zero.whatsapp_web.send_owner_text", owner), \
                mock.patch.object(zero, "converse_result", return_value=dict(self.answer)):
            zero.handle_inbound(PHONE, "hola?", to_phone_id=BOT, whatsapp_chat_id=CHAT)
            for t in zero._review_threads:
                t.join(5)
            # Pasa la ventana de reintento del que falló: solo se reintenta ese.
            avisos = zero.memory.clients["acme"]["review_group_notices"]
            for firma in [f for f in avisos if f.endswith(":dueno")]:
                avisos[firma] = "2000-01-01T00:00:00+00:00"
            owner.side_effect = None
            owner.return_value = {"id": "o1", "ack": 0}
            zero.handle_inbound(PHONE, "hola?", to_phone_id=BOT, whatsapp_chat_id=CHAT)
            for t in zero._review_threads:
                t.join(5)
        self.assertEqual(group.call_count, 1)
        self.assertEqual(owner.call_count, 2)
        self.assertTrue(any(a["action"] == "owner_derivation_notice_failed"
                            for a in zero.memory.actions))
        self.assertTrue(any(a["action"] == "owner_derivation_notice" for a in zero.memory.actions))

    def test_sin_grupo_ni_dueno_avisa_a_zeroai_una_vez(self):
        with tempfile.TemporaryDirectory() as d:
            zero = _zero(perfil={"derivacion_pausa_horas": 0}, path=str(Path(d) / "state.json"))
            primero = self.inbound(zero)
            primero["zeroai"].assert_called_once()
            texto = primero["zeroai"].call_args.args[0]
            self.assertIn("no tiene grupo de revisión ni WhatsApp del dueño", texto)
            self.assertIn("¿Tienen despacho a Talca?", texto)
            segundo = self.inbound(zero, "¿Tienen despacho a Talca?")
            segundo["zeroai"].assert_not_called()   # mismo chat y motivo: dentro de la ventana


class CorreccionesDelRevisor(Base):
    def test_un_review_reason_no_pausa_el_chat(self):
        zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO})
        self.answer = {"reply": "", "intent": "handoff", "review_reason": "Cupo mensual del plan agotado"}
        try:
            self.inbound(zero)
        finally:
            self.answer = Base.answer
        self.assertIsNone(zero.memory.get_whatsapp_handoff("acme", CHAT))
        self.assertIn(self.cliente_leyo(zero)[0], config.WHATSAPP_REVIEW_NOTICES)

    def test_sin_numero_del_negocio_conectado_avisa_a_zeroai(self):
        with tempfile.TemporaryDirectory() as d:
            zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO}, path=str(Path(d) / "s.json"))
            alerta = mock.Mock(return_value={"status": "sent"})
            with mock.patch.dict(os.environ, SIN_GRUPO), mock.patch("zero.alerts.notify_owner", alerta):
                zero._notify_review_group("acme", "k", {"phone": PHONE}, "hola", "motivo", None,
                                          PHONE, None, avisar_zeroai_sin_destino=True)
            alerta.assert_called_once()
            self.assertIn(config.DERIVACION_PROBLEMA_SIN_NUMERO, alerta.call_args.args[0])

    def test_si_todos_los_avisos_fallan_avisa_a_zeroai(self):
        with tempfile.TemporaryDirectory() as d:
            zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO}, path=str(Path(d) / "s.json"))
            alerta = mock.Mock(return_value={"status": "sent"})
            with mock.patch.dict(os.environ, SIN_GRUPO), \
                    mock.patch("zero.whatsapp_web.send_owner_text", side_effect=RuntimeError("puente caído")), \
                    mock.patch("zero.alerts.notify_owner", alerta), \
                    mock.patch.object(zero, "converse_result", return_value=dict(self.answer)):
                zero.handle_inbound(PHONE, "hola?", to_phone_id=BOT, whatsapp_chat_id=CHAT)
                for t in zero._review_threads:
                    t.join(5)
            alerta.assert_called_once()
            self.assertIn(config.DERIVACION_PROBLEMA_ENVIO_FALLO, alerta.call_args.args[0])

    def test_aviso_a_zeroai_fallido_se_reintenta_pronto(self):
        with tempfile.TemporaryDirectory() as d:
            zero = _zero(path=str(Path(d) / "s.json"))
            with mock.patch("zero.alerts.notify_owner", return_value={"status": "error"}):
                zero._alert_owner_sin_destino("acme", "k", {}, "hola", "motivo", PHONE, None)
            hasta = next(iter(zero.memory.clients["acme"]["derivacion_sin_destino"].values()))
            from datetime import datetime, timedelta, timezone
            self.assertLess(hasta, (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat())

    def test_el_dueno_que_contesta_desde_su_chat_no_recibe_respuesta_del_agente(self):
        zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO})
        converse = mock.Mock(return_value={"reply": "Hola", "intent": "general"})
        with mock.patch.dict(os.environ, SIN_GRUPO), mock.patch.object(zero, "converse_result", converse):
            res = zero.handle_inbound(DUENO, "ok, lo llamo yo", to_phone_id=BOT,
                                      whatsapp_chat_id=f"{DUENO}@c.us")
        converse.assert_not_called()
        zero._deliver.assert_not_called()
        self.assertEqual(res["intent"], "owner")

    def test_precio_con_decimales_del_catalogo_se_permite(self):
        from zero.agent_rules import check_reply
        self.assertEqual(check_reply({"reply": "Sale $12,99.", "intent": "pricing"},
                                     montos_permitidos={12, 13}), [])


class ClientePidePersona(Base):
    def test_el_acuse_no_nombra_a_diego_en_un_negocio_cualquiera(self):
        zero = _zero(perfil={"derivacion_whatsapp_dueno": DUENO})
        with mock.patch.object(zero, "_alert_owner_handoff"):
            envios = self.inbound(zero, "Quiero hablar con una persona")
        self.assertEqual(self.cliente_leyo(zero), [config.WHATSAPP_HUMAN_REQUEST_ACK_GENERICO])
        self.assertNotIn("Diego", self.cliente_leyo(zero)[0])
        envios["dueno"].assert_called_once()
        self.assertIsNotNone(zero.memory.get_whatsapp_handoff("acme", CHAT))

    def test_zeroai_conserva_su_acuse(self):
        zero = _zero(client="zeroai")
        with mock.patch.object(zero, "_alert_owner_handoff"):
            self.inbound(zero, "Quiero hablar con una persona", client="zeroai",
                         env={"ZEROAI_REVIEW_GROUP_ID": ""})
        self.assertEqual(self.cliente_leyo(zero), [config.WHATSAPP_HUMAN_REQUEST_ACK])

    def test_sin_destino_no_duplica_el_aviso_a_zeroai(self):
        with tempfile.TemporaryDirectory() as d:
            zero = _zero(path=str(Path(d) / "state.json"))
            with mock.patch.object(zero, "_alert_owner_handoff") as alerta_handoff:
                envios = self.inbound(zero, "Quiero hablar con una persona")
            alerta_handoff.assert_called_once()      # el aviso de siempre a ZeroAI
            envios["zeroai"].assert_not_called()     # sin un segundo aviso de respaldo


class PoolEdgeNoCambia(Base):
    def test_poolEdge_con_whatsapp_de_dueno_en_el_perfil_no_usa_la_derivacion_generica(self):
        zero = _zero(client="losetaschile", perfil={"derivacion_whatsapp_dueno": DUENO})
        envios = self.inbound(zero, client="losetaschile")
        envios["dueno"].assert_not_called()
        envios["grupo"].assert_not_called()
        envios["zeroai"].assert_not_called()
        self.assertEqual(self.cliente_leyo(zero), [])            # silent_review, como siempre
        self.assertIsNone(zero.memory.get_whatsapp_handoff("losetaschile", CHAT))

    def test_derivacion_marca_a_poolEdge_como_excluido(self):
        memory = SessionMemory(None)
        self.assertTrue(client_data(memory, "losetaschile").derivacion()["excluido"])
        self.assertFalse(client_data(memory, "acme").derivacion()["excluido"])


class DatosDeDerivacion(unittest.TestCase):
    def datos(self, **perfil):
        memory = SessionMemory(None)
        memory.register_client("acme", "STARTER")
        memory.set_client_agent_profile("acme", perfil)
        with mock.patch.dict(os.environ, SIN_GRUPO):
            return client_data(memory, "acme").derivacion(), memory

    def test_defaults_de_config(self):
        d, _ = self.datos()
        self.assertEqual((d["grupo"], d["whatsapp_dueno"], d["pausa_horas"]),
                         ("", "", float(config.DERIVACION_PAUSA_HORAS)))

    def test_datos_mal_cargados_no_rompen(self):
        for perfil in ({"derivacion_whatsapp_dueno": "123"}, {"derivacion_pausa_horas": -1},
                       {"derivacion_pausa_horas": True}, {"derivacion_pausa_horas": "10"}):
            with self.subTest(perfil=perfil):
                d, _ = self.datos(**perfil)
                self.assertEqual(d["whatsapp_dueno"], "")
                self.assertEqual(d["pausa_horas"], float(config.DERIVACION_PAUSA_HORAS))

    def test_checklist_acepta_el_whatsapp_del_dueno_como_destino(self):
        _, memory = self.datos(derivacion_whatsapp_dueno=DUENO)
        with mock.patch.dict(os.environ, SIN_GRUPO):
            item = next(i for i in checklist(memory, "acme", True)["items"]
                        if i["clave"] == "grupo_revision")
        self.assertTrue(item["ok"])
        self.assertIn("dueño", item["detalle"])
        _, vacio = self.datos()
        with mock.patch.dict(os.environ, SIN_GRUPO):
            item = next(i for i in checklist(vacio, "acme", True)["items"]
                        if i["clave"] == "grupo_revision")
        self.assertFalse(item["ok"])


class PerfilPorApi(unittest.TestCase):
    def guardar(self, mem, **kw):
        import api
        with mock.patch.object(api, "make_memory", return_value=mem):
            return api.set_agent_profile("acme", api.AgentProfileBody(**kw))

    def test_guarda_y_un_guardado_sin_esos_campos_no_los_borra(self):
        mem = SessionMemory(None)
        mem.register_client("acme", "STARTER")
        self.guardar(mem, derivacion_whatsapp_dueno="+56 9 7777 7777", derivacion_pausa_horas=4)
        self.guardar(mem, tone="cercano")
        perfil = mem.get_client_agent_profile("acme")
        self.assertEqual(perfil["derivacion_whatsapp_dueno"], DUENO)
        self.assertEqual(perfil["derivacion_pausa_horas"], 4)

    def test_telefono_invalido_se_rechaza(self):
        from fastapi import HTTPException
        mem = SessionMemory(None)
        mem.register_client("acme", "STARTER")
        for malo in ("123", "abc"):
            with self.subTest(malo=malo), self.assertRaises(HTTPException):
                self.guardar(mem, derivacion_whatsapp_dueno=malo)

    def test_borrar_el_telefono_con_texto_vacio(self):
        mem = SessionMemory(None)
        mem.register_client("acme", "STARTER")
        self.guardar(mem, derivacion_whatsapp_dueno=DUENO)
        self.guardar(mem, derivacion_whatsapp_dueno="")
        self.assertNotIn("derivacion_whatsapp_dueno", mem.get_client_agent_profile("acme"))


if __name__ == "__main__":
    unittest.main()
