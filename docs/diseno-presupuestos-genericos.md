# Diseño: presupuestos genéricos para clientes nuevos

> **Seguimiento del PR 1, verificado en código local el 2026-12-08.** El onboarding permite preparar
> las reglas de cada cliente genérico con el interruptor apagado. Para activarlo requiere catálogo,
> grupo de revisión y, si hay abono, datos de transferencia en la ficha. Los valores propios de
> PoolEdge conservan el abono de $10.000 y el flete de $2.000/km. Su onboarding sigue en solo lectura.
> El interruptor guarda la configuración. El motor de borradores y la aprobación corresponden a los
> PR 2 y 3. Quedan para integración el default manual del motor (R7) y la normalización conjunta del
> nombre del grupo en la publicación y la recepción de respuestas (R10).
>
> El resto del documento conserva la propuesta original del 2026-12-08.
> Base: `origin/main` en `15490ae`. Toda referencia `archivo:línea` se verificó con grep/lectura
> sobre esa base. Lo que no se pudo confirmar dice **no determinado**.

Vara: *un negocio nuevo con su agente respondiendo bien en horas*. La pregunta es qué falta para
que una ferretería o una tienda, recién importado su catálogo, pueda recibir «quiero 3 martillos y
2 alicates con despacho a Maipú», que el dueño vea un borrador con todo calculado, lo apruebe y
que el presupuesto le llegue al cliente. Sin código a medida.

---

## 0. Resumen para decidir

- **Hoy un cliente genérico sí cotiza, pero mal:** con `quote_mode` automático, el agente general
  adjunta un presupuesto de productos + IVA **directo al cliente, sin revisión, sin despacho, sin
  abono y sin mirar el stock** (`zero/orchestrator.py:1918-1921`, `:2004-2006`). Con
  `quote_mode` manual no cotiza nada. Lo que falta es el tramo intermedio: un borrador para el dueño.
- **Casi toda la maquinaria de PoolEdge ya es genérica por dentro** (cálculo, borrador, lectura de
  la respuesta del dueño, envío al cliente), pero está **amarrada por nombre y formato** a PoolEdge.
- **Recomendación:** un módulo nuevo `zero/presupuestos.py` (genérico) que reutiliza `quotes.py` y
  copia *el patrón* de `losetas_review.py` sin tocar el flujo de PoolEdge; extracción determinista
  primero (regex del catálogo), revisión del dueño **siempre** obligatoria, y la extracción con
  modelo (alternativa B) solo si el ensayo muestra que la regex pierde pedidos. 4 PRs.
- **Decisiones que necesita Diego:** están en la sección 6. La más importante: los defaults de las
  reglas de negocio hoy **son los números de PoolEdge** (abono $10.000, flete $2.000/km), y un
  cliente nuevo los heredaría.

---

## 1. Qué hace hoy el flujo de PoolEdge, paso a paso

Leyenda: **[G]** = genérico (sirve a cualquier tienda) · **[P]** = específico de PoolEdge ·
**[G*]** = genérico en la idea, pero el código está amarrado a PoolEdge.

### 1.1 Entrada y conversación

