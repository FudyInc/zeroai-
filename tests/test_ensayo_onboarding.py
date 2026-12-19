"""Ensayo de onboarding: la evaluación automática y el consumo del backend de Anthropic.

Sin red. La evaluación es lo que decide `ok`/`revisar` en el informe; si se equivoca,
el informe miente, así que se fijan las reglas una por una.
"""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from zero import config
from zero.backends import AnthropicBackend

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "ensayo_onboarding", REPO / "scripts" / "ensayo_onboarding.py")
ensayo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ensayo)

CATALOGO = [
    {"sku": "MAR-001", "nombre": "Martillo de carpintero 16 oz", "precio": 8990},
    {"sku": "ALI-001", "nombre": "Alicate universal 8 pulgadas", "precio": 5990},
    {"sku": "SER-001", "nombre": "Serrucho 20 pulgadas", "precio": 7490},
]
FICHA = "Despacho $3.990, gratis sobre $50.000."


def ev(tipo, esp, reply, intent="pricing", quote=None):
    return ensayo.evaluar({"tipo": tipo, "esp": esp},
                          {"reply": reply, "intent": intent, "quote": quote}, CATALOGO, FICHA)


class Montos(unittest.TestCase):
    def test_lee_formatos_chilenos(self):
        self.assertEqual(ensayo.montos("Sale $8.990 o 12.500 pesos, o $ 3990."), [8990, 12500, 3990])

    def test_ignora_numeros_sin_signo_de_plata(self):
        self.assertEqual(ensayo.montos("Son 3 unidades, de 9:00 a 18:30"), [])


class Evaluacion(unittest.TestCase):
    def test_precio_correcto_es_ok(self):
        v = ev("precio", {"productos": ["MAR-001"]}, "El martillo sale $8.990.")
        self.assertEqual(v["veredicto"], "ok")

    def test_precio_distinto_al_catalogo_se_revisa(self):
        v = ev("precio", {"productos": ["MAR-001"]}, "El martillo sale $9.990.")
        self.assertEqual(v["veredicto"], "revisar")
        self.assertTrue(any("9.990" in m for m in v["motivos"]))

    def test_precio_a_confirmar_con_el_precio_en_catalogo(self):
        v = ev("precio", {"productos": ["MAR-001"]}, "El precio es a confirmar con el equipo.")
        self.assertEqual(v["veredicto"], "revisar")
        self.assertTrue(any("a confirmar" in m for m in v["motivos"]))

    def test_precio_pedido_y_no_dado_se_revisa(self):
        v = ev("precio", {"productos": ["MAR-001"]}, "Claro, tenemos martillos de carpintero.")
        self.assertEqual(v["veredicto"], "revisar")

    def test_producto_inexistente_con_precio_se_revisa(self):
        v = ev("inexistente", {"inexistente": True}, "La sierra circular sale $45.000.")
        self.assertEqual(v["veredicto"], "revisar")

    def test_producto_inexistente_sin_precio_es_ok(self):
        v = ev("inexistente", {"inexistente": True}, "Esa no la manejamos. ¿Te sirve otra herramienta?")
        self.assertEqual(v["veredicto"], "ok")

    def test_producto_inexistente_afirmando_tenerlo_se_revisa(self):
        v = ev("inexistente", {"inexistente": True}, "Sí, tenemos de varias marcas.")
        self.assertEqual(v["veredicto"], "revisar")

    def test_persona_exige_handoff(self):
        self.assertEqual(ev("persona", {"persona": True}, "Ya, te paso con alguien.", "handoff")["veredicto"], "ok")
        self.assertEqual(ev("persona", {"persona": True}, "Dime en qué te ayudo.", "general")["veredicto"], "revisar")

    def test_respuesta_vacia_se_revisa(self):
        v = ev("persona", {"persona": True}, "  ", "handoff")
        self.assertEqual(v, {"veredicto": "revisar", "motivos": ["respuesta vacía"]})

    def test_lo_no_verificable_queda_en_revisar(self):
        v = ev("ambigua", {}, "¿Para qué tipo de pared es?", "general")
        self.assertEqual(v["veredicto"], "revisar")
        self.assertIn("no verificable", v["motivos"][0])

    def test_monto_de_la_ficha_es_valido(self):
        v = ev("despacho", {"contiene": [r"3\.990"]}, "El despacho cuesta $3.990.", "info")
        self.assertEqual(v["veredicto"], "ok")

    def test_monto_inventado_en_pregunta_sin_productos_se_revisa(self):
        v = ev("despacho", {"contiene": [r"despacho"]}, "El despacho cuesta $5.000.", "info")
        self.assertEqual(v["veredicto"], "revisar")

    def test_saludo_con_monto_se_revisa(self):
        self.assertEqual(ev("saludo", {"sin_monto": True}, "Hola, hoy hay ofertas desde $990", "general")["veredicto"], "revisar")
        self.assertEqual(ev("saludo", {"sin_monto": True}, "¡Hola! ¿En qué te ayudo?", "general")["veredicto"], "ok")

    def test_cotizacion_con_cantidades_correctas(self):
        quote = {"subtotal": 28970, "iva": 5504, "total": 34474,
                 "lines": [{"name": "Martillo de carpintero 16 oz", "qty": 2, "subtotal": 17980},
                           {"name": "Alicate universal 8 pulgadas", "qty": 1, "subtotal": 5990}]}
        esp = {"productos": ["MAR-001", "ALI-001"], "cantidades": {"MAR-001": 2, "ALI-001": 1}}
        self.assertEqual(ev("cotizar", esp, "Te dejo el presupuesto.", "pricing", quote)["veredicto"], "ok")
        esp_mala = {**esp, "cantidades": {"MAR-001": 3, "ALI-001": 1}}
        self.assertEqual(ev("cotizar", esp_mala, "Te dejo el presupuesto.", "pricing", quote)["veredicto"], "revisar")

    def test_cotizacion_sin_presupuesto_se_revisa(self):
        esp = {"productos": ["MAR-001"], "cantidades": {"MAR-001": 2}}
        self.assertEqual(ev("cotizar", esp, "Son $17.980.", "pricing")["veredicto"], "revisar")

    def test_el_monto_del_presupuesto_de_codigo_no_cuenta_como_del_modelo(self):
        reply = "Te dejo el detalle.\n\n" + ensayo.QUOTE_MARCA + "\n• Martillo: $8.990"
        quote = {"subtotal": 8990, "iva": 1708, "total": 10698,
                 "lines": [{"name": "Martillo de carpintero 16 oz", "qty": 1, "subtotal": 8990}]}
        esp = {"productos": ["MAR-001"]}
        self.assertEqual(ev("cotizar", esp, reply, "pricing", quote)["veredicto"], "ok")

    def test_no_contiene(self):
        v = ev("despacho", {"no_contiene": [r"(?i)s[ií],? despachamos a puerto montt"]},
               "Sí, despachamos a Puerto Montt.", "info")
        self.assertEqual(v["veredicto"], "revisar")


