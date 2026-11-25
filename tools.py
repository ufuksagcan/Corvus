import ctypes
import functools
import html
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import arama_servisleri
import web_services
from prompts import FAILSAFE_MESSAGE
from tool_schemas import TOOLS

_APP_ALIASES = {
    "hesap makinesi": "calc", "not defteri": "notepad", "dosya gezgini": "explorer",
    "komut istemi": "cmd", "görev yöneticisi": "taskmgr", "ayarlar": "ms-settings:",
    "paint": "mspaint", "tarayıcı": "https://www.google.com", "google": "https://www.google.com",
    "youtube": "https://www.youtube.com",
}
# Adres şeması -> açılan pencerenin başlığı (pencere zaten açıksa yeni pencere çıkmaz, başlıktan bulunur).
_URI_WINDOWS = {"ms-settings": "ayarlar", "spotify": "spotify"}
_START_MENU_DIRS = [
    Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft/Windows/Start Menu/Programs",
    Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs",
]
_MAX_READ_BYTES = 2_000_000


@functools.cache
def known_folders() -> dict[str, Path]:
    """Masaüstü, Belgeler ve İndirilenler'in gerçek yerleri. OneDrive yedeklemesi açıksa bunlar
    C:\\Users\\<ad>\\Desktop yerine OneDrive\\Desktop altındadır; doğru yer kayıt defterinde yazar."""
    folders = {"desktop": Path.home() / "Desktop", "documents": Path.home() / "Documents",
               "downloads": Path.home() / "Downloads"}
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            for name, value in (("desktop", "Desktop"), ("documents", "Personal"),
                                ("downloads", "{374DE290-123F-4565-9164-39C4925E467B}")):
                try:
                    folders[name] = Path(os.path.expandvars(winreg.QueryValueEx(key, value)[0]))
                except OSError:
                    pass
    except (ImportError, OSError):
        pass
    return folders


_FOLDER_NAMES = {"desktop": "desktop", "masaustu": "desktop", "documents": "documents", "belgeler": "documents",
                 "belgelerim": "documents", "downloads": "downloads", "indirilenler": "downloads"}


def _known_folder(name: str) -> Path | None:
    # Türkçe harfler sadeleştirilir: model "İndirilenler" de "Indirilenler" de yazabiliyor.
    key = name.strip().replace("İ", "i").replace("I", "i").lower().translate(str.maketrans("çğıöşü", "cgiosu"))
    key = _FOLDER_NAMES.get(key)
    return known_folders()[key] if key else None


def _path(raw: str) -> Path:
    """Modelin yazdığı yolu çözer: ~/Desktop, ~Desktop, Masaüstü/not.txt, İndirilenler gibi
    yazımlar gerçek klasörlere gider; göreli yollar kullanıcının ana klasörüne göre çözülür."""
    text = os.path.expandvars(raw.strip().strip('"').strip("'"))
    parts = [p for p in re.split(r"[\\/]+", text) if p]
    if text.startswith("~"):
        head, rest = parts[0][1:], parts[1:]  # "~Desktop": model eğik çizgiyi unutabiliyor
        if not head and rest:
            head, rest = rest[0], rest[1:]
        base = _known_folder(head) if head else None
        if base:
            return base.joinpath(*rest)
        return Path.home().joinpath(*([head] if head else []), *rest)
    path = Path(text)
    if path.is_absolute() or path.drive:
        return path
    base = _known_folder(parts[0]) if parts else None
    return base.joinpath(*parts[1:]) if base else Path.home() / path


def _bare_file(raw: str) -> Path | None:
    """Klasörü söylenmeyen dosya adı ("hatirlatici.txt'yi oku") ana klasörde yoksa Masaüstü, Belgeler ve
    İndirilenler'de aranır; yalnız birinde varsa o dosya döner."""
    name = raw.strip().strip('"').strip("'")
    if not name or re.search(r"[\\/:~%]", name):
        return None
    found = [folder / name for folder in known_folders().values() if (folder / name).is_file()]
    return found[0] if len(found) == 1 else None


