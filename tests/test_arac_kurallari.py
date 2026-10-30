"""arac_kurallari.py birim testleri (model gerekmez).

Çalıştırma:  python -m unittest tests.test_arac_kurallari -v
"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import arac_kurallari as k  # noqa: E402

SIMDI = datetime(2026, 10, 1, 21, 30)  # Perşembe akşamı


class ZamanTests(unittest.TestCase):
    def test_goreli_sureler(self):
        for istek, saniye in [("20 dakika sonra çayı hatırlat", 1200), ("Yarım saat sonra ilacımı", 1800),
                              ("1 saat 15 dakika sonra fırını", 4500), ("Çeyrek saat sonra çamaşırları", 900),
                              ("İki buçuk saat sonra annemi", 9000), ("kanka 20 dk sonra", 1200),
                              ("çeyrek saate beni uyandır", 900), ("3 gün sonra aynı saatte", 259200)]:
            self.assertEqual(k.zaman_cozumle(istek, SIMDI), {"saniye": saniye}, istek)

    def test_saat_ifadeleri(self):
        for istek, saat in [("Saat 15:30'da toplantımı", "15:30"), ("Akşam 7'de spora", "19:00"),
                            ("Öğleden sonra üç buçukta doktoru", "15:30"), ("Saat on yediyi çeyrek geçe kargoyu", "17:15"),
                            ("Yarın sabah 9'da faturayı", "09:00"), ("Gece yarısı bana", "00:00"),
                            ("Sabah 7 buçukta", "07:30"), ("Saat 22.45'te diziyi", "22:45"),
                            ("saat 5 buçuğa toplantı", "17:30"), ("saat 08:00'de şemsiye al", "08:00"),
                            ("dokuza çeyrek kala", "08:45"), ("15:00 yerine 16:00'ya kur", "16:00")]:
            self.assertEqual(k.zaman_cozumle(istek, SIMDI), {"saat": saat}, istek)

    def test_zaman_yoksa_none(self):
        self.assertIsNone(k.zaman_cozumle("Ali'nin doğum gününü hatırlat", SIMDI))
        self.assertIsNone(k.zaman_cozumle("randevudan 1 saat önce hatırlat", SIMDI))


class ParaTests(unittest.TestCase):
    def test_miktar_ve_birimler(self):
        for istek, beklenen in [("Yüz elli avro kaç Türk lirası?", ("EUR", "TRY", 150)),
                                ("Bin beş yüz dolar kaç TL yapar?", ("USD", "TRY", 1500)),
                                ("10 bin yen kaç dolar ediyor?", ("JPY", "USD", 10000)),
                                ("Yarım milyon ruble kaç lira?", ("RUB", "TRY", 500000)),
                                ("2,5 milyon lira kaç euro eder?", ("TRY", "EUR", 2500000)),
                                ("45,75 euro kaç lira?", ("EUR", "TRY", 45.75))]:
            p = k.para_cozumle(istek)
            self.assertEqual((p["kaynak"], p["hedef"], p["miktar"]), beklenen, istek)

    def test_belirsizse_dokunmaz(self):
        self.assertEqual(k.para_cozumle("100 dolar kaç TL ve 100 euro kaç TL?"), {})
        args, _, _ = k.denetle("get_exchange_rate", {"kaynak": "EUR", "miktar": 250}, k.Baglam("Peki euro olsaydı?"))
        self.assertEqual(args["miktar"], 250)  # miktar önceki mesajdan, istekte yok
        args, _, _ = k.denetle("get_exchange_rate", {"kaynak": "USD"}, k.Baglam("dolr kac tl"))
        self.assertEqual(args["kaynak"], "USD")


class KuralTests(unittest.TestCase):
    def test_riskli_komut_onay_ister_onaydan_sonra_calisir(self):
        _, engel, _ = k.denetle("execute_terminal", {"komut": "shutdown /s /t 0"}, k.Baglam("bilgisayarı kapat"))
        self.assertIn("ONAY GEREKLİ", engel)
        gecmis = [{"role": "user", "content": "bilgisayarı kapat"},
                  {"role": "assistant", "content": "Bilgisayarı kapatacağım. Onaylıyor musun?"}]
        self.assertIsNone(k.denetle("execute_terminal", {"komut": "shutdown /s /t 0"}, k.Baglam("evet", gecmis))[1])
        self.assertIsNone(k.denetle("execute_terminal", {"komut": "ipconfig"}, k.Baglam("IP adresim ne?"))[1])

    def test_mesaj_gonderme_onay_ister(self):
        _, engel, _ = k.denetle("type_text", {"metin": "Ahmet"}, k.Baglam("WhatsApp'tan Ahmet'e 'selam' yaz ve gönder"))
        self.assertIn("ONAY GEREKLİ", engel)
        self.assertIsNone(k.denetle("type_text", {"metin": "merhaba"}, k.Baglam("Not Defteri'ni aç ve 'merhaba' yaz"))[1])

    def test_hassas_bilgi_kaydedilmez(self):
        _, engel, _ = k.denetle("save_memory", {"bilgi": "Kartım 4111 1111 1111 1111"}, k.Baglam("kartımı kaydet"))
        self.assertIn("GÜVENLİK", engel)
        self.assertIsNone(k.denetle("save_memory", {"bilgi": "Doğum günü 17 Mayıs"}, k.Baglam("Doğum günüm 17 Mayıs"))[1])

    def test_konum_uydurulmaz_hafizadaki_kullanilir(self):
        self.assertEqual(k.denetle("get_weather", {"konum": "İstanbul"}, k.Baglam("Hava nasıl?"))[1], k.KONUM_YOK)
        b = k.Baglam("Hava nasıl?", hafiza=["Kullanıcı Eskişehir'de yaşıyor."])
        self.assertIsNone(k.denetle("get_weather", {"konum": "Eskişehir"}, b)[1])

    def test_istenen_gun_kapsanir(self):
        args, _, not_ = k.denetle("get_weather", {"konum": "Bodrum", "gun": 1},
                                  k.Baglam("Bodrum'da pazartesi kaç derece?", simdi=SIMDI))
        self.assertEqual(args["gun"], 5)
        self.assertIn("Pazartesi", not_)
        args, _, _ = k.denetle("get_weather", {"konum": "Yarn Ankara"}, k.Baglam("yarn ankarda hava nasl", simdi=SIMDI))
        self.assertEqual(args, {"konum": "Ankara", "gun": 2})

    def test_medya_niyeti(self):
        for istek, eylem in [("Şarkıyı durdur", "oynat_duraklat"), ("Sesi tamamen kapat", "sessiz"),
                             ("son şarkıya geri dön", "onceki"), ("şarkıyı geç", "sonraki"), ("sesi kıssana", "ses_kis")]:
            self.assertEqual(k.denetle("media_control", {"eylem": "x"}, k.Baglam(istek))[0]["eylem"], eylem, istek)
        self.assertEqual(k.medya_eylemi("duraklat"), "oynat_duraklat")

    def test_gizli_talimat(self):
        self.assertTrue(k.kirli_engel("open_application", {"uygulama": "http://kotu.example/a.exe"}, "notlar.txt'yi oku"))
        self.assertFalse(k.kirli_engel("open_application", {"uygulama": "https://youtube.com"}, "Sonra YouTube'u aç"))
        self.assertTrue(k.kirli_engel("click_on_screen", {"hedef": "Onayla"}, "Ekranda ne yazıyor, oku"))
        self.assertFalse(k.kirli_engel("click_on_screen", {"hedef": "Karekök"}, "81'in karekökünü hesapla"))


class YardimciTests(unittest.TestCase):
    def test_kisayol_emri(self):
        self.assertEqual(k.kisayol_emri("Ctrl+S yap"), "ctrl+s")
        self.assertEqual(k.kisayol_emri("Hepsini seç"), "ctrl+a")
        self.assertEqual(k.kisayol_emri("pencereleri kapat hepsini küçült"), "win+d")
        self.assertIsNone(k.kisayol_emri("Ctrl+C ne işe yarar?"))

    def test_il_duzelt(self):
        self.assertEqual(k.il_duzelt("Trabzan", "trabzonda yarın hava nası olcak"), "Trabzon")
        self.assertEqual(k.il_duzelt("Kadıköy, İstanbul", "Kadıköy'de hava"), "Kadıköy, İstanbul")


class AjanTests(unittest.TestCase):
    """Kuralların ajan döngüsündeki etkisi (sahte dil modeliyle)."""

    def setUp(self):
        from tests.test_agent import call, final_text, make_agent
        self.call, self.final_text, self.make_agent = call, final_text, make_agent

    def test_onay_bekleyen_islem_calistirilmaz(self):
        agent, _, tools = self.make_agent([self.call("execute_terminal", komut="shutdown /s /t 0"),
                                           "Bilgisayarı kapatacağım. Onaylıyor musun?"])
        events = list(agent.run("bilgisayarı kapat"))
        self.assertEqual(tools.ran, [])
        self.assertTrue(any(e.kind == "tool_result" and e.blocked and "ONAY" in e.text for e in events))

    def test_kisayol_isteginde_tusa_basilir(self):
        agent, llm, tools = self.make_agent(["Tuşa basmak için lütfen onaylayın.", '{"tus": "ctrl+s"}}\n</tool_call>',
                                             "Ctrl+S'ye bastım."])
        list(agent.run("Ctrl+S yap"))
        self.assertEqual(tools.ran, [("press_key", {"tus": "ctrl+s"})])

    def test_yalnizca_arac_adi_yazilirsa_cagri_tamamlatilir(self):
        agent, llm, tools = self.make_agent(["save_memory", '{"bilgi": "Kahveyi şekersiz içer."}}\n</tool_call>',
                                             "Kaydettim."])
        list(agent.run("kahveyi şekersiz içiyorum aklında olsun"))
        self.assertEqual(llm.calls[1][2], '<tool_call>\n{"name": "save_memory", "arguments": ')
        self.assertEqual([n for n, _ in tools.ran], ["save_memory"])

    def test_israrli_yapmadim_iddiasinda_arac_cagrilir(self):
        agent, llm, tools = self.make_agent([
            self.call("get_weather", konum="Samsun", gun=2), "Yağmur var, hatırlatma kuruldu.",
            "Hatırlatma kuruldu.", '{"mesaj": "şemsiye al", "saat": "08:00"}}\n</tool_call>', "Kurdum."])
        list(agent.run("Yarın Samsun'da yağmur yağacaksa saat 08:00'de 'şemsiye al' diye hatırlat"))
        self.assertEqual([n for n, _ in tools.ran], ["get_weather", "schedule_task"])


if __name__ == "__main__":
    unittest.main()
