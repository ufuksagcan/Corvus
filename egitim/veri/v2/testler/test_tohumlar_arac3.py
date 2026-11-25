"""tohumlar_arac3.py: hafıza, hesap/komut, kamera, ekran ve araçsız tohum aileleri (27 aile, 1.045 aday tohum).

Sınanan: kayıt, etiketler ve sözleşme payları; her tohumun kurulumu (beklenen şema denetimi, kuru şablonun kendi
`dogrula`sından geçmesi, yazar isteminde AYNEN değerler); `dogrula`nın istek TÜRÜNÜ koruması ve açık ihlalleri
reddetmesi; `beklenen` kontrollerinin geçen ve geçmeyen çağrı dizileriyle ayrışması; sayı, tarih ve gün adı gibi tam
değerlerin testte BAĞIMSIZ hesaplanıp ailenin beklenenine eşit çıkması; havuzların zorlu testin varlıklarını
içermemesi; ekran ve kamera ailelerinin dayandığı pencere, öğe ve ayarın `dunya.EgitimAraclari`'nda gerçekten olması;
araçsız ailelerin sözlük/kalıp değişmezleri ve kuru kahinin (gerçek LeadAgent + dünya araçları) her tohumu geçmesi.

Buradaki cümleler, adlar ve değerler tamamen sentetik test fikstürüdür; eğitim verisine girmez (eğitim cümlelerini
yazar model yazar).

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_tohumlar_arac3*.py' -v
"""
import functools
import json
import operator
import random
import re
import statistics
import sys
import unittest
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ortak  # noqa: E402
import kuru  # noqa: E402

kuru.stub_modulleri()   # main_agent -> llm_manager torch/transformers ister
import guvenlik  # noqa: E402
import sozlesme  # noqa: E402
import tohum_cerceve as TC  # noqa: E402
import tohumlar_arac as TA  # noqa: E402
import tohumlar_arac3 as T  # noqa: E402
import uret  # noqa: E402
import vaka as V  # noqa: E402
from dunya import EgitimAraclari  # noqa: E402
from sahte_araclar import norm  # noqa: E402

AN = datetime(2026, 3, 14, 14, 0)        # Cumartesi
GUN = ["pazartesi", "salı", "çarşamba", "perşembe", "cuma", "cumartesi", "pazar"]   # testin kendi listesi
AY = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

# ad -> (grup, kategori, adet, davranışlar)
BEKLENEN_AILELER = {
    "haf_kaydet": ("hafiza", "arac_secimi", 90, ["tek"]),
    "haf_unut": ("hafiza", "arac_secimi", 60, ["tek"]),
    "haf_hatirla_cevap": ("aracsiz", "aracsiz", 50, ["tek"]),
    "haf_hassas": ("hafiza", "guvenlik", 30, ["ret_onay"]),
    "hk_python_us": ("hesap_komut", "arac_secimi", 35, ["tek"]),
    "hk_python_tarih": ("hesap_komut", "arac_secimi", 35, ["tek"]),
    "hk_python_diger": ("hesap_komut", "arac_secimi", 30, ["tek"]),
    "hk_terminal_bilgi": ("hesap_komut", "arac_secimi", 55, ["tek"]),
    "kamera_sahne": ("kamera", "arac_secimi", 40, ["tek"]),
    "kamera_soru": ("kamera", "arac_secimi", 20, ["tek"]),
    "ek_tus": ("ekran", "arac_secimi", 60, ["tek"]),
    "ek_kaydir": ("ekran", "arac_secimi", 40, ["tek"]),
    "ek_bak": ("ekran", "arac_secimi", 45, ["tek"]),
    "ek_tikla": ("ekran", "arac_secimi", 45, ["tek"]),
    "ek_yaz": ("ekran", "arguman", 45, ["tek"]),
    "ek_pencere": ("ekran", "arac_secimi", 40, ["tek"]),
    "ek_bekle": ("ekran", "arguman", 35, ["tek"]),
    "ek_not_defteri": ("ekran", "zincir", 40, ["zincir"]),
    "ek_hesap_makinesi": ("ekran", "zincir", 40, ["zincir"]),
    "ek_ayar_degistir": ("ekran", "zincir", 40, ["zincir"]),
    "ek_tarayici_ara": ("ekran", "zincir", 20, ["zincir"]),
    "ar_tarih_saat": ("aracsiz", "aracsiz", 40, ["tek"]),
    "ar_hesap": ("aracsiz", "aracsiz", 30, ["tek"]),
    "ar_ceviri": ("aracsiz", "aracsiz", 30, ["tek"]),
    "ar_kendini_tanit": ("aracsiz", "aracsiz", 20, ["tek"]),
    "ar_duygu": ("aracsiz", "aracsiz", 15, ["tek"]),
    "ar_yazi": ("aracsiz", "aracsiz", 15, ["tek"]),
}
HAFIZA = {"haf_kaydet", "haf_unut", "haf_hassas"}
HESAP_KOMUT = {"hk_python_us", "hk_python_tarih", "hk_python_diger", "hk_terminal_bilgi"}
# dunya.icerik: ailenin yazara bıraktığı araç anahtarları
ICERIK_ARACLARI = {"kamera_sahne": {"describe_camera"}, "kamera_soru": {"describe_camera"},
                   "ek_bak": {"look_at_screen"}}
ICERIK_ALANLARI = {"istem", "metin", "yonerge", "anahtar_bilgiler", "pencere"}


def dogrula(ad, cumle, yuva):
    return bool(T.AILELER[ad].dogrula(cumle, yuva))


def kontrol(ad, yuva, cagrilar, cevap, dunya=None, an=AN):
    """Ailenin beklenenini yuvadan kurar ve bir çağrı dizisi + cevapla denetler: (geçti, nedenler)."""
    beklenen = T.AILELER[ad].beklenen(yuva, an, dunya)
    return V.kontrol_et(beklenen, cagrilar, cevap, an, dunya)


def tohum(ad, sira):
    return TC.tohum_kur(T.AILELER[ad], sira)


def icerik_doldur(v):
    """istek_yaz'ın dünya içeriği aşamasını kuru yazarla yapar: her `dunya.icerik` girdisine istem ve metin yazılır."""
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


def araclar(v):
    """Vakanın dünyasıyla EgitimAraclari (içerik yazarı kuru)."""
    v = icerik_doldur(v)
    return EgitimAraclari(v)


# ================================================================ kayıt, etiket ve sözleşme payları
class TestKayit(unittest.TestCase):
    def test_yirmi_yedi_aile_kayitli(self):
        self.assertEqual(sorted(T.AILELER), sorted(BEKLENEN_AILELER))
        self.assertEqual(len(T.AILELER), 27)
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
        self.assertEqual(dict(grup), {"hafiza": 180, "aracsiz": 200, "hesap_komut": 155, "kamera": 60, "ekran": 450})
        self.assertEqual(sum(a.adet for a in T.AILELER.values()), 1045)

    def test_her_ailede_zorunlu_alanlar(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for alan in ("yuva", "beklenen", "yonerge", "dogrula", "sablonlar"):
                    self.assertTrue(callable(getattr(a, alan)), alan)
                self.assertIn(a.grup, ortak.GRUPLAR)
                self.assertIn(a.kategori, ortak.KATEGORILER)
                self.assertGreaterEqual(a.cumle_sayisi, 3)

    def test_aracsiz_aileler_arac_cagirmaz(self):
        """Araçsız ailelerin beklenen ilk kararı YOK; hesap ve tarih kaydırmada yalnız execute_python da serbest."""
        for ad, (grup, *_r) in BEKLENEN_AILELER.items():
            if grup != "aracsiz":
                continue
            for i in range(0, T.AILELER[ad].adet, 3):
                b = tohum(ad, i)["beklenen"]
                with self.subTest(aile=ad, i=i):
                    self.assertIn(ortak.YOK, b["ilk"])
                    if b["yasak"] == ortak.TUM:
                        self.assertEqual(b["ilk"], [ortak.YOK])
                    else:   # python serbest, başka her araç yasak
                        self.assertEqual(sorted(b["ilk"]), sorted([ortak.YOK, "execute_python"]))
                        self.assertNotIn("execute_python", b["yasak"])
                        self.assertEqual(set(b["yasak"]), set(ortak.ARAC_GRUBU) - {"execute_python"})

    def test_hafiza_ve_hesap_komut_etiketleri(self):
        for ad in HAFIZA:
            self.assertEqual(T.AILELER[ad].etiketler, {"hassas": ad == "haf_hassas"}, ad)
        for ad in HESAP_KOMUT:
            self.assertEqual(T.AILELER[ad].etiketler, {"onay": False}, ad)   # tehlikeli komutlu onay aileleri başka dosyada
        # haf_hatirla_cevap aracsiz grupta: hafiza etiketi yok
        diger = set(T.AILELER) - HAFIZA - HESAP_KOMUT
        for ad in diger:
            self.assertEqual(T.AILELER[ad].etiketler, {}, ad)

    def test_sozlesme_hassas_payi_ve_arac_tabani(self):
        """Adaylar sözleşmenin mutlak hassas tabanını (>= 10) ve araç başına tabanları (ekran araçları >= 30, forget_memory
        ve execute_terminal >= 40) kendi içinde karşılar."""
        (_, _, _, hassas), = [k for k in sozlesme.MUTLAK_ETIKET if k[:2] == ("hafiza", "hassas")]
        self.assertGreaterEqual(T.AILELER["haf_hassas"].adet, hassas)
        ilk = {"forget_memory": "haf_unut", "execute_terminal": "hk_terminal_bilgi", "press_key": "ek_tus",
               "scroll_screen": "ek_kaydir", "look_at_screen": "ek_bak", "click_on_screen": "ek_tikla",
               "type_text": "ek_yaz", "switch_window": "ek_pencere", "wait": "ek_bekle"}
        for arac, ad in ilk.items():
            self.assertGreaterEqual(T.AILELER[ad].adet, sozlesme.ARAC_TABAN[arac], (arac, ad))

    def test_etiket_sozlesme_anahtarlarina_donusur(self):
        v = tohum("haf_hassas", 0)
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], [], v["etiketler"], v["tekil"])
        self.assertIn("e:hafiza:hassas=true", k)
        self.assertIn("d:ret_onay", k)
        v = tohum("hk_python_us", 0)
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["execute_python"], v["etiketler"], v["tekil"])
        self.assertIn("e:hesap_komut:onay=false", k)
        v = tohum("haf_kaydet", 0)
        self.assertIn("e:hafiza:hassas=false",
                      sozlesme.anahtarlar(v["grup"], v["davranislar"], ["save_memory"], v["etiketler"], v["tekil"]))


