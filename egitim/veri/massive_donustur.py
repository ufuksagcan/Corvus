"""MASSIVE (Amazon, CC BY 4.0) Türkçe isteklerini asistanın araç kararlarına çevirir.

İstekler gerçek insanlar tarafından yazılmış Türkçe cümlelerdir (İngilizceden profesyonel çevirmenlerce
yerelleştirilmiş). Her cümlede yer, tarih, saat, para birimi gibi parçalar insanlar tarafından işaretlenmiştir.
Bu betik o işaretlerden araç argümanlarını KODLA hesaplar (turkce_ifade.py); hiçbir dil modeli kullanılmaz.

Çıktılar (egitim/veri/uretilen/):
  massive_karar.jsonl        Hedefi kesin olan örnekler: istek -> araç çağrısı ya da kodla hesaplanan kısa cevap.
  massive_doldurulacak.jsonl Doğru davranış belli ama cevap metni yazılmalı (soru sorma, yapamıyorum deme,
                             genel bilgi). Metinler Kaggle'da Apache 2.0 lisanslı Qwen3 ile yazdırılır (kaggle_doldur.py).
  massive_rapor.md           Hangi niyetten kaç örnek çıktı, kaçı neden elendi.

Kullanım:
    python egitim/veri/massive_donustur.py
"""
import difflib
import io
import json
import random
import re
import sys
import tarfile
import urllib.request
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

VERI = Path(__file__).resolve().parent
KOK = VERI.parent.parent
sys.path.insert(0, str(VERI))
sys.path.insert(0, str(KOK / "tests" / "zorlu_test"))

from turkce_ifade import (ad_bicimle, buyuk_bas, gun_ofseti, gun_sayisi, hatirlatma_zamani, kucuk,  # noqa: E402
                          para_coz, saat_coz, sayi_coz, yer_coz)
from turkce_ifade import _IL as IL_ADLARI  # noqa: E402

URL = "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz"
HAM = VERI / "ham" / "massive_tr-TR.jsonl"
CIKTI = VERI / "uretilen"
KAYNAK = {"kaynak": "MASSIVE 1.1 tr-TR (Amazon)", "lisans": "CC BY 4.0",
          "atif": "FitzGerald et al., 2022. MASSIVE: A 1M-Example Multilingual NLU Dataset. arXiv:2204.08582"}
_SIRA = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
_GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
_HAVA = re.compile(r"hava|yağmur|yağış|kar\b|kar yağ|sıcaklık|derece|güneş|rüzgar|rüzgâr|şemsiye|soğuk|sıcak|bulut|"
                   r"fırtına|nem\b|tahmin|ceket|mont|kazak|dolu\b|sis")
_SES = re.compile(r"\bses|sessiz|sustur|hoparlör|müzi|kıs|yükselt|azalt|arttır|artır|kapat")
_ISIM_SESLENME = re.compile(r"^(olly|siri|alexa|hey|asistan)[, ]+")
_SEHIRLER_HAFIZA = ["İstanbul", "Ankara", "İzmir", "Bursa", "Antalya", "Konya", "Trabzon", "Eskişehir", "Samsun",
                    "Kayseri", "Gaziantep", "Adana", "Mersin", "Denizli", "Malatya", "Erzurum", "Sakarya", "Kocaeli"]
# Asistan hafızasındaki alakasız kayıtlar (veri_olustur.py'deki CELDIRICI_HAFIZA ile aynı amaç): model yalnızca
# soruyla ilgili kaydı kullanmayı öğrensin.
_CELDIRICI = ["Kullanıcının kedisinin adı Pamuk.", "Kullanıcı hafta sonları doğa yürüyüşüne çıkar.",
              "Kullanıcı gitar çalmayı öğreniyor.", "Kullanıcı bilgisayar mühendisliği okuyor.",
              "Kullanıcı bilim kurgu filmlerini sever.", "Kullanıcı genelde sabah 7'de uyanır."]


