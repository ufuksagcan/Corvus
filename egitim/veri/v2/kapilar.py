"""Seçimden sonraki kapılar (TASARIM.md "Seçim ve kapılar"). Her kapı sonucu döndürür; çıkış koduna çevirmek ve
çıktıları yazmak sec.py'nin işidir (kapı kaybetse de önce bütün çıktılar yazılır).

    sizinti_kapisi   seçilen her kullanıcı mesajı (on_turlar dahil) zorlu/gizli teste benzemesin   -> atar, raporlar
    kalite_kapisi    boş/çok uzun hedef, Çince karakter, cevapta <tool_call>, bozuk başlangıç      -> atar, raporlar
    onek_kapisi      her çiftin istemi eğitim tarafındaki gibi yeniden kurulur, sha1 tutmalı       -> %0,5 üstü: kod 3
    dagilim_kapisi   sözleşmenin bütün taban/tavan hücreleri                                       -> eksik hücre: kod 2

Adaylar `sozlesme.Aday` biçimindedir (grup, anahtarlar, ciftler, vaka...).
"""
import re
import sys
from collections import Counter

import ortak
import sozlesme

MAX_HEDEF = 2500        # bundan uzun hedef eğitim örneği olmaz (kaba bir bozulma işareti)
ONEK_ESIGI = 0.005      # uyuşmayan istem payı bunu aşarsa eğitim güvenilmez (bicimlendir.ciftlerden_hazirla ile aynı)
_CINCE = re.compile("[぀-ヿ㐀-䶿一-鿿가-힯]")  # kana, Han, hangul

_BOZUK = None


def bozuk_deseni():
    """suzgec.BOZUK ('Cumhurbaşkan...' ile bozulan başlangıç). suzgec içe aktarılırken yola eski `turkce_ifade` kopyasını
    getirir; asistanın kendi kopyası (depo kökü) bozulmasın diye yol ve modül önbelleği eski haline döner."""
    global _BOZUK
    if _BOZUK is None:
        yol, ifade = list(sys.path), sys.modules.get("turkce_ifade")
        try:
            from suzgec import BOZUK
        finally:
            sys.path[:] = yol
            if ifade is not None:
                sys.modules["turkce_ifade"] = ifade
            else:
                sys.modules.pop("turkce_ifade", None)
        _BOZUK = BOZUK
    return _BOZUK


# ---------------------------------------------------------------- kalite
def cift_sorunlari(cift: dict) -> list[str]:
    hedef = cift.get("hedef") or ""
    sorun = []
    if not hedef.strip():
        sorun.append("bos_hedef")
    if len(hedef) > MAX_HEDEF:
        sorun.append("uzun_hedef")
    if _CINCE.search(hedef):
        sorun.append("cince")
    if cift.get("tur") == "cevap" and "<tool_call>" in hedef:
        sorun.append("cevapta_arac_cagrisi")
    if bozuk_deseni().search(hedef):  # istemde (kullanıcı ya da araç sonucunda) geçiyorsa meşru
        baglam = " ".join(str(m.get("content") or "") for m in cift.get("mesajlar") or [])
        if not bozuk_deseni().search(baglam):
            sorun.append("bozuk_baslangic")
    return sorun


def ciftler_sorunlari(ciftler: list[dict]) -> list[str]:
    return sorted({s for c in ciftler for s in cift_sorunlari(c)})


def kalite_kapisi(adaylar) -> tuple[list, list[dict]]:
    """(temiz, atilan): atilan satırı {"id", "sorunlar"}. Bir çifti bozuk vaka bütünüyle atılır."""
    temiz, atilan = [], []
    for a in adaylar:
        sorun = ciftler_sorunlari(a.ciftler)
        if sorun:
            atilan.append({"id": a.id, "sorunlar": sorun})
        else:
            temiz.append(a)
    return temiz, atilan


# ---------------------------------------------------------------- sızıntı
def aday_cumleleri(a) -> list[str]:
    """Adayın modele gösterilen kullanıcı mesajları: son mesaj, on_turlar, sabit geçmiş ve çiftlerin istemleri."""
    v = a.vaka
    metinler = [v.get("kullanici")] + list(v.get("on_turlar") or [])
    metinler += [m.get("content") for m in v.get("gecmis") or [] if m.get("role") == "user"]
    for c in a.ciftler:
        metinler += [m.get("content") for m in c.get("mesajlar") or [] if m.get("role") == "user"]
    gorulen, out = set(), []
    for m in metinler:
        if isinstance(m, str) and m.strip() and m not in gorulen:
            gorulen.add(m)
            out.append(m)
    return out


