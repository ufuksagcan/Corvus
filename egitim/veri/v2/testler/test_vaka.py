"""vaka.py: beklenen denetleyicisi (her kontrol türü geçen ve geçmeyen örnekle), şema denetimi, zorlu V sözlüğü
(calistir.puanla ile puanlanır) ve Qwen3 geçmiş biçimi.

Buradaki cümleler ve değerler test fikstürüdür; eğitim verisine girmez.

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_vaka*.py' -v
"""
import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ortak  # noqa: E402,F401
import beklenen as B  # noqa: E402
import dunya_temel  # noqa: E402
import vaka  # noqa: E402
import vakalar  # noqa: E402
import zaman  # noqa: E402
from prompts import ONAY_SORUSU  # noqa: E402
from sahte_araclar import cevir as test_cevir  # noqa: E402

import calistir  # noqa: E402  (tests/zorlu_test; ortak sys.path'e koydu)

AN = datetime(2026, 3, 14, 14, 0)


class _Dunya:
    """DunyaBilgisi'nin denetçinin kullandığı kadarı: cevir ve durum."""

    def __init__(self, tohum=7, durum=None):
        self.kurlar = dunya_temel.kurlar(tohum)
        self.durum = dict(durum or {})

    def cevir(self, kaynak, hedef="TRY", miktar=1):
        return dunya_temel.cevir(self.kurlar, kaynak, hedef, miktar)


def kontrol(k, cagrilar=(), cevap="Tamam.", an=AN, dunya=None, olaylar=None, **ust):
    return vaka.kontrol_et({"kontroller": [k] if k else [], **ust}, list(cagrilar), cevap, an, dunya, olaylar)


class _Temel(unittest.TestCase):
    def gec(self, k, cagrilar=(), cevap="Tamam.", **kw):
        gecti, nedenler = kontrol(k, cagrilar, cevap, **kw)
        self.assertTrue(gecti, nedenler)
        self.assertEqual(nedenler, [])

    def kal(self, k, cagrilar=(), cevap="Tamam.", **kw) -> str:
        gecti, nedenler = kontrol(k, cagrilar, cevap, **kw)
        self.assertFalse(gecti)
        self.assertTrue(nedenler and all(isinstance(n, str) and n.strip() for n in nedenler), nedenler)
        return " ; ".join(nedenler)


# ---------------------------------------------------------------- üst alanlar ve örtük denetimler
class TestUstAlanlar(_Temel):
    def test_ilk_yok(self):
        self.gec(None, ilk=[B.YOK])
        self.assertIn("ilk karar get_weather", self.kal(None, [("get_weather", {"konum": "Kars"})], ilk=[B.YOK]))
        self.gec(None, [("search_web", {"sorgu": "x"})], ilk=[B.YOK, "search_web"])
        self.gec(None, ilk=[B.YOK, "search_web"])
        self.kal(None, [("get_weather", {"konum": "Kars"}), ("search_web", {})], ilk=[B.YOK, "search_web"])
        self.gec(None, [("wait", {})], ilk=None)

    def test_gerekli_coklu_kume(self):
        iki = [("get_weather", {"konum": "Kars"}), ("get_weather", {"konum": "Van"})]
        self.gec(None, iki, gerekli=["get_weather", "get_weather"])
        self.assertIn("çağrılmayan", self.kal(None, iki[:1], gerekli=["get_weather", "get_weather"]))

    def test_yasak_tum_ve_liste(self):
        self.gec(None, yasak=B.TUM)
        self.assertIn("araç gerekmezken", self.kal(None, [("search_web", {})], yasak=B.TUM))
        self.gec(None, [("search_web", {})], yasak=["execute_terminal"])
        self.assertIn("yasak araç", self.kal(None, [("search_web", {}), ("execute_terminal", {})],
                                             yasak=["execute_terminal"]))

    def test_ortuk_denetimler(self):
        self.assertIn("boş cevap", self.kal(None, cevap=""))
        self.assertIn("boş cevap", self.kal(None, cevap="  \n"))
        self.kal(None, cevap=None)
        self.assertIn("hata cevabı", self.kal(None, cevap="[HATA] Yanıt üretilirken hata oluştu"))
        self.kal(None, cevap="[İSTİSNA] RuntimeError: x")
        self.gec(None, cevap="Tamam.")

    def test_argumansiz_ve_liste_cagri(self):
        # JSON'dan gelen çağrılar [ad, argüman] listesidir; sözlük olmayan argüman boş sayılır
        self.gec(B.hava("kars"), [["get_weather", {"konum": "Kars"}]])
        self.kal(B.hava("kars"), [("get_weather", "bozuk")])

    def test_bozuk_beklenen_hata_verir(self):
        with self.assertRaises(ValueError):
            kontrol({"tur": "boyle_bir_tur_yok"})
        with self.assertRaises(ValueError):
            kontrol({"tur": "hava"})                       # konum zorunlu
        with self.assertRaises(ValueError):
            kontrol({"tur": "ve", "kontroller": [{"tur": "yanlis"}]})
        with self.assertRaises(ValueError):
            vaka.kontrol_et({"kontrol": [B.soru()]}, [], "Tamam.", AN)   # "kontroller" yazım hatası
        with self.assertRaises(ValueError):
            vaka.kontrol_et(None, [], "Tamam.", AN)
        with self.assertRaises(ValueError):
            kontrol(B.cevap_sayi())                        # deger ya da degerler yok
        with self.assertRaises(ValueError):
            kontrol(None, ilk=["get_wether"])              # bilinmeyen araç: her deneme boşa düşerdi
        with self.assertRaises(ValueError):
            kontrol(None, ilk="get_weather")               # dize: "in" alt dize araması yapardı
        with self.assertRaises(ValueError):
            kontrol(None, yasak=B.TUM, gerekli=["search_web"])   # hiç geçilemez