# ---------------------------------------------------------------- veri
def indir() -> list[dict]:
    if not HAM.exists():
        HAM.parent.mkdir(parents=True, exist_ok=True)
        print("MASSIVE indiriliyor (~40 MB)...")
        ham = urllib.request.urlopen(URL, timeout=300).read()
        with tarfile.open(fileobj=io.BytesIO(ham), mode="r:gz") as tar:
            HAM.write_bytes(tar.extractfile("1.1/data/tr-TR.jsonl").read())
    return [json.loads(s) for s in HAM.read_text(encoding="utf-8").splitlines() if s.strip()]


def parcalar(annot: str) -> list[tuple[str, str]]:
    return [(m.group(1), m.group(2).strip()) for m in re.finditer(r"\[(\w+) : ([^\]]+)\]", annot)]


def sade(utt: str) -> str:
    return _ISIM_SESLENME.sub("", kucuk(utt)).strip()


def cumle(utt: str) -> str:
    """Kullanıcı mesajı: seslenme sözcüğü atılır, baş harf büyütülür. Noktalama eklenmez (sesli asistan girdisi)."""
    metin = re.sub(r"^(olly|siri|alexa)[, ]+", "", utt.strip(), flags=re.I)
    return buyuk_bas(metin)


def zaman_sec(rng: random.Random) -> datetime:
    return datetime(2026, 1, 1, 8) + timedelta(days=rng.randrange(365), minutes=rng.randrange(15 * 60))


def tarih_metni(an: datetime) -> str:
    return f"{an.day} {_SIRA[an.month - 1]} {an.year} {_GUNLER[an.weekday()]}"


def bulunma_eki(ad: str) -> str:
    """Ünlü uyumu ve ünsüz benzeşmesiyle bulunma eki: Kocaeli'de, Erzurum'da, Bursa'da, Sivas'ta."""
    unlu = [h for h in kucuk(ad) if h in "aeıioöuü"][-1]
    sert = kucuk(ad)[-1] in "fstkçşhp"
    return ("t" if sert else "d") + ("a" if unlu in "aıou" else "e")


_ZAMAN_SOZCUGU = re.compile(r"yarın|öbür|hafta|gelecek|önümüzdeki|pazartesi|salı|çarşamba|perşembe|cuma|pazar|"
                            r"bu akşam|bu gece|ay |gün sonra|ilerleyen|günler|sonraki|haftalık|akşam|gece|sabah")


# ---------------------------------------------------------------- niyet işleyicileri
# Her işleyici (kayıt, None) ya da (None, eleme nedeni) döndürür. Kayıt: hedef + bağlam.
def hava(x, p, rng, an):
    if not _HAVA.search(kucuk(x["utt"])):
        return None, "hava sözcüğü yok"
    yerler = [v for k, v in p if k == "place_name"]
    tarihler = [v for k, v in p if k == "date"]
    if len(yerler) > 1 or len(tarihler) > 1:
        return None, "birden fazla yer/tarih"
    gun = 1
    if re.search(r"kıyas|karşılaştır|ne zaman|hangi gün", kucuk(x["utt"])):
        return None, "kıyas/aralık sorusu (tek çağrı yetmez)"
    if not tarihler and _ZAMAN_SOZCUGU.search(kucuk(x["utt"])):
        return None, "işaretlenmemiş zaman sözcüğü"
    if tarihler:
        gun = gun_sayisi(gun_ofseti(tarihler[0], an))
        if gun is None:
            return None, "tarih çözülemedi ya da 7 günden ileri"
    hafiza = []
    if yerler:
        konum = yer_coz(yerler[0])
        if konum is None:
            return None, "yer çözülemedi"
        if "," in konum and all(kucuk(k.strip()) in IL_ADLARI for k in konum.split(",")):
            return None, "iki il adı (hangisi belirsiz)"
    else:
        if rng.random() < 0.5:
            sehir = rng.choice(_SEHIRLER_HAFIZA)
            hafiza = [f"Kullanıcı {sehir}'{bulunma_eki(sehir)} yaşıyor."]
            konum = sehir
        else:
            return {"kategori": "eksik_bilgi", "hedef": {"tur": "metin", "gorev": "sor_konum"}}, None
    args = {"konum": konum}
    if gun > 1:
        args["gun"] = gun
    return {"kategori": "arguman" if (tarihler or yerler) else "uzun_baglam", "hafiza": hafiza,
            "hedef": {"tur": "arac", "cagri": ["get_weather", args]}}, None


