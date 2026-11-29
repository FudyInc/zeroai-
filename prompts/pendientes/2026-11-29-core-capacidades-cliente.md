[TARGET: ⚙️ CORE] — si tu sección / $CLAUDE_ROLE no es CORE, detente y dilo.

OBJETIVO
Que el backend diga, por cliente, qué módulos tiene contratados/activos, para que el
dashboard deje de tener `'losetaschile'` escrito a mano y un cliente nuevo de WhatsApp vea
su bandeja sin tocar el frontend.

CONTEXTO
- Auditoría de DASHBOARD 2026-11-22 (`docs/auditoria/2026-11-22-dashboard.md`, hallazgo 12,
  reportado a CORE): `'losetaschile'` está a mano en `App.jsx`, `PricingCard.jsx`,
  `WhatsAppAttentionWatcher.jsx`, `lib/whatsapp-attention.js`, `Pipeline.jsx`, `Whatsapp.jsx`.
  Un cliente nuevo no tendría bandeja de WhatsApp, cotizador ni panel de pedidos aunque los contrate.
- Norte desde 2026-11-27: el producto es el agente de WhatsApp plug-and-play. Esto es
  prerrequisito para el segundo cliente.
- Hoy en `zero/config.py` ya hay conjuntos por cliente (`WHATSAPP_OWNER_PHONE_HANDOFF_CLIENTS`,
  `QUOTE_REVIEW_REQUIRED_CLIENT_IDS`, `WHATSAPP_SILENT_REVIEW_CLIENTS`, `CLIENT_FIXED_IVA_RATES`…).

PASO 0 — rama
El terminal CORE puede tener trabajo en vuelo (último commit en `feat/onboarding-datos`
hace minutos: «Arreglar routing de WhatsApp…»). Mide antes:
`git status --porcelain` y `git rev-list --left-right --count origin/main...HEAD` +
`git cherry origin/main HEAD`. NO mezcles ese trabajo con este: termina o comitea lo tuyo,
luego `git fetch origin && git switch -c feat/capacidades-cliente origin/main`.

ALCANCE
Puedes tocar: `zero/config.py` (una sola tabla nueva), `api.py` (exponerla), `tests/`.
NO tocar: `frontend/`, `zero/agents/`, `zero/losetas_*.py`, `zero/whatsapp_*.py`, `prompts/*.md`.

DECISIONES YA TOMADAS
- Una tabla en config: `CLIENT_MODULES = {"losetaschile": frozenset({...})}` y
  `DEFAULT_CLIENT_MODULES` para el resto. Claves iniciales (nombres exactos, el frontend
  las usará): `whatsapp_inbox`, `whatsapp_attention`, `cotizador`, `pedidos_excel`,
  `revision_despacho`. Revisa en el código qué hace hoy cada `'losetaschile'` del frontend
  y si alguna capacidad falta en la lista, agrégala y repórtala.
- Los conjuntos existentes que significan lo mismo se DERIVAN de la tabla nueva o la tabla
  se deriva de ellos — nunca dos fuentes. Elige una y explica cuál en el reporte.
- Exponer en la respuesta existente de `GET /api/clients` un campo `modules: [str]` por
  cliente (no un endpoint nuevo). Mismo alcance por rol que hoy.

CONSTRAINTS
Política en config.py; presentación separada de los datos; operación real (sin plantillas);
solo stdlib; cero gasto; con Supabase activo no probar contra datos reales; `git status` antes de editar.

ACEPTACIÓN
- `python3 -m unittest discover -s tests -t .` en verde.
- Test nuevo: `losetaschile` recibe sus módulos, un cliente cualquiera recibe los default,
  y los conjuntos viejos coinciden con la tabla.
- `curl` a `GET /api/clients` local mostrando `modules`; pega la salida.

REPORTE
Qué cambió, el contrato final de `modules` (claves y significado de cada una), qué fuente
de verdad elegiste, y hallazgos fuera de CORE (repórtalos, no los arregles).
Al cerrar: `orca-ide linear comment add` en el issue ZER-9, con el link del PR.
