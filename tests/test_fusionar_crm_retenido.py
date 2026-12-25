"""Fusión del CRM retenido durante una caída de Supabase con la nube (lógica pura)."""
import contextlib
import importlib.util
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_spec = importlib.util.spec_from_file_location(
    "fusionar_crm_retenido", Path(__file__).resolve().parent.parent / "scripts" / "fusionar_crm_retenido.py")
f = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(f)


def lead(cid, key, updated, history=(), **extra):
    return dict({"client_id": cid, "key": key, "updated": updated, "history": list(history)}, **extra)


class PlanTest(unittest.TestCase):
    def test_lead_nuevo_se_sube(self):
        r = {"pe::1": lead("pe", "1", "2026-12-01")}
        subir, res = f.plan(r, {}, {}, omitidos=frozenset())
        self.assertEqual(res["nuevo"], ["pe::1"])
        self.assertEqual(subir["pe::1"], r["pe::1"])

    def test_cliente_omitido_no_se_sube(self):
        r = {"acme::1": lead("acme", "1", "2026-12-01")}
        subir, res = f.plan(r, {}, {}, omitidos=frozenset({"acme"}))
        self.assertEqual(subir, {})
        self.assertEqual(res["omitido_cliente"], ["acme::1"])

    def test_sin_cambios_durante_la_caida_se_omite(self):
        l = lead("pe", "1", "2026-11-01")
        nube = {"pe::1": lead("pe", "1", "2026-12-05", stage="won")}
        subir, res = f.plan({"pe::1": l}, nube, {"pe::1": dict(l)}, omitidos=frozenset())
        self.assertEqual(subir, {})
        self.assertEqual(res["sin_cambios"], ["pe::1"])

    def test_cambiado_gana_el_mas_reciente_y_une_historial(self):
        h1 = {"ts": "2026-11-20", "event": "a"}
        h2 = {"ts": "2026-11-28", "event": "b"}
        nube = {"pe::1": lead("pe", "1", "2026-11-20", [h1], stage="contacted")}
        ret = {"pe::1": lead("pe", "1", "2026-11-28", [h1, h2], stage="replied")}
        subir, res = f.plan(ret, nube, {}, omitidos=frozenset())
        self.assertEqual(res["fusionado"], ["pe::1"])
        self.assertEqual(subir["pe::1"]["stage"], "replied")
        self.assertEqual(subir["pe::1"]["history"], [h1, h2])

    def test_nube_mas_reciente_conserva_sus_campos(self):
        h1 = {"ts": "2026-11-20", "event": "a"}
        h3 = {"ts": "2026-12-03", "event": "c"}
        nube = {"pe::1": lead("pe", "1", "2026-12-03", [h3], stage="won")}
        ret = {"pe::1": lead("pe", "1", "2026-11-28", [h1], stage="replied")}
        subir, _ = f.plan(ret, nube, {}, omitidos=frozenset())
        self.assertEqual(subir["pe::1"]["stage"], "won")
        self.assertEqual(subir["pe::1"]["history"], [h1, h3])


class TestDatosEnPc(unittest.TestCase):
    def test_no_archiva_el_crm_vigente(self):
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.dict(os.environ, {"ZERO_DATOS": "pc"}), \
                mock.patch("zero._supabase.sb_request") as red, \
                contextlib.redirect_stderr(io.StringIO()):
            vigente = os.path.join(d, "crm-retenido.json")
            with open(vigente, "w") as fh:
                fh.write("{}")
            self.assertEqual(f.main(["--aplicar", "--si", "--crm", os.path.join(d, "crm.json")]), 1)
            self.assertEqual(os.listdir(d), ["crm-retenido.json"])
        red.assert_not_called()


if __name__ == "__main__":
    unittest.main()
