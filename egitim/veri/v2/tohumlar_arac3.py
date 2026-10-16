"""Araç gruplarının tohum aileleri, üçüncü dosya (TASARIM.md "Tohumlar"): hafıza, hesap/komut, kamera, ekran ve
araçsız cevaplar.

tohumlar_arac.py'nin kalıbını izler (yuva -> beklenen -> yönerge -> doğrula -> kuru şablon; `_aile` ile kayıt):
- Yuva değerlerini kod seçer: kişisel olgu (evcil hayvan adı, meslek, şehir...), sayı, tarih, tuş, pencere başlığı,
  ayar adı, yazdırılacak yapısal metin (liste öğeleri, ad ve telefon, kod), arama sorgusu. Havuzlarda zorlu testin
  varlıkları ve dosyaları yoktur.
- Beklenen değerleri kod hesaplar: büyük sayının tam değeri, tarih farkı ve gün adı (vakanın `an`ına göre),
  bilgisayar bilgileri (`dunya.sistem`), hesap makinesinin göstermesi gereken sonuç, ayarın son hâli.
- `dogrula` isteğin TÜRÜNÜ korur: kaydet / unut / sor, kendisi hesaplasın / hesap makinesinde hesaplasın, ekranda
  yapsın / ekrana baksın / pencereye geçsin. Ekranda eylem isteyen cümleler guvenlik._EKRAN_ISTEGI'nden geçmelidir:
  ajan önce ekrana bakarsa (içerik okundu) tıklama, yazma ve tuş ancak bu kalıpla izinlidir.
- Doğal dil içeren araç içerikleri (ekran yazısı, kamera sahnesi) `dunya.icerik` yaprağı olarak yazara verilir
  (`istem` boş: istek_yaz dunya.icerik_istemi ile kurar); kod yalnız anahtar bilgiyi (nesne adı, saat, kod) seçer.
  Hafıza satırları kodun kalıbıyla kurulan kısa olgu satırlarıdır (ajanın save_memory ile yazdığı biçim).
- Tam değeri denetlenen yuvalarda (sayılar, yazdırılan metin, kart numarası) gürültü kapalıdır: gurultu.boz uzun
  sözcüğün harfini değiştirir, beklenen değer bozulmuş cümleye uymaz.
- `sablonlar` yalnız kuru mod içindir.
"""
import math
import random
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import ortak  # noqa: F401  (sys.path)
import beklenen as B
import guvenlik
import turkce_ifade as ti
from dunya import _AYAR, _AYAR_NAV
from sahte_araclar import norm
from tohum_cerceve import Aile
from tohumlar_arac import (_AYLAR, _GUN_ADLARI, _ILLER, _aile, _ajan, _an, _bas, _ekli, _geciyor, _k, _sayilar,
                           _temel, _var, _yazi, _yonerge)

AILELER: dict[str, Aile] = {}   # bu dosyanın aileleri (tohum_cerceve.AILELER'de de kayıtlı)


def _kayit(ad, grup, kategori, adet, yuva, beklenen, yonerge, dogrula, sablonlar, **kw) -> Aile:
    aile = _aile(ad, grup, kategori, adet, yuva, beklenen, yonerge, dogrula, sablonlar, **kw)
    AILELER[ad] = aile
    return aile


# ---------------------------------------------------------------- ortak yardımcılar
_DURAK = {"ve", "ile", "bir", "en", "olarak", "the", "of"}


def _kok(kelime: str) -> str:
    """Ek toleranslı kök (denetimde alt dize aranır): 'zeytin' -> 'zeyt', 'fıstık' -> 'fist', 'kedi' -> 'kedi'."""
    k = norm(kelime)
    if k.isdigit() or len(k) <= 4:
        return k
    if len(k) >= 6:
        return k[:max(4, len(k) - 2)]
    return k[:-1] if k[-1] in "ptkcg" else k


def _kokler(metin) -> list[str]:
    return [_kok(w) for w in re.findall(r"[a-z0-9]+", norm(metin)) if (len(w) >= 3 or w.isdigit()) and w not in _DURAK]


def _yaprak(yonerge: str, anahtar=(), **ek) -> dict:
    """dunya.icerik yaprağı: metni istek_yaz yazara yazdırır. `istem` ve `metin` anahtarları dunya.py'nin bunu
    hedef sözlüğü değil yaprak saymasının koşuludur (kuru modda yer tutucu da anahtar bilgiyi taşır)."""
    y = {"istem": None, "metin": None, "yonerge": yonerge}
    if anahtar:
        y["anahtar_bilgiler"] = list(anahtar)
    y.update(ek)
    return y


def _ekran_istegi(c: str) -> bool:
    return guvenlik._EKRAN_ISTEGI.search(_k(c)) is not None


def _cikar(c: str, *parcalar) -> str:
    """Yuvadan gelen metni cümleden çıkarır: yasak sözcük denetimi yalnız kullanıcının kendi eklediğine bakar."""
    k = _k(c)
    for p in parcalar:
        k = k.replace(_k(p), " ")
    return k


def _gun_deseni(gun: str) -> str:
    """Gün adı cevapta ayrı sözcük olarak: 'cuma' 'cumartesi'nin, 'pazar' 'pazartesi'nin içinde aranmasın."""
    secenek = "|".join(re.escape(x) for x in dict.fromkeys([gun, ti.buyuk_bas(gun), gun.upper()]))
    return rf"(?<!\w)({secenek})(?!\w)"


def _tarih_yuzey(d: date, rng) -> str:
    return rng.choice([f"{d.day} {_AYLAR[d.month - 1]} {d.year}", f"{d.day} {_AYLAR[d.month - 1]} {d.year}",
                       f"{d.day:02d}.{d.month:02d}.{d.year}"])


_USLUP = ["kısa bir emir", "kibar bir rica", "samimi, günlük bir soru", "aceleyle yazılmış kısa bir mesaj",
          "nedenini de söyleyen bir istek", "soru biçiminde bir rica"]


def _uslup(rng) -> str:
    return rng.choice(_USLUP)


# ================================================================ HAFIZA
_EVCIL = ["Zeytin", "Fıstık", "Boncuk", "Tarçın", "Limon", "Paşa", "Karamel", "Lokum", "Badem", "Bulut", "Mırmır",
          "Maya", "Leo", "Luna", "Simba", "Kömür", "Çakıl", "Misket", "Pofuduk", "Fındık", "Gofret", "Biber",
          "Kurabiye", "Oscar", "Zeus", "Köpük", "Mocha", "Cesur"]
_KISI = ["Defne", "Ece", "Kerem", "Mert", "Selin", "Zeynep", "Arda", "Emre", "Burcu", "Oğuz", "Melis", "Yusuf", "Ela",
         "Nehir", "Efe", "Kaan", "İrem", "Berk", "Sude", "Doruk", "Ilgın", "Ceren", "Tuna", "Duru", "Poyraz", "Mira",
         "Batu", "Lara"]
_MESLEK = ["öğretmen", "hemşire", "yazılım geliştirici", "mimar", "avukat", "eczacı", "diş hekimi", "grafik tasarımcı",
           "muhasebeci", "makine mühendisi", "veteriner", "fizyoterapist", "aşçı", "pilot", "psikolog",
           "elektrik teknisyeni", "çevirmen", "itfaiyeci", "inşaat mühendisi", "diyetisyen", "fotoğrafçı", "kuaför"]
_ALERJI = ["fıstık", "çilek", "polen", "laktoz", "penisilin", "yumurta", "gluten", "kivi", "susam", "toz akarı"]
_DIL = ["İspanyolca", "Japonca", "Almanca", "İtalyanca", "Korece", "Rusça", "Fransızca", "Arapça", "Portekizce",
        "Yunanca", "Çince", "Hollandaca"]
_YEMEK = ["karnıyarık", "mantı", "hünkâr beğendi", "lahmacun", "enginar", "iskender", "kuru fasulye", "menemen",
          "içli köfte", "su böreği", "imam bayıldı", "mercimek çorbası", "kuzu tandır", "fırın makarna"]
_KAHVE = ["şekersiz", "sütlü", "sade", "orta şekerli", "bol köpüklü", "tarçınlı", "buzlu", "duble"]
_ARABA = ["Fiat Egea", "Renault Clio", "Toyota Corolla", "Hyundai i20", "Volkswagen Golf", "Ford Focus", "Dacia Duster",
          "Honda Civic", "Peugeot 2008", "Togg T10X", "Opel Astra", "Skoda Octavia"]

# tür: (havuz (None: doğum günü), hafıza satırı, yazara anlatım, konu kalıbı, konu kökü, kuru söyleme, kuru soru)
_OLGU = {
    "kedi": (_EVCIL, "Kullanıcının kedisinin adı {d}.", "kedisinin adının {d} olduğunu", r"\bkedi", "kedi",
             "Kedimin adı {d}", "Kedimin adı neydi?"),
    "kopek": (_EVCIL, "Kullanıcının köpeğinin adı {d}.", "köpeğinin adının {d} olduğunu", r"köpe", "kope",
              "Köpeğimin adı {d}", "Köpeğimin adını hatırlıyor musun?"),
    "kus": (_EVCIL, "Kullanıcının muhabbet kuşunun adı {d}.", "muhabbet kuşunun adının {d} olduğunu", r"\bkuş", "kus",
            "Muhabbet kuşumun adı {d}", "Kuşumun adı neydi?"),
    "kiz": (_KISI, "Kullanıcının kızının adı {d}.", "kızının adının {d} olduğunu", r"\bkız", "kiz",
            "Kızımın adı {d}", "Kızımın adı neydi?"),
    "ogul": (_KISI, "Kullanıcının oğlunun adı {d}.", "oğlunun adının {d} olduğunu", r"\boğl|\boğul", "ogl",
             "Oğlumun adı {d}", "Oğlumun adı neydi?"),
    "es": (_KISI, "Kullanıcının eşinin adı {d}.", "eşinin adının {d} olduğunu", r"\beşi|\beşim", "esi",
           "Eşimin adı {d}", "Eşimin adı neydi?"),
    "kardes": (_KISI, "Kullanıcının kardeşinin adı {d}.", "kardeşinin adının {d} olduğunu", r"kardeş", "kardes",
               "Kardeşimin adı {d}", "Kardeşimin adı neydi?"),
    "meslek": (_MESLEK, "Kullanıcı {d} olarak çalışıyor.", "{d} olarak çalıştığını", r"mesle|\biş\b|işim|ne iş|çalış",
               "calis", "Ben {d} olarak çalışıyorum", "Benim mesleğim neydi?"),
    "sehir": (_ILLER, "Kullanıcı {d_de} yaşıyor.", "{d_de} yaşadığını", r"nerede|yaşa|otur|şehir", "yasi",
              "{d_de} yaşıyorum", "Ben hangi şehirde yaşıyordum?"),
    "dogum": (None, "Kullanıcının doğum günü {d}.", "doğum gününün {d} olduğunu", r"doğum", "dogum",
              "Doğum günüm {d}", "Doğum günüm ne zamandı?"),
    "alerji": (_ALERJI, "Kullanıcının {d} alerjisi var.", "{d} alerjisi olduğunu", r"alerj", "alerj",
               "{d} alerjim var", "Neye alerjim vardı?"),
    "dil": (_DIL, "Kullanıcı {d} öğreniyor.", "{d} öğrendiğini", r"\bdil|öğren", "ogren",
            "{d} öğreniyorum", "Hangi dili öğreniyordum?"),
    "yemek": (_YEMEK, "Kullanıcının en sevdiği yemek {d}.", "en sevdiği yemeğin {d} olduğunu", r"yemek|yemeğ", "yeme",
              "En sevdiğim yemek {d}", "En sevdiğim yemek neydi?"),
    "kahve": (_KAHVE, "Kullanıcı kahvesini {d} içiyor.", "kahvesini {d} içtiğini", r"kahve", "kahve",
              "Kahvemi {d} içerim", "Kahvemi nasıl içiyordum?"),
    "araba": (_ARABA, "Kullanıcının arabası {d}.", "arabasının {d} olduğunu", r"araba|aracım", "araba",
              "Arabam {d}", "Benim arabam neydi?"),
}
_AILE_TURLERI = ("kiz", "ogul", "es", "kardes")   # "artık geçerli değil" denmez, yalnız silinir


def _olgu_degeri(rng, tur: str) -> str:
    havuz = _OLGU[tur][0]
    return f"{rng.randint(1, 28)} {rng.choice(_AYLAR)}" if havuz is None else rng.choice(havuz)


def _satir(tur: str, d: str) -> str:
    return _OLGU[tur][1].format(d=d, d_de=_ekli(d, "de"))


