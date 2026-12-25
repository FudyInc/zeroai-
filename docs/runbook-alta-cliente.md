# Runbook: alta de un cliente nuevo (agente de WhatsApp)

> Base: `origin/main` en `8305d33` (2026-12-08). Todo `archivo:línea` se verificó leyendo el código;
> lo que no se pudo comprobar sin tocar producción dice **no verificado**. **Actualizado el 2026-12-23**
> en el paso 2 y en los huecos 1, 3, 8 y 13; los números de línea del resto son de esa base y pueden haberse corrido. No contiene secretos ni
> datos de clientes. Meta: un negocio que pagó queda con su agente respondiendo en horas.

## 0. Advertencia que manda sobre todo lo demás

**Hoy, un cliente genérico con `quote_mode` automático envía el presupuesto de productos + IVA
directo al cliente final, sin revisión del dueño, sin despacho, sin abono y sin mirar el stock**
(`zero/orchestrator.py:1918-1921` calcula el presupuesto y `:2004-2006` lo agrega a la respuesta;
ver `docs/diseno-presupuestos-genericos.md` sección 0). El flujo de revisión por el dueño existe
solo para PoolEdge (`QUOTE_REVIEW_REQUIRED_CLIENT_IDS`, `zero/config.py:237`).

**Actualización 2026-12-19:** el default de un cliente sin `quote_mode` guardado es `precios`: el agente
dice el precio unitario del catálogo y no calcula totales (`QUOTE_MODE_DEFAULT`, `zero/config.py`).
Excepciones: PoolEdge y `zeroai` se quedan en `manual` (`QUOTE_REVIEW_REQUIRED_CLIENT_IDS`,
`QUOTE_MODE_POR_CLIENTE`). Un perfil con modo guardado manda. En manual el agente pide los datos y no
envía montos; úsalo si el negocio no quiere que el agente diga ningún precio.

Segunda trampa, del mismo tipo (el texto de este párrafo es previo al 08-12: hoy el modo de cotización
sin perfil es `precios`, no automático; el de respuesta sigue en automático): **un cliente sin perfil guardado está en automático** para respuestas (`zero/orchestrator.py:1918`, `:2224`; `api.py:1948-1949`), y el
interruptor maestro y la tarjeta de preparación también lo muestran como automático (leen
`/api/whatsapp/readiness`, `api.py:1948-1949`). El formulario "Forma de atender" aparece precargado en
manual para clientes distintos de `zeroai` (`frontend/src/pages/Whatsapp.jsx:392-393`), pero eso es solo lo
que se ve: **no se guarda hasta pulsar "Guardar reglas"**. El paso 5 lo hace explícito.

## Resumen del orden

| # | Paso | Dónde |
|---|---|---|
| 1 | Registrar cliente y plan | Dashboard, `/clientes` |
| 2 | Entregar lo que el negocio ya tiene (ficha, catálogo y FAQ juntos) | Dashboard, `/clientes/:id/onboarding` |
| 3 | Número propio de WhatsApp (puente) | `.env`, reinicio, dashboard `/config` y `/whatsapp` |
| 4 | Grupo de revisión del dueño | `.env`, reinicio |
| 5 | Modo del agente, pausas, Atención, Linear | Dashboard `/whatsapp` |
| 6 | Probar antes de activar | Dashboard (probador) |
| 7 | Costos | `scripts/costo_llm.py` |
| 8 | Salud y respaldo | `scripts/revisar-salud.py`, timers |
| 9 | Lista final y qué decirle al cliente | esta página |

Dato práctico: el backend (`zero-backend`, puerto 8800) lee `.env` al arrancar. Cada vez que este
runbook dice "reinicia el backend": `sudo systemctl restart zero-backend` y comprueba con
`curl -s http://localhost:8800/api/health` (ruta abierta, `api.py:87`, `:574`). Los comandos de
servicios salen de `start.sh`.

---

## 1. Registrar cliente y plan

**Qué hacer.** En el dashboard, `/clientes`, botón **Nuevo cliente** (`frontend/src/pages/Clientes.jsx:66`).
Escribe el nombre del negocio y elige plan. El id se deriva solo: minúsculas y solo `a-z0-9`
(`Clientes.jsx:132`), p. ej. "Mar Austral" queda `maraustral`. Mira el id que se muestra antes de crear;
**ese id es el que se usa en todo lo demás** (variables de `.env`, `scripts`, URL). Botón
**Crear y configurar**.

Por debajo llama `POST /api/accounts/{client}/plan` (`api.py:808-815`), que hace `register_client`
(`zero/memory.py:125`). Valida el plan contra `TIERS` (`zero/config.py:791`).

