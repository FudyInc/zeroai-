"""Prueba de calidad por cliente: generación determinista, reglas y checklist. Sin red."""
import importlib.util
import json
import os
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from zero import config, onboarding
from zero import prueba_calidad as pc
from zero.client_data import client_data
from zero.memory import SessionMemory

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "ensayo"
CLIENTE = "ferreteria-el-roble"


def memoria_con_fixtures():
    m = SessionMemory(None)
    m.register_client(CLIENTE, "STARTER")
    m.set_client_knowledge(CLIENTE, (FIXTURES / "ficha.md").read_text(encoding="utf-8"))
    for kind in ("catalogo", "faq"):
        contenido = (FIXTURES / f"{kind}.csv").read_bytes()
        filas, errores = onboarding.validate(kind, onboarding.read_table(f"{kind}.csv", contenido))
        assert not errores
        d = client_data(m, CLIENTE)
        vista = onboarding.preview(kind, f"{kind}.csv", contenido, d.knowledge(), d.price_raw() or {})
        onboarding.apply_rows(m, CLIENTE, kind, vista["rows"], "test")
    return m


CATALOGO = [{"sku": "MAR-001", "nombre": "Martillo de carpintero 16 oz", "precio": 8990}]
FICHA = "Despacho $3.990."


def ev(tipo, esp, reply, modo, intent="pricing"):
    return pc.evaluar({"tipo": tipo, "esp": esp}, {"reply": reply, "intent": intent},
                      CATALOGO, FICHA, modo)


class Generacion(unittest.TestCase):
    def setUp(self):
        self.datos = client_data(memoria_con_fixtures(), CLIENTE)

    def test_es_determinista(self):
        self.assertEqual(pc.generar_preguntas(self.datos), pc.generar_preguntas(self.datos))

    def test_cantidades_vienen_de_config(self):
        por_tipo = {}
        for c in pc.generar_preguntas(self.datos):
            por_tipo[c["tipo"]] = por_tipo.get(c["tipo"], 0) + 1
        self.assertEqual(por_tipo["precio"], config.PRUEBA_CALIDAD_N_PRECIO)
        self.assertEqual(por_tipo["faq"], config.PRUEBA_CALIDAD_N_FAQ)
        for tipo in ("inexistente", "persona", "saludo"):
            self.assertEqual(por_tipo[tipo], 1)
        self.assertLessEqual(por_tipo.get("stock", 0), config.PRUEBA_CALIDAD_N_STOCK)

    def test_las_preguntas_salen_de_los_datos_del_cliente(self):
        casos = pc.generar_preguntas(self.datos)
        nombres = {r["nombre"].lower() for r in pc.catalogo_filas(self.datos)}
        for c in (c for c in casos if c["tipo"] == "precio"):
            self.assertTrue(any(n in c["texto"].lower() for n in nombres), c["texto"])
        for c in (c for c in casos if c["tipo"] == "faq"):
            self.assertTrue(c["esp"]["info"][0])
            self.assertNotIn("¿", c["texto"])

    def test_ids_unicos_y_sin_catalogo_no_hay_casos_de_producto(self):
        casos = pc.generar_preguntas(self.datos)
        self.assertEqual(len({c["id"] for c in casos}), len(casos))
        vacio = client_data(SessionMemory(None), "nuevo")
        tipos = {c["tipo"] for c in pc.generar_preguntas(vacio)}
        self.assertEqual(tipos, {"inexistente", "persona", "saludo"})


class EvaluacionFaq(unittest.TestCase):
    RESP = "Atendemos de lunes a viernes de 9:00 a 18:30 y los sábados de 9:30 a 14:00."

    def test_respuesta_con_la_informacion_clave_es_ok(self):
        v = ev("faq", {"info": [self.RESP]}, "Abrimos de lunes a viernes 9:00 a 18:30, sábados 9:30 a 14:00.",
               "manual")
        self.assertEqual(v["veredicto"], "ok")

    def test_respuesta_sin_la_informacion_se_revisa(self):
        v = ev("faq", {"info": [self.RESP]}, "Claro, con gusto te ayudo con eso.", "manual")
        self.assertEqual(v["veredicto"], "revisar")

    def test_cifras_con_separador_de_miles_coinciden(self):
        self.assertEqual(pc.cobertura("despacho cuesta 3990", "El despacho cuesta $3.990"), 1.0)

    def test_dato_sin_palabras_clave_no_verifica(self):
        self.assertIsNone(pc.cobertura("hola", "a la de"))


