"""Derin araştırma (derin_arastirma.py): adımlar sahte model ve sahte araçlarla."""
import os
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import derin_arastirma as D  # noqa: E402
from test_agent import FakeLLM, FakeTools, make_agent  # noqa: E402

WEB = ("Arama sonuçları:\n"
       "1. Kara delik - Vikipedi\n   Kara delik, kütleçekimi...\n   Kaynak: https://tr.wikipedia.org/wiki/Kara_delik\n"
       "2. Kara delik videosu\n   izle\n   Kaynak: https://www.youtube.com/watch?v=1\n"
       "3. Kara Delik Nedir? - Evrim Ağacı\n   Kara delikler yıldızların...\n   Kaynak: https://evrimagaci.org/kara-delik")
PAPERS = ("Literatür sonuçları (kaynak: OpenAlex, 'black holes'):\n"
          "1. Black hole explosions? (1974)\n   Yazarlar: S. W. Hawking | Yayın yeri: Nature | Atıf: 9000\n"
          "   Özet: Quantum effects make black holes emit radiation.\n   Bağlantı: https://doi.org/10.1038/248030a0")
SAYFA = ("Giriş menüsü. " * 30 + "Kara delik, kütleçekiminin ışığın bile kaçamayacağı kadar güçlü olduğu bölgedir. "
         "Kara delikler büyük yıldızların çökmesiyle oluşur. Olay ufku kara deliğin sınırıdır. " + "Reklam. " * 40)


class AlgilamaTests(unittest.TestCase):
    def test_istek_mi(self):
        for istek in ["Kara delikler hakkında detaylı bir araştırma yap", "yapay zeka üzerine kapsamlı bir rapor hazırla",
                      "iklim değişikliği ile ilgili derinlemesine araştırma yapar mısın", "Detaylı bilgi ver: Osmanlı ekonomisi"]:
            self.assertTrue(D.istek_mi(istek), istek)
        for istek in ["kara delik nedir", "uzun bir yol", "Bugün hava nasıl?", "makale bul"]:
            self.assertFalse(D.istek_mi(istek), istek)

    def test_konu_cikar(self):
        self.assertEqual(D.konu_cikar("Kara delikler hakkında detaylı bir araştırma yap"), "Kara delikler")
        self.assertEqual(D.konu_cikar("Bana iklim değişikliği ile ilgili derinlemesine araştırma yapar mısın?"),
                         "iklim değişikliği")

    def test_sonuc_ayristirma_ve_secim(self):
        sonuclar = D.web_sonuclari(WEB)
        self.assertEqual([s["url"] for s in sonuclar][0], "https://tr.wikipedia.org/wiki/Kara_delik")
        secilen = D.secili_sayfalar([sonuclar, sonuclar])  # aynı sayfa iki sorguda: bir kez; video atılır
        self.assertEqual([s["url"] for s in secilen],
                         ["https://tr.wikipedia.org/wiki/Kara_delik", "https://evrimagaci.org/kara-delik"])
        self.assertEqual(D.yayinlar(PAPERS)[0]["url"], "https://doi.org/10.1038/248030a0")

    def test_model_sorgu_satirlari_temizlenir(self):
        # Kaggle'da gerçek modelin yazdığı satırlar
        self.assertEqual(D.temiz_sorgu("**#1: Kara deliklerin temel tanımı ve işleyişi**"), "")
        self.assertEqual(D.temiz_sorgu('Arama sorgusu:* "Kara deliklerin tanımı ve nasıl işledikleri'),
                         "Kara deliklerin tanımı ve nasıl işledikleri")
        self.assertEqual(D.temiz_sorgu("Açıklama:* Bu sorgu, kara deliklerin nedir"), "")
        self.assertEqual(D.temiz_sorgu("2. kara delik son gözlemler"), "kara delik son gözlemler")
        self.assertEqual(D.temiz_sorgu("Yapay zekanın eğitime etkileri nedir ve nasıl işler?"),
                         "Yapay zekanın eğitime etkileri nedir ve nasıl işler?")

    def test_ilgili_parcalar_menuyu_atar(self):
        parca = D.ilgili_parcalar(SAYFA, "Kara delikler", [])
        self.assertIn("Olay ufku", parca)
        self.assertNotIn("Reklam. Reklam. Reklam. Reklam. Reklam. Reklam.", parca)


