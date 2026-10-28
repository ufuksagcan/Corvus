"""v2 üretim defterini buluttan (Claude bulut ortamı, KAGGLE_API_TOKEN tanımlı) başlatır, izler ve raporu indirir.

    python egitim/veri/v2/kaggle_v2.py baslat                    # bütün aşamalar, T4 x2, 11 saat sınırı
    python egitim/veri/v2/kaggle_v2.py baslat --deneme           # küçük ölçek: aile başına 3 tohum, 60 vaka
    KAGGLE_DEFTER=ufuksacan/kisisel-asistan-veri-v2-devam python egitim/veri/v2/kaggle_v2.py baslat \\
        --onceki-defter ufuksacan/kisisel-asistan-veri-v2        # yarıda kalanı sürdür (çıktısı girdi olur)
    python egitim/veri/v2/kaggle_v2.py durum
    python egitim/veri/v2/kaggle_v2.py rapor                     # rapor.zip -> egitim/veri/v2/uretilen/kaggle/<defter>/
    python egitim/veri/v2/kaggle_v2.py log

Paket çalışma ağacından gömülü (base64) zip olarak gider: veri seti yüklemesi gerekmez. Paketteki SURUM.txt hangi
committen (ve kirli mi) olduğunu yazar. Eğitim defteri bu defterin çıktısını girdi olarak bağlar (uretilen_v2/).
"""
import argparse
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

V2 = Path(__file__).resolve().parent
sys.path.insert(0, str(V2.parent))
from kaggle_bulut import _log, kaggle  # noqa: E402

KOK = V2.parents[2]
KULLANICI = os.environ.get("KAGGLE_KULLANICI", "ufuksacan")
DEFTER = os.environ.get("KAGGLE_DEFTER", f"{KULLANICI}/kisisel-asistan-veri-v2")
AKTAR = f"{KULLANICI}/kisisel-asistan-v2-aktar"
GECICI = V2 / "uretilen" / "kaggle_bulut"

# Pakete giren dosyalar: asistanın çalışma kodu (kök), zorlu ve gizli test, eski hattın yardımcıları, v2.
KALIPLAR = ["*.py", "tests/zorlu_test/*.py", "tests/gizli_test/*", "egitim/veri/*.py", "egitim/veri/v2/*.py",
            "egitim/veri/v2/TASARIM.md", "egitim/veri/v2/testler/*.jsonl"]

DEFTER_KODU = '''
import base64, glob, io, os, shutil, subprocess, sys, zipfile
W = "/kaggle/working"
zipfile.ZipFile(io.BytesIO(base64.b64decode(KOD))).extractall("/tmp/proje")
# Sürdürme: önceki defterin çıktısı girdi olarak bağlıysa uretilen_v2/ çalışma klasörüne kopyalanır; biten aşamalar
# (*.tamam) ve biten vakalar atlanır.
for d in glob.glob("/kaggle/input/**/uretilen_v2", recursive=True):
    if not os.path.exists(f"{W}/uretilen_v2"):
        shutil.copytree(d, f"{W}/uretilen_v2")
        print("Önceki koşudan:", len(os.listdir(d)), "dosya", flush=True)
os.environ["URETILEN_V2"] = f"{W}/uretilen_v2"
kod = subprocess.run([sys.executable, "-u", "/tmp/proje/egitim/veri/v2/kaggle_isle.py", *ARGUMANLAR]).returncode
print("kaggle_isle bitti, kod", kod, flush=True)
# Hata kodu defteri 'error' yapar ve o sürümün çıktısı başka deftere bağlanamaz; ön kontrol hatası dışında 0 döner.
if kod:
    raise SystemExit(kod)
'''

AKTAR_KODU = '''import base64, glob
z = sorted(glob.glob("/kaggle/input/**/rapor.zip", recursive=True))
assert z, "rapor.zip girdi olarak bağlı değil"
b = base64.b64encode(open(z[0], "rb").read()).decode()
print("AKTAR_BASLA", len(b), flush=True)
for i in range(0, len(b), 8000):
    print("AKTAR", i, b[i:i + 8000], flush=True)
print("AKTAR_BITTI", flush=True)
'''


def _git(*arg) -> str:
    return subprocess.run(["git", *arg], cwd=KOK, capture_output=True, text=True).stdout.strip()


def paket() -> tuple[str, int]:
    dosyalar = sorted({p for k in KALIPLAR for p in KOK.glob(k) if p.is_file() and "__pycache__" not in p.parts})
    kirli = bool(_git("status", "--porcelain", "--", *[str(d.relative_to(KOK)) for d in dosyalar]))
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        for d in dosyalar:
            z.write(d, d.relative_to(KOK).as_posix())
        z.writestr("SURUM.txt", f"{_git('rev-parse', '--short', 'HEAD')} {_git('rev-parse', '--abbrev-ref', 'HEAD')}"
                                f"{' (kirli çalışma ağacı)' if kirli else ''}\n")
    return base64.b64encode(tampon.getvalue()).decode(), len(dosyalar)


