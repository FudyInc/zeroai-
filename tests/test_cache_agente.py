"""Caché del agente de PoolEdge: mismo texto para el modelo, menos costo.

Las instrucciones + ficha (~5.000 tokens) quedan idénticas todo el día (el saludo va
en el mensaje del usuario) y el historial del chat va en un bloque cacheable."""
import unittest
from datetime import datetime, timezone
from unittest import mock

from zero import losetas_agent as la

FICHA = "## PoolEdge\nVendemos bordes y pastelones."
PRICING = {"currency": "CLP", "items": []}


class CacheAgenteTest(unittest.TestCase):
    def test_instrucciones_no_cambian_con_el_saludo(self):
        p = la.normalize_pricing(PRICING)
        self.assertEqual(la.sistema(FICHA, p, "Buenos días"), la.sistema(FICHA, p, "Buenas noches"))
        self.assertNotIn("{saludo}", la.sistema(FICHA, p, "Buenas tardes"))

    def _user(self, historial, ahora):
        visto = {}
        def llamar(system, user):
            visto["user"] = user
            return {"mensaje": "Buenas tardes. ¿Qué busca?", "acciones": []}
        la.responder("hola", historial, knowledge=FICHA, pricing_raw=PRICING, nombres=[],
                     llamar=llamar, ahora=ahora)
        return visto["user"]

    def test_el_saludo_va_en_el_mensaje_nuevo(self):
        tarde = datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)   # 15:00 en Chile
        self.assertIn("SALUDO DE AHORA: «Hola, buenas tardes»", self._user([], tarde))

    def test_bloques_concatenan_el_mismo_texto(self):
        historial = [{"role": "user", "text": "hola"}, {"role": "assistant", "text": "Buenas tardes."}]
        user = self._user(historial, datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc))
        bloques = la._bloques_usuario(user)
        self.assertEqual("".join(b["text"] for b in bloques), user)       # el modelo lee lo mismo
        self.assertEqual(len(bloques), 2)
        self.assertIn("cache_control", bloques[0])                         # historial cacheable
        self.assertNotIn("cache_control", bloques[1])                      # lo nuevo no
        self.assertTrue(bloques[1]["text"].startswith(la._CORTE_CACHE))

    def test_sin_corte_va_en_un_bloque(self):
        self.assertEqual(la._bloques_usuario("texto suelto"), [{"type": "text", "text": "texto suelto"}])

    def test_el_historial_es_prefijo_estable_entre_mensajes(self):
        ahora = datetime(2026, 12, 2, 18, 0, tzinfo=timezone.utc)
        h1 = [{"role": "user", "text": "hola"}, {"role": "assistant", "text": "Buenas tardes."}]
        h2 = h1 + [{"role": "user", "text": "precio borde"}, {"role": "assistant", "text": "Le cuento."}]
        prev = la._bloques_usuario(self._user(h1, ahora))[0]["text"]
        nuevo = la._bloques_usuario(self._user(h2, ahora))[0]["text"]
        self.assertTrue(nuevo.startswith(prev))                           # el prefijo previo se reutiliza

    def test_llamada_real_marca_system_e_historial(self):
        enviado = {}
        class Cliente:
            def __init__(self, **kw):
                self.messages = self
            def create(self, **kw):
                enviado.update(kw)
                uso = mock.Mock(input_tokens=1, output_tokens=1, cache_read_input_tokens=0,
                                cache_creation_input_tokens=0)
                return mock.Mock(stop_reason="end_turn", usage=uso,
                                 content=[mock.Mock(type="text", text='{"mensaje": "", "acciones": []}')])
        fake = mock.Mock(Anthropic=Cliente)
        with mock.patch.dict("sys.modules", {"anthropic": fake}), \
             mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "x"}), \
             mock.patch("zero.losetas_agent.consumo.registrar"):
            la._llamar_claude("SYS", "CHAT HASTA AHORA:\nhola" + la._CORTE_CACHE + " «Buenas tardes»\nNUEVO")
        self.assertIn("cache_control", enviado["system"][0])
        contenido = enviado["messages"][0]["content"]
        self.assertIn("cache_control", contenido[0])
        self.assertNotIn("cache_control", contenido[1])


if __name__ == "__main__":
    unittest.main()
