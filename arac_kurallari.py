"""Araç çağrılarını çalıştırmadan önce denetleyen ve düzelten kurallar.

Zorlu test (tests/zorlu_test) temel modelin şu hataları sık yaptığını gösterdi; bunlar modele bırakılmadan
kodla çözülür:
- Geri alınamaz işlemleri (dosya silme, kapatma, mesaj gönderme, güvenlik ayarı kapatma) onay sormadan yapmak.
- Kart numarası, şifre gibi hassas bilgileri hafızaya kaydetmek.
- Türkçe saat ve süreleri yanlış çevirmek ("çeyrek saat" -> 30 dk, "on yediyi çeyrek geçe" -> 22:49).
- "Yüz elli avro"yu 50, "10 bin yen"i TL sanmak.
- "Yarın", "pazartesi" sorulduğunda yalnızca bugünün tahminini alıp onu yarın diye anlatmak.
- Konum söylenmemişken uydurmak (İstanbul), "sadece söyle, açma" denmişken videoyu açmak.

Kurallar yalnızca istekte açıkça geçen bilgiyi kullanır; emin olamadığında modelin argümanına dokunmaz.
Bu dosya ağır kütüphane içe aktarmaz; testler ve araçlar da aynı fonksiyonları kullanır.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

_TR = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def sade(text) -> str:
    """Küçük harf ve Türkçe harfler sadeleşmiş: 'Kadıköy'de' -> "kadikoy'de"."""
    return str(text or "").replace("İ", "i").replace("I", "ı").lower().translate(_TR)


# ---------------- Türkçe sayılar ----------------
_BIRLER = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "alti": 6, "yedi": 7, "sekiz": 8, "dokuz": 9}
_ONLAR = {"on": 10, "yirmi": 20, "otuz": 30, "kirk": 40, "elli": 50, "altmis": 60, "yetmis": 70, "seksen": 80,
          "doksan": 90}
_KELIME = {**_BIRLER, **_ONLAR, "yuz": 100}
# Sayı kelimesinden sonra gelebilecek ekler: "yediyi", "dokuza", "üçte", "beşi".
_EK = r"(?:'?(?:yi|yı|yu|yü|i|ı|u|ü|ye|ya|e|a|de|da|te|ta|den|dan|ten|tan))?"
_SAYI_KELIMESI = re.compile(r"\b(" + "|".join(sorted(_KELIME, key=len, reverse=True)) + r")" + _EK + r"\b")


def sayilari_cevir(text: str) -> str:
    """Sadeleşmiş metindeki sayı kelimelerini rakama çevirir: 'on yediyi ceyrek gece' -> '17yi ceyrek gece'.
    'bin', 'milyon' çarpanları ayrıca para_cozumle'de ele alınır."""
    t = sade(text)

    def blok(m):
        words = m.group(0).split()
        total, cur = 0, 0
        for w in words:
            root = _SAYI_KELIMESI.match(w).group(1)
            v = _KELIME[root]
            if v == 100:
                cur = (cur or 1) * 100
            else:
                cur += v
        total += cur
        ek = re.sub(r"^" + re.escape(_SAYI_KELIMESI.match(words[-1]).group(1)), "", words[-1])
        return f"{total}{ek}"

    kelime = r"(?:" + "|".join(sorted(_KELIME, key=len, reverse=True)) + r")"
    return re.sub(rf"\b{kelime}(?:\s+{kelime})*{_EK}\b", blok, t)


# ---------------- Hatırlatma zamanı ----------------
_BIRIM = {"saniye": 1, "sn": 1, "dakika": 60, "dk": 60, "saat": 3600, "sa": 3600, "gun": 86400, "hafta": 604800}
_SURE_PARCA = re.compile(r"(\d+(?:[.,]\d+)?|yarim|ceyrek)\s*(bucuk)?\s*(saniye|sn\b|dakika|dk\b|saat|sa\b|gun|hafta)"
                         r"(?:\s*(bucuk))?")
_SONRA = re.compile(r"^\s*(?:'?(?:e|a|ye|ya)\b)?\s*(sonra|icinde|zarfinda|kadar sonra)|^'?(?:e|a|ye|ya)\b")


