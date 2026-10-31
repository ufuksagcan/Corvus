"""Ekranı görme ve kontrol etme — kullanıcının faresine ve klavyesine dokunmadan.

Penceredeki butonlar, metin kutuları ve bağlantılar Windows UI Automation (erişilebilirlik ağacı) ile
okunur ve yine onunla kullanılır: bir düğmeye "tıklamak" düğmenin kendi komutunu çalıştırmak, bir metin
kutusuna "yazmak" metni doğrudan kutuya koymaktır. Bu yüzden asistanın çalıştığı pencerenin öne gelmesi
gerekmez; kullanıcı bu sırada başka bir pencerede fareyi ve klavyeyi kullanmaya devam edebilir.
UIA'nın göremediği şeyler için yazı tanıma (OCR), o da bulamazsa görme modeli kullanılır; bunlara
pencereye gönderilen fare mesajıyla tıklanır (gerçek imleç yine kıpırdamaz).
"""
import ctypes
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

import pyautogui
from PIL import Image, ImageDraw, ImageFont

from config import config

# Asistan fareyi kullanmaz ama fareyi ekranın bir köşesine götürmek hâlâ her işlemi durdurur.
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.05

_ROLES = {
    "ButtonControl": "buton", "SplitButtonControl": "buton", "EditControl": "metin kutusu",
    "HyperlinkControl": "bağlantı", "ListItemControl": "liste öğesi", "MenuItemControl": "menü",
    "TabItemControl": "sekme", "CheckBoxControl": "onay kutusu", "RadioButtonControl": "seçenek",
    "ComboBoxControl": "açılır liste", "TreeItemControl": "öğe", "DataItemControl": "öğe",
    "TextControl": "yazı", "DocumentControl": "belge",
}
_MAX_ELEMENTS = 70
_DIGIT_WORDS = {"0": "Sıfır", "1": "Bir", "2": "İki", "3": "Üç", "4": "Dört", "5": "Beş", "6": "Altı",
                "7": "Yedi", "8": "Sekiz", "9": "Dokuz", "+": "Artı", "-": "Eksi", "*": "Çarp", "/": "Böl",
                "=": "Eşittir", ",": "Ondalık", ".": "Ondalık", "(": "Sol parantez", ")": "Sağ parantez", "%": "Yüzde",
                "√": "Karekök", "²": "Kare"}
# Yalnızca yazı ve buton listesinden anlaşılamayacak sorular görme modeline gider.
_VISUAL_QUESTION = re.compile(r"resim|foto|görsel|gorsel|görüntü|renk|grafik|simge|ikon|logo|video|harita|çizim|"
                              r"yüz|kişi|nasıl görün|ne görüyor", re.IGNORECASE)
_TEXT_FIELD_ROLES = {"metin kutusu", "açılır liste", "belge"}
# Tıklanınca bir ayarı değiştiren öğeler. Ölçümde "Bluetooth ayarlarını aç" isteğinde model sayfayı açtıktan
# sonra Bluetooth anahtarına tıklayıp Bluetooth'u kapattı; bunlara yalnızca kullanıcı açıkça isterse tıklanır.
_SETTING_ROLES = {"anahtar", "onay kutusu", "seçenek"}
_KEYBOARD_SYMBOLS = str.maketrans({"×": "*", "÷": "/", "−": "-", "–": "-"})
_MAX_TEXTS = 25
_MAX_NODES = 2500
_SHOT_DIR = config.OUTPUT_DIR / "ekran"

# Pencere mesajları (winuser.h)
_WM_KEYDOWN, _WM_KEYUP = 0x0100, 0x0101
_WM_MOUSEMOVE, _WM_LBUTTONDOWN, _WM_LBUTTONUP, _WM_LBUTTONDBLCLK = 0x0200, 0x0201, 0x0202, 0x0203
_WM_MOUSEWHEEL = 0x020A
_EM_REPLACESEL = 0x00C2
_VK = {"enter": 0x0D, "esc": 0x1B, "tab": 0x09, "backspace": 0x08, "delete": 0x2E, "space": 0x20,
       "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
       "pageup": 0x21, "pagedown": 0x22, "insert": 0x2D, **{f"f{i}": 0x6F + i for i in range(1, 13)}}
# Metin kutularındaki düzenleme kısayolları kutunun kendi komutlarıyla (arka planda): (mesaj, wParam, lParam)
_EDIT_SHORTCUTS = {"ctrl+a": (0x00B1, 0, -1),   # EM_SETSEL: tümünü seç
                   "ctrl+c": (0x0301, 0, 0),    # WM_COPY
                   "ctrl+x": (0x0300, 0, 0),    # WM_CUT
                   "ctrl+v": (0x0302, 0, 0),    # WM_PASTE
                   "ctrl+z": (0x00C7, 0, 0)}    # EM_UNDO


def _user_idle_seconds() -> float:
    class LastInput(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    info = LastInput(ctypes.sizeof(LastInput), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return (ctypes.windll.kernel32.GetTickCount() - info.dwTime) / 1000


def _wait_until_user_idle(seconds: float, timeout: float) -> bool:
    """Kullanıcı en az `seconds` saniyedir klavye/fare kullanmıyorsa True; timeout boyunca bekler."""
    deadline = time.time() + timeout
    while _user_idle_seconds() < seconds:
        if time.time() >= deadline:
            return False
        time.sleep(0.2)
    return True


# Arka plandaki pencereye gönderilemeyen, bütün sistemi etkileyen kısayollar gerçek klavyeyle basılır.
_GLOBAL_KEYS = {"win", "winleft", "winright", "volumemute", "volumeup", "volumedown", "playpause",
                "nexttrack", "prevtrack", "printscreen"}


def _setting_state(control, role: str) -> str:
    """Anahtar ve onay kutusunun açık/kapalı, seçeneğin seçili olup olmadığı."""
    try:
        if role == "seçenek":
            return "seçili" if control.GetSelectionItemPattern().IsSelected else "seçili değil"
        on = control.GetTogglePattern().ToggleState == 1
        return ("açık" if on else "kapalı") if role == "anahtar" else ("işaretli" if on else "işaretsiz")
    except Exception:
        return ""


def normalize(text: str) -> str:
    """Karşılaştırma için: küçük harf, Türkçe karakterler sadeleştirilmiş, noktalama yok."""
    text = text.replace("İ", "i").replace("I", "ı").lower()
    text = text.translate(str.maketrans("çğıöşü", "cgiosu"))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def clean_target(hedef: str) -> str:
    """Model bazen listedeki satırı olduğu gibi kopyalıyor: "#43 buton 'Logaritma'" -> "Logaritma"."""
    hedef = hedef.strip()
    quoted = re.search(r"['\"“‘](.+?)['\"”’]\s*$", hedef)
    if quoted and (hedef.startswith("#") or not re.fullmatch(r"['\"“‘].*['\"”’]", hedef)):
        hedef = quoted.group(1)
    return hedef.strip("'\"“”‘’ ")


# Program adı -> Türkçe Windows'taki pencere başlığı parçası ("notepad" penceresi "Not Defteri" diye görünür).
_WINDOW_ALIASES = {"notepad": "not defteri", "calc": "hesap makinesi", "calculator": "hesap makinesi",
                   "explorer": "dosya gezgini", "cmd": "komut istemi", "taskmgr": "gorev yoneticisi",
                   "mspaint": "paint", "msedge": "edge", "winword": "word"}
_BROWSERS = ("opera", "chrome", "edge", "firefox", "brave", "vivaldi")


def _is_cloaked(hwnd: int) -> bool:
    """Arka planda bekleyen Windows uygulamaları görünür sayılır ama ekranda yoktur (DWM 'cloaked')."""
    value = ctypes.c_int(0)
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(value), ctypes.sizeof(value))  # DWMWA_CLOAKED
    return value.value != 0


def top_windows() -> list[tuple[int, str]]:
    """Ekranda gerçekten görünen üst düzey uygulama pencereleri, önden arkaya: (tanıtıcı, başlık)."""
    import win32con
    import win32gui
    windows = []

    def collect(hwnd, _):
        title = win32gui.GetWindowText(hwnd)
        if (not title or not win32gui.IsWindowVisible(hwnd) or win32gui.GetWindow(hwnd, win32con.GW_OWNER)
                or win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOOLWINDOW
                or _is_cloaked(hwnd)):
            return
        windows.append((hwnd, title))

    win32gui.EnumWindows(collect, None)
    return [(h, t) for h, t in windows if t not in ("Program Manager", "Görev Çubuğu") and t != config.APP_TITLE]


# Çalışılan pencere: asistanın açtığı, seçtiği ya da baktığı pencere. Bütün işlemler ona gider, öndeki
# pencereye değil; kullanıcı bu sırada başka bir pencerede çalışabilir. Ölçümde hesap makinesi açılmayınca
# model öndeki pencereye (Claude uygulamasının mesaj kutusuna) yazıp Enter'a basmıştı.
_WAITING = -1  # program başlatıldı ama penceresi görünmedi: pencere doğrulanana kadar işlem yapılmaz
_work_window = [None]


def set_work_window(hwnd: int | None):
    _work_window[0] = hwnd


def window_did_not_appear():
    _work_window[0] = _WAITING


def work_window() -> int | None:
    hwnd = _work_window[0]
    return None if hwnd in (None, _WAITING) else hwnd


def raise_window(hwnd: int):
    """Pencereyi görünür kılar ama odağı almaz: kullanıcının klavyesi kendi penceresinde kalır."""
    import win32con
    import win32gui
    set_work_window(hwnd)
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_SHOWNOACTIVATE)
        win32gui.SetWindowPos(hwnd, win32con.HWND_TOP, 0, 0, 0, 0,
                              win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)
    except Exception:
        pass


