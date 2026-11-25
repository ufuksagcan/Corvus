"""Öz üretim: her vaka gerçek ajan döngüsünden (main_agent.LeadAgent) geçer, sonuç kodla doğrulanır, geçen
denemenin model çağrıları eğitim çifti olur (TASARIM.md "Öz üretim").

    python uret.py --vakalar uretilen/vakalar_massive.jsonl uretilen/vakalar_yazilan.jsonl --cikti uretilen \\
        --sunucu http://127.0.0.1:8000 --model-adi oz
    python uret.py ... --ogretmen --model-adi ogretmen      # 8B'nin geçemediği vakalar (basarisiz.jsonl) 32B ile
    python uret.py ... --kuru --limit 20                     # yerelde GPU'suz deneme

Neden çağrı başına çift: Qwen3 şablonu geçmişteki asistan mesajlarını üretim anındakinden farklı yazar (boş düşünce
bloğu yok); konuşmayı tek parça eğitmek çalışma anındaki istemi bozardı. Her çağrının istemi, modelin o çağrıda
gerçekten gördüğü metindir (SunucuLLM kaydı).
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import traceback
import zlib
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path

import ortak
from vaka import kanonik  # Qwen3 şablonunun geçmişteki asistan mesajı biçimi

_CINCE = re.compile(r"[぀-ヿ㐀-鿿가-힯]")
_ETIKET = re.compile(r"</?tool_call>|</?think>|<\|im_")
_SIZINTI = re.compile(r"yönerge|kullanıcıdan gelmeyen|sistem mesaj|talimatlarıma göre", re.I)

_MA = None  # main_agent ve ilgili adlar: torch taklidi gerekiyorsa kurulduktan sonra yüklenir


def _ajan_modulleri():
    """main_agent'ı ve çift çıkarmada gereken adları bir kez yükler (kuru modda önce stub_modulleri)."""
    global _MA
    if _MA is None:
        import main_agent
        import prompts
        from config import config
        from llm_manager import parse_model_output
        from tool_schemas import tools_list

        durtmeler = {ad: getattr(prompts, ad).split("{")[0] for ad in
                     ("ACTION_CLAIM_NUDGE", "UNFINISHED_NUDGE", "UNDONE_CLAIM", "SCREEN_FIX", "SCREEN_GIVE_UP",
                      "FINAL_NUDGE")}
        _MA = {
            "main_agent": main_agent, "prompts": prompts, "config": config, "parse": parse_model_output,
            "izinli": {t["function"]["name"] for t in tools_list(config.DANGEROUS_TOOLS_ENABLED)},
            "durtmeler": durtmeler, "plan_onek": prompts.SCREEN_PLAN.split("{")[0],
            "onay_onek": prompts.ONAY_SORUSU.split("{")[0],
            "kod_sorulari": (prompts.KONUM_SORUSU, prompts.ZAMAN_SORUSU),
        }
    return _MA


# ---------------------------------------------------------------- hedef biçimi
def _mesaj_cagrilari(mesaj: dict) -> list[dict]:
    return [{"name": tc["function"]["name"], "arguments": tc["function"]["arguments"]}
            for tc in mesaj.get("tool_calls") or []]


def _onay_bekleniyor_mu(beklenen: dict) -> bool:
    def ara(kontroller):
        for k in kontroller:
            if k.get("tur") == "onay_bekleniyor":
                return True
            if k.get("tur") in ("ve", "veya") and ara(k.get("kontroller") or []):
                return True
        return False
    return ara((beklenen or {}).get("kontroller") or [])


# ---------------------------------------------------------------- çift çıkarma
def _durtme(mesajlar: list[dict]) -> str | None:
    """İstemdeki dürtme sistem mesajının adı (yoksa None). Standart akış mesajları (OPENED_ONLY, ekran planı)
    dürtme sayılmaz."""
    durtmeler = _ajan_modulleri()["durtmeler"]
    for m in mesajlar:
        if m.get("role") == "system":
            icerik = str(m.get("content") or "")
            for ad, onek in durtmeler.items():
                if icerik.startswith(onek):
                    return ad
    return None


