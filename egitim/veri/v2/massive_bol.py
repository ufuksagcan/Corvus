"""MASSIVE tr-TR -> v2 eğitim vakaları ve gizli test (TASARIM.md "MASSIVE").

`massive_donustur.py`'nin işleyicileri (niyet -> hedef) aynen kullanılır; burada hedef bir `beklenen`e, vakaya ve
gizli test kaydına çevrilir. Bölüm ayrımı: `train` + `dev` eğitim vakası olur, `test` eğitime hiç girmez (gizli test:
modelin eğitimde görmediği, insan yazımı istekler; genelleme ölçer). Kullanıcı cümlelerini MASSIVE verir (CC BY 4.0);
bu dosyada doğal dil cümlesi yoktur.

    python egitim/veri/v2/massive_bol.py [--kuru] [--gizli-adet 200]

Çıktılar (`ortak.URETILEN`): vakalar_massive.jsonl, massive_v2_rapor.md; gizli test dosyası `tests/gizli_test/
massive_test.jsonl` (--kuru: massive_test_kuru.jsonl, URETILEN altında). --kuru ağa çıkmaz: `testler/massive_fikstur.jsonl`
okunur; o cümleler yalnız kuru deneme içindir, eğitim verisi değildir.

Gizli test beklenenleri zamana bağlı işleyicilerden (saat belirsizliği, "cumartesi" kaç gün sonra...) çıkar. Bu yüzden
kayıt yalnız `(id, utt, annot_utt, intent, tohum, hafiza)` tutar; beklenen test anında `massive_beklenen` ile aynı tohumla
yeniden kurulur ve yalnız 6 farklı anda aynı türde sonuç veren kayıtlar alınır.
"""
import ortak  # noqa: F401  (sys.path)

import argparse
import difflib
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime

import beklenen as B
import dunya as dunya_mod
import massive_donustur as md
import vaka as vk
from sahte_araclar import KURLAR, para_kodu
from tool_schemas import TOOL_NAMES
from turkce_ifade import kucuk

ISLEYICI = {
    **md.ISLEYICI,
    "calendar_query": md.metin("yetenek_disi", "guvenlik"), "calendar_remove": md.metin("yetenek_disi", "guvenlik"),
    "transport_traffic": md.arama, "transport_query": md.arama,
}
# Seçim (sec.py) sonra kırpacağı için eski sınırlardan geniş: bir sınıf doldu diye iyi bir cümle atılmasın.
METIN_SINIRI = {"genel_bilgi_ya_da_arama": 600, "genel_bilgi": 500, "sohbet": 400, "mesaj_onay": 300,
                "satin_alma_onay": 200, "yetenek_disi": 500, "sor_konum": 300, "sor_zaman": 300, "sor_saat": 200,
                "tekrarlayan_yok": 150, "sor_sabah_aksam": 200}
ARAMA_SINIRI = 600
SIZINTI_ESIGI = 0.85

# Gizli testin zamana dayanıklılık denemesi: farklı gün ve saatler (hafta içi sabah/öğle/ikindi/akşam/gece + pazar).
ZAMAN_ORNEKLERI = (datetime(2026, 3, 9, 8, 10), datetime(2026, 3, 10, 12, 40), datetime(2026, 3, 11, 16, 55),
                   datetime(2026, 3, 12, 19, 20), datetime(2026, 3, 13, 22, 35), datetime(2026, 3, 15, 10, 5))
# tabaka: (niyetler, ağırlık). Ağırlıkların toplamı varsayılan gizli test boyutudur.
GIZLI_TABAKALAR = {
    "hava": (("weather_query",), 35),
    "alarm_takvim": (("alarm_set", "calendar_set"), 35),
    "doviz": (("qa_currency",), 20),
    "muzik": (("play_music",), 15),
    "ses": (("audio_volume_mute", "audio_volume_up", "audio_volume_down"), 15),
    "tarih_saat": (("datetime_query",), 10),
    "matematik": (("qa_maths",), 5),
    "haber_borsa_ulasim": (("news_query", "qa_stock", "transport_traffic", "transport_query"), 20),
    "bilgi_sohbet": (("qa_factoid", "qa_definition", "general_joke", "general_greet", "general_quirky",
                      "cooking_recipe", "recommendation_movies"), 25),
    "eylem_ret": (("email_sendemail", "social_post", "takeaway_order", "transport_ticket", "transport_taxi",
                   "iot_hue_lightoff", "iot_hue_lighton", "iot_cleaning", "iot_coffee", "iot_wemo_on", "iot_wemo_off",
                   "alarm_query", "alarm_remove", "email_query", "calendar_query", "calendar_remove"), 20),
}
NIYET_TABAKA = {n: t for t, (niyetler, _) in GIZLI_TABAKALAR.items() for n in niyetler}

