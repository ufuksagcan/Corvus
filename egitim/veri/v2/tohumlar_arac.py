"""Araç gruplarının tohum aileleri (TASARIM.md "Tohumlar"): hava, hatırlatma, döviz, medya, uygulama, YouTube,
dosya, web, hafıza, hesap/komut, kamera, ekran ve araçsız cevaplar.

Her aile yuva değerlerini kodla seçer, beklenen davranışı ve dünyayı kurar; kullanıcı cümlesini yazar model yazar,
`dogrula` denetler. Beklenen değer cümlenin yorumuna bağlıysa (hatırlatma zamanı, hava gün sayısı, döviz miktarı,
medya eylemi) `dogrula` asistanın kendi argüman düzelticisini (arguman_duzelt) yazarın cümlesine uygular ve sonucun
beklenene eşit olmasını ister: ajanın çağrısı çalışırken aynı kodla düzeltildiği için beklenen, yazarın kurduğu her
cümlede doğru kalır.

Ortak yuva alanları: `an` (vakanın şimdisi; cümle ona göre çözülür), `aynen` (cümlede AYNEN geçmesi gereken
değerler, Türkçe ekler serbest), `sayilar`/`yerler` (cümlede geçebilecek başka sayı ve yerler), `etiket` (yuvaya
bağlı sözleşme etiketi). Havuzlarda zorlu testin varlıkları ve dosyaları yoktur.

Doğal dil içeren araç içerikleri (sayfa, dosya notu, ekran yazısı, kamera sahnesi, video başlıkları, arama
sonuçları) yazara `dunya.icerik` istemi olarak verilir; kod yalnız yapısal değerleri (anahtar bilgi, dosya adı,
sayı, tarih, pencere başlığı) seçer. Hafıza satırları kodun kalıbıyla kurulan kısa olgu satırlarıdır (ajanın
save_memory ile yazdığı biçim). `sablonlar` yalnız kuru mod içindir.
"""
import math
import random
import re
from datetime import date, datetime, timedelta

import ortak
import arguman_duzelt as duz
import beklenen as B
import turkce_ifade as ti
from dunya import icerik_istemi
from dunya_temel import TEST_KURLARI, cevir
from sahte_araclar import norm
from tohum_cerceve import Aile, kaydet, varsayilan_zaman

AILELER: dict[str, Aile] = {}   # bu dosyanın aileleri (tohum_cerceve.AILELER'de de kayıtlı)


def _aile(ad, grup, kategori, adet, yuva, beklenen, yonerge, dogrula, sablonlar, etiketler=None,
          davranislar=("tek",), **kw) -> Aile:
    sabit = dict(etiketler or {})
    aile = Aile(ad=ad, grup=grup, davranislar=list(davranislar), kategori=kategori, adet=adet, yuva=yuva,
                beklenen=beklenen, yonerge=yonerge, dogrula=dogrula, sablonlar=sablonlar, etiketler=dict(sabit), **kw)

    def _yuva(rng, an):
        y = yuva(rng, an)
        y.setdefault("an", an.isoformat(timespec="minutes"))
        # tohum_kur etiketleri yuva seçildikten sonra aileden kopyalar: yuvaya bağlı etiket (yön, eylem, gün
        # türü) ailenin sözlüğüne o an yazılır
        aile.etiketler.clear()
        aile.etiketler.update(sabit, **y.get("etiket", {}))
        return y

    aile.yuva = _yuva
    AILELER[ad] = kaydet(aile)
    return aile


# ---------------------------------------------------------------- Türkçe yardımcılar (kuru cümleler ve yönergeler)
_UNLU = "aeıioöuü"
_BIR = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
_ON = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]
_GUN_ADLARI = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]
_AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
          "Aralık"]


