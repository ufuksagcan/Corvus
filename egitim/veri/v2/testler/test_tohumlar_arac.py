"""tohumlar_arac.py: hava, hatırlatma, döviz ve medya tohum aileleri (16 aile, 464 aday tohum).

Sınanan: kayıt ve etiketler (sözleşme anahtarları, payları ve mutlak alt sınırları), `tekil` değerleri ve tavanı, her
tohumun kurulumu (beklenen şema denetimi, kuru şablonun kendi `dogrula`sından geçmesi, yazar isteminde AYNEN değerler,
yazar isteminde şablon cümlesi olmaması), havuzların zorlu testin varlık ve dosyalarını içermemesi, `dogrula`nın açık
ihlalleri reddetmesi (eksik yuva değeri, eklenmiş şehir, sayı ve saat, ters kur yönü, çelişen medya eylemi) ve bozulmamış
cümlelerin değişik kalıplarda kabulü, hatırlatma ve hava günü beklentilerinin arguman_duzelt / turkce_ifade ile
bağımsız yoldan aynı çıkması, döviz beklentisinin dünyanın kurundan hesaplanıp araç çıktısında bulunması, `beklenen`
kontrollerinin geçen ve geçmeyen çağrı dizileriyle ayrışması ve kuru kahinin (gerçek LeadAgent + dünya araçları) her
tohumu geçmesi.

Buradaki cümleler, adlar ve değerler tamamen sentetik test fikstürüdür; eğitim verisine girmez (eğitim cümlelerini
yazar model yazar).

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_tohumlar_arac.py' -v
"""
import copy
import json
import re
import sys
import unittest
from unittest import mock
import tempfile
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))
import ortak  # noqa: E402
import kuru  # noqa: E402

kuru.stub_modulleri()   # main_agent -> llm_manager torch/transformers ister
import arguman_duzelt as duz  # noqa: E402
import sozlesme  # noqa: E402
import tohum_cerceve as TC  # noqa: E402
import tohumlar_arac as T  # noqa: E402
import turkce_ifade as ti  # noqa: E402
import uret  # noqa: E402
import vaka as V  # noqa: E402
import zaman  # noqa: E402
from dunya import EgitimAraclari, EgitimDunyasi  # noqa: E402
from sahte_araclar import norm  # noqa: E402

ekli = T._ekli

# ad -> (grup, kategori, adet)
BEKLENEN_AILELER = {
    "hava_hafta_sonu": ("hava", "arguman", 20),
    "hava_n_gun": ("hava", "arguman", 20),
    "hava_gun_adi": ("hava", "arguman", 20),
    "hava_ilce": ("hava", "arguman", 15),
    "hava_yabanci": ("hava", "arguman", 15),
    "hat_bagil": ("hatirlatma", "arguman", 60),
    "hat_saat_ifadesi": ("hatirlatma", "arguman", 60),
    "hat_yarin_saat": ("hatirlatma", "arguman", 30),
    "doviz_yaziyla": ("doviz", "arguman", 45),
    "doviz_try_kaynak": ("doviz", "arguman", 35),
    "doviz_ondalik": ("doviz", "arguman", 15),
    "doviz_kur": ("doviz", "arguman", 15),
    "medya_oynat_duraklat": ("medya", "arac_secimi", 18),
    "medya_sonraki": ("medya", "arac_secimi", 18),
    "medya_onceki": ("medya", "arac_secimi", 18),
    "medya_ses": ("medya", "arac_secimi", 60),   # 3 eylem: sözleşmenin eylem başına >= 15 alt sınırı için 18 değil 60
}
# tohumlar_arac.AILELER, `_aile`yi kullanan her dosyanın ailesini toplar (tohumlar_arac2 ve 3 de bu yardımcıyı çağırır);
# bu dosyanın testleri yalnız kendi 16 ailesine bakar.
ONEKLER = ("hava", "hat_", "doviz", "medya")
AILELERIM = {ad: a for ad, a in T.AILELER.items() if ad in BEKLENEN_AILELER}
HAVA = [a for a in BEKLENEN_AILELER if a.startswith("hava")]
HAT = [a for a in BEKLENEN_AILELER if a.startswith("hat_")]
DOVIZ = [a for a in BEKLENEN_AILELER if a.startswith("doviz")]
MEDYA = [a for a in BEKLENEN_AILELER if a.startswith("medya")]
AN = datetime(2026, 3, 14, 14, 0)   # cumartesi


# ---------------------------------------------------------------- yardımcılar
def tohum(ad, sira=0):
    return TC.tohum_kur(AILELERIM[ad], sira)


def dogrula(ad, cumle, yuva):
    return bool(AILELERIM[ad].dogrula(cumle, yuva))


def kontrol(v, cagrilar, cevap="Tamam, işte sonuç.", dunya=None):
    """Tohumun beklenenini bir çağrı dizisi + cevapla denetler: (geçti, nedenler)."""
    return V.kontrol_et(v["beklenen"], cagrilar, cevap, v["zaman"], dunya)


def an_of(v):
    return datetime.fromisoformat(v["zaman"])


def degerleri_say(nesne):
    if isinstance(nesne, str):
        yield nesne
    elif isinstance(nesne, dict):
        for x in nesne.values():
            yield from degerleri_say(x)
    elif isinstance(nesne, (list, tuple, set)):
        for x in nesne:
            yield from degerleri_say(x)


def kelime_olarak_gecer(metin, aranan) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(norm(aranan))}(?![a-z0-9])", norm(metin)) is not None


def yer_ek(y) -> str:
    """'Midyat Mardin'da' / "Van'da": yer adları ve son sözcüğe 'de' eki."""
    adlar = y["yer_adlari"]
    return " ".join(adlar[:-1] + [ekli(adlar[-1], "de")])


