"""La pausa por mensaje del equipo desde el teléfono vence (02-12: 31 de 31 chats
de PoolEdge estaban pausados para siempre y el agente no contestaba)."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from zero.config import WHATSAPP_OWNER_PHONE_HANDOFF_HOURS as HORAS
from zero.config import WHATSAPP_OWNER_PHONE_HANDOFF_REASON as MOTIVO
from zero.memory import SessionMemory

CHAT = "56911112222@c.us"


def pausa(mem, motivo, hace_horas):
    item = mem.set_whatsapp_handoff("losetaschile", CHAT, motivo)
    item["at"] = (datetime.now(timezone.utc) - timedelta(hours=hace_horas)).isoformat()
    return mem


class PausaEquipoTest(unittest.TestCase):
    def test_vigente_dentro_del_plazo(self):
        mem = pausa(SessionMemory(None), MOTIVO, HORAS - 1)
        self.assertIsNotNone(mem.get_whatsapp_handoff("losetaschile", CHAT))

    def test_vence_pasado_el_plazo(self):
        mem = pausa(SessionMemory(None), MOTIVO, HORAS + 1)
        self.assertIsNone(mem.get_whatsapp_handoff("losetaschile", CHAT))

    def test_un_mensaje_nuevo_del_equipo_la_renueva(self):
        mem = pausa(SessionMemory(None), MOTIVO, HORAS + 1)
        mem.set_whatsapp_handoff("losetaschile", CHAT, MOTIVO)        # el equipo vuelve a escribir
        self.assertIsNotNone(mem.get_whatsapp_handoff("losetaschile", CHAT))

    def test_el_puente_renueva_la_pausa_en_cada_mensaje_del_equipo(self):
        import api
        mem = pausa(SessionMemory(None), MOTIVO, HORAS - 1)          # vencería en 1 h
        mem.save = lambda: None
        api._pause_owner_chat_before_queue(mem, {"client": "losetaschile", "chat_id": CHAT})
        at = datetime.fromisoformat(mem.clients["losetaschile"]["whatsapp_handoffs"][CHAT]["at"])
        self.assertLess(datetime.now(timezone.utc) - at, timedelta(minutes=1))

    def test_el_mensaje_del_equipo_no_pisa_una_pausa_del_dashboard(self):
        import api
        mem = pausa(SessionMemory(None), "El equipo tomó la conversación", 1)
        mem.save = lambda: None
        api._pause_owner_chat_before_queue(mem, {"client": "losetaschile", "chat_id": CHAT})
        item = mem.clients["losetaschile"]["whatsapp_handoffs"][CHAT]
        self.assertEqual(item["reason"], "El equipo tomó la conversación")

    def test_pausa_guardada_antes_sin_vencimiento_tambien_vence(self):
        mem = SessionMemory(None)
        viejo = (datetime.now(timezone.utc) - timedelta(hours=HORAS + 5)).isoformat()
        mem.clients["losetaschile"] = {"whatsapp_handoffs": {CHAT: {"reason": MOTIVO, "at": viejo}}}
        self.assertIsNone(mem.get_whatsapp_handoff("losetaschile", CHAT))

    def test_otros_motivos_no_vencen(self):
        for motivo in ("El cliente pidió una persona", "El equipo tomó la conversación"):
            with self.subTest(motivo=motivo):
                mem = pausa(SessionMemory(None), motivo, 24 * 30)
                self.assertIsNotNone(mem.get_whatsapp_handoff("losetaschile", CHAT))

    def test_cero_horas_vuelve_al_comportamiento_anterior(self):
        with mock.patch("zero.config.WHATSAPP_OWNER_PHONE_HANDOFF_HOURS", 0):
            mem = pausa(SessionMemory(None), MOTIVO, 24 * 30)
            self.assertIsNotNone(mem.get_whatsapp_handoff("losetaschile", CHAT))

    def test_fecha_ilegible_mantiene_la_pausa(self):
        mem = SessionMemory(None)
        mem.clients["losetaschile"] = {"whatsapp_handoffs": {CHAT: {"reason": MOTIVO, "at": "ayer"}}}
        self.assertIsNotNone(mem.get_whatsapp_handoff("losetaschile", CHAT))


if __name__ == "__main__":
    unittest.main()
