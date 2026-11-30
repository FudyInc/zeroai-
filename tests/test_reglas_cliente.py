"""Reglas de negocio por cliente: default en config.py, sobrescritura en sus datos.

Se protege: que sin sobrescritura cada regla sea la constante de config (PoolEdge
idéntico), que la sobrescritura de un cliente no toque a otro, que un dato mal
cargado nunca rompa (default + warning), que un nombre desconocido falle claro, y
que una sobrescritura cambie el resultado real de quotes y del presupuesto final.

Run: python3 -m unittest tests.test_reglas_cliente -v
"""
from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from zero import config
from zero.client_data import client_data, regla_de
from zero.losetas_budget import paver_pieces, review_question
from zero.losetas_review import final_messages, read_owner_reply
from zero.memory import SessionMemory
from zero.orchestrator import _recent_agent_turn
from zero.quotes import compute_losetas_shipping_cost
from tests.test_losetas_review import FULL, KNOWLEDGE, draft

POOL = "losetaschile"


def memory_with(**reglas_por_cliente):
    memory = SessionMemory(None)
    for cid, reglas in reglas_por_cliente.items():
        memory.set_client_reglas(cid, reglas)
    return memory


def memory_cruda(cid, reglas):
    """Como si el dato viniera mal cargado de disco: sin pasar por el setter que valida."""
    memory = SessionMemory(None)
    memory.clients[cid] = {"reglas": reglas}
    return memory


class ReglasTest(unittest.TestCase):
    def test_sin_sobrescritura_es_la_constante_de_config(self):
        data = client_data(SessionMemory(None), POOL)
        for nombre, constante in config.REGLAS_CLIENTE_DEFAULT.items():
            with self.subTest(regla=nombre):
                self.assertEqual(data.regla(nombre), getattr(config, constante))

    def test_el_default_se_lee_en_vivo(self):
        data = client_data(SessionMemory(None), POOL)
        original = config.LOSETASCHILE_DEPOSIT_CLP
        self.addCleanup(setattr, config, "LOSETASCHILE_DEPOSIT_CLP", original)
        config.LOSETASCHILE_DEPOSIT_CLP = 1
        self.assertEqual(data.regla("abono_clp"), 1)

    def test_sobrescritura_de_otro_cliente_no_toca_a_poolEdge(self):
        memory = memory_with(acme={"abono_clp": 25000})
        self.assertEqual(client_data(memory, "acme").regla("abono_clp"), 25000)
        self.assertEqual(client_data(memory, POOL).regla("abono_clp"), config.LOSETASCHILE_DEPOSIT_CLP)
        self.assertEqual(client_data(memory, "acme").regla("flete_clp_por_km"),
                         config.LOSETASCHILE_FLETE_CLP_PER_KM)

    def test_tipo_invalido_usa_default_y_avisa(self):
        malas = {"abono_clp": "diez mil", "flete_clp_por_km": True, "horas_chat_abierto": None,
                 "auto_envio_presupuesto_revisado": 1, "piezas_por_m2": {"x": "seis"},
                 "tamanos_pieza": ["40x40"]}
        memory = memory_cruda("acme", malas)
        for nombre in malas:
            with self.subTest(regla=nombre):
                with self.assertLogs("zero.client_data", level="WARNING"):
                    valor = client_data(memory, "acme").regla(nombre)
                self.assertEqual(valor, getattr(config, config.REGLAS_CLIENTE_DEFAULT[nombre]))

    def test_reglas_corruptas_no_rompen(self):
        memory = SessionMemory(None)
        memory.clients["acme"] = {"reglas": ["no", "es", "dict"]}
        self.assertEqual(client_data(memory, "acme").regla("abono_clp"), config.LOSETASCHILE_DEPOSIT_CLP)

    def test_nombre_desconocido(self):
        with self.assertRaises(KeyError):
            client_data(SessionMemory(None), POOL).regla("no_existe")
        with self.assertRaises(KeyError):
            regla_de(None, "no_existe")

    def test_tipos_validos_se_aceptan(self):
        memory = memory_with(acme={"horas_chat_abierto": 6.5, "piezas_por_m2": {"p": 9},
                                   "auto_envio_presupuesto_revisado": False})
        data = client_data(memory, "acme")
        self.assertEqual(data.regla("horas_chat_abierto"), 6.5)
        self.assertEqual(data.regla("piezas_por_m2"), {"p": 9})
        self.assertIs(data.regla("auto_envio_presupuesto_revisado"), False)


