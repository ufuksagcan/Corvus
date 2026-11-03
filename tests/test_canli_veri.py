"""Canlı veri servisleri (canli_veri.py) ağ olmadan: yanıtlar örnek verilerle taklit edilir."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import arama_servisleri as A  # noqa: E402
import canli_veri as C  # noqa: E402


class _Yanit:
    def __init__(self, veri=None, icerik=b""):
        self._veri, self.content = veri, icerik

    def json(self):
        return self._veri

    def raise_for_status(self):
        pass


TRUNCGIL = {"Update_Date": "2026-11-01 14:40:01", "USD": {"Buying": 49.9, "Selling": 49.95, "Type": "Currency"},
            "GRA": {"Buying": 5612.3, "Selling": 5613.9, "Change": 0.4, "Type": "Gold"},
            "CEYREKALTIN": {"Buying": 9050, "Selling": 9180, "Change": -0.1, "Type": "Gold"}}
COINGECKO = {"bitcoin": {"try": 3888272, "try_24h_change": 0.64, "usd": 77869, "last_updated_at": 1793533193}}
AFAD = [
    {"eventID": "2", "location": "Kelkit (Gümüşhane)", "depth": "15.23", "magnitude": "3.2", "province": "Gümüşhane",
     "date": "2026-10-31T15:15:26"},
    {"eventID": "1", "location": "Seferihisar (İzmir)", "depth": "7.0", "magnitude": "4.1", "province": "İzmir",
     "date": "2026-10-30T09:00:00"},
]
ALADHAN = {"data": {"timings": {"Imsak": "05:52", "Fajr": "06:02", "Sunrise": "07:28", "Dhuhr": "12:53",
                                "Asr": "15:42", "Maghrib": "18:07", "Isha": "19:28"}}}
RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Yeni haftada sağanak etkili olacak</title><description>Yurt genelinde sağanak.</description>
<link>https://www.aa.com.tr/1</link><pubDate>Sun, 01 Nov 2026 13:56:28 +0300</pubDate></item>
<item><title>Sosyal medyada çocuklar için yeni dönem</title><description><![CDATA[<img src="x.jpg"/>15 yaş sınırı başladı.]]></description>
<link>https://www.trthaber.com/2</link><pubDate>Sun, 01 Nov 2026 10:12:00 +0300</pubDate></item>
</channel></rss>""".encode()


class KonuTests(unittest.TestCase):
    def test_konu_bul(self):
        beklenen = {"gram altın fiyatı": C.altin, "çeyrek altın ne kadar": C.altin, "bitcoin kaç dolar": C.kripto,
                    "kripto piyasası": C.kripto, "son depremler": C.deprem, "İzmir'de deprem mi oldu": C.deprem,
                    "istanbul akşam ezanı": C.namaz, "yarın imsak kaçta": C.namaz, "son dakika haberleri": C.haberler}
        for sorgu, fn in beklenen.items():
            self.assertIs(C.konu_bul(sorgu), fn, sorgu)
        for sorgu in ["köprünün altında ne var", "kara delik nedir", "İstanbul hava durumu", "python dersleri"]:
            self.assertIsNone(C.konu_bul(sorgu), sorgu)

    def test_il_bul_ekli_ve_kisa_adlar(self):
        self.assertEqual(C.il_bul("İzmir'de deprem"), "İzmir")
        self.assertEqual(C.il_bul("istanbul namaz vakitleri"), "İstanbul")
        self.assertEqual(C.il_bul("Urfa'da iftar"), "Şanlıurfa")
        self.assertEqual(C.il_bul("Muşta deprem"), "Muş")
        self.assertEqual(C.il_bul("son depremler"), "")

    def test_kripto_kimlikleri(self):
        self.assertEqual(C.kripto_kimlikleri("BTC ve ethereum fiyatı"), ["bitcoin", "ethereum"])
        self.assertEqual(C.kripto_kimlikleri("kripto paralar"), ["bitcoin", "ethereum"])
        self.assertEqual(C.kripto_kimlikleri("dogecoin"), ["dogecoin"])