| # | Paso | Dónde | Tipo |
|---|---|---|---|
| 1 | El mensaje entra por `handle_inbound`; si es PoolEdge por WhatsApp y `LOSETASCHILE_AGENT["modo"] == "conduce"`, responde el agente Opus a medida | `zero/orchestrator.py:2456-2462` | [P] |
| 2 | El agente Opus recibe ficha + lista de precios + modelos de borde/pastelón en el prompt de sistema | `zero/losetas_agent.py:250-258` | [G*] (la lista de precios y la ficha son genéricas; los modelos de borde no) |
| 3 | El modelo **no calcula**: devuelve `acciones` (`presupuesto_bordes`, `presupuesto_pastelones`, `derivar`) y el código las ejecuta | `zero/losetas_agent.py:516-543` | [G] **el patrón** (acción estructurada → código calcula) |
| 4 | Cantidades de bordes/esquinas por forma de piscina (rectangular, romana, riñón, extensiones, aprovechamiento de cortes) | `zero/losetas_calculo.py:234` (`calcular_bordes`), `:61`, `:166`, `:196` | [P] |
| 5 | Pastelones: piezas por m² | `zero/losetas_budget.py:14` (`paver_pieces`), regla `piezas_por_m2` | [P] |
| 6 | Camino antiguo (sin agente Opus): pasos fijos con encuestas de forma, color y entrega | `zero/orchestrator.py:1620-1906`, `zero/pool_border.py:423` (`border_plan`), `zero/losetas_polls.py` | [P] |
| 7 | Precio de cada línea: `compute_quote(pricing, [{id, qty}])` — líneas, subtotal, IVA, total; lo que no está en catálogo va a `unmatched` | `zero/quotes.py:175-204`, llamado en `zero/losetas_agent.py:346` y `zero/orchestrator.py:1895` | **[G]** |
| 8 | Si falta un precio o un dato, no hay presupuesto: se deriva con motivo | `zero/losetas_agent.py:347`, `:355` (`motivo_sin_presupuesto`), `:537-539` | [G] |
| 9 | Dato de entrega (retiro o despacho + lugar) extraído del chat | `zero/losetas_shipping.py:139` (`delivery_detail`) | [G*] (regex pensadas para PoolEdge) |
| 10 | Revisión de la respuesta del modelo antes de enviarla: bloquea montos, plazos, direcciones o cantidades que no salen del código | `zero/losetas_agent.py:279` (`revisar_respuesta`), patrones `:263-276` | [G] **la idea**; los patrones son mezcla |

### 1.2 Borrador al grupo del dueño

| # | Paso | Dónde | Tipo |
|---|---|---|---|
| 11 | Si hay `quote` o `paver_order`, el presupuesto **nunca** sale automático al cliente; solo sale lo conversacional | `zero/orchestrator.py:2546-2557` | **[G]** |
| 12 | Se arma el borrador interno: cliente, número, líneas `qty × nombre · $unit = $subtotal`, total productos, entrega, notas, y la pregunta al dueño | `zero/losetas_budget.py:41-80` (`format_internal_budget`), `:26-38` (`review_question`) | [G*] (encabezado «PRESUPUESTO POOLEDGE», «Tono/Color», «fábrica») |
| 13 | Grupo del cliente desde `<CLIENTE>_REVIEW_GROUP_ID` | `zero/orchestrator.py:2568`, `zero/client_data.py:117-121` | **[G]** |
| 14 | Anti-duplicado por hash del borrador | `zero/orchestrator.py:2573-2577` | **[G]** |
| 15 | Publicación en el grupo y registro del borrador (lead, teléfono, chat, quote, fecha) indexado por id de mensaje y hash de texto | `zero/orchestrator.py:2596-2616`, `zero/losetas_review.py:194-212` (`store_review_draft`) | **[G]** |
| 16 | Al cliente le llega un acuse («lo reviso y le confirmo») | `zero/orchestrator.py:2637-2660` | [G] |

### 1.3 Aprobación del dueño y envío

