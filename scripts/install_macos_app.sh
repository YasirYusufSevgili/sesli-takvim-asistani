#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

if [[ -x "$REPO_DIR/.venv/bin/python" ]]; then
  PYTHON_BIN="$REPO_DIR/.venv/bin/python"
else
  PYTHON_BIN="$(command -v python3)"
fi

if [[ -z "${PYTHON_BIN:-}" ]]; then
  echo "Hata: python3 bulunamadı." >&2
  exit 1
fi

LABEL="com.seslitakvim.asistan"
PORT="8080"
APP_URL="http://127.0.0.1:${PORT}"
LAUNCH_AGENTS_DIR="$HOME/Library/LaunchAgents"
PLIST_PATH="$LAUNCH_AGENTS_DIR/${LABEL}.plist"
LOGS_DIR="$HOME/Library/Logs"
OUT_LOG="$LOGS_DIR/sesli-takvim.log"
ERR_LOG="$LOGS_DIR/sesli-takvim.err.log"
APP_DIR="$HOME/Applications/Sesli Takvim.app"
UID_NUM="$(id -u)"

mkdir -p "$LAUNCH_AGENTS_DIR" "$LOGS_DIR" "$HOME/Applications" "$REPO_DIR/data"

cat > "$PLIST_PATH" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>${LABEL}</string>
  <key>ProgramArguments</key>
  <array>
    <string>${PYTHON_BIN}</string>
    <string>${REPO_DIR}/main.py</string>
    <string>web</string>
    <string>--host</string>
    <string>127.0.0.1</string>
    <string>--port</string>
    <string>${PORT}</string>
  </array>
  <key>WorkingDirectory</key>
  <string>${REPO_DIR}</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>${OUT_LOG}</string>
  <key>StandardErrorPath</key>
  <string>${ERR_LOG}</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>LANG</key>
    <string>tr_TR.UTF-8</string>
    <key>APP_TIMEZONE</key>
    <string>Europe/Istanbul</string>
    <key>TTS_PROVIDER</key>
    <string>auto</string>
    <key>DESKTOP_NOTIFICATIONS</key>
    <string>true</string>
    <key>PYTHONUNBUFFERED</key>
    <string>1</string>
  </dict>
</dict>
</plist>
EOF

# Servisi yeniden yükle ve başlat
launchctl bootout "gui/${UID_NUM}/${LABEL}" >/dev/null 2>&1 || true
if launchctl bootstrap "gui/${UID_NUM}" "$PLIST_PATH" 2>/dev/null; then
  launchctl kickstart -k "gui/${UID_NUM}/${LABEL}" >/dev/null 2>&1 || true
else
  launchctl unload "$PLIST_PATH" >/dev/null 2>&1 || true
  launchctl load -w "$PLIST_PATH"
fi

# Çift tıklanabilir macOS .app paketini oluştur
rm -rf "$APP_DIR"
mkdir -p "$APP_DIR/Contents/MacOS" "$APP_DIR/Contents/Resources"

cat > "$APP_DIR/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>Sesli Takvim</string>
  <key>CFBundleDisplayName</key>
  <string>Sesli Takvim</string>
  <key>CFBundleIdentifier</key>
  <string>${LABEL}.app</string>
  <key>CFBundleVersion</key>
  <string>1.0.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0.0</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleExecutable</key>
  <string>launch</string>
  <key>LSMinimumSystemVersion</key>
  <string>12.0</string>
</dict>
</plist>
EOF

cat > "$APP_DIR/Contents/MacOS/launch" <<EOF
#!/usr/bin/env bash
set -euo pipefail

LABEL="${LABEL}"
URL="${APP_URL}"
UID_NUM="\$(id -u)"

if ! curl -fsS "\${URL}/api/state" >/dev/null 2>&1; then
  launchctl kickstart -k "gui/\${UID_NUM}/\${LABEL}" >/dev/null 2>&1 || true
  for _ in {1..10}; do
    if curl -fsS "\${URL}/api/state" >/dev/null 2>&1; then
      break
    fi
    sleep 0.5
  done
fi

for browser in \
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser" \
  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"; do
  if [[ -x "\$browser" ]]; then
    exec "\$browser" "--app=\${URL}" >/dev/null 2>&1 &
  fi
done

open "\$URL"
EOF

chmod +x "$APP_DIR/Contents/MacOS/launch"
chmod +x "$REPO_DIR/scripts/takvim.sh"

if [[ -w "/opt/homebrew/bin" ]]; then
  ln -sf "$REPO_DIR/scripts/takvim.sh" "/opt/homebrew/bin/takvim"
fi

echo "Kurulum tamamlandı!"
echo "  Uygulama     : $APP_DIR"
echo "  Servis Plist : $PLIST_PATH"
echo "  Kısayol      : takvim baslat | durdur | durum | ac"
echo "  Adres        : $APP_URL"
echo "  Loglar       : $OUT_LOG"
echo "  Kaldırmak    : bash \"$REPO_DIR/scripts/uninstall_macos_app.sh\""
