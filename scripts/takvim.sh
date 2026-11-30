#!/usr/bin/env bash
set -euo pipefail

LABEL="com.seslitakvim.asistan"
PLIST_PATH="$HOME/Library/LaunchAgents/${LABEL}.plist"
APP_DIR="$HOME/Applications/Sesli Takvim.app"
URL="http://127.0.0.1:8080"
UID_NUM="$(id -u)"

cmd="${1:-yardim}"

start_service() {
  if [[ ! -f "$PLIST_PATH" ]]; then
    echo "Hata: Servis dosyası bulunamadı ($PLIST_PATH). Önce install_macos_app.sh çalıştırın." >&2
    exit 1
  fi

  if launchctl print "gui/${UID_NUM}/${LABEL}" >/dev/null 2>&1; then
    launchctl kickstart -k "gui/${UID_NUM}/${LABEL}" >/dev/null 2>&1 || true
  elif ! launchctl bootstrap "gui/${UID_NUM}" "$PLIST_PATH" 2>/dev/null; then
    launchctl load -w "$PLIST_PATH"
  fi
  echo "Sesli Takvim başlatıldı (${URL})"
}

stop_service() {
  launchctl bootout "gui/${UID_NUM}/${LABEL}" >/dev/null 2>&1 || launchctl unload "$PLIST_PATH" >/dev/null 2>&1 || true
  echo "Sesli Takvim durduruldu."
}

status_service() {
  local line
  line="$(launchctl list | grep -E "[[:space:]]${LABEL}$" || true)"
  if [[ -n "$line" ]]; then
    local pid
    pid="$(echo "$line" | awk '{print $1}')"
    echo "Sesli Takvim çalışıyor (PID: ${pid}) -> ${URL}"
  else
    echo "Sesli Takvim şu anda durdurulmuş."
  fi
}

case "$cmd" in
  baslat|başlat|start)
    start_service
    ;;
  durdur|stop)
    stop_service
    ;;
  durum|status)
    status_service
    ;;
  ac|aç|open)
    if ! launchctl print "gui/${UID_NUM}/${LABEL}" >/dev/null 2>&1; then
      start_service
    fi
    open "$APP_DIR"
    ;;
  yeniden|restart)
    stop_service
    sleep 0.5
    start_service
    ;;
  *)
    echo "Kullanım: takvim [baslat|durdur|durum|ac|yeniden]"
    ;;
esac