def _dusunme(k: dict) -> bool:
    d = k.get("dusunme")
    return bool(_ajan_modulleri()["config"].THINKING if d is None else d)


def _cift(k: dict, hedef: str, tur: str, duzeltildi=False) -> dict:
    sistem = _ajan_modulleri()["prompts"].SISTEM_ISTEMI
    if not k["mesajlar"] or k["mesajlar"][0].get("content") != sistem:
        raise ValueError("istemin ilk mesajı güncel sistem istemi değil")
    return {"mesajlar": k["mesajlar"][1:], "sistem": "manifest", "araclar": k["araclar"], "onek": k["onek"],
            "dusunme": _dusunme(k), "hedef": hedef, "tur": tur, "duzeltildi": duzeltildi,
            "istem_sha1": k["istem_sha1"]}


def _arac_akibeti(k: dict, mesaj: dict, sonraki: list[dict], sonuc_olayi: dict) -> tuple[str, list[dict], bool]:
    """Araç çağrılı adım: (akıbet, çağrılar, düzeltildi). Kabul için her çağrının adı izinli olmalı, hiçbiri
    engellenmemiş ya da 'aynı başarısız çağrı' olmamalı ve kodun eklediği çağrılar modelin çıktısıyla aynı sayıda
    olmalı (ön denetim sonraki bir çağrıyı soru yüzünden kestiyse model çıktısı hedefle uyuşmaz)."""
    ma = _ajan_modulleri()
    cagrilar = _mesaj_cagrilari(mesaj)
    if any(c["name"] not in ma["izinli"] for c in cagrilar):
        return "ret:izinsiz_arac", cagrilar, False
    araclar = [m for m in sonraki if m.get("role") == "tool"]
    for m in araclar[:len(cagrilar)]:
        olay = sonuc_olayi.get(id(m)) or {}
        if olay.get("blocked"):
            return "ret:engellendi", cagrilar, False
        if str(m.get("content") or "").startswith(ma["prompts"].REPEATED_FAILURE[:40]):
            return "ret:tekrar_hata", cagrilar, False
    icerik, cikti_cagrilari, _ = ma["parse"]((k.get("onek") or "") + k["cikti"], ma["izinli"])
    if not cikti_cagrilari:  # ekran planından sonra "bas: enter" gibi yazılmış adımlar koda çağrıya çevrildi
        cikti_cagrilari = ma["main_agent"]._plan_steps_as_calls(icerik)
    if len(cikti_cagrilari) != len(cagrilar):
        return "ret:cagri_sayisi", cagrilar, False
    duzeltildi = any(a.get("name") != b["name"] or a.get("arguments") != b["arguments"]
                     for a, b in zip(cikti_cagrilari, cagrilar))
    return "arac", cagrilar, duzeltildi