class ValidacionTest(unittest.TestCase):
    def test_numeros_no_finitos_cero_y_negativos(self):
        for nombre in ("flete_clp_por_km", "horas_estado_revision", "horas_chat_abierto"):
            for malo in (float("nan"), float("inf"), float("-inf"), 0, -1, -0.5):
                with self.subTest(regla=nombre, valor=malo):
                    memory = memory_cruda("acme", {nombre: malo})
                    with self.assertLogs("zero.client_data", level="WARNING"):
                        valor = client_data(memory, "acme").regla(nombre)
                    self.assertEqual(valor, getattr(config, config.REGLAS_CLIENTE_DEFAULT[nombre]))

    def test_abono_admite_cero_pero_no_negativo(self):
        self.assertEqual(client_data(memory_with(acme={"abono_clp": 0}), "acme").regla("abono_clp"), 0)
        with self.assertLogs("zero.client_data", level="WARNING"):
            valor = client_data(memory_cruda("acme", {"abono_clp": -1}), "acme").regla("abono_clp")
        self.assertEqual(valor, config.LOSETASCHILE_DEPOSIT_CLP)

    def test_valores_del_dict_y_dict_vacio(self):
        for malo in ({"p": 0}, {"p": -4}, {"p": float("nan")}, {}):
            with self.subTest(valor=malo):
                with self.assertLogs("zero.client_data", level="WARNING"):
                    valor = client_data(memory_cruda("acme", {"piezas_por_m2": malo}), "acme").regla("piezas_por_m2")
                self.assertEqual(valor, config.LOSETASCHILE_PAVER_PIECES_PER_M2)
        with self.assertLogs("zero.client_data", level="WARNING"):
            client_data(memory_cruda("acme", {"tamanos_pieza": {}}), "acme").regla("tamanos_pieza")

    def test_set_client_reglas_valida(self):
        memory = SessionMemory(None)
        with self.assertRaises(KeyError):
            memory.set_client_reglas("acme", {"no_existe": 1})
        with self.assertRaises(ValueError):
            memory.set_client_reglas("acme", {"abono_clp": "x"})
        with self.assertRaises(ValueError):
            memory.set_client_reglas("acme", {"horas_chat_abierto": float("nan")})
        self.assertNotIn("reglas", memory.clients.get("acme", {}))

    def test_mutar_lo_devuelto_no_contamina(self):
        data = client_data(SessionMemory(None), POOL)
        data.regla("piezas_por_m2")["nuevo"] = 99
        self.assertNotIn("nuevo", config.LOSETASCHILE_PAVER_PIECES_PER_M2)
        propio = {"p": 3}
        memory = memory_with(acme={"piezas_por_m2": propio})
        client_data(memory, "acme").regla("piezas_por_m2")["q"] = 1
        self.assertEqual(memory.clients["acme"]["reglas"]["piezas_por_m2"], {"p": 3})


class PuntaAPuntaTest(unittest.TestCase):
    def test_flete_por_km(self):
        memory = memory_with(acme={"flete_clp_por_km": 3000})
        self.assertEqual(compute_losetas_shipping_cost("12.5"), 25000)
        self.assertEqual(compute_losetas_shipping_cost("12.5", client_data(memory, "acme")), 37500)
        self.assertEqual(compute_losetas_shipping_cost("12.5", client_data(memory, POOL)), 25000)

    def test_abono_en_el_mensaje_final(self):
        reading = read_owner_reply(FULL, draft())
        base = final_messages(draft(), reading, KNOWLEDGE)["messages"][1]
        self.assertIn("abono de $10.000 y el resto ($372.400)", base)
        data = client_data(memory_with(acme={"abono_clp": 25000}), "acme")
        propio = final_messages(draft(), reading, KNOWLEDGE, None, data)["messages"][1]
        self.assertIn("abono de $25.000 y el resto ($357.400)", propio)

    def test_piezas_por_m2(self):
        self.assertEqual(paver_pieces("10", config.LOSETASCHILE_PAVER_PRICE_ID), 60)
        data = client_data(memory_with(acme={"piezas_por_m2": {config.LOSETASCHILE_PAVER_PRICE_ID: 8}}), "acme")
        self.assertEqual(paver_pieces("10", config.LOSETASCHILE_PAVER_PRICE_ID, data), 80)

    def test_auto_envio_cambia_la_pregunta_de_revision(self):
        data = client_data(memory_with(acme={"auto_envio_presupuesto_revisado": False}), "acme")
        # la suite apaga el auto-envío global (tests/__init__); aquí se prende para ver la diferencia
        self.addCleanup(setattr, config, "LOSETASCHILE_AUTO_SEND_REVIEWED_BUDGET",
                        config.LOSETASCHILE_AUTO_SEND_REVIEWED_BUDGET)
        config.LOSETASCHILE_AUTO_SEND_REVIEWED_BUDGET = True
        self.assertEqual(review_question("Despacho")[-1],
                         "Con tu respuesta, el presupuesto final y los datos de abono le llegan al cliente.")
        self.assertEqual(review_question("Despacho", data)[-1],
                         "Borrador interno. Revisar y enviar manualmente al cliente.")

    def test_horas_chat_abierto(self):
        hace_5h = (datetime.now(timezone.utc) - timedelta(hours=5)).isoformat()
        turns = [{"role": "agent", "at": hace_5h}]
        self.assertTrue(_recent_agent_turn(turns))
        data = client_data(memory_with(acme={"horas_chat_abierto": 2}), "acme")
        self.assertFalse(_recent_agent_turn(turns, data))


if __name__ == "__main__":
    unittest.main()
