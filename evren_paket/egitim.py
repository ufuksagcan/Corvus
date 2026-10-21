import os
VERI = ''
VERI_OZETI = 'v2'
DENEME = False
V2_VERI = True
EPOCH = 1
SURE = 7.5
GIRDI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "girdi")
CALISMA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cikti")
KUR = False

import glob, json, lzma, base64, os, random, shutil, subprocess, sys, time
BASLANGIC = time.time()
os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")  # Unsloth tek GPU kullanır; Slurm kendi verdiğini zaten ayarlar
TABAN_MODEL = "unsloth/Qwen3-8B-bnb-4bit"  # asistanın bilgisayarda kullandığı modelle aynı
TOKENIZER = "Qwen/Qwen3-8B"               # resmi sohbet şablonu (asistanla birebir aynı)
MAX_UZUNLUK = 6144
EN_FAZLA_EPOCH = EPOCH    # kota sınırı; bkz. kaggle_egitim.py
SABIR = 2
OGRENME_ORANI = 1e-4
LORA_R = 16
DOGRULAMA_ORANI = 0.03 if V2_VERI else 0.06  # Colab defterinde 0.12; v2 tek epoch: doğrulama yalnız ölçü
CIKTI = "qwen3-asistan-lora"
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

if V2_VERI:  # v2: veri üretim defterinin çıktısı girdi olarak bağlı (gömülmez); çağrı başına çiftler + manifest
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

# --- egitim/bicimlendir.py ---
"""Sohbetleri eğitim örneklerine çevirir. Colab defteri bu dosyanın içeriğini aynen kullanır.

Her asistan mesajı ayrı bir örnek olur: model o ana kadarki konuşmanın tamamını görür ama
yalnızca o mesajı üretmeyi öğrenir (sistem, kullanıcı ve araç çıktısı token'ları kayba katılmaz).
İstem, asistanın çalışırken kullandığı şablonla birebir aynı şekilde (enable_thinking=False) üretilir.
"""
import random


def adimlara_ayir(konusma: dict) -> list[list[dict]]:
    mesajlar = konusma["messages"]
    return [mesajlar[: i + 1] for i, m in enumerate(mesajlar) if m["role"] == "assistant" and i > 0]


def tokenlestir(tokenizer, mesajlar: list[dict], araclar: list[dict], max_uzunluk: int) -> dict | None:
    istem = tokenizer.apply_chat_template(mesajlar[:-1], tools=araclar, tokenize=False,
                                          add_generation_prompt=True, enable_thinking=False)
    tam = tokenizer.apply_chat_template(mesajlar, tools=araclar, tokenize=False, enable_thinking=False)
    if not tam.startswith(istem):
        raise ValueError("Sohbet şablonu beklenmedik biçimde üretildi; istem tam metnin başı değil.")
    hedef = tam[len(istem):].rstrip("\n")  # "<|im_end|>" ile biter
    istem_ids = tokenizer(istem, add_special_tokens=False)["input_ids"]
    hedef_ids = tokenizer(hedef, add_special_tokens=False)["input_ids"]
    ids = istem_ids + hedef_ids
    if len(ids) > max_uzunluk:
        return None
    return {"input_ids": ids, "attention_mask": [1] * len(ids), "labels": [-100] * len(istem_ids) + hedef_ids}


def veri_setini_hazirla(konusmalar: list[dict], tokenizer, max_uzunluk: int = 4096,
                        dogrulama_orani: float = 0.12, tohum: int = 3407):
    """Konuşmaları önce eğitim/doğrulama diye böler, sonra adımlara ayırır.

    Bölme konuşma düzeyinde yapılır: aynı konuşmanın adımları iki tarafa dağılırsa doğrulama
    kaybı yanıltıcı derecede iyi çıkar.
    """
    sirali = list(konusmalar)
    random.Random(tohum).shuffle(sirali)
    n_dogrulama = max(4, round(len(sirali) * dogrulama_orani))
    bolumler = {"dogrulama": sirali[:n_dogrulama], "egitim": sirali[n_dogrulama:]}
    sonuc, atlanan = {}, 0
    for ad, grup in bolumler.items():
        ornekler = []
        for konusma in grup:
            for mesajlar in adimlara_ayir(konusma):
                ornek = tokenlestir(tokenizer, mesajlar, konusma["tools"], max_uzunluk)
                if ornek is None:
                    atlanan += 1
                else:
                    ornekler.append(ornek)
        sonuc[ad] = ornekler
    return sonuc["egitim"], sonuc["dogrulama"], atlanan


