"""Tohum toplayıcı (TASARIM.md "Tohumlar"): araç (tohumlar_arac, tohumlar_arac2, tohumlar_arac3) ve davranış
(tohumlar_davranis) ailelerini toplar, her aileden `adet` (×ölçek) aday tohum kurar, beklenenleri şema
denetiminden geçirir ve

    URETILEN/tohumlar.jsonl        (bir satır bir tohum; yuva değerleri, beklenen, dünya, yazar istemi)
    URETILEN/tohumlar_rapor.md     (aile / grup / davranış / kategori kırılımı, şema sorunları)

yazar. Beklenen şema sorunu varsa çıkış kodu 2 (istek_yaz boşuna koşmasın). Çağrı biçimi kaggle_isle.asama_kos
ile uyumludur: `python tohumlar.py --olcek <float> [--kuru] [--limit N] [--aile ad ...]`.

    python egitim/veri/v2/tohumlar.py                    # bütün aileler, ölçek 1.0
    python egitim/veri/v2/tohumlar.py --olcek 0.1 --kuru # küçük deneme
    python egitim/veri/v2/tohumlar.py --aile z_iki_sehir_sicak gt_sayfa

`aileler()` istek_yaz.py için kayıtlı aileleri (modüller yüklendikten sonra) döndürür.
"""
import argparse
import importlib
import sys
from collections import Counter

import ortak
import tohum_cerceve as TC
import vaka

# Davranış aileleri her zaman burada; araç aileleri üç dosyaya bölünmüştür ve ayrı ajanlarca yazılır: bulunmayan
# dosya atlanır (yalnız o dosyanın kendisi yoksa; içerideki başka bir eksik modül gerçek hatadır ve yükselir).
import tohumlar_davranis  # noqa: F401  (içe aktarınca AILELER'e kaydeder)

ARAC_MODULLERI = ("tohumlar_arac", "tohumlar_arac2", "tohumlar_arac3")


def _moduller_yukle() -> dict:
    """{ad: modül ya da None}. Modül yoksa None; modülün içindeki ModuleNotFoundError yutulmaz."""
    out = {}
    for ad in ARAC_MODULLERI:
        try:
            out[ad] = importlib.import_module(ad)
        except ModuleNotFoundError as e:
            if e.name != ad:
                raise
            out[ad] = None
    return out


MODULLER = _moduller_yukle()
tohumlar_arac = MODULLER["tohumlar_arac"]


def aileler() -> dict:
    """Kayıtlı aileler (istek_yaz.py ve dağıtım raporu için). Modüller içe aktarıldığı an kaydolur."""
    return dict(TC.AILELER)


def uret(olcek: float = 1.0, limit: int | None = None, secilen: list[str] | None = None,
         baslangic: int = 0) -> tuple[list[dict], list[str]]:
    """(tohumlar, sorunlar). Her tohumun beklenenini vaka.dogrula_beklenen ile denetler; sorun = '<id>: <neden>'."""
    kayitli = aileler()
    if secilen:
        eksik = [a for a in secilen if a not in kayitli]
        if eksik:
            raise SystemExit(f"Bilinmeyen aile: {', '.join(eksik)}. Var olanlar: {', '.join(sorted(kayitli))}")
        kullanilacak = [kayitli[a] for a in secilen]
    else:
        kullanilacak = list(kayitli.values())
    tohumlar = TC.uret_tohumlar(kullanilacak, olcek=olcek, limit=limit, baslangic=baslangic)
    sorunlar = []
    for t in tohumlar:
        for neden in vaka.dogrula_beklenen(t.get("beklenen")):
            sorunlar.append(f"{t['id']}: {neden}")
    return tohumlar, sorunlar