| # | Paso | Dónde | Tipo |
|---|---|---|---|
| 17 | Mensaje de un grupo → ¿de qué cliente es? (por env var) → `handle_review_message` | `zero/whatsapp_web.py:209-215` (`review_group_client`), `api.py:2253-2256` | **[G]** (ya enruta cualquier cliente) |
| 18 | Las publicaciones del propio ZERO en el grupo se ignoran por prefijo | `zero/whatsapp_web.py:205-206` (`_AGENT_POSTS`) | [G*] (incluye «*POOLEDGE*») |
| 19 | Encontrar el borrador citado (id, stanza, hash) | `zero/losetas_review.py:225-245` (`find_review_draft`) | **[G]** |
| 20 | Leer la respuesta libre del dueño: despacho `$X`, «despacho 25 km», dirección, fechas, «retiro», descuento % | `zero/losetas_review.py:355` (`read_owner_reply`), regex `:277-289` | [G*] (km→costo y descuento sobre bordes son [P]) |
| 21 | Despacho por km: diésel ida y vuelta + chofer + peajes | `zero/quotes.py:35-53` (`compute_dispatch_cost`), `zero/config.py:223-224` (`LOSETASCHILE_DISPATCH`), `zero/losetas_review.py:497` | [P] |
| 22 | «ok» **pelado no aprueba**: responde qué falta (como mínimo la fecha) con ejemplo | `zero/losetas_review.py:573-593` (`is_approval`, `approval_hint`), `:685-686` | [G] |
| 23 | Con los datos completos: presupuesto final + mensaje de abono con datos bancarios **tomados de la ficha**, nunca inventados | `zero/losetas_review.py:515-570` (`final_messages`), `:469-474` (`bank_block`) | **[G]** la lógica; [P] el formato |
| 24 | Coherencia: toda cifra cuadra (qty×unit = subtotal, total, abono < total, fechas ≥ emisión) o no se envía nada | `zero/losetas_budget.py:210-228` (`_coherent`) | **[G]** |
| 25 | Formato final al cliente | `zero/losetas_budget.py:231-282` (`format_customer_budget`): «*POOLEDGE*», «Bordes de piscina y pastelones», dirección de fábrica, «Total piezas», «Precios finales por unidad» | [P] |
| 26 | Envío automático al cliente si `auto_envio_presupuesto_revisado`; se corta al primer fallo para no mandar el abono sin el presupuesto; aviso ✅/⚠️ en el grupo | `zero/losetas_review.py:596-623` (`_send_to_customer`), `:684-701` | **[G]** |
| 27 | Abono reportado por el cliente y «abono confirmado $X» del dueño | `zero/losetas_review.py:640-670` | [G] |

### 1.4 Lo específico de PoolEdge (no se generaliza)

Bordes de piscina, formas (rectangular/romana/riñón), esquinas y contraesquinas, extensiones y
aprovechamiento de cortes (`zero/losetas_calculo.py`, `zero/pool_border.py`), piezas por m² y tamaños
de pieza, colores y catálogo visual (`zero/losetas_color.py`), encuestas (`zero/losetas_polls.py`),
despacho por diésel/chofer/peajes (`LOSETASCHILE_DISPATCH`), descuento solo sobre bordes
(`zero/losetas_review.py:287`, `DISCOUNT_IDS`), número `PE-ddmmyy-xxxx` (`:543`), dirección de fábrica.

Nota de higiene (fuera de alcance, para el roadmap): `COMPRA_MINIMA_REGIONES = 200_000` vive en
`zero/losetas_agent.py:509`, no en `config.py` — un número de negocio fuera de la política
(principio 2).

---

## 2. Qué ya existe y se reutiliza tal cual