**Planes (`TIERS`, `zero/config.py:791-820`).** STARTER $50.000, GROWTH $200.000, SCALE $500.000,
ENTERPRISE a convenir. **Aviso: los planes todavía describen el producto histórico de leads**
(`leads_per_mo`, canales `cold_call`, `linkedin`, `sdr_ai`; GROWTH incluye "llamadas" y no menciona
el agente de WhatsApp). El plan de $200.000 está pendiente de reescribir. El dashboard muestra
segmento y precio, no el contenido. No prometas al cliente lo que dice `TIERS`; ver paso 9.

**Verificar.** El cliente aparece en `/clientes` con su plan (`GET /api/accounts`, `api.py:760`) y en
el selector global. Por API: `GET /api/clients` incluye el id.

**Si falla.** "Este negocio ya existe": el id derivado choca con otro; cambia el nombre. "No se pudo
crear": 400 `plan inválido` si el plan no está en `TIERS`. Con Supabase activo las escrituras van a la
nube (ver nota de memoria del proyecto): no hagas pruebas de creación contra producción.

Cambiar el plan después: selector de plan en la fila del cliente (`Clientes.jsx:93`), misma ruta.

## 2. Ficha, catálogo y FAQ (`/clientes/:id/onboarding`)

En `/clientes`, botón de onboarding en la fila del cliente (`Clientes.jsx:104`), o directo
`/clientes/<id>/onboarding` (`frontend/src/App.jsx:232`). La página es la lista de chequeo en vivo
(`GET /api/onboarding/status?client=<id>`, `api.py:3276`) y arriba dice "Listo para salir" cuando los
pasos obligatorios están completos.

La lista tiene 6 ítems (`zero/onboarding.py:576-616`). **Obligatorios**
(`ONBOARDING_CHECKLIST_REQUIRED`, `zero/config.py:1058`): `ficha`, `catalogo`, `faq`,
`whatsapp_conectado`. No bloquea: `grupo_revision`, `huecos_abiertos`.

### 2.1 Entrada única: «Entrega lo que ya tienes»

**Qué hacer.**
1. Suelta juntos los archivos del negocio, tal como vengan: Excel (`.xlsx`, con varias hojas), CSV o texto
   (`.txt`, `.md`). O pega el enlace de su Google Sheets, o el texto de su página web o de un PDF.
2. **Revisar lo que entregué.** ZERO reconoce cada hoja (catálogo, preguntas, datos del negocio) y muestra qué
   entendió, qué no entra y por qué, y qué falta. No se guarda nada todavía.
3. Responde lo que pregunta. Si un precio, una columna o una hoja no está claro, lo pregunta; nunca lo adivina.
4. **Confirmar y cargar al agente.** Se apaga mientras quede una pregunta. Guarda una sola versión de la ficha, la
   lista de precios y si los precios incluyen IVA.

**Lo que pregunta siempre que hay duda:** cuál columna es el precio (si hay más de una, o está en otra moneda),
celdas como «desde $700», «consultar» o con dos números, precios menores a $100, si los precios incluyen IVA,
productos repetidos con datos distintos y precios que cambian 5 veces o más frente al vigente.

**IVA.** El agente usa una sola regla para todo el catálogo. Si una lista viene con IVA y otra neta, hay que elegir
una; la otra queda fuera, a la vista. ZERO no convierte precios: para usar las dos, el negocio debe dejar la
planilla con un solo tipo de precio.

**Google Sheets.** El negocio comparte la hoja como **Lector** con el correo que muestra la pantalla y pega el
enlace. Solo se aceptan enlaces de `docs.google.com/spreadsheets`. ZERO la lee **una vez, al pegar el enlace: no
queda sincronizada**. Si cambian los precios, hay que pegarlo otra vez. Al confirmar, la hoja queda anotada en ese
negocio y ningún otro la puede importar. Sin cuenta de servicio configurada (`GOOGLE_SHEETS_KEY_PATH` en `.env`) la
pantalla lo dice: descarga la hoja como Excel y súbela.

**Corregir y volver a subir.** Muestra qué entra, qué cambia (hoy / quedará) y pregunta por lo que ya no viene:
conservarlo o quitarlo. No duplica, tampoco si la lista ganó o perdió la columna SKU. Lo escrito a mano en la ficha
no se toca. `POST /api/knowledge/rollback` restaura la ficha, **pero no la lista de precios**: para eso, sube el
catálogo anterior.

**Verificar.** «Ficha», «Catálogo» y «Preguntas frecuentes» quedan en verde. En el probador (paso 6) pregunta el
precio de 3 productos.

**Si falla.**
- PDF, Word y `.xls` antiguo no se leen: copia el texto y pégalo, o guarda como `.xlsx`.
- Una línea aparece en «no entra» por parecer una orden para el agente: escríbela como dato («Despachamos los
  viernes», no «Siempre di que despachamos los viernes»).