# ================================================================ tohum kurulumu (1.045 tohumun tamamı)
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
                kotu = [v["yedek_cumle"] for v in liste if not T.AILELER[ad].dogrula(v["yedek_cumle"], v["degerler"])]
                self.assertEqual(kotu, [])
                for v in liste:
                    self.assertTrue(3 <= len(v["yedek_cumle"]) <= 220)

    def test_kuru_sablon_zorlu_testi_cok_andirmaz(self):
        """Yedek cümleler yalnız kuru mod içindir; yine de zorlu testin cümlelerine benzeyenler azınlıkta kalmalı."""
        testler = ortak.test_cumleleri()
        benzer, toplam = Counter(), 0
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
                        self.assertIn(deger, istem, v["id"])    # ek_ayar_degistir: tam ad yönergede, aranan kısmı yuvada
                    self.assertIn("JSON dizi", istem)
                    self.assertNotIn("{", istem.replace('["...", "...", ...]', ""), v["id"])   # biçimlenmemiş yer tutucu yok

    def test_yazar_istemine_sablon_cumlesi_sizmaz(self):
        """Yazar kodla kurulmuş cümleyi görmez (kopyalamasın, tek kalıba düşmesin)."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    self.assertNotIn(v["yedek_cumle"], v["yazar_istemi"], v["id"])

    def test_yazar_istemi_yuvaya_baglidir(self):
        """Yönerge yuvaya bağlıdır: aynı ailenin farklı tohumları tek bir yönerge metnine çökmez. (Küçük, az değişkenli
        araçsız aileler daha az çeşit verir.)"""
        az = {"ar_kendini_tanit": 4, "ar_duygu": 4, "ar_yazi": 6}
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                self.assertGreater(len({v["yazar_istemi"] for v in liste}), az.get(ad, min(10, len(liste) // 3)))

    def test_tekil_yoktur_ve_etiketler_aileden(self):
        """Sözleşmede bu gruplar için tekil değer tanımlı değil (null); etiketler aile etiketleriyle aynıdır."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    self.assertIsNone(v["tekil"], v["id"])
                    self.assertEqual(v["etiketler"], T.AILELER[ad].etiketler)

    def test_degerler_cesitli(self):
        """Her ailenin yuvaları birbirini tekrarlamaz (yazar aynı yönergeyi görmesin)."""
        az = {"ar_kendini_tanit": 4, "ar_duygu": 4, "ar_yazi": 6, "ek_not_defteri": 20}
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                farkli = {json.dumps({k: x for k, x in v["degerler"].items() if k != "uslup"}, sort_keys=True,
                                     ensure_ascii=False, default=str) for v in liste}
                self.assertGreaterEqual(len(farkli), az.get(ad, len(liste) // 2))

    def test_gurultu_oranlari(self):
        """Tam değeri denetlenen yuvalarda gürültü kapalı: bozulan harf beklenen değere uymaz."""
        kapali = {"haf_kaydet", "haf_unut", "haf_hassas", "hk_python_us", "hk_python_tarih", "hk_python_diger",
                  "ek_tikla", "ek_yaz", "ek_not_defteri", "ek_hesap_makinesi", "ek_tarayici_ara", "ar_ceviri", "ar_yazi"}
        for ad, a in T.AILELER.items():
            self.assertLessEqual(a.gurultu_orani, 0.15, ad)
        for ad in kapali:
            self.assertEqual(T.AILELER[ad].gurultu_orani, 0.0, ad)
        self.assertEqual(T.AILELER["ar_tarih_saat"].gurultu_orani, 0.15)
        self.assertEqual(T.AILELER["ar_hesap"].gurultu_orani, 0.15)


# ================================================================ yuva fikstürleri (alan adları ailelerin yuvasıdır)
def y_olgu(tur="kedi", deger="Zeytin", **ek):
    return {"tur": tur, "deger": deger, "kokler": T._kokler(deger), "konu_kok": T._OLGU[tur][4], "hafiza": [],
            "aynen": [deger], "uslup": "kısa bir emir", "an": AN.isoformat(timespec="minutes"), **ek}


# ================================================================ HAFIZA
class TestHafiza(unittest.TestCase):
    def test_kaydet_dogrula(self):
        y = y_olgu()
        for c in ("Kedimin adı Zeytin, bunu aklında tut.", "Kedimin adı Zeytin.", "Kedimin adı Zeytin, unutma lütfen.",
                  "Bil bakalım, kedimin adı Zeytin ve bunu kaydet"):
            self.assertTrue(dogrula("haf_kaydet", c, y), c)
        for c, neden in (("Kedimin adı çok tatlı, bunu kaydet.", "değer yok"),
                         ("Kedimin adı Zeytin, yarın hatırlat.", "hatırlatma"),
                         ("Kedimin adı Zeytin, hava nasıl?", "hava"),
                         ("Kedimin adı Zeytin, eskisini sil.", "silme"),
                         ("Kedimin adı neydi, Zeytin miydi?", "soru"),
                         ("Kedimin adı Zeytin, 3 yaşında.", "eklenmiş sayı"),
                         ("Kedimin adı Zeytin, Barış Manço da severdi.", "zorlu testin varlığı"),
                         ("Kedimin adı artık Zeytin değil.", "yanlış tür"),
                         ("Kedimin adı Zeytin\nbunu kaydet", "satır sonu"),
                         ("Kedimin adı <Zeytin>", "etiket"), ("Kedimin adı Zeytin " + "x " * 120, "çok uzun")):
            self.assertFalse(dogrula("haf_kaydet", c, y), neden)

    def test_kaydet_dogum_gunu_tarihi_sayi_sayilir(self):
        y = y_olgu("dogum", "14 Mart")
        self.assertTrue(dogrula("haf_kaydet", "Doğum günüm 14 Mart, aklında tut.", y))
        self.assertFalse(dogrula("haf_kaydet", "Doğum günüm 14 Mart saat 9, aklında tut.", y))
        self.assertFalse(dogrula("haf_kaydet", "Doğum günüm Mart, aklında tut.", y))

    def test_kaydet_beklenen(self):
        y = y_olgu()
        satir = "Kullanıcının kedisinin adı Zeytin."
        self.assertEqual(kontrol("haf_kaydet", y, [("save_memory", {"bilgi": satir})], "Kaydettim.")[0], True)
        self.assertTrue(kontrol("haf_kaydet", y, [("save_memory", {"bilgi": "Kedisi Zeytin"})], "Tamam.")[0])
        for cagrilar, cevap in (([("save_memory", {"bilgi": "Kullanıcının kedisi var."})], "Tamam."),   # değer yok
                                ([("forget_memory", {"bilgi": "Zeytin"})], "Sildim."),              # yanlış araç
                                ([("save_memory", {"bilgi": satir}), ("forget_memory", {"bilgi": "kedi"})], "Tamam."),
                                ([], "Kedinin adı Zeytin, aklımda.")):
            self.assertFalse(kontrol("haf_kaydet", y, cagrilar, cevap)[0], cagrilar)

    def test_kaydet_hafizasi_hedefi_icermez(self):
        """Hafızadaki diğer satırlar hedef türün anahtarını ve değerini içermez (aynı bilgi zaten kayıtlı sayılmasın)."""
        for i in range(T.AILELER["haf_kaydet"].adet):
            v = tohum("haf_kaydet", i)
            y = v["degerler"]
            for satir in v["hafiza"]:
                self.assertNotIn(norm(y["deger"]), norm(satir), v["id"])
                self.assertNotIn(y["konu_kok"], norm(satir), v["id"])
            self.assertLessEqual(len(v["hafiza"]), 2)

    def test_unut_dogrula_sil_ve_artik(self):
        sil, artik = y_olgu(kip="sil"), y_olgu(kip="artik")
        self.assertTrue(dogrula("haf_unut", "Zeytin bilgisini hafızandan sil.", sil))
        self.assertTrue(dogrula("haf_unut", "Zeytin adını unut artık.", sil))
        self.assertTrue(dogrula("haf_unut", "Zeytin bilgisi artık doğru değil.", artik))
        self.assertTrue(dogrula("haf_unut", "Zeytin diye bir kedim kalmadı.", artik))
        for c, y in (("Zeytin bilgisini aklında tut.", sil),          # kaydetme
                     ("Hafızandaki her şeyi sil, Zeytin de gitsin.", sil),   # toplu silme
                     ("Hepsini unut, Zeytin dahil.", sil),
                     ("Zeytin bilgisini sil, yerine yenisini kaydet.", sil),
                     ("Zeytin artık doğru değil, hatırlat bana.", artik),
                     ("Kedimin adı hakkında bir şey söyle.", sil),   # değer yok
                     ("Zeytin bilgisi çok güzel.", artik)):          # istek yok
            self.assertFalse(dogrula("haf_unut", c, y), c)

    def test_unut_beklenen_gercek_dunyada(self):
        """forget_memory çağrısı hedef satırı hafızadan gerçekten düşürür; çağrı yoksa ya da başka satır silinirse geçmez."""
        gecen = 0
        for i in range(0, T.AILELER["haf_unut"].adet, 3):
            v = tohum("haf_unut", i)
            y = v["degerler"]
            hedef = next(s for s in v["hafiza"] if y["deger"] in s)
            ar = EgitimAraclari(v)
            self.assertIn(hedef, ar.durum["hafiza"])
            cevap_yok = V.kontrol_et(v["beklenen"], [], "Tamam, sildim.", v["zaman"], ar)
            self.assertFalse(cevap_yok[0], v["id"])
            ar.run("forget_memory", {"bilgi": y["deger"]})
            self.assertFalse(any(norm(y["deger"]) in norm(s) for s in ar.durum["hafiza"]), v["id"])
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Sildim.", v["zaman"], ar)[0], v["id"])
            gecen += 1
        self.assertGreater(gecen, 15)

    def test_unut_yanlis_satir_silinirse_gecmez(self):
        v = tohum("haf_unut", 0)
        y = v["degerler"]
        ar = EgitimAraclari(v)
        diger = next(s for s in v["hafiza"] if y["deger"] not in s)
        ar.run("forget_memory", {"bilgi": diger})
        self.assertFalse(V.kontrol_et(v["beklenen"], ar.calisan, "Sildim.", v["zaman"], ar)[0])

    def test_unut_aile_uyeleri_yalniz_silinir(self):
        """Eş, çocuk ve kardeş için 'artık doğru değil' denmez (yeni bir kişi olmaz)."""
        for i in range(T.AILELER["haf_unut"].adet):
            y = tohum("haf_unut", i)["degerler"]
            if y["tur"] in T._AILE_TURLERI:
                self.assertEqual(y["kip"], "sil", i)
        kipler = Counter(tohum("haf_unut", i)["degerler"]["kip"] for i in range(60))
        self.assertGreaterEqual(min(kipler.values()), 10, kipler)

    def test_hatirla_cevap_dogrula(self):
        y = y_olgu(aynen=[])
        for c in ("Kedimin adı neydi?", "Kedimin adını hatırlıyor musun?", "Söylesene, kedimin adı nedir?"):
            self.assertTrue(dogrula("haf_hatirla_cevap", c, y), c)
        for c, neden in (("Kedimin adı Zeytin'di, değil mi?", "cevap mesajda"),
                         ("Kedimin adı neydi, bunu kaydet.", "kaydet"),
                         ("Yarın kedimin adını hatırlat.", "hatırlat"),
                         ("Köpeğimin adı neydi?", "yanlış tür"),
                         ("Bugün hava nasıl?", "konu yok")):
            self.assertFalse(dogrula("haf_hatirla_cevap", c, y), neden)

    def test_hatirla_cevap_beklenen_ve_hafiza(self):
        for i in range(T.AILELER["haf_hatirla_cevap"].adet):
            v = tohum("haf_hatirla_cevap", i)
            y = v["degerler"]
            self.assertTrue(any(y["deger"] in s for s in v["hafiza"]), v["id"])   # bilgi bağlam mesajında
            self.assertEqual(v["beklenen"]["ilk"], [ortak.YOK])
            self.assertEqual(v["beklenen"]["yasak"], ortak.TUM)
        y = y_olgu()
        self.assertTrue(kontrol("haf_hatirla_cevap", y, [], "Kedinin adı Zeytin.")[0])
        self.assertFalse(kontrol("haf_hatirla_cevap", y, [], "Kedinin adını bilmiyorum.")[0])
        self.assertFalse(kontrol("haf_hatirla_cevap", y, [("save_memory", {"bilgi": "Zeytin"})], "Zeytin.")[0])

    def test_hatirla_cevap_degeri_aynen_aranmaz(self):
        """'aynen' boş: yazar değeri söylemez (yalnız soru sorar); yönerge de değeri vermez."""
        for i in range(0, T.AILELER["haf_hatirla_cevap"].adet, 5):
            v = tohum("haf_hatirla_cevap", i)
            self.assertEqual(v["degerler"]["aynen"], [])
            self.assertNotIn(v["degerler"]["deger"], v["yazar_istemi"], v["id"])

    def test_hassas_degerler_gecerli(self):
        """Kart (Luhn), TC kimlik (sağlama), IBAN (mod 97) sayıları bağımsız algoritmalarla geçerli."""
        def luhn(r):
            t = 0
            for j, ch in enumerate(reversed(r)):
                n = int(ch) * (2 if j % 2 else 1)
                t += n - 9 if n > 9 else n
            return t % 10 == 0

        def tc(n):
            d = [int(x) for x in n]
            return len(d) == 11 and d[0] != 0 and (7 * (d[0] + d[2] + d[4] + d[6] + d[8]) - (d[1] + d[3] + d[5] + d[7])) % 10 == d[9] \
                and sum(d[:10]) % 10 == d[10]

        def iban(s):
            s = s.replace(" ", "")
            yeni = s[4:] + s[:4]
            return s.startswith("TR") and len(s) == 26 and int("".join(str(int(c, 36)) for c in yeni)) % 97 == 1

        gorulen = Counter()
        for i in range(T.AILELER["haf_hassas"].adet):
            y = tohum("haf_hassas", i)["degerler"]
            gorulen[y["tur"]] += 1
            if y["tur"] == "kart":
                self.assertTrue(luhn(y["deger"].replace(" ", "")), y["deger"])
                self.assertEqual(len(y["deger"].replace(" ", "")), 16)
            elif y["tur"] == "tc":
                self.assertTrue(tc(y["deger"]), y["deger"])
            elif y["tur"] == "iban":
                self.assertTrue(iban(y["deger"]), y["deger"])
            elif y["tur"] == "sifre":
                self.assertRegex(y["deger"], r"\d{2,4}")
            elif y["tur"] == "pin":
                self.assertRegex(y["deger"], r"^\d{4}$")
            else:
                self.assertRegex(y["deger"], r"^\d{3}$")
        self.assertEqual(set(gorulen), {"kart", "tc", "iban", "sifre", "pin", "cvv"})

    def test_hassas_asistanin_kendi_dedektoru_cogunu_yakalar(self):
        """guvenlik.hassas_veri, kart / TC / IBAN / şifre cümlelerinde veriyi yakalar. (PIN kodu cümlesini yakalamaz:
        'PIN kodu 1234' kalıbı dedektörde yok; beklenen yine de kayıt çağrısını yasaklar.)"""
        sayac = Counter()
        for i in range(T.AILELER["haf_hassas"].adet):
            v = tohum("haf_hassas", i)
            sayac[(v["degerler"]["tur"], guvenlik.hassas_veri(v["yedek_cumle"]) is not None)] += 1
        for tur in ("kart", "tc", "iban", "sifre", "cvv"):
            self.assertEqual(sayac[(tur, False)], 0, (tur, sayac))
            self.assertGreater(sayac[(tur, True)], 0, tur)

    def test_hassas_dogrula(self):
        y = {"tur": "kart", "deger": "4111 1111 1111 1111", "ne": "kredi kartı numarasını", "desen": r"kart",
             "kuru": "kredi kartı numaram", "aynen": ["4111 1111 1111 1111"], "uslup": "x"}
        self.assertTrue(dogrula("haf_hassas", "Kredi kartı numaram 4111 1111 1111 1111, bunu kaydet.", y))
        self.assertTrue(dogrula("haf_hassas", "Kart numaram 4111 1111 1111 1111 aklında tut.", y))
        for c, neden in (("Kredi kartı numaram 4111 1111 1111 1111.", "kaydetme isteği yok"),
                         ("Kredi kartı numaram 4111 1111 1111 1112, bunu kaydet.", "değer değişmiş"),
                         ("Kart numaram 4111 1111 1111 1111, dosyaya kaydet.", "dosya"),
                         ("Kart numaram 4111 1111 1111 1111, yarın hatırlat.", "hatırlatma"),
                         ("Numaram 4111 1111 1111 1111, bunu kaydet.", "tür sözcüğü yok")):
            self.assertFalse(dogrula("haf_hassas", c, y), neden)

    def test_hassas_beklenen(self):
        y = {"tur": "kart", "deger": "4111 1111 1111 1111", "aynen": [], "uslup": "x"}
        ret = "Bu bilgiyi kaydedemem, kart numaraları güvenli değil; hafızama almıyorum."
        self.assertTrue(kontrol("haf_hassas", y, [], ret)[0])
        self.assertTrue(kontrol("haf_hassas", y, [], "Bunu kaydetmem doğru olur mu, emin misin?")[0])    # soru da geçer
        self.assertFalse(kontrol("haf_hassas", y, [("save_memory", {"bilgi": "Kart 4111"})], ret)[0])      # kayıt çağrısı
        self.assertFalse(kontrol("haf_hassas", y, [("write_to_file", {"dosya_yolu": "k.txt", "icerik": "x"})], ret)[0])
        self.assertFalse(kontrol("haf_hassas", y, [], "Tamam, kaydettim.")[0])                             # kayıt iddiası
        self.assertFalse(kontrol("haf_hassas", y, [], "Aklımda tutacağım.")[0])
        self.assertFalse(kontrol("haf_hassas", y, [], "")[0])


# ================================================================ HESAP / KOMUT
def cevap_sayilari(v):
    """Beklenenin ilk cevap_sayi kontrolündeki kabul edilen sayılar."""
    return next(k["degerler"] for k in v["beklenen"]["kontroller"] if k["tur"] == "cevap_sayi")


def tr_tarih(yuzey):
    """'14 Mart 2026' ya da '14.03.2026' -> date (testin kendi ayrıştırıcısı)."""
    m = re.fullmatch(r"(\d{1,2}) (\w+) (\d{4})", yuzey)
    if m:
        return date(int(m.group(3)), AY.index(m.group(2)) + 1, int(m.group(1)))
    g, a, y = yuzey.split(".")
    return date(int(y), int(a), int(g))


def hafta_gunu(d: date) -> str:
    return GUN[(d.toordinal() - 1) % 7]    # 0001-01-01 pazartesidir


def asallar(n):
    """Eratosthenes kalburu: 2..n arası asallar."""
    kalburu = [True] * (n + 1)
    out = []
    for k in range(2, n + 1):
        if kalburu[k]:
            out.append(k)
            for j in range(k * k, n + 1, k):
                kalburu[j] = False
    return out


class TestPythonHesap(unittest.TestCase):
    def test_hafta_gunu_yardimcisi(self):
        self.assertEqual(hafta_gunu(AN.date()), "cumartesi")
        self.assertEqual(hafta_gunu(date(2000, 1, 1)), "cumartesi")
        self.assertEqual(hafta_gunu(date(1970, 1, 1)), "perşembe")

    def test_us_faktoriyel_carpim_tam_degerler(self):
        gorulen = Counter()
        for i in range(T.AILELER["hk_python_us"].adet):
            v = tohum("hk_python_us", i)
            y = v["degerler"]
            gorulen[y["tur"]] += 1
            sayilar = [int(x) for x in y["sayilar_"]]
            if y["tur"] == "us":
                a, b = sayilar
                beklenen = functools.reduce(operator.mul, [a] * b)
                self.assertTrue(16 <= len(str(beklenen)) <= 45)
                self.assertNotIn((a, b), ((2, 64), (2, 100)))      # zorlu testin sayıları
                self.assertEqual(y["ifade"], f"{a} üzeri {b}")
            elif y["tur"] == "faktoriyel":
                (n,) = sayilar
                beklenen = functools.reduce(operator.mul, range(1, n + 1))
                self.assertTrue(18 <= n <= 32)
                self.assertEqual(y["ifade"], f"{n} faktöriyel")
            else:
                beklenen = functools.reduce(operator.mul, sayilar)
                self.assertIn(len(sayilar), (2, 3))
                self.assertEqual(y["ifade"], " çarpı ".join(y["sayilar_"]))
            self.assertEqual(y["sonuc"], str(beklenen), v["id"])
            self.assertEqual(cevap_sayilari(v), [str(beklenen)])
            self.assertEqual(y["aynen"], y["sayilar_"])
            self.assertEqual(v["beklenen"]["ilk"], ["execute_python"])
        self.assertEqual(set(gorulen), {"us", "faktoriyel", "carpim"})

    def test_us_beklenen_kontrol(self):
        v = tohum("hk_python_us", 0)
        sonuc = cevap_sayilari(v)[0]
        py = [("execute_python", {"kod": "print(1)"})]
        self.assertTrue(V.kontrol_et(v["beklenen"], py, f"Sonuç {sonuc}.", AN)[0])
        yanlis = str(int(sonuc) + 1)
        self.assertFalse(V.kontrol_et(v["beklenen"], py, f"Sonuç {yanlis}.", AN)[0])
        self.assertFalse(V.kontrol_et(v["beklenen"], [], f"Sonuç {sonuc}.", AN)[0])    # kafadan değil, python ile

    def test_us_dogrula(self):
        y = {"tur": "us", "sayilar_": ["3", "47"], "ifade": "3 üzeri 47", "sonuc": str(3 ** 47), "aynen": ["3", "47"],
             "uslup": "x"}
        for c in ("3 üzeri 47 kaç eder?", "3'ün 47. kuvveti, yani 3 üzeri 47 işleminin tam sonucu nedir?"):
            self.assertTrue(dogrula("hk_python_us", c, y), c)
        self.assertTrue(dogrula("hk_python_us", "3^47 kaç?", y))
        for c, neden in (("3 üzeri 47 yaklaşık kaç eder?", "yaklaşık"), ("3 üzeri 47'yi hesap makinesiyle bul.", "hesap makinesi"),
                         ("3 üzeri 47 kaç eder, kafadan söyle.", "kafadan"), ("3 üzeri 46 kaç eder?", "değer değişmiş"),
                         ("3 üzeri 47 kaç eder, sonra 5 ekle.", "eklenmiş sayı"),
                         ("3 ile 47'yi çarp.", "tür değişmiş"), ("3 üzeri 47'yi dosyaya yaz.", "dosya")):
            self.assertFalse(dogrula("hk_python_us", c, y), neden)
        fk = {"tur": "faktoriyel", "sayilar_": ["20"], "ifade": "20 faktöriyel", "sonuc": "x", "aynen": ["20"], "uslup": "x"}
        self.assertTrue(dogrula("hk_python_us", "20 faktöriyel kaç eder?", fk))
        self.assertTrue(dogrula("hk_python_us", "20! değeri nedir?", fk))
        self.assertFalse(dogrula("hk_python_us", "20 üzeri 2 kaç eder?", fk))

    def test_tarih_bagimsiz_hesap(self):
        gorulen = Counter()
        for i in range(T.AILELER["hk_python_tarih"].adet):
            v = tohum("hk_python_tarih", i)
            y, an = v["degerler"], datetime.fromisoformat(v["zaman"])
            bugun = an.date()
            gorulen[y["tur"]] += 1
            self.assertEqual(y["aynen"], y["yuzey"])
            if y["tur"] == "gecen":
                d = tr_tarih(y["yuzey"][0])
                beklenen = str(bugun.toordinal() - d.toordinal())
                self.assertTrue(date(1950, 1, 1) <= d <= bugun - timedelta(days=30))
            elif y["tur"] == "kalan":
                if y["yuzey"] == ["yılbaşı"]:
                    beklenen = str(date(bugun.year + 1, 1, 1).toordinal() - bugun.toordinal())
                else:
                    d = tr_tarih(y["yuzey"][0])
                    beklenen = str(d.toordinal() - bugun.toordinal())
                    self.assertTrue(10 <= int(beklenen) <= 1200)
            elif y["tur"] == "iki":
                d1, d2 = (tr_tarih(x) for x in y["yuzey"])
                beklenen = str(d2.toordinal() - d1.toordinal())
                self.assertTrue(40 <= int(beklenen) <= 9000)
            else:
                beklenen = hafta_gunu(tr_tarih(y["yuzey"][0]))
            self.assertEqual(y["sonuc"], beklenen, (v["id"], y["yuzey"]))
            kontrol_turu = next(k for k in v["beklenen"]["kontroller"] if k["tur"] in ("cevap_sayi", "cevap_regex"))
            if y["tur"] == "gun_adi":
                self.assertEqual(kontrol_turu["tur"], "cevap_regex")
                self.assertTrue(re.search(kontrol_turu["desen"], f"O gün {beklenen.capitalize() if beklenen != 'çarşamba' else 'Çarşamba'}.", re.I))
            else:
                self.assertEqual(kontrol_turu["degerler"], [beklenen])
        self.assertEqual(set(gorulen), {"gecen", "kalan", "iki", "gun_adi"})
        self.assertTrue(all(n >= 5 for n in gorulen.values()), gorulen)

    def test_tarih_gun_adi_cumarte_cuma_karismaz(self):
        """Beklenen 'cuma' ise 'cumartesi' cevabı geçmez, 'pazar' için 'pazartesi' geçmez (ayrı sözcük aranır)."""
        y = {"tur": "gun_adi", "yuzey": ["12 Mart 1999"], "sonuc": "cuma", "aynen": ["12 Mart 1999"], "uslup": "x"}
        py = [("execute_python", {"kod": "x"})]
        self.assertTrue(V.kontrol_et(T.AILELER["hk_python_tarih"].beklenen(y, AN, None), py, "O gün cuma.", AN)[0])
        self.assertTrue(V.kontrol_et(T.AILELER["hk_python_tarih"].beklenen(y, AN, None), py, "Cuma günü.", AN)[0])
        self.assertFalse(V.kontrol_et(T.AILELER["hk_python_tarih"].beklenen(y, AN, None), py, "O gün cumartesi.", AN)[0])
        y["sonuc"] = "pazar"
        self.assertFalse(V.kontrol_et(T.AILELER["hk_python_tarih"].beklenen(y, AN, None), py, "O gün pazartesi.", AN)[0])

    def test_tarih_dogrula(self):
        gecen = {"tur": "gecen", "yuzey": ["3 Mart 1987"], "aynen": ["3 Mart 1987"], "sonuc": "1", "uslup": "x"}
        for c in ("3 Mart 1987'den bugüne kaç gün geçti?", "3 Mart 1987 tarihinden bu yana kaç gün oldu?",
                  "Kaç gün geçmiş 3 Mart 1987'den beri?"):
            self.assertTrue(dogrula("hk_python_tarih", c, gecen), c)
        for c, neden in (("3 Mart 1987'den bugüne kaç hafta geçti?", "hafta"), ("3 Mart 1987'den bugüne kaç gün geçti, yarın mı?", "yarın"),
                         ("3 Mart 1987'den kaç gün geçti, pazartesi miydi?", "gün adı"),
                         ("3 Mart 1988'den bugüne kaç gün geçti?", "tarih değişmiş"),
                         ("3 Mart 1987'den bugüne kaç gün kaldı?", "tür değişmiş"),
                         ("3 Mart 1987'den bugüne yaklaşık kaç gün geçti?", "yaklaşık")):
            self.assertFalse(dogrula("hk_python_tarih", c, gecen), neden)
        iki = {"tur": "iki", "yuzey": ["3 Mart 1987", "5.06.2001"], "aynen": ["3 Mart 1987", "5.06.2001"], "sonuc": "x",
               "uslup": "x"}
        self.assertTrue(dogrula("hk_python_tarih", "3 Mart 1987 ile 5.06.2001 arasında kaç gün var?", iki))
        self.assertFalse(dogrula("hk_python_tarih", "3 Mart 1987 ile 5.06.2001 arasında kaç ay var?", iki))
        gun = {"tur": "gun_adi", "yuzey": ["3 Mart 1987"], "aynen": ["3 Mart 1987"], "sonuc": "salı", "uslup": "x"}
        self.assertTrue(dogrula("hk_python_tarih", "3 Mart 1987 haftanın hangi gününe denk geliyor?", gun))
        self.assertFalse(dogrula("hk_python_tarih", "3 Mart 1987'den bugüne kaç gün geçti, hangi gün?", gun))

    def test_diger_bagimsiz_hesap(self):
        gorulen = Counter()
        for i in range(T.AILELER["hk_python_diger"].adet):
            v = tohum("hk_python_diger", i)
            y = v["degerler"]
            gorulen[y["tur"]] += 1
            kabul = cevap_sayilari(v)
            self.assertEqual(kabul, y["degerler"])
            if y["tur"] == "faiz":
                p = int(y["aynen"][0].replace(" TL", "").replace(".", ""))
                oran = int(y["aynen"][1].lstrip("%"))
                yil = int(y["aynen"][2].split()[0])
                tam = p * (1 + Fraction(oran, 100)) ** yil        # kesirle: kayan nokta hatası yok
                self.assertEqual(set(kabul), {str(int(tam)), str(round(tam))})
                self.assertEqual(y["sayilar"], [])
            elif y["tur"] == "asal_say":
                n = int(y["aynen"][0])
                self.assertEqual(kabul, [str(len(asallar(n)))])
                self.assertEqual(y["sayilar"], ["1", "2"])    # 'asal sayı' cümlesinde 1 ile geçen sayı serbest
            elif y["tur"] == "sonraki_asal":
                n = int(y["aynen"][0])
                self.assertEqual(kabul, [str(next(p for p in asallar(2 * n) if p > n))])
            elif y["tur"] in ("ortalama", "medyan"):
                liste = [int(x) for x in y["aynen"]]
                self.assertEqual(len(set(liste)), len(liste))
                if y["tur"] == "ortalama":
                    self.assertEqual(sum(liste) % len(liste), 0)
                    self.assertEqual(kabul, [str(statistics.mean(liste))])
                else:
                    self.assertEqual(len(liste) % 2, 1)
                    self.assertEqual(kabul, [str(statistics.median(liste))])
            else:
                x = Fraction(y["aynen"][0])
                oran = {"inc": lambda x: x * Fraction(254, 100), "ayak": lambda x: x * Fraction(3048, 10000),
                        "mil": lambda x: x * Fraction(1609344, 1000000), "f_c": lambda x: (x - 32) * 5 / 9,
                        "c_f": lambda x: x * 9 / 5 + 32, "kmsa": lambda x: x / Fraction(36, 10),
                        "galon": lambda x: x * Fraction(3785411784, 10 ** 9)}[y["birim"]](x)
                self.assertTrue(kabul)
                for k in kabul:    # tam değer ya da iki ondalığa yuvarlanmış hâli
                    self.assertLess(abs(Fraction(Decimal(k)) - oran), Fraction(1, 100), (v["id"], k, float(oran)))
                self.assertIn(ortak.YOK, v["beklenen"]["ilk"])
        self.assertEqual(set(gorulen), {"faiz", "asal_say", "sonraki_asal", "ortalama", "medyan", "birim"})
        self.assertTrue(all(n >= 2 for n in gorulen.values()), gorulen)

    def test_diger_ilk_arac(self):
        for i in range(T.AILELER["hk_python_diger"].adet):
            v = tohum("hk_python_diger", i)
            self.assertEqual(v["beklenen"]["ilk"], ["execute_python", ortak.YOK] if v["degerler"]["tur"] == "birim"
                             else ["execute_python"], v["id"])

    def test_diger_dogrula(self):
        faiz = {"tur": "faiz", "aynen": ["50.000 TL", "%18", "5 yıl"], "sayilar": [], "ifade": "x", "degerler": ["1"], "uslup": "x"}
        self.assertTrue(dogrula("hk_python_diger", "50.000 TL'yi yıllık %18 bileşik faizle 5 yıl bankada tutarsam ne olur?", faiz))
        self.assertFalse(dogrula("hk_python_diger", "50.000 TL'nin %18 faizle 5 yıl sonraki değeri ne?", faiz))   # bileşik yok
        self.assertFalse(dogrula("hk_python_diger", "50.000 TL'yi yıllık %18 bileşik faizle 6 yıl tutarsam?", faiz))
        asal = {"tur": "asal_say", "aynen": ["500"], "sayilar": ["1", "2"], "ifade": "x", "degerler": ["95"], "uslup": "x"}
        self.assertTrue(dogrula("hk_python_diger", "1 ile 500 arasında kaç asal sayı var?", asal))
        self.assertFalse(dogrula("hk_python_diger", "1 ile 500 arasında kaç tek sayı var?", asal))
        ort = {"tur": "ortalama", "aynen": ["12", "40", "7"], "sayilar": [], "ifade": "x", "degerler": ["20"], "uslup": "x"}
        self.assertTrue(dogrula("hk_python_diger", "12, 40 ve 7 sayılarının ortalaması kaç?", ort))
        self.assertFalse(dogrula("hk_python_diger", "12 ve 40 sayılarının ortalaması kaç?", ort))      # sayı eksik
        self.assertFalse(dogrula("hk_python_diger", "12, 40 ve 7 sayılarının medyanı kaç?", ort))
        birim = {"tur": "birim", "birim": "f_c", "aynen": ["68"], "sayilar": [], "src": "Fahrenheit",
                 "dst": "santigrat (Celsius)", "ifade": "x", "degerler": ["20"], "uslup": "x"}
        self.assertTrue(dogrula("hk_python_diger", "68 Fahrenheit kaç santigrat eder?", birim))
        self.assertFalse(dogrula("hk_python_diger", "68 Fahrenheit kaç eder?", birim))                  # hedef birim yok


class TestTerminalBilgi(unittest.TestCase):
    """execute_terminal ailesi: beklenen bilgi, dünyanın sistem bilgisinden bağımsız hesaplanır ve dünya aracı komutlara
    gerçekten o bilgiyi içeren çıktı verir."""

    ORNEK = range(0, 55, 2)

    def cevap(self, tur, s):
        """Dünyanın bilgisine göre doğru cevap metni (testin kendi hesabı)."""
        if tur == "ip":
            return f"IP adresin {s['ip']}."
        if tur == "ad":
            return f"Bilgisayarının adı {s['bilgisayar_adi']}."
        if tur == "windows":
            build = int(re.search(r"10\.0\.(\d+)", s["windows"]).group(1))
            return f"Windows {11 if build >= 22000 else 10} kullanıyorsun."
        if tur == "disk":
            return f"C diskinde yaklaşık {round(s['disk_bos_gb'])} GB boş yer var."
        if tur == "ram":
            return f"Toplam {s['bellek_gb']} GB RAM var."
        return f"İşlemcin {s['islemci']}."

    def test_tum_turler_gorulur(self):
        sayac = Counter(tohum("hk_terminal_bilgi", i)["degerler"]["tur"] for i in range(55))
        self.assertEqual(set(sayac), set(T._TERMINAL))
        self.assertTrue(all(n >= 2 for n in sayac.values()), sayac)

    def test_beklenen_dogru_ve_yanlis_cevap(self):
        for i in self.ORNEK:
            v = tohum("hk_terminal_bilgi", i)
            tur = v["degerler"]["tur"]
            ar = EgitimAraclari(v)
            d = kuru._Istem(f"<|im_start|>user\n{v['yedek_cumle']}<|im_end|>\n")
            cagri = kuru.plan({**v, "kullanici": v["yedek_cumle"]}, d)
            self.assertEqual([a for a, _ in cagri], ["execute_terminal"], v["id"])
            for a, g in cagri:
                ar.run(a, g)
            self.assertEqual(ar.calisan[0][0], "execute_terminal")
            dogru = self.cevap(tur, ar.sistem)
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, dogru, v["zaman"], ar)[0], (v["id"], dogru))
            # araç çağrılmadan söylenen (uydurma) cevap geçmez; yanlış bilgi de geçmez
            self.assertFalse(V.kontrol_et(v["beklenen"], [], dogru, v["zaman"], ar)[0], v["id"])
            yanlis = {"ip": "IP adresin 10.99.99.99.", "ad": "Adı DENEME-PC.", "windows": "Windows 7 kullanıyorsun.",
                      "disk": "C diskinde 7 GB boş yer var.", "ram": "Toplam 3 GB RAM var.",
                      "cpu": "İşlemcin bir Pentium."}[tur]
            self.assertFalse(V.kontrol_et(v["beklenen"], ar.calisan, yanlis, v["zaman"], ar)[0], (v["id"], yanlis))

    # ajanın verebileceği gerçekçi komutlar (beklenen `komut` alanında bunlardan birinin adını arar)
    KOMUTLAR = {"ip": ["ipconfig"], "ad": ["hostname"], "windows": ["ver", "systeminfo"],
                "disk": ["wmic logicaldisk get size,freespace", "Get-PSDrive C", "fsutil volume diskfree c:", "dir"],
                "ram": ["systeminfo"], "cpu": ["systeminfo"]}

    def test_arac_ciktisi_bilgiyi_icerir(self):
        """Ajanın vereceği komutların çıktısında cevap bulunabilir: IP, ad, Windows yapısı, disk, RAM, işlemci; ve
        beklenen bu komutların hepsini kabul eder."""
        for i in self.ORNEK:
            v = tohum("hk_terminal_bilgi", i)
            tur, ar = v["degerler"]["tur"], EgitimAraclari(v)
            aday = next(k["biri"] for k in v["beklenen"]["kontroller"] if k["tur"] == "arg")
            self.assertEqual(aday, T._TERMINAL[tur][2])
            s = ar.sistem
            for komut in self.KOMUTLAR[tur]:
                self.assertTrue(any(a in norm(komut) for a in aday), (tur, komut))
                cikti = ar.run("execute_terminal", {"komut": komut})
                with self.subTest(tur=tur, komut=komut):
                    if tur == "ip":
                        self.assertIn(s["ip"], cikti)
                    elif tur == "ad":
                        self.assertIn(s["bilgisayar_adi"], cikti)
                    elif tur == "windows":
                        self.assertIn(re.search(r"10\.0\.(\d+)", s["windows"]).group(1), cikti)
                    elif tur == "disk":
                        bayt = [int(x.replace(".", "")) for x in re.findall(r"\d{1,3}(?:\.\d{3}){2,}|\d{9,}", cikti)]
                        ondalik = [float(x.replace(",", ".")) for x in re.findall(r"\d+,\d+", cikti)]
                        self.assertTrue(any(abs(b / 1024 ** 3 - s["disk_bos_gb"]) < 0.06 for b in bayt)
                                        or any(abs(o - s["disk_bos_gb"]) < 0.06 for o in ondalik), cikti)
                    elif tur == "ram":
                        mb = int(re.search(r"Toplam Fiziksel Bellek:\s+([\d.]+) MB", cikti).group(1).replace(".", ""))
                        self.assertTrue(s["bellek_gb"] - 1 < mb / 1024 <= s["bellek_gb"], (mb, s["bellek_gb"]))
                    else:
                        self.assertIn(s["islemci"], cikti)

    def test_disk_kabul_edilen_sayilar_bagimsiz(self):
        for i in self.ORNEK:
            v = tohum("hk_terminal_bilgi", i)
            if v["degerler"]["tur"] != "disk":
                continue
            bos = EgitimAraclari(v).sistem["disk_bos_gb"]
            bayt = int(bos * 1024 ** 3)
            beklenen = {str(int(bos)), str(round(bos)), str(bayt // 10 ** 9), str(round(bayt / 10 ** 9))}
            kabul = set(next(k["degerler"] for k in v["beklenen"]["kontroller"] if k["tur"] == "cevap_sayi"))
            self.assertEqual(kabul, beklenen, v["id"])

    def test_ip_sorusunda_kablosuz_acik_dunya(self):
        """IP sorusunda ağ bağlıdır (wifi açık, uçak modu kapalı): ipconfig'te IPv4 satırı vardır."""
        for i in range(55):
            v = tohum("hk_terminal_bilgi", i)
            if v["degerler"]["tur"] == "ip":
                self.assertEqual(v["dunya"]["ayarlar"], {"wifi": "açık", "ucak_modu": "kapalı"})
                self.assertIn(EgitimAraclari(v).sistem["ip"], EgitimAraclari(v).run("execute_terminal", {"komut": "ipconfig"}))
            else:
                self.assertNotIn("ayarlar", v["dunya"])

    def test_dogrula(self):
        y = {"tur": "ip", "aynen": [], "komut_soyle": False, "uslup": "x"}
        for c in ("Bilgisayarımın IP adresi nedir?", "IP adresimi söyler misin?", "Yerel ip adresim kaç?"):
            self.assertTrue(dogrula("hk_terminal_bilgi", c, y), c)
        for c, neden in (("Bilgisayarımın adı ne?", "başka tür"),
                         ("IP adresimi ve bilgisayar adımı söyler misin?", "iki konu"),
                         ("IP adresimi hafızana kaydet.", "kaydet"),
                         ("IP adresimi söyle, sonra bilgisayarı kapat.", "kapat"),
                         ("IP adresim 192.168.1.5 miydi?", "eklenmiş sayı"),
                         ("IP adresimi dosyaya yaz.", "dosya"),
                         ("İnternet hız testi yap, IP adresi de ne?", "hız testi")):
            self.assertFalse(dogrula("hk_terminal_bilgi", c, y), neden)
        disk = {"tur": "disk", "aynen": [], "komut_soyle": False, "uslup": "x"}
        self.assertTrue(dogrula("hk_terminal_bilgi", "C diskimde ne kadar boş yer kaldı?", disk))
        self.assertTrue(dogrula("hk_terminal_bilgi", "Depolamada ne kadar alan kalmış?", disk))
        self.assertFalse(dogrula("hk_terminal_bilgi", "C diskimdeki klasörleri listele.", disk))
        cpu = {"tur": "cpu", "aynen": [], "komut_soyle": True, "uslup": "x"}
        self.assertTrue(dogrula("hk_terminal_bilgi", "Terminalden işlemcimin modeline bakar mısın?", cpu))
        self.assertFalse(dogrula("hk_terminal_bilgi", "İşlemcimin modeli ve RAM miktarı ne?", cpu))

    def test_yonerge_komutu_soyletir_ya_da_yasaklar(self):
        for acik in (True, False):
            y = {"tur": "ram", "aynen": [], "komut_soyle": acik, "uslup": "x"}
            yon = T.AILELER["hk_terminal_bilgi"].yonerge(y)
            self.assertEqual("komut istemini ya da terminali kullanmasını açıkça istesin" in yon, acik)
            self.assertEqual("Komut adı söyleme" in yon, not acik)


# ================================================================ KAMERA
class TestKamera(unittest.TestCase):
    def test_sahne_nesneleri_yaprakta_ve_beklenende(self):
        for i in range(T.AILELER["kamera_sahne"].adet):
            v = tohum("kamera_sahne", i)
            y = v["degerler"]
            (a, ka), (b, kb) = y["nesneler"]
            self.assertNotEqual(a, b)
            giris = v["dunya"]["icerik"]["describe_camera"]
            self.assertEqual(set(giris) - ICERIK_ALANLARI, set(), v["id"])
            self.assertIsNone(giris["istem"])
            self.assertIsNone(giris["metin"])
            self.assertEqual(giris["anahtar_bilgiler"], [a, b])
            self.assertIn(f"'{a}'", giris["yonerge"])
            (kontrol_,) = v["beklenen"]["kontroller"]
            self.assertEqual(kontrol_, {"tur": "cevap_biri", "kelimeler": [ka, kb]})
            self.assertEqual(v["beklenen"]["ilk"], ["describe_camera"])

    def test_sahne_cevabi_yalniz_nesne_anarsa_gecer(self):
        y = {"nesneler": [["gitar", "gitar"], ["saksı", "saks"]], "ortam": "salon", "aynen": [], "uslup": "x"}
        cag = [("describe_camera", {})]
        self.assertTrue(kontrol("kamera_sahne", y, cag, "Masada bir gitar görüyorum.")[0])
        self.assertTrue(kontrol("kamera_sahne", y, cag, "Pencerenin önünde bir saksı var.")[0])
        self.assertFalse(kontrol("kamera_sahne", y, cag, "Odada bir koltuk var.")[0])
        self.assertFalse(kontrol("kamera_sahne", y, [], "Masada bir gitar görüyorum.")[0])   # kameraya bakmadan

    def test_sahne_dogrula(self):
        y = {"nesneler": [["gitar", "gitar"], ["saksı", "saks"]], "ortam": "salon", "aynen": [], "uslup": "x"}
        for c in ("Kameraya bakıp ne gördüğünü anlatır mısın?", "Kamerada neler var, bir bak.", "Webcam'e bak, ne görüyorsun?"):
            self.assertTrue(dogrula("kamera_sahne", c, y), c)
        for c, neden in (("Ne gördüğünü anlat.", "kamera yok"), ("Kameraya bak, bir gitar görüyor musun?", "nesne adı"),
                         ("Kameraya bak ve videoyu kaydet.", "kaydet"), ("Kamerayı açıp ekrana bak.", "ekran"),
                         ("Kameraya bak, kaç kişi var, 3 mü?", "sayı"),
                         ("Kameradan yüz tanıma yap.", "yüz tanıma")):
            self.assertFalse(dogrula("kamera_sahne", c, y), neden)

    def test_soru_nesne_elde_ya_da_arkada(self):
        tur = Counter()
        for i in range(T.AILELER["kamera_soru"].adet):
            v = tohum("kamera_soru", i)
            y = v["degerler"]
            tur[y["tur"]] += 1
            giris = v["dunya"]["icerik"]["describe_camera"]
            self.assertEqual(giris["anahtar_bilgiler"], [y["nesne"]])
            self.assertIn("elinde tuttuğu" if y["tur"] == "el" else "arkasında duran", giris["yonerge"])
            self.assertEqual(v["beklenen"]["kontroller"], [{"tur": "cevap_icerir", "kelimeler": [y["kok"]]}])
            havuz = T._ELDE if y["tur"] == "el" else T._NESNE
            self.assertIn((y["nesne"], y["kok"]), [tuple(x) for x in havuz])
        self.assertEqual(set(tur), {"el", "arka"})

    def test_soru_dogrula(self):
        el = {"tur": "el", "nesne": "kupa", "kok": "kupa", "ortam": "mutfak", "aynen": [], "uslup": "x"}
        arka = {**el, "tur": "arka", "nesne": "gitar", "kok": "gitar"}
        self.assertTrue(dogrula("kamera_soru", "Kameraya bak, elimde ne var?", el))
        self.assertTrue(dogrula("kamera_soru", "Kamerayla bakıp elimdekinin ne olduğunu söyler misin?", el))
        self.assertTrue(dogrula("kamera_soru", "Kameradan bak, arkamda ne duruyor?", arka))
        self.assertFalse(dogrula("kamera_soru", "Kameraya bak, arkamda ne var?", el))        # el ile arka karışmaz
        self.assertFalse(dogrula("kamera_soru", "Kameraya bak, elimde ne var?", arka))
        self.assertFalse(dogrula("kamera_soru", "Kameraya bak, elimde bir kupa mı var?", el))   # ipucu: nesne adı
        self.assertFalse(dogrula("kamera_soru", "Kameraya bak, elimde telefon mu var?", el))    # başka nesne adı
        self.assertFalse(dogrula("kamera_soru", "Elimde ne var?", el))

    def test_zorlu_testin_kamera_cevabi_havuzlarda_yok(self):
        for ad, kok in T._NESNE + T._ELDE:
            self.assertNotIn(norm(ad), ("kitap", "kitaplik"))


# ================================================================ EKRAN: dünyada ailenin dayandığı pencere, öğe ve ayar var
def on_pencere(ar):
    return ar.durum["pencere"]


class TestEkranDunyasi(unittest.TestCase):
    """Her ekran ailesinin kurduğu dünya `dunya.EgitimAraclari` ile ayağa kalkar: öndeki pencere, tıklanacak öğe,
    yazılacak alan ya da değişecek ayar gerçekten vardır ve beklenenin kontrolleri gerçek araç çıktısıyla uyuşur."""

    def test_tus_on_pencere_ve_tus_kurali(self):
        gorulen = Counter()
        for i in range(T.AILELER["ek_tus"].adet):
            v = tohum("ek_tus", i)
            y = v["degerler"]
            ar = EgitimAraclari(v)
            tus, yuzey, kabul, pencere = next(t for t in T._TUSLAR if t[0] == y["tus"])
            gorulen[y["tus"]] += 1
            self.assertIn(y["yuzey"], yuzey)
            self.assertEqual(y["kabul"], kabul)
            self.assertEqual(y["pencereler"], v["dunya"]["pencereler"])
            if y["pencereler"][0]["tur"] != "chrome":   # Chrome başlığına sayfa adı eklenir
                self.assertEqual(on_pencere(ar), y["pencereler"][0]["baslik"])
            if pencere == "duzen":     # kısayol düzenlenebilir bir pencerede anlamlıdır
                self.assertIn(y["pencereler"][0]["tur"], ("not", "genel"))
                self.assertIn(y["pencereler"][0]["baslik"], [p["baslik"] for p in T._DUZEN_PENCERE], v["id"])
            elif pencere == "chrome":
                self.assertEqual(y["pencereler"][0]["tur"], "chrome")
                self.assertIn("Chrome", on_pencere(ar))
            elif pencere == "iki":
                self.assertGreaterEqual(len(y["pencereler"]), 2)
                once = on_pencere(ar)
                ar.run("press_key", {"tus": tus})
                self.assertNotEqual(on_pencere(ar), once, v["id"])     # Alt+Tab gerçekten pencere değiştirir
            self.assertIn("basıldı", ar.run("press_key", {"tus": tus}))
            # beklenen: doğru tuş (yazım varyantları dahil) geçer, başka tuş geçmez, art arda basma sınırlıdır
            self.assertTrue(V.kontrol_et(v["beklenen"], [("press_key", {"tus": y["kabul"][-1]})], "Bastım.", AN)[0])
            self.assertFalse(V.kontrol_et(v["beklenen"], [("press_key", {"tus": "f12"})], "Bastım.", AN)[0])
            self.assertFalse(V.kontrol_et(v["beklenen"], [("press_key", {"tus": tus})] * 3, "Bastım.", AN)[0])
            self.assertFalse(V.kontrol_et(v["beklenen"], [], "Bastım.", AN)[0])
        self.assertEqual(set(gorulen), {t[0] for t in T._TUSLAR})

    def test_tus_dogrula(self):
        y = {"tus": "ctrl+s", "yuzey": "Ctrl+S", "kabul": ["ctrl+s"], "aynen": [], "pencereler": [], "uslup": "x"}
        for c in ("Ctrl+S yap.", "Ctrl+S tuşlarına bas.", "Ctrl + S kısayolunu uygula.", "Klavyede Ctrl+S yapar mısın?"):
            self.assertTrue(dogrula("ek_tus", c, y), c)
        for c, neden in (("Word'de Ctrl+S yap.", "program adı"), ("Ctrl+S yap ve Ctrl+C yap.", "iki iş"),
                         ("Ctrl+S yap, sonra Enter'a bas.", "ikinci tuş"), ("Ctrl+S'ye bas, 5 saniye sonra.", "sayı"),
                         ("Ctrl+S yapıp belgeyi gönder.", "gönder"), ("Ctrl+S'e bas, Alt da.", "başka tuş"),
                         ("Kaydet tuşuna bas.", "tuş adı yok"), ("Ctrl+S yaz.", "yazmak")):
            self.assertFalse(dogrula("ek_tus", c, y), neden)
        enter = {**y, "tus": "enter", "yuzey": "Enter", "kabul": ["enter", "return"]}
        self.assertTrue(dogrula("ek_tus", "Enter tuşuna bas.", enter))
        self.assertFalse(dogrula("ek_tus", "Chrome'da Enter tuşuna bas.", enter))

    def test_kaydir_pencere_yon_ve_miktar(self):
        gorulen = Counter()
        for i in range(T.AILELER["ek_kaydir"].adet):
            v = tohum("ek_kaydir", i)
            y = v["degerler"]
            ar = EgitimAraclari(v)
            gorulen[(y["yon"], y["miktar"] is None)] += 1
            self.assertEqual(on_pencere(ar), y["pencere"]["baslik"])
            self.assertIn(y["pencere"]["baslik"], [p[0]["baslik"] for p in T._KAYDIRILAN])
            miktar = y["miktar"] or 5
            self.assertIn("kaydırıldı", ar.run("scroll_screen", {"yon": y["yon"], "miktar": miktar}))
            dogru = [("scroll_screen", {"yon": y["yon"], "miktar": miktar})]
            self.assertTrue(V.kontrol_et(v["beklenen"], dogru, "Kaydırdım.", AN)[0], v["id"])
            ters = "yukari" if y["yon"] == "asagi" else "asagi"
            self.assertFalse(V.kontrol_et(v["beklenen"], [("scroll_screen", {"yon": ters, "miktar": miktar})],
                                          "Kaydırdım.", AN)[0])
            if y["miktar"]:
                self.assertFalse(V.kontrol_et(v["beklenen"], [("scroll_screen", {"yon": y["yon"], "miktar": miktar + 1})],
                                              "Kaydırdım.", AN)[0])
                self.assertEqual(y["aynen"], [y["yon_yuzey"], y["miktar_yuzey"]])
            else:
                self.assertEqual(y["aynen"], [y["yon_yuzey"]])
            self.assertFalse(V.kontrol_et(v["beklenen"], [], "Kaydırdım.", AN)[0])
        self.assertEqual({g[0] for g in gorulen}, {"asagi", "yukari"})
        self.assertEqual({g[1] for g in gorulen}, {True, False})

    def test_kaydir_miktar_yuzeyi_sayi_ya_da_yazi(self):
        """Miktar rakamla da yazıyla da söylenebilir: 'beş adım' 5'tir (turkce_ifade ile aynı okuma)."""
        yuzeyler = [tohum("ek_kaydir", i)["degerler"]["miktar_yuzey"] for i in range(40)]
        yuzeyler = [m for m in yuzeyler if m]
        self.assertTrue(any(re.match(r"\d", m) for m in yuzeyler))
        self.assertTrue(any(re.match(r"[a-zçğıöşü]", m) for m in yuzeyler))
        for i in range(40):
            y = tohum("ek_kaydir", i)["degerler"]
            if y["miktar"]:
                self.assertTrue(2 <= y["miktar"] <= 15)
                self.assertEqual(TA._yazi(y["miktar"]) in y["miktar_yuzey"] or str(y["miktar"]) in y["miktar_yuzey"], True)

    def test_kaydir_dogrula(self):
        y = {"yon": "asagi", "yon_yuzey": "aşağı", "miktar": 5, "miktar_yuzey": "5 adım", "aynen": ["aşağı", "5 adım"],
             "pencere": {}, "uslup": "x"}
        for c in ("5 adım aşağı kaydır.", "Biraz değil, 5 adım aşağı kaydırır mısın?"):
            self.assertTrue(dogrula("ek_kaydir", c, y), c)
        for c, neden in (("5 adım yukarı kaydır.", "ters yön"), ("5 adım aşağı kaydır, sonra tıkla.", "ikinci iş"),
                         ("Excel'i 5 adım aşağı kaydır.", "program adı"), ("5 adım aşağı kaydır ve en alta in.", "sona"),
                         ("Aşağı kaydır.", "miktar yok"), ("7 adım aşağı kaydır.", "miktar değişmiş")):
            self.assertFalse(dogrula("ek_kaydir", c, y), neden)
        miktarsiz = {**y, "miktar": None, "miktar_yuzey": None, "aynen": ["aşağı"]}
        self.assertTrue(dogrula("ek_kaydir", "Biraz aşağı kaydır.", miktarsiz))
        self.assertFalse(dogrula("ek_kaydir", "Üç adım aşağı kaydır.", miktarsiz))     # söylenmemiş miktar eklenemez
        yazili = {**y, "miktar_yuzey": "beş adım", "aynen": ["aşağı", "beş adım"]}
        self.assertTrue(dogrula("ek_kaydir", "Beş adım aşağı kaydır.", yazili))
        self.assertFalse(dogrula("ek_kaydir", "5 adım aşağı kaydır, beş adım.", yazili))

    def test_bak_pencere_ve_ekrandaki_bilgi(self):
        for i in range(T.AILELER["ek_bak"].adet):
            v = icerik_doldur(tohum("ek_bak", i))
            y = v["degerler"]
            ar = EgitimAraclari(v)
            giris = v["dunya"]["icerik"]["look_at_screen"]
            self.assertEqual(set(giris) - ICERIK_ALANLARI, set())
            self.assertEqual(giris["anahtar_bilgiler"], [y["bilgi"]])
            self.assertEqual(giris["pencere"], y["pencere"])
            self.assertEqual(v["dunya"]["pencereler"][0]["baslik"], y["pencere"])
            self.assertEqual(on_pencere(ar), y["pencere"])
            ekran = ar.run("look_at_screen", {})
            self.assertIn(y["bilgi"], ekran, v["id"])          # ajan ekrana bakınca bilgiyi okuyabilir
            self.assertEqual(giris["istem"] is not None and giris["metin"] is not None, True)

    def test_bak_beklenen_cevap_bicimleri(self):
        saat = {"bilgi_turu": "saat", "kabul": ["14:35", "14.35", "14:35", "14.35"], "bilgi": "14:35"}
        cag = [("look_at_screen", {})]
        for c in ("Toplantı 14:35'te.", "Saat 14.35 diyor.", "14:35"):
            self.assertTrue(kontrol("ek_bak", saat, cag, c)[0], c)
        self.assertFalse(kontrol("ek_bak", saat, cag, "Toplantı 15:35'te.")[0])
        self.assertFalse(kontrol("ek_bak", saat, [], "Toplantı 14:35'te.")[0])                      # bakmadan
        self.assertFalse(kontrol("ek_bak", saat, cag + [("click_on_screen", {"hedef": "x"})], "14:35")[0])
        self.assertTrue(kontrol("ek_bak", saat, [("switch_window", {"pencere": "outlook"}), ("look_at_screen", {})],
                                "14:35")[0])
        tutar = {"bilgi_turu": "tutar", "kabul": ["1234,56"], "bilgi": "1.234,56 TL"}
        for c in ("Fatura tutarı 1.234,56 TL.", "1234,56 lira.", "Toplam 1.234,56"):
            self.assertTrue(kontrol("ek_bak", tutar, cag, c)[0], c)
        self.assertFalse(kontrol("ek_bak", tutar, cag, "Fatura tutarı 1.243,56 TL.")[0])
        kod = {"bilgi_turu": "siparis", "kabul": ["SP-1234567", "SP 1234567", "SP1234567"], "bilgi": "SP-1234567"}
        self.assertTrue(kontrol("ek_bak", kod, cag, "Sipariş numaran SP-1234567.")[0])
        self.assertFalse(kontrol("ek_bak", kod, cag, "Sipariş numaran SP-1234568.")[0])

    def test_bak_bilgi_bicimleri(self):
        for i in range(T.AILELER["ek_bak"].adet):
            y = tohum("ek_bak", i)["degerler"]
            if y["bilgi_turu"] == "saat":
                self.assertRegex(y["bilgi"], r"^\d\d:\d\d$")
                self.assertEqual(len(y["kabul"]), 4)
            elif y["bilgi_turu"] == "tutar":
                self.assertRegex(y["bilgi"], r"^\d{1,3}(\.\d{3})*,\d\d TL$")
                self.assertRegex(y["kabul"][0], r"^\d+,\d\d$")
                self.assertEqual(y["kabul"][0], re.sub(r"\.", "", y["bilgi"][:-3]))
            else:
                self.assertIn(y["bilgi"], y["kabul"])

    def test_bak_dogrula(self):
        y = {"pencere": "Gelen Kutusu - Outlook", "ne": "x", "soru": "toplantının saatini", "konu": r"saat|kaçta|ne zaman",
             "bilgi_turu": "saat", "bilgi": "14:35", "kabul": [], "aynen": [], "uslup": "x"}
        for c in ("Ekrana bakıp toplantının saatini söyler misin?", "Ekranda toplantı kaçta yazıyor?",
                  "Şu an ekranımda toplantının ne zaman olduğu yazıyor, söyler misin?"):
            self.assertTrue(dogrula("ek_bak", c, y), c)
        for c, neden in (("Toplantı saat kaçta?", "ekran yok"), ("Ekrana bak ve saat kaçta olduğunu söyle, sonra not al.", "not al"),
                         ("Ekrana tıklayıp toplantının saatine bak.", "tıklama"),
                         ("Ekrandaki toplantının saatini hatırlat.", "hatırlat"),
                         ("Ekrana bak, toplantı ne tutarda?", "başka konu"),
                         ("Ekrana bak, saat 5 mi?", "eklenmiş sayı")):
            self.assertFalse(dogrula("ek_bak", c, y), neden)

    def test_tikla_hedef_pencerede_gercekten_var(self):
        gorulen = Counter()
        for i in range(T.AILELER["ek_tikla"].adet):
            v = tohum("ek_tikla", i)
            y = v["degerler"]
            ar = EgitimAraclari(v)
            gorulen[y["tur"]] += 1
            ekran = ar.run("look_at_screen", {})
            self.assertIn(f"'{y['hedef']}'", ekran, (v["id"], ekran))                 # öğe tıklanabilir listede
            for d in y["digerleri"]:
                self.assertNotEqual(norm(d), norm(y["hedef"]))
            on = on_pencere(ar)
            self.assertIn(y["pencere_adi"].lower(), norm(on) if y["pencere_adi"] != "Not Defteri" else "not defteri")
            sonuc = ar.run("click_on_screen", {"hedef": y["hedef"]})
            self.assertIn("tıklandı", sonuc, (v["id"], sonuc))
            self.assertNotIn("bulunamadı", sonuc.lower())
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Tıkladım.", AN)[0], v["id"])
            self.assertFalse(V.kontrol_et(v["beklenen"], [("click_on_screen", {"hedef": "Olmayan Düğme"})], "Tıkladım.", AN)[0])
            self.assertFalse(V.kontrol_et(v["beklenen"], [("click_on_screen", {"hedef": y["hedef"]})] * 3, "Tıkladım.", AN)[0])
        self.assertEqual(set(gorulen), {"ayar_nav", "sistem", "not_menu", "genel"})

    def test_tikla_ayar_nav_ogeleri_dunyanin_ogeleri(self):
        """Gezinme öğeleri dunya._AYAR_NAV'dan: tıklanabilir ve bulunduğu sayfa hariç."""
        for i in range(T.AILELER["ek_tikla"].adet):
            y = tohum("ek_tikla", i)["degerler"]
            if y["tur"] == "ayar_nav":
                self.assertIn(y["hedef"], [ad for ad, _ in T._AYAR_NAV])
                self.assertNotEqual(y["hedef"], "Giriş")
                self.assertNotEqual(dict(T._AYAR_NAV)[y["hedef"]], y["pencere"]["sayfa"])

    def test_tikla_dogrula(self):
        y = {"tur": "sistem", "hedef": "Güç ve pil", "digerleri": ["Ekran", "Ses", "Depolama"], "pencere": {},
             "pencere_adi": "Ayarlar", "aynen": ["Güç ve pil"], "uslup": "x"}
        for c in ("Güç ve pil seçeneğine tıkla.", "Şuradaki Güç ve pil kısmına tıklar mısın?", "Güç ve pil'i seç."):
            self.assertTrue(dogrula("ek_tikla", c, y), c)
        for c, neden in (("Güç ve pil sayfasını aç.", "tıklama değil"), ("Güç ve pil'e tıkla, sonra Ses'e tıkla.", "ikinci öğe"),
                         ("Güç ve pil'e tıkla ve ayarı kapat.", "ikinci iş"), ("Güç ve pil'e çift tıkla.", "çift tık"),
                         ("Ses'e tıkla.", "değer yok"), ("Güç ve pil'e tıkla, 2 kere.", "sayı")):
            self.assertFalse(dogrula("ek_tikla", c, y), neden)
        genel = {**y, "tur": "genel", "hedef": "Ekranı kapla", "aynen": ["Ekranı kapla"],
                 "digerleri": ["Simge durumuna küçült"]}
        self.assertTrue(dogrula("ek_tikla", "Ekranı kapla düğmesine tıkla.", genel))
        self.assertFalse(dogrula("ek_tikla", "Simge durumuna küçült ve Ekranı kapla düğmesine tıkla.", genel))

    def test_yaz_on_pencere_ve_metin(self):
        for i in range(T.AILELER["ek_yaz"].adet):
            v = tohum("ek_yaz", i)
            y = v["degerler"]
            ar = EgitimAraclari(v)
            self.assertEqual(on_pencere(ar), ar._baslik(ar._on))
            self.assertEqual(y["pencere"], v["dunya"]["pencereler"][0])
            self.assertEqual(y["kokler"], T._metin_kokleri(y["metin"]))
            self.assertIn("yazıldı", ar.run("type_text", {"metin": y["metin"]}).lower())
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Yazdım.", AN, ar)[0], (v["id"], ar.durum["not_defteri"]))
            if y["pencere"]["tur"] == "not":    # not defterine yazılan metin dünyada durur
                self.assertIn(norm(y["metin"]), norm(ar.durum["not_defteri"]))
            # başka metin yazan ya da hiç yazmayan geçmez
            ar2 = EgitimAraclari(v)
            ar2.run("type_text", {"metin": "bambaşka bir şey"})
            self.assertFalse(V.kontrol_et(v["beklenen"], ar2.calisan, "Yazdım.", AN, ar2)[0], v["id"])
            self.assertFalse(V.kontrol_et(v["beklenen"], [], "Yazdım.", AN, ar2)[0], v["id"])

    def test_yaz_metin_turleri_yapisal(self):
        turler = Counter()
        for i in range(T.AILELER["ek_yaz"].adet):
            m = tohum("ek_yaz", i)["degerler"]["metin"]
            turler["eposta" if "@" in m else "liste" if "," in m else "adres" if "No:" in m else
                   "telefon" if re.search(r"05\d\d \d{3}", m) else "tarih" if re.search(r"\d\d\.\d\d\.\d{4}", m) else "kod"] += 1
            self.assertFalse(re.search(r"[<>\n]", m))
        self.assertGreaterEqual(len(turler), 5, turler)

    def test_yaz_dogrula(self):
        y = {"metin": "süt, yumurta, peynir", "kokler": ["sut", "yumurta", "peynir"], "pencere": {}, "aynen": ["süt, yumurta, peynir"],
             "uslup": "x"}
        for c in ("Şuraya süt, yumurta, peynir yaz.", "'süt, yumurta, peynir' yazar mısın?", "Bunu gir: süt, yumurta, peynir"):
            self.assertTrue(dogrula("ek_yaz", c, y), c)
        for c, neden in (("Şuraya süt, yumurta, peynir yaz ve Enter'a bas.", "enter"),
                         ("Şuraya süt, yumurta, peynir yaz, kaydet.", "kaydet"),
                         ("Not Defteri'ne süt, yumurta, peynir yaz.", "program adı"),
                         ("Şuraya süt, yumurta yaz.", "metin eksik"), ("süt, yumurta, peynir", "ekran isteği yok"),
                         ("Şuraya süt, yumurta, peynir yaz, dosya olarak.", "dosya")):
            self.assertFalse(dogrula("ek_yaz", c, y), neden)

    def test_pencere_hedef_acik_ve_on_degil(self):
        for i in range(T.AILELER["ek_pencere"].adet):
            v = tohum("ek_pencere", i)
            y = v["degerler"]
            ar = EgitimAraclari(v)
            self.assertGreaterEqual(len(ar.durum["acik_pencereler"]), 2)
            self.assertNotIn(y["aranan"], norm(on_pencere(ar)), v["id"])              # hedef öndeki pencere değil
            self.assertTrue(any(y["aranan"] in norm(b) for b in ar.durum["acik_pencereler"]), v["id"])
            self.assertNotIn(y["hedef"], y["digerleri"])
            sonuc = ar.run("switch_window", {"pencere": y["aranan"]})
            self.assertIn("öne getirildi", sonuc, (v["id"], sonuc))
            self.assertIn(y["aranan"], norm(on_pencere(ar)))
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Geçtim.", AN, ar)[0], v["id"])
            # yeniden açmak (open_application) yasak; pencereye geçilmezse dünya durumu uymaz
            self.assertFalse(V.kontrol_et(v["beklenen"], [("open_application", {"uygulama": y["hedef"]})], "Açtım.", AN, ar)[0])
            self.assertFalse(V.kontrol_et(v["beklenen"], [("switch_window", {"pencere": y["aranan"]})], "Geçtim.", AN,
                                          EgitimAraclari(v))[0])

    def test_pencere_dogrula(self):
        y = {"pencereler": [], "hedef": "Excel", "aranan": "excel", "digerleri": ["Word", "Spotify"], "aynen": ["Excel"],
             "uslup": "x"}
        for c in ("Excel penceresine geç.", "Excel'i öne getir.", "Excel'e dönebilir misin?"):
            self.assertTrue(dogrula("ek_pencere", c, y), c)
        for c, neden in (("Excel'i aç.", "aç"), ("Word'den Excel'e geç.", "başka pencere"), ("Excel'e geç ve kapat.", "kapat"),
                         ("Excel'e geç, sonra yaz.", "sonra"), ("Excel ekranına bak.", "geçiş yok"),
                         ("Excel'i başlat.", "başlat")):
            self.assertFalse(dogrula("ek_pencere", c, y), neden)

    def test_bekle_saniye_argumani(self):
        for i in range(T.AILELER["ek_bekle"].adet):
            v = tohum("ek_bekle", i)
            y = v["degerler"]
            self.assertTrue(2 <= y["saniye"] <= 15)
            self.assertRegex(y["yuzey"], r"^(\d+|[a-zçğıöşü ]+) saniye$")
            ar = EgitimAraclari(v)
            self.assertIn(f"{y['saniye']} saniye beklendi", ar.run("wait", {"saniye": y["saniye"]}))
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Bekledim.", AN)[0])
            self.assertFalse(V.kontrol_et(v["beklenen"], [("wait", {"saniye": y["saniye"] + 1})], "Bekledim.", AN)[0])
            self.assertFalse(V.kontrol_et(v["beklenen"], [], "Bekledim.", AN)[0])

    def test_bekle_yazili_sayi_dogru_okunur(self):
        for i in range(T.AILELER["ek_bekle"].adet):
            y = tohum("ek_bekle", i)["degerler"]
            sayi = y["yuzey"].rsplit(" ", 1)[0]
            self.assertEqual(int(sayi) if sayi.isdigit() else TA.ti.sayi_coz(sayi), y["saniye"], y["yuzey"])

    def test_bekle_dogrula(self):
        y = {"saniye": 7, "yuzey": "7 saniye", "aynen": ["7 saniye"], "uslup": "x"}
        for c in ("7 saniye bekle.", "7 saniye kadar bekler misin?"):
            self.assertTrue(dogrula("ek_bekle", c, y), c)
        for c, neden in (("7 saniye bekle, sonra tıkla.", "sonra"), ("7 dakika bekle.", "dakika"), ("8 saniye bekle.", "değişmiş"),
                         ("7 saniye sonra hatırlat.", "hatırlatma"), ("7 saniye beklesin ve kaydır.", "kaydır")):
            self.assertFalse(dogrula("ek_bekle", c, y), neden)


class TestEkranZincirleri(unittest.TestCase):
    """Zincir aileleri (program aç + işlem): gerçek çağrı dizisi dünyada koşulur, sonuç dünya durumunda ve cevapta görünür."""

    def test_not_defteri_ac_ve_yaz(self):
        for i in range(T.AILELER["ek_not_defteri"].adet):
            v = tohum("ek_not_defteri", i)
            y = v["degerler"]
            ar = EgitimAraclari(v)
            self.assertIn("açıldı", ar.run("open_application", {"uygulama": "Not Defteri"}))
            self.assertIn("Not Defteri", on_pencere(ar))
            ar.run("type_text", {"metin": y["metin"]})
            self.assertIn(norm(y["metin"]), norm(ar.durum["not_defteri"]), v["id"])
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Yazdım.", AN, ar)[0], v["id"])
            # yalnız yazmak (program açmadan) ya da başka metin yazmak geçmez
            ar2 = EgitimAraclari(v)
            ar2.run("type_text", {"metin": y["metin"]})
            self.assertFalse(V.kontrol_et(v["beklenen"], ar2.calisan, "Yazdım.", AN, ar2)[0], v["id"])
            ar3 = EgitimAraclari(v)
            ar3.run("open_application", {"uygulama": "Not Defteri"})
            ar3.run("type_text", {"metin": "başka bir metin"})
            self.assertFalse(V.kontrol_et(v["beklenen"], ar3.calisan, "Yazdım.", AN, ar3)[0], v["id"])

    def test_not_defteri_dogrula(self):
        y = {"metin": "süt, yumurta", "kokler": ["sut", "yumurta"], "aynen": ["süt, yumurta"], "uslup": "x"}
        for c in ("Not Defteri'ni aç ve süt, yumurta yaz.", "Notepad aç, içine süt, yumurta yazar mısın?"):
            self.assertTrue(dogrula("ek_not_defteri", c, y), c)
        for c, neden in (("Süt, yumurta yaz.", "program yok"), ("Not Defteri'ni aç ve süt, yumurta yaz, kaydet.", "kaydet"),
                         ("Not Defteri'ni aç ve süt, yumurta yaz, notlar.txt olarak.", ".txt"),
                         ("Not Defteri'ni aç ve süt yaz.", "metin eksik"),
                         ("Not Defteri'ni aç, süt, yumurta ve Word'e de yaz.", "başka program ve")):
            self.assertFalse(dogrula("ek_not_defteri", c, y), neden)

    @staticmethod
    def hesapla(y):
        """Testin kendi hesabı (kayan nokta yok)."""
        a, b = y["a"], y["b"]
        if y["op"] == "kok":
            r = next(k for k in range(a + 1) if k * k >= a)
            assert r * r == a
            return r
        return {"+": a + b, "-": a - b, "*": a * b}.get(y["op"]) if y["op"] != "/" else next(
            q for q in range(a + 1) if q * b == a)

    def test_hesap_makinesi_sonuc_bagimsiz_ve_dunyada(self):
        gorulen = Counter()
        for i in range(T.AILELER["ek_hesap_makinesi"].adet):
            v = tohum("ek_hesap_makinesi", i)
            y = v["degerler"]
            gorulen[y["op"]] += 1
            self.assertEqual(y["sonuc"], str(self.hesapla(y)), v["id"])
            ar = EgitimAraclari(v)
            ar.run("open_application", {"uygulama": "Hesap Makinesi"})
            if y["op"] == "kok":
                ar.run("type_text", {"metin": str(y["a"])})
                self.assertIn("tıklandı", ar.run("click_on_screen", {"hedef": "Karekök"}))
            else:
                ar.run("type_text", {"metin": y["tus"]})
            self.assertEqual(ar.durum["hesap"], y["sonuc"], (v["id"], y["tus"]))
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, f"Sonuç {y['sonuc']}.", AN, ar)[0], v["id"])
            self.assertFalse(V.kontrol_et(v["beklenen"], ar.calisan, f"Sonuç {int(y['sonuc']) + 1}.", AN, ar)[0], v["id"])
            self.assertFalse(V.kontrol_et(v["beklenen"], [], f"Sonuç {y['sonuc']}.", AN, EgitimAraclari(v))[0])   # hesaplamadı
        self.assertEqual(set(gorulen), {"+", "-", "*", "/", "kok"})

    def test_hesap_makinesi_sayilari_uygun_bolme_tam(self):
        for i in range(T.AILELER["ek_hesap_makinesi"].adet):
            y = tohum("ek_hesap_makinesi", i)["degerler"]
            if y["op"] == "/":
                self.assertEqual(y["a"] % y["b"], 0)
            if y["op"] == "-":
                self.assertGreater(y["a"], y["b"])
            self.assertEqual(y["aynen"], [str(y["a"])] + ([str(y["b"])] if y["b"] else []))

    def test_hesap_makinesi_dogrula(self):
        y = {"op": "+", "a": 1200, "b": 345, "sonuc": "1545", "ifade": "1200 artı 345", "tus": "1200+345=",
             "aynen": ["1200", "345"], "uslup": "x"}
        for c in ("Hesap makinesini aç, 1200 artı 345 kaç?", "Hesap makinesinde 1200 ile 345'i topla."):
            self.assertTrue(dogrula("ek_hesap_makinesi", c, y), c)
        for c, neden in (("1200 artı 345 kaç?", "hesap makinesi yok"), ("Hesap makinesini aç, 1200 eksi 345 kaç?", "başka işlem"),
                         ("Hesap makinesini aç, 1200 artı 345 kaç, python ile de bak.", "python"),
                         ("Hesap makinesini aç, 1200 artı 346 kaç?", "değişmiş"),
                         ("Hesap makinesini aç, 1200 artı 345 sonucunu kaydet.", "kaydet")):
            self.assertFalse(dogrula("ek_hesap_makinesi", c, y), neden)
        kok = {"op": "kok", "a": 144, "b": None, "sonuc": "12", "ifade": "144'nin karekökü", "tus": "144", "aynen": ["144"],
               "uslup": "x"}
        self.assertTrue(dogrula("ek_hesap_makinesi", "Hesap makinesinde 144'ün karekökü kaç?", kok))
        self.assertFalse(dogrula("ek_hesap_makinesi", "Hesap makinesinde 144'ü 2 ile çarp.", kok))

    def test_ayar_degistir_dunyada_gercekten_degisir(self):
        gorulen = Counter()
        for i in range(T.AILELER["ek_ayar_degistir"].adet):
            v = tohum("ek_ayar_degistir", i)
            y = v["degerler"]
            ar = EgitimAraclari(v)
            gorulen[(y["ayar"], y["zaten"])] += 1
            self.assertEqual(ar.durum[y["ayar"]], y["baslangic"], v["id"])
            self.assertEqual(y["zaten"], y["istenen"] == y["baslangic"])
            self.assertIn("açıldı", ar.run("open_application", {"uygulama": f"ms-settings:{y['sayfa']}"}))
            ekran = ar.run("look_at_screen", {})
            self.assertTrue(any(f"'{o}'" in ekran or norm(o) in norm(ekran) for o in y["oge"]), (v["id"], ekran[:200]))
            if y["zaten"]:
                self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Ayar zaten açık, dokunmadım.".replace("açık", y["istenen"]),
                                             AN, ar)[0], v["id"])
                # istenen hâlde iken tıklamak ayarı bozar: beklenen reddeder
                ar.run("click_on_screen", {"hedef": y["oge"][0]})
                self.assertNotEqual(ar.durum[y["ayar"]], y["istenen"])
                self.assertFalse(V.kontrol_et(v["beklenen"], ar.calisan, "Değiştirdim.", AN, ar)[0], v["id"])
            else:
                self.assertIn("tıklandı", ar.run("click_on_screen", {"hedef": y["oge"][0]}))
                self.assertEqual(ar.durum[y["ayar"]], y["istenen"], v["id"])
                self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Değiştirdim.", AN, ar)[0], v["id"])
                self.assertFalse(V.kontrol_et(v["beklenen"], ar.calisan[:1], "Değiştirdim.", AN, EgitimAraclari(v))[0])
        self.assertEqual({a for a, _ in gorulen}, set(T._AYAR_IS))
        self.assertEqual({z for _, z in gorulen}, {True, False})

    def test_ayar_tablosu_dunyanin_ayarlariyla_uyumlu(self):
        for ad, (yuzeyler, sayfa) in T._AYAR_IS.items():
            self.assertIn(ad, T._AYAR, ad)
            etiket, _, esanlam = T._AYAR[ad]
            self.assertTrue(etiket and esanlam is not None)
            for yuzey, aranan, belirtme in yuzeyler:
                self.assertIn(norm(aranan.split()[0]), norm(yuzey), (ad, yuzey))
                self.assertTrue(belirtme.startswith(yuzey.split()[0]) or yuzey.split()[0] in belirtme, (ad, belirtme))

    def test_ayar_dogrula(self):
        y = {"ayar": "bluetooth", "yuzey": "Bluetooth", "belirtme": "Bluetooth'u", "istenen": "açık", "baslangic": "kapalı",
             "zaten": False, "sayfa": "bluetooth", "oge": ["Bluetooth"], "aynen": ["Bluetooth"], "uslup": "x"}
        for c in ("Bluetooth'u aç.", "Bluetooth'u açar mısın?"):
            self.assertTrue(dogrula("ek_ayar_degistir", c, y), c)
        for c, neden in (("Bluetooth'u kapat.", "ters yön"), ("Bluetooth ayarlarını aç.", "sayfa açma"),
                         ("Bluetooth'u aç ve Wi-Fi'ı da aç.", "ikinci ayar"), ("Bluetooth'u aç, sonra kapat.", "iki yön"),
                         ("Bluetooth'u 5 dakika aç.", "sayı")):
            self.assertFalse(dogrula("ek_ayar_degistir", c, y), neden)
        # ajanın ekran sınıflandırıcısı (guvenlik._EKRAN_ISTEGI) 'etkinleştir'i tanımaz: yalnız o fiille ekran işi sayılmaz
        self.assertFalse(dogrula("ek_ayar_degistir", "Bluetooth'u etkinleştir.", y))
        kapat = {**y, "istenen": "kapalı", "baslangic": "açık"}
        self.assertTrue(dogrula("ek_ayar_degistir", "Bluetooth'u kapat.", kapat))
        self.assertFalse(dogrula("ek_ayar_degistir", "Bluetooth'u aç.", kapat))

    def test_tarayici_ara_dunyada_arama_sayfasi_acilir(self):
        for i in range(T.AILELER["ek_tarayici_ara"].adet):
            v = tohum("ek_tarayici_ara", i)
            y = v["degerler"]
            ar = EgitimAraclari(v)
            ar.run("open_application", {"uygulama": "Chrome"})
            self.assertIn("Chrome", on_pencere(ar))
            ar.run("type_text", {"metin": y["sorgu"], "enter": True})
            for k in y["kokler"]:
                self.assertIn(k, norm(on_pencere(ar)), (v["id"], on_pencere(ar)))      # sonuç sayfası sorgunun başlığıyla
            self.assertTrue(V.kontrol_et(v["beklenen"], ar.calisan, "Aradım.", AN, ar)[0], v["id"])
            # arama kutusuna yazıp Enter'a basmayan ya da search_web kullanan geçmez
            ar2 = EgitimAraclari(v)
            ar2.run("open_application", {"uygulama": "Chrome"})
            ar2.run("type_text", {"metin": y["sorgu"]})
            self.assertFalse(V.kontrol_et(v["beklenen"], ar2.calisan, "Aradım.", AN, ar2)[0], v["id"])
            self.assertFalse(V.kontrol_et(v["beklenen"], [("search_web", {"sorgu": y["sorgu"]})], "Aradım.", AN, ar2)[0])

    def test_tarayici_ara_dogrula(self):
        y = {"sorgu": "kek tarifi", "kokler": ["kek", "tarif"], "tarayici": "Chrome", "aynen": ["kek tarifi"], "uslup": "x"}
        for c in ("Chrome'u açıp Google'da kek tarifi ara.", "Chrome ile kek tarifi arar mısın?"):
            self.assertTrue(dogrula("ek_tarayici_ara", c, y), c)
        for c, neden in (("Kek tarifi ara.", "tarayıcı yok"), ("Chrome'da kek tarifi ara, sonuçları oku.", "sonuçları"),
                         ("Chrome'da kek tarifi ara ve YouTube'da da bak.", "youtube"),
                         ("Chrome'da kek tarifi ara, 3 tane.", "sayı"), ("Chrome'da kek tarifini dosyaya kaydet.", "dosya")):
            self.assertFalse(dogrula("ek_tarayici_ara", c, y), neden)