| Pieza | Dónde | Sirve para | Ojo |
|---|---|---|---|
| `normalize_pricing` | `zero/quotes.py:72-103` | Lista de precios sana (descarta sin nombre o precio ≤ 0; ids por slug) | IVA por defecto 0,19 si la lista no trae `iva_rate` (`:96-101`) |
| `client_pricing` | `zero/quotes.py:106-111` | Lista + IVA fijo por empresa (`CLIENT_FIXED_IVA_RATES`, `zero/config.py:929`) | Solo PoolEdge tiene IVA fijo (0) |
| `extract_request` | `zero/quotes.py:134-170` | Ítems y cantidades por regex sobre los **nombres del catálogo**; plurales simples, «x2», «dos», «30 m2 de X»; exige cantidad explícita o intención de precio | Nombres largos de ferretería («Martillo de carpintero 16 oz») deben aparecer **enteros** en el mensaje |
| `compute_quote` | `zero/quotes.py:175-204` | Cálculo puro; `unmatched` para lo que no existe | Suma IVA encima del precio de catálogo |
| `format_quote` | `zero/quotes.py:216-226` | Texto «📋 *Presupuesto*» | Es lo que hoy sale directo al cliente genérico |
| Reglas por cliente con default en config | `zero/client_data.py:60-64` (`regla_de`), `:102-115` (`regla`), validación `:38-57`; `zero/config.py:351-361` | Abono, flete, etc. sobrescribibles por cliente sin código | Los defaults apuntan a constantes `LOSETASCHILE_*` (ver riesgo R6) |
| Pantalla de reglas | `api.py:3306-3338`, etiquetas `zero/config.py:368-378` | El dashboard ya edita reglas por cliente | Gateada por `REGLAS_CLIENTES_CON_FLUJO` |
| Puerta única de datos | `zero/client_data.py:67-136` | `knowledge()`, `faq()`, `catalog()`, `price()`, `stock()`, `regla()`, `review_group_id()`, `rules()` | `stock()` devuelve **texto**, no número (`:89-100`) |
| Onboarding de catálogo | `zero/onboarding.py:313-374` (`validate`), `:471-473` (`pricing_items`), `:514-535` (`apply_rows`); columnas `zero/config.py:994-995` | Catálogo con `sku,nombre,categoria,precio,unidad,descripcion,stock` → lista de precios + sección de la ficha | El stock **no** pasa a `pricing`; queda como «Stock: X.» en la ficha (`zero/onboarding.py:400-401`) |
| Checklist de salida | `zero/onboarding.py:576-616` | Ya pide grupo de revisión por cliente | — |
| Aviso genérico al grupo (fase 1.3) | `zero/orchestrator.py:735-784` (`_notify_review_group`), plantilla `zero/config.py:91-114` | Publicar en el grupo del dueño con antirrebote, reintento e hilo aparte | Hoy excluye a PoolEdge y solo avisa; no guarda borrador |
| Enrutamiento grupo → cliente | `zero/whatsapp_web.py:209-215`, `api.py:2253-2256` | Ya funciona para cualquier `<CLIENTE>_REVIEW_GROUP_ID` | `handle_review_message` vive en `losetas_review.py` |
| Borradores y aprobación | `zero/losetas_review.py:194-245`, `:573-593`, `:596-623` | Guardar/encontrar borrador, «ok», enviar al cliente cortando al primer fallo | Mezclado con lectura [P] |
| Coherencia | `zero/losetas_budget.py:210-228` | Guardia final antes de enviar | Asume IVA 0 (`total == Σ subtotales`, `:218`) |
| `bank_block` | `zero/losetas_review.py:469-474` | Datos de transferencia desde la FAQ «medios de pago» de la ficha | — |

---

## 3. Propuesta: presupuesto genérico mínimo

### 3.1 Qué pregunta el agente (y nada más)

1. **Qué productos y cuántos.** Si un producto no existe en el catálogo: lo dice, no lo cotiza.
2. **Retiro o despacho.** Si despacho: **comuna** (y dirección si el dueño la exige por regla).
3. Nada de fechas ni plazos: eso lo pone el dueño en la aprobación.

El agente no nombra montos (ni en la conversación ni en el acuse). El acuse es fijo:
«Le preparo el presupuesto y se lo envío por este chat.»

### 3.2 Qué calcula el código (nunca el modelo)

- Líneas: `compute_quote` sobre la lista de precios del catálogo. Lo que no matchea → `unmatched` →
  nota en el borrador, nunca una línea.
- IVA: según regla `precios_con_iva` (ver R2): si los precios del catálogo ya lo incluyen, IVA 0 y
  una línea «IVA incluido».
- Despacho: según regla de despacho (abajo). Si no se puede calcular → «por confirmar» y el dueño lo
  escribe.
- Compra mínima: si subtotal < `compra_minima_clp` → nota en el borrador (el dueño decide).
- Abono: `abono_clp` fijo **o** `abono_pct` del total, redondeado; 0 = sin abono.
- Stock: por cada línea, el texto de `client_data.stock()`; si es «0»/«agotado» o la cantidad
  supera un número legible → **marca ⚠️ en el borrador**. Nunca se le dice al cliente que hay stock.
- Total final = productos + IVA (si aplica) + despacho; coherencia tipo `_coherent` antes de enviar.

### 3.3 Reglas por cliente (dato, no código)

Se agregan a `REGLAS_CLIENTE_DEFAULT` con defaults **neutros** (nuevas constantes en `config.py`,
no las de PoolEdge):