class ServisTests(unittest.TestCase):
    def test_altin(self):
        with mock.patch.object(C.requests, "get", return_value=_Yanit(TRUNCGIL)):
            s = C.altin("gram altın")[0]
        self.assertIn("Gram altın: alış 5.612,30, satış 5.613,90 (günlük %0,40)", s["body"])
        self.assertIn("Çeyrek altın", s["body"])
        self.assertIn("2026-11-01 14:40", s["title"])

    def test_kripto(self):
        with mock.patch.object(C.requests, "get", return_value=_Yanit(COINGECKO)):
            s = C.kripto("bitcoin")[0]
        self.assertIn("1 Bitcoin (BTC) = 3.888.272,00 TL (77.869,00 $)", s["body"])

    def test_deprem_il_suzulur_ve_saat_turkiye_saatine_cevrilir(self):
        with mock.patch.object(C.requests, "get", return_value=_Yanit(AFAD)):
            s = C.deprem("İzmir deprem")[0]
        self.assertIn("İzmir ve çevresinde", s["body"])
        self.assertIn("30.10 12:00 Seferihisar (İzmir), büyüklük 4,1", s["body"])
        self.assertNotIn("Kelkit", s["body"])

    def test_afad_cokerse_kandilli(self):
        kandilli = {"result": [{"mag": 3.4, "depth": 5.3, "title": "KOMUR-KELKIT (GUMUSHANE)",
                                "date_time": "2026-11-01 14:19:05", "location_properties": {"epiCenter": {"name": "Gümüşhane"}}}]}

        def get(url, **_):
            if "afad" in url:
                raise OSError
            return _Yanit(kandilli)
        with mock.patch.object(C.requests, "get", side_effect=get):
            s = C.deprem("son depremler")[0]
        self.assertIn("Kandilli", s["title"])
        self.assertIn("01.11 14:19 KOMUR-KELKIT", s["body"])

    def test_namaz_sehirsiz_bos_sehirle_vakitler(self):
        self.assertEqual(C.namaz("akşam ezanı ne zaman"), [])
        with mock.patch.object(C.requests, "get", return_value=_Yanit(ALADHAN)) as get:
            s = C.namaz("Ankara akşam ezanı")[0]
        self.assertIn("İmsak 06:02, Güneş 07:28, Öğle 12:53, İkindi 15:42, Akşam 18:07, Yatsı 19:28", s["body"])
        self.assertEqual(get.call_args.kwargs["params"]["method"], 13)

    def test_haberler_konuya_gore_suzulur(self):
        with mock.patch.object(C.requests, "get", return_value=_Yanit(icerik=RSS)):
            hepsi = C.haberler("son dakika haberler")
            konu = C.haberler("sosyal medya haberleri")
        self.assertEqual(len(hepsi), 2)  # üç akış aynı iki haberi verir: tekilleşir
        self.assertTrue(hepsi[0]["title"].startswith("Yeni haftada sağanak"))
        self.assertEqual([h["url"] for h in konu], ["https://www.trthaber.com/2"])
        self.assertEqual(konu[0]["body"], "15 yaş sınırı başladı.")


class KriptoYedekTests(unittest.TestCase):
    def test_coingecko_sinirlanirsa_binance(self):
        import requests

        class Hata(_Yanit):
            status_code = 429

            def raise_for_status(self):
                raise requests.HTTPError("429")

        binance = [{"symbol": "BTCUSDT", "lastPrice": "77869.0", "priceChangePercent": "0.5", "closeTime": 1793533193000},
                   {"symbol": "BTCTRY", "lastPrice": "3888000.0", "priceChangePercent": "0.6", "closeTime": 1793533193000},
                   {"symbol": "USDTTRY", "lastPrice": "49.93", "priceChangePercent": "0.0", "closeTime": 1793533193000}]

        def get(url, **_):
            if "coingecko" in url:
                return Hata()
            y = _Yanit(binance)
            y.status_code, y.ok = 200, True
            return y
        with mock.patch.object(C.requests, "get", side_effect=get):
            s = C.kripto("bitcoin")[0]
        self.assertIn("Binance", s["title"])
        self.assertIn("1 Bitcoin (BTC) = 3.888.000,00 TL (77.869,00 $), son 24 saatte %0,60", s["body"])


