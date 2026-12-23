# Estado de integraciones — qué es mock, qué es real, qué necesita cada cosa

> **Documento histórico sin auditoría completa al 2026-09-29.** Las secciones sobre
> cerebro IA y operación mock-first quedaron desactualizadas: el backend HTTP requiere
> un motor real y responde 503 si falta, según `CLAUDE.md` y `api.py`. Verifica el
> estado de cada integración en código y en el entorno activo antes de usar este mapa
> como descripción de producción.

Mapa para entender ZeroAI de un vistazo (útil para onboarding del socio).
Hay **dos tipos de mock**: el **cerebro** (IA) y los **canales/datos externos**. No todo
depende de Anthropic.

## Analizar campañas activas

Verificación local del 2026-12-19. El botón requiere datos de Meta en vivo y al menos una campaña activa.
`GET /api/campaigns/optimize?client=…` vuelve a leer la cuenta. Devuelve 400 si falta conexión,
502 si falla la lectura y 409 si ya no hay activas. En esos casos conviene revisar la conexión
o actualizar los datos. El análisis no modifica anuncios ni presupuestos.

MEDIABUYER debe entregar un plan y recomendaciones vinculadas a campañas activas.
Antes, un fallo del proveedor podía aparecer como plan con el mensaje interno y una lista vacía.
El arreglo local devuelve 503 si falta el motor o falla el análisis, sin recurrir a plantillas.
El aviso dice el motivo real: sin saldo, cuota, límite temporal, clave ausente o rechazada, sin conexión,
falla de OpenAI, motor local apagado o con error, o plan inválido (`MotorCaido` en `zero/backends.py`).
La pantalla permite reintentar y también rechaza respuestas antiguas con recomendaciones vacías.

Las pruebas locales usaron datos controlados. En producción, la página respondió 200 y la API
sin sesión respondió 401. Queda pendiente revisar la respuesta autenticada y verificar el motor real
tras la integración y el despliegue autorizados.

## ✅ Ya es REAL (funciona hoy, sin costo extra)
| Componente | Estado |
|---|---|
| CRM en la nube (Supabase) | real |
| Estado/ICP en la nube | real |
| Login de agencia (auth) | real |
| Email **saliente** (SMTP/Gmail) | real — ya conectado |
| Escalabilidad (carga por cliente, paginación) | real |

## 🧠 Mock = CEREBRO IA → autónomo con un MODELO (Anthropic **o** local gratis)
Estos corren en mock (determinista) y se vuelven inteligentes al enchufar un modelo.
**No es solo Anthropic**: un modelo **local (Ollama)** los activa **gratis**.

| Agente | Qué hace cuando es real |
|---|---|
| QUALIFIER | califica leads con criterio real (hoy es plantilla) |
| PITCHWRITER | escribe el pitch creativo desde tu contexto |
| CONCIERGE | responde WhatsApp/dudas como humano |
| MEDIABUYER | gestiona campañas (analiza y recomienda) |
| OUTREACH / TRACKER | primer toque y follow-ups con criterio |
| ANALYST | comenta el forecast |

→ Activar: `ANTHROPIC_API_KEY` (pago) **o** `LOCAL_MODEL` + Ollama (gratis).

## 🔌 Mock = CANAL/DATO externo → real con TU cuenta (no con Anthropic)
Estos necesitan credenciales de **otros** servicios, no del modelo.

| Integración | Qué necesita | Costo |
|---|---|---|
| WhatsApp (enviar/recibir) | Meta WhatsApp Cloud API (token, Phone Number ID y webhook) | tarifas de Meta según tipo de mensaje y país |
| Meta Ads (campañas/insights/gestión real) | token + cuenta Meta | cuenta nueva tiene cooldown; ads = tu presupuesto |
| Discovery de leads reales | proveedor con key (o DuckDuckGo gratis parcial) | pago para cobertura |
| Voz / llamadas | ElevenLabs + Vapi | pago |

## En una frase
**Autónomo = cerebro (un modelo: Anthropic o local gratis) + canales conectados (cada
uno con su cuenta).** Hoy todo está construido mock-first: enchufas credenciales y deja
de simular, sin reescribir código. Política: lo de pago se posterga (ver
[zero-cost-policy] en memoria); el cerebro puede ser **local y gratis**.
