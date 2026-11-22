# Auditoría del dashboard del operador — 2026-11-22

Pedido: `prompts/pendientes/2026-11-22-dashboard-1-auditoria-y-renovacion.md` (sección DASHBOARD).
Rama: `feat/dashboard-renovacion` desde `origin/main`. El WIP anterior quedó en
`dashboard-wip-2026-11-09` (commit `d375d6a`).

## Cómo se midió

- Una instancia aislada, para no escribir en producción ni en Supabase:
  - Backend `uvicorn api:app --port 8801`, ejecutado desde una carpeta temporal con
    **copia** de `crm.json`, `state.json`, `tareas.json` y la telemetría de `/home/diego/zeroai`.
    No tiene `.env`, así que corre sin Supabase, sin motor LLM y con la autenticación apagada.
  - Frontend `vite --port 5174` con `VITE_PROXY_TARGET=http://localhost:8801`.
- Recorrido con Playwright (Chromium 1248) a **1440×900**: las 19 rutas de `App.jsx` con
  admin, y con cro/cto/cco/operador las rutas que su menú muestra. El rol se simula
  respondiendo `/api/auth/status` desde el navegador. La barrera real (403) es del
  backend y no se prueba aquí.
- Por cada ruta se registran: la ruta final (si hubo redirección), los errores de página,
  las respuestas `/api/*` con código ≥ 400 y el número de elementos con clases o color
  dorado (vía DOM y estilos computados).
- **Límite:** las 503 de `/api/config` y `/api/forecast`, y el 409 de
  `/api/whatsapp/web/status`, son propias del entorno aislado (sin motor ni integraciones).
  No se cuentan como hallazgo. Sí sirvieron para ver cómo responde cada pantalla cuando
  su fuente falla.

Capturas: `capturas/2026-11-22/<ruta>-antes.jpg` y `<ruta>-despues.jpg` (página completa).

## Navegación por rol (medida)

| Rol | Entradas del menú |
|---|---|
| admin | 18. **Llamadas no aparece** aunque la ruta existe. |
| cro | Dashboard, Pipeline, Por aprobar, Forecast, Vender, Campañas, Clientes, Finanzas, Preferencias |
| cto | Dashboard, Leads, Pipeline, Por aprobar, Forecast, Preferencias |
| cco | Dashboard, Pipeline, Por aprobar, Vender, Campañas, WhatsApp, Preferencias |
| operador | Leads, Pipeline, Agentes (aterriza en /pipeline) |

Coincide con `lib/roles.js PAGE_ROLES`. Ningún rol cae en una ruta que no puede ver.

## Hallazgos

| # | Ruta | Hallazgo | Sev. | Evidencia | Estado |
|---|---|---|---|---|---|
| 1 | /agentes | Si falla `/api/config` (u otra fuente de estado), los canales salían como «Configurar» y el hero como «Canales conectados **0 de 4**»: un dato supuesto presentado como real. El aviso rojo lo reconocía («puede no ser cierto»), pero el número igual se mostraba. | P0 | `agentes-antes.jpg`; `503 GET /api/config` | **Arreglado** (b131d6e, f38d917): un canal cuyo dato no se pudo leer queda «Sin estado», el hero muestra «—» con el motivo, y el aviso aparece solo en ese caso y reintenta las consultas que fallaron. En `agentes-despues.jpg` falla `/api/config`, pero ningún canal depende de ella (el proveedor de WhatsApp no es `web`), así que el «0 de 4» es dato leído de `/integrations`. |
| 2 | /equipo | Sin Supabase configurado, el hero decía «Miembros registrados **0**» junto al aviso «falta conectar Supabase». | P0 | `equipo-antes.jpg` | **Arreglado** (b131d6e): «—». `equipo-despues.jpg` |
| 3 | /clientes, /finanzas | El MRR ($600.000) suma `acme` (el cliente demo, según CLAUDE.md) y `auditoria`, a $200.000 cada uno. Si producción tiene la misma cartera, Finanzas muestra ingresos que no existen. | P0 (backend) | `clientes-antes.jpg`, `finanzas-antes.jpg`; `GET /api/clients` → `["acme","auditoria","losetaschile"]` sobre la copia del `state.json` de producción | **Reportado a CORE.** No se parchea en el frontend: decidir qué cliente cuenta como ingreso es regla de negocio. |
| 4 | /pipeline (operador, y admin en modo sin auth) | Con la autenticación apagada, `GET /api/pooledge/excel-review` responde 401 («no autorizado»), `lib/api.js` lo toma como sesión vencida y manda al login. En producción (auth activa) no ocurre. | P2 (backend, solo dev) | `api.py` ~l.768 `if not request.state.auth: 401`; la captura del Pipeline con admin salió como login | **Reportado a CORE.** |
| 5 | todas | El dorado se repetía en cada vista: el eyebrow del hero (champagne), **cada** eyebrow de sección «01 / …» (gold-deep) y el halo animado del botón global «Buscar leads». La dirección pide dorado una sola vez por vista. | P1 | `gold.cjs`: en / había 4 eyebrows de sección dorados más el halo | **Arreglado:** eyebrows de sección en pewter (como la primitiva `Eyebrow`); se quitó el `<Glow>` del botón global. El eyebrow del hero queda como único acento. |
| 6 | todas | Los h2 de `WorkspaceSectionHeading` usaban zinc-900 y no el slate de marca, a diferencia de `SectionTitle`. | P1 | `components/workspace.css` | **Arreglado:** `var(--color-brand)` |
| 7 | / | «Salud del embudo»: el «100%» y su barra iban en dorado, un segundo acento. | P1 | `dashboard-antes.jpg` | **Arreglado:** slate |
| 8 | /clientes | Los precios de cada tarjeta iban en dorado (3 acentos). | P1 | `clientes-antes.jpg` | **Arreglado:** slate. El enlace «Ver dashboard» sigue en gold-deep, que es el uso documentado del token para enlaces. |
| 9 | /whatsapp | El título del hero «WhatsApp **de Pooledge**» tenía el nombre en dorado, además del eyebrow. | P1 | `whatsapp-antes.jpg` | **Arreglado:** color heredado |
| 10 | /llamadas | La ruta existe (solo admin) pero no está en el menú; solo se llega desde la tarjeta Llamadas de /agentes. | P1 | nav admin medido (18 entradas) | **Pendiente de Diego**: Vapi es de pago y está pospuesto. Ver la propuesta de navegación. |
| 11 | /, /avances, /ciclo | Páginas que se cruzan. Dashboard (embudo del cliente) y Vender (correo) no se pisan. **Avances** (pedidos y decisiones) y **Ciclo** (cola autónoma más auditoría diaria) son dos registros internos del trabajo de la agencia. **Funciones** (código programado) y **Ciclo** comparten la idea de «lo que corre solo». **Aprobar** recibe lo que redactan Ciclo y Funciones. | P1 | lectura de páginas y capturas | **Pendiente de Diego**: fusionar requiere su confirmación |
| 12 | todo `frontend/` | `'losetaschile'` escrito a mano en 6 archivos (App, PricingCard, WhatsAppAttentionWatcher, lib/whatsapp-attention, Pipeline, Whatsapp). Un cliente nuevo no tendrá la bandeja de WhatsApp, el cotizador ni el panel de Excel aunque los contrate. | P1 (onboarding) | `grep -rn "'losetaschile'" frontend/src` | **Reportado a CORE.** Las capacidades del cliente deberían venir del backend. Pipeline.jsx no se reestructura (rama de finanzas). |
| 13 | /arquitectura | Doble cabecera: el hero de página y debajo la cabecera propia de `ArchitectureBrain` («Inteligencia que trabaja en equipo»). | P2 | `arquitectura-antes.jpg` | Pendiente |
| 14 | /avances | 58 entradas en una sola página de ~20.000 px, sin paginar. | P2 | `avances-antes.jpg` (1440×20223) | Pendiente |
| 15 | /ciclo, /aprobar, /preferencias, /llamadas | El contenido ocupa ~la mitad del ancho a 1440 px y deja la columna derecha vacía. | P2 | capturas | Pendiente |
| 16 | /forecast, /config | Ante un 503 del motor muestran «No se pudo cargar» con el motivo literal del backend. Cumple el principio 1. | — | `forecast-antes.jpg` | OK |
| 17 | /whatsapp | Las fotos de productos salían negras en la captura «antes». Es carga diferida (`loading="lazy"`) en la captura de página completa, no un defecto: los 13 archivos existen en `public/catalog/losetaschile/`. | — | comprobación de archivos | OK |