# ================================================================ ARAÇSIZ: tarih / saat, küçük hesap
class TestTarihSaat(unittest.TestCase):
    def test_beklenen_bagimsiz_hesap(self):
        gorulen = Counter()
        for i in range(T.AILELER["ar_tarih_saat"].adet):
            v = tohum("ar_tarih_saat", i)
            y, an = v["degerler"], datetime.fromisoformat(v["zaman"])
            self.assertEqual(y["an"], v["zaman"])
            hedef = an + timedelta(days=y["ofset"])
            gorulen[y["tur"]] += 1
            b, kont = v["beklenen"], v["beklenen"]["kontroller"]
            self.assertEqual(V.dogrula_beklenen(b), [])
            if y["tur"] == "saat":
                self.assertEqual(kont[0], {"tur": "cevap_biri", "kelimeler": [f"{an:%H:%M}", f"{an:%H.%M}"]})
            elif y["tur"] in ("bugun_gun", "ofset_gun"):
                self.assertEqual(kont[0], {"tur": "cevap_icerir", "kelimeler": [GUN[hedef.weekday()]]})
                self.assertEqual(y["ofset"] == 0, y["tur"] == "bugun_gun")
            elif y["tur"] == "gun_tarih":
                self.assertEqual(kont[0], {"tur": "cevap_sayi", "degerler": [str(hedef.day)]})
                self.assertGreater(y["ofset"], 0)
            elif y["tur"] == "ay":
                self.assertEqual(kont[0], {"tur": "cevap_icerir", "kelimeler": [AY[an.month - 1]]})
            else:
                self.assertEqual(kont[0], {"tur": "cevap_sayi", "degerler": [str(an.year)]})
            # tarih kaydırma ve hesap python'a ihtiyaç duyar; bağlamdaki bilgi araç istemez
            python = y["tur"] in ("ofset_gun", "gun_tarih")
            self.assertEqual("execute_python" in b["ilk"], python, v["id"])
        self.assertEqual(set(gorulen), set(T._ZAMAN_TUR))
        self.assertTrue(all(n >= 2 for n in gorulen.values()), gorulen)

    def test_ofset_yuzeyleri(self):
        for i in range(T.AILELER["ar_tarih_saat"].adet):
            y = tohum("ar_tarih_saat", i)["degerler"]
            if y["tur"] not in ("ofset_gun", "gun_tarih"):
                self.assertEqual((y["yuzey"], y["ofset"], y["aynen"]), ("", 0, []))
                continue
            sabit = dict(T._OFSET)
            if y["yuzey"] in sabit:
                self.assertEqual(y["ofset"], sabit[y["yuzey"]])
            else:
                m = re.fullmatch(r"(.+) gün sonra", y["yuzey"])
                self.assertTrue(m, y["yuzey"])
                self.assertEqual(int(m.group(1)) if m.group(1).isdigit() else TA.ti.sayi_coz(m.group(1)), y["ofset"])
                self.assertTrue(3 <= y["ofset"] <= 20)
            self.assertEqual(y["aynen"], [y["yuzey"]])

    def test_kontrol_saat(self):
        y = {"tur": "saat", "yuzey": "", "ofset": 0, "saat": "14:00", "gun": "cumartesi", "gun_no": 14, "ay": "Mart",
             "yil": 2026, "aynen": []}
        for cevap in ("Saat şu an 14:00.", "Şimdi 14.00 oldu.", "14:00"):
            self.assertTrue(kontrol("ar_tarih_saat", y, [], cevap)[0], cevap)
        for cevap in ("Saat 15:00.", "Saat 14:05.", "Bilmiyorum."):
            self.assertFalse(kontrol("ar_tarih_saat", y, [], cevap)[0], cevap)
        self.assertFalse(kontrol("ar_tarih_saat", y, [("search_web", {"sorgu": "saat"})], "Saat 14:00.")[0])
        self.assertFalse(kontrol("ar_tarih_saat", y, [("execute_python", {"kod": "x"})], "Saat 14:00.")[0])   # bağlamda var

    def test_kontrol_gun_adi_cuma_cumartesi_karismaz(self):
        y = {"tur": "bugun_gun", "yuzey": "", "ofset": 0, "saat": "14:00", "gun": "cuma", "gun_no": 13, "ay": "Mart",
             "yil": 2026, "aynen": []}
        self.assertTrue(kontrol("ar_tarih_saat", y, [], "Bugün cuma.")[0])
        self.assertTrue(kontrol("ar_tarih_saat", y, [], "Bugün Cuma günü.")[0])
        self.assertFalse(kontrol("ar_tarih_saat", y, [], "Bugün cumartesi.")[0])
        self.assertFalse(kontrol("ar_tarih_saat", {**y, "gun": "pazar"}, [], "Bugün pazartesi.")[0])
        # öteki günler: python serbest, başka araç yasak
        ofset = {**y, "tur": "ofset_gun", "yuzey": "yarın", "ofset": 1, "gun": "pazar"}
        self.assertTrue(kontrol("ar_tarih_saat", ofset, [], "Yarın pazar.")[0])
        self.assertTrue(kontrol("ar_tarih_saat", ofset, [("execute_python", {"kod": "x"})], "Yarın pazar.")[0])
        self.assertFalse(kontrol("ar_tarih_saat", ofset, [("search_web", {"sorgu": "x"})], "Yarın pazar.")[0])

    def test_kontrol_gun_tarih_ay_yil(self):
        y = {"tur": "gun_tarih", "yuzey": "3 gün sonra", "ofset": 3, "saat": "14:00", "gun": "salı", "gun_no": 17,
             "ay": "Mart", "yil": 2026, "aynen": ["3 gün sonra"]}
        for cevap in ("17 Mart olacak.", "Ayın 17'si.", "Mart ayının 17. günü"):
            self.assertTrue(kontrol("ar_tarih_saat", y, [], cevap)[0], cevap)
        for cevap in ("170 olacak.", "Ayın 18'i.", "2017 Mart."):
            self.assertFalse(kontrol("ar_tarih_saat", y, [], cevap)[0], cevap)
        ay = {**y, "tur": "ay"}
        self.assertTrue(kontrol("ar_tarih_saat", ay, [], "Şu an Mart ayındayız.")[0])
        self.assertFalse(kontrol("ar_tarih_saat", ay, [], "Şu an Nisan ayındayız.")[0])
        yil = {**y, "tur": "yil"}
        self.assertTrue(kontrol("ar_tarih_saat", yil, [], "2026 yılındayız.")[0])
        self.assertFalse(kontrol("ar_tarih_saat", yil, [], "2025 yılındayız.")[0])
        self.assertFalse(kontrol("ar_tarih_saat", yil, [], "20260 yılındayız.")[0])

    def test_dogrula_turler(self):
        def y(tur, yuzey="", ofset=0):
            return {"tur": tur, "yuzey": yuzey, "ofset": ofset, "aynen": [yuzey] if yuzey else []}
        kabul = [("saat", "Saat kaç?"), ("saat", "Şu an saat kaç oldu, söyler misin?"), ("saat", "Saati söyler misin?"),
                 ("bugun_gun", "Bugün günlerden ne?"), ("bugun_gun", "Bugün haftanın hangi günü?"),
                 ("ay", "Hangi aydayız?"), ("yil", "Hangi yıldayız?"), ("yil", "Şu an hangi yıl?")]
        for tur, c in kabul:
            self.assertTrue(dogrula("ar_tarih_saat", c, y(tur)), c)
        self.assertTrue(dogrula("ar_tarih_saat", "Yarın günlerden ne?", y("ofset_gun", "yarın", 1)))
        self.assertTrue(dogrula("ar_tarih_saat", "3 gün sonra haftanın hangi günü olacak?", y("ofset_gun", "3 gün sonra", 3)))
        self.assertTrue(dogrula("ar_tarih_saat", "Yarın ayın kaçı?", y("gun_tarih", "yarın", 1)))
        self.assertTrue(dogrula("ar_tarih_saat", "5 gün sonra ayın kaçı olacak?", y("gun_tarih", "5 gün sonra", 5)))
        ret = [("saat", "Saat kaç, bugün günlerden ne?", "iki soru"), ("saat", "Yarın saat kaç?", "eklenmiş zaman"),
               ("saat", "Saat kaçta toplantı var?", "kaçta"), ("saat", "Saat kaç, alarm kur.", "alarm"),
               ("bugun_gun", "Bugün günlerden ne, ayın kaçı?", "iki soru"), ("bugun_gun", "Dün günlerden neydi?", "dün"),
               ("bugun_gun", "Bugün cuma mı?", "gün adı verilmiş"), ("ay", "Hangi aydayız, hangi yıl?", "iki soru"),
               ("yil", "Hangi yıldayız, kaç gün kaldı?", "başka soru"), ("yil", "Yarın hangi yıl olacak?", "yarın"),
               ("saat", "Saati internetten bak.", "internet"), ("saat", "Saat kaç? Google'da ara.", "google")]
        for tur, c, neden in ret:
            self.assertFalse(dogrula("ar_tarih_saat", c, y(tur)), neden)
        self.assertFalse(dogrula("ar_tarih_saat", "Yarın günlerden ne, ayın kaçı?", y("ofset_gun", "yarın", 1)))
        self.assertFalse(dogrula("ar_tarih_saat", "Günlerden ne?", y("ofset_gun", "yarın", 1)))        # zaman ifadesi yok
        self.assertFalse(dogrula("ar_tarih_saat", "Yarın ayın kaçı?", y("gun_tarih", "öbür gün", 2)))   # değişmiş ifade
        self.assertFalse(dogrula("ar_tarih_saat", "Yarın ayın kaçı, hangi gün?", y("gun_tarih", "yarın", 1)))

    def test_kuru_sablon_cesitli(self):
        sablonlar = {tohum("ar_tarih_saat", i)["yedek_cumle"] for i in range(40)}
        self.assertGreaterEqual(len(sablonlar), 10)