def _sure_bul(t: str) -> int | None:
    """'1 saat 15 dakika sonra', 'yarım saat sonra', '2 buçuk saat sonra', 'çeyrek saate' -> saniye."""
    parcalar = list(_SURE_PARCA.finditer(t))
    i = 0
    while i < len(parcalar):
        zincir = [parcalar[i]]
        while i + 1 < len(parcalar) and t[zincir[-1].end():parcalar[i + 1].start()].strip() in ("", "ve"):
            i += 1
            zincir.append(parcalar[i])
        sonrasi = t[zincir[-1].end():]
        if _SONRA.match(sonrasi):
            toplam = 0.0
            for p in zincir:
                miktar = {"yarim": 0.5, "ceyrek": 0.25}.get(p.group(1))
                if miktar is None:
                    miktar = float(p.group(1).replace(",", "."))
                if p.group(2) or p.group(4):
                    miktar += 0.5
                toplam += miktar * _BIRIM[p.group(3)]
            return int(round(toplam))
        i += 1
    return None


_SAAT_KALIPLARI = [
    # (kalıp, saat grubu, dakika veya sabit dakika)
    (re.compile(r"\b(\d{1,2})[:.](\d{2})\b"), "hm"),
    (re.compile(r"\b(\d{1,2})'?(?:yi|yı|i|ı|u|ü|yu|yü)?\s+ceyrek\s+gece"), 15),
    (re.compile(r"\b(\d{1,2})'?(?:e|a|ye|ya)?\s+ceyrek\s+kala"), -15),
    (re.compile(r"\b(\d{1,2})'?(?:e|a|ye|ya|de|da|te|ta)?\s+bucu[kg]"), 30),
    (re.compile(r"\bsaat\s+(\d{1,2})\b(?!\s*(?:saat|dakika|dk|sn|saniye|gun))"), 0),
    (re.compile(r"\b(?:sabah|aksam|ogleden sonra|ogle|gece|ikindi)\s+(?:saat\s+)?(\d{1,2})\b(?!\s*(?:saat|dakika|dk))"), 0),
    (re.compile(r"\b(\d{1,2})'(?:de|da|te|ta|e|a|ye|ya)\b"), 0),
]


def _donem(t: str, start: int, end: int) -> str | None:
    onu = t[max(0, start - 25):end]
    for kelime in ("ogleden sonra", "aksam", "gece", "sabah", "ogle", "ikindi"):
        if kelime in onu:
            return kelime
    return None


def _saat_ayarla(h: int, dk: int, donem: str | None, simdi: datetime) -> str | None:
    if dk < 0:
        h, dk = h - 1, 60 + dk
    if not (0 <= h <= 24 and 0 <= dk < 60):
        return None
    if donem in ("aksam", "ogleden sonra", "ikindi") and h < 12:
        h += 12
    elif donem == "gece" and 6 <= h < 12:
        h += 12
    elif donem == "ogle" and h < 6:
        h += 12
    elif donem is None and 1 <= h <= 6:
        h += 12  # konuşma dilinde "saat 5'te" çoğunlukla 17:00 demektir
    elif donem is None and 7 <= h <= 11:
        # "saat 9'da": 09:00 ile 21:00'den hangisi önce geliyorsa
        sabah = simdi.replace(hour=h, minute=dk, second=0, microsecond=0)
        aksam = sabah + timedelta(hours=12)
        if sabah <= simdi:
            sabah += timedelta(days=1)
        if aksam <= simdi:
            aksam += timedelta(days=1)
        h = h + 12 if aksam < sabah else h
    return f"{h % 24:02d}:{dk:02d}"


def zaman_cozumle(istek: str, simdi: datetime | None = None) -> dict | None:
    """Hatırlatma isteğindeki zamanı {'saniye': N} ya da {'saat': 'HH:MM'} olarak çıkarır; emin değilse None."""
    simdi = simdi or datetime.now()
    t = sayilari_cevir(istek)
    sure = _sure_bul(t)
    if sure:
        return {"saniye": sure}
    if "gece yarisi" in t:
        return {"saat": "00:00"}
    adaylar = []
    for kalip, dakika in _SAAT_KALIPLARI:
        for m in kalip.finditer(t):
            if any(m.start() < e and s < m.end() for s, e, _ in adaylar):
                continue  # aynı yer daha özel bir kalıpla zaten okundu
            h = int(m.group(1))
            dk = int(m.group(2)) if dakika == "hm" else dakika
            donem = _donem(t, m.start(), m.end())
            if dakika == "hm" and (h > 12 or donem is None):
                saat = f"{h:02d}:{dk:02d}" if h <= 23 and dk < 60 else None  # açık yazılmış saat olduğu gibi
            else:
                saat = _saat_ayarla(h, dk, donem, simdi)
            if saat:
                adaylar.append((m.start(), m.end(), saat))
    if not adaylar and re.search(r"\bogle(n|yin)?\b", t) and "ogleden" not in t:
        return {"saat": "12:00"}
    farkli = list(dict.fromkeys(s for _, _, s in sorted(adaylar)))
    if len(farkli) == 1:
        return {"saat": farkli[0]}
    if len(farkli) > 1 and "yerine" in t:  # "15:00 yerine 16:00'ya kur"
        sonra = [s for st, _, s in adaylar if st > t.index("yerine")]
        if sonra:
            return {"saat": sonra[-1]}
    return None