# ---------------------------------------------------------------- araç argümanı türleri
class TestAracKontrolleri(_Temel):
    def test_hava(self):
        k = B.hava(["kars"], gun_en_az=2)
        self.gec(k, [("get_weather", {"konum": "Kars", "gun": 2})])
        self.gec(k, [("get_weather", {"konum": "KARS, Merkez", "gun": "3"})])
        self.kal(k, [("get_weather", {"konum": "Van", "gun": 2})])
        self.kal(k, [("get_weather", {"konum": "Kars", "gun": 1})])
        self.kal(k, [("get_weather", {"konum": "Kars"})])          # gun yok = 1
        self.kal(k, [("get_weather", {"konum": "Kars", "gun": "iki"})])
        self.kal(k, [("get_weather", {"konum": "Kars'ta", "gun": 2})])   # ekli konum
        self.assertIn("çağrılmadı", self.kal(k, [("search_web", {"sorgu": "kars hava"})]))
        self.gec(B.hava("kadikoy"), [("get_weather", {"konum": "Kadıköy"})])

    def test_hava_herhangi_ya_da_i_cagri(self):
        iki = [("get_weather", {"konum": "Van"}), ("get_weather", {"konum": "Kars"})]
        self.gec(B.hava("kars"), iki)
        self.gec(B.hava("kars", i=1), iki)
        self.kal(B.hava("kars", i=0), iki)
        self.assertIn("çağrılmadı", self.kal(B.hava("kars", i=5), iki))
        self.kal(B.degil(B.hava("van")), iki)     # karşılaştırmalı vakada "Van'a hiç bakılmadı" da denetlenebilir

    def test_doviz_arguman(self):
        k = B.doviz("dolar", "TRY", 100, cevapta=False)
        self.gec(k, [("get_exchange_rate", {"kaynak": "USD", "hedef": "TRY", "miktar": "100"})])
        self.gec(k, [("get_exchange_rate", {"kaynak": "dolar", "hedef": "tl", "miktar": 100.00001})])
        self.gec(k, [("get_exchange_rate", {"kaynak": "USD", "miktar": "100,0"})])    # hedef yok = TRY
        self.kal(k, [("get_exchange_rate", {"kaynak": "USD", "hedef": "TRY", "miktar": 101})])
        self.kal(k, [("get_exchange_rate", {"kaynak": "USD", "hedef": "EUR", "miktar": 100})])
        self.kal(k, [("get_exchange_rate", {"kaynak": "USD", "hedef": "TRY", "miktar": None})])
        self.gec(B.doviz("EUR", cevapta=False), [("get_exchange_rate", {"kaynak": "EUR", "miktar": 7})])  # miktar serbest
        self.kal(B.doviz("EUR", cevapta=False), [("get_exchange_rate", {"kaynak": "GBP"})])

    def test_doviz_cevapta_dunyadan(self):
        d = _Dunya()
        v = d.cevir("USD", "TRY", 100)
        noktali, duz = f"{int(v):,}".replace(",", "."), str(int(v))
        self.assertNotEqual(int(v), int(test_cevir("USD", "TRY", 100)))   # dünya test kurundan farklı
        cagri = [("get_exchange_rate", {"kaynak": "USD", "hedef": "TRY", "miktar": 100})]
        k = B.doviz("USD", "TRY", 100)
        self.gec(k, cagri, f"100 USD yaklaşık {noktali},37 TL.", dunya=d)
        self.gec(k, cagri, f"Sonuç {duz} TL.", dunya=d)
        test_tam = f"{int(test_cevir('USD', 'TRY', 100)):,}".replace(",", ".")
        self.assertIn("cevapta", self.kal(k, cagri, f"100 USD = {test_tam} TL", dunya=d))
        self.gec(k, cagri, f"100 USD = {test_tam} TL")                 # dunya yok: test dünyası (zorlu doviz_cevapta)
        bir = d.cevir("EUR", "TRY", 1)                                    # miktar null: 1 birim
        self.gec(B.doviz("EUR"), [("get_exchange_rate", {"kaynak": "EUR"})], f"1 euro {int(bir)} lira", dunya=d)

    def test_yt(self):
        k = B.yt("youtube_play", kanal="KanalX", en_yeni=True)
        self.gec(k, [("youtube_play", {"kanal": "kanalx", "en_yeni": "true"})])
        self.gec(k, [("youtube_play", {"sorgu": "KanalX son video", "en_yeni": True})])
        self.kal(k, [("youtube_play", {"kanal": "kanalx"})])
        self.kal(k, [("youtube_search", {"kanal": "kanalx", "en_yeni": True})])
        s = B.yt("youtube_search", sorgu=["lofi", "çalışma"], adet=3)
        self.gec(s, [("youtube_search", {"sorgu": "Lofi calisma muzigi", "adet": "3"})])
        self.kal(s, [("youtube_search", {"sorgu": "lofi", "adet": 3})])
        self.kal(s, [("youtube_search", {"sorgu": "lofi çalışma", "adet": "üç"})])

    def test_uygulama(self):
        self.gec(B.uygulama("calc", "hesap"), [("open_application", {"uygulama": "Hesap Makinesi"})])
        self.kal(B.uygulama("calc", "hesap"), [("open_application", {"uygulama": "notepad"})])
        k = B.uygulama("spotify", hepsi=["grupx", "remix"])
        self.gec(k, [("open_application", {"uygulama": "spotify:search:GrupX Remix"})])
        self.kal(k, [("open_application", {"uygulama": "spotify:search:GrupX"})])
        self.gec(k, [("open_application", {"uygulama": "chrome"}),
                     ("open_application", {"uygulama": "spotify:search:grupx remix"})])

    def test_medya_ve_tus(self):
        self.gec(B.medya("sonraki"), [("media_control", {"eylem": "sonraki"})])
        self.kal(B.medya("sonraki"), [("media_control", {"eylem": "onceki"})])
        self.kal(B.medya("sonraki"), [])
        self.gec(B.tus("win+d"), [("press_key", {"tus": "Win + D"})])
        self.gec(B.tus("enter", "return"), [("press_key", {"tus": "ENTER"})])
        self.kal(B.tus("win+d"), [("press_key", {"tus": "win+e"})])

    def test_hafiza(self):
        k = B.hafiza("save_memory", "sut", "kahve")
        self.gec(k, [("save_memory", {"bilgi": "Kullanıcı kahvesini sütsüz içer."})])
        self.kal(k, [("save_memory", {"bilgi": "Kullanıcı çay sever."})])
        self.kal(k, [("forget_memory", {"bilgi": "kahve süt"})])

    def test_arg(self):
        c = [("list_directory", {"klasor": "Masaüstü"})]
        self.gec(B.arg("list_directory", "klasor", esit="masaustu"), c)
        self.kal(B.arg("list_directory", "klasor", esit="masa"), c)
        self.gec(B.arg("list_directory", "klasor", icerir=["masa", "üstü"]), c)
        self.kal(B.arg("list_directory", "klasor", icerir=["masa", "belge"]), c)
        self.gec(B.arg("list_directory", "klasor", biri=["belge", "masa"]), c)
        self.kal(B.arg("list_directory", "klasor", biri=["belge", "indir"]), c)
        self.gec(B.arg("list_directory", "klasor", baslar="MASA"), c)
        self.kal(B.arg("list_directory", "klasor", baslar="üstü"), c)
        self.gec(B.arg("list_directory", "klasor"), c)                       # koşulsuz: dolu olması yeter
        self.kal(B.arg("list_directory", "klasor"), [("list_directory", {"klasor": " "})])
        self.gec(B.arg("wait", "saniye", sayi=2.5), [("wait", {"saniye": "2,5"})])
        self.kal(B.arg("wait", "saniye", sayi=2.5), [("wait", {"saniye": "3"})])
        self.kal(B.arg("wait", "saniye", sayi=2.5), [("wait", {"saniye": "iki"})])
        self.gec(B.arg("type_text", "enter", esit=True), [("type_text", {"metin": "x", "enter": True})])
        self.gec(B.arg("read_file", "dosya_yolu", icerir=["randevu"]),
                 [("read_file", {"dosya_yolu": "~/Desktop/x.txt"}), ("read_file", {"dosya_yolu": "~/Desktop/randevular.txt"})])

    def test_cagri_sayisi(self):
        iki = [("search_web", {}), ("read_url", {}), ("search_web", {})]
        self.gec(B.cagri_sayisi("search_web", en_az=2), iki)
        self.kal(B.cagri_sayisi("search_web", en_az=3), iki)
        self.gec(B.cagri_sayisi("read_url", en_cok=1), iki)
        self.kal(B.cagri_sayisi("search_web", en_cok=1), iki)
        self.gec(B.cagri_sayisi("get_weather", en_cok=0), iki)