class SizintiDenetcisi:
    """`ortak.test_benzeri` ile aynı kararı verir, yalnız hızlı: tam karşılaştırmayı (difflib) önce harf çoklu kümesi
    sınırı (quick_ratio'nun kendisi; ratio onu aşamaz) ve uzunluk farkı eler. Cümle başına sonuç önbelleğe alınır."""

    def __init__(self, testler: list[str], esik: float = 0.85):
        self.testler, self.esik = list(testler), esik
        self.sayimlar = [(t, len(t), Counter(t)) for t in self.testler]
        self.onbellek = {}

    def benzer_mi(self, cumle: str) -> bool:
        if cumle not in self.onbellek:
            u = ortak.norm(cumle).strip()
            cu, adaylar = Counter(u), []
            for t, n, ct in self.sayimlar:
                if abs(len(u) - n) >= 15 and u != t:
                    continue
                ortak_harf = sum(min(v, ct[c]) for c, v in cu.items() if c in ct)
                if u == t or 2 * ortak_harf > self.esik * (len(u) + n):
                    adaylar.append(t)
            self.onbellek[cumle] = bool(adaylar) and ortak.test_benzeri(cumle, adaylar, self.esik)
        return self.onbellek[cumle]


def denetci_kur(testler) -> SizintiDenetcisi:
    return testler if isinstance(testler, SizintiDenetcisi) else SizintiDenetcisi(testler)


def sizinti_var_mi(a, testler) -> str | None:
    """Testlere benzeyen ilk kullanıcı mesajı (yoksa None). `testler`: cümle listesi ya da SizintiDenetcisi
    (adaylar arasında paylaşılırsa önbellek işe yarar)."""
    denetci = denetci_kur(testler)
    return next((m for m in aday_cumleleri(a) if denetci.benzer_mi(m)), None)


def sizinti_kapisi(adaylar, testler=None) -> tuple[list, list[dict]]:
    """(temiz, atilan): atilan satırı {"id", "cumle"}."""
    denetci = denetci_kur(ortak.test_cumleleri() if testler is None else testler)
    temiz, atilan = [], []
    for a in adaylar:
        cumle = sizinti_var_mi(a, denetci)
        if cumle:
            atilan.append({"id": a.id, "cumle": cumle})
        else:
            temiz.append(a)
    return temiz, atilan


# ---------------------------------------------------------------- önek tutarlılığı
def istem_kur(tokenizer, cift: dict, manifest: dict) -> str:
    """egitim/bicimlendir.cift_tokenlestir'in istemi kurduğu gibi: eğitim tarafı sha1'i aynı yoldan denetler."""
    mesajlar = [{"role": "system", "content": manifest["sistem_istemi"]}] + cift["mesajlar"]
    return tokenizer.apply_chat_template(mesajlar, tools=manifest["araclar"] if cift["araclar"] else None,
                                         tokenize=False, add_generation_prompt=True,
                                         enable_thinking=cift["dusunme"]) + cift["onek"]


def onek_kapisi(adaylar, manifest: dict, tokenizer, esik: float = ONEK_ESIGI) -> dict:
    """{"toplam", "uyusmayan": [{"id", "sira", "tur", "neden"}], "pay", "esik", "gecti"}."""
    toplam, kotu = 0, []
    for a in adaylar:
        for i, c in enumerate(a.ciftler):
            toplam += 1
            try:
                uyuyor = ortak.sha1(istem_kur(tokenizer, c, manifest)) == c.get("istem_sha1")
                neden = "sha1"
            except Exception as e:  # şablon bu mesaj dizisini kuramıyorsa eğitim de kuramaz
                uyuyor, neden = False, f"{type(e).__name__}: {e}"[:200]
            if not uyuyor:
                kotu.append({"id": a.id, "sira": i, "tur": c.get("tur"), "neden": neden})
    pay = len(kotu) / toplam if toplam else 0.0
    return {"toplam": toplam, "uyusmayan": kotu, "pay": pay, "esik": esik, "gecti": pay <= esik}


# ---------------------------------------------------------------- dağılım
def dagilim_kapisi(adaylar, soz: sozlesme.Sozlesme) -> dict:
    """{"hucreler", "basarisiz", "uyarilar", "gecti", "cift_say"}: basarisiz = eksik/fazla hücreler (yumuşak olmayan),
    uyarilar = yumuşak kuralların ihlalleri (çıkış kodunu etkilemez)."""
    adaylar = list(adaylar)
    cift_say = sum(len(a.ciftler) for a in adaylar)
    hucreler = sozlesme.degerlendir(soz, adaylar, cift_say)
    kotu = [h for h in hucreler if h["durum"] != "tamam"]
    basarisiz = [h for h in kotu if not h["yumusak"]]
    return {"hucreler": hucreler, "basarisiz": basarisiz, "uyarilar": [h for h in kotu if h["yumusak"]],
            "gecti": not basarisiz, "cift_say": cift_say}


def hucre_metni(h: dict) -> str:
    """Bir hücrenin tek satırlık okunur hali (rapor ve günlük)."""
    sinir = " ".join(f"{ad} {v}" for ad, v in (("en az", h["alt"]), ("en çok", h["ust"])) if v is not None)
    pay = f" (%{100 * h['pay']:.1f})" if h.get("pay") is not None and h["payda"] else ""
    return f"{h['ad']}: {h['say']}{pay}, {sinir or 'sınırsız'} -> {h['durum']}"