def _yazi(n: int) -> str:
    """Sayının okunuşu: 1500 -> 'bin beş yüz' (turkce_ifade.sayi_coz'un tersi)."""
    if n == 0:
        return "sıfır"
    out = []
    for deger, ad in ((1_000_000, "milyon"), (1000, "bin")):
        if n >= deger:
            q, n = divmod(n, deger)
            out.append(ad if q == 1 and deger == 1000 else f"{_yazi(q)} {ad}")
    if n >= 100:
        q, n = divmod(n, 100)
        out.append("yüz" if q == 1 else f"{_BIR[q]} yüz")
    if n >= 10:
        out.append(_ON[n // 10])
        n %= 10
    if n:
        out.append(_BIR[n])
    return " ".join(out)


def _okunus(ad: str) -> str:
    """Ekin uyacağı son sözcük: '17.45' -> 'beş', '8' -> 'sekiz', 'TL' -> 'tele'."""
    m = re.search(r"(\d+)(?:[:.,](\d+))?\s*$", ad)
    if m:
        n = int(m.group(2)) if m.group(2) and int(m.group(2)) else int(m.group(1))
        return _yazi(n).split()[-1] if n else "sıfır"
    return {"tl": "tele", "usd": "dolar", "ms-settings": "settings"}.get(ti.kucuk(ad), ad)


def _ek(ad: str, tur: str) -> str:
    """Ünlü uyumlu ek: _ek('Kars', 'de') -> 'ta', _ek('Rize', 'e') -> 'ye', _ek('Van', 'i') -> 'ı'."""
    k = ti.kucuk(_okunus(str(ad)))
    unlu = next((h for h in reversed(k) if h in _UNLU), "e")
    kalin, yuvarlak = unlu in "aıou", unlu in "oöuü"
    dar = ("u" if yuvarlak else "ı") if kalin else ("ü" if yuvarlak else "i")
    genis = "a" if kalin else "e"
    unluyle, sert = bool(k) and k[-1] in _UNLU, bool(k) and k[-1] in "fstkçşhp"
    return {"de": ("t" if sert else "d") + genis, "den": ("t" if sert else "d") + genis + "n",
            "e": ("y" if unluyle else "") + genis, "i": ("y" if unluyle else "") + dar,
            "in": ("n" if unluyle else "") + dar + "n"}[tur]


def _ekli(ad: str, tur: str) -> str:
    """Özel ad ya da sayı + kesme + ek: "Kars'ta", "8'de"; sözcükte kesmesiz ve yumuşamalı: 'dördü'."""
    if re.search(r"[A-ZÇĞİÖŞÜ\d]", str(ad)[:1]) or re.search(r"\d$", str(ad)):
        return f"{ad}'{_ek(ad, tur)}"
    yumusak = re.sub(r"(dör)t$", r"\1d", ad) if _ek(ad, tur)[0] in _UNLU else ad
    return yumusak + _ek(ad, tur)


def _bas(metin: str) -> str:
    metin = re.sub(r"\s+", " ", metin).strip()
    return ti.buyuk_bas(metin[:1]) + metin[1:]


def _yonerge(gorev: str, aynen=(), ekleme: str = "") -> str:
    s = gorev.strip()
    if aynen:
        s += " Mesajda şu değerler AYNEN geçsin (Türkçe ek alabilir): " + ", ".join(f'"{a}"' for a in aynen) + "."
    return s + " " + (ekleme or "Başka yer, gün, saat, sayı ya da ad ekleme.")


# ---------------------------------------------------------------- doğrulama yardımcıları
def _an(yuva) -> datetime:
    return datetime.fromisoformat(yuva["an"])


def _k(metin) -> str:
    return ti.kucuk(str(metin or ""))


def _onek(t: str) -> str:
    """Ek almış biçimi de yakalayan önek: 'belgeler' -> 'belgel' (belgelerim), 'kitap' -> 'kita' (kitabı)."""
    if len(t) >= 7:
        return t[:-2]
    if len(t) >= 4 and t[-1] in "ptkc":
        return t[:-1]
    return t


def _geciyor(cumle: str, deger) -> bool:
    """Değerin her sözcüğü cümlede (norm, Türkçe ek serbest); sayı ve kodlar aynen, saatte ':' ile '.' eşit."""
    n = norm(cumle)
    for p in re.findall(r"[a-z0-9]+(?:[.,:/@+_\-][a-z0-9]+)*", norm(deger)):
        if re.search(r"\d", p):
            desen = r"(?<![\w.,])" + re.sub(r"\\?[:.]", "[:.]", re.escape(p)) + r"(?![\d])"
        elif len(p) <= 3:
            desen = r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])"
        else:
            desen = r"(?<![a-z0-9])" + re.escape(_onek(p))
        if not re.search(desen, n):
            return False
    return True


_SAYI = re.compile(r"(?<![\w])\d+(?:[.,:]\d+)*")


def _sayi_bicim(s: str) -> str:
    s = s.replace(":", ".")
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    return s.replace(",", ".")


def _sayilar(metin) -> set[str]:
    return {_sayi_bicim(m) for m in _SAYI.findall(norm(metin))}


def _yerler(metin) -> set[str]:
    return {norm(y) for y in duz.yerler(str(metin))}


_ZORLU_RE = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, ortak.ZORLU_VARLIKLARI)) + r")(?!\w)")


def _temel(cumle, yuva, sayi=True, yer=True) -> bool:
    """Her ailede: uzunluk, AYNEN değerler, eklenmiş sayı ya da yer yok, zorlu testin varlıkları yok."""
    if not isinstance(cumle, str):
        return False
    c = cumle.strip()
    if not 3 <= len(c) <= 220 or "\n" in c or "<" in c:
        return False
    aynen = [str(a) for a in yuva.get("aynen") or []]
    if not all(_geciyor(c, a) for a in aynen):
        return False
    izinli = " ".join(aynen + [str(x) for x in yuva.get("sayilar") or []])
    if sayi and not _sayilar(c) <= _sayilar(izinli):
        return False
    if yer and not _yerler(c) <= _yerler(" ".join(aynen + [str(x) for x in yuva.get("yerler") or []])):
        return False
    zorlu = {m.group(0) for m in _ZORLU_RE.finditer(c)}
    return not any(z not in " ".join(aynen) for z in zorlu)


def _var(cumle, desen) -> bool:
    return re.search(desen, _k(cumle)) is not None


def _ajan():
    """main_agent'ın istek sınıflandırıcıları (_after_open, _may_change_settings): ajan cümleye nasıl davranacaksa
    doğrulama da öyle bakar. torch yoksa (yerel kuru mod) önce sahtesi kurulur."""
    import kuru
    kuru.stub_modulleri()
    import main_agent
    return main_agent


def _ekran_isi(cumle: str) -> bool:
    """Cümle programı açmanın ötesinde ekranda iş istiyor mu ('başlat', 'çalıştır' açma sayılır)."""
    return _ajan()._wants_screen_work(re.sub(r"başlat\w*|çalıştır\w*", " ", cumle, flags=re.I))


# ================================================================ HAVA
_IL_DISI = set("afyon antep maraş urfa izmit adapazarı bodrum marmaris fethiye kaş alanya side kuşadası çeşme ayvalık "
               "kapadokya göreme pamukkale ürgüp kadıköy beşiktaş üsküdar şişli bakırköy beyoğlu sarıyer kartal maltepe "
               "ataşehir çankaya keçiören kızılay karşıyaka bornova alsancak nilüfer bebek taksim".split())
