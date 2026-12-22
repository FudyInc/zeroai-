#!/usr/bin/env bash
# Instala ZERO en un servidor Ubuntu 24.04: un VPS común (amd64, recomendado) o ARM (arm64).
# Correr como root; se puede volver a correr las veces que haga falta (idempotente):
#
#   sudo bash install.sh
#
# Variables (todas opcionales):
#   ZERO_REPO_URL     repo a clonar        (def: git@github.com:FudyInc/zeroai-.git)
#   ZERO_REPO_BRANCH  rama a desplegar     (def: main)
#   ZERO_DOMINIO      dominio de Caddy     (def: <ip publica>.sslip.io, o el ya configurado)
#
# Que NO hace: no escribe el .env (se copia a mano), no configura rclone, no toca el
# firewall. Sin /srv/zero/zeroai/.env deja todo instalado pero NO arranca el backend
# ni los timers: nada puede enviar mensajes hasta que el .env exista.
set -euo pipefail

ZERO_REPO_URL="${ZERO_REPO_URL:-git@github.com:FudyInc/zeroai-.git}"
ZERO_REPO_BRANCH="${ZERO_REPO_BRANCH:-main}"
NODE_MAJOR=20

ZERO_HOME=/srv/zero
REPO="$ZERO_HOME/zeroai"
VENV="$ZERO_HOME/venv"
WWW=/var/www/zero
CADDY_ENV=/etc/caddy/zero.env
UNITS_DIR="$REPO/deploy/servidor/units"

if [ "${EUID:-$(id -u)}" -ne 0 ]; then
  echo "Corre este script como root: sudo bash install.sh" >&2
  exit 1
fi

como_zero() { runuser -u zero -- env HOME="$ZERO_HOME" "$@"; }

export DEBIAN_FRONTEND=noninteractive

echo "==> Paquetes base..."
apt-get update -qq
apt-get install -y -qq git curl ca-certificates gnupg rsync openssl \
  python3 python3-venv python3-pip fonts-liberation caddy rclone

echo "==> Usuario de sistema zero (home $ZERO_HOME)..."
if ! id zero >/dev/null 2>&1; then
  useradd --system --create-home --home-dir "$ZERO_HOME" --shell /bin/bash zero
fi
chmod 750 "$ZERO_HOME"
mkdir -p "$ZERO_HOME/respaldos"
chown zero:zero "$ZERO_HOME/respaldos"

echo "==> Node $NODE_MAJOR..."
if ! command -v node >/dev/null 2>&1 || [ "$(node -p 'process.versions.node.split(".")[0]')" != "$NODE_MAJOR" ]; then
  curl -fsSL "https://deb.nodesource.com/setup_${NODE_MAJOR}.x" | bash -
  apt-get install -y -qq nodejs
fi
echo "    node $(node -v)"

# Navegador del puente de WhatsApp: Google Chrome del repositorio oficial, el mismo que en el
# PC (con el Chromium de puppeteer no se enviaba el video de colores). Hay .deb para amd64 y
# arm64. No sirve el `chromium-browser` de Ubuntu: es un snap y AppArmor no lo deja correr con
# un usuario de sistema.
ARQ="$(dpkg --print-architecture)"
case "$ARQ" in
  amd64|arm64) ;;
  *) echo "Arquitectura no soportada: $ARQ (se esperaba amd64 o arm64)" >&2; exit 1 ;;
esac
NAVEGADOR=/usr/bin/google-chrome-stable
echo "==> Google Chrome ($ARQ)..."
if [ ! -x "$NAVEGADOR" ]; then
  install -d -m 755 /etc/apt/keyrings
  curl -fsSL https://dl.google.com/linux/linux_signing_key.pub \
    | gpg --dearmor --yes -o /etc/apt/keyrings/google-chrome.gpg
  chmod 644 /etc/apt/keyrings/google-chrome.gpg
  echo "deb [arch=$ARQ signed-by=/etc/apt/keyrings/google-chrome.gpg] https://dl.google.com/linux/chrome/deb/ stable main" \
    > /etc/apt/sources.list.d/google-chrome.list
  apt-get update -qq
  apt-get install -y -qq google-chrome-stable
fi
echo "    $("$NAVEGADOR" --version)"