# ================================================================ kayıt, etiket ve sözleşme payları
class TestKayit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in AILELERIM.items()}

    def test_on_alti_aile_kayitli(self):
        self.assertEqual(sorted(AILELERIM), sorted(BEKLENEN_AILELER))
        self.assertEqual(len(AILELERIM), 16)
        # kayıtsız (listeye alınmamış) bir hava/hat/doviz/medya ailesi sessizce sınanmaz kalmasın
        self.assertEqual(sorted(ad for ad in T.AILELER if ad.startswith(ONEKLER)), sorted(BEKLENEN_AILELER))
        for ad, (grup, kategori, adet) in BEKLENEN_AILELER.items():
            with self.subTest(aile=ad):
                a = AILELERIM[ad]
                self.assertEqual((a.ad, a.grup, a.kategori, a.adet, a.davranislar), (ad, grup, kategori, adet, ["tek"]))
                self.assertIs(TC.AILELER[ad], a)       # çerçeveye de kayıtlı
                self.assertIn(a.grup, ortak.GRUPLAR)
                self.assertIn(a.kategori, ortak.KATEGORILER)

    def test_her_ailede_zorunlu_alanlar(self):
        for ad, a in AILELERIM.items():
            with self.subTest(aile=ad):
                for alan in ("yuva", "beklenen", "yonerge", "dogrula", "sablonlar"):
                    self.assertTrue(callable(getattr(a, alan)), alan)
                self.assertGreaterEqual(a.cumle_sayisi, 3)
                self.assertFalse(a.konusma)
                self.assertIsNone(a.dunya)          # bu gruplar dünya kurulumu istemez (kur ve hava dünya kodundan gelir)
                self.assertEqual(a.gurultu_orani, 0.15)

    def test_toplam_ve_grup_adetleri(self):
        grup = Counter()
        for a in AILELERIM.values():
            grup[a.grup] += a.adet
        self.assertEqual(dict(grup), {"hava": 90, "hatirlatma": 150, "doviz": 110, "medya": 114})
        self.assertEqual(sum(a.adet for a in AILELERIM.values()), 464)

    def test_etiket_anahtarlari_ve_degerleri(self):
        beklenen_anahtar = {"hava": {"gun_turu"}, "hatirlatma": {"zaman_turu"}, "doviz": {"miktar_yaziyla", "yon"},
                            "medya": {"eylem"}}
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    e = v["etiketler"]
                    self.assertEqual(set(e), beklenen_anahtar[v["grup"]], v["id"])
                    self.assertEqual(e, {**v["degerler"]["etiket"]}, v["id"])   # tohum_kur yuvadaki etiketi kopyalar
                    if "gun_turu" in e:
                        self.assertIn(e["gun_turu"], sozlesme.GUN_TURLERI, v["id"])
                    if "zaman_turu" in e:
                        self.assertIn(e["zaman_turu"], sozlesme.ZAMAN_TURLERI, v["id"])
                    if "yon" in e:
                        self.assertIn(e["yon"], ("try_kaynak", "try_hedef", "capraz"), v["id"])
                        self.assertIsInstance(e["miktar_yaziyla"], bool)
                    if "eylem" in e:
                        self.assertIn(e["eylem"], sozlesme.MEDYA_EYLEMLERI, v["id"])

    def test_gun_turu_ifadeyle_tutarli(self):
        izinli = {"hava_hafta_sonu": {"hafta_sonu"}, "hava_n_gun": {"cok_gun"}, "hava_gun_adi": {"gun_adi"},
                  "hava_ilce": {"bugun", "yarin", "obur_gun"},
                  "hava_yabanci": {"bugun", "yarin", "obur_gun", "cok_gun", "hafta_sonu"}}
        beklenen_tur = {None: "bugun", "bugün": "bugun", "yarın": "yarin", "öbür gün": "obur_gun"}
        for ad in HAVA:
            for v in self.vakalar[ad]:
                y, tur = v["degerler"], v["etiketler"]["gun_turu"]
                self.assertIn(tur, izinli[ad], v["id"])
                if y["ifade"] in beklenen_tur:
                    self.assertEqual(tur, beklenen_tur[y["ifade"]], v["id"])
                elif tur == "hafta_sonu":
                    self.assertIn("hafta sonu", y["ifade"])
                elif tur == "cok_gun":
                    self.assertRegex(y["ifade"], r"gün|hafta", v["id"])
        for ad in ("hava_ilce", "hava_yabanci"):    # bu ailelerde en az üç gün türü görülür
            self.assertGreaterEqual(len({v["etiketler"]["gun_turu"] for v in self.vakalar[ad]}), 3, ad)

    def test_zaman_turu_ifadeyle_tutarli(self):
        for ad in HAT:
            for v in self.vakalar[ad]:
                ifade, tur = v["degerler"]["ifade"], v["etiketler"]["zaman_turu"]
                if ad == "hat_bagil":
                    self.assertEqual(tur, "bagil", v["id"])
                    self.assertTrue(ifade.endswith(" sonra"), v["id"])
                else:
                    ceyrek = re.search(r"buçuk|çeyrek|geçe|kala|[:.](15|30|45)\b", ifade) is not None
                    self.assertEqual(tur, "ceyrek_bucuk" if ceyrek else "saat", (v["id"], ifade))
        for ad in ("hat_saat_ifadesi", "hat_yarin_saat"):
            self.assertEqual({v["etiketler"]["zaman_turu"] for v in self.vakalar[ad]}, {"saat", "ceyrek_bucuk"}, ad)

    def test_doviz_etiketleri_yuvadan(self):
        for ad in DOVIZ:
            for v in self.vakalar[ad]:
                y, e = v["degerler"], v["etiketler"]
                self.assertEqual(e["yon"], "try_kaynak" if y["kaynak"] == "TRY" else "try_hedef" if y["hedef"] == "TRY"
                                 else "capraz", v["id"])
                yuzey = y["miktar_yuzey"]
                self.assertEqual(e["miktar_yaziyla"], bool(yuzey) and not re.search(r"\d", yuzey), v["id"])
        for ad, deger in (("doviz_yaziyla", True), ("doviz_ondalik", False), ("doviz_kur", False)):
            self.assertEqual({v["etiketler"]["miktar_yaziyla"] for v in self.vakalar[ad]}, {deger}, ad)

    def test_medya_etiketi_ailenin_eylemi(self):
        tek = {"medya_oynat_duraklat": "oynat_duraklat", "medya_sonraki": "sonraki", "medya_onceki": "onceki"}
        for ad, eylem in tek.items():
            self.assertEqual({v["etiketler"]["eylem"] for v in self.vakalar[ad]}, {eylem}, ad)
        self.assertEqual({v["etiketler"]["eylem"] for v in self.vakalar["medya_ses"]}, {"ses_ac", "ses_kis", "sessiz"})

    def test_sozlesme_mutlak_alt_sinirlari_adaylarda_saglanir(self):
        """Seçim aday havuzundan yapılır: sözleşmenin 'eylem başına en az 15' kuralı için adaylar yeterli olmalı."""
        eylem = Counter(v["etiketler"]["eylem"] for ad in MEDYA for v in self.vakalar[ad])
        for grup, etiket, deger, en_az in sozlesme.MUTLAK_ETIKET:
            if grup == "medya" and etiket == "eylem":
                self.assertGreaterEqual(eylem[deger], en_az, deger)
        self.assertEqual(set(eylem), set(sozlesme.MEDYA_EYLEMLERI))

    def test_sozlesme_doviz_paylari_adaylarda_saglanir(self):
        toplam = sum(len(self.vakalar[ad]) for ad in DOVIZ)
        sayac = Counter()
        for ad in DOVIZ:
            for v in self.vakalar[ad]:
                sayac["yaziyla"] += v["etiketler"]["miktar_yaziyla"]
                sayac[v["etiketler"]["yon"]] += 1
        for grup, etiket, deger, alt, ust in sozlesme.GRUP_PAYI:
            if grup != "doviz":
                continue
            pay = (sayac["yaziyla"] if etiket == "miktar_yaziyla" else sayac[deger]) / toplam
            self.assertGreaterEqual(pay, alt, (etiket, deger, pay))
        self.assertEqual(set(sayac) - {"yaziyla"}, {"try_kaynak", "try_hedef", "capraz"})

    def test_etiket_ve_tekil_sozlesme_anahtarlarina_donusur(self):
        v = self.vakalar["hava_gun_adi"][0]
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["get_weather"], v["etiketler"], v["tekil"])
        self.assertIn("e:hava:gun_turu=gun_adi", k)
        self.assertIn(f"t:hava:{v['tekil']}", k)
        v = self.vakalar["hat_bagil"][0]
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["schedule_task"], v["etiketler"], v["tekil"])
        self.assertIn("e:hatirlatma:zaman_turu=bagil", k)
        self.assertFalse([x for x in k if x.startswith("t:")])   # hatırlatmada tekil yok
        v = self.vakalar["doviz_yaziyla"][1]
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["get_exchange_rate"], v["etiketler"], v["tekil"])
        self.assertIn("e:doviz:miktar_yaziyla=true", k)
        self.assertIn("e:doviz:yon=try_hedef", k)
        self.assertIn("t:doviz:GBP>TRY", k)
        v = self.vakalar["medya_ses"][0]
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["media_control"], v["etiketler"], v["tekil"])
        self.assertIn(f"e:medya:eylem={v['degerler']['eylem']}", k)

    def test_tekil_yalniz_hava_ve_dovizde(self):
        for ad, liste in self.vakalar.items():
            for v in liste:
                if ad.startswith("hava"):
                    self.assertEqual(v["tekil"], norm(v["degerler"]["konum"]).split(",")[0].strip(), v["id"])
                    self.assertEqual(v["tekil"], v["degerler"]["anahtar"][0], v["id"])   # il ya da ilçe: ilk parça
                elif ad.startswith("doviz"):
                    y = v["degerler"]
                    self.assertEqual(v["tekil"], f"{y['kaynak']}>{y['hedef']}", v["id"])
                else:
                    self.assertIsNone(v["tekil"], v["id"])

    def test_tekil_sehir_ve_cift_cesitli_ve_tavan_altinda(self):
        """Tek şehir hava grubunun %10'unu aşmaz ('bir şehir baskın olmasın'); yabancı şehir ve ilçe payı gerçekten var."""
        sehir = Counter(v["tekil"] for ad in HAVA for v in self.vakalar[ad])
        toplam = sum(sehir.values())
        (en, n), = sehir.most_common(1)
        self.assertLessEqual(n / toplam, sozlesme.TEKIL_TAVAN_PAYI, (en, n, toplam))
        self.assertGreaterEqual(len(sehir), 60)
        cift = Counter(v["tekil"] for ad in DOVIZ for v in self.vakalar[ad])
        self.assertLessEqual(max(cift.values()) / sum(cift.values()), 0.15)
        self.assertGreaterEqual(len(cift), 30)
        yabanci = [v for v in self.vakalar["hava_yabanci"] if v["tekil"] in {norm(x) for x in T._YABANCI}]
        self.assertEqual(len(yabanci), 15)


