"""Windows masaüstü bağlantıları: Edge uygulama pencereleri, Corvus'un küçük penceresi, görev çubuğu simgesi
ve 'Hey Corvus'.

Küçük pencere ekranın sağ altında, görev çubuğunun hemen üstünde açılır; açılırken aşağıdan yukarı kayar,
içeriği de yumuşakça belirir (animasyon arayuz/mini.css'te). Aynı anda tek küçük pencere olur: zaten açıksa
öne getirilir.
"""
import os
import shutil
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

from config import PROJE_DIZINI, config

DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "KisiselAsistan"
# Arayüz yalnızca bu uygulamaya ait ayrı bir tarayıcı profilinde açılır; cevaplardaki bağlantılar bu
# profilde değil kullanıcının kendi tarayıcısında açılır.
_PROFILE_DIR = DATA_DIR / "edge-profil"
_SPLASH = PROJE_DIZINI / "arayuz" / "yukleniyor.html"
_ICON = PROJE_DIZINI / "arayuz" / "ikon.ico"
MINI_TITLE = "Corvus mini"   # arayuz/mini.html'in <title>'ı; pencere bu adla bulunur
_EDGE_CANDIDATES = [
    Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
]


def find_edge() -> str | None:
    for path in _EDGE_CANDIDATES:
        if path.exists():
            return str(path)
    return shutil.which("msedge")


def server_up(url: str) -> bool:
    try:
        return requests.get(url + "/api/durum", timeout=1).ok
    except requests.RequestException:
        return False


def _work_area() -> tuple[float, float, float, float, float]:
    """Ekranın kullanılabilir alanı (görev çubuğu hariç), ölçeklenmiş piksel: (sol, üst, sağ, alt, ölçek)."""
    try:
        import ctypes

        import win32api
        work = win32api.GetMonitorInfo(win32api.MonitorFromPoint((0, 0), 2))["Work"]
        scale = ctypes.windll.user32.GetDpiForSystem() / 96  # süreç DPI'dan habersizse 1 döner
        left, top, right, bottom = (v / scale for v in work)
        return left, top, right, bottom, scale
    except Exception:
        return 0, 0, 1366, 728, 1.0


def _window_geometry() -> tuple[int, int, int, int]:
    """Ekranın kullanılabilir alanına sığan ve ortalanan büyük pencere: (en, boy, x, y).
    Edge bu değerleri ölçeklenmiş (mantıksal) piksel olarak bekler; %125 ölçeklemede 860 piksel
    yüksekliğindeki pencere 1.075 fiziksel piksele çıkıp görev çubuğunun altında kalıyordu."""
    left, top, right, bottom, _ = _work_area()
    w, h = int(min(1200, (right - left) * 0.9)), int(min(860, (bottom - top) * 0.96))
    return w, h, int(left + (right - left - w) / 2), int(top + (bottom - top - h) / 2)


def _mini_geometry() -> tuple[int, int, int, int]:
    """Sağ altta, görev çubuğunun üstünde, kenarlardan 12 piksel içeride."""
    left, top, right, bottom, _ = _work_area()
    w, h = config.MINI_WIDTH, int(min(config.MINI_HEIGHT, (bottom - top) - 24))
    return w, h, int(right - w - 12), int(bottom - h - 12)


def _edge(url: str, w: int, h: int, x: int, y: int):
    _PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    # Mikrofon izni ilk kullanımda Edge tarafından bir kez sorulur ve bu profilde hatırlanır.
    # --disable-sync: Edge bu profilde Windows hesabıyla oturum açsa da geçmiş/şifre eşitlenmez.
    subprocess.Popen([
        find_edge(), f"--app={url}", f"--user-data-dir={_PROFILE_DIR}", f"--window-size={w},{h}",
        f"--window-position={x},{y}", "--no-first-run", "--no-default-browser-check", "--disable-sync",
        "--autoplay-policy=no-user-gesture-required", "--disable-features=Translate",
    ])


def open_window(url: str, wait: bool = True):
    """Edge'i adres çubuğu olmayan bir uygulama penceresi olarak açar (yoksa varsayılan tarayıcı). Sunucu henüz
    açılmadıysa (wait) önce açılış ekranı gösterilir; ağır kütüphaneler ~30 sn sürdüğü için kullanıcı boş bir
    ekranla beklemez. Açılış ekranı sunucu hazır olunca kendisi arayüze geçer."""
    if not find_edge():
        if wait:
            for _ in range(720):
                if server_up(url):
                    break
                time.sleep(0.25)
        webbrowser.open(url)
        return
    if wait:
        url = f"{_SPLASH.as_uri()}?adres={urllib.parse.quote(url, safe='')}"
    _edge(url, *_window_geometry())


# ---------------- Pencere bulma ve öne getirme (Win32) ----------------
def _find_hwnd(title: str) -> int | None:
    try:
        import win32gui
        hwnd = win32gui.FindWindow(None, title)
        return hwnd or None
    except Exception:
        return None


def _bring_to_front(hwnd: int):
    """Arka plandaki bir süreç Windows'ta pencereyi kendiliğinden öne getiremez ('Hey Corvus' anında Corvus
    arka planda); Alt tuşuna kısa bir basış bu kısıtı kaldırır, başka bir etkisi olmaz."""
    try:
        import win32api
        import win32con
        import win32gui
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32api.keybd_event(win32con.VK_MENU, 0, 0, 0)
        win32api.keybd_event(win32con.VK_MENU, 0, win32con.KEYEVENTF_KEYUP, 0)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        pass


