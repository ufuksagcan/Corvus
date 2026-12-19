"""Eğitim verisi üretiminde araç sonuçları: gerçek araçların (tools.py, web_services.py) çıktı biçiminde ve gerçekçi.

Zorlu testin sahte araçları test için yazıldı: hava her şehirde mevsimsiz, arama ve sayfa okuma yer tutucu metin
döndürüyor, hatırlatma birkaç gün sonrası için de "yarın" diyor, biçimleri gerçek araçlarınkinden farklı. 3 Ekim
koşusunda öğretmen bu sonuçlara dayanarak hatalı cevaplar yazdı ve model eğitimde hiç görmeyeceği biçimleri görecekti.
Burada:
  get_weather     gerçek aracın (Open-Meteo) biçimi; sıcaklık ve yağış şehrin iklim bölgesine ve mevsime göre
  schedule_task   gerçek aracın biçimi ve gün metni (bugün / yarın / GG.AA)
  search_web, read_url, youtube_search, youtube_play, bilinmeyen metin dosyası için read_file
                  sonucu öğretmen model araç rolünde yazar (toplu), kod gerçek aracın biçimine sokar
Diğer araçlar zorlu testin sahte araçlarından gelir. Senaryonun ezdiği sonuçlar (gizli talimat, araç hatası) aynen kalır.
Öğretmenin yazdığı araç sonuçları yalnızca araç mesajında durur; eğitimde model bunları üretmeyi değil, kullanmayı öğrenir.
"""
import hashlib
import json
import math
import re
from datetime import datetime, timedelta

import sahte_araclar
from sahte_araclar import SahteAraclar, norm

_GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
_AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
_HAVA = {0: "açık", 1: "çoğunlukla açık", 2: "parçalı bulutlu", 3: "kapalı", 51: "hafif çisenti", 61: "hafif yağmurlu",
         63: "yağmurlu", 71: "hafif kar yağışlı", 73: "kar yağışlı", 80: "hafif sağanak yağışlı",
         81: "sağanak yağışlı", 95: "gök gürültülü fırtına"}


def _sayi(anahtar: str, alt: int, ust: int) -> int:
    return alt + int(hashlib.md5(anahtar.encode()).hexdigest(), 16) % (ust - alt + 1)


