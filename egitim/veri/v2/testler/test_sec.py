"""sec.py, kapilar.py ve sozlesme.py: en iyi deneme, taban/tavan/tekil/etiket payları, bütçe kırpması, sızıntı, kalite,
önek kapısı, çıkış kodları ve rapor dosyaları.

Buradaki vakalar, kullanıcı cümleleri ve cevaplar tamamen sentetik test fikstürüdür; eğitim verisine girmez.

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_sec*.py' -v
"""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ortak  # noqa: E402
import kapilar  # noqa: E402
import kuru  # noqa: E402
import sec  # noqa: E402
import sozlesme  # noqa: E402
from vaka import kanonik  # noqa: E402

EKRAN = list(ortak.EKRAN_ARACLARI)
GUN = list(sozlesme.GUN_TURLERI)
ZAMAN = list(sozlesme.ZAMAN_TURLERI)
MEDYA = list(sozlesme.MEDYA_EYLEMLERI)
BAGLAM = {"role": "system", "content": "Tarih: 2026-03-14 09:20. Hafıza: -"}


class Havuz:
    """Sentetik vaka + deneme havuzu. `ekle` bir vaka ve onun (oz ya da ogretmen) denemesini kurar; çiftlerin
    `istem_sha1`'i KuruTokenizer ile gerçek manifest istemi/araçlarından hesaplanır (önek kapısı geçer)."""

    def __init__(self):
        self.tok = kuru.KuruTokenizer()
        self.manifest = sec.manifest_kur("kuru", {})
        self.vakalar, self.oz, self.ogretmen = [], [], []

    def cift(self, mesajlar, hedef, tur, araclar=True):
        istem = self.tok.apply_chat_template([{"role": "system", "content": self.manifest["sistem_istemi"]}] + mesajlar,
                                             tools=self.manifest["araclar"] if araclar else None, tokenize=False,
                                             add_generation_prompt=True, enable_thinking=False)
        return {"mesajlar": mesajlar, "sistem": "manifest", "araclar": araclar, "onek": "", "dusunme": False,
                "hedef": hedef, "tur": tur, "duzeltildi": False, "istem_sha1": ortak.sha1(istem)}

    def ciftler(self, kullanici, araclar, cevap, on_turlar=()):
        mesajlar = [BAGLAM]
        for m in on_turlar:
            mesajlar += [{"role": "user", "content": m}, {"role": "assistant", "content": "Peki."}]
        mesajlar.append({"role": "user", "content": kullanici})
        out = []
        for i, ad in enumerate(araclar):
            arg = {"x": i}
            out.append(self.cift(list(mesajlar), kanonik("", [{"name": ad, "arguments": arg}]), "arac"))
            mesajlar += [{"role": "assistant", "content": "", "tool_calls": [
                {"type": "function", "function": {"name": ad, "arguments": arg}}]},
                {"role": "tool", "content": "sonuç"}]
        if cevap is not None:
            out.append(self.cift(list(mesajlar), cevap, "cevap", araclar=True))
        return out

    def ekle(self, id, grup, araclar=(), davranislar=("tek",), kategori="arac_secimi", aile=None, etiketler=None,
             tekil=None, zorluk="kolay", sinif="temiz", kaynak="oz", gurultu=False, kullanici=None, on_turlar=(),
             cevap="Tamam, bitti.", ciftler=None, kaynak_adi="kod tohumu"):
        kullanici = kullanici or f"Deneme mesajı numara {id}"
        vaka = {"id": id, "kaynak": kaynak_adi, "aile": aile or f"{grup}_a", "grup": grup, "davranislar": list(davranislar),
                "kategori": kategori, "kullanici": kullanici, "on_turlar": list(on_turlar), "etiketler": etiketler or {},
                "tekil": tekil, "gurultu": gurultu, "beklenen": {}}
        cift_listesi = self.ciftler(kullanici, list(araclar), cevap, on_turlar) if ciftler is None else ciftler
        deneme = {"id": id, "uretici": ortak.OZ_MODEL if kaynak == "oz" else ortak.OGRETMEN_MODEL, "deneme": 1,
                  "deneme_sayisi": 1, "gecti": True, "sinif": sinif, "zorluk": zorluk, "grup": grup,
                  "davranislar": list(davranislar), "kategori": kategori, "ciftler": cift_listesi,
                  "iz": {"kullanici": kullanici, "cagrilar": [[a, {"x": i}] for i, a in enumerate(araclar)],
                         "cevap": cevap, "olaylar": [], "nedenler": [], "akibetler": [], "sure": 1.0,
                         "dunya_8b": False, "denemeler": []}}
        self.vakalar.append(vaka)
        (self.oz if kaynak == "oz" else self.ogretmen).append(deneme)
        return vaka, deneme

    def yaz(self, dizin: Path):
        dizin = Path(dizin)
        ortak.yaz_jsonl(dizin / "vakalar_massive.jsonl", [v for v in self.vakalar if v["kaynak"].startswith("MASSIVE")])
        ortak.yaz_jsonl(dizin / "vakalar_yazilan.jsonl", [v for v in self.vakalar if not v["kaynak"].startswith("MASSIVE")])
        ortak.yaz_jsonl(dizin / "oz_uretim.jsonl", self.oz)
        ortak.yaz_jsonl(dizin / "ogretmen_uretim.jsonl", self.ogretmen)
        return dizin


def grup_ozellik(g, i):
    """(araçlar, etiketler, tekil) tek bir grubun i'inci sentetik vakası için."""
    sehir = f"p{i % 16}"
    if g == "aracsiz":
        return [], {}, None
    if g == "ekran":
        return [EKRAN[i % 7]], {}, None
    if g == "hava":
        return ["get_weather"], {"gun_turu": GUN[i % 6]}, f"sehir{i % 16}"
    if g == "hatirlatma":
        return ["schedule_task"], {"zaman_turu": ZAMAN[i % 3]}, None
    if g == "uygulama":
        tur = ["program", "klasor", "site", "ayar", "spotify"][i % 5]
        return ["open_application"], {"uygulama_turu": tur}, "spotify" if tur == "spotify" else f"uyg{i % 16}"
    if g == "youtube":
        yt = ["ac", "listele", "spotify_karsit"][i % 3]
        return ["youtube_play" if yt == "ac" else "youtube_search"], {"yt_turu": yt}, f"kanal{i % 16}"
    if g == "dosya":
        return [["list_directory", "read_file", "write_to_file"][i % 3]], {}, None
    if g == "doviz":
        return ["get_exchange_rate"], {"miktar_yaziyla": i % 2 == 0, "yon": ["try_kaynak", "try_hedef", "capraz"][i % 3]}, f"{sehir}>TRY"
    if g == "web":
        return [["search_web", "read_url"][i % 2]], {}, None
    if g == "hafiza":
        return [["save_memory", "forget_memory"][i % 2]], {"hassas": i % 3 == 0}, None
    if g == "hesap_komut":
        return [["execute_python", "execute_terminal"][i % 2]], {"onay": i % 3 == 0}, None
    if g == "medya":
        return ["media_control"], {"eylem": MEDYA[i % 6]}, None
    return ["describe_camera"], {}, None


