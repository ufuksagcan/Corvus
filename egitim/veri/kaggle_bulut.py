"""Kaggle üretimini tarayıcı olmadan, Kaggle API ile buluttan başlatır, izler ve sonucu indirir.

Gerekenler (bir kez, Claude bulut ortamında):
  1. Ağ erişimi: kaggle.com, www.kaggle.com, api.kaggle.com, storage.googleapis.com izinli alan adı olmalı
     (API; yükleme ve indirme imzalı Google Cloud Storage adresleriyle yapılır).
  2. KAGGLE_API_TOKEN ortam değişkeni: kaggle.com/settings/api -> "Generate New Token". Token sohbete yazılmaz.
     Bu token hesabın tamamına erişir (defter/veri seti oluşturma, GPU kotası); iş bitince aynı sayfadan silinebilir.
  3. pip install kaggle   (Kaggle CLI 2.x; KAGGLE_API_TOKEN'ı kendiliğinden okur)

Kullanım:
    python egitim/veri/kaggle_bulut.py baslat     # paketi kurar, veri setini günceller, defteri (T4 x2) başlatır
    python egitim/veri/kaggle_bulut.py durum      # koşu durumu (queued/running/complete/error)
    python egitim/veri/kaggle_bulut.py indir      # sonuc.zip + kayit.txt -> egitim/veri/uretilen/kaggle_cikti/
    python egitim/veri/kaggle_bulut.py baslat --kuru   # hiçbir şey göndermeden yüklenecek klasörleri hazırlar
    python egitim/veri/kaggle_bulut.py baslat --gomulu   # paketi veri seti yerine defterin içine gömer: yükleme
        # www.googleapis.com'a gider; o alan adı kapalıysa yalnızca api.kaggle.com ile başlatılır
    python egitim/veri/kaggle_bulut.py baslat --onceki-defter ufuksacan/notebook06c3c83166
        # yarıda kalan bir defterin çıktısını girdi olarak bağlar; onun uretilen/ dosyaları (*.tamam, *.islenen)
        # çalışma klasörüne kopyalanır, biten iş atlanır. Çıktıyı indirmeye gerek kalmaz. DİKKAT: Kaggle defterin
        # son BAŞARILI sürümünün çıktısını bağlar; hata verip duran sürümünkini değil (4 Ekim'de bu yüzden 3 Ekim'in
        # eski çıktısı geldi). Yalnızca son sürümü başarılı bitmiş bir defter için kullanın.
    KAGGLE_DEFTER=ufuksacan/kisisel-asistan-veri-tamamla python egitim/veri/kaggle_bulut.py baslat --gomulu \
        --onceki-defter ufuksacan/kisisel-asistan-veri-uretimi --yeniden senaryo:enjeksiyon,guvenlik yargic
        # asıl defterin çıktısı üzerinde yalnız bu aşamaları (senaryoda yalnız bu kategorileri) ayrı bir defterde
        # yeniden çalıştırır; indirirken de aynı KAGGLE_DEFTER verilir. Senaryo yenilenirse yargıç da yenilenmeli.

Defter, Kaggle arayüzündeki hücreyle aynı işi yapar (kaggle_calistir.py). Yüklenen zip açılmamışsa defter onu kendisi
açar. Kullanıcı adı KAGGLE_KULLANICI ortam değişkeninden, yoksa varsayılandan gelir.
"""
import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

VERI = Path(__file__).resolve().parent
KOK = VERI.parent.parent
KULLANICI = os.environ.get("KAGGLE_KULLANICI", "ufuksacan")
VERI_SETI = f"{KULLANICI}/kaggle-paket-zip"
# Kısmi yeniden koşu ayrı bir defterde yapılır (KAGGLE_DEFTER): asıl defterin son başarılı çıktısı girdi olarak kalır.
DEFTER = os.environ.get("KAGGLE_DEFTER", f"{KULLANICI}/kisisel-asistan-veri-uretimi")
GECICI = VERI / "uretilen" / "kaggle_bulut"
CIKTI = VERI / "uretilen" / "kaggle_cikti"

