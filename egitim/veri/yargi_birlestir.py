"""Birden çok Kaggle koşusunun yargıç kararlarını birleştirir: aynı içerikli örneği koşulardan biri geçirdiyse geçer.

6 Ekim denetimi: 32B yargıç iyi örneklerin yaklaşık yarısını attı ve iki koşunun yargıcı aynı örneklerde farklı hata
yaptı; birinin geçirip ötekinin attığı örneklerin çoğu iyiydi (bkz. uretilen/kaggle_2026-10-06/denetim.md). Bir
örneğin içeriği koşular arasında değiştiyse (yeniden üretilen kategori) yalnızca son koşunun kararı sayılır.

--yargicsiz KATEGORI: o kategoride yargıç kararı yok sayılır, örneği yalnızca içerik süzgeci (ornek_kur) eler.

Kullanım:
    python egitim/veri/yargi_birlestir.py ONCEKI_KOSU_DIZINI [...] [--yargicsiz enjeksiyon]
    python egitim/veri/ornek_kur.py
Son koşu URETILEN_DIZIN'dedir (varsayılan uretilen/); kendi yargıç kararı ilk çalıştırmada yargi_tek.jsonl olarak
saklanır, birleşik karar yargi.jsonl'ye yazılır. Önceki koşu dizininde *_dolu.jsonl ve yargi.jsonl olmalı.
"""
import argparse
import json
import os
import shutil
from collections import Counter
from pathlib import Path

VERI = Path(__file__).resolve().parent
URETILEN = Path(os.environ.get("URETILEN_DIZIN") or VERI / "uretilen")


def oku(dosya: Path) -> list[dict]:
    return [json.loads(s) for s in dosya.read_text(encoding="utf-8").splitlines() if s.strip()]


def dolu_kayitlar(dizin: Path) -> dict[str, str]:
    return {k["id"]: json.dumps(k, ensure_ascii=False, sort_keys=True)
            for d in sorted(dizin.glob("*_dolu.jsonl")) for k in oku(d)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("onceki", nargs="+", type=Path, help="önceki koşuların çıktı dizinleri")
    parser.add_argument("--yargicsiz", nargs="*", default=[], help="yargıç kararı yok sayılacak kategoriler")
    args = parser.parse_args()
    tek = URETILEN / "yargi_tek.jsonl"
    if not tek.exists():
        shutil.copy(URETILEN / "yargi.jsonl", tek)
    son = {y["id"]: y for y in oku(tek)}
    simdi = dolu_kayitlar(URETILEN)
    kategori = {i: json.loads(k)["kategori"] for i, k in simdi.items()}
    karar = {i: {**y, "kaynak": ["son"] if y["gecer"] else []} for i, y in son.items() if i in simdi}
    for dizin in args.onceki:
        onceki, yargi = dolu_kayitlar(dizin), {y["id"]: y["gecer"] for y in oku(dizin / "yargi.jsonl")}
        ayni = sum(onceki.get(i) == k for i, k in simdi.items())
        print(f"{dizin}: {ayni}/{len(simdi)} örnek aynı içerikte")
        for i, k in simdi.items():
            if i in karar and onceki.get(i) == k and yargi.get(i):
                karar[i]["gecer"] = True
                karar[i]["kaynak"].append(dizin.name)
    for i, y in karar.items():
        if kategori[i] in args.yargicsiz:
            y["gecer"] = True
            y["kaynak"].append("yargıçsız")
    with open(URETILEN / "yargi.jsonl", "w", encoding="utf-8") as f:
        for y in karar.values():
            f.write(json.dumps(y, ensure_ascii=False) + "\n")
    ilk, sonra = Counter(), Counter()
    for i, y in karar.items():
        ilk[kategori[i]] += son[i]["gecer"]
        sonra[kategori[i]] += y["gecer"]
    for k in sorted(sonra):
        print(f"  {k:12} son yargıç {ilk[k]:5d}  birleşik {sonra[k]:5d}")
    print(f"Toplam geçen: {sum(ilk.values())} -> {sum(sonra.values())} / {len(karar)}  ({URETILEN / 'yargi.jsonl'})")


if __name__ == "__main__":
    main()
