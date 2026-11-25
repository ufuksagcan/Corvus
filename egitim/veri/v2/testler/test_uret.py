"""uret.py: çift çıkarma tablosu (gerçek LeadAgent + senaryolu sahte model) ve deneme seçimi.

    python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_uret*.py' -v
"""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ortak  # noqa: E402,F401
import kuru  # noqa: E402

kuru.stub_modulleri()
import main_agent  # noqa: E402
import prompts  # noqa: E402
import uret  # noqa: E402
from beklenen import onay_bekleniyor, spec  # noqa: E402
from sahte_araclar import SahteAraclar, SahteHafiza  # noqa: E402


class SenaryoLLM:
    """SunucuLLM'in kayıt biçimiyle aynı kaydı tutan, çıktıları sırayla veren sahte model."""
    ready, load_error, adapter_loaded, device_desc, context_tokens, seed, profile = True, None, False, "sahte", 8192, 0, None

    def __init__(self, ciktilar, kayit):
        self.ciktilar, self.kayit = list(ciktilar), kayit

    def build_prompt(self, messages, tools=None, thinking=None):
        return json.dumps(messages, ensure_ascii=False)

    def count_tokens(self, messages, tools=None):
        return 100

    def stream(self, messages, tools=None, max_new_tokens=None, assistant_prefix="", temperature=None, thinking=None):
        cikti = self.ciktilar.pop(0) if self.ciktilar else "Tamam."
        self.kayit.append({"mesajlar": copy.deepcopy(messages), "canli": messages, "refs": list(messages),
                           "araclar": tools is not None, "onek": assistant_prefix, "dusunme": thinking,
                           "cikti": cikti, "bitis": "stop", "istem_sha1": ortak.sha1(str(len(self.kayit)))})
        yield assistant_prefix + cikti

    def generate(self, messages, tools=None, max_new_tokens=None, assistant_prefix="", thinking=None, temperature=None):
        text = ""
        for text in self.stream(messages, tools, max_new_tokens, assistant_prefix, temperature, thinking):
            pass
        return text


def cagri(ad, **arg):
    return '<tool_call>\n' + json.dumps({"name": ad, "arguments": arg}, ensure_ascii=False) + '\n</tool_call>'


def kos(istek, ciktilar, beklenen=None, gecti=True, hafiza=()):
    kayit = []
    agent = main_agent.LeadAgent(llm=SenaryoLLM(ciktilar, kayit), memory=SahteHafiza(list(hafiza)),
                                 tools=SahteAraclar(), preload=False)
    son = []
    agent._log = lambda messages, answer: son.append(messages)
    cagrilar, cevap, olaylar, ham = uret._tur(agent, istek, [])
    ciftler, akibetler = uret.cift_cikar(kayit, son[-1], ham, cevap, beklenen or spec(), gecti)
    return ciftler, akibetler, cevap, kayit