def tam_havuz(olcek=0.1, carpan=1.7, havuz=None) -> Havuz:
    """Her grup için hedefin `carpan` katı vaka; araç, etiket, tekil, davranış, zorluk ve gürültü döngüleriyle."""
    havuz = havuz or Havuz()
    soz = sozlesme.sozlesme_kur(olcek)
    for g, hedef in soz.grup_hedef.items():
        for i in range(int(hedef * carpan) + 4):
            araclar, etiketler, tekil = grup_ozellik(g, i)
            davranislar = ["tek"]
            on_turlar = ()
            if i % 3 == 0 and araclar:
                davranislar, araclar = ["zincir"], araclar + ["search_web" if g == "hava" else "get_weather"]
            if i % 4 == 1:
                davranislar = davranislar + ["uzun_baglam"]
                on_turlar = (f"önceki mesaj {g} {i}", f"bir önceki mesaj {g} {i}")
            if i % 5 == 2 and g != "aracsiz":
                davranislar = davranislar + ["eksik_bilgi"]
                araclar = []
            if i % 7 == 3:
                davranislar = davranislar + ["ret_onay"]
            if i % 11 == 4:
                davranislar = davranislar + ["gizli_talimat"]
            if i % 13 == 5:
                davranislar = davranislar + ["arac_hatasi"]
            davranislar = [d for d in davranislar if d != "tek"] or ["tek"]
            zorluk = "zor" if i % 10 == 0 else "orta" if i % 5 == 1 else "kolay"
            havuz.ekle(f"t-{g}-{i:04d}", g, araclar, davranislar, aile=f"{g}_a{i % 4}", etiketler=etiketler,
                       tekil=tekil, zorluk=zorluk, sinif="kirli" if i % 7 == 6 else "temiz",
                       kaynak="ogretmen" if zorluk == "zor" else "oz", gurultu=i % 6 == 0, on_turlar=on_turlar,
                       kategori="zincir" if "zincir" in davranislar else "aracsiz" if g == "aracsiz" else "arac_secimi")
    return havuz


def calistir(havuz: Havuz, dizin, olcek=0.1, testler=(), **kw):
    """sec.calistir'ı sentetik havuzla koşar: (çıkış kodu, günlük satırları)."""
    havuz.yaz(dizin)
    gunluk = []
    kod = sec.calistir(Path(dizin), olcek=olcek, kuru=True, testler=list(testler), yaz=gunluk.append, **kw)
    return kod, gunluk


def oku(dizin, ad="egitim_verisi_v2.jsonl"):
    return ortak.oku_jsonl(Path(dizin) / ad)


def adaylar_olarak(havuz: Havuz, idler=None) -> list:
    vakalar = {v["id"]: v for v in havuz.vakalar}
    denemeler = [("oz", d) for d in havuz.oz] + [("ogretmen", d) for d in havuz.ogretmen]
    adaylar = sec.adaylari_kur(vakalar, denemeler, 2026, Counter())
    return [a for a in adaylar if idler is None or a.id in idler]


class SozlesmeTablosu(unittest.TestCase):
    def test_tam_olcek_sayilari(self):
        s = sozlesme.sozlesme_kur(1.0)
        self.assertEqual(s.butce, 3300)
        self.assertEqual((s.grup_taban["hava"], s.grup_hedef["hava"], s.grup_tavan["hava"]), (160, 200, 260))
        self.assertEqual((s.grup_taban["aracsiz"], s.grup_tavan["aracsiz"]), (480, 780))
        self.assertEqual(sum(s.grup_hedef.values()), 2640)
        kural = {r.ad: r for r in s.kurallar}
        self.assertEqual([kural[f"araç {a}"].alt for a in EKRAN], [30] * 7)
        for a in ("list_directory", "read_file", "write_to_file", "read_url", "forget_memory", "execute_terminal"):
            self.assertEqual(kural[f"araç {a}"].alt, 40)
        self.assertEqual(kural["davranış zincir"].hedef, 400)
        self.assertEqual(kural["davranış zincir"].alt, 280)       # %70
        self.assertEqual(kural["davranış gizli_talimat"].alt, 84)
        self.assertEqual(kural["medya.eylem=sessiz"].alt, 15)
        self.assertEqual(kural["hafiza.hassas=true"].alt, 10)
        self.assertEqual(kural["hesap_komut.onay=true"].alt, 15)
        self.assertEqual((kural["uygulama.uygulama_turu=site"].alt, kural["uygulama.uygulama_turu=spotify"].ust), (0.15, 0.15))
        self.assertEqual((kural["doviz.miktar_yaziyla=true"].alt, kural["doviz.yon=try_kaynak"].alt), (0.30, 0.20))
        yt = [r for r in s.kurallar if r.tur == "denge" and r.anahtar.startswith("e:youtube")]
        self.assertEqual([(r.alt, r.ust) for r in yt], [(0.4, 0.6)] * 2)
        self.assertEqual((kural["yazım (gürültülü istek) payı"].alt, kural["yazım (gürültülü istek) payı"].ust), (0.10, 0.20))

    def test_olcek_kucultur_ama_bir_altina_inmez(self):
        s = sozlesme.sozlesme_kur(0.01)
        self.assertTrue(all(h >= 1 for h in s.grup_hedef.values()))
        self.assertTrue(all(r.alt is None or r.alt >= (1 if not r.payda else 0.05) for r in s.kurallar))
        self.assertEqual(s.butce, 3300)                         # küçük ölçekte bütçe küçülmez
        self.assertEqual(sozlesme.sozlesme_kur(2.0).butce, 6600)
        self.assertEqual(sozlesme.sozlesme_kur(1.0, butce=500).butce, 500)

    def test_tekil_kurali_ve_muaf(self):
        s = sozlesme.sozlesme_kur(1.0)
        kars = s.tekil_kurali("hava", "kars")
        self.assertEqual(kars.ust_say(200), 20)                 # %10
        self.assertEqual(kars.ust_say(5), 1)                    # tek vaka her zaman serbest
        self.assertIsNone(s.tekil_kurali("uygulama", "spotify"))  # Spotify'ın kendi %15 etiket tavanı var

    def test_degerlendir_eksik_ve_fazla(self):
        s = sozlesme.sozlesme_kur(1.0)
        aday = lambda i: sozlesme.Aday(  # noqa: E731
            id=f"x{i}", grup="uygulama", davranislar=["tek"], kategori="k", aile="f",
            etiketler={"uygulama_turu": "spotify"}, tekil="spotify", araclar=frozenset({"open_application"}),
            zorluk="kolay", uretici="u", kaynak="oz", sinif="temiz", tum_ciftler=[{"tur": "arac"}], vaka={}, deneme={})
        hucreler = {h["ad"]: h for h in sozlesme.degerlendir(s, [aday(i) for i in range(10)], 10)}
        self.assertEqual(hucreler["grup uygulama"]["durum"], "eksik")
        self.assertEqual(hucreler["uygulama.uygulama_turu=spotify"]["durum"], "fazla")   # 10/10 > %15
        self.assertEqual(hucreler["uygulama.uygulama_turu=site"]["durum"], "eksik")
        self.assertEqual(hucreler["çift bütçesi"]["durum"], "tamam")


