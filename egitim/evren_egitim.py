"""LoRA eğitimini EVREN'de (SSB yapay zekâ platformu: Slurm + Apptainer, H200) koşmak için paket hazırlar.

Eğitim kodu Kaggle'dakiyle aynıdır (kaggle_egitim.AYARLAR + bicimlendir + EGITIM_KODU); yalnız yollar betiğin
kendi klasörüne bakar ve paketler her koşuda kurulmaz, konteynerde hazırdır. Paket:

    egitim.py            eğitim betiği (girdi/ altındaki veriyi okur, cikti/ altına yazar)
    girdi/uretilen_v2/   egitim_verisi_v2.jsonl + manifest.json
    egitim.def           Apptainer konteyner tanımı (unsloth, peft, bitsandbytes)
    model_indir.sh       taban modeli ve tokenizer'ı hf_onbellek/ altına indirir (internetli giriş düğümünde)
    egitim.sbatch        Slurm işi: tek GPU, konteynerde egitim.py
    BENIOKU.md           adımlar

Kullanım:
    python egitim/evren_egitim.py paket --veri <egitim_verisi_v2.jsonl> --manifest <manifest.json> [--deneme]
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

EGITIM = Path(__file__).resolve().parent
sys.path.insert(0, str(EGITIM))
from kaggle_egitim import defter_kodu  # noqa: E402

PAKET = EGITIM / "veri" / "uretilen" / "evren_paket"
BURASI = 'os.path.dirname(os.path.abspath(__file__))'

DEF = """Bootstrap: docker
From: pytorch/pytorch:2.7.1-cuda12.8-cudnn9-devel

%post
    pip install --no-cache-dir unsloth peft bitsandbytes accelerate

%environment
    export HF_HOME=${HF_HOME:-$PWD/hf_onbellek}
"""

MODEL_INDIR = """#!/bin/bash
# İnterneti olan düğümde (giriş düğümü) bir kez çalıştırın; eğitim düğümünün internete çıkması gerekmez.
set -e
cd "$(dirname "$0")"
export HF_HOME=$PWD/hf_onbellek
apptainer exec egitim.sif python -c "
from huggingface_hub import snapshot_download
for m in ('unsloth/Qwen3-8B-bnb-4bit', 'Qwen/Qwen3-8B'):
    snapshot_download(m, allow_patterns=None if 'bnb' in m else ['*.json', '*.txt', '*.model', '*.jinja'])
print('indi')
"
"""

SBATCH = """#!/bin/bash
#SBATCH --job-name=asistan-lora
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time={sure}
#SBATCH --output=cikti/egitim_%j.log
# EVREN'in istediği bölüm/hesap adı varsa aşağıdaki satırların başındaki ikinci # işaretini kaldırıp doldurun:
##SBATCH --partition=BOLUM_ADI
##SBATCH --account=HESAP_ADI
set -e
cd "$SLURM_SUBMIT_DIR"
mkdir -p cikti
export HF_HOME=$PWD/hf_onbellek HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
nvidia-smi
apptainer exec --nv egitim.sif python egitim.py
"""

BENIOKU = """# EVREN'de asistan eğitimi

Eğitim kodu Kaggle'dakiyle birebir aynı: Qwen3-8B (4 bit) üzerine LoRA, aynı ayarlar, aynı doğrulama.
Veri: {vaka} vaka, {cift} çift{deneme}.

## Adımlar

1. Bu klasörü EVREN'deki çalışma alanına yükleyin (zip'i açın).
2. Konteyneri kurun (bir kez, internetli düğümde): `apptainer build egitim.sif egitim.def`
   EVREN hazır bir PyTorch konteyneri sunuyorsa onu da kullanabilirsiniz; içinde `unsloth`, `peft`,
   `bitsandbytes`, `accelerate` kurulu olmalı.
