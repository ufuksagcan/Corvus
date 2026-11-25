"""Türkçe sayı, saat, tarih, yer ve para birimi ifadelerini çözer.

Eğitim verisindeki araç argümanlarını (gün sayısı, hatırlatma zamanı, miktar, para kodu, ekten arınmış yer adı)
modelin tahminiyle değil, bu kodla hesaplamak için kullanılır. İlke: emin olunamayan ifade None döner ve o örnek
veriye girmez. Yanlış etiketli bir örnek, hiç olmayan örnekten daha zararlıdır.

Asistan çalışırken de aynı kod kullanılır (arguman_duzelt.py): eğitimde öğretilen argüman ile çalışırken hesaplanan
argüman aynı olsun diye tek ayrıştırıcı vardır. Eğitim verisi üreticisi (egitim/veri) bu dosyayı içe aktarmalı,
kopyasını tutmamalıdır.
"""
import re
from datetime import datetime, timedelta

# ---------------------------------------------------------------- yardımcılar
_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})


def kucuk(metin: str) -> str:
    return metin.translate(_TR_LOWER).lower().replace("’", "'").strip()


def buyuk_bas(kelime: str) -> str:
    return (kelime[:1].replace("i", "İ").replace("ı", "I").upper() + kelime[1:]) if kelime else kelime


def ad_bicimle(metin: str) -> str:
    """'kadıköy istanbul' -> 'Kadıköy İstanbul'."""
    return " ".join(buyuk_bas(p) for p in metin.split())


# ---------------------------------------------------------------- sayılar
_BIRLER = {"sıfır": 0, "bir": 1, "iki": 2, "üç": 3, "dört": 4, "dörd": 4, "beş": 5, "altı": 6, "yedi": 7,
           "sekiz": 8, "dokuz": 9}
_ONLAR = {"on": 10, "yirmi": 20, "otuz": 30, "kırk": 40, "elli": 50, "altmış": 60, "yetmiş": 70, "seksen": 80,
          "doksan": 90}
_CARPAN = {"yüz": 100, "bin": 1000, "milyon": 1_000_000, "milyar": 1_000_000_000}
# Sayı sözcüklerine gelebilen ekler (hal, iyelik, sıra). "birlikte", "onlar" gibi sözcükler eşleşmesin diye sınırlı.
_EKLER = ("", "e", "a", "ye", "ya", "de", "da", "te", "ta", "i", "ı", "u", "ü", "yi", "yı", "yu", "yü", "den", "dan",
          "ten", "tan", "nci", "ncı", "ncu", "ncü", "inci", "ıncı", "uncu", "üncü", "er", "ar", "şer", "şar",
          "luk", "lük", "lik", "lık")
_SOZCUK = {**_BIRLER, **_ONLAR, **_CARPAN}


def _sozcuk_degeri(token: str):
    """'beşte' -> (5, 'te'), 'dördü' -> (4, 'ü'). Sayı değilse None."""
    for kok in sorted(_SOZCUK, key=len, reverse=True):
        if token.startswith(kok) and token[len(kok):] in _EKLER:
            return _SOZCUK[kok], token[len(kok):]
    return None


def sayi_coz(metin: str):
    """'bin beş yüz' -> 1500, '10 bin' -> 10000, 'yarım milyon' -> 500000, '2,5 milyon' -> 2500000, '45,75' -> 45.75.
    Tüm metin bir sayı değilse None."""
    t = kucuk(metin).replace("'", " ")
    t = re.sub(r"(?<=\d)\.(?=\d{3}\b)", "", t)  # 1.500 -> 1500
    tokenler = t.split()
    if not tokenler:
        return None
    toplam, grup, gordu = 0, 0, False
    for tok in tokenler:
        if re.fullmatch(r"\d+(?:,\d+)?", tok):
            grup += float(tok.replace(",", ".")) if "," in tok else int(tok)
            gordu = True
            continue
        if tok in ("yarım", "buçuk"):
            if tok == "yarım" and not gordu:
                grup = 0.5
            else:
                grup += 0.5
            gordu = True
            continue
        if tok == "çeyrek" and not gordu:
            grup, gordu = 0.25, True
            continue
        d = _sozcuk_degeri(tok)
        if d is None:
            return None
        deger, _ = d
        gordu = True
        if deger == 100:
            grup = (grup or 1) * 100
        elif deger >= 1000:
            toplam += (grup or 1) * deger
            grup = 0
        else:
            grup += deger
    if not gordu:
        return None
    sonuc = toplam + grup
    return int(sonuc) if float(sonuc).is_integer() else round(sonuc, 2)


