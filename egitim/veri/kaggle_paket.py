"""Kaggle'a yüklenecek tek dosyalık paketi ve defteri hazırlar (GitHub token'ı gerekmez).

    python egitim/veri/kaggle_paket.py
    python egitim/veri/kaggle_paket.py --onceki yarim_kosu/   # yarıda kalan koşunun sonuc.zip içeriği: biten
                                                             # aşamalar (*.tamam) yeni koşuda atlanır

Çıktılar:
  egitim/veri/uretilen/kaggle_paket.zip   Kaggle'da 'Add Input -> Upload' ile veri seti olarak yüklenir
  egitim/veri/kaggle_defter.ipynb         isteğe bağlı; içe aktarma kapalıysa boş deftere HUCRE'yi yapıştırmak
                                          yeterli (kaggle_calistir.py başındaki dört satır)

Paket yalnızca üretimin ihtiyaç duyduğu dosyaları içerir: istem ve araç tanımları, zorlu testin sahte araçları
(teste benzeyen istekleri elemek için vakalar.py dahil), egitim/veri betikleri ve hazır ara kayıtlar.
.env, hafıza ve sohbet kayıtları pakete girmez.
"""
import argparse
import json
import zipfile
from pathlib import Path

VERI = Path(__file__).resolve().parent
KOK = VERI.parent.parent
PAKET = VERI / "uretilen" / "kaggle_paket.zip"
DEFTER = VERI / "kaggle_defter.ipynb"
DOSYALAR = ["prompts.py", "tool_schemas.py", "tests/zorlu_test/sahte_araclar.py", "tests/zorlu_test/vakalar.py",
            "egitim/veri/turkce_ifade.py", "egitim/veri/kaggle_uret.py", "egitim/veri/ornek_kur.py",
            "egitim/veri/kaggle_calistir.py", "egitim/veri/arac_benzetim.py", "egitim/veri/suzgec.py",
            "egitim/veri/gurultu.py", "egitim/veri/massive_donustur.py", "egitim/veri/RAPOR.md"]
ARA_KAYITLAR = ["massive_karar.jsonl", "massive_doldurulacak.jsonl", "gurultu_karar.jsonl", "massive_rapor.md"]

HUCRE = """import glob, subprocess, sys
a = glob.glob('/kaggle/input/**/egitim/veri/kaggle_calistir.py', recursive=True)
assert a, 'Paket bulunamadı: sağ panel -> Add Input ile "kaggle paket zip" veri setini ekleyin.'
if subprocess.run([sys.executable, '-u', a[0]]).returncode: raise SystemExit(open('/kaggle/working/kayit.txt').read()[-1500:])"""

HUCRELER = [
    ("markdown", """# Kişisel asistan: eğitim verisi üretimi (Qwen3, Apache 2.0)

Cevap metni eksik örnekleri doldurur ve güvenlik, gizli talimat, araç hatası, çok adımlı iş ve uzun bağlam
senaryolarını üretir. Her üretim kural tabanlı bir denetimden ve içerik süzgecinden geçer, geçemeyen atılır; en sonda
öğretmen her örneği yargıç olarak bir kez daha değerlendirir. Ayrıntı: `egitim/veri/RAPOR.md`.
Bütün adımlar `egitim/veri/kaggle_calistir.py` içindedir; bu defter yalnızca onu çağırır.

**Başlatmadan önce (sağ panel → Settings):** *Accelerator* **GPU T4 x2**, *Internet* **On**, *Add Input* ile
`kaggle_paket.zip` yüklenmiş olmalı.

**Çalıştırma:** **Save Version → Save & Run All (Commit)**. Bitince *Output* sekmesinde `sonuc.zip` ve `kayit.txt`
çıkar."""),
    ("code", HUCRE),
]


def defter() -> dict:
    hucreler = []
    for tur, kaynak in HUCRELER:
        satirlar = kaynak.splitlines(keepends=True)
        h = {"cell_type": tur, "metadata": {}, "source": satirlar}
        if tur == "code":
            h.update(execution_count=None, outputs=[])
        hucreler.append(h)
    return {"cells": hucreler, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                                          "name": "python3"},
                                            "language_info": {"name": "python"}},
            "nbformat": 4, "nbformat_minor": 5}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--onceki", type=Path, help="yarıda kalan koşunun açılmış sonuc.zip klasörü")
    args = p.parse_args()
    eksik = [a for a in ARA_KAYITLAR if not (VERI / "uretilen" / a).exists()]
    if eksik:
        raise SystemExit(f"Önce massive_donustur.py ve gurultu.py çalıştırın; eksik: {eksik}")
    with zipfile.ZipFile(PAKET, "w", zipfile.ZIP_DEFLATED) as z:
        for d in DOSYALAR:
            z.write(KOK / d, d)
        for a in ARA_KAYITLAR:
            z.write(VERI / "uretilen" / a, f"egitim/veri/uretilen/{a}")
        if args.onceki:
            # kaggle_calistir.py paketteki uretilen/ dosyalarını çalışma klasörüne kopyalar; *.tamam işaretli aşama
            # atlanır, doldur aşaması da massive_dolu.islenen'deki kayıtları atlar.
            onceki = sorted(d for d in args.onceki.iterdir() if d.is_file() and d.name not in ARA_KAYITLAR
                            and d.name != "egitim_verisi.jsonl")
            for d in onceki:
                z.write(d, f"egitim/veri/uretilen/{d.name}")
            print("Önceki koşudan:", ", ".join(d.name for d in onceki))
    DEFTER.write_text(json.dumps(defter(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{PAKET} ({PAKET.stat().st_size / 1e6:.1f} MB)\n{DEFTER}")


if __name__ == "__main__":
    main()