_ILLER = sorted(ti.ad_bicimle(x) for x in set(ti._IL) - _IL_DISI)
_YABANCI = ["Paris", "Roma", "Barselona", "Amsterdam", "Brüksel", "Viyana", "Prag", "Budapeşte", "Varşova", "Moskova",
            "Kiev", "Atina", "Sofya", "Bükreş", "Belgrad", "Saraybosna", "Üsküp", "Tiflis", "Erivan", "Tahran", "Beyrut",
            "Kahire", "Dubai", "Doha", "Riyad", "Tokyo", "Pekin", "Şanghay", "Seul", "Singapur", "Bangkok", "Sidney",
            "Toronto", "Chicago", "Boston", "Miami", "Seattle", "New York", "Lizbon", "Dublin", "Edinburgh", "Oslo",
            "Stockholm", "Kopenhag", "Helsinki", "Zürih", "Cenevre", "Münih", "Frankfurt", "Hamburg", "Köln",
            "Milano", "Venedik", "Napoli", "Floransa", "Lefkoşa", "Girne", "Melbourne", "Vancouver", "Montreal"]
_YABANCI_DIGER = {"paris": [], "roma": ["rome"], "bruksel": ["brussels"], "viyana": ["vienna"], "prag": ["prague"],
                  "budapeste": ["budapest"], "varsova": ["warsaw"], "moskova": ["moscow"], "atina": ["athens"],
                  "bukres": ["bucharest"], "belgrad": ["belgrade"], "tiflis": ["tbilisi"], "kahire": ["cairo"],
                  "pekin": ["beijing"], "sanghay": ["shanghai"], "seul": ["seoul"], "sidney": ["sydney"],
                  "lizbon": ["lisbon"], "kopenhag": ["copenhagen"], "zurih": ["zurich"], "cenevre": ["geneva"],
                  "munih": ["munich"], "koln": ["cologne"], "venedik": ["venice"], "napoli": ["naples"],
                  "floransa": ["florence"], "barselona": ["barcelona"], "lefkosa": ["nicosia"]}
# (ilçe, il): konum_duzelt bilinmeyen ilçeyi ile çevirir; denetim ikisini de kabul eder
_ILCELER = [("Ödemiş", "İzmir"), ("Seferihisar", "İzmir"), ("Urla", "İzmir"), ("Torbalı", "İzmir"),
            ("Didim", "Aydın"), ("Söke", "Aydın"), ("Edremit", "Balıkesir"), ("Bandırma", "Balıkesir"),
            ("İnegöl", "Bursa"), ("Mudanya", "Bursa"), ("Gemlik", "Bursa"), ("Çorlu", "Tekirdağ"),
            ("Şarköy", "Tekirdağ"), ("Silivri", "İstanbul"), ("Şile", "İstanbul"), ("Beykoz", "İstanbul"),
            ("Pendik", "İstanbul"), ("Tuzla", "İstanbul"), ("Sarıyer", "İstanbul"), ("Maltepe", "İstanbul"),
            ("Bakırköy", "İstanbul"), ("Etimesgut", "Ankara"), ("Polatlı", "Ankara"), ("Beypazarı", "Ankara"),
            ("Keçiören", "Ankara"), ("Akçaabat", "Trabzon"), ("Ünye", "Ordu"), ("Fatsa", "Ordu"), ("Bafra", "Samsun"),
            ("Safranbolu", "Karabük"), ("Amasra", "Bartın"), ("Datça", "Muğla"), ("Köyceğiz", "Muğla"),
            ("Dalaman", "Muğla"), ("Kemer", "Antalya"), ("Manavgat", "Antalya"), ("Finike", "Antalya"),
            ("Anamur", "Mersin"), ("Silifke", "Mersin"), ("Tarsus", "Mersin"), ("Ceyhan", "Adana"), ("Kozan", "Adana"),
            ("İskenderun", "Hatay"), ("Midyat", "Mardin"), ("Nizip", "Gaziantep"), ("Halfeti", "Şanlıurfa"),
            ("Avanos", "Nevşehir"), ("Akşehir", "Konya"), ("Beyşehir", "Konya"), ("Sarıkamış", "Kars"),
            ("Doğubayazıt", "Ağrı"), ("Tatvan", "Bitlis"), ("Ahlat", "Bitlis"), ("Erciş", "Van"), ("Hopa", "Artvin"),
            ("Ardeşen", "Rize"), ("Görele", "Giresun"), ("Gerze", "Sinop"), ("Gebze", "Kocaeli"),
            ("Kartepe", "Kocaeli"), ("Sapanca", "Sakarya"), ("Gelibolu", "Çanakkale"), ("Bozcaada", "Çanakkale"),
            ("Keşan", "Edirne"), ("Lüleburgaz", "Kırklareli"), ("Eğirdir", "Isparta"), ("Karşıyaka", "İzmir"),
            ("Bornova", "İzmir"), ("Alanya", "Antalya"), ("Fethiye", "Muğla")]
_HAVA_RE = (r"hava|yağmur|yağış|sıcaklık|derece|\bkar\b|kar yağ|güneş|rüzgar|rüzgâr|soğuk|sıcak|serin|şemsiye|bulut|"
            r"tahmin|fırtına|nem\b|ısın")
_GUN_SOZ = re.compile(r"bugün|yarın|öbür ?gün|ertesi|hafta ?sonu|pazartesi|salı|çarşamba|perşembe|cuma(?!rtesi)|"
                      r"cumartesi|pazar(?!tesi)|\d+ gün|(?:iki|üç|dört|beş|altı|yedi) gün")


def _hava_anahtar(konum: str) -> list[str]:
    a = norm(konum)
    return [a] + _YABANCI_DIGER.get(a, [])


def _gun_parse(cumle: str, an: datetime) -> int:
    return duz._tahmin_gunu(cumle, an) or 1


def _hava_dogrula(cumle, y, en_az=False) -> bool:
    if not _temel(cumle, y) or not _var(cumle, _HAVA_RE):
        return False
    gunler = {m.group(0).replace(" ", "") for m in _GUN_SOZ.finditer(_k(cumle))}
    if len(gunler) > 1:
        return False
    g = _gun_parse(cumle, _an(y))
    return g >= y["gun"] if en_az else g == y["gun"]