| Regla | Forma | Default propuesto | Notas |
|---|---|---|---|
| `presupuestos_activos` | bool | `False` | El interruptor por cliente (3.6) |
| `precios_con_iva` | bool | `True` | Pymes chilenas suelen publicar precio final; **decisión de Diego** |
| `despacho_por_comuna` | dict `{comuna: CLP}` | sin tabla → «por confirmar» | `_calza` rechaza dict vacío (`zero/client_data.py:48-51`): hay que decidir cómo se expresa «sin tabla» |
| `despacho_gratis_desde_clp` | número ≥ 0 | 0 (no aplica) | Común en tiendas |
| `compra_minima_clp` | número ≥ 0 | 0 | Hoy hardcodeado solo para PoolEdge |
| `abono_clp` | número ≥ 0 | **hoy 10.000 (PoolEdge)** | Ver R6 |
| `auto_envio_presupuesto_revisado` | bool | ya existe | Reutilizar |

Despacho por km queda **fuera** del mínimo: necesita km de ruta, que hoy escribe una persona
(`zero/config.py:219-222`), y una API de mapas cuesta plata (`zero-cost-policy`).

### 3.4 Borrador al grupo

Formato neutro, mismo esqueleto que `format_internal_budget` pero sin términos de PoolEdge:

```
*PRESUPUESTO · REVISIÓN INTERNA* · {empresa}
Cliente: {nombre} · +{número}

3 × Martillo de carpintero 16 oz · $8.990 c/u = $26.970
2 × Alicate universal 8 pulgadas · $5.990 c/u = $11.980   ⚠️ Stock: 0
No está en el catálogo: «taladro percutor»

Subtotal productos: $38.950 (IVA incluido)
Despacho a Maipú: $4.990 (tabla)        | o: «por confirmar»
Total: $43.940 · Abono: $10.000

Responde citando este mensaje: «ok» para enviarlo así,
o corrige: «Despacho $6.000», «Fecha: 12/12», «Quitar alicate».
```

El prefijo debe entrar en `_AGENT_POSTS` (`zero/whatsapp_web.py:205-206`) para que ZERO no lea su
propio borrador como respuesta del dueño.

### 3.5 Aprobación

- **«ok» aprueba de verdad** cuando no falta nada (despacho calculado o retiro). A diferencia de
  PoolEdge, donde «ok» pelado nunca basta (`zero/losetas_review.py:685-686`). Si falta algo, responde
  qué falta, como `approval_hint`.
- Correcciones mínimas: `Despacho $X`, `Retiro`, `Fecha: dd/mm`. Quitar/cambiar líneas queda para una
  segunda iteración (requiere re-calcular y re-publicar el borrador).
- Al aprobar: presupuesto final + abono con `bank_block` → `_send_to_customer` (mismo corte al primer
  fallo) → aviso ✅/⚠️ en el grupo. Sin `bank_block` y con abono > 0: no se envía el abono y se avisa
  «Falta en la ficha: datos de transferencia» (como `zero/losetas_review.py:562-564`).
- Enrutamiento: `api.py:2253-2256` llama hoy siempre a `losetas_review.handle_review_message`. Se
  agrega un despacho por cliente: PoolEdge sigue igual; un cliente con `presupuestos_activos` va a
  `presupuestos.handle_review_message`.

### 3.6 Cómo se activa por cliente

Hoy `REGLAS_CLIENTES_CON_FLUJO` (`zero/config.py:364`) **solo** gatea la pantalla de reglas
(`api.py:3306`, `:3337`); el motor no lo lee. Dos opciones:

- **(i) Config:** agregar el cliente a `REGLAS_CLIENTES_CON_FLUJO` y a un nuevo
  `PRESUPUESTO_GENERICO_CLIENTES`. Requiere PR + reinicio por cada cliente nuevo: choca con
  «en horas».
- **(ii) Dato con default en config (recomendada):** regla `presupuestos_activos` (default `False` en
  `config.py`), que se enciende desde el dashboard. La pantalla de reglas se muestra a todo cliente
  (o a los que tengan catálogo), y `REGLAS_CLIENTES_CON_FLUJO` pasa a significar «clientes con flujo
  **a medida**» (hoy solo PoolEdge). Política en config, valor en datos: respeta el principio 2.

Precondiciones para encender (checklist, `zero/onboarding.py:576`): catálogo > 0, grupo de revisión
definido, y —si `abono > 0`— datos de transferencia en la ficha.

### 3.7 Alternativas de diseño