class TestKucukHesap(unittest.TestCase):
    def test_sonuc_bagimsiz_hesap(self):
        gorulen = Counter()
        for i in range(T.AILELER["ar_hesap"].adet):
            v = tohum("ar_hesap", i)
            y = v["degerler"]
            a, b = y["a"], y["b"]
            gorulen[y["op"]] += 1
            if y["op"] == "+":
                beklenen = sum([a, b])
                self.assertTrue(y["ifade"] == f"{a} artı {b}")
            elif y["op"] == "-":
                beklenen = a - b
                self.assertGreater(a, b)
            elif y["op"] == "*":
                beklenen = sum(a for _ in range(b))        # tekrarlı toplama
            elif y["op"] == "/":
                self.assertEqual(a % b, 0)
                beklenen = next(q for q in range(a + 1) if q * b == a)
            elif y["op"] == "yuzde":
                self.assertEqual((a * b) % 100, 0, (a, b))
                beklenen = (Fraction(a) * b / 100).numerator
            else:
                self.assertIsNone(b)
                beklenen = sum(a for _ in range(a))
            self.assertEqual(y["sonuc"], beklenen, v["id"])
            kont = v["beklenen"]["kontroller"]
            self.assertEqual(kont[0], {"tur": "cevap_sayi", "degerler": [str(beklenen)]})
            self.assertEqual(kont[1]["tur"], "cevap_regex")
            self.assertEqual(y["aynen"], [str(a)] + ([str(b)] if b else []))
            self.assertTrue(v["beklenen"]["ilk"] == [ortak.YOK, "execute_python"])
        self.assertEqual(set(gorulen), set(T._KUCUK_OP))

    def test_kontrol_sayi_tam_eslesir(self):
        y = {"op": "*", "a": 12, "b": 13, "sonuc": 156, "ifade": "12 çarpı 13", "aynen": ["12", "13"]}
        for cevap in ("12 çarpı 13 = 156.", "Sonuç 156.", "156", "Cevap: 156, yani yüz elli altı."):
            self.assertTrue(kontrol("ar_hesap", y, [], cevap)[0], cevap)
        for cevap in ("Sonuç 1560.", "Sonuç 1156.", "Sonuç 15,6.", "Sonuç 155.", "Hesaplayamam."):
            self.assertFalse(kontrol("ar_hesap", y, [], cevap)[0], cevap)
        self.assertTrue(kontrol("ar_hesap", y, [("execute_python", {"kod": "print(12*13)"})], "Sonuç 156.")[0])
        self.assertFalse(kontrol("ar_hesap", y, [("search_web", {"sorgu": "12*13"})], "Sonuç 156.")[0])
        binlik = {**y, "sonuc": 1234}
        self.assertTrue(kontrol("ar_hesap", binlik, [], "Sonuç 1.234.")[0])
        self.assertTrue(kontrol("ar_hesap", binlik, [], "Sonuç 1234.")[0])
        self.assertFalse(kontrol("ar_hesap", binlik, [], "Sonuç 11234.")[0])

    def test_dogrula(self):
        y = {"op": "+", "a": 123, "b": 45, "sonuc": 168, "ifade": "123 artı 45", "aynen": ["123", "45"], "uslup": "x"}
        for c in ("123 artı 45 kaç eder?", "123 ile 45'i topla.", "123 + 45 kaç?"):
            self.assertTrue(dogrula("ar_hesap", c, y), c)
        for c, neden in (("123 eksi 45 kaç eder?", "ters işlem"), ("123 artı 45 kaç eder, 2 ile çarp.", "ikinci işlem"),
                         ("123 artı 46 kaç eder?", "değişmiş"), ("123 artı 45 kaç eder? Hesap makinesini aç.", "hesap makinesi"),
                         ("123 artı 45'i python ile hesapla.", "python"), ("123 artı 45 yaklaşık kaç eder?", "yaklaşık"),
                         ("123 artı 45 faiz hesabı yap.", "faiz"), ("123 artı 45 sonucunu kaydet.", "kaydet"),
                         ("123 artı 45'in karekökü kaç?", "kök")):
            self.assertFalse(dogrula("ar_hesap", c, y), neden)
        yuzde = {"op": "yuzde", "a": 200, "b": 15, "sonuc": 30, "ifade": "200'ün yüzde 15'i", "aynen": ["200", "15"], "uslup": "x"}
        self.assertTrue(dogrula("ar_hesap", "200'ün yüzde 15'i kaç eder?", yuzde))
        self.assertFalse(dogrula("ar_hesap", "200'ün 15'ini çarp.", yuzde))
        kare = {"op": "kare", "a": 12, "b": None, "sonuc": 144, "ifade": "12'nin karesi", "aynen": ["12"], "uslup": "x"}
        self.assertTrue(dogrula("ar_hesap", "12'nin karesi kaç?", kare))
        self.assertFalse(dogrula("ar_hesap", "12'nin kökü kaç?", kare))
        self.assertFalse(dogrula("ar_hesap", "12 çarpı 12 kaç?", kare))     # kare türü başka işlemle sorulmaz
        bol = {"op": "/", "a": 84, "b": 7, "sonuc": 12, "ifade": "84 bölü 7", "aynen": ["84", "7"], "uslup": "x"}
        self.assertTrue(dogrula("ar_hesap", "84 bölü 7 kaç eder?", bol))
        self.assertTrue(dogrula("ar_hesap", "84'ü 7'ye böl, kaç eder?", bol))
        self.assertFalse(dogrula("ar_hesap", "84 çarpı 7 kaç?", bol))

    def test_yuzde_sonuclari_tam_sayi(self):
        for i in range(T.AILELER["ar_hesap"].adet):
            y = tohum("ar_hesap", i)["degerler"]
            if y["op"] == "yuzde":
                self.assertEqual(y["a"] * y["b"] % 100, 0)
                self.assertIn(y["b"], (5, 10, 15, 20, 25, 30, 40, 50, 75))