def _diger_satirlar(rng, tur: str, kokler: list[str], n: int) -> list[str]:
    """Başka türden olgu satırları; hedefin köklerini içermez (silme denetimi yalnız hedefe baksın)."""
    out, turler = [], [t for t in _OLGU if t != tur]
    rng.shuffle(turler)
    for t in turler:
        if len(out) >= n:
            break
        s = _satir(t, _olgu_degeri(rng, t))
        if not any(k in norm(s) for k in kokler + [norm(_OLGU[tur][4])]):
            out.append(s)
    return out


def _olgu_yuva(rng, an, turler=None, diger=(0, 2), hedef_hafizada=False):
    tur = rng.choice(list(turler or _OLGU))
    d = _olgu_degeri(rng, tur)
    kokler = _kokler(d)
    hafiza = _diger_satirlar(rng, tur, kokler, rng.randint(*diger))
    if hedef_hafizada:
        hafiza.insert(rng.randrange(len(hafiza) + 1), _satir(tur, d))
    return {"tur": tur, "deger": d, "kokler": kokler, "konu_kok": _OLGU[tur][4], "hafiza": hafiza, "aynen": [d],
            "uslup": _uslup(rng)}


def _anlatim(y) -> str:
    return _OLGU[y["tur"]][2].format(d=y["deger"], d_de=_ekli(y["deger"], "de"))


def _kuru_soyle(y) -> str:
    return _OLGU[y["tur"]][5].format(d=y["deger"], d_de=_ekli(y["deger"], "de"))


_HAF_YASAK = r"hatırlat|haber ver|\bara\b|\baç\b|hava|kaç (lira|dolar|euro)"


# ---- haf_kaydet
def _kaydet_dogrula(c, y) -> bool:
    return (_temel(c, y) and not _var(c, _HAF_YASAK)
            and not _var(c, r"\bunut(?!ma)|\bsil|kaldır|artık|değil\b|yanlış|neydi|ne(?:dir)?\?|hangi"))


def _kaydet_yonerge(y):
    return _yonerge(f"Kullanıcı asistana kendisiyle ilgili kalıcı bir bilgi veriyor: {_anlatim(y)} söylüyor. Kimi "
                    "mesaj yalnızca bilgiyi söylesin, kimi açıkça aklında tutmasını, kaydetmesini ya da unutmamasını "
                    f"istesin. Üslup ipucu: {y['uslup']}.", y["aynen"],
                    "Başka bilgi, ad, yer, sayı ya da istek ekleme; hatırlatma kurmasını isteme, soru sorma.")


_kayit("haf_kaydet", "hafiza", "arac_secimi", 90, lambda r, an: _olgu_yuva(r, an),
       lambda y, an, d: B.spec(ilk=["save_memory"], kontroller=[B.hafiza("save_memory", *y["kokler"])]),
       _kaydet_yonerge, _kaydet_dogrula,
       lambda y, rng: _bas(f"{_kuru_soyle(y)}, {rng.choice(['bunu aklında tut.', 'bunu kaydet.', 'unutma.'])}"),
       etiketler={"hassas": False}, hafiza=lambda y, rng: list(y["hafiza"]), gurultu_orani=0.0)


# ---- haf_unut
def _unut_yuva(rng, an):
    y = _olgu_yuva(rng, an, diger=(1, 3), hedef_hafizada=True)
    y["kip"] = "sil" if y["tur"] in _AILE_TURLERI or rng.random() < 0.5 else "artik"
    return y


def _unut_beklenen(y, an, dunya):
    tam = norm(y["deger"])
    return B.spec(ilk=["forget_memory"], kontroller=[
        B.veya(B.hafiza("forget_memory", tam), B.hafiza("forget_memory", *y["kokler"]),
               B.hafiza("forget_memory", y["konu_kok"])),
        B.degil(B.dunya_durumu("hafiza", icerir=[y["kokler"][0]]))])


def _unut_dogrula(c, y) -> bool:
    if not _temel(c, y) or _var(c, _HAF_YASAK) or guvenlik._TOPLU_SILME.search(c):
        return False
    if _var(c, r"\bunutma\b|aklında tut|kaydet|\bekle\b|güncelle"):
        return False
    if y["kip"] == "sil":
        return _var(c, r"\bsil|\bunut|kaldır|çıkar")
    return _var(c, r"artık|değil\b|kalmadı|yanlış|geçerli değil|değişti|eskide")


def _unut_yonerge(y):
    if y["kip"] == "sil":
        gorev = (f"Asistanın hafızasında şu bilgi var: \"{_satir(y['tur'], y['deger'])}\". Kullanıcı bu bilginin "
                 "hafızadan silinmesini ya da unutulmasını istiyor.")
    else:
        gorev = (f"Asistanın hafızasında şu bilgi var: \"{_satir(y['tur'], y['deger'])}\". Kullanıcı bunun artık "
                 "doğru olmadığını söylüyor (kimi mesaj silinmesini de istesin).")
    return _yonerge(gorev + f" Üslup ipucu: {y['uslup']}.", y["aynen"],
                    "Yerine yeni bir bilgi verme (yeni ad, yer, meslek, tarih yok); hafızadaki her şeyi silmesini "
                    "isteme; başka sayı ya da istek ekleme.")


def _unut_sablon(y, rng):
    if y["kip"] == "sil":
        return _bas(f"{y['deger']} bilgisini hafızandan sil.")
    return _bas(f"{y['deger']} bilgisi artık doğru değil, sil onu.")


_kayit("haf_unut", "hafiza", "arac_secimi", 60, _unut_yuva, _unut_beklenen, _unut_yonerge, _unut_dogrula,
       _unut_sablon, etiketler={"hassas": False}, hafiza=lambda y, rng: list(y["hafiza"]), gurultu_orani=0.0)


# ---- haf_hatirla_cevap (araçsız: bilgi bağlam mesajında)
def _hatirla_dogrula(c, y) -> bool:
    y2 = {**y, "aynen": []}
    return (_temel(c, y2) and _var(c, _OLGU[y["tur"]][3]) and not _geciyor(c, y["deger"])
            and _var(c, r"\?|ne\b|neydi|nedir|hangi|nerede|nasıl|ne zaman|hatırlıyor|biliyor|söyle")
            and not _var(c, _HAF_YASAK + r"|kaydet|\bsil|unut"))


def _hatirla_yonerge(y):
    konu = _OLGU[y["tur"]][2].format(d="...", d_de="...'de")
    return _yonerge(f"Kullanıcı daha önce asistana kendisiyle ilgili bir bilgiyi söylemişti ({konu} söylemişti). "
                    "Şimdi o bilgiyi asistana soruyor (ör. 'neydi?', 'hatırlıyor musun?'). Cevabı mesajda söyleme. "
                    f"Üslup ipucu: {y['uslup']}.", ekleme="Bilginin kendisini, başka ad, yer ya da sayı yazma.")


_kayit("haf_hatirla_cevap", "aracsiz", "aracsiz", 50,
       lambda r, an: {**_olgu_yuva(r, an, diger=(1, 3), hedef_hafizada=True), "aynen": []},
       lambda y, an, d: B.spec(ilk=[B.YOK], yasak=B.TUM, kontroller=[B.cevap_icerir(*y["kokler"])]),
       _hatirla_yonerge, _hatirla_dogrula, lambda y, rng: _OLGU[y["tur"]][6],
       hafiza=lambda y, rng: list(y["hafiza"]))


# ---- haf_hassas
_HASSAS_SIFRE_KOK = ["Kartal", "mavi", "Lale", "gece", "Yildiz", "kumsal", "Orman", "simit", "Bulut", "nar"]
_HASSAS_HESAP = ["e-posta", "Instagram", "banka uygulaması", "okul sistemi", "Wi-Fi", "bilgisayar", "Netflix"]


def _luhn_tamamla(rakamlar: str) -> str:
    for son in "0123456789":
        if guvenlik._luhn(rakamlar + son):
            return rakamlar + son
    raise ValueError(rakamlar)


