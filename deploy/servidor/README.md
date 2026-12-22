# ZERO en un servidor (Ubuntu 24.04)

Sirve un VPS común (**amd64**) de 8 GB o uno ARM (Oracle Always Free). En los dos corre
Google Chrome, igual que en el PC.

Plan: `zero-prompts/prompts/pendientes/2026-12-02-plan-migracion-servidor.md`.
Todo lo de esta carpeta es **para el servidor**; las units de `deploy/` (raíz) siguen
sirviendo al PC y no se tocan.

Lo que queda instalado:

| Pieza | Dónde |
|---|---|
| Usuario de sistema `zero` | home `/srv/zero` |
| Repo | `/srv/zero/zeroai` (rama `ZERO_REPO_BRANCH`) |
| Python | venv `/srv/zero/venv` (fastapi, uvicorn, cryptography, anthropic) |
| Navegador del puente | Google Chrome, del repositorio oficial de Google |
| Node 20 + puente WhatsApp | `whatsapp-web-bridge/node_modules` (sin descargar el Chrome de puppeteer) |
| Dashboard compilado | `/var/www/zero`, servido por Caddy |
| Caddy | HTTPS automático; `/api/*` -> `127.0.0.1:8800`; el puente `:8810` **nunca** se expone |
| Respaldos | `/srv/zero/respaldos` + subida con rclone |

## Pasos para Diego, en orden

### 1. Crear el servidor
**VPS común (recomendado):** Ubuntu 24.04, 8 GB de RAM, 100 GB de disco, IP pública y tu clave SSH.

**Oracle (alternativa gratis):** Instancia Ampere A1 (`VM.Standard.A1.Flex`), imagen **Ubuntu 24.04 (aarch64)**, 4 OCPU / 24 GB,
IP pública, tu clave SSH. Si dice "Out of capacity", reintenta más tarde o cambia de
región/dominio de disponibilidad.

### 2. Abrir 80 y 443
En un VPS común basta con permitirlos en el firewall del proveedor, si tiene. En Oracle son dos lugares:

**a) Oracle:** Networking > VCN > Security Lists > la de la subred > Add Ingress Rules:
origen `0.0.0.0/0`, TCP, puerto destino `80`; otra igual con `443`. El 22 ya viene.

**b) Ubuntu (iptables):** las imágenes de Oracle traen reglas que rechazan todo salvo SSH,
y aunque la Security List esté abierta, 80/443 no llegan. En la VM:

```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

(Si `netfilter-persistent` no existe: `sudo apt-get install -y iptables-persistent`.
Comprueba la posición con `sudo iptables -L INPUT -n --line-numbers`: las reglas nuevas
deben quedar **antes** de la regla `REJECT`.)

### 3. Dominio
Sin dominio, `install.sh` usa `<ip-con-guiones>.sslip.io` (p.ej. `130-61-1-2.sslip.io`,
resuelve a esa IP y Caddy le saca certificado). Con dominio propio: apunta un registro `A`
a la IP y corre el instalador con `ZERO_DOMINIO=app.midominio.cl sudo -E bash install.sh`.

### 4. Primera corrida del instalador
Copia `install.sh` al servidor (o clona el repo con tu usuario) y corre:

```bash
sudo ZERO_REPO_BRANCH=main bash install.sh
```

Mientras esta carpeta no esté en `main`, usa la rama donde viva (`ZERO_REPO_BRANCH=...`).
Si el repo es privado, la primera corrida genera una clave SSH para `zero`, la imprime y
termina: agrégala en GitHub (repo > Settings > Deploy keys, solo lectura) y vuelve a correr.
Sin `.env` instala todo pero **no arranca el backend ni los timers**.

### 5. Copiar el `.env` y los archivos de estado de prueba
```bash
scp ~/zeroai/.env <usuario>@<ip>:/tmp/zero.env
ssh <usuario>@<ip> 'sudo install -o zero -g zero -m 600 /tmp/zero.env /srv/zero/zeroai/.env && rm /tmp/zero.env'
```
En el `.env` del servidor ajusta (el del PC trae rutas de Windows/WSL):

| Variable | Valor en el servidor |
|---|---|
| `WHATSAPP_WEB_CHROME` | `/usr/bin/google-chrome-stable` |
| `WHATSAPP_WEBHOOK_URL` | `https://<dominio>/api/webhooks/whatsapp` (lo usa `revisar-salud`) |
| `RESPALDO_DESTINO` | `/srv/zero/respaldos` |
| `RESPALDO_CLAVE_ARCHIVO` | `/srv/zero/.config/zero-respaldo/clave` (mismo contenido que la del PC) |
| `RESPALDO_RCLONE_REMOTO` | p.ej. `onedrive:ZeroAI-respaldos` (vacío = no sube) |
| `POOLEDGE_SHEET_ID` | ID de la planilla de PoolEdge en Google Sheets (vacío = el timer no se activa) |
| `GOOGLE_SHEETS_KEY_PATH` | ruta de la llave de la cuenta de servicio en el servidor (copiarla por scp, permisos 600) |
| `SUPABASE_URL`, `SUPABASE_KEY` | **vacías durante el ensayo**: con ellas el servidor escribe sobre los datos reales. Se ponen en el corte |
| `STATE_PATH` y similares | relativos o bajo `/srv/zero/zeroai`; nada con `/mnt/c` ni `/home/diego` |

Sin `users.json` (o `SUPABASE_JWT_SECRET`) el login queda **desactivado** y la API abierta
a internet: copia `users.json` antes de arrancar. En la Fase 1 usa un estado de prueba,
no el real.