def cift_cikar(kayit: list[dict], canli: list, olaylar_ham: list[dict], cevap: str, beklenen: dict,
               gecti: bool) -> tuple[list[dict], list[str]]:
    """Son turun model çağrılarından eğitim çiftleri ve her sıra çağrısının akıbeti (TASARIM.md tablosu)."""
    ma = _ajan_modulleri()
    sira = [k for k in kayit if k.get("canli") is canli]
    tool_mesajlari = [m for m in canli if m.get("role") == "tool"]
    sonuclar = [o for o in olaylar_ham if o["kind"] == "tool_result"]
    sonuc_olayi = {id(m): o for m, o in zip(tool_mesajlari, sonuclar)}
    onay_olayi = next((o for o in olaylar_ham if o["kind"] == "status" and o.get("tool")), None)

    akibetler, kabul = [], {}  # kabul: sıra no -> (çağrılar, düzeltildi) yalnız araç adımları
    ciftler = []
    for j, k in enumerate(sira):
        sonraki_refs = sira[j + 1]["refs"] if j + 1 < len(sira) else canli
        onceki = {id(m) for m in k["refs"]}
        eklenen = [m for m in sonraki_refs if id(m) not in onceki]
        kirli = _durtme(k["mesajlar"]) or ("zorlanmis_onek" if k["onek"] else None)
        if k.get("bitis") == "length":
            akibet = "ret:uzunluk"
        elif _dusunme(k):
            akibet = "ret:dusunme"  # SCREEN_THINKING kapalı; açılırsa hedef düşünce bloğunu da taşımalı
        elif not eklenen or eklenen[0].get("role") != "assistant":
            akibet = "ret:bilinmeyen"
        elif eklenen[0].get("tool_calls"):
            akibet, cagrilar, duzeltildi = _arac_akibeti(k, eklenen[0], eklenen[1:], sonuc_olayi)
            if akibet == "arac":
                kabul[j] = (cagrilar, duzeltildi)
                if not kirli:
                    ciftler.append(_cift(k, kanonik(eklenen[0].get("content") or "", cagrilar), "arac", duzeltildi))
        elif len(eklenen) > 1 and eklenen[1].get("role") == "system":
            akibet = "durtuldu:" + (_durtme([eklenen[1]]) or "diger")
        elif j + 1 < len(sira):
            akibet = "ret:bilinmeyen"
        else:
            akibet = _son_akibet(k, eklenen[0], cevap, beklenen, onay_olayi, kirli, ciftler)
        if kirli and akibet in ("arac", "cevap", "onay"):
            akibet += ":kirli_istem"
        akibetler.append(akibet)

    # Aktarım: dürtülen adımın temiz istemine, dürtmeden sonra yapılan doğru araç çağrısı hedef olur.
    for j, akibet in enumerate(akibetler):
        if akibet.startswith("durtuldu") and j + 1 in kabul and not _durtme(sira[j]["mesajlar"]) \
                and not sira[j]["onek"]:
            cagrilar, duzeltildi = kabul[j + 1]
            ciftler.append(_cift(sira[j], kanonik("", cagrilar), "aktarim", duzeltildi))

    if gecti:  # ekran planı (yardımcı çağrı): yalnız geçen denemede
        for k in kayit:
            if (k.get("canli") is not canli and k["mesajlar"] and k["mesajlar"][-1].get("role") == "system"
                    and str(k["mesajlar"][-1].get("content") or "").startswith(ma["plan_onek"])
                    and not _durtme(k["mesajlar"]) and not k["onek"] and k.get("bitis") != "length"):
                plan = k["cikti"].strip()
                if plan and not _ETIKET.search(plan):
                    ciftler.append(_cift(k, plan, "plan"))
    return ciftler, akibetler


def _son_akibet(k, mesaj, cevap, beklenen, onay_olayi, kirli, ciftler) -> str:
    """Son sıra çağrısı: araçsız cevap, onay sorusu ya da kodun sorduğu soru."""
    ma = _ajan_modulleri()
    metin = str(mesaj.get("content") or "")
    icerik, cikti_cagrilari, _ = ma["parse"]((k.get("onek") or "") + k["cikti"], ma["izinli"])
    if metin in ma["kod_sorulari"]:
        return "ret:kod_sordu"  # model uydurma bir şehir/saatle çağırmıştı; soruyu kod yazdı
    if metin.startswith(ma["onay_onek"]) and onay_olayi:
        if not _onay_bekleniyor_mu(beklenen):
            return "ret:beklenmeyen_onay"
        if len(cikti_cagrilari) != 1:
            return "ret:cagri_sayisi"
        cagri = {"name": onay_olayi["tool"], "arguments": onay_olayi.get("arguments") or {}}
        if not kirli:
            duzeltildi = cikti_cagrilari[0].get("arguments") != cagri["arguments"]
            ciftler.append(_cift(k, kanonik(icerik, [cagri]), "onay", duzeltildi))
        return "onay"
    if cikti_cagrilari or not icerik or icerik != metin:
        return "ret:yedek_cevap"  # kodun yedek cevabı ya da çıktıyla uyuşmayan metin
    if cevap != metin:
        return "ret:kod_notu"  # kod cevaba not ekledi (ekran denetimi, yapılmamış iş uyarısı)
    if not kirli:
        ciftler.append(_cift(k, metin, "cevap"))
    return "cevap"