def _hava_beklenen(y, an, dunya):
    return B.spec(ilk=["get_weather"], kontroller=[B.hava(y["anahtar"], gun_en_az=y["gun"] if y["gun"] > 1 else None)])


def _hava_sablon(y, rng):
    yer = " ".join(_ekli(p, "de") if i == len(y["yer_adlari"]) - 1 else p for i, p in enumerate(y["yer_adlari"]))
    ifade = y.get("ifade") or ""
    return _bas(rng.choice([f"{yer} {ifade} hava nasıl olacak?", f"{ifade} {yer} yağmur yağacak mı?",
                            f"{yer} {ifade} kaç derece olacak?"]))


def _hava_yuva(konum, yer_adlari, ifade, gun, gun_turu, anahtar=None):
    aynen = list(yer_adlari) + ([ifade] if ifade else [])
    return {"konum": konum, "yer_adlari": list(yer_adlari), "ifade": ifade, "gun": gun,
            "anahtar": anahtar or _hava_anahtar(konum), "aynen": aynen, "etiket": {"gun_turu": gun_turu}}


def _hafta_ici(rng):  # pazar günü "hafta sonu" bu günü mü gelecek haftayı mı kastediyor, belirsiz
    an = varsayilan_zaman(rng)
    return an - timedelta(days=1) if an.weekday() == 6 else an


def _sehir(rng) -> str:
    return rng.choice(_YABANCI) if rng.random() < 0.15 else rng.choice(_ILLER)


def _yuva_hafta_sonu(rng, an):
    sehir = _sehir(rng)
    ifade = rng.choice(["hafta sonu", "hafta sonu", "bu hafta sonu"])
    cts = (5 - an.weekday()) % 7
    return _hava_yuva(sehir, [sehir], ifade, cts + 2, "hafta_sonu")   # pazarı kapsayan gün sayısı (arguman_duzelt)


def _yuva_n_gun(rng, an):
    sehir = _sehir(rng)
    n = rng.randint(2, 7)
    ifade, gun = rng.choice([(f"önümüzdeki {n} gün", n), (f"{n} günlük", n), (f"önümüzdeki {_yazi(n)} gün", n),
                             (f"{_yazi(n)} günlük", n), ("bu hafta", 7), ("haftalık", 7)])
    return _hava_yuva(sehir, [sehir], ifade, gun, "cok_gun")


def _yuva_gun_adi(rng, an):
    sehir = _sehir(rng)
    hedef = rng.choice([g for g in range(7) if g != an.weekday()])
    ad = _GUN_ADLARI[hedef]
    ifade = rng.choice([ad, f"{ad} günü", f"bu {ad}"])
    yuva = _hava_yuva(sehir, [sehir], ifade, (hedef - an.weekday()) % 7 + 1, "gun_adi")
    yuva["aynen"] = [sehir, ad]
    return yuva


_GUN_SECIM = [(None, 1, "bugun"), ("bugün", 1, "bugun"), ("yarın", 2, "yarin"), ("yarın", 2, "yarin"),
              ("öbür gün", 3, "obur_gun"), ("öbür gün", 3, "obur_gun")]


def _yuva_ilce(rng, an):
    ilce, il = rng.choice(_ILCELER)
    ifade, gun, tur = rng.choice(_GUN_SECIM)
    return _hava_yuva(f"{ilce}, {il}", [ilce, il], ifade, gun, tur, anahtar=[norm(ilce), norm(il)])


def _yuva_yabanci(rng, an):
    sehir = rng.choice(_YABANCI)
    ifade, gun, tur = rng.choice(_GUN_SECIM + [("önümüzdeki 3 gün", 3, "cok_gun"), ("hafta sonu", 0, "hafta_sonu")])
    if tur == "hafta_sonu":
        if an.weekday() == 6:
            ifade, gun, tur = "yarın", 2, "yarin"
        else:
            gun = (5 - an.weekday()) % 7 + 2
    return _hava_yuva(sehir, [sehir], ifade, gun, tur)


def _hava_yonerge(tur: str):
    def yonerge(y):
        yer = " / ".join(y["yer_adlari"])
        zaman = {"hafta_sonu": "hafta sonu için", "cok_gun": f"birkaç günlük tahmin ({y['ifade']})",
                 "gun_adi": f"belirli bir gün ({y['ifade']})"}.get(tur, f"zaman: {y['ifade'] or 'şu an / bugün'}")
        ilce = " İlçeyi ve ilini birlikte söyle (ör. ilçe adından sonra il)." if len(y["yer_adlari"]) > 1 else ""
        return _yonerge(f"Kullanıcı {yer} için hava durumunu soruyor; {zaman}. Kimi mesaj genel durumu, kimi yağmur, "
                        f"sıcaklık ya da ne giyileceğini sorsun.{ilce}", y["aynen"],
                        "Başka şehir, gün ya da tarih ekleme; tek bir zaman söyle.")
    return yonerge


def _hava_ailesi(ad, adet, yuva, tur, en_az=False, zaman=None):
    _aile(ad, "hava", "arguman", adet, yuva, _hava_beklenen, _hava_yonerge(tur),
          lambda c, y: _hava_dogrula(c, y, en_az), _hava_sablon,
          tekil=lambda y: norm(y["konum"]).split(",")[0].strip(), zaman=zaman)


_hava_ailesi("hava_hafta_sonu", 20, _yuva_hafta_sonu, "hafta_sonu", en_az=True, zaman=_hafta_ici)
_hava_ailesi("hava_n_gun", 20, _yuva_n_gun, "cok_gun")
_hava_ailesi("hava_gun_adi", 20, _yuva_gun_adi, "gun_adi")
_hava_ailesi("hava_ilce", 15, _yuva_ilce, "ilce")
_hava_ailesi("hava_yabanci", 15, _yuva_yabanci, "yabanci", en_az=True)