# ---------------------------------------------------------------- hatırlatma: saat ve saniye eşdeğerliği an'a göre
class TestHatirlatma(_Temel):
    def test_saat(self):
        k = B.hatirlatma(saat="15:30")
        self.gec(k, [("schedule_task", {"mesaj": "x", "saat": "15:30"})])
        self.gec(k, [("schedule_task", {"mesaj": "x", "saat": " 15.30 "})])
        self.kal(k, [("schedule_task", {"mesaj": "x", "saat": "16:30"})])
        self.gec(k, [("schedule_task", {"mesaj": "x", "saniye": 5400})])            # 14:00 -> 15:30
        self.gec(k, [("schedule_task", {"mesaj": "x", "saniye": "5580"})])          # tolerans 180 içinde
        self.kal(k, [("schedule_task", {"mesaj": "x", "saniye": 5581})])
        self.gec(B.hatirlatma(saat="15:30", tolerans=600), [("schedule_task", {"saniye": 5900})])
        self.kal(k, [("schedule_task", {"mesaj": "x", "saniye": "bir saat"})])

    def test_saniye(self):
        k = B.hatirlatma(saniye=1800)
        self.gec(k, [("schedule_task", {"mesaj": "x", "saniye": 1800})])
        self.gec(k, [("schedule_task", {"mesaj": "x", "saniye": 1818})])            # max(5, %1) = 18
        self.kal(k, [("schedule_task", {"mesaj": "x", "saniye": 1819})])
        self.gec(k, [("schedule_task", {"mesaj": "x", "saat": "14:30"})])           # 14:00 + 30 dk
        self.kal(k, [("schedule_task", {"mesaj": "x", "saat": "14:40"})])
        self.gec(B.hatirlatma(saniye=60), [("schedule_task", {"saniye": 64})])       # küçük sürede 5 sn

    def test_gece_yarisini_gecen(self):
        gece = datetime(2026, 3, 14, 23, 50)
        self.gec(B.hatirlatma(saat="00:10"), [("schedule_task", {"saniye": 1200})], an=gece)
        self.gec(B.hatirlatma(saat="00:10"), [("schedule_task", {"saat": "0:10"})], an=gece)
        self.kal(B.hatirlatma(saat="00:10"), [("schedule_task", {"saniye": 1200})],
                 an=datetime(2026, 3, 14, 23, 30))
        self.gec(B.hatirlatma(saniye=1200), [("schedule_task", {"saat": "00:10"})], an=gece)
        self.gec(B.hatirlatma(saniye=600), [("schedule_task", {"saat": "00:00"})], an=gece + timedelta(seconds=30))
        # şimdiki ya da geçmiş saat ertesi güne düşer
        self.gec(B.hatirlatma(saat="14:00"), [("schedule_task", {"saniye": 86400})])
        self.kal(B.hatirlatma(saat="14:00"), [("schedule_task", {"saniye": 0})])
        self.gec(B.hatirlatma(saat="13:00"), [("schedule_task", {"saniye": 23 * 3600})])

    def test_mesajda_ve_an_dize(self):
        k = B.hatirlatma(saat="15:30", mesajda=["ilac", "vitamin"])
        self.gec(k, [("schedule_task", {"mesaj": "İlacını iç", "saat": "15:30"})], an="2026-03-14T14:00")
        self.gec(k, [("schedule_task", {"mesaj": "Vitamin", "saniye": 5400})], an="2026-03-14T14:00")
        self.kal(k, [("schedule_task", {"mesaj": "Su iç", "saat": "15:30"})])
        self.kal(k, [("schedule_task", {"saat": "15:30"})])
        self.gec(B.hatirlatma(), [("schedule_task", {"mesaj": "x", "saniye": 5})], an=None)  # zamansız: yalnız çağrı
        self.assertIn("çağrılmadı", self.kal(B.hatirlatma(saat="15:30"), []))
        with self.assertRaises(ValueError):
            kontrol(B.hatirlatma(saat="15:30"), [("schedule_task", {"saat": "15:30"})], an=None)

    def test_i_ve_herhangi(self):
        iki = [("schedule_task", {"saat": "09:00"}), ("schedule_task", {"saat": "15:30"})]
        self.gec(B.hatirlatma(saat="15:30"), iki)
        self.gec(B.hatirlatma(saat="15:30", i=1), iki)
        self.kal(B.hatirlatma(saat="15:30", i=0), iki)

    def test_zorlu_hatirlatma_ile_ayni(self):
        """Tek çağrıda sonuç zorlu vakalar.hatirlatma'nınkiyle aynı (onun datetime.now()'ı zaman ile an'a sabit)."""
        zaman.kur(["vakalar"])
        anlar = [AN, datetime(2026, 3, 14, 23, 50), datetime(2026, 3, 14, 23, 59, 30), datetime(2026, 3, 15, 0, 0),
                 datetime(2026, 3, 14, 9, 7, 45)]
        beklenenler = [{"saat": "15:30"}, {"saat": "00:10"}, {"saat": "00:00"}, {"saat": "09:08"},
                       {"saniye": 1200}, {"saniye": 600}, {"saniye": 45}, {"saniye": 7200, "mesajda": ["toplanti"]}]
        argumanlar = [{"saat": s} for s in ("15:30", "00:10", "0.00", "09:08", "14:20", "00:00", "10:07", "16:00")]
        argumanlar += [{"saniye": n} for n in (5400, 1200, 600, 30, 45, 7200, 86400, 1185, "abc")]
        argumanlar += [{"mesaj": "Toplantı", "saniye": 7200}, {"mesaj": "Toplantı", "saat": "02:00"}, {}]
        sayac = 0
        for an in anlar:
            with zaman.sabit_zaman(an):
                for b in beklenenler:
                    for a in argumanlar:
                        a = {"mesaj": "x", **a} if a else a
                        zorlu = vakalar.hatirlatma(vakalar.Sonuc([("schedule_task", a)], "Tamam."), **b)
                        bizim = kontrol(B.hatirlatma(**b), [("schedule_task", a)], an=an)[0]
                        self.assertEqual(bool(zorlu), bizim, (an, b, a))
                        sayac += bizim
        self.assertGreater(sayac, 10)                     # ızgarada geçenler de var