def baslat(a):
    if a.onceki_defter == DEFTER:
        sys.exit("Önceki defter ile başlatılacak defter aynı olamaz; KAGGLE_DEFTER ile başka bir ad verin.")
    arg = ["--sure", str(a.sure), "--olcek", str(a.olcek)]
    if a.deneme:
        arg += ["--limit", "60", "--sure", "3"]
    if a.limit:
        arg += ["--limit", str(a.limit)]
    if a.asamalar:
        arg += ["--asamalar", *a.asamalar]
    if a.yeniden:
        arg += ["--yeniden", *a.yeniden]
    if a.aile:
        arg += ["--aile", *a.aile]
    if a.baslangic:
        arg += ["--baslangic", str(a.baslangic)]
    kod_b64, n = paket()
    kod = f"KOD = {kod_b64!r}\nARGUMANLAR = {arg!r}\n" + DEFTER_KODU
    compile(kod, "isle.py", "exec")
    yalniz_sec = set(a.asamalar or []) == {"sec"}  # seçim GPU kotası harcamasın
    df = GECICI / DEFTER.split("/")[1]
    shutil.rmtree(df, ignore_errors=True)
    df.mkdir(parents=True)
    (df / "isle.py").write_text(kod, encoding="utf-8")
    (df / "kernel-metadata.json").write_text(json.dumps({
        "id": DEFTER, "title": DEFTER.split("/")[1].replace("-", " "), "code_file": "isle.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": not yalniz_sec, "enable_internet": True,
        **({} if yalniz_sec else {"machine_shape": "NvidiaTeslaT4"}), "dataset_sources": [], "competition_sources": [],
        "kernel_sources": [a.onceki_defter] if a.onceki_defter else [], "model_sources": []}, indent=1))
    print(f"Hazır: {df} ({n} dosya, defter {len(kod) // 1024} KB) | argümanlar: {' '.join(arg)}")
    if a.kuru:
        return
    kaggle("kernels", "push", "-p", str(df))
    print(f"Başlatıldı: https://www.kaggle.com/code/{DEFTER}")


def rapor():
    """rapor.zip'i küçük bir CPU defteriyle log üzerinden alır (kaggleusercontent bu ortamdan kapalı)."""
    df = GECICI / "aktar_v2"
    shutil.rmtree(df, ignore_errors=True)
    df.mkdir(parents=True)
    (df / "aktar.py").write_text(AKTAR_KODU, encoding="utf-8")
    (df / "kernel-metadata.json").write_text(json.dumps({
        "id": AKTAR, "title": AKTAR.split("/")[1].replace("-", " "), "code_file": "aktar.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": False, "enable_internet": False,
        "dataset_sources": [], "competition_sources": [], "kernel_sources": [DEFTER], "model_sources": []}, indent=1))
    kaggle("kernels", "push", "-p", str(df))
    for _ in range(90):
        time.sleep(20)
        d = kaggle("kernels", "status", AKTAR, yakala=True).lower()
        if "complete" in d or "error" in d:
            break
    parcalar, uzunluk = {}, None
    for satir in _log(AKTAR).splitlines():
        if satir.startswith("AKTAR_BASLA"):
            uzunluk = int(satir.split()[1])
        elif satir.startswith("AKTAR "):
            _, i, veri = satir.split(" ", 2)
            parcalar[int(i)] = veri
    b = "".join(parcalar[i] for i in sorted(parcalar))
    if uzunluk is None or len(b) != uzunluk:
        sys.exit(f"Aktarma eksik: {len(b)}/{uzunluk} karakter.")
    hedef = V2 / "uretilen" / "kaggle" / DEFTER.split("/")[1]
    shutil.rmtree(hedef, ignore_errors=True)
    hedef.mkdir(parents=True)
    zipfile.ZipFile(io.BytesIO(base64.b64decode(b))).extractall(hedef)
    print(f"{hedef}: {sorted(p.name for p in hedef.iterdir())}")
    ozet = hedef / "hat_ozeti.md"
    if ozet.exists():
        print(ozet.read_text(encoding="utf-8")[:3000])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("islem", choices=["baslat", "durum", "rapor", "log"])
    p.add_argument("--onceki-defter", help="çıktısı girdi olarak bağlanacak (sürdürülecek) defter")
    p.add_argument("--asamalar", nargs="*")
    p.add_argument("--yeniden", nargs="*")
    p.add_argument("--sure", type=float, default=11.0)
    p.add_argument("--olcek", type=float, default=1.0)
    p.add_argument("--limit", type=int)
    p.add_argument("--aile", nargs="+", help="hedefli koşu: yalnız bu aileler (tohumlar.py --aile)")
    p.add_argument("--baslangic", type=int, default=0, help="ilk tohum sırası: aynı aileleri yeniden koşarken "
                   "önceki cümleler tekrar yazılmasın diye (tohumlar.py --baslangic)")
    p.add_argument("--deneme", action="store_true", help="küçük ölçekli gerçek koşu, ayrı defterde (<defter>-deneme); "
                   "durum/rapor/log ile de verilir")
    p.add_argument("--kuru", action="store_true", help="defteri hazırla, gönderme")
    a = p.parse_args()
    global DEFTER
    if a.deneme:  # deneme koşusu ayrı defterde: asıl defterin sürümlerine ve çıktısına karışmasın
        DEFTER += "-deneme"
    if a.islem == "baslat":
        baslat(a)
    elif a.islem == "durum":
        print(kaggle("kernels", "status", DEFTER, yakala=True))
    elif a.islem == "rapor":
        rapor()
    else:
        print(_log(DEFTER)[-20000:])


if __name__ == "__main__":
    main()