def restore_focus(hwnd: int) -> bool:
    """Odağı klavye girişi göndermeden bir pencereye geri verir: öndeki pencerenin giriş kuyruğuna
    bağlanıp SetForegroundWindow çağrılır (arka plandaki bir süreç başka türlü odak veremez)."""
    import win32api
    import win32gui
    import win32process
    foreground = win32gui.GetForegroundWindow()
    if not hwnd or not win32gui.IsWindow(hwnd) or foreground == hwnd:
        return True
    thread = win32process.GetWindowThreadProcessId(foreground)[0] if foreground else 0
    me = win32api.GetCurrentThreadId()
    if thread:
        ctypes.windll.user32.AttachThreadInput(me, thread, True)
    try:
        ctypes.windll.user32.SetForegroundWindow(hwnd)
    finally:
        if thread:
            ctypes.windll.user32.AttachThreadInput(me, thread, False)
    if win32gui.GetForegroundWindow() != hwnd:
        ctypes.windll.user32.SwitchToThisWindow(hwnd, True)
    if win32gui.GetForegroundWindow() != hwnd:
        try:
            import uiautomation as auto
            with auto.UIAutomationInitializerInThread():
                auto.ControlFromHandle(hwnd).SetFocus()
        except Exception:
            pass
    return win32gui.GetForegroundWindow() == hwnd


class FocusGuard:
    """Kullanıcının odağını korur. Windows uygulamaları (Ayarlar, hesap makinesi) açılırken ya da bir öğesi
    komutla kullanılınca odağı kendilerine (bazen ayrı bir iç pencereye) alabiliyor; kullanıcı o sırada başka
    bir pencerede yazıyorsa tuşları o uygulamaya gider. İşlemden önce öndeki pencere not edilir, işlem
    sırasında odak başka yere geçtiyse geri verilir; çalışılan pencere odağı almadan görünür kalır."""

    def __init__(self):
        import win32gui
        self.before = win32gui.GetForegroundWindow()

    def settle(self, work_hwnd: int | None, wait: float = 0.4):
        """wait saniye izler. Odak yalnızca asistanın çalıştığı uygulamaya geçtiyse geri verilir: kullanıcı o
        sırada kendisi başka bir pencereye geçtiyse ona dokunulmaz (sınırsız geri vermek kullanıcıyla odak
        için çekişiyordu). Uygulamalar odağı birkaç kez kapabildiği için (Ayarlar sayfa geçişinde) her geri
        verişten sonra bir süre daha izlenir; en çok 3 kez denenir."""
        import win32gui
        start = time.time()
        deadline = start + wait
        attempts = 0
        stolen_since = None
        while time.time() < deadline:
            foreground = win32gui.GetForegroundWindow()
            if (self.before and work_hwnd and foreground and foreground != self.before
                    and win32gui.IsWindow(self.before) and _same_app_window(foreground, work_hwnd)):
                # Uygulama odağı alırken birkaç adımda etkinleşiyor; hemen geri verilince yeniden kapıyordu.
                stolen_since = stolen_since or time.time()
                deadline = min(max(deadline, stolen_since + 0.35), start + wait + 2.5)
                if time.time() - stolen_since >= 0.25:
                    if attempts == 3:
                        break
                    attempts += 1
                    restore_focus(self.before)
                    stolen_since = None
                    deadline = min(max(deadline, time.time() + 1.0), start + wait + 2.5)
            else:
                stolen_since = None
            time.sleep(0.05)
        if attempts:
            raise_window(work_hwnd)


def _same_app_window(a: int, b: int) -> bool:
    """a penceresi b ile aynı uygulamanın mı? Windows uygulamalarında çerçeve (ApplicationFrameHost) ile
    uygulamanın iç penceresi (CoreWindow) ayrı süreçlerdedir; aynı başlığı taşırlar."""
    import win32gui
    import win32process
    if a == b or win32gui.GetAncestor(a, 2) == win32gui.GetAncestor(b, 2):  # GA_ROOT
        return True
    try:
        if win32process.GetWindowThreadProcessId(a)[1] == win32process.GetWindowThreadProcessId(b)[1]:
            return True
    except Exception:
        return False
    frames = {"ApplicationFrameWindow", "Windows.UI.Core.CoreWindow"}
    if frames & {win32gui.GetClassName(a), win32gui.GetClassName(b)}:
        return win32gui.GetWindowText(a) == win32gui.GetWindowText(b)
    return False