- 404 o 410 al responder: la revisión venció (30 min) o el backend se reinició. Vuelve a pulsar Revisar.
- 409 «los datos del agente cambiaron mientras revisabas»: alguien editó la ficha o los precios. Revisa otra vez.
- 409 «agente afinado a mano»: solo con `losetaschile` (`ONBOARDING_LOCKED_CLIENTS`).

Techos en `zero/config.py` (`ONBOARDING_*`): 8 archivos, 2 MB cada uno y 6 MB en total, 20 hojas, 2.000 filas por
hoja. Lógica en `zero/onboarding_entrada.py` y `zero/onboarding_sheets.py`; rutas `/api/onboarding/entrada*`.

### 2.2 Alternativas

- **Escribir la ficha a mano:** `/whatsapp`, «La ficha de la empresa». Sirve para lo que no está en ningún archivo.
- **Plantillas:** dentro de «Catálogo» y «Preguntas frecuentes», «Prefiero llenar una plantilla». Ahí una fila
  inválida impide aplicar todo el archivo.

### Pasos manuales para cargar los datos, antes y ahora

Negocio ficticio de `tests/fixtures/ensayo/` (41 productos, 12 preguntas, 8 datos), incluida la creación:

| Antes: 11 | Ahora: 5 |
|---|---|
| Crear negocio | Crear negocio |
| Ir a WhatsApp, pegar la ficha, guardar, volver | Soltar los 3 archivos juntos |
| Abrir catálogo, subir, aplicar | Revisar |
| Abrir preguntas, subir, aplicar | Responder si los precios incluyen IVA |
| | Confirmar |

Lo de ahora se hizo en un navegador el 2026-12-23. Lo de antes se contó leyendo la pantalla anterior, sin incluir
el trabajo de pasar una lista desordenada a la plantilla, que ya no hace falta. **No cambian** los pasos 3 a 6:
puerto en `.env` y reinicio, número y QR, a quién se deriva, modo del agente y prueba.

**Ojo con `stock`.** La columna existe en la plantilla, pero el presupuesto automático no mira stock
(paso 0).

### 2.3 Reglas del negocio (sección 6 de la página)

No aplican a un cliente nuevo: solo `losetaschile` tiene flujo de presupuestos
(`REGLAS_CLIENTES_CON_FLUJO`, `config.py:411`). La página lo dice con ese motivo
(`api.py:3306-3309`). Los defaults de abono y flete de `config.py` son los de PoolEdge; no los
prometas a nadie.

## 3. Número de WhatsApp propio (puente por cliente)

Cada negocio atiende por su propio número, con un proceso "puente" de `whatsapp-web.js` por cliente
(`zero/whatsapp_web.py:142-170`). No usa la API de Meta.

**Recomendación: usa un número DEDICADO al agente**, no el celular personal del dueño ni un número
que ya use para vender. `whatsapp-web.js` automatiza WhatsApp Web, no es la API oficial: existe riesgo
de baneo del número. Si lo banean, el negocio pierde ese número. Dile esto al cliente antes de
vincular (ver paso 9).

### 3.1 Dar de alta el puerto en `.env`

**Qué hacer.** En el `.env` del repo (no se versiona), agrega o amplía
`WHATSAPP_WEB_CLIENT_PORTS`, un JSON `{"<id>": <puerto>}`:

```
WHATSAPP_WEB_CLIENT_PORTS={"losetaschile": 8891, "<id>": 8892}
```

Reglas que el código aplica (`zero/whatsapp_web.py:100-116`): el id es alfanumérico
(`isalnum`), el puerto está entre 1024 y 65535, **único por cliente y distinto de 8810** (8810 es el
puente del cliente por defecto), y nunca se infiere un puerto. Un JSON roto o un puerto repetido hace
que el backend levante un `RuntimeError("WHATSAPP_WEB_CLIENT_PORTS inválido")`: **respeta las comillas y
revisa que no pises los clientes que ya estaban en la variable**.

El puente también necesita `WHATSAPP_WEB_BRIDGE_TOKEN` (≥ 32 caracteres, `zero/whatsapp_web.py:544`,
`whatsapp-web-bridge/index.js:52-55`); si el puente por defecto ya funciona, ya existe. No lo copies a
ningún documento.

**Reinicia el backend** (`sudo systemctl restart zero-backend`): al arrancar levanta un puente por cada
entrada (`start_bridge`, `whatsapp_web.py:80-100`; llamado desde `api.py:3728`). La sesión queda en
`whatsapp-web-bridge/.session-<id>` (`whatsapp_web.py:141`).

> Reiniciar el backend corta por un momento a **todos** los clientes (los puentes son hijos del
> backend). Hazlo fuera del horario de atención de los negocios activos.

### 3.2 Elegir el proveedor "web" para el cliente

