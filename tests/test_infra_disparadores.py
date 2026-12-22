"""Vigilancia de infraestructura: reinicios, timers, canal de aviso y aviso inmediato.

Sin systemd ni red: `run` y `notificar` se inyectan.
"""
import importlib.util
import os
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from zero import salud_infra
from zero.salud_clientes import NO_URGENTE

RAIZ = Path(__file__).resolve().parent.parent


def _script(nombre):
    spec = importlib.util.spec_from_file_location(nombre.replace("-", "_"), RAIZ / "scripts" / f"{nombre}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    os.environ.pop("HEALTHCHECK_PING_URL", None)
    return m


def _run(salida="", codigo=0, err=""):
    return mock.Mock(return_value=SimpleNamespace(returncode=codigo, stdout=salida, stderr=err))


class Reinicios(unittest.TestCase):
    def test_bucle_es_falla_estable_y_detalle_no_urgente(self):
        estado = {"nrestarts": {"user:zero-dashboard": 10}}
        f = salud_infra.revisar_reinicios([("zero-dashboard", True)], estado, 2, _run("NRestarts=40\n"))
        self.assertEqual(f[0], "el servicio zero-dashboard está reiniciándose en bucle")
        self.assertTrue(f[1].startswith(NO_URGENTE))
        self.assertEqual(estado["nrestarts"]["user:zero-dashboard"], 40)

    def test_primera_vez_y_contador_que_baja_son_linea_base(self):
        estado = {}
        self.assertEqual(salud_infra.revisar_reinicios([("zero-backend", False)], estado, 2, _run("NRestarts=900\n")), [])
        self.assertEqual(salud_infra.revisar_reinicios([("zero-backend", False)], estado, 2, _run("NRestarts=0\n")), [])

    def test_dentro_del_umbral_no_avisa(self):
        estado = {"nrestarts": {"system:zero-backend": 5}}
        self.assertEqual(salud_infra.revisar_reinicios([("zero-backend", False)], estado, 2, _run("NRestarts=7\n")), [])

    def test_systemctl_falla_se_reporta_sin_urgencia_falsa(self):
        f = salud_infra.revisar_reinicios([("x", False)], {}, 2, _run(codigo=1, err="boom"))
        self.assertEqual(len(f), 1)
        self.assertTrue(f[0].startswith(NO_URGENTE))

    def test_usa_user_solo_para_unidades_de_usuario(self):
        run = _run("NRestarts=1\n")
        salud_infra.revisar_reinicios([("a", True), ("b", False)], {}, 2, run)
        self.assertIn("--user", run.call_args_list[0][0][0])
        self.assertNotIn("--user", run.call_args_list[1][0][0])


class Timers(unittest.TestCase):
    AHORA = 1_800_000_000.0

    def _f(self, props):
        return salud_infra.revisar_timers([("zero-dia.timer", True)], 36, self.AHORA, _run(props))

    def test_reciente_ok(self):
        self.assertEqual(self._f(f"LoadState=loaded\nActiveState=active\nLastTriggerUSec=@{self.AHORA - 3600}\n"), [])

    def test_viejo_falla(self):
        f = self._f(f"LoadState=loaded\nActiveState=active\nLastTriggerUSec=@{self.AHORA - 37 * 3600}\n")
        self.assertEqual(f, ["el timer zero-dia.timer no se dispara hace más de 36 h"])

    def test_nunca_disparado_falla(self):
        self.assertEqual(len(self._f("LoadState=loaded\nActiveState=active\nLastTriggerUSec=\n")), 1)

    def test_formato_real_de_systemd(self):
        # Salida real de `TZ=UTC systemctl --user show zero-dia.timer` (2026-12-19).
        ahora = salud_infra.epoch("Sat 2026-12-19 16:06:55 UTC") + 3600
        self.assertEqual(salud_infra.epoch("Sat 2026-12-19 16:06:55 UTC"), 1797696415.0)
        self.assertEqual(salud_infra.epoch("@1797696415"), 1797696415.0)
        self.assertIsNone(salud_infra.epoch(""))
        ok = "LoadState=loaded\nActiveState=active\nLastTriggerUSec=Sat 2026-12-19 16:06:55 UTC\n"
        self.assertEqual(salud_infra.revisar_timers([("zero-dia.timer", True)], 36, ahora, _run(ok)), [])
        viejo = salud_infra.revisar_timers([("zero-dia.timer", True)], 36, ahora + 40 * 3600, _run(ok))
        self.assertEqual(viejo, ["el timer zero-dia.timer no se dispara hace más de 36 h"])

    def test_nunca_disparado_pero_recien_activo_es_linea_base(self):
        f = self._f(f"LoadState=loaded\nActiveState=active\nLastTriggerUSec=\nActiveEnterTimestamp=@{self.AHORA - 3600}\n")
        self.assertEqual(len(f), 1)
        self.assertTrue(f[0].startswith(NO_URGENTE))
        viejo = self._f(f"LoadState=loaded\nActiveState=active\nLastTriggerUSec=\nActiveEnterTimestamp=@{self.AHORA - 40 * 3600}\n")
        self.assertEqual(viejo, ["el timer zero-dia.timer nunca se ha disparado"])

    def test_sin_bus_de_usuario_nunca_es_urgente(self):
        f = salud_infra.revisar_timers([("zero-dia.timer", True)], 36, self.AHORA,
                                       _run(codigo=1, err="Failed to connect to bus: No medium found"))
        self.assertEqual(len(f), 1)
        self.assertTrue(f[0].startswith(NO_URGENTE))

    def test_servidor_salta_los_timers_de_usuario(self):
        salud = _script("revisar-salud")
        run = mock.Mock(return_value=SimpleNamespace(
            returncode=1, stdout="", stderr="Failed to connect to bus"))
        env = {"ZERO_SALUD_DASHBOARD_USUARIO": "0", "ZERO_SALUD_SERVICIOS": "zero-backend",
               "ZERO_SALUD_PRUEBA_DIARIA": "0"}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(
                os.environ, dict(env, ZERO_SALUD_ESTADO=d + "/s.json", WHATSAPP_PROVIDER="meta",
                                 OWNER_EMAIL_TO="a@b.cl")), \
                mock.patch.object(salud, "_servicio", return_value=True), \
                mock.patch.object(salud, "_http", return_value=True), \
                mock.patch.object(salud, "_estado_retenido", return_value=[]), \
                mock.patch.object(salud, "_anthropic_principal", return_value=True), \
                mock.patch.object(salud, "_corrio_en_mock", return_value=[]), \
                mock.patch.object(salud, "_dia_autonomo", return_value=[]), \
                mock.patch.object(salud, "_leer_memoria", side_effect=OSError), \
                mock.patch.object(salud.salud_infra, "_show", wraps=lambda u, p, usr, r=None: (_ for _ in ()).throw(
                    RuntimeError("Failed to connect to bus")) if usr else {"LoadState": "not-found", "NRestarts": "0"}) as show:
            salud.os.environ["ANTHROPIC_API_KEY"] = "x"
            fallas = salud.revisar()
        self.assertFalse([c for c in show.call_args_list if c[0][2]])   # ninguna consulta --user
        self.assertFalse([f for f in fallas if "bus" in f.lower()])

    def test_inactivo_falla_y_no_instalado_se_salta(self):
        self.assertEqual(self._f("LoadState=loaded\nActiveState=inactive\nLastTriggerUSec=\n"),
                         ["el timer zero-dia.timer no está activo"])
        self.assertEqual(self._f("LoadState=not-found\nActiveState=inactive\nLastTriggerUSec=\n"), [])


class CanalDeAviso(unittest.TestCase):
    def test_sin_destinatarios_es_falla_inequivoca(self):
        with mock.patch.dict(os.environ, {"OWNER_WHATSAPP_TO": "", "OWNER_EMAIL_TO": ""}), \
                mock.patch("builtins.print") as p:
            f = salud_infra.revisar_canal_de_aviso()
        self.assertEqual(f, [salud_infra.SIN_CANAL])
        self.assertFalse(f[0].startswith(NO_URGENTE))
        p.assert_called_once_with(salud_infra.SIN_CANAL)

    def test_con_uno_basta_y_pausado_cuenta_como_vacio(self):
        with mock.patch.dict(os.environ, {"OWNER_WHATSAPP_TO": "", "OWNER_EMAIL_TO": "a@b.cl"}):
            self.assertEqual(salud_infra.revisar_canal_de_aviso(), [])
        with mock.patch.dict(os.environ, {"OWNER_WHATSAPP_TO": "1", "OWNER_EMAIL_TO": "",
                                          "OWNER_WHATSAPP_PAUSED": "1"}):
            self.assertEqual(salud_infra.revisar_canal_de_aviso(), [salud_infra.SIN_CANAL])


class EstadoYRegistro(unittest.TestCase):
    def test_estado_corrupto_arranca_de_cero_y_se_graba(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ZERO_SALUD_ESTADO": d + "/s.json"}):
            Path(d, "s.json").write_text("{no es json")
            self.assertEqual(salud_infra.leer_estado(), {})
            salud_infra.grabar_estado({"a": 1})
            self.assertEqual(salud_infra.leer_estado(), {"a": 1})

    def test_main_registra_sin_canal_para_estado_md(self):
        salud = _script("revisar-salud")
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"ZERO_SALUD_ESTADO": d + "/s.json"}), \
                mock.patch.object(salud, "revisar", return_value=[salud_infra.SIN_CANAL]), \
                mock.patch.object(salud, "notify_owner", return_value={"status": "skipped"}), \
                mock.patch.object(salud, "_latido"), mock.patch("sys.argv", ["revisar-salud.py"]):
            self.assertEqual(salud.main(), 1)
            e = salud_infra.leer_estado()
        self.assertTrue(e["sin_canal_de_aviso"])
        self.assertEqual(e["urgentes"], [salud_infra.SIN_CANAL])