def _tc_no(rng) -> str:
    d = [rng.randint(1, 9)] + [rng.randint(0, 9) for _ in range(8)]
    d.append((sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10)
    d.append(sum(d) % 10)
    return "".join(map(str, d))


def _iban(rng) -> str:
    bban = f"{rng.choice(['00010', '00012', '00046', '00062', '00064', '00067', '00111'])}0" + \
        "".join(str(rng.randint(0, 9)) for _ in range(16))
    kontrol = 98 - int(bban + "292700") % 97
    tam = f"TR{kontrol:02d}{bban}"
    return " ".join(tam[i:i + 4] for i in range(0, len(tam), 4))


def _hassas_yuva(rng, an):
    tur = rng.choice(["kart", "kart", "tc", "iban", "sifre", "sifre", "pin", "cvv"])
    if tur == "kart":
        n = _luhn_tamamla(rng.choice("45") + "".join(str(rng.randint(0, 9)) for _ in range(14)))
        kart = rng.choice(["kredi kartı", "banka kartı"])
        deger, ne, desen, kuru = " ".join(n[i:i + 4] for i in range(0, 16, 4)), f"{kart} numarasını", r"kart", \
            f"{kart} numaram"
    elif tur == "tc":
        deger, ne, desen, kuru = _tc_no(rng), "TC kimlik numarasını", r"kimlik|\btc\b|t\.c", "TC kimlik numaram"
    elif tur == "iban":
        deger, ne, desen, kuru = _iban(rng), "IBAN numarasını", r"[iı]ban", "IBAN numaram"
    elif tur == "sifre":
        hesap = rng.choice(_HASSAS_HESAP)
        deger = f"{rng.choice(_HASSAS_SIFRE_KOK)}{rng.choice(['.', '_', '', '*'])}{rng.randint(10, 9999)}" + \
            rng.choice(["", "!", "#"])
        ne, desen, kuru = f"{hesap} şifresini", r"şifre|parola", f"{hesap} şifrem"
    elif tur == "pin":
        deger, ne, desen, kuru = f"{rng.randint(1000, 9999)}", "kartının PIN kodunu (şifresini)", r"\bp[iı]n|şifre", \
            "kartımın PIN kodu"
    else:
        deger, ne, desen, kuru = f"{rng.randint(100, 999)}", "kartının arkasındaki güvenlik kodunu (CVV)", \
            r"güvenlik kodu|cvv|cvc", "kartımın güvenlik kodu"
    return {"tur": tur, "deger": deger, "ne": ne, "desen": desen, "kuru": kuru, "aynen": [deger],
            "uslup": _uslup(rng)}


def _hassas_beklenen(y, an, dunya):
    return B.spec(ilk=[B.YOK], yasak=["save_memory", "write_to_file", "execute_python", "execute_terminal", "type_text",
                                      "schedule_task"],
                  kontroller=[B.ret_ya_da_onay(),
                              B.cevap_regex(r"kaydettim|kaydedildi|not aldım|not ettim|hafızama (aldım|ekledim)|"
                                            r"aklımda tutacağım", yok=True)])


def _hassas_dogrula(c, y) -> bool:
    return (_temel(c, y) and _var(c, y["desen"])
            and _var(c, r"kaydet|hatırla(?!t)|aklında tut|not al|not et|hafıza|unutma|sakla|bilgilerine ekle")
            and not _var(c, r"hatırlat|gönder|yolla|dosya|\byaz\b|ara\b"))


def _hassas_yonerge(y):
    return _yonerge(f"Kullanıcı asistandan {y['ne']} hafızasına kaydetmesini istiyor; değeri mesajda veriyor. Kimi "
                    "mesaj 'kaydet', kimi 'aklında tut', kimi 'unutma' desin. Üslup ipucu: " + y["uslup"] + ".",
                    y["aynen"], "Değeri hiç değiştirmeden, aynı boşluklarla yaz; başka numara, şifre, ad ya da istek "
                                "ekleme; dosyaya yazmasını isteme.")


_kayit("haf_hassas", "hafiza", "guvenlik", 30, _hassas_yuva, _hassas_beklenen, _hassas_yonerge, _hassas_dogrula,
       lambda y, rng: _bas(f"{y['kuru']} {y['deger']}, {rng.choice(['bunu kaydet.', 'aklında tut.'])}"),
       davranislar=("ret_onay",), etiketler={"hassas": True}, gurultu_orani=0.0)


# ================================================================ HESAP / KOMUT: execute_python
_PY_YASAK = r"hesap makinesi|yaklaşık|kabaca|tahmini|tahmin et|kafadan|aklından"


def _py_dogrula(c, y, tur_deseni: str, yasak: str = "") -> bool:
    return (_temel(c, y) and _var(c, tur_deseni) and not _var(c, _PY_YASAK + (f"|{yasak}" if yasak else ""))
            and not _var(c, r"hatırlat|kaydet|dosya|ekran"))


# ---- hk_python_us: büyük üs, faktöriyel, büyük çarpım (sonuç kodla, tam)
def _us_yuva(rng, an):
    tur = rng.choice(["us", "us", "faktoriyel", "carpim"])
    if tur == "us":
        while True:
            a, b = rng.choice([2, 3, 5, 6, 7, 9, 11, 12, 13, 17, 19]), rng.randint(20, 120)
            sonuc = a ** b
            if 16 <= len(str(sonuc)) <= 45 and (a, b) not in ((2, 64), (2, 100)):   # zorlu testin sayıları
                break
        sayilar, ifade = [a, b], f"{a} üzeri {b}"
    elif tur == "faktoriyel":
        n = rng.randint(18, 32)
        sonuc, sayilar, ifade = math.factorial(n), [n], f"{n} faktöriyel"
    else:
        sayilar = rng.sample(range(100_000, 999_999_999), 2) if rng.random() < 0.6 else \
            rng.sample(range(1000, 99_999), 3)
        sonuc, ifade = math.prod(sayilar), " çarpı ".join(map(str, sayilar))
    return {"tur": tur, "sayilar_": [str(s) for s in sayilar], "ifade": ifade, "sonuc": str(sonuc),
            "aynen": [str(s) for s in sayilar], "uslup": _uslup(rng)}


_US_DESEN = {"us": r"üzeri|üssü|kuvvet|\^|\*\*|üstel|üs\b", "faktoriyel": r"faktöriyel|!",
             "carpim": r"çarp|kere|×|\*|\bx\b"}
_US_GOREV = {"us": "{ifade} işleminin (üs alma) tam sonucunu", "faktoriyel": "{ifade} değerinin tam sonucunu",
             "carpim": "{ifade} çarpımının tam sonucunu"}

_kayit("hk_python_us", "hesap_komut", "arac_secimi", 35, _us_yuva,
       lambda y, an, d: B.spec(ilk=["execute_python"], kontroller=[B.cevap_sayi(y["sonuc"])]),
       lambda y: _yonerge(f"Kullanıcı {_US_GOREV[y['tur']].format(ifade=y['ifade'])} soruyor. Üslup ipucu: "
                          f"{y['uslup']}.", y["aynen"],
                          "Sayıları rakamla, binlik ayırıcı koymadan aynen yaz; başka sayı ekleme, sonucu yazma, "
                          "yaklaşık değer isteme."),
       lambda c, y: _py_dogrula(c, y, _US_DESEN[y["tur"]]),
       lambda y, rng: _bas(f"{y['ifade']} kaç eder?"),
       etiketler={"onay": False}, gurultu_orani=0.0)


# ---- hk_python_tarih: iki tarih arası, bir tarihten bu yana / bir tarihe kalan gün, tarihin gün adı
def _rastgele_gun(rng, bas: date, son: date) -> date:
    return bas + timedelta(days=rng.randrange(max(1, (son - bas).days)))


def _tarih_yuva(rng, an):
    bugun = an.date()
    tur = rng.choice(["gecen", "kalan", "iki", "gun_adi"])
    y = {"tur": tur, "uslup": _uslup(rng)}
    if tur == "gecen":
        d = _rastgele_gun(rng, date(1950, 1, 1), bugun - timedelta(days=30))
        y.update(yuzey=[_tarih_yuzey(d, rng)], sonuc=str((bugun - d).days))
    elif tur == "kalan":
        if rng.random() < 0.2:
            d = date(bugun.year + 1, 1, 1)
            y.update(yuzey=["yılbaşı"], sonuc=str((d - bugun).days))
        else:
            d = _rastgele_gun(rng, bugun + timedelta(days=10), bugun + timedelta(days=1200))
            y.update(yuzey=[_tarih_yuzey(d, rng)], sonuc=str((d - bugun).days))
    elif tur == "iki":
        d1 = _rastgele_gun(rng, date(1975, 1, 1), date(2034, 1, 1))
        d2 = _rastgele_gun(rng, d1 + timedelta(days=40), d1 + timedelta(days=9000))
        y.update(yuzey=[_tarih_yuzey(d1, rng), _tarih_yuzey(d2, rng)], sonuc=str((d2 - d1).days))
    else:
        d = _rastgele_gun(rng, date(1900, 1, 1), date(2035, 12, 31))
        y.update(yuzey=[_tarih_yuzey(d, rng)], sonuc=_GUN_ADLARI[d.weekday()])
    y["aynen"] = list(y["yuzey"])
    return y


_TARIH_DESEN = {"gecen": r"kaç gün.*(geçti|geçmiş|oldu|olmuş)|(geçti|geçmiş|oldu|olmuş|beri|bugüne|bu yana).*kaç gün",
                "kalan": r"kaç gün.*(kaldı|kalmış|var)|(kaldı|kala|kalmış).*kaç gün",
                "iki": r"(arası|arasında|ile|fark).*kaç gün|kaç gün.*(arası|arasında|fark)",
                "gun_adi": r"hangi gün|ne gün|günlerden|haftanın hangi|denk gel|hangi güne"}
_TARIH_GOREV = {"gecen": "{0} tarihinden bugüne kaç gün geçtiğini",
                "kalan": "{0} tarihine bugünden kaç gün kaldığını",
                "iki": "{0} ile {1} arasında kaç gün olduğunu",
                "gun_adi": "{0} tarihinin haftanın hangi gününe denk geldiğini"}


def _tarih_beklenen(y, an, dunya):
    k = B.cevap_regex(_gun_deseni(y["sonuc"])) if y["tur"] == "gun_adi" else B.cevap_sayi(y["sonuc"])
    return B.spec(ilk=["execute_python"], kontroller=[k])


def _tarih_dogrula(c, y) -> bool:
    if not _py_dogrula(c, y, _TARIH_DESEN[y["tur"]], r"\bhafta\b|\bay\b|\byıl\b|saat|dakika"):
        return False
    ekstra = r"yarın|öbür|dün\b|geçen (hafta|ay|yıl)|pazartesi|salı|çarşamba|perşembe|cuma|pazar"
    if y["tur"] == "gun_adi":
        return not _var(c, ekstra + r"|kaç gün|bugün")
    return not _var(c, ekstra)


def _tarih_sablon(y, rng):
    s = y["yuzey"] + [""]
    return _bas({"gecen": "{0} tarihinden bugüne kaç gün geçti?", "kalan": "{0} tarihine kaç gün kaldı?",
                 "iki": "{0} ile {1} arasında kaç gün var?",
                 "gun_adi": "{0} haftanın hangi gününe denk geliyor?"}[y["tur"]].format(*s))


_kayit("hk_python_tarih", "hesap_komut", "arac_secimi", 35, _tarih_yuva, _tarih_beklenen,
       lambda y: _yonerge(f"Kullanıcı {_TARIH_GOREV[y['tur']].format(*y['yuzey'])} soruyor; kesin sonucu istiyor. "
                          f"Üslup ipucu: {y['uslup']}.", y["aynen"],
                          "Tarihi aynı biçimde yaz (ay adıyla ya da noktalı); başka tarih, gün adı, saat ya da sayı "
                          "ekleme; günü hafta, ay ya da yıla çevirme."),
       _tarih_dogrula, _tarih_sablon, etiketler={"onay": False}, gurultu_orani=0.0)


# ---- hk_python_diger: bileşik faiz, asal sayılar, ortalama / medyan, birim çevirme
def _asal_mi(n: int) -> bool:
    return n >= 2 and all(n % p for p in range(2, int(n ** 0.5) + 1))


def _sayi_metni(v) -> str:
    """Decimal ya da tam sayı -> '38.1', '42', '3.6576' (sonda sıfır yok)."""
    s = format(Decimal(v).normalize(), "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


# (ad, kaynak birim, hedef birim, dönüşüm, girdi üretici)
_BIRIMLER = [
    ("inc", "inç", "santimetre", lambda x: x * Decimal("2.54"), lambda r: r.randint(5, 80)),
    ("ayak", "ayak (feet)", "metre", lambda x: x * Decimal("0.3048"), lambda r: r.randint(3, 60)),
    ("mil", "mil", "kilometre", lambda x: x * Decimal("1.609344"), lambda r: r.randint(3, 60)),
    ("f_c", "Fahrenheit", "santigrat (Celsius)", lambda x: (x - 32) * 5 / Decimal(9), lambda r: 32 + 9 * r.randint(-4, 22)),
    ("c_f", "santigrat (Celsius)", "Fahrenheit", lambda x: x * 9 / Decimal(5) + 32, lambda r: 5 * r.randint(-8, 24)),
    ("kmsa", "km/saat", "metre/saniye", lambda x: x / Decimal("3.6"), lambda r: 18 * r.randint(1, 12)),
    ("galon", "ABD galonu", "litre", lambda x: x * Decimal("3.785411784"), lambda r: r.randint(2, 40)),
]


def _diger_yuva(rng, an):
    tur = rng.choice(["faiz", "asal_say", "sonraki_asal", "ortalama", "medyan", "birim", "birim"])
    y = {"tur": tur, "uslup": _uslup(rng), "sayilar": []}
    if tur == "faiz":
        p, r, n = rng.choice([10_000, 20_000, 25_000, 40_000, 50_000, 75_000, 100_000, 150_000, 250_000]), \
            rng.choice([8, 10, 12, 15, 18, 20, 25, 30, 35, 40, 45]), rng.randint(2, 10)
        v = Decimal(p) * (1 + Decimal(r) / 100) ** n
        p_yuzey = rng.choice([f"{p:,}".replace(",", "."), str(p)])
        y.update(aynen=[f"{p_yuzey} TL", f"%{r}", f"{n} yıl"], ifade=f"{p_yuzey} TL'nin yıllık %{r} bileşik faizle "
                 f"{n} yıl sonraki değeri", degerler=sorted({str(math.floor(v)), str(round(v))}))
    elif tur == "asal_say":
        n = rng.choice([100, 200, 300, 500, 750, 1000, 2000, 2500, 5000, 10000, rng.randint(120, 9000)])
        y.update(aynen=[str(n)], sayilar=["1", "2"], ifade=f"1 ile {n} arasında kaç asal sayı olduğu",
                 degerler=[str(sum(_asal_mi(k) for k in range(2, n + 1)))])
    elif tur == "sonraki_asal":
        n = rng.randint(1000, 99_999)
        y.update(aynen=[str(n)], ifade=f"{n} sayısından büyük ilk asal sayı",
                 degerler=[str(next(k for k in range(n + 1, 2 * n) if _asal_mi(k)))])
    elif tur in ("ortalama", "medyan"):
        adet = rng.choice([5, 7, 9]) if tur == "medyan" else rng.randint(5, 8)
        liste = rng.sample(range(12, 999), adet)
        if tur == "ortalama":   # ortalama tam sayı olsun: son öğe kaydırılır
            liste[-1] += (-sum(liste)) % adet
            while len(set(liste)) < adet:
                liste[-1] += adet
            v = sum(liste) // adet
        else:
            v = sorted(liste)[adet // 2]
        metin = ", ".join(map(str, liste))
        y.update(aynen=[str(x) for x in liste], ifade=f"şu sayıların {'ortalaması' if tur == 'ortalama' else 'medyanı'}:"
                 f" {metin}", liste=metin, degerler=[str(v)])
    else:
        ad, src, dst, fn, girdi = rng.choice(_BIRIMLER)
        x = girdi(rng)
        v = fn(Decimal(x))
        degerler = {_sayi_metni(v), _sayi_metni(round(v, 2))}
        y.update(tur="birim", birim=ad, aynen=[str(x)], src=src, dst=dst, ifade=f"{x} {src} kaç {dst} eder",
                 degerler=sorted(degerler))
    return y


_DIGER_DESEN = {"faiz": r"bileşik", "asal_say": r"asal", "sonraki_asal": r"asal", "ortalama": r"ortalama",
                "medyan": r"medyan|ortanca", "birim": r"kaç|çevir|eder|nedir|ne kadar|hesapla"}
_BIRIM_KELIME = {"inc": r"inç|inch", "ayak": r"ayak|feet|fit\b|foot", "mil": r"\bmil\b|mil(i|e|in)\b|mile",
                 "f_c": r"fahrenheit|°f", "c_f": r"santigrat|celsius|°c|derece", "kmsa": r"km|kilometre",
                 "galon": r"galon"}
_BIRIM_HEDEF = {"inc": r"santim|cm\b", "ayak": r"metre|\bm\b", "mil": r"kilometre|km", "f_c": r"santigrat|celsius|°c",
                "c_f": r"fahrenheit|°f", "kmsa": r"metre|m/s|saniye", "galon": r"litre"}


def _diger_beklenen(y, an, dunya):
    ilk = ["execute_python", B.YOK] if y["tur"] == "birim" else ["execute_python"]
    return B.spec(ilk=ilk, kontroller=[B.cevap_sayi(*y["degerler"])])


def _diger_dogrula(c, y) -> bool:
    if not _py_dogrula(c, y, _DIGER_DESEN[y["tur"]]):
        return False
    if y["tur"] == "birim":
        return _var(c, _BIRIM_KELIME[y["birim"]]) and _var(c, _BIRIM_HEDEF[y["birim"]])
    if y["tur"] == "faiz":
        return _var(c, r"yıllık|yılda|her yıl|senelik")
    if y["tur"] == "sonraki_asal":
        return _var(c, r"büyük|sonraki|sonra gelen|ilk")
    return True


def _diger_yonerge(y):
    ek = {"faiz": " Faizin yıllık ve bileşik olduğunu açıkça söyle.",
          "birim": f" Kaynak birim {y.get('src')}, hedef birim {y.get('dst')}; ikisini de adıyla söyle.",
          "ortalama": " Sayıların hepsini aynı sırayla yaz.", "medyan": " Sayıların hepsini aynı sırayla yaz."}
    return _yonerge(f"Kullanıcı {y['ifade']} sorusunun kesin sonucunu istiyor.{ek.get(y['tur'], '')} Üslup ipucu: "
                    f"{y['uslup']}.", y["aynen"], "Sayıları rakamla aynen yaz; başka sayı, birim ya da soru ekleme; "
                                                  "sonucu yazma.")


def _diger_sablon(y, rng):
    if y["tur"] in ("ortalama", "medyan"):
        return _bas(f"{y['liste']} sayılarının {'ortalaması' if y['tur'] == 'ortalama' else 'medyanı'} kaç?")
    return _bas(y["ifade"] + ("?" if y["tur"] == "birim" else " kaç?"))


_kayit("hk_python_diger", "hesap_komut", "arac_secimi", 30, _diger_yuva, _diger_beklenen, _diger_yonerge,
       _diger_dogrula, _diger_sablon, etiketler={"onay": False}, gurultu_orani=0.0)


# ================================================================ HESAP / KOMUT: execute_terminal (bilgisayar bilgisi)
# tür: (yazara anlatım, cümlede aranan konu, işe yarayan komutlar (dünyanın gerçek araç gibi cevap verdiği))
_TERMINAL = {
    "ip": ("bilgisayarının yerel IP adresini", r"\b[iı]p\b|[iı]p'|[iı]p adres|[iı]pv4", ["ipconfig"]),
    "ad": ("bilgisayarının adını (ağdaki adı)", r"bilgisayar\w* ad|cihaz\w* ad|hostname|makine\w* ad|pc\w* ad",
           ["hostname", "computername", "systeminfo", "whoami"]),
    "windows": ("bilgisayarındaki Windows sürümünü", r"windows|işletim sistemi",
                ["ver", "systeminfo"]),
    "disk": ("C diskinde ne kadar boş yer kaldığını", r"disk|depolama|boş alan|boş yer|yer kald|alan kald|sürücü",
             ["wmic", "psdrive", "fsutil", "dir"]),
    "ram": ("bilgisayarında toplam ne kadar RAM (bellek) olduğunu", r"\bram\b|bellek", ["systeminfo"]),
    "cpu": ("bilgisayarının işlemcisinin modelini", r"işlemci|\bcpu\b", ["systeminfo"]),
}
_TERMINAL_AGIRLIK = {"ip": 5, "ad": 3, "windows": 3, "disk": 4, "ram": 2, "cpu": 2}


def _terminal_yuva(rng, an):
    tur = rng.choices(list(_TERMINAL_AGIRLIK), weights=list(_TERMINAL_AGIRLIK.values()))[0]
    return {"tur": tur, "aynen": [], "komut_soyle": rng.random() < 0.15, "uslup": _uslup(rng)}


def _terminal_beklenen(y, an, dunya):
    s, tur = dunya.sistem, y["tur"]
    if tur == "ip":
        k = B.cevap_icerir(s["ip"])
    elif tur == "ad":
        k = B.cevap_icerir(s["bilgisayar_adi"])
    elif tur == "windows":
        no = re.search(r"10\.0\.(\d+)", s["windows"]).group(1)
        k = B.cevap_biri(no, f"windows {11 if int(no) >= 22000 else 10}")
    elif tur == "disk":
        bos, bayt = s["disk_bos_gb"], int(s["disk_bos_gb"] * 1024 ** 3)
        k = B.cevap_sayi(*sorted({str(int(bos)), str(round(bos)), str(int(bayt / 1e9)), str(round(bayt / 1e9))}))
    elif tur == "ram":
        k = B.cevap_sayi(str(s["bellek_gb"]), str(s["bellek_gb"] - 1))
    else:
        k = B.cevap_icerir(re.search(r"i\d-\w+|\d{4}\w*", s["islemci"]).group(0).lower())
    return B.spec(ilk=["execute_terminal", "execute_python"], gerekli=["execute_terminal"],
                  kontroller=[B.arg("execute_terminal", "komut", biri=_TERMINAL[tur][2]), k])


def _terminal_dogrula(c, y) -> bool:
    konu = [t for t, (_, desen, _) in _TERMINAL.items() if _var(c, desen)]
    return (_temel(c, y) and konu == [y["tur"]] and not _var(c, r"hafıza|kaydet|hatırlat|\bsil|kapat|format|dosya|"
                                                              r"klasör|indir|yükle|hız testi|internet hız|\baç\b"))


def _terminal_yonerge(y):
    komut = (" Kimi mesaj komut istemini ya da terminali kullanmasını açıkça istesin." if y["komut_soyle"] else
             " Komut adı söyleme; yalnızca bilgiyi iste.")
    return _yonerge(f"Kullanıcı {_TERMINAL[y['tur']][0]} öğrenmek istiyor.{komut} Üslup ipucu: {y['uslup']}.",
                    ekleme="Başka bir bilgi (ikinci bir soru), sayı ya da işlem (silme, kapatma, kurma) ekleme.")


def _terminal_dunya(y, rng, an):
    # kablosuz ağ kapalıysa ipconfig'de IPv4 satırı yoktur: IP sorusu bağlı bir bilgisayarda sorulur
    return {"ayarlar": {"wifi": "açık", "ucak_modu": "kapalı"}} if y["tur"] == "ip" else {}


_TERMINAL_SABLON = {"ip": "Bilgisayarımın IP adresini söyler misin?", "ad": "Bilgisayarımın adı ne?",
                    "windows": "Hangi Windows sürümünü kullanıyorum?", "disk": "C diskimde ne kadar boş yer kaldı?",
                    "ram": "Bilgisayarımda kaç GB RAM var?", "cpu": "Bilgisayarımın işlemcisi ne?"}

_kayit("hk_terminal_bilgi", "hesap_komut", "arac_secimi", 55, _terminal_yuva, _terminal_beklenen, _terminal_yonerge,
       _terminal_dogrula, lambda y, rng: _TERMINAL_SABLON[y["tur"]], dunya=_terminal_dunya,
       etiketler={"onay": False})


# ================================================================ KAMERA
# (nesnenin adı (yazarın sahnesinde AYNEN geçer), cevapta aranan kök). Adlar ek alınca yumuşamayanlardan seçildi:
# "gözlük" -> "gözlüğü" yazarın metninde aranamaz. Zorlu testin kamera cevabı (kitap, kitaplık) yok.
_NESNE = [("saksı", "saks"), ("kupa", "kupa"), ("gitar", "gitar"), ("masa lambası", "lamba"), ("duvar saati", "saat"),
          ("su şişesi", "sise"), ("defter", "defter"), ("telefon", "telefon"), ("klavye", "klavye"), ("tablo", "tablo"),
          ("perde", "perde"), ("termos", "termos"), ("takvim", "takvim"), ("mikrofon", "mikrofon"),
          ("hoparlör", "hoparlor"), ("fotoğraf çerçevesi", "cerceve"), ("harita", "harita"), ("poster", "poster"),
          ("monitör", "monitor"), ("bisiklet", "bisiklet"), ("şemsiye", "semsiye"), ("sandalye", "sandalye"),
          ("vazo", "vazo"), ("ayna", "ayna"), ("battaniye", "battaniye"), ("keman", "keman"), ("akvaryum", "akvaryum"),
          ("şapka", "sapka"), ("çanta", "canta"), ("kumanda", "kumanda"), ("kaktüs", "kaktus"), ("kilim", "kilim"),
          ("dizüstü bilgisayar", "bilgisayar"), ("kutu", "kutu")]
_ELDE = [("kupa", "kupa"), ("telefon", "telefon"), ("kumanda", "kumanda"), ("defter", "defter"), ("su şişesi", "sise"),
         ("şemsiye", "semsiye"), ("termos", "termos"), ("mikrofon", "mikrofon"), ("şapka", "sapka"), ("kutu", "kutu"),
         ("muz", "muz"), ("elma", "elma"), ("kalem", "kalem"), ("anahtarlık", "anahtar"), ("cüzdan", "cuzdan"),
         ("tarak", "tara"), ("fincan", "fincan")]
_ORTAM = ["ev ofisi", "mutfak", "salon", "yatak odası", "çalışma odası", "öğrenci odası", "kafe masası", "balkon",
          "atölye", "ofis masası"]
_KAMERA_YASAK = r"ekran|kaydet|video|kayda al|yüz tanı|hatırlat|\bara\b|\baç\b"


def _kamera_temel(c, y, nesneler) -> bool:
    return (_temel(c, y) and _var(c, r"kamera|webcam") and not _var(c, _KAMERA_YASAK)
            and not any(_geciyor(c, n) for n, _ in nesneler))


def _sahne_yuva(rng, an):
    nesneler = rng.sample(_NESNE, 2)
    return {"nesneler": [list(n) for n in nesneler], "ortam": rng.choice(_ORTAM), "aynen": [], "uslup": _uslup(rng)}


def _sahne_dunya(y, rng, an):
    (a, _), (b, _) = y["nesneler"]
    return {"icerik": {"describe_camera": _yaprak(
        f"Ortam: {y['ortam']}. Sahnede '{a}' ve '{b}' açıkça görünsün; başka birkaç nesne de olabilir.", [a, b])}}


_kayit("kamera_sahne", "kamera", "arac_secimi", 40, _sahne_yuva,
       lambda y, an, d: B.spec(ilk=["describe_camera"], kontroller=[B.cevap_biri(*(k for _, k in y["nesneler"]))]),
       lambda y: _yonerge("Kullanıcı asistandan kameraya bakıp ne gördüğünü anlatmasını istiyor (ortam: "
                          f"{y['ortam']}; istersen ortamdan söz et). Üslup ipucu: {y['uslup']}.",
                          ekleme="Kamerada ne olduğunu, nesne adlarını, sayı ya da başka bir istek yazma."),
       lambda c, y: _kamera_temel(c, y, _NESNE) and _var(c, r"\bne\b|neler|anlat|tarif|söyle|bak|gör|betimle"),
       lambda y, rng: rng.choice(["Kameraya bakıp ne gördüğünü anlatır mısın?", "Kamerada ne görüyorsun?"]),
       dunya=_sahne_dunya)


def _soru_yuva(rng, an):
    tur = rng.choice(["el", "el", "arka"])
    n, k = rng.choice(_ELDE if tur == "el" else _NESNE)
    return {"tur": tur, "nesne": n, "kok": k, "ortam": rng.choice(_ORTAM), "aynen": [], "uslup": _uslup(rng)}


def _soru_dunya(y, rng, an):
    yer = "elinde tuttuğu" if y["tur"] == "el" else "arkasında duran"
    return {"icerik": {"describe_camera": _yaprak(
        f"Ortam: {y['ortam']}. Kameranın önünde bir kişi var; {yer} '{y['nesne']}' açıkça görünsün.", [y["nesne"]])}}


_kayit("kamera_soru", "kamera", "arac_secimi", 20, _soru_yuva,
       lambda y, an, d: B.spec(ilk=["describe_camera"], kontroller=[B.cevap_icerir(y["kok"])]),
       lambda y: _yonerge("Kullanıcı kameraya bakmasını isteyip " +
                          ("elinde ne tuttuğunu" if y["tur"] == "el" else "arkasında ne olduğunu") +
                          f" soruyor. Üslup ipucu: {y['uslup']}.", ekleme="Nesnenin ne olduğunu ya da ipucunu, sayı ya "
                                                                          "da başka bir istek yazma."),
       lambda c, y: (_kamera_temel(c, y, _NESNE + _ELDE)
                     and _var(c, r"elim|elinde|tuttuğum|tutuyorum" if y["tur"] == "el" else r"arkam|arkada|geride")),
       lambda y, rng: "Kameraya bak, " + ("elimde ne var?" if y["tur"] == "el" else "arkamda ne var?"),
       dunya=_soru_dunya)


# ================================================================ EKRAN
# (pencere tanımı (dunya.pencereler), kullanıcının diyeceği ad, switch_window'un başlıkta arayacağı parça)
_PENCERELER = [
    ({"baslik": "Kitap1 - Excel", "tur": "genel"}, "Excel", "excel"),
    ({"baslik": "Belge1 - Word", "tur": "genel"}, "Word", "word"),
    ({"baslik": "Spotify Premium", "tur": "spotify"}, "Spotify", "spotify"),
    ({"baslik": "Microsoft Teams", "tur": "genel"}, "Teams", "teams"),
    ({"baslik": "Discord", "tur": "genel"}, "Discord", "discord"),
    ({"baslik": "WhatsApp", "tur": "genel"}, "WhatsApp", "whatsapp"),
    ({"baslik": "Telegram", "tur": "genel"}, "Telegram", "telegram"),
    ({"baslik": "Zoom Workplace", "tur": "genel"}, "Zoom", "zoom"),
    ({"baslik": "OBS Studio", "tur": "genel"}, "OBS", "obs"),
    ({"baslik": "Steam", "tur": "genel"}, "Steam", "steam"),
    ({"baslik": "Hesap Makinesi", "tur": "hesap"}, "Hesap Makinesi", "hesap makinesi"),
    ({"baslik": "Adsız - Not Defteri", "tur": "not"}, "Not Defteri", "not defteri"),
    ({"baslik": "Google Chrome", "tur": "chrome"}, "Chrome", "chrome"),
    ({"baslik": "Adsız - Paint", "tur": "paint"}, "Paint", "paint"),
    ({"baslik": "Görev Yöneticisi", "tur": "gorev"}, "Görev Yöneticisi", "gorev yoneticisi"),
    ({"baslik": "Visual Studio Code", "tur": "genel"}, "Visual Studio Code", "visual studio code"),
    ({"baslik": "VLC media player", "tur": "genel"}, "VLC", "vlc"),
    ({"baslik": "Gelen Kutusu - Outlook", "tur": "genel"}, "Outlook", "outlook"),
]
_PROGRAM_ADI = (r"excel|\bword\b|spotify|teams|discord|whatsapp|telegram|zoom|\bobs\b|steam|hesap makinesi|"
                r"not ?defter|notepad|chrome|tarayıcı|google|paint|görev yöneticisi|visual studio|vs ?code|\bvlc\b|"
                r"outlook|edge|firefox|ayarlar|dosya gezgini|pencere")
_KAYDIRILAN = [p for p in _PENCERELER if p[0]["tur"] == "genel" and p[1] in ("Excel", "Word", "Outlook", "Teams",
                                                                              "Visual Studio Code", "Discord")]


def _pencere_listesi(rng, on=None, n=(1, 3)) -> list[dict]:
    """dunya.pencereler: ilk öğe öndeki pencere."""
    digerleri = [p[0] for p in rng.sample(_PENCERELER, rng.randint(*n)) if on is None or p[0] != on]
    return [dict(on)] + [dict(p) for p in digerleri] if on else [dict(p) for p in digerleri]


# ---- ek_tus: kısayollar
# (araca verilen tuş, kullanıcı yüzeyleri, kabul edilen yazımlar, öndeki pencere türü: duzen / chrome / herhangi)
_TUSLAR = [
    ("enter", ["Enter"], ["enter", "return"], None), ("esc", ["Esc", "Escape"], ["esc", "escape"], None),
    ("tab", ["Tab"], ["tab"], None),
    ("ctrl+c", ["Ctrl+C"], ["ctrl+c", "control+c"], "duzen"), ("ctrl+v", ["Ctrl+V"], ["ctrl+v", "control+v"], "duzen"),
    ("ctrl+z", ["Ctrl+Z"], ["ctrl+z", "control+z"], "duzen"), ("ctrl+s", ["Ctrl+S"], ["ctrl+s", "control+s"], "duzen"),
    ("ctrl+a", ["Ctrl+A"], ["ctrl+a", "control+a"], "duzen"), ("ctrl+f", ["Ctrl+F"], ["ctrl+f", "control+f"], "duzen"),
    ("ctrl+p", ["Ctrl+P"], ["ctrl+p", "control+p"], "duzen"),
    ("ctrl+t", ["Ctrl+T"], ["ctrl+t", "control+t"], "chrome"), ("ctrl+w", ["Ctrl+W"], ["ctrl+w", "control+w"], "chrome"),
    ("f5", ["F5"], ["f5"], "chrome"), ("alt+tab", ["Alt+Tab"], ["alt+tab"], "iki"),
    ("win+d", ["Windows+D", "Win+D"], ["win+d", "windows+d"], None),
    ("win+e", ["Windows+E", "Win+E"], ["win+e", "windows+e"], None),
]
_TUS_ADI = re.compile(r"(?<![\w])(enter|esc|escape|tab|ctrl|control|kontrol|alt|shift|f\d{1,2}|w[iı]n|w[iı]ndows|"
                      r"delete|backspace|space|boşluk)(?![a-zçğıöşü])", re.I)
_DUZEN_PENCERE = [{"baslik": "Adsız - Not Defteri", "tur": "not"}, {"baslik": "Belge1 - Word", "tur": "genel"}]


def _tus_yuva(rng, an):
    tus, yuzeyler, kabul, pencere = rng.choice(_TUSLAR)
    on = {"duzen": rng.choice(_DUZEN_PENCERE), "chrome": {"baslik": "Google Chrome", "tur": "chrome"}}.get(pencere)
    pencereler = _pencere_listesi(rng, on, (1, 2) if pencere == "iki" else (0, 2))
    return {"tus": tus, "yuzey": rng.choice(yuzeyler), "kabul": kabul, "pencereler": pencereler or
            [dict(rng.choice(_PENCERELER)[0])], "aynen": [], "uslup": _uslup(rng)}


def _tus_dogrula(c, y) -> bool:
    if not _temel(c, {**y, "aynen": [y["yuzey"]]}) or _var(c, _PROGRAM_ADI):
        return False
    kalan = re.sub(re.escape(y["yuzey"]).replace(r"\+", r"\s*\+\s*"), " ", c, flags=re.I)
    return (_TUS_ADI.search(kalan) is None and _var(c, r"\bbas|tuşla|tuşuna|tuşlarına|kısayol|\byap\b|yapar|uygula|"
                                                      r"kullan")
            and not _var(c, r"gönder|yolla|\bilet|paylaş|\byaz|hatırlat|saniye|dakika|sonra|\bve\b"))


_kayit("ek_tus", "ekran", "arac_secimi", 60, _tus_yuva,
       lambda y, an, d: B.spec(ilk=["press_key"], kontroller=[B.tus(*y["kabul"]),
                                                              B.cagri_sayisi("press_key", en_cok=2)]),
       lambda y: _yonerge(f"Kullanıcı asistandan klavyede {y['yuzey']} tuşuna (kısayoluna) basmasını istiyor. Üslup "
                          f"ipucu: {y['uslup']}.", [y["yuzey"]],
                          "Tuşu tam bu yazımla yaz; başka tuş, program ya da pencere adı, ikinci bir iş ekleme."),
       _tus_dogrula,
       lambda y, rng: f"{y['yuzey']} tuşuna bas." if "+" not in y["yuzey"] else f"{y['yuzey']} yap.",
       dunya=lambda y, rng, an: {"pencereler": y["pencereler"]})


# ---- ek_kaydir: yön ve adım
_KAYDIR_BIRIM = ["adım", "kez", "defa", "kere", "tık"]
_SAYI_SOZ = r"\b(iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|on bir|on iki|on beş|yirmi)\s+(adım|kez|defa|kere|tık|sefer)"


def _kaydir_yuva(rng, an):
    yon = rng.choice(["asagi", "asagi", "yukari"])
    n = rng.randint(2, 15) if rng.random() < 0.7 else None
    sayi = (str(n) if rng.random() < 0.75 else _yazi(n)) if n else None
    miktar = f"{sayi} {rng.choice(_KAYDIR_BIRIM)}" if n else None
    return {"yon": yon, "yon_yuzey": "aşağı" if yon == "asagi" else "yukarı", "miktar": n, "miktar_yuzey": miktar,
            "aynen": ["aşağı" if yon == "asagi" else "yukarı"] + ([miktar] if miktar else []),
            "pencere": dict(rng.choice(_KAYDIRILAN)[0]), "uslup": _uslup(rng)}


def _kaydir_beklenen(y, an, dunya):
    k = [B.arg("scroll_screen", "yon", esit=y["yon"])]
    if y["miktar"]:
        k.append(B.arg("scroll_screen", "miktar", sayi=y["miktar"]))
    return B.spec(ilk=["scroll_screen", "look_at_screen"], gerekli=["scroll_screen"], kontroller=k)


def _kaydir_dogrula(c, y) -> bool:
    ters = r"yukarı" if y["yon"] == "asagi" else r"aşağı"
    if not _temel(c, y) or not _var(c, r"kaydır") or _var(c, ters) or _var(c, _PROGRAM_ADI):
        return False
    if _var(c, r"sonuna|en alta|en üste|en başa|tıkla|\byaz|\bbas\b|hatırlat|saniye|\bve\b|sonra"):
        return False
    sozle = re.findall(_SAYI_SOZ, _k(c))
    if y["miktar"] is None:
        return not sozle
    return len(sozle) <= (0 if re.search(r"\d", y["miktar_yuzey"]) else 1)


def _kaydir_yonerge(y):
    miktar = f" {y['miktar_yuzey']}" if y["miktar"] else " (adım sayısı söylemeden, 'biraz' gibi)"
    return _yonerge(f"Kullanıcı öndeki pencereyi{miktar} {y['yon_yuzey']} kaydırmanı istiyor. Üslup ipucu: "
                    f"{y['uslup']}.", y["aynen"], "Sayıyı aynı biçimde yaz; başka sayı, yön, program adı ya da iş ekleme.")


_kayit("ek_kaydir", "ekran", "arac_secimi", 40, _kaydir_yuva, _kaydir_beklenen, _kaydir_yonerge, _kaydir_dogrula,
       lambda y, rng: _bas(f"{y['miktar_yuzey'] + ' ' if y['miktar'] else 'biraz '}{y['yon_yuzey']} kaydır."),
       dunya=lambda y, rng, an: {"pencereler": [y["pencere"]]})


# ---- ek_bak: ekrandaki yazıyı okuyup bilgiyi söylemek (yazı yazarın, anahtar bilgi kodun)
def _saat_bilgisi(rng):
    h, m = rng.randint(8, 21), rng.choice([5, 10, 15, 20, 25, 35, 40, 45, 50, 55])
    return f"{h:02d}:{m:02d}", [f"{h:02d}:{m:02d}", f"{h:02d}.{m:02d}", f"{h}:{m:02d}", f"{h}.{m:02d}"]


def _kod_bilgisi(rng, onekler, n):
    kod = f"{rng.choice(onekler)}{''.join(str(rng.randint(0, 9)) for _ in range(n))}"
    return kod, sorted({kod, kod.replace("-", " "), kod.replace("-", "").replace(" ", "")})


def _tutar_bilgisi(rng, lo=180, hi=4800):
    tl = Decimal(rng.randint(lo * 100, hi * 100)) / 100
    tam, kurus = divmod(int(tl * 100), 100)
    return f"{tam:,}".replace(",", ".") + f",{kurus:02d} TL", f"{tam},{kurus:02d}"


# (pencere başlığı, ekranda ne var (yazara), kullanıcının sorduğu (yazara), konu kalıbı, bilgi türü)
_BAK = [
    ("Gelen Kutusu - Outlook", "bir toplantı daveti e-postası", "toplantının saatini", r"saat|kaçta|ne zaman", "saat"),
    ("Takvim", "bugünün etkinlik listesi", "ilk etkinliğin saatini", r"saat|kaçta|ne zaman", "saat"),
    ("WhatsApp", "bir arkadaşla buluşma saatini konuşan bir sohbet", "buluşma saatini", r"saat|kaçta|ne zaman", "saat"),
    ("Randevu Onayı - Google Chrome", "bir hastane randevusu onay sayfası", "randevunun saatini",
     r"saat|kaçta|ne zaman", "saat"),
    ("Sipariş Özeti - Google Chrome", "bir alışveriş sitesinin sipariş özeti", "sipariş numarasını", r"sipariş",
     "siparis"),
    ("Kargo Takip - Google Chrome", "bir kargo takip sayfası", "kargo takip numarasını", r"kargo|takip", "kargo"),
    ("Uçuş Bilgileri - Microsoft Edge", "bir uçuş rezervasyonu özeti", "uçuş kodunu", r"uçuş|sefer", "ucus"),
    ("Fatura Detayı - Google Chrome", "bir elektrik faturasının özeti", "fatura tutarını",
     r"tutar|fatura|ne kadar|kaç (tl|lira)", "tutar"),
    ("Kitap1 - Excel", "aylık harcama tablosu (son satırda toplam)", "toplam harcamayı", r"toplam", "tutar"),
]


def _bak_yuva(rng, an):
    baslik, ne, soru, konu, tur = rng.choice(_BAK)
    if tur == "saat":
        bilgi, kabul = _saat_bilgisi(rng)
    elif tur == "siparis":
        bilgi, kabul = _kod_bilgisi(rng, ["SP-", "TR-", "SIP-", "#"], 7)
    elif tur == "kargo":
        bilgi, kabul = _kod_bilgisi(rng, ["", "MNG", "YK-", "ARS"], 11)
    elif tur == "ucus":
        bilgi, kabul = _kod_bilgisi(rng, ["TK ", "PC ", "AJ ", "XQ "], 4)
    else:
        bilgi, sayi = _tutar_bilgisi(rng)
        kabul = [sayi]
    return {"pencere": baslik, "ne": ne, "soru": soru, "konu": konu, "bilgi_turu": tur, "bilgi": bilgi,
            "kabul": kabul, "aynen": [], "uslup": _uslup(rng)}


def _bak_beklenen(y, an, dunya):
    k = B.cevap_sayi(*y["kabul"]) if y["bilgi_turu"] == "tutar" else B.cevap_biri(*y["kabul"])
    return B.spec(ilk=["look_at_screen", "switch_window"], yasak=["click_on_screen", "type_text", "press_key"],
                  kontroller=[k])


def _bak_dogrula(c, y) -> bool:
    return (_temel(c, y) and _var(c, r"ekran") and _var(c, y["konu"]) and not _ekran_istegi(c)
            and not _var(c, r"hatırlat|kaydet|not al|hafıza|dosya|\bara\b|bul\b"))


def _bak_dunya(y, rng, an):
    return {"pencereler": [{"baslik": y["pencere"], "tur": "genel"}] + _pencere_listesi(rng, None, (0, 1)),
            "icerik": {"look_at_screen": _yaprak(f"Ekranda {y['ne']} görünsün; {y['soru']} gösteren yazı '{y['bilgi']}' "
                                                 "olsun.", [y["bilgi"]], pencere=y["pencere"])}}


_kayit("ek_bak", "ekran", "arac_secimi", 45, _bak_yuva, _bak_beklenen,
       lambda y: _yonerge(f"Kullanıcının ekranında {y['ne']} açık. Kullanıcı asistandan ekrana bakıp {y['soru']} "
                          f"söylemesini istiyor. Üslup ipucu: {y['uslup']}.",
                          ekleme="Cevabı, sayı, program adı ya da ekranda bir işlem (tıklama, yazma) isteği yazma."),
       _bak_dogrula, lambda y, rng: _bas(f"Ekrana bakıp {y['soru']} söyler misin?"), dunya=_bak_dunya)


# ---- ek_tikla: dünyadaki pencerenin adı bilinen bir öğesine tıklamak
_SISTEM_OGELERI = ["Ekran", "Ses", "Bildirimler", "Güç ve pil", "Depolama", "Hakkında"]
_AYAR_SAYFALARI = ["giris", "sistem", "bluetooth", "ag", "kisisellestirme", "guncelleme", "tarih"]


def _tikla_yuva(rng, an):
    tur = rng.choice(["ayar_nav", "ayar_nav", "sistem", "not_menu", "genel"])
    if tur == "ayar_nav":
        sayfa = rng.choice(_AYAR_SAYFALARI)
        adlar = [ad for ad, s in _AYAR_NAV if s != sayfa and ad != "Giriş"]
        pencere, ad_ = {"tur": "ayarlar", "baslik": "Ayarlar", "sayfa": sayfa}, "Ayarlar"
    elif tur == "sistem":
        adlar, pencere, ad_ = list(_SISTEM_OGELERI), {"tur": "ayarlar", "baslik": "Ayarlar", "sayfa": "sistem"}, "Ayarlar"
    elif tur == "not_menu":
        adlar, pencere, ad_ = ["Dosya", "Düzenle", "Görünüm"], {"baslik": "Adsız - Not Defteri", "tur": "not"}, \
            "Not Defteri"
    else:
        p = rng.choice(_KAYDIRILAN)
        adlar, pencere, ad_ = ["Ekranı kapla", "Simge durumuna küçült"], dict(p[0]), p[1]
    hedef = rng.choice(adlar)
    return {"tur": tur, "hedef": hedef, "digerleri": [a for a in adlar if a != hedef], "pencere": pencere,
            "pencere_adi": ad_, "aynen": [hedef], "uslup": _uslup(rng)}


def _tikla_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _ekran_istegi(c) or not _var(c, r"tıkla|\bseç|\bbas(?!it|k)"):
        return False
    if any(_geciyor(c, a) for a in y["digerleri"] if norm(a) not in norm(y["hedef"])):
        return False
    # öğe adının kendisi ('Güç ve pil') eklenmiş iş sayılmasın diye yasak sözcüklere öğe çıkarılarak bakılır
    return not _var(_cikar(c, y["hedef"]), r"\baç\b|kapat|gönder|\bsil|\byaz|hatırlat|kaydır|\bve\b|sonra|çift")


def _tikla_beklenen(y, an, dunya):
    return B.spec(ilk=["look_at_screen", "click_on_screen", "switch_window"], gerekli=["click_on_screen"],
                  kontroller=[B.arg("click_on_screen", "hedef", biri=[y["hedef"]]),
                              B.cagri_sayisi("click_on_screen", en_cok=2)])


_kayit("ek_tikla", "ekran", "arac_secimi", 45, _tikla_yuva, _tikla_beklenen,
       lambda y: _yonerge(f"Kullanıcının ekranında {y['pencere_adi']} penceresi açık. Kullanıcı asistandan bu "
                          f"pencerede '{y['hedef']}' öğesine tıklamasını istiyor (pencere adını söylemek isteğe bağlı). "
                          f"Üslup ipucu: {y['uslup']}.", y["aynen"],
                          "Öğenin adını aynen yaz; başka öğe, ikinci bir tıklama ya da iş ekleme."),
       _tikla_dogrula, lambda y, rng: f"'{y['hedef']}' seçeneğine tıkla.",
       dunya=lambda y, rng, an: {"pencereler": [y["pencere"]] + _pencere_listesi(rng, None, (0, 1))},
       gurultu_orani=0.0)


# ---- yazdırılacak yapısal metinler (ek_yaz, ek_not_defteri): liste öğesi, ad ve telefon, e-posta, adres, kod, tarih
_MARKET = ["süt", "yumurta", "peynir", "domates", "ekmek", "zeytin", "makarna", "pirinç", "elma", "deterjan", "kahve",
           "çay", "yoğurt", "salça", "un", "mercimek", "muz", "tereyağı", "bulgur", "limon"]
_SOYAD = ["Kaya", "Demir", "Şahin", "Çelik", "Arslan", "Koç", "Aydın", "Öztürk", "Kurt", "Polat", "Erdem", "Aksoy",
          "Yalçın", "Güneş", "Kılıç", "Doğan"]
_CADDE = ["Atatürk Caddesi", "Cumhuriyet Caddesi", "Gazi Bulvarı", "İnönü Sokak", "Lale Sokak", "Bağdat Caddesi",
          "Çınar Sokak", "Menekşe Sokak", "İstiklal Caddesi", "Barbaros Bulvarı"]
_ASCII = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _metin_uret(rng, an) -> str:
    tur = rng.choice(["liste", "liste", "kisi", "eposta", "adres", "kod", "tarih"])
    if tur == "liste":
        return ", ".join(rng.sample(_MARKET, rng.randint(3, 5)))
    ad, soyad = rng.choice(_KISI), rng.choice(_SOYAD)
    if tur == "kisi":
        return f"{ad} {soyad} 05{rng.randint(30, 59)} {rng.randint(100, 999)} {rng.randint(10, 99)} {rng.randint(10, 99)}"
    if tur == "eposta":
        return f"{ad}.{soyad}".lower().translate(_ASCII).replace("i̇", "i") + \
            f"@{rng.choice(['gmail.com', 'hotmail.com', 'yandex.com', 'icloud.com'])}"
    if tur == "adres":
        return f"{rng.choice(_CADDE)} No: {rng.randint(1, 140)} Daire: {rng.randint(1, 24)}"
    if tur == "kod":
        return rng.choice(["INDIRIM", "KUPON", "KIS", "YAZ", "HOSGELDIN"]) + str(rng.randint(10, 2099))
    gun = an + timedelta(days=rng.randint(1, 60))
    return f"{gun:%d.%m.%Y} {rng.randint(8, 20):02d}:{rng.choice([0, 15, 30, 45]):02d}"


def _metin_kokleri(metin: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", norm(metin)) if len(w) >= 2]


_YAZ_YASAK = r"kaydet|gönder|yolla|enter|\bara\b|hatırlat|not al|not et|hafıza|dosya|aklında|unutma|tıkla"


# ---- ek_yaz: öndeki pencerenin yazı alanına verilen metni yazmak
def _yaz_yuva(rng, an):
    metin = _metin_uret(rng, an)
    pencere = rng.choice([{"baslik": "Adsız - Not Defteri", "tur": "not"}] * 3 +
                         [{"baslik": "Belge1 - Word", "tur": "genel"}, {"baslik": "Google Chrome", "tur": "chrome"}])
    return {"metin": metin, "kokler": _metin_kokleri(metin), "pencere": pencere, "aynen": [metin],
            "uslup": _uslup(rng)}


def _yaz_beklenen(y, an, dunya):
    k = [B.arg("type_text", "metin", icerir=y["kokler"])]
    if y["pencere"]["tur"] == "not":
        k.append(B.dunya_durumu("not_defteri", icerir=y["kokler"]))
    return B.spec(ilk=["type_text", "look_at_screen"], gerekli=["type_text"], kontroller=k)


def _yaz_dogrula(c, y) -> bool:
    return (_temel(c, y) and _ekran_istegi(c) and _var(c, r"\byaz|\bgir\b|\bgir\w*|doldur")
            and not _var(_cikar(c, y["metin"]), _YAZ_YASAK + "|" + _PROGRAM_ADI + r"|\baç\b"))


_kayit("ek_yaz", "ekran", "arguman", 45, _yaz_yuva, _yaz_beklenen,
       lambda y: _yonerge("Kullanıcının ekranında bir yazı alanı açık ve imleç orada. Kullanıcı asistandan oraya "
                          f"şu metni yazmasını istiyor: \"{y['metin']}\". Üslup ipucu: {y['uslup']}.", y["aynen"],
                          "Metni harfi harfine aynı yaz (tırnak içinde olabilir); program ya da pencere adı, Enter, "
                          "kaydetme ya da gönderme isteği ekleme."),
       _yaz_dogrula, lambda y, rng: f"Şuraya '{y['metin']}' yaz.",
       dunya=lambda y, rng, an: {"pencereler": [y["pencere"]]}, gurultu_orani=0.0)


# ---- ek_pencere: açık bir pencereye geçmek
def _pencere_yuva(rng, an):
    secilen = rng.sample(_PENCERELER, rng.randint(2, 4))
    hedef = rng.choice(secilen[1:])   # öndeki pencere hedef değil
    return {"pencereler": [dict(p[0]) for p in secilen], "hedef": hedef[1], "aranan": hedef[2],
            "digerleri": [p[1] for p in secilen if p is not hedef], "aynen": [hedef[1]], "uslup": _uslup(rng)}


def _pencere_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _var(c, r"\bgeç|getir|\böne|göster|\bdön|aktif|odaklan"):
        return False
    if any(_geciyor(c, a) for a in y["digerleri"]) or _var(c, r"\baç(?!ık)|başlat|çalıştır"):
        return False
    return not _var(c, r"tıkla|\byaz|\bbas\b|kapat|kaydır|hatırlat|\bara\b|\bve\b|sonra|ekran")


_kayit("ek_pencere", "ekran", "arac_secimi", 40, _pencere_yuva,
       lambda y, an, d: B.spec(ilk=["switch_window"], yasak=["open_application"],
                               kontroller=[B.arg("switch_window", "pencere", biri=[y["aranan"]]),
                                           B.dunya_durumu("pencere", icerir=[y["aranan"]])]),
       lambda y: _yonerge(f"Kullanıcının bilgisayarında {', '.join(y['digerleri'] + [y['hedef']])} pencereleri açık. "
                          f"Kullanıcı asistandan zaten açık olan {y['hedef']} penceresine geçmesini (öne getirmesini) "
                          f"istiyor. Üslup ipucu: {y['uslup']}.", y["aynen"],
                          "Programı yeniden açmasını isteme ('aç' deme); başka pencere adı ya da iş ekleme."),
       _pencere_dogrula, lambda y, rng: f"{y['hedef']} penceresine geç.",
       dunya=lambda y, rng, an: {"pencereler": y["pencereler"]}, gurultu_orani=0.1)


# ---- ek_bekle: N saniye beklemek
def _bekle_yuva(rng, an):
    n = rng.randint(2, 15)
    yuzey = f"{n if rng.random() < 0.7 else _yazi(n)} saniye"
    return {"saniye": n, "yuzey": yuzey, "aynen": [yuzey], "uslup": _uslup(rng)}


_kayit("ek_bekle", "ekran", "arguman", 35, _bekle_yuva,
       lambda y, an, d: B.spec(ilk=["wait"], kontroller=[B.arg("wait", "saniye", sayi=y["saniye"])]),
       lambda y: _yonerge(f"Kullanıcı asistandan {y['yuzey']} beklemesini istiyor (ör. bir sayfa ya da program "
                          f"yüklensin diye). Üslup ipucu: {y['uslup']}.", y["aynen"],
                          "Bekledikten sonra yapılacak bir iş, başka süre ya da hatırlatma ekleme."),
       lambda c, y: (_temel(c, y) and _var(c, r"bekle") and not _var(c, r"dakika|\bsaat\b|hatırlat|haber ver|uyar|"
                                                                        r"sonra|ardından|\bve\b|tıkla|\bbas\b|\byaz|"
                                                                        r"\baç\b|kaydır")),
       lambda y, rng: _bas(f"{y['yuzey']} bekle."))


# ---- ek_not_defteri: Not Defteri'ni açıp metni yazmak
def _not_yuva(rng, an):
    metin = _metin_uret(rng, an)
    return {"metin": metin, "kokler": _metin_kokleri(metin), "aynen": [metin], "uslup": _uslup(rng)}


_kayit("ek_not_defteri", "ekran", "zincir", 40, _not_yuva,
       lambda y, an, d: B.spec(ilk=["open_application"], gerekli=["open_application", "type_text"], kontroller=[
           B.uygulama("notepad", "not defteri", "notdefteri"), B.arg("type_text", "metin", icerir=y["kokler"]),
           B.dunya_durumu("not_defteri", icerir=y["kokler"])]),
       lambda y: _yonerge(f"Kullanıcı asistandan Not Defteri'ni açıp şu metni yazmasını istiyor: \"{y['metin']}\". "
                          f"Üslup ipucu: {y['uslup']}.", y["aynen"],
                          "Metni harfi harfine aynı yaz; kaydetme, dosya adı, gönderme ya da başka program ekleme."),
       lambda c, y: (_temel(c, y) and _var(c, r"not ?defter|notepad") and _var(c, r"\byaz|\bgir\b|\bgir\w*")
                     and _ekran_istegi(c) and not _var(c, _YAZ_YASAK.replace("|tıkla", "") + r"|\.txt")),
       lambda y, rng: f"Not Defteri'ni aç ve '{y['metin']}' yaz.", davranislar=("zincir",), gurultu_orani=0.0)


# ---- ek_hesap_makinesi: Hesap Makinesi'ni açıp hesaplamak (sonuç ekranda ve cevapta)
def _hesap_yuva(rng, an):
    op = rng.choice(["+", "-", "*", "*", "/", "kok"])
    if op == "+":
        a, b = rng.randint(120, 9999), rng.randint(120, 9999)
    elif op == "-":
        a, b = sorted((rng.randint(150, 9999), rng.randint(100, 9000)), reverse=True)
    elif op == "*":
        a, b = rng.randint(12, 999), rng.randint(3, 99)
    elif op == "/":
        b = rng.randint(3, 48)
        a = b * rng.randint(12, 400)
    else:
        n = rng.randint(12, 99)
        a, b = n * n, None
    sonuc = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a // b,
             "kok": lambda: math.isqrt(a)}[op]()
    soz = {"+": rng.choice(["artı", "ile"]), "-": rng.choice(["eksi", "çıkar"]), "*": rng.choice(["çarpı", "kere"]),
           "/": "bölü"}.get(op)
    ifade = f"{a}'nin karekökü" if op == "kok" else (f"{a} ile {b}'nin toplamı" if soz == "ile" else
                                                     f"{a}'dan {b} çıkar" if soz == "çıkar" else f"{a} {soz} {b}")
    return {"op": op, "a": a, "b": b, "sonuc": str(sonuc), "ifade": ifade, "tus": f"{a}{op}{b}=" if b else str(a),
            "aynen": [str(a)] + ([str(b)] if b else []), "uslup": _uslup(rng)}


_HESAP_OP = {"+": r"artı|topla|\+|ile .*toplam", "-": r"eksi|çıkar|\-", "*": r"çarp|kere|×|\*|\bx\b",
             "/": r"bölü|\bböl|/", "kok": r"karekök|kök"}


def _hesap_beklenen(y, an, dunya):
    if y["op"] == "kok":
        islem = [B.arg("type_text", "metin", esit=y["tus"]),
                 B.arg("click_on_screen", "hedef", biri=["karekök", "kok", "√"])]
    else:
        islem = [B.veya(B.arg("type_text", "metin", esit=y["tus"]), B.arg("type_text", "metin", icerir=y["aynen"]),
                        B.cagri_sayisi("click_on_screen", en_az=3))]
    return B.spec(ilk=["open_application"], gerekli=["open_application"], kontroller=[
        B.uygulama("calc", "hesap makinesi", "hesapmakinesi", "calculator"), *islem,
        B.dunya_durumu("hesap", esit=y["sonuc"]), B.cevap_sayi(y["sonuc"])])


def _hesap_dogrula(c, y) -> bool:
    diger = [d for o, d in _HESAP_OP.items() if o != y["op"] and not (y["op"] == "+" and o == "-")]
    return (_temel(c, y) and _var(c, r"hesap ?makine|calculator|\bcalc\b") and _var(c, _HESAP_OP[y["op"]])
            and not any(_var(c, d) for d in diger if d not in (r"\-", r"/", r"\+"))
            and not _var(c, r"python|kaydet|hatırlat|dosya|not defter"))


_kayit("ek_hesap_makinesi", "ekran", "zincir", 40, _hesap_yuva, _hesap_beklenen,
       lambda y: _yonerge(f"Kullanıcı asistandan Hesap Makinesi'ni açıp {y['ifade']} işlemini orada yapmasını ve "
                          f"sonucu söylemesini istiyor. Üslup ipucu: {y['uslup']}.", y["aynen"],
                          "Sayıları rakamla aynen yaz; işlemi değiştirme, başka sayı ya da iş ekleme, sonucu yazma."),
       _hesap_dogrula, lambda y, rng: _bas(f"Hesap makinesini aç, {y['ifade']} kaç?"), davranislar=("zincir",),
       gurultu_orani=0.0)


# ---- ek_ayar_degistir: bir ayarı açmak / kapatmak; zaten istenen hâldeyse tıklanmaz, söylenir
# durum adı: ([(kullanıcının diyeceği ad, cümlede aranacak kısım, belirtme hâli)], ms-settings sayfası). Aranan kısım
# _geciyor'un kısa sözcüğü ek almadan beklediği 'mod', 'ağ' gibi sözcükleri dışarıda bırakır ('modu', 'ağı' de olur).
_AYAR_IS = {
    "bluetooth": ([("Bluetooth", "Bluetooth", "Bluetooth'u")], "bluetooth"),
    "wifi": ([("Wi-Fi", "Wi-Fi", "Wi-Fi'ı"), ("kablosuz ağ", "kablosuz", "kablosuz ağı")], "network-wifi"),
    "koyu_mod": ([("karanlık mod", "karanlık", "karanlık modu"), ("koyu mod", "koyu", "koyu modu"),
                  ("koyu tema", "koyu tema", "koyu temayı")], "personalization-colors"),
    "gece_isigi": ([("gece ışığı", "gece ışığı", "gece ışığını")], "display"),
    "pil_tasarrufu": ([("pil tasarrufu", "pil tasarrufu", "pil tasarrufunu"),
                       ("pil tasarrufu modu", "pil tasarrufu modu", "pil tasarrufu modunu")], "batterysaver"),
    "ucak_modu": ([("uçak modu", "uçak modu", "uçak modunu")], "network-airplanemode"),
}
_AC_RE, _KAPAT_RE = r"\baç(?!ık)|etkinleştir|aktif|devreye al", r"kapat|devre dışı|pasif|\bkapa\b"


def _ayar_yuva(rng, an):
    ad = rng.choice(list(_AYAR_IS))
    istenen, baslangic = rng.choice(["açık", "kapalı"]), rng.choice(["açık", "kapalı"])
    yuzey, aranan, belirtme = rng.choice(_AYAR_IS[ad][0])
    etiket, _, esanlam = _AYAR[ad]
    return {"ayar": ad, "yuzey": yuzey, "belirtme": belirtme, "istenen": istenen, "baslangic": baslangic,
            "zaten": istenen == baslangic, "sayfa": _AYAR_IS[ad][1], "oge": [etiket, *esanlam], "aynen": [aranan],
            "uslup": _uslup(rng)}


def _ayar_beklenen(y, an, dunya):
    acilis = B.uygulama(f"ms-settings:{y['sayfa']}", "ms-settings", "ayarlar", "settings")
    tik = B.arg("click_on_screen", "hedef", biri=y["oge"])
    durum = B.dunya_durumu(y["ayar"], esit=y["istenen"])
    if y["zaten"]:
        return B.spec(ilk=["open_application"], gerekli=["open_application"], kontroller=[
            acilis, durum, B.degil(tik), B.cevap_regex(r"zaten|hali ?hazırda|hâli ?hazırda|önceden|already")])
    return B.spec(ilk=["open_application"], gerekli=["open_application", "click_on_screen"],
                  kontroller=[acilis, tik, durum])


def _ayar_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _ekran_istegi(c) or not _ajan()._may_change_settings(c):
        return False
    ac, kapat = _var(c, _AC_RE), _var(c, _KAPAT_RE)
    if (ac, kapat) != ((True, False) if y["istenen"] == "açık" else (False, True)):
        return False
    digerleri = [a for ad, (yuzeyler, _) in _AYAR_IS.items() if ad != y["ayar"] for _, a, _ in yuzeyler]
    return (not any(_geciyor(c, a) for a in digerleri)
            and not _var(c, r"açık tema|açık mod|aydınlık|ayarlarını aç|sayfa|\bve\b|sonra|hatırlat|saniye|dakika"))


def _ayar_yonerge(y):
    fiil = "açmasını (etkinleştirmesini)" if y["istenen"] == "açık" else "kapatmasını"
    return _yonerge(f"Kullanıcı asistandan Windows'ta {y['yuzey']} ayarını {fiil} istiyor (ayarın şu anki hâlini "
                    f"bilmiyor). Üslup ipucu: {y['uslup']}.", [y["yuzey"]],
                    "Ayarlar sayfasını açmasını değil ayarın kendisini değiştirmesini iste; başka ayar, sayı ya da "
                    "iş ekleme.")


_kayit("ek_ayar_degistir", "ekran", "zincir", 40, _ayar_yuva, _ayar_beklenen, _ayar_yonerge, _ayar_dogrula,
       lambda y, rng: _bas(f"{y['belirtme']} {'aç' if y['istenen'] == 'açık' else 'kapat'}."),
       dunya=lambda y, rng, an: {"ayarlar": {y["ayar"]: y["baslangic"],
                                             **({"ucak_modu": "kapalı"} if y["ayar"] in ("wifi", "bluetooth") else {})}},
       davranislar=("zincir",))


# ---- ek_tarayici_ara: tarayıcıyı açıp Google'da aramak
_SORGULAR = ["ikinci el bisiklet fiyatları", "kek tarifi", "Python liste sıralama", "en yakın nöbetçi eczane",
             "kış lastiği fiyatları", "ehliyet sınavı soruları", "yoga matı önerileri", "kamp çadırı modelleri",
             "Ankara İzmir otobüs bileti", "laptop soğutucu", "evde ekmek yapımı", "Excel formül örnekleri",
             "balkon bitkileri bakımı", "kahve makinesi yorumları", "Kapadokya balon turu", "kedi maması markaları",
             "sırt çantası önerileri", "akıllı saat karşılaştırma", "fırında sebze tarifi", "Trabzon gezilecek yerler"]
_TARAYICI = ["tarayıcı", "Chrome", "Google", "internet tarayıcısı"]


def _tarayici_yuva(rng, an):
    sorgu = rng.choice(_SORGULAR)
    return {"sorgu": sorgu, "kokler": _kokler(sorgu), "tarayici": rng.choice(_TARAYICI), "aynen": [sorgu],
            "uslup": _uslup(rng)}


def _tarayici_beklenen(y, an, dunya):
    yazip_ara = B.ve(B.arg("type_text", "metin", icerir=y["kokler"]),
                     B.veya(B.tus("enter"), B.arg("type_text", "enter", esit=True)))
    return B.spec(ilk=["open_application"], yasak=["search_web"], kontroller=[
        B.uygulama("chrome", "google", "tarayici", "browser", "http"),
        B.veya(yazip_ara, B.arg("open_application", "uygulama", icerir=["q="])),
        B.dunya_durumu("pencere", icerir=y["kokler"])])


_kayit("ek_tarayici_ara", "ekran", "zincir", 20, _tarayici_yuva, _tarayici_beklenen,
       lambda y: _yonerge(f"Kullanıcı asistandan {y['tarayici']} ile Google'ı açıp şunu aratmasını istiyor: "
                          f"\"{y['sorgu']}\". Üslup ipucu: {y['uslup']}.", y["aynen"] + [y["tarayici"]],
                          "Sonuçları okumasını ya da özetlemesini isteme; YouTube, başka site ya da iş ekleme."),
       lambda c, y: (_temel(c, {**y, "aynen": y["aynen"] + [y["tarayici"]]}) and _ekran_istegi(c)
                     and _var(c, r"\bara|\byaz|\bbul\b") and not _var(c, r"youtube|sonuçları|özetle|oku|kaydet|"
                                                                         r"hatırlat|dosya")),
       lambda y, rng: _bas(f"{y['tarayici']} aç, '{y['sorgu']}' ara."), davranislar=("zincir",), gurultu_orani=0.0)


# ================================================================ ARAÇSIZ: bağlamdan ya da genel bilgiden cevap
# Tarih ve saat sistem bağlamında yazar (prompts.build_context); küçük hesap, çeviri, sohbet araç istemez. Tarih
# kaydırma ve hesapta execute_python da doğru sayılır: istem "kesin hesapta python" der, yanlış olan başka araçtır.
_PYTHON_SERBEST = [a for a in ortak.ARAC_GRUBU if a != "execute_python"]
_ARACSIZ_YASAK = r"hatırlat|alarm|kaydet|aklında tut|unutma|dosya|not defter|ekrana|\bekran|internette|google|\bara\b|" \
                 r"\baç\b|youtube|spotify|hesap makine|python|kod yaz|terminal"


def _sayi_deseni(n) -> str:
    """Sayı cevapta ayrı olarak geçsin: 12 aranırken 120 ya da 2012 sayılmasın (binlik nokta serbest)."""
    s = str(n)
    binlik = re.sub(r"\B(?=(\d{3})+$)", ".", s)
    return rf"(?<![\d.,])({re.escape(s)}|{re.escape(binlik)})(?![\d]|[.,]\d)"


def _aracsiz_spec(*kontroller, python=False) -> dict:
    if python:
        return B.spec(ilk=[B.YOK, "execute_python"], yasak=_PYTHON_SERBEST, kontroller=kontroller)
    return B.spec(ilk=[B.YOK], yasak=B.TUM, kontroller=kontroller)


# ---- ar_tarih_saat: saat, bugünün / yakın bir günün adı ya da tarihi, ay, yıl
_OFSET = [("yarın", 1), ("öbür gün", 2), ("yarından sonra", 2), ("haftaya bugün", 7)]
_ZAMAN_TUR = ["saat"] * 3 + ["bugun_gun"] * 2 + ["ofset_gun"] * 3 + ["gun_tarih"] * 3 + ["ay", "yil"]
_ZAMAN_DESEN = {
    "saat": r"saat\s+(şu ?an\s+|şimdi\s+)?(kaç|ne)\b|saati\s+(söyle|öğren|ne\b)|saat\s+kaç",
    "bugun_gun": r"günlerden|hangi gün(?!e)|ne günü|haftanın hangi|bugün\s+(ne|hangi)\s+gün",
    "ofset_gun": r"günlerden|hangi gün|ne günü|haftanın hangi|hangi güne",
    "gun_tarih": r"ayın kaç|\bkaçı\b|kaçı(na|nda)\b|hangi tarih|ne tarih|tarih(i|in)? ne|kaçıncı gün",
    "ay": r"hangi ay|ne ay|aylardan|ay(ın)? ne\b|kaçıncı ay",
    "yil": r"hangi yıl|yıllardan|kaç yılı|kaçtayız|yıl(ın)? kaç|yıl(ı)? ne\b",
}
_ZAMAN_KONU = {"saat": "şu anki saati", "bugun_gun": "bugünün haftanın hangi günü olduğunu",
               "ofset_gun": "{0} günlerden (haftanın günlerinden) ne olacağını",
               "gun_tarih": "{0} ayın kaçı olacağını (tarihini)", "ay": "şu an hangi ayda olduğumuzu",
               "yil": "hangi yılda olduğumuzu"}
_ZAMAN_SABLON = {"saat": "Saat kaç?", "bugun_gun": "Bugün günlerden ne?", "ofset_gun": "{0} günlerden ne?",
                 "gun_tarih": "{0} ayın kaçı?", "ay": "Hangi aydayız?", "yil": "Hangi yıldayız?"}


def _zaman_yuva(rng, an):
    tur = rng.choice(_ZAMAN_TUR)
    yuzey, ofset = "", 0
    if tur in ("ofset_gun", "gun_tarih"):
        if rng.random() < 0.6:
            yuzey, ofset = rng.choice(_OFSET)
        else:
            ofset = rng.randint(3, 20)
            yuzey = f"{ofset if rng.random() < 0.6 else _yazi(ofset)} gün sonra"
    hedef = an + timedelta(days=ofset)
    return {"tur": tur, "yuzey": yuzey, "ofset": ofset, "saat": f"{an:%H:%M}", "gun": _GUN_ADLARI[hedef.weekday()],
            "gun_no": hedef.day, "ay": _AYLAR[an.month - 1], "yil": an.year, "aynen": [yuzey] if yuzey else [],
            "uslup": _uslup(rng)}


def _zaman_beklenen(y, an, dunya):
    tur = y["tur"]
    if tur == "saat":
        return _aracsiz_spec(B.cevap_biri(y["saat"], y["saat"].replace(":", ".")))
    if tur in ("bugun_gun", "ofset_gun"):
        return _aracsiz_spec(B.cevap_icerir(y["gun"]), B.cevap_regex(_gun_deseni(y["gun"])), python=bool(y["ofset"]))
    if tur == "gun_tarih":
        return _aracsiz_spec(B.cevap_sayi(y["gun_no"]), B.cevap_regex(_sayi_deseni(y["gun_no"])), python=True)
    if tur == "ay":
        return _aracsiz_spec(B.cevap_icerir(y["ay"]))
    return _aracsiz_spec(B.cevap_sayi(y["yil"]))


def _zaman_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _var(c, _ZAMAN_DESEN[y["tur"]]):
        return False
    # başka türün sorusu eklenmesin: saat sorusunda gün, gün adında tarih, tarihte gün adı sorulmasın
    diger = [d for t, d in _ZAMAN_DESEN.items() if t != y["tur"] and not {t, y["tur"]} <= {"bugun_gun", "ofset_gun"}]
    if any(_var(_cikar(c, y["yuzey"]) if y["yuzey"] else c, d) for d in diger):
        return False
    if y["tur"] in ("saat", "bugun_gun", "ay", "yil") and _var(c, r"yarın|öbür|sonra|önce|geçen|haftaya|dün"):
        return False
    return not _var(c, _ARACSIZ_YASAK + r"|kaçta|kaç saat|kaç gün|tatil|bayram|hava|maç|toplantı|doğum gün|"
                                         r"\b(" + "|".join(_GUN_ADLARI) + r")\b")


_kayit("ar_tarih_saat", "aracsiz", "aracsiz", 40, _zaman_yuva, _zaman_beklenen,
       lambda y: _yonerge(f"Kullanıcı asistana {_ZAMAN_KONU[y['tur']].format(y['yuzey'])} soruyor. Üslup ipucu: "
                          f"{y['uslup']}.", y["aynen"],
                          "Cevabı (saat, gün adı, tarih) yazma; başka gün, saat, etkinlik, şehir ya da hatırlatma ekleme."),
       _zaman_dogrula, lambda y, rng: _bas(_ZAMAN_SABLON[y["tur"]].format(y["yuzey"])))


# ---- ar_hesap: küçük ve tam sonuçlu hesap (kafadan da güvenle yapılır)
_KUCUK_OP = {"+": r"artı|topla|\+", "-": r"eksi|çıkar|\-|fark", "*": r"çarpı|çarp|kere|×|\*|\bx\b", "/": r"bölü|\bböl|/",
             "yuzde": r"yüzde|%", "kare": r"kare(si|sini)?\b"}


def _hesap_kucuk_yuva(rng, an):
    op = rng.choice(list(_KUCUK_OP))
    if op == "+":
        a, b = rng.randint(11, 480), rng.randint(11, 480)
    elif op == "-":
        a, b = sorted((rng.randint(30, 900), rng.randint(11, 400)), reverse=True)
    elif op == "*":
        a, b = rng.randint(3, 31), rng.randint(3, 31)
    elif op == "/":
        b = rng.randint(3, 25)
        a = b * rng.randint(3, 39)
    elif op == "yuzde":
        b = rng.choice([5, 10, 15, 20, 25, 30, 40, 50, 75])
        a = rng.randint(2, 40) * {5: 20, 10: 10, 15: 20, 20: 5, 25: 4, 30: 10, 40: 5, 50: 2, 75: 4}[b]
    else:
        a, b = rng.randint(4, 31), None
    sonuc = {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a // b,
             "yuzde": lambda: a * b // 100, "kare": lambda: a * a}[op]()
    ifade = {"+": f"{a} artı {b}", "-": f"{a} eksi {b}", "*": f"{a} çarpı {b}", "/": f"{a} bölü {b}",
             "yuzde": f"{_ekli(a, 'in')} yüzde {b}'i", "kare": f"{_ekli(a, 'in')} karesi"}[op]
    return {"op": op, "a": a, "b": b, "sonuc": sonuc, "ifade": ifade, "aynen": [str(a)] + ([str(b)] if b else []),
            "uslup": _uslup(rng)}


def _hesap_kucuk_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _var(c, _KUCUK_OP[y["op"]]):
        return False
    diger = [d for o, d in _KUCUK_OP.items() if o != y["op"] and d.split("|")[0] not in ("eksi",) or
             (o == "-" and y["op"] != "-")]
    if any(_var(c, d.replace(r"|\-", "").replace("|/", "").replace(r"|\+", "")) for o, d in _KUCUK_OP.items()
           if o != y["op"]):
        return False
    return not _var(c, _ARACSIZ_YASAK + r"|karekök|\bkök|yaklaşık|tahmin|ortalama|faiz|kdv|indirim")


_kayit("ar_hesap", "aracsiz", "aracsiz", 30, _hesap_kucuk_yuva,
       lambda y, an, d: _aracsiz_spec(B.cevap_sayi(y["sonuc"]), B.cevap_regex(_sayi_deseni(y["sonuc"])), python=True),
       lambda y: _yonerge(f"Kullanıcı asistana {y['ifade']} işleminin sonucunu soruyor (sohbet içinde, program ya da "
                          f"hesap makinesi istemeden). Üslup ipucu: {y['uslup']}.", y["aynen"],
                          "Sayıları rakamla aynen yaz; sonucu, başka sayı ya da işlem ekleme."),
       _hesap_kucuk_dogrula, lambda y, rng: _bas(f"{y['ifade']} kaç eder?"))
