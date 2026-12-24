import base64
import io
import json
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from string import Template

# Optional desktop/hotkey dependencies (gracefully degrade if missing)
try:
    import webview
    HAS_WEBVIEW = True
except ImportError:
    HAS_WEBVIEW = False

try:
    import keyboard
    HAS_KEYBOARD = True
except ImportError:
    HAS_KEYBOARD = False

try:
    from PIL import ImageGrab
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

APP_NAME = "Wraeclast Craft Analyzer — PoE2"
PORT = 48123
CONFIG_FILE = Path("config.json")
DEFAULT_CONFIG = {
    "gemini_api_key": "",
    "hotkey": "ctrl+shift+c",
}

# Shared in-memory state for hotkey-captured screenshots
STATE = {
    "latest_screenshot_b64": None,
    "screenshot_id": 0,
    "last_capture_time": 0,
    "hotkey_handle": None,
    "hotkey_status": "inactive",
}
STATE_LOCK = threading.Lock()

HTML_TEMPLATE = Template("\n".join([
    '<!DOCTYPE html>',
    '<html lang="en">',
    '<head>',
    '  <meta charset="UTF-8" />',
    '  <meta name="viewport" content="width=device-width, initial-scale=1.0" />',
    '  <title>$app_name</title>',
    '  <script src="https://cdn.tailwindcss.com"></script>',
    '  <script crossorigin src="https://unpkg.com/react@18/umd/react.production.min.js"></script>',
    '  <script crossorigin src="https://unpkg.com/react-dom@18/umd/react-dom.production.min.js"></script>',
    '  <script src="https://unpkg.com/@babel/standalone/babel.min.js"></script>',
    '  <script src="https://unpkg.com/lucide@latest"></script>',
    '  <style>',
    '    body {',
    '      background-color: #0b0b0e;',
    '      color: #e5e7eb;',
    '      margin: 0;',
    '      font-family: ui-sans-serif, system-ui, -apple-system, BlinkMacSystemFont, sans-serif;',
    '    }',
    '    #wraeclast-desktop-bar {',
    '      position: fixed;',
    '      right: 16px;',
    '      bottom: 16px;',
    '      z-index: 9999;',
    '      background: rgba(18, 18, 24, 0.94);',
    '      border: 1px solid #3f3622;',
    '      box-shadow: 0 10px 30px rgba(0,0,0,0.65);',
    '      border-radius: 10px;',
    '      padding: 10px 12px;',
    '      display: flex;',
    '      flex-wrap: wrap;',
    '      align-items: center;',
    '      gap: 8px;',
    '      font-size: 12px;',
    '      backdrop-filter: blur(8px);',
    '    }',
    '    #wraeclast-desktop-bar input {',
    '      background: #0b0b0e;',
    '      border: 1px solid #3f3622;',
    '      color: #f3f4f6;',
    '      border-radius: 6px;',
    '      padding: 4px 8px;',
    '      font-size: 12px;',
    '    }',
    '    #wraeclast-desktop-bar button {',
    '      background: #b58d3d;',
    '      color: #0b0b0e;',
    '      font-weight: 700;',
    '      border: none;',
    '      border-radius: 6px;',
    '      padding: 5px 10px;',
    '      cursor: pointer;',
    '    }',
    '    #wraeclast-desktop-bar button:hover {',
    '      background: #d4aa55;',
    '    }',
    '  </style>',
    '</head>',
    '<body>',
    '  <div id="root"></div>',
    '  <div id="wraeclast-desktop-bar">',
    '    <span style="color:#d4aa55;font-weight:700;">Desktop Settings</span>',
    '    <input id="cfg-key" type="password" placeholder="Gemini API Key" style="width:170px;" />',
    '    <input id="cfg-hotkey" type="text" placeholder="Hotkey (e.g. ctrl+shift+c)" style="width:140px;" />',
    '    <button id="cfg-save">Save</button>',
    '    <span id="cfg-status" style="color:#9ca3af;"></span>',
    '  </div>',
    '  <script>',
    '    window.__WRAECLAST_GEMINI_KEY__ = $key_js;',
    '    window.__WRAECLAST_HOTKEY__ = $hotkey_js;',
    '    window.__WRAECLAST_HOTKEY_STATUS__ = $status_js;',
    '',
    '    const _origFetch = window.fetch;',
    '    window.fetch = function(input, init) {',
    '      let url = typeof input === "string" ? input : (input && input.url ? input.url : "");',
    '      if (url.includes("generativelanguage.googleapis.com") && window.__WRAECLAST_GEMINI_KEY__) {',
    '        if (url.includes("key=")) {',
    '          url = url.replace(/key=[^&]*/, "key=" + encodeURIComponent(window.__WRAECLAST_GEMINI_KEY__));',
    '        } else {',
    '          url += (url.includes("?") ? "&" : "?") + "key=" + encodeURIComponent(window.__WRAECLAST_GEMINI_KEY__);',
    '        }',
    '        input = typeof input === "string" ? url : new Request(url, input);',
    '      }',
    '      return _origFetch(input, init);',
    '    };',
    '',
    '    const keyInput = document.getElementById("cfg-key");',
    '    const hotkeyInput = document.getElementById("cfg-hotkey");',
    '    const statusEl = document.getElementById("cfg-status");',
    '    keyInput.value = window.__WRAECLAST_GEMINI_KEY__;',
    '    hotkeyInput.value = window.__WRAECLAST_HOTKEY__;',
    '    statusEl.textContent = window.__WRAECLAST_HOTKEY_STATUS__;',
    '',
    '    document.getElementById("cfg-save").addEventListener("click", async () => {',
    '      const payload = {',
    '        gemini_api_key: keyInput.value.trim(),',
    '        hotkey: hotkeyInput.value.trim()',
    '      };',
    '      try {',
    '        const res = await _origFetch("/api/config", {',
    '          method: "POST",',
    '          headers: { "Content-Type": "application/json" },',
    '          body: JSON.stringify(payload)',
    '        });',
    '        const data = await res.json();',
    '        window.__WRAECLAST_GEMINI_KEY__ = data.gemini_api_key;',
    '        window.__WRAECLAST_HOTKEY__ = data.hotkey;',
    '        statusEl.textContent = "Saved (" + data.hotkey_status + ")";',
    '      } catch (err) {',
    '        statusEl.textContent = "Save failed";',
    '      }',
    '    });',
    '',
    '    let lastScreenshotId = 0;',
    '    setInterval(async () => {',
    '      try {',
    '        const res = await _origFetch("/api/screenshot?since=" + lastScreenshotId);',
    '        if (!res.ok) return;',
    '        const data = await res.json();',
    '        if (data.has_new && data.image_b64) {',
    '          lastScreenshotId = data.screenshot_id;',
    '          statusEl.textContent = "Captured #" + lastScreenshotId;',
    '          const binStr = atob(data.image_b64);',
    '          const bytes = new Uint8Array(binStr.length);',
    '          for (let i = 0; i < binStr.length; i++) bytes[i] = binStr.charCodeAt(i);',
    '          const blob = new Blob([bytes], { type: "image/png" });',
    '          const file = new File([blob], "poe2_hotkey_capture.png", { type: "image/png" });',
    '          const dt = new DataTransfer();',
    '          dt.items.add(file);',
    '          const pasteEvent = new ClipboardEvent("paste", {',
    '            clipboardData: dt,',
    '            bubbles: true,',
    '            cancelable: true',
    '          });',
    '          window.dispatchEvent(pasteEvent);',
    '          document.dispatchEvent(pasteEvent);',
    '        }',
    '      } catch (e) {}',
    '    }, 800);',
    '  </script>',
    '  <script type="text/babel">',
    '$safe_jsx',
    '  </script>',
    '</body>',
    '</html>',
]))


