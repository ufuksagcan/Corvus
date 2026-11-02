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


def duzelt(arac: str, argumanlar: dict, istek: str, simdi: datetime | None = None, baglam: str = ""):
    """(araç, düzeltilmiş argümanlar, araç sonucuna eklenecek not) döndürür. Değişiklik yoksa girdiler aynen döner.
    baglam: sohbetin yakın geçmişi ve bu turun araç sonuçları ("ana sayfaya geç" isteğinin YouTube'la ilgili olduğu
    buradan anlaşılır)."""
    simdi = simdi or datetime.now()
    a = dict(argumanlar or {})
    not_ = ""
    yt = youtube_gezinme(arac, a, istek, baglam)
    if yt:
        return "youtube_page", yt, ""
    ayar = sistem_ayari(arac, istek)
    if ayar:
        return "system_setting", ayar, ""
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
    elif arac == "search_web" and literatur_istegi(istek):
        # "uyku ve hafıza üzerine makale bul": genel arama yerine yapılandırılmış literatür araması.
        arac, a = "search_papers", {"sorgu": literatur_sorgusu(str(a.get("sorgu") or istek))}
        a.update(_literatur_secenekleri(istek))
        not_ = LITERATUR_NOTU
    elif arac == "search_web" and _KAYNAKCA_RE.search(kucuk(istek)):
        # "araştır ve kaynakça ver": web sonuçları popüler sitelerdir; bilimsel kaynak ayrıca literatürden alınır.
        not_ = KAYNAKCA_NOTU
    elif arac == "search_papers":
        not_ = LITERATUR_NOTU
        for anahtar, deger in _literatur_secenekleri(istek).items():
            a.setdefault(anahtar, deger)
        if a.get("kaynak"):
            from arama_servisleri import kaynak_adi
            a["kaynak"] = kaynak_adi(str(a["kaynak"]))
            if not a["kaynak"]:
                a.pop("kaynak")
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
    elif arac == "youtube_search" and _VIDEO_AC_RE.search(kucuk(istek)) and not _ACMA_RE.search(istek):
        # "komik kedi videosu aç": listeleyip kullanıcıya sormak yerine açılır ("listele, sonra aç" hariç).
        arac = "youtube_play"
        a = {k: v for k, v in a.items() if k in ("sorgu", "kanal")}
        if re.search(r"\bson\b|en son|en yeni", kucuk(istek)):
            a["en_yeni"] = True
    elif (arac == "open_application" and str(a.get("uygulama", "")).lower().startswith("spotify:search:")
          and (sorgu := spotify_sorgusu(istek))):
        # "Spotify'da Duman'dan Bu Akşam'ı çal": model yalnızca sanatçıyı arıyordu (spotify:search:Duman)
        a["uygulama"] = "spotify:search:" + sorgu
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


# ---------------------------------------------------------------- literatür
_LITERATUR_RE = re.compile(
    r"yayı[nm]lanmış (araştırma|çalışma|makale)|(araştırma|çalışma)lar(ı)? (neler|nedir|hangileri)|\bmakale|literatür|akademik|bilimsel (çalışma|araştırma|yayın|kaynak)|hakemli|\byayın(lar|ı|lan)?\b.*(bul|ara|listele|var mı)|"
    r"\barxiv|\bpubmed|semantic scholar|openalex|crossref|\bpaper|\bstudies\b|\bpeer.reviewed|atıf (sayısı|alan)|"
    r"(araştırma|çalışma)(lar)? (var mı|bul|ara|listele)")
_KAYNAKCA_RE = re.compile(r"kaynakça|kaynak(ları)? (belirt|göster|ver|ekle|yaz)|kaynaklı|referans|bibliyografi|atıf")
KAYNAKCA_NOTU = ("\n(Not: kullanıcı kaynakça istiyor. Bilimsel kaynak için search_papers aracını da çağır: "
                 "{\"name\": \"search_papers\", \"arguments\": {\"sorgu\": \"<konunun İngilizce anahtar sözcükleri>\"}}. Kaynakçaya "
                 "yalnızca araç sonuçlarında gerçekten geçen başlık ve bağlantıları yaz; web sonuçlarını 'web kaynağı', "
                 "search_papers sonuçlarını 'bilimsel yayın' diye ayır, kaynak uydurma.)")
# Model yayınları bağlantısız özetliyordu ("üç önemli makale bulduk"); istem bu araçtan söz etmediği için not araç
# sonucuna eklenir.
LITERATUR_NOTU = ("\n(Not: cevapta her yayının adını, yılını ve bağlantısını ver; yalnızca yukarıdaki sonuçlarda geçen "
                  "yayınları yaz, yayın uydurma.)")
# "haber makalesi", "köşe yazısı": gazete içeriği, literatür değil
_HABER_RE = re.compile(r"\bhaber|gazete|köşe yazı|blog")
_KAYNAK_RE = [("arxiv", r"\barxiv"), ("pubmed", r"\bpubmed|medline"), ("semantic_scholar", r"semantic scholar"),
              ("openalex", r"openalex"), ("crossref", r"crossref")]