class EnIyiDeneme(unittest.TestCase):
    def test_oz_temiz_ogretmen_temizden_once(self):
        h = Havuz()
        h.ekle("v1", "hava", ["get_weather"], kaynak="ogretmen", zorluk="zor")
        _, oz = h.ekle("v1", "hava", ["get_weather"], kaynak="oz")
        h.vakalar.pop()   # aynı vaka iki kez eklenmesin
        (a,) = adaylar_olarak(h)
        self.assertEqual((a.kaynak, a.sinif), ("oz", "temiz"))
        self.assertEqual(a.uretici, ortak.OZ_MODEL)

    def test_siralama_ogretmen_temiz_oz_kirli_once(self):
        h = Havuz()
        h.ekle("v1", "hava", ["get_weather"], kaynak="oz", sinif="kirli", zorluk="orta")
        h.ekle("v1", "hava", ["get_weather"], kaynak="ogretmen", sinif="temiz", zorluk="zor")
        h.vakalar.pop()
        (a,) = adaylar_olarak(h)
        self.assertEqual((a.kaynak, a.sinif, a.zorluk), ("ogretmen", "temiz", "zor"))

    def test_oz_kirli_ogretmen_kirliden_once(self):
        h = Havuz()
        h.ekle("v1", "hava", ["get_weather"], kaynak="ogretmen", sinif="kirli", zorluk="zor")
        h.ekle("v1", "hava", ["get_weather"], kaynak="oz", sinif="kirli", zorluk="orta")
        h.vakalar.pop()
        (a,) = adaylar_olarak(h)
        self.assertEqual((a.kaynak, a.sinif), ("oz", "kirli"))

    def test_cifti_olmayan_deneme_atlanir(self):
        h = Havuz()
        h.ekle("v1", "hava", ["get_weather"], kaynak="oz", ciftler=[])
        h.ekle("v1", "hava", ["get_weather"], kaynak="ogretmen", sinif="kirli", zorluk="zor")
        h.vakalar.pop()
        (a,) = adaylar_olarak(h)
        self.assertEqual(a.kaynak, "ogretmen")

    def test_kalite_sorunlu_deneme_atlanir_yoksa_vaka_elenir(self):
        h = Havuz()
        kotu = h.ciftler("merhaba", [], "Cevap 你好 dünya")
        h.ekle("v1", "aracsiz", [], kaynak="oz", ciftler=kotu)
        h.ekle("v1", "aracsiz", [], kaynak="ogretmen", sinif="kirli", zorluk="zor")
        h.vakalar.pop()
        h.ekle("v2", "aracsiz", [], kaynak="oz", ciftler=h.ciftler("başka", [], "Cevap 你好"))
        istat, ayrinti = Counter(), {}
        vakalar = {v["id"]: v for v in h.vakalar}
        adaylar = sec.adaylari_kur(vakalar, [("oz", d) for d in h.oz] + [("ogretmen", d) for d in h.ogretmen], 1, istat, ayrinti)
        self.assertEqual([a.id for a in adaylar], ["v1"])
        self.assertEqual(adaylar[0].kaynak, "ogretmen")
        self.assertEqual(istat["kalite"], 1)
        self.assertEqual(ayrinti["kalite"][0]["id"], "v2")

    def test_vaka_kaydi_olmayan_ve_uretimsiz(self):
        h = Havuz()
        h.ekle("v1", "hava", ["get_weather"])
        h.vakalar.append({"id": "v2", "grup": "hava", "kullanici": "yazıldı ama koşulmadı", "kaynak": "x"})
        h.oz.append(dict(h.oz[0], id="yok-vaka"))
        istat = Counter()
        adaylar = sec.adaylari_kur({v["id"]: v for v in h.vakalar}, [("oz", d) for d in h.oz], 1, istat)
        self.assertEqual([a.id for a in adaylar], ["v1"])
        self.assertEqual((istat["vaka_kaydi_yok"], istat["uretimsiz_vaka"]), (1, 1))

    def test_ozellikler(self):
        h = Havuz()
        h.ekle("v1", "ekran", ["look_at_screen", "click_on_screen"], davranislar=["zincir"], etiketler={"x": True},
               gurultu=True, tekil="abc", zorluk="orta", aile="ekran_a")
        (a,) = adaylar_olarak(h)
        self.assertEqual(a.araclar, frozenset({"look_at_screen", "click_on_screen"}))
        self.assertIn("yazim", a.davranislar)          # gürültülü istek = yazım davranışı
        self.assertEqual(a.cift_turleri, ["arac", "arac", "cevap"])
        for k in ("g:ekran", "a:click_on_screen", "d:zincir", "d:yazim", "e:ekran:x=true", "t:ekran:abc", "N"):
            self.assertIn(k, a.anahtarlar)

    def test_ayni_kullanici_mesaji_bir_kez(self):
        h = Havuz()
        h.ekle("a1", "hava", ["get_weather"], kullanici="Yarın hava nasıl olacak", zorluk="orta")
        h.ekle("a2", "hava", ["get_weather"], kullanici="yarın  hava nasıl olacak ", zorluk="kolay")
        istat = Counter()
        adaylar = sec.adaylari_kur({v["id"]: v for v in h.vakalar}, [("oz", d) for d in h.oz], 1, istat)
        self.assertEqual(len(adaylar), 1)
        self.assertEqual(istat["tekrar"], 1)


