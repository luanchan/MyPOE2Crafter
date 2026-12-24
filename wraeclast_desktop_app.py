import base64
import io
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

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
    # Escape backticks/closing script tags safely for embedding JSX in Babel script
    safe_jsx = jsx_code.replace("</script>", "<\\/script>")
    # Ensure the React app can pick up the saved Gemini key automatically
    key_js = json.dumps(config.get("gemini_api_key", ""))
    hotkey_js = json.dumps(config.get("hotkey", "ctrl+shift+c"))
    status_js = json.dumps(STATE.get("hotkey_status", "inactive"))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{APP_NAME}</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <script crossorigin src="https://unpkg.com/react@18/umd/react.production.min.js"></script>
  <script crossorigin src="https://unpkg.com/react-dom@18/umd/react-dom.production.min.js"></script>
  <script src="https://unpkg.com/@babel/standalone/babel.min.js"></script>
  <script src="https://unpkg.com/lucide@latest"></script>
  <style>
    body {{