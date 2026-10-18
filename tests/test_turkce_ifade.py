"""turkce_ifade.py testleri. Eğitim verisindeki argümanlar bu koddan geldiği için bir hata binlerce örneğe yayılır.

    python -m unittest tests/test_turkce_ifade.py
"""
import sys
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from turkce_ifade import (gun_ofseti, gun_sayisi, hatirlatma_zamani, para_coz, saat_coz, sayi_coz,  # noqa: E402
                          sure_coz, yer_coz)

SIMDI = datetime(2026, 10, 1, 21, 47)  # Perşembe


class Sayi(unittest.TestCase):
    def test_sayilar(self):
        for metin, beklenen in [("bin beş yüz", 1500), ("yüz elli", 150), ("10 bin", 10_000), ("yarım milyon", 500_000),
                                ("2,5 milyon", 2_500_000), ("45,75", 45.75), ("çeyrek milyon", 250_000),
                                ("1.500", 1500), ("on iki", 12), ("kedi", None)]:
            self.assertEqual(sayi_coz(metin), beklenen, metin)


class Saat(unittest.TestCase):
    def test_sureler(self):
        for metin, beklenen in [("üç saat sonra", 10800), ("yarım saat içinde", 1800), ("1 saat 15 dakika sonra", 4500),
                                ("çeyrek saat sonra", 900), ("iki buçuk saat sonra", 9000), ("90 dakika sonra", 5400),
                                ("45 saniye sonra", 45)]:
            self.assertEqual(sure_coz(metin), beklenen, metin)

    def test_saatler(self):
        for metin, beklenen in [("sabah beşte", (5, 0, "kesin")), ("akşam saat beşe", (17, 0, "kesin")),
                                ("öğleden sonra üç buçukta", (15, 30, "kesin")),
                                ("on yediyi çeyrek geçe", (17, 15, "kesin")), ("gece yarısı", (0, 0, "kesin")),
                                ("sabah 7 buçukta", (7, 30, "kesin")), ("22.45'te", (22, 45, "kesin")),
                                ("15:30'da", (15, 30, "kesin")), ("akşam 7'de", (19, 0, "kesin")),
                                ("gece on birde", (23, 0, "kesin")), ("beşe çeyrek kala", (4, 45, "belirsiz")),
                                ("dokuzda", (9, 0, "belirsiz")), ("5 buçuğa", (5, 30, "belirsiz"))]:
            self.assertEqual(saat_coz(metin), beklenen, metin)

    def test_hatirlatma(self):
        self.assertEqual(hatirlatma_zamani(None, "üç saat sonra", SIMDI), (datetime(2026, 10, 2, 0, 47), "saniye"))
        self.assertEqual(hatirlatma_zamani("yarın", "sabah dokuzda", SIMDI), (datetime(2026, 10, 2, 9, 0), "saat"))
        self.assertEqual(hatirlatma_zamani("3 gün sonra", "aynı saatte", SIMDI), (datetime(2026, 10, 4, 21, 47), "saniye"))
        self.assertEqual(hatirlatma_zamani("pazartesi", "sabah dokuzda", SIMDI)[1], "saniye")
        self.assertIsNone(hatirlatma_zamani("bugün", "öğleden sonra birde", SIMDI))  # geçmiş: sorulmalı
        self.assertIsNone(hatirlatma_zamani("yarın", None, SIMDI))  # saat yok: sorulmalı


class Tarih(unittest.TestCase):
    def test_gun(self):
        for metin, ofset in [("yarın", 1), ("öbür gün", 2), ("pazartesi", 4), ("bugün", 0), ("cuma", 1),
                             ("bu cumartesi", 2), ("3 gün sonra", 3), ("yarın sabah", 1), ("bu akşam", 0),
                             ("gelecek salı", None)]:
            self.assertEqual(gun_ofseti(metin, SIMDI), ofset, metin)

    def test_gun_sayisi(self):
        # get_weather 'gun' = kaç günlük tahmin; hedef günü kapsamalı
        self.assertEqual(gun_sayisi(gun_ofseti("yarın", SIMDI)), 2)
        self.assertEqual(gun_sayisi(gun_ofseti("hafta sonu", SIMDI)), 4)
        self.assertIsNone(gun_sayisi(9))


class YerPara(unittest.TestCase):
    def test_yer(self):
        for metin, beklenen in [("izmir'de", "İzmir"), ("adanaya", "Adana"), ("kadıköy istanbul", "Kadıköy, İstanbul"),
                                ("new york'ta", "New York"), ("londrada", "Londra"), ("istanbul'un", "İstanbul"),
                                ("evde", None), ("sana", None), ("new", None), ("san francisco'da", "San Francisco")]:
            self.assertEqual(yer_coz(metin), beklenen, metin)

    def test_para(self):
        for metin, beklenen in [("dolar", "USD"), ("abd doları", "USD"), ("euroyu", "EUR"), ("tl", "TRY"),
                                ("hint rupisi", "INR"), ("singapur doları", "SGD"), ("türk lirası", "TRY"),
                                ("bitcoin", None)]:
            self.assertEqual(para_coz(metin), beklenen, metin)


if __name__ == "__main__":
    unittest.main()
