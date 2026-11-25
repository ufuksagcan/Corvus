"""LoRA eğitimini Colab yerine Kaggle'da, buluttan Kaggle API ile başlatır (qwen3_asistan_egitimi.ipynb'nin Kaggle hali).

Defterden farkları:
- Veri, defterin içine sıkıştırılmış olarak gömülür (veri seti yükleme adresi bu ortamda kapalı). Defter özeldir.
- Ara kayıt Drive yerine Kaggle çıktısına (/kaggle/working/checkpoints) yazılır. Kaggle oturumu en fazla 12 saat
  sürdüğü için eğitim SURE_SINIRI_SAAT dolunca ara kaydı yazıp temiz biter; bir sonraki koşu bu çıktıyı girdi olarak
  bağlayıp kaldığı adımdan sürer (--onceki-defter).
- Epoch üst sınırı 2: 2.850 konuşma ~3.800 eğitim adımı ve epoch başına ~15 milyon token ediyor (her örnekte ~3.800
  token'lık istem tekrarlanıyor); 6 epoch Kaggle GPU kotasına sığmaz. Doğrulama kaybı yine her epoch sonunda ölçülür,
  en iyi epoch saklanır. 11 Ekim denemesi: tek T4'te ~270 token/sn, örnek başına ~15 sn; tam veride epoch ~13-14 saat,
  yani epoch başına iki Kaggle oturumu.
- lora_dropout 0 (Unsloth'un birleşik LoRA çekirdekleri ancak böyle çalışır), doğrulama payı 0.06.

Kullanım (Claude bulut ortamında, KAGGLE_API_TOKEN tanımlı):
    python egitim/kaggle_egitim.py baslat --veri egitim/veri/uretilen/kaggle_cikti/uretilen/egitim_verisi.jsonl
    python egitim/kaggle_egitim.py durum
    python egitim/kaggle_egitim.py log          # defter bitince log'u (kayıp tablosu, hız, örnek cevaplar) yazdırır
    KAGGLE_DEFTER=ufuksacan/kisisel-asistan-egitim-devam python egitim/kaggle_egitim.py baslat --veri ... \\
        --onceki-defter ufuksacan/kisisel-asistan-egitim    # süre dolup yarıda kaldıysa kaldığı yerden sürdürür
    python egitim/kaggle_egitim.py baslat --model 4b --v2-veri <proje>/veri_temizlik/ikinci_eklenen/egitim_verisi_v2.jsonl \\
        --epoch 1     # küçük modeller: defter adı -4b / -06b ekiyle ayrılır, adaptör qwen3-4b-asistan-lora.zip
    python egitim/kaggle_egitim.py durum --model 4b
    python egitim/kaggle_egitim.py baslat --deneme ...      # ayrı defterde (-deneme); 60 konuşma, 12 adım: kurulum, doğrulama ve kaydetme çalışıyor mu

Bittiğinde adaptör defterin çıktısındadır (qwen3-asistan-lora.zip); Kaggle sayfasındaki Output sekmesinden indirilip
projedeki adapters/ klasörüne çıkarılır (egitim/README.md adım 4).
"""
import argparse
import base64
import hashlib
import json
import lzma
import os
import sys
from pathlib import Path

EGITIM = Path(__file__).resolve().parent
sys.path.insert(0, str(EGITIM / "veri"))
from kaggle_bulut import _log, kaggle  # noqa: E402

KULLANICI = os.environ.get("KAGGLE_KULLANICI", "ufuksacan")
DEFTER = os.environ.get("KAGGLE_DEFTER", f"{KULLANICI}/kisisel-asistan-egitim")
GECICI = EGITIM / "veri" / "uretilen" / "kaggle_bulut" / "egitim"

