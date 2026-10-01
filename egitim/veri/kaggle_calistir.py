"""Kaggle'da tüm üretimi tek komutla çalıştırır; defter içe aktarmaya gerek bırakmaz.

Kaggle'da boş bir defterin tek hücresine şunu yapıştırın (kaggle_paket.zip girdi olarak eklenmiş olmalı):

    import glob, subprocess, sys
    subprocess.run([sys.executable, glob.glob('/kaggle/input/**/kaggle_calistir.py', recursive=True)[0]], check=True)

Adımlar: paketi /tmp/proje'ye kopyalar, iki GPU'yu denetler, vLLM kurar, Aya sohbet aşamasını (hata verirse atlayarak)
çalıştırır, Qwen3-32B ile doldurma/senaryo üretir (sığmazsa 14B ile yeniden dener), sonuçları
/kaggle/working/sonuc.zip'te toplar. --kuru: model ve kurulum olmadan boru hattını dener.
"""
import os
import shutil
import subprocess
import sys
from pathlib import Path

PAKET = Path(__file__).resolve().parents[2]  # .../egitim/veri/kaggle_calistir.py -> paket kökü
CIKTI = Path("/kaggle/working") if Path("/kaggle/working").is_dir() else Path.cwd()


def adim(baslik: str):
    print(f"\n===== {baslik} =====", flush=True)


def calistir(*arg) -> int:
    return subprocess.run([sys.executable, *arg]).returncode


def main():
    kuru = "--kuru" in sys.argv
    adim("1/5 Paket kopyalanıyor")
    proje = Path("/tmp/proje")
    shutil.copytree(PAKET, proje, dirs_exist_ok=True)
    os.chdir(proje)
    if not kuru:
        gpular = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"],
                                capture_output=True, text=True).stdout.strip().splitlines()
        print("GPU:", gpular, flush=True)
        if len(gpular) < 2:
            sys.exit("İki GPU görünmüyor: sağ panel Settings -> Accelerator -> GPU T4 x2 seçip yeniden çalıştırın.")
        adim("2/5 vLLM kuruluyor (~5-10 dk)")
        if subprocess.run([sys.executable, "-m", "pip", "install", "-q", "vllm"]).returncode != 0:
            sys.exit("vLLM kurulamadı: Settings -> Internet açık mı?")
    ek = ["--kuru", "--limit", "3"] if kuru else []
    adim("3/5 Aya Türkçe sohbet (hata verirse atlanır)")
    if not kuru and calistir("egitim/veri/kaggle_uret.py", "--asama", "sohbet") != 0:
        print("Sohbet aşaması atlandı, devam ediliyor.", flush=True)
    adim("4/5 Qwen3 ile doldurma ve senaryolar (en uzun adım, birkaç saat)")
    model = "Qwen/Qwen3-32B-AWQ"
    if calistir("egitim/veri/kaggle_uret.py", "--model", model, "--asama", "doldur", "devam", "senaryo", *ek) != 0:
        model = "Qwen/Qwen3-14B-AWQ"
        print("32B çalışmadı, 14B ile deneniyor.", flush=True)
        if calistir("egitim/veri/kaggle_uret.py", "--model", model, "--asama", "doldur", "devam", "senaryo", *ek):
            sys.exit("Üretim başarısız. Logs sekmesindeki son satırları Claude ile paylaşın.")
    adim("5/5 Sonuçlar toplanıyor")
    if calistir("egitim/veri/ornek_kur.py") != 0:
        sys.exit("Eğitim biçimine çevirme başarısız; Logs sekmesindeki son satırları paylaşın.")
    (proje / "egitim/veri/uretilen/ogretmen_model.txt").write_text(model + "\n", encoding="utf-8")
    zip_yolu = shutil.make_archive(str(CIKTI / "sonuc"), "zip", proje / "egitim/veri/uretilen")
    print(f"Hazır: {zip_yolu} ({os.path.getsize(zip_yolu) / 1e6:.1f} MB). Output sekmesinden indirin.", flush=True)


if __name__ == "__main__":
    main()