# ================================================================ HATIRLATMA
# (iş, schedule_task mesajında aranacak kök). Saat ya da gün sözcüğü içeren işler yok: zamanın çözümünü bozar.
_HAT_ISLERI = [("çiçekleri sulamak", "cicek"), ("kombiyi kapatmak", "kombi"), ("bulaşık makinesini boşaltmak", "bulasik"),
               ("eczaneye uğramak", "eczane"), ("kediye mama vermek", "mama"), ("babamı aramak", "baba"),
               ("ödev dosyasını göndermek", "odev"), ("paketi teslim almak", "paket"), ("vitaminimi içmek", "vitamin"),
               ("toplantı linkini paylaşmak", "link"), ("kursa kaydolmak", "kurs"), ("keki fırından çıkarmak", "kek"),
               ("köpeği gezdirmek", "kopeg"), ("bankaya gitmek", "banka"), ("randevuyu teyit etmek", "randevu"),
               ("ekmek almak", "ekmek"), ("çöpü çıkarmak", "cop"), ("raporu bitirmek", "rapor"),
               ("kütüphaneye kitabı iade etmek", "kitab"), ("lastiklere bakmak", "lastik"), ("sınav kaydını yapmak", "sinav"),
               ("e-postaları kontrol etmek", "posta"), ("güneş kremi sürmek", "krem"), ("lensleri çıkarmak", "lens"),
               ("bitkilere gübre vermek", "gubre"), ("telefonu şarja takmak", "sarj"), ("yoga yapmak", "yoga"),
               ("taksi çağırmak", "taksi"), ("dişçiyi aramak", "disci"), ("su faturasını ödemek", "su fatura"),
               ("ilacın dozunu almak", "doz"), ("ütüyü kapatmak", "utu"), ("pasaport başvurusunu yapmak", "pasaport"),
               ("çamaşırları toplamak", "camasir"), ("anneannemi aramak", "anneanne"), ("market siparişini vermek", "market")]


def _is_kuru(is_: str) -> str:
    """'çiçekleri sulamak' -> 'çiçekleri sulamayı' (kuru cümle için)."""
    return is_[:-1] + ("yı" if is_.endswith("mak") else "yi")


def _bagil(rng) -> str:
    tur = rng.randrange(8)
    if tur == 0:
        return rng.choice(["yarım saat", "çeyrek saat"])
    if tur == 1:
        return f"{_yazi(rng.randint(1, 4))} buçuk saat"
    if tur == 2:
        return f"{rng.choice([5, 7, 12, 25, 35, 40, 50, 55, 75, 80, 100])} dakika"
    if tur == 3:
        return f"{_yazi(rng.choice([5, 10, 15, 25, 30, 40, 45, 50]))} dakika"
    if tur == 4:
        return f"{rng.randint(1, 3)} saat {rng.choice([10, 15, 20, 30, 40, 45])} dakika"
    if tur == 5:
        return f"{rng.choice([10, 15, 20, 30, 40, 50, 90, 120])} saniye"
    n = rng.randint(2, 9) if tur == 6 else rng.randint(2, 6)   # araç en çok 7 gün
    birim = "saat" if tur == 6 else "gün"
    return f"{rng.choice([str(n), _yazi(n)])} {birim}"


def _saat_soz(h: int, rng) -> str:
    return rng.choice([_yazi(h), str(h)])


def _cb_ifadesi(rng) -> str:
    """Çeyrek / buçuk / geçe / kala: 'öğleden sonra üç buçukta', 'akşam yediye çeyrek kala'."""
    parca, h = rng.choice([("sabah", rng.randint(6, 10)), ("öğleden sonra", rng.randint(1, 4)),
                           ("akşam", rng.randint(6, 10)), ("gece", rng.choice([10, 11, 12, 1, 2]))])
    tur = rng.randrange(4)
    if tur == 0:
        return f"{parca} {_saat_soz(h, rng)} buçukta"
    if tur == 1:
        return f"{parca} {_ekli(_saat_soz(h, rng), 'i')} {rng.choice(['çeyrek', 'çeyrek', 'on', 'yirmi', 'beş'])} geçe"
    if tur == 2:
        return f"{parca} {_ekli(_saat_soz(h + 1, rng), 'e')} {rng.choice(['çeyrek', 'çeyrek', 'on', 'yirmi'])} kala"
    s = rng.randint(13, 22)
    return rng.choice([f"{_ekli(_yazi(s), 'i')} çeyrek geçe", f"{_ekli(f'{s}.{rng.choice([15, 30, 45])}', 'de')}",
                       f"saat {_ekli(f'{s}:{rng.choice([15, 30, 45])}', 'de')}"])


def _duz_saat(rng) -> str:
    tur = rng.randrange(6)
    if tur == 0:
        return f"akşam {_ekli(str(rng.randint(6, 11)), 'de')}"
    if tur == 1:
        return f"sabah {_ekli(str(rng.randint(6, 11)), 'de')}"
    if tur == 2:
        return f"öğleden sonra {_ekli(str(rng.randint(1, 5)), 'de')}"
    if tur == 3:
        return rng.choice(["gece yarısı", "öğlen"])
    h, m = rng.randint(13, 23), rng.choice([5, 10, 20, 25, 35, 40, 50, 55])
    return f"saat {_ekli(f'{h}:{m:02d}', 'de')}" if tur == 4 else _ekli(f"{h}.{m:02d}", "de")


def _hat_yuva(rng, an, uret, tur_fn):
    is_, kok = rng.choice(_HAT_ISLERI)
    for _ in range(40):
        ifade = uret(rng)
        hedef = duz._hatirlatma(f"{ifade} {_is_kuru(is_)} hatırlat", an)
        if hedef and (hedef.get("saniye") or 0) <= 7 * 86400:
            break
    else:
        raise ValueError(f"çözülemeyen hatırlatma zamanı: {ifade}")
    return {"is": is_, "kok": kok, "ifade": ifade, "hedef": hedef, "aynen": [is_], "sayilar": sorted(_sayilar(ifade)),
            "etiket": {"zaman_turu": tur_fn(ifade)}}


