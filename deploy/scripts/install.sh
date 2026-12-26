#!/usr/bin/env bash
# Instalador de GCG Genesis desde GitHub para Debian/Ubuntu.
#
# Un comando en el servidor:
#   curl -fsSL https://raw.githubusercontent.com/redredtidxd/GCG-Genesis/main/deploy/scripts/install.sh | sudo bash
#
# Instala todo en PostgreSQL (sin SQLite), sin dominio ni HTTPS: la API sirve
# también la web compilada en http://IP_DEL_SERVIDOR:8090.
# Clona o actualiza el repositorio en /opt/genesis, crea el usuario genesis,
# la base de datos y el entorno /etc/genesis/genesis.env, instala Python/Node,
# compila el frontend, ejecuta las migraciones Alembic y activa los servicios
# systemd genesis-api y genesis-worker.
#
# Variables opcionales (tras sudo, por ejemplo:
#   curl -fsSL .../install.sh | sudo env GENESIS_PORT=8091 GENESIS_PUBLIC_HOST=192.168.1.50 bash):
#   GENESIS_PORT=8090          puerto HTTP público
#   GENESIS_DIR=/opt/genesis   carpeta de instalación (clon de GitHub)
#   GENESIS_REPO_URL=...       URL del repositorio
#   GENESIS_BRANCH=main        rama a desplegar
#   GENESIS_PUBLIC_HOST=...    IP o host que se muestra en el enlace
#   GENESIS_PUBLIC_URL=...     URL pública completa (por ejemplo http://10.0.0.5:8090)
#   GENESIS_DB_NAME=genesis    base de datos PostgreSQL
#   GENESIS_DB_USER=genesis    usuario PostgreSQL
set -euo pipefail

if [[ "${EUID}" -ne 0 ]]; then
  echo "Ejecuta este instalador como root (sudo)." >&2
  exit 1
fi
if ! command -v apt-get >/dev/null 2>&1; then
  echo "Este instalador usa apt y está pensado para Debian/Ubuntu." >&2
  exit 1
fi

export DEBIAN_FRONTEND=noninteractive
REPO_URL="${GENESIS_REPO_URL:-https://github.com/redredtidxd/GCG-Genesis.git}"
BRANCH="${GENESIS_BRANCH:-main}"
APP_DIR="${GENESIS_DIR:-/opt/genesis}"
PORT="${GENESIS_PORT:-8090}"
DATA_DIR="/var/lib/genesis"
ENV_DIR="/etc/genesis"
ENV_FILE="${ENV_DIR}/genesis.env"
SERVICE_USER="genesis"
DB_NAME="${GENESIS_DB_NAME:-genesis}"
DB_USER="${GENESIS_DB_USER:-genesis}"
DB_HOST="${GENESIS_DB_HOST:-127.0.0.1}"
DB_PORT="${GENESIS_DB_PORT:-5432}"

if ! [[ "${PORT}" =~ ^[0-9]+$ ]] || ((PORT < 1 || PORT > 65535)); then
  echo "GENESIS_PORT no es un puerto válido: ${PORT}" >&2
  exit 1
fi
if [[ ! "${APP_DIR}" =~ ^/[A-Za-z0-9._/-]+$ ]]; then
  echo "GENESIS_DIR debe ser una ruta absoluta sin espacios: ${APP_DIR}" >&2
  exit 1
