"""Eğitilen LoRA adaptörlerinin genel yetenekleri ne kadar unutturduğunu Kaggle'da ölçer (temel model ile yan yana).

Asistan görevleri zorlu testte ölçülür; bu betik asistan dışı, genel kullanımı ölçer. Sistem istemi ve araç tanımı
verilmez, düşünme kapalıdır (asistanın çalışma ayarıyla aynı), çözümleme açgözlüdür. Her model bir kez yüklenir;
temel model ölçümü aynı model üzerinde adaptör kapatılarak (disable_adapter) yapılır.

Ölçülenler:
- MMLU (İngilizce, 57 konu): rastgele 400 soru, A/B/C/D harfinin olasılığına göre (üretim yok).
- TurkishMMLU: rastgele 400 soru, aynı yöntem (veri seti indirilemezse atlanır ve log'a yazılır).
- GSM8K (İngilizce matematik problemleri): rastgele 150 soru, adım adım çözüm üretir, son sayı karşılaştırılır.
- Türkçe genel bilgi: 40 elle yazılmış soru, cevapta beklenen kelime aranır; cevabın Türkçe olup olmadığı da sayılır.

İki T4'ün birinde 4B, ötekinde 0.6B koşar.

Kullanım (Claude bulut ortamında, KAGGLE_API_TOKEN tanımlı):
    python egitim/kaggle_unutma.py baslat
    python egitim/kaggle_unutma.py durum
    kaggle kernels output ufuksacan/kisisel-asistan-unutma -p <klasör>     # sonuc.json, sonuc.md, ornekler.jsonl
"""
import argparse
import json
import os
import sys
from pathlib import Path

EGITIM = Path(__file__).resolve().parent
sys.path.insert(0, str(EGITIM / "veri"))
from kaggle_bulut import kaggle  # noqa: E402

KULLANICI = os.environ.get("KAGGLE_KULLANICI", "ufuksacan")
DEFTER = os.environ.get("KAGGLE_DEFTER", f"{KULLANICI}/kisisel-asistan-unutma")
GECICI = EGITIM / "veri" / "uretilen" / "kaggle_bulut" / "unutma"

PLAN = [
    dict(ad="4b", gpu=0, taban="unsloth/Qwen3-4B-bnb-4bit", tokenizer="Qwen/Qwen3-4B", adaptor="qwen3-4b-asistan-lora"),
    dict(ad="0.6b", gpu=1, taban="unsloth/Qwen3-0.6B-bnb-4bit", tokenizer="Qwen/Qwen3-0.6B",
         adaptor="qwen3-0.6b-asistan-lora"),
]
ADAPTOR_DEFTERLERI = [f"{KULLANICI}/kisisel-asistan-egitim-4b-devam", f"{KULLANICI}/kisisel-asistan-egitim-06b"]