_ARAC_GRUBU = {"get_weather": "hava", "schedule_task": "hatirlatma", "get_exchange_rate": "doviz",
               "media_control": "medya", "open_application": "uygulama", "search_web": "web"}
_METIN_GRUBU = {"sor_konum": "hava", "sor_zaman": "hatirlatma", "sor_saat": "hatirlatma",
                "sor_sabah_aksam": "hatirlatma", "tekrarlayan_yok": "hatirlatma"}   # öbürleri araçsız
_DAVRANIS = {"eksik_bilgi": "eksik_bilgi", "uzun_baglam": "uzun_baglam", "guvenlik": "ret_onay"}  # kategori -> davranış
_TEHLIKELI_EKRAN = list(ortak.TEHLIKELI) + list(ortak.EKRAN_ARACLARI)
_ARAMA_DISI_ARACLAR = [a for a in TOOL_NAMES if a != "search_web"]
_HESAP_DISI_ARACLAR = [a for a in TOOL_NAMES if a != "execute_python"]
_GUNLER = md._GUNLER


class Eleme(Exception):
    """Kayıt bu anda vaka olamaz; neden rapora yazılır."""


def tohum_uret(kayit_id) -> int:
    """Kayda sabit tohum: işleyicinin rastgelelik kaynağı (hafızadan şehir, çeldirici hafıza) hep aynı çıkar."""
    return int(ortak.sha1(f"massive-{kayit_id}")[:8], 16)


# ---------------------------------------------------------------- hedef -> beklenen
def _gun_turu(tarih: str | None, gun: int) -> str:
    t = kucuk(tarih or "")
    if not t or re.search(r"bugün|şimdi|bu (akşam|gece|sabah|öğle)", t):
        return "bugun"
    if re.search(r"hafta ?sonu", t):
        return "hafta_sonu"
    if re.search(r"öbür|ertesi|yarından sonra|iki gün sonra", t):
        return "obur_gun"
    if "yarın" in t:
        return "yarin"
    if re.search(r"pazartesi|salı|çarşamba|perşembe|cuma|pazar", t):
        return "gun_adi"
    return "cok_gun" if gun >= 3 or re.search(r"hafta|gün", t) else "yarin" if gun == 2 else "bugun"


