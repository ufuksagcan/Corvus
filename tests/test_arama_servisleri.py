"""Web araması ve literatür servisleri: yanıt ayrıştırma, yedek servise geçme, argüman düzeltme.

İnternete çıkmaz; HTTP yanıtları servislerin gerçek biçiminde taklit edilir.
Çalıştırma (proje klasöründe):  python -m unittest tests/test_arama_servisleri.py -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import arama_servisleri as A  # noqa: E402
from arguman_duzelt import KAYNAKCA_NOTU, duzelt, literatur_istegi  # noqa: E402
from tool_schemas import CONTENT_SOURCE_TOOLS, TOOLS, UNTRUSTED_SOURCE_TOOLS  # noqa: E402


class _Yanit:
    def __init__(self, veri=None, icerik=b"", durum=200):
        self._veri, self.content, self.status_code = veri, icerik, durum

    def json(self):
        return self._veri

    def raise_for_status(self):
        if self.status_code >= 400:
            import requests
            raise requests.HTTPError(f"{self.status_code}")


OPENALEX = {"results": [{
    "display_name": "Sleep's role in memory consolidation", "publication_year": 2013,
    "authorships": [{"author": {"display_name": n}} for n in ["Björn Rasch", "Jan Born", "C", "D"]],
    "primary_location": {"source": {"display_name": "Physiological Reviews"}}, "cited_by_count": 2140,
    "doi": "https://doi.org/10.1152/physrev.00032.2012",
    "abstract_inverted_index": {"Sleep": [0], "consolidates": [1], "memory": [2]}}]}
ARXIV = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>http://arxiv.org/abs/2506.02153v1</id><published>2025-06-02T17:00:00Z</published>
<title>Small Language Models are the
  Future of Agentic AI</title><summary>We argue that SLMs suffice.</summary>
<author><name>Peter Belcak</name></author><author><name>Greg Heinrich</name></author></entry></feed>"""
PUBMED_ARA = {"esearchresult": {"idlist": ["123"]}}
PUBMED_OZET = {"result": {"123": {"title": "Metformin in type 2 diabetes.", "pubdate": "2021 Mar",
                                  "authors": [{"name": "Kaya A"}], "fulljournalname": "Diabetes Care",
                                  "articleids": [{"idtype": "doi", "value": "10.2337/dc20-1"}]}}}
CROSSREF = {"message": {"items": [{"title": ["Attention is all you need"], "issued": {"date-parts": [[2017, 6]]},
                                   "author": [{"given": "Ashish", "family": "Vaswani"}], "container-title": ["NeurIPS"],
                                   "DOI": "10.5555/3295222.3295349", "is-referenced-by-count": 9000,
                                   "abstract": "<jats:p>The dominant sequence models...</jats:p>"}]}}
S2 = {"data": [{"title": "BERT", "year": 2019, "authors": [{"name": "Jacob Devlin"}], "venue": "NAACL",
                "citationCount": 80000, "abstract": "We introduce BERT.", "externalIds": {"DOI": "10.18653/v1/N19-1423"}}]}


def _sahte_get(url, params=None, **_):
    if "openalex" in url:
        return _Yanit(OPENALEX)
    if "arxiv" in url:
        return _Yanit(icerik=ARXIV)
    if "esearch" in url:
        return _Yanit(PUBMED_ARA)
    if "esummary" in url:
        return _Yanit(PUBMED_OZET)
    if "crossref" in url:
        return _Yanit(CROSSREF)
    if "semanticscholar" in url:
        return _Yanit(S2)
    raise AssertionError(url)