class YolSozlukTests(unittest.TestCase):
    def test_iki_il_arasi_yol(self):
        osrm = {"code": "Ok", "routes": [{"distance": 443149.8, "duration": 16934}]}
        konum = {"İstanbul, Türkiye": (41.01, 28.97, "İstanbul"), "Ankara, Türkiye": (39.92, 32.85, "Ankara")}
        import web_services
        with mock.patch.object(web_services, "geocode", side_effect=lambda y: konum[y]), \
                mock.patch.object(C.requests, "get", return_value=_Yanit(osrm)) as get:
            s = C.yol("Ankara'dan İstanbul'a kaç saat")[0]
        self.assertIn("Ankara merkezinden İstanbul merkezine araçla yaklaşık 443 km", s["body"])
        self.assertIn("yaklaşık 4 saat 42 dakika", s["body"])
        self.assertIn("/32.85,39.92;28.97,41.01", get.call_args.args[0])
        self.assertEqual(C.yol("İstanbul arası kaç km"), [])

    def test_sozluk(self):
        tdk = [{"madde": "zemheri", "lisan": "Farsça zemherīr", "anlamlarListe": [
            {"anlam": "Kışın en soğuk dönemi", "orneklerListe": [{"ornek": "Zemheride bile..."}]},
            {"anlam": "Çok soğuk"}]}]
        with mock.patch.object(C.requests, "get", return_value=_Yanit(tdk)) as get:
            s = C.sozluk("zemheri ne demek")[0]
        self.assertEqual(get.call_args.kwargs["params"], {"ara": "zemheri"})
        self.assertEqual(s["body"], 'zemheri (Farsça zemherīr): 1. Kışın en soğuk dönemi (örnek: "Zemheride bile...") '
                                    "2. Çok soğuk")
        with mock.patch.object(C.requests, "get", return_value=_Yanit({"error": "Sonuç bulunamadı"})):
            self.assertEqual(C.sozluk("hayatın anlamı"), [])

    def test_sozluk_kelimesi(self):
        self.assertEqual(C.sozluk_kelimesi("müdahale kelimesinin anlamı"), "müdahale")
        self.assertEqual(C.sozluk_kelimesi("TDK sıla"), "sıla")
        self.assertEqual(C.sozluk_kelimesi("İnsaf ne demek"), "insaf")


class KurAraciTests(unittest.TestCase):
    def test_kripto_kur_araci_coingecko_kullanir(self):
        import web_services
        with mock.patch.object(C.requests, "get", return_value=_Yanit(COINGECKO)):
            cikti = web_services.exchange("BTC", "TRY", 0.5)
        self.assertTrue(cikti.startswith("0,5000 BTC = 1.944.136 TRY. 1 Bitcoin (BTC) = 3.888.272,00 TL"), cikti)
        self.assertIn("kaynak: CoinGecko", cikti)


class WebAramasinaEklemeTests(unittest.TestCase):
    def test_canli_veri_ilk_sonuc_olur(self):
        web = [{"title": "Altın fiyatları", "body": "eski", "url": "https://ornek.com/altin"}]
        with mock.patch.object(C.requests, "get", return_value=_Yanit(TRUNCGIL)), \
                mock.patch.object(A, "WEB_ARAYICILAR", [("DuckDuckGo", lambda *_: web)]):
            cikti = A.web_ara("gram altın fiyatı")
        self.assertTrue(cikti.startswith("Arama sonuçları:\n1. Canlı altın fiyatları"))
        self.assertIn("2. Altın fiyatları", cikti)

    def test_canli_servis_cokerse_web_sonucu_doner(self):
        web = [{"title": "T", "body": "b", "url": "u"}]
        with mock.patch.object(C.requests, "get", side_effect=OSError), \
                mock.patch.object(A, "WEB_ARAYICILAR", [("DuckDuckGo", lambda *_: web)]):
            self.assertEqual(A.web_ara("bitcoin fiyatı"), "Arama sonuçları:\n1. T\n   b\n   Kaynak: u")


if __name__ == "__main__":
    unittest.main()
