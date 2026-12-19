"""Ara kayıtları (massive_karar.jsonl, doldurulmuş metinler) Colab/Kaggle defterinin okuduğu konuşma biçimine çevirir.

Biçim egitim/veri_olustur.py ile aynıdır: {"kaynak", "mod", "messages", "tools"}. Sistem istemi, bağlam mesajı ve
araç listesi asistanın çalışırken kullandığı dosyalardan (prompts.py, tool_schemas.py) gelir; istem ya da araç
şeması değişirse bu betik yeniden çalıştırılır, ara kayıtlar değişmez.

Araç kararı örnekleri asistanın araç çağrısıyla biter: model yalnızca o çağrıyı üretmeyi öğrenir (bicimlendir.py
her asistan mesajını ayrı hedef yapar). Aracın sonucu ve son cevap bu örneklerde yoktur; o kısmı doldurulan
örnekler ve zincir senaryoları öğretir.

Kullanım:
    python egitim/veri/ornek_kur.py                       # uretilen/*_karar.jsonl ve *_dolu.jsonl
    python egitim/veri/ornek_kur.py --kayitlar            # asistandaki 👍 sohbetleri de ekle (önce veri_olustur.py)

Öğretmenin doldurduğu örnekler içerik süzgecinden (suzgec.py) geçer ve yargıç KALIR dediyse (uretilen/yargi.jsonl)
alınmaz. Aynı isteğin koddan gelen araç kararı varsa onun yerine o kullanılır: araç çağrısı doğru, yalnızca cevap metni
yok.

Çıktı uretilen/egitim_verisi.jsonl: Colab/Kaggle defterinin beklediği ad (git'e girmez).
"""
import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

VERI = Path(__file__).resolve().parent
KOK = VERI.parent.parent
sys.path.insert(0, str(KOK))

from prompts import build_messages  # noqa: E402
from suzgec import UYDURMA_ARAMA, sorunlar  # noqa: E402
from tool_schemas import TOOLS, tools_list  # noqa: E402

# Kaggle çalıştırıcısı ara kayıtları kalıcı /kaggle/working altında tutar (URETILEN_DIZIN).
URETILEN = Path(os.environ.get("URETILEN_DIZIN") or VERI / "uretilen")
CIKTI = URETILEN / "egitim_verisi.jsonl"
# Elle denetimlerde hatalı bulunan konuşmalar (içerik özetiyle): aynı içerik bir daha eğitime girmez. Kimlikle değil
# özetle tutulur, çünkü yeniden üretilen senaryolar aynı kimliği başka içerikle alır.
ELLE_ATILAN = VERI / "elle_atilan.jsonl"