3. Modeli indirin (bir kez, internetli düğümde): `bash model_indir.sh`
4. İşi gönderin: `sbatch egitim.sbatch` — durum: `squeue -u $USER`, kayıt: `cikti/egitim_<iş no>.log`
5. Bitince adaptör `cikti/qwen3-asistan-lora.zip` olur. İndirip projedeki `adapters/` klasörüne çıkarın.

## Veriyi değiştirirseniz

`girdi/uretilen_v2/egitim_verisi_v2.jsonl` içinde satır (vaka) silmek ya da bir çiftin `hedef` metnini düzeltmek
güvenlidir. `mesajlar` alanını değiştirmeyin: her çiftin istemi eğitimde yeniden kurulup `istem_sha1` ile
karşılaştırılır; tutmayan çift binde 5'i geçerse eğitim bilerek durur. `manifest.json` olduğu gibi kalmalı.

## Süre

Kaggle'daki T4'te bu veri ~13 saat sürüyordu. H200 çok daha hızlıdır; `egitim.sbatch` içindeki süre sınırı
({sure}) bol tutuldu. Eğitim kesilirse `cikti/checkpoints/` kalır; aynı klasörde `sbatch egitim.sbatch` kaldığı
adımdan sürdürür.
"""


def paket(veri: Path, manifest: Path, hedef: Path, deneme: bool, epoch: int, sure_sa: int) -> Path:
    satirlar = [s for s in veri.read_text(encoding="utf-8").splitlines() if s.strip()]
    cift = sum(len(json.loads(s)["ciftler"]) for s in satirlar)
    shutil.rmtree(hedef, ignore_errors=True)
    (hedef / "girdi" / "uretilen_v2").mkdir(parents=True)
    shutil.copyfile(veri, hedef / "girdi" / "uretilen_v2" / "egitim_verisi_v2.jsonl")
    shutil.copyfile(manifest, hedef / "girdi" / "uretilen_v2" / "manifest.json")
    # Süre sınırı Slurm'ünkinden yarım saat önce dolar: ara kayıt yazılıp temiz biter, sbatch yeniden sürdürür.
    kod, _ = defter_kodu(None, deneme, epoch, sure=sure_sa - 0.5, girdi=f'os.path.join({BURASI}, "girdi")',
                         calisma=f'os.path.join({BURASI}, "cikti")', kur=False)
    compile(kod, "egitim.py", "exec")
    (hedef / "egitim.py").write_text(kod, encoding="utf-8")
    (hedef / "egitim.def").write_text(DEF, encoding="utf-8")
    (hedef / "model_indir.sh").write_text(MODEL_INDIR, encoding="utf-8", newline="\n")
    (hedef / "egitim.sbatch").write_text(SBATCH.format(sure=f"{sure_sa:02d}:00:00"), encoding="utf-8", newline="\n")
    (hedef / "BENIOKU.md").write_text(BENIOKU.format(vaka=len(satirlar), cift=cift, sure=f"{sure_sa} saat",
                                                     deneme=" (deneme: 60 vaka, 12 adım)" if deneme else ""),
                                      encoding="utf-8")
    zip_yolu = shutil.make_archive(str(hedef), "zip", root_dir=hedef.parent, base_dir=hedef.name)
    print(f"Hazır: {hedef} ({len(satirlar)} vaka, {cift} çift) -> {zip_yolu}")
    return Path(zip_yolu)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("islem", choices=["paket"])
    p.add_argument("--veri", type=Path, required=True, help="egitim_verisi_v2.jsonl")
    p.add_argument("--manifest", type=Path, required=True, help="aynı seçim koşusunun manifest.json'u")
    p.add_argument("--cikti", type=Path, default=PAKET)
    p.add_argument("--deneme", action="store_true", help="60 vaka, 12 adım: kurulum ve kaydetme denemesi")
    p.add_argument("--epoch", type=int, default=1)
    p.add_argument("--sure", type=int, default=8, help="Slurm süre sınırı (saat)")
    a = p.parse_args()
    paket(a.veri, a.manifest, a.cikti, a.deneme, a.epoch, a.sure)


if __name__ == "__main__":
    main()