class AvisoFalla(unittest.TestCase):
    def setUp(self):
        self.m = _script("aviso-falla")

    def test_incluye_journal_y_usa_ventana_de_config(self):
        run = _run("linea uno\n\n" + "x" * 500 + "\n")
        notif = mock.Mock(return_value={"status": "sent"})
        self.assertEqual(self.m.main(["zero-dashboard.service", "--usuario"], run=run, notificar=notif), 0)
        texto = notif.call_args[0][0]
        self.assertIn("zero-dashboard.service", texto)
        self.assertIn("linea uno", texto)
        self.assertNotIn("x" * 200, texto)               # líneas recortadas
        self.assertIn("--user", run.call_args[0][0])
        self.assertEqual(notif.call_args[1]["kind"], "falla:user:zero-dashboard.service")
        from zero.config import AVISO_FALLA_REPETIR_MINUTOS
        self.assertEqual(notif.call_args[1]["throttle_minutes"], AVISO_FALLA_REPETIR_MINUTOS)

    def test_journal_ilegible_igual_avisa(self):
        notif = mock.Mock(return_value={"status": "skipped", "reason": "sin destinatario"})
        self.assertEqual(self.m.main(["zero-backend.service"], run=_run(codigo=1, err="sin permisos"),
                                     notificar=notif), 0)
        self.assertIn("no se pudo leer el journal", notif.call_args[0][0])

    def test_antirrebote_real_no_repite_en_la_ventana(self):
        from zero import alerts
        outbox = mock.Mock()
        outbox.send.return_value = {"status": "sent"}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(
                os.environ, {"ALERTAS_PATH": d + "/a.json", "OWNER_WHATSAPP_TO": "1",
                             "OWNER_WHATSAPP_PAUSED": "0", "OWNER_EMAIL_TO": ""}):
            alerts._last_sent.clear()
            kw = dict(kind="falla:system:zero-backend.service", throttle_minutes=60, outbox=outbox)
            self.assertEqual(alerts.notify_owner("x", now=1000.0, **kw)["status"], "sent")
            self.assertEqual(alerts.notify_owner("x", now=1000.0 + 59 * 60, **kw)["status"], "throttled")
            self.assertEqual(alerts.notify_owner("x", now=1000.0 + 61 * 60, **kw)["status"], "sent")
            alerts._last_sent.clear()


