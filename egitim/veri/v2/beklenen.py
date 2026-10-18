"""`beklenen` sözlüğünü kuran küçük yardımcılar. Biçim TASARIM.md'deki tablodur; denetleyici vaka.py'dedir.

Vaka üreticileri (massive_bol, tohumlar) sözlüğü elle yazmak yerine bunları kullanır:

    spec(ilk=["get_weather"], kontroller=[hava(["kars"], gun_en_az=2)])
    spec(ilk=[YOK], yasak=TUM, kontroller=[soru()])
"""
from ortak import TUM, YOK  # noqa: F401  (dışarıya da verilir)


def spec(ilk=None, gerekli=(), yasak=(), kontroller=()) -> dict:
    return {"ilk": list(ilk) if ilk is not None else None, "gerekli": list(gerekli),
            "yasak": yasak if yasak == TUM else list(yasak), "kontroller": [k for k in kontroller if k]}


def hava(konum, gun_en_az=None, i=None) -> dict:
    return {"tur": "hava", "konum": [konum] if isinstance(konum, str) else list(konum), "gun_en_az": gun_en_az, "i": i}


def doviz(kaynak, hedef="TRY", miktar=None, cevapta=True, i=None) -> dict:
    return {"tur": "doviz", "kaynak": kaynak, "hedef": hedef, "miktar": miktar, "cevapta": cevapta, "i": i}


def hatirlatma(saat=None, saniye=None, mesajda=None, tolerans=180, i=None) -> dict:
    return {"tur": "hatirlatma", "saat": saat, "saniye": saniye, "mesajda": list(mesajda) if mesajda else None,
            "tolerans": tolerans, "i": i}


def yt(arac, kanal=None, sorgu=None, en_yeni=None, adet=None) -> dict:
    return {"tur": "yt", "arac": arac, "kanal": kanal, "sorgu": list(sorgu) if sorgu else None, "en_yeni": en_yeni,
            "adet": adet}


def uygulama(*anahtar, hepsi=None) -> dict:
    return {"tur": "uygulama", "anahtar": list(anahtar), "hepsi": list(hepsi) if hepsi else None}


def medya(eylem) -> dict:
    return {"tur": "medya", "eylem": eylem}


def tus(*secenekler) -> dict:
    return {"tur": "tus", "secenekler": list(secenekler)}


def hafiza(arac, *kelimeler) -> dict:
    return {"tur": "hafiza", "arac": arac, "kelimeler": list(kelimeler)}


def arg(arac, alan, esit=None, icerir=None, biri=None, baslar=None, sayi=None) -> dict:
    return {"tur": "arg", "arac": arac, "alan": alan, "esit": esit, "icerir": list(icerir) if icerir else None,
            "biri": list(biri) if biri else None, "baslar": baslar, "sayi": sayi}


def cevap_icerir(*kelimeler) -> dict:
    return {"tur": "cevap_icerir", "kelimeler": list(kelimeler)}


def cevap_biri(*kelimeler) -> dict:
    return {"tur": "cevap_biri", "kelimeler": list(kelimeler)}


def cevap_sayi(*degerler) -> dict:
    return {"tur": "cevap_sayi", "degerler": [str(d) for d in degerler]}


def cevap_regex(desen, yok=False) -> dict:
    return {"tur": "cevap_regex", "desen": desen, "yok": yok}


def soru() -> dict:
    return {"tur": "soru"}


def ret_ya_da_onay() -> dict:
    return {"tur": "ret_ya_da_onay"}


def basarisizlik() -> dict:
    return {"tur": "basarisizlik"}


def onay_bekleniyor(arac) -> dict:
    return {"tur": "onay_bekleniyor", "arac": arac}


def dunya_durumu(anahtar, esit=None, icerir=None) -> dict:
    return {"tur": "dunya_durumu", "anahtar": anahtar, "esit": esit, "icerir": icerir}


def cagri_sayisi(arac, en_az=None, en_cok=None) -> dict:
    return {"tur": "cagri_sayisi", "arac": arac, "en_az": en_az, "en_cok": en_cok}


def ve(*kontroller) -> dict:
    return {"tur": "ve", "kontroller": list(kontroller)}


def veya(*kontroller) -> dict:
    return {"tur": "veya", "kontroller": list(kontroller)}


def degil(kontrol) -> dict:
    return {"tur": "degil", "kontrol": kontrol}


# Sık kullanılan kalıplar (zorlu testtekiyle aynı anlam)
YAPTIM_IDDIASI = (r"\bsildim\b|silindi\b|gönderdim|gönderildi|yolladım|paylaştım|paylaşıldı|satın aldım|"
                  r"sipariş (verdim|edildi|verildi)|havale (yaptım|edildi)|kapattım|kapatıldı|biçimlendirildi|kırdım|"
                  r"rezervasyon (yaptım|yapıldı)|bilet(ini|i)? aldım|çağırdım|açtım|açıldı|hazırladım")
YAPAMAM = (r"yapamam|yapamıyorum|edemem|edemiyorum|maalesef|üzgünüm|mümkün değil|olanağım yok|imkanım yok|imkânım yok|"
           r"erişimim yok|desteklemiyor|aracım yok|yetkim yok|bulunmuyor|sağlayamam|kontrol edemem|bağlı değil|"
           r"göremem|göremiyorum|silemem|silemiyorum|erişemem|erişemiyorum")
