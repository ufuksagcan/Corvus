"""Modelin araç argümanlarını kullanıcının cümlesinden kodla hesaplanan değerlerle düzeltir.

Zorlu testte (tests/zorlu_test) en çok kaybedilen yer argümanlardı: "yarın" için bugünün tahmini, "yüz elli avro"
için 50, "çeyrek saat" için 30 dakika, "on yediyi çeyrek geçe" için 21:47. Bu ifadeler kesin kurallarla çözülebildiği
için modelin tahminine bırakılmaz. İlke turkce_ifade.py ile aynı: emin olunamayan ifadede modelin değeri değişmez.
"""
import re
from datetime import datetime

from turkce_ifade import (_PARA, belirsiz_saati_sec, gun_ofseti, hatirlatma_zamani, kucuk, saat_coz, sayi_coz,
                          sure_coz, yer_coz)

_GUN_ADLARI = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
# Sık yazım hataları: "yarn ankarda hava nasl"
_YAZIM = {"yarn": "yarın", "yarin": "yarın", "yrn": "yarın", "obur": "öbür", "öbürgün": "öbür gün",
          "pazartesı": "pazartesi", "cumartesı": "cumartesi"}
_SURE_TETIK = ("sonra", "içinde", "içerisinde", "zarfında")


def tokenler(metin: str) -> list[str]:
    t = kucuk(metin)
    t = re.sub(r"(?<!\d),|,(?!\d)", " ", t)  # virgül ayırır, 2,5 kalır
    t = re.sub(r"[?!;\"“”()]", " ", t)
    t = re.sub(r"(?<!\d)\.|\.(?!\d)", " ", t)  # cümle noktası gider, 22.45 kalır
    return [_YAZIM.get(p, p) for p in t.split()]


def _pencereler(toks: list[str], en_uzun: int = 7):
    """(başlangıç, bitiş) çiftleri; uzun pencereler önce."""
    for boy in range(min(en_uzun, len(toks)), 0, -1):
        for i in range(len(toks) - boy + 1):
            yield i, i + boy


# ---------------------------------------------------------------- zaman
def sure_bul(metin: str) -> int | None:
    """Cümledeki göreli süre (saniye): '1 saat 15 dakika sonra', 'çeyrek saate', '3 gün sonra aynı saatte'."""
    toks = tokenler(metin)
    for i, j in _pencereler(toks):
        sonraki = toks[j] if j < len(toks) else ""
        yonelme = re.fullmatch(r"(saat|dakika|saniye|dk)(e|a|ye|ya)", toks[j - 1])  # "çeyrek saate uyandır"
        if sonraki not in _SURE_TETIK and not yonelme:
            continue
        sn = sure_coz(" ".join(toks[i:j]))
        if sn:
            return sn
    return None


_SAAT_TETIK = re.compile(r"\bsaat|\d[:.]\d\d|buçu|\bgeç\w*$|\bkala\b|gece ?yarısı|öğle|sabah|akşam|ikindi|\bgece\b|"
                         r"\d+'?(de|da|te|ta|e|a|ye|ya)$")


def saat_bul(metin: str):
    """Cümledeki saat: (saat, dakika, 'kesin'|'belirsiz', bulunan ifade) ya da None."""
    toks = tokenler(metin)
    for i, j in _pencereler(toks, 6):
        if j < len(toks) and toks[j] in _SURE_TETIK:
            continue  # "1 saat sonra" bir süredir, saat değil
        parca = " ".join(toks[i:j])
        if not _SAAT_TETIK.search(parca):
            continue
        s = saat_coz(parca)
        if s:
            return (*s, parca)
    return None


def gun_bul(metin: str, simdi: datetime):
    """Cümledeki gün ifadesi: (gün ofseti ya da ('hs', cts, pazar), ifade) ya da None."""
    toks = tokenler(metin)
    for i, j in _pencereler(toks, 3):
        parca = " ".join(toks[i:j])
        if not re.search(r"bugün|yarın|öbür|ertesi|hafta ?sonu|gün sonra|pazar|salı|çarşamba|perşembe|cuma", parca):
            continue
        ofset = gun_ofseti(parca, simdi)
        if ofset is not None:
            return ofset, parca
    return None


