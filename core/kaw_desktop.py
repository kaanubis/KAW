"""KaAnubis Audio Workbench (KAW) — Cross-Platform Native Desktop Shell.

- Windows: standalone WebView2 window (`edgechromium`), zero console, optional System Tray.
- Linux: standalone WebKit2GTK window (`gtk`), optional AppIndicator/Tray, automatic fallback
  to default web browser when GTK/WebKit2GTK or display server is unavailable.
- Launches or attaches to local KAW FastAPI Core (http://127.0.0.1:8765).
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from platform_utils import IS_WINDOWS, subproc_kwargs, venv_python

try:
    import webview  # type: ignore
except Exception:
    webview = None  # type: ignore

try:
    import pystray  # type: ignore
    from PIL import Image, ImageDraw  # type: ignore
except Exception:
    pystray = None  # type: ignore
    Image = None  # type: ignore
    ImageDraw = None  # type: ignore

CORE_DIR = Path(__file__).resolve().parent
BASE_DIR = CORE_DIR.parent if CORE_DIR.name == "core" else CORE_DIR
CONFIG_PATH = BASE_DIR / "kaw_config.json"
API_BASE = "http://127.0.0.1:8765"


def load_desktop_cfg() -> dict[str, Any]:
    port = 8765
    try:
        if CONFIG_PATH.exists():
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8-sig"))
            net = data.get("network") or {}
            try:
                p = int(net.get("port", 8765))
                if 1024 <= p <= 65535:
                    port = p
            except (TypeError, ValueError):
                port = 8765
            return {
                "lan_enabled": bool(net.get("lan_enabled", False)),
                "port": port,
                "tray_enabled": bool((data.get("desktop") or {}).get("tray_enabled", False)),
                "minimize_to_tray_on_close": (data.get("desktop") or {}).get("minimize_to_tray_on_close", True) is not False,
            }
    except Exception:
        pass
    return {"lan_enabled": False, "port": port, "tray_enabled": False, "minimize_to_tray_on_close": True}


def get_api_base() -> str:
    return f"http://127.0.0.1:{load_desktop_cfg()['port']}"


def is_server_alive(timeout: float = 0.6) -> bool:
    try:
        with urllib.request.urlopen(f"{get_api_base()}/api/system/health", timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def is_bot_running() -> bool:
    try:
        with urllib.request.urlopen(f"{get_api_base()}/api/bot/status", timeout=0.8) as r:
            if r.status == 200:
                return bool(json.loads(r.read().decode("utf-8")).get("running"))
    except Exception:
        pass
    return False


def create_kaw_icon_image(size: int = 64) -> Any:
    """Generate a crisp dark-void + cyan laser waveform icon for the System Tray."""
    img = Image.new("RGBA", (size, size), (5, 7, 10, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle([2, 2, size - 3, size - 3], outline=(0, 229, 255, 255), width=2)
    bars = [0.22, 0.55, 0.85, 0.42, 0.92, 0.65, 0.30]
    bw = max(3, (size - 20) // (len(bars) * 2 - 1))
    mid = size // 2
    x = 10
    for b in bars:
        half_h = int((size * 0.36) * b)
        draw.rectangle([x, mid - half_h, x + bw, mid + half_h], fill=(0, 229, 255, 255))
        x += bw * 2
    return img


class KawDesktopApp:
    def __init__(self) -> None:
        self.server_proc: subprocess.Popen | None = None
        self.owns_server = False
        self.window: Any = None
        self.tray_icon: Any = None
        self.tray_thread: threading.Thread | None = None
        self.force_quit = False
        self.stop_watcher = threading.Event()

    def ensure_server(self) -> None:
        if is_server_alive(0.6):
            self.owns_server = False
            return

        cfg = load_desktop_cfg()
        bind_host = "0.0.0.0" if cfg["lan_enabled"] else "127.0.0.1"
        port = str(cfg["port"])
        py_exe = venv_python(BASE_DIR / "env_core", windowless=True)
        if not py_exe.exists():
            py_exe = Path(sys.executable)

        env = os.environ.copy()
        env["PYTHONUTF8"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        bin_dir = BASE_DIR / "bin"
        if bin_dir.exists():
            env["PATH"] = str(bin_dir) + os.pathsep + env.get("PATH", "")

        self.server_proc = subprocess.Popen(
            [str(py_exe), "-m", "uvicorn", "app:app", "--app-dir", str(CORE_DIR), "--host", bind_host, "--port", port],
            cwd=str(BASE_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            **subproc_kwargs(new_session=True),
        )
        self.owns_server = True

        # Wait up to 15s for FastAPI to come online
        for _ in range(75):
            if is_server_alive(0.4):
                break
            time.sleep(0.2)

    def start_tray(self) -> None:
        if self.tray_icon is not None or pystray is None or Image is None:
            return

        def on_open(icon: Any, item: Any) -> None:
            if self.window:
                try:
                    self.window.show()
                    self.window.restore()
                except Exception:
                    pass

        def on_reload(icon: Any, item: Any) -> None:
            if self.window:
                try:
                    self.window.load_url(f"{get_api_base()}/?_r={int(time.time())}")
                except Exception:
                    pass

        def on_quit(icon: Any, item: Any) -> None:
            self.force_quit = True
            self.stop_tray()
            if self.window:
                try:
                    self.window.destroy()
                except Exception:
                    pass

        try:
            menu = pystray.Menu(
                pystray.MenuItem("Open KAW Studio", on_open, default=True),
                pystray.MenuItem("Reload UI", on_reload),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Exit (Stop KAW)", on_quit),
            )
            icon = pystray.Icon("KAW", create_kaw_icon_image(64), "KaAnubis Audio Workbench (KAW)", menu)
            self.tray_icon = icon
            self.tray_thread = threading.Thread(target=icon.run, daemon=True)
            self.tray_thread.start()
        except Exception:
            self.tray_icon = None

    def stop_tray(self) -> None:
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
            self.tray_icon = None

    def watch_tray_config(self) -> None:
        while not self.stop_watcher.is_set():
            cfg = load_desktop_cfg()
            if cfg["tray_enabled"] and self.tray_icon is None:
                self.start_tray()
            elif not cfg["tray_enabled"] and self.tray_icon is not None:
                self.stop_tray()
            self.stop_watcher.wait(1.5)

    def on_closing(self) -> bool:
        if self.force_quit:
            return True
        cfg = load_desktop_cfg()
        if cfg["tray_enabled"] and cfg["minimize_to_tray_on_close"] and self.tray_icon is not None:
            if self.window:
                try:
                    self.window.hide()
                except Exception:
                    pass
            return False  # Cancel close -> keep running in tray
        return True

    def shutdown_backend(self) -> None:
        self.stop_watcher.set()
        self.stop_tray()
        if self.owns_server:
            if not self.force_quit and is_bot_running():
                return
            try:
                req = urllib.request.Request(
                    f"{get_api_base()}/api/system/shutdown?keep_bot=false",
                    method="POST",
                )
                urllib.request.urlopen(req, timeout=1.5)
            except Exception:
                if self.server_proc and self.server_proc.poll() is None:
                    self.server_proc.terminate()

    def _run_browser_fallback(self) -> None:
        api_url = get_api_base()
        print(f"[KAW] Native WebView unavailable — running in browser mode at {api_url}")
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or IS_WINDOWS:
            try:
                webbrowser.open(api_url)
            except Exception:
                pass
        if not self.owns_server:
            return
        print("[KAW] Press Ctrl+C to stop KAW Core.")
        try:
            if self.server_proc:
                self.server_proc.wait()
        except KeyboardInterrupt:
            pass
        finally:
            self.shutdown_backend()

    def run(self) -> None:
        self.ensure_server()

        has_display = IS_WINDOWS or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
        if webview is None or not has_display:
            self._run_browser_fallback()
            return

        webview.settings["ALLOW_DOWNLOADS"] = True

        self.window = webview.create_window(
            title="KaAnubis Audio Workbench (KAW)",
            url=get_api_base(),
            width=1420,
            height=900,
            min_size=(880, 600),
            background_color="#05070A",
            text_select=True,
        )
        self.window.events.closing += self.on_closing

        watcher = threading.Thread(target=self.watch_tray_config, daemon=True)
        watcher.start()

        gui_backend = "edgechromium" if IS_WINDOWS else "gtk"
        try:
            webview.start(gui=gui_backend, debug=False)
        except Exception as exc:
            print(f"[KAW] WebView ({gui_backend}) failed: {exc}")
            self.stop_watcher.set()
            self.stop_tray()
            self._run_browser_fallback()
            return
        finally:
            self.shutdown_backend()


if __name__ == "__main__":
    os.chdir(BASE_DIR)
    if not IS_WINDOWS:
        signal.signal(signal.SIGINT, signal.SIG_DFL)
    KawDesktopApp().run()
