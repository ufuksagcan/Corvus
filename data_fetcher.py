"""Asistanın kullandığı modelleri önceden indirir ve kurulumu kontrol eder.

Asistan eksik modelleri ilk açılışta kendisi de indirir; bu betik indirmeyi önceden ve
kesilirse kaldığı yerden devam ederek yapmak içindir.  Kullanım:  python data_fetcher.py
"""
import hashlib
import os
import time
import zipfile
from pathlib import Path

# Xet protokolü yavaş bağlantılarda takılabiliyor; düz HTTP kesintiden sonra kaldığı yerden devam eder.
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from huggingface_hub import snapshot_download  # noqa: E402

from config import config  # noqa: E402

MODELLER = [
    (config.LLM_TOKENIZER_ID, ["*.json", "*.txt", "*.jinja"], "sohbet şablonu"),
    (config.EMBEDDING_MODEL_ID, ["*.json", "*.txt", "model.safetensors", "*.model", "1_Pooling/*"], "hafıza (~0.5 GB)"),
    (config.VISION_MODEL_ID, ["*.json", "*.safetensors", "*.txt", "*.jinja"], "görme modeli (~4.3 GB)"),
]


def dil_modeli_hazirla():
    """Bu bilgisayar için seçilecek dil modelini ve llama.cpp programını indirir."""
    import donanim
    import llama_sunucu
    hw = donanim.oku()
    profil = donanim.profil_sec(hw)
    print(f"Donanım: {hw.ozet()}\nSeçilecek ayar: {profil.aciklama} ({profil.arka_uc})")
    if not hw.gpu:
        print("Not: NVIDIA kartı bulunamadı. AMD/Intel kartlarda Vulkan, yoksa işlemci kullanılır.")
    for deneme in range(1, 6):
        try:
            print(f"llama.cpp hazır: {llama_sunucu.program_yolu(profil.arka_uc)}")
            print(f"Dil modeli hazır: {llama_sunucu.model_yolu(profil.model)}")
            return
        except Exception as e:
            print(f"  {deneme}. deneme başarısız ({type(e).__name__}: {e}); tekrar deneniyor...")
            time.sleep(5)
    print("  Dil modeli ya da llama.cpp indirilemedi. İnternet bağlantınızı kontrol edip betiği tekrar çalıştırın.")


def web_arama_testi():
    try:
        from ddgs import DDGS
        sonuclar = DDGS().text("Python programlama dili", region="tr-tr", max_results=2)
        print(f"Web araması çalışıyor ({len(sonuclar)} sonuç).")
    except Exception as e:
        print(f"Web araması test edilemedi: {e}")


def _devam_ettirerek_indir(url: str, hedef: Path, deneme: int = 20):
    """Bağlantı koparsa kaldığı yerden devam eden indirme (EasyOCR'ın kendi indiricisi baştan başlar)."""
    import requests
    parca = hedef.with_name(hedef.name + ".part")
    for i in range(1, deneme + 1):
        mevcut = parca.stat().st_size if parca.exists() else 0
        try:
            with requests.get(url, headers={"Range": f"bytes={mevcut}-"} if mevcut else {},
                              stream=True, timeout=30) as yanit:
                if yanit.status_code == 416:  # dosya zaten tamamen inmiş
                    break
                yanit.raise_for_status()
                if mevcut and yanit.status_code != 206:  # sunucu devam etmeyi desteklemiyor
                    mevcut = 0
                toplam = mevcut + int(yanit.headers.get("Content-Length", 0))
                with open(parca, "ab" if mevcut else "wb") as f:
                    for blok in yanit.iter_content(1 << 20):
                        f.write(blok)
            if parca.stat().st_size >= toplam:
                break
        except requests.RequestException as e:
            print(f"  bağlantı koptu ({type(e).__name__}), {i}. kez devam ediliyor...")
            time.sleep(5)
    parca.replace(hedef)


def _md5(yol: Path) -> str:
    ozet = hashlib.md5()
    with open(yol, "rb") as f:
        for blok in iter(lambda: f.read(1 << 20), b""):
            ozet.update(blok)
    return ozet.hexdigest()


def ocr_modellerini_indir():
    """Ekrandaki yazıları bulmak için EasyOCR'ın Türkçe/İngilizce modellerini indirir (~95 MB)."""
    from easyocr import config as ocr_config
    dizin = Path(ocr_config.MODULE_PATH) / "model"
    dizin.mkdir(parents=True, exist_ok=True)
    for bilgi in (ocr_config.detection_models["craft"], ocr_config.recognition_models["gen2"]["latin_g2"]):
        dosya = dizin / bilgi["filename"]
        print(f"İndiriliyor / kontrol ediliyor: OCR modeli {bilgi['filename']}")
        if dosya.exists() and _md5(dosya) == bilgi["md5sum"]:
            print("  tamam")
            continue
        arsiv = dizin / (bilgi["filename"] + ".zip")
        _devam_ettirerek_indir(bilgi["url"], arsiv)
        with zipfile.ZipFile(arsiv) as z:
            z.extract(bilgi["filename"], dizin)
        arsiv.unlink()
        print("  tamam" if _md5(dosya) == bilgi["md5sum"] else "  UYARI: dosya bozuk indi, betiği tekrar çalıştırın")


def modelleri_indir():
    for model_id, desenler, aciklama in MODELLER:
        print(f"İndiriliyor / kontrol ediliyor: {model_id} — {aciklama}")
        for deneme in range(1, 6):
            try:
                snapshot_download(model_id, allow_patterns=desenler, token=config.HF_TOKEN)
                print("  tamam")
                break
            except Exception as e:
                print(f"  {deneme}. deneme başarısız ({type(e).__name__}: {e}); tekrar deneniyor...")
        else:
            print(f"  {model_id} indirilemedi. İnternet bağlantınızı kontrol edip betiği tekrar çalıştırın.")


if __name__ == "__main__":
    web_arama_testi()
    ocr_modellerini_indir()
    modelleri_indir()
    dil_modeli_hazirla()
    print("\nHazırlık tamamlandı. Asistanı başlatmak için: python app.py")