# Kaggle'da script olarak çalışan eğitim kodu. VERI, VERI_OZETI ve DENEME başına eklenir, bicimlendir.py araya girer.
AYARLAR = '''
import glob, json, lzma, base64, os, random, shutil, subprocess, sys, time
BASLANGIC = time.time()
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")  # Unsloth tek GPU kullanır; Slurm kendi verdiğini zaten ayarlar
TABAN_MODEL = globals().get("TABAN_MODEL", "unsloth/Qwen3-8B-bnb-4bit")  # asistanın bilgisayarda kullandığı model
TOKENIZER = globals().get("TOKENIZER", "Qwen/Qwen3-8B")  # resmi sohbet şablonu (Qwen3 ailesinde hepsi aynı)
MAX_UZUNLUK = 6144
EN_FAZLA_EPOCH = EPOCH    # kota sınırı; bkz. kaggle_egitim.py
SABIR = 2
OGRENME_ORANI = 1e-4
LORA_R = 16
DOGRULAMA_ORANI = 0.03 if V2_VERI else 0.06  # Colab defterinde 0.12; v2 tek epoch: doğrulama yalnız ölçü
CIKTI = globals().get("CIKTI", "qwen3-asistan-lora")
SURE_SINIRI_SAAT = SURE   # Kaggle oturumu 12 saatte kesilir (kota daha önce de bitebilir); kaydetme için pay
ARA_KAYIT_ADIM = 5 if DENEME else 50  # bu kadar optimizer adımında bir ara kayıt (çökme olursa kayıp sınırlı kalsın)
KAYIT_DIZINI = f"{CALISMA}/checkpoints"
os.makedirs(CALISMA, exist_ok=True)
os.chdir(CALISMA)


def gecen():
    return f"{(time.time() - BASLANGIC) / 3600:.2f} sa"


if KUR:  # Kaggle: her oturumda kurulur; EVREN: paketler konteynerde hazır
    subprocess.run("pip install -q --upgrade unsloth 2>&1 | tail -n 2", shell=True)
    subprocess.run("pip install -q peft bitsandbytes accelerate 2>&1 | tail -n 2", shell=True)
print("Kurulum bitti:", gecen(), flush=True)
subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv", shell=True)

if V2_VERI and globals().get("V2_GOMULU"):  # v2 verisi defterin içine gömülü (proje klasöründeki son set)
    import hashlib
    ham = lzma.decompress(base64.b64decode(V2_GOMULU))
    VERI_OZETI = hashlib.sha1(ham).hexdigest()[:12]
    konusmalar = [json.loads(s) for s in ham.decode("utf-8").splitlines() if s.strip()]
    manifest = json.loads(lzma.decompress(base64.b64decode(V2_MANIFEST)).decode("utf-8"))
    print(f"v2 verisi (gömülü, özet {VERI_OZETI}): {sum(len(k['ciftler']) for k in konusmalar)} çift", flush=True)
elif V2_VERI:  # v2: veri üretim defterinin çıktısı girdi olarak bağlı (gömülmez); çağrı başına çiftler + manifest
    import hashlib
    yollar = sorted(glob.glob(f"{GIRDI}/**/uretilen_v2/egitim_verisi_v2.jsonl", recursive=True))
    assert yollar, "egitim_verisi_v2.jsonl bulunamadı: veri üretim defterinin çıktısı girdi olarak bağlı değil."
    ham = open(yollar[0], "rb").read()
    VERI_OZETI = hashlib.sha1(ham).hexdigest()[:12]
    konusmalar = [json.loads(s) for s in ham.decode("utf-8").splitlines() if s.strip()]
    manifest = json.load(open(os.path.join(os.path.dirname(yollar[0]), "manifest.json"), encoding="utf-8"))
    print(f"v2 verisi: {yollar[0]} (özet {VERI_OZETI}), {sum(len(k['ciftler']) for k in konusmalar)} çift", flush=True)
else:
    konusmalar = [json.loads(s) for s in lzma.decompress(base64.b64decode(VERI)).decode("utf-8").splitlines() if s.strip()]
if DENEME:
    konusmalar = random.Random(0).sample(konusmalar, min(60, len(konusmalar)))
print(f"{len(konusmalar)} konuşma", flush=True)
'''

