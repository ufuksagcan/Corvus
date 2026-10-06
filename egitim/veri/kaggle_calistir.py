"""Kaggle'da tüm üretimi tek komutla çalıştırır; defter içe aktarmaya gerek bırakmaz.

Kaggle'da boş bir defterin tek hücresine şunu yapıştırın (kaggle_paket.zip girdi olarak eklenmiş olmalı):

    import glob, subprocess, sys
    a = glob.glob('/kaggle/input/**/egitim/veri/kaggle_calistir.py', recursive=True)
    assert a, 'Paket bulunamadı: sağ panel -> Add Input ile "kaggle paket zip" veri setini ekleyin.'
    if subprocess.run([sys.executable, '-u', a[0]]).returncode: raise SystemExit(open('/kaggle/working/kayit.txt').read()[-1500:])

Adımlar: ön kontrol (GPU, sürücü, internet, disk; sorun varsa ilk dakikada Türkçe mesajla durur), sabit sürümlü vLLM
kurulumu, Aya sohbet aşaması (hata verirse atlanır), doldur/devam/senaryo/yargıç aşamaları ayrı ayrı. Her aşamadan sonra
/kaggle/working/sonuc.zip güncellenir; yarıda kalan bir koşuda biten aşamalar kaybolmaz. Tüm çıktı
/kaggle/working/kayit.txt'ye de yazılır. Qwen3-32B yüklenemezse (çıkış kodu 3) yalnızca kalan aşamalar 14B ile
çalışır; başka bir hata kodu hatası olarak durur. --kuru: model ve kurulum olmadan boru hattını dener.
"""
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

PAKET = Path(__file__).resolve().parents[2]  # .../egitim/veri/kaggle_calistir.py -> paket kökü
CIKTI = Path("/kaggle/working") if Path("/kaggle/working").is_dir() else Path.cwd()
URETILEN = CIKTI / "uretilen"  # kalıcı: Kaggle sürüm çıktısında kalır
PROJE = Path("/tmp/proje")
# Sürümler sabit: kurulum her gün aynı paketleri getirsin. 0.30.0 torch 2.13+cu130 kurar (Kaggle T4 sürücüsü 580,
# CUDA 13.0 destekli; başkalarınca Kaggle T4'te denenmiş). Kurulamaz ya da yüklenemezse 0.19.1: Kaggle'daki hazır
# torch 2.10.0+cu128'i olduğu gibi kullanır. İkisinde de T4 (sm_75) için dikkat çekirdeği TRITON_ATTN (kaggle_uret.py).
VLLM_SURUMLERI = ["vllm==0.30.0", "vllm==0.19.1"]
MODELLER = ["Qwen/Qwen3-32B-AWQ", "Qwen/Qwen3-14B-AWQ"]
ASAMALAR = ["doldur", "devam", "senaryo", "yargic"]
SURUM = "6 Ekim sabah: yargıç yalnız açık hata, enjeksiyon yönergesi talimatı kullanıcıya mal etmesin"  # kayıtta hangi paketin koştuğu görünsün
_KAYIT = None


def yaz(metin: str = ""):
    print(metin, flush=True)
    if _KAYIT:
        _KAYIT.write(metin + "\n")


def dur(mesaj: str):
    yaz(f"\n!!! {mesaj}")
    sys.exit(1)


def adim(baslik: str):
    yaz(f"\n===== {baslik} =====")


def calistir(*arg, betik=True) -> int:
    """Alt süreci çalıştırır, çıktısını hem ekrana hem kayit.txt'ye satır satır aktarır."""
    komut = [sys.executable, "-u", *arg] if betik else list(arg)
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "TOKENIZERS_PARALLELISM": "false",
           "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True", "URETILEN_DIZIN": str(URETILEN)}
    p = subprocess.Popen(komut, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                         encoding="utf-8", errors="replace")
    for satir in p.stdout:
        yaz(satir.rstrip())
    return p.wait()


def ulasilir(sunucu: str) -> bool:
    try:
        socket.create_connection((sunucu, 443), timeout=5).close()
        return True
    except OSError:
        return False