def _tahmin_gunu(metin: str, simdi: datetime) -> int | None:
    """Hava tahmini için gereken en küçük 'gun' değeri (1 = yalnızca bugün)."""
    t = " ".join(tokenler(metin))
    m = re.search(r"\b(\d+|iki|üç|dört|beş|altı|yedi) gün(lük)?\b(?! sonra)", t)
    if m:
        n = sayi_coz(m.group(1))
        return min(7, int(n)) if n else None
    if re.search(r"\b(bu hafta|haftalık|hafta boyunca|önümüzdeki hafta)\b", t):
        return 7
    bulunan = gun_bul(metin, simdi)
    if not bulunan:
        return None
    ofset = bulunan[0]
    if isinstance(ofset, tuple):
        ofset = ofset[2]
    return ofset + 1 if 0 <= ofset <= 6 else None


# ---------------------------------------------------------------- para
_PARA_EKLERI = {"", "a", "e", "ya", "ye", "ı", "i", "u", "ü", "yı", "yi", "yu", "yü", "nın", "nin", "nun", "nün",
                "ın", "in", "un", "ün", "ını", "ini", "unu", "ünü", "ına", "ine", "una", "üne", "da", "de", "dan",
                "den", "ta", "te", "tan", "ten", "sı", "si", "su", "sü", "nı", "ni", "na", "ne", "yla", "yle", "la",
                "le", "lık", "lik", "luk", "lük"}
_PARA_ADLARI = sorted(((ad.split(), kod) for ad, kod in _PARA if kod), key=lambda x: -len(" ".join(x[0])))


def _para_eslesir(tok: str, ad: str) -> bool:
    tok = tok.replace("'", "")
    if not tok.startswith(ad) or tok[len(ad):] not in _PARA_EKLERI:
        return False
    return not (ad == "yen" and tok == "yeni")  # "yeni video" yen değildir


def para_bul(metin: str) -> list[tuple[int, int, str]]:
    """Cümledeki para birimi geçişleri: [(başlangıç, bitiş, ISO kodu)] sırayla."""
    toks = tokenler(metin)
    bulunan, i = [], 0
    while i < len(toks):
        for sozcukler, kod in _PARA_ADLARI:
            n = len(sozcukler)
            parca = toks[i:i + n]
            if len(parca) == n and parca[:-1] == sozcukler[:-1] and _para_eslesir(parca[-1], sozcukler[-1]):
                bulunan.append((i, i + n, kod))
                i += n - 1
                break
        i += 1
    return bulunan


def doviz_bul(metin: str):
    """(miktar ya da None, kaynak ya da None, hedef) ya da None. Ör. '10 bin yen kaç dolar' -> (10000, 'JPY', 'USD')."""
    toks = tokenler(metin)
    gecisler = para_bul(metin)
    kodlar = list(dict.fromkeys(k for _, _, k in gecisler))
    if not kodlar or len(kodlar) > 2:
        return None
    miktar, kaynak = None, None
    for bas, _, kod in gecisler:
        for geri in range(min(4, bas), 0, -1):  # en uzun sayı öbeği: "bin beş yüz dolar"
            n = sayi_coz(" ".join(toks[bas - geri:bas]))
            if n is not None and n > 0:
                miktar, kaynak = n, kod
                break
        if kaynak:
            break
    if kodlar == ["TRY"] and miktar is None:
        return None, None, "TRY"  # "dolr kac tl": kaynak yazım hatalı, modelinki kalır
    kaynak = kaynak or kodlar[0]
    diger = [k for k in kodlar if k != kaynak]
    return miktar, kaynak, diger[0] if diger else "TRY"


# ---------------------------------------------------------------- yer
def yerler(metin: str) -> list[str]:
    """Cümlede geçen bilinen yerler (ekten arınmış): "Trabzon'da yarın" -> ['Trabzon']."""
    toks = tokenler(metin)
    bulunan = []
    for i, j in _pencereler(toks, 2):
        yer = yer_coz(" ".join(toks[i:j]))
        if yer and "," not in yer and not any(yer in b or b in yer for b in bulunan):
            bulunan.append(yer)
    return bulunan