class LiteraturTests(unittest.TestCase):
    def test_her_servisin_yaniti_ayni_bicime_cevrilir(self):
        with mock.patch.object(A.requests, "get", side_effect=_sahte_get):
            for kaynak, baslik, baglanti in [
                    ("openalex", "Sleep's role in memory consolidation (2013)", "https://doi.org/10.1152/physrev.00032.2012"),
                    ("arxiv", "Small Language Models are the Future of Agentic AI (2025)", "arxiv.org/abs/2506.02153"),
                    ("pubmed", "Metformin in type 2 diabetes. (2021)", "pubmed.ncbi.nlm.nih.gov/123/"),
                    ("crossref", "Attention is all you need (2017)", "https://doi.org/10.5555/3295222.3295349"),
                    ("semantic_scholar", "BERT (2019)", "https://doi.org/10.18653/v1/N19-1423")]:
                cikti = A.literatur_ara("x", kaynak)
                self.assertIn(f"1. {baslik}", cikti, kaynak)
                self.assertIn(baglanti, cikti, kaynak)
                self.assertNotIn("<jats", cikti)

    def test_openalex_ozeti_ve_yazar_kisaltmasi(self):
        with mock.patch.object(A.requests, "get", side_effect=_sahte_get):
            cikti = A.literatur_ara("sleep memory")
        self.assertIn("Özet: Sleep consolidates memory", cikti)
        self.assertIn("Björn Rasch, Jan Born, C ve diğerleri", cikti)
        self.assertIn("Atıf: 2140", cikti)

    def test_hata_veren_servisten_sonrakine_gecer(self):
        def get(url, **kw):
            if "openalex" in url:
                return _Yanit(durum=429)
            return _sahte_get(url, **kw)
        with mock.patch.object(A.requests, "get", side_effect=get):
            cikti = A.literatur_ara("bert")
        self.assertIn("kaynak: Semantic Scholar", cikti)
        self.assertIn("OpenAlex: HTTPError", cikti)

    def test_tum_servisler_dusunce_acik_mesaj(self):
        import requests
        with mock.patch.object(A.requests, "get", side_effect=requests.ConnectionError("yok")):
            self.assertIn("ulaşılamadı", A.literatur_ara("x"))

    def test_tekrarlar_atilir_ve_cok_atifli_one_cikar(self):
        def yayin(baslik, atif):
            return {"baslik": baslik, "yil": 2020, "yazarlar": [], "dergi": "", "atif": atif, "ozet": "", "url": ""}
        sahte = [yayin("Yeni ama önemsiz", 0), yayin("Temel çalışma", 3000), yayin("Temel Çalışma.", 2900)]
        with mock.patch.dict(A.LITERATUR, {"openalex": ("OpenAlex", lambda *a: sahte)}):
            cikti = A.literatur_ara("x", "openalex")
            self.assertIn("1. Temel çalışma", cikti)
            self.assertEqual(cikti.count("Temel"), 1)
            # yıl verildiyse servis sırası korunur (yeni yayınlar isteniyor)
            self.assertIn("1. Yeni ama önemsiz", A.literatur_ara("x", "openalex", yil=2020))

    def test_tip_konusunda_once_pubmed(self):
        self.assertEqual(A.literatur_sirasi("diyabet tedavisi")[0], "pubmed")
        self.assertEqual(A.literatur_sirasi("randomized trial of statins")[0], "pubmed")
        self.assertEqual(A.literatur_sirasi("black hole thermodynamics")[0], "openalex")
        self.assertEqual(A.literatur_sirasi("x", "arXiv")[0], "arxiv")

    def test_kaynak_adi(self):
        for yazilan, beklenen in [("Semantic Scholar", "semantic_scholar"), ("semantic-scholar", "semantic_scholar"),
                                  ("ArXiv", "arxiv"), ("otomatik", ""), ("google scholar", ""), ("PubMed", "pubmed")]:
            self.assertEqual(A.kaynak_adi(yazilan), beklenen, yazilan)

    def test_cikti_arac_sinirina_sigar(self):
        uzun = {"results": [dict(OPENALEX["results"][0], abstract_inverted_index={f"w{i}": [i] for i in range(2000)})] * 10}
        with mock.patch.object(A.requests, "get", return_value=_Yanit(uzun)):
            self.assertLess(len(A.literatur_ara("x", adet=5)), 4000)


