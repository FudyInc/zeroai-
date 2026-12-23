"""Salud por empresa sobre memoria aislada y eventos de prueba."""
import copy
import json
import os
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from tests.test_salud_urgente import _cargar
from zero import config, salud_clientes
from zero.client_data import client_data
from zero.memory import SessionMemory
from zero.whatsapp_web import _connect_events


class SaludClientes(unittest.TestCase):
    ahora = datetime(2026, 12, 4, 18, tzinfo=timezone.utc)
    cliente = "losetaschile"
    telefono = "56900000001"
    consulta = "consulta privada de prueba"

    def setUp(self):
        temporal = tempfile.TemporaryDirectory()
        self.addCleanup(temporal.cleanup)
        entorno = mock.patch.dict(os.environ, {
            "WHATSAPP_PROVIDER": "web",
            "WHATSAPP_WEB_CLIENT_PORTS": json.dumps({self.cliente: 8891, "otro": 8892}),
            "WHATSAPP_WEB_EVENT_DB": str(Path(temporal.name) / "eventos.sqlite3"),
        }, clear=True)
        entorno.start()
        self.addCleanup(entorno.stop)
        # config lee DEFAULT_INBOUND_CLIENT_ID del .env al importarse; con el de
        # producción (losetaschile) el cliente de prueba dejaba de tener puente propio.
        defecto = mock.patch.object(config, "DEFAULT_INBOUND_CLIENT_ID", "zeroai")
        defecto.start()
        self.addCleanup(defecto.stop)
        self.memory = SessionMemory()
        self.registrar(self.cliente, self.telefono)
        self.nombre = client_data(self.memory, self.cliente).rules()["display_name"]
        parche = mock.patch.object(salud_clientes, "bridge_request",
                                   return_value={"state": "ready", "qr": None})
        self.puente = parche.start()
        self.addCleanup(parche.stop)

    def registrar(self, cliente, numero, modo="automatic"):
        self.memory.register_client(cliente, "GROWTH")
        self.memory.set_client_agent_profile(cliente, {
            "whatsapp_number": numero, "response_mode": modo,
        })

    def accion(self, accion, *, cliente=None, minutos=5, **campos):
        ts = (self.ahora - timedelta(minutes=minutos)).isoformat()
        self.memory.log(accion, client=cliente or self.cliente, ts=ts, **campos)

    def revisar(self):
        return salud_clientes.revisar_clientes(self.memory, ahora=self.ahora)

    def aviso(self, *, urgente=True):
        [aviso] = self.revisar()
        self.assertIn(self.nombre, aviso)
        self.assertEqual(aviso.startswith("[no urgente] "), not urgente)
        self.assertNotIn(self.telefono, aviso)
        self.assertNotIn(self.consulta, aviso)
        return aviso

    def test_puente_caido_o_con_qr_en_automatico_y_manual(self):
        for modo in ("automatic", "manual"):
            self.registrar(self.cliente, self.telefono, modo=modo)
            if modo == "manual":
                self.accion("pipeline_error")  # Solo el puente debe generar un aviso.
            for caido in (True, False):
                with self.subTest(modo=modo, caido=caido):
                    self.puente.side_effect = OSError(self.telefono) if caido else None
                    self.puente.return_value = {"state": "ready", "qr": self.consulta}
                    aviso = self.aviso()
                    self.assertIn("verificar el puente" if caido else "QR", aviso)
                    self.puente.assert_called_with("/status", client_id=self.cliente)

    def test_fallos_del_motor_sobre_el_umbral_en_la_ventana_del_cliente(self):
        self.registrar("otro", "56900000002")
        for _ in range(9):
            self.accion("reply", channel="whatsapp", lead=self.telefono, text=self.consulta)
            self.accion("reply", cliente="otro", channel="whatsapp")
        for motivo in ("El agente no pudo redactar una respuesta", "Sin saldo en Anthropic"):
            self.accion("whatsapp_review_required", reason=motivo, lead=self.telefono)
        self.accion("whatsapp_review_required", reason="El agente no tenía la información")
        self.accion("pipeline_error", stage="qualify", notes=self.consulta)
        self.accion("whatsapp_review_required", minutos=config.SALUD_CLIENTE_VENTANA_MIN + 1,
                    reason="Sin saldo en Anthropic")
        self.assertEqual(self.revisar(), [])  # 3 de 10 está justo en el umbral
        self.accion("whatsapp_review_required", reason="Sin saldo en Anthropic")
        primero = self.aviso()
        self.accion("pipeline_error", notes=self.consulta)
        self.assertEqual(self.aviso(), primero)

    def test_pipeline_error_sin_entrantes_tambien_avisa(self):
        self.accion("pipeline_error", stage="qualify", notes=self.consulta)
        self.aviso()

    def test_grupo_solo_avisa_fallos_recientes_del_cliente_activo(self):
        self.registrar("otro", "56900000002", modo="manual")
        self.accion("review_group_notice_failed", cliente="otro")
        self.accion("review_group_notice", reason=self.consulta)
        self.accion("review_group_notice_failed", minutos=config.SALUD_CLIENTE_VENTANA_MIN + 1)
        self.assertEqual(self.revisar(), [])
        self.accion("review_group_notice_failed", error=self.consulta, lead=self.telefono)
        primero = self.aviso()
        self.accion("review_group_notice_failed", error=self.telefono)
        self.assertEqual(self.aviso(), primero)

    def test_cliente_sin_perfil_ni_puente_ni_numero_no_se_revisa(self):
        # Registrado, pero sin perfil de agente, sin puerto y sin credenciales: no es un agente
        # de WhatsApp, así que sus fallos no entran en la salud.
        self.memory.register_client("fantasma", "GROWTH")
        self.accion("pipeline_error", cliente="fantasma", stage="qualify")
        self.assertEqual(self.revisar(), [])

    def test_cliente_con_puerto_pero_sin_perfil_se_revisa_igual(self):
        # El puerto explícito basta para vigilarlo: sin perfil, el modo es el automático.
        self.memory.register_client("otro", "GROWTH")
        self.accion("pipeline_error", cliente="otro")
        [aviso] = self.revisar()
        self.assertIn(client_data(self.memory, "otro").rules()["display_name"], aviso)
        self.assertIn("umbral de fallos", aviso)
        self.assertFalse(aviso.startswith(salud_clientes.NO_URGENTE))

    def test_telemetria_vacia_solo_consulta_el_puente(self):
        self.assertEqual(self.memory.actions, [])
        self.assertEqual(self.revisar(), [])
        self.puente.assert_called_once_with("/status", client_id=self.cliente)

    def test_sin_puertos_configurados_no_consulta_puentes(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("WHATSAPP_WEB_CLIENT_PORTS")
            self.assertEqual(self.revisar(), [])
        self.puente.assert_not_called()

    def test_puertos_mal_configurados_avisan_y_no_consultan_puentes(self):
        with mock.patch.dict(os.environ, {"WHATSAPP_WEB_CLIENT_PORTS": "{no es json"}):
            self.assertEqual(self.revisar(),
                             ["no se pudo leer la configuración de puentes WhatsApp Web por cliente"])
        self.puente.assert_not_called()

    def evento(self, clave, estado, cliente):
        payload = json.dumps({"id": clave, "client": cliente, "text": self.consulta})
        with closing(_connect_events()) as db, db:
            db.execute("INSERT INTO received(id, payload, status) VALUES (?, ?, ?)",
                       (clave, payload, estado))

    def test_atencion_suma_huecos_y_eventos_abiertos_de_la_misma_empresa(self):
        for i in range(config.SALUD_CLIENTE_ATENCION_MAX):
            self.memory.add_knowledge_gap(self.cliente, f"{self.consulta} {i}")
        cerrado = self.memory.add_knowledge_gap(self.cliente, self.consulta)
        self.memory.dismiss_knowledge_gap(self.cliente, cerrado["pregunta"])
        self.evento("cerrado", "archived", self.cliente)
        self.evento("ajeno", "needs_review", "otro")
        self.assertEqual(self.revisar(), [])
        self.evento("abierto", "needs_review", self.cliente)
        antes = copy.deepcopy(self.memory.snapshot())
        primero = self.aviso(urgente=False)
        self.assertEqual(self.memory.snapshot(), antes)
        self.evento("otro-abierto", "needs_review", self.cliente)
        self.assertEqual(self.aviso(urgente=False), primero)

    def test_sin_clientes_activos_no_agrega_avisos_ni_consulta_puertos_huerfanos(self):
        self.memory = SessionMemory()
        self.accion("pipeline_error")
        self.accion("review_group_notice_failed")
        self.assertEqual(self.revisar(), [])
        self.puente.assert_not_called()

    def test_revision_global_sin_clientes_extra_conserva_avisos_y_puente_unico(self):
        with mock.patch("zero._env.load_env"):
            salud = _cargar()
        base = {"state": "offline", "pendingInbound": 2}
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "clave-ficticia",
                                          "STATE_PATH": "estado-de-prueba.json"}), \
                mock.patch.object(salud, "_estado_retenido", return_value=[]), \
                mock.patch.object(salud, "_servicio", return_value=True), \
                mock.patch.object(salud, "_http", return_value=True), \
                mock.patch.object(salud, "_anthropic_principal", return_value=True), \
                mock.patch.object(salud, "_corrio_en_mock", return_value=[]), \
                mock.patch.object(salud, "_dia_autonomo", return_value=[]), \
                mock.patch.object(salud, "_prueba_diaria", return_value=[]), \
                mock.patch.object(salud.salud_infra, "revisar_reinicios", return_value=[]), \
                mock.patch.object(salud.salud_infra, "revisar_timers", return_value=[]), \
                mock.patch.object(salud.salud_infra, "revisar_canal_de_aviso", return_value=[]), \
                mock.patch.object(salud.salud_infra, "grabar_estado"), \
                mock.patch("zero.store.make_memory", return_value=SessionMemory()) as almacen, \
                mock.patch("zero.whatsapp_web.bridge_request", return_value=base) as defecto, \
                mock.patch("zero.whatsapp_web.inbox_stats", return_value={"counts": {"needs_review": 3}}):
            self.assertEqual(salud.revisar(), [
                "puente WhatsApp Web sin conexión (offline)",
                "puente WhatsApp Web: 2 mensajes aún no aceptados por el backend",
                salud.NO_URGENTE + "WhatsApp: 3 mensajes requieren revisión",
            ])
        defecto.assert_called_once_with("/status")
        self.puente.assert_not_called()
        ruta = Path(salud.__file__).resolve().parents[1] / "estado-de-prueba.json"
        self.assertTrue(almacen.called)
        self.assertTrue(all(Path(llamada.args[0]) == ruta for llamada in almacen.call_args_list))