def on_kontrol(kuru: bool):
    adim("1/6 Ön kontrol")
    yaz(f"Paket sürümü: {SURUM}")
    yaz(f"Python {sys.version.split()[0]} | paket: {PAKET} | çıktı: {CIKTI}")
    for yol in ("/", "/tmp", str(CIKTI)):
        try:
            d = shutil.disk_usage(yol)
            yaz(f"Disk {yol}: {d.free / 1e9:.0f} GB boş / {d.total / 1e9:.0f} GB")
        except OSError:
            pass
    if kuru:
        return
    try:
        gpular = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                                 "--format=csv,noheader"], capture_output=True, text=True).stdout.strip().splitlines()
    except FileNotFoundError:
        gpular = []
    yaz(f"GPU: {gpular}")
    if len(gpular) < 2:
        dur("İki GPU görünmüyor: sağ panel Settings -> Accelerator -> GPU T4 x2 seçip yeniden Save Version yapın.")
    surucu = gpular[0].split(",")[1].strip()
    if int(surucu.split(".")[0]) < 580:
        dur(f"NVIDIA sürücüsü {surucu}: vLLM için 580 ve üstü gerekiyor. Bu satırı Claude ile paylaşın.")
    calistir("-c", "import torch; print('Hazır torch', torch.__version__, 'CUDA', torch.version.cuda)")
    for sunucu in ("pypi.org", "huggingface.co"):
        if not ulasilir(sunucu):
            dur(f"{sunucu} adresine ulaşılamıyor: İnternet kapalı. Sağ panel Settings -> Internet = On yapın "
                "(telefon doğrulaması gerekir), sonra yeniden Save Version.")
    yaz("İnternet açık (pypi.org, huggingface.co)")


def kur():
    for surum in VLLM_SURUMLERI:
        adim(f"2/6 {surum} kuruluyor (~5-10 dk)")
        # Kaggle'ın hazır paketleriyle ilgili 'dependency conflicts' ERROR satırları normaldir; yalnızca çıkış kodu sayılır.
        if calistir("-m", "pip", "install", "--no-cache-dir", "--progress-bar", "off", surum) != 0:
            yaz(f"{surum} kurulamadı.")
            continue
        # 4 Ekim (API ile başlatılan, Python 3.13 imajı): hazır torchaudio 2.11.0+cu128 vllm'in sürüm şartını karşıladığı
        # için yerinde kaldı, torch ise cu130 oldu; transformers torchaudio'yu içe aktarınca model yüklenemedi. Metin
        # üretiminde ses gerekmez: torchaudio kaldırılır, kontrol de LLM sınıfını (transformers dahil) içe aktarır.
        calistir("-m", "pip", "uninstall", "-y", "torchaudio")
        if calistir("-c", "import torch, vllm, transformers; from vllm import LLM; "
                          "print('torch', torch.__version__, 'CUDA', torch.version.cuda,"
                          " 'GPU', torch.cuda.device_count(), torch.cuda.get_device_capability(0)); "
                          "print('vllm', vllm.__version__, 'transformers', transformers.__version__)") == 0:
            return
        yaz(f"{surum} kuruldu ama yüklenemedi (sürücü/CUDA uyumsuzluğu olabilir).")
    dur("vLLM hiçbir sürümle çalışmadı: yukarıdaki ERROR/Traceback satırlarını Claude ile paylaşın.")


def paketle():
    if URETILEN.exists():
        yol = shutil.make_archive(str(CIKTI / "sonuc"), "zip", URETILEN)
        yaz(f"sonuc.zip güncellendi ({os.path.getsize(yol) / 1e6:.1f} MB)")