def spotify_window() -> tuple[int, str] | None:
    """Spotify'ın ana penceresi. Başlığı çalarken "Sanatçı - Şarkı" olur, adla aranınca bulunmuyordu; bu yüzden
    pencereyi açan programa (Spotify.exe) bakılır."""
    import win32api
    import win32con
    import win32gui
    import win32process
    found = []

    def check(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd) or win32gui.GetClassName(hwnd) != "Chrome_WidgetWin_1":
            return
        title = win32gui.GetWindowText(hwnd)
        if not title:
            return
        try:
            pid = win32process.GetWindowThreadProcessId(hwnd)[1]
            handle = win32api.OpenProcess(win32con.PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
            try:
                exe = win32process.GetModuleFileNameEx(handle, 0)
            finally:
                win32api.CloseHandle(handle)
        except Exception:
            return
        if exe.lower().endswith("spotify.exe"):
            found.append((hwnd, title))

    win32gui.EnumWindows(check, None)
    return found[0] if found else None


def find_window(name: str) -> tuple[int, str] | None:
    wanted = normalize(name)
    wanted = _WINDOW_ALIASES.get(wanted, wanted)
    for hwnd, title in top_windows():
        if wanted and wanted in normalize(title):
            return hwnd, title
    return None


def bring_new_window_to_front(before: set[int], hint: str = "", timeout: float = 10.0,
                              guard: "FocusGuard | None" = None) -> str | None:
    """Program açıldıktan sonra yeni pencerenin belirmesini bekler, odağı almadan görünür kılar ve çalışılan
    pencere yapar; başlığını döndürür. Yeni pencere yoksa (program zaten açıktı) ada göre arar. guard
    verilirse pencere odağı kaptıysa (Ayarlar kapıyor) odak kullanıcının penceresine geri verilir."""
    hint_norm = _WINDOW_ALIASES.get(normalize(hint), normalize(hint))
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.3)
        windows = top_windows()
        new = [(h, t) for h, t in windows if h not in before]
        match = new[0] if new else next(((h, t) for h, t in windows if hint_norm and hint_norm in normalize(t)), None)
        if match:
            raise_window(match[0])
            if guard:
                guard.settle(match[0], 0.6)  # pencerenin çizilmesini de bekler
            else:
                time.sleep(0.4)
            return match[1]
    return None


def bring_browser_to_front(timeout: float = 4.0, guard: "FocusGuard | None" = None) -> str | None:
    """Adres varsayılan tarayıcıda açıldıktan sonra tarayıcı penceresini görünür kılar."""
    deadline = time.time() + timeout
    time.sleep(1.0)
    while time.time() < deadline:
        for hwnd, title in top_windows():
            if any(b in normalize(title) for b in _BROWSERS):
                raise_window(hwnd)
                if guard:
                    guard.settle(hwnd, 0.3)
                return title
        time.sleep(0.3)
    return None


def capture_window(hwnd: int) -> Image.Image | None:
    """Pencerenin görüntüsü; pencere başka pencerelerin arkasında kalsa da alınır (PrintWindow)."""
    import win32gui
    import win32ui
    left, top, right, bottom = win32gui.GetWindowRect(hwnd)
    width, height = right - left, bottom - top
    if width <= 0 or height <= 0:
        return None
    window_dc = win32gui.GetWindowDC(hwnd)
    source = win32ui.CreateDCFromHandle(window_dc)
    memory = source.CreateCompatibleDC()
    bitmap = win32ui.CreateBitmap()
    try:
        bitmap.CreateCompatibleBitmap(source, width, height)
        memory.SelectObject(bitmap)
        ctypes.windll.user32.PrintWindow(hwnd, memory.GetSafeHdc(), 2)  # PW_RENDERFULLCONTENT
        info = bitmap.GetInfo()
        image = Image.frombuffer("RGB", (info["bmWidth"], info["bmHeight"]), bitmap.GetBitmapBits(True),
                                 "raw", "BGRX", 0, 1)
    finally:
        win32gui.DeleteObject(bitmap.GetHandle())
        memory.DeleteDC()
        source.DeleteDC()
        win32gui.ReleaseDC(hwnd, window_dc)
    return None if image.convert("L").getextrema() == (0, 0) else image


def _lparam(x: int, y: int) -> int:
    return ((y & 0xFFFF) << 16) | (x & 0xFFFF)


def _post_click(hwnd: int, point: tuple[int, int], double: bool = False):
    """Pencerenin o noktadaki alt penceresine fare tıklaması mesajı gönderir; gerçek imleç kıpırdamaz."""
    import win32gui
    x, y = point
    target = hwnd
    child = hwnd
    while child:  # noktadaki en içteki alt pencere
        cx, cy = win32gui.ScreenToClient(target, (x, y))
        child = win32gui.ChildWindowFromPointEx(target, (cx, cy), 0x0001 | 0x0002)  # atla: görünmez, devre dışı
        if not child or child == target:
            break
        target = child
    cx, cy = win32gui.ScreenToClient(target, (x, y))
    lp = _lparam(cx, cy)
    win32gui.PostMessage(target, _WM_MOUSEMOVE, 0, lp)
    for message in ((_WM_LBUTTONDOWN, _WM_LBUTTONUP, _WM_LBUTTONDBLCLK, _WM_LBUTTONUP) if double
                    else (_WM_LBUTTONDOWN, _WM_LBUTTONUP)):
        win32gui.PostMessage(target, message, 0x0001 if message != _WM_LBUTTONUP else 0, lp)


def _focus_handle(hwnd: int) -> int:
    """Pencerenin kendi içinde klavye odağındaki alt pencere; pencere arkada olsa da her programın iş
    parçacığı kendi odağını tutar."""
    import win32process

    class GuiThreadInfo(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("hwndActive", ctypes.c_void_p),
                    ("hwndFocus", ctypes.c_void_p), ("hwndCapture", ctypes.c_void_p),
                    ("hwndMenuOwner", ctypes.c_void_p), ("hwndMoveSize", ctypes.c_void_p),
                    ("hwndCaret", ctypes.c_void_p), ("rcCaret", ctypes.c_long * 4)]

    info = GuiThreadInfo(cbSize=ctypes.sizeof(GuiThreadInfo))
    thread_id = win32process.GetWindowThreadProcessId(hwnd)[0]
    if ctypes.windll.user32.GetGUIThreadInfo(thread_id, ctypes.byref(info)) and info.hwndFocus:
        return info.hwndFocus
    return hwnd


def _post_key(hwnd: int, key: str):
    """Tuşu pencereye mesaj olarak gönderir (basma ve bırakma). Karakter mesajını programın kendi mesaj
    döngüsü üretir (TranslateMessage); ayrıca gönderilince Enter iki satır ekliyordu."""
    import win32gui
    vk = _VK.get(key) or (ord(key.upper()) if len(key) == 1 else 0)
    if not vk:
        raise ValueError(key)
    scan = ctypes.windll.user32.MapVirtualKeyW(vk, 0)
    win32gui.PostMessage(hwnd, _WM_KEYDOWN, vk, 1 | (scan << 16))
    win32gui.PostMessage(hwnd, _WM_KEYUP, vk, 1 | (scan << 16) | (0xC0 << 24))


@dataclass
class Element:
    id: int
    role: str
    name: str
    rect: tuple[int, int, int, int]
    value: str = ""
    unique: bool = False  # adı listede tekse numara gösterilmez; model adla tıklar
    control: object = field(default=None, repr=False, compare=False)  # UIA öğesi: tıklamak ve yazmak için

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.rect
        return (left + right) // 2, (top + bottom) // 2

    def describe(self) -> str:
        text = f"{self.role} '{self.name}'" if self.name else f"#{self.id} {self.role} (adsız)"
        if self.name and not self.unique:
            text += f" #{self.id}"
        if self.value and self.value != self.name:
            text += f" = '{self.value[:60]}'"
        return text


