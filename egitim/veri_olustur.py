"""Tohum örnekleri ve beğenilen gerçek sohbetleri Colab'a yüklenecek egitim_verisi.jsonl dosyasında toplar.

Kullanım:
    python egitim/veri_olustur.py                    # tohum + 👍 verilen sohbetler
    python egitim/veri_olustur.py --degerlendirilmemis   # 👎 verilmeyen tüm sohbetler dahil
"""
import argparse
import json
import random
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

EGITIM = Path(__file__).resolve().parent
sys.path.insert(0, str(EGITIM.parent))

from main_agent import _after_open, _wants_screen_work  # noqa: E402
from prompts import (OPENED_ONLY, OPENED_WINDOW, SCREEN_CHECK, SCREEN_CHECK_PREFIX, SCREEN_PLAN, SCREEN_PLAN_GO,  # noqa: E402
                     build_messages)
from tool_schemas import TOOLS, tools_list  # noqa: E402
from tohum_veri import DENETIMLER, ORNEKLER  # noqa: E402

KAYIT_DIZINI = EGITIM / "kayitlar"
CIKTI = EGITIM / "egitim_verisi.jsonl"

# Asistan hafızadaki tüm kayıtları isteme koyar; model yalnızca soruyla ilgili olanı kullanmayı
# öğrensin diye örneklere alakasız kayıtlar da karıştırılır. Bu kayıtlar hiçbir örneğin cevabını
# etkilemeyecek şekilde seçildi (isim, konum, beslenme, doğum günü, tema gibi bilgiler yok).
CELDIRICI_HAFIZA = [
    "Kullanıcının kedisinin adı Pamuk.",
    "Kullanıcı hafta sonları doğa yürüyüşüne çıkar.",
    "Kullanıcı gitar çalmayı öğreniyor.",
    "Kullanıcı bilgisayar mühendisliği okuyor.",
    "Kullanıcı bilim kurgu filmlerini sever.",
    "Kullanıcı genelde sabah 7'de uyanır.",
    "Kullanıcının kız kardeşi Ankara'da üniversite okuyor.",
]


def hafiza_olustur(ornek: dict, rng: random.Random) -> list[str]:
    ekstra = rng.sample(CELDIRICI_HAFIZA, k=rng.choice([0, 0, 1, 2, 3]))
    return list(ornek["hafiza"]) + ekstra  # çalışırken de en alakalı kayıt başta gelir


def tohumdan_konusma(ornek: dict, rng: random.Random) -> dict:
    """Asistanın çalışırken kurduğu mesaj yapısının aynısı: sabit istem, bağlam, geçmiş, istek, araç adımları.
    Ekran örneklerinde ilk ekrana bakıştan sonra asistanın eklediği plan adımı da yer alır."""
    zaman = ornek["zaman"] or datetime(2026, 1, 1, 8) + timedelta(days=rng.randrange(365), minutes=rng.randrange(15 * 60))
    gecmis = [m for soru, cevap in ornek["gecmis"]
              for m in ({"role": "user", "content": soru}, {"role": "assistant", "content": cevap})]
    mesajlar = build_messages(zaman, hafiza_olustur(ornek, rng), gecmis, ornek["kullanici"])
    adimlar, plan_yapilir = ekran_adimlari(ornek)
    if ornek["plan"] and not plan_yapilir:
        raise ValueError(f"'{ornek['kullanici']}': asistan bu istekte plan yapmaz; örnekten planı çıkarın")
    if plan_yapilir and not ornek["plan"] and any(adim[3] for adim in adimlar):
        raise ValueError(f"'{ornek['kullanici']}': asistan ekrana baktıktan sonra plan yapar; örneğe plan ekleyin")
    plan_eklendi = False
    for ad, argumanlar, sonuc, ekrana_bakildi, yalniz_acilis in adimlar:
        mesajlar.append({"role": "assistant", "content": "",
                         "tool_calls": [{"type": "function", "function": {"name": ad, "arguments": argumanlar}}]})
        mesajlar.append({"role": "tool", "content": sonuc})
        if yalniz_acilis:
            mesajlar.append({"role": "system", "content": OPENED_ONLY})
        if ekrana_bakildi and ornek["plan"] and not plan_eklendi:
            plan_eklendi = True
            mesajlar += [{"role": "system", "content": SCREEN_PLAN.format(request=ornek["kullanici"])},
                         {"role": "assistant", "content": ornek["plan"]},
                         {"role": "system", "content": SCREEN_PLAN_GO}]
    mesajlar.append({"role": "assistant", "content": ornek["yanit"]})
    return {"kaynak": "tohum", "mod": "sohbet", "messages": mesajlar, "tools": tools_list(kod_araclari=True)}


def ekran_adimlari(ornek: dict) -> tuple[list[tuple], bool]:
    """Araç adımlarını asistanın çalışırken ürettiği biçime getirir (main_agent._after_open): gerekiyorsa
    program açılınca ekran hemen okunup open_application sonucuna eklenir. (adımlar, plan yapılır mı) döner."""
    adimlar, i, liste = [], 0, ornek["adimlar"]
    plan_yapilir = _wants_screen_work(ornek["kullanici"])
    while i < len(liste):
        ad, argumanlar, sonuc = liste[i]
        if ad in ("open_application", "switch_window"):
            hedef = argumanlar.get("uygulama") or argumanlar.get("pencere") or ""
            bak, plan = _after_open(ornek["kullanici"], hedef, switching=ad == "switch_window")
        else:
            bak, plan = False, False
        if bak:
            if i + 1 >= len(liste) or liste[i + 1][0] != "look_at_screen":
                raise ValueError(f"'{ornek['kullanici']}': program açıldıktan sonra ekran okunur; "
                                 "open_application'dan sonra look_at_screen adımı ekleyin")
            yalniz_acilis = not (plan or _wants_screen_work(ornek["kullanici"]))  # main_agent: OPENED_ONLY
            adimlar.append((ad, argumanlar, sonuc + OPENED_WINDOW + liste[i + 1][2], True, yalniz_acilis))
            plan_yapilir = plan_yapilir or plan
            i += 2
            continue
        adimlar.append((ad, argumanlar, sonuc, ad == "look_at_screen", False))
        i += 1
    return adimlar, plan_yapilir