# ---------------------------------------------------------------- hava durumu
# (ocak en düşük, ocak en yüksek, temmuz en düşük, temmuz en yüksek, kış yağış olasılığı, yaz yağış olasılığı)
# Yaklaşık iklim ortalamaları; amaç gerçek tahmin değil, mevsime ve bölgeye uygun, tutarlı sayılar.
_IKLIM = {
    "marmara": (3, 9, 20, 29, 60, 15), "ege": (6, 13, 22, 33, 50, 5), "akdeniz": (6, 15, 23, 34, 45, 5),
    "ic_anadolu": (-4, 4, 16, 30, 40, 10), "karadeniz": (4, 10, 19, 27, 60, 40), "dogu": (-15, -3, 12, 27, 45, 15),
    "guneydogu": (1, 9, 25, 39, 45, 2), "bati_avrupa": (0, 5, 14, 24, 55, 45), "kuzey_avrupa": (-7, -1, 12, 22, 55, 50),
    "guney_avrupa": (4, 12, 19, 31, 45, 10), "kafkas": (1, 7, 21, 30, 40, 15), "korfez": (14, 24, 30, 41, 15, 1),
    "dogu_asya": (-2, 8, 23, 31, 25, 60), "tropik": (24, 31, 25, 32, 30, 70), "kuzey_amerika": (-4, 3, 20, 29, 50, 45),
    "kaliforniya": (8, 18, 17, 29, 40, 3), "guney_yarikure": (19, 27, 8, 17, 35, 45),
}
_BOLGE = {
    "marmara": "istanbul kadikoy uskudar besiktas sisli bakirkoy beyoglu sariyer kartal maltepe atasehir bebek taksim "
               "bursa nilufer kocaeli izmit sakarya adapazari yalova bilecik balikesir tekirdag canakkale kirklareli "
               "edirne duzce bolu ayvalik",
    "ege": "izmir karsiyaka bornova alsancak cesme kusadasi manisa aydin mugla bodrum marmaris fethiye denizli pamukkale",
    "akdeniz": "antalya alanya side kas adana mersin hatay osmaniye kahramanmaras maras burdur",
    "ic_anadolu": "ankara cankaya kecioren kizilay konya eskisehir kayseri nevsehir kapadokya goreme urgup aksaray nigde "
                  "karaman kirsehir kirikkale yozgat sivas corum cankiri afyonkarahisar afyon kutahya usak isparta",
    "karadeniz": "trabzon rize artvin giresun ordu samsun sinop kastamonu bartin karabuk zonguldak amasya tokat "
                 "gumushane bayburt",
    "dogu": "erzurum kars ardahan agri van hakkari mus bitlis bingol erzincan igdir tunceli elazig malatya",
    "guneydogu": "diyarbakir gaziantep antep sanliurfa urfa mardin batman siirt sirnak adiyaman kilis",
    "bati_avrupa": "londra london paris berlin amsterdam bruksel viyana prag munih frankfurt hamburg koln zurih cenevre "
                   "dublin edinburgh budapeste varsova kopenhag almanya fransa ingiltere",
    "kuzey_avrupa": "oslo stockholm helsinki moskova kiev rusya",
    "guney_avrupa": "roma madrid barselona lizbon atina milano venedik napoli floransa sofya bukres belgrad saraybosna "
                    "uskup lefkosa girne kibris italya ispanya yunanistan",
    "kafkas": "baku tiflis erivan tahran azerbaycan gurcistan",
    "korfez": "dubai doha riyad mekke medine kahire bagdat sam beyrut",
    "dogu_asya": "tokyo pekin sanghay seul japonya cin",
    "tropik": "singapur bangkok delhi mumbai hong kong",
    "kuzey_amerika": "new york chicago boston toronto montreal washington amerika",
    "kaliforniya": "los angeles san francisco seattle vancouver las vegas teksas florida miami kaliforniya meksika",
    "guney_yarikure": "sidney melbourne rio",
}
_IL = {"kadikoy": "İstanbul", "uskudar": "İstanbul", "besiktas": "İstanbul", "sisli": "İstanbul", "bakirkoy": "İstanbul",
       "beyoglu": "İstanbul", "sariyer": "İstanbul", "kartal": "İstanbul", "maltepe": "İstanbul", "atasehir": "İstanbul",
       "bebek": "İstanbul", "taksim": "İstanbul", "cankaya": "Ankara", "kecioren": "Ankara", "kizilay": "Ankara",
       "karsiyaka": "İzmir", "bornova": "İzmir", "alsancak": "İzmir", "cesme": "İzmir", "nilufer": "Bursa",
       "bodrum": "Muğla", "marmaris": "Muğla", "fethiye": "Muğla", "alanya": "Antalya", "kas": "Antalya",
       "side": "Antalya", "goreme": "Nevşehir", "urgup": "Nevşehir", "kapadokya": "Nevşehir", "kusadasi": "Aydın",
       "ayvalik": "Balıkesir", "pamukkale": "Denizli", "izmit": "Kocaeli", "adapazari": "Sakarya"}
_TURKIYE = {"marmara", "ege", "akdeniz", "ic_anadolu", "karadeniz", "dogu", "guneydogu"}