# ---------------------------------------------------------------- saat
_GUN_ADLARI = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]
_SAAT_SAYI = r"(?:\d{1,2}|on iki|on bir|bir|iki|üç|dört|dörd|beş|altı|yedi|sekiz|dokuz|on)"


def sure_coz(metin: str):
    """Göreli süre: 'üç saat sonra', 'yarım saat içinde', '1 saat 15 dakika sonra', 'çeyrek saat sonra',
    'iki buçuk saat', '90 dakika sonra', '3 gün sonra aynı saatte'. Saniye ya da None."""
    t = kucuk(metin)
    t = re.sub(r"\b(sonra|içinde|içerisinde|zarfında|kadar|sonrası|sonraya|sonrasına|aynı saatte|boyunca)\b", " ", t)
    t = t.replace("'", " ")
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return None
    if t in ("çeyrek saat", "çeyrek saate"):
        return 900
    toplam, kalan = 0, t
    birimler = [("gün", 86400), ("saat", 3600), ("dakika", 60), ("dk", 60), ("saniye", 1), ("sn", 1)]
    desen = re.compile(r"^(.*?)\s*\b(gün|saat|dakika|dk|saniye|sn)\w*\s*(buçuk)?\s*")
    while kalan:
        m = desen.match(kalan)
        if not m:
            return None
        sayi_metni, birim, bucuk = m.group(1).strip(), m.group(2), m.group(3)
        if sayi_metni in ("", "bir"):
            n = 1
        else:
            n = sayi_coz(sayi_metni)
            if n is None:
                return None
        if bucuk:
            n += 0.5
        toplam += n * dict(birimler)[birim]
        kalan = kalan[m.end():].strip()
    return int(toplam) if toplam > 0 else None