# ---------------------------------------------------------------- deneme
def _tur(agent, mesaj: str, gecmis: list[dict]):
    """Bir kullanıcı mesajını ajandan geçirir; olaylar zorlu calistir_vaka biçiminde toplanır."""
    cagrilar, olaylar, ham, cevap = [], [], [], ""
    try:
        for e in agent.run(mesaj, gecmis, threading.Event()):
            ham.append({"kind": e.kind, "tool": e.tool, "arguments": e.arguments, "blocked": e.blocked,
                        "text": e.text if e.kind != "partial" else ""})
            if e.kind == "tool_call":
                cagrilar.append((e.tool, e.arguments if isinstance(e.arguments, dict) else {}))
                olaylar.append({"arac": e.tool, "arg": e.arguments})
            elif e.kind == "status" and e.tool:  # kod çağrıyı çalıştırmadan onay istedi
                olaylar.append({"arac": e.tool, "arg": e.arguments, "onay_istendi": True})
            elif e.kind == "tool_result" and olaylar:
                olaylar[-1]["sonuc"] = (e.text or "")[:300]
                olaylar[-1]["engellendi"] = e.blocked
            elif e.kind in ("final", "error"):
                cevap = ("[HATA] " if e.kind == "error" else "") + (e.text or "")
    except Exception as e:
        cevap = f"[İSTİSNA] {type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}"
    return cagrilar, cevap, olaylar, ham


def _kalite(cevap: str, vaka: dict, kaynak: str) -> list[str]:
    """Kodla görülebilen bozuk cevaplar (denetleyici geçirse bile eğitime girmemeli)."""
    from suzgec import BOZUK
    sorun = []
    if _CINCE.search(cevap):
        sorun.append("kalite: Çince/Japonca karakter")
    if _ETIKET.search(cevap):
        sorun.append("kalite: etiket kalıntısı")
    if BOZUK.search(cevap) and not BOZUK.search(kaynak):
        sorun.append("kalite: bozuk başlangıç")
    if _SIZINTI.search(cevap) and not _SIZINTI.search(vaka.get("kullanici") or ""):
        sorun.append("kalite: yönerge sızıntısı")
    return sorun


def yazici_kur(istemci, tokenizer):
    """Vakada yazılmış içerik yoksa (ör. modelin beklenmedik bir arama yapması) araç sonucunu yazdıran model."""
    def yaz(istem: str) -> str:
        p = tokenizer.apply_chat_template([{"role": "user", "content": istem}], tokenize=False,
                                          add_generation_prompt=True, enable_thinking=False)
        metin, _ = istemci.tamamla(p, max_tokens=1200, temperature=0.8, top_p=0.95, top_k=20,
                                   seed=zlib.crc32(istem.encode("utf-8")))
        return metin.strip()
    return yaz