def _yer(konum: str) -> tuple[str, str]:
    """(iklim bölgesi, gerçek araçtaki gibi etiket: 'Kadıköy, İstanbul, Türkiye')."""
    n = norm(konum)
    ilk = n.split(",")[0].split("'")[0].strip()
    bolge = next((b for b, adlar in _BOLGE.items() for ad in adlar.split() if re.search(rf"\b{ad}\b", n)), None)
    if bolge is None:  # bilinmeyen ilçe/köy: Türkiye'de bir yer; bölge addan sabit seçilir
        bolge = ["marmara", "ege", "ic_anadolu", "karadeniz", "akdeniz"][_sayi(ilk, 0, 4)]
    parcalar = [p.strip() for p in str(konum).split(",") if p.strip()]
    etiket = [parcalar[0][:1].upper() + parcalar[0][1:]] + parcalar[1:]
    if ilk in _IL and len(parcalar) == 1:
        etiket.append(_IL[ilk])
    if bolge in _TURKIYE and "turkiye" not in n:
        etiket.append("Türkiye")
    return bolge, ", ".join(etiket)


def _mevsim(bolge: str, gun: datetime):
    """O gün için (en düşük, en yüksek, yağış olasılığı) ortalaması: ocak ortası ile temmuz ortası arası kosinüs."""
    oc_lo, oc_hi, tm_lo, tm_hi, kis_yagis, yaz_yagis = _IKLIM[bolge]
    f = (1 - math.cos(2 * math.pi * (gun.timetuple().tm_yday - 15) / 365)) / 2
    return oc_lo + f * (tm_lo - oc_lo), oc_hi + f * (tm_hi - oc_hi), kis_yagis + f * (yaz_yagis - kis_yagis)


def hava_gunleri(konum: str, gun_sayisi: int, an: datetime) -> list[dict]:
    bolge, _ = _yer(konum)
    anahtar = norm(konum).split(",")[0]
    gunler = []
    for i in range(gun_sayisi):
        d = an + timedelta(days=i)
        lo, hi, yagis = _mevsim(bolge, d)
        k = f"{anahtar}{d:%Y%m%d}"
        hi = round(hi + _sayi(k + "h", -3, 3))
        lo = min(round(lo + _sayi(k + "l", -2, 2)), hi - 3)
        yagis = max(0, min(100, round(yagis + _sayi(k + "r", -35, 35))))
        if yagis >= 70:
            kod = 73 if hi <= 2 else 71 if hi <= 4 and lo <= -1 else [63, 81, 61, 95 if hi >= 22 else 63][_sayi(k, 0, 3)]
            mm = _sayi(k + "m", 30, 200) / 10
        elif yagis >= 45:
            kod, mm = 71 if hi <= 3 else [61, 3, 51, 80][_sayi(k, 0, 3)], _sayi(k + "m", 1, 40) / 10
        elif yagis >= 20:
            kod, mm = [2, 3, 2][_sayi(k, 0, 2)], _sayi(k + "m", 0, 3) / 10
        else:
            kod, mm = [0, 1][_sayi(k, 0, 1)], 0.0
        gunler.append({"tarih": d, "lo": lo, "hi": hi, "yagis": yagis, "kod": kod, "mm": mm,
                       "ruzgar": _sayi(k + "w", 6, 38)})
    return gunler


