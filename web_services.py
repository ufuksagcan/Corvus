"""İnternet servisleri: hava durumu (Open-Meteo), döviz kuru (Frankfurter / ExchangeRate-API),
YouTube arama ve oynatma (yt-dlp). Hiçbiri API anahtarı istemez.

Bunlar genel web aramasına göre çok daha güvenilirdir: model arama sonucu özetlerinden sayı
tahmin etmek yerine doğrudan yapılandırılmış veri alır.
"""
import functools
import os
import webbrowser
from datetime import datetime
from difflib import SequenceMatcher

import requests

import canli_veri
from screen_control import normalize
from youtube_sayfalari import YOUTUBE_SAYFALARI, youtube_sayfa_adi

_HEADERS = {"User-Agent": "KisiselAsistan/1.0 (yerel masaustu asistani)"}
_GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
_AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
_HAVA = {
    0: "açık", 1: "çoğunlukla açık", 2: "parçalı bulutlu", 3: "kapalı", 45: "sisli", 48: "kırağılı sis",
    51: "hafif çisenti", 53: "çisenti", 55: "yoğun çisenti", 56: "dondurucu çisenti", 57: "dondurucu çisenti",
    61: "hafif yağmurlu", 63: "yağmurlu", 65: "şiddetli yağmurlu", 66: "dondurucu yağmur", 67: "dondurucu yağmur",
    71: "hafif kar yağışlı", 73: "kar yağışlı", 75: "yoğun kar yağışlı", 77: "kar taneli",
    80: "hafif sağanak yağışlı", 81: "sağanak yağışlı", 82: "şiddetli sağanak yağışlı",
    85: "kar sağanaklı", 86: "yoğun kar sağanaklı", 95: "gök gürültülü fırtına", 96: "dolulu fırtına", 99: "dolulu fırtına",
}
_PARA = {
    "dolar": "USD", "amerikan doları": "USD", "euro": "EUR", "avro": "EUR", "sterlin": "GBP", "pound": "GBP",
    "lira": "TRY", "tl": "TRY", "türk lirası": "TRY", "yen": "JPY", "frank": "CHF", "isviçre frangı": "CHF",
    "ruble": "RUB", "yuan": "CNY", "riyal": "SAR", "kanada doları": "CAD", "avustralya doları": "AUD",
}


# ---------------- Hava durumu ----------------
@functools.lru_cache(maxsize=64)
def geocode(konum: str) -> tuple[float, float, str]:
    """Yer adını koordinata çevirir. OpenStreetMap ilçe ve mahalle düzeyinde doğru sonuç verir
    ("Kadıköy" -> İstanbul); Open-Meteo'nun kendi servisi yedektir."""
    try:
        r = requests.get("https://nominatim.openstreetmap.org/search", headers=_HEADERS, timeout=10,
                         params={"q": konum, "format": "jsonv2", "limit": 1, "accept-language": "tr"})
        r.raise_for_status()
        if r.json():
            hit = r.json()[0]
            parts = [p.strip() for p in hit["display_name"].split(",")]
            label = ", ".join(p for p in parts if "Bölgesi" not in p and not p.isdigit())[:80]
            return float(hit["lat"]), float(hit["lon"]), label
    except requests.RequestException:
        pass
    r = requests.get("https://geocoding-api.open-meteo.com/v1/search", timeout=10,
                     params={"name": konum.split(",")[0], "count": 1, "language": "tr"})
    r.raise_for_status()
    results = r.json().get("results")
    if not results:
        raise LookupError(f"'{konum}' diye bir yer bulunamadı")
    hit = results[0]
    return hit["latitude"], hit["longitude"], ", ".join(filter(None, [hit["name"], hit.get("admin1"), hit.get("country")]))


def weather(konum: str, gun: int = 1) -> str:
    lat, lon, label = geocode(konum.strip())
    gun = max(1, min(gun, 7))
    r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=15, params={
        "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": gun,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                 "precipitation_sum,wind_speed_10m_max",
    })
    r.raise_for_status()
    data = r.json()
    c, d = data["current"], data["daily"]
    lines = [f"{label} (kaynak: Open-Meteo)",
             f"Şu an: {c['temperature_2m']:.0f} °C (hissedilen {c['apparent_temperature']:.0f} °C), "
             f"{_HAVA.get(c['weather_code'], 'bilinmiyor')}, nem %{c['relative_humidity_2m']}, "
             f"rüzgâr {c['wind_speed_10m']:.0f} km/sa"]
    for i, tarih in enumerate(d["time"]):
        t = datetime.fromisoformat(tarih)
        ad = "Bugün" if i == 0 else "Yarın" if i == 1 else _GUNLER[t.weekday()]
        olasilik = d["precipitation_probability_max"][i]
        lines.append(
            f"{ad} ({t.day} {_AYLAR[t.month - 1]}): {d['temperature_2m_min'][i]:.0f}-{d['temperature_2m_max'][i]:.0f} °C, "
            f"{_HAVA.get(d['weather_code'][i], 'bilinmiyor')}, yağış olasılığı %{olasilik if olasilik is not None else '?'}"
            f" ({d['precipitation_sum'][i]:.1f} mm), rüzgâr en çok {d['wind_speed_10m_max'][i]:.0f} km/sa")
    return "\n".join(lines)


