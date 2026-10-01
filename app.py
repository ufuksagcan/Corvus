"""Kişisel Asistan'ı başlatır: sunucuyu çalıştırır ve arayüzü Edge'in uygulama penceresinde açar.

    python app.py                 # normal kullanım (baslat.bat de bunu çalıştırır)
    python app.py --pencere-acma  # yalnızca sunucu; arayüz http://127.0.0.1:7860 adresinde
"""
import argparse
import os
import shutil
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

import requests

from config import config

# Arayüz yalnızca bu uygulamaya ait ayrı bir tarayıcı profilinde açılır; cevaplardaki bağlantılar bu
# profilde değil kullanıcının kendi tarayıcısında açılır.
_PROFILE_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "KisiselAsistan" / "edge-profil"
_EDGE_CANDIDATES = [
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
]


def _find_edge() -> str | None:
    for path in _EDGE_CANDIDATES:
        if path.exists():
            return str(path)
    return shutil.which("msedge")


def _server_up(url: str) -> bool:
    try:
        return requests.get(url + "/api/durum", timeout=1).ok
    except requests.RequestException:
        return False


def _window_geometry() -> tuple[int, int, int, int]:
    """Ekranın kullanılabilir alanına (görev çubuğu hariç) sığan ve ortalanan pencere: (en, boy, x, y).
    Edge bu değerleri ölçeklenmiş (mantıksal) piksel olarak bekler; %125 ölçeklemede 860 piksel
    yüksekliğindeki pencere 1.075 fiziksel piksele çıkıp görev çubuğunun altında kalıyordu."""
    try:
        import ctypes

        import win32api
        work = win32api.GetMonitorInfo(win32api.MonitorFromPoint((0, 0), 2))["Work"]
        scale = ctypes.windll.user32.GetDpiForSystem() / 96  # süreç DPI'dan habersizse 1 döner
        left, top, right, bottom = (v / scale for v in work)
    except Exception:
        left, top, right, bottom = 0, 0, 1366, 728
    w, h = int(min(1200, (right - left) * 0.9)), int(min(860, (bottom - top) * 0.96))
    return w, h, int(left + (right - left - w) / 2), int(top + (bottom - top - h) / 2)


def open_window(url: str, wait: bool = True):
    """Edge'i adres çubuğu olmayan bir uygulama penceresi olarak açar (yoksa varsayılan tarayıcı)."""
    if wait:
        for _ in range(120):
            if _server_up(url):
                break
            time.sleep(0.25)
    edge = _find_edge()
    if not edge:
        webbrowser.open(url)
        return
    _PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    # Mikrofon izni ilk kullanımda Edge tarafından bir kez sorulur ve bu profilde hatırlanır.
    # --disable-sync: Edge bu profilde Windows hesabıyla oturum açsa da geçmiş/şifre eşitlenmez.
    w, h, x, y = _window_geometry()
    subprocess.Popen([
        edge, f"--app={url}", f"--user-data-dir={_PROFILE_DIR}", f"--window-size={w},{h}", f"--window-position={x},{y}",
        "--no-first-run", "--no-default-browser-check", "--disable-sync",
        "--autoplay-policy=no-user-gesture-required", "--disable-features=Translate",
    ])


def main():
    parser = argparse.ArgumentParser(description="Kişisel Asistan")
    parser.add_argument("--pencere-acma", action="store_true", help="arayüz penceresini açma, yalnızca sunucuyu çalıştır")
    parser.add_argument("--port", type=int, default=config.APP_PORT)
    args = parser.parse_args()
    url = f"http://{config.APP_HOST}:{args.port}"

    if _server_up(url):  # zaten çalışıyorsa yalnızca yeni bir pencere aç
        print("Asistan zaten çalışıyor, pencere açılıyor.")
        open_window(url, wait=False)
        return

    import uvicorn

    from conversation_store import ConversationStore
    from main_agent import LeadAgent
    from server import create_app

    print("Kişisel Asistan başlatılıyor... (dil modeli arka planda yükleniyor)")
    agent = LeadAgent()
    on_all_closed = None if args.pencere_acma else (lambda: os._exit(0))  # pencere kapanınca uygulama da kapanır
    app = create_app(agent, ConversationStore(), on_all_closed=on_all_closed)
    if not args.pencere_acma:
        threading.Thread(target=open_window, args=(url,), daemon=True).start()
    print(f"Arayüz: {url}")
    uvicorn.run(app, host=config.APP_HOST, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
