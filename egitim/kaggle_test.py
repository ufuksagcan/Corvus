"""Asistan testlerini (tests/arac_secimi.py ve tests/zorlu_test) Kaggle'da temel model ve LoRA adaptörüyle yan yana koşar.

UFUK'un bilgisayarı açık olmadığında karşılaştırma buluttan yapılabilsin diye. İki T4'ün birinde temel model, ötekinde
eğitim defterinin çıktısındaki adaptörle aynı kod ve aynı testler çalışır; sonuç aynı koşullarda karşılaştırılır.
Yerel kurulumdan (RTX 5050, Windows) farklar ve nedenleri:
- T4 bfloat16 desteklemez: llm_manager.py'nin kopyasında hesap türü float16 yapılır (yerelde bfloat16).
- Linux'ta ekran yok: screen_control.py'nin içe aktardığı pyautogui için boş bir yer tutucu konur. Ekran araçları
  zaten sahte; gerçek ekran yoluna giren bir vaka iki tarafta da aynı şekilde hata verir.
- Saat dilimi Europe/Istanbul yapılır (vakalar ve sistem istemi saate bağlı; Kaggle UTC'dir).
- transformers>=5.0 kurulur (requirements.txt ile aynı alt sınır; tam sürüm yerelden farklı olabilir).

Kullanım (Claude bulut ortamında, KAGGLE_API_TOKEN tanımlı):
    python egitim/kaggle_test.py baslat                 # zorlu test her vaka 1 kez, arac_secimi 2 kez
    python egitim/kaggle_test.py baslat --tekrar 2      # yereldeki temel ölçümle aynı tekrar (iki kat süre)
    python egitim/kaggle_test.py durum
    python egitim/kaggle_test.py log
    KAGGLE_DEFTER=ufuksacan/kisisel-asistan-test python egitim/veri/kaggle_bulut.py indir --log-ile   # sonuc.zip
"""
import argparse
import base64
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

EGITIM = Path(__file__).resolve().parent
KOK = EGITIM.parent
sys.path.insert(0, str(EGITIM / "veri"))
from kaggle_bulut import _log, kaggle  # noqa: E402

KULLANICI = os.environ.get("KAGGLE_KULLANICI", "ufuksacan")
DEFTER = os.environ.get("KAGGLE_DEFTER", f"{KULLANICI}/kisisel-asistan-test")
ADAPTOR_DEFTERI = f"{KULLANICI}/kisisel-asistan-egitim"
GECICI = EGITIM / "veri" / "uretilen" / "kaggle_bulut" / "test"