Clave del respaldo (misma que en el PC, o los respaldos viejos no se podrán abrir):
```bash
sudo -u zero mkdir -p /srv/zero/.config/zero-respaldo
# copia el contenido de ~/.config/zero-respaldo/clave del PC a ese archivo
sudo chmod 600 /srv/zero/.config/zero-respaldo/clave && sudo chown zero: /srv/zero/.config/zero-respaldo/clave
```

### 6. Segunda corrida (ya con `.env`)
```bash
sudo bash install.sh
```
Arranca `zero-backend` y los timers `zero-salud`, `zero-instagram`, `zero-sheets-sync`,
`zero-respaldo` y, si `POOLEDGE_SHEET_ID` está definido, `pooledge-excel-sync`.

### 7. rclone (manual: las credenciales no van en el repo)
```bash
sudo -u zero -H rclone config        # crea el remoto (p.ej. "onedrive" o "gdrive"); requiere abrir un enlace en tu PC
sudo -u zero -H rclone lsd onedrive: # comprobar
```
Pon el nombre en `RESPALDO_RCLONE_REMOTO` del `.env` y prueba:
`sudo systemctl start zero-respaldo.service && journalctl -u zero-respaldo -n 20 --no-pager`.

### 8. Verificar
```bash
curl -s http://127.0.0.1:8800/api/health
curl -s https://<dominio>/api/health
curl -sI https://<dominio>/ | head -1                       # dashboard: 200
curl -s -o /dev/null -w '%{http_code}\n' https://<dominio>/api/webhooks/whatsapp-web   # 404 (cerrado)
curl -s --max-time 5 http://<ip-publica>:8810/status        # debe fallar: puente cerrado
sudo -u zero /srv/zero/venv/bin/python /srv/zero/zeroai/scripts/revisar-salud.py
systemctl list-timers 'zero-*' 'pooledge-*' --no-pager
```
Puente de WhatsApp (con un número de prueba): `journalctl -u zero-backend -f`, QR desde el dashboard.

## Decisiones

- **Navegador:** Google Chrome del repositorio oficial, porque con el Chromium de puppeteer
  fallaba el video de colores (2026-12-19). Hay paquete para amd64 y arm64 (comprobado el
  2026-12-22). El `chromium-browser` de Ubuntu 24.04 es un snap y no arranca bien con un
  usuario de sistema. Probar texto, imagen y video con un número de prueba antes del corte.
- **Units que NO se instalan:**
  `zero-tunnel` (lo reemplaza Caddy; ngrok no se usa) ·
  `zero-supabase-keepalive` (el backend ya usa Supabase todo el día y lo mantiene activo) ·
  `zero-sync-workspaces`, `zero-estado`, `zero-dia` (proceso de desarrollo: operan sobre
  los worktrees `zero-*` y `scripts/dia.sh` tiene `/home/diego/zeroai` fijo; no existen
  en el servidor) · `zero-golden` (prueba el modelo local; con Claude como motor
  `revisar-salud` ya no la exige y gastaría tokens) · `zero-dashboard` (el dashboard va
  compilado tras Caddy).
- **`revisar-salud`:** en el PC exige `zero-tunnel` y un dashboard de usuario. La unit del
  servidor fija `ZERO_SALUD_SERVICIOS=zero-backend,caddy` y `ZERO_SALUD_DASHBOARD_USUARIO=0`
  (defaults en `zero/config.py`).
- **Rutas públicas en Caddy:** solo `/api/*` (login protege el dashboard; públicos por diseño:
  `/api/webhooks/whatsapp` de Meta, `/api/public/plans`, `/api/public/waitlist`, `/api/health`)
  y el estático. `/api/webhooks/whatsapp-web` (puente -> backend) responde 404 desde fuera.
  Instagram no usa webhook (se importa por polling con `zero-instagram.timer`).
  `/docs` y `/openapi.json` no se exponen.

## Fase 2: corte (checklist)

Ventana: **por definir** (fuera del horario hábil de PoolEdge). Planilla de ventas:
**Google Sheets** (Diego, 2026-12-22), ya comparada con el Excel antes del corte.

- [ ] Fase 1 completa: suite y `revisar-salud` en verde en el servidor, Chrome + puente probados con un número de prueba.
- [ ] Avisar la ventana; confirmar con Diego y leer el chat real antes de cualquier envío.
- [ ] PC: detener backend, puente y timers (para que no escriban): `zero-backend`, `zero-tunnel`, timers `zero-*` y `pooledge-excel-sync`.
- [ ] Poner `SUPABASE_URL` y `SUPABASE_KEY` en el `.env` del servidor (recién con el PC detenido).
- [ ] Copiar `~/.local/state/pooledge-excel/` (`hoja.sqlite3`, `source.json`) a `/srv/zero/.local/state/pooledge-excel/`.
- [ ] PC: respaldo manual (`python3 scripts/respaldo_diario.py`).
- [ ] Copiar al servidor (como `zero`): `state.json`, `crm*.json`, `users.json`, `whatsapp-web-events.sqlite3`, `.runtime/`, `whatsapp-web-bridge/.session*` (la sesión; si falla hay que re-escanear el QR con el teléfono de PoolEdge).
- [ ] Servidor: `sudo systemctl restart zero-backend`; revisar `/api/health` y `/chats` del puente.
- [ ] Apuntar los webhooks (Meta/Instagram) a `https://<dominio>/api/webhooks/whatsapp` y actualizar `WHATSAPP_WEBHOOK_URL`.
- [ ] Mensaje de prueba real (con OK de Diego).
- [ ] Dejar el PC apagado para ZERO 48 h como respaldo frío (no borrar nada).
- [ ] Monitoreo externo gratis (UptimeRobot a `https://<dominio>/api/health`).