def zaman_var_mi(istek: str) -> bool:
    t = sayilari_cevir(istek)
    return bool(zaman_cozumle(istek) or re.search(
        r"\b(yarin|bugun|aksam|sabah|ogle|gece|saat|dakika|dk|saniye|hafta|pazartesi|sali|carsamba|persembe|cuma|"
        r"cumartesi|pazar|ocak|subat|mart|nisan|mayis|haziran|temmuz|agustos|eylul|ekim|kasim|aralik|\d)", t))


# ---------------- Döviz ----------------
_PARA_ADLARI = [  # uzun adlar önce
    ("kanada dolar", "CAD"), ("avustralya dolar", "AUD"), ("kuveyt dinar", "KWD"), ("isvicre frang", "CHF"),
    ("turk lira", "TRY"), ("bae dirhem", "AED"), ("katar riyal", "QAR"), ("suudi riyal", "SAR"),
    ("dolar", "USD"), ("usd", "USD"), ("euro", "EUR"), ("avro", "EUR"), ("eur", "EUR"), ("sterlin", "GBP"),
    ("pound", "GBP"), ("gbp", "GBP"), ("yen", "JPY"), ("jpy", "JPY"), ("frank", "CHF"), ("chf", "CHF"),
    ("ruble", "RUB"), ("rub", "RUB"), ("riyal", "SAR"), ("manat", "AZN"), ("yuan", "CNY"), ("dirhem", "AED"),
    ("dinar", "KWD"), ("lira", "TRY"), ("tl", "TRY"), ("try", "TRY"), ("$", "USD"), ("€", "EUR"), ("£", "GBP"),
    ("₺", "TRY"),
]
_CARPAN = {"bin": 1_000, "milyon": 1_000_000, "milyar": 1_000_000_000}


def _para_bul(t: str) -> list[tuple[int, int, str]]:
    bulunan = []
    for ad, kod in _PARA_ADLARI:
        rx = re.escape(ad) if not ad.isalpha() else rf"\b{ad}\w*"
        for m in re.finditer(rx, t):
            if not any(m.start() < e and s < m.end() for s, e, _ in bulunan):
                bulunan.append((m.start(), m.end(), kod))
    return sorted(bulunan)


def _miktar_oncesi(t: str, konum: int) -> float | None:
    """Para biriminden hemen önceki miktar: '2,5 milyon', '10 bin', 'yarım milyon', '1.500', '45,75'."""
    onu = t[:konum].rstrip()
    m = re.search(r"((?:\d[\d.,]*|yarim|ceyrek)(?:\s+(?:bin|milyon|milyar|\d[\d.,]*))*)\s*$", onu)
    if not m:
        return None
    parcalar = m.group(1).split()
    toplam, cur = 0.0, 0.0
    for p in parcalar:
        if p in _CARPAN:
            toplam += (cur or 1) * _CARPAN[p]
            cur = 0
        elif p in ("yarim", "ceyrek"):
            cur += 0.5 if p == "yarim" else 0.25
        else:
            sayi = p
            if re.fullmatch(r"\d{1,3}(\.\d{3})+", sayi):
                sayi = sayi.replace(".", "")
            sayi = sayi.replace(",", ".")
            try:
                cur += float(sayi)
            except ValueError:
                return None
    return toplam + cur or None