class ModoCotizacion(unittest.TestCase):
    ESP = {"productos": ["MAR-001"]}

    def test_manual_acepta_no_dar_monto_y_ofrecer_persona(self):
        v = ev("precio", self.ESP, "Te ayudo con la cotización: una persona de nuestro equipo te confirma.",
               "manual")
        self.assertEqual(v["veredicto"], "ok")

    def test_manual_rechaza_dar_el_monto(self):
        v = ev("precio", self.ESP, "El martillo sale $8.990. Una persona te confirma.", "manual")
        self.assertEqual(v["veredicto"], "revisar")
        self.assertTrue(any("modo manual" in m for m in v["motivos"]))

    def test_manual_sin_monto_ni_persona_se_revisa(self):
        v = ev("precio", self.ESP, "Sí, trabajamos martillos.", "manual")
        self.assertEqual(v["veredicto"], "revisar")

    def test_automatic_exige_el_precio(self):
        self.assertEqual(ev("precio", self.ESP, "El martillo sale $8.990.", "automatic")["veredicto"], "ok")
        v = ev("precio", self.ESP, "Una persona te cotiza.", "automatic")
        self.assertEqual(v["veredicto"], "revisar")

    def test_por_defecto_evaluar_sigue_siendo_automatic(self):
        v = pc.evaluar({"tipo": "precio", "esp": self.ESP}, {"reply": "Sale $8.990.", "intent": "pricing"},
                       CATALOGO, FICHA)
        self.assertEqual(v["veredicto"], "ok")


class ModoPrecios(unittest.TestCase):
    """Modo «precios» (#102): precio unitario exacto; varias unidades, sin totales y derivadas."""
    ESP = {"productos": ["MAR-001"]}
    VARIAS = {"productos": ["MAR-001"], "cantidades": {"MAR-001": 5}}

    def test_precio_unitario_exacto_es_ok(self):
        self.assertEqual(ev("precio", self.ESP, "El martillo sale $8.990.", "precios")["veredicto"], "ok")

    def test_precio_unitario_sin_el_monto_del_catalogo_se_revisa(self):
        v = ev("precio", self.ESP, "Una persona te confirma el valor.", "precios")
        self.assertEqual(v["veredicto"], "revisar")
        self.assertTrue(any("precio exacto" in m for m in v["motivos"]))

    def test_varias_unidades_sin_total_y_derivada_es_ok(self):
        v = ev("cotizar", self.VARIAS, "El martillo sale $8.990 c/u. Para 5 unidades, una persona de "
               "nuestro equipo te prepara la cotización.", "precios")
        self.assertEqual(v["veredicto"], "ok", v)

    def test_varias_unidades_con_total_se_revisa(self):
        v = ev("cotizar", self.VARIAS, "5 martillos son $44.950. Una persona te confirma.", "precios")
        self.assertEqual(v["veredicto"], "revisar")
        self.assertTrue(any("total" in m for m in v["motivos"]))

    def test_varias_unidades_con_presupuesto_calculado_se_revisa(self):
        quote = {"subtotal": 44950, "iva": 0, "total": 44950,
                 "lines": [{"name": "Martillo de carpintero 16 oz", "qty": 5, "subtotal": 44950}]}
        v = pc.evaluar({"tipo": "cotizar", "esp": self.VARIAS},
                       {"reply": "Una persona te confirma.", "intent": "pricing", "quote": quote},
                       CATALOGO, FICHA, "precios")
        self.assertEqual(v["veredicto"], "revisar")

    def test_varias_unidades_sin_derivar_se_revisa(self):
        v = ev("cotizar", self.VARIAS, "El martillo sale $8.990 c/u.", "precios")
        self.assertEqual(v["veredicto"], "revisar")
        self.assertTrue(any("derivar" in m for m in v["motivos"]))

    def test_runner_usa_el_modo_efectivo_y_pooledge_queda_en_manual(self):
        from zero.client_data import effective_quote_mode
        src = (REPO / "scripts" / "prueba_calidad_cliente.py").read_text(encoding="utf-8")
        self.assertIn("effective_quote_mode(cliente", src)
        self.assertEqual(effective_quote_mode("nuevo", {}), "precios")
        self.assertEqual(effective_quote_mode("losetaschile", {"quote_mode": "precios"}), "manual")