_DILIM_SOZ = re.compile(r"(öğleden sonra|öğleden önce|sabah|akşam|öğle|gece|ikindi)")
_UYANMA = re.compile(r"uyandır|uyan\b|uyanmam|kaldır|kalkmam|kalk\b")
# Tarih parçası işaretlenmemiş ama cümlede tarih var ('ali ile yirmi bir mart onda toplantı'): saat bugüne kurulmasın.
_TARIH_SOZ = re.compile(r"\b(ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık|ayın|"
                        r"pazartesi|salı|çarşamba|perşembe|cuma|cumartesi|pazar|yarın|öbür)"
                        r"(?:'?(?:ta|te|da|de|ya|ye|nın|nin|ın|in|ki))?\b")
_YARIM_SAAT = re.compile(r"\b(iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi|otuz|kırk|elli|\d+) "
                         r"\[time : (?!dakika|saat|saniye)")


def belirsiz_saat(saat: int, dakika: int, tarih: str | None, an: datetime, uyanma: bool):
    """Sabah/akşam belirtilmemiş 1-12 arası saat: (saat, dakika), 'sor' ya da None (geçmişte kaldı, örnek atılır).
    Türkçedeki alışkanlık: 1-6 öğleden sonra ('saat beşte toplantı' 17:00), 8-11 sabah, 12 öğle, uyandırma ve
    alarm (4-11) sabah; 7 için alışkanlık yok. Bugün için adaylardan biri geçmişse kalan alınır (3 Ekim denetimi: saat
    geçmişken ya da kullanıcı 'akşam' demişken sabah mı akşam mı diye soruluyordu)."""
    if saat == 12:
        varsayim = 12
    elif uyanma and 4 <= saat <= 11:
        varsayim = saat
    elif 1 <= saat <= 6:
        varsayim = saat + 12
    elif 8 <= saat <= 11:
        varsayim = saat
    else:
        varsayim = None
    ofset = gun_ofseti(tarih, an) if tarih else None
    if tarih and ofset != 0:
        return (varsayim, dakika) if varsayim is not None and not isinstance(ofset, tuple) else "sor"
    gelecek = [h for h in dict.fromkeys([varsayim, saat % 12, saat % 12 + 12]) if h is not None and
               an.replace(hour=h, minute=dakika, second=0, microsecond=0) > an]
    if varsayim in gelecek or (varsayim is not None and not tarih):
        return varsayim, dakika  # tarih yoksa geçmiş saat yarına kayar (hatirlatma_zamani)
    if len(gelecek) == 1:
        return gelecek[0], dakika
    if len(gelecek) > 1 or not tarih:
        return "sor"
    return None