def saat_coz(metin: str):
    """Saat ifadesini (saat, dakika, bağlam) olarak döndürür. bağlam: 'kesin' (24 saatlik ya da sabah/akşam ile
    belirli) ya da 'belirsiz' (öğleden önce mi sonra mı bilinmiyor). Çözülemezse None."""
    t = kucuk(metin).replace("’", "'")
    t = re.sub(r"\s+", " ", t).strip()
    if re.search(r"gece ?yarısı", t):
        return 0, 0, "kesin"
    if re.fullmatch(r"(öğlen|öğle|öğleyin|öğle vakti|öğlende)", t):
        return 12, 0, "kesin"
    baglam = None
    for kelime, b in (("öğleden sonra", "os"), ("öğle", "os"), ("ikindi", "os"), ("sabah", "sabah"),
                      ("akşam", "aksam"), ("gece", "gece"), ("öğleden önce", "sabah")):
        if kelime in t:
            baglam = b
            t = t.replace(kelime + "ları", " ").replace(kelime + "leri", " ").replace(kelime + "ın", " ").replace(kelime + "in", " ").replace(kelime, " ")
            break
    t = re.sub(r"(?<![\w'])(saat|saatte|saati|tam|civarı|civarında|gibi|da|de|için)(?![\w'])", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # 17:30, 22.45, 7:15'te
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})(?:'?\w+)?", t)
    if m:
        s, d = int(m.group(1)), int(m.group(2))
        if baglam is None and m.group(1).startswith("0"):
            return s, d, "kesin"  # "08:00" sabah sekiz demektir; "8:00" belirsiz kalır
    else:
        dakika = 0
        m = re.fullmatch(r"(.+?) ?(?:'| )?(?:i|ı|u|ü|yi|yı|yu|yü)? ?(çeyrek|yirmi|on|beş|\d{1,2}) ?(?:dakika )?geç\w*", t)
        m2 = re.fullmatch(r"(.+?) ?(?:'| )?(?:e|a|ye|ya)? ?(çeyrek|yirmi|on|beş|\d{1,2}) ?(?:dakika )?kal\w*", t)
        if m and not m2:
            kok = m.group(1)
            dakika = 15 if m.group(2) == "çeyrek" else sayi_coz(m.group(2))
            s = _saat_kok(kok, ("i", "ı", "u", "ü", "yi", "yı", "yu", "yü"))
        elif m2:
            kok = m2.group(1)
            dakika = -(15 if m2.group(2) == "çeyrek" else sayi_coz(m2.group(2)))
            s = _saat_kok(kok, ("e", "a", "ye", "ya"))
        else:
            mb = re.fullmatch(r"(.+?) ?buçu\w*", t)
            if mb:
                s, dakika = _saat_kok(mb.group(1), ()), 30
            else:
                s = _saat_kok(t, ("e", "a", "ye", "ya", "de", "da", "te", "ta", "i", "ı", "u", "ü", "yi", "yı",
                                  "yu", "yü", "deki", "daki", "teki", "taki", "dan", "den", "tan", "ten"))
        if s is None or dakika is None:
            return None
        if dakika < 0:
            s, d = s - 1, 60 + dakika
        else:
            d = dakika
    if not (0 <= s <= 24 and 0 <= d < 60):
        return None
    if s == 24:
        s = 0
    if s > 12 or s == 0:
        return s % 24, d, "kesin"
    if baglam == "sabah":
        return (0 if s == 12 else s), d, "kesin"
    if baglam in ("aksam", "os"):
        return (s if s == 12 else s + 12), d, "kesin"
    if baglam == "gece":
        if s >= 9:
            return (s + 12) % 24 if s != 12 else 0, d, "kesin"
        if s <= 5:
            return s, d, "kesin"
        return None
    return s, d, "belirsiz"


def _saat_kok(kok: str, ekler) -> int | None:
    kok = kok.strip().replace("'", "")
    m = re.fullmatch(r"(\d{1,2})\w*", kok)
    if m:
        return int(m.group(1))
    parcalar = kok.split()
    if not parcalar or len(parcalar) > 2:
        return None
    toplam = 0
    for i, p in enumerate(parcalar):
        son = i == len(parcalar) - 1
        bulundu = None
        for k in sorted(_SOZCUK, key=len, reverse=True):
            ek = p[len(k):]
            if p.startswith(k) and (ek == "" or (son and ek in ekler)):
                bulundu = _SOZCUK[k]
                break
        if bulundu is None or bulundu >= 100:
            return None
        toplam += bulundu
    return toplam if 0 < toplam <= 24 else None


def belirsiz_saati_sec(saat: int, dakika: int, simdi: datetime) -> tuple[int, int] | None:
    """Sabah/akşam belirtilmemiş 1-12 arası saat. Türkçede 'saat beşte toplantı' çoğunlukla 17:00'dir; 7-11 için
    hangisi daha yakın gelecekse o. Yalnızca gündüz saatlerinde (08-20) kullanıcının kastı yeterince açık sayılır."""
    if 1 <= saat <= 6:
        return saat + 12, dakika
    if saat == 12:
        return 12, dakika
    aday1 = simdi.replace(hour=saat, minute=dakika, second=0, microsecond=0)
    aday2 = aday1.replace(hour=saat + 12)
    adaylar = [a for a in (aday1, aday2) if a > simdi]
    if not adaylar:
        return None
    sec = min(adaylar)
    return sec.hour, sec.minute


# ---------------------------------------------------------------- tarih
def gun_ofseti(metin: str, simdi: datetime):
    """Tarih ifadesinin bugünden kaç gün sonra olduğunu döndürür (0 = bugün). 'hafta sonu' için ('hs', cumartesi
    ofseti, pazar ofseti). Belirsiz ya da çözülemeyen ifade None."""
    t = kucuk(metin)
    t = re.sub(r"[?.!,]", "", t).strip()
    if re.fullmatch(r"bu (sabah|öğlen|öğleden sonra|akşam|gece)\w*|şu an\w*|şimdi\w*", t):
        return 0  # 'bu akşam', 'bu gece', 'şu an'
    t = re.sub(r"\s+(sabah|sabahı|öğlen|öğleden sonra|akşam|akşamı|gece|gecesi)\w*$", "", t).strip()
    t = re.sub(r"\s+(günü|gün|için|da|de|ta|te)$", "", t).strip()
    tablo = {"bugün": 0, "bugünkü": 0, "bugünün": 0, "bu gün": 0, "yarın": 1, "yarınki": 1, "yarının": 1,
             "ertesi gün": 1, "öbür gün": 2, "öbürgün": 2, "yarından sonra": 2, "öbür": 2, "ertesi": 1}
    for anahtar, deger in tablo.items():
        if re.fullmatch(anahtar + r"(?:'?(?:da|de|ki|e|a|ye|ya|ne|na|nin|nın|in|ın))?", t):
            return deger
    if re.fullmatch(r"(bu )?hafta ?sonu\w*", t):
        cts = (5 - simdi.weekday()) % 7
        return ("hs", cts, cts + 1)
    m = re.fullmatch(r"(bu |gelecek |önümüzdeki |haftaya )?(" + "|".join(_GUN_ADLARI) + r")(?:'?\w{0,4})?", t)
    if m:
        hedef = _GUN_ADLARI.index(m.group(2))
        if m.group(2) == "cuma" and t.startswith("cumartesi"):
            hedef = 5
        fark = (hedef - simdi.weekday()) % 7
        if m.group(1) in ("gelecek ", "haftaya ") and fark == 0:
            fark = 7
        elif m.group(1) in ("gelecek ", "haftaya "):
            return None  # 'gelecek salı' bu hafta mı sonraki mi: belirsiz
        return fark if fark else (0 if m.group(1) == "bu " else 7)
    m = re.fullmatch(r"(\d+|[a-zçğıöşü ]+?) gün sonra\w*", t)
    if m:
        n = sayi_coz(m.group(1))
        return int(n) if isinstance(n, (int, float)) and float(n).is_integer() else None
    return None


def gun_sayisi(ofset) -> int | None:
    """get_weather 'gun' argümanı: kaç günlük tahmin (1 = yalnızca bugün). Hedef günü kapsayacak en küçük sayı."""
    if isinstance(ofset, tuple):
        ofset = ofset[2]
    if ofset is None or ofset > 6:
        return None
    return ofset + 1


# ---------------------------------------------------------------- yer
_IL = ("adana adıyaman afyonkarahisar afyon ağrı aksaray amasya ankara antalya ardahan artvin aydın balıkesir bartın "
       "batman bayburt bilecik bingöl bitlis bolu burdur bursa çanakkale çankırı çorum denizli diyarbakır düzce edirne "
       "elazığ erzincan erzurum eskişehir gaziantep antep giresun gümüşhane hakkari hatay ığdır isparta istanbul izmir "
       "kahramanmaraş maraş karabük karaman kars kastamonu kayseri kilis kırıkkale kırklareli kırşehir kocaeli izmit "
       "konya kütahya malatya manisa mardin mersin muğla muş nevşehir niğde ordu osmaniye rize sakarya adapazarı "
       "samsun şanlıurfa urfa siirt sinop şırnak sivas tekirdağ tokat trabzon tunceli uşak van yalova yozgat zonguldak "
       "bodrum marmaris fethiye kaş alanya side kuşadası çeşme ayvalık kapadokya göreme pamukkale ürgüp kadıköy "
       "beşiktaş üsküdar şişli bakırköy beyoğlu sarıyer kartal maltepe ataşehir çankaya keçiören kızılay karşıyaka "
       "bornova alsancak nilüfer bebek taksim ").split()
_DUNYA = ("londra paris berlin roma madrid barselona amsterdam brüksel viyana prag budapeşte varşova moskova kiev "
          "atina sofya bükreş belgrad saraybosna üsküp tiflis bakü erivan tahran bağdat şam beyrut kahire dubai doha "
          "riyad mekke medine tokyo pekin şanghay seul hong kong singapur bangkok delhi mumbai sidney melbourne "
          "toronto vancouver montreal chicago boston miami los angeles san francisco seattle las vegas washington "
          "new york teksas florida kaliforniya meksika rio lizbon dublin edinburgh oslo stockholm kopenhag helsinki "
          "zürih cenevre münih frankfurt hamburg köln milano venedik napoli floransa lefkoşa girne kıbrıs "
          "almanya fransa italya ispanya ingiltere amerika japonya çin rusya yunanistan azerbaycan gürcistan").split()
# Birden fazla sözcüklü adlar
_COK_SOZCUK = ["new york", "los angeles", "san francisco", "las vegas", "hong kong"]
# Çok sözcüklü adların Türkçe sözcüklerle çakışan parçaları tek başına yer sayılmaz: "sana" San'a, "new" New olmasın.
_CAKISAN_PARCALAR = {"san", "las", "los", "new", "hong", "kong"}
YERLER = (set(_IL) | set(_DUNYA) | set(_COK_SOZCUK)) - _CAKISAN_PARCALAR
_YER_EKLERI = ("", "da", "de", "ta", "te", "nda", "nde", "a", "e", "ya", "ye", "na", "ne", "ın", "in", "un", "ün",
               "nın", "nin", "nun", "nün", "ı", "i", "u", "ü", "yı", "yi", "yu", "yü", "dan", "den", "tan", "ten",
               "ndan", "nden", "daki", "deki", "taki", "teki", "ndaki", "ndeki", "lı", "li", "lu", "lü")


def yer_coz(metin: str) -> str | None:
    """'izmir'de' -> 'İzmir', 'adanaya' -> 'Adana', 'kadıköy istanbul' -> 'Kadıköy, İstanbul'. Bilinmeyen yer None."""
    t = kucuk(metin)
    t = re.sub(r"[?.!,]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    for cok in _COK_SOZCUK:
        if t.startswith(cok) and (t[len(cok):].lstrip("'") in _YER_EKLERI):
            return ad_bicimle(cok)
    parcalar = t.split()
    bulunan = []
    for p in parcalar:
        kok = p.split("'")[0]
        if kok in YERLER and (("'" in p) or p == kok):
            bulunan.append(kok)
            continue
        eslesti = None
        for ek in sorted(_YER_EKLERI, key=len, reverse=True):
            if ek and p.endswith(ek) and p[: -len(ek)] in YERLER:
                eslesti = p[: -len(ek)]
                break
        if eslesti is None:
            return None
        bulunan.append(eslesti)
    if not bulunan or len(bulunan) > 2:
        return None
    return ", ".join(ad_bicimle(b) for b in bulunan)


# ---------------------------------------------------------------- para birimi
_PARA = [
    ("türk lirası", "TRY"), ("türk lira", "TRY"), ("lira", "TRY"), ("tl", "TRY"), ("try", "TRY"),
    ("abd doları", "USD"), ("amerikan doları", "USD"), ("amerika doları", "USD"), ("kanada doları", "CAD"),
    ("avustralya doları", "AUD"), ("singapur doları", "SGD"), ("hong kong doları", "HKD"),
    ("yeni zelanda doları", "NZD"), ("dolar", "USD"), ("usd", "USD"), ("euro", "EUR"), ("avro", "EUR"),
    ("eur", "EUR"), ("sterlin", "GBP"), ("ingiliz sterlini", "GBP"), ("pound", "GBP"), ("gbp", "GBP"),
    ("japon yeni", "JPY"), ("yen", "JPY"), ("yuan", "CNY"), ("çin yuanı", "CNY"), ("ruble", "RUB"),
    ("rus rublesi", "RUB"), ("isviçre frangı", "CHF"), ("frank", "CHF"), ("frang", "CHF"),
    ("hint rupisi", "INR"), ("rupi", "INR"), ("suudi riyali", "SAR"), ("riyal", "SAR"),
    ("kuveyt dinarı", "KWD"), ("dirhem", "AED"), ("won", "KRW"), ("kore wonu", "KRW"), ("zloti", "PLN"),
    ("kron", "SEK"), ("isveç kronu", "SEK"), ("norveç kronu", "NOK"), ("danimarka kronu", "DKK"),
    ("meksika pesosu", "MXN"), ("peso", "MXN"), ("real", "BRL"), ("brezilya reali", "BRL"), ("rand", "ZAR"),
    ("bitcoin", None), ("kripto", None),
]


def para_coz(metin: str) -> str | None:
    """Para birimi adını ISO koduna çevirir; ekleri tolere eder ('dolara', 'euronun', 'lirası'). Bilinmeyen None.
    Kripto paralar bilerek None: get_exchange_rate bunları desteklemiyor."""
    t = kucuk(metin).replace("'", "")
    t = re.sub(r"\s+", " ", t).strip()
    for ad, kod in sorted(_PARA, key=lambda x: len(x[0]), reverse=True):
        if t == ad or (t.startswith(ad) and len(t) - len(ad) <= 4 and " " not in t[len(ad):]):
            return kod
    return None


def para_cozulebilir_mi(metin: str) -> bool:
    return para_coz(metin) is not None


# ---------------------------------------------------------------- birleşik zaman
def hatirlatma_zamani(tarih_ifadesi: str | None, saat_ifadesi: str | None, simdi: datetime):
    """Hatırlatma için hedef an. Dönüş: (hedef datetime, 'saniye' | 'saat') ya da None.
    Göreli süre ('üç saat sonra') -> saniye; belirli saat -> saat (24 saat içindeyse) ya da saniye (daha ileriyse)."""
    if saat_ifadesi and not tarih_ifadesi:
        sn = sure_coz(saat_ifadesi)
        if sn and re.search(r"sonra|içinde|içerisinde|zarfında|boyunca|saat$|dakika$|^(yarım|çeyrek) saat", kucuk(saat_ifadesi)):
            return simdi + timedelta(seconds=sn), "saniye"
    if tarih_ifadesi and not saat_ifadesi:
        return None  # 'yarın hatırlat': saat yok, sorulmalı
    ofset = 0
    if tarih_ifadesi:
        sn = sure_coz(tarih_ifadesi) if re.search(r"sonra", kucuk(tarih_ifadesi)) else None
        if sn and "aynı saat" in kucuk((saat_ifadesi or "") + tarih_ifadesi):
            return simdi + timedelta(seconds=sn), "saniye"
        ofset = gun_ofseti(tarih_ifadesi, simdi)
        if ofset is None or isinstance(ofset, tuple):
            return None
    s = saat_coz(saat_ifadesi) if saat_ifadesi else None
    if s is None:
        return None
    saat, dakika, durum = s
    # Başka bir gün için "saat 10'da" sabah demektir; bugünün saatine göre seçmek yarının 22:00'sine kuruyordu.
    if durum == "belirsiz" and not (ofset >= 1 and 7 <= saat <= 11):
        secim = belirsiz_saati_sec(saat, dakika, simdi)
        if secim is None:
            return None
        saat, dakika = secim
    hedef = (simdi + timedelta(days=ofset)).replace(hour=saat, minute=dakika, second=0, microsecond=0)
    if hedef <= simdi:
        if tarih_ifadesi:
            return None  # 'bugün sabah 7' ama saat geçmiş: kullanıcıya sorulmalı
        hedef += timedelta(days=1)
    if hedef - simdi <= timedelta(hours=24) and (not tarih_ifadesi or ofset <= 1):
        return hedef, "saat"
    return hedef, "saniye"