# ---------------- Döviz ----------------
def _currency_code(text: str) -> str:
    key = text.strip().lower().replace("İ", "i")
    return _PARA.get(key, text.strip().upper())


def exchange(kaynak: str, hedef: str = "TRY", miktar: float = 1) -> str:
    src, dst = _currency_code(kaynak), _currency_code(hedef or "TRY")
    if src in ("XAU", "ALTIN", "GRAM ALTIN") or dst in ("XAU", "ALTIN"):
        return "Altın fiyatı bu servisle alınamıyor; search_web ile 'gram altın fiyatı' araması yap."
    kripto = canli_veri.kripto_kimlikleri(kaynak) if canli_veri.konu_bul(kaynak) is canli_veri.kripto else []
    if kripto:  # kur servislerinde kripto yok ya da güncel değil: CoinGecko
        sonuc = canli_veri.kripto(kaynak)
        if sonuc:
            metin = f"{sonuc[0]['body']} (kaynak: {sonuc[0]['title'].split(' - ', 1)[1]})"
            fiyat = canli_veri.son_kripto_fiyati(kripto[0], "usd" if dst == "USD" else "try")
            if miktar != 1 and fiyat:
                metin = (f"{_tr_number(miktar)} {kaynak.strip().upper()} = {_tr_number(miktar * fiyat)} "
                         f"{'USD' if dst == 'USD' else 'TRY'}. " + metin)
            return metin
    try:
        r = requests.get("https://api.frankfurter.app/latest", timeout=10,
                         params={"from": src, "to": dst, "amount": miktar})
        r.raise_for_status()
        data = r.json()
        value, date, source = data["rates"][dst], data["date"], "Avrupa Merkez Bankası (Frankfurter)"
    except (requests.RequestException, KeyError):
        r = requests.get(f"https://open.er-api.com/v6/latest/{src}", timeout=10)
        r.raise_for_status()
        data = r.json()
        if data.get("result") != "success" or dst not in data.get("rates", {}):
            return f"{src}/{dst} kuru bulunamadı. Para birimi kodlarını kontrol et (ör. USD, EUR, TRY)."
        value = data["rates"][dst] * miktar
        date, source = data.get("time_last_update_utc", "")[:16], "ExchangeRate-API"
    return (f"{_tr_number(miktar)} {src} = {_tr_number(value)} {dst} (tarih: {date}, kaynak: {source}; "
            "günlük referans kurudur, bankaların alış-satış fiyatları biraz farklıdır)")


def _tr_number(x: float) -> str:
    digits = 0 if float(x).is_integer() and abs(x) >= 1 else 4 if abs(x) < 10 else 2
    return f"{x:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------------- YouTube ----------------
_YDL_OPTS = {"quiet": True, "no_warnings": True, "skip_download": True, "extract_flat": True,
             "extractor_args": {"youtube": {"lang": ["tr"]}}}


def _ydl(url: str, **extra) -> dict:
    import yt_dlp
    with yt_dlp.YoutubeDL({**_YDL_OPTS, **extra}) as ydl:
        return ydl.extract_info(url, download=False) or {}


def _word_match(word: str, words: list[str]) -> float:
    """Türkçe ekleri tolere eder: 'japonya' ~ 'japon', 'japonlar' (ortak kök en az 4-5 harf)."""
    best = 0.0
    for other in words:
        if other == word:
            return 1.0
        common = len(os.path.commonprefix([word, other]))
        if common >= 5 or (common >= 4 and min(len(word), len(other)) == common):
            best = max(best, 0.8)
    return best


def _similarity(a: str, b: str) -> float:
    """a'nın (aranan) b'ye (başlık/kanal adı) ne kadar uyduğu, 0-1 arası."""
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return 0.0
    if a in b:
        return 1.0
    words_a, words_b = a.split(), b.split()
    overlap = sum(_word_match(w, words_b) for w in words_a) / len(words_a)
    return max(overlap, SequenceMatcher(None, a, b).ratio())


def _video(entry: dict, channel: str = "") -> dict:
    return {"id": entry.get("id"), "title": entry.get("title") or "", "channel": entry.get("channel") or channel,
            "channel_url": entry.get("channel_url") or "", "duration": entry.get("duration"),
            "url": f"https://www.youtube.com/watch?v={entry.get('id')}"}


def _search(query: str, n: int = 8) -> list[dict]:
    return [_video(e) for e in _ydl(f"ytsearch{n}:{query}").get("entries", []) if e.get("id")]


@functools.lru_cache(maxsize=32)
def _find_channel(kanal: str) -> tuple[str, str] | None:
    """Kanal adını (ör. 'Barış Özcan', 'barisozcan') kanalın adresine çevirir."""
    best, best_score = None, 0.0
    for video in _search(kanal, 10):
        score = _similarity(kanal, video["channel"])
        if score > best_score and video["channel_url"]:
            best, best_score = (video["channel"], video["channel_url"]), score
    return best if best_score >= 0.6 else None