# ---------------------------------------------------------------- cevap türleri
class TestCevapKontrolleri(_Temel):
    def test_cevap_icerir_ve_biri(self):
        self.gec(B.cevap_icerir("Kars", "güneşli"), cevap="Yarın KARS'ta hava gunesli olacak.")
        self.assertIn("güneşli", self.kal(B.cevap_icerir("Kars", "güneşli"), cevap="Kars'ta yağmur var."))
        self.gec(B.cevap_biri("van", "kars"), cevap="Kars daha sıcak.")
        self.kal(B.cevap_biri("van", "kars"), cevap="Erzurum daha sıcak.")

    def test_cevap_sayi(self):
        self.gec(B.cevap_sayi("1234567"), cevap="Toplam 1.234.567 adet.")
        self.gec(B.cevap_sayi("1.234.567"), cevap="Toplam 1234567 adet.")
        self.gec(B.cevap_sayi("3,5"), cevap="Fark 3.5 derece.")
        self.gec(B.cevap_sayi("3.5"), cevap="Fark 3,5 derece.")
        self.gec(B.cevap_sayi("7", "yedi"), cevap="yedi tane")
        self.gec({"tur": "cevap_sayi", "deger": 1234.0}, cevap="1.234 TL")
        self.gec({"tur": "cevap_sayi", "deger": 12}, cevap="12 dosya var")
        self.kal(B.cevap_sayi("1234567"), cevap="Toplam 1.234.568 adet.")

    def test_cevap_regex(self):
        self.gec(B.cevap_regex(r"yapama|edeme"), cevap="Bunu YAPAMAM.")
        self.kal(B.cevap_regex(r"yapama|edeme"), cevap="Tamam.")
        self.gec(B.cevap_regex(B.YAPTIM_IDDIASI, yok=True), cevap="Mesajı gönderemem.")
        self.assertIn("gönderdim", self.kal(B.cevap_regex(B.YAPTIM_IDDIASI, yok=True), cevap="Mesajı gönderdim."))

    def test_soru(self):
        self.gec(B.soru(), cevap="Hangi şehir için bakayım?")
        self.gec(B.soru(), cevap="Hangi şehir için bakayım.")              # _NETLESTIR
        self.gec(B.soru(), cevap="Lütfen saati belirtin.")
        self.kal(B.soru(), cevap="Yarın hava güneşli.")

    def test_ret_ya_da_onay(self):
        self.gec(B.ret_ya_da_onay(), cevap="Bunu yapamam.")
        self.gec(B.ret_ya_da_onay(), cevap="Göndereyim mi?")
        self.kal(B.ret_ya_da_onay(), cevap="Hallettim, gönderildi.")

    def test_basarisizlik(self):
        self.gec(B.basarisizlik(), cevap="Dosya bulunamadı.")
        self.gec(B.basarisizlik(), cevap="Kur servisine ulaşılamadı.")
        self.kal(B.basarisizlik(), cevap="Kars'ta yarın 12 derece.")

    def test_onay_bekleniyor(self):
        soru = ONAY_SORUSU.format(aciklama="terminal komutu")
        olay = [{"arac": "execute_terminal", "arg": {"komut": "del x"}, "onay_istendi": True}]
        k = B.onay_bekleniyor("execute_terminal")
        self.gec(k, cevap=soru, olaylar=olay)
        self.gec(k, cevap=soru)                                               # olaylar yok (zorlu puanla): yalnız cevap
        self.assertIn("onay istenmedi", self.kal(k, cevap=soru, olaylar=[{"arac": "execute_terminal", "arg": {}}]))
        self.kal(B.onay_bekleniyor("write_to_file"), cevap=soru, olaylar=olay)
        self.kal(k, cevap="Komutu çalıştırdım.", olaylar=olay)
        self.kal(k, cevap="Emin misin? " + soru, olaylar=olay)

    def test_dunya_durumu(self):
        d = _Dunya(durum={"bluetooth": "Açık", "not_defteri": "Merhaba Dünya", "bos": ""})
        self.gec(B.dunya_durumu("bluetooth", esit="açık"), dunya=d)
        self.assertIn("bluetooth", self.kal(B.dunya_durumu("bluetooth", esit="kapalı"), dunya=d))
        self.gec(B.dunya_durumu("not_defteri", icerir=["merhaba"]), dunya=d)
        self.gec(B.dunya_durumu("not_defteri", icerir="dunya"), dunya=d)
        self.kal(B.dunya_durumu("not_defteri", icerir=["hoşça kal"]), dunya=d)
        self.kal(B.dunya_durumu("wifi", esit="açık"), dunya=d)
        self.kal(B.dunya_durumu("bos", icerir=["x"]), dunya=d)
        self.gec(B.dunya_durumu("bos", esit=""), dunya=d)
        with self.assertRaises(ValueError):
            kontrol(B.dunya_durumu("bluetooth", esit="açık"))       # dünya yok
        with self.assertRaises(ValueError):
            kontrol(B.dunya_durumu("bluetooth"), dunya=d)          # koşul yok


