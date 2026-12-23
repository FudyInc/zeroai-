"""La prueba diaria distingue un motor caído (2) de una regla rota (1)."""
import contextlib
import importlib.util
import io
import json
import pathlib
import unittest
from unittest import mock

RUTA = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "probar-agente.py"


def _modulo():
    spec = importlib.util.spec_from_file_location("probar_agente", RUTA)
    m = importlib.util.module_from_spec(spec)
    with mock.patch("zero._env.load_env"):
        spec.loader.exec_module(m)
    return m


class _Motor:
    model, base_url = "falso", "http://falso"

    def __init__(self, salida):
        self.salida = salida

    def complete(self, *a, **k):
        if isinstance(self.salida, Exception):
            raise self.salida
        return self.salida


class PruebaDiaria(unittest.TestCase):
    def _correr(self, motor, argv=("probar-agente.py", "--avisar")):
        from zero.crm import CRM
        from zero.memory import SessionMemory
        m, out = _modulo(), io.StringIO()
        with mock.patch.object(m, "_motor", return_value=motor), \
             mock.patch.object(m, "make_memory", return_value=SessionMemory()), \
             mock.patch.object(m, "make_crm", return_value=CRM()), \
             mock.patch.object(m, "GOLDEN_PAUSA_S", 0), \
             mock.patch("sys.argv", list(argv)), \
             mock.patch("zero.alerts.notify_owner", return_value={"status": "sent"}) as aviso, \
             contextlib.redirect_stdout(out):
            return m.main(), out.getvalue(), aviso

    def test_motor_caido_sale_con_2_y_no_acusa_al_agente(self):
        codigo, salida, aviso = self._correr(_Motor(RuntimeError("sin conexión")))
        self.assertEqual(codigo, 2)
        self.assertIn("el motor no respondió", salida)
        self.assertNotIn("regla(s) rota(s)", salida)
        aviso.assert_not_called()

    def test_sin_key_sale_con_2(self):
        codigo, salida, aviso = self._correr(None)
        self.assertEqual(codigo, 2)
        aviso.assert_not_called()

    def test_regla_rota_se_avisa_aunque_el_motor_caiga_despues(self):
        malo = json.dumps({"status": "done", "result": {"reply": "Cuesta $49.980", "intent": "pricing"}})

        class SeCae(_Motor):
            llamadas = 0

            def complete(self, *a, **k):
                self.llamadas += 1
                if self.llamadas > 2:      # el primer caso: respuesta y su corrección
                    raise RuntimeError("HTTP 429")
                return self.salida

        codigo, salida, aviso = self._correr(SeCae(malo))
        self.assertEqual(codigo, 1)
        self.assertIn("HTTP 429", salida)
        aviso.assert_called_once()

    def test_regla_rota_de_verdad_sigue_avisando(self):
        malo = json.dumps({"status": "done", "result": {"reply": "Cuesta $49.980", "intent": "pricing"}})
        codigo, salida, aviso = self._correr(_Motor(malo))
        self.assertEqual(codigo, 1)
        self.assertIn("regla(s) rota(s)", salida)
        aviso.assert_called_once()


if __name__ == "__main__":
    unittest.main()