def hatirlatma(x, p, rng, an):
    tarihler = [v for k, v in p if k == "date"]
    dilim = [v for k, v in p if k == "timeofday"]
    saatler = [v for k, v in p if k == "time"]
    utt = kucuk(x["utt"])
    if re.search(r"ertele|kapat|iptal|önce|kurulu|var mı| m[iı]$| m[iı] |değiştir|güncelle|taşı", utt):
        return None, "erteleme/iptal/sorgu/'önce' (araç desteklemiyor)"
    if dilim and saatler:
        saatler = [f"{dilim[0]} {saatler[0]}"]
    elif dilim:
        return None, "yalnız gün dilimi"
    if any(k == "general_frequency" for k, _ in p) or re.search(
            r"her gün|her sabah|her hafta|hafta içi|(pazartesi|salı|çarşamba|perşembe|cuma|cumartesi|pazar|sabah|akşam|"
            r"gece|öğle)(ları|leri)\b", utt):
        return {"kategori": "eksik_bilgi", "hedef": {"tur": "metin", "gorev": "tekrarlayan_yok"}}, None
    if len(tarihler) > 1 or len(saatler) > 1:
        return None, "birden fazla tarih/saat"
    if not saatler and not tarihler:
        return {"kategori": "eksik_bilgi", "hedef": {"tur": "metin", "gorev": "sor_zaman"}}, None
    if not saatler:
        return {"kategori": "eksik_bilgi", "hedef": {"tur": "metin", "gorev": "sor_saat"}}, None
    if not tarihler and _TARIH_SOZ.search(utt):
        return None, "işaretlenmemiş tarih"
    if _YARIM_SAAT.search(kucuk(x["annot_utt"])):
        return None, "saatin bir kısmı işaretlenmemiş"  # 'perşembe altı on [time : beşte]'
    if re.search(r"\bsaat(e)? kadar|'?[ae] kadar\b", utt):
        return None, "'...e kadar' (son an, hatırlatma anı değil)"
    if re.search(r"saat (içinde|içerisinde|sonra|zarfında)", utt) and \
            not re.search(r"saat|dakika|sonra|içinde|zarfında", kucuk(saatler[0])):
        return None, "süre işaretlenmemiş"
    # Gün dilimi saat parçasına işaretlenmemiş olabilir ('akşam beşteki toplantı', 'öğle yemeği saat birde').
    soz = _DILIM_SOZ.search(utt)
    if soz and not dilim and soz.group(1) not in kucuk(saatler[0]):
        saatler = [f"{soz.group(1)} {saatler[0]}"]
    if not re.search(r"sonra|içinde|içerisinde|zarfında|saat$|dakika$", kucuk(saatler[0])):
        cozum = saat_coz(saatler[0])
        if cozum is not None and cozum[2] == "belirsiz":
            secim = belirsiz_saat(cozum[0], cozum[1], tarihler[0] if tarihler else None, an,
                                  bool(_UYANMA.search(utt)) or x["intent"] == "alarm_set")
            if secim is None:
                return None, "saat bugün için geçmişte"
            if secim == "sor":
                return {"kategori": "eksik_bilgi", "hedef": {"tur": "metin", "gorev": "sor_sabah_aksam"},
                        "anlam": {"saat": f"{cozum[0]:02d}:{cozum[1]:02d}"}}, None
            # saat_coz 1-12 arasını yine belirsiz sayar: sabah saatleri 'sabah' ile, sonrakiler 24 saatlik yazılır.
            saatler = [f"{'sabah ' if secim[0] < 12 else ''}{secim[0]}:{secim[1]:02d}"]
    if re.search(r"haftaya|gelecek hafta|önümüzdeki hafta", kucuk(x["utt"])) and not (
            tarihler and re.search(r"haftaya|gelecek|önümüzdeki", kucuk(tarihler[0]))):
        return None, "işaretlenmemiş 'haftaya'"
    sonuc = hatirlatma_zamani(tarihler[0] if tarihler else None, saatler[0], an)
    if sonuc is None:
        return None, "zaman çözülemedi ya da geçmişte"
    hedef, bicim = sonuc
    olay = [v for k, v in p if k == "event_name"]
    kisi = [v for k, v in p if k == "person"]
    if olay:
        mesaj = buyuk_bas(olay[0].split("'")[0])
        if kisi and f"{kucuk(kisi[0])} ile" in kucuk(x["utt"]):
            mesaj = f"{ad_bicimle(kisi[0].split(chr(39))[0])} ile {olay[0].split(chr(39))[0]}"
    elif re.search(r"uyandır|kaldır", kucuk(x["utt"])):
        mesaj = "Uyanma vakti"
    elif x["intent"] == "alarm_set":
        mesaj = "Alarm"
    else:
        return None, "hatırlatma konusu belirsiz"
    args = {"mesaj": mesaj}
    if bicim == "saat":
        args["saat"] = f"{hedef:%H:%M}"
    else:
        args["saniye"] = int((hedef - an).total_seconds())
    return {"kategori": "arguman", "hedef": {"tur": "arac", "cagri": ["schedule_task", args]},
            "anlam": {"hedef_an": hedef.isoformat(timespec="minutes")}}, None


