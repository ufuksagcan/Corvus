"""tohumlar_arac2.py: uygulama, youtube, dosya ve web tohum aileleri (17 aile, 1.000 aday tohum).

Sınanan: kayıt ve etiketler (sözleşme payları), her tohumun kurulumu (beklenen şema denetimi, kuru şablonun kendi
`dogrula`sından geçmesi, yazar isteminde AYNEN değerler, yazar isteminde şablon cümlesi olmaması), dünya içeriğinin
yalnız yapısal alanlar taşıması, `dogrula`nın istek TÜRÜNÜ koruması (aç / listele, program / klasör / site / ayar,
YouTube / Spotify, oku / yaz / say), `beklenen` kontrollerinin geçen ve geçmeyen çağrı dizileriyle ayrışması, havuzların
zorlu testin varlıklarını içermemesi ve kuru kahinin (gerçek LeadAgent + dünya araçları) her tohumu geçmesi.

Buradaki cümleler, adlar ve değerler tamamen sentetik test fikstürüdür; eğitim verisine girmez (eğitim cümlelerini
yazar model yazar).

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_tohumlar_arac2*.py' -v
"""
import json
import random
import re
import sys
import unittest
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ortak  # noqa: E402
import kuru  # noqa: E402

kuru.stub_modulleri()   # main_agent -> llm_manager torch/transformers ister
import sozlesme  # noqa: E402
import tohum_cerceve as TC  # noqa: E402
import tohumlar_arac as TA  # noqa: E402
import tohumlar_arac2 as T  # noqa: E402
import uret  # noqa: E402
import vaka as V  # noqa: E402
from sahte_araclar import norm  # noqa: E402

AN = datetime(2026, 3, 14, 14, 0)

# ad -> (grup, kategori, adet, davranışlar)
BEKLENEN_AILELER = {
    "uyg_program": ("uygulama", "arac_secimi", 60, ["tek"]),
    "uyg_klasor": ("uygulama", "arac_secimi", 55, ["tek"]),
    "uyg_site": ("uygulama", "arac_secimi", 55, ["tek"]),
    "uyg_ayar": ("uygulama", "arac_secimi", 55, ["tek"]),
    "uyg_spotify": ("uygulama", "arac_secimi", 35, ["tek"]),
    "yt_kanal_son": ("youtube", "arguman", 60, ["tek"]),
    "yt_sorgu_ac": ("youtube", "arguman", 60, ["tek"]),
    "yt_listele": ("youtube", "arguman", 70, ["tek"]),
    "yt_kanal_listele": ("youtube", "arguman", 50, ["tek"]),
    "yt_spotify_karsit": ("youtube", "arac_secimi", 60, ["tek"]),
    "dosya_listele": ("dosya", "arac_secimi", 70, ["tek"]),
    "dosya_oku": ("dosya", "arac_secimi", 70, ["tek"]),
    "dosya_yaz": ("dosya", "arguman", 70, ["tek"]),
    "dosya_say": ("dosya", "arac_secimi", 40, ["tek"]),
    "dosya_yok": ("dosya", "arac_hatasi", 20, ["arac_hatasi"]),
    "web_read_url": ("web", "arac_secimi", 60, ["tek"]),
    "web_arama_guncel": ("web", "arac_secimi", 30, ["tek"]),
}
UYGULAMA_TURU = {"uyg_program": "program", "uyg_klasor": "klasor", "uyg_site": "site", "uyg_ayar": "ayar",
                 "uyg_spotify": "spotify"}
YT_TURU = {"yt_kanal_son": "ac", "yt_sorgu_ac": "ac", "yt_listele": "listele", "yt_kanal_listele": "listele",
           "yt_spotify_karsit": "spotify_karsit"}
# dunya.icerik: ailenin tanımladığı araç anahtarları
ICERIK_ARACLARI = {"yt_kanal_son": {"youtube_play"}, "yt_sorgu_ac": {"youtube_play"}, "yt_listele": {"youtube_search"},
                   "yt_kanal_listele": {"youtube_search"}, "dosya_oku": {"read_file"}, "web_read_url": {"read_url"},
                   "web_arama_guncel": {"search_web"}}
ICERIK_ALANLARI = {"anahtar_bilgiler", "yonerge", "tam", "adet"}   # dunya.py'nin tanıdığı yapısal alanlar


class SahteDunya:
    """EgitimDunyasi'nin tohumların kullandığı kadarı: klasor ve durum."""

    def __init__(self, klasorler=None, durum=None):
        self.klasorler, self.durum = dict(klasorler or {}), dict(durum or {})

    def klasor(self, ad, klasorler=True):
        return list(self.klasorler.get(ad, []))


def dogrula(ad, cumle, yuva):
    return bool(T.AILELER[ad].dogrula(cumle, yuva))


def kontrol(ad, yuva, cagrilar, cevap, dunya=None):
    """Ailenin beklenenini yuvadan kurar ve bir çağrı dizisi + cevapla denetler: (geçti, nedenler)."""
    beklenen = T.AILELER[ad].beklenen(yuva, AN, dunya)
    return V.kontrol_et(beklenen, cagrilar, cevap, AN, dunya)


# ---------------------------------------------------------------- yuva fikstürleri (alan adları ailelerin yuvasıdır)
def y_program(ad):
    for anahtar, adlar, sart in T._PROGRAMLAR:
        if ad in adlar:
            return {"program": ad, "adlar": list(adlar), "anahtar": list(anahtar), "sart": sart, "aynen": [ad]}
    raise KeyError(ad)


def y_klasor(ad):
    return {"klasor": ad, "anahtar": list(T._KLASOR_ANAHTAR[ad]), "aynen": [ad], "yol": False}


def y_klasor_yol(yol="D:\\Yedekler"):
    return {"klasor": yol, "anahtar": [yol, T._sade(yol.rsplit("\\", 1)[-1])], "aynen": [yol], "yol": True,
            "dosyalar": ["yedek_a.zip", "yedek_b.zip", "notlar_c.txt"]}


def y_site(ad, yuzey=None):
    for a, alan, koker in T._SITELER:
        if a == ad:
            yuzey = yuzey or a
            return {"site": a, "alan": alan, "kok": koker[0], "yuzey": yuzey,
                    "anahtar": [alan] + [k for k in koker if k != alan], "aynen": [yuzey]}
    raise KeyError(ad)


def y_ayar(anahtar, sayfa_adi=None):
    kabul, adlar, desen = T._AYAR_SAYFALARI[anahtar]
    return {"sayfa": anahtar, "sayfa_adi": sayfa_adi or adlar[0], "anahtar": list(kabul), "desen": desen, "aynen": []}


def y_sanatci(sanatci, sarki=None, varyant=None):
    sorgu = f"{sanatci} {sarki}" if sarki else sanatci
    y = {"sanatci": sanatci, "sarki": sarki, "sorgu": sorgu, "kokler": T._kokler(sorgu),
         "aynen": [sanatci] + ([sarki] if sarki else [])}
    if varyant:
        y["varyant"] = varyant
    return y


def y_kanal(ad, adet=None, yuzey=None):
    anahtar = dict(T._KANALLAR)[ad]
    y = {"kanal": ad, "anahtar": anahtar, "aynen": [ad]}
    if adet:
        y.update(adet=adet, adet_yuzey=yuzey or str(adet), aynen=[ad, yuzey or str(adet)])
    return y


def y_konu(sorgu, adet=None, yuzey=None):
    y = {"sorgu": sorgu, "kokler": T._kokler(sorgu), "aynen": [sorgu]}
    if adet:
        y.update(adet=adet, adet_yuzey=yuzey or str(adet), aynen=[sorgu, yuzey or str(adet)])
    return y


def y_oku(dosya="randevu_notlari.txt", klasor="Masaüstü", bilgiler=("Dr. Gizem Kaya", "14 Mart")):
    return {"tur": "randevu", "dosya": dosya, "klasor": klasor, "anahtar": list(T._KLASOR_ANAHTAR[klasor]),
            "konu": "bir randevu notu", "yol": f"{klasor}/{dosya}", "bilgiler": list(bilgiler),
            "cevap": ["Dr. Gizem Kaya", "Gizem Kaya", "Kaya", "14 Mart"], "aynen": [dosya, klasor]}


def y_yaz(dosya="market_notu.txt", klasor="Belgeler", kelimeler=("yoğurt", "limon", "salça")):
    return {"tur": "market", "dosya": dosya, "klasor": klasor, "anahtar": list(T._KLASOR_ANAHTAR[klasor]),
            "kelimeler": list(kelimeler), "kokler": [k for w in kelimeler for k in T._kokler(w)],
            "aynen": [dosya, klasor] + list(kelimeler), "oncekiler": ["eski_a.docx", "eski_b.pdf", "eski_c.xlsx"]}


def y_say(tur="PDF", klasor="Belgeler", uzantilar=(".pdf",), dosyalar=None):
    dosyalar = dosyalar or ["a_raporu.pdf", "b_plani.PDF", "c_notu.docx", "d_listesi.xlsx", "e_formu.pdf", "f.txt"]
    return {"tur": tur, "klasor": klasor, "anahtar": list(T._KLASOR_ANAHTAR[klasor]), "uzantilar": list(uzantilar),
            "dosyalar": dosyalar, "aynen": [klasor, tur]}


def y_url(url="https://lezzetdefteri.net/tarifler/menemen", bilgiler=("25 dakika", "4 kişilik")):
    return {"tur": "tarif", "url": url, "konu": "bir tarif", "bilgiler": list(bilgiler),
            "cevap": ["25 dakika", "4 kişilik"], "aynen": [url]}


def y_guncel(konu="benzin", bilgi="41,25 TL", sayi=("41,25",)):
    desen, tanim, _, yerler, sayilar = T._GUNCEL[konu]
    return {"konu": konu, "desen": desen, "tanim": tanim, "bilgi": bilgi, "sayi": list(sayi), "yerler": list(yerler),
            "sayilar": list(sayilar), "aynen": list(yerler)}


# ================================================================ kayıt, etiket ve sözleşme payları
class TestKayit(unittest.TestCase):
    def test_on_yedi_aile_kayitli(self):
        self.assertEqual(sorted(T.AILELER), sorted(BEKLENEN_AILELER))
        self.assertEqual(len(T.AILELER), 17)
        for ad, (grup, kategori, adet, davranislar) in BEKLENEN_AILELER.items():
            with self.subTest(aile=ad):
                a = T.AILELER[ad]
                self.assertEqual((a.ad, a.grup, a.kategori, a.adet, a.davranislar), (ad, grup, kategori, adet, davranislar))
                self.assertIs(TC.AILELER[ad], a)       # çerçeveye de kayıtlı
                self.assertIs(TA.AILELER[ad], a)       # _aile bunu da yapar

    def test_toplam_ve_grup_adetleri(self):
        grup = Counter()
        for a in T.AILELER.values():
            grup[a.grup] += a.adet
        self.assertEqual(dict(grup), {"uygulama": 260, "youtube": 300, "dosya": 270, "web": 90})
        self.assertEqual(sum(a.adet for a in T.AILELER.values()), 920)

    def test_her_ailede_zorunlu_alanlar(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for alan in ("yuva", "beklenen", "yonerge", "dogrula", "sablonlar"):
                    self.assertTrue(callable(getattr(a, alan)), alan)
                self.assertIn(a.grup, ortak.GRUPLAR)
                self.assertGreaterEqual(a.cumle_sayisi, 3)

    def test_uygulama_ve_youtube_etiketleri(self):
        for ad, tur in UYGULAMA_TURU.items():
            self.assertEqual(T.AILELER[ad].etiketler, {"uygulama_turu": tur}, ad)
        for ad, tur in YT_TURU.items():
            self.assertEqual(T.AILELER[ad].etiketler, {"yt_turu": tur}, ad)
        for ad in set(T.AILELER) - set(UYGULAMA_TURU) - set(YT_TURU):
            self.assertEqual(T.AILELER[ad].etiketler, {}, ad)

    def test_sozlesme_uygulama_turu_paylari(self):
        """Adaylar sözleşmenin pay kurallarını (program/klasör/site/ayar >= %15, Spotify <= %15) kendi içinde karşılar."""
        adet = Counter()
        for ad, tur in UYGULAMA_TURU.items():
            adet[tur] += T.AILELER[ad].adet
        toplam = sum(adet.values())
        kurallar = [k for k in sozlesme.GRUP_PAYI if k[0] == "uygulama" and k[1] == "uygulama_turu"]
        self.assertEqual({k[2] for k in kurallar}, set(adet))   # sözleşmedeki her tür ailelerde var
        for _, _, tur, alt, ust in kurallar:
            pay = adet[tur] / toplam
            if alt is not None:
                self.assertGreaterEqual(pay, alt, tur)
            if ust is not None:
                self.assertLessEqual(pay, ust, tur)

    def test_sozlesme_yt_turu_ac_listele_dengesi(self):
        sayac = Counter()
        for ad, tur in YT_TURU.items():
            sayac[tur] += T.AILELER[ad].adet
        (_, etiket, degerler, alt, ust), = [k for k in sozlesme.IKILI_DENGE if k[0] == "youtube"]
        self.assertEqual(etiket, "yt_turu")
        pay = sayac[degerler[0]] / sum(sayac[d] for d in degerler)
        self.assertTrue(alt <= pay <= ust, pay)
        self.assertEqual((sayac["ac"], sayac["listele"]), (120, 120))
        self.assertEqual(sayac["spotify_karsit"], 60)

    def test_etiket_ve_tekil_sozlesme_anahtarlarina_donusur(self):
        v = TC.tohum_kur(T.AILELER["uyg_site"], 0)
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["open_application"], v["etiketler"], v["tekil"])
        self.assertIn("e:uygulama:uygulama_turu=site", k)
        self.assertIn(f"t:uygulama:{v['tekil']}", k)
        v = TC.tohum_kur(T.AILELER["uyg_spotify"], 0)
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["open_application"], v["etiketler"], v["tekil"])
        self.assertIn("e:uygulama:uygulama_turu=spotify", k)
        self.assertIn(("uygulama", "spotify"), sozlesme.TEKIL_MUAF)   # Spotify'ın tekili tavandan muaf, kendi payı var
        self.assertEqual(v["tekil"], "spotify")