class UnidadesDelRepo(unittest.TestCase):
    ENGANCHADAS = ["zero-backend", "zero-tunnel", "zero-dia", "zero-golden", "zero-respaldo", "zero-salud",
                   "zero-estado", "pooledge-excel-sync", "zero-dashboard.user"]

    def test_onfailure_en_cada_unidad_vigilada(self):
        for n in self.ENGANCHADAS:
            t = (RAIZ / "deploy" / f"{n}.service").read_text("utf-8")
            self.assertIn("OnFailure=zero-aviso-falla@%n.service", t, n)

    def test_plantillas_existen_y_llaman_al_script(self):
        for p in ("deploy/zero-aviso-falla@.service", "deploy/zero-aviso-falla@.user.service",
                  "deploy/servidor/units/zero-aviso-falla@.service"):
            t = (RAIZ / p).read_text("utf-8")
            self.assertRegex(t, r"scripts/aviso-falla\.py %i", p)

    def test_backend_nunca_se_rinde_pero_con_backoff(self):
        for p in ("deploy/zero-backend.service", "deploy/servidor/units/zero-backend.service"):
            t = (RAIZ / p).read_text("utf-8")
            self.assertIn("StartLimitIntervalSec=0", t, p)
            self.assertRegex(t, r"RestartMaxDelaySec=\d+", p)

    def test_dashboard_tiene_limite_de_arranques(self):
        t = (RAIZ / "deploy/zero-dashboard.user.service").read_text("utf-8")
        self.assertRegex(t, r"StartLimitBurst=\d+")
        self.assertRegex(t, r"RestartSteps=\d+")

    def test_golden_timer_recupera_corridas_perdidas(self):
        t = (RAIZ / "deploy/zero-golden.timer").read_text("utf-8")
        self.assertRegex(t, r"(?m)^Persistent=true$")


if __name__ == "__main__":
    unittest.main()