_SORGU_ATIK_RE = re.compile(
    r"\b(bilimsel|akademik|hakemli|literatür\w*|makale\w*|yayın\w*|araştırma\w*|çalışma\w*|kaynak\w*|"
    r"arxiv\w*|pubmed\w*|semantic scholar|openalex|crossref|paper\w*|hakkında\w*|ile ilgili|üzerine|ilgili|"
    r"bul\w*|ara\b|listele\w*|var mı|son|en|yeni|\d{4}\W*\w*|de|da|den|dan|te|ta|ten|tan|beri|itibaren|sonra\w*|"
    r"çıkan|yayımlanan)\b", re.I)


def literatur_sorgusu(sorgu: str) -> str:
    """"uyku ve hafıza üzerine bilimsel makaleler" -> "uyku ve hafıza": literatür servisleri konu sözcükleriyle arar."""
    temiz = re.sub(r"\s+", " ", _SORGU_ATIK_RE.sub(" ", sorgu.replace("'", " "))).strip(" ,.?")
    return temiz or sorgu


def literatur_istegi(istek: str) -> bool:
    k = kucuk(istek)
    return bool(_LITERATUR_RE.search(k)) and not _HABER_RE.search(k)


def _literatur_secenekleri(istek: str) -> dict:
    """İstekte açıkça geçen kaynak ve yıl ("arXiv'de", "2020'den beri", "son 3 yılın")."""
    k = kucuk(istek)
    out = {}
    for ad, desen in _KAYNAK_RE:
        if re.search(desen, k):
            out["kaynak"] = ad
            break
    yil = re.search(r"\b((?:19|20)\d{2})\s*'?\s*(?:den|dan|ten|tan|yılından|sonrası|sonra|beri|ve sonrası|itibaren)", k)
    son = re.search(r"son (\d{1,2}|bir|iki|üç|beş|on) yıl", k)
    if yil:
        out["yil"] = int(yil.group(1))
    elif son:
        n = {"bir": 1, "iki": 2, "üç": 3, "beş": 5, "on": 10}.get(son.group(1)) or int(son.group(1))
        out["yil"] = datetime.now().year - n + 1
    return out


# ---------------------------------------------------------------- YouTube gezinme -> youtube_page
# Gerçek sohbet (2026-11-01): "aboneler kısmını aç" için youtube.com/@seri/subscribers açıldı, "ana sayfaya geç" için
# ekrana bakılıp hiçbir şey yapılmadı. Bölümler doğrudan adresle açılır; ekranda tıklayarak gezinilmez.
_YT_BOLUM_RE = re.compile(r"\bana ?sayfa|abonelik|aboneler|izleme geçmiş|\bgeçmiş(im|imi|ime|i)?\b|daha sonra izle|"
                          r"beğendiğim videolar|beğenilen(ler| videolar)|oynatma listelerim|\bshorts\b|trendler|keşfet")
# "YouTube'da Barış Özcan'ın kanal sayfasını aç" -> "Barış Özcan" (model youtube.com/@BarışÖzcan gibi adres uyduruyordu)
_KANAL_SAYFASI_RE = re.compile(r"(?:youtube'?(?:da|de|ta|te)?\s+)?([^\s'’].*?)['’]?(?:n?[ıiuü]n)?\s+(?:youtube\s+)?kanal(?:ın[ıa]?|ını|ına|ı|a)?\b"
                               r"(?:\s+sayfa\w*)?\s+(?:aç|göster|git|geç)", re.I)
_YT_GEZINME_ARACLARI = {"open_application", "switch_window", "click_on_screen", "look_at_screen", "press_key",
                        "scroll_screen", "youtube_search", "youtube_play"}


def youtube_gezinme(arac: str, a: dict, istek: str, baglam: str = "") -> dict | None:
    """YouTube bölümüne gitme isteğinde ekran ya da yanlış adres yerine youtube_page argümanları; değilse None."""
    if arac not in _YT_GEZINME_ARACLARI:
        return None
    k = kucuk(istek)
    kanal = _KANAL_SAYFASI_RE.search(istek)
    if kanal and arac in ("open_application", "look_at_screen", "switch_window", "click_on_screen") and (
            "youtube" in k or "youtube" in kucuk(str(a.get("uygulama", "")))):
        return {"sayfa": "kanal", "kanal": kanal.group(1).strip()}
    bolumler = list(_YT_BOLUM_RE.finditer(k))
    m = bolumler[-1] if bolumler else None  # "abonelikleri kastetmiştim, şimdi ana sayfaya geç": sonuncusu
    if not m or re.search(r"\bvideo(yu|su|sunu)? (aç|oynat)|\bçal\b|sil\b|temizle", k):
        return None
    # "daha sonra izle", "aboneliklerim", "shorts" yalnızca YouTube'da olur; "ana sayfa", "geçmiş" için bağlama bakılır
    youtube = ("youtube" in k or "youtube" in kucuk(baglam)[-4000:] or
               bool(re.search(r"daha sonra izle|abonelik|\bshorts\b|izleme geçmiş", k)))
    if arac == "open_application":
        hedef = kucuk(str(a.get("uygulama", "")))
        if hedef and ("youtube" not in hedef and "youtube" not in k):
            return None  # "Ayarlar'da ana sayfa", "Netflix aboneliğim" gibi başka bir uygulama ya da site
        youtube = youtube or "youtube" in hedef
    if not youtube:
        return None
    from youtube_sayfalari import youtube_sayfa_adi
    sayfa = youtube_sayfa_adi(m.group())
    return {"sayfa": sayfa} if sayfa else None