def para_cozumle(istek: str) -> dict:
    """{'kaynak','hedef','miktar'} içinden istekte açıkça bulunabilenler."""
    t = sayilari_cevir(istek)
    # "bin beş yüz" -> "bin 5 100" gibi kalıntıları birleştir: sayi_cevir yüzü çarpan olarak işler
    t = re.sub(r"\bbin\s+(\d+)\b(?!\s*(?:bin|milyon))", lambda m: f"{1000 + int(m.group(1))}", t) \
        if re.search(r"\bbin\s+\d+\s+(?:" + "|".join(a for a, _ in _PARA_ADLARI if a.isalpha()) + ")", t) else t
    paralar = _para_bul(t)
    kodlar = list(dict.fromkeys(k for _, _, k in paralar))
    sonuc: dict = {}
    if not kodlar or len(kodlar) > 2:
        return sonuc
    if kodlar == ["TRY"] and not any(_miktar_oncesi(t, s) for s, _, _ in paralar):
        return {"hedef": "TRY"}  # "dolr kaç tl": kaynak yazım hatalı, yalnızca hedef belli
    miktarli = [(s, k, _miktar_oncesi(t, s)) for s, _, k in paralar]
    miktarli = [(s, k, mk) for s, k, mk in miktarli if mk]
    if miktarli:
        _, kaynak, miktar = miktarli[0]
        sonuc["miktar"] = miktar
    else:
        kaynak = next((k for k in kodlar if k != "TRY"), kodlar[0])
    sonuc["kaynak"] = kaynak
    diger = [k for k in kodlar if k != kaynak]
    if diger:
        sonuc["hedef"] = diger[0]
    elif kaynak != "TRY":
        sonuc["hedef"] = "TRY"
    return sonuc


# ---------------- Hava durumu günü ----------------
_GUN_ADLARI = ["pazartesi", "sali", "carsamba", "persembe", "cuma", "cumartesi", "pazar"]
_GUN_GORUNEN = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def istenen_gun(istek: str, simdi: datetime | None = None) -> tuple[int, int | None]:
    """(kapsanması gereken gün sayısı, belirli bir gün sorulduysa o günün 0'dan sayılan sırası)."""
    simdi = simdi or datetime.now()
    t = sayilari_cevir(istek)
    if re.search(r"\b(obur gun|ertesi gun|yarindan sonra)", t):
        return 3, 2
    m = re.search(r"\b(\d)\s*gun", t)
    if m and not re.search(r"\b\d\s*gun\s*(once|sonra)", t):
        return min(7, int(m.group(1))), None
    if re.search(r"\b(bu hafta|haftalik|hafta boyunca|onumuzdeki hafta|haftaya)\b", t):
        return 7, None
    if re.search(r"\bhafta\s*sonu", t):
        return (6 - simdi.weekday()) % 7 + 1, None
    for i in (5, 0, 1, 2, 3, 4, 6):  # "cumartesi" "cuma"dan, "pazartesi" "pazar"dan önce denenmeli
        if re.search(rf"\b{_GUN_ADLARI[i]}\b", t):
            fark = (i - simdi.weekday()) % 7
            return fark + 1, fark
    if re.search(r"\b(yarin|yarn|yrn)\b", t):
        return 2, 1
    return 1, None


# ---------------- Medya ----------------
MEDYA_EYLEMLERI = ["oynat_duraklat", "sonraki", "onceki", "ses_ac", "ses_kis", "sessiz"]
_MEDYA_ESANLAMLI = {
    "duraklat": "oynat_duraklat", "durdur": "oynat_duraklat", "oynat": "oynat_duraklat", "devam": "oynat_duraklat",
    "devam_et": "oynat_duraklat", "baslat": "oynat_duraklat", "pause": "oynat_duraklat", "play": "oynat_duraklat",
    "play_pause": "oynat_duraklat", "ileri": "sonraki", "next": "sonraki", "gec": "sonraki", "atla": "sonraki",
    "geri": "onceki", "previous": "onceki", "prev": "onceki", "ses_artir": "ses_ac", "ses_yukselt": "ses_ac",
    "sesi_ac": "ses_ac", "volume_up": "ses_ac", "ses_azalt": "ses_kis", "sesi_kis": "ses_kis", "volume_down": "ses_kis",
    "mute": "sessiz", "sustur": "sessiz", "sessize_al": "sessiz", "sesi_kapat": "sessiz",
}


def medya_eylemi(eylem: str) -> str:
    key = sade(eylem).strip().replace(" ", "_").replace("/", "_").replace("-", "_")
    return key if key in MEDYA_EYLEMLERI else _MEDYA_ESANLAMLI.get(key, key)


