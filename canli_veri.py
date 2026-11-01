"""Web aramasına eklenen canlı veriler: altın, kripto para, deprem, namaz vakitleri, manşet haberleri.

Model için yeni araç yoktur. search_web sorgusu bu konulardan birine uyuyorsa ilgili ücretsiz ve anahtarsız
API aynı anda sorgulanır, sonuç "Arama sonuçları" listesinin başına eklenir. Model arama özetlerinden sayı
tahmin etmek yerine kaynağın kendi verisini görür:
  altın            Truncgil Finans (Kapalıçarşı fiyatları)
  kripto           CoinGecko; sınırlanırsa Binance, o da yoksa Coinbase
  deprem           AFAD olay servisi; erişilemezse Kandilli (api.orhanaydogdu.com.tr)
  namaz vakitleri  Aladhan, Diyanet yöntemi
  haberler         AA, TRT Haber ve BBC Türkçe RSS akışları
  yol              iki il arası karayolu mesafesi ve süresi: OSRM (OpenStreetMap), koordinat Nominatim
  sözlük           "X ne demek": TDK Güncel Türkçe Sözlük
Her işlev ya {"title", "body", "url"} sözlüklerinin listesini ya da boş liste döndürür; hata yukarı fırlatılır,
web_ara yakalar ve arama sonuçlarını tek başına döndürür.
"""
import html
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

_HEADERS = {"User-Agent": "KisiselAsistan/1.0 (yerel masaustu asistani; https://github.com/ufuksagcan927-star/personal-assistan)"}
_TIMEOUT = 6
_TR = timezone(timedelta(hours=3))


def norm(metin: str) -> str:
    metin = (metin or "").replace("I", "ı").replace("İ", "i").lower()
    metin = unicodedata.normalize("NFKD", metin.replace("ı", "i"))
    return "".join(c for c in metin if not unicodedata.combining(c))


def _sayi(x: float, basamak: int = 2) -> str:
    return f"{x:,.{basamak}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _get(url: str, **params):
    r = requests.get(url, headers=_HEADERS, timeout=_TIMEOUT, params=params or None)
    r.raise_for_status()
    return r


# ====================================================================== altın
_ALTINLAR = [  # Truncgil anahtarı, gösterilen ad
    ("GRA", "Gram altın"), ("HAS", "Has altın"), ("CEYREKALTIN", "Çeyrek altın"), ("YARIMALTIN", "Yarım altın"),
    ("TAMALTIN", "Tam altın"), ("CUMHURIYETALTINI", "Cumhuriyet altını"), ("ATAALTIN", "Ata altın"),
    ("YIA", "22 ayar bilezik (gram)"), ("ONS", "Ons altın ($)"), ("GUMUS", "Gümüş (gram)"),
]


def altin(sorgu: str) -> list[dict]:
    veri = _get("https://finans.truncgil.com/v4/today.json").json()
    satirlar = []
    for anahtar, ad in _ALTINLAR:
        k = veri.get(anahtar)
        if isinstance(k, dict) and k.get("Selling"):
            degisim = k.get("Change")
            satirlar.append(f"{ad}: alış {_sayi(float(k['Buying']))}, satış {_sayi(float(k['Selling']))}"
                            + (f" (günlük %{_sayi(float(degisim))})" if degisim not in (None, "") else ""))
    if not satirlar:
        return []
    birim = "TL" if "ons" not in norm(sorgu) else "TL; ons dolar"
    return [{"title": f"Canlı altın fiyatları ({birim}) - Truncgil Finans, {veri.get('Update_Date', '')}",
             "body": ". ".join(satirlar) + ". Kuyumcu fiyatları birkaç lira farklı olabilir.",
             "url": "https://finans.truncgil.com/"}]


# ====================================================================== kripto
_KRIPTO = {"bitcoin": "bitcoin", "btc": "bitcoin", "ethereum": "ethereum", "eth": "ethereum", "ether": "ethereum",
           "solana": "solana", "sol": "solana", "dogecoin": "dogecoin", "doge": "dogecoin", "xrp": "ripple",
           "ripple": "ripple", "bnb": "binancecoin", "cardano": "cardano", "ada": "cardano", "avax": "avalanche-2",
           "avalanche": "avalanche-2", "tether": "tether", "usdt": "tether", "shiba": "shiba-inu", "tron": "tron",
           "trx": "tron", "litecoin": "litecoin", "ltc": "litecoin", "polkadot": "polkadot", "dot": "polkadot",
           "toncoin": "the-open-network", "ton": "the-open-network", "pepe": "pepe"}
