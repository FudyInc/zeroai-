# Plan de migración: ZeroAI fuera del PC — 2026-12-02

**Por qué.** Hoy todo ZERO (backend, puente de WhatsApp, dashboard, túnel, timers) corre en
WSL dentro del PC de Diego. Un corte de luz, una actualización de Windows o un juego pesado
apaga el agente de todos los clientes. Para cobrar un plan de $200.000 eso no es aceptable.
Supabase no es el problema de fondo: el sistema ya opera sin él desde el 25-11 (estado y CRM
locales, login local), y el egress que agotó la cuota se corrigió en el PR #39 (~3 MB/día).

**Decisión de Diego (02-12):** preparar la migración; mientras tanto se sigue en el PC y se
carga crédito de Claude API para que el agente vuelva a responder.

## Lo medido hoy (02-12, comandos en la sesión)
| Pieza | RAM | Disco |
|---|---|---|
| Backend `uvicorn api:app` | ~100–400 MB | repo ~3,3 GB (2,9 GB son la sesión de WhatsApp) |
| Puente WhatsApp (node + Chromium) | ~600–900 MB **por número** | `whatsapp-web-bridge/.session` 2,9 GB |
| Dashboard (hoy `vite dev`) | ~125 MB → 0 en el servidor (estático) | 164 MB node_modules (solo para compilar) |
| Datos | — | state.json 424 KB · crm 64 KB · sqlite eventos 1,4 MB |
CPU: casi en reposo. **Total producción con PoolEdge: ~1,5 GB; +~0,8 GB por cada cliente con número propio.**

## Destino recomendado
**Oracle Cloud "Always Free" — VM Ampere A1 (ARM): 4 OCPU, 24 GB RAM, 200 GB disco, $0 de por vida.**
Alcanza para PoolEdge + ~20 clientes con número propio. Requiere tarjeta para verificar (no cobra);
a veces no hay cupo ARM en la región: reintentar o elegir otra región (Santiago/São Paulo).
Plan B si Oracle no da cupo: Hetzner CAX11 (ARM, 4 GB, ~€4/mes) — cabe PoolEdge + 2–3 clientes.

## Lo que depende de Windows y hay que adaptar
| Hoy | En el servidor |
|---|---|
| Sync ventas→Excel escribe `C:\Users\WinterOS\Desktop\PEDIDOS POOLEDGE Y VENTAS.xlsx` (`deploy/pooledge-excel-sync.service`) | El libro vive en el servidor y se sincroniza a OneDrive/Drive con `rclone` (o se mueve a Google Sheets, que ya existe `zero-sheets-sync`). **Decisión de Diego.** |
| Respaldo diario a `/mnt/c/.../OneDrive/ZeroAI-respaldos` (`.env` RESPALDO_DESTINO) | `rclone` a OneDrive/Drive (cifrado igual que hoy) |
| `.runtime/pooledge-billing.json` → archivo de Windows (no existe) | Se elimina el enlace; la tarjeta de saldo usa el consumo local (PR #48) |
| Túnel `ngrok` (dominio gratis) para webhooks y dashboard | IP pública + Caddy con HTTPS automático. Dominio propio cuando exista (zeroai.cl no está registrado); mientras, `<ip>.sslip.io` |
| Tailscale para entrar desde el celular | Se instala igual en el servidor |
| Puppeteer trae Chromium x86 | En ARM: Chromium del sistema y `WHATSAPP_WEB_CHROME=/usr/bin/chromium` (ya soportado en `index.js:107`) |

## Pasos
**Fase 0 — antes (PC, sin cortar nada)**
1. Diego carga crédito en console.anthropic.com y anota el saldo en la tarjeta del dashboard. ✅ el agente vuelve.
2. Diego crea la cuenta de Oracle Cloud y la VM (Ubuntu 24.04 ARM, 4 OCPU / 24 GB). Agente: guía paso a paso.
3. Agente: `deploy/servidor/` en el repo con `install.sh` idempotente (usuario `zero`, python3, node 20, chromium, caddy, rclone, units systemd sin rutas `/mnt/c`), Caddyfile, y unidades sin dependencias de Windows. PR con tests de que ninguna unidad referencia `/mnt/c` ni `/home/diego`.

**Fase 1 — ensayo en el servidor (PC sigue en producción)**
4. Clonar el repo, `.env` por canal seguro (scp), `install.sh`, backend + dashboard compilado arriba con un **estado de prueba** (no el real).
5. Suite completa y `revisar-salud.py` en el servidor. Puente WhatsApp con un número de prueba (no el de PoolEdge).

**Fase 2 — corte (ventana corta, fuera de horario hábil de PoolEdge)**
6. Detener en el PC: backend, puente, timers (para que no escriban). Respaldo manual.
7. Copiar `state.json`, `crm*.json`, `whatsapp-web-events.sqlite3`, `.runtime/`, y la sesión del puente (`.session`, para no re-escanear QR; si falla, re-escanear con el teléfono de PoolEdge).
8. Arrancar en el servidor; apuntar webhooks (Meta/Instagram) a la URL nueva; verificar `/api/health`, `/chats` del puente, un mensaje de prueba real (con OK de Diego, leyendo el chat antes).
9. Dejar el PC apagado para ZERO 48 h como respaldo frío (no borrar nada).

**Fase 3 — después**
10. Supabase: cuando vuelva la cuota, reconciliar (`scripts/reconciliar_estado.py`) o dejarlo apagado; el servidor no lo necesita.
11. Monitoreo externo gratis (p. ej. UptimeRobot a `/api/health`) que avise si el servidor cae.

## Riesgos
- Chromium en ARM con whatsapp-web.js: probarlo en la fase 1 antes de cortar.
- Copiar la sesión de WhatsApp entre máquinas a veces obliga a re-escanear el QR (necesita el teléfono de PoolEdge en la ventana de corte).
- Baneo de número (whatsapp-web.js no es oficial): no cambia con la migración; mitigar con número dedicado por cliente y WABA cuando Meta apruebe.

## Decisiones pendientes de Diego
1. ¿Oracle (gratis) o Hetzner (~€4/mes)?
2. Planilla de ventas de PoolEdge: ¿OneDrive vía rclone o Google Sheets?
3. Ventana de corte (día/hora sin clientes de PoolEdge escribiendo).
