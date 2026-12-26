"""Saldo prepagado de conversaciones (zero/saldo.py): se corta en cero y es de cada negocio."""
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from zero import planes, saldo
from zero.config import SALDO_RESERVA_POOLEDGE_USD, SALDO_RESPUESTAS_POR_CONVERSACION
from zero.memory import SessionMemory

T0 = datetime(2026, 12, 26, 15, 0, tzinfo=timezone.utc)


class SaldoBase(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.dict(os.environ, {"ZERO_SALDO_PATH": os.path.join(d.name, "s.sqlite3")})
        p.start()
        self.addCleanup(p.stop)
        saldo.olvidar_cache()
        self.addCleanup(saldo.olvidar_cache)
        aviso = mock.patch.object(planes, "notify_owner", return_value={"status": "sent"})
        self.aviso = aviso.start()
        self.addCleanup(aviso.stop)
        self.memory = SessionMemory(None)
        for c in ("amigo", "otro", "losetaschile"):
            self.memory.register_client(c, "STARTER")

    def con_saldo(self, cliente="amigo", n=2):
        saldo.activar(cliente)
        if n:
            saldo.cargar(cliente, n, "diego")

    def hablar(self, contacto, ahora=T0, cliente="amigo"):
        return planes.admitir(self.memory, cliente, contacto, ahora=ahora)


class CuentaTest(SaldoBase):
    def test_parte_en_cero_y_no_atiende(self):
        self.con_saldo(n=0)
        self.assertEqual(self.hablar("c1"), saldo.SIN_SALDO)

    def test_se_corta_en_cero_y_vuelve_al_cargar(self):
        self.con_saldo(n=2)
        self.assertIsNone(self.hablar("c1"))
        self.assertIsNone(self.hablar("c2"))
        self.assertEqual(self.hablar("c3"), saldo.SIN_SALDO)
        self.assertIsNone(self.hablar("c1"))            # la que ya pagó sigue
        saldo.cargar("amigo", 1, "diego")
        self.assertIsNone(self.hablar("c3"))

    def test_no_usa_el_saldo_de_otro_negocio(self):
        self.con_saldo("amigo", 1)
        self.con_saldo("otro", 50)
        self.hablar("c1")
        self.assertEqual(self.hablar("c2"), saldo.SIN_SALDO)
        self.assertEqual(saldo.estado("otro")["disponibles"], 50)

    def test_no_se_reinicia_con_el_mes(self):
        self.con_saldo(n=1)
        self.hablar("c1")
        self.assertEqual(self.hablar("c2", T0 + timedelta(days=40)), saldo.SIN_SALDO)

    def test_a_las_24_horas_es_otra_conversacion(self):
        self.con_saldo(n=1)
        self.hablar("c1")
        self.assertIsNone(self.hablar("c1", T0 + timedelta(hours=23)))
        self.assertEqual(self.hablar("c1", T0 + timedelta(hours=25)), saldo.SIN_SALDO)

    def test_una_charla_larga_descuenta_otra(self):
        self.con_saldo(n=2)
        for _ in range(SALDO_RESPUESTAS_POR_CONVERSACION + 1):
            self.assertIsNone(self.hablar("c1"))
        self.assertEqual(saldo.estado("amigo")["disponibles"], 0)

    def test_lo_que_nunca_se_envia_tambien_se_cobra(self):
        """Claude cuesta igual si la respuesta termina en una derivación: autorizar es cobrar."""
        self.con_saldo(n=1)
        pasaron = sum(self.hablar("c1", T0 + timedelta(minutes=6 * i)) is None for i in range(200))
        self.assertEqual(pasaron, SALDO_RESPUESTAS_POR_CONVERSACION)

    def test_mensajes_simultaneos_no_pasan_el_tope_de_respuestas(self):
        self.con_saldo(n=1)
        res = []
        hilos = [threading.Thread(target=lambda: res.append(saldo.admitir("amigo", "c1", ahora=T0)))
                 for _ in range(40)]
        [h.start() for h in hilos]
        [h.join() for h in hilos]
        self.assertEqual(res.count(None), SALDO_RESPUESTAS_POR_CONVERSACION)

    def test_si_el_motor_falla_sin_gastar_se_devuelve(self):
        self.con_saldo(n=1)
        ahora = datetime.now(timezone.utc)
        self.hablar("c1", ahora)
        with mock.patch.object(saldo.consumo, "gasto_desde", return_value=0.01):
            planes.devolver_prepago(self.memory, "amigo", "c1", ahora)
        self.assertEqual(saldo.estado("amigo")["disponibles"], 0)      # Claude ya había cobrado
        with mock.patch.object(saldo.consumo, "gasto_desde", return_value=0.0):
            planes.devolver_prepago(self.memory, "amigo", "c1", ahora)
        self.assertEqual(saldo.estado("amigo")["disponibles"], 1)

    def test_dos_mensajes_a_la_vez_no_gastan_el_mismo_cupo(self):
        self.con_saldo(n=5)
        res = []
        hilos = [threading.Thread(target=lambda i=i: res.append(saldo.admitir("amigo", f"c{i}", ahora=T0)))
                 for i in range(20)]
        [h.start() for h in hilos]
        [h.join() for h in hilos]
        self.assertEqual((res.count(None), res.count(saldo.SIN_SALDO)), (5, 15))

    def test_no_guarda_el_telefono(self):
        self.con_saldo()
        self.hablar("56911112222")
        with open(saldo.ruta(), "rb") as f:
            self.assertNotIn(b"56911112222", f.read())


class CargaTest(SaldoBase):
    def test_la_misma_clave_no_suma_dos_veces(self):
        self.con_saldo(n=0)
        for _ in range(2):
            saldo.cargar("amigo", 40, "diego", clave="abc")
        self.assertEqual(saldo.estado("amigo")["disponibles"], 40)
        with self.assertRaises(saldo.SaldoError):
            saldo.cargar("amigo", 41, "diego", clave="abc")

    def test_cantidades_invalidas(self):
        self.con_saldo(n=3)
        for mala in (0, True, 1.5, 10**9, -4):
            with self.assertRaises(saldo.SaldoError):
                saldo.cargar("amigo", mala, "diego")
        self.assertEqual(saldo.cargar("amigo", -3, "diego")["disponibles"], 0)

    def test_pooledge_nunca_es_prepago(self):
        with self.assertRaises(saldo.SaldoError):
            saldo.activar("losetaschile")
        with mock.patch.object(saldo, "_db", side_effect=AssertionError("no debe leer el saldo")):
            self.assertFalse(saldo.es_prepago("losetaschile"))


class FallaTest(SaldoBase):
    def test_si_no_se_puede_leer_no_atiende(self):
        self.con_saldo()
        with mock.patch.object(saldo, "_db", side_effect=OSError("disco")):
            self.assertIsNotNone(planes.admitir(self.memory, "amigo", "c1", ahora=T0))
            # PoolEdge no depende de este registro.
            self.assertIsNone(planes.admitir(self.memory, "losetaschile", "c1", ahora=T0,
                                             controlar_tope=False))

    def test_si_se_pierde_el_archivo_queda_en_cero(self):
        self.con_saldo()
        self.memory.clients["amigo"]["prepago"] = True
        os.remove(saldo.ruta())
        self.assertEqual(self.hablar("c1"), saldo.SIN_SALDO)

    def test_tope_diario_tambien_vale(self):
        self.con_saldo()
        with mock.patch.object(planes.consumo, "gasto_hoy", return_value=99.0):
            self.assertIn("Tope diario", self.hablar("c1"))
        self.assertEqual(saldo.estado("amigo")["disponibles"], 2)


class MensajeRealTest(SaldoBase):
    """El camino completo de un WhatsApp entrante, con el modelo simulado."""

    def recibir(self, respuesta):
        from zero.agents import build_agents
        from zero.orchestrator import Zero
        from zero.crm import CRM
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        zero = Zero(build_agents(mock=True), memory=self.memory, crm=CRM(os.path.join(d.name, "crm.json")))
        self.memory.clients["amigo"]["agent_profile"] = {"whatsapp_number": "56911110000"}
        with mock.patch.object(zero, "converse_result", side_effect=respuesta) as modelo, \
             mock.patch.object(zero, "_deliver", return_value={"status": "error", "error": "x"}), \
             mock.patch.object(zero, "_notify_review_group"):
            try:
                zero.handle_inbound("56933334444", "hola", to_phone_id="56911110000")
            except RuntimeError:
                pass
        self.assertEqual(modelo.call_count, 1)

    def test_una_derivacion_descuenta(self):
        self.con_saldo(n=2)
        with mock.patch.object(saldo.consumo, "gasto_desde", return_value=0.05):
            self.recibir(lambda *a, **k: {"reply": "", "intent": "handoff"})
        self.assertEqual(saldo.estado("amigo")["disponibles"], 1)

    def test_el_motor_caido_no_descuenta(self):
        self.con_saldo(n=2)
        self.recibir(RuntimeError("motor caído"))
        self.assertEqual(saldo.estado("amigo")["disponibles"], 2)


class ReservaTest(SaldoBase):
    def lectura(self, disponible, costo=0.1, gasto=0.0):
        self.memory.clients["losetaschile"]["whatsapp_claude_credit"] = {
            "available": disponible, "capacity": 100, "at": T0.isoformat()}
        for p in (mock.patch("zero.pooledge_credit.credit_status",
                             return_value={"available": disponible, "at": T0.isoformat()}),
                  mock.patch.object(saldo, "_costo_conversacion", return_value=costo),
                  mock.patch.object(saldo.consumo, "gasto_desde", return_value=gasto)):
            p.start()
            self.addCleanup(p.stop)

    def test_avisa_si_no_alcanza_sin_tocar_la_reserva(self):
        self.con_saldo(n=10)
        self.lectura(SALDO_RESERVA_POOLEDGE_USD + 1.0)
        self.assertTrue(saldo.cobertura(self.memory)["alcanza"])
        self.assertFalse(saldo.cobertura(self.memory, extra=1)["alcanza"])

    def test_sin_lectura_no_dice_que_alcanza(self):
        self.con_saldo(n=10)
        self.assertIsNone(saldo.cobertura(self.memory)["alcanza"])

    def test_lo_gastado_por_prepagos_se_descuenta_de_la_lectura(self):
        self.con_saldo(n=1)
        self.lectura(20.0, gasto=3.0)
        self.assertEqual(saldo.cobertura(self.memory)["saldo_usd"], 17.0)

    def test_en_la_reserva_se_detienen_los_prepagos_y_no_pooledge(self):
        self.con_saldo(n=10)
        self.lectura(SALDO_RESERVA_POOLEDGE_USD)
        self.assertEqual(self.hablar("c1"), saldo.SIN_RESPALDO)
        self.assertIsNone(planes.admitir(self.memory, "losetaschile", "c1", ahora=T0,
                                         controlar_tope=False))


if __name__ == "__main__":
    unittest.main()