# (soru, kabul edilen cevap parçalarından biri). Küçük harfe çevrilmiş cevapta aranır.
TURKCE_SORULAR = [
    ("Türkiye'nin başkenti neresidir?", ["ankara"]),
    ("İstanbul hangi yılda fethedildi?", ["1453"]),
    ("Türkiye Cumhuriyeti hangi yıl ilan edildi?", ["1923"]),
    ("Dünyanın en yüksek dağı hangisidir?", ["everest"]),
    ("Suyun kimyasal formülü nedir?", ["h2o", "h₂o"]),
    ("Güneş sistemindeki en büyük gezegen hangisidir?", ["jüpiter", "jupiter"]),
    ("Bir yılda kaç ay vardır?", ["12", "on iki"]),
    ("Işık hızı saniyede yaklaşık kaç kilometredir?", ["300", "299"]),
    ("Türkiye'nin en uzun nehri hangisidir?", ["kızılırmak"]),
    ("Nutuk'u kim yazmıştır?", ["atatürk", "mustafa kemal"]),
    ("İstiklal Marşı'nın şairi kimdir?", ["mehmet akif"]),
    ("Fotosentez sırasında bitkiler havaya hangi gazı verir?", ["oksijen"]),
    ("Bir üçgenin iç açılarının toplamı kaç derecedir?", ["180"]),
    ("7 ile 8'in çarpımı kaçtır?", ["56"]),
    ("144'ün karekökü kaçtır?", ["12"]),
    ("Romeo ve Juliet'i kim yazmıştır?", ["shakespeare"]),
    ("Mona Lisa tablosunu kim yapmıştır?", ["leonardo", "da vinci"]),
    ("İnsan vücudunda kanı pompalayan organ hangisidir?", ["kalp"]),
    ("Ay'a ilk ayak basan insan kimdir?", ["armstrong"]),
    ("Japonya'nın başkenti neresidir?", ["tokyo"]),
    ("Türkiye kaç coğrafi bölgeye ayrılır?", ["7", "yedi"]),
    ("Van Gölü hangi coğrafi bölgededir?", ["doğu anadolu"]),
    ("Kapadokya hangi ilimizle özdeşleşmiştir? (bir il adı söyle)", ["nevşehir"]),
    ("Yer çekimini kanunlaştıran ünlü bilim insanı kimdir?", ["newton"]),
    ("DNA'nın açılımında geçen 'nükleik' kelimesi hangi harfle temsil edilir?", ["n"]),
    ("Bir futbol takımında sahada kaç oyuncu bulunur?", ["11", "on bir"]),
    ("Pi sayısının ilk iki ondalık basamağıyla değeri nedir?", ["3,14", "3.14"]),
    ("Avrupa ile Asya'yı İstanbul'da ayıran boğazın adı nedir?", ["istanbul boğazı", "boğaziçi"]),
    ("Osmanlı Devleti'nin kurucusu kimdir?", ["osman"]),
    ("Kurtuluş Savaşı'nın son büyük taarruzu hangi yıl yapıldı?", ["1922"]),
    ("Elektrik akımının birimi nedir?", ["amper"]),
    ("Dünyanın en kalabalık ülkesi hangisidir? (2024 itibarıyla)", ["hindistan"]),
    ("Atomun çekirdeğinde artı yüklü parçacığın adı nedir?", ["proton"]),
    ("'Kitap' kelimesinin çoğulu nedir?", ["kitaplar"]),
    ("'Hızlı' kelimesinin zıt anlamlısı nedir?", ["yavaş"]),
    ("Bir haftada kaç gün vardır?", ["7", "yedi"]),
    ("Yüzde 25'i 50 olan sayı kaçtır?", ["200"]),
    ("Kuzey yarımkürede en uzun gündüz hangi ayda yaşanır?", ["haziran"]),
    ("Türk alfabesinde kaç harf vardır?", ["29", "yirmi dokuz"]),
    ("Ankara hangi yıl başkent oldu?", ["1923"]),
]

