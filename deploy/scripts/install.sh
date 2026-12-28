#!/usr/bin/env bash
# Instalador de GCG Genesis desde GitHub para Debian/Ubuntu.
#
# Un comando en el servidor:
#   curl -fsSL https://raw.githubusercontent.com/redredtidxd/GCG-Genesis/main/deploy/scripts/install.sh | sudo bash
#
# Instala todo en PostgreSQL (sin SQLite), sin dominio ni HTTPS: la API sirve
# también la web compilada en http://IP_DEL_SERVIDOR:8090.
# Clona o actualiza el repositorio en /opt/genesis, crea el usuario genesis,
# la base de datos y el entorno /etc/genesis/genesis.env, instala Python 3.11/Node,
# compila el frontend, ejecuta las migraciones Alembic y activa los servicios
# systemd genesis-api y genesis-worker.
#
# Es idempotente y se puede reanudar tras un fallo: no borra la base de datos,
# no sobrescribe /etc/genesis/genesis.env y reconstruye .venv si se creó con
# una versión de Python anterior a 3.11. Nunca cambia el python3 del sistema.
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
#   GENESIS_PYTHON_BIN=python3.11  ejecutable Python >= 3.11 para Genesis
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
# Ejecutable Python explícito para Genesis. No se usa el python3 del sistema
# (Ubuntu 22.04 trae 3.10) ni se cambia el Python predeterminado del sistema.
PYTHON_BIN="${GENESIS_PYTHON_BIN:-python3.11}"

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

add_deadsnakes_ppa() {
  echo "Python 3.11 no está en los repositorios configurados; añadiendo el PPA deadsnakes para Ubuntu…"
  apt-get install -y --no-install-recommends software-properties-common
  add-apt-repository -y ppa:deadsnakes/ppa
  apt-get update
}

echo "[1/9] Instalando paquetes del sistema (Python 3.11, Git, PostgreSQL, Node 20)"
apt-get update
apt-get install -y --no-install-recommends \
  git curl ca-certificates build-essential \
  rsync openssl postgresql postgresql-contrib postgresql-client redis-server

# Python >= 3.11 explícito (gcg-genesis-backend exige requires-python >=3.11).
# Ubuntu 22.04 trae Python 3.10 por defecto: se instala 3.11 aparte y se usa
# siempre PYTHON_BIN; el python3 del sistema no se modifica.
if ! apt-cache show python3.11 >/dev/null 2>&1 || ! apt-cache show python3.11-venv >/dev/null 2>&1; then
  # shellcheck disable=SC1091
  source /etc/os-release
  if [[ "${ID:-}" != "ubuntu" ]]; then
    echo "ERROR: Python 3.11/python3.11-venv no están disponibles en este sistema (${PRETTY_NAME:-desconocido})." >&2
    echo "Instala Python >=3.11 y vuelve a ejecutar el instalador, o indica el ejecutable con GENESIS_PYTHON_BIN." >&2
    exit 1
  fi
  add_deadsnakes_ppa
fi
if ! apt-get install -y --no-install-recommends python3.11 python3.11-venv; then
  # Reintento por si el índice de apt estaba desactualizado en Ubuntu.
  # shellcheck disable=SC1091
  source /etc/os-release
  if [[ "${ID:-}" != "ubuntu" ]]; then
    echo "ERROR: no se pudo instalar python3.11 y python3.11-venv." >&2
    exit 1
  fi
  add_deadsnakes_ppa
  apt-get install -y --no-install-recommends python3.11 python3.11-venv
fi

if ! command -v "${PYTHON_BIN}" >/dev/null 2>&1; then
  echo "ERROR: no se encuentra el ejecutable Python '${PYTHON_BIN}'. Instala Python 3.11 o ajusta GENESIS_PYTHON_BIN." >&2
  exit 1