EGITIM_KODU = '''
import torch
try:
    from unsloth import FastLanguageModel
    UNSLOTH = True
except Exception as e:
    print("Unsloth kullanılamıyor, standart PEFT yolu kullanılacak:", e)
    UNSLOTH = False
import math
from transformers import (AutoTokenizer, DataCollatorForSeq2Seq, EarlyStoppingCallback, Trainer, TrainerCallback,
                          TrainingArguments)

# Önceki koşunun ara kaydı girdi olarak bağlıysa oradan sürer; veri değiştiyse sürdürmez.
onceki = sorted(glob.glob(f"{GIRDI}/**/checkpoints", recursive=True))
if onceki and not os.path.exists(KAYIT_DIZINI):
    eski_ozet = open(os.path.join(onceki[0], "veri_ozeti.txt")).read().strip()
    if eski_ozet != VERI_OZETI:
        raise SystemExit(f"Önceki ara kayıt başka veriyle yapılmış ({eski_ozet} != {VERI_OZETI}); sürdürülmedi.")
    shutil.copytree(onceki[0], KAYIT_DIZINI)
os.makedirs(KAYIT_DIZINI, exist_ok=True)
open(os.path.join(KAYIT_DIZINI, "veri_ozeti.txt"), "w").write(VERI_OZETI)
devam = any(d.startswith("checkpoint-") for d in os.listdir(KAYIT_DIZINI))
print("Önceki ara kayıttan sürüyor" if devam else "Baştan başlıyor", flush=True)

tokenizer = AutoTokenizer.from_pretrained(TOKENIZER)
if V2_VERI:
    egitim, dogrulama, sayac = ciftlerden_hazirla(konusmalar, manifest, tokenizer, MAX_UZUNLUK, DOGRULAMA_ORANI)
    atlanan = sayac.get("uzun", 0)
    print("Çiftler:", sayac, flush=True)
else:
    egitim, dogrulama, atlanan = veri_setini_hazirla(konusmalar, tokenizer, MAX_UZUNLUK, DOGRULAMA_ORANI)
if DENEME:
    dogrulama = dogrulama[:16]
uzunluk = [len(o["input_ids"]) for o in egitim]
print(f"Eğitim örneği: {len(egitim)} | doğrulama örneği: {len(dogrulama)} | çok uzun olduğu için atlanan: {atlanan}")
print(f"Epoch başına token: {sum(uzunluk):,} (ortalama {sum(uzunluk) // len(uzunluk)}, en uzun {max(uzunluk)})", flush=True)

HEDEF_MODULLER = ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]
if UNSLOTH:
    model, _ = FastLanguageModel.from_pretrained(model_name=TABAN_MODEL, max_seq_length=MAX_UZUNLUK,
                                                 load_in_4bit=True, dtype=None)
    model = FastLanguageModel.get_peft_model(
        model, r=LORA_R, lora_alpha=2 * LORA_R, lora_dropout=0, target_modules=HEDEF_MODULLER,
        bias="none", use_gradient_checkpointing="unsloth", random_state=3407)
else:
    from transformers import AutoModelForCausalLM
    from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
    model = AutoModelForCausalLM.from_pretrained(TABAN_MODEL, device_map={"": 0})
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = get_peft_model(model, LoraConfig(r=LORA_R, lora_alpha=2 * LORA_R, lora_dropout=0.05,
                                             target_modules=HEDEF_MODULLER, bias="none", task_type="CAUSAL_LM"))
model.print_trainable_parameters()
print("Model yüklendi:", gecen(), flush=True)


class SureSiniri(TrainerCallback):
    """Ara kaydı sık yazar; süre dolunca kaydedip eğitimi temiz durdurur (Kaggle 12. saatte çıktıyı kaydetmeden keser)."""
    durdu = False

    def on_step_end(self, args, state, control, **kw):
        if state.global_step % ARA_KAYIT_ADIM == 0:
            control.should_save = True
        if time.time() - BASLANGIC > SURE_SINIRI_SAAT * 3600:
            control.should_save = control.should_training_stop = True
            self.durdu = True

    def on_epoch_end(self, args, state, control, **kw):
        if self.durdu:  # süre dolunca durmak epoch sonu sayılıp doğrulama koşmasın (11 Ekim'de 33 dk sürdü)
            control.should_evaluate = False

    def on_log(self, args, state, control, logs=None, **kw):
        print(f"[{gecen()}] adım {state.global_step}/{state.max_steps} epoch {state.epoch or 0:.2f} {logs}", flush=True)


gpu = torch.cuda.is_available()
bf16 = gpu and torch.cuda.is_bf16_supported()
BATCH, BIRIKTIRME = 1, 8  # etkin batch = 8 örnek
epoch_basina_adim = math.ceil(len(egitim) / (BATCH * BIRIKTIRME))
toplam_adim = epoch_basina_adim * EN_FAZLA_EPOCH
args = TrainingArguments(
    output_dir=KAYIT_DIZINI,
    num_train_epochs=EN_FAZLA_EPOCH,
    max_steps=12 if DENEME else -1,
    per_device_train_batch_size=BATCH,
    per_device_eval_batch_size=BATCH,
    gradient_accumulation_steps=BIRIKTIRME,
    learning_rate=OGRENME_ORANI,
    lr_scheduler_type="cosine",
    warmup_steps=max(1, round(0.05 * toplam_adim)),
    weight_decay=0.01,
    logging_steps=max(1, epoch_basina_adim // 20),
    eval_strategy="epoch",
    save_strategy="epoch",
    save_total_limit=3,
    load_best_model_at_end=True,
    metric_for_best_model="eval_loss",
    prediction_loss_only=True,  # doğrulamada 151 bin x 4 bin logit toplanmasın (denemede örnek başına 11 sn)
    greater_is_better=False,
    bf16=bf16,
    fp16=gpu and not bf16,
    optim="adamw_8bit" if gpu else "adamw_torch",
    report_to="none",
    disable_tqdm=True,  # ilerleme on_log satırlarıyla izlenir; çubuklar log'u şişirir
    seed=3407,
)
sure = SureSiniri()
trainer = Trainer(
    model=model,
    args=args,
    train_dataset=egitim,
    eval_dataset=dogrulama,
    data_collator=DataCollatorForSeq2Seq(tokenizer, padding=True, label_pad_token_id=-100, pad_to_multiple_of=8),
    callbacks=[EarlyStoppingCallback(early_stopping_patience=SABIR), sure],
)
trainer.train(resume_from_checkpoint=devam)
gecmis = trainer.state.log_history
dogrulama_kaybi = {round(h["epoch"], 2): h["eval_loss"] for h in gecmis if "eval_loss" in h}
print("Doğrulama kaybı (epoch: kayıp):", dogrulama_kaybi, "| geçen", gecen(), flush=True)

if sure.durdu:
    print(f"SÜRE DOLDU: eğitim adım {trainer.state.global_step}/{trainer.state.max_steps}'te durdu, ara kayıt "
          f"çıktıda. Sürdürmek için bu defteri --onceki-defter ile bağlayıp yeniden başlatın.", flush=True)
    raise SystemExit(0)

en_iyi = min(dogrulama_kaybi, key=dogrulama_kaybi.get) if dogrulama_kaybi else None
model.save_pretrained(CIKTI)
with open(os.path.join(CIKTI, "egitim_raporu.json"), "w", encoding="utf-8") as f:
    json.dump({"en_uygun_epoch": en_iyi, "dogrulama_kaybi": dogrulama_kaybi, "gecmis": gecmis,
               "egitim_ornegi": len(egitim), "dogrulama_ornegi": len(dogrulama), "taban_model": TABAN_MODEL,
               "veri_ozeti": VERI_OZETI, "deneme": DENEME}, f, ensure_ascii=False, indent=2)
shutil.make_archive(CIKTI, "zip", root_dir=".", base_dir=CIKTI)
shutil.rmtree(KAYIT_DIZINI, ignore_errors=True)  # adaptör kaydedildi; çıktı küçük kalsın
print(f"EĞİTİM BİTTİ: en uygun epoch {en_iyi}, adaptör {CIKTI}.zip ({gecen()})", flush=True)

# Hızlı deneme: model araçları doğru çağırıyor ve Türkçe cevap veriyor mu? (adaptör kaydedildikten sonra)
try:
    if UNSLOTH:
        FastLanguageModel.for_inference(model)
    model.eval()
    if V2_VERI:  # sistem istemi + ilk çiftin bağlam mesajı (tarih, hafıza): çalışma anındaki istemin başı
        bas = [{"role": "system", "content": manifest["sistem_istemi"]}, konusmalar[0]["ciftler"][0]["mesajlar"][0]]
        araclar = manifest["araclar"]
    else:
        sohbet = next(k for k in konusmalar if k["mod"] == "sohbet")
        bas, araclar = [sohbet["messages"][0]], sohbet["tools"]
    for soru in ["Masaüstümde hangi dosyalar var?", "Merhaba, bugün nasılsın?",
                 "Yarın sabah 9'da toplantım var, bunu unutmamam lazım."]:
        mesajlar = [*bas, {"role": "user", "content": soru}]
        istem = tokenizer.apply_chat_template(mesajlar, tools=araclar, tokenize=False,
                                              add_generation_prompt=True, enable_thinking=False)
        girdi = tokenizer(istem, return_tensors="pt", add_special_tokens=False).to(model.device)
        with torch.no_grad():
            cikti = model.generate(**girdi, max_new_tokens=200, do_sample=False)
        print(f"\\n>>> {soru}\\n{tokenizer.decode(cikti[0][girdi['input_ids'].shape[1]:], skip_special_tokens=False)}")
except Exception as e:
    print("Hızlı deneme çalışmadı (adaptör yine de kaydedildi):", e)
'''