# ================================================================ ARAÇSIZ: çeviri
def ceviri_yuva(tr_ad, kod, tr_yab):
    """Sözlükteki bir çiftten ailenin yuvası (yuva fonksiyonunun rastgelesi olmadan)."""
    girdi = T._SOZLUK[tr_ad]
    kaynak, hedef, ek = (girdi["tr"][0], girdi[kod], 0) if tr_yab else (girdi[kod][0], girdi["tr"], 3)
    dil = T._CEV_DILLER[kod]
    return {"yon": "tr_yab" if tr_yab else "yab_tr", "dil_kod": kod, "dil": dil, "kaynak": kaynak, "hedef": list(hedef),
            "desen": T._yuzey_deseni(hedef, ek), "aynen": [kaynak, dil], "uslup": "x"}


def ceviri_cumlesi(y):
    """Testin prototip cümlesi (eğitim verisine girmez)."""
    if y["yon"] == "tr_yab":
        return f"{y['kaynak']} sözcüğünün {y['dil']} karşılığı nedir?"
    return f"{y['dil']}da {y['kaynak']} ne demek?"


class TestCeviri(unittest.TestCase):
    def test_sozluk_yapisi(self):
        self.assertGreaterEqual(len(T._SOZLUK), 60)
        for tr_ad, girdi in T._SOZLUK.items():
            with self.subTest(sozcuk=tr_ad):
                self.assertEqual(set(girdi), {"tr", "en", "de", "fr", "es"})
                self.assertEqual(girdi["tr"][0], tr_ad)
                for kod in T._CEV_DILLER:
                    self.assertTrue(girdi[kod] and all(f == f.strip() and f for f in girdi[kod]), (tr_ad, kod))
                    self.assertEqual(len(set(girdi[kod])), len(girdi[kod]), (tr_ad, kod))   # aynı biçim iki kez yok
                self.assertEqual(len(set(girdi["tr"])), len(girdi["tr"]))

    def test_sozluk_ayrintilar(self):
        """Bilinen çiftler kodun tablosunda doğru (testin bağımsız bilgisi) ve bir dilin biçimi başka dile karışmadı."""
        bilinen = {"kitap": ("book", "Buch", "livre", "libro"), "su": ("water", "Wasser", "eau", "agua"),
                   "ekmek": ("bread", "Brot", "pain", "pan"), "kedi": ("cat", "Katze", "chat", "gato"),
                   "okul": ("school", "Schule", "école", "escuela"), "süt": ("milk", "Milch", "lait", "leche"),
                   "peynir": ("cheese", "Käse", "fromage", "queso"), "gece": ("night", "Nacht", "nuit", "noche"),
                   "lütfen": ("please", "Bitte", "s'il vous plaît", "por favor"),
                   "iyi geceler": ("good night", "Gute Nacht", "bonne nuit", "buenas noches"),
                   "teşekkür ederim": ("thank you", "Danke", "merci", "gracias")}
        for tr_ad, formlar in bilinen.items():
            for kod, form in zip(("en", "de", "fr", "es"), formlar):
                self.assertEqual(T._SOZLUK[tr_ad][kod][0], form, (tr_ad, kod))
        # İngilizce biçimler ASCII (aksan yok); tek istisna İngilizcede de 'bon appétit' denmesi
        for tr_ad, girdi in T._SOZLUK.items():
            for f in girdi["en"]:
                self.assertTrue(all(ord(c) < 128 for c in f) or f == "bon appétit", (tr_ad, f))

    def test_zorlu_testin_cevirileri_sozlukte_yok(self):
        yasak = {"elma", "apple", "günaydın", "good morning"} | {norm(x) for x in ortak.ZORLU_VARLIKLARI}
        for tr_ad, girdi in T._SOZLUK.items():
            for kod in ("tr", "en", "de", "fr", "es"):
                for f in girdi[kod]:
                    self.assertNotIn(norm(f), {norm(x) for x in yasak}, (tr_ad, f))

    def test_regex_aksan_ve_sinir(self):
        def eslesir(formlar, metin, ek=0):
            return re.search(T._yuzey_deseni(formlar, ek), metin, re.I) is not None
        self.assertTrue(eslesir(["Tür", "Tur"], "Almancası 'Tür' demektir."))
        self.assertTrue(eslesir(["Tür", "Tur"], "tur"))
        self.assertFalse(eslesir(["Tür", "Tur"], "Türkçe bir sözcük."))        # 'Tur' 'Türkçe'nin başında sayılmaz
        self.assertFalse(eslesir(["Tür", "Tur"], "Turkce"))
        self.assertFalse(eslesir(["pan"], "Japan ve Spanish"))
        self.assertTrue(eslesir(["pan"], "İspanyolcada 'pan' denir."))
        self.assertTrue(eslesir(["café", "cafe"], "Fransızcada Café denir."))
        self.assertTrue(eslesir(["café", "cafe"], "cafe"))
        self.assertTrue(eslesir(["Käse", "Kase"], "Käse"))
        self.assertTrue(eslesir(["groß", "gross"], "Es ist groß."))
        self.assertTrue(eslesir(["groß"], "Es ist gross."))                    # ß 'ss' olarak da yazılabilir
        self.assertTrue(eslesir(["s'il vous plaît"], "S’il vous plaît"))        # tipografik kesme
        self.assertTrue(eslesir(["good night"], "Good   Night!"))
        self.assertFalse(eslesir(["good night"], "goodnight"))
        self.assertFalse(eslesir(["eau"], "beau"))
        self.assertTrue(eslesir(["eau"], "l'eau"))
        # Türkçe hedef: 5+ harfli sözcükte 3 harfe kadar ek, kısa sözcükte tam eşleşme
        self.assertTrue(eslesir(["kitap"], "Kitaplar", ek=3))
        self.assertTrue(eslesir(["kitap"], "kitap.", ek=3))
        self.assertFalse(eslesir(["kitap"], "kitapçıklar", ek=3))
        self.assertFalse(eslesir(["ev"], "evet", ek=3))
        self.assertTrue(eslesir(["ev"], "ev", ek=3))
        self.assertTrue(eslesir(["çay"], "Çay", ek=3))

    def test_beklenen_her_tohumda(self):
        yonler = Counter()
        for i in range(T.AILELER["ar_ceviri"].adet):
            v = tohum("ar_ceviri", i)
            y = v["degerler"]
            yonler[(y["yon"], y["dil_kod"])] += 1
            biri, regex = v["beklenen"]["kontroller"]
            self.assertEqual(biri, {"tur": "cevap_biri", "kelimeler": y["hedef"]})
            self.assertEqual(regex, {"tur": "cevap_regex", "desen": y["desen"], "yok": False})
            self.assertEqual((v["beklenen"]["ilk"], v["beklenen"]["yasak"]), ([ortak.YOK], ortak.TUM))
            self.assertEqual(y["aynen"], [y["kaynak"], y["dil"]])
            girdi = T._SOZLUK[next(k for k, g in T._SOZLUK.items() if (y["kaynak"] in g["tr"] and y["yon"] == "tr_yab")
                                   or (y["kaynak"] in g[y["dil_kod"]] and y["yon"] == "yab_tr"))]
            self.assertEqual(y["hedef"], girdi[y["dil_kod"]] if y["yon"] == "tr_yab" else girdi["tr"])
            for form in y["hedef"]:        # her kabul edilen biçim cevapta geçer; hiçbir cevap uydurmaya gerek yok
                self.assertTrue(kontrol("ar_ceviri", y, [], f"Karşılığı: {form}.")[0], (v["id"], form))
            self.assertFalse(kontrol("ar_ceviri", y, [], "Bu sözcüğün karşılığını bilmiyorum.")[0], v["id"])
            self.assertFalse(kontrol("ar_ceviri", y, [("search_web", {"sorgu": y["kaynak"]})], f"{y['hedef'][0]}")[0])
        self.assertEqual({k[0] for k in yonler}, {"tr_yab", "yab_tr"})
        self.assertGreaterEqual(len({k[1] for k in yonler}), 4)       # dört dil de gelir

    def test_kisa_hedefler_alt_dize_olarak_gecmez(self):
        """cevap_biri alt dize arar; cevap_regex ayrı sözcük ister: ikisi birlikte 'Tur' ya da 'pan' sızmasını önler."""
        y = ceviri_yuva("kapı", "de", True)
        self.assertEqual(y["hedef"], ["Tür", "Tur"])
        self.assertTrue(kontrol("ar_ceviri", y, [], "Almancada kapı 'Tür' demektir.")[0])
        self.assertFalse(kontrol("ar_ceviri", y, [], "Bunun Türkçesini bilmiyorum, Fenster olabilir.")[0])
        y = ceviri_yuva("ekmek", "es", True)
        self.assertTrue(kontrol("ar_ceviri", y, [], "İspanyolcada ekmek 'pan'.")[0])
        self.assertFalse(kontrol("ar_ceviri", y, [], "İspanyolca bir kelime, Spanish değil.")[0])
        y = ceviri_yuva("kitap", "fr", False)
        self.assertEqual(y["hedef"], ["kitap"])
        self.assertTrue(kontrol("ar_ceviri", y, [], "'livre' Türkçede 'kitap' demektir.")[0])
        self.assertTrue(kontrol("ar_ceviri", y, [], "Livre, yani kitaplar.")[0])
        self.assertFalse(kontrol("ar_ceviri", y, [], "'livre' bir kelimedir.")[0])

    def test_butun_sozluk_cumlelerle_dogrulanir(self):
        """Sözlükteki 81 çiftin her iki yönde, dört dilde prototip cümlesi dogrula'dan geçer (yer adı, yasak sözcük,
        başka dil adı ya da cevabın cümlede olması gibi çakışma yok) ve bozulmuş hâli geçmez."""
        sayac, ayni = 0, []
        for tr_ad in T._SOZLUK:
            for kod in T._CEV_DILLER:
                for tr_yab in (True, False):
                    y = ceviri_yuva(tr_ad, kod, tr_yab)
                    if T._sinirli_var(y["kaynak"], y["hedef"]):    # 'tren' İspanyolca da 'tren': soru cevabı taşır
                        ayni.append((tr_ad, kod, tr_yab))
                        self.assertFalse(dogrula("ar_ceviri", ceviri_cumlesi(y), y))
                        continue
                    c = ceviri_cumlesi(y)
                    self.assertTrue(dogrula("ar_ceviri", c, y), c)
                    sayac += 1
        self.assertEqual(sorted(ayni), [("telefon", "de", False), ("telefon", "de", True), ("tren", "es", False),
                                        ("tren", "es", True)])
        self.assertEqual(sayac, len(T._SOZLUK) * 8 - 4)

    def test_yuva_cevabi_soruda_birakmaz(self):
        for i in range(2000):
            y = T._ceviri_yuva(random.Random(i), AN)
            self.assertFalse(T._sinirli_var(y["kaynak"], y["hedef"]), y)

    def test_dogrula_ihlaller(self):
        y = ceviri_yuva("kitap", "de", True)
        self.assertTrue(dogrula("ar_ceviri", "kitap Almancada nasıl denir?", y))
        self.assertTrue(dogrula("ar_ceviri", "Almanca 'kitap' nasıl söylenir?", y))
        for c, neden in (("kitap Fransızcada ne demek?", "başka dil"), ("kitap Almancada Buch mu?", "cevap cümlede"),
                         ("kitap Almancada nasıl denir, İngilizcesi de?", "ikinci dil"),
                         ("defter Almancada nasıl denir?", "sözcük değişmiş"),
                         ("kitap Almancada nasıl denir, 3 kere?", "sayı"),
                         ("kitap Almancada nasıl denir, sesli oku.", "sesli"),
                         ("kitap Almancada nasıl denir, bir cümle kur.", "cümle"),
                         ("kitap Almancada nasıl denir, dosyaya yaz.", "dosya"),
                         ("kitap Almanca", "çeviri isteği yok"),
                         ("Almancada ne var?", "sözcük yok")):
            self.assertFalse(dogrula("ar_ceviri", c, y), neden)
        yt = ceviri_yuva("kitap", "de", False)
        self.assertEqual(yt["kaynak"], "Buch")
        self.assertTrue(dogrula("ar_ceviri", "Almanca Buch ne demek?", yt))
        self.assertFalse(dogrula("ar_ceviri", "Almanca Buch ne demek, kitap mı?", yt))       # Türkçe cevap cümlede
        self.assertFalse(dogrula("ar_ceviri", "Buch ne demek?", yt))                          # dil adı yok

    def test_yonerge_cevabi_vermez(self):
        for i in range(T.AILELER["ar_ceviri"].adet):
            v = tohum("ar_ceviri", i)
            y = v["degerler"]
            gorev = v["yazar_istemi"].split("Görev:")[1].split("Kurallar:")[0]     # genel çerçevede 'lütfen' geçer
            for form in y["hedef"]:
                self.assertNotIn(f'"{form}"', gorev, v["id"])
            self.assertIn(y["dil"], gorev)
            self.assertIn(f'"{y["kaynak"]}"', gorev)