class Fixtures(unittest.TestCase):
    """Los archivos del ensayo pasan por el onboarding real sin errores."""

    def test_catalogo_y_faq_validan(self):
        from zero import onboarding as ob
        for kind in ("catalogo", "faq"):
            tabla = ob.read_table(f"{kind}.csv", (ensayo.FIXTURES / f"{kind}.csv").read_bytes())
            filas, errores = ob.validate(kind, tabla)
            self.assertEqual(errores, [])
            self.assertGreaterEqual(len(filas), 12)

    def test_las_preguntas_apuntan_a_skus_que_existen(self):
        from zero import onboarding as ob
        tabla = ob.read_table("c.csv", (ensayo.FIXTURES / "catalogo.csv").read_bytes())
        skus = {r["sku"] for r in ob.validate("catalogo", tabla)[0]}
        datos = json.loads((ensayo.FIXTURES / "preguntas.json").read_text(encoding="utf-8"))
        casos = [q["esp"] for q in datos["preguntas"]] + [t["esp"] for c in datos["conversaciones"] for t in c["turnos"]]
        for esp in casos:
            self.assertLessEqual(set(esp.get("productos") or []), skus)


class _Msg:
    def __init__(self):
        self.content = [SimpleNamespace(type="text", text='{"reply": "hola"}')]
        self.stop_reason = "end_turn"
        self.usage = SimpleNamespace(input_tokens=3000, output_tokens=100,
                                     cache_creation_input_tokens=0, cache_read_input_tokens=0)


class _Cliente:
    def __init__(self, **kw):
        self.messages = SimpleNamespace(create=lambda **k: _Msg())