En el dashboard, `/config`, sección WhatsApp: selector **Proveedor de WhatsApp** = `web`
(`frontend/src/pages/Config.jsx:217`; guarda `WHATSAPP_PROVIDER` por cliente vía
`POST /api/integrations?client=<id>&channel=whatsapp`, `api.py:1363`). Si el cliente no tiene aún un
puerto en `WHATSAPP_WEB_CLIENT_PORTS` responde 409 "Este negocio aún no tiene una sesión de WhatsApp
Web propia" (`api.py:1374-1377`): vuelve al paso 3.1.

### 3.3 Guardar el número y vincular por QR

1. En `/whatsapp`, tarjeta "Forma de atender" (`Whatsapp.jsx:384`), campo **Número receptor de esta
   empresa**: solo dígitos con código de país (p. ej. `56912345678`, 8 a 15 dígitos, `api.py:3013-3015`).
   Si el número ya está en otro cliente responde 409 (`api.py:3018-3022`). **Guárdalo junto con el modo
   manual del paso 5** (es el mismo botón: `POST /api/agent-profile`).
2. En `/whatsapp`, tarjeta "WhatsApp Business" (`WebStatusCard`, `Whatsapp.jsx:541`): cuando el puente pide vincular
   aparece un QR. En el celular del número del negocio: WhatsApp Business → Ajustes → Dispositivos
   vinculados → Vincular un dispositivo, y escanear. El QR sale de `GET /api/whatsapp/web/status`
   (`api.py:1889`), refresco cada 5 s.

**Verificar.**
- La tarjeta pasa a "Número vinculado: <número>" y estado `ready`.
- El número vinculado debe coincidir con el guardado; si no, la pantalla avisa "no coincide" y las
  respuestas no saldrán (`Whatsapp.jsx:570`; el backend lo exige en `_whatsapp_web_inbox_request`,
  `api.py:1960-1966`).
- La insignia "Número conectado" exige además `OUTBOX_LIVE=1` (`Whatsapp.jsx:557`; `zero/channels.py:298`:
  sin esa variable los envíos son mock). En producción ya debería estar; **no verificado** en este
  entorno porque no se lee `.env`.
- Bandeja: `/whatsapp` muestra los chats; escribe desde otro celular al número y comprueba que llega.

**Si falla.**
- No aparece QR y el estado es `connecting` eterno: error escondido de `whatsapp-web.js` (ver la nota
  de memoria "Puente WhatsApp: carrera de ready"); revisa los logs del backend:
  `journalctl -u zero-backend -n 100`.
- 503 en `/api/whatsapp/web/status`: el puente no levantó. Revisa que el JSON del `.env` sea válido y que
  reiniciaste el backend. 409 "WhatsApp Web no está seleccionado": falta el paso 3.2.
- `/api/webhooks/whatsapp-web` responde 409 "número Web no asignado de forma única" si el número
  guardado no está en exactamente un cliente (`api.py:2395`).

## 4. Grupo de revisión del dueño

Es un grupo de WhatsApp (el dueño + el número del agente) donde ZERO publica un aviso corto cuando una
consulta queda para una persona (`REVIEW_GROUP_NOTICE_TEMPLATE`, `zero/config.py:101`). Sin la
variable no se rompe nada: el caso solo queda en Atención (comentario de `.env.example`).

**Qué hacer.**
1. Crea el grupo desde el celular del negocio e incluye al dueño. **El número del agente (la cuenta
   vinculada) tiene que ser miembro**: el puente solo envía a grupos que existen en su cuenta
   (`whatsapp-web-bridge/index.js:781`).
2. Obtén el id del grupo (termina en `@g.us`, formato `dígitos-dígitos@g.us` o `dígitos@g.us`,
   `whatsapp_web.py` y `index.js:777` aceptan `[0-9-]{8,40}@g.us`). La lista de chats del puente
   incluye los grupos con `id` e `isGroup` (`index.js:679-700`); se lee por
   `GET /api/whatsapp/web/chats?client=<id>` (`api.py:1974`, exige sesión del dashboard). Escribe un
   mensaje cualquiera en el grupo para que aparezca arriba. El dashboard los muestra como "Grupo sin
   nombre" cuando no tienen título (`frontend/src/components/whatsapp/presentation.js:8`).
   *No existe una pantalla que muestre el id del grupo: hay que sacarlo de esa respuesta JSON* (hueco 9).
3. En `.env` agrega la variable con el id del cliente en mayúsculas:
   `<ID>_REVIEW_GROUP_ID=<id@g.us>` (p. ej. `MARAUSTRAL_REVIEW_GROUP_ID`; el nombre exacto lo muestra el
   ítem "Grupo de revisión" de la lista, `onboarding.py:588`, `client_data.py:131`).