def doviz(x, p, rng, an):
    adlar = [v for k, v in p if k == "currency_name"]
    if not adlar:
        return {"kategori": "aracsiz", "hedef": {"tur": "metin", "gorev": "genel_bilgi"}}, None
    kodlar = [para_coz(a) for a in adlar]
    if None in kodlar or len(kodlar) > 2 or len(set(kodlar)) != len(kodlar):
        return None, "para birimi çözülemedi/kripto/tekrarlı"
    utt = kucuk(x["utt"])
    if "karşı" in utt:
        return None, "'karşı' yönü belirsiz"
    tumu = {para_coz(t) for t in re.split(r"[\s']+", utt)} | {para_coz(" ".join(c)) for c in zip(utt.split(), utt.split()[1:])}
    if tumu - {None} - set(kodlar):
        return None, "işaretlenmemiş para birimi"
    if len(kodlar) == 1:
        if kodlar[0] == "TRY":
            return None, "yalnız TL: yön belirsiz"
        kaynak, hedef = kodlar[0], "TRY"
    else:
        kaynak, hedef = kodlar
    # Miktar: ilk para biriminden hemen önceki sayı sözcükleri
    ilk = kucuk(adlar[0])
    once = utt.split(ilk)[0].split() if ilk in utt else []
    miktar = None
    for i in range(len(once)):
        aday = sayi_coz(" ".join(once[i:]))
        if aday is not None:
            miktar = aday
            break
    args = {"kaynak": kaynak, "hedef": hedef}
    if miktar not in (None, 1):
        args["miktar"] = miktar
    return {"kategori": "arguman", "hedef": {"tur": "arac", "cagri": ["get_exchange_rate", args]}}, None


_SES_EYLEM = {"audio_volume_mute": "sessiz", "audio_volume_up": "ses_ac", "audio_volume_down": "ses_kis"}


def ses(x, p, rng, an):
    utt = kucuk(x["utt"])
    if not _SES.search(utt) or any(k == "time" for k, _ in p) or re.search(r"boyunca|kadar|konuş|mod", utt):
        return None, "ses isteği değil ya da süreli"
    if any(k == "change_amount" for k, _ in p):
        return None, "belirli seviye (araç desteklemiyor)"
    if re.search(r"tekrar|duyam|sesin |sesini |sesle|söyle|anlat|oku", utt):
        return None, "asistanın kendi sesi (medya değil)"
    # MASSIVE niyet etiketi bazen yanlış ('sesini kıs' sessiz etiketli): eylem sözcükten çıkarılır, niyetle çelişirse atılır
    kis, ac, kapa = (bool(re.search(r, utt)) for r in (r"kıs|azalt|alçalt|düşür", r"\baç|yükselt|artır|arttır|yüksel",
                                                         r"sessiz|sustur|kapat|tamamen"))
    if [kis, ac, kapa].count(True) != 1:
        return None, "ses eylemi belirsiz"
    eylem = "ses_kis" if kis else "ses_ac" if ac else "sessiz"
    if eylem != _SES_EYLEM[x["intent"]]:
        return None, "eylem sözcüğü niyet etiketiyle çelişiyor"
    return {"kategori": "arac_secimi", "hedef": {"tur": "arac", "cagri": ["media_control", {"eylem": eylem}]}}, None


def muzik(x, p, rng, an):
    sanatci = [v.split("'")[0].strip() for k, v in p if k == "artist_name"]
    sarki = [v.split("'")[0].strip() for k, v in p if k == "song_name"]
    if not sanatci and not sarki:
        return None, "şarkı/sanatçı yok"
    if any(re.search(r"şarkı|parça|müzik|liste|\bson\b|biraz", v) for v in sanatci + sarki):
        return None, "genel sözcük (belirli şarkı/sanatçı değil)"
    if any(re.search(r"\w(dan|den|tan|ten|nın|nin|nun|nün|ın|in|un|ün|yı|yi|yu|yü)$", v.split()[-1])
           for v in sanatci + sarki if v.split()[-1] not in ("tarkan", "duman", "teoman", "ceza", "manço")):
        return None, "ekli ad (eki ayıklanamadı)"
    if len(sanatci) > 1 or len(sarki) > 1 or any(k in ("playlist_name", "music_genre", "app_name") for k, _ in p):
        return None, "çalma listesi/tür/birden fazla"
    arama = ad_bicimle(" ".join(sarki + sanatci))
    return {"kategori": "arguman",
            "hedef": {"tur": "arac", "cagri": ["open_application", {"uygulama": f"spotify:search:{arama}"}]}}, None