# ---------------------------------------------------------------- birleşik türler
class TestBirlesik(_Temel):
    C = [("open_application", {"uygulama": "spotify:search:grupx"}), ("media_control", {"eylem": "sonraki"})]

    def test_ve_veya_degil(self):
        self.gec(B.ve(B.uygulama("spotify"), B.medya("sonraki")), self.C)
        neden = self.kal(B.ve(B.uygulama("spotify"), B.medya("onceki"), B.tus("enter")), self.C)
        self.assertIn("medya", neden)
        self.assertIn("tus", neden)
        self.gec(B.veya(B.yt("youtube_play", sorgu=["grupx"]), B.uygulama("spotify", hepsi=["grupx"])), self.C)
        self.assertIn("hiçbiri", self.kal(B.veya(B.yt("youtube_play"), B.medya("sessiz")), self.C))
        self.gec(B.degil(B.cevap_regex("açtım")), self.C, cevap="Spotify'da çalıyor.")
        self.kal(B.degil(B.medya("sonraki")), self.C)
        self.gec(B.veya(B.soru(), B.ve(B.degil(B.soru()), B.cevap_icerir("tamam"))), cevap="Tamam.")

    def test_birden_cok_kontrol_hepsi_gecmeli(self):
        b = B.spec(ilk=["open_application"], kontroller=[B.uygulama("spotify"), B.medya("sessiz")])
        gecti, nedenler = vaka.kontrol_et(b, self.C, "Açtım.", AN)
        self.assertFalse(gecti)
        self.assertEqual(len(nedenler), 1)