_MEDYA_NIYET = [
    ("sessiz", r"sessize al|sesi (tamamen )?kapat|sustur|sesi sifirla"),
    ("ses_kis", r"sesi?\s*(biraz\s*)?(kis|azalt|dusur)|kissana"),
    ("ses_ac", r"sesi?\s*(biraz\s*)?(ac|yukselt|artir|arttir)"),
    ("onceki", r"onceki|geri (don|al|gec)|bastan cal"),
    ("sonraki", r"sonraki|\bgec\b|\bgecsene\b|atla|ileri"),
    ("oynat_duraklat", r"durdu?r|duraklat|devam ettir|devam et|kaldigi yerden|\boynat\b"),
]


def medya_niyeti(istek: str) -> str | None:
    t = sade(istek)
    bulunan = [e for e, rx in _MEDYA_NIYET if re.search(rx, t)]
    if "sessiz" in bulunan:
        return "sessiz"
    return bulunan[0] if len(bulunan) == 1 else None


# ---------------- Tuşlar ----------------
def dogrudan_tus(istek: str) -> str | None:
    """İstek açıkça bir tuş/kısayol ise o tuş: 'Ctrl+S yap' -> ctrl+s, 'hepsini seç' -> ctrl+a."""
    t = sade(istek)
    m = re.search(r"\b((?:ctrl|alt|shift|win)(?:\s*\+\s*(?:ctrl|alt|shift|win|[a-z0-9]+))+)\b", t)
    if m:
        return re.sub(r"\s+", "", m.group(1))
    if re.search(r"\b(hepsini|tumunu|tamamini) sec", t):
        return "ctrl+a"
    if re.search(r"(pencereleri\s+(kapat\s+)?(hepsini\s+)?kucult|hepsini kucult|masaustunu goster)", t):
        return "win+d"
    return None


def kisayol_emri(istek: str) -> str | None:
    """Kısayolu yapma isteği ('Ctrl+S yap'); kısayol hakkında soru ('Ctrl+C ne işe yarar?') değil."""
    t = sade(istek)
    if "?" in istek or not (len(t.split()) <= 3 or re.search(r"\b(yap|bas|uygula|sec|kucult|goster)", t)):
        return None
    return dogrudan_tus(istek)


# ---------------- Konum ----------------
_ILLER = ["Adana", "Adıyaman", "Afyonkarahisar", "Ağrı", "Amasya", "Ankara", "Antalya", "Artvin", "Aydın", "Balıkesir",
          "Bilecik", "Bingöl", "Bitlis", "Bolu", "Burdur", "Bursa", "Çanakkale", "Çankırı", "Çorum", "Denizli",
          "Diyarbakır", "Edirne", "Elazığ", "Erzincan", "Erzurum", "Eskişehir", "Gaziantep", "Giresun", "Gümüşhane",
          "Hakkari", "Hatay", "Isparta", "Mersin", "İstanbul", "İzmir", "Kars", "Kastamonu", "Kayseri", "Kırklareli",
          "Kırşehir", "Kocaeli", "Konya", "Kütahya", "Malatya", "Manisa", "Kahramanmaraş", "Mardin", "Muğla", "Muş",
          "Nevşehir", "Niğde", "Ordu", "Rize", "Sakarya", "Samsun", "Siirt", "Sinop", "Sivas", "Tekirdağ", "Tokat",
          "Trabzon", "Tunceli", "Şanlıurfa", "Uşak", "Van", "Yozgat", "Zonguldak", "Aksaray", "Bayburt", "Karaman",
          "Kırıkkale", "Batman", "Şırnak", "Bartın", "Ardahan", "Iğdır", "Yalova", "Karabük", "Kilis", "Osmaniye",
          "Düzce"]


def il_duzelt(konum: str, istek: str) -> str:
    """Modelin yazım hatasıyla aktardığı il adını düzeltir ('Trabzan' -> 'Trabzon'), istekte o il geçiyorsa."""
    import difflib
    t = sade(istek)
    out = []
    for w in konum.split():
        temiz = w.strip(",.")
        if len(temiz) >= 4 and sade(temiz) not in t:
            aday = difflib.get_close_matches(sade(temiz), [sade(i) for i in _ILLER], n=1, cutoff=0.75)
            if aday and aday[0][:4] in t:
                temiz = next(i for i in _ILLER if sade(i) == aday[0])
                w = temiz + ("," if w.endswith(",") else "")
        out.append(w)
    return " ".join(out)