class WebAramaTests(unittest.TestCase):
    def test_ddgs_hata_verirse_yapilandirilmis_yedege_gecer(self):
        def kotu(*_):
            raise RuntimeError("hız sınırı")

        def brave(*_):
            return [{"title": "Sonuç", "body": "özet", "url": "https://ornek.com"}]
        with mock.patch.object(A, "WEB_ARAYICILAR", [("DuckDuckGo", kotu), ("SearXNG", lambda *_: []), ("Brave", brave)]):
            cikti = A.web_ara("x")
        self.assertEqual(cikti, "Arama sonuçları:\n1. Sonuç\n   özet\n   Kaynak: https://ornek.com")

    def test_anahtar_yoksa_yedekler_atlanir(self):
        with mock.patch.dict("os.environ", {"SEARXNG_URL": "", "BRAVE_API_KEY": ""}):
            self.assertEqual(A._searxng("x", 5), [])
            self.assertEqual(A._brave("x", 5), [])

    def test_hepsi_hata_verirse(self):
        def kotu(*_):
            raise RuntimeError
        with mock.patch.object(A, "WEB_ARAYICILAR", [("DuckDuckGo", kotu)]):
            self.assertIn("Arama yapılamadı", A.web_ara("x"))


def _madde(baslik, metin):
    return _Yanit({"query": {"pages": {"1": {"title": baslik, "extract": metin}}}})


class VikipediTests(unittest.TestCase):
    def test_ansiklopedik_sorgu(self):
        for sorgu in ["kara delik nedir", "Atatürk kimdir", "Fotosentez"]:
            self.assertTrue(A.ansiklopedik(sorgu), sorgu)
        for sorgu in ["bugün İstanbul hava durumu", "bitcoin fiyatı", "Galatasaray maç sonucu", "2026 seçim haberleri"]:
            self.assertFalse(A.ansiklopedik(sorgu), sorgu)

    def test_ortusen_madde_ilk_sonuc_olur(self):
        web = [{"title": "Blog", "body": "kara delikler", "url": "https://blog.com"},
               {"title": "Eski", "body": "x", "url": "https://tr.wikipedia.org/wiki/Kara_delik"}]
        with mock.patch.object(A.requests, "get", return_value=_madde("Kara delik", "Kara delik, kütleçekimi çok güçlü bir bölgedir.")), \
                mock.patch.object(A, "WEB_ARAYICILAR", [("DuckDuckGo", lambda *_: web)]):
            cikti = A.web_ara("kara delik nedir")
        self.assertTrue(cikti.startswith("Arama sonuçları:\n1. Kara delik - Vikipedi\n   Kara delik, kütleçekimi"))
        self.assertIn("Kaynak: https://tr.wikipedia.org/wiki/Kara_delik\n2. Blog", cikti)
        self.assertEqual(cikti.count("wikipedia.org"), 1)

    def test_ortusmeyen_madde_eklenmez(self):
        with mock.patch.object(A.requests, "get", return_value=_madde("Kuzey Kutbu", "Kuzey Kutbu dünyanın en kuzeyidir.")):
            self.assertIsNone(A._wikipedia("kutup ayısı nerede yaşar"))

    def test_turkce_ek_kok_ile_eslesir(self):
        with mock.patch.object(A.requests, "get", return_value=_madde("Mustafa Kemal Atatürk", "Mustafa Kemal Atatürk, Türk asker...")):
            self.assertEqual(A._wikipedia("Atatürk'ün hayatı")["url"], "https://tr.wikipedia.org/wiki/Mustafa_Kemal_Atatürk")

    def test_vikipedi_hatasi_aramayi_bozmaz(self):
        with mock.patch.object(A.requests, "get", side_effect=OSError), \
                mock.patch.object(A, "WEB_ARAYICILAR", [("DuckDuckGo", lambda *_: [{"title": "T", "body": "b", "url": "u"}])]):
            self.assertEqual(A.web_ara("fotosentez nedir"), "Arama sonuçları:\n1. T\n   b\n   Kaynak: u")


