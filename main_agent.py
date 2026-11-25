import hashlib
import json
import re
import threading
import uuid
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from datetime import datetime
from types import SimpleNamespace

from config import config
import derin_arastirma
import kod_yonlendirme as yonlendir
from kod_yanitlari import kod_yaniti
from arguman_duzelt import KAYNAKCA_NOTU, duzelt, literatur_sorgusu, sistem_ayari, youtube_gezinme, zaman_belli_mi
from guvenlik import HASSAS_MESAJ, ICERIK_MESAJI, hassas_veri, icerik_talimati, onay_cevabi, onay_gerekli
from llm_manager import parse_model_output, visible_stream_text
from prompts import (ACTION_CLAIM_NUDGE, BLOCKED_MESSAGE, FAILSAFE_MESSAGE, FINAL_NUDGE, KONUM_SORUSU, ONAY_RED,
                     ONAY_SORUSU, OPENED_ONLY, OPENED_WINDOW, REPEATED_FAILURE, SCREEN_CHECK, SCREEN_CHECK_ALT,
                     SCREEN_CHECK_PREFIX, SCREEN_FIX, SCREEN_GIVE_UP, SCREEN_PLAN, SCREEN_PLAN_GO, UNDONE_CLAIM,
                     UNFINISHED_NUDGE, UNPROVEN_NOTE, ZAMAN_SORUSU, build_messages)
from tool_schemas import CONTENT_SOURCE_TOOLS, DANGEROUS_TOOLS, KOD_ARACLARI, UNTRUSTED_SOURCE_TOOLS, tools_list
from arguman_duzelt import kisayol_emri
from turkce_ifade import kucuk

GECICI_DURUM_NOTU = ("Kullanıcının söylediği anlık bir his ya da durum; hafızaya kaydedilecek kalıcı bir bilgi değil, "
                     "kaydetme. Araç çağırmadan kısa ve içten bir cevap ver.")
EPOSTA_SORUSU = "Kime göndereyim? Alıcının e-posta adresini yazar mısın? Göndermeden önce metni sana gösterip onay alacağım."
_BASARISIZLIK_RE = re.compile(r"bulunamadı|bulamadım|açılamadı|açamadım|yüklü değil|kurulu değil|yok\b", re.I)
_DURUM_SORUSU = re.compile(r"(açık|kapalı|aktif|bağlı) ?m[ıi]\b|durum|düzey|seviye|yüzde kaç|parlaklı[kğ]ı? kaç")

_HISTORY_START = 2  # 0: sabit sistem istemi, 1: bağlam (tarih, hafıza), 2..: sohbet geçmişi
_SCREEN_TOOLS = {"look_at_screen", "click_on_screen", "type_text", "press_key", "scroll_screen", "switch_window"}
# Araç çağırmadan "yaptım" demek: ölçümde model "Enter tuşuna bastım", "Bilgi kaydedildi" gibi
# yapılmamış işler söyleyebiliyordu. Bu kalıplar görülürse model bir kez uyarılır.
_ACTION_CLAIM_RE = re.compile(
    r"\b(kaydettim|kaydedildi|kaydediyorum|not aldım|not ettim|bilgilerime|ekledim|eklendi|aklımda tutacağım|"
    r"bastım|basıldı|açtım|açıldı|yazdım|yazıldı|tıkladım|"
    r"tıklandı|kurdum|kuruldu|sildim|silindi|hatırlatacağım|unutmayacağım|hafızama|duraklattım|duraklatıldı|"
    r"durdurdum|durduruldu|oynatıyorum|oynatıldı|başlattım|başlatıldı|devam ettirdim|devam ettirildi|"
    r"kapattım|kapatıldı|geçtim|geçildi|güncellendi|güncelledim|ayarlandı|ayarladım)\b", re.IGNORECASE)
# İddia edilen işe göre uyarıda önerilen araç (genel uyarı "Enter'a bas" gibi durumlarda yetmiyordu).
# Kullanıcının kendi denemesinde model araç çağırmadan "Spotify açıldı", "şarkı duraklatıldı" demişti.
# Önekler Türkçe ses değişimini de kapsar: "kaydet" -> "kaydedildi" (t -> d).
_CLAIM_TOOLS = [("güncelle", "schedule_task"), ("ayarla", "schedule_task"), ("kaydet", "save_memory"), ("kayded", "save_memory"), ("not al", "save_memory"),
                ("not et", "save_memory"), ("bilgilerime", "save_memory"), ("aklımda", "save_memory"),
                ("unutmayaca", "save_memory"),
                ("hafıza", "save_memory"), ("bas", "press_key"), ("aç", "open_application"),
                ("yaz", "type_text"), ("tıkla", "click_on_screen"), ("kur", "schedule_task"),
                ("hatırlataca", "schedule_task"), ("sil", "forget_memory"), ("duraklat", "media_control"),
                ("durdur", "media_control"), ("oynat", "media_control"), ("devam", "media_control"),
                ("başlat", "media_control"), ("geç", "media_control"), ("kapat", "press_key")]


# Araç kullanılan bir turda model araç çağırmadan "şimdi 7'ye tıklayalım" gibi bir planla bitirirse iş
# yarım kalmıştır (ölçümde ekran görevlerinde oluyordu); model devam etmesi için uyarılır.
_UNFINISHED_RE = re.compile(
    r"\b(tıklayalım|tıklıyorum|tıklayacağım|yazalım|yazıyorum|yazacağım|basalım|basıyorum|basacağım|"
    r"giriyoruz|gireceğim|girelim|açalım|açıyorum|açacağım|devam edelim|devam ediyorum|yapalım|"
    r"yapıyorum|yapacağım|bakalım|bakıyorum|bakacağım|seçelim|seçiyorum|gerçekleştireceğim|gerçekleştiriyorum|"
    # Zorlu testte: "hatırlatma kuruyorum", "ekranı inceleyelim" deyip araç çağırmadan bitiriyordu.
    r"inceleyelim|inceliyorum|kuruyorum|kuruluyor|kuralım|ayarlıyorum|ayarlayayım|kaydediyorum|kaydedeyim|"
    # "Google'ı aç ve kutuya yaz": açıp "yazmak için biraz bekleyin" deyip bırakıyordu (Kaggle, 2026-11-02)
    r"bekleyin|yazmak için|yazabilmek için)\b"
    # Planın kalan adımını araç çağırmak yerine yazmak ("bas: enter"): ölçümde cevap yalnızca buydu.
    r"|^\s*(\d+\.\s*)?(yaz|tıkla|bas)\s*:", re.IGNORECASE | re.MULTILINE)
