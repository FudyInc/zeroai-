"""deploy/servidor: lo que se instala en la VM no puede depender del PC.

Ninguna unit referencia Windows (`/mnt/c`), la máquina de Diego (`/home/diego`) ni ngrok;
todas corren como `zero` con el .env del servidor; el Caddyfile no expone el puente.
"""
import re
import subprocess
import unittest
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "deploy" / "servidor"
UNITS = sorted((DIR / "units").glob("*.service")) + sorted((DIR / "units").glob("*.timer"))
PROHIBIDO = ("/mnt/c", "/home/diego", "ngrok")


class TestDeployServidor(unittest.TestCase):
    def test_hay_units(self):
        self.assertTrue(UNITS)

    def test_sin_dependencias_del_pc(self):
        for ruta in list(UNITS) + [DIR / "install.sh", DIR / "Caddyfile", DIR / "subir-respaldo.sh"]:
            texto = ruta.read_text("utf-8")
            for malo in PROHIBIDO:
                self.assertNotIn(malo, texto, f"{ruta.name} referencia {malo}")

    def test_services_corren_como_zero_con_env(self):
        for ruta in (u for u in UNITS if u.suffix == ".service"):
            texto = ruta.read_text("utf-8")
            self.assertRegex(texto, r"(?m)^User=zero$", ruta.name)
            self.assertIn("EnvironmentFile=/srv/zero/zeroai/.env", texto, ruta.name)
            self.assertIn("WorkingDirectory=/srv/zero/zeroai", texto, ruta.name)

    def test_todo_timer_tiene_su_service(self):
        for timer in (u for u in UNITS if u.suffix == ".timer"):
            m = re.search(r"(?m)^Unit=(\S+)$", timer.read_text("utf-8"))
            destino = m.group(1) if m else timer.stem + ".service"
            self.assertTrue((DIR / "units" / destino).is_file(), f"{timer.name} -> {destino}")

    def test_backend_solo_en_loopback(self):
        texto = (DIR / "units" / "zero-backend.service").read_text("utf-8")
        self.assertIn("--host 127.0.0.1", texto)

    def test_caddyfile_no_expone_el_puente(self):
        texto = (DIR / "Caddyfile").read_text("utf-8")
        self.assertNotIn("8810", texto)
        self.assertEqual(re.findall(r"reverse_proxy\s+(\S+)", texto), ["127.0.0.1:8800"])
        self.assertIn("{$ZERO_DOMINIO}", texto)
        self.assertIn("/api/webhooks/whatsapp-web", texto)   # cerrado desde fuera

    def test_scripts_sintaxis_bash(self):
        for nombre in ("install.sh", "subir-respaldo.sh"):
            r = subprocess.run(["bash", "-n", str(DIR / nombre)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{nombre}: {r.stderr}")

    def test_navegador_es_chrome_oficial_en_ambas_arquitecturas(self):
        texto = (DIR / "install.sh").read_text("utf-8")
        self.assertIn("amd64|arm64)", texto)
        self.assertIn("NAVEGADOR=/usr/bin/google-chrome-stable", texto)
        self.assertIn("signed-by=/etc/apt/keyrings/google-chrome.gpg", texto)
        self.assertNotIn("add-apt-repository", texto)     # sin repositorios de terceros

    def test_planilla_del_servidor_es_google_sheets(self):
        unit = (DIR / "units" / "pooledge-excel-sync.service").read_text("utf-8")
        self.assertNotIn("--book", unit)
        self.assertIn('"^POOLEDGE_SHEET_ID=."', (DIR / "install.sh").read_text("utf-8"))

    def test_install_es_estricto(self):
        self.assertIn("set -euo pipefail", (DIR / "install.sh").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