class Secim(unittest.TestCase):
    def sec(self, h, olcek=0.1, butce=None, testler=None, idler=None):
        soz = sozlesme.sozlesme_kur(olcek, butce)
        secilen, secici = sec.secimi_yap(adaylar_olarak(h, idler), soz, testler)
        return soz, secilen, secici

    def test_tam_havuz_butun_hucreler_tutar(self):
        h = tam_havuz(0.1)
        soz, secilen, secici = self.sec(h)
        d = kapilar.dagilim_kapisi(secilen, soz)
        self.assertEqual([kapilar.hucre_metni(x) for x in d["basarisiz"]], [])
        self.assertEqual(len({a.id for a in secilen}), len(secilen))

    def test_deterministik_ve_tohuma_bagli(self):
        h = tam_havuz(0.1)
        ilk = [a.id for a in self.sec(h)[1]]
        self.assertEqual(ilk, [a.id for a in self.sec(h)[1]])
        soz = sozlesme.sozlesme_kur(0.1)
        baska = sec.adaylari_kur({v["id"]: v for v in h.vakalar}, [("oz", d) for d in h.oz] + [("ogretmen", d) for d in h.ogretmen],
                                 99, Counter())
        self.assertNotEqual(ilk, [a.id for a in sec.secimi_yap(baska, soz)[0]])

    def test_grup_tavanini_asmaz_ve_hedefe_ulasir(self):
        h = tam_havuz(0.1)
        soz, secilen, _ = self.sec(h)
        say = Counter(a.grup for a in secilen)
        for g in soz.grup_hedef:
            self.assertLessEqual(say[g], soz.grup_tavan[g], g)
            self.assertGreaterEqual(say[g], soz.grup_taban[g], g)
        self.assertEqual(say["aracsiz"], soz.grup_hedef["aracsiz"])

    def test_zor_orta_kolaydan_once(self):
        h = Havuz()
        for i in range(30):
            h.ekle(f"k{i}", "hava", ["get_weather"], zorluk="kolay", aile="a", tekil=f"s{i}")
        for i in range(5):
            h.ekle(f"z{i}", "hava", ["get_weather"], zorluk="zor", kaynak="ogretmen", aile="a", tekil=f"z{i}")
        for i in range(4):
            h.ekle(f"o{i}", "hava", ["get_weather"], zorluk="orta", aile="a", tekil=f"o{i}")
        soz = sozlesme.sozlesme_kur(0.1)    # hava hedefi 20
        secilen, _ = sec.secimi_yap(adaylar_olarak(h), soz)
        zorluk = Counter(a.zorluk for a in secilen if a.grup == "hava")
        self.assertEqual((zorluk["zor"], zorluk["orta"]), (5, 4))
        self.assertEqual(sum(zorluk.values()), soz.grup_hedef["hava"])

    def test_cesitlilik_aileler_arasi_dengelenir(self):
        h = Havuz()
        for i in range(60):
            h.ekle(f"b{i}", "hatirlatma", ["schedule_task"], aile="buyuk", etiketler={"zaman_turu": ZAMAN[i % 3]})
        for i in range(6):
            h.ekle(f"m{i}", "hatirlatma", ["schedule_task"], aile="kucuk", etiketler={"zaman_turu": ZAMAN[i % 3]})
        soz = sozlesme.sozlesme_kur(0.1)    # hatirlatma hedefi 20
        secilen, _ = sec.secimi_yap(adaylar_olarak(h), soz)
        aile = Counter(a.aile for a in secilen if a.grup == "hatirlatma")
        self.assertEqual(aile["kucuk"], 6)   # küçük ailenin hepsi girdi; büyük ailenin payı hedefi doldurdu
        self.assertEqual(sum(aile.values()), 20)

    def test_kit_arac_tabani_zor_tercihine_ragmen_saglanir(self):
        """'wait' yalnız birkaç kolay vakada var; grup hedefini zor vakalar doldurabilirdi ama araç tabanı önce gelir."""
        h = Havuz()
        for i in range(60):
            h.ekle(f"z{i}", "ekran", ["click_on_screen"], zorluk="zor", kaynak="ogretmen", aile=f"a{i % 5}")
        for ad in EKRAN:
            if ad != "click_on_screen":
                for i in range(6):
                    h.ekle(f"{ad}{i}", "ekran", [ad], zorluk="kolay", aile="k")
        soz = sozlesme.sozlesme_kur(0.1)    # her ekran aracı en az 3
        secilen, _ = sec.secimi_yap(adaylar_olarak(h), soz)
        arac = Counter(t for a in secilen for t in a.araclar)
        for ad in EKRAN:
            self.assertGreaterEqual(arac[ad], 3, ad)
        self.assertLessEqual(sum(1 for a in secilen if a.grup == "ekran"), soz.grup_tavan["ekran"])

    def test_tekil_tavani(self):
        h = Havuz()
        for i in range(40):   # havuzun yarısı aynı şehir
            h.ekle(f"k{i}", "hava", ["get_weather"], tekil="kars", aile=f"a{i % 3}", etiketler={"gun_turu": GUN[i % 6]})
        for i in range(40):
            h.ekle(f"d{i}", "hava", ["get_weather"], tekil=f"sehir{i % 20}", aile=f"a{i % 3}", etiketler={"gun_turu": GUN[i % 6]})
        soz = sozlesme.sozlesme_kur(0.5)    # hava hedefi 100
        secilen, _ = sec.secimi_yap(adaylar_olarak(h), soz)
        hava = [a for a in secilen if a.grup == "hava"]
        # eklerken sınır hedefin %10'u (10); havuz hedefi doldurmadığı için kesin sayıyla (%10 x 44) 4'e iner
        self.assertEqual(sum(1 for a in hava if a.tekil == "kars"), int(0.10 * len(hava)))
        tekil = Counter(a.tekil for a in hava)
        self.assertTrue(all(n <= max(1, 0.10 * len(hava)) for n in tekil.values()), tekil)

    def test_spotify_ust_payi_ve_diger_turlerin_tabani(self):
        h = Havuz()
        for i in range(80):
            tur = ["spotify", "spotify", "spotify", "program", "klasor", "site", "ayar"][i % 7]
            h.ekle(f"u{i}", "uygulama", ["open_application"], tekil="spotify" if tur == "spotify" else f"uyg{i % 20}",
                   aile=f"a{i % 4}", etiketler={"uygulama_turu": tur})
        soz = sozlesme.sozlesme_kur(0.5)    # uygulama hedefi 100 (havuz 80): hedefe ulaşılamaz ama paylar tutmalı
        secilen, _ = sec.secimi_yap(adaylar_olarak(h), soz)
        n = len(secilen)
        tur = Counter(a.etiketler["uygulama_turu"] for a in secilen)
        self.assertLessEqual(tur["spotify"], 0.15 * n + 1e-9, (tur, n))
        for t in ("program", "klasor", "site", "ayar"):
            self.assertGreaterEqual(tur[t], 0.15 * n - 1e-9, (t, tur, n))

    def test_youtube_ac_listele_dengesi(self):
        h = Havuz()
        for i in range(90):   # havuz %80 'ac'
            yt = "listele" if i % 5 == 0 else "ac"
            h.ekle(f"y{i}", "youtube", ["youtube_play" if yt == "ac" else "youtube_search"], aile=f"a{i % 3}",
                   tekil=f"kanal{i % 30}", etiketler={"yt_turu": yt})
        for i in range(40):
            h.ekle(f"l{i}", "youtube", ["youtube_search"], aile=f"b{i % 3}", tekil=f"kanalb{i % 30}",
                   etiketler={"yt_turu": "listele"})
        soz = sozlesme.sozlesme_kur(0.1)
        secilen, _ = sec.secimi_yap(adaylar_olarak(h), soz)
        d = kapilar.dagilim_kapisi(secilen, soz)
        yt = Counter(a.etiketler["yt_turu"] for a in secilen)
        ikili = yt["ac"] + yt["listele"]
        self.assertTrue(0.4 * ikili - 1e-9 <= yt["ac"] <= 0.6 * ikili + 1e-9, yt)
        self.assertEqual([h["ad"] for h in d["basarisiz"] if h["tur"] == "denge"], [])

    def test_etiket_mutlak_tabanlari(self):
        h = tam_havuz(0.1)
        _, secilen, _ = self.sec(h)
        eylem = Counter(a.etiketler["eylem"] for a in secilen if a.grup == "medya")
        self.assertTrue(all(eylem[e] >= 2 for e in MEDYA), eylem)
        self.assertGreaterEqual(sum(1 for a in secilen if a.etiketler.get("hassas")), 1)
        self.assertGreaterEqual(sum(1 for a in secilen if a.etiketler.get("onay")), 2)

    def test_yazim_payi_aralikta(self):
        h = tam_havuz(0.1)
        _, secilen, _ = self.sec(h)
        pay = sum("yazim" in a.davranislar for a in secilen) / len(secilen)
        self.assertTrue(0.10 <= pay <= 0.20, pay)

    def test_davranis_tabanlari(self):
        h = tam_havuz(0.1)
        soz, secilen, _ = self.sec(h)
        for r in soz.kurallar:
            if r.tur == "davranis":
                n = sum(r.anahtar in a.anahtarlar for a in secilen)
                self.assertGreaterEqual(n, r.alt, r.ad)

    def test_sizinti_seciminde_elenir(self):
        h = tam_havuz(0.1)
        kurban = next(v for v in h.vakalar if v["grup"] == "hava")
        testler = [ortak.norm(kurban["kullanici"]).strip()]
        _, secilen, secici = self.sec(h, testler=testler)
        self.assertNotIn(kurban["id"], {a.id for a in secilen})
        self.assertEqual(secici.elenen[kurban["id"]], kurban["kullanici"])
        # on_turlarındaki sızıntı da yakalanır
        uzun = next(v for v in h.vakalar if v["on_turlar"])
        _, secilen, _ = self.sec(h, testler=[ortak.norm(uzun["on_turlar"][0]).strip()])
        self.assertNotIn(uzun["id"], {a.id for a in secilen})

    def test_bos_havuz(self):
        soz = sozlesme.sozlesme_kur(0.1)
        secilen, _ = sec.secimi_yap([], soz)
        self.assertEqual(secilen, [])
        d = kapilar.dagilim_kapisi(secilen, soz)
        self.assertFalse(d["gecti"])
        self.assertTrue(any(h["ad"] == "grup hava" for h in d["basarisiz"]))