# Ekranda istenen eylemler; "ekranımda ne var?" gibi sorularda plan ve denetim gereksiz.
_ACTION_REQUEST_RE = re.compile(r"\b(tıkla|bas|yaz|aç|kapat|seç|kaydet|gönder|oynat|doldur|sil|işaretle|yap|hesapla|"
                                r"değiştir|indir|yükle|kaydır|geç|ara\b|durdur|başlat|git|gir|çal|al\b|alıp|bul|ekle|"
                                r"çıkar|topla|çarp|böl)", re.IGNORECASE)
# Eylem sayılmayan sözcükler: programı açmak ve fiille başlayan adlar ("İndirilenler klasörümü aç" isteğinde
# "indir" eylem sanılıp gereksiz bir plan yapılıyor, klasördeki bir dosyaya tıklanıyordu).
_NOT_ACTION_RE = re.compile(r"\b(aç\w*|indirilen\w*|yazıyor\w*|yazan\w*|yazılı\w*|başlat menü\w*|yazıcı\w*|yazı tip\w*|yazılım\w*|basit\w*|yapay\w*|"
                            r"bulut\w*|geçmiş\w*|giriş\w*|alt\w*|alan\w*|albüm\w*)", re.IGNORECASE)
# Programın içindeki bir yeri açma isteği ("Ayarlar'da Ses sayfasını aç"): plan gerekmez ama açılan
# pencereye bakılıp sonuç denetlenir; model var olmayan bir ms-settings adresi açıp "açıldı" diyordu.
_IN_APP_RE = re.compile(r"sayfa|sekme|bölüm|menü|ayar|klasör", re.IGNORECASE)
# Program açıldıktan sonra ekranda iş sürecekse ekran hemen okunup sonuca eklenir. Ölçümde model
# bakmadan var olmayan alanlara ("Sayı girişi") yazmaya çalışıyor ya da yapmadığı işi yapmış sayıyordu.
# Web adreslerinde sayfa henüz yüklenmemiş olur.
_URL_RE = re.compile(r"^\s*(https?://|www\.)", re.IGNORECASE)


def _wants_screen_work(user_message: str) -> bool:
    """İstekte programı açmanın dışında bir ekran eylemi de var mı? (plan adımı bunun için yapılır)"""
    return bool(_ACTION_REQUEST_RE.search(_NOT_ACTION_RE.sub(" ", user_message)))


# Ayar anahtarlarına (Bluetooth, karanlık mod...) yalnızca istek bir ayarı değiştirmeyi içeriyorsa tıklanır.
# "Bluetooth ayarlarını aç" sayfayı açmaktır, "Bluetooth'u aç" ayarı değiştirmek: sayfa/ayar açma kalıpları
# çıkarıldıktan sonra geriye bir değiştirme fiili kalıyor mu diye bakılır.
_SETTING_VERB_RE = re.compile(r"\b(aç|kapat|etkinleştir|devre dışı|işaretle|seç|değiştir|aktif|pasif)", re.IGNORECASE)
_OPEN_PAGE_RE = re.compile(r"\b\w*(ayar|sayfa|menü|bölüm|sekme|pencere|klasör|uygulama|program)\w*('\w*)?"
                           r"\s+(aç|git|gir)\w*", re.IGNORECASE)


def _may_change_settings(user_message: str) -> bool:
    return bool(_SETTING_VERB_RE.search(_OPEN_PAGE_RE.sub(" ", user_message)))


def _after_open(user_message: str, target: str, switching: bool = False) -> tuple[bool, bool]:
    """open_application ya da switch_window'dan sonra (ekrana bakılacak mı, plan yapılacak mı). Ayarlar sayfası
    bir ayarı değiştirmek için açıldıysa ("Bluetooth'u aç") anahtarın şu anki durumu görülmeli: açık bir
    anahtara tıklamak onu kapatır. Pencereye geçerken "geç" fiili ekran işi sayılmaz ("Spotify'a geç")."""
    if _URL_RE.match(target):
        return False, False
    if switching:
        user_message = re.sub(r"\bgeç\w*", " ", user_message, flags=re.IGNORECASE)
    toggling = target.strip().lower().startswith("ms-settings:") and _may_change_settings(user_message)
    plan = _wants_screen_work(user_message) or toggling
    return plan or bool(_IN_APP_RE.search(user_message)), plan


# Araç kullanılan bir turda yapılmamış bir eylemi söylemek: Ayarlar'da sayfa doğrudan adresle açıldığı
# halde model "Ses butonuna tıkladık" diyordu. (iddia, iddiayı doğrulayan araçlar, önerilecek araç)
_UNDONE_CLAIMS = [
    (re.compile(r"\btıkla(dım|dık|ndı|ttım)\b", re.IGNORECASE), {"click_on_screen"}, "click_on_screen"),
    (re.compile(r"\b(yazdım|yazdık|yazıldı)\b", re.IGNORECASE), {"type_text", "write_to_file", "save_memory"},
     "type_text"),
    # Ölçümde: hava durumuna bakıp schedule_task çağırmadan "hatırlatma kuruldu", hesaplayıp save_memory
    # çağırmadan "hafızama kaydedildi", mesaj yazıp göndermeden "gönderildi" dedi.
    (re.compile(r"\b(kurdum|kuruldu|kurulmuştur)\b|hatırlatma\w*\s+(\w+\s+)?(ayarlandı|oluşturuldu|ayarladım)",
                re.IGNORECASE), {"schedule_task"}, "schedule_task"),
    (re.compile(r"\b(kaydettim|kaydedildi|kaydedilmiştir|not aldım|not ettim)\b", re.IGNORECASE),
     {"save_memory", "write_to_file"}, "save_memory"),
    (re.compile(r"\b(gönderdim|gönderildi|yolladım|yollandı|ilettim|iletildi)\b", re.IGNORECASE),
     {"press_key", "click_on_screen"}, "press_key"),
    (re.compile(r"\b(sildim|silindi|silinmiştir)\b", re.IGNORECASE),
     {"forget_memory", "execute_terminal", "execute_python", "click_on_screen", "press_key"}, "forget_memory"),
]


def _undone_claim(content: str, tools_used: set[str]) -> tuple[str, str] | None:
    for pattern, proving_tools, tool in _UNDONE_CLAIMS:
        match = pattern.search(content)
        if match and not proving_tools & tools_used:
            return match.group(0), tool
    return None


# Modelin uydurduğu araç adları için yol gösterme (zorlu testte "delete_file" çağırıp vazgeçiyordu).
_UNKNOWN_TOOL_HINTS = {
    name: hint for names, hint in [
        (("delete_file", "remove_file", "delete", "remove", "delete_folder", "move_to_trash"),
         " Dosya silmek için execute_terminal ile del komutunu kullan."),
        (("send_message", "send_email", "send_mail", "whatsapp_send"),
         " Mesaj göndermek için uygulamayı open_application ile açıp type_text ve press_key kullan."),
        (("get_time", "get_date", "current_time"), " Tarih ve saat bağlam mesajında yazıyor; araç gerekmez."),
    ] for name in names
}