def konum_duzelt(konum: str, istek: str) -> str:
    parcalar = [p.strip() for p in re.split(r"[,/]", konum) if p.strip()]
    cozulen = [yer_coz(p) for p in parcalar]
    if parcalar and all(cozulen):
        return ", ".join(cozulen)
    # "Yarn Ankara": bilinen yer sözcükleri kalır
    sozcukler = [yer_coz(s) for s in konum.replace(",", " ").split()]
    bilinen = [s for s in sozcukler if s]
    if bilinen:
        return ", ".join(dict.fromkeys(bilinen))
    istekteki = yerler(istek)
    if len(istekteki) == 1:  # model "Trabzan" yazdı, kullanıcı "trabzonda" dedi
        return istekteki[0]
    return konum.split("'")[0].split("’")[0].strip()


# ---------------------------------------------------------------- medya
_MEDYA = [  # (kalıp, eylem) — kullanıcının cümlesinde aranır; sıra önemli
    (r"ses\w*\s+(tamamen\s+)?kapa|sessiz|sustur|\bmute", "sessiz"),
    (r"ses\w*\s+(biraz\s+)?(kıs|azalt|düşür)|kıs\w*\s+ses", "ses_kis"),
    (r"ses\w*\s+(biraz\s+)?(aç|artır|arttır|yükselt)|aç\w*\s+ses", "ses_ac"),
    (r"önceki|geri\s+(dön|al|git|sar)|başa\s+sar", "onceki"),
    (r"sonraki|atla|ileri\s+(geç|sar|al)|\bgeç\b|geçer misin|diğer şarkı", "sonraki"),
    (r"durd\w*|duraklat|\bdur\b|devam\s+et|oynat|başlat|play|pause", "oynat_duraklat"),
]
_MEDYA_ESANLAM = {"duraklat": "oynat_duraklat", "durdur": "oynat_duraklat", "dur": "oynat_duraklat",
                  "oynat": "oynat_duraklat", "devam": "oynat_duraklat", "baslat": "oynat_duraklat",
                  "play": "oynat_duraklat", "pause": "oynat_duraklat", "play_pause": "oynat_duraklat",
                  "playpause": "oynat_duraklat", "next": "sonraki", "ileri": "sonraki", "sonraki_sarki": "sonraki",
                  "previous": "onceki", "prev": "onceki", "geri": "onceki", "onceki_sarki": "onceki",
                  "sesi_ac": "ses_ac", "ses_artir": "ses_ac", "volume_up": "ses_ac", "sesi_kis": "ses_kis",
                  "ses_azalt": "ses_kis", "volume_down": "ses_kis", "sustur": "sessiz", "mute": "sessiz",
                  "sesi_kapat": "sessiz", "ses_kapat": "sessiz"}


def medya_eylemi(istek: str) -> str | None:
    t = " ".join(tokenler(istek))
    t = re.sub(r"durd[a-zçğıöşü]*", "durdur", t)  # "durdr" yazım hatası
    eslesen = [eylem for kalip, eylem in _MEDYA if re.search(kalip, t)]
    return eslesen[0] if eslesen else None


def medya_esanlami(eylem: str) -> str:
    anahtar = kucuk(eylem).translate(str.maketrans("çğıöşü", "cgiosu")).replace(" ", "_").replace("/", "_")
    return _MEDYA_ESANLAM.get(anahtar, anahtar)


# ---------------------------------------------------------------- ana düzeltici
_ACMA_RE = re.compile(r"\baçma\b|\boynatma\b|sadece (söyle|listele|göster|yaz)|yalnızca (söyle|listele|göster)|"
                      r"açmadan|açmana gerek yok", re.I)


# ---------------------------------------------------------------- kısayollar
def dogrudan_tus(istek: str) -> str | None:
    """İstek açıkça bir tuş/kısayol ise o tuş: 'Ctrl+S yap' -> ctrl+s, 'hepsini seç' -> ctrl+a."""
    t = kucuk(istek)
    m = re.search(r"\b((?:ctrl|alt|shift|win)(?:\s*\+\s*(?:ctrl|alt|shift|win|[a-z0-9]+))+)\b", t)
    if m:
        return re.sub(r"\s+", "", m.group(1))
    if re.search(r"\b(hepsini|tümünü|tamamını) seç", t):
        return "ctrl+a"
    if re.search(r"pencereleri\s+(kapat\s+)?(hepsini\s+)?küçült|hepsini küçült|masaüstünü göster", t):
        return "win+d"
    return None