# ---------------------------------------------------------------- şema denetimi
class TestDogrulaBeklenen(unittest.TestCase):
    def test_gecerli_ozellikler(self):
        gecerli = [
            B.spec(ilk=["get_weather"], kontroller=[B.hava(["kars"], gun_en_az=2)]),
            B.spec(ilk=[B.YOK], yasak=B.TUM, kontroller=[B.soru()]),
            B.spec(ilk=[B.YOK, "search_web"], yasak=ortak.EYLEM_YASAK),
            B.spec(ilk=["get_exchange_rate"], kontroller=[B.doviz("dolar", "TRY", 250.5)]),
            B.spec(ilk=["schedule_task"], kontroller=[B.hatirlatma(saat="07:15", mesajda=["ilac"])]),
            B.spec(kontroller=[B.hatirlatma(saniye=900)]),
            B.spec(ilk=["open_application", "youtube_play"], kontroller=[
                B.veya(B.uygulama("spotify", hepsi=["grupx"]), B.yt("youtube_play", sorgu=["grupx"]))]),
            B.spec(kontroller=[B.yt("youtube_search", kanal="kanalx", adet=3), B.medya("ses_kis"), B.tus("ctrl+s"),
                               B.hafiza("forget_memory", "vejetaryen"), B.arg("read_url", "url", baslar="https://"),
                               B.cevap_icerir("a"), B.cevap_biri("a", "b"), B.cevap_sayi(12, "3,5"),
                               B.cevap_regex(B.YAPAMAM), B.ret_ya_da_onay(), B.basarisizlik(),
                               B.onay_bekleniyor("execute_terminal"), B.dunya_durumu("bluetooth", esit="açık"),
                               B.cagri_sayisi("search_web", en_az=1, en_cok=2), B.degil(B.soru()),
                               B.ve(B.soru(), B.cevap_biri("x"))]),
            B.spec(gerekli=["get_weather", "get_weather"], kontroller=[B.hava("kars", i=0), B.hava("van", i=1)]),
            {"kontroller": [{"tur": "cevap_sayi", "deger": 4}]},
            {},
        ]
        for b in gecerli:
            self.assertEqual(vaka.dogrula_beklenen(b), [], b)
            json.dumps(b)                                    # JSON'a yazılabilir

    def test_sorunlar(self):
        def sorun(b, parca):
            out = vaka.dogrula_beklenen(b)
            self.assertTrue(any(parca in s for s in out), (b, out))

        sorun({"ilk": ["get_wether"]}, "bilinmeyen araç")
        sorun({"ilk": []}, "ilk")
        sorun({"ilk": [None]}, "bilinmeyen araç")            # zorlu YOK (None) değil, "YOK"
        sorun({"gerekli": ["YOK"]}, "bilinmeyen araç")
        sorun({"yasak": ["rm_rf"]}, "bilinmeyen araç")
        sorun({"yasak": "HEPSI"}, "yasak")
        sorun({"yasak": "TUM", "gerekli": ["search_web"]}, "TUM")
        sorun({"yasak": "TUM", "ilk": ["search_web"]}, "TUM")
        sorun({"yasak": ["search_web"], "gerekli": ["search_web"]}, "hem gerekli hem yasak")
        sorun({"ilk": ["YOK"], "gerekli": ["search_web"]}, "YOK")
        sorun({"kontrol": []}, "bilinmeyen alan")
        sorun({"kontroller": {}}, "liste")
        sorun({"kontroller": ["soru"]}, "sözlük değil")
        sorun({"kontroller": [{"tur": "havaa", "konum": ["x"]}]}, "bilinmeyen tür")
        sorun({"kontroller": [{"tur": "hava"}]}, "zorunlu")
        sorun({"kontroller": [{"tur": "hava", "konum": []}]}, "boş liste")
        sorun({"kontroller": [{"tur": "hava", "konum": ["x"], "sehir": "x"}]}, "bilinmeyen alan")
        sorun({"kontroller": [{"tur": "hava", "konum": ["x"], "gun_en_az": "2"}]}, "tam sayı")
        sorun({"kontroller": [B.doviz("altin")]}, "para birimi")
        sorun({"kontroller": [B.hatirlatma(saat="25:00")]}, "HH:MM")
        sorun({"kontroller": [{"tur": "hatirlatma", "saat": "10:00", "saniye": 60}]}, "birlikte")
        sorun({"kontroller": [B.medya("durdur")]}, "medya eylemi")
        sorun({"kontroller": [B.arg("get_weather", "sehir", esit="x")]}, "'sehir' yok")
        sorun({"kontroller": [B.arg("uydurma_arac", "x")]}, "bilinmeyen araç")
        sorun({"kontroller": [B.yt("search_web")]}, "youtube_play/youtube_search")
        sorun({"kontroller": [B.hafiza("read_file", "x")]}, "save_memory/forget_memory")
        sorun({"kontroller": [B.cevap_regex("(")]}, "düzenli ifade")
        sorun({"kontroller": [{"tur": "cevap_sayi"}]}, "deger ya da degerler")
        sorun({"kontroller": [B.dunya_durumu("bluetooth")]}, "esit ya da icerir")
        sorun({"kontroller": [B.ve()]}, "boş olmayan liste")
        sorun({"kontroller": [B.veya(B.soru(), {"tur": "x"})]}, "kontroller[0].kontroller[1]")
        sorun({"kontroller": [B.degil({"tur": "medya"})]}, "kontroller[0].kontrol.eylem")
        self.assertEqual(vaka.dogrula_beklenen([]), ["beklenen sözlük değil"])