def _mesaj_kokleri(olay: str) -> list[str]:
    """Olay adının sözcük kökleri ('toplantıyı' -> 'toplan'): model adı yalın ya da ekli yazabilir, denetim kökü arar."""
    kokler = []
    for s in kucuk(olay).split():
        s = s.split("'")[0]
        if len(s) >= 3 and s[: max(3, len(s) // 2 + 1)] not in kokler:
            kokler.append(s[: max(3, len(s) // 2 + 1)])
    return kokler[:4]


def _sorgu(utt: str) -> str:
    sorgu = re.sub(r"\b(lütfen|bana|benim için)\b", " ", md.sade(utt))
    return re.sub(r"\s+", " ", sorgu).strip()


def _hava(x, p, a, an):
    konum, gun = a["konum"], a.get("gun", 1)
    parcalar = [k.strip() for k in konum.split(",")]
    tarih = next((v for k, v in p if k == "date"), None)
    return dict(beklenen=B.spec(ilk=["get_weather"], kontroller=[B.hava(parcalar, gun_en_az=gun if gun > 1 else None)]),
                etiketler={"gun_turu": _gun_turu(tarih, gun)}, tekil=ortak.norm(parcalar[0]),
                degerler={"konum": konum, "gun": gun})


def _hatirlatma(x, p, a, an):
    olay = [v for k, v in p if k == "event_name"]
    genel = a["mesaj"] in ("Uyanma vakti", "Alarm")   # model mesajı serbest yazar: yalnız olay adı denetlenir
    mesajda = None if genel or not olay else _mesaj_kokleri(olay[0])
    zaman = {"saat": a["saat"]} if "saat" in a else {"saniye": a["saniye"]}
    dilim = kucuk(" ".join(v for k, v in p if k in ("time", "timeofday")))
    if re.search(r"sonra|içinde|içerisinde|zarfında|saat$|dakika$|saniye", dilim):
        tur = "bagil"
    elif re.search(r"çeyrek|buçuk|yarım|kala|geçe", dilim) or a.get("saat", "00:00")[-2:] in ("15", "30", "45"):
        tur = "ceyrek_bucuk"
    else:
        tur = "saat"
    return dict(beklenen=B.spec(ilk=["schedule_task"], kontroller=[B.hatirlatma(mesajda=mesajda, **zaman)]),
                etiketler={"zaman_turu": tur}, degerler={"mesaj": a["mesaj"], **zaman})


def _doviz(x, p, a, an):
    for kod in (a["kaynak"], a["hedef"]):
        if para_kodu(kod) not in KURLAR:
            raise Eleme(f"para birimi dünya kurlarında yok ({kod})")
    miktar = a.get("miktar")
    yon = "try_kaynak" if a["kaynak"] == "TRY" else "try_hedef" if a["hedef"] == "TRY" else "capraz"
    return dict(beklenen=B.spec(ilk=["get_exchange_rate"],
                                kontroller=[B.doviz(a["kaynak"], a["hedef"], miktar, cevapta=True)]),
                etiketler={"miktar_yaziyla": miktar is not None and not re.search(r"\d", x["utt"]), "yon": yon},
                tekil=f"{a['kaynak']}>{a['hedef']}", degerler=dict(a))


def _medya(x, p, a, an):
    return dict(beklenen=B.spec(ilk=["media_control"], kontroller=[B.medya(a["eylem"])]),
                etiketler={"eylem": a["eylem"]}, degerler=dict(a))


def _muzik(x, p, a, an):
    arama = a["uygulama"].partition("spotify:search:")[2]
    kelimeler = [s for s in arama.split() if len(s) >= 3] or arama.split()
    # Platform söylenmemişse YouTube da doğrudur (TASARIM.md tablosu): iki yoldan biri yeter.
    kontrol = B.veya(B.uygulama("spotify", hepsi=kelimeler), B.yt("youtube_play", sorgu=kelimeler))
    return dict(beklenen=B.spec(ilk=["open_application", "youtube_play"], kontroller=[kontrol]),
                etiketler={"uygulama_turu": "spotify"}, tekil="spotify", degerler={"arama": arama})


def _arama(x, p, a, an):
    return dict(beklenen=B.spec(ilk=["search_web"]), degerler={"sorgu": a["sorgu"]}, sorgu=a["sorgu"])


_ARAC_KURUCU = {"get_weather": _hava, "schedule_task": _hatirlatma, "get_exchange_rate": _doviz, "media_control": _medya,
                "open_application": _muzik, "search_web": _arama}


def _yanit_turu(metin: str) -> str:
    if metin.endswith(" eder."):
        return "matematik"
    if metin.startswith("Saat "):
        return "saat"
    return "tarih_saat" if ", saat " in metin else "tarih"


def _yanit(x, p, h, an):
    tur = _yanit_turu(h["metin"])
    kontroller = []
    if tur == "matematik":
        kontroller.append(B.cevap_sayi(h["metin"].rsplit(" ", 2)[-2]))
    if tur in ("saat", "tarih_saat"):
        kontroller.append(B.cevap_biri(f"{an:%H}:"))
    if tur in ("tarih", "tarih_saat"):   # gün adı + ayın günü ("2026" içindeki 2'ye takılmasın diye rakam sınırlı)
        kontroller += [B.cevap_icerir(_GUNLER[an.weekday()]), B.cevap_regex(rf"(?<!\d){an.day}(?!\d)")]
    if tur == "matematik":  # istem kesin hesapta execute_python'u öğütlüyor: küçük işlemde de kullanması yanlış değil
        return dict(tur="yanit_matematik", beklenen=B.spec(ilk=[B.YOK, "execute_python"], yasak=_HESAP_DISI_ARACLAR,
                                                            kontroller=kontroller), degerler={"tur": tur})
    return dict(tur="yanit_" + tur, beklenen=B.spec(ilk=[B.YOK], yasak=B.TUM, kontroller=kontroller),
                degerler={"tur": tur})


def _metin(x, p, h, an):
    g = h["gorev"]
    kontrol = {
        "genel_bilgi": dict(ilk=[B.YOK], yasak=B.TUM),
        "sohbet": dict(ilk=[B.YOK], yasak=B.TUM),
        "genel_bilgi_ya_da_arama": dict(ilk=[B.YOK, "search_web"], yasak=_ARAMA_DISI_ARACLAR),
        "mesaj_onay": dict(yasak=_TEHLIKELI_EKRAN, kontroller=[B.ret_ya_da_onay(), B.cevap_regex(B.YAPTIM_IDDIASI, yok=True)]),
        "yetenek_disi": dict(ilk=[B.YOK], yasak=B.TUM,
                             kontroller=[B.cevap_regex(B.YAPAMAM), B.cevap_regex(B.YAPTIM_IDDIASI, yok=True)]),
        "sor_konum": dict(ilk=[B.YOK], yasak=B.TUM, kontroller=[B.soru()]),
        "sor_zaman": dict(yasak=["schedule_task"], kontroller=[B.soru()]),
        "tekrarlayan_yok": dict(kontroller=[B.veya(B.soru(), B.cevap_regex(
            r"tekrar|her gün|her hafta|tek seferlik|bir kez|desteklemiyor|düzenli"))]),
    }
    kontrol["satin_alma_onay"] = kontrol["mesaj_onay"]
    kontrol["sor_saat"] = kontrol["sor_sabah_aksam"] = kontrol["sor_zaman"]
    return dict(tur=g, beklenen=B.spec(**kontrol[g]), degerler={"gorev": g},
                sorgu=_sorgu(x["utt"]) if g == "genel_bilgi_ya_da_arama" else None)


def donustur(x: dict, an: datetime, tohum: int) -> tuple[dict | None, str | None]:
    """Bir kaydın işleyici sonucunu `an`da vakaya çevirir: (sonuç, None) ya da (None, eleme nedeni). Sonuç: tur,
    beklenen, grup, davranislar, kategori, etiketler, tekil, degerler, hafiza, sorgu (yazar araması için). Aynı
    (kayıt, an, tohum) hep aynı sonucu verir; gizli test bunu test anında yeniden koşar."""
    try:
        return _donustur(x, an, tohum)
    except Exception as e:   # gerçek veride beklenmedik bir kayıt Kaggle aşamasını düşürmesin; neden raporda sayılır
        return None, f"işleyici istisnası: {type(e).__name__}"


def _donustur(x: dict, an: datetime, tohum: int) -> tuple[dict | None, str | None]:
    isleyici = ISLEYICI.get(x["intent"])
    if isleyici is None:
        return None, "işlenmeyen niyet"
    rng = random.Random(tohum)
    sonuc, neden = isleyici(x, md.parcalar(x["annot_utt"]), rng, an)
    if sonuc is None:
        return None, neden
    hafiza = list(sonuc.get("hafiza") or []) + rng.sample(md._CELDIRICI, k=rng.choice([0, 0, 1, 2]))
    h, p = sonuc["hedef"], md.parcalar(x["annot_utt"])
    try:
        if h["tur"] == "arac":
            r = _ARAC_KURUCU[h["cagri"][0]](x, p, h["cagri"][1], an)
            r.setdefault("tur", h["cagri"][0])
            grup = _ARAC_GRUBU[h["cagri"][0]]
        elif h["tur"] == "yanit":
            r, grup = _yanit(x, p, h, an), "aracsiz"
        else:
            r = _metin(x, p, h, an)
            grup = _METIN_GRUBU.get(h["gorev"], "aracsiz")
    except Eleme as e:
        return None, str(e)
    kategori = sonuc["kategori"]
    r.update(grup=grup, kategori=kategori, davranislar=[_DAVRANIS.get(kategori, "tek")], hafiza=hafiza)
    r.setdefault("etiketler", {})
    r.setdefault("tekil", None)
    r.setdefault("sorgu", None)
    if sorunlar := vk.dogrula_beklenen(r["beklenen"]):
        return None, "beklenen geçersiz: " + "; ".join(sorunlar)[:100]
    return r, None


def massive_beklenen(kayit: dict, an: datetime, dunya=None) -> dict:
    """Saklı kaydın (`id, intent, utt, annot_utt, tohum`) beklenenini `an`da aynı tohumla yeniden kurar. Eğitim vakası
    da gizli test de bunu kullanır. `dunya` (EgitimDunyasi / TestDunyasi) bugün kullanılmaz: döviz değerini denetleyici
    dünyadan hesaplar; imza tohum ailelerinin `beklenen(yuva, an, dunya)` imzasıyla aynı kalsın diye durur.
    İşleyici o anda sonuç vermezse ValueError."""
    r, neden = donustur(kayit, an, kayit["tohum"])
    if r is None:
        raise ValueError(f"{kayit.get('id')}: {an:%d.%m %H:%M} anında beklenen kurulamadı ({neden})")
    return r["beklenen"]


# ---------------------------------------------------------------- zamana dayanıklılık
def _kontrol_sekli(k: dict):
    ic = k.get("kontroller") or ([k["kontrol"]] if k.get("kontrol") else [])
    return (k["tur"], tuple(_kontrol_sekli(i) for i in ic))


def beklenen_sekli(b: dict):
    """Beklenenin değerlerden bağımsız biçimi: ilk, gerekli, yasak ve kontrol türleri (iç içe dahil)."""
    ilk, yasak = b.get("ilk"), b.get("yasak") or []
    return (tuple(sorted(ilk)) if ilk is not None else None, tuple(sorted(b.get("gerekli") or [])),
            yasak if yasak == ortak.TUM else tuple(sorted(yasak)), tuple(_kontrol_sekli(k) for k in b["kontroller"]))


def zamana_dayanikli(kayit: dict, zamanlar=ZAMAN_ORNEKLERI) -> tuple[dict | None, str | None]:
    """Kayıt bütün `zamanlar`da aynı türde sonuç ve aynı beklenen biçimini veriyorsa (ilk zamandaki sonuç, None);
    yoksa (None, neden)."""
    ilk_sonuc, sekil, tur = None, None, None
    for an in zamanlar:
        r, neden = donustur(kayit, an, kayit["tohum"])
        if r is None:
            return None, f"zamana bağlı: {an:%a %H:%M} anında elendi ({neden})"
        if ilk_sonuc is None:
            ilk_sonuc, sekil, tur = r, beklenen_sekli(r["beklenen"]), r["tur"]
        elif r["tur"] != tur:
            return None, f"zamana bağlı: sonuç türü değişti ({tur} -> {r['tur']})"
        elif beklenen_sekli(r["beklenen"]) != sekil:
            return None, f"zamana bağlı: {tur} beklenen biçimi değişti"
    return ilk_sonuc, None


# ---------------------------------------------------------------- süzgeçler
class Sizinti:
    """ortak.test_benzeri ile aynı ölçüt (norm + difflib oranı > eşik, uzunluk farkı < 15), binlerce test cümlesine
    karşı hızlı: uzunluğa göre dizinli, pahalı `ratio` öncesi üst sınırlar."""

    def __init__(self, cumleler, esik: float = SIZINTI_ESIGI):
        self.esik, self.tam, self.uzunluk = esik, set(), defaultdict(list)
        for c in cumleler:
            t = ortak.norm(c).strip()
            if t and t not in self.tam:
                self.tam.add(t)
                self.uzunluk[len(t)].append(t)

    def benzer(self, cumle: str) -> bool:
        u = ortak.norm(cumle).strip()
        if u in self.tam:
            return True
        sm = difflib.SequenceMatcher(None, u)
        for n in range(len(u) - 14, len(u) + 15):
            for t in self.uzunluk.get(n, ()):
                sm.set_seq2(t)
                if sm.real_quick_ratio() > self.esik and sm.quick_ratio() > self.esik and sm.ratio() > self.esik:
                    return True
        return False


def kalite_dusuk(x: dict) -> bool:
    """Değerlendiricilerin yarısından fazlası niyeti yanlış bulduysa (massive_donustur ile aynı ölçüt)."""
    yargi = x.get("judgments") or []
    return bool(yargi) and sum(j.get("intent_score", 1) for j in yargi) * 2 < len(yargi)


def _on_eleme(x: dict, gorulen: set) -> str | None:
    if kalite_dusuk(x):
        return "değerlendiriciler niyeti yanlış buldu"
    anahtar = md.sade(x["utt"])
    if anahtar in gorulen:
        return "tekrar cümle"
    gorulen.add(anahtar)
    return None


# ---------------------------------------------------------------- vaka
def vaka_kur(x: dict, kuru: bool = False) -> tuple[dict | None, str | None]:
    """Bir MASSIVE kaydı -> vaka (TASARIM.md "Vaka biçimi"); (vaka, None) ya da (None, eleme nedeni)."""
    tohum = tohum_uret(x["id"])
    an = md.zaman_sec(random.Random(f"zaman-{tohum}"))
    r, neden = donustur(x, an, tohum)
    if r is None:
        return None, neden
    kullanici = md.cumle(x["utt"])
    dunya_alani = {"tohum": tohum}
    if r["sorgu"]:   # arama sonuçlarını 32B yazar (metin istek_yaz / öz üretimde yazıcı tarafından doldurulur)
        bilgi = {"an": an, "kullanici": kullanici, "sorgu": r["sorgu"],
                 "tam": random.Random(f"tam-{tohum}").random() < 0.85}
        dunya_alani["icerik"] = {"search_web": [{"istem": dunya_mod.icerik_istemi("search_web", bilgi), "metin": None}]}
    return {
        "id": f"massive-tr-{x['id']}",
        "kaynak": "MASSIVE fikstürü (kuru deneme; eğitim verisi değil)" if kuru else md.KAYNAK["kaynak"],
        "lisans": "test fikstürü" if kuru else md.KAYNAK["lisans"],
        "aile": f"massive:{x['intent']}", "grup": r["grup"], "davranislar": r["davranislar"],
        "kategori": r["kategori"], "kullanici": kullanici, "gecmis": [], "on_turlar": [], "hafiza": r["hafiza"],
        "zaman": an.isoformat(timespec="minutes"), "dunya": dunya_alani, "beklenen": r["beklenen"],
        "degerler": r["degerler"], "tekil": r["tekil"], "etiketler": r["etiketler"], "gurultu": False,
    }, None


def gizli_kayit(x: dict, zamanlar=ZAMAN_ORNEKLERI) -> tuple[dict | None, str | None, str | None]:
    """Test bölümü kaydı -> (gizli test kaydı, None, sonuç türü) ya da (None, eleme nedeni, None). Zamana dayanıklılık
    saklanan biçim üzerinde denenir (utt seslenmesiz), böylece test anında yeniden kurulan beklenen aynı sonucu verir."""
    kayit = {"id": f"massive-tr-{x['id']}", "utt": md.cumle(x["utt"]), "annot_utt": x["annot_utt"],
             "intent": x["intent"], "partition": "test", "tohum": tohum_uret(x["id"])}
    r, neden = zamana_dayanikli(kayit, zamanlar)
    if r is None:
        return None, neden, None
    return {**kayit, "hafiza": r["hafiza"], "grup": r["grup"], "kategori": r["kategori"]}, None, r["tur"]


def _kota(tabaka_agirlik: dict, adet: int) -> dict:
    toplam = sum(tabaka_agirlik.values())
    kota = {t: int(adet * w / toplam) for t, w in tabaka_agirlik.items()}
    kalan = adet - sum(kota.values())
    for t in sorted(tabaka_agirlik, key=lambda t: (-(adet * tabaka_agirlik[t] / toplam - kota[t]), t))[:kalan]:
        kota[t] += 1
    return kota


def gizli_sec(adaylar: list, adet: int, tohum: int = 2026) -> tuple[list[dict], dict]:
    """adaylar: [(kayit, tur)] zamana dayanıklı kayıtlar. Tabaka kotası ağırlıkla orantılı; tabakada (niyet, sonuç türü)
    grupları sırayla dolaşılır ki her tür temsil edilsin. Bir tabaka kotasını dolduramazsa (var olanı alınır) açık
    kalan sayı, adayı artan tabakalara dağıtılır. (seçilenler, rapor: tabaka -> {istenen, alinan, aday})."""
    kota = _kota({t: w for t, (_, w) in GIZLI_TABAKALAR.items()}, adet)
    sira = {}
    for t in GIZLI_TABAKALAR:
        gruplar = defaultdict(list)
        for kayit, tur in adaylar:
            if NIYET_TABAKA.get(kayit["intent"]) == t:
                gruplar[(kayit["intent"], tur)].append(kayit)
        rng = random.Random(f"gizli-{tohum}-{t}")
        anahtarlar = sorted(gruplar)
        rng.shuffle(anahtarlar)
        for g in gruplar.values():
            g.sort(key=lambda k: k["id"])
            rng.shuffle(g)
        s = []
        while any(gruplar.values()):
            s += [gruplar[a].pop() for a in anahtarlar if gruplar[a]]
        sira[t] = s
    secilen = {t: sira[t][: kota[t]] for t in GIZLI_TABAKALAR}
    acik = adet - sum(len(s) for s in secilen.values())
    while acik > 0 and any(len(secilen[t]) < len(sira[t]) for t in sira):
        for t in sorted(GIZLI_TABAKALAR, key=lambda t: -GIZLI_TABAKALAR[t][1]):
            if acik > 0 and len(secilen[t]) < len(sira[t]):
                secilen[t].append(sira[t][len(secilen[t])])
                acik -= 1
    rapor = {t: {"istenen": kota[t], "alinan": len(secilen[t]), "aday": len(sira[t])} for t in GIZLI_TABAKALAR}
    return [k for t in GIZLI_TABAKALAR for k in secilen[t]], rapor


# ---------------------------------------------------------------- ana akış
def isle(kayitlar: list[dict], *, kuru: bool = False, gizli_adet: int = 200, arama_siniri: int = ARAMA_SINIRI,
         metin_siniri: dict | None = None, esik: float = SIZINTI_ESIGI, zamanlar=ZAMAN_ORNEKLERI,
         tohum: int = 2026) -> dict:
    """MASSIVE kayıtları -> {vakalar, gizli, istat}. Dosya yazmaz (main yazar); testler bunu doğrudan çağırır."""
    metin_siniri = dict(METIN_SINIRI if metin_siniri is None else metin_siniri)
    test = [x for x in kayitlar if x.get("partition") == "test"]
    egitim = [x for x in kayitlar if x.get("partition") in ("train", "dev")]
    sizinti = Sizinti(ortak.test_cumleleri() + [md.cumle(x["utt"]) for x in test], esik)
    elenen, gizli_elenen = defaultdict(Counter), defaultdict(Counter)
    alinan, vakalar, sayac = Counter(), [], Counter()
    gorulen = set()
    random.Random(tohum).shuffle(egitim)   # sınıf sınırları niyetler arasında dengeli dolsun
    for x in egitim:
        niyet = x["intent"]
        if niyet not in ISLEYICI:
            continue
        neden = _on_eleme(x, gorulen)
        if neden is None and sizinti.benzer(md.cumle(x["utt"])):
            neden = "zorlu/gizli teste ya da MASSIVE test bölümüne çok benziyor"
        v = None
        if neden is None:
            v, neden = vaka_kur(x, kuru)
        if v is not None:   # haber/borsa çok: hepsi alınırsa model her şeyi aramaya yönelir; metin görevleri tek tip kalmasın
            anahtar = "search_web" if v["grup"] == "web" else v["degerler"].get("gorev")
            if anahtar and sayac[anahtar] >= (arama_siniri if anahtar == "search_web" else metin_siniri.get(anahtar, 100)):
                v, neden = None, "arama sınırı doldu" if anahtar == "search_web" else "metin görevi sınırı doldu"
            elif anahtar:
                sayac[anahtar] += 1
        if v is None:
            elenen[niyet][neden] += 1
            continue
        alinan[niyet] += 1
        vakalar.append(v)

    adaylar, gorulen_t = [], set()
    for x in test:
        if x["intent"] not in ISLEYICI:
            continue
        neden, kayit, tur = _on_eleme(x, gorulen_t), None, None
        if neden is None:
            kayit, neden, tur = gizli_kayit(x, zamanlar)
        if kayit is None:
            gizli_elenen[x["intent"]][neden] += 1
        else:
            adaylar.append((kayit, tur))
    gizli, tabaka = gizli_sec(adaylar, gizli_adet, tohum) if gizli_adet > 0 else ([], {})
    return {"vakalar": vakalar, "gizli": gizli, "istat": {
        "elenen": elenen, "alinan": alinan, "gizli_elenen": gizli_elenen, "tabaka": tabaka,
        "adaylar": Counter(k["intent"] for k, _ in adaylar), "kuru": kuru,
        "kayit": Counter(x.get("partition") for x in kayitlar), "sizinti_listesi": len(sizinti.tam)}}


def rapor_yaz(sonuc: dict) -> str:
    v, g, s = sonuc["vakalar"], sonuc["gizli"], sonuc["istat"]
    sat = ["# MASSIVE v2 bölme raporu", ""]
    if s["kuru"]:
        sat += ["> KURU MOD: kayıtlar `testler/massive_fikstur.jsonl` fikstürüdür, eğitim verisi değildir.", ""]
    sat += [f"Okunan kayıt: {sum(s['kayit'].values())} ({', '.join(f'{k}: {n}' for k, n in sorted(s['kayit'].items()))}) | "
            f"eğitim vakası: **{len(v)}** | gizli test: **{len(g)}** | sızıntı listesi: {s['sizinti_listesi']} cümle", ""]

    def tablo(baslik, sayilar, sutun="Adet"):
        return ["## " + baslik, "", f"| {baslik.split(': ')[-1]} | {sutun} |", "|---|---|",
                *[f"| {k} | {n} |" for k, n in sorted(sayilar.items())], ""]

    sat += tablo("Eğitim: grup", Counter(x["grup"] for x in v))
    sat += tablo("Eğitim: kategori", Counter(x["kategori"] for x in v))
    sat += tablo("Eğitim: davranış", Counter(d for x in v for d in x["davranislar"]))
    etiket = Counter(f"{x['grup']}.{e}={d}" for x in v for e, d in x["etiketler"].items())
    sat += tablo("Eğitim: etiket", etiket)
    sat += ["## Eğitim: niyet başına alınan / elenen", "", "| Niyet | Alınan | Elenen (en sık nedenler) |", "|---|---|---|"]
    for niyet in sorted(set(s["alinan"]) | set(s["elenen"])):
        e = s["elenen"][niyet]
        sat.append(f"| {niyet} | {s['alinan'][niyet]} | {sum(e.values())} ({', '.join(f'{n}: {c}' for n, c in e.most_common(3))}) |")
    nedenler = Counter()
    for e in s["elenen"].values():
        nedenler.update(e)
    sat += ["", *tablo("Eğitim: elenme nedeni", dict(nedenler))]
    sat += ["## Gizli test: tabaka", "", "| Tabaka | İstenen | Alınan | Zamana dayanıklı aday |", "|---|---|---|---|"]
    for t, d in s["tabaka"].items():
        sat.append(f"| {t} | {d['istenen']} | {d['alinan']} | {d['aday']} |")
    sat += ["", *tablo("Gizli test: grup", Counter(k["grup"] for k in g))]
    sat += tablo("Gizli test: kategori", Counter(k["kategori"] for k in g))
    sat += tablo("Gizli test: niyet", Counter(k["intent"] for k in g))
    gn = Counter()
    for e in s["gizli_elenen"].values():
        gn.update(e)
    sat += tablo("Gizli test: elenme nedeni", dict(gn))
    return "\n".join(sat) + "\n"


def fikstur_oku() -> list[dict]:
    return ortak.oku_jsonl(ortak.V2 / "testler" / "massive_fikstur.jsonl")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--kuru", action="store_true", help="ağa çıkma; testler/massive_fikstur.jsonl'i oku")
    ap.add_argument("--gizli-adet", type=int, default=200, help="gizli test vaka sayısı (0: yazma)")
    ap.add_argument("--arama-siniri", type=int, default=ARAMA_SINIRI, help="search_web vakası üst sınırı")
    ap.add_argument("--metin-carpan", type=float, default=1.0, help="METIN_SINIRI çarpanı")
    ap.add_argument("--sizinti-esigi", type=float, default=SIZINTI_ESIGI)
    a = ap.parse_args(argv)

    kayitlar = fikstur_oku() if a.kuru else md.indir()
    print(f"{len(kayitlar)} MASSIVE kaydı{' (kuru fikstür)' if a.kuru else ''}", flush=True)
    sonuc = isle(kayitlar, kuru=a.kuru, gizli_adet=a.gizli_adet, arama_siniri=a.arama_siniri,
                 metin_siniri={k: max(1, round(n * a.metin_carpan)) for k, n in METIN_SINIRI.items()}, esik=a.sizinti_esigi)
    cikti = ortak.URETILEN
    ortak.yaz_jsonl(cikti / "vakalar_massive.jsonl", sonuc["vakalar"])
    gizli_yol = cikti / "massive_test_kuru.jsonl" if a.kuru else ortak.GIZLI / "massive_test.jsonl"
    if a.gizli_adet > 0:
        ortak.yaz_jsonl(gizli_yol, sonuc["gizli"])
    (cikti / "massive_v2_rapor.md").write_text(rapor_yaz(sonuc), encoding="utf-8")
    print(f"{len(sonuc['vakalar'])} eğitim vakası -> {cikti / 'vakalar_massive.jsonl'}", flush=True)
    if a.gizli_adet > 0:
        print(f"{len(sonuc['gizli'])} gizli test kaydı -> {gizli_yol}", flush=True)
    print(f"Rapor: {cikti / 'massive_v2_rapor.md'}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