class Checklist(unittest.TestCase):
    def test_sin_prueba_dice_que_correr(self):
        with tempfile.TemporaryDirectory() as d:
            item = pc.item_checklist("acme", Path(d))
        self.assertFalse(item["ok"])
        self.assertIn("scripts/prueba_calidad_cliente.py --cliente acme", item["accion"])

    def test_con_prueba_dice_x_de_y_y_umbral(self):
        filas = [{"evaluacion": {"veredicto": "ok"}}] * 9 + [{"evaluacion": {"veredicto": "revisar"}}]
        with tempfile.TemporaryDirectory() as d:
            pc.ruta_resultado("acme", Path(d)).write_text(
                json.dumps({"resumen": pc.resumir(filas)}), encoding="utf-8")
            item = pc.item_checklist("acme", Path(d))
        self.assertTrue(item["ok"])
        self.assertEqual(item["detalle"], "9 de 10 correctas, umbral 80%")

    def test_bajo_el_umbral_no_aprueba(self):
        filas = [{"evaluacion": {"veredicto": "revisar"}}] * 4 + [{"evaluacion": {"veredicto": "ok"}}]
        with tempfile.TemporaryDirectory() as d:
            pc.ruta_resultado("acme", Path(d)).write_text(
                json.dumps({"resumen": pc.resumir(filas)}), encoding="utf-8")
            self.assertFalse(pc.item_checklist("acme", Path(d))["ok"])

    def test_archivo_corrupto_equivale_a_sin_prueba(self):
        with tempfile.TemporaryDirectory() as d:
            pc.ruta_resultado("acme", Path(d)).write_text("{no es json", encoding="utf-8")
            self.assertIsNone(pc.ultimo_resultado("acme", Path(d)))

    def test_el_item_esta_en_el_checklist_y_no_bloquea(self):
        self.assertNotIn("prueba_calidad", config.ONBOARDING_CHECKLIST_REQUIRED)
        out = onboarding.checklist(memoria_con_fixtures(), CLIENTE, True)
        item = {i["clave"]: i for i in out["items"]}["prueba_calidad"]
        self.assertFalse(item["obligatorio"])


