#!/usr/bin/env bash
# Run on the Mac, from the repo root: copy local state to the VM.
# Usage: deploy/migrate_to_cloud.sh user@vm-host
set -euo pipefail

TARGET="${1:?Usage: $0 user@vm-host}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

REMOTE_DATA="/var/lib/jobnews"
REMOTE_SECRETS="/etc/jobnews"
STAGE="/tmp/jobnews-migrate"
PY="${REPO_DIR}/.venv/bin/python"
[[ -x "$PY" ]] || PY="python3"

echo "==> Stopping local daemon"
pkill -f 'jobnews.*--mode[ =]daemon' || true
launchctl unload "$HOME/Library/LaunchAgents/com.jobnews.worker.plist" 2>/dev/null || true
sleep 2

echo "==> Local backup"
BACKUP_DIR="$REPO_DIR/backups"
mkdir -p "$BACKUP_DIR"
if ! "$PY" -m jobnews --mode backup; then
  cp tracker.db "$BACKUP_DIR/tracker-premigrate-$(date +%Y%m%d%H%M%S).db"
fi

echo "==> Copying to $TARGET"
ssh "$TARGET" "rm -rf $STAGE && mkdir -p $STAGE"
scp tracker.db cv_master.json config.yaml "$TARGET:$STAGE/"
scp -r output_applications fonts "$TARGET:$STAGE/"
SECRET_FILES=()
for f in token.json credentials.json; do
  [[ -f "$f" ]] && SECRET_FILES+=("$f")
done
if [[ ${#SECRET_FILES[@]} -gt 0 ]]; then
  scp "${SECRET_FILES[@]}" "$TARGET:$STAGE/"
fi

echo "==> Installing on the VM (needs sudo there)"
ssh -t "$TARGET" "sudo systemctl stop jobnews-daemon 2>/dev/null || true;
  sudo install -d -o jobnews -g jobnews $REMOTE_DATA;
  sudo cp -r $STAGE/tracker.db $STAGE/output_applications $REMOTE_DATA/;
  sudo cp $STAGE/cv_master.json $STAGE/config.yaml /opt/jobnews/;
  sudo cp -r $STAGE/fonts /opt/jobnews/;
  for f in token.json credentials.json; do
    [ -f $STAGE/\$f ] && sudo install -o jobnews -g jobnews -m 600 $STAGE/\$f $REMOTE_SECRETS/\$f;
  done;
  sudo chown -R jobnews:jobnews $REMOTE_DATA /opt/jobnews/cv_master.json /opt/jobnews/config.yaml /opt/jobnews/fonts;
  rm -rf $STAGE"

echo "Done. On the VM: sudo systemctl start jobnews-daemon"
