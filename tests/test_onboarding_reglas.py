"""Reglas del negocio por cliente en la pantalla de onboarding, y el paso «Grupo de revisión»."""
import os
import unittest
from unittest import mock

from fastapi import HTTPException

import api
from zero import config, onboarding
from zero.memory import SessionMemory


class ReglasEndpointsTest(unittest.TestCase):
    def setUp(self):
        self.memory = SessionMemory(None)
        self.memory.register_client("acme", "STARTER")
        self.memory.save = mock.Mock()
        for patch in (mock.patch.object(api, "make_memory", return_value=self.memory),
                      mock.patch.object(api, "_client_scope", return_value=None)):
            patch.start()
            self.addCleanup(patch.stop)
        self.request = mock.Mock()

    def get(self, client="acme"):
        return api.onboarding_reglas_get(self.request, client)

    def post(self, reglas, client="acme"):
        return api.onboarding_reglas_set(self.request, client, api.OnboardingReglasBody(reglas=reglas))

    def por_nombre(self, out):
        return {r["nombre"]: r for r in out["reglas"]}

    def test_get_lista_todas_las_reglas_con_default(self):
        reglas = self.por_nombre(self.get())
        self.assertEqual(set(reglas), set(config.REGLAS_CLIENTE_DEFAULT))
        flete = reglas["flete_clp_por_km"]
        self.assertEqual(flete["valor"], flete["default"])
        self.assertFalse(flete["sobrescrita"])
        self.assertEqual(flete["tipo"], "number")
        self.assertEqual(reglas["auto_envio_presupuesto_revisado"]["tipo"], "bool")
        self.assertEqual(reglas["piezas_por_m2"]["tipo"], "dict")
        self.assertTrue(flete["etiqueta"])

    def test_post_sobrescribe_guarda_y_loguea(self):
        out = self.post({"flete_clp_por_km": 3500})
        flete = self.por_nombre(out)["flete_clp_por_km"]
        self.assertEqual((flete["valor"], flete["sobrescrita"]), (3500, True))
        self.memory.save.assert_called_once()
        self.assertEqual(self.memory.actions[-1]["action"], "reglas_actualizadas")
        self.assertEqual(self.memory.actions[-1]["claves"], ["flete_clp_por_km"])

    def test_null_vuelve_al_default_y_conserva_las_otras(self):
        self.post({"flete_clp_por_km": 3500, "abono_clp": 0})
        reglas = self.por_nombre(self.post({"flete_clp_por_km": None}))
        self.assertFalse(reglas["flete_clp_por_km"]["sobrescrita"])
        self.assertEqual(reglas["flete_clp_por_km"]["valor"], reglas["flete_clp_por_km"]["default"])
        self.assertEqual((reglas["abono_clp"]["valor"], reglas["abono_clp"]["sobrescrita"]), (0, True))

    def test_regla_desconocida_y_valor_invalido_dan_422_sin_guardar(self):
        for reglas in ({"inventada": 1}, {"flete_clp_por_km": -5}, {"flete_clp_por_km": True}):
            with self.assertRaises(HTTPException) as ctx:
                self.post(reglas)
            self.assertEqual(ctx.exception.status_code, 422)
            self.assertTrue(ctx.exception.detail)
        self.memory.save.assert_not_called()
        self.assertNotIn("reglas", self.memory.clients["acme"])

    def test_cliente_bloqueado_da_409(self):
        locked = next(iter(config.ONBOARDING_LOCKED_CLIENTS))
        with self.assertRaises(HTTPException) as ctx:
            self.post({"flete_clp_por_km": 3500}, client=locked)
        self.assertEqual(ctx.exception.status_code, 409)
        self.memory.save.assert_not_called()

    def test_cliente_inexistente_da_404(self):
        with self.assertRaises(HTTPException) as ctx:
            self.post({"flete_clp_por_km": 3500}, client="nadie")
        self.assertEqual(ctx.exception.status_code, 404)


class ChecklistGrupoRevisionTest(unittest.TestCase):
    def checklist(self, env):
        memory = SessionMemory(None)
        memory.register_client("acme", "STARTER")
        with mock.patch.dict(os.environ, env, clear=True):
            out = onboarding.checklist(memory, "acme", False)
        return {i["clave"]: i for i in out["items"]}, out

    def test_sin_grupo_falta_y_dice_que_variable_definir(self):
        item = self.checklist({})[0]["grupo_revision"]
        self.assertFalse(item["ok"])
        self.assertIn("ACME_REVIEW_GROUP_ID", item["detalle"])
        self.assertIn("WHATSAPP_WEB_REVIEW_GROUP_IDS", item["detalle"])
        self.assertTrue(item["accion"])

    def test_con_grupo_esta_ok(self):
        item = self.checklist({"ACME_REVIEW_GROUP_ID": "123@g.us"})[0]["grupo_revision"]
        self.assertTrue(item["ok"])
        self.assertEqual(item["accion"], "")

    def test_no_es_obligatorio_y_los_pasos_existentes_siguen(self):
        items, out = self.checklist({})
        self.assertFalse(items["grupo_revision"]["obligatorio"])
        for k in ("ficha", "catalogo", "faq", "whatsapp_conectado", "huecos_abiertos"):
            self.assertIn(k, items)


if __name__ == "__main__":
    unittest.main()