## WIP anterior (rama `dashboard-wip-2026-11-09`)

- `App.jsx`: volvía a `clients[0]` y quitaba la preferencia por `losetaschile`. Es una regresión frente a main, **no vale**.
- `vercel.json`: apuntaba el proxy a Render, que está aparcado. **No vale.**
- `Pipeline.jsx`: tiene mejoras de accesibilidad que **sí valen**: un botón real para abrir el detalle, columnas como `h3`, `aria-label`s, el score con punto de color en vez de número coloreado, y `StageSelect` también en modo compacto. Pero se escribió sobre una base que **borra `PoolEdgeExcelReview`** y el gate por rol. **No se aplicó**: `Pipeline.jsx` también lo toca la rama de finanzas. Conviene portarlo a mano cuando esa rama aterrice.
- `Leads.jsx`, `lib/leadIdentity.js`, `Segmented.jsx` y `ui.jsx` ya son idénticos a main.

## Propuesta de navegación (para decidir)

Agrupada por tarea. No mueve permisos (`PAGE_ROLES` queda igual) ni fusiona páginas.

```
Operación   Dashboard · Por aprobar · Forecast
Ventas      Leads · Pipeline · Vender · Campañas
Clientes    Clientes · [Onboarding] · WhatsApp · Agentes · Finanzas
Sistema     Ciclo · Avances · Funciones · Arquitectura · Equipo · Configuración · Preferencias
```

Decisiones que necesita Diego:
1. ¿Se aprueba el agrupamiento? Es solo cambiar `SECTIONS` en `Sidebar.jsx`.
2. Llamadas: ¿se suma al menú en Clientes/Agentes o sigue oculta mientras Vapi esté pospuesto?
3. ¿Fusionar **Avances + Ciclo** en una sola página «Trabajo» con pestañas (Pedidos · Autónomo · Auditoría)?
4. ¿**Funciones** sigue como página aparte o pasa a ser una pestaña de Ciclo?

## Verificación (2026-11-22)

- `python3 -m unittest discover -s tests -t .`: 1912 tests, OK.
- `npm run build`: sin errores. El único warning (chunk > 500 kB) también aparece en `origin/main`.
- `npm test` (frontend): 44 pass, 0 fail.
- Recorrido «después»: 0 errores de página en las rutas de los 5 roles, misma navegación por rol.
  El operador ahora entra; en el «antes», el 401 del hallazgo 4 lo mandaba al login.
- Revisor: sin bloqueantes. Sus dos hallazgos importantes en Agentes (falla de Instagram no
  reflejada en el contador; aviso que solo miraba `/api/config`) quedaron corregidos.