# Kaggle'da script olarak çalışan defter: arayüzdeki hücrenin aynısı, ayrıca açılmamış zip'i kendisi açar.
DEFTER_KODU = '''import glob, os, shutil, subprocess, sys, zipfile
# Girdi olarak bağlanmış önceki koşunun çıktısı (<kök>/uretilen/): kaggle_calistir.py bunları paketteki
# kopyaların yerine kullanır, böylece biten aşamalar ve işlenmiş kayıtlar atlanır.
for d in glob.glob('/kaggle/input/**/uretilen', recursive=True):
    if os.path.basename(os.path.dirname(d)) != 'veri' and not os.path.exists('/kaggle/working/uretilen'):
        shutil.copytree(d, '/kaggle/working/uretilen')
        print('Önceki koşudan:', sorted(os.listdir(d)))
a = glob.glob('/kaggle/input/**/egitim/veri/kaggle_calistir.py', recursive=True)
if GOMULU:  # paket defterin içinde (veri seti yüklenemeyen ortamlar için)
    import base64, io
    zipfile.ZipFile(io.BytesIO(base64.b64decode(GOMULU))).extractall('/tmp/paket')
    a = ['/tmp/paket/egitim/veri/kaggle_calistir.py']
if not a:
    z = glob.glob('/kaggle/input/**/kaggle_paket.zip', recursive=True)
    assert z, 'Girdi bulunamadı: veri seti deftere bağlı değil.'
    zipfile.ZipFile(z[0]).extractall('/tmp/paket')
    a = ['/tmp/paket/egitim/veri/kaggle_calistir.py']
if subprocess.run([sys.executable, '-u', a[0]], env={**os.environ, 'YENIDEN': YENIDEN}).returncode:
    raise SystemExit(open('/kaggle/working/kayit.txt').read()[-1500:])
'''


def kaggle(*arg, yakala=False):
    komut = ["kaggle", *arg]
    print("$", " ".join(komut), flush=True)
    # kernels push, reddedildiğinde de ("Maximum weekly GPU quota ... reached") 0 ile döner: çıktısı denetlenir
    gonder = arg[:2] == ("kernels", "push")
    r = subprocess.run(komut, capture_output=yakala or gonder, text=True)
    if gonder and not yakala:
        print(r.stdout.strip(), r.stderr.strip(), sep="\n", flush=True)
    if r.returncode != 0 or (gonder and "error" in (r.stdout + r.stderr).lower()):
        if yakala:
            print(r.stdout, r.stderr, sep="\n")
        sys.exit(f"Kaggle komutu başarısız: {' '.join(komut)}")
    return r.stdout if yakala else ""


def hazirla(onceki_defter: str | None = None, gomulu: bool = False, yeniden: str = ""):
    subprocess.run([sys.executable, str(VERI / "kaggle_paket.py")], check=True)
    shutil.rmtree(GECICI, ignore_errors=True)
    vs, df = GECICI / "veri_seti", GECICI / "defter"
    vs.mkdir(parents=True)
    df.mkdir(parents=True)
    shutil.copy2(VERI / "uretilen" / "kaggle_paket.zip", vs / "kaggle_paket.zip")
    (vs / "dataset-metadata.json").write_text(json.dumps({
        "title": "kaggle paket zip", "id": VERI_SETI, "licenses": [{"name": "CC-BY-4.0"}]}, indent=1))
    paket = base64.b64encode((vs / "kaggle_paket.zip").read_bytes()).decode() if gomulu else ""
    (df / "calistir.py").write_text(f"GOMULU = {paket!r}\nYENIDEN = {yeniden!r}\n" + DEFTER_KODU, encoding="utf-8")
    (df / "kernel-metadata.json").write_text(json.dumps({
        "id": DEFTER, "title": DEFTER.split("/")[1].replace("-", " "), "code_file": "calistir.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "machine_shape": "NvidiaTeslaT4",  # Kaggle'da T4 x2
        "dataset_sources": [] if gomulu else [VERI_SETI], "competition_sources": [],
        "kernel_sources": [onceki_defter] if onceki_defter else [], "model_sources": []},
        indent=1))
    return vs, df


def baslat(kuru: bool, onceki_defter: str | None = None, gomulu: bool = False, yeniden: str = ""):
    if yeniden and not onceki_defter:
        sys.exit("--yeniden yalnızca --onceki-defter ile anlamlı (diğer aşamaların çıktısı oradan gelir).")
    if onceki_defter == DEFTER:
        sys.exit("Önceki defter ile başlatılacak defter aynı; KAGGLE_DEFTER ile başka bir defter adı verin.")
    vs, df = hazirla(onceki_defter, gomulu, yeniden)
    print(f"Hazır: {vs} ve {df}")
    if kuru:
        return
    if not os.environ.get("KAGGLE_API_TOKEN") and not (Path.home() / ".kaggle").exists():
        sys.exit("KAGGLE_API_TOKEN tanımlı değil (Claude bulut ortamının ortam değişkenlerine eklenmeli).")
    if gomulu:
        kaggle("kernels", "push", "-p", str(df))
        print(f"Başlatıldı: https://www.kaggle.com/code/{DEFTER}  (durum: kaggle_bulut.py durum)")
        return
    mevcut = subprocess.run(["kaggle", "datasets", "status", VERI_SETI], capture_output=True, text=True)
    if mevcut.returncode == 0 and "ready" in mevcut.stdout.lower():
        kaggle("datasets", "version", "-p", str(vs), "-m", "paket güncellendi")
    else:
        kaggle("datasets", "create", "-p", str(vs))
    # Veri setinin işlenmesi birkaç dakika sürebilir; defter işlenmiş sürümü kullanır.
    for _ in range(60):
        if "ready" in kaggle("datasets", "status", VERI_SETI, yakala=True).lower():
            break
        subprocess.run(["sleep", "10"])
    kaggle("kernels", "push", "-p", str(df))
    print(f"Başlatıldı: https://www.kaggle.com/code/{DEFTER}  (durum: kaggle_bulut.py durum)")