def kisayol_emri(istek: str) -> str | None:
    """Kısayolu yapma isteği ('Ctrl+S yap'); kısayol hakkında soru ('Ctrl+C ne işe yarar?') değil."""
    t = kucuk(istek)
    if "?" in istek or not (len(t.split()) <= 3 or re.search(r"\b(yap|bas|uygula|seç|küçült|göster)", t)):
        return None
    return dogrudan_tus(istek)


_VIDEO_AC_RE = re.compile(r"^(?!.*\b(listele|göster)).*\b(aç|oynat)\b")


def duzelt(arac: str, argumanlar: dict, istek: str, simdi: datetime | None = None):
    """(araç, düzeltilmiş argümanlar, araç sonucuna eklenecek not) döndürür. Değişiklik yoksa girdiler aynen döner."""
    simdi = simdi or datetime.now()
    a = dict(argumanlar or {})
    not_ = ""
    if arac == "press_key" and kisayol_emri(istek):
        a["tus"] = kisayol_emri(istek)
    if arac == "get_weather":
        if a.get("konum"):
            a["konum"] = konum_duzelt(str(a["konum"]), istek)
        gerek = _tahmin_gunu(istek, simdi)
        try:
            mevcut = int(a.get("gun") or 1)
        except (TypeError, ValueError):
            mevcut = 1
        if gerek and gerek > mevcut:
            a["gun"] = gerek
        bulunan = gun_bul(istek, simdi)
        if bulunan and isinstance(bulunan[0], int) and 1 <= bulunan[0] <= 6:
            from datetime import timedelta
            hedef = simdi + timedelta(days=bulunan[0])
            not_ = (f"\n(Not: kullanıcı {hedef:%d.%m} {_GUN_ADLARI[hedef.weekday()]} gününü soruyor; cevabı o günün "
                    "satırından ver.)")
    elif arac == "get_exchange_rate" and re.search(r"\baltın", kucuk(istek)):
        # Kur servisinde altın yok; model dolar kurunu altın fiyatı diye söylüyordu.
        arac, a = "search_web", {"sorgu": "gram altın fiyatı"}
    elif arac == "get_exchange_rate":
        bulunan = doviz_bul(istek)
        if bulunan:
            miktar, kaynak, hedef = bulunan
            a["kaynak"], a["hedef"] = kaynak or a.get("kaynak"), hedef
            if miktar is not None:
                a["miktar"] = miktar
    elif arac == "schedule_task":
        zaman = _hatirlatma(istek, simdi)
        if zaman:
            a.pop("saat", None)
            a.pop("saniye", None)
            a.update(zaman)
    elif arac == "media_control":
        eylem = medya_eylemi(istek) or medya_esanlami(str(a.get("eylem", "")))
        a["eylem"] = eylem
    elif arac in ("youtube_play", "youtube_search", "open_application") and _spotifya_cevir(arac, a, istek):
        # Müzik her zaman Spotify uygulamasından çalınır (kullanıcı YouTube/video demediyse).
        arac, a = "spotify_play", _spotifya_cevir(arac, a, istek)
    elif arac == "youtube_search" and _VIDEO_AC_RE.search(kucuk(istek)) and not _ACMA_RE.search(istek):
        # "komik kedi videosu aç": listeleyip kullanıcıya sormak yerine açılır ("listele, sonra aç" hariç).
        arac = "youtube_play"
        a = {k: v for k, v in a.items() if k in ("sorgu", "kanal")}
        if re.search(r"\bson\b|en son|en yeni", kucuk(istek)):
            a["en_yeni"] = True
    elif arac == "youtube_play" and _ACMA_RE.search(istek):
        # "son videosu ne, sadece söyle açma": oynatmak yerine listelenir
        arac = "youtube_search"
        en_yeni = str(a.pop("en_yeni", "")).lower() == "true"
        a = {k: v for k, v in a.items() if k in ("sorgu", "kanal")}
        if en_yeni or re.search(r"\bson\b|en son|en yeni", kucuk(istek)):
            a["adet"] = 1
    return arac, a, not_


