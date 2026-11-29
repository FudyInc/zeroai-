[TARGET: 🖥️ DASHBOARD] — si tu sección / $CLAUDE_ROLE no es DASHBOARD, detente y dilo.
PRERREQUISITOS: DASHBOARD-1 con PR abierto o fusionado, DASHBOARD-2 (onboarding) cerrado, y
el pedido de CORE `prompts/pendientes/2026-11-29-core-capacidades-cliente.md` fusionado en
`origin/main` (`GET /api/clients` trae `modules`). Si falta alguno, detente y dilo.

OBJETIVO
Que operar el WhatsApp de cualquier cliente desde el dashboard sea rápido y con teclado:
la bandeja de conversaciones funciona como un gestor de tickets (lista densa + panel de
detalle + estado en la misma fila), y ningún módulo depende de un id de cliente escrito a mano.

CONTEXTO
- Diego, 2026-11-29: quiere en el dashboard la forma de trabajar de un gestor de tickets
  moderno, **manteniendo la marca ZEROAI** (decidido: funciones sí, look no). No se cambia
  la dirección visual aprobada: editorial premium, hairline cálido, slate `#2C3529`,
  pewter, champagne gold una vez por vista, primitivas de `components/ui.jsx`. Solo desktop.
  No nombrar productos externos como referencia en código, comentarios ni docs: describir
  el patrón por lo que hace.
- Norte desde 2026-11-27: el producto es el agente de WhatsApp plug-and-play. La bandeja
  es la pantalla que más se usa; empieza por ahí.
- Ya existe y se extiende (no se duplica): `components/CommandPalette.jsx` (Cmd/Ctrl+K),
  `components/WhatsAppWebInbox.jsx`, `ChatDetail.jsx`, `ConversationThread.jsx`,
  `AttentionCard.jsx`, `lib/whatsapp-attention.js`, `Sidebar.jsx`, `lib/roles.js`.

QUÉ CONSTRUIR (en este orden; cada punto se entrega funcionando antes del siguiente)
1. **Capacidades por cliente.** Reemplaza cada `'losetaschile'` de `frontend/src`
   (`grep -rn "'losetaschile'" frontend/src`, hoy 6 archivos de producto) por la lectura de
   `modules` de `/api/clients`. Los tests `*.test.js` que usan el id como dato de prueba
   pueden quedarse. Un cliente sin un módulo ve el estado vacío con el motivo.
2. **Bandeja = lista + panel.** Lista densa de conversaciones (una fila: contacto, último
   mensaje, estado, quién atiende, hace cuánto) y el detalle en un panel lateral sin salir
   de la lista. El estado de la conversación (los que ya existen en backend — atender,
   agente, humano, cerrada; léelos, no los inventes) se cambia desde la fila.
3. **Vistas guardadas.** Filtros predefinidos arriba de la lista ("Necesita humano",
   "Esperando cliente", "Hoy", "Todas"), con conteo. Guardar el último filtro en
   localStorage, nada en backend.
4. **Teclado.** `j`/`k` mover, `Enter` abrir, `Esc` cerrar panel, `e` cambiar estado,
   `/` buscar, `?` muestra la hoja de atajos. Los atajos no se disparan escribiendo en un input.
   Registrar las acciones también en el Cmd+K existente.
5. Si queda tiempo y Diego lo aprueba: el mismo patrón lista+panel en `Leads` — sin tocar
   `Pipeline.jsx` (rama de finanzas con trabajo sin fusionar).

ALCANCE
Puedes tocar: `frontend/`. NO tocar: `api.py`, `zero/`, `prompts/*.md`, `web/`,
`Pipeline.jsx` (salvo reemplazar su `'losetaschile'` por `modules`, una línea).
Si la bandeja necesita un dato que el backend no da, NO lo inventes: repórtalo para CORE.

CONSTRAINTS
Operación real (sin mock en el producto; vacío + motivo). Presentación separada de los
datos: el frontend no decide reglas. **Cero dependencias npm nuevas** (atajos y panel con
React puro). Cero gasto. Antes de enviar algo a un cliente real desde la bandeja, la UI ya
debe mostrar el chat completo — no agregues envíos nuevos en este pedido. `git status` antes de editar.

ACEPTACIÓN
- `python3 -m unittest discover -s tests -t .` en verde; `cd frontend && npm run build`
  sin errores; tests de frontend en verde, con test nuevo para el manejo de atajos
  (no se disparan dentro de inputs) y para la lectura de `modules`.
- `grep -rn "'losetaschile'" frontend/src --include=*.jsx --include=*.js | grep -v test`
  devuelve vacío.
- Capturas en `docs/auditoria/capturas/2026-11-29/`: bandeja de PoolEdge con panel
  abierto, un cliente de prueba sin `whatsapp_inbox` (estado vacío con motivo), la hoja de
  atajos. Diego recorre la bandeja solo con teclado.

REPORTE (al cerrar: comenta el PR en el issue ZER-10 con `orca-ide linear comment add`)
Qué cambió por pantalla, capturas, lo pendiente, decisiones que necesita Diego, y hallazgos
de otras secciones (repórtalos, no los arregles).