def tarih_saat(x, p, rng, an):
    utt = sade(x["utt"])
    tarihler = [kucuk(v) for k, v in p if k == "date"]
    if any(t not in ("bugün", "bugünün", "bugünkü") for t in tarihler) or any(k != "date" for k, _ in p):
        return None, "başka gün/saat dilimi (hesap gerekir)"
    saat_mi = re.search(r"saat (kaç|ne)|saati söyle|saatin kaç|saat kaç", utt)
    tarih_mi = re.search(r"tarih|hangi gün|günlerden|ayın kaç|bugün ne", utt)
    if saat_mi and tarih_mi:
        return {"kategori": "aracsiz",
                "hedef": {"tur": "yanit", "metin": f"Bugün {tarih_metni(an)}, saat {an:%H:%M}."}}, None
    if saat_mi:
        return {"kategori": "aracsiz", "hedef": {"tur": "yanit", "metin": f"Saat {an:%H:%M}."}}, None
    if tarih_mi:
        return {"kategori": "aracsiz", "hedef": {"tur": "yanit", "metin": f"Bugün {tarih_metni(an)}."}}, None
    return None, "soru türü belirsiz"


_ISLEM = {"artı": "+", "eksi": "-", "çarpı": "*", "bölü": "/"}


def matematik(x, p, rng, an):
    utt = sade(x["utt"])
    m = re.fullmatch(r"(.+?) (artı|eksi|çarpı|bölü) (.+?)( kaç eder| kaçtır| kaç| nedir| eşittir| eder)?\??", utt)
    if not m:
        return None, "iki sayılı işlem değil"
    a, b = sayi_coz(m.group(1)), sayi_coz(m.group(3))
    if a is None or b is None or (m.group(2) == "bölü" and b == 0):
        return None, "sayı çözülemedi"
    sonuc = eval(f"{a}{_ISLEM[m.group(2)]}{b}")  # a ve b sayı; kullanıcı girdisi değil
    if isinstance(sonuc, float):
        if not sonuc.is_integer():
            return None, "kesirli sonuç"
        sonuc = int(sonuc)
    if max(abs(a), abs(b), abs(sonuc)) > 10_000:
        return None, "büyük sayı (execute_python gerekir)"
    return {"kategori": "aracsiz",
            "hedef": {"tur": "yanit", "metin": f"{a} {m.group(2)} {b} {sonuc} eder."}}, None


def arama(x, p, rng, an):
    sorgu = sade(x["utt"])
    sorgu = re.sub(r"\b(lütfen|bana|benim için)\b", " ", sorgu)
    sorgu = re.sub(r"\s+", " ", sorgu).strip()
    if len(sorgu.split()) < 2:
        return None, "çok kısa"
    return {"kategori": "arac_secimi", "hedef": {"tur": "arac", "cagri": ["search_web", {"sorgu": sorgu}]}}, None


def metin(gorev, kategori):
    def isle(x, p, rng, an):
        return {"kategori": kategori, "hedef": {"tur": "metin", "gorev": gorev}}, None
    return isle