def resource_path(relative_path: str) -> Path:
    """Resolve resource path for both normal Python execution and PyInstaller bundles."""
    if hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / relative_path
    return Path(__file__).resolve().parent / relative_path


def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            merged = DEFAULT_CONFIG.copy()
            merged.update(data)
            return merged
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()


def save_config(cfg: dict) -> None:
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def capture_screen_base64() -> str | None:
    if not HAS_PIL:
        return None
    try:
        img = ImageGrab.grab()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as exc:
        print(f"[Hotkey] Screen capture failed: {exc}")
        return None


def on_hotkey_triggered() -> None:
    print("[Hotkey] Triggered screenshot capture...")
    b64 = capture_screen_base64()
    if b64:
        with STATE_LOCK:
            STATE["latest_screenshot_b64"] = b64
            STATE["screenshot_id"] += 1
            STATE["last_capture_time"] = time.time()
        print(f"[Hotkey] Captured screenshot #{STATE['screenshot_id']}")


def register_hotkey(hotkey_str: str) -> str:
    if not HAS_KEYBOARD:
        STATE["hotkey_status"] = "missing_keyboard_lib"
        return STATE["hotkey_status"]

    with STATE_LOCK:
        old_handle = STATE.get("hotkey_handle")
        if old_handle is not None:
            try:
                keyboard.remove_hotkey(old_handle)
            except Exception:
                pass
            STATE["hotkey_handle"] = None

        hotkey_str = (hotkey_str or "").strip()
        if not hotkey_str:
            STATE["hotkey_status"] = "disabled"
            return STATE["hotkey_status"]

        try:
            handle = keyboard.add_hotkey(hotkey_str, on_hotkey_triggered)
            STATE["hotkey_handle"] = handle
            STATE["hotkey_status"] = f"active:{hotkey_str}"
            print(f"[Hotkey] Registered global hotkey: {hotkey_str}")
        except Exception as exc:
            STATE["hotkey_status"] = f"error:{exc}"
            print(f"[Hotkey] Failed to register '{hotkey_str}': {exc}")

        return STATE["hotkey_status"]