4. Reinicia el backend y comprueba que el puente haya arrancado con la configuración actualizada.
   El puente toma el grupo de cada variable `<ID>_REVIEW_GROUP_ID` y suma los grupos adicionales
   de la lista opcional `WHATSAPP_WEB_REVIEW_GROUP_IDS` (separada por comas).

**Verificar.** El ítem "Grupo de revisión" de `/clientes/<id>/onboarding` se pone verde (solo mira que la
variable exista, `onboarding.py:588-608`; **no prueba que el grupo exista ni que el número sea miembro**).
Prueba real: en el probador no sale nada al grupo (es solo un borrador, `api.py:2421`); la prueba es dejar
que una consulta real quede derivada y ver el aviso "*AVISO ZERO*". Si el aviso falla, `revisar-salud`
avisa "falló el aviso al grupo de revisión" (`zero/salud_clientes.py:87-88`).

**Si falla.** Un id mal escrito no da error al guardar: el aviso falla al enviar y reintenta recién a los
30 min (`REVIEW_GROUP_NOTICE_RETRY_MINUTES`). Un mismo chat y motivo avisa una vez cada 6 h
(`REVIEW_GROUP_NOTICE_DEBOUNCE_HOURS`).

## 5. Modo del agente, pausas, Atención y Linear

### 5.1 Modo del agente (manual a automático)

En `/whatsapp`, tarjeta "Forma de atender" (`ProfileCard`, `Whatsapp.jsx:384`), se guardan juntos
(`POST /api/agent-profile`, `api.py:3007`): tono, reglas de atención, número receptor, **"Quién responde
los mensajes"** y **"Presupuestos por WhatsApp"**.

**Alta de un cliente nuevo:**
- **Quién responde = "Yo respondo desde la bandeja de WhatsApp" (manual).**
- **Presupuestos por WhatsApp = "Dice precios del catálogo; los presupuestos los revisa una persona" (`precios`, default desde 2026-12-19).** El agente da el precio unitario tal como figura en el catálogo; no calcula totales. "Revisión humana" (manual) queda como opción para no dar ningún monto.
- Guardar con **Guardar reglas**. Sin este guardado el cliente queda en automático para responder (paso 0) y en `precios` para cotizar. Guardar el modo por defecto sin haberlo elegido antes no lo congela: el backend no lo persiste.
- Mientras `quote_mode` sea manual el agente no calcula ni envía montos; en `precios` dice solo el precio unitario del catálogo.
- **`quote_mode` se queda en manual aunque pases el agente a automático**, hasta que existan los
  presupuestos genéricos. Hoy la "revisión humana" para clientes genéricos es esa: el agente deriva y una
  persona cotiza.

**Pasar a automático (después del paso 6).** Con el interruptor maestro "Agente de WhatsApp"
(`MasterSwitch`, `Whatsapp.jsx:350`, `POST /api/whatsapp/response-mode`, `api.py:3054`), o cambiando el selector. Al
pasar de manual a automático, los chats con actividad desde que quedó en manual (últimos 7 días,
`WHATSAPP_ACTIVATION_PAUSE_DAYS`, `config.py:140`) quedan **pausados sin vencimiento** hasta que los
liberes en Atención (`api.py:3076-3098`). Si el puente no responde, **no se activa** (503/409): es a propósito.

### 5.2 Pausas

- Pausa manual por chat: desde la bandeja (`POST /api/whatsapp/web/chats/{chat_id}/handoff`, `api.py:2001`);
  funciona aunque el puente esté caído.
- Cuando el equipo escribe desde el teléfono vinculado a un puente WhatsApp Web, el agente se pausa
  en ese chat durante 12 h desde que se registra la pausa. La política se configura en
  `zero/config.py` y permite excluir clientes. Por defecto se aplica también a las altas nuevas.
- Otras pausas automáticas: mensaje ilegible (audio, sticker) 2 h (`WHATSAPP_UNREADABLE_HANDOFF_HOURS`,
  `config.py:126`); cliente que pide una persona o está molesto, sin vencimiento.

### 5.3 Atención

En `/whatsapp`, sección "Lo que el agente no pudo resolver" (`Whatsapp.jsx:151`,
`GET /api/whatsapp/attention`, `api.py:2068`). Cada caso se responde (se envía desde ahí), se
alias-a, se descarta o, si es un pedido, se manda a Linear. Solo lo ven admin y cco
(`api.py:2064-2066`). Revísala a diario las primeras semanas: es la cola de lo que el agente no supo.

### 5.4 Linear para pedidos

Los casos de tipo `pedido` (algo que el negocio pide que el producto haga) se envían a Linear con el
botón del caso (`POST /api/whatsapp/attention/linear`, `api.py:2106`). Requiere `LINEAR_API_KEY` en el
entorno (se guarda y prueba en `/config`, `api.py:3849`, `:3862`); sin ella responde 503. El equipo de
Linear es `ZER` y la etiqueta `Feature` (`zero/config.py:245-248`). El texto enviado va sin teléfonos ni
nombres de contactos (`zero/linear.py`, `api.py:2080`).