def _is_foreground(hwnd: int) -> bool:
    try:
        import win32gui
        return win32gui.GetForegroundWindow() == hwnd
    except Exception:
        return False


def _slide_in(hwnd: int, w: int, h: int, x: int, y: int, duration: float = 0.22):
    """Pencereyi görev çubuğunun içinden yukarı kaydırarak yerine getirir (yavaşlayarak durur)."""
    try:
        import win32con
        import win32gui
        _, _, _, _, scale = _work_area()
        pw, ph, px, py = (int(v * scale) for v in (w, h, x, y))
        start_y, steps = py + int(48 * scale), 11
        flags = win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE
        for i in range(steps + 1):
            t = i / steps
            ease = 1 - (1 - t) ** 3
            win32gui.SetWindowPos(hwnd, 0, px, int(start_y + (py - start_y) * ease), pw, ph, flags)
            time.sleep(duration / steps)
    except Exception:
        pass


class Masaustu:
    """Küçük pencere, büyük pencere, görev çubuğu simgesi ve 'Hey Corvus'u yönetir.

    server.create_app'in döndürdüğü app.state'e bağlanır (bind): küçük pencerenin açık olup olmadığını ve
    ona mesaj (dinle/kapat) göndermeyi sunucu bilir."""

    def __init__(self, url: str, on_quit=None):
        self.url = url
        self.on_quit = on_quit or (lambda: os._exit(0))
        self.state = None
        self.tray = None
        self.wake = None
        self._lock = threading.Lock()
        self._opening_until = 0.0

    def bind(self, app_state):
        self.state = app_state

    # ---------------- Pencereler ----------------
    def ac(self, tur: str):
        if tur == "mini":
            self.mini_goster()
        else:
            self.tam_ac()

    def tam_ac(self):
        hwnd = _find_hwnd(config.APP_TITLE)
        if hwnd:
            _bring_to_front(hwnd)
        else:
            open_window(self.url, wait=False)

    def _mini_open(self) -> bool:
        return bool(self.state and self.state.mini_acik())

    def mini_goster(self, dinle: bool = False):
        with self._lock:
            hwnd = _find_hwnd(MINI_TITLE)
            if hwnd and self._mini_open():
                _bring_to_front(hwnd)
                if dinle:
                    self.state.mini_mesaj({"tip": "dinle"})
                return
            if time.monotonic() < self._opening_until:  # açılmakta: ikinci pencere açma
                return
            self._opening_until = time.monotonic() + 6
        if not find_edge():
            webbrowser.open(self.url + "/mini")
            return
        w, h, x, y = _mini_geometry()
        _edge(f"{self.url}/mini{'?dinle=1' if dinle else ''}", w, h, x, y)
        threading.Thread(target=self._place_mini, args=(w, h, x, y), daemon=True).start()

    def _place_mini(self, w, h, x, y):
        """Edge zaten açıksa yeni pencerenin boyut/konum bayraklarını her zaman uygulamıyor; pencere
        belirince yerine biz koyarız."""
        for _ in range(60):
            hwnd = _find_hwnd(MINI_TITLE)
            if hwnd:
                _slide_in(hwnd, w, h, x, y)
                _bring_to_front(hwnd)
                break
            time.sleep(0.1)
        self._opening_until = 0.0

    def mini_degistir(self):
        """Görev çubuğu simgesine tıklama: küçük pencere öndeyse kapatır, değilse açar/öne getirir."""
        hwnd = _find_hwnd(MINI_TITLE)
        if hwnd and self._mini_open() and _is_foreground(hwnd):
            self.state.mini_mesaj({"tip": "kapat"})
        else:
            self.mini_goster()

    # ---------------- Görev çubuğu simgesi ----------------
    def tepsi_baslat(self) -> bool:
        """Sağ alttaki bildirim alanına Corvus simgesini koyar. Başaramazsa False (pystray yok vb.)."""
        try:
            import pystray
            from PIL import Image
        except ImportError as e:
            print(f"Görev çubuğu simgesi kapalı ({e}). Kurmak için: pip install pystray", flush=True)
            return False
        try:
            image = Image.open(_ICON) if _ICON.exists() else Image.new("RGBA", (64, 64), "#c96442")
            menu = pystray.Menu(
                pystray.MenuItem("Corvus'u aç", lambda: self.mini_degistir(), default=True),
                pystray.MenuItem("Büyük pencere", lambda: self.tam_ac()),
                pystray.MenuItem("'Hey Corvus' ile aç", self._toggle_wake,
                                 checked=lambda _: bool(self.wake and not self.wake.durdu.is_set()),
                                 visible=config.WAKE_WORD),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Çıkış", self._quit),
            )
            self.tray = pystray.Icon("corvus", image, "Corvus", menu)
            threading.Thread(target=self.tray.run, daemon=True, name="tepsi").start()
            return True
        except Exception as e:
            print(f"Görev çubuğu simgesi açılamadı: {e}", flush=True)
            return False

    def _quit(self):
        if self.tray:
            self.tray.stop()
        self.on_quit()

    def _toggle_wake(self):
        if self.wake and not self.wake.durdu.is_set():
            self.wake.stop()
        else:
            self.uyandirma_baslat()

    # ---------------- Hey Corvus ----------------
    def uyandirma_baslat(self):
        try:
            from uyandirma import Uyandirma
            self.wake = Uyandirma(lambda _ifade: self.mini_goster(dinle=True)).start()
        except Exception as e:
            print(f"'Hey Corvus' başlatılamadı: {e}", flush=True)
