#!/usr/bin/env bash
# Update the running Cloud_Daemon from the git clone on the VM.
# Usage (from your clone on the VM): sudo deploy/update_cloud.sh
# Pulls the latest code, copies it to /opt/jobnews, refreshes dependencies and restarts the service.
# Does NOT touch config.yaml, cv_master.json, tracker.db, secrets or /etc/jobnews/jobnews.env.
set -euo pipefail
APP_USER="jobnews"
APP_DIR="/opt/jobnews"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ $EUID -ne 0 ]]; then
  echo "Run as root: sudo $0" >&2
  exit 1
fi
if [[ "$SRC_DIR" == "$APP_DIR" ]]; then
  echo "Run this from your git clone, not from $APP_DIR" >&2
  exit 1
fi
echo "==> Pulling latest code"
# Pull as the invoking user so it uses that user's git credentials.
sudo -u "${SUDO_USER:-root}" git -C "$SRC_DIR" pull --ff-only
echo "==> Copying code to $APP_DIR"
rsync -a --delete --exclude '__pycache__' "$SRC_DIR/src/" "$APP_DIR/src/"
rsync -a "$SRC_DIR/pyproject.toml" "$APP_DIR/pyproject.toml"
rsync -a --exclude '*.env' --exclude 'secrets' "$SRC_DIR/deploy/" "$APP_DIR/deploy/"
chown -R "$APP_USER:$APP_USER" "$APP_DIR/src" "$APP_DIR/pyproject.toml" "$APP_DIR/deploy"
echo "==> Updating dependencies"
(cd "$APP_DIR" && sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install -q -e ".[cloud]")
if ! cmp -s "$APP_DIR/deploy/jobnews-daemon.service" /etc/systemd/system/jobnews-daemon.service; then
  echo "==> Updating systemd unit"
  install -m 644 "$APP_DIR/deploy/jobnews-daemon.service" /etc/systemd/system/jobnews-daemon.service
  systemctl daemon-reload
fi
echo "==> Restarting service"
systemctl restart jobnews-daemon
sleep 3
systemctl --no-pager --lines=15 status jobnews-daemon || true
echo "Done. Follow logs with: journalctl -u jobnews-daemon -f"