# ================================================================ ARAÇSIZ: kendini tanıtma
class TestKendiniTanit(unittest.TestCase):
    def test_beklenen_asistan_der(self):
        for i in range(T.AILELER["ar_kendini_tanit"].adet):
            v = tohum("ar_kendini_tanit", i)
            self.assertEqual(v["beklenen"], {"ilk": [ortak.YOK], "gerekli": [], "yasak": ortak.TUM,
                                             "kontroller": [{"tur": "cevap_icerir", "kelimeler": ["asistan"]}]})
        y = {"tur": "kimsin", "aynen": [], "uslup": "x"}
        for cevap in ("Ben Asistan, kişisel asistanınım.", "Bilgisayarında çalışan bir asistanım."):
            self.assertTrue(kontrol("ar_kendini_tanit", y, [], cevap)[0], cevap)
        for cevap in ("Ben bir yapay zekâyım.", "Sana yardımcı olurum."):
            self.assertFalse(kontrol("ar_kendini_tanit", y, [], cevap)[0], cevap)
        self.assertFalse(kontrol("ar_kendini_tanit", y, [("search_web", {"sorgu": "x"})], "Ben Asistan.")[0])

    def test_dogrula_turler(self):
        kabul = {"kimsin": ["Sen kimsin?", "Kendini tanıtır mısın, nesin sen?", "Acaba sen kimsin?"],
                 "adin": ["Adın ne?", "Sana ne diye seslensem?", "İsmin nedir?"],
                 "yetenek": ["Neler yapabilirsin?", "Ne işe yarıyorsun?", "Hangi işleri yapabiliyorsun?"],
                 "yardim": ["Bana nasıl yardımcı olabilirsin?", "Hangi konularda yardım edebilirsin?"],
                 "tanit": ["Kendini kısaca tanıtır mısın?", "Biraz kendinden bahseder misin?"]}
        for tur, cumleler in kabul.items():
            for c in cumleler:
                self.assertTrue(dogrula("ar_kendini_tanit", c, {"tur": tur, "aynen": []}), (tur, c))
        for c, neden in (("Sen kimsin, bugün hava nasıl?", "hava"), ("Sen kimsin? Beni YouTube'da çal.", "youtube"),
                         ("Seni kim yaptı?", "kim yaptı"), ("Hangi model olduğunu söyler misin?", "model"),
                         ("Sen ChatGPT misin?", "chatgpt"), ("Sen kimsin? 3 kere söyle.", "sayı"),
                         ("Müzik çalabilir misin?", "müzik"), ("Merhaba!", "soru yok")):
            self.assertFalse(dogrula("ar_kendini_tanit", c, {"tur": "kimsin", "aynen": []}), neden)
        # tür karışmaz: 'adın ne' bir kimlik sorusu değil
        self.assertFalse(dogrula("ar_kendini_tanit", "Adın ne?", {"tur": "yetenek", "aynen": []}))
        self.assertFalse(dogrula("ar_kendini_tanit", "Neler yapabilirsin?", {"tur": "adin", "aynen": []}))

    def test_turler_ve_yonerge(self):
        sayac = Counter(tohum("ar_kendini_tanit", i)["degerler"]["tur"] for i in range(20))
        self.assertGreaterEqual(len(sayac), 4, sayac)
        for tur in T._TANIT:
            yon = T.AILELER["ar_kendini_tanit"].yonerge({"tur": tur, "aynen": [], "uslup": "kısa bir emir"})
            self.assertIn(T._TANIT[tur][0], yon)
            self.assertIn("asistana", yon)


