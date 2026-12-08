"""Activación de presupuestos en onboarding con dos clientes y almacenamiento en memoria."""
import os
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException

import api
from zero.memory import SessionMemory


class InterruptorPresupuestosTest(unittest.TestCase):
    def setUp(self):
        self.memory = SessionMemory(None)
        for client in ("tienda", "otra", "losetaschile"):
            self.memory.register_client(client, "STARTER")
        self.request = Mock()
        self.request.state.auth = {"role": "operador", "clients": ["tienda"]}
        self.enterContext(patch.object(api, "make_memory", return_value=self.memory))
        self.enterContext(patch.object(api, "_all_client_ids", return_value=list(self.memory.clients)))
        self.enterContext(patch.dict(os.environ, {"TIENDA_REVIEW_GROUP_ID": ""}))

    def post(self, client="tienda", **reglas):
        return api.onboarding_reglas_set(self.request, client, api.OnboardingReglasBody(reglas=reglas))

    def valores(self, client="tienda"):
        out = api.onboarding_reglas_get(self.request, client)
        return {regla["nombre"]: regla["valor"] for regla in out["reglas"]}

    def preparar(self):
        self.memory.set_client_pricing("tienda", {"items": [{"name": "Martillo", "unit_price": 5000}]})
        os.environ["TIENDA_REVIEW_GROUP_ID"] = "grupo@g.us"

    def test_preparar_activar_y_desactivar_para_un_solo_cliente(self):
        self.assertFalse(self.valores()["presupuestos_activos"])
        self.post(despacho_por_comuna={"Maipú": 4500}, compra_minima_clp=5000)
        self.preparar()
        self.post(presupuestos_activos=True)
        self.assertTrue(self.valores()["presupuestos_activos"])
        self.request.state.auth = {"role": "admin"}
        self.assertFalse(self.valores("otra")["presupuestos_activos"])
        self.assertEqual(self.valores("otra")["despacho_por_comuna"], {})
        os.environ["TIENDA_REVIEW_GROUP_ID"] = ""
        self.post(presupuestos_activos=False)
        self.assertFalse(self.valores()["presupuestos_activos"])
        self.assertEqual(self.valores()["despacho_por_comuna"], {"Maipú": 4500})
        self.post(despacho_por_comuna={})
        self.assertEqual(self.valores()["despacho_por_comuna"], {})

    def test_activacion_incompleta_es_atomica(self):
        with self.assertRaises(HTTPException) as ctx:
            self.post(presupuestos_activos=True, abono_clp=1000)
        self.assertEqual(ctx.exception.status_code, 409)
        for motivo in ("catálogo", "grupo", "transferencia"):
            self.assertIn(motivo, ctx.exception.detail)
        self.assertNotIn("reglas", self.memory.clients["tienda"])
        self.preparar()
        self.post(abono_clp=1000)
        with self.assertRaises(HTTPException) as ctx:
            self.post(presupuestos_activos=True)
        self.assertIn("transferencia", ctx.exception.detail)
        self.memory.set_client_knowledge("tienda", "## Respuestas fijas\n### medios de pago\nBanco: de prueba\nCuenta: 123")
        self.post(presupuestos_activos=True)
        self.assertTrue(self.valores()["presupuestos_activos"])

    def test_tipo_invalido_y_otros_clientes(self):
        with self.assertRaises(HTTPException) as ctx:
            self.post(presupuestos_activos=1, abono_clp=1200)
        self.assertEqual(ctx.exception.status_code, 422)
        self.assertNotIn("reglas", self.memory.clients["tienda"])
        with self.assertRaises(HTTPException) as ctx:
            self.post("otra", presupuestos_activos=False)
        self.assertEqual(ctx.exception.status_code, 404)
        self.request.state.auth = {"role": "admin"}
        self.assertNotIn("presupuestos_activos", self.valores("losetaschile"))
        with self.assertRaises(HTTPException) as ctx:
            self.post("losetaschile", presupuestos_activos=True)
        self.assertEqual(ctx.exception.status_code, 409)