fi
if ! "${PYTHON_BIN}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "ERROR: ${PYTHON_BIN} es $("${PYTHON_BIN}" -c 'import sys; print(".".join(str(p) for p in sys.version_info[:3]))' 2>/dev/null || echo desconocido); GCG Genesis requiere Python >= 3.11." >&2
  exit 1
fi
PYTHON_VERSION="$("${PYTHON_BIN}" -c 'import sys; print(".".join(str(p) for p in sys.version_info[:3]))')"
echo "Python para Genesis: ${PYTHON_BIN} (${PYTHON_VERSION})"

if ! command -v node >/dev/null 2>&1 || [[ "$(node -p 'process.versions.node.split(".")[0]' 2>/dev/null || echo 0)" -lt 20 ]] || ! command -v npm >/dev/null 2>&1; then
  curl -fsSL https://deb.nodesource.com/setup_20.x -o /tmp/genesis-nodesource.sh
  bash /tmp/genesis-nodesource.sh
  apt-get install -y nodejs
  rm -f /tmp/genesis-nodesource.sh
fi

echo "[2/9] Obteniendo Genesis desde GitHub (${BRANCH})"
if [[ -d "${APP_DIR}/.git" ]]; then
  # El chown de una ejecución anterior deja el repo a nombre de genesis; se usa
  # safe.directory explícito para que root pueda actualizarlo sin cambiar la config global de git.
  git -c safe.directory="${APP_DIR}" -C "${APP_DIR}" fetch --prune origin
  git -c safe.directory="${APP_DIR}" -C "${APP_DIR}" checkout -B "${BRANCH}" "origin/${BRANCH}"
  git -c safe.directory="${APP_DIR}" -C "${APP_DIR}" reset --hard "origin/${BRANCH}"
elif [[ -e "${APP_DIR}" ]] && [[ -n "$(ls -A "${APP_DIR}" 2>/dev/null || true)" ]]; then
  echo "${APP_DIR} existe y no es un clon git de Genesis. Usa otra ruta con GENESIS_DIR." >&2
  exit 1
else
  git clone --branch "${BRANCH}" --single-branch "${REPO_URL}" "${APP_DIR}"
fi

echo "[3/9] Creando usuario, carpetas y base de datos PostgreSQL"
if ! getent group "${SERVICE_USER}" >/dev/null 2>&1; then
  groupadd --system "${SERVICE_USER}"
fi
id -u "${SERVICE_USER}" >/dev/null 2>&1 || \
  useradd --system --gid "${SERVICE_USER}" --home-dir "${DATA_DIR}" --shell /usr/sbin/nologin "${SERVICE_USER}"
install -d -o "${SERVICE_USER}" -g "${SERVICE_USER}" "${DATA_DIR}" "${DATA_DIR}/artifacts" "${DATA_DIR}/agent-dist"
install -d -o "${SERVICE_USER}" -g "${SERVICE_USER}" /var/log/genesis /var/backups/genesis
chmod 0700 /var/backups/genesis
install -d -m 750 -o root -g "${SERVICE_USER}" "${ENV_DIR}"

systemctl enable --now postgresql
systemctl enable --now redis-server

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
  # Conserva la contraseña ya guardada en genesis.env (URL decodificada).
  DB_PASSWORD="$("${PYTHON_BIN}" -c 'import sys, urllib.parse; u = urllib.parse.urlsplit(sys.argv[1]); print(urllib.parse.unquote(u.password or ""))' "${EXISTING_DB_URL}")"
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

PUBLIC_HOST="${GENESIS_PUBLIC_HOST:-$(hostname -I 2>/dev/null | awk '{print $1}' || true)}"
if [[ -z "${PUBLIC_HOST}" ]]; then
  PUBLIC_HOST="127.0.0.1"
