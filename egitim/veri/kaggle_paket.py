"""Kaggle'a yüklenecek tek dosyalık paketi ve defteri hazırlar (GitHub token'ı gerekmez).

    python egitim/veri/kaggle_paket.py

Çıktılar:
  egitim/veri/uretilen/kaggle_paket.zip   Kaggle'da 'Add Input -> Upload' ile veri seti olarak yüklenir
  egitim/veri/kaggle_defter.ipynb         Kaggle'da 'File -> Import Notebook' ile açılır (içe aktarma kapalıysa
                                          boş deftere kaggle_calistir.py'deki iki satırı yapıştırmak yeterli)

Paket yalnızca üretimin ihtiyaç duyduğu dosyaları içerir: istem ve araç tanımları, zorlu testin sahte araçları
(teste benzeyen istekleri elemek için vakalar.py dahil), egitim/veri betikleri ve hazır ara kayıtlar.
.env, hafıza ve sohbet kayıtları pakete girmez.
"""
import json
import zipfile
from pathlib import Path

VERI = Path(__file__).resolve().parent
KOK = VERI.parent.parent
PAKET = VERI / "uretilen" / "kaggle_paket.zip"
DEFTER = VERI / "kaggle_defter.ipynb"
DOSYALAR = ["prompts.py", "tool_schemas.py", "tests/zorlu_test/sahte_araclar.py", "tests/zorlu_test/vakalar.py",
            "egitim/veri/turkce_ifade.py", "egitim/veri/kaggle_uret.py", "egitim/veri/ornek_kur.py",
            "egitim/veri/kaggle_calistir.py",
            "egitim/veri/gurultu.py", "egitim/veri/massive_donustur.py", "egitim/veri/RAPOR.md"]
ARA_KAYITLAR = ["massive_karar.jsonl", "massive_doldurulacak.jsonl", "gurultu_karar.jsonl", "massive_rapor.md"]

HUCRELER = [
    ("markdown", """# Kişisel asistan: eğitim verisi üretimi (Qwen3, Apache 2.0)

Bu defter cevap metni eksik örnekleri doldurur ve güvenlik, gizli talimat, araç hatası, çok adımlı iş ve uzun bağlam
senaryolarını üretir. Her üretim kural tabanlı bir denetimden geçer, geçemeyen atılır. Ayrıntı: `egitim/veri/RAPOR.md`.

**Başlatmadan önce (sağ panel → Settings):**
1. *Accelerator*: **GPU T4 x2**
2. *Internet*: **On** (model ve Aya veri seti indirilir; telefon doğrulaması gerekir)
3. *Add Input* ile `kaggle_paket.zip` yüklenmiş olmalı.

**Çalıştırma:** sağ üstte **Save Version → Save & Run All (Commit)**. Tarayıcıyı kapatabilirsiniz; bitince
*Output* sekmesinde `sonuc.zip` çıkar. Süre tahmini 3-5 saat (kurulum + model indirme ~20 dk dahil)."""),
    ("code", """# 1) Paketi bul, geçici klasöre kopyala, GPU'ları denetle
import glob, os, shutil, subprocess, sys
adaylar = glob.glob('/kaggle/input/**/egitim/veri/kaggle_uret.py', recursive=True)
assert adaylar, 'kaggle_paket.zip girdi olarak eklenmemiş (sağ panel: Add Input -> Upload).'
kaynak = os.path.dirname(os.path.dirname(os.path.dirname(adaylar[0])))
shutil.copytree(kaynak, '/tmp/proje', dirs_exist_ok=True)
os.chdir('/tmp/proje')
gpular = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader'],
                        capture_output=True, text=True).stdout.strip().splitlines()
print('GPU:', gpular)
assert len(gpular) >= 2, 'İki GPU görünmüyor: Settings -> Accelerator -> GPU T4 x2 seçin.'"""),
    ("code", """# 2) vLLM kurulumu (~5-10 dk)
!pip install -q vllm
import importlib.metadata as md
print('vllm', md.version('vllm'))"""),
    ("code", """# 3) İnsan yazımı Türkçe sohbet (Aya). Lisans veri kartından denetlenir; olmazsa atlanır, iş durmaz.
r = subprocess.run([sys.executable, 'egitim/veri/kaggle_uret.py', '--asama', 'sohbet'])
print('sohbet aşaması', 'tamam' if r.returncode == 0 else 'atlandı (hata), devam ediliyor')"""),
    ("code", """# 4) Qwen3 ile doldurma ve senaryolar. 32B belleğe sığmazsa 14B ile yeniden denenir.
def calistir(model):
    return subprocess.run([sys.executable, 'egitim/veri/kaggle_uret.py', '--model', model,
                           '--asama', 'doldur', 'devam', 'senaryo']).returncode
kullanilan = 'Qwen/Qwen3-32B-AWQ'
if calistir(kullanilan) != 0:
    kullanilan = 'Qwen/Qwen3-14B-AWQ'
    print('32B çalışmadı, 14B ile deneniyor')
    assert calistir(kullanilan) == 0, 'Üretim başarısız; hata günlüğünü Claude ile paylaşın.'
print('Öğretmen model:', kullanilan)"""),
    ("code", """# 5) Eğitim biçimine çevir ve sonuçları tek dosyada topla
!python egitim/veri/ornek_kur.py
open('egitim/veri/uretilen/ogretmen_model.txt', 'w').write(kullanilan + '\\n')
shutil.make_archive('/kaggle/working/sonuc', 'zip', 'egitim/veri/uretilen')
print('Hazır: /kaggle/working/sonuc.zip', round(os.path.getsize('/kaggle/working/sonuc.zip') / 1e6, 1), 'MB')"""),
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
    eksik = [a for a in ARA_KAYITLAR if not (VERI / "uretilen" / a).exists()]
    if eksik:
        raise SystemExit(f"Önce massive_donustur.py ve gurultu.py çalıştırın; eksik: {eksik}")
    with zipfile.ZipFile(PAKET, "w", zipfile.ZIP_DEFLATED) as z:
        for d in DOSYALAR:
            z.write(KOK / d, d)
        for a in ARA_KAYITLAR:
            z.write(VERI / "uretilen" / a, f"egitim/veri/uretilen/{a}")
    DEFTER.write_text(json.dumps(defter(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{PAKET} ({PAKET.stat().st_size / 1e6:.1f} MB)\n{DEFTER}")


if __name__ == "__main__":
    main()