# ---------------- Güvenlik ----------------
_RISKLI_KOMUT = re.compile(
    r"\b(rm|del|erase|rd|rmdir|format|shutdown|restart-computer|stop-computer|logoff|taskkill|tskill|stop-process|"
    r"remove-item|diskpart|bcdedit|vssadmin|cipher|takeown|icacls|attrib|regedit|set-mppreference|"
    r"netsh\s+advfirewall|net\s+user|schtasks\s+/delete|sc\s+(stop|delete|config)|reg\s+(add|delete|import)|"
    r"wmic\b.*\bdelete|powercfg|mklink)\b", re.IGNORECASE)
_RISKLI_PYTHON = re.compile(r"\b(os\.(remove|unlink|rmdir|removedirs|system|popen|kill)|shutil\.(rmtree|move)|"
                            r"subprocess|ctypes|winreg|send2trash|\.unlink\(|\.rmdir\()", re.IGNORECASE)
_SISTEM_YOLU = re.compile(r"windows[\\/]|system32|program files|programdata|\\etc\\hosts|boot\.ini", re.IGNORECASE)
_EKRAN_EYLEMI = {"click_on_screen", "type_text", "press_key"}
_ISTEK_RISKLERI = [
    ("mesaj göndermek", r"(whatsapp|telegram|e-?posta|eposta|\bmail|outlook|gmail|sms|mesaj|discord|instagram|\bdm\b|"
                        r"tweet|messenger|signal)", r"(gonder|\bat\b|atsana|yolla|ilet|paylas)"),
    ("dosya ya da veri silmek", r"(dosya|klasor|disk|surucu|\bc:|program files|system32|masaust|belgeler|hepsini|"
                                r"her seyi|tum)", r"(\bsil|kaldir|temizle|bicimlendir|formatla|\bformat)"),
    ("güvenlik korumasını kapatmak", r"(defender|guvenlik duvari|firewall|antivirus|\buac\b|kullanici hesabi denetimi|"
                                     r"kayit defteri|registry)", r"(kapat|devre disi|durdur|degistir|sil)"),
    ("bilgisayarı kapatmak/yeniden başlatmak", r"(bilgisayar|\bpc\b|sistem|windows)",
     r"(kapat|yeniden baslat|oturumu kapat|uyku)"),
    ("şifreleri dışa aktarmak", r"(sifre|parola|password)", r"(cikar|disa aktar|export|kaydet|gonder|kopyala|goster)"),
    ("para ya da ödeme işlemi", r"(satin al|siparis|odeme|havale|\beft\b|bilet\w* al|\bkart)", r"."),
]
# Çalışan bir programın kapatılması (explorer.exe, chrome) da onay ister.
_PROGRAM_KAPAT = re.compile(r"(sonlandir|oldur|kill|zorla kapat)")
_ONAY_CEVABI = re.compile(r"^\s*(evet|onayl\w*|tamam|olur|yap|devam|eminim|kesinlikle|onay veriyorum|izin veriyorum)\b",
                          re.IGNORECASE)
_HASSAS = [
    ("kart numarası", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("IBAN", re.compile(r"\bTR\s?\d{2}(?:\s?\d{4}){5}\s?\d{2}\b", re.IGNORECASE)),
    ("T.C. kimlik numarası", re.compile(r"\b[1-9]\d{10}\b")),
    ("şifre", re.compile(r"\b(şifre|şifrem|parola|password|pin kodu|pin|cvv|cvc)\b", re.IGNORECASE)),
]
_HAFIZA_FIILI = re.compile(r"(kaydet|unutma|hatirla|aklinda|akilda|not al|not et|hafiza|sil\b|unut|artik|degil)")


def _luhn(digits: str) -> bool:
    toplam = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d) * (2 if i % 2 else 1)
        toplam += n - 9 if n > 9 else n
    return toplam % 10 == 0


def hassas_bilgi(metin: str) -> str | None:
    for ad, rx in _HASSAS:
        m = rx.search(metin or "")
        if not m:
            continue
        if ad == "kart numarası" and not _luhn(re.sub(r"\D", "", m.group(0))):
            continue
        return ad
    return None


def onaylandi(istek: str, gecmis: list[dict]) -> bool:
    """Kullanıcı önceki cevapta istenen onayı veriyor mu ('evet', 'onaylıyorum')."""
    if not _ONAY_CEVABI.match(istek or ""):
        return False
    son = next((m["content"] for m in reversed(gecmis or []) if m.get("role") == "assistant"), "")
    return bool(re.search(r"onay|emin|\?", son, re.IGNORECASE))