**A. Extracción determinista (regex del catálogo) + borrador obligatorio.**
El agente general conversa; `extract_request` decide qué se pidió; el código arma el borrador.
- Pros: cero tokens extra; funciona igual con Sonnet o con el respaldo Groq; reutiliza código probado;
  un error de extracción se ve en el borrador antes de llegar al cliente.
- Contras: la regex exige el nombre **completo** del catálogo en el mensaje («martillo» no matchea
  «Martillo de carpintero 16 oz»); sin sinónimos ni SKU; pedidos repartidos en varios mensajes se
  pierden (lee un mensaje, `zero/orchestrator.py:1919`).

**B. Acción estructurada del modelo, como el agente de PoolEdge.**
El modelo devuelve `{"acciones":[{"tipo":"presupuesto","items":[{"sku","qty"}],"entrega":{...}}]}`;
el código valida cada SKU contra el catálogo y calcula (patrón de `zero/losetas_agent.py:516-543`).
- Pros: entiende «2 martillos de los de goma», sinónimos e historial; mismo patrón ya probado en
  producción; los precios igual salen del código.
- Contras: depende de salida JSON fiable — con Sonnet es razonable; con el respaldo Groq **no
  determinado**; más tokens por mensaje; más código y más superficie para el revisor de respuestas.

**C. Híbrida: A primero, B como respaldo cuando hay intención de precio y A no encuentra o es ambigua.**
- Pros: barato en el caso común, robusto en el difícil.
- Contras: dos caminos que mantener; hay que definir «ambiguo» (p. ej. dos ítems cuyo nombre
  contiene la palabra pedida).

**Recomendación: A ahora, con revisión del dueño siempre obligatoria; B (vía C) solo si el ensayo lo
justifica.** La revisión obligatoria convierte un error de extracción en una corrección del dueño,
no en un presupuesto malo al cliente; así A es seguro aunque sea tosco, y medimos en el ensayo
cuántos pedidos pierde antes de pagar la complejidad de B. Un ajuste barato a A que sí conviene en el
PR 2: matchear también por **SKU** y por **nombre corto** cuando es único en el catálogo.

**Módulo:** nuevo `zero/presupuestos.py` que reutiliza `quotes.py`, `client_data`, `bank_block`,
`find_review_draft`/`store_review_draft` y `_send_to_customer`. **No** se refactoriza
`losetas_review.py` en el primer paso: PoolEdge está en producción con Opus y un refactor ahí es
riesgo sin beneficio para el cliente nuevo. Mover las piezas genéricas a un módulo común se hace
después, cuando haya dos usuarios reales del patrón.

---

## 4. Riesgos y cómo se prueban

