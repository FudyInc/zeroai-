# Qué conviene volver genérico de PoolEdge (2026-12-19)

Pedido de Diego (paso 4 del pedido a motor-whatsapp). **Solo análisis: no se implementó nada.**
Es para decidir.

Se revisaron las ramas `client_id == "losetaschile"` (y `!=`) de `zero/orchestrator.py` en la
rama `feat/agente-general-onboarding`. Son **31**, no ~16: varias son la misma función repartida
en distintas partes de `converse_result` y `handle_inbound`. La tabla las agrupa por función.

Esfuerzo: S = horas · M = 1-2 días · L = una semana o más. Riesgo para PoolEdge: cuánto puede
cambiar su comportamiento al sacarlo de la rama propia.

| Función | Qué hace (líneas) | ¿Sirve a cualquier pyme? | Esfuerzo | Riesgo para PoolEdge | Recomendación |
|---|---|---|---|---|---|
| **Borrador para revisión** (presupuesto al grupo del dueño, el cliente recibe acuse) | Cotización o pedido de pastelones al grupo de revisión o a la fábrica; el presupuesto nunca sale directo al cliente (2667-2826, 2724) | Sí, pero **ya existe genérico**: `zero/presupuestos.py` + rama `client_id != "losetaschile"` (2827) | — | — | **No duplicar.** Ya está. Falta solo darlo a conocer en el onboarding (regla `presupuestos_activos`). |
| **Verificación del chat en vivo antes de enviar** | Antes de responder lee el chat por el puente; si el dueño escribió desde el teléfono o llegó otro mensaje, no envía (2395-2410) | Sí: evita que el bot pise al dueño que ya contestó. Hoy el genérico solo tiene la pausa por intervención del dueño | M | Bajo si se copia el mecanismo sin tocar su rama | **Recomendada (1.ª).** Es el error más caro para cualquier pyme: el bot contesta encima de una persona. |
| **Saludo y tuteo/usted por cliente** | Instrucciones fijas de tono («trate de usted»), sin acuses ni «voy a derivar» (2003-2013); quitar el saludo repetido tras un handoff (2940-2944); saludar de vuelta (2660-2665) | Sí. El trato usted/tú y «no repetir saludo» son preferencias de cualquier negocio | S | Nulo si PoolEdge guarda su texto como su valor en el perfil | **Recomendada (2.ª).** Pasar «usted/tú» y «sin acuses» a un campo del perfil (`instructions` ya existe; falta un selector de trato). |
| **«No sé» con datos → revisión** (`not_known`) | Si el modelo admite no saber, el mensaje pasa a Atención en vez de enviarse (2950-2952) | Sí. Hoy el genérico envía «no tengo esa información» al cliente | S | Nulo (su rama sigue igual) | **Recomendada (3.ª)**, ahora que existe la derivación genérica (paso 3): un «no sé» deriva a una persona avisada. |
| Repetición / pedir medidas ya dadas (`repetition`) | Bloquea una respuesta idéntica a una anterior o que vuelve a pedir datos ya entregados (2881-2885) | En parte: la repetición exacta sí; «medidas» es de piscinas | S (solo la repetición exacta) | Bajo | Opcional. La parte genérica es barata; dejar «medidas» en PoolEdge. |
| Marca vieja → nueva (`_OLD_BRAND`) y formato en frases (2945-2949) | Reemplaza «Losetas Chile» por «PoolEdge» y parte la respuesta en frases | No (marca); el formato en frases ya es opcional | — | — | No. |
| Menús numerados y encuestas (`numbered_key`, `send_delivery_poll`, `send_choice_poll`; 1679-1860, 2586, 2925-2939, 3026-3160) | Flujo guiado: categoría → modelo → color → despacho, con encuestas de WhatsApp | Poco: es un embudo de su catálogo. Una pyme genérica responde mejor con texto libre | L | **Alto**: es el corazón de su flujo | **No.** Pasivo grande; solo si un segundo cliente pide un embudo igual. |
| Modo «conduce» (`agent_led`, `losetas_agent`; 2565-2570) | Agente propio con Opus que arma presupuestos de bordes/pastelones y decide acciones | No tal cual: sus acciones son de piscinas | L | Alto | No. Lo genérico (Opus, cupos, tope) ya llegó con #101. |
| Fotos (`pool_photo_followup`, catálogo en imagen/PDF; 2420, 3039-3100) | Foto de la piscina → revisión; envía catálogo visual y gama de colores | En parte: «recibí la foto, la revisamos» sí; los catálogos son de su rubro | M | Medio | Más adelante. Hoy una foto en genérico ya deriva como «mensaje no interpretable». |
| Cambios a un pedido en revisión (`customer_review_change`, `record_review_change`; 1545-1560, 2298-2345, 2647) | Detecta «cambio el color» o «cancelo» con un presupuesto en revisión y avisa al equipo | Sí, pero solo donde hay presupuestos genéricos activos | M | Medio | Más adelante, junto con presupuestos genéricos y solo si un cliente los usa. |
| Despacho y cantidad sin verificar (`unsafe_shipping`, `unsupported_count`; 2888-2915) | Bloquea afirmaciones de despacho o de cantidad de piezas no verificadas | Despacho sí (la ficha trae comunas y costos); piezas no | S-M | Bajo | Opcional. El modo «precios» y `check_reply` ya cubren montos inventados. |
| Ubicación como dato (`[location]`; 245-250) | Una ubicación compartida no se trata como mensaje ilegible | Sí, para quien despacha | S | Nulo | Opcional y barato. |
| Texto «normalizado» y cálculo de piezas (`normalize_customer_text`, `delegates_piece_calculation`; 1549, 2100-2103) | Corrige typos de medidas y evita que el modelo calcule piezas | No (es de piscinas) | — | — | No. |

## Recomendación

Pocas, en este orden. Cada una es un pasivo que hay que mantener:

1. **Verificar el chat en vivo antes de enviar.** Protege la confianza del dueño en cualquier
   negocio: el bot nunca contesta encima de una persona.
2. **Trato usted/tú y «sin acuses» como campo del perfil.** Barato, y es lo primero que un
   dueño nota en el tono.
3. **«No sé» → derivación.** Con la derivación genérica del paso 3, un «no tengo esa
   información» pasa a una persona avisada en vez de dejar al cliente colgado.

Antes que cualquiera de estas, hay un arreglo con más impacto que no sale de PoolEdge: el
recorte de la ficha en `select_knowledge` (1600 caracteres). Por ese recorte, el agente niega
productos que sí están en el catálogo (ver `docs/ensayo/2026-12-19-comparacion-opus-precios.md`).

El resto queda en PoolEdge mientras ningún otro cliente lo pida.