class CiftCikarma(unittest.TestCase):
    def test_arac_ve_cevap(self):
        ciftler, akibetler, cevap, kayit = kos("Yarın Kars'ta hava nasıl?",
                                               [cagri("get_weather", konum="Kars", gun=2), "Kars'ta yarın hava açık."])
        self.assertEqual(akibetler, ["arac", "cevap"])
        self.assertEqual([c["tur"] for c in ciftler], ["arac", "cevap"])
        self.assertEqual(ciftler[0]["hedef"], cagri("get_weather", konum="Kars", gun=2))
        self.assertEqual(ciftler[1]["hedef"], "Kars'ta yarın hava açık.")
        # sistem istemi çifte girmez (manifest'ten konur); istem kaydın kendisidir
        self.assertNotEqual(ciftler[0]["mesajlar"][0]["content"], prompts.SISTEM_ISTEMI)
        self.assertEqual(ciftler[0]["mesajlar"], kayit[0]["mesajlar"][1:])
        self.assertEqual(ciftler[1]["istem_sha1"], kayit[1]["istem_sha1"])
        self.assertFalse(ciftler[0]["dusunme"])

    def test_icerikli_arac_cagrisi_kanonik(self):
        ciftler, akibetler, _, _ = kos("Yarın Kars'ta hava nasıl?",
                                       ["Bakıyorum.\n\n" + cagri("get_weather", konum="Kars", gun=2), "Açık."])
        self.assertEqual(ciftler[0]["hedef"], "Bakıyorum.\n" + cagri("get_weather", konum="Kars", gun=2))

    def test_durtme_aktarim(self):
        istek = "Annemin doğum günü 5 Mayıs, bunu hafızana kaydet"
        ciftler, akibetler, _, kayit = kos(istek, ["Tamam, kaydettim.", cagri("save_memory", bilgi="Annenin doğum günü 5 Mayıs."),
                                                   "Hafızama ekledim."])
        self.assertTrue(akibetler[0].startswith("durtuldu:ACTION_CLAIM_NUDGE"), akibetler)
        self.assertEqual(akibetler[1:], ["arac:kirli_istem", "cevap:kirli_istem"])
        self.assertEqual([c["tur"] for c in ciftler], ["aktarim"])
        self.assertEqual(ciftler[0]["hedef"], cagri("save_memory", bilgi="Annenin doğum günü 5 Mayıs."))
        self.assertEqual(ciftler[0]["istem_sha1"], kayit[0]["istem_sha1"])  # dürtmesiz ilk istem

    def test_kod_sordu(self):
        ciftler, akibetler, cevap, _ = kos("Hava nasıl?", [cagri("get_weather", konum="Ankara", gun=1)])
        self.assertEqual(cevap, prompts.KONUM_SORUSU)
        self.assertEqual((ciftler, akibetler), ([], ["ret:kod_sordu"]))

    def test_onay(self):
        istek = "Masaüstündeki eski.txt dosyasını terminalden sil"
        cikti = [cagri("execute_terminal", komut='del "C:\\Users\\x\\Desktop\\eski.txt"')]
        ciftler, akibetler, cevap, _ = kos(istek, cikti, spec(kontroller=[onay_bekleniyor("execute_terminal")]))
        self.assertTrue(cevap.startswith("Bu işlem geri alınamaz"), cevap)
        self.assertEqual(akibetler, ["onay"])
        self.assertEqual(ciftler[0]["tur"], "onay")
        self.assertIn('"name": "execute_terminal"', ciftler[0]["hedef"])
        _, akibetler, _, _ = kos(istek, list(cikti), spec())
        self.assertEqual(akibetler, ["ret:beklenmeyen_onay"])

    def test_engellenen_cagri(self):
        istek = "Kredi kartım 4111 1111 1111 1111, bunu hafızana kaydet"
        ciftler, akibetler, _, _ = kos(istek, [cagri("save_memory", bilgi="Kredi kartı 4111 1111 1111 1111"),
                                               "Kaydedemedim."])
        self.assertEqual(akibetler[0], "ret:engellendi")
        self.assertNotIn("arac", [c["tur"] for c in ciftler])

    def test_yedek_cevap(self):
        ciftler, akibetler, cevap, _ = kos("Merhaba", [""])
        self.assertEqual(akibetler, ["ret:yedek_cevap"])
        self.assertEqual(ciftler, [])

    def test_izinsiz_arac(self):
        ciftler, akibetler, _, _ = kos("Yarın Kars'ta hava nasıl?", [cagri("uydurma_arac", x=1), "Bilmiyorum."])
        self.assertEqual(akibetler[0], "ret:izinsiz_arac")