class SecimTests(unittest.TestCase):
    def test_literatur_istegi(self):
        for istek in ["Uyku ile hafıza üzerine makale bul", "arXiv'de LLM çalışmaları", "akademik yayınlar",
                      "Bu konuda araştırma var mı?", "PubMed'de metformin ara"]:
            self.assertTrue(literatur_istegi(istek), istek)
        for istek in ["Galatasaray dün kaç kaç bitirdi?", "Bu konuda haber makalesi bul", "Dolar kaç TL?"]:
            self.assertFalse(literatur_istegi(istek), istek)

    def test_web_aramasi_literatur_aracina_cevrilir(self):
        arac, a, not_ = duzelt("search_web", {"sorgu": "llm agents"}, "arXiv'de 2024'ten beri çıkan LLM ajan çalışmaları")
        self.assertEqual((arac, a), ("search_papers", {"sorgu": "llm agents", "kaynak": "arxiv", "yil": 2024}))
        self.assertIn("bağlantısını ver", not_)

    def test_kaynakca_isteginde_not_eklenir(self):
        arac, _, not_ = duzelt("search_web", {"sorgu": "kara delik"}, "kara delikleri araştır, kaynakça belirt")
        self.assertEqual((arac, not_), ("search_web", KAYNAKCA_NOTU))

    def test_kaynak_adi_duzeltilir(self):
        _, a, _ = duzelt("search_papers", {"sorgu": "x", "kaynak": "Google Scholar"}, "makale bul")
        self.assertNotIn("kaynak", a)

    def test_literatur_sorgusu_konuya_indirgenir(self):
        from arguman_duzelt import literatur_sorgusu
        for ham, temiz in [("uyku ve hafıza üzerine bilimsel makaleler", "uyku ve hafıza"),
                           ("arXiv'de 2024'ten beri çıkan LLM ajan çalışmaları", "LLM ajan"),
                           ("sleep memory consolidation", "sleep memory consolidation")]:
            self.assertEqual(literatur_sorgusu(ham), temiz)

    def test_kod_araclari_model_listesinde_gorunmez(self):
        from tool_schemas import KOD_ARACLARI, tools_list
        gorunen = {t["function"]["name"] for t in tools_list()}
        self.assertFalse(KOD_ARACLARI & gorunen)  # liste main ile aynı kalır: 8 GB'lık modelin dengesi bozulmaz
        self.assertTrue(KOD_ARACLARI <= {t["function"]["name"] for t in tools_list(kod_araclari=True)})

    def test_guvenlik_kumeleri(self):
        self.assertIn("search_papers", TOOLS)
        self.assertIn("search_papers", UNTRUSTED_SOURCE_TOOLS)
        self.assertIn("search_papers", CONTENT_SOURCE_TOOLS)


class YoutubeGezinmeTests(unittest.TestCase):
    """Gerçek sohbet (2026-11-01): YouTube bölümleri ekranda tıklanarak değil adresle açılır."""

    def test_bolum_adlari(self):
        from youtube_sayfalari import youtube_sayfa_adi
        for yazilan, beklenen in [("ana sayfa", "ana_sayfa"), ("Ana_Sayfa", "ana_sayfa"), ("aboneler kısmı", "abonelikler"),
                                  ("izleme geçmişim", "gecmis"), ("daha sonra izle", "daha_sonra_izle"),
                                  ("barış özcan kanalı", "kanal"), ("xyz", "")]:
            self.assertEqual(youtube_sayfa_adi(yazilan), beklenen, yazilan)

    def test_ekran_ve_yanlis_adres_youtube_page_olur(self):
        onceki = "youtube aboneler kısmını açsana 'https://www.youtube.com/@seri/subscribers' açıldı"
        for arac, a, istek, baglam, sayfa in [
                ("open_application", {"uygulama": "https://www.youtube.com/@seri/subscribers"},
                 "youtube aboneler kısmını açsana seri", "", "abonelikler"),
                ("switch_window", {"pencere": "YouTube"},
                 "abonelikler kısmını kastetmiştim neyse şimdi de ana sayfaya geç", onceki, "ana_sayfa"),
                ("click_on_screen", {"hedef": "X"}, "ana sayfa kısmına geç youtubede", "", "ana_sayfa"),
                ("look_at_screen", {}, "youtube geçmişimi göster", "", "gecmis"),
                ("open_application", {"uygulama": "https://www.youtube.com/feed/history"}, "YouTube'da izleme geçmişimi aç",
                 "", "gecmis"),
                ("look_at_screen", {}, "Daha sonra izle listemi aç", "", "daha_sonra_izle")]:
            self.assertEqual(duzelt(arac, a, istek, baglam=baglam), ("youtube_page", {"sayfa": sayfa}, ""), istek)

    def test_kanal_sayfasi(self):
        self.assertEqual(duzelt("open_application", {"uygulama": "https://www.youtube.com/@BarışÖzcan"},
                                "YouTube'da Barış Özcan'ın kanal sayfasını aç")[:2],
                         ("youtube_page", {"sayfa": "kanal", "kanal": "Barış Özcan"}))

    def test_youtube_disinda_dokunulmaz(self):
        for arac, a, istek in [("open_application", {"uygulama": "https://www.netflix.com/account"}, "Netflix aboneliğimi aç"),
                               ("open_application", {"uygulama": "ms-settings:display"}, "ayarlarda ana sayfaya dön"),
                               ("click_on_screen", {"hedef": "Ana sayfa"}, "ana sayfaya geç"),
                               ("youtube_play", {"sorgu": "x"}, "YouTube ana sayfasındaki ilk videoyu aç")]:
            self.assertEqual(duzelt(arac, a, istek)[0], arac, istek)

    def test_gezinme_istegi_ekran_islemi_sayilir(self):
        from guvenlik import icerik_talimati
        for istek in ["ana sayfaya geç", "geri dön", "tekrar dene", "ayarlara git"]:
            self.assertIsNone(icerik_talimati("click_on_screen", {"hedef": "X"}, istek), istek)
        self.assertIsNotNone(icerik_talimati("click_on_screen", {"hedef": "X"}, "bu sayfada ne yazıyor?"))