| # | Riesgo | Hoy | Mitigación | Prueba |
|---|---|---|---|---|
| R1 | **Precio inventado** por el modelo | El agente general recibe la instrucción de no inventar (`zero/orchestrator.py:1953-1956`), pero ningún revisor tipo `revisar_respuesta` corre para clientes genéricos | Montos solo del código; en modo presupuesto, bloquear en la respuesta del modelo cualquier `$` que no esté en el catálogo/ficha (reusar la idea de `zero/losetas_agent.py:279`) | Test unitario con respuesta del modelo que trae «$5.000» → bloqueada; el ensayo ya clasifica montos fuera de catálogo (`evaluar`, rama `feat/ensayo-onboarding`) |
| R2 | **Doble IVA**: catálogo con precio final + 19 % encima | `apply_rows` guarda `iva_rate` previo o nada → 0,19 por defecto (`zero/onboarding.py:524-527`, `zero/quotes.py:96-101`) | Regla `precios_con_iva` | Test: catálogo de la ferretería ficticia, 1 × $8.990 → total $8.990 con la regla en `True` |
| R3 | **Stock**: se ofrece lo agotado | El stock es texto en la ficha (`zero/client_data.py:89-100`); `compute_quote` no lo mira | Marca ⚠️ en el borrador; el agente nunca afirma stock | Test con `SER-001` (stock 0 en el fixture) → borrador con ⚠️ |
| R4 | **Producto que no existe** | `unmatched` (`zero/quotes.py:189-191`); `format_internal_budget` devuelve `None` si hay `unmatched` (`zero/losetas_budget.py:47-48`) → en PoolEdge el pedido entero no se publica | En el genérico: publicar igual con nota «no está en el catálogo», nunca como línea | Test: «3 martillos y un taladro» → 1 línea + 1 nota |
| R5 | **Despacho mal calculado** | Solo PoolEdge, por km escrito por una persona | Tabla por comuna o «por confirmar»; comuna no reconocida → «por confirmar», nunca un monto parecido | Tests: comuna en tabla, comuna con tilde/minúscula, comuna fuera de tabla, despacho gratis sobre umbral |
| R6 | **Defaults heredados de PoolEdge** | `REGLAS_CLIENTE_DEFAULT` apunta a `LOSETASCHILE_DEPOSIT_CLP` y `LOSETASCHILE_FLETE_CLP_PER_KM` (`zero/config.py:351-358`): un cliente sin sobrescritura pediría abono de $10.000 | Defaults neutros para las reglas genéricas; PoolEdge guarda sus valores como sobrescritura explícita o se separan los defaults | Test: cliente nuevo sin reglas → abono 0 y despacho «por confirmar» |
| R7 | **Cotización automática sin revisión ya activa** | `orchestrator` usa `"automatic"` si el perfil no trae `quote_mode` (`zero/orchestrator.py:1918`), pero la API guarda `"manual"` por defecto (`api.py:3000`): un cliente sin perfil guardado cotiza directo al cliente | Con `presupuestos_activos`, el presupuesto va siempre al borrador; y alinear el default del motor con el de la API (decisión) | Test: cliente sin perfil + intención de precio → no hay «📋 *Presupuesto*» en la respuesta |
| R8 | **Pedido repartido en varios mensajes** | `extract_request` lee solo el mensaje actual (`zero/orchestrator.py:1919`) | Acumular líneas del chat en una nota del lead hasta el borrador; o alternativa B | Test de dos mensajes («3 martillos» / «y 2 alicates, a Maipú») |
| R9 | **Borrador propio leído como respuesta del dueño** | `_AGENT_POSTS` lista prefijos de PoolEdge y el aviso genérico (`zero/whatsapp_web.py:205-206`) | Agregar el prefijo del borrador genérico | Test en `parse_review_group_message` |
| R10 | Nombre de env var con guion | El ensayo pidió `FERRETERIA-EL-ROBLE_REVIEW_GROUP_ID` (informe en la rama del ensayo). `zero/_env.py:16-21` lo carga; si systemd/`bash` lo aceptan: **no determinado** | Normalizar a `[A-Z0-9_]` en `rules()["review_group_env"]` y en `review_group_client` | Test con id `ferreteria-el-roble` |

### El ensayo de la ferretería ficticia

`scripts/ensayo_onboarding.py` **no está en `main`**: está en la rama `feat/ensayo-onboarding`
(PR #63, **abierto**). Trae `tests/fixtures/ensayo/catalogo.csv` (41 productos, con columna `stock`;
`SER-001` con stock 0), FAQ, ficha, `preguntas.json` y un evaluador por reglas que ya separa montos
del modelo de los del presupuesto de código. Su única corrida (2026-12-03) se abortó: «credit balance
too low» en Anthropic, así que **no hay medición** del agente general cotizando.

Propuesta: mergear el PR #63 antes del PR 2 de este diseño, y agregar a `preguntas.json` casos de
presupuesto (multi-producto, producto inexistente, agotado, comuna en tabla, comuna fuera de tabla,
retiro, pedido en dos mensajes). Lo que se mide: (a) cuántos pedidos extrae A sin perder líneas;
(b) cero montos del modelo fuera del catálogo; (c) borrador correcto. **El ensayo corre con
`converse_result` y sin envío**; el borrador y la aprobación se prueban con tests unitarios (puente
simulado), no contra producción.

---

## 5. Tamaño y orden