def _decode_console(data: bytes) -> str:
    """Komut çıktısını çözer: Python/git gibi programlar UTF-8, cmd ve çoğu Windows aracı
    OEM kod sayfası (Türkçe Windows'ta cp857) kullanır."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode(f"cp{ctypes.windll.kernel32.GetOEMCP()}", errors="replace")


def _print_last_expression(code: str) -> str:
    """Son satır bir ifadeyse (ör. '2 ** 100') sonucunu yazdırır; model print'i sık sık unutuyor."""
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code  # hatayı Python'un kendisi anlaşılır biçimde bildirsin
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last = tree.body[-1]
        is_print = isinstance(last.value, ast.Call) and getattr(last.value.func, "id", "") == "print"
        if not is_print:
            tree.body[-1] = ast.Expr(ast.Call(ast.Name("print", ast.Load()), [last.value], []))
            return ast.unparse(ast.fix_missing_locations(tree))
    return code


def _coerce(value, typ):
    if typ == "integer" and not isinstance(value, bool):
        return int(float(value))
    if typ == "number" and not isinstance(value, bool):
        return float(str(value).replace(",", "."))
    if typ == "boolean" and isinstance(value, str):
        return value.strip().lower() in ("true", "1", "evet", "yes")
    if typ == "string" and not isinstance(value, str):
        return str(value)
    return value


