"""YouTube bölümlerinin adresleri ve modelin yazdığı bölüm adının çözülmesi (ağır kütüphane içe aktarmaz)."""
import re
import unicodedata


def normalize(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "ı").lower()
    text = text.translate(str.maketrans("çğıöşü", "cgiosu"))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


YOUTUBE_SAYFALARI = {
    "ana_sayfa": ("/", "Ana sayfa"),
    "abonelikler": ("/feed/subscriptions", "Abonelikler (abone olunan kanalların yeni videoları)"),
    "kanallarim": ("/feed/channels", "Abone olunan kanalların listesi"),
    "gecmis": ("/feed/history", "İzleme geçmişi"),
    "daha_sonra_izle": ("/playlist?list=WL", "Daha sonra izle listesi"),
    "begenilenler": ("/playlist?list=LL", "Beğenilen videolar"),
    "oynatma_listeleri": ("/feed/playlists", "Oynatma listeleri"),
    "siz": ("/feed/you", "Siz (kütüphane)"),
    "shorts": ("/shorts", "Shorts"),
    "trendler": ("/feed/trending", "Trendler / Keşfet"),
}
_SAYFA_ESANLAM = {
    "ana": "ana_sayfa", "anasayfa": "ana_sayfa", "home": "ana_sayfa", "baslangic": "ana_sayfa",
    "abonelik": "abonelikler", "aboneler": "abonelikler", "subscriptions": "abonelikler", "abone": "abonelikler",
    "kanallar": "kanallarim", "gecmis": "gecmis", "gecmisim": "gecmis", "history": "gecmis", "izleme gecmisi": "gecmis",
    "sonra izle": "daha_sonra_izle", "watch later": "daha_sonra_izle", "begendiklerim": "begenilenler",
    "begenilen videolar": "begenilenler", "liked": "begenilenler", "listeler": "oynatma_listeleri",
    "playlist": "oynatma_listeleri", "kutuphane": "siz", "you": "siz", "short": "shorts", "trend": "trendler",
    "kesfet": "trendler", "explore": "trendler",
}


def youtube_sayfa_adi(sayfa: str) -> str:
    """Modelin yazdığı sayfa adını anahtara çevirir ('Ana Sayfa' -> 'ana_sayfa'); bilinmiyorsa ''."""
    k = normalize(sayfa or "").replace("_", " ").strip()
    if k.replace(" ", "_") in YOUTUBE_SAYFALARI or k in ("kanal", "arama"):
        return k.replace(" ", "_")
    if k in _SAYFA_ESANLAM:
        return _SAYFA_ESANLAM[k]
    if re.search(r"\bkanal\b|\bkanali\b|\bkanalina\b", k):
        return "kanal"
    if re.search(r"\bara(ma)?\b", k):
        return "arama"
    return next((v for e, v in _SAYFA_ESANLAM.items() if re.search(rf"\b{e}", k)), "")