fi
if [[ ! "${DB_NAME}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]] || [[ ! "${DB_USER}" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
  echo "GENESIS_DB_NAME y GENESIS_DB_USER solo pueden usar letras, números y guion bajo." >&2
  exit 1
fi

echo "[1/9] Instalando paquetes del sistema (Python, Git, PostgreSQL, Node 20)"
apt-get update
apt-get install -y --no-install-recommends \
  python3 python3-venv python3-pip git curl ca-certificates build-essential \
  rsync openssl postgresql postgresql-contrib postgresql-client

if ! command -v node >/dev/null 2>&1 || [[ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -lt 20 ]] || ! command -v npm >/dev/null 2>&1; then
  curl -fsSL https://deb.nodesource.com/setup_20.x -o /tmp/genesis-nodesource.sh
  bash /tmp/genesis-nodesource.sh
  apt-get install -y nodejs
  rm -f /tmp/genesis-nodesource.sh
fi

echo "[2/9] Obteniendo Genesis desde GitHub (${BRANCH})"
if [[ -d "${APP_DIR}/.git" ]]; then
  git -C "${APP_DIR}" fetch --prune origin
  git -C "${APP_DIR}" checkout -B "${BRANCH}" "origin/${BRANCH}"
  git -C "${APP_DIR}" reset --hard "origin/${BRANCH}"
elif [[ -e "${APP_DIR}" ]] && [[ -n "$(ls -A "${APP_DIR}" 2>/dev/null || true)" ]]; then
  echo "${APP_DIR} existe y no es un clon git de Genesis. Usa otra ruta con GENESIS_DIR." >&2
  exit 1
else
  git clone --branch "${BRANCH}" --single-branch "${REPO_URL}" "${APP_DIR}"
fi

echo "[3/9] Creando usuario, carpetas y base de datos PostgreSQL"
id -u "${SERVICE_USER}" >/dev/null 2>&1 || \
  useradd --system --home-dir "${DATA_DIR}" --shell /usr/sbin/nologin "${SERVICE_USER}"
install -d -o "${SERVICE_USER}" -g "${SERVICE_USER}" "${DATA_DIR}" "${DATA_DIR}/artifacts"
install -d -o "${SERVICE_USER}" -g "${SERVICE_USER}" /var/log/genesis
install -d -m 750 -o root -g "${SERVICE_USER}" "${ENV_DIR}"

systemctl enable --now postgresql

EXISTING_DB_URL=""
if [[ -f "${ENV_FILE}" ]]; then
  EXISTING_DB_URL="$(grep -E '^GENESIS_DATABASE_URL=' "${ENV_FILE}" | tail -n 1 | cut -d= -f2- || true)"
  if [[ "${EXISTING_DB_URL}" == sqlite* ]]; then
    echo "ERROR: ${ENV_FILE} usa SQLite. Genesis debe usar PostgreSQL en producción." >&2
    echo "Cambia GENESIS_DATABASE_URL a postgresql+psycopg://... y vuelve a ejecutar el instalador." >&2
    exit 1
  fi
fi

if [[ -n "${EXISTING_DB_URL}" ]]; then
  DB_PASSWORD="$(python3 -c 'import sys, urllib.parse; u = urllib.parse.urlsplit(sys.argv[1]); print(urllib.parse.unquote(u.password or ""))' "${EXISTING_DB_URL}")"
  if [[ -z "${DB_PASSWORD}" ]]; then
    echo "ERROR: no se pudo leer la contraseña de PostgreSQL de ${ENV_FILE}." >&2
    exit 1
  fi
else
  DB_PASSWORD="$(openssl rand -hex 24)"
fi
DB_PASSWORD_SQL="${DB_PASSWORD//\'/\'\'}"

runuser -u postgres -- psql -v ON_ERROR_STOP=1 >/dev/null <<SQL
DO \$\$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '${DB_USER}') THEN
    CREATE ROLE "${DB_USER}" LOGIN;
  END IF;
END
\$\$;
ALTER ROLE "${DB_USER}" WITH PASSWORD '${DB_PASSWORD_SQL}';
SQL

if ! runuser -u postgres -- psql -tAc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}'" | grep -q 1; then
  runuser -u postgres -- createdb -O "${DB_USER}" "${DB_NAME}"
fi
runuser -u postgres -- psql -d "${DB_NAME}" -c "GRANT ALL ON SCHEMA public TO \"${DB_USER}\";" >/dev/null

PUBLIC_HOST="${GENESIS_PUBLIC_HOST:-$(hostname -I 2>/dev/null | awk '{print $1}')}"
if [[ -z "${PUBLIC_HOST}" ]]; then
  PUBLIC_HOST="127.0.0.1"
fi
PUBLIC_URL="${GENESIS_PUBLIC_URL:-http://${PUBLIC_HOST}:${PORT}}"
PUBLIC_URL="${PUBLIC_URL%/}"
URL_HOST="$(python3 -c 'import sys, urllib.parse; print(urllib.parse.urlsplit(sys.argv[1]).hostname or "")' "${PUBLIC_URL}")"
ALLOWED_HOSTS="$(printf '%s\n' "${PUBLIC_HOST}" "${URL_HOST}" "127.0.0.1" "localhost" | sed '/^$/d' | awk '!seen[$0]++' | paste -sd, -)"
ALLOWED_ORIGINS="$(printf '%s\n' "${PUBLIC_URL}" "http://127.0.0.1:${PORT}" "http://localhost:${PORT}" | awk '!seen[$0]++' | paste -sd, -)"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[4/9] Creando ${ENV_FILE} (PostgreSQL, HTTP por IP, sin dominio)"
  umask 027
  cat > "${ENV_FILE}" <<EOF