def _channel_videos(channel_url: str, n: int = 30) -> list[dict]:
    info = _ydl(channel_url.rstrip("/") + "/videos", playlistend=n)
    return [_video(e, info.get("channel") or "") for e in info.get("entries", []) if e.get("id")]


def _format_duration(seconds) -> str:
    if not seconds:
        return "?"
    seconds = int(seconds)
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _format(video: dict) -> str:
    # Görüntülenme sayısı yazılmıyor: yt-dlp Türkçe sayfalardaki "1,1 Mn" gibi değerleri yanlış okuyor.
    return f"'{video['title']}' — {video['channel']} ({_format_duration(video['duration'])}) {video['url']}"


def youtube_candidates(sorgu: str = "", kanal: str = "", en_yeni: bool = False) -> tuple[list[dict], str]:
    """(uygun videolar en iyisi başta, not) döndürür."""
    sorgu, kanal = (sorgu or "").strip(), (kanal or "").strip()
    if not kanal:
        if not sorgu:
            return [], "Ne arayacağımı söyleyin: video adı, konusu ya da kanal adı."
        return _search(sorgu), ""
    channel = _find_channel(kanal)
    if channel is None:
        return _search(f"{kanal} {sorgu}".strip()), f"'{kanal}' adında bir kanal bulamadım; genel arama sonuçları:"
    name, url = channel
    videos = _channel_videos(url)
    if en_yeni or not sorgu:
        return videos, f"{name} kanalının en yeni videoları (en yeniden eskiye):"
    # Kanalın son videolarına ek olarak eski videolar için kanal adıyla arama yapılır.
    pool = {v["id"]: v for v in videos}
    for v in _search(f"{name} {sorgu}"):
        if _similarity(name, v["channel"]) >= 0.8:
            pool.setdefault(v["id"], v)
    scored = sorted(((_similarity(sorgu, v["title"]), v) for v in pool.values()), key=lambda x: x[0], reverse=True)
    relevant = [v for score, v in scored if score >= 0.5]
    if relevant:
        return relevant, f"{name} kanalında '{sorgu}' için bulunanlar:"
    return [v for _, v in scored], f"{name} kanalında '{sorgu}' ile tam eşleşen video bulamadım; en yakınlar:"


def youtube_search(sorgu: str = "", kanal: str = "", adet: int = 8) -> str:
    # "Son 3 videoyu listele" isteğinde model 8 videoluk listeden rastgele üçünü seçiyordu: adet kadar döner.
    videos, note = youtube_candidates(sorgu, kanal)
    if not videos:
        return note or "Video bulunamadı."
    shown = videos[:max(1, min(adet, 8))]
    return "\n".join(filter(None, [note, *(f"{i}. {_format(v)}" for i, v in enumerate(shown, 1))]))


def youtube_play(sorgu: str = "", kanal: str = "", en_yeni: bool = False) -> str:
    videos, note = youtube_candidates(sorgu, kanal, en_yeni)
    if not videos:
        return note or "Oynatılacak video bulunamadı."
    video = videos[0]
    from screen_control import FocusGuard, bring_browser_to_front
    guard = FocusGuard()
    webbrowser.open(video["url"])
    bring_browser_to_front(guard=guard)  # sekme görünür olsun ama kullanıcının odağı kendi penceresinde kalsın
    others = "; ".join(f"'{v['title']}'" for v in videos[1:4])
    return f"Tarayıcıda oynatılıyor: {_format(video)}" + (f"\nDiğer adaylar: {others}" if others else "")


# ---------------- YouTube sayfaları (ekran kontrolü olmadan, doğrudan adresle) ----------------
_YT = "https://www.youtube.com"


def youtube_page(sayfa: str = "", kanal: str = "", sorgu: str = "") -> str:
    """YouTube'un bir bölümünü (ana sayfa, abonelikler, geçmiş...), bir kanalı ya da arama sonuçlarını tarayıcıda açar."""
    from urllib.parse import quote_plus
    anahtar = youtube_sayfa_adi(sayfa)
    if not anahtar:
        anahtar = "kanal" if kanal else "arama" if sorgu else "ana_sayfa"
    if anahtar == "kanal":
        if not kanal:
            return "Hangi kanalı açayım?"
        bulunan = _find_channel(kanal.strip())
        if bulunan:
            ad, url = bulunan
        else:
            ad, url = f"'{kanal}' araması", f"{_YT}/results?search_query={quote_plus(kanal)}&sp=EgIQAg%3D%3D"
        etiket = f"{ad} kanalı"
    elif anahtar == "arama":
        if not sorgu:
            return "YouTube'da ne arayayım?"
        url, etiket = f"{_YT}/results?search_query={quote_plus(sorgu)}", f"'{sorgu}' arama sonuçları"
    else:
        yol, etiket = YOUTUBE_SAYFALARI[anahtar]
        url = _YT + yol
    from screen_control import FocusGuard, bring_browser_to_front
    guard = FocusGuard()
    webbrowser.open(url)
    bring_browser_to_front(guard=guard)
    return f"YouTube'da açıldı: {etiket} ({url})"
