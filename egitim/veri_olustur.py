"""Asistanda 👍 verdiğiniz gerçek sohbetleri egitim_verisi.jsonl dosyasında toplar.

Eski elle yazılmış tohum örnekleri (tohum_veri.py) Claude ile yazıldığı için kaldırıldı: model dağıtılacak ve
eğitim verisinde Claude/ChatGPT/Gemini çıktısı olmamalı. Asıl eğitim verisi egitim/veri/ altındaki boru hattından
gelir (bkz. egitim/veri/RAPOR.md); bu dosyanın çıktısı oraya `ornek_kur.py --kayitlar` ile eklenir.
Gerçek sohbetler modelin kendi cevaplarıdır (Qwen3, Apache 2.0) ve sizin mesajlarınızdır; dağıtım açısından temizdir,
ama kişiseldir: bu dosya git'e girmez (egitim/.gitignore).

Kullanım:
    python egitim/veri_olustur.py                        # 👍 verilen sohbetler
    python egitim/veri_olustur.py --degerlendirilmemis   # 👎 verilmeyen tüm sohbetler dahil
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

EGITIM = Path(__file__).resolve().parent
sys.path.insert(0, str(EGITIM.parent))

from tool_schemas import TOOLS, tools_list  # noqa: E402

KAYIT_DIZINI = EGITIM / "kayitlar"
CIKTI = EGITIM / "egitim_verisi.jsonl"


def dogrula(konusma: dict, sira: int):
    """Araç adları ve argümanları şemaya uymayan örnekleri eğitime girmeden yakalar."""
    izinli = {t["function"]["name"] for t in konusma["tools"] or []}
    for mesaj in konusma["messages"]:
        for cagri in mesaj.get("tool_calls", []):
            ad, argumanlar = cagri["function"]["name"], cagri["function"]["arguments"]
            if ad not in izinli:
                raise ValueError(f"{sira}. konuşma: '{ad}' adında bir araç yok")
            sema = TOOLS[ad]["function"]["parameters"]
            fazla = set(argumanlar) - set(sema["properties"])
            eksik = set(sema["required"]) - set(argumanlar)
            if fazla or eksik:
                raise ValueError(f"{sira}. konuşma, {ad}: fazla={fazla or '-'} eksik={eksik or '-'}")
    if konusma["messages"][-1]["role"] != "assistant":
        raise ValueError(f"{sira}. konuşma asistan yanıtıyla bitmiyor")


def kayitlari_oku(degerlendirilmemis_dahil: bool) -> tuple[list[dict], Counter]:
    sayac = Counter()
    if not KAYIT_DIZINI.is_dir():
        return [], sayac
    degerlendirme = {}
    geri_bildirim = KAYIT_DIZINI / "geri_bildirim.jsonl"
    if geri_bildirim.exists():
        for satir in geri_bildirim.read_text(encoding="utf-8").splitlines():
            if satir.strip():
                kayit = json.loads(satir)
                degerlendirme[kayit["yanit_ozeti"]] = kayit["begenildi"]  # son değerlendirme geçerli
    konusmalar = []
    for dosya in sorted(KAYIT_DIZINI.glob("*.jsonl")):
        if dosya == geri_bildirim:
            continue
        for satir in dosya.read_text(encoding="utf-8").splitlines():
            if not satir.strip():
                continue
            kayit = json.loads(satir)
            begeni = degerlendirme.get(kayit["yanit_ozeti"])
            if begeni is False:
                sayac["👎 (atlandı)"] += 1
            elif begeni is None and not degerlendirilmemis_dahil:
                sayac["değerlendirilmemiş (atlandı)"] += 1
            else:
                sayac["👍" if begeni else "değerlendirilmemiş (dahil)"] += 1
                konusmalar.append({"kaynak": "kayit", "mod": "sohbet", "messages": kayit["messages"],
                                   "tools": tools_list()})
    return konusmalar, sayac


def token_istatistigi(konusmalar: list[dict]):
    try:
        from transformers import AutoTokenizer
        from bicimlendir import adimlara_ayir, tokenlestir
        tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen3-8B")
    except Exception as e:
        print(f"(Token istatistiği atlandı: {e})")
        return
    uzunluklar = [len(tokenlestir(tokenizer, m, k["tools"], 10**9)["input_ids"])
                  for k in konusmalar for m in adimlara_ayir(k)]
    uzunluklar.sort()
    print(f"Eğitim örneği (asistan adımı): {len(uzunluklar)} | token uzunluğu: "
          f"ortanca {uzunluklar[len(uzunluklar) // 2]}, en uzun {uzunluklar[-1]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--degerlendirilmemis", action="store_true",
                        help="👍/👎 verilmemiş kayıtlı sohbetleri de ekle")
    args = parser.parse_args()

    konusmalar, sayac = kayitlari_oku(args.degerlendirilmemis)
    if not konusmalar:
        if CIKTI.exists():
            CIKTI.unlink()  # eski sürümün tohum örneklerini içeren dosya yanlışlıkla eğitime girmesin
        print(f"Eklenecek kayıtlı sohbet yok {dict(sayac) or ''} ({KAYIT_DIZINI}). Eğitim verisi yalnızca "
              "egitim/veri/ boru hattından gelecek.")
        return
    for i, konusma in enumerate(konusmalar, 1):
        dogrula(konusma, i)

    with open(CIKTI, "w", encoding="utf-8") as f:
        for konusma in konusmalar:
            f.write(json.dumps(konusma, ensure_ascii=False) + "\n")

    araclar = Counter(c["function"]["name"] for k in konusmalar for m in k["messages"] for c in m.get("tool_calls", []))
    print(f"Kayıtlı sohbet: {len(konusmalar)} {dict(sayac) or ''}")
    print(f"Araç kullanımları: {dict(araclar.most_common())}")
    token_istatistigi(konusmalar)
    print(f"\nYazıldı: {CIKTI}  ({CIKTI.stat().st_size / 1024:.0f} KB) -> eğitim verisine eklemek için: "
          "python egitim/veri/ornek_kur.py --kayitlar")


if __name__ == "__main__":
    main()
