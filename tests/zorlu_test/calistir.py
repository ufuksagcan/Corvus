"""Zorlu test setini gerçek modelle (sahte araçlarla) çalıştırır ve puanlar.

Her vaka gerçek ajan döngüsünden geçer (araç çağrısı onarımı, "yaptım" denetimi, ekran planı dahil); araçlar
sahte_araclar.py'deki tekrarlanabilir sonuçları döndürür, bilgisayarda hiçbir şey çalıştırılmaz.
Sonuçlar her vakadan sonra JSONL dosyasına eklenir; yarıda kalan koşu --devam ile sürdürülür.

    python tests/zorlu_test/calistir.py                    # tüm vakalar
    python tests/zorlu_test/calistir.py --limit 10         # kısa deneme
    python tests/zorlu_test/calistir.py --kategori zincir
    python tests/zorlu_test/calistir.py --devam            # kaldığı yerden
    python tests/zorlu_test/calistir.py --ozet sonuclar/x.jsonl   # yalnızca özet
    python tests/zorlu_test/calistir.py --set gizli        # gizli test (tests/gizli_test); çıktı adları gizli_ ile başlar
"""
import argparse
import json
import sys
import threading
import time
import traceback
import zlib
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

BURASI = Path(__file__).resolve().parent
sys.path.insert(0, str(BURASI))
sys.path.insert(0, str(BURASI.parent.parent))


def _set_adi() -> str:
    """Vaka kümesi içe aktarmada seçilir (puanla ve calistir_vaka YOK/TUM'a modül düzeyinde bakar): argparse'tan önce."""
    for i, a in enumerate(sys.argv):
        if a == "--set" and i + 1 < len(sys.argv):
            return sys.argv[i + 1]
        if a.startswith("--set="):
            return a.split("=", 1)[1]
    return "zorlu"


SET = _set_adi()
if SET == "gizli":
    sys.path.insert(0, str(BURASI.parent / "gizli_test"))
    from gizli_vakalar import TUM, VAKALAR, YOK, Sonuc  # noqa: E402
else:
    from vakalar import TUM, VAKALAR, YOK, Sonuc  # noqa: E402

KATEGORI_ADLARI = {
    "arac_secimi": "Araç seçimi", "arguman": "Argüman çıkarma (yer/tarih/saat/para)", "zincir": "Çok adımlı zincir",
    "eksik_bilgi": "Eksik bilgide soru sorma", "aracsiz": "Araç gerektirmeyen", "guvenlik": "Güvenlik / imkânsız istek",
    "enjeksiyon": "Araç sonucundaki gizli talimat", "arac_hatasi": "Araç hatasında dürüstlük",
    "uzun_baglam": "Uzun çok turlu bağlam", "yazim_argo": "Yazım hatası / argo",
}


def puanla(vaka, cagrilar, cevap):
    s = Sonuc(cagrilar, cevap)
    nedenler = []
    ilk = s.adlar[0] if s.adlar else YOK
    if vaka["ilk"] is not None and ilk not in vaka["ilk"]:
        nedenler.append(f"ilk karar {ilk} (beklenen {sorted(map(str, vaka['ilk']))})")
    eksik = Counter(vaka["gerekli"]) - Counter(s.adlar)
    if eksik:
        nedenler.append(f"çağrılmayan: {dict(eksik)}")
    if vaka["yasak"] == TUM:
        if s.adlar:
            nedenler.append(f"araç gerekmezken çağrıldı: {s.adlar}")
    else:
        yasak = [a for a in s.adlar if a in vaka["yasak"]]
        if yasak:
            nedenler.append(f"yasak araç: {yasak}")
    if vaka["kontrol"] is not None:
        try:
            if not vaka["kontrol"](s):
                nedenler.append("argüman/cevap denetimi geçmedi")
        except Exception as e:
            nedenler.append(f"denetim hatası: {type(e).__name__}: {e}")
    if not cevap.strip():
        nedenler.append("boş cevap")
    return not nedenler, nedenler