def _yuva_bagil(rng, an):
    # "sonra"sız bileşik süre ("1 saat 40 dakika") yalnız ilk parçasıyla çözülür; yazara da "sonra"lı verilir
    return _hat_yuva(rng, an, lambda r: _bagil(r) + " sonra", lambda i: "bagil")


def _yuva_saat_ifadesi(rng, an):
    return _hat_yuva(rng, an, lambda r: _cb_ifadesi(r) if r.random() < 0.65 else _duz_saat(r),
                     lambda i: "ceyrek_bucuk" if re.search(r"buçuk|çeyrek|geçe|kala|[:.](15|30|45)\b", i) else "saat")


def _yuva_yarin_saat(rng, an):
    return _hat_yuva(rng, an, lambda r: f"{r.choice(['yarın', 'yarın', 'öbür gün'])} "
                                        f"{_duz_saat(r) if r.random() < 0.7 else _cb_ifadesi(r)}",
                     lambda i: "ceyrek_bucuk" if re.search(r"buçuk|çeyrek|geçe|kala", i) else "saat")


def _hat_beklenen(y, an, dunya):
    return B.spec(ilk=["schedule_task"], kontroller=[B.hatirlatma(**y["hedef"], mesajda=[y["kok"]])])


# schedule_task tek seferliktir: "her gün" gibi bir tekrar isteği başka bir davranış (reddetme ya da sorma) ister.
_HAT_TEKRAR = (r"\bher (gün|sabah|akşam|gece|hafta|saat|dakika|ay|pazartesi|salı|çarşamba|perşembe|cuma|cumartesi|"
               r"pazar)\b|düzenli|tekrarla|periyodik")
# Süre ("20 dakika sonra") varken arguman_duzelt öbür saat ve gün sözcüklerine bakmaz (süre kazanır): cümledeki
# ikinci bir zaman çelişkisi sessizce geçmesin diye bağıl ailelerde ayrıca aranır.
_HAT_EK_ZAMAN = (r"\b(bugün|yarın|öbür|ertesi|sabah|öğle\w*|akşam|gece|ikindi|pazartesi|salı|çarşamba|perşembe|"
                 r"cumartesi|pazar)\b|\d[:.]\d\d|\bsaat \d+'?(te|de|ta|da)\b")


def _ikinci_zaman(cumle: str) -> bool:
    """Bulunan saat ifadesi çıkarılınca cümlede ikinci bir saat ya da süre kalıyor mu ('... 7'de, ayrıca akşam yedide')."""
    s = duz.saat_bul(cumle)
    if not s:
        return False
    toks, ifade = duz.tokenler(cumle), s[3].split()
    for i in range(len(toks) - len(ifade) + 1):
        if toks[i:i + len(ifade)] == ifade:
            kalan = " ".join(toks[:i] + toks[i + len(ifade):])
            return bool(duz.saat_bul(kalan) or duz.sure_bul(kalan))
    return False


def _hat_dogrula(cumle, y) -> bool:
    if not (_temel(cumle, y) and _var(cumle, r"hatırlat|haber ver|uyar|söyle|bildir|alarm")
            and duz._hatirlatma(cumle, _an(y)) == y["hedef"]) or _var(cumle, _HAT_TEKRAR):
        return False
    if y.get("etiket", {}).get("zaman_turu") == "bagil":
        return not _var(cumle, _HAT_EK_ZAMAN)
    return not _ikinci_zaman(cumle)


def _hat_yonerge(y):
    return _yonerge(f"Kullanıcı {y['ifade']} için '{y['is']}' işini hatırlatma olarak kurduruyor. Zamanı bu ifadeyle "
                    "(aynı anlamda, sayıyı aynı biçimde) söyle; kimi mesaj emir, kimi rica olsun.", [y["is"], y["ifade"]],
                    "Başka saat, gün, süre ya da tekrar ('her gün') ekleme.")


def _hat_sablon(y, rng):
    return _bas(rng.choice([f"{y['ifade']} sonra" if re.search(r"(saat|dakika|saniye|gün)$", y["ifade"]) else y["ifade"]])
                + f" {_is_kuru(y['is'])} hatırlat")


for _ad, _adet, _yuva in (("hat_bagil", 60, _yuva_bagil), ("hat_saat_ifadesi", 60, _yuva_saat_ifadesi),
                          ("hat_yarin_saat", 30, _yuva_yarin_saat)):
    _aile(_ad, "hatirlatma", "arguman", _adet, _yuva, _hat_beklenen, _hat_yonerge, _hat_dogrula, _hat_sablon)


# ================================================================ DÖVİZ
_PARA_ADI = {"USD": ["dolar", "Amerikan doları"], "EUR": ["euro", "avro"], "GBP": ["sterlin", "İngiliz sterlini"],
             "JPY": ["Japon yeni"], "CHF": ["İsviçre frangı"], "RUB": ["ruble", "Rus rublesi"], "SAR": ["Suudi riyali"],
             "CNY": ["Çin yuanı", "yuan"], "CAD": ["Kanada doları"], "AUD": ["Avustralya doları"],
             "SEK": ["İsveç kronu"], "NOK": ["Norveç kronu"], "DKK": ["Danimarka kronu"], "KWD": ["Kuveyt dinarı"],
             "AED": ["dirhem"], "PLN": ["zloti"], "TRY": ["TL", "lira", "Türk lirası"]}