# ---------------------------------------------------------------- v2: çağrı başına çift
# egitim/veri/v2 her model çağrısını ayrı çift olarak kaydeder: istem, modelin o çağrıda gerçekten gördüğü metindir
# (şablon geçmişteki asistan mesajını üretim anındakinden farklı yazdığı için konuşma tek parça eğitilmez).
def cift_tokenlestir(tokenizer, cift: dict, manifest: dict, max_uzunluk: int) -> tuple[dict | None, str]:
    """(örnek, durum): durum "tamam", "uzun" ya da "sha1" (istem üretimdekiyle aynı kurulamadı)."""
    import hashlib
    mesajlar = [{"role": "system", "content": manifest["sistem_istemi"]}] + cift["mesajlar"]
    istem = tokenizer.apply_chat_template(mesajlar, tools=manifest["araclar"] if cift["araclar"] else None,
                                          tokenize=False, add_generation_prompt=True,
                                          enable_thinking=cift["dusunme"]) + cift["onek"]
    if hashlib.sha1(istem.encode("utf-8")).hexdigest() != cift["istem_sha1"]:
        return None, "sha1"
    istem_ids = tokenizer(istem, add_special_tokens=False)["input_ids"]
    hedef_ids = tokenizer(cift["hedef"] + "<|im_end|>", add_special_tokens=False)["input_ids"]
    ids = istem_ids + hedef_ids
    if len(ids) > max_uzunluk:
        return None, "uzun"
    return {"input_ids": ids, "attention_mask": [1] * len(ids), "labels": [-100] * len(istem_ids) + hedef_ids}, "tamam"


def ciftlerden_hazirla(vakalar: list[dict], manifest: dict, tokenizer, max_uzunluk: int = 6144,
                       dogrulama_orani: float = 0.06, tohum: int = 3407):
    """egitim_verisi_v2.jsonl satırları (vaka başına çiftler) -> eğitim ve doğrulama örnekleri. Bölme vaka
    düzeyindedir: aynı vakanın çiftleri iki tarafa dağılırsa doğrulama kaybı yanıltıcı iyi çıkar."""
    from collections import Counter
    sirali = sorted(vakalar, key=lambda v: v["id"])
    random.Random(tohum).shuffle(sirali)
    n_dogrulama = max(4, round(len(sirali) * dogrulama_orani))
    bolumler = {"dogrulama": sirali[:n_dogrulama], "egitim": sirali[n_dogrulama:]}
    sonuc, sayac = {}, Counter()
    for ad, grup in bolumler.items():
        ornekler = []
        for vaka in grup:
            for cift in vaka["ciftler"]:
                ornek, durum = cift_tokenlestir(tokenizer, cift, manifest, max_uzunluk)
                sayac[durum] += 1
                if ornek:
                    ornekler.append(ornek)
        sonuc[ad] = ornekler
    if sayac["sha1"] > 0.005 * max(1, sum(sayac.values())):
        raise ValueError(f"İstemlerin %{100 * sayac['sha1'] / sum(sayac.values()):.1f}'i üretimdekiyle aynı kurulamadı "
                         "(tokenizer, sistem istemi ya da araç tanımları farklı); eğitim durduruldu.")
    return sonuc["egitim"], sonuc["dogrulama"], dict(sayac)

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
        print(f"\n>>> {soru}\n{tokenizer.decode(cikti[0][girdi['input_ids'].shape[1]:], skip_special_tokens=False)}")
except Exception as e:
    print("Hızlı deneme çalışmadı (adaptör yine de kaydedildi):", e)