fi
PUBLIC_URL="${GENESIS_PUBLIC_URL:-http://${PUBLIC_HOST}:${PORT}}"
PUBLIC_URL="${PUBLIC_URL%/}"
URL_HOST="$("${PYTHON_BIN}" -c 'import sys, urllib.parse; print(urllib.parse.urlsplit(sys.argv[1]).hostname or "")' "${PUBLIC_URL}")"
ALLOWED_HOSTS="$(printf '%s\n' "${PUBLIC_HOST}" "${URL_HOST}" "127.0.0.1" "localhost" | sed '/^$/d' | awk '!seen[$0]++' | paste -sd, -)"
ALLOWED_ORIGINS="$(printf '%s\n' "${PUBLIC_URL}" "http://127.0.0.1:${PORT}" "http://localhost:${PORT}" | awk '!seen[$0]++' | paste -sd, -)"

INTEGRATION_KEY="$("${PYTHON_BIN}" -c 'import secrets; print(secrets.token_urlsafe(48))')"
BACKUP_KEY="$("${PYTHON_BIN}" -c 'import secrets; print(secrets.token_urlsafe(48))')"

if [[ ! -f "${ENV_FILE}" ]]; then
  echo "[4/9] Creando ${ENV_FILE} (PostgreSQL, HTTP por IP, sin dominio)"
  umask 027
  cat > "${ENV_FILE}" <<EOF
# GCG Genesis v0.9.1 - generado por deploy/scripts/install.sh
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
GENESIS_BACKUP_DIR=/var/backups/genesis
# Cifrado AES-256-GCM de backups. Copia esta clave offline: se necesita para restaurar.
GENESIS_BACKUP_ENCRYPTION_KEY=${BACKUP_KEY}
GENESIS_BACKUP_RETENTION_COUNT=14
# Logs JSON rotados por la aplicación (sin permisos de journald).
GENESIS_LOG_DIR=/var/log/genesis
# Redis para límites de peticiones compartidos entre procesos.
GENESIS_REDIS_URL=redis://127.0.0.1:6379/0
# Worker local: define GENESIS_WORKER_TOKEN tras crear el worker en la web.
GENESIS_WORKER_API_URL=${PUBLIC_URL}
GENESIS_WORKER_TOKEN=
# Paquetes verificados del Compute Agent.
GENESIS_AGENT_DIST_DIR=${DATA_DIR}/agent-dist
# Clave Fernet (0600) que cifra el secreto TOTP de la consola admin.
GENESIS_ADMIN_KEY_FILE=${DATA_DIR}/admin.key
GENESIS_FRONTEND_DIR=${APP_DIR}/frontend/dist
GENESIS_EXPOSE_DOCS=false
# Google Drive (OAuth 2.0, alcance de solo lectura drive.readonly). Rellena client id/secret si usas Drive.
GENESIS_GOOGLE_OAUTH_CLIENT_ID=
GENESIS_GOOGLE_OAUTH_CLIENT_SECRET=
GENESIS_GOOGLE_DRIVE_REDIRECT_URI=
# Clave aleatoria para cifrar tokens OAuth guardados en la base de datos.
GENESIS_INTEGRATION_ENCRYPTION_KEY=${INTEGRATION_KEY}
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
  if ! grep -q '^GENESIS_INTEGRATION_ENCRYPTION_KEY=' "${ENV_FILE}"; then
    printf 'GENESIS_INTEGRATION_ENCRYPTION_KEY=%s\n' "${INTEGRATION_KEY}" >> "${ENV_FILE}"
    echo "Añadida GENESIS_INTEGRATION_ENCRYPTION_KEY a ${ENV_FILE} (cifra tokens OAuth de Google Drive)."
  fi
  if ! grep -q '^GENESIS_ADMIN_KEY_FILE=' "${ENV_FILE}"; then
    printf 'GENESIS_ADMIN_KEY_FILE=%s\n' "${DATA_DIR}/admin.key" >> "${ENV_FILE}"
  fi
  if ! grep -q '^GENESIS_BACKUP_DIR=' "${ENV_FILE}"; then
    printf 'GENESIS_BACKUP_DIR=/var/backups/genesis\n' >> "${ENV_FILE}"
  fi
  if ! grep -q '^GENESIS_BACKUP_ENCRYPTION_KEY=' "${ENV_FILE}"; then
    printf 'GENESIS_BACKUP_ENCRYPTION_KEY=%s\n' "${BACKUP_KEY}" >> "${ENV_FILE}"
    echo "Añadida GENESIS_BACKUP_ENCRYPTION_KEY a ${ENV_FILE}. Copia la clave offline."
  fi
  if ! grep -q '^GENESIS_BACKUP_RETENTION_COUNT=' "${ENV_FILE}"; then
    printf 'GENESIS_BACKUP_RETENTION_COUNT=14\n' >> "${ENV_FILE}"
  fi
  if ! grep -q '^GENESIS_LOG_DIR=' "${ENV_FILE}"; then
    printf 'GENESIS_LOG_DIR=/var/log/genesis\n' >> "${ENV_FILE}"
  fi
  if ! grep -q '^GENESIS_REDIS_URL=' "${ENV_FILE}"; then
    printf 'GENESIS_REDIS_URL=redis://127.0.0.1:6379/0\n' >> "${ENV_FILE}"
  fi
  if ! grep -q '^GENESIS_WORKER_API_URL=' "${ENV_FILE}"; then
    printf 'GENESIS_WORKER_API_URL=%s\n' "${PUBLIC_URL}" >> "${ENV_FILE}"
  fi
  if ! grep -q '^GENESIS_WORKER_TOKEN=' "${ENV_FILE}"; then
    printf 'GENESIS_WORKER_TOKEN=\n' >> "${ENV_FILE}"
  fi
  if ! grep -q '^GENESIS_AGENT_DIST_DIR=' "${ENV_FILE}"; then
    printf 'GENESIS_AGENT_DIST_DIR=%s/agent-dist\n' "${DATA_DIR}" >> "${ENV_FILE}"
  fi