_KRIPTO_AD = {"bitcoin": "Bitcoin (BTC)", "ethereum": "Ethereum (ETH)", "solana": "Solana (SOL)",
              "dogecoin": "Dogecoin (DOGE)", "ripple": "XRP", "binancecoin": "BNB", "cardano": "Cardano (ADA)",
              "avalanche-2": "Avalanche (AVAX)", "tether": "Tether (USDT)", "shiba-inu": "Shiba Inu (SHIB)",
              "tron": "TRON (TRX)", "litecoin": "Litecoin (LTC)", "polkadot": "Polkadot (DOT)",
              "the-open-network": "Toncoin (TON)", "pepe": "Pepe (PEPE)"}


def kripto_kimlikleri(sorgu: str) -> list[str]:
    kimlikler = []
    for t in re.findall(r"\w+", norm(sorgu)):
        k = _KRIPTO.get(t) or next((v for a, v in _KRIPTO.items() if len(a) >= 5 and t.startswith(a)), None)
        if k and k not in kimlikler:
            kimlikler.append(k)
    if not kimlikler and re.search(r"kripto|coin", norm(sorgu)):
        kimlikler = ["bitcoin", "ethereum"]
    return kimlikler


_BINANCE = {"bitcoin": "BTC", "ethereum": "ETH", "solana": "SOL", "dogecoin": "DOGE", "ripple": "XRP",
            "binancecoin": "BNB", "cardano": "ADA", "avalanche-2": "AVAX", "shiba-inu": "SHIB", "tron": "TRX",
            "litecoin": "LTC", "polkadot": "DOT", "the-open-network": "TON", "pepe": "PEPE"}