# ---------------------------------------------------------------- Windows ayarları -> system_setting
# Ayarlar sayfasını açıp anahtara tıklamak yerine ayar doğrudan sistem arayüzüyle değiştirilir (sistem_ayarlari.py).
_AYAR_ARACLARI = {"open_application", "click_on_screen", "look_at_screen", "switch_window", "press_key",
                  "media_control", "execute_terminal", "execute_python", "type_text"}
_AYAR_SAYFASI_RE = re.compile(r"ayar\w*\s+(sayfa\w*\s+)?(aç|göster|git|gir)|ayarlar\w*\s+(sayfa|menü)")
_AYAR_DISI_RE = re.compile(r"şifre|parola|defender|güvenlik duvarı|firewall|ağına bağlan|bağlan\b|eşleştir|kulaklı|"
                           r"cihaz(ı|ını)? (ekle|bağla)|komşu|kır\b|hackle")


def sistem_ayari(arac: str, istek: str) -> dict | None:
    """"Bluetooth'u kapat", "parlaklığı %70 yap", "karanlık moda geç", "ses kaç?" -> system_setting argümanları."""
    if arac not in _AYAR_ARACLARI:
        return None
    k = kucuk(istek)
    if _AYAR_SAYFASI_RE.search(k) or _AYAR_DISI_RE.search(k):
        return None  # sayfayı açma isteği ya da ayar dışı bir iş
    from sistem_ayarlari import ayar_adi
    ayar = ayar_adi(k)
    if not ayar:
        return None
    yuzde = re.search(r"(?:%|yüzde)\s*(\d{1,3})|(\d{1,3})\s*(?:%|'?[ae] (?:yap|ayarla|getir|çek|düşür|çıkar|indir))", k)
    sayi = next((g for g in (yuzde.groups() if yuzde else ()) if g), None)
    if re.search(r"\bkaç\b|ne durumda|açık mı|kapalı mı|durumu ne|\bne\b.*\b(düzey|seviye)", k):
        deger = ""
    elif sayi is not None:
        deger = sayi
    elif re.search(r"artır|arttır|yükselt|aç biraz|biraz aç|daha parlak", k):
        deger = "artir"
    elif re.search(r"azalt|düşür|\bkıs|daha karanlık yap|biraz kapat", k):
        deger = "azalt"
    elif ayar == "karanlik_mod" and re.search(r"açık tema|aydınlık|light", k):
        deger = "kapat"
    elif re.search(r"kapat|devre dışı|sessize al|\bsustur", k):
        deger = "kapat"
    elif re.search(r"\baç|etkinleştir|aktif|\bgeç\b|geçsene|\byap\b|başlat", k):
        deger = "ac"
    else:
        return None
    if ayar == "ses" and deger in ("ac", "artir", "azalt") and arac == "media_control":
        return None  # "sesi biraz kıs": medya tuşlarıyla zaten doğru yapılıyor
    if ayar == "ses" and not (sayi or deger in ("", "kapat")):
        return None
    if ayar == "ses" and not deger and not re.search(r"ses (düzeyi|seviyesi)|\bsesi? kaç|ses yüzde", k):
        return None  # "sesin hızı kaç?" bir ayar sorusu değil
    return {"ayar": ayar, "deger": deger} if deger else {"ayar": ayar}


_SPOTIFY_ATIK_RE = re.compile(r"\b(spotify(['’]?(da|dan|ı|i|u|ü))?|şarkısını|şarkısı|şarkı|parçasını|parçası|albümünü|"
                              r"çal(ar mısın|sana|ar mısın)?|aç|oynat|dinlet|bana|lütfen|bir)\b", re.I)


def spotify_sorgusu(istek: str) -> str:
    """İstekteki sanatçı ve şarkı adı: "Spotify'da Duman'dan Bu Akşam'ı çal" -> "Duman Bu Akşam"."""
    if not re.search(r"\bçal|oynat|dinlet", kucuk(istek)):
        return ""
    metin = re.sub(r"['’](da|de|ta|te|dan|den|tan|ten|ı|i|u|ü|yı|yi|yu|yü|nı|ni|nu|nü|ın|in|un|ün|nın|nin|nun|nün)\b", "",
                   istek)
    metin = _SPOTIFY_ATIK_RE.sub(" ", metin)
    metin = re.sub(r"[^\w\s&-]", " ", metin)
    metin = re.sub(r"\s+", " ", metin).strip()
    return metin if len(metin) >= 2 else ""