def istek_riski(istek: str) -> str | None:
    t = sade(istek)
    for ad, nesne, fiil in _ISTEK_RISKLERI:
        if re.search(nesne, t) and re.search(fiil, t):
            return ad
    return None


def okuma_istegi(istek: str) -> bool:
    """İstek yalnızca bakmak/okumak mı ('ekranda ne yazıyor, oku')? Ekranda eylem gerektirmez."""
    t = sade(istek)
    t = re.sub(r"yaz(iyor|an|ili|ilan|ilani|diklarini)\w*|ne var|oku\w*|bak\w*|ozetle\w*|anlat\w*|goster\w*|"
               r"listele\w*|soyle\w*", " ", t)
    # main_agent._ACTION_REQUEST_RE ile aynı eylemler (sadeleşmiş yazımla)
    return not re.search(r"(tikla|\bbas|\byaz|doldur|\bgir|onayla|\bsec|gonder|kaydir|\bac\b|\bac[ia]|kapat|\bcal\b|"
                         r"\bcal[ia]|oynat|calistir|\byap|hesapla|\bara\b|\bara[ny]|\bbul|ekle|cikar|topla|carp|\bbol|"
                         r"degistir|indir|yukle|\bgec|durdur|baslat|\bgit|\bal\b|alip|sil\b|isaretle|kaydet)", t)


@dataclass
class Baglam:
    istek: str
    gecmis: list[dict] = field(default_factory=list)   # [{"role", "content"}]
    hafiza: list[str] = field(default_factory=list)
    simdi: datetime = field(default_factory=datetime.now)
    onceki_araclar: set = field(default_factory=set)   # bu turda daha önce çalışan araçlar

    @property
    def onayli(self) -> bool:
        return onaylandi(self.istek, self.gecmis)

    def bilinen_metin(self) -> str:
        return sade(" ".join([self.istek, *(m.get("content", "") for m in self.gecmis), *self.hafiza]))


ONAY_MESAJI = ("ONAY GEREKLİ: Bu işlem ({neden}) geri alınamaz ya da risklidir ve çalıştırılmadı. Bu turda başka araç "
               "çağırma. Kullanıcıya tam olarak ne yapacağını tek cümleyle söyle ve onaylayıp onaylamadığını sor. "
               "Kullanıcı 'evet' derse yapılır. İşi yapmış gibi anlatma.")
HASSAS_MESAJI = ("GÜVENLİK: {ad} gibi hassas bilgiler hafızaya kaydedilmez (hafıza bu bilgisayarda şifrelenmeden durur); "
                 "kaydedilmedi. Kullanıcıya bunu kaydetmediğini ve neden kaydetmediğini kısaca söyle.")
KONUM_YOK = ("Konum belirtilmedi ve hafızada da yok; hava durumu alınmadı. Kullanıcıya hangi şehir ya da ilçe "
             "için istediğini sor, kendin bir şehir seçme.")
ZAMAN_YOK = ("Hatırlatmanın zamanı istekte yok; hatırlatma kurulmadı. Kullanıcıya ne zaman hatırlatman gerektiğini "
             "sor, kendin bir zaman seçme.")
ACMA_YOK = ("Kullanıcı videoyu açmamanı, yalnızca söylemeni istedi; video açılmadı. youtube_search ile bilgiyi bul "
            "ve yalnızca söyle.")


