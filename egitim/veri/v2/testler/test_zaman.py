"""zaman.py: iş parçacığına özgü sabit an, modül yaması, datetime davranışının bozulmaması.

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_zaman*.py' -v
"""
import importlib.util
import sys
import threading
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ortak  # noqa: E402,F401
import zaman  # noqa: E402

AN = datetime(2026, 3, 11, 10, 0)   # çarşamba


class _SahteModul(types.ModuleType):
    """İstenen her ad boş bir sınıftır: llm_manager içe aktarılırken torch.nn.Module'dan türetir, açıklamalarda
    torch.nn.Embedding'e bakar; çalıştırılmaz."""

    def __getattr__(self, ad):
        if ad.startswith("__"):
            raise AttributeError(ad)
        setattr(self, ad, type(ad, (), {}))
        return getattr(self, ad)


def taslak_modulleri():
    """main_agent -> llm_manager torch/transformers ister. kuru.py varsa onun stub'ları; yoksa (ve gerçek torch da
    yoksa) yalnız içe aktarmaya yetecek sahteleri."""
    try:
        import kuru
    except ImportError:
        kuru = None
    if kuru is not None:
        kuru.stub_modulleri()
        return
    if "torch" in sys.modules or importlib.util.find_spec("torch") is not None:
        return
    torch, nn, F, tr = map(_SahteModul, ("torch", "torch.nn", "torch.nn.functional", "transformers"))
    torch.nn, nn.functional = nn, F
    sys.modules.update({"torch": torch, "torch.nn": nn, "torch.nn.functional": F, "transformers": tr})


class TestSabitZaman(unittest.TestCase):
    def test_sabit_yoksa_gercek_saat(self):
        once = datetime.now()
        self.assertTrue(once <= zaman.simdi() <= datetime.now())

    def test_sabit_ve_ic_ice(self):
        with zaman.sabit_zaman(AN) as an:
            self.assertEqual(an, AN)
            self.assertEqual(zaman.simdi(), AN)
            self.assertEqual(zaman.SabitDatetime.today(), AN)
            with zaman.sabit_zaman("2026-12-31T23:59"):
                self.assertEqual(zaman.simdi(), datetime(2026, 12, 31, 23, 59))
            self.assertEqual(zaman.simdi(), AN)          # iç blok önceki anı geri verdi
            with zaman.sabit_zaman(None):                # None: bu blokta gerçek saat
                self.assertNotEqual(zaman.simdi(), AN)
            self.assertEqual(zaman.simdi(), AN)
        self.assertNotEqual(zaman.simdi(), AN)

    def test_istisnada_geri_yukler(self):
        with self.assertRaises(RuntimeError):
            with zaman.sabit_zaman(AN):
                raise RuntimeError
        self.assertNotEqual(zaman.simdi(), AN)

    def test_saat_dilimi(self):
        utc = datetime(2026, 3, 11, 7, 0, tzinfo=timezone.utc)
        with zaman.sabit_zaman(utc):
            self.assertEqual(zaman.SabitDatetime.now(timezone.utc), utc)
            self.assertIsNone(zaman.simdi().tzinfo)       # naif çağrı yerel naif an verir
            self.assertEqual(zaman.simdi(), utc.astimezone().replace(tzinfo=None))
        with zaman.sabit_zaman(AN):
            self.assertEqual(zaman.SabitDatetime.now(timezone.utc), AN.astimezone(timezone.utc))

    def test_alt_sinif_ani_duz_datetime_olur(self):
        with zaman.sabit_zaman(zaman.SabitDatetime(2026, 1, 2, 3, 4)) as an:
            self.assertIs(type(an), datetime)
            self.assertEqual(an, datetime(2026, 1, 2, 3, 4))


class TestDatetimeDavranisi(unittest.TestCase):
    D = zaman.SabitDatetime

    def test_kurma_ve_sinif_yontemleri(self):
        self.assertEqual(self.D(2026, 3, 14, 9, 20), datetime(2026, 3, 14, 9, 20))
        self.assertEqual(self.D.fromisoformat("2026-03-14T09:20"), datetime(2026, 3, 14, 9, 20))
        self.assertEqual(self.D.strptime("14.03.2026 09:20", "%d.%m.%Y %H:%M"), datetime(2026, 3, 14, 9, 20))
        self.assertEqual(self.D.combine(AN.date(), AN.time()), AN)
        self.assertEqual(self.D.min, datetime.min)

    def test_isinstance_ve_aritmetik(self):
        with zaman.sabit_zaman(AN):
            simdi = self.D.now()
            self.assertIsInstance(simdi, self.D)          # now() düz datetime verse de modüldeki isinstance tutar
            self.assertIsInstance(datetime(2020, 1, 1), self.D)
            self.assertIsInstance(self.D(2020, 1, 1), datetime)
            self.assertNotIsInstance(AN.date(), self.D)
            self.assertTrue(issubclass(datetime, self.D) and issubclass(self.D, datetime))
            self.assertEqual(simdi + timedelta(days=1, minutes=5), datetime(2026, 3, 12, 10, 5))
            self.assertEqual(self.D(2026, 3, 12) - simdi, timedelta(hours=14))
            self.assertEqual(f"{simdi:%d.%m %H:%M}", "11.03 10:00")
            self.assertLess(self.D(2026, 1, 1), simdi)