DEFTER_KODU = '''
import base64, glob, io, os, shutil, subprocess, sys, time, zipfile
BASLANGIC = time.time()
os.environ["TZ"] = "Europe/Istanbul"
time.tzset()
W = "/kaggle/working"


def gecen():
    return f"{(time.time() - BASLANGIC) / 3600:.2f} sa"


subprocess.run('pip install -q "transformers>=5.0" bitsandbytes peft accelerate python-dotenv 2>&1 | tail -n 2', shell=True)
import transformers, torch
print("transformers", transformers.__version__, "| torch", torch.__version__, "| GPU", torch.cuda.device_count(), flush=True)
from huggingface_hub import snapshot_download
snapshot_download("unsloth/Qwen3-8B-bnb-4bit")
snapshot_download("Qwen/Qwen3-8B", allow_patterns=["*.json", "*.txt", "*.model", "*.jinja"])
print("Kurulum ve model indirme bitti:", gecen(), flush=True)

zipfile.ZipFile(io.BytesIO(base64.b64decode(KOD))).extractall(f"{W}/repo")
yol = f"{W}/repo/llm_manager.py"
metin = open(yol, encoding="utf-8").read()
open(yol, "w", encoding="utf-8").write(metin.replace("torch.bfloat16", "torch.float16"))  # T4'te bf16 yok
os.makedirs(f"{W}/yer_tutucu", exist_ok=True)
open(f"{W}/yer_tutucu/pyautogui.py", "w").write("FAILSAFE = True\\nPAUSE = 0.05\\n")
adaptor = glob.glob("/kaggle/input/**/qwen3-asistan-lora/adapter_config.json", recursive=True)
assert adaptor, "Adaptör bulunamadı: eğitim defterinin çıktısı girdi olarak bağlı değil."
for ad in ("temel", "adaptorlu"):
    shutil.copytree(f"{W}/repo", f"{W}/{ad}")
shutil.copytree(os.path.dirname(adaptor[0]), f"{W}/adaptorlu/adapters/qwen3-asistan-lora")


def kos(ad, gpu):
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu), "PYTHONPATH": f"{W}/yer_tutucu", "PYTHONIOENCODING": "utf-8"}
    komut = (f"cd {W}/{ad} && python -u tests/arac_secimi.py --tekrar {TEKRAR_ARAC} > {W}/{ad}_arac_secimi.txt 2>&1; "
             f"python -u tests/zorlu_test/calistir.py --tekrar {TEKRAR} --cikti {W}/{ad}_zorlu.jsonl > {W}/{ad}_zorlu_log.txt 2>&1")
    return subprocess.Popen(komut, shell=True, env=env)


surecler = {"temel": kos("temel", 0), "adaptorlu": kos("adaptorlu", 1)}
while any(s.poll() is None for s in surecler.values()) and time.time() - BASLANGIC < SURE_SINIRI_SAAT * 3600:
    time.sleep(60)
for ad, s in surecler.items():
    if s.poll() is None:
        print(f"SÜRE DOLDU: {ad} durduruldu ({gecen()}); yarım sonuç özetleniyor.", flush=True)
        s.kill()

for ad in surecler:
    print(f"\\n===== {ad}: arac_secimi =====")
    print("".join(open(f"{W}/{ad}_arac_secimi.txt", encoding="utf-8").readlines()[-45:]))
    if os.path.exists(f"{W}/{ad}_zorlu.jsonl"):
        subprocess.run(f"cd {W}/{ad} && python tests/zorlu_test/calistir.py --ozet {W}/{ad}_zorlu.jsonl", shell=True,
                       env={**os.environ, "PYTHONPATH": f"{W}/yer_tutucu"})
        print(f"===== {ad}: zorlu test =====")
        print("".join(open(f"{W}/{ad}_zorlu.md", encoding="utf-8").readlines()[:20]))
    print(f"===== {ad}: zorlu test log sonu =====")
    print("".join(open(f"{W}/{ad}_zorlu_log.txt", encoding="utf-8").readlines()[-8:]))
with zipfile.ZipFile(f"{W}/sonuc.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for d in glob.glob(f"{W}/*_arac_secimi.txt") + glob.glob(f"{W}/*_zorlu*"):
        z.write(d, os.path.basename(d))
for ad in ("repo", "temel", "adaptorlu"):
    shutil.rmtree(f"{W}/{ad}", ignore_errors=True)
print("TEST BİTTİ:", gecen(), flush=True)
'''


def kod_paketi() -> str:
    dosyalar = subprocess.run(["git", "ls-files"], cwd=KOK, capture_output=True, text=True, check=True).stdout.splitlines()
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        for d in dosyalar:
            if d.endswith(".py") and not d.startswith(("egitim/", "arayuz/")) and "/sonuclar/" not in d:
                z.write(KOK / d, d)
    return base64.b64encode(tampon.getvalue()).decode()


def baslat(tekrar: int, tekrar_arac: int, sure: float, kuru: bool):
    kod = f"KOD = {kod_paketi()!r}\nTEKRAR = {tekrar}\nTEKRAR_ARAC = {tekrar_arac}\nSURE_SINIRI_SAAT = {sure}\n" + DEFTER_KODU
    compile(kod, "test.py", "exec")
    df = GECICI / DEFTER.split("/")[1]
    df.mkdir(parents=True, exist_ok=True)
    (df / "test.py").write_text(kod, encoding="utf-8")
    (df / "kernel-metadata.json").write_text(json.dumps({
        "id": DEFTER, "title": DEFTER.split("/")[1].replace("-", " "), "code_file": "test.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "machine_shape": "NvidiaTeslaT4", "dataset_sources": [], "competition_sources": [],
        "kernel_sources": [ADAPTOR_DEFTERI], "model_sources": []}, indent=1))
    print(f"Hazır: {df} (defter kodu {len(kod) // 1024} KB)")
    if kuru:
        return
    kaggle("kernels", "push", "-p", str(df))
    print(f"Başlatıldı: https://www.kaggle.com/code/{DEFTER}  (durum: kaggle_test.py durum)")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("islem", choices=["baslat", "durum", "log"])
    p.add_argument("--tekrar", type=int, default=1, help="zorlu testte her vaka kaç kez denensin")
    p.add_argument("--tekrar-arac", type=int, default=2, help="arac_secimi.py'de her istek kaç kez denensin")
    p.add_argument("--sure", type=float, default=4.0, help="bu kadar saatte bitmeyen koşu durdurulup yarım özetlenir")
    p.add_argument("--kuru", action="store_true")
    a = p.parse_args()
    if a.islem == "baslat":
        baslat(a.tekrar, a.tekrar_arac, a.sure, a.kuru)
    elif a.islem == "durum":
        print(kaggle("kernels", "status", DEFTER, yakala=True))
    else:
        print(_log(DEFTER))


if __name__ == "__main__":
    main()