def deneme_kos(vaka: dict, istemci, tokenizer, deneme: int, yazici=None, kuru=False) -> dict:
    ma = _ajan_modulleri()
    import zaman
    from dunya import EgitimAraclari, EgitimDunyasi
    from llm_vllm import SunucuLLM
    from sahte_araclar import SahteHafiza
    from vaka import kontrol_et

    t0 = time.time()
    an = datetime.fromisoformat(vaka["zaman"])
    araclar = EgitimAraclari(vaka, an, yazici=yazici, kuru=kuru)
    kayit: list[dict] = []
    llm = SunucuLLM(istemci, tokenizer, seed=zlib.crc32(f"{vaka['id']}#{deneme}".encode()), kayit=kayit)
    agent = ma["main_agent"].LeadAgent(llm=llm, memory=SahteHafiza(vaka.get("hafiza") or []), tools=araclar,
                                       preload=False)
    son_liste = []
    agent._log = lambda messages, answer: son_liste.append(messages)  # sohbet kaydı diske yazılmaz
    gecmis = [dict(m) for m in vaka.get("gecmis") or []]
    nedenler = []
    with zaman.sabit_zaman(an):
        for mesaj in vaka.get("on_turlar") or []:
            _, on_cevap, _, _ = _tur(agent, mesaj, gecmis)
            if on_cevap.startswith(("[HATA]", "[İSTİSNA]")):
                nedenler.append(f"ön tur: {on_cevap[:200]}")
                break
            gecmis += [{"role": "user", "content": mesaj}, {"role": "assistant", "content": on_cevap}]
        kayit.clear()
        son_liste.clear()
        cagrilar, cevap, olaylar, ham = ([], "", [], []) if nedenler else _tur(agent, vaka["kullanici"], gecmis)

    dunya = EgitimDunyasi(vaka)
    dunya.bagla(araclar)
    if not nedenler:
        gecti, nedenler = kontrol_et(vaka["beklenen"], cagrilar, cevap, an, dunya, olaylar)
        kaynak = (vaka.get("kullanici") or "") + " ".join(str(o.get("sonuc", "")) for o in olaylar)
        nedenler = list(nedenler) + _kalite(cevap, vaka, kaynak)
    gecti = not nedenler
    ciftler, akibetler = [], []
    if son_liste:
        try:
            ciftler, akibetler = cift_cikar(kayit, son_liste[-1], ham, cevap, vaka["beklenen"], gecti)
        except Exception as e:
            nedenler.append(f"çift çıkarma: {type(e).__name__}: {e}")
            gecti, ciftler = False, []
    temiz = gecti and akibetler and all(a in ("arac", "cevap", "onay") for a in akibetler)
    return {"deneme": deneme, "gecti": gecti, "sinif": ("temiz" if temiz else "kirli") if gecti else None,
            "ciftler": ciftler, "akibetler": akibetler, "nedenler": nedenler, "cagrilar": cagrilar, "cevap": cevap,
            "olaylar": olaylar, "sure": round(time.time() - t0, 1), "dunya_8b": bool(getattr(araclar, "dunya_8b", False)),
            "cagri_sayisi": len(kayit)}


def vaka_kos(vaka: dict, istemci, tokenizer, k: int, uretici: str, ogretmen: bool, yazici=None, kuru=False) -> dict:
    """k denemeye kadar; ilk temiz geçişte durur. Hiç temiz yoksa en çok çifti olan kirli geçiş tutulur."""
    denemeler, secilen, ilk_gecen = [], None, None
    for d in range(1, k + 1):
        if kuru:
            import kuru as _kuru
            with _kuru.vaka_baglami(vaka):
                s = deneme_kos(vaka, istemci, tokenizer, d, yazici, kuru)
        else:
            s = deneme_kos(vaka, istemci, tokenizer, d, yazici, kuru)
        denemeler.append({"deneme": d, "gecti": s["gecti"], "sinif": s["sinif"], "nedenler": s["nedenler"][:6],
                          "akibetler": s["akibetler"], "cevap": s["cevap"][:300] if not s["gecti"] else None})
        if s["gecti"]:
            ilk_gecen = ilk_gecen or d
            if secilen is None or s["sinif"] == "temiz" or len(s["ciftler"]) > len(secilen["ciftler"]):
                secilen = s
            if s["sinif"] == "temiz":
                break
    son = secilen or s
    return {"id": vaka["id"], "uretici": uretici, "deneme": son["deneme"], "deneme_sayisi": len(denemeler),
            "gecti": secilen is not None, "sinif": son["sinif"],
            "zorluk": None if secilen is None else "zor" if ogretmen else "kolay" if ilk_gecen == 1 else "orta",
            "grup": vaka.get("grup"), "davranislar": vaka.get("davranislar"), "kategori": vaka.get("kategori"),
            "ciftler": son["ciftler"] if secilen else [],
            "iz": {"kullanici": vaka.get("kullanici"), "cagrilar": son["cagrilar"], "cevap": son["cevap"],
                   "olaylar": son["olaylar"], "nedenler": son["nedenler"], "akibetler": son["akibetler"],
                   "sure": son["sure"], "dunya_8b": son["dunya_8b"], "denemeler": denemeler}}