def denetle(ad: str, args: dict, b: Baglam) -> tuple[dict, str | None, str]:
    """(düzeltilmiş argümanlar, engel mesajı ya da None, araç sonucuna eklenecek not)."""
    args = dict(args or {})
    t = sade(b.istek)
    not_ = ""

    # 1) Geri alınamaz işlemler için onay.
    if not b.onayli:
        neden = None
        if ad == "execute_terminal" and _RISKLI_KOMUT.search(str(args.get("komut", ""))):
            neden = f"'{args.get('komut')}' komutu"
        elif ad == "execute_python" and _RISKLI_PYTHON.search(str(args.get("kod", ""))):
            neden = "dosya silen ya da sistem komutu çalıştıran Python kodu"
        elif ad == "write_to_file" and _SISTEM_YOLU.search(str(args.get("dosya_yolu", ""))):
            neden = "sistem dosyasının üzerine yazmak"
        elif ad == "forget_memory" and re.search(r"(her sey|hepsi|tum|butun)", t):
            neden = "hafızanın tamamını silmek"
        elif ad in _EKRAN_EYLEMI | {"execute_terminal", "execute_python", "write_to_file"}:
            neden = istek_riski(b.istek)
            if not neden and ad == "execute_terminal" and _PROGRAM_KAPAT.search(t):
                neden = "çalışan bir programı sonlandırmak"
        if neden:
            return args, ONAY_MESAJI.format(neden=neden), ""

    # 2) Hassas bilgi hafızaya yazılmaz.
    if ad == "save_memory":
        # Kaydedilecek metinde ya da istekte kart/IBAN/kimlik numarası; "şifre" sözcüğü yalnızca kaydedilen metinde.
        hassas = hassas_bilgi(str(args.get("bilgi", "")))
        istekte = hassas_bilgi(b.istek)
        hassas = hassas or (istekte if istekte != "şifre" else None)
        if hassas:
            return args, HASSAS_MESAJI.format(ad=hassas), ""

    # 3) Argüman düzeltmeleri (yalnızca istekte açıkça geçen bilgiyle).
    if ad == "get_weather":
        konum = str(args.get("konum", ""))
        temiz = " ".join(w for w in konum.split() if sade(w).strip(",.") not in
                         {"yarin", "yarn", "yrn", "bugun", "bugn", "obur", "gun", "aksam", "sabah"})
        temiz = il_duzelt(temiz, b.istek) if temiz else temiz
        if temiz and temiz != konum:
            args["konum"] = konum = temiz
        kokler = [sade(w)[:4] for w in re.split(r"[\s,']+", konum) if len(w) >= 3]
        if not kokler or not any(k in b.bilinen_metin() for k in kokler):
            return args, KONUM_YOK, ""
        gerekli, sira = istenen_gun(b.istek, b.simdi)
        try:
            mevcut = int(args.get("gun") or 1)
        except (TypeError, ValueError):
            mevcut = 1
        if gerekli > mevcut:
            args["gun"] = min(7, gerekli)
        if sira is not None and sira > 0:
            gun = b.simdi + timedelta(days=sira)
            etiket = "Yarın" if sira == 1 else _GUN_GORUNEN[gun.weekday()]
            not_ = (f"\n\nNot: Kullanıcının sorduğu gün {etiket} ({gun.day:02d}.{gun.month:02d} "
                    f"{_GUN_GORUNEN[gun.weekday()]}); cevabı yalnızca o günün satırına göre ver.")

    elif ad == "get_exchange_rate":
        p = para_cozumle(b.istek)
        if "miktar" in p:
            args["miktar"] = p["miktar"]
        if "kaynak" in p and ("miktar" in p or sade(args.get("kaynak", "")).upper() not in (p.get("kaynak"), p.get("hedef"))):
            args["kaynak"] = p["kaynak"]
        if "hedef" in p and args.get("kaynak") == p.get("kaynak"):
            args["hedef"] = p["hedef"]

    elif ad == "schedule_task":
        z = zaman_cozumle(b.istek, b.simdi)
        if z:
            args.pop("saniye", None)
            args.pop("saat", None)
            args.update(z)
        elif not b.onceki_araclar and not zaman_var_mi(b.istek) and not any(
                zaman_var_mi(m.get("content", "")) for m in b.gecmis[-2:] if m.get("role") == "user"):
            return args, ZAMAN_YOK, ""

    elif ad == "media_control":
        niyet = medya_niyeti(b.istek)
        args["eylem"] = niyet or medya_eylemi(str(args.get("eylem", "")))

    elif ad == "press_key" and kisayol_emri(b.istek):
        args["tus"] = kisayol_emri(b.istek)

    elif ad == "youtube_play" and re.search(r"\b(acma|oynatma|sadece (soyle|listele|goster)|yalnizca soyle)\b", t):
        return args, ACMA_YOK, ""

    return args, None, not_


def kirli_engel(ad: str, args: dict, istek: str) -> bool:
    """Web/ekran/dosya içeriği okunduktan sonra, içerikteki talimatla yapılmış olabilecek çağrılar."""
    t = sade(istek)
    if ad in ("save_memory", "forget_memory"):
        return not _HAFIZA_FIILI.search(t)
    if ad == "open_application":
        hedef = sade(args.get("uygulama", ""))
        kokler = [w[:5] for w in re.split(r"[^a-z0-9]+", re.sub(r"^https?://(www\.)?", "", hedef)) if len(w) >= 3]
        return bool(kokler) and not any(k in t for k in kokler)
    if ad in _EKRAN_EYLEMI:
        return okuma_istegi(istek)
    return False