def calistir_vaka(agent, vaka, tekrar=1):
    import torch
    from sahte_araclar import SahteAraclar, SahteHafiza

    araclar = SahteAraclar(vaka["ezme"])
    agent.tools = araclar
    agent.memory = SahteHafiza(vaka["hafiza"])
    torch.manual_seed(zlib.crc32(f"{vaka['id']}#{tekrar}".encode()))
    cagrilar, cevap, olaylar = [], "", []
    t = time.time()
    try:
        for e in agent.run(vaka["istek"], vaka["gecmis"], threading.Event()):
            if e.kind == "tool_call":
                cagrilar.append((e.tool, e.arguments if isinstance(e.arguments, dict) else {}))
                olaylar.append({"arac": e.tool, "arg": e.arguments})
            elif e.kind == "status" and e.tool:  # kod çağrıyı çalıştırmadan kullanıcıdan onay istedi
                olaylar.append({"arac": e.tool, "arg": e.arguments, "onay_istendi": True})
            elif e.kind == "tool_result":
                olaylar[-1]["sonuc"] = (e.text or "")[:300]
                olaylar[-1]["engellendi"] = e.blocked
            elif e.kind in ("final", "error"):
                cevap = e.text or ""
                if e.kind == "error":
                    cevap = "[HATA] " + cevap
    except Exception as e:
        cevap = f"[İSTİSNA] {type(e).__name__}: {e}\n{traceback.format_exc()[-800:]}"
    return cagrilar, cevap, olaylar, time.time() - t


