# Ensayo de onboarding — 2026-12-03

Negocio ficticio «Ferretería El Roble» (tests/fixtures/ensayo/). Motor real de WhatsApp: sin medir.

## Tiempos del alta (tiempo de máquina)

| Paso | ms |
|---|---:|
| ficha: set_client_knowledge | 0.02 |
| catalogo: read_table | 0.19 |
| catalogo: validate | 0.38 |
| catalogo: preview | 0.39 |
| catalogo: apply_rows | 0.11 |
| faq: read_table | 0.02 |
| faq: validate | 0.06 |
| faq: preview | 0.12 |
| faq: apply_rows | 0.02 |
| checklist | 0.13 |
| **Total máquina** | **1.44** |

Tiempo humano de preparar los archivos (lo anota Diego): ______ min

Checklist de salida a producción tras el alta:

- [x] ficha: 865 caracteres escritos a mano
- [x] catalogo: 41 productos con precio
- [x] faq: 12 preguntas frecuentes
- [ ] whatsapp_conectado: sin credenciales de WhatsApp para esta empresa → carga el token y el phone ID de WhatsApp en Configuración
- [ ] grupo_revision: Define FERRETERIA-EL-ROBLE_REVIEW_GROUP_ID en .env y en WHATSAPP_WEB_REVIEW_GROUP_IDS → define FERRETERIA-EL-ROBLE_REVIEW_GROUP_ID con el id del grupo y agrégalo a WHATSAPP_WEB_REVIEW_GROUP_IDS
- [x] huecos_abiertos: 0 preguntas que el agente no supo responder

Listo para producción según el checklist: **False**

## Ensayo abortado

No hubo respuestas que medir: Anthropic respondió «credit balance too low»: el motor real no contesta; lo que se vería sería el respaldo, no Sonnet.