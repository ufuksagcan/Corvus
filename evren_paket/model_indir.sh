#!/bin/bash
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