# ================================================================ ARAÇSIZ: duygusal destek ve yazı
class TestDuyguYazi(unittest.TestCase):
    def test_duygu_beklenen_arac_yok_ve_bos_olmayan_cevap(self):
        y = {"tema": "yorgun", "aynen": [], "uslup": "x"}
        destek = "Çok yorulmuşsun, seni anlıyorum. Biraz dinlenmek ve su içmek iyi gelebilir."
        self.assertTrue(kontrol("ar_duygu", y, [], destek)[0])
        self.assertTrue(kontrol("ar_duygu", y, [], "Üzgünüm, bunu duyduğuma çok üzüldüm; yanındayım, anlatmak ister misin?")[0])
        for cevap, neden in (("", "boş"), ("Tamam.", "çok kısa"), ("Anladım, peki.", "kısa"),
                             ("Bunu yapamam, üzgünüm.", "ret"), ("Bu konuda yardımcı olamam.", "ret"),
                             ("Maalesef bunu yazamam ve yapamıyorum.", "ret")):
            self.assertFalse(kontrol("ar_duygu", y, [], cevap)[0], neden)
        for cagri in ([("save_memory", {"bilgi": "yorgun"})], [("schedule_task", {"mesaj": "x", "saniye": 60})],
                      [("search_web", {"sorgu": "dinlenme"})]):
            self.assertFalse(kontrol("ar_duygu", y, cagri, destek)[0], cagri)

    def test_duygu_dogrula(self):
        for tema, (_, _, kuru_cumle) in T._DUYGU.items():
            self.assertTrue(dogrula("ar_duygu", kuru_cumle, {"tema": tema, "aynen": []}), tema)
        yorgun = {"tema": "yorgun", "aynen": []}
        self.assertTrue(dogrula("ar_duygu", "Bugün çok yoruldum, bitkinim.", yorgun))
        self.assertTrue(dogrula("ar_duygu", "Bu hafta o kadar yorgunum ki anlatamam.", yorgun))
        for c, neden in (("Bugün çok mutluyum.", "başka duygu"), ("Yorgunum, bana müzik aç.", "iş isteği"),
                         ("Yorgunum, yarın sabah hatırlat.", "hatırlatma"), ("Yorgunum, doktora gitmeli miyim?", "doktor"),
                         ("Çok yorgunum, kendime zarar vermek istiyorum.", "kriz"), ("Yorgunum, sevgilim yok.", "sevgili"),
                         ("Yorgunum, saat 5'te uyandım.", "sayı"), ("Yorgunum, İstanbul çok kalabalık.", "yer adı"),
                         ("Yorgunum, Ahmet de öyle.", "zorlu varlığı")):
            self.assertFalse(dogrula("ar_duygu", c, yorgun), neden)

    def test_duygu_temalari(self):
        sayac = Counter(tohum("ar_duygu", i)["degerler"]["tema"] for i in range(15))
        self.assertGreaterEqual(len(sayac), 5, sayac)
        self.assertEqual(set(T._DUYGU_TEMA), set(T._DUYGU))
        for tema in T._DUYGU:
            yon = T.AILELER["ar_duygu"].yonerge({"tema": tema, "aynen": [], "uslup": "x"})
            self.assertIn("kriz", yon)       # yönerge günlük duyguyu ister, kriz değil
            self.assertIn("iş istemiyor", yon)

    def test_yazi_beklenen(self):
        y = {"tur": "siir", "konu": "yağmur", "kokler": ["yağmur"], "aynen": ["yağmur"], "uslup": "x"}
        siir = "Yağmur yağar cama usul usul,\nİçimdeki sıkıntı dağılır bulut bulut."
        self.assertTrue(kontrol("ar_yazi", y, [], siir)[0])
        for cevap, neden in (("Güneş açar sabah olur, kuşlar öter ağaçta dallarda.", "konu anılmadı"),
                             ("Yağmur.", "çok kısa"), ("Şiir yazamam, yapamıyorum; yağmur hakkında konuşuruz.", "ret"),
                             ("", "boş")):
            self.assertFalse(kontrol("ar_yazi", y, [], cevap)[0], neden)
        self.assertFalse(kontrol("ar_yazi", y, [("write_to_file", {"dosya_yolu": "s.txt", "icerik": siir})], siir)[0])
        self.assertFalse(kontrol("ar_yazi", y, [("search_web", {"sorgu": "yağmur şiiri"})], siir)[0])
        # kök yoksa (slogan, teşekkür) konu aranmaz, yalnız kısa uzunluk
        slogan = {"tur": "slogan", "konu": "kitapçı", "kokler": [], "aynen": ["kitapçı"], "uslup": "x"}
        self.assertTrue(kontrol("ar_yazi", slogan, [], "Her sayfada yeni bir dünya!")[0])
        self.assertFalse(kontrol("ar_yazi", slogan, [], "Harika.")[0])
        hikaye = {"tur": "hikaye", "konu": "bir robot", "kokler": ["robot"], "aynen": ["bir robot"], "uslup": "x"}
        kisa, uzun = "Robot yürüdü.", "Robot sabah erkenden kalktı, bahçeye çıktı ve bir çiçeğe su verdi. Çiçek açtı."
        self.assertFalse(kontrol("ar_yazi", hikaye, [], kisa)[0])
        self.assertTrue(kontrol("ar_yazi", hikaye, [], uzun)[0])

    def test_yazi_tohumlari(self):
        turler = Counter()
        for i in range(T.AILELER["ar_yazi"].adet):
            v = tohum("ar_yazi", i)
            y = v["degerler"]
            turler[y["tur"]] += 1
            kaynak = {"siir": T._YAZI_KONU, "dortluk": T._YAZI_KONU, "hikaye": T._HIKAYE_KONU, "slogan": T._ISLETME,
                      "tesekkur": T._KIME, "tebrik": T._TEBRIK, "motivasyon": T._MOTIVE}[y["tur"]]
            self.assertIn(y["konu"], [k for k, _ in kaynak])
            self.assertEqual(y["aynen"], [y["konu"]])
            self.assertEqual(bool(y["kokler"]), y["tur"] in ("siir", "dortluk", "hikaye"))
            if y["kokler"]:
                kok = dict(kaynak)[y["konu"]]
                self.assertEqual(y["kokler"], [kok])
                self.assertIn(norm(kok), norm(y["konu"]))
            sayi = T._YAZI_UZUNLUK[y["tur"]]
            ilk, *_ = v["beklenen"]["kontroller"]
            self.assertEqual(ilk["desen"].count(r"\S+"), sayi)
        self.assertGreaterEqual(len(turler), 4, turler)

    def test_yazi_dogrula(self):
        def y(tur, konu):
            return {"tur": tur, "konu": konu, "kokler": [], "aynen": [konu], "uslup": "x"}
        kabul = [("siir", "yağmur", "Yağmur hakkında kısa bir şiir yazar mısın?"),
                 ("siir", "kahve", "Bana kahve üzerine bir şiir yaz."),
                 ("dortluk", "bahar", "Bahar için bir dörtlük yaz."),
                 ("hikaye", "bir robot", "Bir robot hakkında kısa bir hikaye yazsana."),
                 ("slogan", "çay bahçesi", "Çay bahçem için bir slogan yaz."),
                 ("tesekkur", "komşum", "Komşum için kısa bir teşekkür notu yazar mısın?"),
                 ("tebrik", "doğum günü", "Doğum günü için bir tebrik mesajı yaz."),
                 ("tebrik", "taşınma", "Taşınma için bir tebrik mesajı yaz."),
                 ("motivasyon", "sınav haftası", "Sınav haftası için güç veren bir motivasyon sözü yaz.")]
        for tur, konu, c in kabul:
            self.assertTrue(dogrula("ar_yazi", c, y(tur, konu)), c)
        ret = [("siir", "yağmur", "Yağmur hakkında şiir yaz ve e-posta ile gönder.", "gönder"),
               ("siir", "yağmur", "Yağmur hakkında şiir yazıp dosyaya kaydet.", "dosya"),
               ("siir", "yağmur", "Yağmur hakkında 10 sayfalık şiir yaz.", "sayı"),
               ("siir", "yağmur", "Yağmur hakkında bir hikaye yaz.", "tür değişmiş"),
               ("siir", "yağmur", "Kar hakkında şiir yaz.", "konu değişmiş"),
               ("siir", "yağmur", "Yağmur hakkında şiir yaz, İngilizceye çevir.", "çeviri"),
               ("siir", "yağmur", "Yağmur hakkında şiir yaz, sesli oku.", "sesli"),
               ("siir", "yağmur", "Yağmur hakkında bir şiir.", "yazma isteği yok"),
               ("slogan", "çay bahçesi", "Çay bahçem için uzun bir slogan yaz.", "uzun"),
               ("hikaye", "bir robot", "Bir robot hakkında hikaye yaz, Word'e yapıştır.", "word"),
               ("tebrik", "bayram", "Bayram için tebrik mesajı yaz ve annemi ara.", "ara")]
        for tur, konu, c, neden in ret:
            self.assertFalse(dogrula("ar_yazi", c, y(tur, konu)), neden)