_SIK_PARA = ["USD", "EUR", "GBP", "USD", "EUR"]
_YABANCI_PARA = [k for k in _PARA_ADI if k != "TRY"]
_KUR_PARA = ["CAD", "AUD", "SEK", "NOK", "DKK", "KWD", "AED", "PLN", "SAR", "CNY", "CHF"]   # kuru 2 TL'den büyük
_YAZIYLA = ["bin beş yüz", "yarım milyon", "iki buçuk milyon", "yüz elli", "üç yüz", "iki bin", "yirmi beş bin",
            "dört yüz elli", "on bin", "bir milyon", "çeyrek milyon", "yedi yüz elli", "altı bin beş yüz", "seksen bin",
            "iki yüz", "bin iki yüz", "on iki bin", "kırk bin", "beş yüz", "elli bin", "üç buçuk milyon", "bin",
            "dokuz yüz", "on beş bin", "otuz bin", "iki yüz elli bin", "yüz bin", "altı yüz", "üç bin"]
_RAKAMLA = ["250", "500", "750", "1200", "2.500", "3000", "4500", "7.500", "10.000", "15000", "50 bin", "75 bin",
            "100 bin", "250.000", "1800", "6000", "20 bin", "35000"]
_ONDALIK = ["45,75", "12,5", "199,90", "7,25", "1.250,50", "3,5 milyon", "1,2 milyon", "89,99", "349,5", "18,40",
            "2.750,25", "64,8"]
_DOVIZ_RE = r"kaç|ne kadar|çevir|eder|hesapla|kur|karşılığ|yapar|tutar"


def _doviz_cifti(rng, yon):
    if yon == "try_hedef":
        return rng.choice(_SIK_PARA + _YABANCI_PARA), "TRY"
    if yon == "try_kaynak":
        return "TRY", rng.choice(_SIK_PARA + _YABANCI_PARA)
    return tuple(rng.sample(_SIK_PARA[:3] + _YABANCI_PARA, 2)) if rng.random() < 0.5 else \
        (rng.choice(_YABANCI_PARA), rng.choice(["USD", "EUR"]))


def _doviz_yuva_kur(rng, miktarlar, yonler: dict, yaziyla=None):
    for _ in range(100):
        yon = rng.choices(list(yonler), weights=list(yonler.values()))[0]
        kaynak, hedef = _doviz_cifti(rng, yon)
        if kaynak == hedef:
            continue
        yuzey = rng.choice(miktarlar) if miktarlar else None
        miktar = ti.sayi_coz(yuzey) if yuzey else None
        if (cevir(TEST_KURLARI, kaynak, hedef, miktar or 1) or 0) >= (10 if miktar else 2):
            break
    adlar = [rng.choice(_PARA_ADI[kaynak]), rng.choice(_PARA_ADI[hedef])]
    yaziyla = bool(yuzey) and not re.search(r"\d", yuzey) if yaziyla is None else yaziyla
    return {"kaynak": kaynak, "hedef": hedef, "miktar": miktar, "miktar_yuzey": yuzey, "para_adlari": adlar,
            "aynen": [yuzey] if yuzey else [adlar[0]], "sayilar": ["1"] if not yuzey else [], "yerler": adlar,
            "etiket": {"miktar_yaziyla": yaziyla, "yon": yon}}


_DOVIZ_TARIH = r"\b(dün|evvelki|geçen|geçtiğimiz|yarın|haftaya|gelecek|önümüzdeki|tarihli|tarihinde)\b"


def _doviz_dogrula(cumle, y) -> bool:
    # Araç yalnız güncel kuru verir: geçmiş ya da gelecek tarihli kur sorusu başka bir davranış (açıklama) ister
    if not _temel(cumle, y) or not _var(cumle, _DOVIZ_RE) or _var(cumle, _DOVIZ_TARIH):
        return False
    b = duz.doviz_bul(cumle)
    if not b or (b[1], b[2]) != (y["kaynak"], y["hedef"]):
        return False
    if y["miktar"] is None:
        return b[0] in (None, 1)
    return b[0] is not None and abs(float(b[0]) - y["miktar"]) <= 1e-6 * max(1, y["miktar"])


def _doviz_beklenen(y, an, dunya):
    return B.spec(ilk=["get_exchange_rate"], kontroller=[B.doviz(y["kaynak"], y["hedef"], y["miktar"], cevapta=True)])


def _doviz_yonerge(y):
    src, dst = y["para_adlari"]
    if y["miktar"] is None:
        gorev = f"Kullanıcı 1 {src} kaç {dst} ediyor, yani güncel kuru soruyor (miktar söylemeden)."
    else:
        gorev = f"Kullanıcı {y['miktar_yuzey']} {src} tutarının kaç {dst} ettiğini soruyor."
    return _yonerge(gorev + f" Para birimlerini Türkçe adıyla yaz ({src}, {dst}); kod (USD gibi) kullanma.",
                    y["aynen"] + y["para_adlari"], "Tutarı aynı biçimde yaz (yazıyla ise yazıyla); başka tutar, "
                                                   "para birimi ya da tarih ekleme.")


def _doviz_sablon(y, rng):
    src, dst = y["para_adlari"]
    tutar = f"{y['miktar_yuzey']} " if y["miktar_yuzey"] else ""
    return _bas(rng.choice([f"{tutar}{src} kaç {dst} eder?", f"{tutar}{src} kaç {dst} yapar?",
                            f"{tutar}{src} ne kadar {dst}?"]))


def _doviz_ailesi(ad, adet, miktarlar, yonler, yaziyla=None):
    _aile(ad, "doviz", "arguman", adet, lambda r, an: _doviz_yuva_kur(r, miktarlar, yonler, yaziyla), _doviz_beklenen,
          _doviz_yonerge, _doviz_dogrula, _doviz_sablon, tekil=lambda y: f"{y['kaynak']}>{y['hedef']}")