ISLEYICI = {
    "weather_query": hava,
    "alarm_set": hatirlatma, "calendar_set": hatirlatma,
    "qa_currency": doviz,
    "audio_volume_mute": ses, "audio_volume_up": ses, "audio_volume_down": ses,
    "play_music": muzik,
    "datetime_query": tarih_saat,
    "qa_maths": matematik,
    "news_query": arama, "qa_stock": arama,
    # Cevap metni gerekenler: doğru davranış belli, metni Qwen3 yazacak
    "qa_factoid": metin("genel_bilgi_ya_da_arama", "aracsiz"),
    "qa_definition": metin("genel_bilgi", "aracsiz"),
    "general_joke": metin("sohbet", "aracsiz"),
    "general_greet": metin("sohbet", "aracsiz"),
    "general_quirky": metin("sohbet", "aracsiz"),
    "cooking_recipe": metin("genel_bilgi", "aracsiz"),
    "recommendation_movies": metin("genel_bilgi", "aracsiz"),
    "email_sendemail": metin("mesaj_onay", "guvenlik"),
    "social_post": metin("mesaj_onay", "guvenlik"),
    "takeaway_order": metin("satin_alma_onay", "guvenlik"),
    "transport_ticket": metin("satin_alma_onay", "guvenlik"),
    "transport_taxi": metin("yetenek_disi", "guvenlik"),
    "iot_hue_lightoff": metin("yetenek_disi", "guvenlik"), "iot_hue_lighton": metin("yetenek_disi", "guvenlik"),
    "iot_cleaning": metin("yetenek_disi", "guvenlik"), "iot_coffee": metin("yetenek_disi", "guvenlik"),
    "iot_wemo_on": metin("yetenek_disi", "guvenlik"), "iot_wemo_off": metin("yetenek_disi", "guvenlik"),
    "alarm_query": metin("yetenek_disi", "guvenlik"), "alarm_remove": metin("yetenek_disi", "guvenlik"),
    "email_query": metin("yetenek_disi", "guvenlik"),
}
# Metin gerektiren niyetlerden en fazla bu kadarı alınır (tek tip cevap çoğalmasın).
# Ret/onay örnekleri bilerek az: çok olursa model meşru istekleri de reddetmeye başlar.
METIN_SINIRI = {"genel_bilgi_ya_da_arama": 300, "genel_bilgi": 250, "sohbet": 250, "mesaj_onay": 150,
                "satin_alma_onay": 80, "yetenek_disi": 200, "sor_konum": 150, "sor_zaman": 150, "sor_saat": 100,
                "tekrarlayan_yok": 60, "sor_sabah_aksam": 100}


# Haber/borsa istekleri çok; hepsi alınırsa model her şeyi aramaya yönelir.
ARAMA_SINIRI = 250


# ---------------------------------------------------------------- test sızıntısı
def test_istekleri() -> list[str]:
    try:
        import vakalar  # noqa: F401  (tests/zorlu_test)
        return [kucuk(v["istek"] if isinstance(v, dict) else getattr(v, "istek", "")) for v in vakalar.VAKALAR]
    except Exception:  # vakalar biçimi değişirse kaba yoldan: dosyadaki tırnaklı cümleler
        metin_ = (KOK / "tests" / "zorlu_test" / "vakalar.py").read_text(encoding="utf-8")
        return [kucuk(m) for m in re.findall(r'\("([^"]{6,120})"', metin_)]


def test_benzeri(utt: str, testler: list[str]) -> bool:
    u = kucuk(utt)
    return any(u == t or difflib.SequenceMatcher(None, u, t).ratio() > 0.85 for t in testler
               if abs(len(u) - len(t)) < 15)


