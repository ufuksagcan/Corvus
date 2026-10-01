"""Kesin hedefli örneklerden yazım hatalı / konuşma dilinde kopyalar üretir (hedef aynı kalır).

Zorlu testte 'yazım hatası / argo' %74'te kaldı: model 'yarn ankarda hava nasl' isteğinde konumu 'Yarn Ankara'
yazdı. Burada gerçek isteklere klavye ve konuşma dili bozulmaları kod ile uygulanır; araç argümanı temiz
hâliyle kalır, böylece model bozuk girdiden temiz argüman çıkarmayı öğrenir. Dil modeli kullanılmaz.

    python egitim/veri/gurultu.py      # uretilen/massive_karar.jsonl -> uretilen/gurultu_karar.jsonl
"""
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from turkce_ifade import kucuk  # noqa: E402

URETILEN = Path(__file__).resolve().parent / "uretilen"
ASCII = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
KALIPLAR = [(r"\bbir\b", "bi"), (r"\bnasıl\b", "nası"), (r"\bne kadar\b", "nekadar"), (r"\bdeğil mi\b", "dimi"),
            (r"\bmisin\b", "msn"), (r"\bmısın\b", "msn"), (r"\bşimdi\b", "şimdi"), (r"\bolacak\b", "olcak"),
            (r"\byapacak\b", "yapcak"), (r"\byağacak\b", "yağcak"), (r"\bistiyorum\b", "istiyom"),
            (r"\bgeliyor\b", "geliyo"), (r"\bsöyle\b", "söle"), (r"\bhatırlat\b", "hatirlat"),
            (r" (mı|mi|mu|mü)\b", r"\1"), (r"'", "")]
# Argümanı istekten aynen kopyalanan araçlar: bozulmuş istekle temiz argüman çelişir, atla.
KOPYALANAN = {"search_web"}


def boz(metin: str, rng: random.Random) -> str:
    t = kucuk(metin) if rng.random() < 0.8 else metin
    for desen, yerine in KALIPLAR:
        if rng.random() < 0.6:
            t = re.sub(desen, yerine, t)
    if rng.random() < 0.5:
        t = t.translate(ASCII)
    kelimeler = t.split()
    uzunlar = [i for i, k in enumerate(kelimeler) if len(k) >= 5]
    for i in rng.sample(uzunlar, k=min(len(uzunlar), rng.choice([0, 1, 1, 2]))):
        k = kelimeler[i]
        j = rng.randrange(1, len(k) - 1)
        islem = rng.choice(["sil", "yer", "cift"])
        kelimeler[i] = (k[:j] + k[j + 1:] if islem == "sil" else
                        k[:j - 1] + k[j] + k[j - 1] + k[j + 1:] if islem == "yer" else k[:j] + k[j] + k[j:])
    t = " ".join(kelimeler)
    if rng.random() < 0.15:
        t += rng.choice([" ya", " abi", " lütfen", " hadi"])
    return t


def main(oran: float = 0.3):
    kaynak = [json.loads(s) for s in (URETILEN / "massive_karar.jsonl").read_text(encoding="utf-8").splitlines() if s]
    rng = random.Random(77)
    cikti = []
    for k in kaynak:
        if k["hedef"].get("cagri", [""])[0] in KOPYALANAN or k["hedef"]["tur"] != "arac" or rng.random() > oran:
            continue
        bozuk = boz(k["kullanici"], rng)
        if kucuk(bozuk) == kucuk(k["kullanici"]):
            continue
        cikti.append({**k, "id": k["id"] + "-gurultu", "kategori": "yazim_argo", "kullanici": bozuk,
                      "not": "istek kodla bozuldu; hedef asıl istekten"})
    with open(URETILEN / "gurultu_karar.jsonl", "w", encoding="utf-8") as f:
        for k in cikti:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    print(f"{len(cikti)} bozuk kopya -> {URETILEN / 'gurultu_karar.jsonl'}")
    for k in cikti[:8]:
        print("  ", k["kullanici"], "->", json.dumps(k["hedef"]["cagri"][1], ensure_ascii=False))


if __name__ == "__main__":
    main()
