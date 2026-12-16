#!/usr/bin/env bash
# Install the jobnews Cloud_Daemon on a Debian/Ubuntu VM (run as root from the repo checkout).
# Does NOT run `playwright install`: the cloud role never launches a browser.
set -euo pipefail

APP_USER="jobnews"
APP_DIR="/opt/jobnews"
DATA_DIR="/var/lib/jobnews"
SECRETS_DIR="/etc/jobnews"
ENV_FILE="${SECRETS_DIR}/jobnews.env"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ $EUID -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi

echo "==> Installing apt packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y curl git ca-certificates rsync libpango-1.0-0 libpangoft2-1.0-0 rclone

# Need Python >= 3.12. Debian 13 ships 3.13, Ubuntu 24.04 ships 3.12,
# Ubuntu 22.04 needs the deadsnakes PPA for 3.12.
PYTHON_BIN=""
for cand in python3.13 python3.12; do
  if command -v "$cand" >/dev/null 2>&1; then PYTHON_BIN="$cand"; break; fi
done
if [[ -z "$PYTHON_BIN" ]]; then
  if apt-cache show python3.12 >/dev/null 2>&1; then
    apt-get install -y python3.12 python3.12-venv
    PYTHON_BIN="python3.12"
  elif apt-cache show python3 2>/dev/null | grep -q '^Version: 3\.\(1[2-9]\|[2-9][0-9]\)'; then
    apt-get install -y python3 python3-venv
    PYTHON_BIN="python3"
  elif . /etc/os-release && [[ "${ID:-}" == "ubuntu" ]]; then
    apt-get install -y software-properties-common
    add-apt-repository -y ppa:deadsnakes/ppa
    apt-get update
    apt-get install -y python3.12 python3.12-venv
    PYTHON_BIN="python3.12"
  else
    echo "Python >= 3.12 is not available on this OS." >&2
    exit 1
  fi
fi
# Make sure the venv module is present for whichever interpreter was found.
apt-get install -y "${PYTHON_BIN}-venv" 2>/dev/null || apt-get install -y python3-venv
if ! command -v tailscale >/dev/null 2>&1; then
  echo "==> Installing Tailscale"
  curl -fsSL https://tailscale.com/install.sh | sh
fi

echo "==> Creating user and directories"
if ! id "$APP_USER" >/dev/null 2>&1; then
  useradd --system --create-home --shell /usr/sbin/nologin "$APP_USER"
fi
install -d -o "$APP_USER" -g "$APP_USER" -m 750 "$DATA_DIR" "$DATA_DIR/output_applications"
# Owned by the service user so token refresh can write token.json.tmp and rename it.
install -d -o "$APP_USER" -g "$APP_USER" -m 700 "$SECRETS_DIR"
install -d -o "$APP_USER" -g "$APP_USER" -m 755 "$APP_DIR"

if [[ "$SRC_DIR" != "$APP_DIR" ]]; then
  echo "==> Copying code to $APP_DIR"
  rsync -a --exclude '.venv' --exclude 'playwright_profile' --exclude 'output_applications' \
    --exclude 'tracker.db*' --exclude 'token.json' --exclude 'credentials.json' \
    "$SRC_DIR"/ "$APP_DIR"/
  chown -R "$APP_USER:$APP_USER" "$APP_DIR"
fi

# Swap on small VMs (<= 1.5 GB RAM)
MEM_KB=$(awk '/MemTotal/ {print $2}' /proc/meminfo)
if [[ "$MEM_KB" -le 1572864 ]] && ! swapon --show | grep -q .; then
  echo "==> Creating 1 GB swap"
  fallocate -l 1G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=1024
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "==> Creating virtualenv and installing dependencies"
sudo -u "$APP_USER" "$PYTHON_BIN" -m venv "$APP_DIR/.venv"
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install --upgrade pip
(cd "$APP_DIR" && sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install -e ".[cloud]")

echo "==> Checking WeasyPrint imports"
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/python" -c "import weasyprint" \
  || { echo "WeasyPrint could not load its system libraries (pango). Check the apt packages above." >&2; exit 1; }

echo "==> Installing configuration and service"
if [[ ! -f "$ENV_FILE" ]]; then
  install -o root -g root -m 600 "$APP_DIR/deploy/jobnews.env.example" "$ENV_FILE"
  echo "Created $ENV_FILE. Edit it and fill in the secrets."
fi
# systemd (PID 1, root) reads EnvironmentFile, so the service user does not need access.
chmod 600 "$ENV_FILE"
chown root:root "$ENV_FILE"
install -m 644 "$APP_DIR/deploy/jobnews-daemon.service" /etc/systemd/system/jobnews-daemon.service
systemctl daemon-reload
systemctl enable jobnews-daemon

cat <<EOF

Done. Next steps:
  1. sudo tailscale up
  2. Edit $ENV_FILE (SYNC_BIND, SYNC_TOKEN, GEMINI_API_KEY, TELEGRAM_*, ...)
  3. Copy token.json and credentials.json into $SECRETS_DIR (chmod 600, owner $APP_USER)
  4. sudo systemctl start jobnews-daemon && journalctl -u jobnews-daemon -f
EOF