fi

echo "[5/9] Preparando entorno virtual Python ${PYTHON_VERSION} e instalando dependencias (worker, PyTorch CPU)"
cd "${APP_DIR}/backend"
VENV_DIR="${APP_DIR}/backend/.venv"
VENV_PY="${VENV_DIR}/bin/python"
TARGET_PY_MINOR="$("${PYTHON_BIN}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"

NEED_VENV=0
if [[ -d "${VENV_DIR}" ]]; then
  VENV_PY_MINOR="$("${VENV_PY}" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || true)"
  if [[ -z "${VENV_PY_MINOR}" ]]; then
    echo "El .venv existente no es válido; se reconstruye con Python ${TARGET_PY_MINOR}."
    NEED_VENV=1
  elif [[ "${VENV_PY_MINOR}" != "${TARGET_PY_MINOR}" ]]; then
    echo "El .venv existente usa Python ${VENV_PY_MINOR}; se reconstruye con Python ${TARGET_PY_MINOR} (${PYTHON_BIN})."
    NEED_VENV=1
  elif ! "${VENV_PY}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
    echo "El .venv existente usa Python < 3.11; se reconstruye con Python ${TARGET_PY_MINOR} (${PYTHON_BIN})."
    NEED_VENV=1
  fi
else
  NEED_VENV=1
fi

if [[ "${NEED_VENV}" -eq 1 ]]; then
  # Solo se elimina el entorno virtual; la base de datos, genesis.env y los
  # artefactos en /var/lib/genesis no se tocan.
  rm -rf "${VENV_DIR}"
  "${PYTHON_BIN}" -m venv "${VENV_DIR}"
fi

if [[ ! -x "${VENV_PY}" ]]; then
  echo "ERROR: no se creó ${VENV_PY}. Revisa que python3.11-venv esté instalado." >&2
  exit 1
fi
if ! "${VENV_PY}" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  echo "ERROR: ${VENV_PY} no usa Python >= 3.11." >&2
  exit 1
