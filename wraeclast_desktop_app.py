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
