#!/usr/bin/env python3
"""Live browser view and control for the Android emulator running in this job.

Serves a small page that shows the phone screen (ADB screenshots), sends taps
when the screen image is clicked, plus Back/Home/Recents/Enter keys and a text
field. Uses only the Python standard library and adb.
"""
import http.server
import os
import re
import subprocess
import threading
import time
import urllib.parse

PORT = int(os.environ.get("LIVE_PORT", "8765"))
CACHE_SECONDS = 0.3
_lock = threading.Lock()
_cache = {"at": 0.0, "png": b""}


def adb(*args, timeout=25):
    try:
        return subprocess.run(["adb", *args], capture_output=True, timeout=timeout).stdout
    except Exception:
        return b""


def screenshot():
    with _lock:
        now = time.time()
        if _cache["png"] and now - _cache["at"] < CACHE_SECONDS:
            return _cache["png"]
        data = adb("exec-out", "screencap", "-p")
        if data[:4] == b"\x89PNG":
            _cache["at"] = time.time()
            _cache["png"] = data
        return _cache["png"]


def clamp(value, lo, hi):
    try:
        return max(lo, min(hi, int(float(value))))
    except Exception:
        return lo


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no">
<title>Live Android Emulator</title>
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; }
  body { margin: 0; background: #0b1020; color: #e5e7eb; font-family: system-ui, -apple-system, sans-serif; display: flex; flex-direction: column; align-items: center; min-height: 100vh; }
  header { display: flex; gap: 8px; align-items: center; padding: 10px 12px; width: 100%; max-width: 520px; }
  header h1 { font-size: 14px; margin: 0 auto 0 0; font-weight: 600; }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: #22c55e; display: inline-block; margin-right: 6px; }
  #fps { font-size: 11px; color: #9ca3af; }
  .bar { display: flex; gap: 8px; justify-content: center; padding: 0 12px 8px; width: 100%; max-width: 520px; }
  button { background: #1f2937; color: #e5e7eb; border: 1px solid #374151; border-radius: 8px; padding: 8px 12px; font-size: 13px; cursor: pointer; }
  button:active { background: #374151; }
  #screenWrap { position: relative; width: 100%; max-width: 430px; padding: 0 8px; }
  #screen { width: 100%; height: auto; display: block; border-radius: 14px; border: 1px solid #1f2937; background: #000; touch-action: manipulation; cursor: crosshair; -webkit-user-select: none; user-select: none; }
  #status { font-size: 11px; color: #9ca3af; text-align: center; width: 100%; padding: 8px 0; }
  form { display: flex; gap: 8px; width: 100%; max-width: 520px; padding: 0 12px 12px; }
  input { flex: 1; min-width: 0; background: #111827; color: #e5e7eb; border: 1px solid #374151; border-radius: 8px; padding: 8px 10px; font-size: 14px; }
</style>
</head>
<body>
<header><h1><span class="dot"></span>Live Android Emulator</h1><span id="fps"></span></header>
<div class="bar">
  <button type="button" onclick="cmd('/key?k=back')">&#9664; Back</button>
  <button type="button" onclick="cmd('/key?k=home')">Home</button>
  <button type="button" onclick="cmd('/key?k=recents')">Recents</button>
  <button type="button" onclick="cmd('/key?k=enter')">Enter</button>
</div>
<div id="screenWrap"><img id="screen" alt="phone screen"></div>
<form onsubmit="sendText(event)">
  <input id="txt" placeholder="Type text into the phone" autocomplete="off">
  <button type="submit">Send</button>
</form>
<div id="status">Connecting...</div>
<script>
var img = document.getElementById('screen');
var lastUrl = '';
var lastW = 0, lastH = 0;
var frames = 0, t0 = performance.now();
async function refresh() {
  try {
    var r = await fetch('/screen.png?t=' + Date.now(), { cache: 'no-store' });
    if (r.ok) {
      var blob = await r.blob();
      var url = URL.createObjectURL(blob);
      await new Promise(function (res) { img.onload = res; img.onerror = res; img.src = url; });
      if (lastUrl) URL.revokeObjectURL(lastUrl);
      lastUrl = url;
      lastW = img.naturalWidth; lastH = img.naturalHeight;
      frames++;
      var now = performance.now();
      if (now - t0 > 2000) {
        document.getElementById('fps').textContent = (frames * 1000 / (now - t0)).toFixed(1) + ' fps';
        frames = 0; t0 = now;
      }
      document.getElementById('status').textContent = 'LIVE - click the screen to tap - ' + lastW + ' x ' + lastH;
    }
  } catch (e) {
    document.getElementById('status').textContent = 'reconnecting...';
  }
  setTimeout(refresh, 60);
}
img.addEventListener('pointerdown', function (ev) {
  ev.preventDefault();
  if (!lastW || !lastH) return;
  var rect = img.getBoundingClientRect();
  var x = Math.round((ev.clientX - rect.left) / rect.width * lastW);
  var y = Math.round((ev.clientY - rect.top) / rect.height * lastH);
  fetch('/tap?x=' + x + '&y=' + y).catch(function () {});
});
function cmd(path) { fetch(path).catch(function () {}); }
function sendText(ev) {
  ev.preventDefault();
  var el = document.getElementById('txt');
  if (!el.value) return;
  fetch('/text?q=' + encodeURIComponent(el.value)).then(function () { el.value = ''; }).catch(function () {});
}
refresh();
</script>
</body>
</html>
"""


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(url.query)
        p = url.path
        if p in ("/", "/index.html"):
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if p == "/screen.png":
            data = screenshot()
            if not data:
                return self._send(503, "no frame", "text/plain")
            return self._send(200, data, "image/png")
        if p == "/tap":
            x = clamp(q.get("x", ["0"])[0], 0, 4096)
            y = clamp(q.get("y", ["0"])[0], 0, 4096)
            adb("shell", "input", "tap", str(x), str(y))
            return self._send(200, '{"ok":true}', "application/json")
        if p == "/key":
            keys = {
                "back": "KEYCODE_BACK",
                "home": "KEYCODE_HOME",
                "recents": "KEYCODE_APP_SWITCH",
                "enter": "KEYCODE_ENTER",
                "wakeup": "KEYCODE_WAKEUP",
            }
            k = keys.get(q.get("k", ["back"])[0])
            if k:
                adb("shell", "input", "keyevent", k)
            return self._send(200, '{"ok":true}', "application/json")
        if p == "/text":
            text = q.get("q", [""])[0][:200]
            safe = re.sub(r"[^A-Za-z0-9 .,_@#:/=+-]", "", text).replace(" ", "%s")
            if safe:
                adb("shell", "input", "text", safe)
            return self._send(200, '{"ok":true}', "application/json")
        if p == "/swipe":
            x1 = clamp(q.get("x1", ["0"])[0], 0, 4096)
            y1 = clamp(q.get("y1", ["0"])[0], 0, 4096)
            x2 = clamp(q.get("x2", ["0"])[0], 0, 4096)
            y2 = clamp(q.get("y2", ["0"])[0], 0, 4096)
            adb("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), "300")
            return self._send(200, '{"ok":true}', "application/json")
        return self._send(404, "not found", "text/plain")


def main():
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"live viewer listening on http://127.0.0.1:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