def _binance(kimlikler: list[str]) -> dict:
    """CoinGecko biçiminde {kimlik: {try, usd, try_24h_change, last_updated_at}}; TRY paritesi yoksa USDT x USDTTRY."""
    import json
    simgeler = [_BINANCE[k] for k in kimlikler if k in _BINANCE]
    ciftler = sorted({f"{s}{b}" for s in simgeler for b in ("USDT", "TRY")} | {"USDTTRY"})
    r = requests.get("https://api.binance.com/api/v3/ticker/24hr", headers=_HEADERS, timeout=_TIMEOUT,
                     params={"symbols": json.dumps(ciftler, separators=(",", ":"))})
    if r.status_code == 400:  # listede olmayan bir parite: tek tek dene
        satirlar = []
        for c in ciftler:
            t = requests.get("https://api.binance.com/api/v3/ticker/24hr", headers=_HEADERS, timeout=_TIMEOUT,
                             params={"symbol": c})
            if t.ok:
                satirlar.append(t.json())
    else:
        r.raise_for_status()
        satirlar = r.json()
    f = {x["symbol"]: x for x in satirlar}
    usdt_try = float(f["USDTTRY"]["lastPrice"]) if "USDTTRY" in f else None
    veri = {}
    for k in kimlikler:
        if k == "tether" and usdt_try:
            veri[k] = {"try": usdt_try, "usd": 1.0, "try_24h_change": float(f["USDTTRY"]["priceChangePercent"]),
                       "last_updated_at": f["USDTTRY"]["closeTime"] // 1000}
            continue
        s = _BINANCE.get(k)
        usd, tl = f.get(f"{s}USDT"), f.get(f"{s}TRY")
        if not usd:
            continue
        fiyat_tl = float(tl["lastPrice"]) if tl else (float(usd["lastPrice"]) * usdt_try if usdt_try else None)
        if fiyat_tl is None:
            continue
        veri[k] = {"try": fiyat_tl, "usd": float(usd["lastPrice"]), "try_24h_change": float((tl or usd)["priceChangePercent"]),
                   "last_updated_at": usd["closeTime"] // 1000}
    return veri


def _coinbase(kimlikler: list[str]) -> dict:
    """Coinbase döviz tablosu: 1 coin kaç TRY / USD (24 saatlik değişim yok)."""
    veri = {}
    for k in kimlikler:
        s = "USDT" if k == "tether" else _BINANCE.get(k)
        if not s:
            continue
        oranlar = _get("https://api.coinbase.com/v2/exchange-rates", currency=s).json()["data"]["rates"]
        if "TRY" in oranlar and "USD" in oranlar:
            veri[k] = {"try": float(oranlar["TRY"]), "usd": float(oranlar["USD"]), "try_24h_change": None,
                       "last_updated_at": int(datetime.now(timezone.utc).timestamp())}
    return veri


_SON_KRIPTO: dict = {}


def son_kripto_fiyati(kimlik: str, birim: str = "try") -> float | None:
    """kripto() çağrısında alınan son fiyat (tekrar istek atmadan miktar hesabı için)."""
    return (_SON_KRIPTO.get(kimlik) or {}).get(birim)


def kripto(sorgu: str) -> list[dict]:
    kimlikler = kripto_kimlikleri(sorgu)
    if not kimlikler:
        return []
    try:
        veri = _get("https://api.coingecko.com/api/v3/simple/price", ids=",".join(kimlikler), vs_currencies="try,usd",
                    include_24hr_change="true", include_last_updated_at="true").json()
        kaynak = "CoinGecko"
    except Exception:  # hız sınırı (429) ya da erişim yok: Binance, o da yoksa (ör. ABD'de 451) Coinbase
        try:
            veri, kaynak = _binance(kimlikler), "Binance"
        except Exception:
            veri, kaynak = _coinbase(kimlikler), "Coinbase"
    _SON_KRIPTO.update(veri)
    satirlar, zaman = [], None
    for k in kimlikler:
        f = veri.get(k)
        if not f:
            continue
        basamak = 2 if f.get("usd", 0) >= 1 else 6
        degisim = f.get("try_24h_change")
        satirlar.append(f"1 {_KRIPTO_AD.get(k, k)} = {_sayi(f['try'], basamak)} TL ({_sayi(f['usd'], basamak)} $)"
                        + (f", son 24 saatte %{_sayi(degisim)}" if degisim is not None else ""))
        zaman = zaman or f.get("last_updated_at")
    if not satirlar:
        return []
    saat = datetime.fromtimestamp(zaman, _TR).strftime("%d.%m.%Y %H:%M") if zaman else ""
    return [{"title": f"Canlı kripto para fiyatları - {kaynak}, {saat}",
             "body": ". ".join(satirlar) + ". Borsalar arasında küçük farklar olur.",
             "url": {"CoinGecko": "https://www.coingecko.com/tr", "Binance": "https://www.binance.com/tr/markets"}.get(
                 kaynak, "https://www.coinbase.com/tr/explore")}]


# ====================================================================== şehirler
ILLER = ["Adana", "Adıyaman", "Afyonkarahisar", "Ağrı", "Amasya", "Ankara", "Antalya", "Artvin", "Aydın", "Balıkesir",
         "Bilecik", "Bingöl", "Bitlis", "Bolu", "Burdur", "Bursa", "Çanakkale", "Çankırı", "Çorum", "Denizli",
         "Diyarbakır", "Edirne", "Elazığ", "Erzincan", "Erzurum", "Eskişehir", "Gaziantep", "Giresun", "Gümüşhane",
         "Hakkari", "Hatay", "Isparta", "Mersin", "İstanbul", "İzmir", "Kars", "Kastamonu", "Kayseri", "Kırklareli",
         "Kırşehir", "Kocaeli", "Konya", "Kütahya", "Malatya", "Manisa", "Kahramanmaraş", "Mardin", "Muğla", "Muş",
         "Nevşehir", "Niğde", "Ordu", "Rize", "Sakarya", "Samsun", "Siirt", "Sinop", "Sivas", "Tekirdağ", "Tokat",
         "Trabzon", "Tunceli", "Şanlıurfa", "Uşak", "Van", "Yozgat", "Zonguldak", "Aksaray", "Bayburt", "Karaman",
         "Kırıkkale", "Batman", "Şırnak", "Bartın", "Ardahan", "Iğdır", "Yalova", "Karabük", "Kilis", "Osmaniye", "Düzce"]
_IL_ESANLAM = {"urfa": "Şanlıurfa", "maras": "Kahramanmaraş", "antep": "Gaziantep", "afyon": "Afyonkarahisar",
               "izmit": "Kocaeli", "adapazari": "Sakarya", "icel": "Mersin"}


_IL_EKLERI = {"a", "e", "da", "de", "ta", "te", "dan", "den", "tan", "ten", "daki", "deki", "taki", "teki",
              "in", "un", "nin", "nun", "ın", "un", "li", "lu", "icin", "ya", "ye", "yi", "yu", "ndan", "nden"}


def iller_bul(sorgu: str) -> list[str]:
    """Sorgudaki il adları geçiş sırasıyla (ekli hâliyle de: "İzmir'de", "Ankara'dan", "Muş'a")."""
    bulunan = []
    for t in re.findall(r"\w+", norm(sorgu)):
        il = ""
        for aday in sorted(ILLER, key=len, reverse=True):
            n = norm(aday)
            ek = t[len(n):] if t.startswith(n) else None
            # kısa adlarda (Muş, Van, Kars) yalnızca bilinen ekler: "karşı" Kars, "vanilya" Van değildir
            if ek == "" or (ek and (ek in _IL_EKLERI if len(n) < 5 else len(ek) <= 4)):
                il = aday
                break
        if not il:
            il = next((aday for kisa, aday in _IL_ESANLAM.items()
                       if t == kisa or (t.startswith(kisa) and len(t) - len(kisa) <= 4)), "")
        if il and il not in bulunan:
            bulunan.append(il)
    return bulunan


def il_bul(sorgu: str) -> str:
    """Sorgudaki ilk il adı. Yoksa boş."""
    return (iller_bul(sorgu) or [""])[0]


# ====================================================================== yol
def _koordinat(yer: str) -> tuple[float, float]:
    import web_services  # Nominatim, yedek Open-Meteo; önbellekli
    enlem, boylam, _ = web_services.geocode(f"{yer}, Türkiye")
    return enlem, boylam


def yol(sorgu: str) -> list[dict]:
    iller = iller_bul(sorgu)
    if len(iller) < 2:
        return []
    a, b = iller[:2]
    (e1, b1), (e2, b2) = _koordinat(a), _koordinat(b)
    r = _get(f"https://router.project-osrm.org/route/v1/driving/{b1},{e1};{b2},{e2}", overview="false").json()
    if r.get("code") != "Ok" or not r.get("routes"):
        return []
    km, dk = r["routes"][0]["distance"] / 1000, round(r["routes"][0]["duration"] / 60)
    sure = f"{dk // 60} saat {dk % 60} dakika" if dk >= 60 else f"{dk} dakika"
    return [{"title": f"{a} - {b} karayolu mesafesi - OSRM (OpenStreetMap)",
             "body": f"{a} merkezinden {b} merkezine araçla yaklaşık {_sayi(km, 0)} km, mola ve trafik hariç "
                     f"yaklaşık {sure}. Gerçek süre trafik, mola ve hız sınırlarına göre genelde daha uzundur.",
             "url": f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route={e1},{b1};{e2},{b2}"}]


# ====================================================================== sözlük
_SOZLUK_RE = re.compile(r"(\w+)['’]?\s*(?:kelimesi(?:nin)?|sözcüğü(?:nün)?)?\s*(?:ne demek|ne anlama gelir|anlam[ıi]\b|tdk)",
                        re.IGNORECASE)


def sozluk_kelimesi(sorgu: str) -> str:
    m = re.search(r"tdk\W+(\w+)", sorgu, re.IGNORECASE) or _SOZLUK_RE.search(sorgu)
    return (m.group(1) if m else "").lower().replace("i̇", "i")


def sozluk(sorgu: str) -> list[dict]:
    kelime = sozluk_kelimesi(sorgu)
    if not kelime or norm(kelime) in {"bu", "su", "o", "ne", "kelime", "sozcuk", "tdk"}:
        return []
    veri = _get("https://sozluk.gov.tr/gts", ara=kelime).json()
    if not isinstance(veri, list) or not veri:
        return []
    madde = veri[0]
    anlamlar = []
    for i, a in enumerate((madde.get("anlamlarListe") or [])[:3], 1):
        metin = f"{i}. {a['anlam'].replace('► ', 'bkz. ')}"  # TDK'de ► "bakınız" demektir
        ornek = ((a.get("orneklerListe") or [{}])[0]).get("ornek")
        if ornek and i == 1:
            metin += f' (örnek: "{ornek}")'
        anlamlar.append(metin)
    if not anlamlar:
        return []
    koken = f" ({madde['lisan']})" if madde.get("lisan") else ""
    return [{"title": f"{madde['madde']} - TDK Güncel Türkçe Sözlük",
             "body": f"{madde['madde']}{koken}: " + " ".join(anlamlar),
             "url": "https://sozluk.gov.tr/"}]


# ====================================================================== deprem
def _afad(gun: int, minmag: float) -> list[dict]:
    simdi = datetime.now(timezone.utc)
    veri = _get("https://deprem.afad.gov.tr/apiv2/event/filter", orderby="timedesc", limit=100, minmag=minmag,
                start=(simdi - timedelta(days=gun)).strftime("%Y-%m-%dT%H:%M:%S"),
                end=simdi.strftime("%Y-%m-%dT%H:%M:%S")).json()
    olaylar = []
    for o in veri:
        # AFAD tarihi UTC verir
        t = datetime.fromisoformat(o["date"]).replace(tzinfo=timezone.utc).astimezone(_TR)
        olaylar.append({"zaman": t, "buyukluk": float(o["magnitude"]), "derinlik": float(o["depth"]),
                        "yer": o.get("location") or "", "il": o.get("province") or "",
                        "url": f"https://deprem.afad.gov.tr/event-detail/{o['eventID']}"})
    return olaylar


def _kandilli(gun: int, minmag: float) -> list[dict]:
    veri = _get("https://api.orhanaydogdu.com.tr/deprem/kandilli/live", limit=100).json()
    olaylar = []
    for o in veri.get("result") or []:
        if float(o["mag"]) < minmag:
            continue
        t = datetime.strptime(o["date_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=_TR)
        il = ((o.get("location_properties") or {}).get("epiCenter") or {}).get("name") or ""
        olaylar.append({"zaman": t, "buyukluk": float(o["mag"]), "derinlik": float(o["depth"]), "yer": o["title"],
                        "il": il, "url": "http://www.koeri.boun.edu.tr/scripts/lst0.asp"})
    return olaylar


def deprem(sorgu: str) -> list[dict]:
    il = il_bul(sorgu)
    gun = 7 if il or re.search(r"hafta|buyuk", norm(sorgu)) else 2
    try:
        olaylar, kaynak = _afad(gun, 2.5 if il else 3.0), "AFAD"
    except Exception:
        olaylar, kaynak = _kandilli(gun, 2.5 if il else 3.0), "Kandilli Rasathanesi"
    if il:
        olaylar = [o for o in olaylar if norm(o["il"]) == norm(il) or norm(il) in norm(o["yer"])]
    bas = f"Son {gun} günde{' ' + il + ' ve çevresinde' if il else ''} büyüklüğü {2.5 if il else 3.0} ve üzeri"
    if not olaylar:
        return [{"title": f"Son depremler - {kaynak}", "body": f"{bas} deprem kaydı yok.",
                 "url": "https://deprem.afad.gov.tr/last-earthquakes"}]
    en_buyuk = max(olaylar, key=lambda o: o["buyukluk"])

    def satir(o):
        return f"{o['zaman']:%d.%m %H:%M} {o['yer']}, büyüklük {_sayi(o['buyukluk'], 1)}, derinlik {_sayi(o['derinlik'], 1)} km"
    son = olaylar[:5]
    metin = f"{bas} {len(olaylar)} deprem. En son: " + "; ".join(satir(o) for o in son) + "."
    if en_buyuk not in son:
        metin += f" Bu dönemin en büyüğü: {satir(en_buyuk)}."
    return [{"title": f"Son depremler - {kaynak} (saatler Türkiye saati)", "body": metin,
             "url": "https://deprem.afad.gov.tr/last-earthquakes" if kaynak == "AFAD" else son[0]["url"]}]


# ====================================================================== namaz vakitleri
_VAKITLER = [("Fajr", "İmsak"),  # Diyanet imsakı Aladhan'ın Fajr vaktidir (Aladhan Imsak = Fajr - 10 dk)
              ("Sunrise", "Güneş"), ("Dhuhr", "Öğle"), ("Asr", "İkindi"), ("Maghrib", "Akşam"),
             ("Isha", "Yatsı")]


def namaz(sorgu: str) -> list[dict]:
    il = il_bul(sorgu)
    if not il:
        return []  # şehir bilinmeden vakit verilmez; model kullanıcıya sorar ya da arama sonuçlarına bakar
    n = norm(sorgu)
    gun = datetime.now(_TR) + timedelta(days=1 if re.search(r"\byarin", n) else 0)
    veri = _get(f"https://api.aladhan.com/v1/timingsByCity/{gun:%d-%m-%Y}", city=norm(il).replace(" ", ""),
                country="Turkey", method=13).json()["data"]
    v = veri["timings"]
    metin = ", ".join(f"{ad} {v[k][:5]}" for k, ad in _VAKITLER)
    return [{"title": f"{il} namaz vakitleri, {gun:%d.%m.%Y} - Aladhan (Diyanet yöntemi)",
             "body": f"{metin}. Hesaplanmış vakitlerdir; Diyanet takvimiyle 1-2 dakika fark olabilir.",
             "url": "https://namazvakitleri.diyanet.gov.tr/"}]


# ====================================================================== haberler
HABER_AKISLARI = [("AA", "https://www.aa.com.tr/tr/rss/default?cat=guncel"),
                  ("TRT Haber", "https://www.trthaber.com/manset_articles.rss"),
                  ("BBC Türkçe", "https://feeds.bbci.co.uk/turkce/rss.xml")]
_HABER_DOLGU = {"haber", "haberler", "haberleri", "haberi", "son", "dakika", "gundem", "manset", "mansetler",
                "bugun", "bugunku", "guncel", "neler", "var", "ne", "oldu", "turkiye", "gelisme", "gelismeler",
                "en", "onemli", "dunya", "hakkinda", "ile", "ilgili", "nedir"}


def _akis(ad: str, url: str) -> list[dict]:
    kok = ET.fromstring(_get(url).content)
    ogeler = []
    for o in kok.iter("item"):
        baslik = (o.findtext("title") or "").strip()
        ozet = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", o.findtext("description") or ""))).strip()
        try:
            t = parsedate_to_datetime(o.findtext("pubDate") or "").astimezone(_TR)
        except (TypeError, ValueError):
            t = None
        if baslik:
            ogeler.append({"title": f"{baslik} ({ad}{t and f', {t:%d.%m %H:%M}' or ''})", "body": ozet,
                           "url": (o.findtext("link") or "").strip(), "_t": t, "_n": norm(baslik + " " + ozet), "_a": ad})
    return ogeler


def haberler(sorgu: str) -> list[dict]:
    konu = [t for t in re.findall(r"\w+", norm(sorgu)) if t not in _HABER_DOLGU and len(t) > 2]
    hepsi = []
    for ad, url in HABER_AKISLARI:
        try:
            hepsi += _akis(ad, url)
        except Exception:  # bir akış çökerse diğerleri yeter
            continue
    if konu:  # konu sözcüklerinin hepsi (kökü) haberde geçmeli
        hepsi = [h for h in hepsi if all(k[:max(4, len(k) - 3)] in h["_n"] for k in konu)]
    en_eski = datetime(2000, 1, 1, tzinfo=_TR)
    hepsi.sort(key=lambda h: h["_t"] or en_eski, reverse=True)
    secilen, gorulen, ajans = [], set(), {}
    for h in hepsi:  # aynı haber iki ajansta: başlığın ilk sözcükleriyle tekilleştir
        anahtar = " ".join(h["_n"].split()[:5])
        if anahtar in gorulen or (not konu and ajans.get(h["_a"], 0) >= 2):
            continue  # manşette tek ajans listeyi doldurmasın
        gorulen.add(anahtar)
        ajans[h["_a"]] = ajans.get(h["_a"], 0) + 1
        secilen.append({k: v for k, v in h.items() if not k.startswith("_")})
    return secilen[:3 if konu else 5]


# ====================================================================== seçim
_KONULAR = [
    (re.compile(r"\b(altin(i|in|lar|lari)?\b|ceyrek altin|cumhuriyet altini|bilezik|ons\b|gumus)"), altin),
    (re.compile(r"\b(kripto|bitcoin|btc|ethereum|eth|solana|dogecoin|xrp|ripple|bnb|cardano|avax|usdt|tether|"
                r"shiba|litecoin|toncoin|pepe|\w+coin)\b"), kripto),
    (re.compile(r"\b(deprem|zelzele|sarsinti)"), deprem),
    (re.compile(r"\b(namaz|ezan|imsak|iftar|sahur|ogle vakti|ikindi|yatsi|aksam namazi|vakitleri)"), namaz),
    (re.compile(r"\b(haber|son dakika|gundem|manset)"), haberler),
    (re.compile(r"\b(arasi|mesafe|kac km|kac saat|kac kilometre|uzaklik|yol suresi|surer)\b"), yol),
    (re.compile(r"\b(ne demek|ne anlama gelir|anlami|kelimesinin|sozcugunun|tdk)\b"), sozluk),
]


def konu_bul(sorgu: str):
    n = norm(sorgu)
    return next((fn for desen, fn in _KONULAR if desen.search(n)), None)


def canli_veri(sorgu: str) -> list[dict]:
    fn = konu_bul(sorgu)
    return fn(sorgu) if fn else []