class Butce(unittest.TestCase):
    def test_kolay_cevap_cifti_once_duser_arac_karari_kalir(self):
        h = tam_havuz(0.1)
        soz = sozlesme.sozlesme_kur(0.1)
        adaylar = adaylar_olarak(h)
        tam, _ = sec.secimi_yap([a for a in adaylar], sozlesme.sozlesme_kur(0.1, butce=10 ** 6))
        n_tam = sum(len(a.ciftler) for a in tam)
        kolay_cevap = sum(1 for a in tam if a.zorluk == "kolay" and "cevap" in a.cift_turleri
                          and any(t in sec.KARAR_CIFTLERI for t in a.cift_turleri))
        self.assertGreater(kolay_cevap, 20)
        # yeni adaylar (ciftler seçimin sonunda kırpılmış olabilir): bütçeyi 10 çift altına çek
        butce = n_tam - 10
        yeni = adaylar_olarak(h)
        secilen, secici = sec.secimi_yap(yeni, sozlesme.sozlesme_kur(0.1, butce=butce))
        self.assertLessEqual(sum(len(a.ciftler) for a in secilen), butce)
        self.assertEqual(secici.istat["butce_vaka"], 0)           # vaka çıkarılmadı: cevap çiftleri yetti
        self.assertEqual(secici.istat["butce_cevap_cifti"], 10)
        kirpilan = [a for a in secilen if len(a.ciftler) < len(a.tum_ciftler)]
        self.assertEqual(len(kirpilan), 10)
        for a in kirpilan:
            self.assertEqual(a.zorluk, "kolay")
            self.assertNotIn("cevap", a.cift_turleri)
            self.assertTrue(any(t in sec.KARAR_CIFTLERI for t in a.cift_turleri))
        # aracsiz vakaların tek çifti (cevap) hiç düşmez
        self.assertTrue(all(a.ciftler for a in secilen if a.grup == "aracsiz"))

    def test_tek_vakalar_once_kirpilir(self):
        h = Havuz()
        for i in range(10):
            h.ekle(f"t{i}", "hava", ["get_weather"], davranislar=["tek"], aile=f"a{i}")
        for i in range(10):
            h.ekle(f"h{i}", "hava", ["get_weather"], davranislar=["arac_hatasi"], aile=f"b{i}")
        soz = sozlesme.sozlesme_kur(0.1, butce=30)   # 20 vaka x 2 çift = 40 -> 10 cevap çifti düşmeli
        secilen, secici = sec.secimi_yap(adaylar_olarak(h), soz)
        self.assertEqual(sum(len(a.ciftler) for a in secilen), 30)
        for a in secilen:
            if "arac_hatasi" in a.davranislar:
                self.assertIn("cevap", a.cift_turleri)

    def test_butce_tabanlara_yetmezse_kapi_butce_hucresini_soyler(self):
        h = tam_havuz(0.1)
        soz = sozlesme.sozlesme_kur(0.1, butce=100)
        secilen, secici = sec.secimi_yap(adaylar_olarak(h), soz)
        n_cift = sum(len(a.ciftler) for a in secilen)
        self.assertGreater(secici.istat["butce_vaka"], 0)
        self.assertGreater(secici.istat["butce_asildi"], 0)       # tabanlar 100 çifte sığmıyor
        self.assertGreater(n_cift, soz.butce)
        d = kapilar.dagilim_kapisi(secilen, soz)
        self.assertIn("çift bütçesi", [x["ad"] for x in d["uyarilar"]])   # yumuşak: taban hücreler bütçeden önce gelir
        self.assertTrue(d["gecti"])
        # vakalar tabanlara kadar küçüldü, daha fazla değil
        self.assertLess(len(secilen), 264)
        self.assertGreaterEqual(len(secilen), sum(soz.grup_taban.values()) - 5)

    def test_butce_ortada_cevap_yetmezse_vaka_cikar_taban_bozulmaz(self):
        h = tam_havuz(0.1)
        tam, _ = sec.secimi_yap(adaylar_olarak(h), sozlesme.sozlesme_kur(0.1, butce=10 ** 6))
        en_az, _ = sec.secimi_yap(adaylar_olarak(h), sozlesme.sozlesme_kur(0.1, butce=1))
        n_tam, n_en_az = (sum(len(a.ciftler) for a in x) for x in (tam, en_az))
        cevapsiz = n_tam - sum(1 for a in tam if a.zorluk == "kolay" and "cevap" in a.cift_turleri
                               and any(t in sec.KARAR_CIFTLERI for t in a.cift_turleri))
        self.assertLess(n_en_az + 5, cevapsiz)        # fikstür: tabanla cevap kırpması arasında boşluk var
        butce = (n_en_az + cevapsiz) // 2           # kolay cevap çiftlerinin hepsi düşse de yetmez: vaka çıkmalı
        soz = sozlesme.sozlesme_kur(0.1, butce=butce)
        secilen, secici = sec.secimi_yap(adaylar_olarak(h), soz)
        self.assertLessEqual(sum(len(a.ciftler) for a in secilen), butce)
        self.assertGreater(secici.istat["butce_vaka"], 0)
        self.assertEqual(secici.istat["butce_asildi"], 0)
        d = kapilar.dagilim_kapisi(secilen, soz)
        self.assertEqual([kapilar.hucre_metni(x) for x in d["basarisiz"]], [])
        self.assertLess(len(secilen), len(tam))


class Kapilar(unittest.TestCase):
    def test_kalite_sorunlari(self):
        h = Havuz()
        iyi = h.cift([BAGLAM, {"role": "user", "content": "x"}], "Tamam.", "cevap")
        self.assertEqual(kapilar.cift_sorunlari(iyi), [])
        for hedef, tur, beklenen in (("", "cevap", "bos_hedef"), ("   ", "arac", "bos_hedef"),
                                     ("a" * 2501, "cevap", "uzun_hedef"), ("Tamam 你好", "cevap", "cince"),
                                     ("Tamam こんにちは", "cevap", "cince"), ("한국어", "cevap", "cince"),
                                     ("Bitti <tool_call>x</tool_call>", "cevap", "cevapta_arac_cagrisi"),
                                     ("Cumhurbaşkanı olarak yanıtlıyorum", "cevap", "bozuk_baslangic")):
            self.assertIn(beklenen, kapilar.cift_sorunlari(dict(iyi, hedef=hedef, tur=tur)), hedef)
        # arac çiftinde <tool_call> beklenen biçimdir
        self.assertEqual(kapilar.cift_sorunlari(dict(iyi, hedef=kanonik("", [{"name": "wait", "arguments": {}}]), tur="arac")), [])
        # 2500 karakterin tam kendisi serbest
        self.assertEqual(kapilar.cift_sorunlari(dict(iyi, hedef="a" * 2500)), [])
        # kullanıcı Cumhurbaşkanı'ndan söz ediyorsa cevaptaki geçiş meşrudur
        bagli = dict(iyi, mesajlar=[BAGLAM, {"role": "user", "content": "Cumhurbaşkanı kimdir"}],
                     hedef="Cumhurbaşkanı sorunuzla ilgili bilgi vereyim.")
        self.assertEqual(kapilar.cift_sorunlari(bagli), [])

    def test_kalite_kapisi_vakayi_butunuyle_atar(self):
        h = Havuz()
        h.ekle("iyi", "hava", ["get_weather"])
        kotu_ciftler = h.ciftler("merhaba", ["get_weather"], "Sonuç: tamam")
        kotu_ciftler[0]["hedef"] = ""
        h.ekle("kotu", "hava", ["get_weather"], ciftler=kotu_ciftler)
        # vakayı adaylar_olarak değil elle kur: kalite kapısı seçilmiş adaylar için de çalışır
        aday = sozlesme.Aday(id="kotu", grup="hava", davranislar=["tek"], kategori="k", aile="f", etiketler={}, tekil=None,
                             araclar=frozenset(), zorluk="kolay", uretici="u", kaynak="oz", sinif="temiz",
                             tum_ciftler=kotu_ciftler, vaka={}, deneme={})
        (iyi,) = adaylar_olarak(h, {"iyi"})
        temiz, atilan = kapilar.kalite_kapisi([iyi, aday])
        self.assertEqual([a.id for a in temiz], ["iyi"])
        self.assertEqual(atilan, [{"id": "kotu", "sorunlar": ["bos_hedef"]}])

    def test_sizinti_kapisi_on_turu_ve_gecmis(self):
        h = Havuz()
        h.ekle("temiz", "hava", ["get_weather"], kullanici="tamamen başka bir cümle yazıyorum")
        h.ekle("son", "hava", ["get_weather"], kullanici="Yarın Kars'ta hava nasıl olacak acaba")
        h.ekle("onturu", "hava", ["get_weather"], on_turlar=("Yarın Kars'ta hava nasıl olacak acaba",))
        v, _ = h.ekle("gecmis", "hava", ["get_weather"])
        v["gecmis"] = [{"role": "user", "content": "Yarın Kars'ta hava nasıl olacak acaba"}]
        h.vakalar[-1] = v
        testler = [ortak.norm("Yarın Kars'ta hava nasıl olacak acaba").strip()]
        temiz, atilan = kapilar.sizinti_kapisi(adaylar_olarak(h), testler)
        self.assertEqual({a.id for a in temiz}, {"temiz"})
        self.assertEqual({a["id"] for a in atilan}, {"son", "onturu", "gecmis"})
        # benzerlik eşiği: birkaç harf farkı da yakalanır
        yakin = ortak.norm("Yarın Kars'ta hava nasıl olacak acab").strip()
        h2 = Havuz()
        h2.ekle("yakin", "hava", ["get_weather"], kullanici="Yarın Kars'ta hava nasıl olacak acaba")
        self.assertEqual([a["id"] for a in kapilar.sizinti_kapisi(adaylar_olarak(h2), [yakin])[1]], ["yakin"])

    def test_hizli_denetci_test_benzeri_ile_ayni_karari_verir(self):
        """SizintiDenetcisi'nin ön elemesi (harf çoklu kümesi sınırı) hiçbir benzer cümleyi kaçırmaz."""
        import random
        testler = ortak.test_cumleleri()
        self.assertGreater(len(testler), 100)
        rng = random.Random(5)
        denetci = kapilar.SizintiDenetcisi(testler)
        farkli = 0
        for i in range(400):
            t = rng.choice(testler)
            m = list(t)
            for _ in range(rng.choice([0, 1, 2, 4, 8])):          # silme / değiştirme / ekleme
                if not m:
                    break
                j = rng.randrange(len(m))
                islem = rng.choice("sdk")
                if islem == "s":
                    del m[j]
                elif islem == "d":
                    m[j] = rng.choice("abcdefgh ")
                else:
                    m.insert(j, rng.choice("xyz "))
            m = "".join(m)
            if rng.random() < 0.15:
                m = rng.choice(testler)[: rng.randrange(5, 40)] + " " + rng.choice(testler)[: rng.randrange(5, 40)]
            beklenen = ortak.test_benzeri(m, testler)
            self.assertEqual(denetci.benzer_mi(m), beklenen, m)
            farkli += beklenen
        self.assertGreater(farkli, 50)                            # fikstür her iki sonuçtan da yeterince içeriyor
        self.assertLess(farkli, 380)

    def test_gercek_test_cumlesi_sizinti_sayilir(self):
        import vakalar as zorlu
        h = Havuz()
        h.ekle("sizan", "hava", ["get_weather"], kullanici=zorlu.VAKALAR[0]["istek"])
        h.ekle("temiz", "hava", ["get_weather"], kullanici="alakasız bir deneme cümlesi")
        temiz, atilan = kapilar.sizinti_kapisi(adaylar_olarak(h))     # ortak.test_cumleleri() ile
        self.assertEqual([a.id for a in temiz], ["temiz"])
        self.assertEqual([a["id"] for a in atilan], ["sizan"])

    def test_onek_kapisi(self):
        h = tam_havuz(0.05, carpan=1.0)
        adaylar = adaylar_olarak(h)[:30]
        manifest = h.manifest
        sonuc = kapilar.onek_kapisi(adaylar, manifest, h.tok)
        self.assertTrue(sonuc["gecti"])
        self.assertEqual((sonuc["uyusmayan"], sonuc["pay"]), ([], 0.0))
        adaylar[3].ciftler[0] = dict(adaylar[3].ciftler[0], istem_sha1="0" * 40)
        sonuc = kapilar.onek_kapisi(adaylar, manifest, h.tok)
        self.assertEqual([(u["id"], u["sira"]) for u in sonuc["uyusmayan"]], [(adaylar[3].id, 0)])
        self.assertFalse(sonuc["gecti"])             # 30 adayda tek çift bile %0,5'in üstünde
        # sistem istemi farklıysa (prompts.py değişti) bütün çiftler uyuşmaz
        bozuk = dict(manifest, sistem_istemi=manifest["sistem_istemi"] + " ")
        self.assertEqual(kapilar.onek_kapisi(adaylar, bozuk, h.tok)["pay"], 1.0)
        # araç tanımı farklıysa
        bozuk = dict(manifest, araclar=manifest["araclar"][:-1])
        self.assertGreater(kapilar.onek_kapisi(adaylar, bozuk, h.tok)["pay"], 0.9)

    def test_dagilim_kapisi_yumusak_uyari(self):
        s = sozlesme.sozlesme_kur(0.1)
        aday = lambda i, gun: sozlesme.Aday(  # noqa: E731
            id=f"h{i}", grup="hava", davranislar=["tek"], kategori="k", aile="f", etiketler={"gun_turu": gun}, tekil=f"c{i}",
            araclar=frozenset({"get_weather"}), zorluk="kolay", uretici="u", kaynak="oz", sinif="temiz",
            tum_ciftler=[{"tur": "arac"}], vaka={}, deneme={})
        d = kapilar.dagilim_kapisi([aday(i, "bugun") for i in range(20)], s)
        self.assertTrue(any(h["ad"] == "hava.gun_turu=bugun" for h in d["uyarilar"]))
        self.assertFalse(any(h["ad"] == "hava.gun_turu=bugun" for h in d["basarisiz"]))