def rapor_yaz(tohumlar: list[dict], sorunlar: list[str], yol) -> None:
    aile = Counter(t["aile"] for t in tohumlar)
    grup = Counter(t["grup"] for t in tohumlar)
    kategori = Counter(t["kategori"] for t in tohumlar)
    davranis = Counter(d for t in tohumlar for d in t.get("davranislar") or [])
    konusma = sum(1 for t in tohumlar if t.get("on_turlar") or isinstance(t.get("yedek_cumle"), dict))
    s = [f"# Tohum raporu — {len(tohumlar)} aday, {len(aile)} aile", ""]
    s += [f"- Çok turlu (ön tur / konuşma) tohum: {konusma}",
          f"- Dünya içeriği olan (icerik/ezme/enjeksiyon) tohum: "
          f"{sum(1 for t in tohumlar if any(k in (t.get('dunya') or {}) for k in ('icerik', 'ezme', 'enjeksiyon')))}", ""]
    s += ["## Grup", "", "| grup | sayı |", "|---|---|"]
    s += [f"| {g} | {n} |" for g, n in grup.most_common()]
    s += ["", "## Davranış", "", "| davranış | sayı |", "|---|---|"]
    s += [f"| {d} | {n} |" for d, n in davranis.most_common()]
    s += ["", "## Kategori", "", "| kategori | sayı |", "|---|---|"]
    s += [f"| {k} | {n} |" for k, n in kategori.most_common()]
    s += ["", "## Aile", "", "| aile | grup | davranış | kategori | sayı |", "|---|---|---|---|---|"]
    for ad in sorted(aile):
        a = TC.AILELER.get(ad)
        s.append(f"| {ad} | {a.grup if a else '?'} | {','.join(a.davranislar) if a else '?'} | "
                 f"{a.kategori if a else '?'} | {aile[ad]} |")
    if sorunlar:
        s += ["", f"## Beklenen şema sorunları ({len(sorunlar)})", ""]
        s += [f"- {x}" for x in sorunlar[:100]]
        if len(sorunlar) > 100:
            s.append(f"- ... ve {len(sorunlar) - 100} sorun daha")
    else:
        s += ["", "## Beklenen şema sorunları", "", "Yok; hepsi vaka.dogrula_beklenen'den geçti."]
    yol.parent.mkdir(parents=True, exist_ok=True)
    yol.write_text("\n".join(s) + "\n", encoding="utf-8")


def main() -> int:
    p = argparse.ArgumentParser(description="Davranış ve araç tohum ailelerinden aday tohumlar üretir.")
    p.add_argument("--olcek", type=float, default=1.0, help="aile başına tohum sayısı çarpanı")
    p.add_argument("--limit", type=int, help="her aileden en çok bu kadar tohum (küçük deneme)")
    p.add_argument("--aile", nargs="+", help="yalnız bu aileler (ad ad ...)")
    p.add_argument("--kuru", action="store_true", help="kuru mod (tohum üretimi modelsiz; bayrak uyumluluk için)")
    p.add_argument("--baslangic", type=int, default=0,
                   help="ilk tohum sırası; önceki koşudan farklı cümleler için önceki koşunun tohum sayısından büyük ver")
    a = p.parse_args()

    yok = [ad for ad, m in MODULLER.items() if m is None]
    if yok:
        print(f"Uyarı: {', '.join(yok)} bulunamadı; o dosyaların aileleri üretilmiyor.", file=sys.stderr)
    tohumlar, sorunlar = uret(a.olcek, a.limit, a.aile, a.baslangic)
    ortak.yaz_jsonl(ortak.URETILEN / "tohumlar.jsonl", tohumlar)
    rapor_yaz(tohumlar, sorunlar, ortak.URETILEN / "tohumlar_rapor.md")
    print(f"{len(tohumlar)} tohum yazıldı: {ortak.URETILEN / 'tohumlar.jsonl'}")
    print(f"{len(TC.AILELER)} aile; grup/davranış/kategori kırılımı: {ortak.URETILEN / 'tohumlar_rapor.md'}")
    if sorunlar:
        print(f"HATA: {len(sorunlar)} tohumda beklenen şema sorunu (ilk 10):", file=sys.stderr)
        for x in sorunlar[:10]:
            print(f"  {x}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