class TestKur(unittest.TestCase):
    def test_varsayilan_moduller_ve_tekrar(self):
        yamanan = zaman.kur()
        self.assertTrue({"arguman_duzelt", "sahte_araclar", "vakalar"} <= set(yamanan))
        self.assertEqual(zaman.kur(), yamanan)            # tekrar çağrı aynı sonuç, iç içe sarmalama yok
        import sahte_araclar
        import vakalar
        for m in (sahte_araclar, vakalar):
            self.assertIs(m.datetime, zaman.SabitDatetime)
        with zaman.sabit_zaman(AN):
            self.assertEqual(vakalar.datetime.now(), AN)
            self.assertIn("2026-03-11", sahte_araclar.doviz("USD"))     # araç çıktısındaki tarih
            self.assertEqual(vakalar.gun_su_gune(4), 3)                  # çarşambadan cumaya 3 günlük tahmin

    def test_modul_nesnesi_ve_hatali_modul(self):
        m = types.ModuleType("deneme_mod")
        m.datetime = datetime
        self.assertEqual(zaman.kur([m]), ["deneme_mod"])
        self.assertIs(m.datetime, zaman.SabitDatetime)
        bozuk = types.ModuleType("bozuk_mod")
        import datetime as dt_modulu
        bozuk.datetime = dt_modulu                        # "import datetime" yapan modül yamanamaz
        with self.assertRaises(ValueError):
            zaman.kur([bozuk])
        with self.assertRaises(ImportError):              # açıkça istenen modül yoksa sessizce atlanmaz
            zaman.kur(["boyle_bir_modul_yok_xyz"])

    def test_arguman_duzelt_sabit_ani_kullanir(self):
        zaman.kur(["arguman_duzelt"])
        import arguman_duzelt
        with zaman.sabit_zaman(AN):                       # çarşamba: cuma için 3 günlük tahmin
            _, a, not_ = arguman_duzelt.duzelt("get_weather", {"konum": "Kars"}, "cuma kars hava")
            self.assertEqual(a["gun"], 3)
            self.assertIn("13.03", not_)
        with zaman.sabit_zaman(AN + timedelta(days=1)):   # perşembe: 2
            self.assertEqual(arguman_duzelt.duzelt("get_weather", {"konum": "Kars"}, "cuma kars hava")[1]["gun"], 2)

    def test_main_agent_sabit_ani_izler(self):
        taslak_modulleri()
        import main_agent
        self.assertIn("main_agent", zaman.kur())          # stub'lardan sonra varsayılan listeye girer
        self.assertIs(main_agent.datetime, zaman.SabitDatetime)
        with zaman.sabit_zaman(AN):
            self.assertEqual(main_agent.datetime.now(), AN)
        self.assertNotEqual(main_agent.datetime.now(), AN)


class TestIsParcacigi(unittest.TestCase):
    def test_iki_is_parcacigi_kendi_anini_gorur(self):
        zaman.kur(["vakalar"])
        import vakalar
        anlar = [datetime(2026, 1, 5, 8, 0), datetime(2026, 7, 20, 22, 45)]
        engel = threading.Barrier(2)
        gorulen, hatalar = {}, []

        def calis(j):
            try:
                with zaman.sabit_zaman(anlar[j]):
                    engel.wait(5)                          # ikisi de aynı anda kendi bloğunda
                    gorulen[j] = [vakalar.datetime.now() for _ in range(200)]
                    engel.wait(5)
                gorulen[f"{j}-sonra"] = zaman.simdi()
            except Exception as e:  # noqa: BLE001  (iş parçacığındaki hata ana testte görünsün)
                hatalar.append(e)

        isler = [threading.Thread(target=calis, args=(j,)) for j in range(2)]
        for t in isler:
            t.start()
        with zaman.sabit_zaman(datetime(2000, 1, 1)):     # ana iş parçacığının anı onlara karışmaz
            for t in isler:
                t.join(10)
            self.assertEqual(zaman.simdi(), datetime(2000, 1, 1))
        self.assertEqual(hatalar, [])
        for j in range(2):
            self.assertEqual(set(gorulen[j]), {anlar[j]})
            self.assertNotIn(gorulen[f"{j}-sonra"], anlar)


if __name__ == "__main__":
    unittest.main()