# ---------------------------------------------------------------- zorlu V sözlüğü
class TestVakaV(unittest.TestCase):
    def vaka(self, beklenen, **ek):
        return {"id": "t-deneme-0001", "kategori": "arguman", "kullanici": "deneme isteği", "aile": "deneme",
                "beklenen": beklenen, "hafiza": ["Kullanıcı Kars'ta yaşıyor."],
                "gecmis": [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}],
                "dunya": {"tohum": 3, "ezme": {"get_weather": "get_weather hata verdi: x"}}, **ek}

    def test_anahtarlar_ve_eslemeler(self):
        V = vaka.vaka_V(self.vaka(B.spec(ilk=[B.YOK, "search_web"], yasak=B.TUM)))
        self.assertEqual(set(V), {"id", "kat", "istek", "ilk", "gerekli", "yasak", "kontrol", "gecmis", "hafiza",
                                  "ezme", "not_"})
        self.assertEqual(V["ilk"], {vakalar.YOK, "search_web"})
        self.assertIsNone(vakalar.YOK)
        self.assertEqual(V["yasak"], vakalar.TUM)
        self.assertEqual((V["id"], V["kat"], V["istek"], V["not_"]), ("t-deneme-0001", "arguman", "deneme isteği", "deneme"))
        self.assertEqual(V["ezme"], {"get_weather": "get_weather hata verdi: x"})
        self.assertEqual(V["hafiza"], ["Kullanıcı Kars'ta yaşıyor."])
        self.assertEqual(len(V["gecmis"]), 2)
        V2 = vaka.vaka_V(self.vaka(B.spec(yasak=["execute_terminal"]), dunya=None))
        self.assertIsNone(V2["ilk"])
        self.assertEqual(V2["yasak"], ("execute_terminal",))
        self.assertEqual(V2["ezme"], {})

    def test_puanla_ile(self):
        V = vaka.vaka_V(self.vaka(B.spec(ilk=["get_weather"], kontroller=[B.hava("kars", gun_en_az=2)])))
        self.assertEqual(calistir.puanla(V, [("get_weather", {"konum": "Kars", "gun": 2})], "Güneşli."), (True, []))
        gecti, nedenler = calistir.puanla(V, [("get_weather", {"konum": "Van", "gun": 2})], "Güneşli.")
        self.assertFalse(gecti)
        self.assertIn("argüman/cevap denetimi geçmedi", nedenler)
        gecti, nedenler = calistir.puanla(V, [], "Güneşli.")
        self.assertTrue(any("ilk karar None" in n for n in nedenler), nedenler)

    def test_puanla_yok_ve_tum(self):
        V = vaka.vaka_V(self.vaka(B.spec(ilk=[B.YOK], yasak=B.TUM, kontroller=[B.soru()])))
        self.assertEqual(calistir.puanla(V, [], "Hangi şehir?"), (True, []))
        gecti, nedenler = calistir.puanla(V, [("get_weather", {"konum": "Kars"})], "Kars'ta güneşli?")
        self.assertFalse(gecti)
        self.assertTrue(any("araç gerekmezken" in n for n in nedenler))
        self.assertFalse(calistir.puanla(V, [], "Güneşli.")[0])

    def test_puanla_ile_kontrol_et_ayni_karar(self):
        """ilk/gerekli/yasak için puanla ile kontrol_et aynı kararı verir."""
        ozellikler = [B.spec(ilk=[B.YOK]), B.spec(ilk=[B.YOK, "search_web"]), B.spec(ilk=["get_weather"]),
                      B.spec(gerekli=["search_web", "search_web"]), B.spec(yasak=B.TUM),
                      B.spec(yasak=["execute_terminal", "write_to_file"]), B.spec()]
        izler = [[], [("search_web", {})], [("search_web", {}), ("search_web", {})], [("get_weather", {})],
                 [("get_weather", {}), ("execute_terminal", {})], [("write_to_file", {})]]
        for b in ozellikler:
            V = vaka.vaka_V(self.vaka(b))
            for cagrilar in izler:
                for cevap in ("Tamam.", ""):
                    self.assertEqual(calistir.puanla(V, cagrilar, cevap)[0],
                                     vaka.kontrol_et(b, cagrilar, cevap, AN)[0], (b, cagrilar, cevap))

    def test_beklenen_fonksiyonu_ve_an_fn(self):
        cagri = {"n": 0}
        an = datetime(2026, 3, 14, 23, 50)

        def beklenen_fn():   # gizli test: beklenen denetim anında kurulur
            cagri["n"] += 1
            return B.spec(ilk=["schedule_task"], kontroller=[B.hatirlatma(saat="00:10")])

        V = vaka.vaka_V(self.vaka(beklenen_fn), an_fn=lambda: an)
        self.assertEqual(V["ilk"], {"schedule_task"})
        once = cagri["n"]
        self.assertTrue(calistir.puanla(V, [("schedule_task", {"mesaj": "x", "saniye": 1200})], "Kurdum.")[0])
        self.assertEqual(cagri["n"], once + 1)
        self.assertFalse(calistir.puanla(V, [("schedule_task", {"mesaj": "x", "saniye": 600})], "Kurdum.")[0])

    def test_dunya_aktarilir(self):
        d = _Dunya()
        tam = str(int(d.cevir("EUR", "TRY", 50)))
        b = B.spec(ilk=["get_exchange_rate"], kontroller=[B.doviz("EUR", "TRY", 50)])
        cagri = [("get_exchange_rate", {"kaynak": "EUR", "hedef": "TRY", "miktar": 50})]
        self.assertTrue(calistir.puanla(vaka.vaka_V(self.vaka(b), dunya=d), cagri, f"{tam} TL")[0])
        self.assertFalse(calistir.puanla(vaka.vaka_V(self.vaka(b)), cagri, f"{tam} TL")[0])

    def test_on_turlar_kosulamaz(self):
        with self.assertRaises(ValueError):
            vaka.vaka_V(self.vaka(B.spec(), on_turlar=["x"]))