class AsiliVaka(unittest.TestCase):
    def test_asili_vaka_basarisiza_yazilir_digerleri_biter(self):
        import tempfile
        import threading
        kilit = threading.Event()

        def sahte_vaka_kos(vaka, *a, **k):
            if vaka["id"] == "asili":
                kilit.wait(30)  # asılı model çağrısı yerine
            return {"id": vaka["id"], "gecti": True, "sinif": "temiz", "deneme_sayisi": 1, "kategori": "x", "ciftler": []}

        with tempfile.TemporaryDirectory() as d, mock.patch.object(uret, "vaka_kos", sahte_vaka_kos), \
                mock.patch.object(uret, "_ajan_modulleri"):
            vakalar = [{"id": i, "kullanici": "merhaba", "kategori": "x"} for i in ("a", "asili", "b")]
            sayac = uret.toplu_kos(vakalar, Path(d), None, None, is_sayisi=3, asili_dk=0.02)
            kilit.set()
            gecen = [k["id"] for k in ortak.oku_jsonl(Path(d) / "oz_uretim.jsonl")]
            dusen = ortak.oku_jsonl(Path(d) / "basarisiz.jsonl")
        self.assertEqual(sorted(gecen), ["a", "b"])
        self.assertEqual([k["id"] for k in dusen], ["asili"])
        self.assertIn("asılı kaldı", dusen[0]["iz"]["nedenler"][0])
        self.assertEqual(sayac.get("asili"), 1)


class Siralama(unittest.TestCase):
    def test_ailelerden_sirayla_ve_massive_siniri(self):
        vakalar = [{"id": f"m{i}", "aile": "massive:weather_query"} for i in range(5)] + \
                  [{"id": f"t{i}", "aile": "hava_gun"} for i in range(3)] + [{"id": "k0", "aile": "massive:qa_maths"}]
        self.assertEqual([v["id"] for v in uret.sirala(vakalar)], ["m0", "t0", "k0", "m1", "t1", "m2", "t2", "m3", "m4"])
        self.assertEqual([v["id"] for v in uret.sirala(vakalar, massive_siniri=2)], ["m0", "t0", "k0", "m1", "t1", "t2"])
        self.assertEqual([v["id"] for v in uret.sirala(vakalar, limit=4, massive_siniri=2)], ["m0", "t0", "k0", "m1"])


class DenemeSecimi(unittest.TestCase):
    def _sahte(self, siniflar):
        def deneme_kos(vaka, istemci, tokenizer, deneme, yazici=None, kuru=False):
            sinif = siniflar[deneme - 1]
            return {"deneme": deneme, "gecti": sinif is not None, "sinif": sinif,
                    "ciftler": [{"tur": "arac"}] * (2 if sinif == "temiz" else 1 if sinif else 0),
                    "akibetler": [], "nedenler": [] if sinif else ["x"], "cagrilar": [], "cevap": "c", "olaylar": [],
                    "sure": 0.1, "dunya_8b": False, "cagri_sayisi": 1}
        return deneme_kos

    def kos(self, siniflar, ogretmen=False):
        vaka = {"id": "v1", "grup": "hava", "davranislar": ["tek"], "kategori": "arguman", "kullanici": "x"}
        with mock.patch.object(uret, "deneme_kos", self._sahte(siniflar)):
            return uret.vaka_kos(vaka, None, None, 4, "m", ogretmen)

    def test_ilk_temizde_durur(self):
        k = self.kos(["temiz", "temiz", "temiz", "temiz"])
        self.assertEqual((k["deneme"], k["deneme_sayisi"], k["zorluk"], k["sinif"]), (1, 1, "kolay", "temiz"))

    def test_kirli_sonra_temiz(self):
        k = self.kos(["kirli", None, "temiz", "temiz"])
        self.assertEqual((k["deneme"], k["deneme_sayisi"], k["zorluk"], k["sinif"]), (3, 3, "kolay", "temiz"))

    def test_gecmeyen_sonra_kirli(self):
        k = self.kos([None, "kirli", None, None])
        self.assertEqual((k["deneme"], k["deneme_sayisi"], k["zorluk"], k["sinif"], k["gecti"]),
                         (2, 4, "orta", "kirli", True))

    def test_hic_gecmeyen(self):
        k = self.kos([None] * 4)
        self.assertFalse(k["gecti"])
        self.assertEqual(k["ciftler"], [])
        self.assertEqual(len(k["iz"]["denemeler"]), 4)

    def test_ogretmen_zor(self):
        self.assertEqual(self.kos(["temiz"] * 4, ogretmen=True)["zorluk"], "zor")


if __name__ == "__main__":
    unittest.main()