# GCG Genesis v0.9.0 - generado por deploy/scripts/install.sh
GENESIS_ENVIRONMENT=production
GENESIS_LOG_LEVEL=INFO
GENESIS_PUBLIC_APP_URL=${PUBLIC_URL}
GENESIS_ALLOWED_ORIGINS=${ALLOWED_ORIGINS}
GENESIS_ALLOWED_HOSTS=${ALLOWED_HOSTS}
GENESIS_ALLOW_INSECURE_HTTP=true
GENESIS_COOKIE_SECURE=false
GENESIS_DATABASE_URL=postgresql+psycopg://${DB_USER}:${DB_PASSWORD}@${DB_HOST}:${DB_PORT}/${DB_NAME}
GENESIS_AUTO_MIGRATE=false
GENESIS_ARTIFACT_ROOT=${DATA_DIR}/artifacts
GENESIS_FRONTEND_DIR=${APP_DIR}/frontend/dist
GENESIS_EXPOSE_DOCS=false
GENESIS_REGISTRATION_ENABLED=true
GENESIS_EMAIL_DELIVERY=disabled
GENESIS_SMTP_HOST=
GENESIS_SMTP_PORT=587
GENESIS_SMTP_USERNAME=
GENESIS_SMTP_PASSWORD=
GENESIS_SMTP_FROM=genesis@localhost
GENESIS_SMTP_STARTTLS=true
GENESIS_TRAINING_INLINE_EXECUTION=false
GENESIS_EVALUATION_INLINE_EXECUTION=false
GENESIS_PIPELINE_INLINE_EXECUTION=true
EOF
  umask 022
  chown root:"${SERVICE_USER}" "${ENV_FILE}"
  chmod 640 "${ENV_FILE}"
else
  echo "[4/9] Conservando ${ENV_FILE} existente (no se sobrescriben secretos ni configuración)"
fi

echo "[5/9] Instalando dependencias de Python y del worker (PyTorch CPU)"
cd "${APP_DIR}/backend"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip wheel >/dev/null
.venv/bin/pip install torch --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install ".[worker]"

echo "[6/9] Compilando la interfaz web"
cd "${APP_DIR}/frontend"
npm ci --no-audit --no-fund
npm run build
chown -R "${SERVICE_USER}:${SERVICE_USER}" "${APP_DIR}" "${DATA_DIR}" /var/log/genesis

echo "[7/9] Ejecutando migraciones Alembic en PostgreSQL"
# Se ejecutan como genesis con el entorno real (PostgreSQL) y se comprueba que no hay deriva.
su -s /bin/bash "${SERVICE_USER}" -c "set -a; . '${ENV_FILE}'; set +a; cd '${APP_DIR}/backend' && .venv/bin/alembic upgrade head && .venv/bin/alembic check"

echo "[8/9] Instalando servicios systemd y configurando el puerto ${PORT}"
install -m 644 "${APP_DIR}/deploy/systemd/genesis-api.service" /etc/systemd/system/genesis-api.service
install -m 644 "${APP_DIR}/deploy/systemd/genesis-worker.service" /etc/systemd/system/genesis-worker.service
sed -i "s/--port 8090/--port ${PORT}/g" /etc/systemd/system/genesis-api.service
systemctl daemon-reload
systemctl enable genesis-api genesis-worker >/dev/null
systemctl restart genesis-api genesis-worker

echo "[9/9] Verificando salud HTTP"
HEALTH_OK=0
for _ in $(seq 1 30); do
  if curl -fsS --max-time 4 "http://127.0.0.1:${PORT}/api/v1/health" >/tmp/genesis-health.json 2>/dev/null; then
    HEALTH_OK=1
    break
  fi
  sleep 2
done
if [[ "${HEALTH_OK}" -ne 1 ]]; then
  echo "ERROR: genesis-api no respondió en http://127.0.0.1:${PORT}/api/v1/health" >&2
  journalctl -u genesis-api -n 60 --no-pager >&2 || true
  journalctl -u genesis-worker -n 30 --no-pager >&2 || true
  exit 1
fi
cat /tmp/genesis-health.json; echo
rm -f /tmp/genesis-health.json

cat <<EOF

Genesis v0.9.0 instalado y en marcha.
  URL pública:      ${PUBLIC_URL}
  API / salud:      ${PUBLIC_URL}/api/v1/health
  Carpeta:          ${APP_DIR}
  Entorno/secretos: ${ENV_FILE} (root:${SERVICE_USER}, 640)
  Base de datos:    PostgreSQL (${DB_NAME}, usuario ${DB_USER})
  Servicios:        genesis-api, genesis-worker

Abre la URL en el navegador y crea la cuenta propietaria en el primer acceso.
En panelcosasservidor v1: pestaña Genesis -> deja la URL vacía para usar esta IP
y el puerto ${PORT}, o escribe ${PUBLIC_URL} -> Guardar -> Comprobar estado.

Notas:
- Si el servidor tiene firewall (ufw/cloud), abre el puerto TCP ${PORT}.
- Para actualizar: vuelve a ejecutar este mismo comando; conserva ${ENV_FILE}.
- Copia de seguridad: sudo -u ${SERVICE_USER} GENESIS_ENV_FILE=${ENV_FILE} \\
    bash ${APP_DIR}/deploy/scripts/backup.sh /var/backups/genesis
- No hay HTTPS porque no hay dominio. En una red no confiable, usa VPN o añade
  dominio y TLS, y activa GENESIS_COOKIE_SECURE=true.
EOF
