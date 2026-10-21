#!/bin/bash
#SBATCH --job-name=asistan-lora
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=8
#SBATCH --mem=64G
#SBATCH --time=08:00:00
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