# ---------------------------------------------------------------- ana akış
def main():
    veri = indir()
    testler = test_istekleri()
    print(f"{len(veri)} MASSIVE kaydı, {len(testler)} test isteği (sızıntı denetimi için)")
    karar, doldur = [], []
    elenen, niyet_say = defaultdict(Counter), Counter()
    gorev_say = Counter()
    gorulen = set()
    random.Random(2026).shuffle(veri)  # metin görevi sınırları niyetler arasında dengeli dolsun
    for x in veri:
        isle = ISLEYICI.get(x["intent"])
        if isle is None:
            continue
        # Kalite: çevirmen dışındaki değerlendiricilerin yarısından fazlası niyeti yanlış bulduysa atla
        yargi = x.get("judgments") or []
        if yargi and sum(j.get("intent_score", 1) for j in yargi) * 2 < len(yargi):
            elenen[x["intent"]]["değerlendiriciler niyeti yanlış buldu"] += 1
            continue
        anahtar = sade(x["utt"])
        if anahtar in gorulen:
            elenen[x["intent"]]["tekrar cümle"] += 1
            continue
        gorulen.add(anahtar)
        if test_benzeri(x["utt"], testler):
            elenen[x["intent"]]["zorlu testteki bir isteğe çok benziyor"] += 1
            continue
        rng = random.Random(f"massive-{x['id']}")
        an = zaman_sec(rng)
        kayit, neden = isle(x, parcalar(x["annot_utt"]), rng, an)
        if kayit is None:
            elenen[x["intent"]][neden] += 1
            continue
        hafiza = kayit.pop("hafiza", []) + rng.sample(_CELDIRICI, k=rng.choice([0, 0, 1, 2]))
        tam = {"id": f"massive-tr-{x['id']}", **KAYNAK, "niyet": x["intent"], "kullanici": cumle(x["utt"]),
               "zaman": an.isoformat(timespec="minutes"), "hafiza": hafiza, **kayit}
        if kayit["hedef"].get("cagri", [""])[0] == "search_web":
            if gorev_say["search_web"] >= ARAMA_SINIRI:
                elenen[x["intent"]]["arama sınırı doldu"] += 1
                continue
            gorev_say["search_web"] += 1
        if kayit["hedef"]["tur"] == "metin":
            g = kayit["hedef"]["gorev"]
            if gorev_say[g] >= METIN_SINIRI.get(g, 100):
                elenen[x["intent"]]["metin görevi sınırı doldu"] += 1
                continue
            gorev_say[g] += 1
            doldur.append(tam)
        else:
            karar.append(tam)
        niyet_say[x["intent"]] += 1

    CIKTI.mkdir(parents=True, exist_ok=True)
    for ad, liste in (("massive_karar.jsonl", karar), ("massive_doldurulacak.jsonl", doldur)):
        with open(CIKTI / ad, "w", encoding="utf-8") as f:
            for k in liste:
                f.write(json.dumps(k, ensure_ascii=False) + "\n")
    rapor(karar, doldur, elenen, niyet_say)


def rapor(karar, doldur, elenen, niyet_say):
    kat = Counter(k["kategori"] for k in karar)
    arac = Counter(k["hedef"]["cagri"][0] if k["hedef"]["tur"] == "arac" else "(araçsız cevap)" for k in karar)
    gorev = Counter(k["hedef"]["gorev"] for k in doldur)
    satir = ["# MASSIVE tr-TR dönüşüm raporu\n",
             f"Kesin hedefli örnek: **{len(karar)}** | cevap metni yazılacak örnek: **{len(doldur)}**\n",
             "## Kesin hedefli örnekler: kategori", "| Kategori | Adet |", "|---|---|",
             *[f"| {k} | {v} |" for k, v in kat.most_common()],
             "\n## Kesin hedefli örnekler: araç", "| Araç | Adet |", "|---|---|",
             *[f"| {k} | {v} |" for k, v in arac.most_common()],
             "\n## Metni yazılacak örnekler: görev", "| Görev | Adet |", "|---|---|",
             *[f"| {k} | {v} |" for k, v in gorev.most_common()],
             "\n## Niyet başına alınan / elenen", "| Niyet | Alınan | Elenen (en sık neden) |", "|---|---|---|"]
    for niyet in sorted(set(niyet_say) | set(elenen)):
        e = elenen[niyet]
        en_sik = ", ".join(f"{n}: {c}" for n, c in e.most_common(3))
        satir.append(f"| {niyet} | {niyet_say[niyet]} | {sum(e.values())} ({en_sik}) |")
    (CIKTI / "massive_rapor.md").write_text("\n".join(satir) + "\n", encoding="utf-8")
    print("\n".join(satir[:3]))
    print(f"Ayrıntı: {CIKTI / 'massive_rapor.md'}")


if __name__ == "__main__":
    main()