## 6. Probar el agente ANTES de activarlo

**Qué hacer.**
1. En `/clientes/<id>/onboarding`, paso 7 "Probar el agente" (componente `AgentTester`,
   `Onboarding.jsx:366`), o en `/whatsapp` "Probar antes de desplegar" (`Whatsapp.jsx:184`). Escribe como
   un cliente final. Usa el mismo motor y la misma ficha que el WhatsApp real y **no envía nada ni escribe
   en el CRM** (`POST /api/whatsapp/simulate`, `api.py:2421`).
2. Casos mínimos: saludo; precio de 3 productos del catálogo; algo que no esté en la ficha (debe
   derivar, no inventar); horario y formas de pago; pedir hablar con una persona; pedir un presupuesto con
   despacho (debe pedir datos y **no** dar totales: en `precios` solo el precio unitario del catálogo, en manual ningún monto).
3. Banco de casos: enlace "Banco de casos de prueba en WhatsApp" (`Onboarding.jsx:368`).

**Verificar.** Cada respuesta usa datos de la ficha/catálogo, no inventa precios ni plazos, y el modo que
muestra el probador no dice `mock`. **Si dice mock, el motor real no está respondiendo: no actives el
agente** (`AgentTester.jsx:25,45`; principio 1 de `CLAUDE.md`).

**Si falla.** 400 "el agente falló": motor sin respuesta o sin saldo (ver pasos 7 y 8). Respuestas malas:
corrige la ficha (se versiona), guarda y vuelve a probar; la página muestra con qué versión de la ficha se
probó (`GET /api/knowledge`, `api.py:3120`).

**Antes de cualquier envío manual a un cliente final** (responder un caso de Atención, retomar un chat):
lee el chat real completo en la bandeja (la memoria del bot no ve lo que el equipo escribió a mano),
respeta el horario hábil del negocio y confirma con Diego si no es un caso rutinario. No hay ninguna
regla de horario en el código (hueco 11): es disciplina operativa.

`scripts/probar-agente.py --cliente <id>` existe (`scripts/probar-agente.py:32-34`), pero corre un set fijo
de reglas duras contra el motor local de WhatsApp (por defecto con la ficha de `zeroai`) y sale con código 2
si el motor no está disponible. Es un chequeo de reglas, no reemplaza el probador.

## 7. Costos

Hoy el motor de WhatsApp es Claude de pago con respaldo gratis (ver `CLAUDE.md`), así que cada cliente
consume saldo.

- **Costo registrado:** `python3 scripts/costo_llm.py [--dias N] [--cliente X]` (por día y del mes en
  curso, `scripts/costo_llm.py:1-45`). Es dato crudo del registro de consumo (`zero/consumo.py`).
- **Tarjeta de saldo de Anthropic en el dashboard:** en `/whatsapp`, solo visible para admin y **solo si el
  cliente seleccionado es `losetaschile`** (`Whatsapp.jsx:118`). Muestra el saldo anotado/verificado y un
  enlace a la facturación de Claude (`ClaudeCredit.jsx`, `platform.claude.com/settings/billing`).
  `revisar-salud` avisa cuando el saldo estimado baja de `LLM_SALDO_AVISO_USD` (`config.py`).
- **Un cliente nuevo no tiene esa tarjeta ni ese aviso** (hueco 4): vigila el saldo directamente en la
  consola de Anthropic. Sin saldo, el agente responde con el respaldo gratis, y el aviso "Sin saldo en
  Anthropic" aparece en las alarmas de motor (`salud_clientes.py:15`).
- **El costo del agente general se anota por cliente** (`consumo.a_nombre_de`, en `converse_result`),
  así que `scripts/costo_llm.py --cliente <id>` lo aísla. `whatsapp-general` queda solo para llamadas
  sin cliente (p. ej. simulaciones sin `client_id`). El plan y el consumo del mes: `GET /api/whatsapp-plan`.

## 8. Salud, avisos y respaldo

**`scripts/revisar-salud.py`** corre cada 30 min como timer (`deploy/zero-salud.timer`, unidad
`zero-salud.service`). Avisa por WhatsApp al celular del dueño solo ante fallas urgentes, con antirrebote
de 6 h (`SALUD_REPETIR_MISMO_AVISO_HORAS`, `config.py:759`). Lo puedes correr a mano:

```
python3 scripts/revisar-salud.py            # revisa y avisa si hay falla
python3 scripts/revisar-salud.py --probar   # fuerza un aviso de prueba, para verificar el canal
```

