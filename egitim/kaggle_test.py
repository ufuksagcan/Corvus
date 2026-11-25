"""Asistan testlerini (tests/arac_secimi.py ve tests/zorlu_test) Kaggle'da temel model ve LoRA adaptörüyle yan yana koşar.

Kullanıcının bilgisayarı açık olmadığında karşılaştırma buluttan yapılabilsin diye. İki T4'ün birinde temel model, ötekinde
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
    KAGGLE_DEFTER=ufuksacan/kisisel-asistan-test-pr2 python egitim/kaggle_test.py baslat --adaptorsuz --tekrar 2 \\
        --dal origin/claude/kod-duzeltmeleri-bulut-r1v394    # bir daldaki kodu adaptörsüz ölç (iki GPU'ya bölünmüş)
    python egitim/kaggle_test.py baslat --model 4b --dal origin/<dal>   # 4B: temel model ile 4B adaptörü yan yana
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
from kaggle_egitim import MODELLER  # noqa: E402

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
SET_ARG = "" if SET == "zorlu" else f"--set {SET} "  # eski dallardaki calistir.py --set bilmez


def gecen():
    return f"{(time.time() - BASLANGIC) / 3600:.2f} sa"


subprocess.run('pip install -q "transformers>=5.0" bitsandbytes peft accelerate python-dotenv 2>&1 | tail -n 2', shell=True)
import transformers, torch
print("transformers", transformers.__version__, "| torch", torch.__version__, "| GPU", torch.cuda.device_count(), flush=True)
from huggingface_hub import snapshot_download
snapshot_download(MODEL["taban"])
snapshot_download(MODEL["tokenizer"], allow_patterns=["*.json", "*.txt", "*.model", "*.jinja"])
print("Kurulum ve model indirme bitti:", gecen(), flush=True)

zipfile.ZipFile(io.BytesIO(base64.b64decode(KOD))).extractall(f"{W}/repo")
yol = f"{W}/repo/llm_manager.py"
metin = open(yol, encoding="utf-8").read()
open(yol, "w", encoding="utf-8").write(metin.replace("torch.bfloat16", "torch.float16"))  # T4'te bf16 yok
yol = f"{W}/repo/config.py"  # test edilen model (4B / 0.6B): asistan aynı kodla bu modeli yükler
metin = open(yol, encoding="utf-8").read()
if "ASISTAN_MODEL" in metin:  # yeni config.py: model .env/ortam değişkeniyle seçilir
    boyut = {"qwen3-asistan-lora": "8b", "qwen3-4b-asistan-lora": "4b", "qwen3-0.6b-asistan-lora": "0.6b"}[MODEL["cikti"]]
    os.environ["ASISTAN_MODEL"] = boyut
    MODEL["adaptor_klasoru"] = MODEL["cikti"]
else:  # eski config.py: model adı sabit yazılı, adaptör qwen3-asistan-lora klasöründe aranır
    for eski, yeni in (('"unsloth/Qwen3-8B-bnb-4bit"', repr(MODEL["taban"])), ('"Qwen/Qwen3-8B"', repr(MODEL["tokenizer"]))):
        assert eski in metin, f"config.py içinde {eski} yok"
        metin = metin.replace(eski, yeni)
    MODEL["adaptor_klasoru"] = "qwen3-asistan-lora"
open(yol, "w", encoding="utf-8").write(metin)
os.makedirs(f"{W}/yer_tutucu", exist_ok=True)
open(f"{W}/yer_tutucu/pyautogui.py", "w").write("FAILSAFE = True\\nPAUSE = 0.05\\n")
for is_ in PLAN:
    shutil.copytree(f"{W}/repo", f"{W}/{is_['ad']}")
    if is_["adaptor"]:
        adaptor = glob.glob(f"/kaggle/input/**/{MODEL['cikti']}/adapter_config.json", recursive=True)
        assert adaptor, "Adaptör bulunamadı: eğitim defterinin çıktısı girdi olarak bağlı değil."
        shutil.copytree(os.path.dirname(adaptor[0]), f"{W}/{is_['ad']}/adapters/{MODEL['adaptor_klasoru']}")


def kos(is_):
    ad = is_["ad"]
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(is_["gpu"]), "PYTHONPATH": f"{W}/yer_tutucu", "PYTHONIOENCODING": "utf-8"}
    komutlar = [f"cd {W}/{ad}"]
    if is_["arac_secimi"]:
        komutlar.append(f"python -u tests/arac_secimi.py --tekrar {TEKRAR_ARAC} > {W}/{ad}_arac_secimi.txt 2>&1")
    zorlu = f"python -u tests/zorlu_test/calistir.py {SET_ARG}--tekrar {TEKRAR} --cikti {W}/{ad}_zorlu.jsonl"
    for kat in is_["kategoriler"] or [None]:
        komutlar.append(f"{zorlu}{f' --kategori {kat}' if kat else ''} >> {W}/{ad}_zorlu_log.txt 2>&1")
    return subprocess.Popen("; ".join(komutlar), shell=True, env=env)


surecler = {is_["ad"]: kos(is_) for is_ in PLAN}
while any(s.poll() is None for s in surecler.values()) and time.time() - BASLANGIC < SURE_SINIRI_SAAT * 3600:
    time.sleep(60)
for ad, s in surecler.items():
    if s.poll() is None:
        print(f"SÜRE DOLDU: {ad} durduruldu ({gecen()}); yarım sonuç özetleniyor.", flush=True)
        s.kill()

adlar = list(surecler)
if BIRLESTIR:  # aynı kodun kategorileri iki GPU'ya bölündüyse tek sonuç da yazılır
    with open(f"{W}/birlesik_zorlu.jsonl", "w", encoding="utf-8") as f:
        for ad in surecler:
            if os.path.exists(f"{W}/{ad}_zorlu.jsonl"):
                f.write(open(f"{W}/{ad}_zorlu.jsonl", encoding="utf-8").read())
    open(f"{W}/birlesik_zorlu_log.txt", "w").write("")
    shutil.copytree(f"{W}/{PLAN[0]['ad']}", f"{W}/birlesik")
    adlar.append("birlesik")
for ad in adlar:
    if os.path.exists(f"{W}/{ad}_arac_secimi.txt"):
        print(f"\\n===== {ad}: arac_secimi =====")
        print("".join(open(f"{W}/{ad}_arac_secimi.txt", encoding="utf-8").readlines()[-45:]))
    if os.path.exists(f"{W}/{ad}_zorlu.jsonl"):
        subprocess.run(f"cd {W}/{ad} && python tests/zorlu_test/calistir.py {SET_ARG}--ozet {W}/{ad}_zorlu.jsonl", shell=True,
                       env={**os.environ, "PYTHONPATH": f"{W}/yer_tutucu"})
        print(f"===== {ad}: zorlu test =====")
        print("".join(open(f"{W}/{ad}_zorlu.md", encoding="utf-8").readlines()[:20]))
    print(f"===== {ad}: zorlu test log sonu =====")
    print("".join(open(f"{W}/{ad}_zorlu_log.txt", encoding="utf-8").readlines()[-8:]))
with zipfile.ZipFile(f"{W}/sonuc.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for d in glob.glob(f"{W}/*_arac_secimi.txt") + glob.glob(f"{W}/*_zorlu*"):
        z.write(d, os.path.basename(d))
for ad in ["repo", *adlar]:
    shutil.rmtree(f"{W}/{ad}", ignore_errors=True)
print("TEST BİTTİ:", gecen(), flush=True)
'''


def kod_paketi(dal: str | None) -> str:
    """Uygulama ve test dosyaları: çalışma ağacından ya da --dal ile verilen git dalından/committen."""
    liste = ["git", "ls-tree", "-r", "--name-only", dal] if dal else ["git", "ls-files"]
    dosyalar = subprocess.run(liste, cwd=KOK, capture_output=True, text=True, check=True).stdout.splitlines()
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        for d in dosyalar:
            # Gizli test vaka.py'yi ve dünya modüllerini egitim/veri/v2'den alır; cümleleri jsonl dosyalarındadır.
            gerekli = d.endswith(".py") and (not d.startswith(("egitim/", "arayuz/")) or d.startswith("egitim/veri/"))
            if (gerekli or d.startswith("tests/gizli_test/")) and "/sonuclar/" not in d:
                icerik = (subprocess.run(["git", "show", f"{dal}:{d}"], cwd=KOK, capture_output=True, check=True).stdout
                          if dal else (KOK / d).read_bytes())
                z.writestr(d, icerik)
    return base64.b64encode(tampon.getvalue()).decode()


# --adaptorsuz: aynı kod iki GPU'da, kategoriler bölünerek (toplam süre yarıya iner); sonuç ayrıca birleştirilir.
BOLUM = (["arac_secimi", "arguman", "eksik_bilgi", "enjeksiyon", "arac_hatasi"],
         ["zincir", "aracsiz", "guvenlik", "uzun_baglam", "yazim_argo"])


def defter_adi(model: str) -> str:
    return os.environ.get("KAGGLE_DEFTER") or f"{KULLANICI}/kisisel-asistan-test" + MODELLER[model]["ek"]


def baslat(tekrar: int, tekrar_arac: int, sure: float, kuru: bool, dal: str | None, adaptorsuz: bool,
           test_seti: str = "zorlu", adaptor_defteri: str | None = None, model: str = "8b"):
    DEFTER = defter_adi(model)
    adaptor_defteri = adaptor_defteri or ADAPTOR_DEFTERI + MODELLER[model]["ek"]
    if adaptorsuz:
        plan = [dict(ad="kod_a", gpu=0, adaptor=False, arac_secimi=True, kategoriler=BOLUM[0]),
                dict(ad="kod_b", gpu=1, adaptor=False, arac_secimi=False, kategoriler=BOLUM[1])]
    else:
        plan = [dict(ad="temel", gpu=0, adaptor=False, arac_secimi=True, kategoriler=None),
                dict(ad="adaptorlu", gpu=1, adaptor=True, arac_secimi=True, kategoriler=None)]
    kod = (f"KOD = {kod_paketi(dal)!r}\nTEKRAR = {tekrar}\nTEKRAR_ARAC = {tekrar_arac}\nSURE_SINIRI_SAAT = {sure}\n"
           f"PLAN = {plan!r}\nBIRLESTIR = {adaptorsuz!r}\nSET = {test_seti!r}\nMODEL = {MODELLER[model]!r}\n" + DEFTER_KODU)
    compile(kod, "test.py", "exec")
    df = GECICI / DEFTER.split("/")[1]
    df.mkdir(parents=True, exist_ok=True)
    (df / "test.py").write_text(kod, encoding="utf-8")
    (df / "kernel-metadata.json").write_text(json.dumps({
        "id": DEFTER, "title": DEFTER.split("/")[1].replace("-", " "), "code_file": "test.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "machine_shape": "NvidiaTeslaT4", "dataset_sources": [], "competition_sources": [],
        "kernel_sources": [] if adaptorsuz else [adaptor_defteri], "model_sources": []}, indent=1))
    print(f"Hazır: {df} (defter kodu {len(kod) // 1024} KB, kod: {dal or 'çalışma ağacı'})")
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
    p.add_argument("--dal", help="kodu çalışma ağacı yerine bu git dalından/committen al (ör. origin/<dal>)")
    p.add_argument("--adaptorsuz", action="store_true",
                   help="adaptör karşılaştırması yerine aynı kodu iki GPU'da kategorileri bölerek koş")
    p.add_argument("--set", default="zorlu", choices=["zorlu", "gizli"],
                   help="gizli: MASSIVE test bölümü ve kullanıcının istekleri (tests/gizli_test); eğitimde hiç görülmez")
    p.add_argument("--adaptor-defteri", help="adaptörün alınacağı eğitim defteri (varsayılan: modelin eğitim defteri)")
    p.add_argument("--model", default="8b", choices=list(MODELLER), help="test edilecek Qwen3 boyutu")
    p.add_argument("--kuru", action="store_true")
    a = p.parse_args()
    if a.islem == "baslat":
        baslat(a.tekrar, a.tekrar_arac, a.sure, a.kuru, a.dal, a.adaptorsuz, a.set, a.adaptor_defteri, a.model)
    elif a.islem == "durum":
        print(kaggle("kernels", "status", defter_adi(a.model), yakala=True))
    else:
        print(_log(defter_adi(a.model)))


if __name__ == "__main__":
    main()