# --model: hangi Qwen3 boyutu eğitilecek. Hepsi aynı sohbet şablonunu kullanır, v2 çiftlerinin istem_sha1 denetimi
# bunu eğitim başında yine doğrular. Adaptör adı modele göre ayrılır ki adapters/ altında karışmasın.
MODELLER = {
    "8b": dict(taban="unsloth/Qwen3-8B-bnb-4bit", tokenizer="Qwen/Qwen3-8B", cikti="qwen3-asistan-lora", ek=""),
    "4b": dict(taban="unsloth/Qwen3-4B-bnb-4bit", tokenizer="Qwen/Qwen3-4B", cikti="qwen3-4b-asistan-lora", ek="-4b"),
    "0.6b": dict(taban="unsloth/Qwen3-0.6B-bnb-4bit", tokenizer="Qwen/Qwen3-0.6B", cikti="qwen3-0.6b-asistan-lora",
                 ek="-06b"),
}


def _sikistir(ham: bytes) -> str:
    return base64.b64encode(lzma.compress(ham, preset=9 | lzma.PRESET_EXTREME)).decode()


def defter_kodu(veri: Path | None, deneme: bool, epoch: int, sure: float = 10.5, girdi: str = repr("/kaggle/input"),
                calisma: str = repr("/kaggle/working"), kur: bool = True, model: str = "8b",
                v2_veri: Path | None = None) -> tuple[str, str]:
    """Eğitim betiği. `girdi` ve `calisma` Python ifadesidir (EVREN paketi betiğin kendi klasörünü kullanır).
    `v2_veri`: egitim_verisi_v2.jsonl yolu (yanında manifest.json); verilirse defterin içine gömülür."""
    m = MODELLER[model]
    model_bas = f"TABAN_MODEL = {m['taban']!r}\nTOKENIZER = {m['tokenizer']!r}\nCIKTI = {m['cikti']!r}\n"
    if v2_veri is not None:
        ham = v2_veri.read_bytes()
        bicim = (EGITIM / "bicimlendir.py").read_text(encoding="utf-8")
        bas = (f"import os\nVERI = ''\nVERI_OZETI = 'v2'\nDENEME = {deneme!r}\nV2_VERI = True\n"
               f"V2_GOMULU = {_sikistir(ham)!r}\nV2_MANIFEST = {_sikistir((v2_veri.parent / 'manifest.json').read_bytes())!r}\n"
               f"EPOCH = {epoch}\nSURE = {sure!r}\nGIRDI = {girdi}\nCALISMA = {calisma}\nKUR = {kur!r}\n" + model_bas)
        return bas + AYARLAR + "\n# --- egitim/bicimlendir.py ---\n" + bicim + EGITIM_KODU, hashlib.sha1(ham).hexdigest()[:12]
    if veri is None:  # v2: veri girdi olarak bağlanan üretim defterinden okunur, özeti defterde hesaplanır
        gomulu, ozet = "", "v2"
    else:
        ham = veri.read_bytes()
        ozet = hashlib.sha1(ham).hexdigest()[:12]
        gomulu = base64.b64encode(lzma.compress(ham, preset=9 | lzma.PRESET_EXTREME)).decode()
    bicim = (EGITIM / "bicimlendir.py").read_text(encoding="utf-8")
    bas = (f"import os\nVERI = {gomulu!r}\nVERI_OZETI = {ozet!r}\nDENEME = {deneme!r}\nV2_VERI = {veri is None!r}\n"
           f"EPOCH = {epoch}\nSURE = {sure!r}\nGIRDI = {girdi}\nCALISMA = {calisma}\nKUR = {kur!r}\n" + model_bas)
    return bas + AYARLAR + "\n# --- egitim/bicimlendir.py ---\n" + bicim + EGITIM_KODU, ozet