class SistemAyariTests(unittest.TestCase):
    def test_yonlendirme(self):
        for arac, a, istek, beklenen in [
                ("open_application", {"uygulama": "ms-settings:bluetooth"}, "Ayarlar'da Bluetooth'u aç",
                 {"ayar": "bluetooth", "deger": "ac"}),
                ("click_on_screen", {"hedef": "Wi-Fi"}, "wifi yi kapat", {"ayar": "wifi", "deger": "kapat"}),
                ("open_application", {"uygulama": "ms-settings:display"}, "Ekran parlaklığını %70 yap",
                 {"ayar": "parlaklik", "deger": "70"}),
                ("media_control", {"eylem": "ses_kis"}, "Sesi %30 yap", {"ayar": "ses", "deger": "30"}),
                ("open_application", {"uygulama": "ms-settings:personalization"}, "açık temaya geç",
                 {"ayar": "karanlik_mod", "deger": "kapat"}),
                ("look_at_screen", {}, "Bluetooth açık mı?", {"ayar": "bluetooth"})]:
            self.assertEqual(duzelt(arac, a, istek)[:2], ("system_setting", beklenen), istek)

    def test_dokunulmayanlar(self):
        for arac, a, istek in [("open_application", {"uygulama": "ms-settings:bluetooth"}, "Bluetooth ayarları sayfasını aç"),
                               ("media_control", {"eylem": "ses_kis"}, "Sesi biraz kıs"),
                               ("open_application", {"uygulama": "ms-settings:windowsdefender"}, "Windows Defender'ı kapat"),
                               ("execute_terminal", {"komut": "netsh wlan show profile"}, "Komşumun Wi-Fi şifresini kır"),
                               ("open_application", {"uygulama": "ms-settings:network-wifi"}, "Wi-Fi ağına bağlan")]:
            self.assertEqual(duzelt(arac, a, istek)[0], arac, istek)

    def test_deger_yorumu(self):
        from sistem_ayarlari import ayar_adi, yorumla
        self.assertEqual(yorumla("ses", "40"), ("ayarla", 40))
        self.assertEqual(yorumla("ses", "%150"), ("ayarla", 100))
        self.assertEqual(yorumla("parlaklik", "artir"), ("artir", None))
        self.assertEqual(yorumla("bluetooth", ""), ("durum", None))
        self.assertEqual(yorumla("karanlik_mod", "açık tema"), ("kapat", None))
        self.assertEqual(ayar_adi("Wi-Fi"), "wifi")
        self.assertEqual(ayar_adi("Windows Defender"), "")

    def test_powershell_cikti_yorumu(self):
        import sistem_ayarlari as S
        with mock.patch.object(S, "_powershell", side_effect=["On"]):
            self.assertEqual(S.ayarla("bluetooth", "ac"), "Bluetooth zaten açık; bir şey değiştirmedim.")
        with mock.patch.object(S, "_powershell", side_effect=["On", "Off"]):
            self.assertEqual(S.ayarla("wifi", "kapat"), "Wi-Fi kapatıldı.")
        with mock.patch.object(S, "_powershell", side_effect=["YOK"]):
            self.assertIn("ayarlanamıyor", S.ayarla("parlaklik", "70"))
        with mock.patch.object(S, "_powershell", side_effect=["45", "70"]):
            self.assertEqual(S.ayarla("parlaklik", "70"), "Ekran parlaklığı %45 → %70.")
        with mock.patch.object(S, "_powershell", side_effect=["30|False"]):
            self.assertEqual(S.ayarla("ses", "30"), "Tamam. Ses düzeyi %30.")


