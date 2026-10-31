"""Kişisel Asistan'ı başlatır: pencereyi hemen açar, sunucuyu çalıştırır, hazır olunca arayüze geçer.
Pencere kapatılınca asistan sağ alttaki bildirim alanında simge olarak bekler; simgeye tıklayınca pencere
yeniden açılır, simgenin menüsünden "Kapat" seçilince model dahil tamamen kapanır.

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


_INSTANCE_MUTEX = None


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


def _another_instance_running() -> bool:
    """Windows'ta adlandırılmış bir kilit (mutex) ile ikinci kopyayı yakalar. Model yüklenirken sunucu ~30 sn
    cevap vermediği için ``_server_up`` bunu göremiyor; simgeye iki kez tıklanınca ikinci kopya da pencere açıp
    modeli ikinci kez yüklemeye başlıyordu. Kilit süreç kapanınca Windows tarafından kendiliğinden bırakılır."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes

    global _INSTANCE_MUTEX  # süreç boyunca açık kalmalı
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    _INSTANCE_MUTEX = kernel32.CreateMutexW(None, False, "Local\\KisiselAsistan")
    return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS


def _app_windows() -> list:
    """Açık asistan pencereleri (açılış ekranı dahil)."""
    if os.name != "nt":
        return []
    try:
        import win32gui
    except ImportError:
        return []
    found = []

    def check(hwnd, _):
        if (win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == "Chrome_WidgetWin_1"
                and win32gui.GetWindowText(hwnd).startswith(config.APP_TITLE)):
            found.append(hwnd)

    win32gui.EnumWindows(check, None)
    return found


def _focus_existing_window() -> bool:
    """Açık bir asistan penceresi (açılış ekranı dahil) varsa öne getirir."""
    found = _app_windows()
    if not found:
        return False
    try:
        import win32con
        import win32gui
        if win32gui.IsIconic(found[0]):
            win32gui.ShowWindow(found[0], win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(found[0])
    except Exception:
        pass  # Windows bazen odağı başka uygulamaya vermeyi reddeder; pencere yine de açık
    return True


def _close_windows():
    try:
        import win32con
        import win32gui
        for hwnd in _app_windows():
            win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
    except Exception:
        pass


def show_window(url: str):
    """Bildirim alanındaki simgeye tıklanınca: pencere açıksa öne getirir, değilse açar. Model hâlâ
    yükleniyorsa açılış ekranı gösterilir."""
    if not _focus_existing_window():
        open_window(url, wait=not _server_up(url))


def shut_down():
    """Pencereler dahil her şeyi kapatır; dil modeli de süreçle birlikte bellekten (GPU'dan) çıkar."""
    print("Asistan kapatılıyor.", flush=True)
    _close_windows()
    os._exit(0)


def _open_window_count(url: str) -> int:
    try:
        return int(requests.get(url + "/api/durum", timeout=1).json().get("acik_pencere", 0))
    except (requests.RequestException, ValueError):
        return 0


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

    starting_elsewhere = _another_instance_running()
    if starting_elsewhere or _server_up(url):
        # Zaten çalışıyor ya da başlatılıyor: ikinci bir pencere açma, var olanı öne getir.
        if args.pencere_acma or _focus_existing_window():
            print("Asistan zaten açık.")
            return
        if _server_up(url) and _open_window_count(url) == 0:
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
    on_all_closed = None
    if not args.pencere_acma:
        from tepsi import tepsi_olustur

        # Pencere kapanınca asistan sağ alttaki simgede bekler; simgeden "Kapat" seçilince tamamen kapanır.
        # Simge eklenemezse eski davranış: pencere kapanınca uygulama da kapanır.
        tray = tepsi_olustur(config.APP_TITLE, ac=lambda: show_window(url), kapat=shut_down)
        on_all_closed = tray.pencere_kapandi if tray else shut_down
    app = create_app(agent, ConversationStore(), on_all_closed=on_all_closed)
    print(f"Arayüz: {url}")
    uvicorn.run(app, host=config.APP_HOST, port=args.port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        _show_error(traceback.format_exc())
        sys.exit(1)