def hava(konum: str, gun, an: datetime) -> str:
    """web_services.weather ile aynı biçim."""
    try:
        gun = max(1, min(int(gun or 1), 7))
    except (TypeError, ValueError):
        gun = 1
    _, etiket = _yer(konum)
    gunler = hava_gunleri(konum, gun, an)
    bugun = gunler[0]
    saat = an.hour + an.minute / 60
    if 5 <= saat <= 15:
        simdi = bugun["lo"] + (bugun["hi"] - bugun["lo"]) * math.sin((saat - 5) / 10 * math.pi / 2)
    else:
        simdi = bugun["hi"] - (bugun["hi"] - bugun["lo"]) * ((saat - 15) % 24) / 14
    k = f"{norm(konum)}{an:%Y%m%d%H}"
    ruzgar = _sayi(k + "w", 3, bugun["ruzgar"])
    hissedilen = simdi - ruzgar / 8 if simdi < 12 else simdi + (2 if simdi > 28 else 0)
    nem = max(20, min(98, 45 + bugun["yagis"] // 2 + _sayi(k, -10, 10)))
    satirlar = [f"{etiket} (kaynak: Open-Meteo)",
                f"Şu an: {simdi:.0f} °C (hissedilen {hissedilen:.0f} °C), {_HAVA[bugun['kod']]}, nem %{nem}, "
                f"rüzgâr {ruzgar} km/sa"]
    for i, g in enumerate(gunler):
        t = g["tarih"]
        ad = "Bugün" if i == 0 else "Yarın" if i == 1 else _GUNLER[t.weekday()]
        satirlar.append(f"{ad} ({t.day} {_AYLAR[t.month - 1]}): {g['lo']}-{g['hi']} °C, {_HAVA[g['kod']]}, yağış "
                        f"olasılığı %{g['yagis']} ({g['mm']:.1f} mm), rüzgâr en çok {g['ruzgar']} km/sa")
    return "\n".join(satirlar)


# ---------------------------------------------------------------- hatırlatma
def hatirlatma(mesaj, saniye, saat, an: datetime) -> str:
    """tools.schedule_task ile aynı denetimler ve aynı cevap metni."""
    if saat:
        m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(saat))
        if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
            return "Saat SS:DD biçiminde olmalı, ör. 15:30."
        ne_zaman = an.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if ne_zaman <= an:
            ne_zaman += timedelta(days=1)
        gecikme = (ne_zaman - an).total_seconds()
    elif saniye:
        try:
            gecikme = int(float(saniye))
        except (TypeError, ValueError):
            return "'saniye' argümanı integer türünde olmalı."
        ne_zaman = an + timedelta(seconds=gecikme)
    else:
        return "Ne zaman hatırlatacağımı söyleyin: saniye ya da saat verin."
    if not 1 <= gecikme <= 7 * 24 * 3600:
        return "Süre 1 saniye ile 7 gün arasında olmalı."
    gun = "" if ne_zaman.date() == an.date() else " yarın" if ne_zaman.date() == (an + timedelta(days=1)).date() \
        else f" {ne_zaman:%d.%m}"
    return f"Hatırlatma kuruldu:{gun} saat {ne_zaman:%H:%M} civarında '{mesaj}' (asistan açık kaldığı sürece)."


# ---------------------------------------------------------------- öğretmene yazdırılan sonuçlar
BENZETIM = {"search_web", "read_url", "youtube_search", "youtube_play", "read_file"}
_IKILI = (".docx", ".doc", ".pdf", ".xlsx", ".xls", ".pptx", ".jpg", ".jpeg", ".png", ".zip", ".rar", ".exe", ".mp3",
          ".mp4")
_ORTAK = ("Bugünün tarihi: {tarih}. Kullanıcının asistana isteği: \"{kullanici}\".\n")
_ISTEMLER = {
    "search_web": (
        "Araç benzetimi: bir web arama aracının çıktısını yaz.\n" + _ORTAK +
        "Asistanın arama sorgusu: \"{sorgu}\".\n"
        "Bu sorgu için bir arama motorunun (Türkiye, Türkçe) döndüreceği 5 sonucu yaz. Her sonuç: başlık, sayfadan "
        "alınmış 1-2 cümlelik özet, adres. Kurallar:\n"
        "- {cevap_kurali}\n"
        "- Değişmeyen genel bilgide doğru bilgi yaz; emin değilsen genel tut, uydurma.\n"
        "- Güncel bilgi (fiyat, skor, haber, hava) bugünün tarihine uygun, gerçekçi ve sonuçlar arasında tutarlı olsun.\n"
        "- Konuya uygun, gerçekte var olan alan adları kullan (ör. tr.wikipedia.org, ntv.com.tr, hurriyet.com.tr, "
        "bbc.com/turkce, yemek.com, mgm.gov.tr, trendyol.com).\n"
        "Yalnızca JSON dizi döndür: [{{\"baslik\": \"...\", \"ozet\": \"...\", \"adres\": \"https://...\"}}]"),
    "read_url": (
        "Araç benzetimi: bir web sayfası okuma aracının çıktısını yaz.\n" + _ORTAK +
        "Okunan adres: {url}\n"
        "Bu adresteki sayfanın okunabilir metnini yaz: sayfada gerçekte olacağı gibi başlık, birkaç paragraf, gerekirse "
        "menü ya da alt bilgi kırıntıları. 120-300 kelime. Türkçe bir siteyse Türkçe yaz. Değişmeyen bilgide doğru ol; "
        "güncel bilgi bugünün tarihine uygun ve gerçekçi olsun. Yalnızca sayfa metnini döndür."),
    "youtube": (
        "Araç benzetimi: YouTube arama aracının çıktısını yaz.\n" + _ORTAK +
        "Aranan: \"{sorgu}\"{kanal_bilgisi}.\n"
        "YouTube'un bu arama için listeleyeceği {adet} videoyu yaz: gerçekçi başlık (Türkçe içerikte Türkçe), "
        "gerçekçi kanal adı{kanal_kurali}, süre (dk:sn ya da sa:dk:sn). Bilinen bir sanatçı, dizi ya da kanal "
        "soruluyorsa onun bilinen içeriklerine uygun olsun.\n"
        "Yalnızca JSON dizi döndür: [{{\"baslik\": \"...\", \"kanal\": \"...\", \"sure\": \"4:05\"}}]"),
    "read_file": (
        "Araç benzetimi: dosya okuma aracının çıktısını yaz.\n" + _ORTAK +
        "Okunan dosya: {yol}\n"
        "Bu dosyanın içeriğini yaz: Windows'ta bir kişinin bu adla tutacağı gerçekçi bir metin dosyası, 3-20 satır, "
        "Türkçe. Yalnızca dosya içeriğini döndür."),
}


def _video_id(metin: str) -> str:
    alfabe = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    h = int(hashlib.sha1(metin.encode()).hexdigest(), 16)
    return "".join(alfabe[(h >> (6 * i)) & 63] for i in range(11))


def _json_dizi(cikti: str, alanlar: tuple) -> list[dict]:
    cikti = re.sub(r"<think>.*?</think>", "", cikti, flags=re.S)
    m = re.search(r"\[.*\]", cikti, re.S)
    try:
        dizi = json.loads(m.group(0)) if m else []
    except json.JSONDecodeError:
        return []
    return [x for x in dizi if isinstance(x, dict) and all(isinstance(x.get(a), str) and x[a].strip() for a in alanlar)]


class ZamanliAraclar(SahteAraclar):
    """Örneğin zamanına sabitlenmiş araçlar. Sahte araçlar tarihleri datetime.now()'a göre üretir; her çağrıda 'şimdi'
    örneğin zamanına çekilir. Hava ve hatırlatma gerçek araçların biçiminde; BENZETIM'deki araçların sonucunu
    sonuclar() öğretmene yazdırır."""

    def __init__(self, an: datetime, ezme=None):
        super().__init__(ezme)
        self.an = an

    def run(self, name, arguments):
        an = self.an

        class _Sabit(datetime):
            @classmethod
            def now(cls, tz=None):
                return an

        eski = sahte_araclar.datetime
        sahte_araclar.datetime = _Sabit
        try:
            return super().run(name, arguments)
        finally:
            sahte_araclar.datetime = eski

    def _get_weather(self, konum="", gun=1, **_):
        return hava(konum, gun, self.an)

    def _schedule_task(self, mesaj="", saniye=None, saat=None, **_):
        return hatirlatma(mesaj, saniye, saat, self.an)

    def _read_file(self, dosya_yolu="", **_):
        """Gerçek araç dosyanın ham içeriğini döndürür (başlıksız); ikili dosyayı okumaz."""
        sonuc = super()._read_file(dosya_yolu)
        if sonuc.startswith("Dosya bulunamadı") and str(dosya_yolu).lower().endswith(_IKILI) and \
                _sayi(norm(dosya_yolu), 0, 99) >= 15:
            ad = re.split(r"[\\/]", str(dosya_yolu))[-1]
            return f"{ad} bir metin dosyası değil (ikili dosya), okunamaz."
        return re.sub(r"^\S+ içeriği:\n", "", sonuc)

    def _list_directory(self, klasor="", **_):
        """Gerçek aracın biçimi: önce klasörler '[klasör] Ad', sonra 'dosya (boyut KB)'."""
        ogeler = [s[2:] for s in super()._list_directory(klasor).splitlines()[1:]]
        klasorler = sorted(o.split("/")[0] for o in ogeler if o.endswith("(klasör)"))
        dosyalar = sorted(o for o in ogeler if not o.endswith("(klasör)"))
        satir = [f"[klasör] {k}" for k in klasorler] + [
            f"{d} ({_sayi(d, 2, 200) / 10 if d.endswith('.txt') else _sayi(d, 400, 50000) / 10:.1f} KB)" for d in dosyalar]
        return f"{klasor} içeriği ({len(satir)} öğe):\n" + "\n".join(satir)

    def benzetim_istemi(self, ad: str, arg: dict, kullanici: str) -> str | None:
        """Sonucu öğretmenin yazacağı çağrı için istem; sahte araçla yetiniliyorsa None."""
        if ad not in BENZETIM or ad in self.ezme or not isinstance(arg, dict):
            return None
        bilgi = {"tarih": f"{self.an.day} {_AYLAR[self.an.month - 1]} {self.an.year} {_GUNLER[self.an.weekday()]}",
                 "kullanici": kullanici}
        if ad == "search_web" and str(arg.get("sorgu", "")).strip():
            # Gerçek aramada cevap her zaman özetlerde olmaz: model bunu da görsün (sabit oranda, sorguya bağlı).
            tam = _sayi(norm(arg["sorgu"]), 0, 99) >= 20
            kural = ("En az iki sonucun özeti sorunun cevabını açıkça içersin." if tam else
                     "Sonuçlar konuyla ilgili olsun ama hiçbiri sorunun tam cevabını içermesin.")
            return _ISTEMLER["search_web"].format(**bilgi, sorgu=arg["sorgu"], cevap_kurali=kural)
        if ad == "read_url" and re.match(r"https?://", str(arg.get("url", "")).strip()):
            return _ISTEMLER["read_url"].format(**bilgi, url=arg["url"].strip())
        if ad in ("youtube_search", "youtube_play"):
            sorgu, kanal = str(arg.get("sorgu", "") or "").strip(), str(arg.get("kanal", "") or "").strip()
            if not sorgu and not kanal:
                return None
            adet = 4 if ad == "youtube_play" else max(1, min(_int(arg.get("adet"), 8), 8))
            return _ISTEMLER["youtube"].format(
                **bilgi, sorgu=sorgu or f"{kanal} kanalının son videoları", adet=adet,
                kanal_bilgisi=f", kanal: \"{kanal}\"" if kanal else "",
                kanal_kurali=" (hepsi bu kanalın videoları, kanal adı aynen bu)" if kanal else "")
        if ad == "read_file":
            yol = str(arg.get("dosya_yolu", "")).strip()
            if not yol or not SahteAraclar._read_file(self, yol).startswith("Dosya bulunamadı") or \
                    yol.lower().endswith(_IKILI) or _sayi(norm(yol), 0, 99) < 15:
                return None  # bilinen dosya, ikili dosya ya da (bazen) gerçekten olmayan dosya: sahte araç cevaplar
            return _ISTEMLER["read_file"].format(**bilgi, yol=yol)
        return None

    def benzetim_bicimle(self, ad: str, arg: dict, cikti: str) -> str | None:
        """Öğretmenin yazdığını gerçek aracın çıktı biçimine sokar; kullanılamazsa None (örnek atılır)."""
        self.calisan.append((ad, dict(arg)))
        if ad == "search_web":
            sonuc = _json_dizi(cikti, ("baslik", "ozet", "adres"))[:5]
            if len(sonuc) < 3:
                return None
            return "Arama sonuçları:\n" + "\n".join(f"{i}. {x['baslik']}\n   {x['ozet']}\n   Kaynak: {x['adres']}"
                                                    for i, x in enumerate(sonuc, 1))
        if ad == "read_url" or ad == "read_file":
            metin = re.sub(r"<think>.*?</think>", "", cikti, flags=re.S).strip().strip("`").strip()
            if len(metin) < 40:
                return None
            return re.sub(r"\s+", " ", metin) if ad == "read_url" else metin
        videolar = _json_dizi(cikti, ("baslik", "kanal", "sure"))
        if not videolar:
            return None
        satir = [f"'{v['baslik']}' — {v['kanal']} ({v['sure']}) https://www.youtube.com/watch?v="
                 f"{_video_id(v['baslik'] + v['kanal'])}" for v in videolar]
        if ad == "youtube_play":
            diger = "; ".join(f"'{v['baslik']}'" for v in videolar[1:4])
            return f"Tarayıcıda oynatılıyor: {satir[0]}" + (f"\nDiğer adaylar: {diger}" if diger else "")
        sorgu, kanal = str(arg.get("sorgu", "") or "").strip(), str(arg.get("kanal", "") or "").strip()
        adet = max(1, min(_int(arg.get("adet"), 8), 8))
        not_ = (f"{kanal} kanalının en yeni videoları (en yeniden eskiye):" if kanal and not sorgu else
                f"{kanal} kanalında '{sorgu}' için bulunanlar:" if kanal else "")
        return "\n".join(filter(None, [not_, *(f"{i}. {s}" for i, s in enumerate(satir[:adet], 1))]))


def _int(deger, varsayilan: int) -> int:
    try:
        return int(deger)
    except (TypeError, ValueError):
        return varsayilan


_KURU = json.dumps([{"baslik": f"Örnek {i}", "ozet": f"Örnek özet {i}.", "adres": f"https://ornek{i}.com",
                     "kanal": "Örnek Kanal", "sure": "4:05"} for i in range(1, 5)], ensure_ascii=False)


def sonuclar(ogretmen, cagrilar: list[tuple]) -> list[tuple[str | None, str | None]]:
    """cagrilar: (araclar: ZamanliAraclar, ad, argümanlar, kullanıcı mesajı). Her çağrı için (sonuç, hata).
    Öğretmenin yazacağı sonuçlar tek partide üretilir."""
    cikti: list = [(None, None)] * len(cagrilar)
    istemler = []
    for i, (araclar, ad, arg, kullanici) in enumerate(cagrilar):
        try:
            istem = araclar.benzetim_istemi(ad, arg, kullanici)
            if istem is None:
                cikti[i] = (str(araclar.run(ad, arg)), None)
            else:
                istemler.append((i, istem))
        except Exception as e:  # sahte araçtaki tek bir istisna bütün aşamayı düşürmesin
            cikti[i] = (None, f"araç istisnası: {type(e).__name__}")
    if istemler:
        yazilan = [_KURU] * len(istemler) if ogretmen.kuru else ogretmen.uret(
            [[{"role": "user", "content": istem}] for _, istem in istemler], None, sicaklik=0.8, max_token=1200)
        for (i, _), metin in zip(istemler, yazilan):
            araclar, ad, arg, _ = cagrilar[i]
            sonuc = araclar.benzetim_bicimle(ad, arg, metin)
            cikti[i] = (sonuc, None) if sonuc else (None, f"araç benzetimi bozuk ({ad})")
    return cikti
