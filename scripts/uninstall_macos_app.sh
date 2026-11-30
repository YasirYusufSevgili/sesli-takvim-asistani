#!/usr/bin/env bash
set -euo pipefail

LABEL="com.seslitakvim.asistan"
PLIST_PATH="$HOME/Library/LaunchAgents/${LABEL}.plist"
APP_DIR="$HOME/Applications/Sesli Takvim.app"
UID_NUM="$(id -u)"

launchctl bootout "gui/${UID_NUM}/${LABEL}" >/dev/null 2>&1 || true
launchctl unload "$PLIST_PATH" >/dev/null 2>&1 || true

rm -f "$PLIST_PATH"
rm -rf "$APP_DIR"
if [[ -L "/opt/homebrew/bin/takvim" ]]; then
  rm -f "/opt/homebrew/bin/takvim"
fi

echo "Sesli Takvim arka plan servisi durduruldu ve uygulama kaldırıldı."
