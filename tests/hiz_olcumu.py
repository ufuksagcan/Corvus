"""Asistanın bu bilgisayardaki hızını ölçer: yükleme süresi, ilk token süresi, token/sn ve bellek.

Farklı bilgisayarlarda aynı ölçüm çalıştırılıp sonuçlar yan yana konunca hangi donanımda nerede
yavaşladığı görülür. Sonuç tests/hiz_sonuclari/<bilgisayar>_<tarih>.json dosyasına yazılır.

    python tests/hiz_olcumu.py
    python tests/hiz_olcumu.py --tekrar 5
"""
import argparse
import json
import os
import platform
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import config  # noqa: E402

config.CONVERSATION_LOGGING = False  # ölçüm sohbetleri eğitim kayıtlarına karışmasın

import torch  # noqa: E402

from llm_manager import LLMManager  # noqa: E402
from prompts import SISTEM_ISTEMI  # noqa: E402
from tool_schemas import tools_list  # noqa: E402

SONUC_DIZINI = Path(__file__).resolve().parent / "hiz_sonuclari"

# (ad, kullanıcı mesajı, araç tanımları verilsin mi, üretilecek en fazla token)
DURUMLAR = [
    ("kisa_arac", "Dolar kaç TL?", True, 64),
    ("kisa_sohbet", "Merhaba, nasılsın?", False, 64),
    ("uzun_cevap", "Bana fotosentezi bir lise öğrencisine anlatır gibi ayrıntılı açıkla.", False, 400),
]
# Bağlam doldukça hızın nasıl düştüğünü görmek için sohbet geçmişi bu kadar token'a şişirilir.
UZUN_BAGLAM_TOKEN = 5000


def donanim_bilgisi() -> dict:
    bilgi = {
        "bilgisayar": platform.node(),
        "isletim_sistemi": f"{platform.system()} {platform.release()}",
        "islemci": platform.processor() or platform.machine(),
        "cekirdek": os.cpu_count(),
        "torch": torch.__version__,
        "cuda": torch.version.cuda,
        "gpu": None,
    }
    try:
        import psutil
        bilgi["ram_gb"] = round(psutil.virtual_memory().total / 1024**3, 1)
    except ImportError:
        bilgi["ram_gb"] = None
    if torch.cuda.is_available():
        ozellik = torch.cuda.get_device_properties(0)
        bilgi["gpu"] = {
            "ad": ozellik.name,
            "vram_gb": round(ozellik.total_memory / 1024**3, 1),
            "hesaplama_yetenegi": f"{ozellik.major}.{ozellik.minor}",
            "bf16": torch.cuda.is_bf16_supported(),
        }
    return bilgi


def _dolgu_gecmisi(llm: LLMManager, hedef_token: int) -> list[dict]:
    paragraf = ("Dün akşam markete gittim, sonra arkadaşımla buluşup uzun uzun sohbet ettik. "
                "Konu işten okula, tatil planlarından yeni çıkan filmlere kadar geldi. ") * 10
    gecmis = []
    while llm.count_tokens(gecmis + [{"role": "user", "content": "x"}]) < hedef_token:
        gecmis += [{"role": "user", "content": paragraf}, {"role": "assistant", "content": "Anladım, devam et."}]
    return gecmis


def olc(llm: LLMManager, mesajlar: list[dict], araclar, max_token: int) -> dict:
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    baslangic = time.perf_counter()
    ilk = None
    metin = ""
    for metin in llm.stream(mesajlar, araclar, max_new_tokens=max_token, temperature=0.3):
        if ilk is None and metin:
            ilk = time.perf_counter()
    bitis = time.perf_counter()
    ilk = ilk or bitis
    token = len(llm.tokenizer(metin, add_special_tokens=False)["input_ids"])
    uretim = bitis - ilk
    return {
        "istem_token": llm.count_tokens(mesajlar, araclar),
        "ilk_token_sn": round(ilk - baslangic, 2),
        "toplam_sn": round(bitis - baslangic, 2),
        "uretilen_token": token,
        "token_sn": round((token - 1) / uretim, 1) if token > 1 and uretim > 0 else None,
        "en_yuksek_vram_gb": (round(torch.cuda.max_memory_allocated() / 1024**3, 2)
                              if torch.cuda.is_available() else None),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tekrar", type=int, default=3, help="her durum kaç kez ölçülsün (varsayılan 3)")
    args = parser.parse_args()

    bilgi = donanim_bilgisi()
    print(json.dumps(bilgi, ensure_ascii=False, indent=2))

    t0 = time.perf_counter()
    llm = LLMManager()
    yukleme = round(time.perf_counter() - t0, 1)
    if not llm.ready:
        print(f"Model yüklenemedi: {llm.load_error}")
        sys.exit(1)
    print(f"Yükleme: {yukleme} sn -> {llm.device_desc}\n")

    araclar = tools_list(config.DANGEROUS_TOOLS_ENABLED)
    durumlar = [(ad, [{"role": "system", "content": SISTEM_ISTEMI}, {"role": "user", "content": mesaj}],
                 araclar if arac_var else None, max_token) for ad, mesaj, arac_var, max_token in DURUMLAR]
    gecmis = _dolgu_gecmisi(llm, UZUN_BAGLAM_TOKEN)
    durumlar.append(("uzun_baglam", [{"role": "system", "content": SISTEM_ISTEMI}, *gecmis,
                                     {"role": "user", "content": "Az önce ne anlattım, bir cümleyle özetle."}],
                     araclar, 64))

    sonuclar = {}
    for ad, mesajlar, arac, max_token in durumlar:
        olcumler = [olc(llm, mesajlar, arac, max_token) for _ in range(args.tekrar)]
        ozet = {
            "istem_token": olcumler[0]["istem_token"],
            "ilk_token_sn_medyan": statistics.median(o["ilk_token_sn"] for o in olcumler),
            "token_sn_medyan": statistics.median(o["token_sn"] for o in olcumler if o["token_sn"]) if any(
                o["token_sn"] for o in olcumler) else None,
            "en_yuksek_vram_gb": max((o["en_yuksek_vram_gb"] or 0) for o in olcumler) or None,
            "olcumler": olcumler,
        }
        sonuclar[ad] = ozet
        print(f"{ad:12} istem {ozet['istem_token']:>5} token | ilk token {ozet['ilk_token_sn_medyan']:>5} sn | "
              f"{ozet['token_sn_medyan']} token/sn | VRAM {ozet['en_yuksek_vram_gb']} GB")

    SONUC_DIZINI.mkdir(exist_ok=True)
    zaman = datetime.now()
    dosya = SONUC_DIZINI / f"{bilgi['bilgisayar'] or 'bilinmeyen'}_{zaman:%Y-%m-%d_%H%M}.json"
    kayit = {
        "zaman": zaman.isoformat(timespec="seconds"),
        "donanim": bilgi,
        "model": config.LLM_MODEL_ID,
        "adaptor": llm.adapter_loaded,
        "cihaz": llm.device_desc,
        "yukleme_sn": yukleme,
        "max_baglam": config.MAX_CONTEXT_TOKENS,
        "sonuclar": sonuclar,
    }
    dosya.write_text(json.dumps(kayit, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nSonuç kaydedildi: {dosya}")


if __name__ == "__main__":
    main()