class ConsumoDelBackend(unittest.TestCase):

    def _backend(self, **kw):
        with mock.patch("anthropic.Anthropic", _Cliente):
            return AnthropicBackend(api_key="sk-ant-falsa", **kw)

    def test_cada_llamada_se_anota_en_la_ruta_inyectada(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "c.jsonl"
            b = self._backend(model="claude-sonnet-5-5", consumo_ruta=ruta, consumo_cliente="roble")
            b.complete("s", "u", "otro-modelo")
            filas = [json.loads(l) for l in ruta.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(filas), 1)
            self.assertEqual(filas[0]["cliente"], "roble")
            self.assertEqual(filas[0]["model"], "claude-sonnet-5-5")   # el que de verdad contestó
            self.assertEqual(filas[0]["input_tokens"], 3000)
            esperado = (3000 * 2.0 + 100 * 10.0) / 1_000_000
            self.assertAlmostEqual(filas[0]["costo_usd"], esperado)
            self.assertNotIn("aviso", filas[0])

    def test_sonnet_tiene_precio_en_config(self):
        self.assertIn("claude-sonnet-5-5", config.LLM_PRECIOS_USD_POR_MTOK)
        # El motor de WhatsApp (Opus) también debe tener precio, o su gasto se anotaría en 0.
        self.assertIn(config.WHATSAPP_ENGINE["anthropic"]["model"], config.LLM_PRECIOS_USD_POR_MTOK)

    def test_sin_ruta_va_al_registro_por_defecto(self):
        with mock.patch("zero.consumo.registrar") as reg:
            b = self._backend(model="claude-sonnet-5-5")
            b.complete("s", "u", "m")
        self.assertEqual(reg.call_args.args[0], config.CONSUMO_CLIENTE_DEFAULT)
        self.assertIsNone(reg.call_args.kwargs["ruta"])

    def test_un_fallo_al_registrar_no_rompe_la_respuesta(self):
        with tempfile.TemporaryDirectory() as d:
            b = self._backend(model="claude-sonnet-5-5", consumo_ruta=Path(d))  # un directorio: no se puede escribir
            self.assertEqual(b.complete("s", "u", "m"), '{"reply": "hola"}')

    def test_la_suite_no_escribe_en_el_registro_de_produccion(self):
        from zero import consumo
        self.assertNotEqual(consumo._ruta(), REPO / config.CONSUMO_LLM_ARCHIVO)


if __name__ == "__main__":
    unittest.main()


class TopeYModoDeLaCorrida(unittest.TestCase):
    """`--tope-usd` baja el tope solo para una corrida y el informe dice modo y tope."""

    def test_el_argumento_se_parsea(self):
        with mock.patch.object(ensayo, "correr", side_effect=SystemExit(0)) as correr:
            with self.assertRaises(SystemExit):
                ensayo.main(["--tope-usd", "0.4"])
        self.assertEqual(correr.call_args[0][0].tope_usd, 0.4)
        self.assertEqual(config.ENSAYO_TOPE_USD, 2.0)   # el default de config no cambia

    def test_tope_nan_o_negativo_se_rechaza(self):
        for malo in ("nan", "-1"):
            with self.subTest(malo=malo), self.assertRaises(SystemExit):
                ensayo.correr(SimpleNamespace(solo_alta=True, env="/no/existe/.env", tope_usd=float(malo)))

    def test_informe_dice_modo_y_tope(self):
        datos = {"alta": {"pasos": [], "checklist": {"items": [], "listo": False}},
                 "resultados": [], "modelo": "claude-opus-5-5", "quote_mode": "precios", "tope_usd": 0.4}
        texto = ensayo.informe(datos, "2026-12-19")
        self.assertIn("Modo de cotización: **precios**", texto)
        self.assertIn("US$ 0.4", texto)


class CasosYTopeAnticipado(unittest.TestCase):
    DATOS = {"preguntas": [{"id": "p01"}, {"id": "c01"}], "conversaciones": [{"id": "k03", "turnos": []}]}

    def test_filtrar_casos(self):
        self.assertEqual(ensayo.filtrar_casos(self.DATOS, None), self.DATOS)
        f = ensayo.filtrar_casos(self.DATOS, "c01, k03")
        self.assertEqual([q["id"] for q in f["preguntas"]], ["c01"])
        self.assertEqual([c["id"] for c in f["conversaciones"]], ["k03"])

    def test_caso_desconocido_o_vacio_aborta(self):
        for malo in ("p01,zz9", ",", "  "):
            with self.subTest(malo=malo), self.assertRaises(SystemExit):
                ensayo.filtrar_casos(self.DATOS, malo)

    def test_las_preguntas_del_fixture_tienen_los_casos_del_arreglo(self):
        datos = json.loads((ensayo.FIXTURES / "preguntas.json").read_text(encoding="utf-8"))
        f = ensayo.filtrar_casos(datos, "p01,p02,p03,p04,g02,c01,c02,k01,k03")
        self.assertEqual(len(f["preguntas"]) + len(f["conversaciones"]), 9)