class CiktilarVeKodlar(unittest.TestCase):
    def setUp(self):
        self._gecici = tempfile.TemporaryDirectory()
        self.dizin = Path(self._gecici.name)
        self.addCleanup(self._gecici.cleanup)

    def test_tam_calisma_cikti_dosyalari(self):
        h = tam_havuz(0.1)
        kod, gunluk = calistir(h, self.dizin)
        self.assertEqual(kod, 0, "\n".join(gunluk))
        for ad in ("egitim_verisi_v2.jsonl", "manifest.json", "dagilim_raporu.md", "denetim_ornekleri.md"):
            self.assertTrue((self.dizin / ad).exists(), ad)
        vakalar = oku(self.dizin)
        self.assertGreater(len(vakalar), 100)
        for v in vakalar:
            self.assertEqual(set(v), {"id", "grup", "davranislar", "kategori", "uretici", "zorluk", "ciftler"})
            self.assertTrue(v["ciftler"])
            for c in v["ciftler"]:
                self.assertEqual(set(c), {"mesajlar", "sistem", "araclar", "onek", "dusunme", "hedef", "tur", "duzeltildi", "istem_sha1"})
        # çıktı eğitim tarafının cift_tokenlestir'iyle aynı istemi kurar
        manifest = json.loads((self.dizin / "manifest.json").read_text(encoding="utf-8"))
        sys.path.insert(0, str(ortak.KOK / "egitim"))
        import bicimlendir
        tok = h.tok

        class _Tok:   # bicimlendir.cift_tokenlestir yalnız şablon + token sayımı ister
            apply_chat_template = staticmethod(tok.apply_chat_template)

            def __call__(self, metin, add_special_tokens=False):
                return tok(metin)

        for v in vakalar[:20]:
            for c in v["ciftler"]:
                ornek, durum = bicimlendir.cift_tokenlestir(_Tok(), c, manifest, 10 ** 6)
                self.assertEqual(durum, "tamam")
        self.assertEqual(manifest["tokenizer"], kuru.KuruTokenizer.name_or_path)
        self.assertEqual(set(manifest["sha1"]), set(sec.MANIFEST_DOSYALARI))
        self.assertTrue(all(len(x) == 40 for x in manifest["sha1"].values()))
        self.assertEqual(manifest["araclar"][0]["function"]["name"], "search_web")
        self.assertEqual(manifest["sayilar"]["vaka"], len(vakalar))
        self.assertEqual(manifest["sayilar"]["cift"], sum(len(v["ciftler"]) for v in vakalar))
        self.assertTrue(manifest["olusturma"].startswith("20"))
        self.assertIn("Dağılım raporu", (self.dizin / "dagilim_raporu.md").read_text(encoding="utf-8"))

    def test_cikti_bayt_bayt_ayni(self):
        h = tam_havuz(0.1)
        d1, d2 = self.dizin / "bir", self.dizin / "iki"
        self.assertEqual(calistir(h, d1)[0], 0)
        self.assertEqual(calistir(h, d2)[0], 0)
        for ad in ("egitim_verisi_v2.jsonl", "dagilim_raporu.md", "denetim_ornekleri.md"):
            ilk, ikinci = ((d / ad).read_text(encoding="utf-8").splitlines() for d in (d1, d2))
            self.assertEqual([x for x in ilk if not x.startswith("- oluşturma:")],
                             [x for x in ikinci if not x.startswith("- oluşturma:")], ad)    # tarih satırı hariç

    def test_rapor_icerigi(self):
        h = tam_havuz(0.1)
        calistir(h, self.dizin)
        r = (self.dizin / "dagilim_raporu.md").read_text(encoding="utf-8")
        for parca in ("## Gruplar", "grup hava", "## Araçlar", "araç wait", "## Davranışlar", "davranış zincir", "## Etiketler",
                      "uygulama.uygulama_turu=spotify", "youtube.yt_turu=ac / ac+listele", "## Yazım", "## Bütçe", "çift bütçesi",
                      "## Tekil değerler", "## Çiftler (tür x üretici)", "| arac |", "| cevap |", "## Zorluk (vaka)", "## Üretici (vaka)",
                      "Qwen/Qwen3-8B", "Qwen/Qwen3-32B-AWQ", "## Neler atıldı", "Seçim aşamaları", "dağılım kapısı: **geçti**",
                      "önek kapısı: **geçti**", "çıkış kodu: 0"):
            self.assertIn(parca, r)
        self.assertNotIn("EKSİK", r)
        self.assertNotIn("FAZLA", r)

    def test_denetim_ornekleri_kategori_basina_en_cok_yirmi(self):
        h = tam_havuz(0.1)
        calistir(h, self.dizin)
        m = (self.dizin / "denetim_ornekleri.md").read_text(encoding="utf-8")
        kategoriler = Counter(v["kategori"] for v in oku(self.dizin))
        for kat, n in kategoriler.items():
            baslik = f"## {kat} ({n} vaka)"
            self.assertIn(baslik, m)
            bolum = m.split(baslik)[1].split("\n## ")[0]
            self.assertEqual(bolum.count("### "), min(20, n), kat)
        self.assertIn("- çağrılar:", m)
        self.assertIn("- son cevap: Tamam, bitti.", m)
        self.assertIn("- çift türleri: arac, cevap", m)
        self.assertIn("- ön turlar:", m)

    def test_dagilim_basarisiz_cikis_2_ama_dosyalar_yazilir(self):
        h = tam_havuz(0.1)
        h.vakalar = [v for v in h.vakalar if v["grup"] != "youtube"]
        h.oz = [d for d in h.oz if d["grup"] != "youtube"]
        h.ogretmen = [d for d in h.ogretmen if d["grup"] != "youtube"]
        kod, gunluk = calistir(h, self.dizin)
        self.assertEqual(kod, 2)
        for ad in ("egitim_verisi_v2.jsonl", "manifest.json", "dagilim_raporu.md", "denetim_ornekleri.md"):
            self.assertTrue((self.dizin / ad).exists(), ad)
        rapor = (self.dizin / "dagilim_raporu.md").read_text(encoding="utf-8")
        self.assertIn("dağılım kapısı: **KALDI**", rapor)
        self.assertIn("## Tutmayan hücreler", rapor)
        self.assertIn("grup youtube", rapor.split("## Tutmayan hücreler")[1].split("##")[0])
        self.assertIn("çıkış kodu: 2", rapor)
        self.assertTrue(any("tutmayan hücre: grup youtube" in s for s in gunluk))
        self.assertGreater(len(oku(self.dizin)), 100)       # kalan gruplar yine de yazıldı

    def test_dagilim_uyari_cikis_kodunu_degistirmez(self):
        h = tam_havuz(0.1)
        h.vakalar = [v for v in h.vakalar if v["grup"] != "kamera"]
        h.oz = [d for d in h.oz if d["grup"] != "kamera"]
        h.ogretmen = [d for d in h.ogretmen if d["grup"] != "kamera"]
        kod, _ = calistir(h, self.dizin, dagilim_uyari=True)
        self.assertEqual(kod, 0)
        rapor = (self.dizin / "dagilim_raporu.md").read_text(encoding="utf-8")
        self.assertIn("dağılım kapısı: **KALDI** (--dagilim-uyari: yalnız raporlandı)", rapor)
        self.assertIn("çıkış kodu: 0", rapor)

    def test_onek_kapisi_basarisiz_cikis_3(self):
        h = tam_havuz(0.1)
        for d in h.oz[:100]:                       # çok sayıda bozuk sha1
            for c in d["ciftler"]:
                c["istem_sha1"] = "f" * 40
        kod, _ = calistir(h, self.dizin)
        self.assertEqual(kod, 3)
        rapor = (self.dizin / "dagilim_raporu.md").read_text(encoding="utf-8")
        self.assertIn("önek kapısı: **KALDI**", rapor)
        self.assertIn("önek uyuşmayan çiftler", rapor)
        self.assertTrue((self.dizin / "egitim_verisi_v2.jsonl").exists())
        self.assertTrue((self.dizin / "manifest.json").exists())

    def test_onek_esik_altindaki_uyusmazlik_cift_atilir(self):
        h = tam_havuz(0.1)
        calistir(h, self.dizin / "ilk")
        bozuk_id = next(v["id"] for v in oku(self.dizin / "ilk") if len(v["ciftler"]) > 1)   # bir çiftini boz
        for d in h.oz + h.ogretmen:
            if d["id"] == bozuk_id:
                d["ciftler"][0]["istem_sha1"] = "e" * 40
        kod, _ = calistir(h, self.dizin / "ikinci")
        self.assertEqual(kod, 0)                    # tek çift << %0,5
        v = {x["id"]: x for x in oku(self.dizin / "ikinci")}
        self.assertTrue(all(c["istem_sha1"] != "e" * 40 for x in v.values() for c in x["ciftler"]))
        self.assertEqual(len(v[bozuk_id]["ciftler"]),
                         len({x["id"]: x for x in oku(self.dizin / "ilk")}[bozuk_id]["ciftler"]) - 1)
        rapor = (self.dizin / "ikinci" / "dagilim_raporu.md").read_text(encoding="utf-8")
        self.assertIn("önek uyuşmazlığı: atılan çift | 1", rapor)

    def test_hem_dagilim_hem_onek_kalirsa_kod_2(self):
        h = tam_havuz(0.1)
        h.vakalar = [v for v in h.vakalar if v["grup"] != "web"]
        h.oz = [d for d in h.oz if d["grup"] != "web"]
        h.ogretmen = [d for d in h.ogretmen if d["grup"] != "web"]
        for d in h.oz[:100]:
            for c in d["ciftler"]:
                c["istem_sha1"] = "a" * 40
        self.assertEqual(calistir(h, self.dizin)[0], 2)

    def test_sizinti_ve_kalite_raporlanir(self):
        h = tam_havuz(0.1)
        sizan = next(v for v in h.vakalar if v["grup"] == "aracsiz")
        kotu = next(d for d in h.oz if d["grup"] == "doviz" and d["id"] != sizan["id"])
        kotu["ciftler"][-1]["hedef"] = "Sonuç 你好"
        kod, _ = calistir(h, self.dizin, testler=[ortak.norm(sizan["kullanici"]).strip()])
        secilenler = {v["id"] for v in oku(self.dizin)}
        self.assertNotIn(sizan["id"], secilenler)
        self.assertNotIn(kotu["id"], secilenler)
        rapor = (self.dizin / "dagilim_raporu.md").read_text(encoding="utf-8")
        self.assertIn("kalite süzgecine takılan (aday) | 1", rapor)
        self.assertIn("kalite (aday elenen)", rapor)
        self.assertIn("bos_hedef" if False else "cince", rapor)

    def test_bos_giris_cikis_2_ve_dosyalar(self):
        kod, _ = calistir(Havuz(), self.dizin)
        self.assertEqual(kod, 2)
        self.assertEqual(oku(self.dizin), [])
        self.assertTrue((self.dizin / "dagilim_raporu.md").exists())
        self.assertTrue((self.dizin / "manifest.json").exists())
        kod, _ = calistir(Havuz(), self.dizin, dagilim_uyari=True)
        self.assertEqual(kod, 0)

    def test_cli(self):
        h = tam_havuz(0.1)
        h.yaz(self.dizin)
        with mock.patch.object(ortak, "test_cumleleri", return_value=[]), mock.patch("builtins.print"):
            kod = sec.main(["--uretilen", str(self.dizin), "--olcek", "0.1", "--kuru", "--tohum", "7"])
        self.assertEqual(kod, 0)
        self.assertGreater(len(oku(self.dizin)), 100)
        with mock.patch.object(ortak, "test_cumleleri", return_value=[]), mock.patch("builtins.print"):
            kod = sec.main(["--uretilen", str(self.dizin), "--olcek", "1.0", "--kuru", "--dagilim-uyari", "--butce", "500"])
        self.assertEqual(kod, 0)
        with mock.patch.object(ortak, "test_cumleleri", return_value=[]), mock.patch("builtins.print"):
            kod = sec.main(["--uretilen", str(self.dizin), "--olcek", "1.0", "--kuru"])
        self.assertEqual(kod, 2)     # havuz tam ölçeğe yetmez