fi
echo "Entorno virtual: ${VENV_PY} (Python $("${VENV_PY}" -c 'import sys; print(sys.version.split()[0])'))"

# Todas las dependencias y migraciones usan el Python del entorno virtual.
"${VENV_PY}" -m pip install --upgrade pip wheel >/dev/null
"${VENV_PY}" -m pip install torch --index-url https://download.pytorch.org/whl/cpu
"${VENV_PY}" -m pip install ".[worker]"
"${VENV_PY}" -m pip check
"${VENV_PY}" -c 'import sys, fastapi, alembic, psycopg, httpx, cryptography, torch, tokenizers, safetensors, numpy; assert sys.version_info >= (3, 11), sys.version; print("Dependencias OK con Python " + sys.version.split()[0] + " (" + sys.executable + ")")'

echo "[6/9] Compilando la interfaz web"
cd "${APP_DIR}/frontend"
npm ci --no-audit --no-fund
npm run build
chown -R "${SERVICE_USER}:${SERVICE_USER}" "${APP_DIR}" "${DATA_DIR}" /var/log/genesis

echo "[7/9] Ejecutando migraciones Alembic en PostgreSQL con el entorno virtual"
# Se ejecutan como genesis con el entorno real (PostgreSQL) y se comprueba que no hay deriva.
su -s /bin/bash "${SERVICE_USER}" -c "set -e; set -a; . '${ENV_FILE}'; set +a; cd '${APP_DIR}/backend' && '${VENV_PY}' -m alembic upgrade head && '${VENV_PY}' -m alembic check"

echo "[8/9] Instalando servicios systemd y configurando el puerto ${PORT}"
API_UNIT="/etc/systemd/system/genesis-api.service"
WORKER_UNIT="/etc/systemd/system/genesis-worker.service"
install -m 644 "${APP_DIR}/deploy/systemd/genesis-api.service" "${API_UNIT}"
install -m 644 "${APP_DIR}/deploy/systemd/genesis-worker.service" "${WORKER_UNIT}"
sed -i "s|/opt/genesis|${APP_DIR}|g; s/--port 8090/--port ${PORT}/g" "${API_UNIT}"
sed -i "s|/opt/genesis|${APP_DIR}|g" "${WORKER_UNIT}"
if ! grep -Fq "${VENV_PY}" "${API_UNIT}" || ! grep -Fq "${VENV_PY}" "${WORKER_UNIT}"; then
  echo "ERROR: las unidades systemd no usan el entorno virtual ${VENV_PY}." >&2
  exit 1
fi
install -m 644 "${APP_DIR}/deploy/systemd/genesis-backup.service" /etc/systemd/system/genesis-backup.service
install -m 644 "${APP_DIR}/deploy/systemd/genesis-backup.timer" /etc/systemd/system/genesis-backup.timer
sed -i "s|/opt/genesis|${APP_DIR}|g" /etc/systemd/system/genesis-backup.service
echo "Systemd usa el entorno virtual: ${VENV_PY}"
# Publica los paquetes de agente verificados (SHA-256) si existen en el repo.
if [[ -d "${APP_DIR}/agent/dist" ]]; then
  bash "${APP_DIR}/deploy/scripts/publish-agent-dist.sh" || echo "Aviso: no se pudieron publicar todos los paquetes de agente."
fi
systemctl daemon-reload
systemctl enable --now genesis-backup.timer >/dev/null
systemctl enable genesis-api >/dev/null
systemctl restart genesis-api
# El worker local solo se inicia si tiene credencial; si no, queda detenido y no en bucle.
if grep -Eq '^GENESIS_WORKER_(TOKEN|ENROLLMENT_TOKEN)=.+' "${ENV_FILE}"; then
  systemctl enable genesis-worker >/dev/null
  systemctl restart genesis-worker
  WORKER_CONFIGURED=1
