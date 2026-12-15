#!/usr/bin/env bash
# Deploy a new version. Data in /var/lib/jobnews and secrets in /etc/jobnews are not touched.
set -euo pipefail

APP_USER="jobnews"
APP_DIR="/opt/jobnews"

if [[ $EUID -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi

cd "$APP_DIR"
sudo -u "$APP_USER" git pull --ff-only
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install -e ".[cloud]"
systemctl restart jobnews-daemon
sleep 3
systemctl --no-pager status jobnews-daemon | head -n 5
