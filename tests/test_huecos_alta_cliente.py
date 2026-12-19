"""Huecos del runbook de alta de cliente (docs/runbook-alta-cliente.md)."""
import unittest
from unittest import mock

from zero import onboarding
from zero.config import QUOTE_MODE_DEFAULT
from zero.memory import SessionMemory


class ChecklistPuenteWebTest(unittest.TestCase):
    def item(self, **kw):
        return onboarding._whatsapp_item("tienda", kw.pop("meta", False))

    def test_meta_cuenta_como_conectado(self):
        self.assertTrue(onboarding._whatsapp_item("tienda", True)["ok"])

    def test_sin_meta_ni_puente_falta(self):
        with mock.patch.object(onboarding, "has_client_bridge", return_value=False):
            item = self.item()
        self.assertFalse(item["ok"])
        self.assertIn("puente", item["accion"])

    def test_puente_listo_cuenta_como_conectado(self):
        with mock.patch.object(onboarding, "has_client_bridge", return_value=True), \
             mock.patch.object(onboarding, "bridge_request", return_value={"state": "ready"}):
            self.assertTrue(self.item()["ok"])

    def test_puente_pidiendo_qr_falta(self):
        with mock.patch.object(onboarding, "has_client_bridge", return_value=True), \
             mock.patch.object(onboarding, "bridge_request", return_value={"state": "scan_qr"}):
            item = self.item()
        self.assertFalse(item["ok"])
        self.assertIn("scan_qr", item["detalle"])

    def test_puente_inaccesible_falta_sin_levantar(self):
        with mock.patch.object(onboarding, "has_client_bridge", return_value=True), \
             mock.patch.object(onboarding, "bridge_request", side_effect=OSError("caído")):
            self.assertFalse(self.item()["ok"])


class QuoteModeDefaultTest(unittest.TestCase):
    def test_default_es_precios(self):
        self.assertEqual(QUOTE_MODE_DEFAULT, "precios")

    def test_cliente_sin_perfil_dice_precios_sin_cotizar_automatico(self):
        import api
        mem = SessionMemory(None)
        mem.register_client("tienda", "STARTER")
        with mock.patch.object(api, "make_memory", return_value=mem):
            listo = api.whatsapp_client_readiness("tienda")
        self.assertEqual(listo["quote_mode"], "precios")
        self.assertEqual(listo["response_mode"], "automatic")   # el modo de respuesta no cambia


if __name__ == "__main__":
    unittest.main()