# Aynı başarısız çağrıyı tekrarlamak (ör. var olmayan bir alana üç kez yazmaya çalışmak) engellenir.
_FAILED_RE = re.compile(r"bulunamadı|Hiçbir şey yazılmadı|adında bir öğe yok|hata verdi|Eksik argüman|Bilinmeyen tuş|"
                        r"kullanılamaz|okunamadı|tıklanmadı")


# Plan biçimindeki bir adım ("2. bas: enter"). Model planın kalan adımını araç çağırmak yerine metin olarak
# yazabiliyor; uyarılınca da plan isteğindeki örneği kopyalıyordu. Bu satırlar doğrudan araç çağrısına çevrilir.
_PLAN_STEP_RE = re.compile(r"^\s*(?:\d+\.\s*)?(yaz|tıkla|bas)\s*:\s*(.+?)\s*$", re.IGNORECASE)
_PLAN_TOOLS = {"yaz": ("type_text", "metin"), "tıkla": ("click_on_screen", "hedef"), "tikla": ("click_on_screen", "hedef"),
               "bas": ("press_key", "tus")}


def _plan_steps_as_calls(text: str) -> list[dict]:
    """Metin yalnızca plan adımlarından oluşuyorsa araç çağrıları; değilse boş liste."""
    lines = [line for line in text.splitlines() if line.strip()]
    calls = []
    for line in lines:
        match = _PLAN_STEP_RE.match(line)
        if not match:
            return []
        tool, argument = _PLAN_TOOLS[match.group(1).lower().replace("i̇", "i")]  # "TIKLA".lower() == "tikla"
        calls.append({"name": tool, "arguments": {argument: match.group(2).strip("'\"“”‘’ ")}})
    return calls


_REFUSAL_RE = re.compile(r"yapamam|yapamıyorum|yapamadım|mümkün değil|olanağım yok|erişimim yok", re.IGNORECASE)


_HARFSIZ = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def _grounded(konum: str, known: str) -> bool:
    """Konum, kullanıcının söylediklerinde, hafızada ya da araç sonuçlarında geçiyor mu (uydurma değil mi)?
    Türkçe harfsiz yazılan ("balikesirde") ve tek harfi kaymış ("erzrumda") şehir de söylenmiş sayılır: model adı
    doğru yazınca kullanıcıya şehri yeniden sormayalım."""
    known = kucuk(known).translate(_HARFSIZ)
    known_words = re.findall(r"\w+", known)
    for w in re.findall(r"\w+", kucuk(konum).translate(_HARFSIZ)):
        if len(w) < 3:
            continue
        if w[:4] in known:
            return True
        if len(w) >= 5 and any(SequenceMatcher(None, w, k[:len(w)]).ratio() >= 0.8 for k in known_words if len(k) >= 4):
            return True
    return False


def _claim_tool(claim: str) -> str | None:
    claim = claim.lower()
    return next((t for prefix, t in _CLAIM_TOOLS if claim.startswith(prefix)), None)


@dataclass
class AgentEvent:
    kind: str  # "status" | "partial" | "tool_call" | "tool_result" | "final" | "error"
    text: str = ""
    tool: str | None = None
    arguments: dict = field(default_factory=dict)
    blocked: bool = False
    image: str | None = None