def ozet(konusma: dict) -> str:
    """Sistem mesajları dışındaki mesajların özeti: istem değişse de aynı konuşmayı tanır."""
    mesajlar = [m for m in konusma["messages"] if m["role"] != "system"]
    return hashlib.sha1(json.dumps(mesajlar, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def konusma_kur(kayit: dict) -> dict:
    an = datetime.fromisoformat(kayit["zaman"])
    gecmis = [m for soru, cevap in kayit.get("gecmis", [])
              for m in ({"role": "user", "content": soru}, {"role": "assistant", "content": cevap})]
    mesajlar = build_messages(an, kayit.get("hafiza") or [], gecmis, kayit["kullanici"])
    hedef = kayit["hedef"]
    if hedef["tur"] == "arac":
        ad, argumanlar = hedef["cagri"]
        mesajlar.append({"role": "assistant", "content": "",
                         "tool_calls": [{"type": "function", "function": {"name": ad, "arguments": argumanlar}}]})
    elif hedef["tur"] == "yanit":
        mesajlar.append({"role": "assistant", "content": hedef["metin"]})
    elif hedef["tur"] == "konusma":  # doldurulmuş tam tur: araç adımları + son cevap
        mesajlar += hedef["mesajlar"]
    else:
        raise ValueError(f"{kayit['id']}: hedef türü '{hedef['tur']}' eğitime hazır değil (önce doldurulmalı)")
    return {"kaynak": kayit["kaynak"], "lisans": kayit["lisans"], "id": kayit["id"], "kategori": kayit["kategori"],
            "mod": "sohbet", "messages": mesajlar, "tools": tools_list()}


def sema_hatasi(ad: str, argumanlar) -> str | None:
    """Araç çağrısı şemaya uymuyorsa nedeni, uyuyorsa None (kaggle_uret.py de üretim sırasında kullanır)."""
    if ad not in TOOLS:
        return f"'{ad}' adında araç yok"
    if not isinstance(argumanlar, dict):
        return f"{ad}: argümanlar sözlük değil"
    sema = TOOLS[ad]["function"]["parameters"]
    fazla = set(argumanlar) - set(sema["properties"])
    eksik = set(sema["required"]) - set(argumanlar)
    if fazla or eksik:
        return f"{ad}: fazla={fazla or '-'} eksik={eksik or '-'}"
    for anahtar, deger in argumanlar.items():
        tur = sema["properties"][anahtar]["type"]
        beklenen = {"string": str, "integer": int, "number": (int, float), "boolean": bool}[tur]
        if not isinstance(deger, beklenen) or (tur != "boolean" and isinstance(deger, bool)):
            return f"{ad}.{anahtar}: {tur} bekleniyordu, {deger!r}"
    return None


def dogrula(konusma: dict):
    for mesaj in konusma["messages"]:
        for cagri in mesaj.get("tool_calls", []):
            neden = sema_hatasi(cagri["function"]["name"], cagri["function"]["arguments"])
            if neden:
                raise ValueError(f"{konusma['id']}, {neden}")
    if konusma["messages"][-1]["role"] != "assistant":
        raise ValueError(f"{konusma['id']}: asistan mesajıyla bitmiyor")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kayitlar", action="store_true",
                        help="egitim/egitim_verisi.jsonl'deki gerçek sohbetleri ekle (egitim/veri_olustur.py çıktısı)")
    args = parser.parse_args()
    # Aynı istek hem karar (yalnızca araç çağrısı) hem dolu (çağrı + sonuç + cevap) olarak varsa dolu olan alınır.
    dolu, karar = [], []
    for liste, desen in ((dolu, "*_dolu.jsonl"), (karar, "*_karar.jsonl")):
        for dosya in sorted(URETILEN.glob(desen)):
            liste += [json.loads(s) for s in dosya.read_text(encoding="utf-8").splitlines() if s.strip()]
    yargi_dosyasi = URETILEN / "yargi.jsonl"
    yargi = {y["id"]: y["gecer"] for y in map(json.loads, yargi_dosyasi.read_text(encoding="utf-8").splitlines())} \
        if yargi_dosyasi.exists() else None
    if yargi is None:
        print("Uyarı: yargi.jsonl yok, öğretmenin örnekleri yalnızca süzgeçten geçiyor.")
    atilan_ozet = {json.loads(s)["ozet"] for s in ELLE_ATILAN.read_text(encoding="utf-8").splitlines() if s.strip()} \
        if ELLE_ATILAN.exists() else set()

    def elle_atildi(k):
        try:
            return ozet(konusma_kur(k)) in atilan_ozet
        except (ValueError, KeyError, TypeError):
            return False  # bozuk kayıt aşağıda şema denetiminde atılır

    suzulen = Counter()
    temiz = []
    karar_idler = {k["id"] for k in karar}
    for k in dolu:
        s = sorunlar(k)
        if s == [UYDURMA_ARAMA] and k["id"] not in karar_idler:
            # Koddan karar kaydı yoksa sonuç ve cevap atılır, öğretmenin arama çağrısı kalır.
            cagri = k["hedef"]["mesajlar"][0]["tool_calls"][0]["function"]
            karar.append({**k, "hedef": {"tur": "arac", "cagri": [cagri["name"], cagri["arguments"]]}})
        if s:
            suzulen[f"süzgeç: {s[0]}"] += 1
        elif yargi is not None and not yargi.get(k["id"], False):
            suzulen["yargıç: kalır" if k["id"] in yargi else "yargıç: değerlendirilmemiş"] += 1
        elif elle_atildi(k):
            suzulen["elle denetimde hatalı"] += 1
        else:
            temiz.append(k)
    if suzulen:
        print(f"Öğretmen örneklerinden {sum(suzulen.values())}/{len(dolu)} alınmadı: {dict(suzulen.most_common())}")
    dolu_idler = {k["id"] for k in temiz}
    kayitlar = temiz + [k for k in karar if k["id"] not in dolu_idler]
    konusmalar, atilan, elle = [], Counter(), 0
    for k in kayitlar:
        # Tek bozuk kayıt (ör. öğretmenin şemaya uymayan çağrısı) saatlerce üretilmiş verinin tamamını düşürmesin.
        try:
            konusma = konusma_kur(k)
            dogrula(konusma)
        except (ValueError, KeyError, TypeError) as e:
            atilan[str(e).split(",")[-1].split(":")[0].strip()[:60]] += 1
            continue
        if ozet(konusma) in atilan_ozet:
            elle += 1
            continue
        konusmalar.append(konusma)
    if atilan:
        print(f"Uyarı: {sum(atilan.values())} kayıt şema denetiminden geçmedi, atıldı: {dict(atilan.most_common(5))}")
    if elle:
        print(f"Elle denetimde hatalı bulunan {elle} araç kararı kaydı atıldı ({ELLE_ATILAN.name}).")
    if args.kayitlar:
        dosya = KOK / "egitim" / "egitim_verisi.jsonl"
        gercek = [json.loads(s) for s in dosya.read_text(encoding="utf-8").splitlines() if s.strip()] \
            if dosya.exists() else []
        # Eski sürümün Claude ile yazılmış tohum örnekleri bu dosyada kalmış olabilir: asla eğitime girmez.
        tohum = sum(k.get("kaynak") == "tohum" for k in gercek)
        if tohum:
            print(f"Uyarı: {dosya.name} içinde {tohum} eski tohum örneği var, atlandı. "
                  "python egitim/veri_olustur.py ile dosyayı yenileyin.")
        konusmalar += [k for k in gercek if k.get("kaynak") != "tohum"]
    with open(CIKTI, "w", encoding="utf-8") as f:
        for k in konusmalar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    print(f"{len(konusmalar)} konuşma -> {CIKTI} ({CIKTI.stat().st_size / 1e6:.1f} MB)")
    print("Kategori:", dict(Counter(k.get("kategori", "gercek_sohbet") for k in konusmalar).most_common()))
    print("Lisans:", dict(Counter(k.get("lisans", "gerçek sohbet (Qwen3 çıktısı)") for k in konusmalar)))


if __name__ == "__main__":
    main()