def durum():
    print(kaggle("kernels", "status", DEFTER, yakala=True))


AKTAR = f"{KULLANICI}/kisisel-asistan-cikti-aktar"
# Çıktı dosyaları www.kaggleusercontent.com'dan iner; o alan adı kapalıysa küçük bir CPU defteri (GPU kotası
# harcamaz) üretim defterinin çıktısını girdi olarak bağlar ve sonuc.zip'i base64 satırları olarak log'a yazar.
# Log, API yanıtının içinde gelir (api.kaggle.com).
AKTAR_KODU = '''import base64, glob
z = sorted(glob.glob('/kaggle/input/**/' + DOSYA, recursive=True))
assert z, DOSYA + ' girdi olarak bağlı değil'
b = base64.b64encode(open(z[0], 'rb').read()).decode()
print('AKTAR_BASLA', len(b), flush=True)
for i in range(0, len(b), 8000):
    print('AKTAR', i, b[i:i + 8000], flush=True)
print('AKTAR_BITTI', flush=True)
'''


def _log(defter: str) -> str:
    from kaggle.api.kaggle_api_extended import KaggleApi
    from kagglesdk.kernels.types.kernels_api_service import ApiListKernelSessionOutputRequest
    api = KaggleApi()
    api.authenticate()
    sahip, slug = defter.split("/")
    with api.build_kaggle_client() as k:
        r = ApiListKernelSessionOutputRequest()
        r.user_name, r.kernel_slug = sahip, slug
        yanit = k.kernels.kernels_api_client.list_kernel_session_output(r)
    return "".join(x.get("data", "") for x in json.loads(yanit.log or "[]"))


def indir(log_ile: bool = False, dosya: str = "sonuc.zip"):
    """dosya: log üzerinden alınacak çıktı (eğitim defterinde ör. qwen3-4b-asistan-lora.zip)."""
    shutil.rmtree(CIKTI, ignore_errors=True)
    CIKTI.mkdir(parents=True)
    (CIKTI / "kayit_log.txt").write_text(_log(DEFTER), encoding="utf-8")
    if not log_ile:
        kaggle("kernels", "output", DEFTER, "-p", str(CIKTI))
        print("İndirildi:", sorted(p.name for p in CIKTI.iterdir()))
        return
    df = GECICI / "aktar"
    shutil.rmtree(df, ignore_errors=True)
    df.mkdir(parents=True)
    (df / "aktar.py").write_text(f"DOSYA = {dosya!r}\n" + AKTAR_KODU, encoding="utf-8")
    (df / "kernel-metadata.json").write_text(json.dumps({
        "id": AKTAR, "title": "kisisel asistan cikti aktar", "code_file": "aktar.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": False, "enable_internet": False,
        "dataset_sources": [], "competition_sources": [], "kernel_sources": [DEFTER], "model_sources": []},
        indent=1))
    kaggle("kernels", "push", "-p", str(df))
    for _ in range(90):
        subprocess.run(["sleep", "20"])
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
        sys.exit(f"Aktarma eksik: {len(b)}/{uzunluk} karakter (log kesilmiş olabilir).")
    (CIKTI / dosya).write_bytes(base64.b64decode(b))
    shutil.unpack_archive(CIKTI / dosya, CIKTI / "uretilen")
    print("Log üzerinden alındı:", sorted(p.name for p in (CIKTI / "uretilen").iterdir()))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("islem", choices=["baslat", "durum", "indir"])
    p.add_argument("--kuru", action="store_true", help="hiçbir şey göndermeden klasörleri hazırla")
    p.add_argument("--log-ile", action="store_true", help="indir: dosyaları log üzerinden al (kaggleusercontent kapalıysa)")
    p.add_argument("--dosya", default="sonuc.zip", help="indir --log-ile: defter çıktısındaki hangi zip alınsın")
    p.add_argument("--gomulu", action="store_true", help="paketi defterin içine göm (veri seti yükleme yok)")
    p.add_argument("--onceki-defter", help="çıktısı kaldığı yerden sürdürülecek defter (kullanıcı/slug)")
    p.add_argument("--yeniden", nargs="*", default=[],
                   help="önceki çıktı bağlıyken yeniden çalışacak aşamalar, ör. senaryo:enjeksiyon,guvenlik yargic")
    a = p.parse_args()
    {"baslat": lambda: baslat(a.kuru, a.onceki_defter, a.gomulu, " ".join(a.yeniden)), "durum": durum,
     "indir": lambda: indir(a.log_ile, a.dosya)}[a.islem]()


if __name__ == "__main__":
    main()
