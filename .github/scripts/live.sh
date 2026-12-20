#!/usr/bin/env bash
set -uo pipefail

APK="build/app/outputs/flutter-apk/app-debug.apk"
PKG="com.tabsap.audio_pro"

echo "installing $APK"
adb install -r "$APK" || { echo "APK install failed"; exit 1; }

adb shell svc power stayon true || true
adb shell settings put system screen_off_timeout 2147483647 || true
adb shell input keyevent KEYCODE_WAKEUP || true
adb shell wm dismiss-keyguard || true
adb shell am start -n "$PKG/$PKG.MainActivity" || true
sleep 5

curl -sSL --retry 3 -o /tmp/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64
chmod +x /tmp/cloudflared
/tmp/cloudflared tunnel --no-autoupdate --protocol http2 --url "http://127.0.0.1:${LIVE_PORT:-8765}" > /tmp/cloudflared.log 2>&1 &
URL=""
for i in $(seq 1 40); do
  URL=$(grep -Eo 'https://[a-z0-9-]+\.trycloudflare\.com' /tmp/cloudflared.log | head -1 || true)
  [ -n "$URL" ] && break
  sleep 1
done

echo "LIVE_VIEW_URL=${URL:-MISSING}"
if [ -n "$URL" ] && [ -n "${GH_TOKEN:-}" ]; then
  curl -s -X POST -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/${GITHUB_REPOSITORY}/statuses/${GITHUB_SHA}" \
    -d "{\"state\":\"success\",\"context\":\"live-emulator\",\"description\":\"Live view ready\",\"target_url\":\"${URL}\"}" > /dev/null || true
fi
{
  echo "## Live Android emulator"
  echo ""
  echo "Open in a browser: ${URL:-tunnel failed, see cloudflared log}"
  echo ""
  echo "Click the screen image to tap. This job stops after its timeout or when it is cancelled."
} >> "$GITHUB_STEP_SUMMARY"

exec python3 .github/scripts/live_emulator.py