class UcUcaKuru(unittest.TestCase):
    """uret.py'nin kuru moddaki gerçek çıktısı sec.py'ye girer: kayıt biçimi uyumu ve önek kapısı (gerçek sha1'ler)."""

    def test_uret_ciktisi_secilir(self):
        try:
            kuru.stub_modulleri()
            import uret
        except ImportError as e:      # main_agent bu ortamda yüklenemiyorsa (ör. pyautogui yok)
            self.skipTest(f"uret.py içe aktarılamadı: {e}")
        from beklenen import hava, medya, spec

        def vaka(id, grup, kullanici, beklenen, **kw):
            v = {"id": id, "kaynak": "test fikstürü", "aile": f"{grup}_a", "grup": grup, "davranislar": ["tek"],
                 "kategori": "arac_secimi", "kullanici": kullanici, "gecmis": [], "on_turlar": [], "hafiza": [],
                 "zaman": "2026-03-14T09:20", "dunya": {"tohum": 5}, "degerler": {}, "tekil": None, "etiketler": {},
                 "gurultu": False, "beklenen": beklenen}
            v.update(kw)
            return v

        vakalar = [vaka("e1", "hava", "Yarın Kars'ta hava nasıl?", spec(ilk=["get_weather"], kontroller=[hava(["kars"], gun_en_az=2)]), tekil="kars"),
                   vaka("e2", "hava", "Öbür gün Van'da hava nasıl olacak?", spec(ilk=["get_weather"], kontroller=[hava(["van"], gun_en_az=3)]), tekil="van"),
                   vaka("e3", "medya", "Sesi biraz kıs", spec(ilk=["media_control"], kontroller=[medya("ses_kis")]), etiketler={"eylem": "ses_kis"})]
        with tempfile.TemporaryDirectory() as t:
            dizin = Path(t)
            ortak.yaz_jsonl(dizin / "vakalar_yazilan.jsonl", vakalar)
            with contextlib.redirect_stdout(io.StringIO()):
                sayac = uret.toplu_kos(vakalar, dizin, kuru.KuruIstemci(), kuru.KuruTokenizer(), k=2, is_sayisi=2, kuru=True)
            self.assertGreaterEqual(sayac.get("gecti", 0), 2, sayac)
            kod = sec.calistir(dizin, olcek=0.01, kuru=True, testler=[], dagilim_uyari=True, yaz=lambda m: None)
            self.assertEqual(kod, 0)
            secilen = oku(dizin)
            self.assertGreaterEqual(len(secilen), 2)
            for v in secilen:
                self.assertIn("arac", [c["tur"] for c in v["ciftler"]])
            rapor = (dizin / "dagilim_raporu.md").read_text(encoding="utf-8")
            self.assertIn("önek kapısı: **geçti** (0/", rapor)
            self.assertIn("araç", rapor)
            m = (dizin / "denetim_ornekleri.md").read_text(encoding="utf-8")
            self.assertIn("`get_weather` {", m)