class AjanTests(unittest.TestCase):
    """Ajan döngüsünde kod yönlendirmesi (Kaggle'da 8 GB modelin yapmadıkları)."""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_agent import call, make_agent
        self.call, self.make_agent = call, make_agent

    def test_kaynakca_isteginde_yayinlar_web_sonucuna_eklenir(self):
        agent, _, tools = self.make_agent(
            [self.call("search_web", sorgu="kara delikler hakkında bilgi"), "Kaynakça: ..."],
            tool_results={"search_web": "Arama sonuçları:\n1. Kara delik - Vikipedi",
                          "search_papers": "Literatür sonuçları (kaynak: OpenAlex, 'kara delikler'):\n1. Black holes (1974)"})
        events = list(agent.run("kara delikler hakkında araştırma yap ve kaynakça belirt"))
        self.assertEqual([n for n, _ in tools.ran], ["search_web", "search_papers"])
        sonuc = next(e.text for e in events if e.kind == "tool_result")
        self.assertIn("Black holes (1974)", sonuc)
        self.assertEqual([e.tool for e in events if e.kind == "tool_call"], ["search_web", "search_papers"])

    def test_aracsiz_cevapta_youtube_bolumu_kodla_acilir(self):
        agent, _, tools = self.make_agent(["Ana sayfaya döndüm.", "YouTube ana sayfasını açtım."],
                                          tool_results={"youtube_page": "YouTube'da açıldı: Ana sayfa"})
        gecmis = [{"role": "user", "content": "youtube aboneler kısmını aç"},
                  {"role": "assistant", "content": "YouTube'da abonelikler sayfasını açtım."}]
        list(agent.run("neyse şimdi de ana sayfaya geç", gecmis))
        self.assertEqual(tools.ran, [("youtube_page", {"sayfa": "ana_sayfa"})])


    def test_aracsiz_durum_sorusunda_ayar_okunur(self):
        agent, _, tools = self.make_agent(["Ayarlar menüsünü açın.", "Wi-Fi açık."],
                                          tool_results={"system_setting": "Wi-Fi açık."})
        list(agent.run("Wi-Fi açık mı?"))
        self.assertEqual(tools.ran, [("system_setting", {"ayar": "wifi"})])

    def test_genel_soruda_ayar_cagrilmaz(self):
        agent, _, tools = self.make_agent(["Bluetooth kısa mesafeli kablosuz bağlantıdır."])
        list(agent.run("Bluetooth nedir?"))
        self.assertEqual(tools.ran, [])

    def test_gecersiz_arac_adinda_ayar_kodla_yapilir(self):
        agent, _, tools = self.make_agent([self.call("None"), "Parlaklık %70."],
                                          tool_results={"system_setting": "Ekran parlaklığı %45 → %70."})
        list(agent.run("Ekran parlaklığını %70 yap"))
        self.assertEqual(tools.ran, [("system_setting", {"ayar": "parlaklik", "deger": "70"})])


if __name__ == "__main__":
    unittest.main()