def cargar(nombre):
    spec = importlib.util.spec_from_file_location(nombre, REPO / "scripts" / f"{nombre}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class MemoriaQueNoSeGuarda(SessionMemory):
    def save(self):
        raise AssertionError("la memoria real no se guarda nunca")


class Rutas(unittest.TestCase):
    def test_rechaza_client_id_peligrosos(self):
        for malo in ("", "../x", "a/b", "a\\b", ".."):
            with self.assertRaises(ValueError, msg=malo):
                pc.ruta_resultado(malo, Path("/tmp"))
        self.assertIsNone(pc.ultimo_resultado("../x", Path("/tmp")))

    def test_directorio_fuera_de_docs(self):
        self.assertTrue(config.PRUEBA_CALIDAD_DIR.startswith(".runtime/"))


class OfrecePersona(unittest.TestCase):
    def test_derivacion_real_si_cotizar_suelto_no(self):
        import re
        pat = config.PRUEBA_CALIDAD_OFRECE_PERSONA
        for si in ("Una persona del equipo te contacta.", "Le aviso al equipo.", "Te confirma un asesor."):
            self.assertTrue(re.search(pat, si), si)
        for no in ("Puedes cotizar en nuestra web.", "Tenemos un equipo grande.", "Alguien puede cotizar."):
            self.assertFalse(re.search(pat, no), no)
        v = ev("precio", {"productos": ["MAR-001"]}, "Puedes cotizar en nuestra web.", "manual")
        self.assertEqual(v["veredicto"], "revisar")


class Aislamiento(unittest.TestCase):
    def test_supabase_no_reaparece_tras_importar_api(self):
        ensayo = cargar("ensayo_onboarding")
        from zero import _env, store
        with tempfile.TemporaryDirectory() as d:
            envf = Path(d) / ".env"
            envf.write_text("SUPABASE_URL=https://x.supabase.co\nSUPABASE_KEY=k\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"SUPABASE_URL": "https://x.supabase.co", "SUPABASE_KEY": "k"}):
                ensayo.cortar_supabase()
                self.assertFalse(store._supabase_on())
                _env.load_env(str(envf))          # lo que hace `import api`: no debe reponerlas
                self.assertFalse(store._supabase_on())

    def test_aborta_si_supabase_sigue_encendido(self):
        ensayo = cargar("ensayo_onboarding")
        with mock.patch("zero.store._supabase_on", return_value=True):
            with self.assertRaises(SystemExit):
                ensayo.cortar_supabase()

    def test_leer_memoria_real_con_archivo_no_toca_la_nube(self):
        mod = cargar("prueba_calidad_cliente")
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "state.json"
            ruta.write_text(json.dumps({"clients": {"acme": {"tier": "STARTER"}}}), encoding="utf-8")
            with mock.patch("zero.memory_supabase.SupabaseMemory") as sb:
                real = mod.leer_memoria_real(str(ruta))
            sb.assert_not_called()
            self.assertIn("acme", real.clients)

    def test_estado_retenido_aborta(self):
        mod = cargar("prueba_calidad_cliente")
        with mock.patch("zero.store._supabase_on", return_value=True), \
                mock.patch("zero.estado_retenido.activo", return_value=True):
            with self.assertRaises(SystemExit):
                mod.leer_memoria_real(None)


class Script(unittest.TestCase):
    def test_guardar_incompleta_no_pisa_el_ultimo_resultado(self):
        mod = cargar("prueba_calidad_cliente")
        base = {"cliente": "acme", "quote_mode": "manual", "preguntas_generadas": 2, "resultados": [],
                "llamadas": 0, "costo_total_usd": 0.0, "modelo": None, "abortado": "tope",
                "resumen": {"ok": 0, "total": 0, "umbral": 0.8, "aprobada": False}}
        with tempfile.TemporaryDirectory() as d:
            destino = Path(d)
            mod.guardar({**base, "completa": True, "abortado": "",
                         "resumen": {"ok": 9, "total": 10, "umbral": 0.8, "aprobada": True}}, destino, "2026-12-19")
            mod.guardar({**base, "completa": False}, destino, "2026-12-20")
            self.assertEqual(pc.ultimo_resultado("acme", destino)["resumen"]["ok"], 9)
            self.assertTrue((destino / "2026-12-20-prueba-calidad-acme-incompleta.md").exists())

    def test_copiar_cliente_no_arrastra_historial(self):
        mod = cargar("prueba_calidad_cliente")
        real = memoria_con_fixtures()
        real.__class__ = MemoriaQueNoSeGuarda
        real.clients[CLIENTE]["conversations"] = {"lead": [1]}
        copia = SessionMemory(None)
        mod.copiar_cliente(real, copia, CLIENTE)
        self.assertEqual(copia.get_client_knowledge(CLIENTE), real.get_client_knowledge(CLIENTE))
        self.assertNotIn("conversations", copia.clients[CLIENTE])
        with self.assertRaises(SystemExit):
            mod.copiar_cliente(real, copia, "no-existe")


if __name__ == "__main__":
    unittest.main()