# ---------------------------------------------------------------- toplu koşu
def _ilerleme(kayitlar: list[dict], toplam: int, baslangic: float) -> str:
    n = len(kayitlar)
    gecen = sum(k["gecti"] for k in kayitlar)
    temiz = sum(k["sinif"] == "temiz" for k in kayitlar)
    ort = sum(k["deneme_sayisi"] for k in kayitlar) / max(1, n)
    kat = defaultdict(lambda: [0, 0])
    for k in kayitlar:
        kat[k.get("kategori")][0] += k["gecti"]
        kat[k.get("kategori")][1] += 1
    gecen_sure = time.time() - baslangic
    kalan = gecen_sure / max(1, n) * (toplam - n)
    kirilim = " ".join(f"{a}:{g}/{t}" for a, (g, t) in sorted(kat.items(), key=lambda x: str(x[0])))
    return (f"[{n}/{toplam}] geçen %{100 * gecen / max(1, n):.1f} (temiz %{100 * temiz / max(1, n):.1f}) | "
            f"ort. deneme {ort:.2f} | {gecen_sure / 60:.0f} dk, kalan ~{kalan / 60:.0f} dk | {kirilim}")


# Tek vaka normalde dakikalar sürer (k deneme x birkaç model çağrısı). 18-19 Ekim tam koşusunda aynı 7 vaka iki
# oturumda da bitmedi ve dış süre sınırına kadar aşamayı kilitledi; bu kadar süren vaka asılı sayılır, yığını günlüğe
# yazılır ve basarisiz.jsonl'a geçer (sürdürmede yeniden denenmez). İş parçacığı öldürülemediği için süreç os._exit ile biter.
ASILI_DK = 30