def build_host_html(jsx_code: str, config: dict) -> str:
    safe_jsx = jsx_code.replace("</script>", "<\\/script>")
    return HTML_TEMPLATE.safe_substitute(
        app_name=APP_NAME,
        key_js=json.dumps(config.get("gemini_api_key", "")),
        hotkey_js=json.dumps(config.get("hotkey", "ctrl+shift+c")),
        status_js=json.dumps(STATE.get("hotkey_status", "inactive")),
        safe_jsx=safe_jsx,
    )


class AppRequestHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, payload: dict, status: int = 200):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index.html"):
            jsx_path = resource_path("poe2_craft_analyzer.jsx")
            if not jsx_path.exists():
                self.send_response(404)
                self.end_headers()
                self.wfile.write(b"poe2_craft_analyzer.jsx not found.")
                return
            jsx_code = jsx_path.read_text(encoding="utf-8")
            html = build_host_html(jsx_code, load_config()).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return

        if self.path.startswith("/api/config"):
            cfg = load_config()
            cfg["hotkey_status"] = STATE.get("hotkey_status", "inactive")
            self._send_json(cfg)
            return

        if self.path.startswith("/api/screenshot"):
            since_id = 0
            if "since=" in self.path:
                try:
                    since_id = int(self.path.split("since=")[1].split("&")[0])
                except ValueError:
                    since_id = 0

            with STATE_LOCK:
                if STATE["screenshot_id"] > since_id and STATE["latest_screenshot_b64"]:
                    self._send_json({
                        "has_new": True,
                        "screenshot_id": STATE["screenshot_id"],
                        "image_b64": STATE["latest_screenshot_b64"],
                    })
                else:
                    self._send_json({
                        "has_new": False,
                        "screenshot_id": STATE["screenshot_id"],
                    })
            return

        self.send_response(404)
        self.end_headers()

    def do_POST(self):
        if self.path == "/api/config":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
            try:
                incoming = json.loads(raw)
            except json.JSONDecodeError:
                self._send_json({"error": "Invalid JSON"}, status=400)
                return

            cfg = load_config()
            if "gemini_api_key" in incoming:
                cfg["gemini_api_key"] = str(incoming["gemini_api_key"]).strip()
            if "hotkey" in incoming:
                cfg["hotkey"] = str(incoming["hotkey"]).strip()
            save_config(cfg)

            status = register_hotkey(cfg["hotkey"])
            cfg["hotkey_status"] = status
            self._send_json(cfg)
            return

        self.send_response(404)
        self.end_headers()


def start_server():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), AppRequestHandler)
    print(f"[{APP_NAME}] Server running at http://127.0.0.1:{PORT}")
    server.serve_forever()


def main():
    cfg = load_config()
    register_hotkey(cfg.get("hotkey", "ctrl+shift+c"))

    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()

    url = f"http://127.0.0.1:{PORT}"
    if HAS_WEBVIEW:
        webview.create_window(APP_NAME, url, width=1360, height=880, min_size=(1000, 680))
        webview.start()
    else:
        print("pywebview not installed — opening in default browser...")
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            print("\nShutting down.")


if __name__ == "__main__":
    main()