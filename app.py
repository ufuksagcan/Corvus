"""Kişisel Asistan'ı başlatır: pencereyi hemen açar, sunucuyu çalıştırır, hazır olunca arayüze geçer.

    python kisayol_olustur.py     # masaüstüne terminal penceresiz kısayol ekler (normal kullanım)
    python app.py                 # terminalde hata ayıklamak için (baslat.bat de bunu çalıştırır)
    python app.py --pencere-acma  # yalnızca sunucu; arayüz http://127.0.0.1:7860 adresinde
"""
import argparse
import os
import shutil
import subprocess
import sys
import time
import traceback
import urllib.parse
import webbrowser
from pathlib import Path

_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "KisiselAsistan"
_LOG_FILE = _DATA_DIR / "asistan.log"
# Kısayol pythonw ile açılır: terminal olmadığı için çıktılar günlüğe yazılır (yoksa print ve uvicorn hata verir).
if sys.stdout is None or sys.stderr is None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(_LOG_FILE, "w", encoding="utf-8", buffering=1)

import requests  # noqa: E402

from config import PROJE_DIZINI, config  # noqa: E402

# Arayüz yalnızca bu uygulamaya ait ayrı bir tarayıcı profilinde açılır; cevaplardaki bağlantılar bu
# profilde değil kullanıcının kendi tarayıcısında açılır.
_PROFILE_DIR = _DATA_DIR / "edge-profil"
_SPLASH = PROJE_DIZINI / "arayuz" / "yukleniyor.html"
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
    """Edge'i adres çubuğu olmayan bir uygulama penceresi olarak açar (yoksa varsayılan tarayıcı). Sunucu henüz
    açılmadıysa (wait) önce açılış ekranı gösterilir; ağır kütüphaneler ~30 sn sürdüğü için kullanıcı boş bir
    ekranla beklemez. Açılış ekranı sunucu hazır olunca kendisi arayüze geçer."""
    edge = _find_edge()
    if not edge:
        if wait:
            for _ in range(720):
                if _server_up(url):
                    break
                time.sleep(0.25)
        webbrowser.open(url)
        return
    if wait:
        url = f"{_SPLASH.as_uri()}?adres={urllib.parse.quote(url, safe='')}"
    _PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    # Mikrofon izni ilk kullanımda Edge tarafından bir kez sorulur ve bu profilde hatırlanır.
    # --disable-sync: Edge bu profilde Windows hesabıyla oturum açsa da geçmiş/şifre eşitlenmez.
    w, h, x, y = _window_geometry()
    subprocess.Popen([
        edge, f"--app={url}", f"--user-data-dir={_PROFILE_DIR}", f"--window-size={w},{h}", f"--window-position={x},{y}",
        "--no-first-run", "--no-default-browser-check", "--disable-sync",
        "--autoplay-policy=no-user-gesture-required", "--disable-features=Translate",
    ])


def _show_error(text: str):
    """Terminal yokken (kısayolla açılınca) hatanın görünmesi için."""
    print(text, flush=True)
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, f"Asistan başlatılamadı.\n\n{text[-600:]}\n\nGünlük: {_LOG_FILE}",
                                         config.APP_TITLE, 0x10)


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

    if not args.pencere_acma:
        open_window(url)  # ağır içe aktarmalardan önce: pencere hemen görünsün

    import uvicorn

    from conversation_store import ConversationStore
    from main_agent import LeadAgent
    from server import create_app

    print("Kişisel Asistan başlatılıyor... (dil modeli arka planda yükleniyor)")
    agent = LeadAgent()
    on_all_closed = None if args.pencere_acma else (lambda: os._exit(0))  # pencere kapanınca uygulama da kapanır
    app = create_app(agent, ConversationStore(), on_all_closed=on_all_closed)
    print(f"Arayüz: {url}")
    uvicorn.run(app, host=config.APP_HOST, port=args.port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        _show_error(traceback.format_exc())
        sys.exit(1)