class AssistantTools:
    def __init__(self, memory=None, get_vision=None, get_screen=None, notify=None):
        self.memory = memory
        self._get_vision = get_vision
        self._get_screen = get_screen
        # Hatırlatma zamanı gelince çağrılır (arayüz açıksa orada gösterilip seslendirilir).
        self.notify = notify
        self.last_image = None  # son aracın ürettiği görüntü (arayüzde gösterilir)
        self.window_appeared = True  # son open_application penceresini öne getirebildi mi
        self._registry = {name: getattr(self, name) for name in TOOLS}

    def run(self, name: str, arguments: dict) -> str:
        """Aracı şemaya göre doğrulanmış argümanlarla çalıştırır; her durumda metin döndürür."""
        self.last_image = None
        func = self._registry.get(name)
        if func is None:
            return f"'{name}' adında bir araç yok. Mevcut araçlar: {', '.join(self._registry)}"
        schema = TOOLS[name]["function"]["parameters"]
        missing = [p for p in schema["required"] if arguments.get(p) in (None, "")]
        if missing:
            return f"Eksik argüman: {', '.join(missing)}. {name} şu argümanları bekler: {list(schema['properties'])}"
        kwargs = {}
        for key, spec in schema["properties"].items():
            if key in arguments and arguments[key] not in (None, ""):
                try:
                    kwargs[key] = _coerce(arguments[key], spec["type"])
                except (TypeError, ValueError):
                    return f"'{key}' argümanı {spec['type']} türünde olmalı."
        try:
            return str(func(**kwargs))
        except Exception as e:
            if type(e).__name__ == "FailSafeException":  # pyautogui: fare ekranın köşesine götürüldü
                return FAILSAFE_MESSAGE
            return f"{name} hata verdi: {type(e).__name__}: {e}"

    # ---------------- Bilgi ----------------
    def search_web(self, sorgu: str) -> str:
        return arama_servisleri.web_ara(sorgu)

    def search_papers(self, sorgu: str, kaynak: str = "", adet: int = 5, yil: int | None = None) -> str:
        return arama_servisleri.literatur_ara(sorgu, kaynak, adet, yil)

    def read_url(self, url: str) -> str:
        import requests
        if not re.match(r"https?://", url.strip()):
            return "Adres http:// veya https:// ile başlamalı."
        # requests sıkıştırılmış (gzip/brotli) yanıtları ve karakter kodlamasını kendisi çözer.
        response = requests.get(url.strip(), timeout=15, headers={"User-Agent": "Mozilla/5.0",
                                                                   "Accept-Language": "tr-TR,tr;q=0.9,en;q=0.8"})
        response.raise_for_status()
        if response.encoding is None or response.encoding.lower() == "iso-8859-1":
            response.encoding = response.apparent_encoding
        page = response.text[:_MAX_READ_BYTES]
        page = re.sub(r"(?is)<(script|style|noscript|svg|head)\b.*?</\1>", " ", page)
        text = html.unescape(re.sub(r"<[^>]+>", " ", page))
        text = re.sub(r"\s+", " ", text).strip()
        return text or "Sayfada okunabilir metin bulunamadı."

    def get_weather(self, konum: str, gun: int = 1) -> str:
        return web_services.weather(konum, gun)

    def get_exchange_rate(self, kaynak: str, hedef: str = "TRY", miktar: float = 1) -> str:
        return web_services.exchange(kaynak, hedef, miktar)

    def youtube_search(self, sorgu: str = "", kanal: str = "", adet: int = 8) -> str:
        return web_services.youtube_search(sorgu, kanal, adet)

    def youtube_play(self, sorgu: str = "", kanal: str = "", en_yeni: bool = False) -> str:
        return web_services.youtube_play(sorgu, kanal, en_yeni)

    def youtube_page(self, sayfa: str, kanal: str = "", sorgu: str = "") -> str:
        return web_services.youtube_page(sayfa, kanal, sorgu)

    def system_setting(self, ayar: str, deger: str = "") -> str:
        import sistem_ayarlari
        return sistem_ayarlari.ayarla(ayar, deger)

    # ---------------- Hafıza ----------------
    def save_memory(self, bilgi: str) -> str:
        from guvenlik import HASSAS_MESAJ, hassas_veri
        kind = hassas_veri(bilgi)
        if kind:  # ajan döngüsü de engeller; araç doğrudan çağrılırsa diye burada da
            return HASSAS_MESAJ.format(tur=kind)
        memory_id, is_new = self.memory.add(bilgi)
        return f"Hafızaya kaydedildi: {bilgi}" if is_new else f"Bu bilgi zaten hafızada vardı: {bilgi}"

    def forget_memory(self, bilgi: str) -> str:
        closest = self.memory.find_closest(bilgi)
        if closest is None:
            return "Hafıza zaten boş."
        memory_id, text, distance = closest
        if distance > 0.5:
            return f"Hafızada buna benzeyen bir bilgi yok. En yakın kayıt: '{text}' (silinmedi)."
        self.memory.delete(memory_id)
        return f"Hafızadan silindi: {text}"

    # ---------------- Dosyalar ----------------
    def list_directory(self, klasor: str) -> str:
        folder = _path(klasor)
        if not folder.is_dir():
            return f"Klasör bulunamadı: {folder}"
        entries = sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        lines = []
        for entry in entries[:200]:
            if entry.is_dir():
                lines.append(f"[klasör] {entry.name}")
            else:
                try:
                    lines.append(f"{entry.name} ({entry.stat().st_size / 1024:.1f} KB)")
                except OSError:
                    lines.append(entry.name)
        more = f"\n... ve {len(entries) - 200} öğe daha" if len(entries) > 200 else ""
        return f"{folder} içeriği ({len(entries)} öğe):\n" + "\n".join(lines) + more

    def read_file(self, dosya_yolu: str) -> str:
        path = _path(dosya_yolu)
        if not path.is_file():
            path = _bare_file(dosya_yolu) or path
        if not path.is_file():
            return f"Dosya bulunamadı: {path}"
        raw = path.read_bytes()[:_MAX_READ_BYTES]
        if b"\x00" in raw[:4096]:
            return f"{path.name} bir metin dosyası değil (ikili dosya), okunamaz."
        for encoding in ("utf-8-sig", "cp1254"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    def write_to_file(self, dosya_yolu: str, icerik: str) -> str:
        path = _path(dosya_yolu)
        path.parent.mkdir(parents=True, exist_ok=True)
        existed = path.exists()
        path.write_text(icerik, encoding="utf-8", newline="")  # satır sonları modelin yazdığı gibi kalır
        return f"{path} {'güncellendi' if existed else 'oluşturuldu'} ({len(icerik)} karakter)."

    # ---------------- Komut çalıştırma ----------------
    def execute_terminal(self, komut: str) -> str:
        proc = subprocess.run(komut, shell=True, capture_output=True, timeout=60, cwd=Path.home())
        out = _decode_console(proc.stdout).strip()
        err = _decode_console(proc.stderr).strip()
        result = f"Çıkış kodu: {proc.returncode}"
        if out:
            result += f"\nÇıktı:\n{out}"
        if err:
            result += f"\nHata çıktısı:\n{err}"
        return result

    def execute_python(self, kod: str) -> str:
        # Kod asistanın kendi sürecinde değil, ayrı bir Python sürecinde çalışır:
        # çökerse veya sonsuz döngüye girerse asistanı etkilemez.
        with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as f:
            f.write(_print_last_expression(kod))
            script = f.name
        try:
            env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
            proc = subprocess.run([sys.executable, script], capture_output=True, timeout=60,
                                  cwd=Path.home(), env=env)
        except subprocess.TimeoutExpired:
            return "Kod 60 saniyede bitmediği için durduruldu."
        finally:
            os.unlink(script)
        out = proc.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
        err = proc.stderr.decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
        if proc.returncode != 0:
            return f"Python hatası:\n{err or out}"
        return f"Çıktı:\n{out}" if out else "Kod çalıştı (ekrana bir şey yazdırmadı)."

    # ---------------- Programlar ve hatırlatma ----------------
    def open_application(self, uygulama: str) -> str:
        from screen_control import (FocusGuard, bring_browser_to_front, bring_new_window_to_front, find_window,
                                    normalize, raise_window, top_windows, window_did_not_appear, work_window)
        target = _APP_ALIASES.get(uygulama.strip().lower(), uygulama.strip().strip('"'))
        if re.match(r"^(www\.|[\w-]+\.(com|org|net|tr|io|dev)(/|$))", target, re.I):
            target = "https://" + target  # "youtube.com" gibi şemasız adresler
        name = uygulama
        # "Belgeler", "İndirilenler", "~/Desktop" gibi klasörler gerçek yerlerinde açılır (OneDrive dahil).
        folder = _known_folder(target) or (_path(target) if target.startswith("~") else None)
        if folder and folder.exists():
            target, name = str(folder), folder.name
        before = {h for h, _ in top_windows()}
        guard = FocusGuard()  # açılan program odağı kaparsa kullanıcının penceresine geri verilir
        try:
            os.startfile(target)
        except OSError:
            # Başlat menüsündeki kısayollarda ara (ör. "spotify", "discord", "visual studio code").
            wanted = uygulama.strip().lower()
            shortcuts = [p for d in _START_MENU_DIRS if d.is_dir() for p in d.rglob("*.lnk")]
            matches = [p for p in shortcuts if wanted in p.stem.lower()]
            if not matches:
                # Program değil ama bu adla açık bir pencere var ("Test Defteri'ne yaz" isteğinde model
                # switch_window yerine open_application çağırıp vazgeçiyordu): o pencere seçilir.
                window = find_window(uygulama)
                if window:
                    raise_window(window[0])
                    self.window_appeared = True
                    return f"'{window[1]}' zaten açık; bu pencere seçildi."
                return f"'{uygulama}' bulunamadı. Tam program adını veya dosya yolunu deneyin."
            best = min(matches, key=lambda p: len(p.stem))
            os.startfile(best)
            name = best.stem
        # Açılan pencere odağı almadan görünür kılınır ve çalışılan pencere olur: ekran araçları ona arka
        # planda yazar ve tıklar, kullanıcının klavyesi kendi penceresinde kalır.
        if re.match(r"https?://", target):
            title = bring_browser_to_front(guard=guard)
        else:
            scheme = re.match(r"^([a-z][\w-]+):(?!\\)", target, re.I)  # ms-settings:sound, spotify:search:...
            hint = _URI_WINDOWS.get(scheme.group(1).lower(), scheme.group(1)) if scheme else name
            title = bring_new_window_to_front(before, hint=hint, guard=guard)
        self.window_appeared = title is not None
        if not title:
            # Pencere gelmeden ekranda işlem yapılırsa öndeki başka bir programa yazılır; ekran araçları
            # doğru pencere görülene kadar işlem yapmaz.
            window_did_not_appear()
            return (f"'{name}' başlatıldı ama penceresi görünmedi. Ekranda işlem yapmadan önce look_at_screen "
                    "ile bak ya da switch_window ile doğru pencereyi seç.")
        note = ""
        if self._get_screen and re.search(r"notepad|not defteri", normalize(f"{target} {title}")) and work_window():
            note = self._get_screen().ensure_blank_document(work_window())
        return f"'{name}' açıldı (pencere: '{title}')." + note

    def media_control(self, eylem: str) -> str:
        """Klavyenin medya tuşlarını kullanır: hangi oynatıcı çalıyorsa (Spotify, tarayıcı) onu kontrol eder."""
        import pyautogui
        keys = {"oynat_duraklat": ("playpause", 1, "Oynat/duraklat tuşuna basıldı"),
                "sonraki": ("nexttrack", 1, "Sonraki parçaya geçildi"),
                "onceki": ("prevtrack", 1, "Önceki parçaya geçildi"),
                "ses_ac": ("volumeup", 5, "Ses açıldı (5 kademe)"),
                "ses_kis": ("volumedown", 5, "Ses kısıldı (5 kademe)"),
                "sessiz": ("volumemute", 1, "Ses kapatıldı/açıldı")}
        from arguman_duzelt import medya_esanlami
        key = medya_esanlami(eylem)  # "duraklat", "durdur", "pause" -> oynat_duraklat
        if key not in keys:
            return f"Bilinmeyen eylem: {eylem}. Geçerli eylemler: {', '.join(keys)}"
        name, times, message = keys[key]
        pyautogui.press(name, presses=times, interval=0.05)
        return message + "."

    def schedule_task(self, mesaj: str, saniye: int | None = None, saat: str | None = None) -> str:
        now = datetime.now()
        if saat:
            match = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", saat)
            if not match or int(match.group(1)) > 23 or int(match.group(2)) > 59:
                return "Saat SS:DD biçiminde olmalı, ör. 15:30."
            when = now.replace(hour=int(match.group(1)), minute=int(match.group(2)), second=0, microsecond=0)
            if when <= now:
                when += timedelta(days=1)
            delay = (when - now).total_seconds()
        elif saniye:
            delay = saniye
            when = now + timedelta(seconds=saniye)
        else:
            return "Ne zaman hatırlatacağımı söyleyin: saniye ya da saat verin."
        if not 1 <= delay <= 7 * 24 * 3600:
            return "Süre 1 saniye ile 7 gün arasında olmalı."

        def remind():
            print(f"\n[HATIRLATMA] {mesaj}")
            if self.notify and self.notify(mesaj):
                return
            # Arayüz kapalıysa Windows mesaj kutusu (diğer pencerelerin üstünde).
            ctypes.windll.user32.MessageBoxW(0, mesaj, "Asistan hatırlatması", 0x40 | 0x1000)

        timer = threading.Timer(delay, remind)
        timer.daemon = True
        timer.start()
        day = "" if when.date() == now.date() else " yarın" if when.date() == (now + timedelta(days=1)).date() else f" {when:%d.%m}"
        return f"Hatırlatma kuruldu:{day} saat {when:%H:%M} civarında '{mesaj}' (asistan açık kaldığı sürece)."

    # ---------------- Ekran ----------------
    def look_at_screen(self, soru: str = "") -> str:
        text, image = self._get_screen().observe(soru)
        self.last_image = image
        return text

    def click_on_screen(self, hedef: str, cift_tik: bool = False) -> str:
        return self._get_screen().click(hedef, double=cift_tik)

    def type_text(self, metin: str, hedef: str = "", enter: bool = False) -> str:
        return self._get_screen().type_text(metin, hedef, enter)

    def press_key(self, tus: str) -> str:
        return self._get_screen().press_key(tus)

    def scroll_screen(self, yon: str, miktar: int = 5) -> str:
        return self._get_screen().scroll(yon, miktar)

    def switch_window(self, pencere: str) -> str:
        return self._get_screen().switch_window(pencere)

    def wait(self, saniye: int) -> str:
        saniye = max(1, min(saniye, 15))
        time.sleep(saniye)
        return f"{saniye} saniye beklendi."

    def describe_camera(self, soru: str = "") -> str:
        text, image = self._get_vision().describe_camera(soru)
        self.last_image = image
        return text
