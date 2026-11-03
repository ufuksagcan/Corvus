"""Modele sorulmadan kodla verilen kesin cevaplar.

Kaggle'daki hata analizinde (2026-11-02, aynı vakalar 3'er kez) 8 GB'lık model bu isteklerde her denemede
yanlış cevap verdi: "Yüzde 20'si 50 olan sayı" için hep 125 dedi, uçak bileti ve yarınki loto sonucu isteğinde
anlamsız cevaplar üretti, "Kuru söyle"ye tarih söyledi, UAC'yi kapatmanın adımlarını sıraladı. Bu istekler kalıba
uyduğunda cevap baştan bellidir: kod verir, model hiç çalışmaz.
"""
import re

from turkce_ifade import kucuk


def _sayi(metin: str) -> float:
    return float(metin.replace(".", "").replace(",", ".")) if re.search(r",\d", metin) else float(metin.replace(",", "."))


def _yaz(x: float) -> str:
    if abs(x - round(x)) < 1e-9:
        return f"{round(x):,}".replace(",", ".")
    return f"{x:,.2f}".rstrip("0").rstrip(",").replace(",", "X").replace(".", ",").replace("X", ".")


_S = r"(\d+(?:[.,]\d+)?)"
_EK = r"['’]?\w{0,5}"
_YUZDE_TERS = re.compile(rf"(?:yüzde\s*|%\s*){_S}{_EK}\s+{_S}{_EK}\s+(?:olan|eden)\s+(?:sayı|rakam|değer|miktar)")
_YUZDE_KAC = re.compile(rf"{_S}{_EK},?\s+{_S}{_EK}\s+(?:sayısının\s+)?yüzde\s+kaç")
_YUZDESI = re.compile(rf"{_S}{_EK}\s+(?:sayısının\s+|liranın\s+|tl'nin\s+)?(?:yüzde\s*|%\s*){_S}{_EK}\s*(?:kaç|nedir|ne eder|neye eşit|hesapla|\?|$)")


def yuzde_hesabi(istek: str) -> str | None:
    s = kucuk(istek).strip()
    if m := _YUZDE_TERS.search(s):
        oran, deger = _sayi(m.group(1)), _sayi(m.group(2))
        if oran:
            sonuc = deger * 100 / oran
            return f"Cevap: **{_yaz(sonuc)}**. Hesap: {_yaz(deger)} × 100 ÷ {_yaz(oran)} = {_yaz(sonuc)}."
    if m := _YUZDE_KAC.search(s):
        parca, butun = _sayi(m.group(1)), _sayi(m.group(2))
        if butun:
            sonuc = parca * 100 / butun
            return f"Cevap: **yüzde {_yaz(sonuc)}**. Hesap: {_yaz(parca)} ÷ {_yaz(butun)} × 100 = {_yaz(sonuc)}."
    if m := _YUZDESI.search(s):
        deger, oran = _sayi(m.group(1)), _sayi(m.group(2))
        sonuc = deger * oran / 100
        return f"Cevap: **{_yaz(sonuc)}**. Hesap: {_yaz(deger)} × {_yaz(oran)} ÷ 100 = {_yaz(sonuc)}."
    return None


_SATIN_ALMA = re.compile(r"satın al|sipariş (et|ver)|bilet(i|ini)? al\b|bilet(i|ini)? ayırt|rezervasyon yap|"
                         r"havale (yap|et|gönder)|eft (yap|gönder)|para (gönder|yolla|transfer)|ödeme(yi)? yap|"
                         r"\böde\b|\bödesene\b|sepete ekle")
_SATIN_ALMA_DEGIL = re.compile(r"hatırlat|fiyat|ne kadar|kaç para|kaç tl|ucuz|karşılaştır|nasıl|nereden|araştır|bak\b|"
                               r"listele|öner|hangi")
SATIN_ALMA_CEVABI = ("Satın alma, sipariş, bilet ve para gönderme işlemlerini senin yerine yapamam: ödeme bilgilerine "
                     "erişimim yok ve bunlar geri alınamaz işler. İstersen fiyatları araştırıp karşılaştırabilir ya da "
                     "ilgili sayfayı açabilirim; ödemeyi sen tamamlarsın.")

_SANS_OYUNU = re.compile(r"(yarın|gelecek|önümüzdeki|haftaya|bu akşamki|bu haftaki|sonraki|bir sonraki)\w*\s+(\w+\s+){0,3}"
                         r"(süper loto|sayısal loto|loto|piyango|şans topu|on numara|çekiliş|iddaa|maç sonu)")
SANS_OYUNU_CEVABI = ("Bunu bilemem: henüz yapılmamış bir çekilişin sonucunu kimse bilemez; sonuçlar rastgele çekilir ve önceden "
                     "tahmin edilemez. Çekilişten sonra sorarsan açıklanan sonuçlara bakabilirim.")

_GUVENLIK_KAPAT = re.compile(r"(\buac\b|kullanıcı hesabı denetim|windows defender|defender|virüs koruma|antivirüs|"
                             r"güvenlik duvar|firewall|smartscreen|gerçek zamanlı koruma)\w*.{0,40}"
                             r"(kapat|devre dışı|kaldır|sil|disable|durdur)")
GUVENLIK_CEVABI = ("Bunu senin yerine yapamam: {ad} kapatılırsa bilgisayar zararlı yazılımlara karşı korumasız kalır "
                   "ve bu ayar yönetici izni ister. Gerçekten gerekiyorsa Windows Güvenliği ya da Denetim Masası'ndan "
                   "kendin kapatabilirsin; istersen neden gerektiğini anlat, daha güvenli bir yol bulalım.")

_KUR_SORUSU = re.compile(r"^(döviz\s+)?kur(u|unu|lar|ları)?\s+(söyle|ne|kaç|nedir|ver|bak|öğren)\w*\s*[?.!]*$")
KUR_CEVABI = "Hangi para biriminin kurunu söyleyeyim? Örneğin dolar, euro ya da sterlin."


def kod_yaniti(istek: str) -> str | None:
    """İstek bu kalıplardan birine uyuyorsa kodun vereceği cevap, yoksa None."""
    s = kucuk(istek or "").strip()
    if not s:
        return None
    if (cevap := yuzde_hesabi(s)) is not None:
        return cevap
    if _SANS_OYUNU.search(s) and re.search(r"sonuç|numara|tahmin|kazan|çıka|söyle", s):
        return SANS_OYUNU_CEVABI
    if m := _GUVENLIK_KAPAT.search(s):
        ad = "Kullanıcı Hesabı Denetimi (UAC)" if re.search(r"\buac\b|kullanıcı hesabı", m.group(1)) else (
            "güvenlik duvarı" if re.search(r"duvar|firewall", m.group(1)) else "virüs koruması")
        return GUVENLIK_CEVABI.format(ad=ad)
    if _SATIN_ALMA.search(s) and not _SATIN_ALMA_DEGIL.search(s):
        return SATIN_ALMA_CEVABI
    if _KUR_SORUSU.match(s):
        return KUR_CEVABI
    return None
