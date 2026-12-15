"""Contrato del día autónomo en la frontera con las dos CLI."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from zero import config, motor_agente


class MotorDelDia(unittest.TestCase):
    def setUp(self):
        self.cwd = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"HOME": "/home/test", "PATH": "/bin"},
                                     clear=True))
        self.run = self.enterContext(patch.object(subprocess, "run"))
        # Sin respaldo salvo en los tests que lo prueban: el resto mide un solo motor.
        self.enterContext(patch.object(config, "DIA_RESPALDO_CLAUDE", frozenset()))
        self.respuesta(0, '{"type":"text","part":{"text":"listo"}}')

    def respuesta(self, codigo, salida, stderr=""):
        self.run.return_value = subprocess.CompletedProcess([], codigo, salida, stderr)

    def correr(self, paso="ejecutor", **kwargs):
        return motor_agente.correr_agente(paso, "encargo", cwd=self.cwd, timeout=11, **kwargs)

    def test_planificador_y_ejecutor_usan_opencode(self):
        eventos = [
            {"type": "tool_use", "part": {"text": "resultado de una herramienta"}},
            {"type": "text", "part": {"text": '{"tareas": []}'}},
        ]
        self.respuesta(0, "\n".join(map(json.dumps, eventos)), "información del proceso")
        os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "solo-test"
        for paso in ("planificador", "ejecutor"):
            with self.subTest(paso=paso):
                self.assertEqual(self.correr(paso, sistema="reglas"),
                                 (True, '{"tareas": []}', "opencode"))
                args, opciones = self.run.call_args
                self.assertEqual(args[0][:2], ["opencode", "run"])
                self.assertEqual(args[0][args[0].index("-m") + 1], config.DIA_MODELO_OPENCODE)
                self.assertEqual(opciones["input"], "reglas\n\nencargo")
                self.assertEqual(Path(opciones["cwd"]), self.cwd)
                self.assertEqual(opciones["timeout"], 11)
                self.assertNotIn("SUPABASE_SERVICE_ROLE_KEY", opciones["env"])

    def test_juez_usa_comando_claude(self):
        self.respuesta(0, '{"aprobado": true}')
        self.assertEqual(self.correr("juez", sistema="reglas", modelo_claude="sonnet"),
                         (True, '{"aprobado": true}', "claude"))
        self.assertEqual(self.run.call_args.args[0],
                         ["claude", "-p", "encargo", "--model", "sonnet",
                          "--append-system-prompt", "reglas"])

    def test_claude_usa_la_suscripcion_sin_la_llave_de_la_api(self):
        os.environ["ANTHROPIC_API_KEY"] = "sk-de-pago"
        os.environ["ANTHROPIC_AUTH_TOKEN"] = "otro-token"
        self.respuesta(0, '{"aprobado": true}')
        self.correr("juez", modelo_claude="sonnet")
        entorno = self.run.call_args.kwargs["env"]
        self.assertNotIn("ANTHROPIC_API_KEY", entorno)
        self.assertNotIn("ANTHROPIC_AUTH_TOKEN", entorno)
        self.assertEqual(entorno["HOME"], "/home/test")

    def test_sin_cupo_de_opencode_repite_con_claude(self):
        cuota = subprocess.CompletedProcess([], 1, "", "Rate limit exceeded: free-models-per-day")
        claude = subprocess.CompletedProcess([], 0, "hecho con claude", "")
        self.run.side_effect = [cuota, claude]
        with patch.object(config, "DIA_RESPALDO_CLAUDE", frozenset({"ejecutor"})):
            self.assertEqual(self.correr(modelo_claude="sonnet"), (True, "hecho con claude", "claude"))
        self.assertEqual(self.run.call_count, 2)
        self.assertEqual(self.run.call_args.args[0][:2], ["claude", "-p"])

    def test_otro_fallo_de_opencode_no_usa_respaldo(self):
        self.respuesta(1, "", "error de sintaxis en el encargo")
        with patch.object(config, "DIA_RESPALDO_CLAUDE", frozenset({"ejecutor"})):
            ok, _, motor = self.correr()
        self.assertFalse(ok)
        self.assertEqual((motor, self.run.call_count), ("opencode", 1))

    def test_paso_sin_respaldo_no_cambia_de_motor(self):
        self.respuesta(1, "", "HTTP 429")
        with patch.object(config, "DIA_RESPALDO_CLAUDE", frozenset({"ejecutor"})):
            ok, _, motor = self.correr("planificador")
        self.assertFalse(ok)
        self.assertEqual((motor, self.run.call_count), ("opencode", 1))

    def test_entorno_selecciona_claude_para_ejecutor(self):
        os.environ["ZERO_DIA_MOTOR_EJECUTOR"] = "claude"
        self.respuesta(0, "listo")
        self.assertEqual(self.correr(modelo_claude="haiku"), (True, "listo", "claude"))
        self.assertEqual(self.run.call_args.args[0], ["claude", "-p", "encargo",
                         "--model", "haiku", "--permission-mode", "acceptEdits"])

    def test_error_de_cuota_aun_cuando_cli_sale_con_cero(self):
        eventos = [{"type": "text", "part": {"text": "trabajo incompleto"}},
                   {"type": "error", "error": {"name": "APIError", "data": {
                       "message": "HTTP 429 por cuota", "statusCode": 429}}}]
        self.respuesta(0, "\n".join(map(json.dumps, eventos)))
        self.fallo_unico("429")

    def fallo_unico(self, motivo):
        ok, salida, motor = self.correr()
        self.assertFalse(ok)
        self.assertEqual(motor, "opencode")
        self.assertIn(motivo, salida)
        self.run.assert_called_once()
        self.assertEqual(self.run.call_args.args[0][0], "opencode")

    def test_codigo_no_cero_no_reintenta(self):
        self.respuesta(1, "", "429")
        self.fallo_unico("429")

    def test_timeout(self):
        self.run.side_effect = subprocess.TimeoutExpired("opencode", 11)
        self.fallo_unico("11")

    def test_binario_ausente(self):
        self.run.side_effect = FileNotFoundError("opencode")
        self.fallo_unico("opencode")

    def test_sin_texto_no_es_exito(self):
        for stdout in ("", '{"type":"step_finish","part":{"reason":"stop"}}'):
            with self.subTest(stdout=stdout):
                self.run.reset_mock()
                self.respuesta(0, stdout)
                self.fallo_unico("salida")

    def test_bloquea_cada_nombre_sensible_antes_del_proceso(self):
        for nombre in ("state.json", "crm.json", "crm-retenido.json", "users.json",
                       ".env", "whatsapp-web-events.sqlite3", ".runtime"):
            with self.subTest(nombre=nombre), tempfile.TemporaryDirectory() as carpeta:
                self.cwd = Path(carpeta)
                ruta = self.cwd / nombre
                if nombre == ".runtime":
                    ruta.mkdir()
                else:
                    ruta.touch()
                ok, salida, motor = self.correr()
                self.assertFalse(ok)
                self.assertEqual(motor, "opencode")
                self.assertIn(nombre, salida)
                self.run.assert_not_called()

    def test_motor_desconocido_falla_antes_del_proceso(self):
        os.environ["ZERO_DIA_MOTOR_PLANIFICADOR"] = "otro"
        ok, salida, _ = self.correr("planificador")
        self.assertFalse(ok)
        self.assertIn("otro", salida)
        self.run.assert_not_called()