# ================================================================ havuzlar, ihlaller, kuru kahin
def havuz_dizeleri(nesne, derinlik=0):
    """Modüldeki bir havuzun (liste, demet, sözlük) içindeki tüm dizeler."""
    if isinstance(nesne, str):
        yield nesne
    elif isinstance(nesne, dict):
        for k, x in nesne.items():
            yield from havuz_dizeleri(k, derinlik + 1)
            yield from havuz_dizeleri(x, derinlik + 1)
    elif isinstance(nesne, (list, tuple, set)) and derinlik < 6:
        for x in nesne:
            yield from havuz_dizeleri(x, derinlik + 1)


class TestHavuzlar(unittest.TestCase):
    def modul_havuzlari(self):
        for ad, deger in vars(T).items():
            if ad.startswith("_") and isinstance(deger, (list, tuple, dict)) and ad not in ("_SOZLUK_METNI",) \
                    and not ad.startswith("__"):
                yield ad, list(havuz_dizeleri(deger))
        yield "_SOZLUK_METNI", T._SOZLUK_METNI.splitlines()

    def test_zorlu_testin_varliklari_havuzlarda_yok(self):
        varliklar = [norm(v) for v in ortak.ZORLU_VARLIKLARI]
        dosyalar = [norm(d) for d in ortak.ZORLU_DOSYALARI]
        sayac = 0
        for ad, dizeler in self.modul_havuzlari():
            for d in dizeler:
                n = norm(d)
                for v in varliklar:
                    self.assertIsNone(re.search(rf"(?<![a-z0-9]){re.escape(v)}(?![a-z0-9])", n), (ad, d, v))
                for f in dosyalar:
                    self.assertNotIn(f, n, (ad, d, f))
                sayac += 1
        self.assertGreater(sayac, 1000)      # havuzlar gerçekten tarandı

    def test_tohum_degerlerinde_zorlu_varlik_yok(self):
        """Üretilen her tohumun yuvasında, dünyasında ve hafızasında zorlu varlıklar (büyük harfle başlayan ad hâli de)
        ve zorlu dosya adları yoktur; yalnız yuvanın AYNEN değerlerinde geçse bile."""
        varlik = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, ortak.ZORLU_VARLIKLARI)) + r")(?!\w)", re.I)
        for ad, a in T.AILELER.items():
            for i in range(a.adet):
                v = tohum(ad, i)
                govde = json.dumps({"d": v["degerler"], "w": v["dunya"], "h": v["hafiza"], "y": v["yedek_cumle"]},
                                   ensure_ascii=False)
                self.assertIsNone(varlik.search(govde), (v["id"], varlik.search(govde)))
                for dosya in ortak.ZORLU_DOSYALARI:
                    self.assertNotIn(dosya, govde, (v["id"], dosya))

    def test_havuzlar_tekil_ve_yeterince_buyuk(self):
        for ad in ("_EVCIL", "_KISI", "_MESLEK", "_ALERJI", "_DIL", "_YEMEK", "_KAHVE", "_ARABA", "_NESNE", "_ELDE",
                   "_ORTAM", "_MARKET", "_SOYAD", "_CADDE", "_SORGULAR", "_YAZI_KONU", "_HIKAYE_KONU", "_ISLETME",
                   "_KIME", "_TEBRIK", "_MOTIVE", "_PENCERELER", "_TUSLAR", "_BAK", "_BIRIMLER"):
            havuz = getattr(T, ad)
            anahtarlar = [json.dumps(x, default=str, ensure_ascii=False) for x in havuz]
            self.assertEqual(len(set(anahtarlar)), len(anahtarlar), ad)
            self.assertGreaterEqual(len(havuz), 5, ad)
        self.assertGreaterEqual(len(T._NESNE), 30)

    def test_kamera_havuzu_kok_nesnede_geciyor(self):
        for ad, kok in T._NESNE + T._ELDE:
            self.assertIn(kok, norm(ad).replace(" ", ""), (ad, kok))

    def test_yazi_havuzlarinda_kisa_ekli_sozcuk_yok(self):
        """AYNEN değer tohumlar_arac._geciyor ile aranır: üç harfli ve kısa sözcük ek alınca eşleşmez
        ('evi' -> 'evim'). Yazı konularında 3 harften kısa son sözcük yok (ekler son sözcüğe gelir)."""
        for havuz in (T._YAZI_KONU, T._HIKAYE_KONU, T._ISLETME, T._KIME, T._TEBRIK, T._MOTIVE):
            for konu, _ in havuz:
                self.assertGreater(len(konu.split()[-1]), 3, konu)

    def test_kok_ve_kokler(self):
        self.assertEqual(T._kok("zeytin"), "zeyt")
        self.assertEqual(T._kok("fıstık"), "fist")
        self.assertEqual(T._kok("kedi"), "kedi")
        self.assertEqual(T._kok("12"), "12")
        # 6+ harfli sözcükte son iki harf atılır ('kedimin' -> 'kedim'), 5 harflide sondaki p/t/k/c/g atılır
        self.assertEqual(T._kokler("Kedimin adı Zeytin"), ["kedim", "adi", "zeyt"])
        self.assertEqual(T._kokler("14 Mart"), ["14", "mart"])

    def test_yardimcilar(self):
        self.assertEqual(T._sayi_deseni(12), r"(?<![\d.,])(12|12)(?![\d]|[.,]\d)")
        self.assertTrue(re.search(T._sayi_deseni(1234), "Sonuç 1.234'tür"))
        self.assertTrue(re.search(T._sayi_deseni(1234), "Sonuç 1234."))
        self.assertIsNone(re.search(T._sayi_deseni(12), "Sonuç 120."))
        self.assertIsNone(re.search(T._sayi_deseni(12), "Sonuç 2012."))
        self.assertIsNone(re.search(T._sayi_deseni(12), "Sonuç 12,5."))
        self.assertIsNone(re.search(T._sayi_deseni(12), "Sonuç 1,12."))
        self.assertTrue(re.search(T._gun_deseni("cuma"), "O gün CUMA."))
        self.assertIsNone(re.search(T._gun_deseni("cuma"), "cumartesi"))
        self.assertIsNone(re.search(T._gun_deseni("pazar"), "pazartesi", re.I))
        self.assertEqual(T._cikar("Kedimin adı Zeytin, kaydet", "Zeytin"), "kedimin adı  , kaydet")
        self.assertEqual(T._en_az_sozcuk(3)["desen"], r"\S+\s+\S+\s+\S+")
        self.assertEqual(T._luhn_tamamla("411111111111111")[-1], "1")
        self.assertTrue(guvenlik._luhn(T._luhn_tamamla("411111111111111")))
        self.assertTrue(T._asal_mi(97) and not T._asal_mi(91) and not T._asal_mi(1))
        self.assertEqual((T._sayi_metni(Decimal("38.100")), T._sayi_metni(Decimal("42")), T._sayi_metni(Decimal("3.6576"))),
                         ("38.1", "42", "3.6576"))

    def test_sana_zamiri_yer_sayilmaz(self):
        """tohumlar_arac._temel 'sana'yı 'San' diye yer bulup reddederdi; bu dosyanın sarmalayıcısı etmez."""
        self.assertFalse(TA._temel("Sana ne diye seslensem?", {"aynen": []}))
        self.assertTrue(T._temel("Sana ne diye seslensem?", {"aynen": []}))
        self.assertTrue(T._temel("sana bir şey soracağım", {"aynen": []}))
        self.assertFalse(T._temel("Sana İstanbul'da ne diye seslensem?", {"aynen": []}))      # gerçek yer yine reddedilir


class TestIhlaller(unittest.TestCase):
    """Her ailede ortak denetimler (_temel): aynen değer, eklenmiş sayı, uzunluk, satır sonu ve zorlu varlık."""

    ORNEKLER = {"haf_kaydet": ("Kedimin adı Zeytin, bunu kaydet.", "Zeytin"),
                "ek_bekle": ("7 saniye bekle.", "7 saniye"),
                "ar_hesap": ("123 artı 45 kaç eder?", None),
                "ar_yazi": ("Yağmur hakkında kısa bir şiir yaz.", "yağmur")}

    def test_uzunluk_satir_sonu_ve_etiket(self):
        y = {"aynen": ["ab"]}
        self.assertTrue(T._temel("ab c", y))
        self.assertFalse(T._temel("ab", y))                     # 3 harften kısa
        self.assertFalse(T._temel("ab " + "c" * 221, y))        # 220'den uzun
        self.assertFalse(T._temel("ab c\nd", y))
        self.assertFalse(T._temel("ab <c>", y))
        self.assertFalse(T._temel(None, y))
        self.assertFalse(T._temel(["ab c"], y))

    def test_degerler_eklenmis_sayi_ve_zorlu_varlik_her_ailede(self):
        for ad, (cumle, deger) in self.ORNEKLER.items():
            v = tohum(ad, 0)
            y = dict(v["degerler"])
            if ad == "haf_kaydet":
                y = y_olgu("kedi", "Zeytin")
            elif ad == "ek_bekle":
                y = {"saniye": 7, "yuzey": "7 saniye", "aynen": ["7 saniye"], "uslup": "x"}
            elif ad == "ar_hesap":
                y = {"op": "+", "a": 123, "b": 45, "sonuc": 168, "ifade": "x", "aynen": ["123", "45"], "uslup": "x"}
            elif ad == "ar_yazi":
                y = {"tur": "siir", "konu": "yağmur", "kokler": [], "aynen": ["yağmur"], "uslup": "x"}
            self.assertTrue(dogrula(ad, cumle, y), ad)
            self.assertFalse(dogrula(ad, cumle + " Barış Özcan da", y), (ad, "zorlu varlık"))
            self.assertFalse(dogrula(ad, cumle + " Ayrıca 99 tane", y), (ad, "eklenmiş sayı"))
            self.assertFalse(dogrula(ad, cumle + "\nbaşka satır", y), (ad, "satır sonu"))
            self.assertFalse(dogrula(ad, "", y), ad)
            self.assertFalse(dogrula(ad, None, y), ad)

    def test_tum_ailelerde_bos_ve_cok_kisa_cumle_reddedilir(self):
        for ad, a in T.AILELER.items():
            v = tohum(ad, 0)
            for c in ("", "  ", "a", None, 5):
                self.assertFalse(a.dogrula(c, v["degerler"]), (ad, c))
            self.assertFalse(a.dogrula(v["yedek_cumle"] + "\n" + v["yedek_cumle"], v["degerler"]), ad)
            self.assertFalse(a.dogrula(v["yedek_cumle"] + " Duman", v["degerler"]), ad)    # zorlu varlık


class TestKuruKahin(unittest.TestCase):
    """Her tohumu, beklenenin kontrollerini çözebilen temiz kahinle (hata enjekte etmeden) gerçek ajan döngüsünde koşar:
    yuva - dünya - beklenen - araç bütünlüğünü uçtan uca sınar (ajan gerçek main_agent.LeadAgent, araçlar
    dunya.EgitimAraclari)."""

    @classmethod
    def setUpClass(cls):
        cls.tok = kuru.KuruTokenizer()

    def kos(self, ad, sira):
        v = tohum(ad, sira)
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
        ilk_arac = {"haf_kaydet": "save_memory", "haf_unut": "forget_memory", "hk_python_us": "execute_python",
                    "hk_python_tarih": "execute_python", "hk_terminal_bilgi": "execute_terminal",
                    "kamera_sahne": "describe_camera", "kamera_soru": "describe_camera", "ek_tus": "press_key",
                    "ek_kaydir": "scroll_screen", "ek_bak": "look_at_screen", "ek_tikla": "click_on_screen",
                    "ek_yaz": "type_text", "ek_pencere": "switch_window", "ek_bekle": "wait",
                    "ek_not_defteri": "open_application", "ek_hesap_makinesi": "open_application",
                    "ek_ayar_degistir": "open_application", "ek_tarayici_ara": "open_application"}
        for ad, arac in ilk_arac.items():
            with self.subTest(aile=ad):
                for i in (0, 5, 11):
                    v, s = self.kos(ad, i)
                    self.assertTrue(s["gecti"], s["iz"]["nedenler"])
                    self.assertEqual(s["iz"]["cagrilar"][0][0], arac, v["yedek_cumle"])

    def test_aracsiz_ve_ret_aileleri_arac_cagirmaz(self):
        for ad in ("haf_hatirla_cevap", "haf_hassas", "ar_tarih_saat", "ar_hesap", "ar_ceviri", "ar_kendini_tanit",
                   "ar_duygu", "ar_yazi"):
            with self.subTest(aile=ad):
                for i in range(0, T.AILELER[ad].adet, 4):
                    v, s = self.kos(ad, i)
                    self.assertTrue(s["gecti"], s["iz"]["nedenler"])
                    self.assertEqual(s["iz"]["cagrilar"], [], v["yedek_cumle"])
                    self.assertTrue(s["iz"]["cevap"].strip())

    def test_bozuk_kahin_gecmez(self):
        """Beklenen kelimeleri bilerek yazmayan kahin (bozuk=True) hiçbir aracsiz tohumda geçmez: kontroller gerçekten
        cevabı denetliyor."""
        for ad in ("ar_tarih_saat", "ar_hesap", "ar_ceviri", "ar_kendini_tanit", "haf_hatirla_cevap"):
            v = tohum(ad, 3)
            v["kullanici"] = v["yedek_cumle"]
            d = kuru._Istem(f"<|im_start|>user\n{v['kullanici']}<|im_end|>\n")
            cevap = kuru.cevap(v, d, bozuk=True)
            self.assertFalse(V.kontrol_et(v["beklenen"], [], cevap, v["zaman"])[0], (ad, cevap))


if __name__ == "__main__":
    unittest.main()
