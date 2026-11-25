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