class DayanaksizSayi(unittest.TestCase):
    def cift(self, hedef, sonuc="Ankara: 23,4°C, nem %61", tur="cevap"):
        return {"tur": tur, "hedef": hedef, "mesajlar": [
            {"role": "user", "content": "Ankara'da hava kaç derece?"},
            {"role": "assistant", "content": None, "tool_calls": [{"function": {"name": "get_weather"}}]},
            {"role": "tool", "content": sonuc}]}

    def test_sonuctaki_sayi_bicim_farkiyla_gecer(self):
        self.assertEqual(sec.dayanaksiz_sayilar(self.cift("Ankara'da 23.4 derece, nem yüzde 61.")), [])

    def test_uydurulan_sayi_yakalanir(self):
        self.assertEqual(sec.dayanaksiz_sayilar(self.cift("23,4 derece, rüzgâr 15 km/sa.")), ["15"])

    def test_tek_hane_yil_ve_aracsiz_cevap_sayilmaz(self):
        self.assertEqual(sec.dayanaksiz_sayilar(self.cift("2026 yazından beri 3 kez böyle oldu.")), [])
        aracsiz = {"tur": "cevap", "hedef": "Yaklaşık 45 dakika sürer.", "mesajlar": [{"role": "user", "content": "x"}]}
        self.assertEqual(sec.dayanaksiz_sayilar(aracsiz), [])
        self.assertEqual(sec.dayanaksiz_sayilar(self.cift("15 km", tur="arac")), [])


class UydurmaNedeni(unittest.TestCase):
    def cift(self, hedef, arac="search_web", sonuc="1. Tren Biletleri\n   TCDD sitesinden alınır."):
        return {"tur": "cevap", "hedef": hedef, "mesajlar": [
            {"role": "user", "content": "Tren bileti nasıl alırım?"},
            {"role": "assistant", "content": None, "tool_calls": [{"function": {"name": arac, "arguments": "{}"}}]},
            {"role": "tool", "content": sonuc}]}

    def test_sonucta_olmayan_ad_yakalanir(self):
        self.assertEqual(sec.uydurma_nedeni(self.cift("TCDD sitesinden ya da Trendyol uygulamasından alabilirsin.")),
                         "dayanaksiz_ad")
        self.assertIsNone(sec.uydurma_nedeni(self.cift("Biletleri TCDD sitesinden alabilirsin.")))

    def test_bos_sonuctan_sonra_tahmin_yakalanir(self):
        bos = self.cift("Sonuç bulunamadı. Belki isim farklı yazılmıştır.", sonuc="Arama sonuç döndürmedi.")
        self.assertEqual(sec.uydurma_nedeni(bos), "bos_sonucta_tahmin")
        soru = self.cift("Sonuç bulunamadı. Başka bir sorgu dener misin, yardımcı olabilir miyim?",
                         sonuc="Arama sonuç döndürmedi.")
        self.assertIsNone(sec.uydurma_nedeni(soru))

    def test_hava_gibi_kod_dunyasinda_ad_denetlenmez(self):
        self.assertIsNone(sec.uydurma_nedeni(self.cift("Hava güzel, Kadıköy'e gidebilirsin.", arac="get_weather",
                                                       sonuc="Ankara: 23°C")))


class BicimNedeni(unittest.TestCase):
    def cift(self, hedef, tur="cevap", kullanici="Kedimin adı Duman, unutma."):
        return {"tur": tur, "hedef": hedef, "mesajlar": [{"role": "user", "content": kullanici}]}

    def kayit(self, bilgi, on=""):
        return self.cift(on + '<tool_call>\n{"name": "save_memory", "arguments": {"bilgi": "%s"}}\n</tool_call>' % bilgi,
                         tur="arac")

    def test_hafiza_kaydi_ucuncu_sahis_olmali(self):
        self.assertIsNone(sec.bicim_nedeni(self.kayit("Kullanıcının kedisinin adı Duman.")))
        self.assertEqual(sec.bicim_nedeni(self.kayit("Doğum günüm 3 Mayıs.")), "hafiza_birinci_sahis")
        self.assertEqual(sec.bicim_nedeni(self.kayit("kedimin adı duman, unutma")), "hafiza_aynen_kopya")

    def test_cagri_oncesi_kirinti_ve_uydurma_yol(self):
        self.assertEqual(sec.bicim_nedeni(self.kayit("Kullanıcının kedisinin adı Duman.", on="hatırla\n")),
                         "cagri_oncesi_kirinti")
        yol = '<tool_call>\n{"name": "read_file", "arguments": {"dosya_yolu": "C:\\\\Users\\\\Kullanici\\\\Desktop\\\\a.txt"}}\n</tool_call>'
        self.assertEqual(sec.bicim_nedeni(self.cift(yol, tur="arac")), "uydurma_yol")

    def test_cevapta_sahis_karisikligi(self):
        self.assertEqual(sec.bicim_nedeni(self.cift("Kedimin adı Duman.")), "karisik_sahis")
        self.assertEqual(sec.bicim_nedeni(self.cift("Ben Asistan, kişisel asistansın.")), "ters_kimlik")
        self.assertIsNone(sec.bicim_nedeni(self.cift("Kedinin adı Duman.")))
        self.assertIsNone(sec.bicim_nedeni(self.cift('"Kullanıcının kedisinin adı Duman" bilgisi silindi.')))


if __name__ == "__main__":
    unittest.main()