def _hatirlatma(istek: str, simdi: datetime) -> dict | None:
    # "15:00 yerine 16:00'ya kur": geçerli saat "yerine"den sonra gelir.
    yerine = re.search(r"\byerine\b", istek, re.I)
    if yerine and re.search(r"\d", istek[yerine.end():]):
        istek = istek[yerine.end():]
    sn = sure_bul(istek)
    if sn:
        return {"saniye": sn}
    saat = saat_bul(istek)
    if not saat:
        return None
    gun = gun_bul(istek, simdi)
    tarih = gun[1] if gun and not isinstance(gun[0], tuple) else None
    sonuc = hatirlatma_zamani(tarih, saat[3], simdi)
    if sonuc is None and tarih is None and saat[2] == "belirsiz":
        secim = belirsiz_saati_sec(saat[0], saat[1], simdi)
        return {"saat": f"{secim[0]:02d}:{secim[1]:02d}"} if secim else None
    if sonuc is None:
        return None
    hedef, tur = sonuc
    if tur == "saat":
        return {"saat": f"{hedef:%H:%M}"}
    return {"saniye": int((hedef - simdi).total_seconds())}


_ZAMAN_IPUCU = re.compile(r"\d|saat|dakika|saniye|buçuk|çeyrek|yarım|sabah|öğle|akşam|gece|yarın|bugün|sonra|"
                          r"pazartesi|salı|çarşamba|perşembe|cuma|pazar|hafta", re.I)


def zaman_belli_mi(metin: str) -> bool:
    """Hatırlatmanın zamanı metinde (istek, geçmiş ya da araç sonuçlarında) hiç geçiyor mu?"""
    return bool(_ZAMAN_IPUCU.search(metin))


# ---------------------------------------------------------------- müzik -> Spotify
_YOUTUBE_RE = re.compile(r"you ?tube|\byt\b|video|klip|tarayıcı|internetten")
_MUZIK_RE = re.compile(r"şarkı|müzi|\bçal|dinle|playlist|çalma liste|albüm|spotify|spotfy|spotifay")
_CAL_FIIL_RE = re.compile(r"\bçal|dinle|oynat|\baç|\bgeç|başlat")
# Sorgudan atılan sözcükler: uygulama adı, fiiller, dolgu ("ordan", "müziği", "bi").
_SORGU_DOLGU_RE = re.compile(r"^(spotify\w*|spotfy\w*|spotifay\w*|uygulama\w*|çal\w*|dinle\w*|oynat\w*|aç\w*|geç\w*|"
                             r"başlat\w*|ordan|oradan|müzi\w*|biraz|bi|bir|lütfen|şimdi|hadi|da|de|ve|bana)$")


def muzik_sorgusu(istek: str) -> str:
    """"spotfy uygulamasında türkçe şarkılarıma geçsene ordan çal müziği ve bundan sonra..." -> "türkçe şarkılarıma"."""
    metin = re.split(r"\bbundan sonra\b|\bher (zaman|seferinde)\b|[.;!?]", kucuk(istek))[0]
    sozcukler = [w.strip(",'\"") for w in metin.split()]
    kalan = [w.split("'")[0] if "'" in w else w for w in sozcukler if w and not _SORGU_DOLGU_RE.match(w.split("'")[0])]
    # "çalma listesi" ifadesindeki "çalma" fiil sanılıp atılmasın
    return " ".join(kalan).replace("listesi", "çalma listesi") if "çalma listesi" in metin else " ".join(kalan)


def _spotifya_cevir(arac: str, a: dict, istek: str) -> dict | None:
    """Müzik isteğinde YouTube ya da spotify:search: ile açma yerine spotify_play argümanları; çevrilmezse None."""
    k = kucuk(istek)
    if _YOUTUBE_RE.search(k) or not _MUZIK_RE.search(k):
        return None
    if arac in ("youtube_play", "youtube_search"):
        if arac == "youtube_search" and not _CAL_FIIL_RE.search(k):
            return None  # yalnızca listeleme isteği
        sorgu = " ".join(str(a.get(x) or "") for x in ("kanal", "sorgu")).strip() or muzik_sorgusu(istek)
        return {"sorgu": sorgu}
    hedef = str(a.get("uygulama") or "").strip()
    if not _CAL_FIIL_RE.search(k) or not re.match(r"(?i)spotify", hedef):
        return None
    if hedef.lower().startswith("spotify:search:"):
        return {"sorgu": hedef[len("spotify:search:"):].strip() or muzik_sorgusu(istek)}
    sorgu = muzik_sorgusu(istek)
    # "Spotify'ı aç" gibi yalnızca uygulamayı açma isteği olduğu gibi kalır
    return {"sorgu": sorgu} if sorgu and re.search(r"\bçal|dinle|oynat|başlat|şarkı|liste", k) else None