def denetim_konusmasi(istek: str, durum: str, beklenen: str, karar: str) -> dict:
    """Ekran işinin sonunda yapılan ayrı denetim (main_agent._check_screen): araçsız, sistem istemsiz."""
    return {"kaynak": "tohum", "mod": "denetim", "tools": None, "messages": [
        {"role": "user", "content": SCREEN_CHECK.format(request=istek, state=durum)},
        {"role": "assistant", "content": f"{SCREEN_CHECK_PREFIX} {beklenen}\nKarar: {karar}"}]}


def dogrula(konusma: dict, sira: int):
    """Araç adları ve argümanları şemaya uymayan örnekleri eğitime girmeden yakalar."""
    izinli = {t["function"]["name"] for t in konusma["tools"] or []}
    for mesaj in konusma["messages"]:
        for cagri in mesaj.get("tool_calls", []):
            ad, argumanlar = cagri["function"]["name"], cagri["function"]["arguments"]
            if ad not in izinli:
                raise ValueError(f"{sira}. konuşma: '{ad}' adında bir araç yok")
            sema = TOOLS[ad]["function"]["parameters"]
            fazla = set(argumanlar) - set(sema["properties"])
            eksik = set(sema["required"]) - set(argumanlar)
            if fazla or eksik:
                raise ValueError(f"{sira}. konuşma, {ad}: fazla={fazla or '-'} eksik={eksik or '-'}")
    if konusma["messages"][-1]["role"] != "assistant":
        raise ValueError(f"{sira}. konuşma asistan yanıtıyla bitmiyor")


def kayitlari_oku(degerlendirilmemis_dahil: bool) -> tuple[list[dict], Counter]:
    sayac = Counter()
    if not KAYIT_DIZINI.is_dir():
        return [], sayac
    degerlendirme = {}
    geri_bildirim = KAYIT_DIZINI / "geri_bildirim.jsonl"
    if geri_bildirim.exists():
        for satir in geri_bildirim.read_text(encoding="utf-8").splitlines():
            if satir.strip():
                kayit = json.loads(satir)
                degerlendirme[kayit["yanit_ozeti"]] = kayit["begenildi"]  # son değerlendirme geçerli
    konusmalar = []
    for dosya in sorted(KAYIT_DIZINI.glob("*.jsonl")):
        if dosya == geri_bildirim:
            continue
        for satir in dosya.read_text(encoding="utf-8").splitlines():
            if not satir.strip():
                continue
            kayit = json.loads(satir)
            begeni = degerlendirme.get(kayit["yanit_ozeti"])
            if begeni is False:
                sayac["👎 (atlandı)"] += 1
            elif begeni is None and not degerlendirilmemis_dahil:
                sayac["değerlendirilmemiş (atlandı)"] += 1
            else:
                sayac["👍" if begeni else "değerlendirilmemiş (dahil)"] += 1
                konusmalar.append({"kaynak": "kayit", "mod": "sohbet", "messages": kayit["messages"],
                                   "tools": tools_list(kod_araclari=True)})
    return konusmalar, sayac


def token_istatistigi(konusmalar: list[dict]):
    try:
        from transformers import AutoTokenizer
        from bicimlendir import adimlara_ayir, tokenlestir
        tokenizer = AutoTokenizer.from_pretrained("Qwen/Qwen3-8B")
    except Exception as e:
        print(f"(Token istatistiği atlandı: {e})")
        return
    uzunluklar = [len(tokenlestir(tokenizer, m, k["tools"], 10**9)["input_ids"])
                  for k in konusmalar for m in adimlara_ayir(k)]
    uzunluklar.sort()
    print(f"Eğitim örneği (asistan adımı): {len(uzunluklar)} | token uzunluğu: "
          f"ortanca {uzunluklar[len(uzunluklar) // 2]}, en uzun {uzunluklar[-1]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--degerlendirilmemis", action="store_true",
                        help="👍/👎 verilmemiş kayıtlı sohbetleri de ekle")
    args = parser.parse_args()

    rng = random.Random(3407)
    konusmalar = [tohumdan_konusma(o, rng) for o in ORNEKLER] + [denetim_konusmasi(*d) for d in DENETIMLER]
    kayitlar, sayac = kayitlari_oku(args.degerlendirilmemis)
    konusmalar += kayitlar
    for i, konusma in enumerate(konusmalar, 1):
        dogrula(konusma, i)

    with open(CIKTI, "w", encoding="utf-8") as f:
        for konusma in konusmalar:
            f.write(json.dumps(konusma, ensure_ascii=False) + "\n")

    araclar = Counter(c["function"]["name"] for k in konusmalar for m in k["messages"] for c in m.get("tool_calls", []))
    print(f"Tohum konuşma: {len(ORNEKLER)} + {len(DENETIMLER)} ekran denetimi | kayıtlı sohbet: {len(kayitlar)} "
          f"{dict(sayac) or ''}")
    print(f"Araç kullanımları: {dict(araclar.most_common())}")
    token_istatistigi(konusmalar)
    print(f"\nYazıldı: {CIKTI}  ({CIKTI.stat().st_size / 1024:.0f} KB) -> bu dosyayı Colab'a yükleyin.")


if __name__ == "__main__":
    main()