def main():
    global _KAYIT
    kuru = "--kuru" in sys.argv
    CIKTI.mkdir(parents=True, exist_ok=True)
    _KAYIT = open(CIKTI / "kayit.txt", "a", encoding="utf-8", buffering=1)
    on_kontrol(kuru)
    # Girdi klasörü salt okunur: temiz ve yazılabilir bir kopya; ara kayıtlar kalıcı çıktı klasörüne.
    shutil.rmtree(PROJE, ignore_errors=True)
    shutil.copytree(PAKET, PROJE)
    for kok, _, dosyalar in os.walk(PROJE):
        os.chmod(kok, 0o755)
        for d in dosyalar:
            os.chmod(os.path.join(kok, d), 0o644)
    URETILEN.mkdir(parents=True, exist_ok=True)
    for d in (PROJE / "egitim/veri/uretilen").iterdir():
        if not (URETILEN / d.name).exists():
            shutil.copy2(d, URETILEN / d.name)
    os.chdir(PROJE)
    try:
        if not kuru:
            kur()
        ek = ["--kuru", "--limit", "3"] if kuru else []
        adim("3/6 Aya Türkçe sohbet (hata verirse atlanır)")
        if not kuru and calistir("egitim/veri/kaggle_uret.py", "--asama", "sohbet") != 0:
            yaz("Sohbet aşaması atlandı, devam ediliyor.")
        # YENIDEN="senaryo:enjeksiyon,guvenlik yargic": önceki koşunun çıktısı bağlıyken yalnız bu aşamalar (senaryoda
        # yalnız bu kategoriler) yeniden çalışır; diğer aşamaların sonuçları olduğu gibi kalır.
        yeniden = dict((a.split(":") + [""])[:2] for a in os.environ.get("YENIDEN", "").split())
        for asama in yeniden:
            (URETILEN / f"{asama}.tamam").unlink(missing_ok=True)
        if yeniden:
            yaz(f"Yeniden çalışacak: {yeniden}")
        model_dosyasi = URETILEN / "ogretmen_model.txt"
        kullanilan = dict(s.split(": ", 1) for s in model_dosyasi.read_text(encoding="utf-8").splitlines()
                          if ": " in s) if model_dosyasi.exists() else {}
        model = MODELLER[0]
        for sira, asama in enumerate(ASAMALAR):
            isaret = URETILEN / f"{asama}.tamam"
            adim(f"4/6 Aşama {sira + 1}/{len(ASAMALAR)}: {asama} ({model})")
            if isaret.exists():
                yaz("Önceden tamamlanmış, atlandı.")
                continue
            if yeniden.get(asama):
                ek_asama = [*ek, "--kategori", *yeniden[asama].split(",")]
            else:
                ek_asama = ek
            kod = calistir("egitim/veri/kaggle_uret.py", "--model", model, "--asama", asama, *ek_asama)
            if kod == 3 and model == MODELLER[0]:
                model = MODELLER[1]
                yaz(f"32B yüklenemedi; kalan aşamalar {model} ile çalışacak.")
                kod = calistir("egitim/veri/kaggle_uret.py", "--model", model, "--asama", asama, *ek_asama)
            if kod not in (0, 3):
                # Tek seferlik çökme (4 Ekim: CUDA OOM) bütün koşuyu bitirmesin: aşama kaldığı yerden bir kez daha.
                yaz(f"{asama} aşaması {kod} koduyla bitti; kaldığı yerden bir kez daha deneniyor.")
                kod = calistir("egitim/veri/kaggle_uret.py", "--model", model, "--asama", asama, *ek_asama)
            if kod != 0:
                dur(f"{asama} aşaması {kod} koduyla bitti: kayit.txt'deki ilk Traceback'i Claude ile paylaşın.")
            isaret.write_text(model + "\n", encoding="utf-8")
            kullanilan[asama] = model + (f" ({yeniden[asama]} yeniden)" if yeniden.get(asama) else "")
            model_dosyasi.write_text("".join(f"{a}: {m}\n" for a, m in kullanilan.items()), encoding="utf-8")
            paketle()
        adim("5/6 Eğitim biçimine çevriliyor")
        if calistir("egitim/veri/ornek_kur.py") != 0:
            dur("Eğitim biçimine çevirme başarısız; üretilen ara kayıtlar sonuc.zip'te duruyor, kayit.txt'yi paylaşın.")
        adim("6/6 Bitti")
        yaz("Output sekmesinden sonuc.zip'i indirip Claude'a gönderin.")
    finally:
        paketle()
        _KAYIT.close()


if __name__ == "__main__":
    main()