**Vigilancia por cliente** (`zero/salud_clientes.py`, `revisar_clientes`, llamado en
`scripts/revisar-salud.py:390`). Por cada cliente registrado con WhatsApp (en `WHATSAPP_WEB_CLIENT_PORTS`, con
número guardado o con credenciales Cloud) revisa: puente caído o pidiendo QR (`problema_puente`, `:23`),
proporción de fallos del motor sobre 30 % en la última hora (`SALUD_CLIENTE_PROPORCION_FALLOS`), fallo al avisar
al grupo de revisión, y Atención acumulada sobre 10 casos (`SALUD_CLIENTE_ATENCION_MAX`; sale como
`[no urgente]`). El aviso empieza con "Cliente <nombre>:".

**Importante: los clientes en modo manual se saltan toda esa revisión** (`salud_clientes.py:66-67`), incluido
el puente caído. En manual, el agente no responde, así que un puente caído no se nota. Antes de pasar un
cliente a automático, comprueba el puente a mano en `/whatsapp`.

También detecta agentes de clientes reales que respondieron con motor `mock` (`_corrio_en_mock`,
`scripts/revisar-salud.py:153`).

**Respaldo cada hora:** `deploy/zero-respaldo.timer` corre `scripts/respaldo_diario.py`: arma un
`.tar.gz` cifrado con `.env`, `state.json`, `crm.json`, `users.json`, `.runtime/` y la bandeja sqlite
(`RESPALDO_*`, `config.py:1216-1223`), lo verifica descifrándolo y conserva las últimas 48 copias
y, además, la última de cada uno de los últimos 14 días. Si falla, avisa.
El cliente nuevo queda cubierto automáticamente (vive en `state.json`),
incluida la sesión de su puente (`RESPALDO_SESIONES_WEB`).

**Verificar al dar de alta.**
- `systemctl list-timers | grep zero` muestra `zero-salud` y `zero-respaldo`.
- `python3 scripts/revisar-salud.py` no lista fallas de "Cliente <nombre>".
- `python3 scripts/respaldo_diario.py` termina sin error (solo si la clave de respaldo está configurada).

## 9. Lista final "listo para salir" y qué decirle al cliente

### Lista

- [ ] Cliente creado con plan (paso 1). Plan acordado por escrito, sabiendo que `TIERS` aún describe leads.
- [ ] Ficha escrita a mano, catálogo y FAQ aplicados; `/clientes/<id>/onboarding` en "Listo para salir"
      (el ítem de WhatsApp exige el puente en `ready`).
- [ ] Número dedicado vinculado, estado `ready`, y coincide con el número guardado (paso 3).
- [ ] `<ID>_REVIEW_GROUP_ID` definido, número del agente en el grupo y puente reiniciado con la
      configuración actualizada (paso 4).
- [ ] **Modo de cotización decidido** (`precios` por defecto, o "Revisión humana" = manual si el negocio no
      quiere precios sueltos) y visible en `GET /api/whatsapp/readiness?client=<id>` (`api.py:1935`):
      `quote_mode` muestra el modo efectivo (`precios` o `manual`).
- [ ] Respuestas en manual hasta terminar el paso 6; luego pasar a automático y revisar los chats pausados
      en Atención (paso 5.1).
- [ ] Probador sin `mock`, con los casos mínimos aprobados (paso 6).
- [ ] `LINEAR_API_KEY` probada si el cliente va a generar pedidos (paso 5.4).
- [ ] Saldo de Anthropic suficiente (paso 7).
- [ ] `revisar-salud` sin fallas del cliente; timers `zero-salud` y `zero-respaldo` activos (paso 8).
- [ ] Al dueño se le explicó cómo contestar sin pisar al agente (paso 5.2) y cuándo mirar Atención.
- [ ] Primer día: Diego revisa los chats reales y la cola de Atención varias veces.

### Qué decirle al cliente (sin prometer lo que no existe)

Se puede prometer, porque existe y está probado en el código:
- Un agente de WhatsApp que responde con la ficha, el catálogo y las preguntas frecuentes del negocio.
- Que **deriva a una persona** lo que no sabe, y avisa en el grupo de revisión y en Atención.
- Que el negocio puede **tomar cualquier chat** desde la bandeja y pausar al agente.
- Que arranca en manual y se enciende solo después de probarlo.

**No prometer todavía:**
- **Presupuestos automáticos con despacho, abono o stock.** Los presupuestos a medida con revisión del dueño
  solo existen para PoolEdge (`losetaschile`); para clientes nuevos están en construcción (ver
  `docs/diseno-presupuestos-genericos.md`). Hoy el agente toma los datos y una persona cotiza.
- **Llamadas, contenido de marketing o campañas.** Vienen después del agente de WhatsApp (`CLAUDE.md`). Que
  el plan GROWTH de $200.000 diga "cold_call" en `TIERS` no es una promesa vigente.
