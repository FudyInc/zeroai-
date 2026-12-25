"""Diego, 2026-12-25: a quien pregunta valores se le dice que están en el catálogo ya enviado.

Ninguna prueba llama a Claude ni envía mensajes.
"""
import unittest

from tests.test_losetas_agent import FICHA, PRICING, modelo
from zero import config
from zero.config import LOSETASCHILE_VALORES_EN_CATALOGO as AVISO
from zero.losetas_agent import responder, sistema
from zero.quotes import normalize_pricing
from zero.whatsapp_web import _main_bridge_env

BORDES = {"role": "agent", "text": "Catálogo Bordes de Piscina"}
PASTELONES = {"role": "agent", "text": "Catálogo Pastelones"}


def preguntar(mensaje, historial=(), salida=None):
    llamar = modelo(salida or {"mensaje": "no debe salir", "acciones": []})
    res = responder(mensaje, list(historial), knowledge=FICHA, pricing_raw=PRICING,
                    nombres=[], llamar=llamar)
    return res, llamar.llamadas


class PreguntaDeValores(unittest.TestCase):
    def test_solo_el_aviso_y_sin_gastar_modelo(self):
        for texto in ("Precio?", "precios", "¿Qué valor tienen?", "Hola, buenas tardes. ¿Cuánto valen los bordes?",
                      "cuanto cuesta el borde ballena", "¿Cuál es el precio?", "me da los valores por favor",
                      "¿A cuánto están?", "Quisiera saber el valor de los bordes de piscina"):
            with self.subTest(texto=texto):
                res, llamadas = preguntar(texto, [BORDES])
                self.assertEqual(res["reply"], AVISO)
                self.assertNotIn("catalog_document", res)
                self.assertEqual(llamadas, [])

    def test_si_no_se_habia_enviado_el_catalogo_va_antes_del_texto(self):
        res, _ = preguntar("¿Cuánto valen los bordes?")
        self.assertEqual(res["catalog_document"]["category"], "bordes")
        self.assertTrue(res["reply_after_document"])
        self.assertEqual(res["reply"], AVISO)

    def test_envia_el_catalogo_del_producto_preguntado(self):
        res, _ = preguntar("¿Cuánto valen los pastelones?", [BORDES])
        self.assertEqual(res["catalog_document"]["category"], "pastelones")
        res, _ = preguntar("¿Cuánto valen los pastelones?", [BORDES, PASTELONES])
        self.assertNotIn("catalog_document", res)

    def test_despacho_presupuesto_e_instalacion_no_son_pregunta_de_valores(self):
        for texto in ("¿Cuánto cuesta el despacho?", "¿Cuánto sale una piscina de 8x4?",
                      "¿Cambia el precio según el color?", "¿Cuánto sale la instalación?"):
            with self.subTest(texto=texto):
                res, llamadas = preguntar(texto, [BORDES], {"mensaje": "Respuesta.", "acciones": []})
                self.assertEqual(res["reply"], "Respuesta.")
                self.assertEqual(len(llamadas), 1)


class RedDeSeguridad(unittest.TestCase):
    def test_si_el_modelo_escribe_un_precio_sale_el_aviso(self):
        res, _ = preguntar("¿y el recto cuánto sale, y despachan?", [BORDES],
                           {"mensaje": "El recto vale $6.000 la unidad. El ballena vale $5.500.\n\nSí, hacemos despachos.",
                            "acciones": []})
        self.assertEqual(res["reply"], AVISO + "\n\nSí, hacemos despachos.")

    def test_no_toca_montos_que_no_son_de_productos(self):
        for texto in ("Para regiones la compra mínima es de $200.000.", "El abono es de $6.000."):
            with self.subTest(texto=texto):
                res, _ = preguntar("¿cómo compro?", [BORDES], {"mensaje": texto, "acciones": []})
                self.assertEqual(res["reply"], texto)

    def test_prompt_separa_los_productos_sin_valor_impreso(self):
        pricing = normalize_pricing({**PRICING, "items": PRICING["items"] + [
            {"id": "curvo-x", "name": "Borde ballena curvo 23x40", "unit_price": 4000, "unit": "unidad"}]})
        seccion = sistema(FICHA, pricing, "Hola").split("SIN VALOR EN EL CATÁLOGO")[-1]
        self.assertIn("Borde ballena curvo 23x40", seccion)
        self.assertNotIn("Borde ballena 50x40", seccion)


class Rescate(unittest.TestCase):
    def test_el_puente_rescata_lo_mismo_que_el_backend_responde(self):
        self.assertEqual(_main_bridge_env()["WHATSAPP_WEB_RECOVERY_SECONDS"],
                         str(config.WHATSAPP_LATE_REPLY_MAX_AGE_SECONDS))


if __name__ == "__main__":
    unittest.main()