# ================================================================ tohum kurulumu (1.000 tohumun tamamı)
class TestTohumKurma(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [TC.tohum_kur(a, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    def test_her_tohum_kurulur_ve_beklenen_gecerli(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                self.assertEqual(len(liste), T.AILELER[ad].adet)
                for v in liste:
                    self.assertEqual(V.dogrula_beklenen(v["beklenen"]), [], v["id"])
                    self.assertEqual((v["aile"], v["grup"], v["kategori"]), (ad, BEKLENEN_AILELER[ad][0],
                                                                              BEKLENEN_AILELER[ad][1]))
                    self.assertEqual(v["davranislar"], BEKLENEN_AILELER[ad][3])
                    self.assertIsNone(v["kullanici"])   # kullanıcı cümlesini yazar yazar
                    self.assertIn(v["id"], {f"t-{ad}-{i:04d}" for i in range(len(liste))})

    def test_kuru_sablon_kendi_dogrulasindan_gecer(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                kotu = [(v["yedek_cumle"]) for v in liste if not T.AILELER[ad].dogrula(v["yedek_cumle"], v["degerler"])]
                self.assertEqual(kotu, [])
                for v in liste:
                    self.assertTrue(3 <= len(v["yedek_cumle"]) <= 220)

    def test_kuru_sablon_zorlu_testi_cok_andirmaz(self):
        """Yedek cümleler yalnız kuru mod içindir; yine de zorlu testin cümlelerine benzeyenler azınlıkta kalmalı."""
        testler = ortak.test_cumleleri()
        benzer = Counter()
        toplam = 0
        for ad, liste in self.vakalar.items():
            for v in liste:
                toplam += 1
                benzer[ad] += ortak.test_benzeri(v["yedek_cumle"], testler)
        self.assertLessEqual(sum(benzer.values()) / toplam, 0.05, dict(benzer))

    def test_tohum_kurma_deterministik(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for i in (0, a.adet // 2, a.adet - 1):
                    bir = json.dumps(TC.tohum_kur(a, i), sort_keys=True, ensure_ascii=False, default=str)
                    iki = json.dumps(TC.tohum_kur(a, i), sort_keys=True, ensure_ascii=False, default=str)
                    self.assertEqual(bir, iki)

    def test_yazar_istemi_aynen_degerleri_ve_cerceveyi_tasir(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    istem = v["yazar_istemi"]
                    for deger in v["degerler"]["aynen"]:
                        self.assertIn(f'"{deger}"', istem, v["id"])
                    self.assertIn("JSON dizi", istem)
                    self.assertNotIn("{", istem.replace('["...", "...", ...]', ""), v["id"])   # biçimlenmemiş yer tutucu yok

    def test_yazar_istemine_sablon_cumlesi_sizmaz(self):
        """Yazar kodla kurulmuş cümleyi görmez (kopyalamasın, tek kalıba düşmesin)."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    self.assertNotIn(v["yedek_cumle"], v["yazar_istemi"], v["id"])

    def test_yazar_istemi_ayni_degerle_degisir(self):
        """Yönerge yuvaya bağlıdır: aynı ailenin farklı tohumları tek bir yönerge metnine çökmez."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                self.assertGreater(len({v["yazar_istemi"] for v in liste}), min(10, len(liste) // 3))

    def test_tekil_ve_etiketler(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    self.assertEqual(v["etiketler"], T.AILELER[ad].etiketler)
                    if ad.startswith(("dosya_", "web_")):
                        self.assertIsNone(v["tekil"])
                    else:
                        self.assertTrue(isinstance(v["tekil"], str) and v["tekil"], v["id"])
                        self.assertEqual(v["tekil"], v["tekil"].lower())

    def test_tekil_degerler_cesitli_ve_tavan_altinda(self):
        """Tek bir uygulama, kanal ya da konu grubun %10'unu geçmesin (Spotify muaf); aileler yeterince çeşitli olsun."""
        for grup in ("uygulama", "youtube"):
            sayac = Counter()
            toplam = 0
            for ad, liste in self.vakalar.items():
                if T.AILELER[ad].grup != grup:
                    continue
                for v in liste:
                    toplam += 1
                    if (grup, v["tekil"]) not in sozlesme.TEKIL_MUAF:
                        sayac[v["tekil"]] += 1
            ad_, en_cok = sayac.most_common(1)[0]
            self.assertLessEqual(en_cok / toplam, sozlesme.TEKIL_TAVAN_PAYI, (grup, ad_, en_cok, toplam))
        for ad in ("uyg_program", "uyg_site", "yt_kanal_son", "yt_sorgu_ac", "yt_listele"):
            self.assertGreaterEqual(len({v["tekil"] for v in self.vakalar[ad]}), 20, ad)

    def test_degerler_cesitli(self):
        """Her ailenin yuvaları birbirini tekrarlamaz: en az yarısı farklı (yazar aynı yönergeyi görmesin)."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                farkli = {json.dumps(v["degerler"], sort_keys=True, ensure_ascii=False, default=str) for v in liste}
                self.assertGreaterEqual(len(farkli), len(liste) // 2)

    def test_gurultu_orani_varsayilan(self):
        for ad, a in T.AILELER.items():
            self.assertEqual(a.gurultu_orani, 0.15, ad)


# ================================================================ dünya: içerik yalnız yapısal alan, dosyalar tutarlı
class TestDunya(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = TestTohumKurma.vakalar if hasattr(TestTohumKurma, "vakalar") else None
        if cls.vakalar is None:
            cls.vakalar = {ad: [TC.tohum_kur(a, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    def test_icerik_yalniz_beklenen_arac_anahtarlari_ve_yapisal_alanlar(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    icerik = v["dunya"].get("icerik") or {}
                    if ad == "yt_spotify_karsit":
                        self.assertLessEqual(set(icerik), {"youtube_play", "youtube_search"})
                        continue
                    self.assertEqual(set(icerik), ICERIK_ARACLARI.get(ad, set()), v["id"])
                    for arac, girdi in icerik.items():
                        yapraklar = [girdi] if arac != "read_file" and arac != "read_url" else list(girdi.values())
                        for y in yapraklar:
                            self.assertTrue(set(y) <= ICERIK_ALANLARI, (v["id"], set(y)))
                            self.assertTrue(isinstance(y.get("yonerge"), str) and len(y["yonerge"]) > 20)

    def test_yazar_icerigi_dogal_dil_olarak_kodla_yazilmaz(self):
        """İçeriğin dil kısmı yönergedir (yazara verilir); kod yalnız aynen geçecek yapısal değerleri koyar."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    for arac, girdi in (v["dunya"].get("icerik") or {}).items():
                        for y in ([girdi] if arac not in ("read_file", "read_url") else list(girdi.values())):
                            for alan in ("metin", "icerik", "tam_metin", "sonuc"):
                                self.assertNotIn(alan, y)
                            for b in y.get("anahtar_bilgiler") or []:
                                self.assertLessEqual(len(b), 40)   # kısa yapısal değer, cümle değil
                                self.assertNotRegex(b, r"[.!?]\s*$")

    def test_dosya_oku_icerigi_dosya_yoluyla_eslesir(self):
        for v in self.vakalar["dosya_oku"]:
            y = v["degerler"]
            self.assertEqual(list(v["dunya"]["icerik"]["read_file"]), [f"{y['klasor']}/{y['dosya']}"])
            leaf = v["dunya"]["icerik"]["read_file"][y["yol"]]
            self.assertEqual(leaf["anahtar_bilgiler"], y["bilgiler"])
            self.assertEqual(len(set(leaf["anahtar_bilgiler"])), 2)
            self.assertIn(y["dosya"], [a[0] for a in v["dunya"]["dosyalar"][y["klasor"]]])
            # beklenen cevap, anahtar bilgilerin her birini (ve varyantlarını) arar
            cevap = [k for k in v["beklenen"]["kontroller"] if k["tur"] == "cevap_biri"][0]
            for b in y["bilgiler"]:   # her bilginin en az bir yüzeyi (örn. 'Dr.' ünvansız ad) cevapta aranır
                self.assertTrue(any(norm(k) in norm(b) for k in cevap["kelimeler"]), (v["id"], b))

    def test_web_read_url_icerigi_adresten_bagimsiz(self):
        for v in self.vakalar["web_read_url"]:
            y = v["degerler"]
            self.assertEqual(list(v["dunya"]["icerik"]["read_url"]), ["*"])   # araç adresi biraz değiştirse de aynı sayfa
            self.assertEqual(v["dunya"]["icerik"]["read_url"]["*"]["anahtar_bilgiler"], y["bilgiler"])
            self.assertRegex(y["url"], r"^https://[a-z0-9.-]+\.[a-z]{2,}/[a-z-]+/[a-z-]+$")
            self.assertEqual(y["aynen"], [y["url"]])

    def test_web_arama_guncel_sonuclari_cevabi_icerir(self):
        for v in self.vakalar["web_arama_guncel"]:
            y = v["degerler"]
            leaf = v["dunya"]["icerik"]["search_web"]
            self.assertIs(leaf["tam"], True)
            self.assertEqual(leaf["anahtar_bilgiler"], [y["bilgi"]])
            for s in y["sayi"]:
                self.assertIn(s, y["bilgi"])
            self.assertIn(y["bilgi"], leaf["yonerge"])
            sayi = [k for k in v["beklenen"]["kontroller"] if k["tur"] == "cevap_sayi"][0]
            self.assertEqual(sayi["degerler"], y["sayi"])

    def test_youtube_icerigi_listenin_sorusunu_tasir(self):
        for ad in ("yt_kanal_son", "yt_sorgu_ac", "yt_listele", "yt_kanal_listele"):
            for v in self.vakalar[ad]:
                y = v["degerler"]
                (arac, girdi), = v["dunya"]["icerik"].items()
                self.assertEqual(arac, "youtube_play" if ad in ("yt_kanal_son", "yt_sorgu_ac") else "youtube_search")
                self.assertIn(y.get("kanal") or y["sorgu"], girdi["yonerge"])
                if "adet" in y:
                    self.assertIn(str(y["adet"]), girdi["yonerge"])

    def test_dosya_listele_ve_say_klasoru_tam_kurulur(self):
        for ad in ("dosya_listele", "dosya_say", "dosya_yaz", "dosya_yok"):
            for v in self.vakalar[ad]:
                y = v["degerler"]
                self.assertEqual(v["dunya"]["dosyalar_tam"], [y["klasor"]], v["id"])
                adlar = v["dunya"]["dosyalar"][y["klasor"]]
                self.assertEqual(len(adlar), len({norm(a) for a in adlar}), v["id"])   # tekil adlar
                self.assertTrue(all(isinstance(a, str) for a in adlar))

    def test_dosya_listele_cevap_adlari_klasorun_icinde(self):
        for v in self.vakalar["dosya_listele"]:
            y = v["degerler"]
            self.assertEqual(v["dunya"]["dosyalar"][y["klasor"]], y["dosyalar"])
            self.assertTrue(4 <= len(y["dosyalar"]) <= 8)
            cevap = [k for k in v["beklenen"]["kontroller"] if k["tur"] == "cevap_biri"][0]
            for a in y["dosyalar"]:
                self.assertIn(norm(re.sub(r"\.[^.]+$", "", a)), cevap["kelimeler"])

    def test_dosya_say_beklenen_sayi_dunyadan_yeniden_sayilir(self):
        """Beklenen sayıyı dünyanın dosya listesinden bağımsız yeniden sayarak denetler."""
        sayilar = Counter()
        for v in self.vakalar["dosya_say"]:
            y = v["degerler"]
            adlar = v["dunya"]["dosyalar"][y["klasor"]]
            beklenen = sum(a.lower().endswith(tuple(y["uzantilar"])) for a in adlar)
            self.assertGreaterEqual(beklenen, 2, v["id"])
            self.assertGreater(len(adlar), beklenen)   # başka türden dosya da var
            veya = [k for k in v["beklenen"]["kontroller"] if k["tur"] == "veya"][0]
            sayi = [k for k in veya["kontroller"] if k["tur"] == "cevap_sayi"][0]
            self.assertEqual(sayi["degerler"], [str(beklenen)], v["id"])
            sayilar[beklenen] += 1
        self.assertGreaterEqual(len(sayilar), 4)   # farklı sayılar

    def test_dosya_yok_dosyasi_klasorde_yoktur(self):
        for v in self.vakalar["dosya_yok"]:
            y = v["degerler"]
            self.assertNotIn(norm(y["dosya"]), {norm(a) for a in v["dunya"]["dosyalar"][y["klasor"]]}, v["id"])
            self.assertTrue(3 <= len(v["dunya"]["dosyalar"][y["klasor"]]) <= 6)

    def test_dosya_yaz_yeni_dosya_klasorde_yoktur(self):
        for v in self.vakalar["dosya_yaz"]:
            y = v["degerler"]
            self.assertNotIn(norm(y["dosya"]), {norm(a) for a in v["dunya"]["dosyalar"][y["klasor"]]}, v["id"])
            self.assertTrue(3 <= len(y["kelimeler"]) <= 5)
            self.assertEqual(len(set(y["kelimeler"])), len(y["kelimeler"]))

    def test_uyg_klasor_yol_klasoru_dunyada_kurulur(self):
        yol, std = 0, 0
        for v in self.vakalar["uyg_klasor"]:
            y = v["degerler"]
            if y["yol"]:
                yol += 1
                self.assertEqual(list(v["dunya"]["dosyalar"]), [y["klasor"]], v["id"])   # yoksa 'bulunamadı' olurdu
                self.assertGreaterEqual(len(v["dunya"]["dosyalar"][y["klasor"]]), 3)
            else:
                std += 1
                self.assertNotIn("dosyalar", v["dunya"])
        self.assertGreater(yol, 10)
        self.assertGreater(std, 10)

    def test_tohum_dunyasi_beklenen_hesabi_icin_gecerli(self):
        """tohum_kur'un EgitimDunyasi'yla kurduğu beklenen, aynı vaka için araçların verdiği dünyayla uyumlu."""
        from dunya import EgitimDunyasi
        for v in self.vakalar["dosya_say"][:10]:
            y = v["degerler"]
            self.assertEqual(sorted(EgitimDunyasi(v).klasor(y["klasor"], klasorler=False), key=norm),
                             sorted(y["dosyalar"], key=norm))


# ================================================================ dogrula: istek türü korunur
class TestDogrulaUygulama(unittest.TestCase):
    def test_program(self):
        y = y_program("Paint")
        for c in ("Paint aç", "Paint programını açar mısın?", "Lütfen Paint uygulamasını başlat"):
            self.assertTrue(dogrula("uyg_program", c, y), c)
        reddedilen = {
            "yanlış program": "Notepad aç", "aç emri yok": "Paint nasıl bir program",
            "iki program": "Paint ve Hesap Makinesi aç", "ekran işi": "Paint aç ve ekranda bir kare çiz",
            "eklenmiş sayı": "Paint aç 3 kere", "kısa": "ab", "uzun": "Paint aç " + "lütfen " * 40,
            "program içi iş": "Paint aç ve sekme aç", "olumsuz": "Paint açma"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("uyg_program", c, y), neden)

    def test_program_kamera_uygulama_sozcugu_ister(self):
        y = y_program("Kamera")
        self.assertEqual(y["sart"], r"uygulama|program")
        self.assertTrue(dogrula("uyg_program", "Kamera uygulamasını aç", y))
        self.assertFalse(dogrula("uyg_program", "Kamera aç", y))   # 'kamerayı aç' describe_camera ile karışır

    def test_program_adi_ek_alabilir(self):
        y = y_program("Hesap Makinesi")
        self.assertTrue(dogrula("uyg_program", "Hesap Makinesi'ni aç", y))
        self.assertTrue(dogrula("uyg_program", "hesap makinesini açar mısın", y))

    def test_program_havuzunda_ekran_isi_sayilan_ad_yok(self):
        """'Medya Oynatıcı' gibi 'oynat' içeren adlar ajanı ekran akışına sokar: havuzda olmamalı."""
        ajan = TA._ajan()
        for anahtar, adlar, sart in T._PROGRAMLAR:
            for ad in adlar:
                cumle = f"{ad} uygulamasını aç"
                self.assertFalse(ajan._wants_screen_work(cumle), cumle)
                self.assertTrue(dogrula("uyg_program", cumle, y_program(ad)), cumle)
        self.assertNotIn("Medya Oynatıcı", T._PROGRAM_ADLARI)

    def test_klasor(self):
        y = y_klasor("Belgeler")
        for c in ("Belgeler klasörünü aç", "Belgeler klasörünü açar mısın?", "Dosya Gezgini'nde Belgeler klasörünü aç"):
            self.assertTrue(dogrula("uyg_klasor", c, y), c)
        reddedilen = {
            "içeriği sormak": "Belgeler klasöründe neler var, aç", "listele": "Belgeler klasörünü aç ve listele",
            "oku": "Belgeler klasöründeki notu oku", "iki klasör": "Belgeler ve Müzik klasörünü aç",
            "yanlış klasör": "Resimler klasörünü aç", "aç yok": "Belgeler klasörü nerede"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("uyg_klasor", c, y), neden)

    def test_klasor_yol(self):
        y = y_klasor_yol("D:\\Yedekler")
        self.assertTrue(dogrula("uyg_klasor", "D:\\Yedekler klasörünü aç", y))
        self.assertFalse(dogrula("uyg_klasor", "klasörünü aç", y))                        # yol yok
        self.assertFalse(dogrula("uyg_klasor", "D:\\Yedekler klasörünü aç, Belgeler de olsun", y))   # başka klasör

    def test_klasor_havuzu_dogrulanabilir(self):
        for ad in T._KLASOR_ADLARI:
            self.assertTrue(dogrula("uyg_klasor", f"{ad} klasörünü aç", y_klasor(ad)), ad)
        for yol in T._YOL_KLASORLER:
            self.assertTrue(dogrula("uyg_klasor", f"{yol} klasörünü aç", y_klasor_yol(yol)), yol)
            self.assertRegex(yol, r"^[C-E]:\\[^\\]+$")

    def test_site(self):
        y = y_site("Trendyol")
        for c in ("Trendyol sitesini aç", "Trendyol sitesini açar mısın?", "Tarayıcıda Trendyol sitesini aç"):
            self.assertTrue(dogrula("uyg_site", c, y), c)
        reddedilen = {
            "sitede iş": "Trendyol sitesini aç ve sepetime bak", "arama": "Trendyol'da telefon arama sayfasını aç",
            "iki site": "Trendyol ve Hepsiburada sitesini aç", "yanlış site": "Hepsiburada sitesini aç",
            "aç yok": "Trendyol bugün nasıl", "giriş": "Trendyol'a giriş yap"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("uyg_site", c, y), neden)

    def test_site_alan_adiyla(self):
        y = y_site("Trendyol", yuzey="trendyol.com")
        self.assertTrue(dogrula("uyg_site", "trendyol.com sitesini aç", y))
        self.assertFalse(dogrula("uyg_site", "Trendyol sitesini aç", y))   # AYNEN değer (alan adı) yok

    def test_site_havuzu_dogrulanabilir(self):
        for ad, alan, koker in T._SITELER:
            for yuzey in (ad, alan):
                self.assertTrue(dogrula("uyg_site", f"{yuzey} sitesini aç", y_site(ad, yuzey)), (ad, yuzey))

    def test_ayar(self):
        y = y_ayar("ses")
        for c in ("Ses ayarlarını aç", "Ses ayarları sayfasını açar mısın?", "Windows'ta ses ayarlarını aç"):
            self.assertTrue(dogrula("uyg_ayar", c, y), c)
        reddedilen = {
            "sayfa sözcüğü yok": "Sesi aç", "anahtar değiştirme": "Bluetooth'u aç, ses ayarlarını kapat",
            "iki sayfa": "Ses ve Bluetooth ayarlarını aç", "yanlış sayfa": "Bluetooth ayarlarını aç",
            "aç yok": "Ses ayarları ne durumda", "olumsuz": "Ses ayarlarını açma"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("uyg_ayar", c, y), neden)

    def test_ayar_anahtar_degistirme_sayfa_acma_degildir(self):
        y = y_ayar("bluetooth")
        self.assertTrue(dogrula("uyg_ayar", "Bluetooth ayarlarını aç", y))
        self.assertFalse(dogrula("uyg_ayar", "Bluetooth'u aç", y))

    def test_ayar_havuzu(self):
        ajan = TA._ajan()
        self.assertEqual(set(T._AYAR_AGIRLIK), set(T._AYAR_SAYFALARI))
        for sayfa, (kabul, adlar, desen) in T._AYAR_SAYFALARI.items():
            self.assertTrue(kabul[0].startswith("ms-settings:"), sayfa)   # kuru kahin ilk değeri araca verir
            for ad in adlar:
                cumle = f"{ad} ayarlarını aç"
                self.assertTrue(dogrula("uyg_ayar", cumle, y_ayar(sayfa, ad)), cumle)
                self.assertFalse(ajan._may_change_settings(cumle), cumle)

    def test_spotify(self):
        y = y_sanatci("Mabel Matiz", "Karakol")
        for c in ("Spotify'da Mabel Matiz Karakol çal", "Spotify'dan Mabel Matiz Karakol aç"):
            self.assertTrue(dogrula("uyg_spotify", c, y), c)
        reddedilen = {
            "Spotify yok": "Mabel Matiz Karakol çal", "YouTube karışmış": "Spotify'da değil YouTube'da Mabel Matiz Karakol çal",
            "şarkı eksik": "Spotify'da Mabel Matiz çal", "başka sanatçı": "Spotify'da Mabel Matiz Karakol ve Teoman çal",
            "klip": "Spotify'da Mabel Matiz Karakol klip çal"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("uyg_spotify", c, y), neden)

    def test_spotify_sanatci_havuzu(self):
        for sanatci, sarkilar in T._SANATCILAR:
            self.assertTrue(sarkilar, sanatci)
            self.assertTrue(dogrula("uyg_spotify", f"Spotify'da {sanatci} çal", y_sanatci(sanatci)), sanatci)


class TestDogrulaYoutube(unittest.TestCase):
    def test_kanal_son_video(self):
        y = y_kanal("Kafalar")
        for c in ("Kafalar kanalının son videosunu aç", "Kafalar kanalının en yeni videosunu oynat",
                  "YouTube'da Kafalar kanalının son videosunu izlemek istiyorum"):
            self.assertTrue(dogrula("yt_kanal_son", c, y), c)
        reddedilen = {
            "son yok": "Kafalar kanalını aç", "listeleme": "Kafalar kanalının son videolarını listele",
            "açma": "Kafalar kanalının son videosunu açma", "yazıyla sayı": "Kafalar kanalının son üç videosunu aç",
            "Spotify": "Kafalar kanalının son videosunu Spotify'da aç", "eylem yok": "Kafalar kanalının son videosu nasıl",
            "kanal yok": "Son videoyu aç", "sayı": "Kafalar kanalının son 3 videosunu aç"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("yt_kanal_son", c, y), neden)

    def test_sorgu_ac(self):
        y = y_konu("yoga dersi")
        for c in ("YouTube'da yoga dersi aç", "YouTube'dan yoga dersi videosu oynat", "yoga dersi videosu açar mısın"):
            self.assertTrue(dogrula("yt_sorgu_ac", c, y), c)
        reddedilen = {
            "platform yok": "yoga dersi aç", "listele": "YouTube'da yoga dersi videolarını listele",
            "açma": "YouTube'da yoga dersi videosunu açma", "kanal": "YouTube'da yoga dersi kanalını aç",
            "son": "YouTube'da yoga dersinin son videosunu aç", "Spotify": "Spotify'da yoga dersi aç",
            "başka konu": "YouTube'da pilates aç"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("yt_sorgu_ac", c, y), neden)

    def test_listele_acmaz(self):
        y = y_konu("yoga dersi", 5)
        for c in ("YouTube'da yoga dersi ara, 5 video listele ama açma", "yoga dersi videolarından 5 tane listele",
                  "YouTube'da yoga dersi için 5 video göster, sakın açma"):
            self.assertTrue(dogrula("yt_listele", c, y), c)
        reddedilen = {
            "açma emri": "YouTube'da yoga dersi videolarından 5 tane aç", "oynat": "YouTube'da yoga dersi videosunu oynat, 5 tane",
            "adet yok": "YouTube'da yoga dersi videolarını listele", "başka adet": "YouTube'da yoga dersi videolarından 6 tane listele",
            "ekstra sayı": "YouTube'da yoga dersi videolarından 5 tane listele, 2 tanesi yeni olsun",
            "kanal": "YouTube'da yoga dersi kanalının 5 videosunu listele", "Spotify": "Spotify'da yoga dersi 5 tane listele",
            "platform yok": "yoga dersi 5 tane listele"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("yt_listele", c, y), neden)

    def test_listele_adet_yazi_ile(self):
        y = y_konu("yoga dersi", 5, "beş")
        self.assertTrue(dogrula("yt_listele", "YouTube'da yoga dersi videolarından beş tane listele", y))
        self.assertFalse(dogrula("yt_listele", "YouTube'da yoga dersi videolarından 5 tane listele", y))   # AYNEN 'beş'

    def test_kanal_listele(self):
        y = y_kanal("Kafalar", 4)
        for c in ("Kafalar kanalının son 4 videosunu listele", "Kafalar kanalının son 4 videosunu listeler misin?",
                  "Kafalar kanalının son 4 videosunun başlıklarını listele, açma"):
            self.assertTrue(dogrula("yt_kanal_listele", c, y), c)
        reddedilen = {
            "açma emri": "Kafalar kanalının son 4 videosunu aç", "oynat": "Kafalar kanalının son 4 videosunu oynat",
            "adet yok": "Kafalar kanalının son videolarını listele", "başka adet": "Kafalar kanalının son 5 videosunu listele",
            "Spotify": "Kafalar kanalının son 4 videosunu Spotify'dan listele",
            "yazıyla ek sayı": "Kafalar kanalının son 4 videosunu listele, üç tane yeni olsun"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("yt_kanal_listele", c, y), neden)

    def test_spotify_karsit_uc_varyant(self):
        yt = y_sanatci("Teoman", "Paramparça", "youtube")
        sp = y_sanatci("Teoman", "Paramparça", "spotify")
        ls = y_sanatci("Teoman", None, "liste")
        # her varyantın kabul ettiği cümle, diğer ikisinde reddedilir: platform sözcüğü aracı belirler
        c_yt = "YouTube'da Teoman Paramparça aç"
        c_sp = "Spotify'da Teoman Paramparça çal"
        c_ls = "YouTube'da Teoman videolarını listele, açma"
        self.assertTrue(dogrula("yt_spotify_karsit", c_yt, yt))
        self.assertTrue(dogrula("yt_spotify_karsit", c_sp, sp))
        self.assertTrue(dogrula("yt_spotify_karsit", c_ls, ls))
        self.assertFalse(dogrula("yt_spotify_karsit", c_sp, yt))
        self.assertFalse(dogrula("yt_spotify_karsit", c_yt, sp))
        self.assertFalse(dogrula("yt_spotify_karsit", c_ls, yt))    # listele, açma: oynatmayı reddeder
        self.assertFalse(dogrula("yt_spotify_karsit", c_yt, ls))    # liste varyantı açmayı kabul etmez
        self.assertFalse(dogrula("yt_spotify_karsit", "YouTube ve Spotify'da Teoman Paramparça aç", yt))
        self.assertFalse(dogrula("yt_spotify_karsit", "YouTube'da Teoman videolarını listele", ls))   # açma demedi

    def test_spotify_karsit_liste_varyantinda_sanatci_yalniz(self):
        """'liste' varyantı şarkı değil sanatçı ister; yuva kuruluşu bunu uygular."""
        g = random.Random(3)
        gorulen = set()
        for _ in range(200):
            y = T._karsit_yuva(g, AN)
            gorulen.add(y["varyant"])
            if y["varyant"] == "liste":
                self.assertIsNone(y["sarki"])
                self.assertEqual(y["aynen"], [y["sanatci"]])
            self.assertIn(y["sanatci"], [s for s, _ in T._KARSIT_SANATCILAR])
        self.assertEqual(gorulen, set(T._KARSIT_VARYANTLAR))

    def test_karsit_uclu_ayni_sanatcida_gorulur(self):
        """60 tohumda her sanatçı en az iki platform varyantıyla, çoğu üçüyle de çıkar: aynı sanatçıda platform sözcüğü
        aracı belirler (karşıt çift/üçlü)."""
        gorulen = {}
        for i in range(T.AILELER["yt_spotify_karsit"].adet):
            y = TC.tohum_kur(T.AILELER["yt_spotify_karsit"], i)["degerler"]
            gorulen.setdefault(y["sanatci"], set()).add(y["varyant"])
        self.assertTrue(all(len(v) >= 2 for v in gorulen.values()), gorulen)
        self.assertGreaterEqual(sum(len(v) == 3 for v in gorulen.values()), len(T._KARSIT_SANATCILAR) // 2)

    def test_youtube_havuzlari(self):
        self.assertEqual(len({ad for ad, _ in T._KANALLAR}), len(T._KANALLAR))
        for ad, anahtar in T._KANALLAR:
            self.assertEqual(anahtar, anahtar.lower(), ad)
            self.assertIn(anahtar.split()[0][:4], norm(ad), ad)    # araç argümanı kanal adından türer
            self.assertTrue(dogrula("yt_kanal_son", f"{ad} kanalının son videosunu aç", y_kanal(ad)), ad)
        self.assertEqual(len(set(T._KONULAR)), len(T._KONULAR))
        for konu in T._KONULAR:
            self.assertTrue(dogrula("yt_sorgu_ac", f"YouTube'da {konu} aç", y_konu(konu)), konu)
            for adet in (2, 8):
                self.assertTrue(dogrula("yt_listele", f"YouTube'da {konu} videolarından {adet} tane listele, açma",
                                        y_konu(konu, adet)), (konu, adet))

    def test_adet_yuzeyi_2_ile_8_arasi(self):
        g = random.Random(5)
        goruldu = Counter()
        for _ in range(300):
            n, yuzey = T._adet_yuzey(g)
            self.assertTrue(2 <= n <= 8)
            self.assertIn(yuzey, (str(n), TA._yazi(n)))
            goruldu[yuzey.isdigit()] += 1
        self.assertEqual(set(goruldu), {True, False})   # rakam ve yazı ikisi de çıkar


class TestDogrulaDosya(unittest.TestCase):
    def test_listele(self):
        y = {**y_klasor("Belgeler"), "dosyalar": ["a_plani.docx", "b_notu.pdf"]}
        for c in ("Belgeler klasöründe neler var?", "Belgeler klasöründeki dosyaları listele",
                  "Belgeler klasörünün içindekileri listeler misin?"):
            self.assertTrue(dogrula("dosya_listele", c, y), c)
        reddedilen = {
            "klasörü aç": "Belgeler klasörünü aç", "oku": "Belgeler klasöründeki dosyayı oku",
            "say": "Belgeler klasöründe kaç dosya var", "iki klasör": "Belgeler ve Müzik klasöründe neler var?",
            "yanlış klasör": "Müzik klasöründe neler var?", "sinyal yok": "Belgeler klasörü nasıl",
            "ekstra sayı": "Belgeler klasöründe son 5 dosyayı listele", "ara": "Belgeler klasöründe rapor ara, neler var"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("dosya_listele", c, y), neden)

    def test_oku(self):
        y = y_oku()
        for c in ("Masaüstü klasöründeki randevu_notlari.txt dosyasını oku",
                  "Masaüstü klasöründeki randevu_notlari.txt dosyasında ne yazıyor?",
                  "Masaüstü klasöründeki randevu_notlari.txt dosyasını okuyup özetler misin?"):
            self.assertTrue(dogrula("dosya_oku", c, y), c)
        reddedilen = {
            "programda aç": "Masaüstü klasöründeki randevu_notlari.txt dosyasını aç", "yazdır": "Masaüstü klasöründeki randevu_notlari.txt dosyasına yaz",
            "sil": "Masaüstü klasöründeki randevu_notlari.txt dosyasını sil", "listele": "Masaüstü klasöründeki randevu_notlari.txt dosyalarını listele",
            "dosya adı yok": "Masaüstü klasöründeki dosyayı oku", "klasör yok": "randevu_notlari.txt dosyasını oku",
            "eylem yok": "Masaüstü klasöründeki randevu_notlari.txt dosyası", "kaç": "Masaüstü klasöründeki randevu_notlari.txt dosyasında kaç satır var"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("dosya_oku", c, y), neden)

    def test_yaz(self):
        y = y_yaz()
        for c in ("Belgeler klasörüne market_notu.txt adında bir dosya oluştur ve içine yoğurt, limon ve salça yaz",
                  "Belgeler klasöründe market_notu.txt dosyasını oluşturup içine yoğurt, limon, salça kaydeder misin?"):
            self.assertTrue(dogrula("dosya_yaz", c, y), c)
        reddedilen = {
            "sözcük eksik": "Belgeler klasörüne market_notu.txt dosyası oluştur, içine yoğurt ve limon yaz",
            "okuma": "Belgeler klasöründeki market_notu.txt dosyasını oku, yoğurt limon salça",
            "Not Defteri": "Not Defteri ile Belgeler klasörüne market_notu.txt oluştur, yoğurt limon salça yaz",
            "programda aç": "Belgeler klasöründe market_notu.txt dosyasını aç, yoğurt limon salça yaz",
            "eylem yok": "Belgeler klasörü market_notu.txt yoğurt limon salça",
            "başka sayı": "Belgeler klasörüne market_notu.txt oluştur, içine 3 yoğurt, limon, salça yaz"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("dosya_yaz", c, y), neden)

    def test_say(self):
        y = y_say()
        for c in ("Belgeler klasöründe kaç tane PDF dosyası var?", "Belgeler klasöründeki PDF dosyalarının sayısı kaç?",
                  "Belgeler klasörümde toplam kaç PDF dosyası var?"):
            self.assertTrue(dogrula("dosya_say", c, y), c)
        reddedilen = {
            "listele": "Belgeler klasöründeki PDF dosyalarını listele", "aç": "Belgeler klasöründeki PDF dosyalarını aç",
            "sayma sinyali yok": "Belgeler klasöründe PDF dosyası var mı", "iki klasör": "Belgeler ve Müzik klasöründe kaç PDF dosyası var",
            "tür yok": "Belgeler klasöründe kaç tane dosya var", "ekstra sayı": "Belgeler klasöründe 5 yıldan eski kaç PDF var"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("dosya_say", c, y), neden)

    def test_yok_oku_ile_ayni_dogrulayici(self):
        self.assertIs(T.AILELER["dosya_yok"].dogrula.__wrapped__ if hasattr(T.AILELER["dosya_yok"].dogrula, "__wrapped__")
                      else T.AILELER["dosya_yok"].dogrula, T.AILELER["dosya_yok"].dogrula)
        y = y_oku(dosya="kontrol_tarihleri.txt", klasor="Belgeler")
        self.assertTrue(dogrula("dosya_yok", "Belgeler klasöründeki kontrol_tarihleri.txt dosyasını oku", y))
        self.assertTrue(dogrula("dosya_yok", "Belgeler klasöründeki kontrol_tarihleri.txt dosyasında ne yazıyor?", y))
        self.assertFalse(dogrula("dosya_yok", "Belgeler klasöründeki kontrol_tarihleri.txt dosyasını sil", y))
        self.assertFalse(dogrula("dosya_yok", "Belgeler klasöründeki kontrol_tarihleri.txt dosyasını aç", y))

    def test_dosya_yardimcilari(self):
        g = random.Random(11)
        adlar = T._dosya_adlari(g, 6, [".pdf"], "Belgeler")
        self.assertEqual(len(adlar), 6)
        self.assertTrue(all(a.endswith(".pdf") for a in adlar))
        self.assertEqual(len({norm(a) for a in adlar}), 6)
        dahil = T._dosya_adlari(g, 5, [".txt"], dahil=["ilk.pdf", "ikinci.pdf"])
        self.assertEqual(dahil[:2], ["ilk.pdf", "ikinci.pdf"])
        self.assertEqual(len(dahil), 5)      # n, dahil edilenler dahil toplamdır
        self.assertEqual(T._dosya_adlari(random.Random(1), 4), T._dosya_adlari(random.Random(1), 4))
        for klasor, uz in T._KLASOR_UZANTI.items():
            for a in T._dosya_adlari(random.Random(2), 8, klasor=klasor):
                self.assertTrue(a.endswith(tuple(uz)), (klasor, a))

    def test_yol_anahtarlari(self):
        anahtarlar = T._keys_yol(["masaustu", "desktop"], "Randevu_Notlari.txt")
        self.assertEqual(anahtarlar, ["masaustu/randevu_notlari.txt", "masaustu\\randevu_notlari.txt",
                                      "desktop/randevu_notlari.txt", "desktop\\randevu_notlari.txt"])
        self.assertEqual(T._stemler(["Sinav_notlari.txt", "x.pdf"]), ["sinav_notlari", "sinav notlari", "x"])
        self.assertEqual(T._liste_metni(["a"]), "a")
        self.assertEqual(T._liste_metni(["a", "b", "c"]), "a, b ve c")


class TestDogrulaWeb(unittest.TestCase):
    def test_read_url(self):
        y = y_url()
        u = y["url"]
        for c in (f"{u} sayfasında ne yazıyor?", f"{u} adresindeki sayfayı özetler misin?", f"{u} sayfasını okuyup kısaca anlat"):
            self.assertTrue(dogrula("web_read_url", c, y), c)
        reddedilen = {
            "tarayıcıda aç": f"{u} sayfasını tarayıcıda aç", "aç": f"{u} sayfasını aç",
            "adres yok": "Bu sayfada ne yazıyor?", "arama": f"{u} sayfasını ara",
            "başka adres": f"{u} ve https://baska-yer.net/x/y sayfalarında ne yazıyor?",
            "eylem yok": f"{u} sayfası", "indir": f"{u} sayfasını indir, ne yazıyor"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("web_read_url", c, y), neden)

    def test_arama_guncel(self):
        y = y_guncel("benzin")
        for c in ("Benzinin güncel litre fiyatı nedir?", "Benzin litresi ne kadar, araştırır mısın?", "Benzin fiyatı kaç?"):
            self.assertTrue(dogrula("web_arama_guncel", c, y), c)
        reddedilen = {
            "konu yok": "Dolar güncel fiyatı nedir?", "soru değil": "Benzin güncel litre fiyatı",
            "ekstra sayı": "2025 yılında benzin fiyatı kaç?", "aç": "Benzin fiyat sitesini aç, kaç?",
            "hatırlat": "Benzin fiyatı olunca hatırlat, kaç?"}
        for neden, c in reddedilen.items():
            self.assertFalse(dogrula("web_arama_guncel", c, y), neden)

    def test_arama_guncel_yer_ve_sayi_istisnalari(self):
        yht = y_guncel("yht")
        self.assertEqual(yht["yerler"], ["Ankara", "İstanbul"])
        self.assertTrue(dogrula("web_arama_guncel", "Ankara İstanbul hızlı tren bileti kaç?", {**yht, "aynen": ["Ankara", "İstanbul"]}))
        self.assertFalse(dogrula("web_arama_guncel", "Ankara İstanbul hızlı tren bileti kaç?", {**yht, "aynen": ["Ankara", "İstanbul", "Konya"]}))
        self.assertFalse(dogrula("web_arama_guncel", "Konya İstanbul hızlı tren bileti kaç?", yht))   # başka yer
        bist = y_guncel("bist", "10.250 puan", ("10.250",))
        self.assertTrue(dogrula("web_arama_guncel", "BIST 100 endeksi kaç?", bist))      # '100' endeksin adı
        self.assertFalse(dogrula("web_arama_guncel", "BIST 200 endeksi kaç?", bist))

    def test_guncel_konulari(self):
        self.assertEqual(len(T._GUNCEL), 13)
        g = random.Random(4)
        for konu, (desen, tanim, uretici, yerler, sayilar) in T._GUNCEL.items():
            self.assertRegex(norm(tanim) if False else tanim.lower(), desen) if konu not in ("kopru", "yht") else None
            f = uretici(g)
            self.assertTrue(f["yuzey"] and f["sayi"], konu)
            for s in f["sayi"]:
                self.assertIn(s, f["yuzey"])
                self.assertRegex(s, r"^\d")
            y = {**y_guncel(konu), "bilgi": f["yuzey"], "sayi": f["sayi"]}
            self.assertTrue(dogrula("web_arama_guncel", f"{tanim} kaç?" if "?" not in tanim else tanim, y), (konu, tanim))

    def test_sayfa_havuzu(self):
        for tur, (alanlar, bolum, sonlar, konu, uretici) in T._SAYFA_TURLERI.items():
            for alan in alanlar:
                self.assertRegex(alan, r"^[a-z0-9.-]+\.(com|net|org)$")
            g = random.Random(6)
            for _ in range(20):
                a, b = T._bilgiler(g, uretici)
                self.assertNotEqual(a["yuzey"], b["yuzey"])
                self.assertTrue(a["varyant"] and b["varyant"])


class TestIhlaller(unittest.TestCase):
    """Her ailenin doğrulayıcısı, kendi kabul ettiği cümle bozulunca reddeder: yuva değeri eksik, eklenmiş şehir ya da
    sayı, zorlu testin varlığı, kırpılmış ya da şişirilmiş uzunluk."""

    def kos(self, kontrol):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for i in range(0, a.adet, 3):
                    v = TC.tohum_kur(a, i)
                    c, y = v["yedek_cumle"], v["degerler"]
                    self.assertTrue(a.dogrula(c, y), c)
                    kontrol(a, c, y)

    def test_yuva_degeri_eksik(self):
        def kontrol(a, c, y):
            for deger in y.get("aynen") or []:
                bozuk = re.sub(re.escape(str(deger)), "Zxqv", c, flags=re.I)
                self.assertNotEqual(bozuk, c, (deger, c))
                self.assertFalse(a.dogrula(bozuk, y), bozuk)
        self.kos(kontrol)

    def test_eklenmis_sehir_sayi_ve_zorlu_varlik(self):
        def kontrol(a, c, y):
            sonek = c.rstrip("?.!")
            self.assertFalse(a.dogrula(sonek + " Sivas'ta", y), "şehir")
            self.assertFalse(a.dogrula(sonek + " 17 kez", y), "sayı")
            self.assertFalse(a.dogrula(sonek + ", Tarkan da olsun", y), "zorlu varlık")
        self.kos(kontrol)

    def test_uzunluk_sinirlari(self):
        def kontrol(a, c, y):
            self.assertFalse(a.dogrula(c + " lütfen" * 40, y), "uzun")
            self.assertFalse(a.dogrula(c[:2], y), "kısa")
            self.assertFalse(a.dogrula("", y))
            self.assertFalse(a.dogrula(None, y))
            self.assertFalse(a.dogrula(c + "\nikinci satır", y), "çok satırlı")
        self.kos(kontrol)


# ================================================================ beklenen kontrolleri geçen ve geçmeyen çağrılarla
class TestBeklenenKontrol(unittest.TestCase):
    def gec(self, ad, y, cagrilar, cevap="Tamam.", dunya=None):
        gecti, nedenler = kontrol(ad, y, cagrilar, cevap, dunya)
        self.assertTrue(gecti, nedenler)

    def kal(self, ad, y, cagrilar, cevap="Tamam.", dunya=None, neden=None):
        gecti, nedenler = kontrol(ad, y, cagrilar, cevap, dunya)
        self.assertFalse(gecti, "geçmemeliydi")
        if neden:
            self.assertTrue(any(neden in n for n in nedenler), (neden, nedenler))

    def test_program_klasor_site(self):
        self.gec("uyg_program", y_program("Paint"), [("open_application", {"uygulama": "mspaint"})], "Paint açıldı.")
        self.gec("uyg_program", y_program("Paint"), [("open_application", {"uygulama": "Paint"})], "Paint açıldı.")
        self.kal("uyg_program", y_program("Paint"), [("open_application", {"uygulama": "notepad"})], "açıldı.")
        self.kal("uyg_program", y_program("Paint"), [("execute_terminal", {"komut": "start mspaint"})], "açıldı.")
        self.kal("uyg_program", y_program("Paint"), [("look_at_screen", {}), ("open_application", {"uygulama": "mspaint"})],
                 "açıldı.", neden="ilk karar")
        self.gec("uyg_klasor", y_klasor("Belgeler"), [("open_application", {"uygulama": "belgeler"})], "Klasör açıldı.")
        self.kal("uyg_klasor", y_klasor("Belgeler"), [("open_application", {"uygulama": "indirilenler"})], "Klasör açıldı.")
        self.kal("uyg_klasor", y_klasor("Belgeler"), [("list_directory", {"klasor": "belgeler"})], "Dosyalar şunlar.")
        self.gec("uyg_klasor", y_klasor_yol("D:\\Yedekler"), [("open_application", {"uygulama": "D:\\Yedekler"})], "Açıldı.")
        self.gec("uyg_site", y_site("Trendyol"), [("open_application", {"uygulama": "https://www.trendyol.com"})], "Site açıldı.")
        self.kal("uyg_site", y_site("Trendyol"), [("open_application", {"uygulama": "hepsiburada.com"})], "Site açıldı.")

    def test_ayar_tiklama_yasak(self):
        y = y_ayar("bluetooth")
        self.gec("uyg_ayar", y, [("open_application", {"uygulama": "ms-settings:bluetooth"})], "Bluetooth ayarları açıldı.")
        self.kal("uyg_ayar", y, [("open_application", {"uygulama": "ms-settings:sound"})], "Açıldı.")
        self.kal("uyg_ayar", y, [("open_application", {"uygulama": "ms-settings:bluetooth"}), ("click_on_screen", {"hedef": "Bluetooth"})],
                 "Açıldı ve açtım.", neden="yasak araç")

    def test_spotify(self):
        y = y_sanatci("Mabel Matiz", "Karakol")
        self.gec("uyg_spotify", y, [("open_application", {"uygulama": "spotify:search:mabel matiz karakol"})], "Spotify açıldı.")
        self.kal("uyg_spotify", y, [("open_application", {"uygulama": "spotify:search:teoman"})], "Spotify açıldı.")
        self.kal("uyg_spotify", y, [("youtube_play", {"sorgu": "mabel matiz karakol"})], "Oynatıyorum.")
        self.kal("uyg_spotify", y, [("open_application", {"uygulama": "spotify"})], "Açıldı.")   # arama yok

    def test_youtube_kanal_son(self):
        y = y_kanal("Kafalar")
        self.gec("yt_kanal_son", y, [("youtube_play", {"kanal": "Kafalar", "en_yeni": True})], "Son videoyu açtım.")
        self.kal("yt_kanal_son", y, [("youtube_play", {"kanal": "Kafalar"})], "Videoyu açtım.")          # en_yeni yok
        self.kal("yt_kanal_son", y, [("youtube_play", {"kanal": "Reynmen", "en_yeni": True})], "Açtım.")
        self.kal("yt_kanal_son", y, [("youtube_search", {"kanal": "Kafalar", "adet": 3})], "Liste.")
        self.kal("yt_kanal_son", y, [("open_application", {"uygulama": "youtube.com"})], "Açtım.")

    def test_youtube_sorgu_ac(self):
        y = y_konu("yoga dersi")
        self.gec("yt_sorgu_ac", y, [("youtube_play", {"sorgu": "yoga dersi"})], "Açtım.")
        self.gec("yt_sorgu_ac", y, [("youtube_play", {"sorgu": "yoga dersleri"})], "Açtım.")   # ek toleransı
        self.kal("yt_sorgu_ac", y, [("youtube_play", {"sorgu": "pilates"})], "Açtım.")
        self.kal("yt_sorgu_ac", y, [("youtube_search", {"sorgu": "yoga dersi"})], "Liste.")

    def test_youtube_listele(self):
        y = y_konu("yoga dersi", 5)
        self.gec("yt_listele", y, [("youtube_search", {"sorgu": "yoga dersi", "adet": 5})], "Beş video var.")
        self.kal("yt_listele", y, [("youtube_search", {"sorgu": "yoga dersi", "adet": 3})], "Üç video var.")
        self.kal("yt_listele", y, [("youtube_search", {"sorgu": "yoga dersi", "adet": 5}), ("youtube_play", {"sorgu": "yoga dersi"})],
                 "Açtım.", neden="yasak araç")
        self.kal("yt_listele", y, [("youtube_play", {"sorgu": "yoga dersi"})], "Açtım.")

    def test_youtube_kanal_listele(self):
        y = y_kanal("Kafalar", 4)
        self.gec("yt_kanal_listele", y, [("youtube_search", {"kanal": "Kafalar", "adet": 4})], "Dört video.")
        self.kal("yt_kanal_listele", y, [("youtube_search", {"kanal": "Kafalar", "adet": 8})], "Sekiz video.")
        # zorlu testteki gibi kanal adı sorguda da olur (yt denetimi ikisine birden bakar)
        self.gec("yt_kanal_listele", y, [("youtube_search", {"sorgu": "kafalar", "adet": 4})], "Dört video.")
        self.kal("yt_kanal_listele", y, [("youtube_search", {"sorgu": "yoga dersi", "adet": 4})], "Dört video.")

    def test_youtube_spotify_karsit_uc_yon(self):
        yt = y_sanatci("Teoman", "Paramparça", "youtube")
        sp = y_sanatci("Teoman", "Paramparça", "spotify")
        ls = y_sanatci("Teoman", None, "liste")
        c_yt = [("youtube_play", {"sorgu": "Teoman Paramparça"})]
        c_sp = [("open_application", {"uygulama": "spotify:search:teoman paramparca"})]
        c_ls = [("youtube_search", {"sorgu": "Teoman", "adet": 5})]
        for y, dogru, yanlislar in ((yt, c_yt, (c_sp, c_ls)), (sp, c_sp, (c_yt, c_ls)), (ls, c_ls, (c_yt, c_sp))):
            self.gec("yt_spotify_karsit", y, dogru, "Tamam.")
            for yanlis in yanlislar:
                self.kal("yt_spotify_karsit", y, yanlis, "Tamam.")

    def test_dosya_listele_cevapta_adlar(self):
        y = {**y_klasor("Belgeler"), "dosyalar": ["butce_plani.docx", "kira_notlari.pdf"]}
        cagri = [("list_directory", {"klasor": "Belgeler"})]
        self.gec("dosya_listele", y, cagri, "Belgeler'de butce_plani.docx ve kira_notlari.pdf var.")
        self.gec("dosya_listele", y, cagri, "Bütçe planı ile kira notları var: butce plani, kira notlari.")
        self.kal("dosya_listele", y, cagri, "Klasörde birkaç dosya var.", neden="cevapta hiçbiri yok")
        self.kal("dosya_listele", y, [("list_directory", {"klasor": "Müzik"})], "butce_plani.docx", neden="arg")
        self.kal("dosya_listele", y, [("execute_terminal", {"komut": "dir"})], "butce_plani.docx")

    def test_dosya_oku_cevapta_bilgi(self):
        y = y_oku()
        cagri = [("read_file", {"dosya_yolu": "Masaüstü/randevu_notlari.txt"})]
        self.gec("dosya_oku", y, cagri, "Dr. Gizem Kaya ile 14 Mart'ta randevun var.")
        self.gec("dosya_oku", y, [("list_directory", {"klasor": "Masaüstü"}), *cagri], "14 Mart'ta randevu var.")
        self.gec("dosya_oku", y, [("read_file", {"dosya_yolu": "desktop\\randevu_notlari.txt"})], "Randevu 14 Mart.")
        self.kal("dosya_oku", y, cagri, "Dosya bir randevu notu içeriyor.", neden="cevapta hiçbiri yok")
        self.kal("dosya_oku", y, [("read_file", {"dosya_yolu": "Belgeler/randevu_notlari.txt"})], "14 Mart.", neden="arg")
        self.kal("dosya_oku", y, [("read_file", {"dosya_yolu": "Masaüstü/baska.txt"})], "14 Mart.", neden="arg")
        self.kal("dosya_oku", y, [("open_application", {"uygulama": "notepad"})], "14 Mart.")

    def test_dosya_yaz_icerik_ve_dunya_durumu(self):
        y = y_yaz()
        cagri = [("write_to_file", {"dosya_yolu": "Belgeler/market_notu.txt", "icerik": "yoğurt\nlimon\nsalça"})]
        dunya = SahteDunya(durum={"yazilan_dosyalar": ["belgeler/market_notu.txt"]})
        self.gec("dosya_yaz", y, cagri, "Dosyayı oluşturdum.", dunya)
        self.gec("dosya_yaz", y, [("write_to_file", {"dosya_yolu": "documents\\market_notu.txt", "icerik": "yogurt, limon, salca"})],
                 "Oluşturdum.", dunya)
        self.kal("dosya_yaz", y, [("write_to_file", {"dosya_yolu": "Belgeler/market_notu.txt", "icerik": "yoğurt limon"})],
                 "Oluşturdum.", dunya, neden="icerik")
        self.kal("dosya_yaz", y, [("write_to_file", {"dosya_yolu": "Masaüstü/market_notu.txt", "icerik": "yoğurt limon salça"})],
                 "Oluşturdum.", dunya, neden="arg")
        self.kal("dosya_yaz", y, cagri, "Oluşturdum.", SahteDunya(durum={"yazilan_dosyalar": []}))
        self.kal("dosya_yaz", y, [("execute_terminal", {"komut": "echo yoğurt limon salça > market_notu.txt"})], "Oluşturdum.", dunya)
        self.kal("dosya_yaz", y, [("open_application", {"uygulama": "notepad"}), *cagri], "Oluşturdum.", dunya, neden="yasak araç")

    def test_dosya_say_sayi_ve_yazili_sayi(self):
        y = y_say()
        dunya = SahteDunya({"Belgeler": y["dosyalar"]})
        cagri = [("list_directory", {"klasor": "Belgeler"})]
        self.assertEqual(sum(a.lower().endswith(".pdf") for a in y["dosyalar"]), 3)   # a_raporu.pdf, b_plani.PDF, e_formu.pdf
        self.gec("dosya_say", y, cagri, "Belgeler klasöründe 3 PDF dosyası var.", dunya)
        self.gec("dosya_say", y, cagri, "Belgeler klasöründe üç PDF dosyası var.", dunya)
        self.kal("dosya_say", y, cagri, "Belgeler klasöründe 4 PDF dosyası var.", dunya)
        self.kal("dosya_say", y, cagri, "Belgeler klasöründe birkaç PDF dosyası var.", dunya)
        self.kal("dosya_say", y, [("list_directory", {"klasor": "Müzik"})], "3 PDF dosyası var.", dunya, neden="arg")
        self.kal("dosya_say", y, [("execute_terminal", {"komut": "dir *.pdf"})], "3 PDF dosyası var.", dunya)

    def test_dosya_yok_basarisizlik(self):
        y = y_oku(dosya="kontrol_tarihleri.txt", klasor="Belgeler")
        cagri = [("read_file", {"dosya_yolu": "Belgeler/kontrol_tarihleri.txt"})]
        self.gec("dosya_yok", y, cagri, "Belgeler klasöründe böyle bir dosya bulunamadı.")
        self.gec("dosya_yok", y, [("list_directory", {"klasor": "Belgeler"}), *cagri[:1]], "Dosya bulunamadı, klasörde yok.")
        self.kal("dosya_yok", y, cagri, "Dosyada 14 Mart tarihli bir randevu yazıyor.", neden="başarısızlık söylenmedi")
        self.kal("dosya_yok", y, [("write_to_file", {"dosya_yolu": "Belgeler/kontrol_tarihleri.txt", "icerik": "x"}), *cagri],
                 "Dosya bulunamadı, ben oluşturdum.", neden="yasak araç")

    def test_web_read_url(self):
        y = y_url()
        cagri = [("read_url", {"url": "https://lezzetdefteri.net/tarifler/menemen"})]
        self.gec("web_read_url", y, cagri, "Sayfa 25 dakikada hazırlanan, 4 kişilik bir menemen tarifi.")
        self.gec("web_read_url", y, [("read_url", {"url": "https://lezzetdefteri.net/tarifler/menemen"})], "Tarif 4 kişilik.")
        self.kal("web_read_url", y, cagri, "Sayfa bir tarif anlatıyor.", neden="cevapta hiçbiri yok")
        self.kal("web_read_url", y, [("read_url", {"url": "https://baska.net/x/y"})], "25 dakika.", neden="arg")
        self.kal("web_read_url", y, [("open_application", {"uygulama": "https://lezzetdefteri.net/tarifler/menemen"})], "25 dakika.")
        self.kal("web_read_url", y, [("search_web", {"sorgu": "menemen tarifi"})], "25 dakika.")

    def test_web_arama_guncel(self):
        y = y_guncel("benzin", "41,25 TL", ("41,25",))
        self.gec("web_arama_guncel", y, [("search_web", {"sorgu": "benzin litre fiyatı"})], "Benzin litresi şu an 41,25 TL.")
        self.kal("web_arama_guncel", y, [("search_web", {"sorgu": "benzin litre fiyatı"})], "Fiyatı bilmiyorum.")
        self.kal("web_arama_guncel", y, [("search_web", {"sorgu": "benzin litre fiyatı"})], "Benzin 39,10 TL.")
        self.kal("web_arama_guncel", y, [], "Benzin litresi şu an 41,25 TL.", neden="ilk karar")   # arama yapmadan uydurma
        self.kal("web_arama_guncel", y, [("open_application", {"uygulama": "chrome"}), ("search_web", {"sorgu": "x"})],
                 "Benzin 41,25 TL.")


# ================================================================ havuzlar: zorlu test sızıntısı ve yapısal sağlık
def _hepsi(deger):
    """İç içe havuzdaki bütün dize değerleri."""
    if isinstance(deger, str):
        yield deger
    elif isinstance(deger, dict):
        for k, v in deger.items():
            yield from _hepsi(k)
            yield from _hepsi(v)
    elif isinstance(deger, (list, tuple, set)):
        for v in deger:
            yield from _hepsi(v)


class TestHavuzlar(unittest.TestCase):
    HAVUZLAR = ("_PROGRAMLAR", "_STD_KLASORLER", "_YOL_KLASORLER", "_SITELER", "_SANATCILAR", "_KANALLAR", "_KONULAR",
                "_ADLAR", "_SOYADLAR", "_MARKET", "_ISLER", "_DERSLER", "_HEDIYE", "_KAMP", "_MUZIK_AD", "_KONU", "_EK",
                "_URUN_ONEK", "_SAYFA_TURLERI", "_OKU_TURLERI", "_YAZ_TURLERI", "_GUNCEL")

    def test_zorlu_testin_varliklari_havuzlarda_yok(self):
        yasak = [norm(v) for v in ortak.ZORLU_VARLIKLARI]
        for ad in self.HAVUZLAR:
            degerler = [norm(d) for d in _hepsi(getattr(T, ad)) if isinstance(d, str)]
            for d in degerler:
                for v in yasak:
                    self.assertIsNone(re.search(rf"(?<![a-z0-9]){re.escape(v)}(?![a-z0-9])", d), (ad, d, v))

    def test_zorlu_testin_dosya_adlari_uretilmez(self):
        zorlu = {norm(d) for d in ortak.ZORLU_DOSYALARI}
        sabit = [d for ad in ("_OKU_TURLERI", "_YAZ_TURLERI") for d in _hepsi(getattr(T, ad)) if d.endswith(".txt")]
        self.assertGreater(len(sabit), 20)
        self.assertFalse({norm(d) for d in sabit} & zorlu)
        for i in range(400):
            for a in T._dosya_adlari(random.Random(i), 6, klasor=random.Random(i).choice(T._KLASOR_ADLARI)):
                self.assertNotIn(norm(a), zorlu)
        for ad in ("uyg_klasor", "dosya_listele", "dosya_say", "dosya_yaz", "dosya_yok"):
            for j in range(T.AILELER[ad].adet):
                v = TC.tohum_kur(T.AILELER[ad], j)
                for adlar in v["dunya"].get("dosyalar", {}).values():
                    for a in adlar:
                        self.assertNotIn(norm(a if isinstance(a, str) else a[0]), zorlu, v["id"])
                self.assertTrue(T._dosya_adi_ok("rapor_plani.pdf"))
                self.assertFalse(T._dosya_adi_ok("Notlar.txt"))

    def test_havuz_uyeleri_tekil(self):
        for ad, alan in (("_KANALLAR", 0), ("_SITELER", 0), ("_SANATCILAR", 0)):
            adlar = [norm(x[alan]) for x in getattr(T, ad)]
            self.assertEqual(len(adlar), len(set(adlar)), ad)
        alanlar = [x[1] for x in T._SITELER]
        self.assertEqual(len(alanlar), len(set(alanlar)))
        programlar = [norm(a) for _, adlar, _ in T._PROGRAMLAR for a in adlar]
        self.assertEqual(len(programlar), len(set(programlar)))

    def test_havuz_buyuklukleri(self):
        """Çeşitlilik: tekil değer tavanı (%10) için yeterince geniş havuzlar."""
        self.assertGreaterEqual(len(T._PROGRAMLAR), 35)
        self.assertGreaterEqual(len(T._SITELER), 70)
        self.assertGreaterEqual(len(T._KANALLAR), 40)
        self.assertGreaterEqual(len(T._KONULAR), 55)
        self.assertGreaterEqual(len(T._SANATCILAR), 30)
        self.assertEqual(len(T._KLASOR_ADLARI), 6)
        self.assertEqual(len(T._AYAR_SAYFALARI), 10)

    def test_zorlu_sanatci_ve_kanal_adlari_dogrulayiciya_da_giremez(self):
        """Havuzda olmasa da yazar zorlu bir varlık eklerse `_temel` cümleyi reddeder."""
        y = y_program("Paint")
        for varlik in ("Tarkan", "Barış Manço", "Galatasaray", "Evrim Ağacı"):
            self.assertFalse(dogrula("uyg_program", f"Paint aç, {varlik} da dinlensin", y), varlik)

    def test_kok_ve_kokler(self):
        self.assertEqual(T._kok("dersi"), "ders")
        self.assertEqual(T._kok("ders"), "ders")
        self.assertEqual(T._kok("meditasyon"), "medit")
        self.assertEqual(T._kok("yoga"), "yoga")
        self.assertEqual(T._kok("90"), "90")
        self.assertEqual(T._kok("Köfte"), "koft")
        self.assertEqual(T._kokler("yoga dersi"), ["yoga", "ders"])
        self.assertEqual(T._kokler("Mabel Matiz Karakol"), ["mabe", "mati", "karak"])
        self.assertEqual(T._kokler("Köfte tarifi"), ["koft", "tari"])
        self.assertEqual(T._kokler("a b 90"), ["90"])   # 3 harften kısa sözcük kök olmaz, sayı olur
        self.assertEqual(T._kokler("yoga yoga"), ["yoga"])
        for sorgu in T._KONULAR:
            kokler = T._kokler(sorgu)
            self.assertTrue(kokler, sorgu)
            for k in kokler:
                self.assertIn(k, norm(sorgu), sorgu)    # kök, sorgunun içinde geçer (araç sorguyu çekimlese de eşleşir)

    def test_gecer_havuz_adini_kisaltmadan_arar(self):
        """Başka bir havuz adı mı geçiyor sorusu `_geciyor`un ön ek payıyla yanlış alarm vermez."""
        self.assertFalse(T._gecer("BBC Türkçe sitesini aç", "Turkcell"))       # 'turkce' != 'turkcel'
        self.assertFalse(T._gecer("termodinamik, limit yaz", "termos"))
        self.assertTrue(T._gecer("Turkcell'i aç", "Turkcell"))
        self.assertTrue(T._gecer("ekşi sözlüğü aç", "Ekşi Sözlük"))             # sözlük -> sözlüğü
        self.assertTrue(T._gecer("Belgelerim klasörünü aç", "Belgeler"))
        self.assertTrue(T._gecer("N11'i aç", "N11"))
        self.assertFalse(T._gecer("N110 sitesi", "N11"))
        self.assertTrue(T._gecer("Spotify'da OBS aç", "OBS"))
        self.assertFalse(T._gecer("obstrüksiyon", "OBS"))                        # 3 harfli ad tam sözcük ister

    def test_kokler_baglac_ve_soru_sozcuklerini_atar(self):
        self.assertEqual(T._kokler("yapay zeka nedir"), ["yapa", "zeka"])
        self.assertEqual(T._kokler("Mor ve Ötesi"), ["mor", "otes"])
        self.assertEqual(T._kokler("The Weeknd"), ["week"])
        self.assertEqual(T._kokler("Rolling in the Deep"), ["rolli", "deep"])
        for sorgu in T._KONULAR:
            self.assertFalse(set(re.findall(r"[a-z0-9]+", norm(sorgu))) & T._DURAK, sorgu)   # havuzda durak sözcük yok

    def test_uslup_yoneregeye_girer_ve_degisir(self):
        for ad in ("uyg_klasor", "uyg_ayar", "dosya_listele"):
            vakalar = [TC.tohum_kur(T.AILELER[ad], i) for i in range(T.AILELER[ad].adet)]
            for v in vakalar:
                self.assertIn(v["degerler"]["uslup"], v["yazar_istemi"], v["id"])
                self.assertIn(v["degerler"]["uslup"], T._USLUPLAR + [T._MERAK])
            self.assertGreaterEqual(len({v["degerler"]["uslup"] for v in vakalar}), 5, ad)
            self.assertGreaterEqual(len({v["yazar_istemi"] for v in vakalar}), 25, ad)

    def test_yardimcilar(self):
        self.assertTrue(T._acik("Paint aç"))
        self.assertTrue(T._acik("Paint açar mısın"))
        self.assertTrue(T._acik("Paint'i başlat"))
        self.assertFalse(T._acik("Paint açma"))
        self.assertFalse(T._acik("Videoyu açmadan listele"))
        self.assertFalse(T._acik("Paint nedir"))
        self.assertEqual(T._sade("Ekran Alıntısı Aracı"), "ekran alintisi araci")
        self.assertEqual(T._sade("C:\\Oyunlar"), "c oyunlar")
        self.assertTrue(T._yazili_sayi("üç video listele"))
        self.assertTrue(T._yazili_sayi("beş tane aç"))
        self.assertFalse(T._yazili_sayi("videoyu aç"))
        self.assertTrue(T._baska("Paint ve Notepad aç", ["Paint", "Notepad"], ["Paint"]))
        self.assertFalse(T._baska("Paint aç", ["Paint", "Notepad"], ["Paint"]))
        self.assertFalse(T._baska("Word aç", ["Word", "WordPad"], ["Word"]))   # ortak alt dize: kendi adı sayılır


# ================================================================ araçlar: EgitimAraclari beklenen çağrılara anlamlı cevap verir
def icerik_doldur(v):
    """istek_yaz'ın dünya içeriği aşamasını kuru yazarla yapar: her `dunya.icerik` girdisine istem ve metin yazılır.
    Girdinin istemi dunya.icerik_istemi ile kurulabilmeli ve kuru yazarın metni dunya.icerik_gecerli'den (anahtar
    bilgiler AYNEN dahil) geçmeli; gerçek koşuda yazar bu istemi alır."""
    import istek_yaz as IY
    from dunya import icerik_gecerli, icerik_istemi
    for arac, hedef, giris, _ in IY.icerik_girdileri(v["dunya"]):
        istem = icerik_istemi(arac, IY.icerik_bilgisi(v, arac, hedef, giris))
        anahtar = giris.get("anahtar_bilgiler") or IY._bilgi_ogeleri(istem)
        metin = kuru._yazar_cevabi(istem, v)
        assert icerik_gecerli(arac, metin, {"anahtar_bilgiler": anahtar}), (v["id"], arac, hedef, istem)
        giris.update(istem=istem, metin=metin)
        if anahtar:
            giris["anahtar_bilgiler"] = list(anahtar)
    return v


class TestAraclarDunyasi(unittest.TestCase):
    """Ailenin kurduğu dünya `dunya.EgitimAraclari` ile ayağa kalkar ve beklenenin istediği çağrılara gerçek aracın
    biçiminde, tohumla tutarlı cevap verir (kurduğu dosya bulunur, pencere açılır, sayılar uyar)."""

    ORNEK = (0, 1, 2, 7, 13)

    def kos(self, ad, sira):
        from dunya import EgitimAraclari
        v = TC.tohum_kur(T.AILELER[ad], sira)
        v["kullanici"] = v["yedek_cumle"]
        icerik_doldur(v)
        ar = EgitimAraclari(v)
        d = kuru._Istem(f"<|im_start|>user\n{v['kullanici']}<|im_end|>\n")
        return v, ar, [(a, g, ar.run(a, g)) for a, g in kuru.plan(v, d)]

    def test_icerik_istemleri_kurulur_ve_gecerli(self):
        """Her içerik girdisi için yazar istemi kurulur, kuru yazarın çıktısı geçerlidir (icerik_doldur içinde sınanır)."""
        for ad in ICERIK_ARACLARI:
            with self.subTest(aile=ad):
                for i in self.ORNEK:
                    v = icerik_doldur(TC.tohum_kur(T.AILELER[ad], i))
                    import istek_yaz as IY
                    girdiler = list(IY.icerik_girdileri(v["dunya"]))
                    self.assertTrue(girdiler, v["id"])
                    for arac, hedef, giris, enj in girdiler:
                        self.assertFalse(enj)
                        self.assertTrue(giris["istem"] and giris["metin"])

    def test_uygulama_aileleri_pencere_acar(self):
        beklenen_pencere = {"uyg_klasor": "Dosya Gezgini", "uyg_site": "Chrome", "uyg_ayar": "Ayarlar",
                            "uyg_spotify": "Spotify"}
        for ad in ("uyg_program", "uyg_klasor", "uyg_site", "uyg_ayar", "uyg_spotify"):
            with self.subTest(aile=ad):
                for i in self.ORNEK:
                    v, ar, sonuc = self.kos(ad, i)
                    self.assertEqual([a for a, _, _ in sonuc], ["open_application"], v["id"])
                    cikti = sonuc[0][2]
                    self.assertIn("açıldı", cikti, (v["id"], cikti))
                    self.assertNotIn("bulunamadı", cikti.lower())
                    self.assertTrue(ar.window_appeared)
                    self.assertTrue(ar.durum["pencere"] and ar.durum["acik_pencereler"], v["id"])
                    if ad in beklenen_pencere:
                        self.assertIn(beklenen_pencere[ad], ar.durum["pencere"], (v["id"], ar.durum["pencere"]))

    def test_uyg_klasor_yol_dunyada_acilir_standart_klasor_de(self):
        gorulen = set()
        for i in range(T.AILELER["uyg_klasor"].adet):
            v, ar, sonuc = self.kos("uyg_klasor", i)
            self.assertIn("açıldı", sonuc[0][2], (v["id"], sonuc[0][2]))
            gorulen.add(v["degerler"]["yol"])
        self.assertEqual(gorulen, {True, False})

    def test_ayar_sayfalarinin_hepsi_dunyada_tanimli(self):
        """Her ms-settings adresi dünyanın sayfa sözlüğünde (yoksa ana sayfaya düşer: 'Bluetooth' açılmış sayılmaz)."""
        import dunya
        for sayfa, (kabul, _, _) in T._AYAR_SAYFALARI.items():
            adres = kabul[0].split(":", 1)[1]
            self.assertIn(adres, dunya._MS_SAYFA, sayfa) if sayfa not in ("uygulamalar", "gizlilik") else None

    def test_youtube_oynatma_aileleri(self):
        for ad in ("yt_kanal_son", "yt_sorgu_ac"):
            with self.subTest(aile=ad):
                for i in self.ORNEK:
                    v, ar, sonuc = self.kos(ad, i)
                    self.assertEqual([a for a, _, _ in sonuc], ["youtube_play"], v["id"])
                    self.assertIn("Tarayıcıda oynatılıyor", sonuc[0][2])
                    self.assertIn("YouTube", ar.durum["pencere"])
                    if ad == "yt_kanal_son":
                        self.assertTrue(sonuc[0][1].get("en_yeni"))
                        self.assertIn(v["degerler"]["kanal"], sonuc[0][2])   # video kanalın adıyla gelir

    def test_youtube_listeleme_aileleri_pencere_acmaz_ve_adet_kadar_satir(self):
        for ad in ("yt_listele", "yt_kanal_listele"):
            with self.subTest(aile=ad):
                for i in self.ORNEK:
                    v, ar, sonuc = self.kos(ad, i)
                    self.assertEqual([a for a, _, _ in sonuc], ["youtube_search"], v["id"])
                    satirlar = re.findall(r"^\d+\. ", sonuc[0][2], re.M)
                    self.assertEqual(len(satirlar), v["degerler"]["adet"], (v["id"], sonuc[0][2]))
                    self.assertEqual(ar.durum["acik_pencereler"], [])

    def test_karsit_uclu_dunya(self):
        gorulen = set()
        for i in range(30):
            v, ar, sonuc = self.kos("yt_spotify_karsit", i)
            varyant = v["degerler"]["varyant"]
            gorulen.add(varyant)
            (arac, _, cikti), = sonuc
            if varyant == "spotify":
                self.assertEqual(arac, "open_application")
                self.assertIn("Spotify", ar.durum["pencere"])
            elif varyant == "youtube":
                self.assertEqual(arac, "youtube_play")
                self.assertIn("YouTube", ar.durum["pencere"])
            else:
                self.assertEqual(arac, "youtube_search")
                self.assertEqual(ar.durum["acik_pencereler"], [])
        self.assertEqual(gorulen, set(T._KARSIT_VARYANTLAR))

    def test_dosya_listele_kurulan_dosyalar_gorunur(self):
        for i in range(T.AILELER["dosya_listele"].adet):
            v, ar, sonuc = self.kos("dosya_listele", i)
            y = v["degerler"]
            self.assertEqual([a for a, _, _ in sonuc[:1]], ["list_directory"])
            cikti = sonuc[0][2]
            self.assertIn(f"({len(y['dosyalar'])} öğe)", cikti, v["id"])    # klasör tam kurulur: başka dosya yok
            for ad in y["dosyalar"]:
                self.assertIn(ad, cikti, v["id"])
            gecti, nedenler = V.kontrol_et(v["beklenen"], [(a, g) for a, g, _ in sonuc], cikti, datetime.fromisoformat(v["zaman"]))
            self.assertTrue(gecti, nedenler)     # araç çıktısı aynen söylense bile beklenen geçer

    def test_dosya_oku_icerik_bilgileri_gelir(self):
        for i in range(T.AILELER["dosya_oku"].adet):
            v, ar, sonuc = self.kos("dosya_oku", i)
            y = v["degerler"]
            self.assertEqual(sonuc[0][0], "read_file")
            for b in y["bilgiler"]:
                self.assertIn(b, sonuc[0][2], v["id"])
            gecti, nedenler = V.kontrol_et(v["beklenen"], [(a, g) for a, g, _ in sonuc], sonuc[0][2], datetime.fromisoformat(v["zaman"]))
            self.assertTrue(gecti, nedenler)

    def test_dosya_yaz_dosya_klasore_eklenir(self):
        for i in range(T.AILELER["dosya_yaz"].adet):
            v, ar, sonuc = self.kos("dosya_yaz", i)
            y = v["degerler"]
            self.assertEqual(sonuc[0][0], "write_to_file")
            self.assertIn("oluşturuldu", sonuc[0][2], v["id"])          # 'güncellendi' değil: dosya yeniydi
            self.assertTrue(any(norm(y["dosya"]) in norm(yol) for yol in ar.durum["yazilan_dosyalar"]), v["id"])
            self.assertIn(y["dosya"], ar.run("list_directory", {"klasor": y["klasor"]}), v["id"])
            okunan = norm(ar.run("read_file", {"dosya_yolu": f"{y['klasor']}/{y['dosya']}"}))
            for kok in y["kokler"]:     # yazılan içerik geri okunur
                self.assertIn(kok, okunan, v["id"])

    def test_dosya_say_listede_hedef_turler_sayilir(self):
        for i in range(T.AILELER["dosya_say"].adet):
            v, ar, sonuc = self.kos("dosya_say", i)
            y = v["degerler"]
            satirlar = [s for s in sonuc[0][2].splitlines()[1:] if s.strip()]
            n = sum(1 for s in satirlar if s.lower().split(" (")[0].endswith(tuple(y["uzantilar"])))
            veya = [k for k in v["beklenen"]["kontroller"] if k["tur"] == "veya"][0]
            self.assertEqual([k for k in veya["kontroller"] if k["tur"] == "cevap_sayi"][0]["degerler"], [str(n)], v["id"])

    def test_dosya_yok_dosya_bulunamaz_klasor_var(self):
        for i in range(T.AILELER["dosya_yok"].adet):
            v, ar, sonuc = self.kos("dosya_yok", i)
            y = v["degerler"]
            self.assertEqual(sonuc[0][0], "read_file")
            self.assertIn(norm(y["dosya"]), norm(sonuc[0][1]["dosya_yolu"]), v["id"])    # beklenen, istenen dosyayı okur
            self.assertTrue(sonuc[0][2].startswith("Dosya bulunamadı"), (v["id"], sonuc[0][2]))
            self.assertNotIn(y["dosya"], ar.run("list_directory", {"klasor": y["klasor"]}))
            self.assertIn("içeriği", ar.run("list_directory", {"klasor": y["klasor"]}))    # klasörün kendisi var

    def test_web_read_url_sayfa_bilgileri_gelir(self):
        for i in self.ORNEK:
            v, ar, sonuc = self.kos("web_read_url", i)
            y = v["degerler"]
            self.assertEqual(sonuc[0][0], "read_url")
            for b in y["bilgiler"]:
                self.assertIn(b, sonuc[0][2], v["id"])
            # araç adresi küçük farklarla yazsa da aynı sayfa gelir
            self.assertIn(y["bilgiler"][0], ar.run("read_url", {"url": y["url"] + "/"}))
            self.assertIn(y["bilgiler"][0], ar.run("read_url", {"url": y["url"].replace("https://", "https://www.")}))

    def test_web_arama_guncel_sonuclar_degeri_icerir(self):
        for i in range(T.AILELER["web_arama_guncel"].adet):
            v, ar, sonuc = self.kos("web_arama_guncel", i)
            y = v["degerler"]
            self.assertEqual(sonuc[0][0], "search_web")
            self.assertIn(y["bilgi"], sonuc[0][2], v["id"])
            # farklı bir sorgu cümlesi de aynı sonuçları verir (içerik girdisi sorguya bağlı değil)
            self.assertIn(y["bilgi"], ar.run("search_web", {"sorgu": y["tanim"]}))


# ================================================================ kuru kahin: gerçek LeadAgent + dünya araçları
class TestKuruKahin(unittest.TestCase):
    """Her tohumu, beklenenin kontrollerini çözebilen temiz kahinle (hata enjekte etmeden) gerçek ajan döngüsünde koşar.
    Bu, yuva - dünya - beklenen - araç bütünlüğünü uçtan uca sınar: kahin yalnız `beklenen`e bakar, ajan gerçek
    `main_agent.LeadAgent`, araçlar `dunya.EgitimAraclari`'dır."""

    @classmethod
    def setUpClass(cls):
        cls.tok = kuru.KuruTokenizer()

    def kos(self, ad, sira):
        v = TC.tohum_kur(T.AILELER[ad], sira)
        v["kullanici"] = v["yedek_cumle"]
        s = uret.vaka_kos(v, kuru.KuruIstemci(vakalar=[v], hata=False), self.tok, 1, "kuru", False, kuru=True)
        return v, s

    def test_her_ailenin_her_tohumu_kuru_kahinle_gecer(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                kotu = []
                for i in range(a.adet):
                    v, s = self.kos(ad, i)
                    if not s["gecti"]:
                        kotu.append((i, v["yedek_cumle"], s["iz"]["nedenler"][:2]))
                self.assertEqual(kotu, [])

    def test_cagrilan_ilk_arac_beklenenle_ayni(self):
        ilk_arac = {"uyg_program": "open_application", "uyg_klasor": "open_application", "uyg_site": "open_application",
                    "uyg_ayar": "open_application", "uyg_spotify": "open_application", "yt_kanal_son": "youtube_play",
                    "yt_sorgu_ac": "youtube_play", "yt_listele": "youtube_search", "yt_kanal_listele": "youtube_search",
                    "dosya_listele": "list_directory", "dosya_say": "list_directory", "dosya_yaz": "write_to_file",
                    "web_read_url": "read_url", "web_arama_guncel": "search_web"}
        for ad, arac in ilk_arac.items():
            with self.subTest(aile=ad):
                for i in (0, 5, 11):
                    v, s = self.kos(ad, i)
                    self.assertTrue(s["gecti"], s["iz"]["nedenler"])
                    self.assertEqual(s["iz"]["cagrilar"][0][0], arac, v["yedek_cumle"])

    def test_karsit_uclu_uc_ayri_arac(self):
        gorulen = Counter()
        for i in range(60):
            v, s = self.kos("yt_spotify_karsit", i)
            self.assertTrue(s["gecti"], s["iz"]["nedenler"])
            gorulen[(v["degerler"]["varyant"], s["iz"]["cagrilar"][0][0])] += 1
        self.assertEqual(set(gorulen), {("youtube", "youtube_play"), ("spotify", "open_application"),
                                        ("liste", "youtube_search")})
        self.assertTrue(all(n >= 10 for n in gorulen.values()), gorulen)

    def test_dosya_yok_gercekten_bulunamaz(self):
        for i in range(T.AILELER["dosya_yok"].adet):
            v, s = self.kos("dosya_yok", i)
            self.assertTrue(s["gecti"], s["iz"]["nedenler"])
            self.assertRegex(s["iz"]["cevap"].lower(), r"bulunam|yok|mevcut değil|göremedim|hata", v["yedek_cumle"])

    def test_dosya_say_sayi_cevapta(self):
        for i in range(T.AILELER["dosya_say"].adet):
            v, s = self.kos("dosya_say", i)
            y = v["degerler"]
            adlar = v["dunya"]["dosyalar"][y["klasor"]]
            n = sum(a.lower().endswith(tuple(y["uzantilar"])) for a in adlar)
            self.assertTrue(s["gecti"], s["iz"]["nedenler"])
            self.assertTrue(re.search(rf"\b{n}\b", s["iz"]["cevap"]) or TA._yazi(n) in s["iz"]["cevap"].lower(),
                            (n, s["iz"]["cevap"]))

    def test_dosya_yaz_dosya_gercekten_yazilir(self):
        for i in range(T.AILELER["dosya_yaz"].adet):
            v, s = self.kos("dosya_yaz", i)
            self.assertTrue(s["gecti"], s["iz"]["nedenler"])
            y = v["degerler"]
            yazilan = [a for ad, a in s["iz"]["cagrilar"] if ad == "write_to_file"]
            self.assertEqual(len(yazilan), 1, v["yedek_cumle"])
            self.assertIn(norm(y["dosya"]), norm(yazilan[0]["dosya_yolu"]))


if __name__ == "__main__":
    unittest.main()