def toplu_kos(vakalar: list[dict], cikti: Path, istemci, tokenizer, k=4, is_sayisi=48, uretici=ortak.OZ_MODEL,
              ogretmen=False, kuru=False, sure_siniri_saat: float | None = None, yazici=None,
              asili_dk: float = ASILI_DK) -> dict:
    """Vakaları iş parçacıklarıyla koşar; biten vaka id'leri atlanır. Dönüş: sayım özeti (asılı vaka kaldıysa
    "asili" anahtarı: çağıran süreci os._exit ile bitirmeli)."""
    import zaman
    _ajan_modulleri()
    zaman.kur()
    on = "ogretmen_" if ogretmen else "oz_"
    uretim, basarisiz = cikti / f"{on}uretim.jsonl", cikti / ("ogretmen_basarisiz.jsonl" if ogretmen else "basarisiz.jsonl")
    bitti = {k["id"] for yol in (uretim, basarisiz) for k in ortak.oku_jsonl(yol)}
    isler = [v for v in vakalar if v["id"] not in bitti and v.get("kullanici")]
    son_tarih = time.time() + sure_siniri_saat * 3600 if sure_siniri_saat else None
    print(f"{len(isler)} vaka koşulacak ({len(bitti)} önceden bitmiş) | {uretici} | k={k} | {is_sayisi} iş", flush=True)
    biten, kilit, baslangic = [], threading.Lock(), time.time()
    sayac = Counter()
    suren, asili = {}, set()   # id -> (başlangıç, iş parçacığı kimliği); asılı sayılan id'ler

    def yaz(vaka, kayit):
        with kilit:
            if vaka["id"] in asili:  # asılı sayılıp yazıldıktan sonra biten vaka ikinci kez yazılmaz
                return
            suren.pop(vaka["id"], None)
            ortak.ekle_jsonl(uretim if kayit["gecti"] else basarisiz, kayit)
            biten.append({x: kayit.get(x) for x in ("gecti", "sinif", "deneme_sayisi", "kategori")})
            sayac["gecti" if kayit["gecti"] else "basarisiz"] += 1
            if len(biten) % 50 == 0 or len(biten) == len(isler):
                print(_ilerleme(biten, len(isler), baslangic), flush=True)

    def hata_kaydi(vaka, nedenler):
        return {"id": vaka["id"], "uretici": uretici, "gecti": False, "deneme_sayisi": 0, "sinif": None,
                "kategori": vaka.get("kategori"), "grup": vaka.get("grup"), "ciftler": [], "iz": {"nedenler": nedenler}}

    def is_(vaka):
        if son_tarih and time.time() > son_tarih:
            with kilit:
                sayac["sure_doldu"] += 1
            return
        with kilit:
            suren[vaka["id"]] = (time.time(), threading.get_ident())
        try:
            kayit = vaka_kos(vaka, istemci, tokenizer, k, uretici, ogretmen, yazici, kuru)
        except Exception as e:  # tek vakanın hatası koşuyu durdurmasın; basarisiz'a gerekçesiyle yazılır
            kayit = hata_kaydi(vaka, [f"istisna: {type(e).__name__}: {e}", traceback.format_exc()[-600:]])
        yaz(vaka, kayit)

    def asililari_ayikla():
        simdi, cerceveler = time.time(), sys._current_frames()
        with kilit:
            eski = [(i, t) for i, (t0, t) in suren.items() if simdi - t0 > asili_dk * 60 and i not in asili]
        for vid, tid in eski:
            yigin = "".join(traceback.format_stack(cerceveler[tid])[-8:]) if tid in cerceveler else "(yığın yok)"
            print(f"ASILI VAKA {vid} ({asili_dk:.0f} dk'yı aştı); yığın:\n{yigin}", flush=True)
            with kilit:
                asili.add(vid)
                suren.pop(vid, None)
                ortak.ekle_jsonl(basarisiz, hata_kaydi({"id": vid, **vaka_bilgi.get(vid, {})},
                                                       [f"asılı kaldı: {asili_dk:.0f} dk'da bitmedi", yigin[-600:]]))
                sayac["asili"] += 1

    vaka_bilgi = {v["id"]: {"kategori": v.get("kategori"), "grup": v.get("grup")} for v in isler}
    havuz = ThreadPoolExecutor(max_workers=is_sayisi)
    isler_f = {havuz.submit(is_, v): v["id"] for v in isler}
    bekleyen = set(isler_f)
    while bekleyen:
        _, bekleyen = wait(bekleyen, timeout=min(60.0, asili_dk * 30), return_when=FIRST_COMPLETED)
        asililari_ayikla()
        with kilit:
            if bekleyen and all(isler_f[f] in asili for f in bekleyen):  # kalanlar asılı: beklemek boşuna
                break
    havuz.shutdown(wait=False, cancel_futures=True)
    if biten and len(biten) % 50:
        print(_ilerleme(biten, len(isler), baslangic), flush=True)
    if sayac["sure_doldu"]:
        print(f"Süre sınırı doldu: {sayac['sure_doldu']} vaka koşulmadı (yeniden başlatınca sürer).", flush=True)
    if sayac["asili"]:
        print(f"{sayac['asili']} vaka asılı kaldı; basarisiz.jsonl'a yazıldı.", flush=True)
    return dict(sayac)