- **Un número de leads al mes.** `leads_per_mo` es del producto histórico.
- **Estabilidad garantizada del número.** Es WhatsApp Web automatizado, no la API oficial: hay riesgo de
  bloqueo del número, por eso se recomienda un número dedicado y no el personal.
- **Disponibilidad 24/7.** El servicio corre en el PC de Diego (`ZERO hosting decision`); si el equipo se apaga,
  el agente deja de responder. El aviso al dueño sale solo si el PC sigue vivo.

---

## Estado de los huecos encontrados

1. **(Resuelto)** La lista de chequeo reconoce el puente web: «WhatsApp conectado» queda en verde cuando el puente
   propio del negocio está `ready` (`_whatsapp_item`, `zero/onboarding.py`).
2. **Un cliente sin perfil guardado está en automático en respuestas y presupuestos**
   (`zero/orchestrator.py:1918`, `:2224`; `api.py:1948-1949`, `:3039`). El formulario del dashboard lo
   precarga en manual (`Whatsapp.jsx:392-393`) mientras el backend lo trata como automático hasta guardar
   (`Whatsapp.jsx:408` compara contra `'automatic'`): la pantalla y el estado real no coinciden. Hoy (2026-12-19) el
   modo de cotización sin perfil es `precios`, no automático; el de respuesta sigue siendo el de este punto. Un cliente
   nuevo no nace en manual. Mitigación parcial: el envío
   por el puente se frena si no hay perfil (`zero/whatsapp_web.py:513-514`, "No se pudo verificar el estado de
   atención del chat"), pero eso es un efecto lateral, no una política.
3. **Resuelto por defecto desde el 2026-12-19** (un negocio nuevo nace en `precios`, paso 0); sigue vigente solo si
   alguien elige «Automático». **Presupuesto automático sin revisión para clientes genéricos** (`zero/orchestrator.py:1918-1921`,
   `:2004-2006`; `docs/diseno-presupuestos-genericos.md` sección 0). Es la advertencia del paso 0. El selector
   `quote_mode` del dashboard (`Whatsapp.jsx:440`) ofrece "Automático" para cualquiera sin avisar de esto.
4. **Saldo de Anthropic solo para PoolEdge.** La tarjeta (`Whatsapp.jsx:118`), los endpoints
   (`api.py:1909-1925`, `if client != CLIENT`) y el aviso de `revisar-salud` (`scripts/revisar-salud.py:303-321`,
   `zero/pooledge_credit.py:12`) están amarrados a `losetaschile`. Un cliente nuevo no tiene vigilancia de saldo.
5. (Resuelto) El costo del agente general ya se anota por cliente; `scripts/costo_llm.py --cliente <id>` sirve.
6. **Resuelto en código local el 2026-12-09.** La pausa por respuesta del equipo desde el teléfono
   aplica por defecto a todos los clientes del puente WhatsApp Web (paso 5.2).
7. **`revisar-salud` ignora a los clientes en modo manual** (`zero/salud_clientes.py:66-67`), incluido el puente
   caído o pidiendo QR. Un cliente recién vinculado, en manual, no genera alarmas.
8. **(Resuelto)** El respaldo diario incluye las sesiones del puente (`RESPALDO_SESIONES_WEB`, `zero/config.py`).
9. **No hay pantalla para obtener el id del grupo de revisión.** Hay que leer `id` en la respuesta de
   `GET /api/whatsapp/web/chats` (`api.py:1974`; el puente lo entrega en `whatsapp-web-bridge/index.js:690-700`).
   La lista de chequeo no comprueba que el grupo exista ni que el agente sea miembro (`zero/onboarding.py:605-608`,
   solo mira que la variable exista).
10. **Resuelto en código local el 2026-12-09.** El puente combina los grupos configurados por
    cliente y la lista global. Cada ID se incluye una sola vez (paso 4).
11. **No existe regla de "horario hábil" en el código** (grep en `zero/` y `api.py`: no hay
    ninguna regla de horario de atención; la idea solo está en las notas de trabajo). El paso 6 lo trata como disciplina operativa.
12. **Los planes (`TIERS`, `zero/config.py:791-820`) siguen describiendo el producto de leads** y se publican en
    `GET /api/public/plans` (`api.py:600-615`), que consume la landing. El plan de $200.000 aún habla de
    leads/llamadas y está pendiente de reescribir (pedido de Diego).
13. **Etiqueta del dashboard desactualizada:** la tarjeta de WhatsApp Web dice "Las respuestas del agente usan
    el motor local" (`frontend/src/components/whatsapp/ConnectionCards.jsx:41`) y el respaldo habla de "motor local" (`:151-154`),
    pero Ollama está apagado desde 2026-11-08 y el motor es Claude con respaldo (`CLAUDE.md`). No afecta la
    operación; confunde a quien lea la pantalla.