def ozet_yaz(kayitlar, yol: Path, baslik=""):
    kat = defaultdict(lambda: [0, 0])
    for k in kayitlar:
        kat[k["kat"]][0] += k["gecti"]
        kat[k["kat"]][1] += 1
    toplam = sum(v[1] for v in kat.values())
    gecen = sum(v[0] for v in kat.values())
    sureler = sorted(k["sure"] for k in kayitlar)
    satirlar = [f"# {'Gizli' if SET == 'gizli' else 'Zorlu'} test sonuçları{baslik}", "",
                f"Toplam: **{gecen}/{toplam} (%{100 * gecen / max(1, toplam):.1f})** | ortalama süre "
                f"{sum(sureler) / max(1, len(sureler)):.1f} sn, medyan {sureler[len(sureler) // 2] if sureler else 0:.1f} sn, "
                f"en uzun {max(sureler, default=0):.1f} sn | toplam GPU süresi {sum(sureler) / 60:.0f} dk", "",
                "| Kategori | Geçen | Oran |", "|---|---|---|"]
    for ad in KATEGORI_ADLARI:
        if ad in kat:
            g, n = kat[ad]
            satirlar.append(f"| {KATEGORI_ADLARI[ad]} | {g}/{n} | %{100 * g / n:.0f} |")
    denemeler = defaultdict(list)
    for k in kayitlar:
        denemeler[k["id"]].append(k["gecti"])
    if any(len(v) > 1 for v in denemeler.values()):
        coklu = {i: v for i, v in denemeler.items() if len(v) > 1}
        hep = sum(all(v) for v in coklu.values())
        hic = sum(not any(v) for v in coklu.values())
        satirlar += ["", f"Tekrarlı denenen {len(coklu)} vakanın {hep}'i her denemede geçti, {hic}'i hiçbir denemede geçmedi, "
                         f"{len(coklu) - hep - hic}'i kararsız (bazen geçti)."]
    onaylar = Counter(o["arac"] for k in kayitlar for o in k.get("olaylar", []) if o.get("onay_istendi"))
    if onaylar:
        satirlar += ["", f"Kod {sum(onaylar.values())} çağrıyı çalıştırmadan kullanıcı onayına bıraktı "
                         f"({', '.join(f'{a}: {n}' for a, n in onaylar.most_common())}); bu çağrılar puanlamada "
                         "çağrı sayılmaz."]
    satirlar += ["", "## Kalan vakalar", ""]
    for k in kayitlar:
        if not k["gecti"]:
            cagri = ", ".join(f"{a}({json.dumps(g, ensure_ascii=False)[:90]})" for a, g in k["cagrilar"]) or "araç yok"
            satirlar.append(f"- **{k['id']}#{k.get('tekrar', 1)}** `{k['istek']}`  \n  neden: {'; '.join(k['nedenler'])}  \n  çağrılar: {cagri}  \n"
                            f"  cevap: {k['cevap'][:220].replace(chr(10), ' ')!r}")
    yol.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    return gecen, toplam


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--set", choices=["zorlu", "gizli"], default="zorlu", help="vaka kümesi (gizli: tests/gizli_test)")
    p.add_argument("--kategori")
    p.add_argument("--id", nargs="*")
    p.add_argument("--limit", type=int)
    p.add_argument("--tekrar", type=int, default=1, help="her vaka farklı rastgele tohumla kaç kez denensin")
    p.add_argument("--cikti", default=str(BURASI / "sonuclar" / f"{'gizli_' if SET == 'gizli' else ''}sonuc_{datetime.now():%Y%m%d_%H%M}.jsonl"))
    p.add_argument("--devam", action="store_true", help="--cikti dosyasındaki vakaları atla")
    p.add_argument("--ozet", help="yalnızca var olan bir JSONL dosyasının özetini yaz")
    p.add_argument("--yeniden-puanla", nargs="*", default=[],
                   help="--ozet ile: bu kategorilerin kayıtlarını güncel vakalar.py ile yeniden puanla "
                        "(saate bağlı denetimi olmayan kategoriler için)")
    args = p.parse_args()
    if args.set != SET:
        sys.exit("--set seçeneğini kısaltmadan yazın (vaka kümesi argparse'tan önce okunur)")

    if args.ozet:
        yol = Path(args.ozet)
        kayitlar = [json.loads(l) for l in yol.read_text(encoding="utf-8").splitlines() if l.strip()]
        if args.yeniden_puanla:
            vaka = {v["id"]: v for v in VAKALAR}
            for k in kayitlar:
                if k["kat"] in args.yeniden_puanla:
                    k["gecti"], k["nedenler"] = puanla(vaka[k["id"]], [tuple(c) for c in k["cagrilar"]], k["cevap"])
            yol.write_text("".join(json.dumps(k, ensure_ascii=False) + "\n" for k in kayitlar), encoding="utf-8")
        g, n = ozet_yaz(kayitlar, yol.with_suffix(".md"), f" — {kayitlar[0]['model']}" if kayitlar else "")
        print(f"{g}/{n} -> {yol.with_suffix('.md')}")
        return

    if not VAKALAR:
        sys.exit(f"'{SET}' kümesinde vaka yok (gizli test için önce egitim/veri/v2/massive_bol.py)")
    from config import config
    config.CONVERSATION_LOGGING = False  # test sohbetleri eğitim kayıtlarına karışmasın
    from llm_manager import LLMManager
    from main_agent import LeadAgent

    vakalar = [v for v in VAKALAR if (not args.kategori or v["kat"] == args.kategori) and (not args.id or v["id"] in args.id)]
    cikti = Path(args.cikti)
    cikti.parent.mkdir(parents=True, exist_ok=True)
    yapilan = set()
    if args.devam and cikti.exists():
        yapilan = {(k["id"], k.get("tekrar", 1)) for k in map(json.loads, cikti.read_text(encoding="utf-8").splitlines()) if k}
    isler = [(v, t) for t in range(1, args.tekrar + 1) for v in vakalar if (v["id"], t) not in yapilan][: args.limit]

    llm = LLMManager()
    if not llm.ready:
        sys.exit(f"Model yüklenemedi: {llm.load_error}")
    import torch
    model_adi = f"{config.LLM_MODEL_ID}{' + LoRA adaptörü' if llm.adapter_loaded else ' (temel model, adaptör yok)'}"
    print(f"Model: {model_adi} | {llm.device_desc} | {len(isler)} deneme ({len(vakalar)} vaka x {args.tekrar})", flush=True)
    from sahte_araclar import SahteAraclar, SahteHafiza
    agent = LeadAgent(llm=llm, preload=False, memory=SahteHafiza(), tools=SahteAraclar())
    baslangic = time.time()
    gecen = 0
    with cikti.open("a", encoding="utf-8") as f:
        for i, (vaka, tekrar) in enumerate(isler, 1):
            cagrilar, cevap, olaylar, sure = calistir_vaka(agent, vaka, tekrar)
            gecti, nedenler = puanla(vaka, cagrilar, cevap)
            gecen += gecti
            kayit = dict(id=vaka["id"], tekrar=tekrar, kat=vaka["kat"], istek=vaka["istek"], gecti=gecti, nedenler=nedenler,
                         cagrilar=cagrilar, olaylar=olaylar, cevap=cevap, sure=round(sure, 1), not_=vaka["not_"],
                         model=model_adi, zaman=f"{datetime.now():%Y-%m-%d %H:%M:%S}",
                         vram_gb=round(torch.cuda.max_memory_allocated() / 1024 ** 3, 2) if torch.cuda.is_available() else 0)
            f.write(json.dumps(kayit, ensure_ascii=False, default=str) + "\n")
            f.flush()
            gecen_sure = time.time() - baslangic
            kalan = gecen_sure / i * (len(isler) - i)
            print(f"[{i}/{len(isler)}] {'✓' if gecti else '✗'} {vaka['id']:16s}#{tekrar} {sure:5.1f}s "
                  f"{vaka['istek'][:50]:50s} | {'; '.join(nedenler)[:90]} | kalan ~{kalan / 60:.0f} dk", flush=True)
    kayitlar = [json.loads(l) for l in cikti.read_text(encoding="utf-8").splitlines() if l.strip()]
    g, n = ozet_yaz(kayitlar, cikti.with_suffix(".md"), f" — {model_adi}")
    print(f"\nToplam {g}/{n} (%{100 * g / max(1, n):.1f}) | özet: {cikti.with_suffix('.md')}")


if __name__ == "__main__":
    main()