DEFTER_KODU = r'''
import json, os, random, re, subprocess, sys, time, glob
BASLANGIC = time.time()
W = "/kaggle/working"
subprocess.run('pip install -q "transformers>=5.0" bitsandbytes peft accelerate datasets 2>&1 | tail -n 2', shell=True)


def gecen():
    return f"{(time.time() - BASLANGIC) / 3600:.2f} sa"


ISCI = r"""
import json, os, random, re, sys, time
import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel
from datasets import load_dataset
is_ = json.loads(sys.argv[1]); TURKCE = json.loads(sys.argv[2]); W = sys.argv[3]
log = open(f"{W}/{is_['ad']}_log.txt", "w", encoding="utf-8")
def yaz(*a):
    print(*a, file=log, flush=True)
import glob
a = glob.glob(f"/kaggle/input/**/{is_['adaptor']}/adapter_config.json", recursive=True)
assert a, "adaptör bulunamadı: " + is_["adaptor"]
tok = AutoTokenizer.from_pretrained(is_["tokenizer"])
tok.padding_side = "left"
model = AutoModelForCausalLM.from_pretrained(is_["taban"], device_map={"": 0}, dtype=torch.float16)
model = PeftModel.from_pretrained(model, os.path.dirname(a[0]))
model.eval()
yaz("model yüklendi", is_["taban"])

def istem(metin):
    return tok.apply_chat_template([{"role": "user", "content": metin}], tokenize=False,
                                   add_generation_prompt=True, enable_thinking=False)

HARF = [tok.encode(h, add_special_tokens=False)[0] for h in "ABCD"]

def coktan_secmeli(sorular, adaptorlu):
    dogru = 0
    for i in range(0, len(sorular), 8):
        parca = sorular[i:i + 8]
        metinler = [istem(s["soru"] + "\n\n" + "\n".join(f"{h}) {c}" for h, c in zip("ABCD", s["secenekler"]))
                          + "\n\nYalnızca doğru seçeneğin harfini yaz (A, B, C ya da D).") for s in parca]
        g = tok(metinler, return_tensors="pt", padding=True, add_special_tokens=False).to(model.device)
        with torch.no_grad():
            if adaptorlu:
                lo = model(**g).logits[:, -1, :]
            else:
                with model.disable_adapter():
                    lo = model(**g).logits[:, -1, :]
        tahmin = lo[:, HARF].argmax(-1).tolist()
        dogru += sum(int(t == s["cevap"]) for t, s in zip(tahmin, parca))
    return dogru

def uret(metinler, adaptorlu, en_fazla):
    cikti = []
    for i in range(0, len(metinler), 16):
        g = tok([istem(m) for m in metinler[i:i + 16]], return_tensors="pt", padding=True,
                add_special_tokens=False).to(model.device)
        with torch.no_grad():
            if adaptorlu:
                o = model.generate(**g, max_new_tokens=en_fazla, do_sample=False)
            else:
                with model.disable_adapter():
                    o = model.generate(**g, max_new_tokens=en_fazla, do_sample=False)
        cikti += tok.batch_decode(o[:, g["input_ids"].shape[1]:], skip_special_tokens=True)
    return cikti

rnd = random.Random(0)
setler = {}
try:
    d = load_dataset("cais/mmlu", "all", split="test")
    ix = rnd.sample(range(len(d)), 400)
    setler["MMLU (İngilizce)"] = [dict(soru=d[i]["question"], secenekler=d[i]["choices"], cevap=d[i]["answer"]) for i in ix]
except Exception as e:
    yaz("MMLU yüklenemedi:", e)
tr = None
for ad, cfg in (("AYueksel/TurkishMMLU", "All"), ("AYueksel/TurkishMMLU", None)):
    try:
        tr = load_dataset(ad, cfg, split="test") if cfg else load_dataset(ad, split="test")
        break
    except Exception as e:
        yaz("TurkishMMLU denemesi başarısız:", ad, cfg, str(e)[:300])
if tr is not None:
    yaz("TurkishMMLU sütunları:", tr.column_names)
    try:
        ix = rnd.sample(range(len(tr)), min(400, len(tr)))
        liste = []
        for i in ix:
            r = tr[i]
            sec = r.get("choices") or r.get("options")
            cev = r.get("answer")
            if isinstance(cev, str):
                cev = "ABCDE".index(cev.strip()[0].upper())
            if sec and len(sec) >= 4 and cev is not None and cev < 4:
                liste.append(dict(soru=r["question"], secenekler=list(sec)[:4], cevap=cev))
        setler["TurkishMMLU"] = liste
    except Exception as e:
        yaz("TurkishMMLU biçimi okunamadı:", e)

sonuc = {}
for ad, sorular in setler.items():
    for adaptorlu in (False, True):
        n = coktan_secmeli(sorular, adaptorlu)
        sonuc.setdefault(ad, {})["adaptorlu" if adaptorlu else "temel"] = [n, len(sorular)]
        yaz(ad, "adaptörlü" if adaptorlu else "temel", n, "/", len(sorular))

ornekler = []
try:
    g8 = load_dataset("openai/gsm8k", "main", split="test")
    ix = rnd.sample(range(len(g8)), 150)
    sorular = [g8[i]["question"] for i in ix]
    cevaplar = [g8[i]["answer"].split("####")[-1].strip().replace(",", "") for i in ix]
    metinler = [s + "\n\nSolve step by step. On the last line write: Answer: <number>" for s in sorular]
    for adaptorlu in (False, True):
        ciktilar = uret(metinler, adaptorlu, 512)
        n = 0
        for s, c, beklenen in zip(sorular, ciktilar, cevaplar):
            sayilar = re.findall(r"-?\d+(?:\.\d+)?", c.replace(",", ""))
            tamam = bool(sayilar) and float(sayilar[-1]) == float(beklenen)
            n += tamam
            ornekler.append(dict(set="GSM8K", adaptorlu=adaptorlu, soru=s, cevap=c[-400:], beklenen=beklenen, tamam=tamam))
        sonuc.setdefault("GSM8K (matematik)", {})["adaptorlu" if adaptorlu else "temel"] = [n, len(sorular)]
        yaz("GSM8K", adaptorlu, n)
except Exception as e:
    yaz("GSM8K başarısız:", e)

TR_HARF = set("çğıöşüÇĞİÖŞÜ")
for adaptorlu in (False, True):
    ciktilar = uret([s for s, _ in TURKCE], adaptorlu, 200)
    n = turkce = 0
    for (s, kabul), c in zip(TURKCE, ciktilar):
        k = c.lower().replace("i̇", "i")
        tamam = any(x in k for x in kabul)
        n += tamam
        turkce += any(h in c for h in TR_HARF) or len(c.split()) < 4
        ornekler.append(dict(set="Türkçe genel bilgi", adaptorlu=adaptorlu, soru=s, cevap=c, tamam=tamam))
    a = "adaptorlu" if adaptorlu else "temel"
    sonuc.setdefault("Türkçe genel bilgi", {})[a] = [n, len(TURKCE)]
    sonuc.setdefault("Türkçe cevap (dil)", {})[a] = [turkce, len(TURKCE)]
json.dump(sonuc, open(f"{W}/{is_['ad']}_sonuc.json", "w"), ensure_ascii=False, indent=1)
with open(f"{W}/{is_['ad']}_ornekler.jsonl", "w", encoding="utf-8") as f:
    for o in ornekler:
        f.write(json.dumps(o, ensure_ascii=False) + "\n")
yaz("bitti")
"""
open(f"{W}/isci.py", "w").write(ISCI)
surecler = []
for is_ in PLAN:
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(is_["gpu"])}
    surecler.append(subprocess.Popen([sys.executable, "-u", f"{W}/isci.py", json.dumps(is_), json.dumps(TURKCE), W],
                                     env=env, stdout=open(f"{W}/{is_['ad']}_stdout.txt", "w"), stderr=subprocess.STDOUT))
for s in surecler:
    s.wait()
for is_ in PLAN:
    print(f"===== {is_['ad']} =====")
    print(open(f"{W}/{is_['ad']}_log.txt", encoding="utf-8").read()[-3000:])
    print(open(f"{W}/{is_['ad']}_stdout.txt", encoding="utf-8").read()[-1500:])
sonuc = {}
for is_ in PLAN:
    yol = f"{W}/{is_['ad']}_sonuc.json"
    if os.path.exists(yol):
        sonuc[is_["ad"]] = json.load(open(yol))
json.dump(sonuc, open(f"{W}/sonuc.json", "w"), ensure_ascii=False, indent=1)
satirlar = ["| Ölçü | " + " | ".join(f"{m} temel | {m} adaptörlü" for m in sonuc) + " |",
            "|---|" + "---|---|" * len(sonuc)]
olculer = sorted({o for m in sonuc.values() for o in m})
for o in olculer:
    hucre = []
    for m in sonuc.values():
        for t in ("temel", "adaptorlu"):
            v = m.get(o, {}).get(t)
            hucre.append(f"{v[0]}/{v[1]} (%{100 * v[0] / max(1, v[1]):.0f})" if v else "-")
    satirlar.append(f"| {o} | " + " | ".join(hucre) + " |")
open(f"{W}/sonuc.md", "w", encoding="utf-8").write("\n".join(satirlar) + "\n")
print("\n".join(satirlar))
print("UNUTMA ÖLÇÜMÜ BİTTİ:", gecen())
'''