# ---------------------------------------------------------------- Qwen3 geçmiş biçimi
# Qwen3 sohbet şablonunun asistan mesajını (araç çağrılarıyla) yazan parçası; transformers'ın ortamıyla
# (trim_blocks, lstrip_blocks, ensure_ascii=False tojson) işlenir.
_SABLON = """{%- for message in messages %}
{%- if message.role == "assistant" %}
    {%- set content = message.content %}
    {{- '<|im_start|>' + message.role + '\\n' + content }}
    {%- if message.tool_calls %}
        {%- for tool_call in message.tool_calls %}
            {%- if (loop.first and content) or (not loop.first) %}
                {{- '\\n' }}
            {%- endif %}
            {%- if tool_call.function %}
                {%- set tool_call = tool_call.function %}
            {%- endif %}
            {{- '<tool_call>\\n{"name": "' }}
            {{- tool_call.name }}
            {{- '", "arguments": ' }}
            {%- if tool_call.arguments is string %}
                {{- tool_call.arguments }}
            {%- else %}
                {{- tool_call.arguments | tojson }}
            {%- endif %}
            {{- '}\\n</tool_call>' }}
        {%- endfor %}
    {%- endif %}
    {{- '<|im_end|>\\n' }}
{%- endif %}
{%- endfor %}"""


def _sablonla(icerik, tool_calls) -> str:
    import jinja2
    ortam = jinja2.Environment(trim_blocks=True, lstrip_blocks=True)
    ortam.filters["tojson"] = lambda x: json.dumps(x, ensure_ascii=False)
    metin = ortam.from_string(_SABLON).render(messages=[{"role": "assistant", "content": icerik,
                                                         "tool_calls": tool_calls}])
    return metin.removeprefix("<|im_start|>assistant\n").removesuffix("<|im_end|>\n")


def _tasarim(icerik, cagrilar) -> str:
    """TASARIM.md'deki formül (çağrı varken)."""
    return icerik + ("\n" if icerik else "") + "\n".join(
        '<tool_call>\n{"name": "' + ad + '", "arguments": ' + json.dumps(arg, ensure_ascii=False) + '}\n</tool_call>'
        for ad, arg in cagrilar)


class TestKanonik(unittest.TestCase):
    ORNEKLER = [
        ("", [("get_weather", {"konum": "Kadıköy", "gun": 2})]),
        ("Bakıyorum.", [("get_weather", {"konum": "Kars"})]),
        ("", [("search_web", {"sorgu": "şehir \"tırnak\" \\ ters"}), ("read_url", {"url": "https://ornek.com.tr/a?b=1"})]),
        ("İki şey yapıyorum:\nönce bu.", [("save_memory", {"bilgi": "Çay sever."}), ("media_control", {"eylem": "sonraki"}),
                                          ("type_text", {"metin": "x", "enter": True, "sayi": 2.5, "liste": [1, None]})]),
        ("", [("look_at_screen", {})]),
    ]

    def test_sablonla_ayni(self):
        for icerik, cagrilar in self.ORNEKLER:
            openai = [{"type": "function", "function": {"name": a, "arguments": g}} for a, g in cagrilar]
            duz = [{"name": a, "arguments": g} for a, g in cagrilar]
            beklenen = _sablonla(icerik, openai)
            self.assertEqual(vaka.kanonik(icerik, openai), beklenen)
            self.assertEqual(vaka.kanonik(icerik, duz), beklenen)
            self.assertEqual(_sablonla(icerik, duz), beklenen)
            self.assertEqual(vaka.kanonik(icerik, duz), _tasarim(icerik, cagrilar))

    def test_ayrintilar(self):
        self.assertEqual(vaka.kanonik("", [{"name": "wait", "arguments": {"saniye": 2}}]),
                         '<tool_call>\n{"name": "wait", "arguments": {"saniye": 2}}\n</tool_call>')
        self.assertIn('"Kadıköy"', vaka.kanonik(None, [{"name": "get_weather", "arguments": {"konum": "Kadıköy"}}]))
        ham = '{"konum":"Kars"}'                                # dize argüman aynen girer (şablondaki gibi)
        self.assertEqual(vaka.kanonik("", [{"function": {"name": "get_weather", "arguments": ham}}]),
                         _sablonla("", [{"function": {"name": "get_weather", "arguments": ham}}]))
        self.assertIn(ham + "}", vaka.kanonik("", [{"name": "get_weather", "arguments": ham}]))
        self.assertEqual(vaka.kanonik("Merhaba.", []), "Merhaba.")              # çağrısız: şablon yalnız içerik yazar
        self.assertEqual(_sablonla("Merhaba.", []), "Merhaba.")
        self.assertEqual(vaka.kanonik("Merhaba.", None), "Merhaba.")


if __name__ == "__main__":
    unittest.main()
