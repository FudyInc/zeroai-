"""La tanda verifica el frontend con build Y tests: el juez exige ver ambos."""
import importlib.util
import pathlib
import subprocess
import tempfile
import unittest
from unittest import mock

_ruta = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "tanda.py"
_spec = importlib.util.spec_from_file_location("tanda", _ruta)
tanda = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tanda)


class FrontendDeLaTanda(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.d / "frontend" / "node_modules").mkdir(parents=True)

    def correr(self, *codigos):
        respuestas = [subprocess.CompletedProcess([], c, f"salida {i}", "") for i, c in enumerate(codigos)]
        with mock.patch.object(tanda.subprocess, "run", side_effect=respuestas) as run:
            ok, salida = tanda.correr_build(self.d)
        return ok, salida, [c.args[0] for c in run.call_args_list]

    def test_corre_build_y_tests(self):
        ok, salida, cmds = self.correr(0, 0)
        self.assertTrue(ok)
        self.assertEqual(cmds, [["npm", "run", "build"], ["npm", "run", "test"]])
        self.assertIn("npm run test", salida)

    def test_build_rojo_no_corre_tests(self):
        ok, _, cmds = self.correr(1)
        self.assertFalse(ok)
        self.assertEqual(cmds, [["npm", "run", "build"]])

    def test_tests_rojos_rechazan(self):
        ok, salida, _ = self.correr(0, 1)
        self.assertFalse(ok)
        self.assertIn("código 1", salida)


if __name__ == "__main__":
    unittest.main()