class AkisTests(unittest.TestCase):
    def test_arama_okuma_not_rapor_kaynakca(self):
        llm = FakeLLM(["kara delik nedir\nkara delik son gözlemler",
                       "- Kara delikten ışık kaçamaz.", "- Büyük yıldızlar çöker.",
                       "Kara delikler ışığın kaçamadığı bölgelerdir [1].\n## Sonuç\nÖzetle... [3]"])
        tools = FakeTools({"search_web": WEB, "search_papers": PAPERS, "read_url": SAYFA})
        olaylar = list(D.arastir("Kara delikler hakkında detaylı bir araştırma yap", tools, llm, threading.Event(),
                                 _Olay))
        adlar = [a for a, _ in tools.ran]
        self.assertEqual(adlar.count("search_web"), 4)  # konu + modelin iki sorgusu + bir yedek
        self.assertEqual(adlar.count("read_url"), 2)
        self.assertIn("search_papers", adlar)
        son = olaylar[-1]
        self.assertEqual(son.kind, "final")
        self.assertIn("ışığın kaçamadığı bölgelerdir [1]", son.text)
        self.assertIn("## Kaynaklar\n1. [Kara delik - Vikipedi](https://tr.wikipedia.org/wiki/Kara_delik)", son.text)
        self.assertIn("3. [Black hole explosions? (1974)](https://doi.org/10.1038/248030a0)", son.text)
        rapor_istemi = llm.calls[-1][0][1]["content"]
        self.assertIn("[3] Bilimsel yayın: Black hole explosions?", rapor_istemi)

    def test_ilgisiz_sayfa_kaynakcaya_girmez(self):
        llm = FakeLLM(["", "İLGİSİZ", "- Büyük yıldızlar çöker.", "Rapor [1]"])
        tools = FakeTools({"search_web": WEB, "search_papers": "Literatür sonuçları yok.", "read_url": SAYFA})
        son = list(D.arastir("kara delik hakkında detaylı araştırma", tools, llm, threading.Event(), _Olay))[-1]
        self.assertNotIn("Vikipedi", son.text)
        self.assertIn("1. [Kara Delik Nedir? - Evrim Ağacı]", son.text)

    def test_zamir_onceki_mesajdan_konu_alir(self):
        llm = FakeLLM([""])
        tools = FakeTools({"search_web": "Arama sonuç döndürmedi.", "search_papers": "", "read_url": ""})
        list(D.arastir("bunu detaylı araştır", tools, llm, threading.Event(), _Olay, onceki="Kuantum bilgisayarlar nedir?"))
        self.assertEqual(tools.ran[0], ("search_web", {"sorgu": "Kuantum bilgisayarlar nedir"}))

    def test_ajan_istegi_derin_arastirmaya_yonlendirir(self):
        agent, llm, tools = make_agent(["", "- not", "- not", "Rapor [1]"],
                                       tool_results={"search_web": WEB, "search_papers": PAPERS, "read_url": SAYFA})
        olaylar = list(agent.run("Kara delikler hakkında kapsamlı bir rapor hazırla"))
        self.assertTrue(olaylar[-1].text.startswith("Rapor [1]"))
        self.assertIn("## Kaynaklar", olaylar[-1].text)
        self.assertIn("read_url", [a for a, _ in tools.ran])


class _Olay:
    def __init__(self, kind, text="", tool=None, arguments=None, **_):
        self.kind, self.text, self.tool, self.arguments = kind, text, tool, arguments or {}


if __name__ == "__main__":
    unittest.main()