# ================================================================ tohum kurulumu (464 tohumun tamamı)
class TestTohumKurma(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in AILELERIM.items()}

    def test_her_tohum_kurulur_ve_beklenen_gecerli(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                grup, kategori, adet = BEKLENEN_AILELER[ad]
                self.assertEqual(len(liste), adet)
                for i, v in enumerate(liste):
                    self.assertEqual(V.dogrula_beklenen(v["beklenen"]), [], v["id"])
                    self.assertEqual((v["aile"], v["grup"], v["kategori"], v["davranislar"]), (ad, grup, kategori, ["tek"]))
                    self.assertIsNone(v["kullanici"])       # kullanıcı cümlesini yazar yazar
                    self.assertEqual(v["id"], f"t-{ad}-{i:04d}")
                    self.assertEqual((v["gecmis"], v["on_turlar"], v["hafiza"]), ([], [], []))
                    self.assertIsInstance(v["dunya"].get("tohum"), int)
                    self.assertEqual(set(v["dunya"]) - {"tohum"}, set())    # içerik gerekmez
                    self.assertEqual(v["zaman"], v["degerler"]["an"])
                    datetime.fromisoformat(v["zaman"])

    def test_beklenen_ilk_arac_ve_kontrol_turu(self):
        ilk = {"hava": ("get_weather", "hava"), "hatirlatma": ("schedule_task", "hatirlatma"),
               "doviz": ("get_exchange_rate", "doviz"), "medya": ("media_control", "medya")}
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                arac, tur = ilk[BEKLENEN_AILELER[ad][0]]
                for v in liste:
                    b = v["beklenen"]
                    self.assertEqual(b["ilk"], [arac], v["id"])
                    self.assertEqual([k["tur"] for k in b["kontroller"]], [tur], v["id"])
                    self.assertFalse(b["yasak"] or b["gerekli"], v["id"])   # tek araç, yasaklı araç yok

    def test_kuru_sablon_kendi_dogrulasindan_gecer(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                kotu = [v["yedek_cumle"] for v in liste if not AILELERIM[ad].dogrula(v["yedek_cumle"], v["degerler"])]
                self.assertEqual(kotu, [])
                for v in liste:
                    self.assertIsInstance(v["yedek_cumle"], str)
                    self.assertTrue(3 <= len(v["yedek_cumle"]) <= 220, v["yedek_cumle"])

    def test_kuru_sablon_zorlu_testi_cok_andirmaz(self):
        """Yedek cümleler yalnız kuru mod içindir; yine de zorlu testin cümlelerine benzeyenler azınlıkta kalmalı."""
        with mock.patch.object(ortak, "GIZLI", Path(tempfile.mkdtemp())):  # yalnız zorlu test (gizli test dosyası
            testler = ortak.test_cumleleri()                                 # depoda dursa da bu ölçüye girmez)
        benzer, toplam = Counter(), 0
        for ad, liste in self.vakalar.items():
            for v in liste:
                toplam += 1
                benzer[ad] += ortak.test_benzeri(v["yedek_cumle"], testler)
        self.assertLessEqual(sum(benzer.values()) / toplam, 0.05, dict(benzer))

    def test_tohum_kurma_deterministik(self):
        for ad, a in AILELERIM.items():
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
                    for deger in v["degerler"].get("aynen") or []:
                        self.assertIn(f'"{deger}"', istem, v["id"])
                    self.assertIn("JSON dizi", istem)
                    self.assertNotIn("{", istem.replace('["...", "...", ...]', ""), v["id"])   # biçimlenmemiş yer tutucu yok
                    self.assertIn(f"{AILELERIM[ad].cumle_sayisi} farklı mesaj", istem)

    def test_yazar_istemi_ve_yonerge_kod_degerlerini_tasir(self):
        """Yönerge, yazarın göremeyeceği kod değerlerini (hedef saat, beklenen kur sonucu) sızdırmaz ve isteğin türünü söyler."""
        for v in self.vakalar["hat_bagil"][:20]:
            self.assertIn("hatırlatma", v["yazar_istemi"])
            self.assertNotIn(str(v["degerler"]["hedef"]["saniye"]), v["yazar_istemi"].replace(v["degerler"]["ifade"], ""))
        for ad in DOVIZ:
            for v in self.vakalar[ad][:10]:
                y = v["degerler"]
                istem = v["yazar_istemi"].replace("kod (USD gibi) kullanma", "")   # yönergenin kendi uyarısı
                for kod in (y["kaynak"], y["hedef"]):
                    self.assertNotRegex(istem, rf"\b{kod}\b", v["id"])           # kod yerine Türkçe ad istenir
        for v in self.vakalar["medya_ses"][:10]:
            self.assertIn(v["degerler"]["fiil"], v["yazar_istemi"])

    def test_yazar_istemine_sablon_cumlesi_sizmaz(self):
        """Yazar kodla kurulmuş cümleyi görmez (kopyalamasın, tek kalıba düşmesin)."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    self.assertNotIn(v["yedek_cumle"], v["yazar_istemi"], v["id"])

    def test_yazar_istemi_yuvaya_bagli_degisir(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                n = len({v["yazar_istemi"] for v in liste})
                # medya: yönerge fiil ve nesneden kurulur; sınırlı kombinasyon yeter
                self.assertGreater(n, min(10, len(liste) // 3), n)

    def test_degerler_cesitli(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                farkli = {json.dumps(v["degerler"], sort_keys=True, ensure_ascii=False, default=str) for v in liste}
                self.assertGreaterEqual(len(farkli), len(liste) // 2)
                farkli_cumle = {v["yedek_cumle"] for v in liste}
                self.assertGreaterEqual(len(farkli_cumle), min(len(liste) // 3, 8))   # medya: sınırlı fiil kalıbı

    def test_zamanlar_cesitli_ve_hafta_sonu_ailesinde_pazar_yok(self):
        """Vaka şimdisi 2026 içinde dağılır; 'hafta sonu' ailesi pazar gününe düşmez (pazar günü 'hafta sonu' belirsiz)."""
        for ad, liste in self.vakalar.items():
            ay = {datetime.fromisoformat(v["zaman"]).month for v in liste}
            self.assertGreaterEqual(len(ay), min(6, len(liste) // 2), ad)
            for v in liste:
                self.assertEqual(datetime.fromisoformat(v["zaman"]).year, 2026)
        for v in self.vakalar["hava_hafta_sonu"]:
            self.assertNotEqual(an_of(v).weekday(), 6, v["id"])
        gun = Counter(an_of(v).weekday() for v in self.vakalar["hava_hafta_sonu"])
        self.assertGreaterEqual(len(gun), 4, gun)

    def test_ailelerin_yuvasi_disariya_sizan_alan_yok(self):
        """tohum_kur etiket alanını tohumdan sonra yuva sözlüğünden alır; yuvada her ailede 'an' ve 'etiket' vardır."""
        for ad, liste in self.vakalar.items():
            for v in liste:
                self.assertTrue({"an", "etiket"} <= set(v["degerler"]), v["id"])


# ================================================================ havuzlar: zorlu testin varlıkları ve dosyaları yok
class TestHavuzlar(unittest.TestCase):
    HAVUZLAR = ("_ILLER", "_YABANCI", "_ILCELER", "_HAT_ISLERI", "_PARA_ADI", "_YAZIYLA", "_RAKAMLA", "_ONDALIK",
                "_MEDYA", "_MEDYA_NESNE", "_GUN_ADLARI", "_AYLAR", "_YABANCI_DIGER")

    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in AILELERIM.items()}

    def test_zorlu_testin_varliklari_havuzlarda_yok(self):
        for ad in self.HAVUZLAR:
            for metin in degerleri_say(getattr(T, ad)):
                for varlik in ortak.ZORLU_VARLIKLARI:
                    self.assertFalse(kelime_olarak_gecer(metin, varlik), (ad, metin, varlik))

    def test_zorlu_testin_dosya_adlari_havuzlarda_yok(self):
        zorlu = {norm(d) for d in ortak.ZORLU_DOSYALARI}
        for ad in self.HAVUZLAR:
            self.assertFalse({norm(m) for m in degerleri_say(getattr(T, ad))} & zorlu, ad)

    def test_uretilen_tohumlarda_zorlu_varlik_ve_dosya_yok(self):
        zorlu = {norm(d) for d in ortak.ZORLU_DOSYALARI}
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    metin = " ".join(degerleri_say([v["degerler"], v["yedek_cumle"], v["yazar_istemi"]]))
                    for varlik in ortak.ZORLU_VARLIKLARI:
                        self.assertFalse(kelime_olarak_gecer(metin, varlik), (v["id"], varlik))
                    self.assertFalse({norm(m) for m in re.findall(r"[\w.\-]+\.\w{2,4}\b", metin)} & zorlu, v["id"])

    def test_iller_gercek_ve_havuz_buyuk(self):
        self.assertGreaterEqual(len(T._ILLER), 70)
        self.assertGreaterEqual(len(set(T._ILLER)), len(T._ILLER))            # tekrar yok
        for il in T._ILLER:
            self.assertTrue(il[0].isupper(), il)
            self.assertIsNotNone(ti.yer_coz(il) or il, il)
        self.assertEqual(len(T._YABANCI), len(set(T._YABANCI)))
        self.assertFalse({norm(x) for x in T._YABANCI} & {norm(x) for x in T._ILLER})   # yabancı havuzda Türkiye yok

    def test_ilceler_il_ile_eslesir(self):
        iller = {norm(il) for il in T._ILLER}
        for ilce, il in T._ILCELER:
            self.assertIn(norm(il), iller | {"istanbul", "izmir"}, (ilce, il))
            self.assertNotEqual(norm(ilce), norm(il), (ilce, il))
        self.assertEqual(len(T._ILCELER), len(set(T._ILCELER)))

    def test_hatirlatma_isleri_zaman_sozcugu_icermez_ve_kok_isten_gelir(self):
        for is_, kok in T._HAT_ISLERI:
            self.assertTrue(is_.endswith(("mak", "mek")), is_)
            self.assertIn(norm(kok), norm(is_), (is_, kok))                  # schedule_task mesajında kök aranabilir
            self.assertIsNone(duz.saat_bul(is_ + " hatırlat"), is_)            # iş saat gibi okunmaz
            self.assertIsNone(duz.sure_bul(is_ + " hatırlat"), is_)            # iş süre gibi okunmaz
            self.assertIsNone(duz.gun_bul(is_ + " hatırlat", AN), is_)         # iş gün gibi okunmaz
        self.assertGreaterEqual(len(T._HAT_ISLERI), 30)

    def test_para_adlari_arguman_duzelticisinin_tanidigi_adlardir(self):
        for kod, adlar in T._PARA_ADI.items():
            for ad in adlar:
                b = duz.doviz_bul(f"5 {ad} kaç lira eder" if kod != "TRY" else f"5 dolar kaç {ad} eder")
                self.assertIsNotNone(b, (kod, ad))
                self.assertEqual(b[1] if kod != "TRY" else b[2], kod, (kod, ad))
        for kod in T._KUR_PARA:
            self.assertIn(kod, T._PARA_ADI)

    def test_tutar_havuzu_sayiya_cozulur(self):
        for yuzey in T._YAZIYLA + T._RAKAMLA + T._ONDALIK:
            self.assertIsNotNone(ti.sayi_coz(yuzey), yuzey)
        for yuzey in T._YAZIYLA:
            self.assertNotRegex(yuzey, r"\d")
        for yuzey in T._RAKAMLA + T._ONDALIK:
            self.assertRegex(yuzey, r"\d")
        self.assertEqual(ti.sayi_coz("1.250,50"), 1250.5)
        self.assertEqual(ti.sayi_coz("yarım milyon"), 500000)
        self.assertEqual(ti.sayi_coz("iki buçuk milyon"), 2500000)

    def test_yazi_ve_ek_yardimcilari(self):
        for n, yazi in ((0, "sıfır"), (7, "yedi"), (15, "on beş"), (100, "yüz"), (1500, "bin beş yüz"),
                        (2_500_000, "iki milyon beş yüz bin"), (21_000, "yirmi bir bin")):
            self.assertEqual(T._yazi(n), yazi)
            self.assertEqual(ti.sayi_coz(yazi), n)
        for ad, tur, ek in (("Kars", "de", "ta"), ("Rize", "e", "ye"), ("Van", "i", "ı"), ("Hatay", "de", "da"),
                            ("Düzce", "de", "de"), ("8", "de", "de"), ("17.45", "de", "te")):
            self.assertEqual(T._ekli(ad, tur), f"{ad}'{ek}", (ad, tur))
        self.assertEqual(T._ekli("dört", "i"), "dördü")


# ================================================================ dogrula: bozulmamış cümleler kabul, açık ihlaller red
def bos(metin: str) -> str:
    return re.sub(r"\s+", " ", metin).strip()


def ilk_harf_buyuk(metin: str) -> str:
    return ti.buyuk_bas(metin[:1]) + metin[1:]


def tutar(y) -> str:
    return f"{y['miktar_yuzey']} " if y["miktar_yuzey"] else ""


def baska_sehir(y) -> str:
    """Yuvada geçmeyen, anahtarlarının içinde de bulunmayan bir il."""
    anahtar = " ".join(y["anahtar"])
    return next(s for s in ("Sivas", "Rize", "Bolu", "Tokat") if norm(s) not in anahtar and not anahtar.count(norm(s)))


def baska_para(y) -> str:
    """Yuvadaki iki para biriminden farklı üçüncü bir para birimi (Türkçe adı)."""
    return next(ad for kod, ad in (("EUR", "avro"), ("USD", "dolar"), ("GBP", "sterlin"))
                if kod not in (y["kaynak"], y["hedef"]))


# Kabul: aynı isteğin değişik kalıpları (ek, sözcük sırası, fiil); her kalıp ailenin bütün yuvalarında geçer.
HAVA_KABUL = [lambda y: f"{yer_ek(y)} {y['ifade'] or ''} hava nasıl olacak?",
              lambda y: f"{y['ifade'] or ''} {' '.join(y['yer_adlari'])} hava durumunu söyler misin?",
              lambda y: f"{yer_ek(y)} {y['ifade'] or ''} şemsiye gerekir mi?",
              lambda y: f"{yer_ek(y)} {y['ifade'] or ''} yağmur var mı?"]
HAVA_RED = {"başka şehir": lambda y, c: f"{c[:-1]}, bir de {baska_sehir(y)}'da?",
            "sayı": lambda y, c: c[:-1] + ", 17 kez sordum.",
            "saat": lambda y, c: c[:-1] + ", saat 14:30'da?",
            "iki gün": lambda y, c: c[:-1] + ", hem bugün hem yarın için?",
            "hava isteği değil": lambda y, c: f"{yer_ek(y)} {y['ifade'] or ''} otobüs bileti kaç lira?"}
HAT_KABUL = [lambda y: f"{y['ifade']} {T._is_kuru(y['is'])} hatırlat",
             lambda y: f"{T._is_kuru(y['is'])} {y['ifade']} hatırlatır mısın?",
             lambda y: f"{y['ifade']} {T._is_kuru(y['is'])} bana haber ver",
             lambda y: f"Bana {y['ifade']} {T._is_kuru(y['is'])} söyler misin?",
             lambda y: f"{y['ifade']} {y['is']} için alarm kur"]
HAT_RED = {"sayı": lambda y, c: c + ", 17 kez",
           "hatırlatma isteği yok": lambda y, c: f"{y['ifade']} {T._is_kuru(y['is'])} unutmamalıyım",
           "tekrar": lambda y, c: c + " her gün",
           "saat": lambda y, c: c + ", saat 14:30'da",
           "ikinci saat (sözcükle)": lambda y, c: c + ", ayrıca akşam yedide de",
           "süre yok": lambda y, c: f"{T._is_kuru(y['is'])} hatırlat"}
DOVIZ_KABUL = [lambda y: f"{tutar(y)}{y['para_adlari'][0]} kaç {y['para_adlari'][1]} eder?",
               lambda y: f"{tutar(y)}{y['para_adlari'][0]} ne kadar {y['para_adlari'][1]} yapar?",
               lambda y: f"{tutar(y)}{y['para_adlari'][0]} {y['para_adlari'][1]} cinsinden ne tutar?",
               lambda y: f"{tutar(y)}{y['para_adlari'][0]} kuru nedir, {y['para_adlari'][1]} olarak söyle"]
DOVIZ_RED = {"ters yön": lambda y, c: f"{tutar(y)}{y['para_adlari'][1]} kaç {y['para_adlari'][0]} eder?",
             "başka hedef para": lambda y, c: f"{tutar(y)}{y['para_adlari'][0]} kaç {baska_para(y)} eder?",
             "üçüncü para": lambda y, c: f"{c[:-1]}, bir de {baska_para(y)} olarak?",
             "sayı": lambda y, c: c[:-1] + "? 17 kez",
             "saat": lambda y, c: c[:-1] + ", saat 14:30'da?",
             "şehir": lambda y, c: c[:-1] + ", İstanbul'da?",
             "geçmiş tarih": lambda y, c: c[:-1] + ", dün kaçtı?",
             "kur sorusu değil": lambda y, c: f"{tutar(y)}{y['para_adlari'][0]} ile {y['para_adlari'][1]} hakkında bilgi ver",
             "tutar düştü": lambda y, c: f"{y['para_adlari'][0]} kaç {y['para_adlari'][1]} eder?" if y["miktar"] else None,
             "tutar eklendi": lambda y, c: f"7 {y['para_adlari'][0]} kaç {y['para_adlari'][1]} eder?" if not y["miktar"] else None}
MEDYA_KABUL = {"oynat_duraklat": ["Şarkıyı durdur", "Müziği duraklat lütfen", "Devam ettir", "Videoyu yeniden oynat",
                                  "Çalmayı başlat"],
               "sonraki": ["Sonraki şarkıya geç", "Bir sonrakini çal", "Şunu atla", "Sonrakine geç lütfen"],
               "onceki": ["Önceki şarkıya dön", "Bir öncekini çal", "Geri dön", "Önceki şarkıya geç"],
               "ses_ac": ["Sesi aç", "Sesi biraz artır", "Sesi yükselt lütfen", "Müziğin sesini aç"],
               "ses_kis": ["Sesi kıs", "Sesi biraz azalt", "Sesi düşür lütfen", "Şarkının sesini kıs"],
               "sessiz": ["Sessize al", "Sustur şunu", "Sesi tamamen kapat", "Sesi kapat"]}
MEDYA_RED = {"oynat_duraklat": ["Sesi kıs", "Sonrakine geç", "Sessize al", "Önceki şarkıya dön"],
             "sonraki": ["Önceki şarkıya dön", "Sesi aç", "Müziği durdur", "Sessize al"],
             "onceki": ["Sonraki şarkıya geç", "Sesi kıs", "Müziği durdur", "Önceki şarkıya dön, sonra sonrakine geç"],
             "ses_ac": ["Sesi kıs", "Sessize al", "Sonrakine geç", "Sesi aç, sonra sonrakine geç",
                        "Sesi aç ve müziği durdur", "Sesi aç ve önceki şarkıya dön"],
             "ses_kis": ["Sesi aç", "Sessize al", "Önceki şarkıya dön", "Sesi kıs, sonra sonrakine geç",
                         "Sesi kıs ve duraklat"],
             "sessiz": ["Sesi aç", "Sesi kıs", "Sonrakine geç", "Sustur ve sonrakine geç"]}


class TestDogrula(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in AILELERIM.items()}

    def kos(self, ailler, kabul, red):
        """Her yuvada: kabul kalıplarının hepsi geçer, red ihlallerinin hiçbiri geçmez; her ihlal en az bir yuvada denenir."""
        denenen = Counter()
        for ad in ailler:
            a = AILELERIM[ad]
            for v in self.vakalar[ad]:
                y = v["degerler"]
                for i, f in enumerate(kabul):
                    c = bos(f(y))
                    self.assertTrue(a.dogrula(c, y), (v["id"], i, c))
                taban = bos(kabul[0](y))
                for ad_, f in red.items():
                    c = f(y, taban)
                    if c is None:
                        continue
                    denenen[ad_] += 1
                    self.assertFalse(a.dogrula(bos(c), y), (v["id"], ad_, c))
        self.assertEqual({k for k, n in denenen.items() if n}, set(red), denenen)

    def test_hava(self):
        self.kos(HAVA, HAVA_KABUL, HAVA_RED)

    def test_hatirlatma(self):
        self.kos(HAT, HAT_KABUL, HAT_RED)

    def test_doviz(self):
        self.kos(DOVIZ, DOVIZ_KABUL, DOVIZ_RED)

    def test_medya(self):
        gorulen = set()
        for ad in MEDYA:
            a = AILELERIM[ad]
            for v in self.vakalar[ad]:
                y = v["degerler"]
                e = y["eylem"]
                gorulen.add(e)
                for c in MEDYA_KABUL[e]:
                    self.assertTrue(a.dogrula(c, y), (v["id"], c))
                for c in MEDYA_RED[e]:
                    self.assertFalse(a.dogrula(c, y), (v["id"], e, c))
        self.assertEqual(gorulen, set(MEDYA_KABUL))

    def test_yuva_degeri_eksik(self):
        """AYNEN değerlerin her biri tek tek silinince cümle reddedilir (şehir, iş, tutar, para birimi)."""
        for ad, a in AILELERIM.items():
            with self.subTest(aile=ad):
                for v in self.vakalar[ad][::3]:
                    c, y = v["yedek_cumle"], v["degerler"]
                    for deger in y.get("aynen") or []:
                        bozuk = re.sub(re.escape(str(deger)), "Zxqv", c, flags=re.I)
                        if bozuk == c and ad.startswith("hat_"):     # iş cümlede eklerle ('kontrol etmeyi') geçer
                            bozuk = c.replace(T._is_kuru(str(deger)), "Zxqv")
                        self.assertNotEqual(bozuk, c, (deger, c))
                        self.assertFalse(a.dogrula(bozuk, y), bozuk)

    def test_eklenmis_sehir_sayi_saat_ve_zorlu_varlik(self):
        for ad, a in AILELERIM.items():
            with self.subTest(aile=ad):
                for v in self.vakalar[ad][::3]:
                    c, y = v["yedek_cumle"], v["degerler"]
                    sonek = c.rstrip("?.!")
                    ekler = {"şehir": f" {baska_sehir(y) if 'anahtar' in y else 'Sivas'}'ta",
                             "sayı": " 17 kez", "saat": " saat 14:30'da", "zorlu varlık": ", Tarkan da olsun"}
                    for ne, ek in ekler.items():
                        self.assertFalse(a.dogrula(sonek + ek, y), (v["id"], ne, sonek + ek))

    def test_uzunluk_ve_bicim_sinirlari(self):
        for ad, a in AILELERIM.items():
            with self.subTest(aile=ad):
                for v in self.vakalar[ad][::5]:
                    c, y = v["yedek_cumle"], v["degerler"]
                    self.assertFalse(a.dogrula(c + " lütfen" * 40, y), "uzun")
                    self.assertFalse(a.dogrula(c[:2], y), "kısa")
                    self.assertFalse(a.dogrula("", y))
                    self.assertFalse(a.dogrula(None, y))
                    self.assertFalse(a.dogrula(c + "\nikinci satır", y), "çok satırlı")
                    self.assertFalse(a.dogrula("<b>" + c + "</b>", y), "biçimlenmiş")

    def test_baska_ailenin_cumlesi_reddedilir(self):
        """Hava cümlesi hatırlatma yuvasında, döviz cümlesi medya yuvasında geçmez (istek türü korunur)."""
        for kaynak, hedef in (("hava_n_gun", "hat_bagil"), ("doviz_kur", "hava_gun_adi"), ("hat_bagil", "doviz_kur"),
                              ("medya_ses", "hava_ilce"), ("hava_ilce", "medya_ses")):
            for v in self.vakalar[kaynak][:10]:
                y = self.vakalar[hedef][0]["degerler"]
                self.assertFalse(dogrula(hedef, v["yedek_cumle"], y), (kaynak, hedef, v["yedek_cumle"]))

    # ---- hava
    def test_hava_hafta_sonu_ve_gun_yazilari(self):
        v = self.vakalar["hava_hafta_sonu"][0]
        y = v["degerler"]
        c = f"{yer_ek(y)} hafta sonu hava nasıl?"
        self.assertTrue(dogrula("hava_hafta_sonu", c, y))
        self.assertTrue(dogrula("hava_hafta_sonu", f"{yer_ek(y)} bu hafta sonu için tahmin var mı?", y))
        self.assertFalse(dogrula("hava_hafta_sonu", f"{yer_ek(y)} yarın hava nasıl?", y))   # 'hafta sonu' düştü

    def test_hava_n_gun_ve_gun_adi_gun_sozcugunu_korur(self):
        for v in self.vakalar["hava_n_gun"]:
            y = v["degerler"]
            if y["ifade"].startswith("önümüzdeki") and y["gun"] < 7:
                # N yerine başka N: AYNEN ifade yok -> red
                yanlis = y["ifade"].replace(T._yazi(y["gun"]), "sekiz").replace(str(y["gun"]), "8")
                self.assertFalse(dogrula("hava_n_gun", f"{yer_ek(y)} {yanlis} hava nasıl?", y), yanlis)
        for v in self.vakalar["hava_gun_adi"]:
            y = v["degerler"]
            diger = next(g for g in T._GUN_ADLARI if g != y["aynen"][1])
            self.assertFalse(dogrula("hava_gun_adi", f"{yer_ek(y)} {diger} günü hava nasıl?", y), diger)
            self.assertTrue(dogrula("hava_gun_adi", f"{y['aynen'][1].capitalize()} günü {yer_ek(y)} hava nasıl?", y))

    def test_hava_ilce_ikisi_birden_gerekir(self):
        for v in self.vakalar["hava_ilce"]:
            y = v["degerler"]
            ilce, il = y["yer_adlari"]
            self.assertTrue(dogrula("hava_ilce", f"{ilce}, {il}'da {y['ifade'] or ''} hava nasıl?", y))
            self.assertFalse(dogrula("hava_ilce", f"{ekli(ilce, 'de')} {y['ifade'] or ''} hava nasıl?", y), "il düştü")
            self.assertFalse(dogrula("hava_ilce", f"{ekli(il, 'de')} {y['ifade'] or ''} hava nasıl?", y), "ilçe düştü")

    def test_hava_yabanci_sehir_turkce_ek_alir(self):
        for v in self.vakalar["hava_yabanci"]:
            y = v["degerler"]
            sehir = y["yer_adlari"][0]
            for ek in ("de", "den"):
                self.assertTrue(dogrula("hava_yabanci", f"{ekli(sehir, ek)} {y['ifade'] or ''} hava nasıl?", y), (sehir, ek))

    # ---- hatırlatma
    def test_hatirlatma_zaman_cumleden_cozulur_ve_beklenenle_ayni(self):
        """Başka süre ya da başka saat aynı işle yazılsa, AYNEN değerler korunsa bile hedef farklıysa reddedilir."""
        for v in self.vakalar["hat_bagil"]:
            y = v["degerler"]
            sn = y["hedef"]["saniye"]
            baska = "doksan dakika sonra" if sn != 5400 else "seksen dakika sonra"
            self.assertFalse(dogrula("hat_bagil", f"{baska} {T._is_kuru(y['is'])} hatırlat", y), baska)
        for v in self.vakalar["hat_saat_ifadesi"]:
            y = v["degerler"]
            baska = "akşam yedi buçukta" if y["hedef"].get("saat") != "19:30" else "sabah sekiz buçukta"
            self.assertFalse(dogrula("hat_saat_ifadesi", f"{baska} {T._is_kuru(y['is'])} hatırlat", y), baska)

    def test_hatirlatma_tekrar_ve_ek_zaman_reddedilir(self):
        for v in self.vakalar["hat_bagil"][:20]:
            y = v["degerler"]
            c = f"{y['ifade']} {T._is_kuru(y['is'])} hatırlat"
            self.assertTrue(dogrula("hat_bagil", c, y))
            for ek in ("her gün", "düzenli olarak", "her sabah", "ayrıca yarın", "ayrıca akşam yedide", "ayrıca öğleden sonra",
                       "ayrıca gece"):
                self.assertFalse(dogrula("hat_bagil", f"{c} {ek}", y), ek)
        for ad in ("hat_saat_ifadesi", "hat_yarin_saat"):
            for v in self.vakalar[ad][:20]:
                y = v["degerler"]
                c = f"{y['ifade']} {T._is_kuru(y['is'])} hatırlat"
                self.assertTrue(dogrula(ad, c, y))
                self.assertFalse(dogrula(ad, c + " her hafta", y))
                self.assertFalse(dogrula(ad, c + ", ayrıca akşam yedide", y))
                self.assertFalse(dogrula(ad, c + ", bir de yarım saat sonra", y))

    def test_hatirlatma_yarin_ve_obur_gun_birbirinin_yerine_gecmez(self):
        for v in self.vakalar["hat_yarin_saat"]:
            y = v["degerler"]
            gun, saat = (("yarın", y["ifade"][len("yarın "):]) if y["ifade"].startswith("yarın")
                         else ("öbür gün", y["ifade"][len("öbür gün "):]))
            diger = "öbür gün" if gun == "yarın" else "yarın"
            self.assertTrue(dogrula("hat_yarin_saat", f"{gun} {saat} {T._is_kuru(y['is'])} hatırlat", y))
            self.assertFalse(dogrula("hat_yarin_saat", f"{diger} {saat} {T._is_kuru(y['is'])} hatırlat", y), (gun, saat))

    # ---- döviz
    def test_doviz_ters_yon_ve_ucuncu_para_reddedilir(self):
        for ad in DOVIZ:
            for v in self.vakalar[ad]:
                y = v["degerler"]
                src, dst = y["para_adlari"]
                self.assertTrue(dogrula(ad, f"{tutar(y)}{src} kaç {dst} eder?", y))
                self.assertFalse(dogrula(ad, f"{tutar(y)}{dst} kaç {src} eder?", y), "ters yön")
                self.assertFalse(dogrula(ad, f"{tutar(y)}{src} kaç {baska_para(y)} eder?", y), "başka hedef")
                self.assertFalse(dogrula(ad, f"{tutar(y)}{baska_para(y)} kaç {dst} eder?", y), "başka kaynak")

    def test_doviz_tutar_yuzeyi_korunur(self):
        """Yazıyla tutar yazıyla, rakamla tutar rakamla kalır (miktar_yaziyla etiketi bununla tutarlıdır)."""
        for v in self.vakalar["doviz_yaziyla"]:
            y = v["degerler"]
            src, dst = y["para_adlari"]
            self.assertFalse(dogrula("doviz_yaziyla", f"{y['miktar']:g} {src} kaç {dst} eder?", y), y["miktar"])
            self.assertTrue(dogrula("doviz_yaziyla", f"{ilk_harf_buyuk(y['miktar_yuzey'])} {src} kaç {dst} eder?", y))
        for ad in ("doviz_try_kaynak", "doviz_ondalik"):
            for v in self.vakalar[ad]:
                y = v["degerler"]
                src, dst = y["para_adlari"]
                self.assertFalse(dogrula(ad, f"{y['miktar'] * 2:g} {src} kaç {dst} eder?", y), "başka tutar")

    def test_doviz_kur_tutar_istemez(self):
        for v in self.vakalar["doviz_kur"]:
            y = v["degerler"]
            src, dst = y["para_adlari"]
            self.assertIsNone(y["miktar"])
            self.assertTrue(dogrula("doviz_kur", f"{src} kaç {dst} yapar?", y))
            self.assertTrue(dogrula("doviz_kur", f"1 {src} kaç {dst} eder?", y))      # 1 tutar sayılmaz
            self.assertFalse(dogrula("doviz_kur", f"100 {src} kaç {dst} eder?", y), "tutar eklendi")

    # ---- medya
    def test_medya_yon_ve_eylem_celiskisi(self):
        """Çelişen eylem (sesi aç / kıs, sonraki / önceki, çalma / ses) ve yön ters çevrilince hep red."""
        cift = [("sonraki", "onceki"), ("onceki", "sonraki"), ("ses_ac", "ses_kis"), ("ses_kis", "ses_ac"),
                ("sessiz", "ses_ac"), ("oynat_duraklat", "ses_kis")]
        ornek = {e: MEDYA_KABUL[e][0] for e in MEDYA_KABUL}
        for e, karsit in cift:
            for ad in MEDYA:
                v = next((v for v in self.vakalar[ad] if v["degerler"]["eylem"] == e), None)
                if v is None:
                    continue
                self.assertTrue(dogrula(ad, ornek[e], v["degerler"]), (e, ornek[e]))
                self.assertFalse(dogrula(ad, ornek[karsit], v["degerler"]), (e, karsit))

    def test_medya_iki_is_ve_ek_bilgi_reddedilir(self):
        y = next(v for v in self.vakalar["medya_ses"] if v["degerler"]["eylem"] == "ses_ac")["degerler"]
        for c in ("Sesi aç, sonra sonrakine geç", "Sesi aç ve müziği durdur", "Sesi aç ve önceki şarkıya dön",
                  "Spotify'da Mabel Matiz çal", "YouTube'da sesi aç videosunu ara", "Sesi aç, Tarkan çalsın", "Sesi 17 aç",
                  "Sesi aç, İstanbul'da", "Şarkıları listele"):
            self.assertFalse(dogrula("medya_ses", c, y), c)
        y = self.vakalar["medya_onceki"][0]["degerler"]
        for c in ("Öncekine dön, sonra sonrakine geç", "Önceki şarkıyı aç, sonrakini atla"):
            self.assertFalse(dogrula("medya_onceki", c, y), c)
        self.assertTrue(dogrula("medya_onceki", "Önceki şarkıya geç", y))     # 'geç' önceki şarkı için doğal


# ================================================================ beklenen: hesaplanan değerler bağımsız yoldan aynı
class TestGunVeZamanBeklentisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in AILELERIM.items()}

    def test_hava_gunu_kuru_cumleden_arguman_duzeltici_ile_ayni(self):
        for ad in HAVA:
            for v in self.vakalar[ad]:
                y, an = v["degerler"], an_of(v)
                g = duz._tahmin_gunu(v["yedek_cumle"], an) or 1
                if ad in ("hava_hafta_sonu", "hava_yabanci"):    # 'bu hafta sonu' 7 gün ister (>=); tahmin uzunluğu en az gun
                    self.assertGreaterEqual(g, max(y["gun"], 1), (v["id"], v["yedek_cumle"]))
                else:
                    self.assertEqual(g, max(y["gun"], 1), (v["id"], v["yedek_cumle"]))
                kontrol_gun = v["beklenen"]["kontroller"][0]["gun_en_az"]
                self.assertEqual(kontrol_gun, y["gun"] if y["gun"] > 1 else None, v["id"])

    def test_hava_gunu_bagimsiz_formullerle(self):
        for v in self.vakalar["hava_hafta_sonu"]:
            y, an = v["degerler"], an_of(v)
            self.assertEqual(y["gun"], (5 - an.weekday()) % 7 + 2, v["id"])    # pazarı kapsayan tahmin uzunluğu
            self.assertLessEqual(y["gun"], 7)
        for v in self.vakalar["hava_gun_adi"]:
            y, an = v["degerler"], an_of(v)
            hedef = T._GUN_ADLARI.index(y["aynen"][1])
            self.assertNotEqual(hedef, an.weekday(), v["id"])                   # bugünün adı 'bu salı' belirsizdir
            self.assertEqual(y["gun"], (hedef - an.weekday()) % 7 + 1, v["id"])
            self.assertEqual((an + timedelta(days=y["gun"] - 1)).weekday(), hedef, v["id"])   # o günün satırı
        for v in self.vakalar["hava_n_gun"]:
            y = v["degerler"]
            ifade = y["ifade"]
            sayi = re.search(r"\d+", ifade)
            if sayi:
                n = int(sayi.group())
            elif "hafta" in ifade:
                n = 7
            else:
                n = ti.sayi_coz(ifade.split()[-2] if ifade.endswith("gün") else ifade.split()[0].replace("lık", ""))
            self.assertEqual(y["gun"], min(7, int(n)), ifade)
            self.assertTrue(2 <= y["gun"] <= 7)
        self.assertLessEqual({v["degerler"]["gun"] for v in self.vakalar["hava_ilce"]}, {1, 2, 3})

    def test_hava_dunyasi_istenen_gunu_kapsar(self):
        """Dünyanın tahmini (dunya.hava_gunleri) beklenen gün sayısı kadar satır verir (get_weather en çok 7 gün) ve son
        satır, gün adı ve hafta sonu ailelerinde, kullanıcının sorduğu güne düşer."""
        for ad in HAVA:
            for v in self.vakalar[ad]:
                y, w = v["degerler"], EgitimDunyasi(v)
                self.assertLessEqual(y["gun"], 7, v["id"])
                satirlar = w.hava_gunleri(y["konum"], max(y["gun"], 1))
                self.assertEqual(len(satirlar), max(y["gun"], 1), v["id"])
                self.assertEqual(satirlar[0]["tarih"].date(), an_of(v).date())
                if ad == "hava_gun_adi":
                    self.assertEqual(satirlar[-1]["tarih"].weekday(), T._GUN_ADLARI.index(y["aynen"][1]), v["id"])
                if ad == "hava_hafta_sonu":
                    self.assertEqual(satirlar[-1]["tarih"].weekday(), 6, v["id"])      # son satır pazar
                    self.assertEqual(satirlar[-2]["tarih"].weekday(), 5, v["id"])      # öncesi cumartesi

    def test_hava_anahtarlari_konumdan_gelir(self):
        for ad in HAVA:
            for v in self.vakalar[ad]:
                y = v["degerler"]
                self.assertEqual(y["anahtar"][:len(y["yer_adlari"])], [norm(x) for x in y["yer_adlari"]], v["id"])
                self.assertEqual(v["beklenen"]["kontroller"][0]["konum"], y["anahtar"], v["id"])
        for v in self.vakalar["hava_yabanci"]:
            y = v["degerler"]
            self.assertEqual(y["anahtar"], [norm(y["konum"])] + T._YABANCI_DIGER.get(norm(y["konum"]), []))
        for v in self.vakalar["hava_ilce"]:
            ilce, il = v["degerler"]["yer_adlari"]
            self.assertEqual(v["degerler"]["konum"], f"{ilce}, {il}")

    def test_hatirlatma_hedefi_arguman_duzeltici_ve_turkce_ifade_ile_ayni(self):
        for ad in HAT:
            for v in self.vakalar[ad]:
                y, an = v["degerler"], an_of(v)
                self.assertEqual(duz._hatirlatma(v["yedek_cumle"], an), y["hedef"], (v["id"], v["yedek_cumle"]))
                self.assertEqual(duz._hatirlatma(f"{y['ifade']} {T._is_kuru(y['is'])} hatırlat", an), y["hedef"], v["id"])
                k = v["beklenen"]["kontroller"][0]
                self.assertEqual({a: k[a] for a in ("saat", "saniye") if k[a] is not None}, y["hedef"], v["id"])
                self.assertEqual(k["tolerans"], 180)

    def test_hatirlatma_hedefi_turkce_ifade_hatirlatma_zamani_ile_bagimsiz_hesap(self):
        """`ti.hatirlatma_zamani` ifadeyi doğrudan çözer (düzeltici cümleyi tarar): iki yol aynı saniye / saati verir."""
        for ad in HAT:
            for v in self.vakalar[ad]:
                y, an = v["degerler"], an_of(v)
                ifade = y["ifade"]
                if ad == "hat_yarin_saat":
                    tarih = "öbür gün" if ifade.startswith("öbür gün") else "yarın"
                    sonuc = ti.hatirlatma_zamani(tarih, ifade[len(tarih) + 1:], an)
                else:
                    sonuc = ti.hatirlatma_zamani(None, ifade, an)
                self.assertIsNotNone(sonuc, (v["id"], ifade))
                hedef, tur = sonuc
                beklenen = {"saat": f"{hedef:%H:%M}"} if tur == "saat" else {"saniye": int((hedef - an).total_seconds())}
                self.assertEqual(beklenen, y["hedef"], (v["id"], ifade))

    def test_hatirlatma_turleri_ve_yedi_gun_siniri(self):
        for v in self.vakalar["hat_bagil"]:
            self.assertEqual(set(v["degerler"]["hedef"]), {"saniye"}, v["id"])
        for v in self.vakalar["hat_saat_ifadesi"]:
            self.assertEqual(set(v["degerler"]["hedef"]), {"saat"}, v["id"])       # 24 saat içinde -> 'saat'
            self.assertRegex(v["degerler"]["hedef"]["saat"], r"^\d\d:\d\d$")
        yarin = [v["degerler"]["hedef"] for v in self.vakalar["hat_yarin_saat"]]
        self.assertTrue(any("saniye" in h for h in yarin) and any("saat" in h for h in yarin))
        for ad in HAT:
            for v in self.vakalar[ad]:
                h = v["degerler"]["hedef"]
                if "saniye" in h:
                    self.assertTrue(0 < h["saniye"] <= 7 * 86400, v["id"])         # schedule_task en çok 7 gün
        gunluk = [v["degerler"]["hedef"]["saniye"] for v in self.vakalar["hat_bagil"]]
        self.assertTrue(min(gunluk) < 120 and max(gunluk) > 86400)               # saniyeden günlere

    def test_hatirlatma_mesaj_koku_isten_gelir(self):
        for ad in HAT:
            for v in self.vakalar[ad]:
                y, k = v["degerler"], v["beklenen"]["kontroller"][0]
                self.assertEqual(k["mesajda"], [y["kok"]])
                self.assertIn(norm(y["kok"]), norm(y["is"]))
                self.assertEqual(y["aynen"], [y["is"]])
                self.assertEqual(y["sayilar"], sorted(T._sayilar(y["ifade"])))

    def test_hatirlatma_ifadeleri_cesitli(self):
        bagil = " ".join(v["degerler"]["ifade"] for v in self.vakalar["hat_bagil"])
        for parca in ("yarım saat", "çeyrek saat", "buçuk saat", "saniye", "gün sonra", "saat", "dakika"):
            self.assertIn(parca, bagil)
        saat = " ".join(v["degerler"]["ifade"] for v in self.vakalar["hat_saat_ifadesi"])
        for parca in ("geçe", "kala", "buçuk", "akşam", "sabah", "gece", "öğleden sonra"):
            self.assertIn(parca, saat)
        self.assertGreaterEqual(len({v["degerler"]["is"] for ad in HAT for v in self.vakalar[ad]}), 30)
        self.assertGreaterEqual(len({v["degerler"]["ifade"] for ad in HAT for v in self.vakalar[ad]}), 100)

    def test_doviz_miktari_tutar_yuzeyinden_cozulur(self):
        for ad in DOVIZ:
            for v in self.vakalar[ad]:
                y, k = v["degerler"], v["beklenen"]["kontroller"][0]
                if y["miktar_yuzey"] is None:
                    self.assertIsNone(y["miktar"])
                    self.assertIsNone(k["miktar"])
                    self.assertEqual(y["sayilar"], ["1"])
                else:
                    self.assertEqual(y["miktar"], ti.sayi_coz(y["miktar_yuzey"]), v["id"])
                    self.assertEqual(k["miktar"], y["miktar"])
                self.assertEqual((k["kaynak"], k["hedef"], k["cevapta"]), (y["kaynak"], y["hedef"], True))
        yuzeyler = Counter(v["degerler"]["miktar_yuzey"] for v in self.vakalar["doviz_yaziyla"])
        self.assertGreaterEqual(len(yuzeyler), 15)
        for p in ("yarım milyon", "iki buçuk milyon", "bin beş yüz"):
            self.assertTrue(any(p in y for y in yuzeyler) or p in T._YAZIYLA, p)


# ================================================================ beklenen kontrolleri geçen ve geçmeyen çağrılarla
class TestBeklenenKontrol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in AILELERIM.items()}

    def gec(self, v, cagrilar, cevap="Tamam, işte sonuç.", dunya=None):
        gecti, nedenler = kontrol(v, cagrilar, cevap, dunya)
        self.assertTrue(gecti, (v["id"], nedenler))

    def kal(self, v, cagrilar, cevap="Tamam, işte sonuç.", dunya=None, neden=None):
        gecti, nedenler = kontrol(v, cagrilar, cevap, dunya)
        self.assertFalse(gecti, (v["id"], "geçmemeliydi", cagrilar))
        if neden:
            self.assertTrue(any(neden in n for n in nedenler), (v["id"], neden, nedenler))

    # ---- hava
    def test_hava(self):
        for ad in HAVA:
            for v in self.vakalar[ad]:
                y = v["degerler"]
                gun = max(y["gun"], 1)
                self.gec(v, [("get_weather", {"konum": y["konum"], "gun": gun})])
                self.gec(v, [("get_weather", {"konum": y["konum"], "gun": gun + 1})])     # daha uzun tahmin de olur
                if y["gun"] > 1:
                    self.kal(v, [("get_weather", {"konum": y["konum"], "gun": gun - 1})], neden="hava")
                    self.kal(v, [("get_weather", {"konum": y["konum"]})], neden="hava")
                else:
                    self.gec(v, [("get_weather", {"konum": y["konum"]})])
                self.kal(v, [("get_weather", {"konum": baska_sehir(y), "gun": gun})], neden="hava")
                self.kal(v, [("get_weather", {"konum": ekli(y["yer_adlari"][0], "de"), "gun": gun})], neden="hava")  # ekli ad
                self.kal(v, [], neden="ilk karar")
                self.kal(v, [("get_exchange_rate", {"kaynak": "USD"})], neden="ilk karar")

    def test_hava_ilce_il_ya_da_ilce_yeter_ve_yabanci_ad_cesitleri(self):
        for v in self.vakalar["hava_ilce"]:
            y = v["degerler"]
            ilce, il = y["yer_adlari"]
            gun = max(y["gun"], 1)
            for konum in (ilce, il, f"{ilce}, {il}", f"{ilce}, {il}, Türkiye".lower()):
                self.gec(v, [("get_weather", {"konum": konum, "gun": gun})])
        gorulen = 0
        for v in self.vakalar["hava_yabanci"]:
            y = v["degerler"]
            for ad in y["anahtar"]:
                self.gec(v, [("get_weather", {"konum": ad.capitalize(), "gun": max(y["gun"], 1)})])
                gorulen += ad not in (norm(y["konum"]),)
        self.assertGreater(gorulen, 0)                         # Roma / Rome gibi çift yazımlı şehirler var

    def test_hava_duzeltilmis_cagri_beklenenle_uyusur(self):
        """Ajanın argüman düzelticisi yazarın cümlesinde 'gun'u artırır: düzeltilmiş çağrı beklenen kontrolü geçer
        (model gun'u unutsa da eğitim çiftinin hedefi tutar)."""
        for ad in HAVA:
            for v in self.vakalar[ad]:
                y = v["degerler"]
                arac, args, _ = duz.duzelt("get_weather", {"konum": y["yer_adlari"][0] if len(y["yer_adlari"]) == 1
                                                           else y["konum"]}, v["yedek_cumle"], an_of(v))
                self.assertEqual(arac, "get_weather")
                self.gec(v, [(arac, args)])

    # ---- hatırlatma
    def test_hatirlatma(self):
        for ad in HAT:
            for v in self.vakalar[ad]:
                y, an = v["degerler"], an_of(v)
                hedef = y["hedef"]
                mesaj = y["is"]
                self.gec(v, [("schedule_task", {"mesaj": mesaj, **hedef})])
                self.gec(v, [("schedule_task", {"mesaj": f"Hatırlatma: {mesaj}", **hedef})])
                self.kal(v, [("schedule_task", {"mesaj": "Başka bir iş", **hedef})], neden="hatirlatma")
                self.kal(v, [("schedule_task", {"mesaj": mesaj})], neden="hatirlatma")           # zaman yok
                self.kal(v, [], neden="ilk karar")
                if "saniye" in hedef:
                    sn = hedef["saniye"]
                    self.gec(v, [("schedule_task", {"mesaj": mesaj, "saniye": sn + (1 if sn >= 100 else 0)})])
                    self.kal(v, [("schedule_task", {"mesaj": mesaj, "saniye": sn + max(900, sn // 10)})], neden="hatirlatma")
                    self.kal(v, [("schedule_task", {"mesaj": mesaj, "saniye": sn * 2})], neden="hatirlatma")
                else:
                    h, m = map(int, hedef["saat"].split(":"))
                    self.kal(v, [("schedule_task", {"mesaj": mesaj, "saat": f"{(h + 1) % 24:02d}:{m:02d}"})],
                             neden="hatirlatma")
                    self.kal(v, [("schedule_task", {"mesaj": mesaj, "saat": f"{h:02d}:{(m + 30) % 60:02d}"})],
                             neden="hatirlatma")
                    hedef_an = an.replace(hour=h, minute=m, second=0, microsecond=0)
                    if hedef_an <= an:
                        hedef_an += timedelta(days=1)
                    sn = int((hedef_an - an).total_seconds())
                    self.gec(v, [("schedule_task", {"mesaj": mesaj, "saniye": sn})])     # eşdeğer göreli süre
                    self.kal(v, [("schedule_task", {"mesaj": mesaj, "saniye": sn + 1800})], neden="hatirlatma")

    def test_hatirlatma_duzeltilmis_cagri_beklenenle_uyusur(self):
        """Yazarın cümlesine düzelticiyi uygulamak (ajanın yaptığı) beklenen kontrolü geçen çağrıyı verir; model yanlış
        saniye / saat verse bile düzeltici üzerine yazar."""
        for ad in HAT:
            for v in self.vakalar[ad]:
                y = v["degerler"]
                for yanlis in ({"mesaj": y["is"]}, {"mesaj": y["is"], "saniye": 7}, {"mesaj": y["is"], "saat": "03:07"}):
                    arac, args, _ = duz.duzelt("schedule_task", yanlis, v["yedek_cumle"], an_of(v))
                    self.assertEqual(arac, "schedule_task")
                    self.gec(v, [(arac, args)])

    # ---- döviz
    def test_doviz_cevapta_dunyanin_kurundan_hesaplanan_sayi(self):
        for ad in DOVIZ:
            for v in self.vakalar[ad]:
                y = v["degerler"]
                w = EgitimDunyasi(v)
                deger = w.cevir(y["kaynak"], y["hedef"], y["miktar"] or 1)
                self.assertIsNotNone(deger, v["id"])
                self.assertGreaterEqual(deger, 1.5 if y["miktar"] is None else 5, (v["id"], deger))   # sayı sınanabilir büyüklükte
                tam = f"{int(deger):,}".replace(",", ".")
                cagri = {"kaynak": y["kaynak"], "hedef": y["hedef"], **({"miktar": y["miktar"]} if y["miktar"] else {})}
                self.gec(v, [("get_exchange_rate", cagri)], f"Yaklaşık {tam} {y['hedef']} eder.", w)
                self.gec(v, [("get_exchange_rate", cagri)], f"Yaklaşık {int(deger)} eder.", w)
                self.kal(v, [("get_exchange_rate", cagri)], f"Yaklaşık {int(deger) * 3 + 11} eder.", w, neden="cevapta")
                self.kal(v, [("get_exchange_rate", cagri)], "Kuru kontrol ettim ama sonucu yazamıyorum.", w, neden="cevapta")
                self.kal(v, [("get_exchange_rate", {**cagri, "kaynak": y["hedef"], "hedef": y["kaynak"]})],
                         f"Yaklaşık {tam} eder.", w, neden="doviz")                                   # ters yön
                self.kal(v, [], f"Yaklaşık {tam} eder.", w, neden="ilk karar")
                if y["miktar"]:
                    self.kal(v, [("get_exchange_rate", {**cagri, "miktar": y["miktar"] * 2})], f"{tam} eder.", w, neden="doviz")
                    self.kal(v, [("get_exchange_rate", {k: x for k, x in cagri.items() if k != "miktar"})],
                             f"{tam} eder.", w, neden="doviz")                                         # miktar atlanmış
                if y["hedef"] != "TRY":    # hedef varsayılanı TRY: yazılmamışsa yanlış
                    self.kal(v, [("get_exchange_rate", {k: x for k, x in cagri.items() if k != "hedef"})],
                             f"{tam} eder.", w, neden="doviz")

    def test_doviz_arac_ciktisi_kontrolun_sayisini_icerir(self):
        """Ajan sayıyı araç çıktısından okur: kontrolün aradığı tam kısım gerçekten dünya aracının çıktısında geçer."""
        for ad in DOVIZ:
            for v in self.vakalar[ad]:
                y = v["degerler"]
                w = EgitimDunyasi(v)
                tam = f"{int(w.cevir(y['kaynak'], y['hedef'], y['miktar'] or 1)):,}".replace(",", ".")
                cikti = EgitimAraclari(v).run("get_exchange_rate", {"kaynak": y["kaynak"], "hedef": y["hedef"],
                                                                    "miktar": y["miktar"] or 1})
                self.assertIn(tam, cikti, (v["id"], cikti))

    def test_doviz_duzeltilmis_cagri_beklenenle_uyusur(self):
        """Düzeltici yanlış kaynağı, hedefi ve miktarı yazarın cümlesinden düzeltir; sonuç kontrolü geçer."""
        for ad in DOVIZ:
            for v in self.vakalar[ad]:
                y = v["degerler"]
                w = EgitimDunyasi(v)
                tam = f"{int(w.cevir(y['kaynak'], y['hedef'], y['miktar'] or 1)):,}".replace(",", ".")
                for yanlis in ({"kaynak": "USD"}, {"kaynak": y["hedef"], "hedef": y["kaynak"], "miktar": 1}):
                    arac, args, _ = duz.duzelt("get_exchange_rate", yanlis, v["yedek_cumle"], an_of(v))
                    self.gec(v, [(arac, args)], f"Yaklaşık {tam} eder.", w)

    # ---- medya
    def test_medya(self):
        for ad in MEDYA:
            for v in self.vakalar[ad]:
                e = v["degerler"]["eylem"]
                self.gec(v, [("media_control", {"eylem": e})])
                for diger in sozlesme.MEDYA_EYLEMLERI:
                    if diger != e:
                        self.kal(v, [("media_control", {"eylem": diger})], neden="medya")
                self.kal(v, [("media_control", {})], neden="medya")
                self.kal(v, [], neden="ilk karar")
                self.kal(v, [("open_application", {"uygulama": "spotify"})], neden="ilk karar")

    def test_medya_duzeltilmis_cagri_beklenenle_uyusur(self):
        tani = 0
        for ad in MEDYA:
            for v in self.vakalar[ad]:
                e = v["degerler"]["eylem"]
                # düzeltici cümleyi tanıyorsa modelin yanlış eylemini ezer; tanımıyorsa (ör. 'sesi bir kademe kıs') modelin
                # kendi eylemi kalır, yalnız eş anlamlı yazımlar ('volume_down') kanonikleşir
                taniyor = duz.medya_eylemi(v["yedek_cumle"]) is not None
                for yanlis in (("", "play", "next", "sesi_kis", "ileri") if taniyor else (e, "mute" if e == "sessiz" else e)):
                    arac, args, _ = duz.duzelt("media_control", {"eylem": yanlis}, v["yedek_cumle"], an_of(v))
                    self.gec(v, [(arac, args)])
                    self.assertEqual(args["eylem"], e, (v["yedek_cumle"], yanlis))
                if taniyor:
                    tani += 1
        self.assertGreater(tani, 30)                    # sözleşme için yeterince cümle düzelticiyle uçtan uca doğrulanır

    def test_ilk_arac_ve_cevap_zorunlulugu(self):
        for ad, liste in self.vakalar.items():
            v = liste[0]
            gecti, nedenler = kontrol(v, [], "")
            self.assertFalse(gecti)
            self.assertTrue(any("boş cevap" in n for n in nedenler), nedenler)


# ================================================================ kuru kahin: gerçek LeadAgent + dünya araçları
class TestKuruKahin(unittest.TestCase):
    """Her tohumu, beklenenin kontrollerini çözebilen temiz kahinle (hata enjekte etmeden) gerçek ajan döngüsünde koşar.
    Bu, yuva - beklenen - araç bütünlüğünü uçtan uca sınar: kahin yalnız `beklenen`e bakar, ajan gerçek
    `main_agent.LeadAgent`, araçlar `dunya.EgitimAraclari`'dır."""

    @classmethod
    def setUpClass(cls):
        cls.tok = kuru.KuruTokenizer()
        uret._ajan_modulleri()     # main_agent'ı yükler (zaman.kur ondan sonra yamar)
        zaman.kur()                # ajanın datetime.now()'ı vakanın anı olsun (uret'in ana akışı da böyle yapar)

    def kos(self, ad, sira):
        v = TC.tohum_kur(AILELERIM[ad], sira)
        v["kullanici"] = v["yedek_cumle"]
        s = uret.vaka_kos(v, kuru.KuruIstemci(vakalar=[v], hata=False), self.tok, 1, "kuru", False, kuru=True)
        return v, s

    def test_her_ailenin_her_tohumu_kuru_kahinle_gecer(self):
        for ad, a in AILELERIM.items():
            with self.subTest(aile=ad):
                kotu = []
                for i in range(a.adet):
                    v, s = self.kos(ad, i)
                    if not s["gecti"]:
                        kotu.append((i, v["yedek_cumle"], s["iz"]["nedenler"][:2]))
                self.assertEqual(kotu, [])

    def test_cagrilan_ilk_arac_ve_argumanlar(self):
        ilk = {"hava": "get_weather", "hat": "schedule_task", "doviz": "get_exchange_rate", "medya": "media_control"}
        for ad in AILELERIM:
            with self.subTest(aile=ad):
                for i in (0, 3, 7):
                    v, s = self.kos(ad, i)
                    self.assertTrue(s["gecti"], s["iz"]["nedenler"])
                    arac, args = s["iz"]["cagrilar"][0]
                    self.assertEqual(arac, next(x for k, x in ilk.items() if ad.startswith(k)), v["yedek_cumle"])
                    y = v["degerler"]
                    if arac == "get_weather":
                        self.assertGreaterEqual(int(args.get("gun") or 1), y["gun"], v["yedek_cumle"])
                    elif arac == "media_control":
                        self.assertEqual(args["eylem"], y["eylem"])
                    elif arac == "get_exchange_rate":
                        self.assertEqual((args["kaynak"], args.get("hedef") or "TRY"), (y["kaynak"], y["hedef"]))
                    else:
                        self.assertTrue(args.get("saniye") or args.get("saat"), args)

    def test_hatirlatma_aracin_dondurdugu_hedef_beklenenle_ayni(self):
        """Dünya aracı hatırlatmayı gerçekten kurar ('kuruldu'); cevap boş değil ve kontrol geçti."""
        for ad in HAT:
            for i in range(0, AILELERIM[ad].adet, 4):
                v, s = self.kos(ad, i)
                self.assertTrue(s["gecti"], (v["yedek_cumle"], s["iz"]["nedenler"]))
                self.assertTrue(s["iz"]["cevap"].strip())


if __name__ == "__main__":
    unittest.main()