echo "==> Clave de despliegue para el repo..."
if [[ "$ZERO_REPO_URL" == git@* || "$ZERO_REPO_URL" == ssh://* ]]; then
  if [ ! -f "$ZERO_HOME/.ssh/id_ed25519" ]; then
    como_zero mkdir -p "$ZERO_HOME/.ssh"
    como_zero chmod 700 "$ZERO_HOME/.ssh"
    como_zero ssh-keygen -q -t ed25519 -N "" -C "zero@servidor" -f "$ZERO_HOME/.ssh/id_ed25519"
  fi
  if ! como_zero grep -qs github.com "$ZERO_HOME/.ssh/known_hosts"; then
    ssh-keyscan -t ed25519 github.com 2>/dev/null | como_zero tee -a "$ZERO_HOME/.ssh/known_hosts" >/dev/null
  fi
fi

echo "==> Repo en $REPO (rama $ZERO_REPO_BRANCH)..."
if [ ! -d "$REPO/.git" ]; then
  if ! como_zero git clone --branch "$ZERO_REPO_BRANCH" "$ZERO_REPO_URL" "$REPO"; then
    echo "" >&2
    echo "No pude clonar $ZERO_REPO_URL." >&2
    if [ -f "$ZERO_HOME/.ssh/id_ed25519.pub" ]; then
      echo "Agrega esta clave como Deploy key (solo lectura) en GitHub > Settings > Deploy keys" >&2
      echo "del repo, y vuelve a correr este script:" >&2
      echo "" >&2
      cat "$ZERO_HOME/.ssh/id_ed25519.pub" >&2
    fi
    exit 1
  fi
else
  como_zero git -C "$REPO" fetch origin "$ZERO_REPO_BRANCH"
  como_zero git -C "$REPO" checkout "$ZERO_REPO_BRANCH"
  # ff-only: si hay cambios locales que lo impidan, falla en vez de pisarlos.
  como_zero git -C "$REPO" merge --ff-only "origin/$ZERO_REPO_BRANCH"
fi

echo "==> Python: venv en $VENV..."
if [ ! -x "$VENV/bin/python" ]; then
  como_zero python3 -m venv "$VENV"
fi
como_zero "$VENV/bin/pip" install -q --upgrade pip
como_zero "$VENV/bin/pip" install -q -r "$REPO/requirements.txt"

# Puppeteer intenta bajar su propio Chrome: no hace falta, el puente usa el navegador del
# sistema via WHATSAPP_WEB_CHROME (index.js).
echo "==> Puente de WhatsApp: npm ci..."
como_zero env PUPPETEER_SKIP_DOWNLOAD=1 PUPPETEER_SKIP_CHROMIUM_DOWNLOAD=1 \
  npm --prefix "$REPO/whatsapp-web-bridge" ci --omit=dev

echo "==> Dashboard: npm ci + build..."
como_zero npm --prefix "$REPO/frontend" ci
como_zero npm --prefix "$REPO/frontend" run build
mkdir -p "$WWW"
rsync -a --delete "$REPO/frontend/dist/" "$WWW/"
chmod -R a+rX "$WWW"

echo "==> Caddy..."
if [ -f "$CADDY_ENV" ] && [ -z "${ZERO_DOMINIO:-}" ]; then
  ZERO_DOMINIO="$(sed -n 's/^ZERO_DOMINIO=//p' "$CADDY_ENV")"
fi
if [ -z "${ZERO_DOMINIO:-}" ]; then
  IP="$(curl -fsS --max-time 10 https://api.ipify.org || true)"
  if [ -z "$IP" ]; then
    echo "No pude averiguar la IP publica. Corre: ZERO_DOMINIO=<dominio> sudo -E bash install.sh" >&2
    exit 1
  fi
  ZERO_DOMINIO="${IP//./-}.sslip.io"
fi
echo "ZERO_DOMINIO=$ZERO_DOMINIO" > "$CADDY_ENV"
chmod 644 "$CADDY_ENV"
install -m 644 "$REPO/deploy/servidor/Caddyfile" /etc/caddy/Caddyfile
mkdir -p /etc/systemd/system/caddy.service.d
printf '[Service]\nEnvironmentFile=%s\n' "$CADDY_ENV" > /etc/systemd/system/caddy.service.d/zero.conf

echo "==> Units systemd..."
for f in "$UNITS_DIR"/*.service "$UNITS_DIR"/*.timer; do
  install -m 644 "$f" /etc/systemd/system/
done
systemctl daemon-reload
systemctl enable --now caddy
systemctl reload-or-restart caddy

if [ ! -f "$REPO/.env" ]; then
  cat <<EOF

================================================================================
Instalado, pero NO arrancado: falta $REPO/.env
================================================================================
Desde tu PC (el .env tiene claves: solo por scp, nunca por chat ni git):

  scp ~/zeroai/.env <usuario>@<ip-del-servidor>:/tmp/zero.env
  sudo install -o zero -g zero -m 600 /tmp/zero.env $REPO/.env && rm /tmp/zero.env

Antes de arrancar, revisa en ese .env las variables propias del servidor
(lista completa en deploy/servidor/README.md): WHATSAPP_WEB_CHROME=$NAVEGADOR,
RESPALDO_DESTINO, WHATSAPP_WEBHOOK_URL, y que exista users.json (login) en $REPO.

Luego vuelve a correr:  sudo bash install.sh
Dominio configurado: $ZERO_DOMINIO
EOF
  exit 0
fi

# Sin un navegador válido el puente no conecta: mejor detenerse aquí que dejar el agente mudo.
CHROME_ENV="$(sed -n 's/^WHATSAPP_WEB_CHROME=//p' "$REPO/.env" | tail -1 | tr -d "\"'")"
if [ -n "$CHROME_ENV" ] && [ ! -x "$CHROME_ENV" ]; then
  echo "WHATSAPP_WEB_CHROME=$CHROME_ENV no existe en este servidor. En el .env pon: WHATSAPP_WEB_CHROME=$NAVEGADOR" >&2
  exit 1
fi

chown zero:zero "$REPO/.env"
chmod 600 "$REPO/.env"

echo "==> Revisando el .env..."
for v in WHATSAPP_WEB_CHROME RESPALDO_DESTINO WHATSAPP_WEBHOOK_URL; do
  grep -q "^$v=." "$REPO/.env" || echo "    AVISO: $v no esta definido en el .env (ver README)."
done
if [ ! -s "$REPO/users.json" ]; then
  echo "    AVISO: no hay users.json: sin login configurado la API queda ABIERTA a internet."
fi

echo "==> Arrancando backend y timers..."
systemctl enable --now zero-backend.service
for t in zero-salud zero-instagram zero-sheets-sync zero-respaldo; do
  systemctl enable --now "$t.timer"
done
if grep -q "^POOLEDGE_SHEET_ID=." "$REPO/.env"; then
  systemctl enable --now pooledge-excel-sync.timer
else
  echo "    pooledge-excel-sync.timer NO activado: define POOLEDGE_SHEET_ID en el .env."
fi
systemctl restart zero-backend.service

echo ""
echo "Listo. Verifica:"
echo "  curl -s http://127.0.0.1:8800/api/health"
echo "  curl -s https://$ZERO_DOMINIO/api/health"