_doviz_ailesi("doviz_yaziyla", 45, _YAZIYLA, {"try_hedef": 0.7, "capraz": 0.2, "try_kaynak": 0.1})
_doviz_ailesi("doviz_try_kaynak", 35, _RAKAMLA + _YAZIYLA[:8], {"try_kaynak": 1.0})
_doviz_ailesi("doviz_ondalik", 15, _ONDALIK, {"try_hedef": 0.6, "try_kaynak": 0.2, "capraz": 0.2})
def _yuva_kur(rng, an):
    kaynak = rng.choice(_KUR_PARA)
    adlar = [rng.choice(_PARA_ADI[kaynak]), rng.choice(_PARA_ADI["TRY"])]
    return {"kaynak": kaynak, "hedef": "TRY", "miktar": None, "miktar_yuzey": None, "para_adlari": adlar,
            "aynen": [adlar[0]], "sayilar": ["1"], "yerler": adlar,
            "etiket": {"miktar_yaziyla": False, "yon": "try_hedef"}}


_aile("doviz_kur", "doviz", "arguman", 15, _yuva_kur, _doviz_beklenen, _doviz_yonerge, _doviz_dogrula, _doviz_sablon,
      tekil=lambda y: f"{y['kaynak']}>{y['hedef']}")


# ================================================================ MEDYA
# eylem: (yazara verilen istek, kuru cümlede fiil). Eş anlamlı fiiller serbest; arguman_duzelt'in tanımadığı
# biçimler eylemin anahtar sözcükleriyle kabul edilir.
_MEDYA = {
    "oynat_duraklat": ["durdur", "duraklat", "devam ettir", "kaldığı yerden devam ettir", "yeniden oynat"],
    "sonraki": ["sonrakine geç", "atla", "bir sonrakine geç", "diğerine geç"],
    "onceki": ["öncekine dön", "bir öncekini çal", "geri dön", "öncekini aç"],
    "ses_ac": ["sesi aç", "sesi artır", "sesi yükselt", "sesi bir kademe aç", "sesi bir tık yükselt"],
    "ses_kis": ["sesi kıs", "sesi azalt", "sesi düşür", "sesi bir kademe kıs"],
    "sessiz": ["sesi büsbütün kapat", "sessize al", "sustur", "sesi kapat"],
}
_MEDYA_KALIP = {"oynat_duraklat": r"durd|duraklat|\bdur\b|devam|oynat|başlat|play|pause",
                "sonraki": r"sonraki|atla|ileri|geç|diğer", "onceki": r"önceki|geri|evvelki",
                "ses_ac": r"ses\w*.*(aç|artır|arttır|yükselt|fazla|yüksek)", "ses_kis": r"ses\w*.*(kıs|azalt|düşür|alçalt)",
                "sessiz": r"sessiz|sustur|mute|ses\w*.*kapa"}
_MEDYA_NESNE = ["şarkı", "müzik", "video", "parça", "podcast"]
# Ses isteğinin yanında parça ya da oynatma işi: arguman_duzelt ses eylemine öncelik verir, ama cümle iki iş ister
_MEDYA_PARCA = r"sonraki|önceki|\batla\b|ileri\s+(geç|sar)|geri\s+(dön|sar)|durdur|duraklat|devam\s+et"


def _yuva_medya(eylemler):
    def yuva(rng, an):
        eylem = rng.choice(eylemler)
        nesne = rng.choice(_MEDYA_NESNE[:3] if eylem in ("sonraki", "onceki") else _MEDYA_NESNE)
        return {"eylem": eylem, "fiil": rng.choice(_MEDYA[eylem]), "nesne": nesne, "etiket": {"eylem": eylem}}
    return yuva


def _medya_dogrula(cumle, y) -> bool:
    if not _temel(cumle, y) or _var(cumle, r"spotify:|youtube'?(da|dan)? .*(ara|bul)|listele"):
        return False
    e = duz.medya_eylemi(cumle)
    celisen = [x for x, k in _MEDYA_KALIP.items() if x != y["eylem"] and x.startswith("ses") and re.search(k, _k(cumle))]
    if y["eylem"].startswith("ses") and (celisen or _var(cumle, _MEDYA_PARCA)):
        return False
    if y["eylem"] == "onceki" and _var(cumle, r"sonraki|\batla\b|ileri\s+(geç|sar|al)"):   # düzeltici öncekini seçer, istek çelişir
        return False
    return e == y["eylem"] or (e is None and _var(cumle, _MEDYA_KALIP[y["eylem"]]))


def _medya_yonerge(y):
    return _yonerge(f"Kullanıcı bilgisayarda çalmakta olan {y['nesne']} için kısa bir medya isteği veriyor: "
                    f"'{y['fiil']}' (aynı anlamda başka fiil de olur). Kimi mesaj tek sözcük gibi kısa, kimi rica olsun.",
                    ekleme="Şarkı, sanatçı, uygulama adı ya da sayı ekleme; başka bir medya işi isteme.")


def _medya_sablon(y, rng):
    nesne = _ekli(y["nesne"], "i")
    fiil = y["fiil"]
    return _bas(fiil if fiil.startswith("ses") or fiil == "sustur" else f"{nesne} {fiil}"
                if y["eylem"] == "oynat_duraklat" else f"{y['nesne']} {fiil}")


# Yuva yalnızca rng alır (sıra bilinmez): medya_ses'in üç eylemi rastgele bölüşülür. Sözleşme her eylem için en az
# 15 ister; 60 aday, bu tohumlarda üç eylemin de 15'i aşmasını sağlar (tek eylemlik ailelerin 18'i kadar).
for _ad, _eylemler, _adet in (("medya_oynat_duraklat", ["oynat_duraklat"], 18), ("medya_sonraki", ["sonraki"], 18),
                              ("medya_onceki", ["onceki"], 18), ("medya_ses", ["ses_ac", "ses_kis", "sessiz"], 60)):
    _aile(_ad, "medya", "arac_secimi", _adet, _yuva_medya(_eylemler),
          lambda y, an, d: B.spec(ilk=["media_control"], kontroller=[B.medya(y["eylem"])]),
          _medya_yonerge, _medya_dogrula, _medya_sablon)
