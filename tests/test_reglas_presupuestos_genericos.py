"""Contrato del registro de reglas, sin acceder a datos de clientes reales."""
import json
import subprocess
import sys
import unittest

from zero import config
from zero.client_data import client_data, regla_default, reglas_validas
from zero.memory import SessionMemory


class ReglasPresupuestosGenericosTest(unittest.TestCase):
    def test_valores_historicos_de_pooledge(self):
        # tests/__init__.py apaga el autoenvío para toda la suite. Leer las reglas en
        # un intérprete limpio permite comprobar también el valor de fábrica de esa regla.
        codigo = """
import json
from zero import config
from zero.client_data import client_data
from zero.memory import SessionMemory
data = client_data(SessionMemory(None), 'losetaschile')
print(json.dumps({k: data.regla(k) for k in config.REGLAS_FLUJO_A_MEDIDA}))
"""
        historicas = {
            "abono_clp": 10000, "flete_clp_por_km": 2000,
            "piezas_por_m2": {"pastelones-40x40": 6, "pastelones-50x50": 4,
                              "deck-madera-50x50": 4, "extension-borde-piscina": 4},
            "tamanos_pieza": {"pastelones-40x40": "40x40", "pastelones-50x50": "50x50",
                              "deck-madera-50x50": "50x50", "extension-borde-piscina": "50x50"},
            "horas_estado_revision": 72, "horas_chat_abierto": 12,
            "auto_envio_presupuesto_revisado": True,
        }
        self.assertEqual(json.loads(subprocess.check_output([sys.executable, "-c", codigo])), historicas)

    def test_defaults_de_un_cliente_nuevo(self):
        data = client_data(SessionMemory(None), "tienda")
        esperadas = {"presupuestos_activos": False, "precios_con_iva": True, "despacho_por_comuna": {},
                     "despacho_gratis_desde_clp": 0, "compra_minima_clp": 0,
                     "abono_clp": 0, "flete_clp_por_km": 0}
        for nombre, valor in esperadas.items():
            with self.subTest(nombre=nombre):
                self.assertEqual(data.regla(nombre), valor)
                self.assertTrue(reglas_validas(nombre, valor))
        self.assertEqual(set(config.REGLAS_CLIENTE_ETIQUETAS), set(config.REGLAS_CLIENTE_DEFAULT))

    def test_dato_del_cliente_prevalece_y_el_invalido_recupera_su_valor_propio(self):
        memory = SessionMemory(None)
        data = client_data(memory, "losetaschile")
        memory.set_client_reglas("losetaschile", {"abono_clp": 0})
        self.assertEqual(data.regla("abono_clp"), 0)
        memory.clients["losetaschile"]["reglas"]["abono_clp"] = -1
        with self.assertLogs("zero.client_data", level="WARNING"):
            self.assertEqual(data.regla("abono_clp"), 10000)
        self.assertEqual(regla_default("abono_clp", "losetaschile"), 10000)

    def test_montos_y_booleanos(self):
        for regla in ("abono_clp", "flete_clp_por_km", "despacho_gratis_desde_clp", "compra_minima_clp"):
            for valor in (0, 1234):
                with self.subTest(regla=regla, valor=valor):
                    self.assertTrue(reglas_validas(regla, valor))
            for valor in (-1, True, "0", float("nan"), float("inf")):
                with self.subTest(regla=regla, valor=valor):
                    self.assertFalse(reglas_validas(regla, valor))
        for regla in ("presupuestos_activos", "precios_con_iva"):
            for valor in (False, True):
                self.assertTrue(reglas_validas(regla, valor))
            for valor in (0, 1, "true"):
                self.assertFalse(reglas_validas(regla, valor))

    def test_entero_fuera_del_rango_del_motor(self):
        self.assertFalse(reglas_validas("horas_chat_abierto", 10 ** 400))

    def test_tablas_de_despacho(self):
        memory = SessionMemory(None)
        data = client_data(memory, "tienda")
        for tabla in ({"Maipú": 6500}, {}):
            memory.set_client_reglas("tienda", {"despacho_por_comuna": tabla})
            self.assertEqual(data.regla("despacho_por_comuna"), tabla)
        for tabla in ({"": 7}, {"   ": 7}, {123: 7}, {"Maipú": False}, {"Maipú": 0},
                      {"Maipú": -1}, {"Maipú": 0.5}, {"Maipú": "50"}, []):
            with self.subTest(tabla=tabla), self.assertRaises(ValueError):
                memory.set_client_reglas("tienda", {"despacho_por_comuna": tabla})
        for nombre in ("piezas_por_m2", "tamanos_pieza"):
            with self.subTest(nombre=nombre), self.assertRaises(ValueError):
                memory.set_client_reglas("tienda", {nombre: {}})