| PR | Contenido | Toca | Tamaño aprox. |
|---|---|---|---|
| 0 | Mergear PR #63 (ensayo) | — | ya hecho, falta revisar |
| 1 | **Reglas neutras**: `presupuestos_activos`, `precios_con_iva`, `despacho_por_comuna`, `despacho_gratis_desde_clp`, `compra_minima_clp`; defaults neutros sin romper PoolEdge (R6); pantalla de reglas visible para clientes genéricos; env var normalizada (R10). Tests. | `config.py`, `client_data.py`, `api.py`, tests | S–M |
| 2 | **`zero/presupuestos.py`**: armar el presupuesto (líneas, IVA, despacho, mínimo, abono, stock, `unmatched`) y el borrador neutro; en `converse_result`/`handle_inbound`, si `presupuestos_activos`, el presupuesto va al grupo y no al cliente (R7); prefijo en `_AGENT_POSTS`; match por SKU / nombre corto único. Tests de R2–R5, R7, R9. | nuevo módulo, `orchestrator.py` (un bloque), `whatsapp_web.py` | M–L |
| 3 | **Aprobación genérica**: `handle_review_message` del módulo nuevo («ok», «Despacho $X», «Retiro», «Fecha»), envío al cliente con abono y `bank_block`, coherencia; despacho por cliente en `api.py:2253`. Tests con puente simulado. | `presupuestos.py`, `api.py` | M |
| 4 | **Ensayo de presupuestos**: casos nuevos en `preguntas.json`; correr con motor real (requiere saldo Anthropic); informe. Decide si hace falta B. | `tests/fixtures/ensayo/`, `docs/ensayo/` | S (+ costo de tokens) |
| 5 (condicional) | Alternativa B/C: acción estructurada para el agente general | `presupuestos.py`, prompt del agente general | M |

Orden: 0 → 1 → 2 → 3 → 4 → (5). Los PR 1 y 2 pueden avanzar en paralelo si el 2 lee las reglas por
nombre. Cada uno con suite verde y `revisor`/`verificador` antes de cerrar.

---

## 6. Decisiones que necesita Diego

1. **Alternativa:** ¿A con revisión obligatoria ahora y B solo si el ensayo lo pide (recomendada), o
   ir directo a B/C?
2. **Defaults de reglas (R6):** ¿defaults neutros para todos y PoolEdge con sus valores como
   sobrescritura explícita en sus datos (recomendado), o defaults distintos por «tipo» de cliente?
   (Lo primero implica escribir en los datos de PoolEdge: tocar `state.json`/Supabase **requiere tu
   confirmación**.)
3. **IVA:** ¿`precios_con_iva = True` por defecto (precio final, lo usual en pymes) o `False`?
4. **Despacho mínimo:** ¿tabla por comuna + «por confirmar», o solo «por confirmar» y que el dueño
   siempre lo escriba?
5. **«ok» pelado:** ¿aprueba y envía cuando no falta nada (recomendado para el genérico), o se exige
   siempre la fecha como en PoolEdge?
6. **Activación:** ¿interruptor por cliente desde el dashboard (regla `presupuestos_activos`,
   recomendado) o lista en `config.py`?
7. **Default de `quote_mode` en el motor (R7):** ¿alinearlo a `"manual"` como la API? Cambia el
   comportamiento de clientes genéricos ya activos sin perfil guardado — **no determinado** cuántos
   hay (no se abrió `state.json`).
8. **PR #63:** ¿se mergea antes de empezar? (Recomendado.)

---

## Autocrítica

- *¿Y si la regex pierde demasiado?* Entonces A da borradores incompletos, no presupuestos malos: el
  dueño corrige o deriva. El costo es tiempo del dueño, y el PR 4 lo mide antes de invertir en B.
- *¿Copiar el patrón de `losetas_review.py` en vez de refactorizar no duplica código?* Sí, unas
  ~150 líneas. Es deliberado: PoolEdge es el único cliente en producción y un refactor ahí no le da
  nada al cliente nuevo. Se unifica cuando el módulo genérico tenga un cliente real.
- *¿Defaults neutros no rompen a PoolEdge?* Solo si se cambia el default sin escribir su
  sobrescritura antes; por eso el PR 1 lleva un test que fija los valores efectivos de PoolEdge
  (abono 10.000, flete 2.000/km) antes y después.
- *¿Algo de esto cuesta plata?* No en el mínimo: despacho por km con mapas queda fuera; el ensayo con
  motor real sí consume tokens (y hoy no hay saldo).