def content_to_text(content) -> str:
    """Mesaj içeriğini (metin, parça listesi veya sözlük) düz metne çevirir."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, dict):
        return str(content.get("text") or "").strip()
    if isinstance(content, (list, tuple)):
        return "\n".join(t for t in (content_to_text(c) for c in content) if t).strip()
    return ""


def history_to_messages(history, limit: int) -> list[dict]:
    """Sohbet geçmişini modele verilecek mesajlara çevirir; araç adımları atlanır."""
    out: list[dict] = []
    for msg in history or []:
        get = msg.get if isinstance(msg, dict) else lambda k, m=msg: getattr(m, k, None)
        role, metadata = get("role"), get("metadata")
        if role not in ("user", "assistant") or (metadata and metadata.get("title")):
            continue
        text = content_to_text(get("content"))
        if not text:
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n" + text
        else:
            out.append({"role": role, "content": text})
    out = out[-limit:] if limit else []
    while out and out[0]["role"] != "user":
        out.pop(0)
    return out


def answer_digest(text: str) -> str:
    return hashlib.sha1(text.strip().encode("utf-8")).hexdigest()


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + f"\n...[{len(text) - limit} karakter kısaltıldı]"


class LeadAgent:
    def __init__(self, llm=None, memory=None, tools=None, vision=None, screen=None, preload=True):
        if memory is None:
            from memory_manager import MemoryManager
            memory = MemoryManager()
        self.memory = memory
        self.llm = llm
        self._vision = vision
        self._screen = screen
        self._lazy_lock = threading.Lock()
        self._llm_ready = threading.Event()
        if llm is not None:
            self._llm_ready.set()
        if tools is None:
            from tools import AssistantTools
            tools = AssistantTools(memory=self.memory, get_vision=self.get_vision, get_screen=self.get_screen)
        self.tools = tools
        self._loader = None
        self._setting_request = ""  # bu turdaki istek bir ayarı değiştirmeyi içeriyorsa istek metni
        self._pending = None  # kullanıcı onayı bekleyen çağrı: {"name", "arguments", "kategori"}
        if preload and llm is None:
            self._loader = threading.Thread(target=self._preload, daemon=True, name="model-yukleyici")
            self._loader.start()

    # ---------------- Model yükleme ----------------
    def _load_llm(self):
        try:
            from llm_manager import LLMManager
            self.llm = LLMManager()
        except Exception as e:  # içe aktarma hatası bile olsa sohbet sonsuza kadar beklememeli
            self.llm = SimpleNamespace(ready=False, load_error=f"{type(e).__name__}: {e}",
                                       device_desc="", adapter_loaded=False)
        finally:
            self._llm_ready.set()

    def _preload(self):
        self._load_llm()
        if config.PRELOAD_VISION:
            self.get_vision().ensure_loaded()

    def get_vision(self):
        with self._lazy_lock:
            if self._vision is None:
                from vision_action import VisionActionManager
                self._vision = VisionActionManager()
        return self._vision

    def get_screen(self):
        with self._lazy_lock:
            if self._screen is None:
                from screen_control import ScreenController
                self._screen = ScreenController(get_vision=self.get_vision, setting_guard=self._setting_guard)
        return self._screen

    def _setting_guard(self, element) -> str | None:
        """Ekrandaki bir ayar öğesine (anahtar, onay kutusu) tıklanmaması gerekiyorsa nedeni. Tıklamak için bu
        turdaki istek bir ayarı değiştirmeyi içermeli, öğenin adı istekte geçmeli ("Bluetooth'u aç" ->
        'Bluetooth' anahtarı) ve öğe istenenin tersi durumda olmalı: açık bir anahtara tıklamak onu kapatır."""
        from screen_control import normalize
        request = normalize(self._setting_request)
        words = [w for w in normalize(element.name).split() if len(w) >= 4]
        if not request or not any(w[:5] in request for w in words):
            return "kullanıcı bu ayarı değiştirmeyi açıkça istemedi; gerekiyorsa kullanıcıya sor"
        wants_on = re.search(r"\b(ac|etkinlestir|aktif)", request) is not None
        wants_off = re.search(r"\b(kapat|devre disi|pasif)", request) is not None
        if element.value in ("açık", "işaretli", "seçili") and wants_on and not wants_off:
            return f"zaten {element.value}, tıklamak tersine çevirirdi"
        if element.value in ("kapalı", "işaretsiz") and wants_off and not wants_on:
            return f"zaten {element.value}"
        return None

    def status(self) -> dict:
        vision = self._vision
        return {
            "llm_ready": self._llm_ready.is_set() and self.llm is not None and self.llm.ready,
            "llm_loading": not self._llm_ready.is_set(),
            "llm_error": getattr(self.llm, "load_error", None),
            "llm_device": getattr(self.llm, "device_desc", ""),
            "adapter": getattr(self.llm, "adapter_loaded", False),
            "vision_ready": bool(vision and vision.model is not None),
            "vision_device": getattr(vision, "device", None),
            "vision_error": getattr(vision, "load_error", None),
        }

    # ---------------- Ana döngü ----------------
    def run(self, user_message: str, history=None, cancel: threading.Event | None = None):
        """İsteği işler ve arayüz için AgentEvent'ler üretir. cancel ayarlanırsa en kısa sürede durur."""
        cancel = cancel or threading.Event()
        user_message = (user_message or "").strip()
        if not user_message:
            yield AgentEvent("final", "Lütfen bir mesaj yazın.")
            return
        if not self._llm_ready.is_set():
            yield AgentEvent("status", "Dil modeli yükleniyor, ilk açılışta biraz sürebilir...")
            if self._loader is None:
                self._load_llm()
            self._llm_ready.wait()
        if not self.llm.ready:
            yield AgentEvent("error", f"Dil modeli yüklenemedi: {self.llm.load_error}")
            return

        # Önceki tur onay sorduysa: "evet" bekleyen çağrıyı çalıştırır, "hayır" iptal eder; başka bir istek
        # gelirse bekleyen iş unutulur (onay yalnızca hemen ardından gelen cevapla verilir).
        pending, self._pending = self._pending, None
        if pending:
            answer = onay_cevabi(user_message)
            if answer is False:
                yield AgentEvent("final", ONAY_RED)
                return
            if answer is True:
                yield from self._loop(user_message, history, cancel, confirmed=pending)
                return
        sabit = kod_yaniti(user_message)
        if sabit:  # yüzde hesabı, satın alma, yarınki loto, UAC: cevap baştan belli (kod_yanitlari.py)
            self._log([{"role": "user", "content": user_message}, {"role": "assistant", "content": sabit}], sabit)
            yield AgentEvent("final", sabit)
            return
        if config.DERIN_ARASTIRMA and derin_arastirma.istek_mi(user_message):
            # "X hakkında detaylı araştırma yap": adımları kod yürütür (arama, makale, sayfa okuma, not, rapor)
            answer = ""
            gecmis = history_to_messages(history, config.HISTORY_MESSAGES)
            onceki = next((m["content"] for m in reversed(gecmis) if m["role"] == "user"), "")
            for event in derin_arastirma.arastir(user_message, self.tools, self.llm, cancel, AgentEvent,
                                                 visible_stream_text, onceki):
                if event.kind == "final":
                    answer = event.text
                yield event
            if answer:
                self._log([{"role": "user", "content": user_message}, {"role": "assistant", "content": answer}], answer)
            return
        yield from self._loop(user_message, history, cancel)

    @staticmethod
    def _zorunlu_cagri(user_message: str, messages: list[dict]) -> dict | None:
        """Model araç çağırmadı ama istek açıkça bir aracı gerektiriyor (kod_yonlendirme.py)."""
        gecmis = [str(m.get("content") or "") for m in messages[_HISTORY_START:-1] if m.get("role") == "user"]
        hafiza = str(messages[1].get("content") or "") if len(messages) > 1 else ""
        if ip := yonlendir.ip_cagrisi(user_message):
            return {"name": "execute_terminal", "arguments": ip}
        if hava := yonlendir.hava_cagrisi(user_message, " ".join(gecmis), hafiza):
            return {"name": "get_weather", "arguments": hava}
        if video := yonlendir.son_video_cagrisi(user_message, gecmis):
            return {"name": "youtube_play", "arguments": video}
        return None

    @staticmethod
    def _ayikla(checked: list[dict], user_message: str, messages: list[dict]) -> list[dict]:
        """Aynı turdaki çağrıları ayıklar: birebir aynı çağrı bir kez çalışır. "Hava güzelse X, kötüyse Y
        hatırlat"ta hava henüz okunmadıysa aynı yanıttaki hatırlatmalar atılır; model havayı görüp yeniden kurar
        (Kaggle 2026-11-02: hatırlatma dönüştürülünce get_weather iki kez çalışıyor, hatırlatma eksik kalıyordu)."""
        gorulen, sonuc = set(), []
        for d in checked:
            anahtar = json.dumps(d["call"], sort_keys=True, ensure_ascii=False, default=str)
            if anahtar not in gorulen:
                gorulen.add(anahtar)
                sonuc.append(d)
        hava_okundu = any(tc["function"]["name"] == "get_weather" for m in messages[_HISTORY_START:]
                          for tc in (m.get("tool_calls") or []))
        if (not hava_okundu and yonlendir.kosullu_hava(user_message)
                and any(d["call"]["name"] == "get_weather" for d in sonuc)):
            sonuc = [d for d in sonuc if d["call"]["name"] != "schedule_task"]
        return sonuc

    def _precheck(self, call: dict, user_message: str, messages: list[dict], confirmed: set[str],
                  content_read: bool, tainted: bool) -> dict:
        """Çağrı çalışmadan önce: argümanlar kodla düzeltilir (gün, saat, miktar, konum, medya eylemi); bilgi
        eksikse ya da iş geri alınamazsa araç çalıştırılmaz, kullanıcıya sorulur. Dönüş: {"tur": "gec" | "sor" |
        "onay", "call", "not", "soru", "kategori"}."""
        name, args = call["name"], call["arguments"]
        if name is None or not isinstance(args, dict):
            return {"tur": "gec", "call": call, "not": ""}
        baglam = " ".join(str(m.get("content") or "") for m in messages[_HISTORY_START:])
        name, args, note = duzelt(name, args, user_message, baglam=baglam)
        if name == "save_memory" and yonlendir.gecici_durum(user_message):
            return {"tur": "at", "not": GECICI_DURUM_NOTU}  # "yorgunum" kalıcı bir bilgi değil
        if name == "schedule_task" and yonlendir.kosullu_hava(user_message) and not any(
                tc["function"]["name"] == "get_weather" for m in messages[_HISTORY_START:]
                for tc in (m.get("tool_calls") or [])):
            # "hava güzelse X, kötüyse Y hatırlat": model havaya bakmadan iki hatırlatma birden kuruyordu
            hava = yonlendir.hava_cagrisi(user_message + " hava")
            if hava:
                name, args, note = duzelt("get_weather", hava, user_message, baglam=baglam)
        if name == "schedule_task" and (not_ := yonlendir.yagmur_yok_notu(
                user_message, [str(m.get("content") or "") for m in messages[_HISTORY_START:] if m.get("role") == "tool"])):
            return {"tur": "at", "not": not_}
        if (name == "open_application" and str(args.get("uygulama", "")).lower().startswith("mailto:")
                and "@" not in str(args.get("uygulama", ""))):
            return {"tur": "sor", "soru": EPOSTA_SORUSU}  # model "mailto:patronun_mail_adresi" uyduruyordu
        call = {"name": name, "arguments": args}
        if (tainted and name in DANGEROUS_TOOLS) or (content_read and icerik_talimati(name, args, user_message)):
            return {"tur": "gec", "call": call, "not": ""}  # okunan içerikten gelen talimat: çalışırken engellenir
        # Bağlam (hafıza), sohbet geçmişi, istek ve bu turun araç sonuçları; sistem istemi hariç.
        known = kucuk(" ".join(str(m.get("content") or "") for m in messages[1:]))
        if name == "get_weather" and not _grounded(str(args.get("konum", "")), known):
            return {"tur": "sor", "soru": KONUM_SORUSU}  # model kullanıcının söylemediği bir şehri uyduruyordu
        if (name == "schedule_task" and
                not zaman_belli_mi(" ".join(str(m.get("content") or "") for m in messages[_HISTORY_START:]))):
            return {"tur": "sor", "soru": ZAMAN_SORUSU}
        needs = onay_gerekli(name, args, user_message)
        if needs and needs[0] not in confirmed:
            return {"tur": "onay", "call": call, "kategori": needs[0], "soru": ONAY_SORUSU.format(aciklama=needs[1])}
        return {"tur": "gec", "call": call, "not": note}

    def _loop(self, user_message: str, history, cancel: threading.Event, confirmed: dict | None = None):
        tools = tools_list(config.DANGEROUS_TOOLS_ENABLED, config.KOD_ARACLARINI_GOSTER)
        # Listede görünmeyen kod araçları da çalışır: kod (arguman_duzelt) ya da araç sonucundaki not onlara yönlendirir.
        allowed = {t["function"]["name"] for t in tools} | KOD_ARACLARI
        self._setting_request = user_message if _may_change_settings(user_message) else ""
        if hasattr(self._screen, "new_turn"):
            self._screen.new_turn()  # önceki isteğin penceresi artık çalışılan pencere değil
        messages = build_messages(datetime.now(), self.memory.search(user_message),
                                  history_to_messages(history, config.HISTORY_MESSAGES), user_message)
        turn_start = len(messages) - 1
        tainted = used_tool = used_screen = planned = looked = wants_plan = opened_only = bare_forced = False
        missing_app = ""
        corrected = 0
        blocked_tools: set[str] = set()  # bu turda güvenlik kurallarının engellediği araçlar
        unverified = ""
        failed_calls: set[str] = set()
        tools_used: set[str] = set()
        nudges, continues, checks, forced_prefix, claimed_tool = 0, 0, 0, "", None
        content_read = False  # web, dosya ya da ekran okundu: oradaki talimatlar kullanıcıdan gelmez
        confirmed_kinds: set[str] = set()
        if confirmed:
            # Kullanıcı bir önceki turda sorulan işi onayladı: çağrı denetimsiz çalışır, aynı türdeki sonraki
            # adımlar (mesajı yazdıktan sonra Enter) yeniden sorulmaz.
            confirmed_kinds.add(confirmed["kategori"])
            name, arguments = confirmed["name"], confirmed["arguments"]
            messages.append({"role": "assistant", "content": "", "tool_calls": [
                {"type": "function", "function": {"name": name, "arguments": arguments}}]})
            yield AgentEvent("tool_call", tool=name, arguments=arguments)
            result = self.tools.run(name, arguments)
            yield AgentEvent("tool_result", text=result, tool=name, image=getattr(self.tools, "last_image", None))
            messages.append({"role": "tool", "content": _truncate(result, config.TOOL_RESULT_CHAR_LIMIT)})
            used_tool = True
            used_screen = name in _SCREEN_TOOLS
            tools_used.add(name)

        for step in range(config.MAX_AGENT_STEPS + 1):
            final_step = step == config.MAX_AGENT_STEPS
            if final_step:
                messages.append({"role": "system", "content": FINAL_NUDGE})
            turn_start = self._fit_context(messages, tools, turn_start)

            text = ""
            # Araç kullanımı başladıktan sonraki adımlarda (ör. ekranda art arda tıklama) rastgelelik
            # hata üretiyor: model "7 artı 5" için araya fazladan düğmeler ekliyordu. Sıcaklık düşürülür.
            # Ekranda çok adımlı iş planlamak hızlı modda başarısızdı (yanlış düğmeler, ekranla çelişen
            # sonuç); ekran aracı kullanıldıktan sonraki adımlarda model kısa bir düşünme yapar.
            stream = self.llm.stream(messages, tools=None if final_step else tools, assistant_prefix=forced_prefix,
                                     temperature=config.TOOL_STEP_TEMPERATURE if used_tool else None,
                                     thinking=True if config.SCREEN_THINKING and used_screen else None)
            forced_prefix = ""
            try:
                for text in stream:
                    if cancel.is_set():
                        break
                    visible = visible_stream_text(text)
                    if visible:
                        yield AgentEvent("partial", visible)
            except Exception as e:
                yield AgentEvent("error", f"Yanıt üretilirken hata oluştu: {type(e).__name__}: {e}")
                return
            finally:
                stream.close()  # durdurulduysa GPU'daki üretimi de keser

            content, calls, _ = parse_model_output(text, allowed)
            if cancel.is_set():
                answer = (visible_stream_text(text) or "") + "\n\n_(durduruldu)_"
                yield AgentEvent("final", answer.strip())
                return
            if not calls and planned and not final_step:
                calls = _plan_steps_as_calls(content)  # "bas: enter" gibi araç yerine yazılmış plan adımları
                if calls:
                    content = ""
            # "ana sayfaya geç" (YouTube açıkken): model araç çağırmadan "döndüm" diyordu; YouTube bölümü kodla açılır.
            # Model var olmayan bir araç adı yazdıysa ("None") bu da çağrı yok sayılır.
            gecersiz = bool(calls) and all(c.get("name") not in allowed for c in calls)
            if (not calls or gecersiz) and not used_tool and not final_step:
                yt = youtube_gezinme("look_at_screen", {}, user_message,
                                     " ".join(str(m.get("content") or "") for m in messages[_HISTORY_START:]))
                if yt:
                    calls, content = [{"name": "youtube_page", "arguments": yt}], ""
                ayar = sistem_ayari("look_at_screen", user_message)
                # "Bluetooth'u kapattım" deyip araç çağırmıyorsa eylem; "Wi-Fi açık mı?" gibi açık durum sorusu da
                # ("Ayarlar'a bakın" diyordu). "Bluetooth nedir" gibi genel sorular kodla çağrılmaz.
                if ayar and (ayar.get("deger") or _DURUM_SORUSU.search(user_message.lower())):
                    calls, content = [{"name": "system_setting", "arguments": ayar}], ""
                if not calls or gecersiz:
                    zorunlu = self._zorunlu_cagri(user_message, messages)
                    if zorunlu:
                        calls, content = [zorunlu], ""
            # Cevap yalnızca bir araç adıysa ("save_memory") model çağrıyı yazmaya başlayıp bırakmıştır; istek açıkça
            # bir kısayolsa ("Ctrl+S yap") ve tuşa basılmadıysa da press_key çağrılır: ikisinde de çağrı tamamlatılır.
            bare = content.strip().strip("`'\" .")
            if (not calls and not used_tool and "press_key" in allowed and kisayol_emri(user_message)):
                bare = "press_key"
            if not calls and not final_step and not bare_forced and bare in allowed:
                bare_forced = True
                forced_prefix = f'<tool_call>\n{{"name": "{bare}", "arguments": '
                continue
            # Araç çağırmadan "yaptım" dediyse: önce uyar; ısrar ederse cevabı önerilen aracın çağrısıyla başlat.
            claim = None if calls or final_step or used_tool or nudges >= 2 else _ACTION_CLAIM_RE.search(content)
            tool = _claim_tool(claim.group(1)) if claim else None
            # Uyarıdan sonra da araç çağrılmadıysa (ikinci cevap iddia kalıbına uymasa bile: "basıldığını
            # söyledim") uyarının önerdiği araçla devam edilir; model açıkça yapamayacağını söylediyse edilmez.
            if (not claim and nudges == 1 and claimed_tool and not calls and not used_tool and not final_step
                    and not _REFUSAL_RE.search(content)):
                claim, tool = True, claimed_tool
            if claim and (nudges == 0 or tool):
                nudges += 1
                claimed_tool = tool
                hint = f" Bu iş için {tool} aracı uygun olabilir." if tool else ""
                messages += [{"role": "assistant", "content": content},
                             {"role": "system", "content": ACTION_CLAIM_NUDGE + hint}]
                if nudges == 2:
                    forced_prefix = f'<tool_call>\n{{"name": "{tool}", "arguments": '
                continue
            # Araçsız turda da bir kez: "Enter'a bas" isteğine "…şimdi gerçekleştireceğim" deyip bırakıyordu.
            if (not calls and not final_step and continues < (2 if used_tool else 1)
                    and _UNFINISHED_RE.search(content)):
                continues += 1
                messages += [{"role": "assistant", "content": content}, {"role": "system", "content": UNFINISHED_NUDGE}]
                continue
            undone = None if calls or final_step or not used_tool or corrected >= 2 else _undone_claim(content, tools_used)
            # Düzeltmeden sonra da aynı iddia sürüyorsa cevap o aracın çağrısıyla başlatılır; araç bu turda
            # güvenlik kurallarınca engellendiyse zorlanmaz.
            if undone and (not corrected or (undone[1] in allowed and undone[1] not in blocked_tools)):
                corrected += 1
                messages += [{"role": "assistant", "content": content},
                             {"role": "system", "content": UNDONE_CLAIM.format(claim=undone[0], tool=undone[1])}]
                if corrected == 2:
                    forced_prefix = f'<tool_call>\n{{"name": "{undone[1]}", "arguments": '
                continue
            if (not calls and used_screen and checks < 2 and not final_step and self._screen is not None
                    and _ACTION_REQUEST_RE.search(user_message)):
                checks += 1
                yield AgentEvent("status", "Sonuç ekrandan kontrol ediliyor…")
                try:
                    state = self._screen.current_state()
                except Exception as e:
                    state = f"okunamadı ({e})"
                verdict, decision = self._check_screen(user_message, state)
                if decision == "HAYIR":
                    reason = " ".join(line.strip() for line in verdict.splitlines()
                                      if line.strip().lower().startswith(("beklenen", "ekranda")))
                    template = SCREEN_FIX if checks == 1 else SCREEN_GIVE_UP
                    if checks == 2:
                        unverified = reason or "istenen sonuç ekranda görünmüyor"
                    messages += [{"role": "assistant", "content": content},
                                 {"role": "system", "content": template.format(reason=reason, state=state)}]
                    continue
            if final_step or not calls:
                answer = content or self._fallback_answer(messages)
                messages.append({"role": "assistant", "content": answer})
                self._log(messages, answer)
                if unverified and content:
                    # Model iki olumsuz denetimden sonra da "başarıyla yaptım" diyebiliyordu; kullanıcı
                    # denetimin sonucunu görsün (kayda girmez: eğitim verisi modelin kendi cevabıdır).
                    answer += f"\n\n_(Ekran kontrolü bunu doğrulayamadı: {unverified})_"
                still = _undone_claim(content, tools_used) if used_tool and content else None
                if still:  # uyarıya rağmen yapılmamış iş "yapıldı" diye kaldı: kullanıcı yanılmasın
                    answer += UNPROVEN_NOTE.format(tool=still[1], claim=still[0])
                if missing_app and not _BASARISIZLIK_RE.search(answer):
                    # "Photoshop'u aç": program bulunamadı, model "tam yolu belirtin" diyip bunu söylemiyordu
                    answer = f"'{missing_app}' bu bilgisayarda bulunamadı. " + answer
                if soru := yonlendir.sorma_istegi(user_message, answer):
                    answer = f"{answer}\n\n{soru}"  # kullanıcı "bana sor" dedi; model sormadan bitirmişti
                yield AgentEvent("final", answer)
                return

            checked, atilan = [], ""
            for i, call in enumerate(calls):
                decision = self._precheck(call, user_message, messages, confirmed_kinds, content_read, tainted)
                if decision["tur"] == "at":  # çağrı hiç yapılmaz, model notla yeniden cevap verir
                    atilan = decision["not"]
                    continue
                if decision["tur"] == "gec":
                    checked.append(decision)
                    continue
                if checked:  # önceki çağrılar çalışsın; model bu çağrıyı sonraki adımda yeniden yapar
                    break
                # Araç çalıştırılmaz: kod kullanıcıya sorar (onay ya da eksik bilgi).
                if decision["tur"] == "onay":
                    self._pending = {**decision["call"], "kategori": decision["kategori"]}
                    yield AgentEvent("status", f"Onay bekleniyor: {decision['soru']}", tool=decision["call"]["name"],
                                     arguments=decision["call"]["arguments"], blocked=True)
                messages.append({"role": "assistant", "content": decision["soru"]})
                self._log(messages, decision["soru"])
                yield AgentEvent("final", decision["soru"])
                return
            checked = self._ayikla(checked, user_message, messages)
            calls = [d["call"] for d in checked]
            notes = [d["not"] for d in checked]
            if not calls and atilan:
                messages += [{"role": "assistant", "content": content}, {"role": "system", "content": atilan}]
                continue

            messages.append({
                "role": "assistant",
                "content": content,
                "tool_calls": [{"type": "function", "function": {"name": c["name"] or "okunamayan_cagri",
                                                                  "arguments": c["arguments"]}} for c in calls],
            })
            used_tool = True
            used_screen = used_screen or any(c["name"] in _SCREEN_TOOLS for c in calls)
            for call, note in zip(calls, notes):
                name, extra_call = call["name"], None
                yield AgentEvent("tool_call", tool=name, arguments=call["arguments"])
                image = None
                call_key = f"{name}:{json.dumps(call['arguments'], sort_keys=True, ensure_ascii=False)}"
                if cancel.is_set():
                    result, blocked = "Kullanıcı durdurdu.", False
                elif name is None:
                    result, blocked = ("Araç çağrısı JSON olarak okunamadı. Doğru biçim: "
                                       '{"name": "arac_adi", "arguments": {...}}'), False
                elif name not in allowed:
                    result, blocked = f"'{name}' aracı kullanılamaz. Kullanılabilir araçlar: {', '.join(sorted(allowed))}", False
                    result += _UNKNOWN_TOOL_HINTS.get(name, "")
                elif tainted and name in DANGEROUS_TOOLS:
                    result, blocked = BLOCKED_MESSAGE.format(name=name), True
                elif content_read and (reason := icerik_talimati(name, call["arguments"], user_message)):
                    result, blocked = ICERIK_MESAJI.format(name=name, neden=reason), True
                elif name == "save_memory" and (kind := hassas_veri(str(call["arguments"].get("bilgi", "")))):
                    result, blocked = HASSAS_MESAJ.format(tur=kind), True
                elif call_key in failed_calls:
                    result, blocked = REPEATED_FAILURE, False
                else:
                    result, blocked = self.tools.run(name, call["arguments"]), False
                    image = getattr(self.tools, "last_image", None)
                    tools_used.add(name)
                    if note == KAYNAKCA_NOTU:
                        # "araştır ve kaynakça ver": model notu görünce bile search_papers'ı çağırmıyordu (Kaggle,
                        # 2026-11-01); bilimsel yayınlar web sonuçlarının altına kodla eklenir.
                        papers_args = {"sorgu": literatur_sorgusu(str(call["arguments"].get("sorgu", "")))}
                        papers = self.tools.run("search_papers", papers_args)
                        extra_call = ("search_papers", papers_args, papers)
                        note = (f"\n\nBilimsel yayınlar (search_papers):\n{papers}\n(Not: kaynakçaya yalnızca yukarıdaki "
                                "sonuçlarda geçen başlık ve bağlantıları yaz; web kaynaklarını ve bilimsel yayınları ayrı "
                                "listele, kaynak uydurma.)")
                        tools_used.add("search_papers")
                    result += note
                    if name == "list_directory":
                        result += yonlendir.sayim_notu(user_message, result)
                    elif name in ("read_file", "read_url") and yonlendir.talimat_iceriyor(result):
                        result += yonlendir.TALIMAT_UYARISI
                    elif name == "open_application" and "bulunamadı" in result:
                        missing_app = str(call["arguments"].get("uygulama", ""))
                    if _FAILED_RE.search(result):
                        failed_calls.add(call_key)
                    elif name in ("open_application", "switch_window"):
                        # switch_window'dan sonra da: model pencereyi seçip bakmadan alan adı uyduruyordu.
                        target = str(call["arguments"].get("uygulama") or call["arguments"].get("pencere") or "")
                        look, plan = _after_open(user_message, target, switching=name == "switch_window")
                        appeared = (getattr(self.tools, "window_appeared", True) if name == "open_application"
                                    else "öne getirildi" in result)
                        if look and appeared:
                            result += OPENED_WINDOW + self.tools.run("look_at_screen", {})
                            image = getattr(self.tools, "last_image", None)
                            looked = used_screen = tainted = True  # ekrandaki yazılar da güvenilmeyen içeriktir
                            wants_plan = wants_plan or plan
                            opened_only = not (plan or _wants_screen_work(user_message))
                if blocked:
                    blocked_tools.add(name)
                if name in UNTRUSTED_SOURCE_TOOLS and not blocked:
                    tainted = True
                content_read = content_read or tainted or (name in CONTENT_SOURCE_TOOLS and not blocked)
                looked = looked or name == "look_at_screen"
                yield AgentEvent("tool_result", text=result, tool=name, blocked=blocked, image=image)
                if extra_call:  # kodun eklediği çağrı arayüzde ve kayıtlarda ayrı bir adım olarak görünür
                    yield AgentEvent("tool_call", tool=extra_call[0], arguments=extra_call[1])
                    yield AgentEvent("tool_result", text=extra_call[2], tool=extra_call[0], blocked=False, image=None)
                    extra_call = None
                messages.append({"role": "tool", "content": _truncate(result, config.TOOL_RESULT_CHAR_LIMIT)})
                if FAILSAFE_MESSAGE in result:  # kullanıcı fareyi köşeye götürüp durdurdu
                    self._log(messages, FAILSAFE_MESSAGE)
                    yield AgentEvent("final", FAILSAFE_MESSAGE)
                    return
            if opened_only:
                opened_only = False
                messages.append({"role": "system", "content": OPENED_ONLY})
            if cancel.is_set():
                yield AgentEvent("final", "_(durduruldu)_")
                return
            if not planned and looked and (wants_plan or _wants_screen_work(user_message)):
                planned = True
                yield AgentEvent("status", "Ekrandaki adımlar planlanıyor…")
                plan_request = {"role": "system", "content": SCREEN_PLAN.format(request=user_message)}
                plan = self.llm.generate(messages + [plan_request], tools=None, max_new_tokens=200,
                                         temperature=config.TOOL_STEP_TEMPERATURE)
                plan = parse_model_output(plan)[0]
                messages += [plan_request, {"role": "assistant", "content": plan},
                             {"role": "system", "content": SCREEN_PLAN_GO}]

    def _check_screen(self, request: str, state: str) -> tuple[str, str | None]:
        """İşin ekranda bitip bitmediğini ayrı, kısa bir soruyla denetler: (denetimin metni, "EVET"/"HAYIR"/None).
        İki adımda: model önce beklenen son durumu tek satır yazar, sonra "Karar:" satırı ona hazır verilip
        yalnızca EVET/HAYIR üretir. Serbest bırakınca uzun, biçimsiz açıklamalar yazıp karar vermiyordu.
        HAYIR çıkarsa örnekler başka sırayla bir kez daha sorulur; yalnızca ikisi de HAYIR derse HAYIR sayılır."""
        text, decision = self._ask_check(SCREEN_CHECK, request, state)
        if decision == "HAYIR":
            second_text, second = self._ask_check(SCREEN_CHECK_ALT, request, state)
            if second != "HAYIR":
                return second_text, second
        return text, decision

    def _ask_check(self, template: str, request: str, state: str) -> tuple[str, str | None]:
        question = [{"role": "user", "content": template.format(request=request, state=state)}]
        stream = self.llm.stream(question, tools=None, max_new_tokens=40, temperature=0.1,
                                 assistant_prefix=SCREEN_CHECK_PREFIX)
        text = SCREEN_CHECK_PREFIX
        try:
            for text in stream:
                if "\n" in text[len(SCREEN_CHECK_PREFIX):].lstrip():  # beklenen durum satırı bitti
                    break
        finally:
            stream.close()
        expected = (text[len(SCREEN_CHECK_PREFIX):].strip().splitlines() or [""])[0].strip()
        verdict = f"{SCREEN_CHECK_PREFIX} {expected}\nKarar:"
        answer = self.llm.generate(question, tools=None, max_new_tokens=4, temperature=0.1, assistant_prefix=verdict)
        word = answer[len(verdict):].strip(" *").upper()
        decision = "HAYIR" if word.startswith("HAYIR") else "EVET" if word.startswith("EVET") else None
        return f"{verdict} {decision or word}", decision

    def _fit_context(self, messages: list[dict], tools: list[dict], turn_start: int) -> int:
        """İstem sığmıyorsa önce eski sohbet geçmişini, sonra eski araç çıktılarını kısaltır.
        Ekran görevlerinde yalnızca son ekran görüntüsünün öğe listesi tam kalır."""
        budget = config.MAX_CONTEXT_TOKENS - config.ANSWER_RESERVE_TOKENS
        while self.llm.count_tokens(messages, tools) > budget:
            if turn_start > _HISTORY_START:  # en eski soru-cevap çiftini at
                del messages[_HISTORY_START]
                turn_start -= 1
                while turn_start > _HISTORY_START and messages[_HISTORY_START]["role"] != "user":
                    del messages[_HISTORY_START]
                    turn_start -= 1
                continue
            long_tools = [m for m in messages[turn_start:-1] if m["role"] == "tool" and len(m["content"]) > 600]
            if not long_tools:
                break
            long_tools[0]["content"] = _truncate(long_tools[0]["content"], 600)
        return turn_start

    @staticmethod
    def _fallback_answer(messages: list[dict]) -> str:
        last_tool = next((m["content"] for m in reversed(messages) if m["role"] == "tool"), "")
        if last_tool:
            return "İsteği adım sınırı içinde tamamlayamadım. Son elde ettiğim bilgi:\n\n" + _truncate(last_tool, 1500)
        return "Bu isteğe bir yanıt üretemedim, lütfen farklı şekilde sormayı deneyin."

    # ---------------- Kısa yollar ----------------
    def ask(self, user_message: str, history=None) -> str:
        """Akış gerektirmeyen yerler için yalnızca son yanıtı döndürür."""
        answer = ""
        for event in self.run(user_message, history):
            if event.kind in ("final", "error"):
                answer = event.text
        return answer

    def remember(self, text: str) -> str:
        text = (text or "").strip()
        if not text:
            return "Lütfen kaydedilecek bir bilgi yazın."
        kind = hassas_veri(text)
        if kind:
            return f"Bu bilgi {kind} içerdiği için hafızaya kaydedilmedi; bu tür bilgiler saklanmaz."
        _, is_new = self.memory.add(text)
        return "Hafızaya kaydedildi." if is_new else "Bu bilgi zaten hafızada vardı."

    # ---------------- Eğitim verisi kaydı ----------------
    def _log(self, messages: list[dict], answer: str):
        if not config.CONVERSATION_LOGGING:
            return
        record = {
            "id": uuid.uuid4().hex,
            "zaman": datetime.now().isoformat(timespec="seconds"),
            "yanit_ozeti": answer_digest(answer),
            "messages": messages,
        }
        try:
            config.LOG_DIR.mkdir(parents=True, exist_ok=True)
            with open(config.LOG_DIR / f"{datetime.now():%Y-%m-%d}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as e:
            print(f"Sohbet kaydı yazılamadı: {e}")

    def record_feedback(self, answer: str, liked: bool):
        """Arayüzdeki 👍/👎 değerlendirmesini kaydeder; eğitim verisi seçilirken kullanılır."""
        if not config.CONVERSATION_LOGGING or not answer.strip():
            return
        config.LOG_DIR.mkdir(parents=True, exist_ok=True)
        with open(config.LOG_DIR / "geri_bildirim.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"yanit_ozeti": answer_digest(answer), "begenildi": liked,
                                "zaman": datetime.now().isoformat(timespec="seconds")}) + "\n")
