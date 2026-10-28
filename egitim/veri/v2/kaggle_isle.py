"""Kaggle defterinin içinde v2 üretim hattını baştan sona koşar (TASARIM.md "Kaggle").

    python egitim/veri/v2/kaggle_isle.py                          # Kaggle'da (T4 x2), bütün aşamalar
    python egitim/veri/v2/kaggle_isle.py --asamalar oz ogretmen sec --sure 6
    python egitim/veri/v2/kaggle_isle.py --kuru --limit 2         # yerelde GPU'suz uçtan uca deneme

Aşamalar: massive (CPU) -> tohum (CPU) -> yaz (32B) -> oz (8B) -> ogretmen (32B) -> sec (CPU). Biten aşama
`<aşama>.tamam` yazar ve yeniden koşuda atlanır; uret.py biten vakaları kendisi atlar. Süre sınırı dolarsa aşama temiz
durur ve sonraki koşu (`kaggle_v2.py baslat --onceki-defter ...`) kaldığı yerden sürer.

Defter, bir aşama hata verse de 0 koduyla biter: Kaggle yalnız başarılı biten sürümün çıktısını başka deftere girdi
olarak bağlar (sürdürme ve eğitim defteri buna dayanır). Aşamaların durumu `hat_ozeti.md` ve `rapor.zip`'tedir.
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

_KAGGLE = Path("/kaggle/working")
if _KAGGLE.is_dir():
    os.environ.setdefault("URETILEN_V2", str(_KAGGLE / "uretilen_v2"))

import ortak  # noqa: E402

V2 = ortak.V2
URETILEN = ortak.URETILEN
CIKTI = _KAGGLE if _KAGGLE.is_dir() else URETILEN  # rapor.zip ve kayıt buraya
ASAMALAR = ["massive", "tohum", "yaz", "oz", "ogretmen", "sec"]
PORT = 8000
ADRES = f"http://127.0.0.1:{PORT}"
# Sürüm sırası kaggle_calistir.py ile aynı: 0.30.0 (torch cu130, sürücü 580) kurulamazsa 0.19.1 hazır torch'u kullanır.
VLLM_SURUMLERI = ["vllm==0.30.0", "vllm==0.19.1"]
# Bütçe: öğretmen ve seçim için ayrılan süre (öz üretim uzarsa bunlar yine koşsun).
OGRETMEN_PAYI_SA, SEC_PAYI_SA = 1.5, 0.3
# MASSIVE niyeti başına öz üretime giren vaka sayısı. 18 Ekim denemesinde 8B 60 vakayı 48 işle ~6 dakikada bitirdi
# (~10-16 vaka/dk): 4.658 MASSIVE vakasının hepsi tek başına 5-8 saat sürerdi. 3.300 çiftlik bütçede MASSIVE'in payı
# (araçsız ve ret ağırlıklı) niyet başına 60 vakayla (~1.900 vaka) karşılanır; süre ve GPU kotası yazılan ailelere kalır.
MASSIVE_SINIRI = 60

BASLANGIC = time.time()
_KAYIT = None


def yaz(metin: str = ""):
    print(metin, flush=True)
    if _KAYIT:
        _KAYIT.write(metin + "\n")


def adim(baslik: str):
    yaz(f"\n===== [{(time.time() - BASLANGIC) / 3600:.2f} sa] {baslik} =====")


def calistir(*arg, sure_sn: float | None = None, betik=True) -> int:
    """Alt süreci çalıştırır, çıktısını satır satır kayda aktarır; süre aşılırsa süreci öldürür (kod 124)."""
    komut = [sys.executable, "-u", *map(str, arg)] if betik else list(map(str, arg))
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "TOKENIZERS_PARALLELISM": "false",
           "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True", "URETILEN_V2": str(URETILEN)}
    p = subprocess.Popen(komut, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                         encoding="utf-8", errors="replace", cwd=ortak.KOK)
    okuyucu = threading.Thread(target=lambda: [yaz(s.rstrip()) for s in p.stdout], daemon=True)
    okuyucu.start()
    try:
        kod = p.wait(timeout=sure_sn)
    except subprocess.TimeoutExpired:
        yaz(f"Süre doldu ({sure_sn / 3600:.1f} sa): süreç durduruluyor.")
        p.kill()
        p.wait()
        kod = 124
    okuyucu.join(timeout=30)
    return kod


def kalan_sa(sure_sa: float) -> float:
    return sure_sa - (time.time() - BASLANGIC) / 3600


# ---------------------------------------------------------------- hazırlık
def on_kontrol():
    adim("Ön kontrol")
    yaz(f"Python {sys.version.split()[0]} | kod: {ortak.KOK} | çıktı: {URETILEN}")
    surum = ortak.KOK / "SURUM.txt"
    if surum.exists():
        yaz("Paket: " + surum.read_text(encoding="utf-8").strip())
    for yol in ("/", "/tmp", str(CIKTI)):
        try:
            d = shutil.disk_usage(yol)
            yaz(f"Disk {yol}: {d.free / 1e9:.0f} GB boş / {d.total / 1e9:.0f} GB")
        except OSError:
            pass
    try:
        gpular = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,memory.total",
                                 "--format=csv,noheader"], capture_output=True, text=True).stdout.strip().splitlines()
    except FileNotFoundError:
        gpular = []
    yaz(f"GPU: {gpular}")
    if len(gpular) < 2:
        raise SystemExit("İki GPU görünmüyor: defter T4 x2 ile başlatılmalı (kernel-metadata machine_shape).")
    for sunucu in ("pypi.org", "huggingface.co"):
        try:
            socket.create_connection((sunucu, 443), timeout=5).close()
        except OSError:
            raise SystemExit(f"{sunucu} adresine ulaşılamıyor: defterde internet kapalı.")


def kur():
    for surum in VLLM_SURUMLERI:
        adim(f"{surum} kuruluyor")
        if calistir("-m", "pip", "install", "--no-cache-dir", "--progress-bar", "off", surum) != 0:
            yaz(f"{surum} kurulamadı.")
            continue
        # 4 Ekim: hazır torchaudio cu128 kaldı, torch cu130 oldu; transformers torchaudio'yu içe aktarınca model
        # yüklenemedi (kaggle_calistir.py). Metin üretiminde ses gerekmez.
        calistir("-m", "pip", "uninstall", "-y", "torchaudio")
        calistir("-m", "pip", "install", "-q", "python-dotenv")  # config.py içe aktarır
        if calistir("-c", "import torch, vllm, transformers; print('torch', torch.__version__, 'CUDA', "
                          "torch.version.cuda, 'GPU', torch.cuda.device_count()); print('vllm', vllm.__version__, "
                          "'transformers', transformers.__version__)") == 0:
            return
        yaz(f"{surum} kuruldu ama yüklenemedi.")
    raise SystemExit("vLLM hiçbir sürümle çalışmadı.")


def gizli_testi_koru(geri_yukle: bool):
    """massive_bol gizli test dosyasını kod ağacına yazar; ağaç her koşuda paketten yeniden açıldığı için kalıcı
    çıktıya da kopyalanır ve sürdürülen koşuda geri konur (sızıntı denetimi onu da okur)."""
    kod_agaci, kalici = ortak.GIZLI / "massive_test.jsonl", URETILEN / "massive_test.jsonl"
    kaynak, hedef = (kalici, kod_agaci) if geri_yukle else (kod_agaci, kalici)
    if kaynak.exists() and not hedef.exists():
        hedef.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kaynak, hedef)


# ---------------------------------------------------------------- model sunucusu
SUNUCU_AYARI = {
    # 32B: pay 0.92 ve parti başına 4096 token (kaggle_uret.py, 4 Ekim OOM dersi).
    ortak.YAZAR_MODEL: dict(gpu_util=0.92, batched_tokens=4096, max_num_seqs=32),
    ortak.YEDEK_32B: dict(gpu_util=0.90, max_num_seqs=32),
    # 8B fp16 (~16 GB) iki T4'e bölünür; kalan ~5 GB/GPU KV önbelleği 48 eşzamanlı konuşmaya yeter (önek önbelleği
    # sistem istemini ve araç tanımlarını bir kez hesaplar).
    ortak.OZ_MODEL: dict(gpu_util=0.90, max_num_seqs=48),
}


def sunucu_baslat(modeller: list[str], kuru: bool):
    """Sırayla dener; açılan sunucu ve modelin adı. Kuru modda sunucu yoktur."""
    if kuru:
        return None, modeller[0]
    from llm_vllm import Sunucu
    for model in modeller:
        adim(f"Sunucu: {model}")
        s = Sunucu(model, PORT, tp=2, max_len=8192, **SUNUCU_AYARI.get(model, {}))
        try:
            s.baslat()
            s.bekle(1800)
            yaz(f"Sunucu hazır: {model}")
            return s, model
        except Exception as e:
            yaz(f"{model} açılamadı: {type(e).__name__}: {str(e)[-1500:]}")
            s.durdur()
    return None, None


# ---------------------------------------------------------------- aşamalar
def asama_kos(asama: str, a, durum: dict) -> int:
    kuru = ["--kuru"] if a.kuru else []
    limit = ["--limit", str(a.limit)] if a.limit else []
    if asama == "massive":
        kod = calistir(V2 / "massive_bol.py", *kuru)
        if kod == 0:
            gizli_testi_koru(geri_yukle=False)
        return kod
    if asama == "tohum":  # deneme: aile başına 3 tohum (yazım ve öz üretim her aileyi az sayıda dener)
        return calistir(V2 / "tohumlar.py", "--olcek", a.olcek, *kuru, *(["--limit", "3"] if a.limit else []),
                        *(["--aile", *a.aile] if a.aile else []), "--baslangic", str(a.baslangic))
    if asama == "sec":  # deneme koşusunda aile başına 3 tohum var: dağılım tabanları tutmaz, yalnız raporlanır
        return calistir(V2 / "sec.py", "--olcek", a.olcek, *kuru, *(["--dagilim-uyari"] if a.limit else []))

    vakalar = [URETILEN / "vakalar_massive.jsonl", URETILEN / "vakalar_yazilan.jsonl"]
    if asama == "yaz":
        modeller = [ortak.YAZAR_MODEL, ortak.YEDEK_32B]
    elif asama == "oz":
        modeller = [ortak.OZ_MODEL]
    else:
        modeller = [ortak.OGRETMEN_MODEL, ortak.YEDEK_32B]
        if not ortak.oku_jsonl(URETILEN / "basarisiz.jsonl"):
            yaz("Başarısız vaka yok; öğretmen gerekmiyor.")
            return 0
    sunucu, model = sunucu_baslat(modeller, a.kuru)
    if model is None:
        return 3
    durum.setdefault("modeller", {})[asama] = model
    sunucu_arg = ["--sunucu", ADRES, "--model-adi", model] if not a.kuru else []
    try:
        if asama == "yaz":
            return calistir(V2 / "istek_yaz.py", *sunucu_arg, "--is", "32", *kuru,
                            sure_sn=max(0.5, kalan_sa(a.sure) - 4) * 3600)
        payi = OGRETMEN_PAYI_SA + SEC_PAYI_SA if asama == "oz" else SEC_PAYI_SA
        sinir = max(0.5, kalan_sa(a.sure) - payi)
        ek = ["--ogretmen", "--k", "3", "--uretici", model] if asama == "ogretmen" else ["--is", "48"]
        return calistir(V2 / "uret.py", "--vakalar", *[v for v in vakalar if v.exists()], "--cikti", URETILEN,
                        *sunucu_arg, *ek, "--sure-siniri-saat", f"{sinir:.2f}", *kuru, *limit,
                        "--massive-siniri", str(MASSIVE_SINIRI),
                        sure_sn=(sinir + 0.6) * 3600)  # pay > uret.ASILI_DK: asılı vaka içeriden ayıklanır
    finally:
        if sunucu:
            sunucu.durdur()


# ---------------------------------------------------------------- rapor
def _say(yol: Path) -> int:
    if not yol.exists():
        return 0
    with open(yol, encoding="utf-8") as f:
        return sum(1 for s in f if s.strip())


def ozet_yaz(durum: dict):
    """Aşama durumları, dosya sayıları ve başarısız vakaların kırılımı: rapordaki ilk okunacak dosya."""
    satirlar = [f"# v2 üretim hattı özeti ({datetime.now():%Y-%m-%d %H:%M})", "",
                "| Aşama | Durum | Süre (dk) | Model |", "|---|---|---|---|"]
    for asama in ASAMALAR:
        d = durum["asamalar"].get(asama, {})
        satirlar.append(f"| {asama} | {d.get('durum', 'koşmadı')} | {d.get('dk', '')} | "
                        f"{durum.get('modeller', {}).get(asama, '')} |")
    satirlar += ["", "| Dosya | Satır |", "|---|---|"]
    for ad in ("vakalar_massive.jsonl", "massive_test.jsonl", "tohumlar.jsonl", "vakalar_yazilan.jsonl",
               "oz_uretim.jsonl", "basarisiz.jsonl", "ogretmen_uretim.jsonl", "ogretmen_basarisiz.jsonl",
               "egitim_verisi_v2.jsonl"):
        satirlar.append(f"| {ad} | {_say(URETILEN / ad)} |")
    for ad in ("basarisiz.jsonl", "ogretmen_basarisiz.jsonl"):
        kayitlar = ortak.oku_jsonl(URETILEN / ad)
        if not kayitlar:
            continue
        neden = Counter(n.split(":")[0][:60] for k in kayitlar for n in (k.get("iz") or {}).get("nedenler", [])[:3])
        kat = Counter(k.get("kategori") for k in kayitlar)
        satirlar += ["", f"## {ad}: {len(kayitlar)} vaka", "",
                     "Kategori: " + ", ".join(f"{a}: {n}" for a, n in kat.most_common()), "",
                     "En sık nedenler: " + "; ".join(f"{a} ({n})" for a, n in neden.most_common(15)), ""]
        for k in kayitlar[:40]:
            iz = k.get("iz") or {}
            cagri = ", ".join(f"{c[0]}({json.dumps(c[1], ensure_ascii=False)[:80]})" for c in iz.get("cagrilar") or [])
            satirlar.append(f"- `{k['id']}` {str(iz.get('kullanici') or '')[:90]!r} | {'; '.join(iz.get('nedenler') or [])[:160]}"
                            f" | çağrılar: {cagri or 'yok'} | cevap: {str(iz.get('cevap') or '')[:140]!r}")
    (URETILEN / "hat_ozeti.md").write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    (URETILEN / "hat_durumu.json").write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")


def paketle():
    """rapor.zip: raporlar, denetim örnekleri, gizli test dosyası, kayıt sonu (log üzerinden aktarılacak kadar küçük)."""
    yol = CIKTI / "rapor.zip"
    with zipfile.ZipFile(yol, "w", zipfile.ZIP_DEFLATED) as z:
        for d in sorted(URETILEN.glob("*")):
            if d.is_file() and (d.suffix in (".md", ".json") or d.name == "massive_test.jsonl") \
                    and d.stat().st_size < 3_000_000:
                z.write(d, d.name)
        kayit = CIKTI / "isle_kayit.txt"
        if kayit.exists():
            z.writestr("isle_kayit_son.txt", "".join(kayit.read_text(encoding="utf-8", errors="replace")
                                                     .splitlines(keepends=True)[-4000:]))
    yaz(f"rapor.zip: {yol.stat().st_size / 1e6:.2f} MB")


# ---------------------------------------------------------------- ana akış
def main():
    global _KAYIT
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--asamalar", nargs="*", choices=ASAMALAR, default=ASAMALAR)
    p.add_argument("--yeniden", nargs="*", choices=ASAMALAR, default=[], help=".tamam işaretini silip yeniden koş")
    p.add_argument("--sure", type=float, default=11.0, help="toplam süre sınırı (saat); Kaggle oturumu 12 saattir")
    p.add_argument("--olcek", type=float, default=1.0, help="tohum sayısı çarpanı")
    p.add_argument("--limit", type=int, help="deneme: öz üretim/öğretmen bu kadar vaka (aileler arasında sırayla), "
                                          "tohumlar aile başına 3")
    p.add_argument("--aile", nargs="+", help="hedefli koşu: yalnız bu ailelerin tohumları (massive aşamasını verme)")
    p.add_argument("--baslangic", type=int, default=0, help="ilk tohum sırası (tohumlar.py --baslangic)")
    p.add_argument("--kuru", action="store_true", help="GPU'suz, modelsiz uçtan uca deneme")
    a = p.parse_args()

    URETILEN.mkdir(parents=True, exist_ok=True)
    _KAYIT = open(CIKTI / "isle_kayit.txt", "a", encoding="utf-8", buffering=1)
    durum_yolu = URETILEN / "hat_durumu.json"
    durum = json.loads(durum_yolu.read_text(encoding="utf-8")) if durum_yolu.exists() else {}
    durum.setdefault("asamalar", {})
    durum.setdefault("koşular", []).append(datetime.now().isoformat(timespec="minutes"))
    gizli_testi_koru(geri_yukle=True)
    try:
        if not a.kuru and set(a.asamalar) != {"sec"}:  # yalnız seçim: GPU ve vLLM gerekmez (CPU defter)
            on_kontrol()
            kur()
        onceki_tamam = True
        for asama in ASAMALAR:
            isaret = URETILEN / f"{asama}.tamam"
            if asama in a.yeniden:
                isaret.unlink(missing_ok=True)
            if asama not in a.asamalar:
                # hedefli koşuda (--aile) MASSIVE vakası istenmez: eksikliği sonraki aşamaları yarım saydırmaz
                onceki_tamam = onceki_tamam and (isaret.exists() or (asama == "massive" and bool(a.aile)))
                continue
            adim(f"Aşama: {asama}")
            if isaret.exists():
                yaz("Önceden tamamlanmış, atlandı.")
                continue
            if kalan_sa(a.sure) < 0.2:
                yaz("Süre kalmadı; aşama sonraki koşuya kaldı.")
                durum["asamalar"][asama] = {"durum": "süre kalmadı"}
                onceki_tamam = False
                continue
            t0 = time.time()
            kod = asama_kos(asama, a, durum)
            dk = round((time.time() - t0) / 60)
            # Önceki bir aşama yarım kaldıysa bu aşamanın sonucu da eksik veriye dayanır: işaret yazılmaz, sürdürülen
            # koşuda yeniden yapılır (uret.py biten vakaları atlar).
            tamam = kod == 0 and onceki_tamam
            durum["asamalar"][asama] = {"durum": "tamam" if tamam else f"kod {kod}" if kod else "eksik girdiyle",
                                        "dk": dk}
            if tamam:
                isaret.write_text(datetime.now().isoformat(timespec="minutes") + "\n", encoding="utf-8")
            else:
                yaz(f"{asama} {'tamamlanmadı (kod ' + str(kod) + ')' if kod else 'eksik girdiyle koştu'}; "
                    "sonraki aşamalara geçiliyor.")
            onceki_tamam = tamam
            ozet_yaz(durum)
            paketle()
        adim("Bitti")
    finally:
        ozet_yaz(durum)
        paketle()
        _KAYIT.close()


if __name__ == "__main__":
    main()