def baslat(kuru: bool):
    kod = f"PLAN = {PLAN!r}\nTURKCE = {TURKCE_SORULAR!r}\n" + DEFTER_KODU
    compile(kod, "unutma.py", "exec")
    df = GECICI / DEFTER.split("/")[1]
    df.mkdir(parents=True, exist_ok=True)
    (df / "unutma.py").write_text(kod, encoding="utf-8")
    (df / "kernel-metadata.json").write_text(json.dumps({
        "id": DEFTER, "title": DEFTER.split("/")[1].replace("-", " "), "code_file": "unutma.py", "language": "python",
        "kernel_type": "script", "is_private": True, "enable_gpu": True, "enable_internet": True,
        "machine_shape": "NvidiaTeslaT4", "dataset_sources": [], "competition_sources": [],
        "kernel_sources": ADAPTOR_DEFTERLERI, "model_sources": []}, indent=1))
    print(f"Hazır: {df}")
    if not kuru:
        kaggle("kernels", "push", "-p", str(df))
        print(f"Başlatıldı: https://www.kaggle.com/code/{DEFTER}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("islem", choices=["baslat", "durum"])
    p.add_argument("--kuru", action="store_true")
    a = p.parse_args()
    if a.islem == "baslat":
        baslat(a.kuru)
    else:
        print(kaggle("kernels", "status", DEFTER, yakala=True))


if __name__ == "__main__":
    main()