else
  systemctl disable --now genesis-worker >/dev/null 2>&1 || true
  WORKER_CONFIGURED=0
fi

echo "[9/9] Verificando salud HTTP, PostgreSQL y servicios"
HEALTH_OK=0
for _ in $(seq 1 45); do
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
if ! "${PYTHON_BIN}" -c 'import json, sys
data = json.load(open(sys.argv[1], encoding="utf-8"))
if data.get("status") != "ok":
    raise SystemExit("status != ok: %r" % (data,))
if data.get("status") != "ok" or data.get("database") != "ok":
    raise SystemExit("health != ok: %r" % (data,))
print("Salud OK: Genesis %s" % data.get("version", "?"))
' /tmp/genesis-health.json; then
  echo "ERROR: /api/v1/health no confirma Genesis sano con PostgreSQL." >&2
  cat /tmp/genesis-health.json >&2 || true
  exit 1
fi
rm -f /tmp/genesis-health.json

if ! systemctl is-active --quiet genesis-api; then
  echo "ERROR: el servicio genesis-api no está activo." >&2
  systemctl --no-pager --full status genesis-api >&2 || true
  journalctl -u genesis-api -n 60 --no-pager >&2 || true
  exit 1
fi
if [[ "${WORKER_CONFIGURED}" -eq 1 ]]; then
  WORKER_OK=0
  for _ in $(seq 1 15); do
    if systemctl is-active --quiet genesis-worker; then
      WORKER_OK=1
      break
    fi
    sleep 1
  done
  if [[ "${WORKER_OK}" -ne 1 ]]; then
    echo "ERROR: genesis-worker está configurado pero no arrancó." >&2
    journalctl -u genesis-worker -n 60 --no-pager >&2 || true
    exit 1
  fi
else
  echo "Aviso: genesis-worker queda detenido porque GENESIS_WORKER_TOKEN está vacío."
  echo "Crea un worker en la web (Workers > Añadir worker) y pega el token en ${ENV_FILE}."
fi
if ! systemctl is-active --quiet genesis-backup.timer; then
  echo "Aviso: genesis-backup.timer no está activo." >&2
fi

cat <<EOF

Genesis v0.9.1 instalado y en marcha.
  URL pública:      ${PUBLIC_URL}
  API / salud:      ${PUBLIC_URL}/api/v1/health
  Carpeta:          ${APP_DIR}
  Python:           ${PYTHON_VERSION} (${PYTHON_BIN})
  Entorno virtual:  ${VENV_PY}
  Entorno/secretos: ${ENV_FILE} (root:${SERVICE_USER}, 640)
  Base de datos:    PostgreSQL (${DB_NAME}, usuario ${DB_USER})
  Servicios:        genesis-api, genesis-worker (si hay token), genesis-backup.timer, redis-server

Abre la URL en el navegador y crea la cuenta propietaria en el primer acceso.
En panelcosasservidor v1: pestaña Genesis -> deja la URL vacía para usar esta IP
y el puerto ${PORT}, o escribe ${PUBLIC_URL} -> Guardar -> Comprobar estado.

Notas:
- Si el servidor tiene firewall (ufw/cloud), abre el puerto TCP ${PORT}.
- Para actualizar o reanudar: vuelve a ejecutar este mismo comando; conserva
  ${ENV_FILE}, la base de datos PostgreSQL y reconstruye .venv si hace falta.
- Copia de seguridad: sudo -u ${SERVICE_USER} GENESIS_ENV_FILE=${ENV_FILE} \\
    bash ${APP_DIR}/deploy/scripts/backup.sh /var/backups/genesis
- No hay HTTPS porque no hay dominio. En una red no confiable, usa VPN o añade
  dominio y TLS, y activa GENESIS_COOKIE_SECURE=true.
- Aviso: HTTP no es adecuado para introducir credenciales en una conexion publica.
  Genesis avisa de esto en Setup & System > Diagnostico de seguridad (solo admin).
EOF