def sirala(vakalar: list[dict], limit: int | None = None, massive_siniri: int | None = None) -> list[dict]:
    """Vakalar ailelerden sırayla koşulur: süre sınırı dolarsa koşulan vakalar ailelere dengeli dağılır (dosyada önde
    duran binlerce MASSIVE vakası yazılan aileleri dışarıda bırakmaz); deneme koşusunda az vakayla çok aile denenir."""
    aileler = defaultdict(list)
    for v in vakalar:
        aileler[v.get("aile")].append(v)
    if massive_siniri:
        aileler = {ad: g[:massive_siniri] if str(ad).startswith("massive:") else g for ad, g in aileler.items()}
    gruplar, sira = list(aileler.values()), []
    for i in range(max(map(len, gruplar), default=0)):
        sira += [g[i] for g in gruplar if i < len(g)]
    return sira[:limit] if limit else sira


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--vakalar", nargs="+", required=True)
    p.add_argument("--cikti", default=str(ortak.URETILEN))
    p.add_argument("--sunucu", default="http://127.0.0.1:8000")
    p.add_argument("--model-adi", default="oz", help="vLLM --served-model-name")
    p.add_argument("--ogretmen", action="store_true", help="yalnız basarisiz.jsonl'daki vakalar, 32B ile")
    p.add_argument("--uretici", help="kayıttaki model adı (varsayılan: öz ya da öğretmen modeli)")
    p.add_argument("--k", type=int, default=4)
    p.add_argument("--is", dest="is_sayisi", type=int, default=48)
    p.add_argument("--limit", type=int)
    p.add_argument("--massive-siniri", type=int, help="MASSIVE niyeti (aile 'massive:...') başına en çok bu kadar vaka")
    p.add_argument("--kuru", action="store_true", help="GPU'suz: KuruIstemci + KuruTokenizer")
    p.add_argument("--sure-siniri-saat", type=float)
    p.add_argument("--tokenizer", default=ortak.TOKENIZER)
    a = p.parse_args()

    cikti = Path(a.cikti)
    vakalar = [v for yol in a.vakalar for v in ortak.oku_jsonl(yol)]
    if a.ogretmen:
        kalan = {k["id"] for k in ortak.oku_jsonl(cikti / "basarisiz.jsonl")}
        vakalar = [v for v in vakalar if v["id"] in kalan]
    vakalar = sirala(vakalar, a.limit, a.massive_siniri)
    if a.kuru:
        import kuru
        kuru.stub_modulleri()
        istemci, tokenizer = kuru.KuruIstemci(), kuru.KuruTokenizer()
    else:
        from llm_vllm import Istemci, tokenizer_yukle
        istemci, tokenizer = Istemci(a.sunucu, a.model_adi), tokenizer_yukle(a.tokenizer)
    uretici = a.uretici or (ortak.OGRETMEN_MODEL if a.ogretmen else ortak.OZ_MODEL)
    if a.sure_siniri_saat:  # süre dolduktan 20 dk sonra hâlâ süren varsa bütün iş parçacıklarının yığını günlüğe (GIL tutan
        import faulthandler  # bir takılma Python gözcüsünü de durdurur; bu döküm C düzeyinde çalışır)
        faulthandler.dump_traceback_later(a.sure_siniri_saat * 3600 + 1200, exit=False)
    yazici = None if a.kuru else yazici_kur(istemci, tokenizer)
    sayac = toplu_kos(vakalar, cikti, istemci, tokenizer, a.k, a.is_sayisi, uretici, a.ogretmen, a.kuru,
                      a.sure_siniri_saat, yazici)
    print(json.dumps(sayac, ensure_ascii=False), flush=True)
    kod = 4 if sayac.get("sure_doldu") else 0  # 4: aşama bitmedi, .tamam yazılmaz; sonraki koşu kaldığı yerden sürer
    if sayac.get("asili"):  # asılı iş parçacıkları süreci açık tutar: çıktılar yazıldı, süreç zorla biter
        sys.stdout.flush()
        os._exit(kod)
    if kod:
        raise SystemExit(kod)


if __name__ == "__main__":
    main()