def defter_adi(model: str, deneme: bool) -> str:
    ad = os.environ.get("KAGGLE_DEFTER") or DEFTER + MODELLER[model]["ek"]
    return ad + "-deneme" if deneme else ad  # deneme asıl defterin sürümlerine karışmasın


def baslat(veri: Path | None, onceki_defter: str | None, deneme: bool, kuru: bool, v2_defter: str | None = None,
           epoch: int = 2, sure: float = 10.5, model: str = "8b", v2_veri: Path | None = None):
    defter = defter_adi(model, deneme)
    if onceki_defter == defter:
        sys.exit("Önceki defter ile başlatılacak defter aynı; KAGGLE_DEFTER ile başka bir defter adı verin.")
    kod, ozet = defter_kodu(None if v2_defter else veri, deneme, epoch, sure, model=model, v2_veri=v2_veri)
    compile(kod, "egitim.py", "exec")
    df = GECICI / defter.split("/")[1]
    df.mkdir(parents=True, exist_ok=True)
    (df / "egitim.py").write_text(kod, encoding="utf-8")
    (df / "kernel-metadata.json").write_text(json.dumps({
        "id": defter, "title": defter.split("/")[1].replace("-", " "), "code_file": "egitim.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "machine_shape": "NvidiaTeslaT4", "dataset_sources": [], "competition_sources": [],
        "kernel_sources": [d for d in (v2_defter, onceki_defter) if d], "model_sources": []}, indent=1))
    print(f"Hazır: {df} (veri özeti {ozet}, defter kodu {len(kod) // 1024} KB)")
    if kuru:
        return
    if not os.environ.get("KAGGLE_API_TOKEN") and not (Path.home() / ".kaggle").exists():
        sys.exit("KAGGLE_API_TOKEN tanımlı değil (Claude bulut ortamının ortam değişkenlerine eklenmeli).")
    kaggle("kernels", "push", "-p", str(df))
    print(f"Başlatıldı: https://www.kaggle.com/code/{defter}  (durum: kaggle_egitim.py durum)")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("islem", choices=["baslat", "durum", "log"])
    p.add_argument("--veri", type=Path, default=EGITIM / "veri" / "uretilen" / "egitim_verisi.jsonl")
    p.add_argument("--onceki-defter", help="süre dolup yarıda kalan eğitim defteri (kullanıcı/slug)")
    p.add_argument("--deneme", action="store_true", help="60 konuşma, 12 adım: kurulum ve kaydetme denemesi")
    p.add_argument("--kuru", action="store_true", help="hiçbir şey göndermeden defter klasörünü hazırla")
    p.add_argument("--v2-defter", help="v2 veri üretim defteri (kullanıcı/slug): çıktısındaki egitim_verisi_v2.jsonl "
                                       "girdi olarak bağlanır, --veri kullanılmaz")
    p.add_argument("--v2-veri", type=Path, help="egitim_verisi_v2.jsonl (yanında manifest.json): defterin içine gömülür; "
                                                 "veri GitHub'a girmez, proje klasöründen okunur")
    p.add_argument("--model", default="8b", choices=list(MODELLER), help="eğitilecek Qwen3 boyutu")
    p.add_argument("--epoch", type=int, default=2, help="en fazla epoch (v2 için 1 önerilir: çift bütçesi buna göre)")
    p.add_argument("--sure", type=float, default=10.5, help="eğitimin ara kaydı yazıp duracağı süre (saat); "
                                                            "haftalık kota bundan azsa onun altında verin")
    a = p.parse_args()
    if a.islem == "baslat":
        baslat(a.veri, a.onceki_defter, a.deneme, a.kuru, a.v2_defter, a.epoch, a.sure, a.model, a.v2_veri)
    elif a.islem == "durum":
        print(kaggle("kernels", "status", defter_adi(a.model, a.deneme), yakala=True))
    else:
        print(_log(defter_adi(a.model, a.deneme)))


if __name__ == "__main__":
    main()