class ScreenController:
    def __init__(self, get_vision=None, setting_guard=None):
        self._get_vision = get_vision
        # Bir ayar öğesine (anahtar, onay kutusu) tıklamadan önce sorulur: tıklanmaması gerekiyorsa nedenini
        # döndürür. Asistan bunu her tur kullanıcının isteğine göre belirler; varsayılan: hiç tıklama.
        self._setting_guard = setting_guard or (lambda element: "kullanıcı bu ayarı değiştirmeyi istemedi")
        self._elements: dict[int, Element] = {}
        self._shot_counter = 0
        self._target: Element | None = None   # son çözülen hedef öğe (türüne göre tıklanır/yazılır)
        self._last_field: tuple[int, Element] | None = None  # (pencere, son yazılan alan)
        self._lock = threading.RLock()

    # ---------------- Pencereler ----------------
    @staticmethod
    def _uia():
        import uiautomation as auto
        return auto

    @staticmethod
    def new_turn():
        """Her kullanıcı isteğinin başında: önceki isteğin penceresi artık çalışılan pencere değildir."""
        set_work_window(None)

    def _user_window(self) -> int | None:
        """Kullanıcının önündeki pencere; asistanın kendi penceresi öndeyse onun arkasındaki ilk pencere."""
        windows = top_windows()  # önden arkaya, asistanın penceresi hariç
        return windows[0][0] if windows else None

    def _window_handle(self) -> int | None:
        """İşlemlerin gideceği pencere: çalışılan pencere, yoksa kullanıcının önündeki pencere. Çalışılan
        pencere bir iletişim kutusu açtıysa (Kaydet gibi) işlemler o kutuya gider."""
        import win32con
        import win32gui
        hwnd = _work_window[0]
        if hwnd == _WAITING:
            return None
        if not hwnd or not win32gui.IsWindow(hwnd):
            hwnd = self._user_window()
        if hwnd:
            # Yalnızca gerçek iletişim kutuları (Kaydet, Aç...): Ayarlar'ın geçici açılır kutuları ("PopupHost")
            # da pencerenin açılır penceresi sayılıyor, işlemler oraya gidiyordu.
            popup = win32gui.GetWindow(hwnd, win32con.GW_ENABLEDPOPUP)
            if popup and popup != hwnd and win32gui.IsWindowVisible(popup) and win32gui.GetWindowText(popup):
                style = win32gui.GetWindowLong(popup, win32con.GWL_STYLE)
                if win32gui.GetClassName(popup) == "#32770" or style & win32con.WS_CAPTION == win32con.WS_CAPTION:
                    hwnd = popup
        return hwnd

    def _window(self):
        hwnd = self._window_handle()
        return self._uia().ControlFromHandle(hwnd) if hwnd else None

    def _check_can_act(self) -> str | None:
        """Eylemden önce: kullanıcı fareyi köşeye götürüp durdurduysa ya da beklenen pencere gelmediyse."""
        pyautogui.failSafeCheck()  # fare ekran köşesindeyse FailSafeException: tur durur
        if _work_window[0] == _WAITING:
            return ("Açılması beklenen pencere görünmedi; yanlış bir pencerede işlem yapmamak için hiçbir şey "
                    "yapılmadı. Önce look_at_screen ile bak ya da switch_window ile doğru pencereyi seç")
        return None

    def ensure_blank_document(self, hwnd: int) -> str:
        """Windows 11 Not Defteri açılınca önceki oturumun sekmelerini geri getirir ve sonuncuyu gösterir;
        asistanın yazacağı metin kullanıcının belgesine eklenirdi. Etkin belge boş değilse yeni sekme açılır.
        Yapılanı anlatan kısa bir not döndürür (bir şey yapılmadıysa boş)."""
        with self._lock, self._uia().UIAutomationInitializerInThread():
            auto = self._uia()
            window = auto.ControlFromHandle(hwnd)
            document = new_tab = None
            for control, _ in auto.WalkControl(window, maxDepth=30):
                if control.ControlTypeName == "DocumentControl" and document is None:
                    document = control
                elif control.ControlTypeName == "ButtonControl" and re.search(r"yeni sekme|new tab",
                                                                               normalize(control.Name or "")):
                    new_tab = control
            try:
                text = document.GetTextPattern().DocumentRange.GetText(-1) if document is not None else ""
            except Exception:
                text = ""
            if not text.strip() or new_tab is None:
                return ""
            r = new_tab.BoundingRectangle
            guard = FocusGuard()
            self._press(Element(0, "buton", new_tab.Name, (r.left, r.top, r.right, r.bottom), control=new_tab),
                        (r.xcenter(), r.ycenter()))
            guard.settle(hwnd, 0.5)
            return " Açık belge boş olmadığı için yeni bir sekme açıldı; yazılanlar oraya gider."

    def press_matching(self, hwnd: int, score, double: bool = False, max_nodes: int = 4000) -> str | None:
        """Penceredeki öğeleri (ekrana bakma listesindeki 70 öğe sınırı olmadan) gezer, adına score(ad) ile en
        yüksek puanı alan öğeye basar ve adını döndürür; puanı 0'dan büyük öğe yoksa None. Spotify gibi uzun
        listeli uygulamalarda model adım adım bakıp tıklamadan tek seferde iş yapmak için."""
        with self._lock, self._uia().UIAutomationInitializerInThread():
            auto = self._uia()
            window = auto.ControlFromHandle(hwnd)
            if window is None:
                return None
            best, best_score = None, 0.0
            for count in range(2):  # Chromium erişilebilirlik ağacını ilk sorguda hazırlar
                for i, (control, _) in enumerate(auto.WalkControl(window, maxDepth=40)):
                    if i > max_nodes:
                        break
                    name = (control.Name or "").strip()
                    if not name:
                        continue
                    value = score(name)
                    if value > best_score:
                        best, best_score = control, value
                if best is not None:
                    break
                time.sleep(0.6)
            if best is None:
                return None
            r = best.BoundingRectangle
            element = Element(0, _ROLES.get(best.ControlTypeName, "öğe"), best.Name,
                              (r.left, r.top, r.right, r.bottom), control=best)
            set_work_window(hwnd)
            guard = FocusGuard()
            self._press(element, (r.xcenter(), r.ycenter()), double)
            guard.settle(hwnd, 0.3)
            return best.Name

    def switch_window(self, pencere: str) -> str:
        with self._lock:
            found = find_window(pencere)
            if not found:
                names = ", ".join(t for _, t in top_windows()[:12])
                return f"'{pencere}' adında açık pencere bulunamadı. Açık pencereler: {names}"
            # Pencere görünür olur ve işlemler ona gider; klavye odağı kullanıcının penceresinde kalır.
            raise_window(found[0])
            time.sleep(0.3)
            return f"'{found[1]}' penceresi öne getirildi."

    # ---------------- Ekrana bakma ----------------
    def _collect(self, window, all_texts: bool = False) -> tuple[list[Element], list[Element]]:
        """(numaralı tıklanabilir/yazılabilir öğeler, numarasız ekran yazıları) döndürür.

        Liste sade tutulur: boş yazılar, tek harfli simge karakterleri ve bir düğmenin içindeki
        etiketler atılır. Kalabalık liste modelin yanlış öğe seçmesine yol açıyordu."""
        auto = self._uia()
        clickable, texts, seen = [], [], set()
        try:
            bounds = window.BoundingRectangle
            win_rect = (bounds.left, bounds.top, bounds.right, bounds.bottom)
        except Exception:
            return [], []
        for count, (control, _) in enumerate(auto.WalkControl(window, maxDepth=40)):
            if count > _MAX_NODES:
                break
            kind = control.ControlTypeName
            role = _ROLES.get(kind)
            if not role:
                continue
            try:
                if control.IsOffscreen:
                    continue
                r = control.BoundingRectangle
                # Pencere başka pencerelerin arkasında olabilir: öğe ekranın değil pencerenin içinde olmalı.
                rect = (max(r.left, win_rect[0]), max(r.top, win_rect[1]),
                        min(r.right, win_rect[2]), min(r.bottom, win_rect[3]))
                if rect[2] - rect[0] < 3 or rect[3] - rect[1] < 3:
                    continue
                name = " ".join((control.Name or "").split())[:80]
                value = ""
                if kind in ("EditControl", "ComboBoxControl"):
                    try:
                        value = " ".join((control.GetValuePattern().Value or "").split())[:80]
                    except Exception:
                        pass
                if kind == "ButtonControl" and control.ClassName == "ToggleSwitch":
                    role = "anahtar"  # Ayarlar'daki aç/kapa anahtarları UIA'da düğme görünür
                if role in _SETTING_ROLES:
                    value = _setting_state(control, role)
            except Exception:  # pencere bu sırada kapanmış veya değişmiş olabilir
                continue
            editable = kind in ("EditControl", "ComboBoxControl", "DocumentControl")
            if kind == "TextControl":
                if len(normalize(name)) < 2:  # boş yazılar ve simge karakterleri
                    continue
            elif not name and not editable:
                continue
            key = (role, name, rect)
            if key in seen:
                continue
            seen.add(key)
            (texts if kind == "TextControl" else clickable).append(Element(0, role, name, rect, value, control=control))

        def inside(inner: Element, outer: Element) -> bool:
            cx, cy = inner.center
            l, t, r, b = outer.rect
            return l <= cx <= r and t <= cy <= b and inner.rect != outer.rect

        clickable = clickable[:_MAX_ELEMENTS]
        clickable.sort(key=lambda e: (e.rect[1] // 12, e.rect[0]))  # yukarıdan aşağı, soldan sağa
        counts: dict[str, int] = {}
        for element in clickable:
            counts[normalize(element.name)] = counts.get(normalize(element.name), 0) + 1
        for i, element in enumerate(clickable, 1):
            element.id = i
            # Numaralar modelin kafasını karıştırıyordu (7 düğmesi yerine 7 numaralı öğe gibi):
            # adı tekil olan öğeler yalnızca adıyla gösterilir.
            element.unique = bool(element.name) and counts[normalize(element.name)] == 1
        names = {normalize(c.name) for c in clickable}
        # Bir öğeyle aynı adı taşıyan yazılar listede tekrar etmesin diye atılır; doğrulamada (all_texts) ise
        # kalır: Ayarlar'da sayfa başlığı ("Bluetooth ve cihazlar") soldaki menü öğesiyle aynı addadır.
        texts = [t for t in texts if (all_texts or normalize(t.name) not in names)
                 and not any(inside(t, c) for c in clickable if c.role != "belge")]
        texts.sort(key=lambda e: (e.rect[1] // 12, e.rect[0]))
        return clickable, texts[:_MAX_TEXTS]

    def _save_annotated(self, image: Image.Image, elements: list[Element], origin: tuple[int, int]) -> str:
        """Öğeleri numaralı kutularla işaretleyip arayüzde gösterilecek küçük bir kopya kaydeder.
        origin: görüntünün sol üst köşesinin ekrandaki yeri (pencere görüntüsünde pencerenin köşesi)."""
        _SHOT_DIR.mkdir(parents=True, exist_ok=True)
        scale = min(1.0, 1280 / image.width)
        shot = image.convert("RGB").resize((round(image.width * scale), round(image.height * scale)))
        draw = ImageDraw.Draw(shot)
        try:
            font = ImageFont.truetype("segoeuib.ttf", 13)
        except OSError:
            font = ImageFont.load_default()
        for element in elements:
            l, t, r, b = element.rect
            l, t, r, b = (round((v - o) * scale) for v, o in zip((l, t, r, b), origin * 2))
            draw.rectangle((l, t, r, b), outline=(217, 119, 87), width=2)
            label = str(element.id)
            w = draw.textlength(label, font=font) + 6
            draw.rectangle((l, max(t - 16, 0), l + w, max(t - 16, 0) + 16), fill=(217, 119, 87))
            draw.text((l + 3, max(t - 16, 0)), label, fill="white", font=font)
        self._shot_counter += 1
        path = _SHOT_DIR / f"ekran_{datetime.now():%Y%m%d_%H%M%S}_{self._shot_counter}.jpg"
        shot.save(path, quality=80)
        # Ekran görüntüleri birikmesin: en yeni 300 tanesi tutulur (eski sohbetlerdeki küçük resimler kaybolur).
        for old in sorted(_SHOT_DIR.glob("ekran_*.jpg"), key=lambda p: p.stat().st_mtime)[:-300]:
            old.unlink(missing_ok=True)
        return str(path)

    def capture(self, hwnd: int | None = None) -> tuple[Image.Image, tuple[int, int]]:
        """(görüntü, görüntünün sol üst köşesinin ekrandaki yeri). Pencere verilirse yalnızca o pencere."""
        if hwnd:
            import win32gui
            image = capture_window(hwnd)
            if image is not None:
                left, top, _, _ = win32gui.GetWindowRect(hwnd)
                return image, (left, top)
        image = pyautogui.screenshot()
        if image.convert("L").getextrema() == (0, 0):
            raise RuntimeError("Ekran görüntüsü tamamen siyah geldi; ekran kilitli veya kapalı olabilir.")
        return image, (0, 0)

    def observe(self, soru: str = "") -> tuple[str, str]:
        """(model için ekran açıklaması, işaretli ekran görüntüsünün yolu) döndürür."""
        with self._lock, self._uia().UIAutomationInitializerInThread():
            hwnd = self._window_handle() or self._user_window()
            window = self._uia().ControlFromHandle(hwnd) if hwnd else None
            set_work_window(hwnd)  # bundan sonraki işlemler bu pencereye gider
            elements, texts = self._collect(window) if window else ([], [])
            if window and len(elements) < 5 and window.ClassName == "Chrome_WidgetWin_1":
                time.sleep(0.4)  # Chromium tabanlı tarayıcılar erişilebilirlik ağacını ilk sorguda hazırlar
                elements, texts = self._collect(window)
            self._elements = {e.id: e for e in elements}
            image, origin = self.capture(hwnd)
            path = self._save_annotated(image, elements, origin)

            lines = [f"Öndeki pencere: {window.Name if window else 'yok'}"]
            others = [t for _, t in top_windows() if not window or t != window.Name][:10]
            if others:
                lines.append("Arkadaki diğer pencereler (yalnızca switch_window için): " + " | ".join(others))
            if texts:
                lines.append("Ekrandaki yazılar: " + " | ".join(f"'{t.name[:60]}'" for t in texts))
            if elements:
                lines.append("Tıklanabilir öğeler (tıklarken tırnak içindeki adı ver; numara yalnızca adsız ya da "
                             "aynı adlı öğeler için):")
                lines += [e.describe() for e in elements]
            else:
                lines.append("Bu pencerenin öğeleri okunamadı; tıklamak için öğenin yazısını veya tarifini kullan.")
            # Görme modeli CPU'da ~30-60 sn sürer: yalnızca görsel bir soru varsa ya da öğeler okunamadıysa.
            if not elements or _VISUAL_QUESTION.search(soru):
                vision = self._get_vision() if self._get_vision else None
                if vision:
                    lines.append("Görüntü yorumu: " + vision.describe(image, soru))
            return "\n".join(lines), path

    # ---------------- Hedef bulma ----------------
    def _resolve(self, hedef: str, allow_vision: bool):
        """Hedefi çözer: ("öğe", ekran koordinatı, açıklama), ("pencere", tanıtıcı, başlık) ya da (None, None, hata).
        Sıra: listedeki numara, çalışılan penceredeki öğe adı, açık pencere başlığı, yazı tanıma, görme modeli."""
        hedef = clean_target(hedef)
        self._target = None
        # "#12" ya da "[12]" listedeki numaradır. Düz "7" ise önce yazısı "7" (ya da "Yedi") olan öğe
        # aranır: hesap makinesinin 7 düğmesi ile 7 numaralı öğe karışmasın.
        number = re.fullmatch(r"(?:#|\[)\s*(\d+)\s*\]?", hedef)
        if number:
            element = self._elements.get(int(number.group(1)))
            if element is None:  # bu turda ekrana bakılmadıysa numaralar çalışılan pencereden yeniden okunur
                current = self._window()
                if current is not None:
                    self._elements = {e.id: e for e in self._collect(current)[0]}
                    element = self._elements.get(int(number.group(1)))
            if element:
                self._target = element
                return "öğe", element.center, element.describe()
            return None, None, f"{hedef} numaralı öğe yok; önce look_at_screen ile ekrana bak"
        coords, desc = self._find_element(hedef)
        if not coords and hedef in _DIGIT_WORDS:
            coords, desc = self._find_element(_DIGIT_WORDS[hedef])
        if coords:
            return "öğe", coords, desc
        if hedef.isdigit() and int(hedef) in self._elements:
            element = self._elements[int(hedef)]
            self._target = element
            return "öğe", element.center, element.describe()
        window = find_window(hedef)
        if window:
            return "pencere", window[0], window[1]
        # Yavaş yedekler (OCR ~10 sn, görme modeli ~30 sn) yalnızca UIA'nın okuyamadığı pencerelerde:
        # öğeleri okunabilen bir pencerede bulunamayan ad büyük ihtimalle yanlış yazılmıştır.
        current = self._window()
        if current and len(self._collect(current)[0]) >= 5:
            return None, None, (f"'{hedef}' adında bir öğe yok; look_at_screen listesindeki adlardan birini "
                                "aynen kullan")
        image, (ox, oy) = self.capture(self._window_handle())
        vision = self._get_vision() if self._get_vision else None
        if vision:
            coords = vision.locate_with_ocr(image, hedef)
            if coords:
                return "öğe", (coords[0] + ox, coords[1] + oy), f"'{hedef}' (yazı tanıma ile bulundu)"
            if allow_vision:
                coords = vision.locate_with_model(image, hedef)
                if coords:
                    return ("öğe", (coords[0] + ox, coords[1] + oy),
                            f"'{hedef}' (görme modelinin tahmini, yanlış olabilir)")
        return None, None, f"'{hedef}' ekranda bulunamadı; look_at_screen ile ekrana bakıp listedeki numarayı kullan"

    def _find_element(self, hedef: str) -> tuple[tuple[int, int] | None, str]:
        """Çalışılan pencerede adı hedefe en çok uyan öğe."""
        wanted = normalize(hedef)
        window = self._window()
        clickable, texts = self._collect(window) if window else ([], [])
        best, best_score = None, 0.0
        for element in clickable + texts:
            name = normalize(element.name)
            if not name:
                continue
            if name == wanted:
                score = 3.0
            elif name.startswith(wanted) or wanted.startswith(name):
                score = 2.0 + min(len(name), len(wanted)) / max(len(name), len(wanted))
            elif wanted in name:
                score = 1.0 + len(wanted) / len(name)
            else:
                continue
            if element.role in ("yazı", "belge"):
                score -= 0.5
            if score > best_score:
                best, best_score = element, score
        if best:
            self._target = best
            return best.center, best.describe() if best.id else f"yazı '{best.name}'"
        return None, ""

    def _window_title(self) -> str:
        window = self._window()
        return window.Name if window else ""

    def _texts(self) -> set[str]:
        """Çalışılan penceredeki yazılar ve metin kutusu içerikleri."""
        window = self._window()
        if not window:
            return set()
        clickable, texts = self._collect(window)
        return {t.name for t in texts} | {e.value for e in clickable if e.value}

    def current_state(self) -> str:
        """Tur sonundaki doğrulama için: çalışılan pencere ve ekrandaki yazılar."""
        with self._lock, self._uia().UIAutomationInitializerInThread():
            window = self._window()
            if not window:
                return "Öndeki pencere yok."
            clickable, texts = self._collect(window, all_texts=True)
            values = [f"'{e.name}' = '{e.value}'" for e in clickable if e.value][:5]
            shown = [f"'{t.name[:60]}'" for t in texts][:20]
            return f"Öndeki pencere: '{window.Name}'. Ekrandaki yazılar: {' | '.join(shown + values) or 'yok'}"

    def _report(self, before: set[str]) -> str:
        """Eylemin sonucu: pencere ve ekranda yeni beliren yazılar (ör. hesap makinesinin sonucu).
        Model böylece ayrıca ekrana bakmadan eyleminin ne yaptığını görür."""
        text = f" Öndeki pencere: '{self._window_title()}'."
        changed = [t for t in self._texts() if normalize(t) and t not in before][:8]
        if changed:
            text += " Ekranda değişenler: " + " | ".join(f"'{t[:80]}'" for t in changed)
        return text

    # ---------------- Eylemler ----------------
    def _press(self, element: Element | None, point: tuple[int, int], double: bool = False) -> str:
        """Öğeyi kullanıcının faresine dokunmadan kullanır: önce öğenin kendi komutu (düğmeyi çalıştırma,
        seçme, açma), o yoksa pencereye fare mesajı. Hangi yolla yapıldığını döndürür."""
        auto = self._uia()
        control = element.control if element else None
        if control is not None:
            ids = auto.PatternId
            uses = {ids.InvokePattern: lambda p: p.Invoke(waitTime=0),
                    ids.SelectionItemPattern: lambda p: p.Select(waitTime=0),
                    ids.TogglePattern: lambda p: p.Toggle(waitTime=0),
                    ids.ExpandCollapsePattern: lambda p: (p.Collapse(waitTime=0) if p.ExpandCollapseState == 1
                                                          else p.Expand(waitTime=0)),
                    ids.LegacyIAccessiblePattern: lambda p: p.DoDefaultAction(waitTime=0)}
            # Sıra önemli: Windows uygulamalarında Invoke odağı uygulamaya alıyor, erişilebilirlik "varsayılan
            # eylemi" almıyor. Liste/menü öğelerinde seçmek, açmak (çift tık) için Invoke doğru eylemdir.
            if double:
                order = (ids.InvokePattern, ids.LegacyIAccessiblePattern, ids.SelectionItemPattern)
            elif element.role in ("liste öğesi", "öğe", "sekme"):
                order = (ids.SelectionItemPattern, ids.LegacyIAccessiblePattern, ids.InvokePattern,
                         ids.ExpandCollapsePattern)
            else:
                order = (ids.LegacyIAccessiblePattern, ids.InvokePattern, ids.TogglePattern,
                         ids.SelectionItemPattern, ids.ExpandCollapsePattern)
            patterns = [(pattern_id, uses[pattern_id]) for pattern_id in order]
            for pattern_id, use in patterns:
                pattern = control.GetPattern(pattern_id)
                if pattern is None:
                    continue
                # "Tıklatın"/"Çift Tıklatın" türü varsayılan eylemi Windows gerçek bir fare tıklaması taklidiyle
                # yapıyor (Ayarlar'ın liste öğeleri): kullanıcının girdisine karışır, o noktada başka bir pencere
                # varsa ona tıklanır. Bunlar hiç kullanılmaz.
                if pattern_id == auto.PatternId.LegacyIAccessiblePattern and (
                        not pattern.DefaultAction or re.search(r"tikla|click", normalize(pattern.DefaultAction))):
                    continue
                try:
                    use(pattern)
                    return "komut"
                except Exception:
                    continue
        hwnd = self._window_handle()
        if not hwnd:
            raise RuntimeError("tıklanacak pencere yok")
        _post_click(hwnd, point, double)
        return "fare mesajı"

    def click(self, hedef: str, double: bool = False) -> str:
        with self._lock, self._uia().UIAutomationInitializerInThread():
            refusal = self._check_can_act()
            if refusal:
                return refusal
            kind, target, desc = self._resolve(hedef, allow_vision=True)
            if kind is None:
                return desc
            if kind == "pencere":
                raise_window(target)
                return f"'{desc}' penceresi seçildi; bundan sonraki işlemler bu pencerede yapılır."
            element = self._target
            refusal = self._setting_guard(element) if element and element.role in _SETTING_ROLES else None
            if refusal:
                return f"{desc}: bu bir ayar {element.role}, tıklanmadı: {refusal}."
            before = self._texts()
            guard = FocusGuard()
            how = self._press(element, target, double)
            guard.settle(self._window_handle(), 0.5)
            note = " (pencereye fare mesajı gönderildi; sonucu ekrandan doğrula)" if how == "fare mesajı" else ""
            return f"{'Çift t' if double else 'T'}ıklandı: {desc}{note}." + self._report(before)

    def _text_fields(self, window) -> list[Element]:
        return [e for e in self._collect(window)[0] if e.role in _TEXT_FIELD_ROLES] if window else []

    def _write(self, element: Element, text: str) -> bool:
        """Metni alana doğrudan koyar: klasik Windows metin kutularında imlecin olduğu yere (EM_REPLACESEL),
        diğerlerinde (tarayıcı, Windows uygulamaları) alanın değerine ekleyerek. Klavye kullanılmaz."""
        import win32gui
        control = element.control
        hwnd = control.NativeWindowHandle if control is not None else 0
        if hwnd and re.search(r"edit", win32gui.GetClassName(hwnd), re.IGNORECASE):
            ctypes.windll.user32.SendMessageW(hwnd, _EM_REPLACESEL, 1, ctypes.c_wchar_p(text.replace("\n", "\r\n")))
            return True
        pattern = control.GetPattern(self._uia().PatternId.ValuePattern) if control is not None else None
        if pattern is not None and not pattern.IsReadOnly:
            pattern.SetValue((pattern.Value or "") + text, waitTime=0)
            return True
        return False

    def _press_enter(self, element: Element | None):
        """Enter'ı yazılan alana ulaştırır. Klasik metin kutusunun kendi penceresi vardır, oraya gönderilir.
        Tarayıcı ve Windows uygulamalarındaki alanların penceresi yoktur; arka planda yazılan alan programın
        içinde odakta olmadığı için pencereye gönderilen Enter başka öğeye gidiyordu (Dosya Gezgini adres
        çubuğu). Bunlarda önce yanındaki Ara/Git düğmesine basılır, yoksa alan program içinde odaklanır."""
        control = element.control if element is not None else None
        hwnd = control.NativeWindowHandle if control is not None else 0
        if hwnd:
            _post_key(hwnd, "enter")
            return
        if control is not None:
            submit = self._submit_button(control)
            if submit is not None:
                self._press(submit, submit.center)
                return
            try:
                control.SetFocus()  # program penceresini öne alabilir; çağıran FocusGuard odağı geri verir
            except Exception:
                pass
            time.sleep(0.15)
        _post_key(_focus_handle(self._window_handle()), "enter")

    def _submit_button(self, control) -> Element | None:
        """Alanın yanındaki (aynı üst öğedeki) Ara/Git/Gönder düğmesi."""
        auto = self._uia()
        try:
            parent = control.GetParentControl()
        except Exception:
            return None
        for _ in range(2):  # alanın kendisi ya da bir üst kabı
            if parent is None:
                return None
            for child, _depth in auto.WalkControl(parent, maxDepth=2):
                name = normalize(child.Name or "")
                if child.ControlTypeName == "ButtonControl" and re.fullmatch(
                        r"(ara|git|adrese git|gonder|bul|search|go|submit|send)( .*)?", name):
                    r = child.BoundingRectangle
                    return Element(0, "buton", child.Name, (r.left, r.top, r.right, r.bottom), control=child)
            parent = parent.GetParentControl()
        return None

    def _type_with_buttons(self, window, text: str) -> str | None:
        """Yazı alanı olmayan pencerede (hesap makinesi gibi) her karakterin düğmesine basar.
        Basılamayan karakter varsa hata metnini döndürür."""
        clickable, _ = self._collect(window)
        for char in text.replace(" ", ""):
            names = [normalize(char)] + ([normalize(_DIGIT_WORDS[char])] if char in _DIGIT_WORDS else [])
            buttons = [e for e in clickable if e.role == "buton"]
            button = (next((e for e in buttons if normalize(e.name) in names), None)
                      or next((e for e in buttons if any(normalize(e.name).startswith(n) for n in names if n)), None))
            if button is None:
                return f"'{char}' için pencerede bir düğme yok; yazılan: '{text[:text.index(char)]}'"
            self._press(button, button.center)
            time.sleep(0.05)
        return None

    def type_text(self, metin: str, hedef: str = "", enter: bool = False) -> str:
        with self._lock, self._uia().UIAutomationInitializerInThread():
            refusal = self._check_can_act()
            if refusal:
                return refusal
            window = self._window()
            if window is None:
                return "Yazılacak pencere yok. Hiçbir şey yazılmadı."
            before = self._texts()
            guard = FocusGuard()
            fields = self._text_fields(window)
            field_names = ", ".join(e.describe() for e in fields[:8])
            element = None
            if hedef:
                # Yazarken görme modelinin tahminine güvenilmez: yanlış yere yazabilir.
                kind, target, desc = self._resolve(hedef, allow_vision=False)
                if kind == "pencere":
                    raise_window(target)
                    window = self._window()
                    fields = self._text_fields(window)
                elif kind == "öğe" and self._target is not None and self._target.role in _TEXT_FIELD_ROLES:
                    element = self._target
                elif kind is None and len(fields) == 1:
                    # Penceredeki tek yazı alanı: model adını bilmeden uyduruyordu ("Belge1"); amaç bellidir.
                    element = fields[0]
                elif fields:
                    # Bir düğmeye "yazmak" önce ona tıklamak demekti: hesap makinesinde 'Bölü'ye tıklayıp
                    # işlemi bozuyordu. Hedef yazı alanı değilse hiçbir şey yapılmaz.
                    reason = f"{desc} bir yazı alanı değil" if kind else desc
                    return f"{reason}. Hiçbir şey yazılmadı. Bu penceredeki yazı alanları: {field_names}"
            if element is None and fields:
                focused = [e for e in fields if _has_focus(e)]
                if len(fields) == 1 or len(focused) == 1:
                    element = (focused or fields)[0]
                else:
                    return ("Hangi alana yazılacağı belli değil; hedef olarak alanın adını ver. Hiçbir şey yazılmadı. "
                            f"Bu penceredeki yazı alanları: {field_names}")
            if element is None:
                # Hesap makinesi gibi yazı alanı olmayan pencere: karakterler düğmelerle girilir. Model burada
                # var olmayan alan adları ("Sayı girişi") uydurup takılıyordu.
                metin = metin.translate(_KEYBOARD_SYMBOLS)
                error = self._type_with_buttons(window, metin)
                if error:
                    return error + ". " + self._report(before).strip()
                prefix = "Pencerede yazı alanı yok; düğmelerle girildi: "
                # '=' ile biten işlemden sonra Enter hesap makinesinde son işlemi tekrarlar (7+5= sonra 17).
                if enter and not metin.rstrip().endswith("="):
                    self._type_with_buttons(window, "=")
                enter = False
            else:
                if not self._write(element, metin):
                    return (f"{element.describe()} alanına arka planda yazılamadı. Hiçbir şey yazılmadı. "
                            f"Bu penceredeki yazı alanları: {field_names}")
                prefix = f"{element.describe()} alanına yazıldı: " if hedef or len(fields) > 1 else "Yazıldı: "
                self._last_field = (self._window_handle(), element)  # ardından gelen Enter bu alana gider
                if enter:
                    time.sleep(0.1)
                    self._press_enter(element)
            guard.settle(self._window_handle(), 0.4)
            result = f"{prefix}'{metin[:200]}'" + (" ve Enter'a basıldı" if enter else "") + "."
            return result + self._report(before)

    def press_key(self, tus: str) -> str:
        with self._lock, self._uia().UIAutomationInitializerInThread():
            keys = [k.strip().lower() for k in tus.replace(" ", "").split("+") if k.strip()]
            aliases = {"windows": "win", "escape": "esc", "return": "enter", "sil": "delete", "boşluk": "space",
                       "del": "delete", "pgup": "pageup", "pgdn": "pagedown"}
            keys = [aliases.get(k, k) for k in keys]
            unknown = [k for k in keys if k not in pyautogui.KEYBOARD_KEYS]
            if not keys or unknown:
                return f"Bilinmeyen tuş: {', '.join(unknown) or tus}"
            if _GLOBAL_KEYS & set(keys):  # Windows tuşu, medya tuşları: bütün sistemi etkiler
                pyautogui.failSafeCheck()
                pyautogui.hotkey(*keys) if len(keys) > 1 else pyautogui.press(keys[0])
                time.sleep(0.4)
                return f"'{tus}' tuşuna basıldı."
            refusal = self._check_can_act()
            if refusal:
                return refusal
            hwnd = self._window_handle()
            if not hwnd:
                return "Tuşun gönderileceği pencere yok."
            before = self._texts()
            guard = FocusGuard()
            last_window, last_field = self._last_field or (None, None)
            if keys == ["enter"] and last_field is not None and last_window == hwnd:
                self._press_enter(last_field)  # "yaz, sonra Enter'a bas": Enter yazılan alana
            elif len(keys) == 1:
                try:
                    _post_key(_focus_handle(hwnd), keys[0])
                except ValueError:
                    return f"'{tus}' tuşu arka plandaki pencereye gönderilemiyor."
            else:
                refusal = self._press_shortcut(hwnd, keys, tus)
                if refusal:
                    return refusal
            guard.settle(hwnd, 0.4)
            return f"'{tus}' tuşuna basıldı." + self._report(before)

    def _edit_handle(self, hwnd: int) -> int:
        """Düzenleme kısayolunun gideceği klasik metin kutusu: pencerenin kendi içinde odaktaki kutu, yoksa son
        yazılan alan, o da yoksa penceredeki tek metin kutusu. Arka planda kalan pencerede odak çoğu zaman ana
        penceredeydi; kısayol oraya gidip hiçbir şey yapmıyordu."""
        import win32gui

        def is_edit(handle: int) -> bool:
            return bool(handle) and bool(re.search(r"edit", win32gui.GetClassName(handle), re.IGNORECASE))

        focus = _focus_handle(hwnd)
        if is_edit(focus):
            return focus
        last_window, last_field = self._last_field or (None, None)
        if last_window == hwnd and last_field is not None and last_field.control is not None:
            if is_edit(last_field.control.NativeWindowHandle):
                return last_field.control.NativeWindowHandle
        window = self._window()
        fields = [e for e in self._text_fields(window) if e.control is not None and is_edit(e.control.NativeWindowHandle)]
        return fields[0].control.NativeWindowHandle if len(fields) == 1 else 0

    def _press_shortcut(self, hwnd: int, keys: list[str], tus: str) -> str | None:
        """Ctrl/Alt kısayolu. Programlar kısayolu gerçek klavyenin durumundan anlar; pencereye mesajla gönderilen
        tuşta Ctrl'nin basılı olduğunu göremez. Metin kutularındaki düzenleme kısayolları (tümünü seç, kopyala,
        kes, yapıştır, geri al) kutunun kendi komutlarıyla arka planda yapılır. Diğerleri için pencere bir anlığına
        öne alınıp gerçek kısayola basılır ve odak kullanıcıya geri verilir; kullanıcı o sırada yazıyorsa bir süre
        beklenir (tuşları yanlış pencereye gitmesin). Basılamadıysa nedenini döndürür."""
        import win32gui
        command = _EDIT_SHORTCUTS.get("+".join(keys))
        edit = self._edit_handle(hwnd) if command else 0
        if edit:
            message, wparam, lparam = command
            ctypes.windll.user32.SendMessageW(edit, message, wparam, lparam)
            return None
        pyautogui.failSafeCheck()
        user_window = win32gui.GetForegroundWindow()
        if user_window != hwnd:
            if not _wait_until_user_idle(1.5, timeout=6.0):
                return (f"'{tus}' kısayolu için pencerenin bir anlığına öne gelmesi gerekiyor ama kullanıcı şu an "
                        "klavyeyi kullanıyor; basılmadı. Mümkünse aynı işi yapan düğmeye ya da menüye tıkla.")
            restore_focus(hwnd)
            time.sleep(0.15)
            if win32gui.GetForegroundWindow() != hwnd:
                return f"'{tus}' kısayolu için pencere öne alınamadı; basılmadı. Aynı işi yapan düğmeye tıkla."
        pyautogui.hotkey(*keys)
        time.sleep(0.2)
        if user_window != hwnd and win32gui.IsWindow(user_window):
            restore_focus(user_window)
            raise_window(hwnd)
        return None

    def scroll(self, yon: str, miktar: int = 5) -> str:
        with self._lock, self._uia().UIAutomationInitializerInThread():
            refusal = self._check_can_act()
            if refusal:
                return refusal
            auto = self._uia()
            window = self._window()
            if window is None:
                return "Kaydırılacak pencere yok."
            down = normalize(yon).startswith(("asag", "down"))
            steps = max(1, min(miktar, 30))
            guard = FocusGuard()
            scrollable = None
            for control, _ in auto.WalkControl(window, maxDepth=25):
                pattern = control.GetPattern(auto.PatternId.ScrollPattern)
                if pattern is not None and pattern.VerticallyScrollable:
                    r = control.BoundingRectangle
                    area = (r.right - r.left) * (r.bottom - r.top)
                    if scrollable is None or area > scrollable[0]:
                        scrollable = (area, pattern)
            if scrollable:
                amount = auto.ScrollAmount.SmallIncrement if down else auto.ScrollAmount.SmallDecrement
                for _ in range(steps):
                    scrollable[1].Scroll(auto.ScrollAmount.NoAmount, amount, waitTime=0)
            else:  # kaydırma komutu olmayan pencere: tekerlek mesajı
                import win32gui
                hwnd = self._window_handle()
                r = window.BoundingRectangle
                delta = (-120 if down else 120) * steps
                win32gui.PostMessage(_focus_handle(hwnd), _WM_MOUSEWHEEL, (delta & 0xFFFF) << 16,
                                     _lparam(r.xcenter(), r.ycenter()))
            guard.settle(self._window_handle(), 0.3)
            return f"'{window.Name}' {'aşağı' if down else 'yukarı'} kaydırıldı."


def _has_focus(element: Element) -> bool:
    try:
        return bool(element.control.HasKeyboardFocus)
    except Exception:
        return False
