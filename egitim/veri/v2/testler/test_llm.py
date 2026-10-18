"""llm_vllm (SunucuLLM, Istemci, Sunucu) ve kuru (stub_modulleri, KuruTokenizer, KuruIstemci).

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_llm*.py' -v

Buradaki cümleler test fikstürüdür; eğitim verisine girmez.
"""
import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest
import zlib
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ortak  # noqa: E402
import kuru  # noqa: E402

kuru.stub_modulleri()
import llm_manager  # noqa: E402
import main_agent  # noqa: E402
import prompts  # noqa: E402
from arac_benzetim import _ISTEMLER, ZamanliAraclar  # noqa: E402
from beklenen import YOK, TUM, cevap_icerir, doviz, hava, soru, spec  # noqa: E402
from config import config  # noqa: E402
from llm_vllm import Istemci, Sunucu, SunucuLLM  # noqa: E402
from sahte_araclar import SahteAraclar, SahteHafiza  # noqa: E402
from tohum_cerceve import YAZAR_CERCEVE  # noqa: E402
from tool_schemas import TOOLS, tools_list  # noqa: E402
from vaka import kanonik, kontrol_et  # noqa: E402

TOK = kuru.KuruTokenizer()


class SahteIstemci:
    model_adi, adres = "sahte", "yok"

    def __init__(self, ciktilar=("Tamam.",)):
        self.ciktilar, self.cagrilar = list(ciktilar), []

    def tamamla(self, istem, max_tokens=1536, temperature=0.7, top_p=0.8, top_k=20, seed=None):
        self.cagrilar.append({"istem": istem, "max_tokens": max_tokens, "temperature": temperature, "top_p": top_p,
                              "top_k": top_k, "seed": seed})
        return (self.ciktilar.pop(0) if self.ciktilar else "Tamam."), "stop"


def mesajlar(kullanici="Yarın Van'da hava nasıl olacak?"):
    return prompts.build_messages(datetime(2026, 3, 11, 10, 0), [], [], kullanici)


# ---------------------------------------------------------------- SunucuLLM
class TestSunucuLLM(unittest.TestCase):
    def setUp(self):
        self.istemci, self.kayit = SahteIstemci(["merhaba"]), []
        self.llm = SunucuLLM(self.istemci, TOK, seed=7, kayit=self.kayit)

    def test_arayuz(self):
        for ad, deger in [("ready", True), ("load_error", None), ("adapter_loaded", False), ("context_tokens", 8192),
                          ("seed", 7), ("profile", None)]:
            self.assertEqual(getattr(self.llm, ad), deger, ad)
        self.assertIn("sahte", self.llm.device_desc)

    def test_kayit(self):
        m = mesajlar()
        onek = '<tool_call>\n{"name": "get_weather", "arguments": '
        cikti = list(self.llm.stream(m, tools=tools_list(), assistant_prefix=onek))
        self.assertEqual(cikti, [onek + "merhaba"])   # tek parça: önek + çıktı
        k = self.kayit[0]
        self.assertIs(k["canli"], m)
        self.assertIsNot(k["refs"], m)
        self.assertTrue(len(k["refs"]) == len(m) and all(a is b for a, b in zip(k["refs"], m)))
        self.assertEqual(k["mesajlar"], m)
        self.assertIsNot(k["mesajlar"][0], m[0])   # derin kopya
        istem = self.llm.build_prompt(m, tools_list(), False) + onek
        self.assertEqual(k["istem_sha1"], ortak.sha1(istem))
        self.assertEqual(self.istemci.cagrilar[0]["istem"], istem)
        self.assertEqual((k["cikti"], k["onek"], k["araclar"], k["dusunme"], k["bitis"], k["max_new_tokens"]),
                         ("merhaba", onek, True, False, "stop", None))
        self.assertEqual(self.istemci.cagrilar[0]["seed"], 7)
        m.append({"role": "user", "content": "x"})   # ajan listeyi büyütür: kayıt kopyası değişmez, canlı değişir
        self.assertEqual(len(k["mesajlar"]), len(m) - 1)
        self.assertIs(k["canli"][-1], m[-1])
        list(self.llm.stream(m, tools=None))
        self.assertFalse(self.kayit[1]["araclar"])
        self.assertNotIn("<tools>", self.istemci.cagrilar[1]["istem"])

    def ornekleme(self, **kw):
        list(self.llm.stream(mesajlar(), tools=None, **kw))
        c = self.istemci.cagrilar[-1]
        return c["temperature"], c["top_p"], c["top_k"], self.kayit[-1]["sicaklik"]

    def test_ornekleme(self):
        self.assertEqual(self.ornekleme(), (0.7, 0.8, 20, 0.7))
        self.assertEqual(self.ornekleme(temperature=0.3), (0.3, 0.8, 20, 0.3))
        self.assertEqual(self.ornekleme(temperature=0), (0.7, 0.8, 20, 0.7))     # 0: varsayılan (llm_manager gibi)
        self.assertEqual(self.ornekleme(thinking=True), (0.6, 0.95, 20, 0.6))
        self.assertEqual(self.ornekleme(thinking=True, temperature=0.1), (0.6, 0.95, 20, 0.6))  # düşünmede yok sayılır
        self.assertTrue(self.kayit[-1]["dusunme"])
        self.assertTrue(self.istemci.cagrilar[-1]["istem"].endswith("<|im_start|>assistant\n"))
        with mock.patch.object(config, "THINKING", True):
            self.assertEqual(self.ornekleme(), (0.6, 0.95, 20, 0.6))
        self.assertEqual(llm_manager._SAMPLING[False], {"temperature": 0.7, "top_p": 0.8, "top_k": 20})

    def test_max_token(self):
        m = mesajlar()
        list(self.llm.stream(m))
        self.assertEqual(self.istemci.cagrilar[-1]["max_tokens"], 1536)
        list(self.llm.stream(m, max_new_tokens=40))
        self.assertEqual(self.istemci.cagrilar[-1]["max_tokens"], 40)
        n = len(TOK(self.llm.build_prompt(m, None, False) + "ab")["input_ids"])
        self.llm.context_tokens = n + 10
        list(self.llm.stream(m, assistant_prefix="ab"))
        self.assertEqual(self.istemci.cagrilar[-1]["max_tokens"], 10)
        self.llm.context_tokens = n
        cagri, kayit = len(self.istemci.cagrilar), len(self.kayit)
        with self.assertRaisesRegex(RuntimeError, "sığmıyor"):
            list(self.llm.stream(m, assistant_prefix="ab"))
        self.assertEqual((len(self.istemci.cagrilar), len(self.kayit)), (cagri, kayit))

    def test_generate_ve_sayim(self):
        m = mesajlar()
        self.assertEqual(self.llm.generate(m, assistant_prefix="Beklenen son durum:"), "Beklenen son durum:merhaba")
        self.assertEqual(self.llm.count_tokens(m, tools_list()),
                         len(TOK(self.llm.build_prompt(m, tools_list()))["input_ids"]))


# ---------------------------------------------------------------- KuruTokenizer
ARAC = {"type": "function", "function": {"name": "get_weather", "description": "Hava durumu.",
                                         "parameters": {"type": "object", "properties": {"konum": {"type": "string"}},
                                                        "required": ["konum"]}}}
TC = [{"type": "function", "function": {"name": "get_weather", "arguments": {"konum": "Kars", "gun": 2}}}]


class TestKuruTokenizer(unittest.TestCase):
    def test_qwen3_yapisi(self):
        m = [{"role": "system", "content": "S"}, {"role": "system", "content": "B"}, {"role": "user", "content": "U"},
             {"role": "assistant", "content": "", "tool_calls": TC},
             {"role": "tool", "content": "R1"}, {"role": "tool", "content": "R2"}]
        beklenen = (
            "<|im_start|>system\nS\n\n# Tools\n\nYou may call one or more functions to assist with the user query.\n\n"
            "You are provided with function signatures within <tools></tools> XML tags:\n<tools>\n"
            + json.dumps(ARAC, ensure_ascii=False) +
            "\n</tools>\n\nFor each function call, return a json object with function name and arguments within "
            "<tool_call></tool_call> XML tags:\n<tool_call>\n{\"name\": <function-name>, \"arguments\": "
            "<args-json-object>}\n</tool_call><|im_end|>\n"
            "<|im_start|>system\nB<|im_end|>\n<|im_start|>user\nU<|im_end|>\n"
            "<|im_start|>assistant\n<tool_call>\n{\"name\": \"get_weather\", \"arguments\": {\"konum\": \"Kars\", "
            "\"gun\": 2}}\n</tool_call><|im_end|>\n"
            "<|im_start|>user\n<tool_response>\nR1\n</tool_response>\n<tool_response>\nR2\n</tool_response><|im_end|>\n"
            "<|im_start|>assistant\n<think>\n\n</think>\n\n")
        self.assertEqual(TOK.apply_chat_template(m, tools=[ARAC], tokenize=False, add_generation_prompt=True,
                                                 enable_thinking=False), beklenen)
        dusunmeli = TOK.apply_chat_template(m, tools=[ARAC], add_generation_prompt=True)
        self.assertTrue(dusunmeli.endswith("</tool_response><|im_end|>\n<|im_start|>assistant\n"))
        self.assertTrue(TOK.apply_chat_template(m[:3]).startswith("<|im_start|>system\nS<|im_end|>\n"))  # araçsız

    def test_kanonik_ve_dusunce_blogu(self):
        cagri = {"role": "assistant", "content": "Bakıyorum.", "tool_calls": TC * 2}
        m = [{"role": "user", "content": "eski"}, {"role": "assistant", "content": "eski cevap"},
             {"role": "user", "content": "U"}, cagri,
             {"role": "tool", "content": "R"}, {"role": "tool", "content": "R"},
             {"role": "assistant", "content": "Son."}]
        metin = TOK.apply_chat_template(m)
        self.assertIn("<|im_start|>assistant\n" + kanonik("Bakıyorum.", TC * 2) + "<|im_end|>", metin)
        self.assertIn("<|im_start|>assistant\neski cevap<|im_end|>", metin)        # son sorgudan önce: düşüncesiz
        self.assertTrue(metin.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\nSon.<|im_end|>\n"))  # loop.last
        self.assertIn("<|im_start|>assistant\n<think>\nplan\n</think>\n\nSonra.",
                      TOK.apply_chat_template(m[:3] + [
                          {"role": "assistant", "content": "<think>plan</think>Sonra."},
                          {"role": "user", "content": "<tool_response>\nx\n</tool_response>"}]))

    def test_sayim(self):
        metin = TOK.apply_chat_template(mesajlar(), tools=tools_list(), add_generation_prompt=True,
                                        enable_thinking=False)
        self.assertEqual("".join(kuru.parcala(metin)), metin)   # kırpma kayıpsız
        self.assertTrue(3000 < len(TOK(metin)["input_ids"]) < 5000)   # gerçek Qwen3 ~3.800
        self.assertEqual(TOK.encode("<|im_end|>"), [151645])
        self.assertEqual(TOK.apply_chat_template(mesajlar(), tokenize=True),
                         TOK.encode(TOK.apply_chat_template(mesajlar())))


# ---------------------------------------------------------------- KuruIstemci + gerçek ajan döngüsü
def vaka_kur(kullanici, beklenen, **ek):
    return {"id": ek.pop("id", "test-" + kullanici[:12]), "kullanici": kullanici, "beklenen": beklenen, **ek}


def kos(vaka, istemci=None, deneme=1):
    """Vakayı uret.py'deki gibi koşar: SunucuLLM + KuruIstemci + gerçek LeadAgent + sahte araçlar."""
    kayit = []
    llm = SunucuLLM(istemci or kuru.KuruIstemci(hata=False), TOK,
                    seed=zlib.crc32(f"{vaka['id']}#{deneme}".encode()), kayit=kayit)
    agent = main_agent.LeadAgent(llm=llm, memory=SahteHafiza(vaka.get("hafiza") or []), tools=SahteAraclar(),
                                 preload=False)
    son = []
    agent._log = lambda messages, answer: son.append(messages)
    cagrilar, cevap, olaylar = [], "", []
    with kuru.vaka_baglami(vaka):
        for e in agent.run(vaka["kullanici"], [], threading.Event()):
            if e.kind == "tool_call":
                cagrilar.append((e.tool, e.arguments))
            elif e.kind in ("final", "error"):
                cevap = ("[HATA] " if e.kind == "error" else "") + e.text
    gecti, nedenler = kontrol_et(vaka["beklenen"], cagrilar, cevap, datetime.now())
    return {"cagrilar": cagrilar, "cevap": cevap, "kayit": kayit, "gecti": gecti, "nedenler": nedenler, "llm": llm,
            "son": son}


HAVA = vaka_kur("Yarın Van'da hava nasıl olacak?",
                spec(ilk=["get_weather"], kontroller=[hava(["van"], gun_en_az=2), cevap_icerir("van")]), id="t-hava-1")


class TestKuruIstemci(unittest.TestCase):
    def test_uctan_uca_hava(self):
        s = kos(HAVA)
        self.assertTrue(s["gecti"], s)
        self.assertEqual(s["cagrilar"], [("get_weather", {"konum": "Van", "gun": 2})])
        k = s["kayit"]
        self.assertEqual(len(k), 2)
        self.assertIs(k[0]["canli"], k[1]["canli"])            # sıra çağrıları ajanın canlı listesini görür
        self.assertIs(k[1]["canli"], s["son"][-1])
        eklenen = [m for m in k[1]["refs"] if all(m is not r for r in k[0]["refs"])]
        self.assertEqual([m["role"] for m in eklenen], ["assistant", "tool"])
        self.assertEqual(k[0]["cikti"], kanonik("", eklenen[0]["tool_calls"]))
        self.assertEqual(k[1]["sicaklik"], config.TOOL_STEP_TEMPERATURE)
        for x in k:   # sec.py'nin önek denetimi: kayıttaki mesajlardan istem yeniden kurulur
            araclar = tools_list() if x["araclar"] else None
            istem = s["llm"].build_prompt(x["mesajlar"], araclar, x["dusunme"]) + x["onek"]
            self.assertEqual(ortak.sha1(istem), x["istem_sha1"])

    def test_aracsiz_soru(self):
        s = kos(vaka_kur("Bir şey soracağım", spec(ilk=[YOK], yasak=TUM, kontroller=[soru()])))
        self.assertTrue(s["gecti"], s)
        self.assertEqual(s["cagrilar"], [])

    def test_doviz_cevapta(self):
        s = kos(vaka_kur("100 dolar kaç TL eder?", spec(ilk=["get_exchange_rate"],
                                                        kontroller=[doviz("USD", "TRY", 100)])))
        self.assertTrue(s["gecti"], s)

    def test_iddia_durtme_sonra_arac(self):
        with mock.patch.object(kuru.KuruIstemci, "_hata_turu", return_value=("iddia", False)):
            s = kos(HAVA)
        self.assertTrue(s["gecti"], s)
        k = s["kayit"]
        self.assertEqual(k[0]["cikti"], "Tamam, kaydettim.")
        self.assertTrue(k[1]["mesajlar"][-1]["content"].startswith(prompts.ACTION_CLAIM_NUDGE))
        self.assertIn('"name": "get_weather"', k[1]["cikti"])

    def test_hatalar_denemeyi_dusurur(self):
        for hata in ("yanlis_arac", "eksik_arguman"):
            with mock.patch.object(kuru.KuruIstemci, "_hata_turu", return_value=(hata, False)):
                s = kos(HAVA)
            self.assertFalse(s["gecti"], hata)
        with mock.patch.object(kuru.KuruIstemci, "_hata_turu", return_value=(None, True)):
            self.assertFalse(kos(HAVA)["gecti"])   # bozuk son cevap: beklenen kelime yok

    def test_zorla_onek(self):
        istem = TOK.apply_chat_template(mesajlar(), tools=tools_list(), add_generation_prompt=True,
                                        enable_thinking=False) + '<tool_call>\n{"name": "get_weather", "arguments": '
        with kuru.vaka_baglami(HAVA):
            metin, bitis = kuru.KuruIstemci(hata=False).tamamla(istem)
            kirpik = kuru.KuruIstemci(hata=False).tamamla(istem, max_tokens=3)
        icerik, cagrilar, _ = llm_manager.parse_model_output(
            '<tool_call>\n{"name": "get_weather", "arguments": ' + metin)
        self.assertEqual((bitis, cagrilar[0]["name"], cagrilar[0]["arguments"]["konum"]),
                         ("stop", "get_weather", "Van"))
        metin, bitis = kirpik
        self.assertEqual((len(kuru.parcala(metin)), bitis), (3, "length"))

    def test_hata_cizelgesi(self):
        ist = kuru.KuruIstemci(ogretmen=False)
        ids = [f"t-aile-{i:04d}" for i in range(600)]
        ilk = [ist._hata_turu({"id": i}, zlib.crc32(f"{i}#1".encode()))[0] for i in ids]
        dorduncu = [ist._hata_turu({"id": i}, zlib.crc32(f"{i}#4".encode()))[0] for i in ids]
        self.assertTrue(0.18 < sum(map(bool, ilk)) / len(ids) < 0.32)
        self.assertTrue(0.02 < sum(map(bool, dorduncu)) / len(ids) < 0.09)   # her denemede hata: öğretmen yolu
        self.assertEqual({h for h in ilk if h}, {"yanlis_arac", "iddia", "eksik_arguman"})
        ogretmen = kuru.KuruIstemci(ogretmen=True)
        self.assertFalse(any(ogretmen._hata_turu({"id": i}, zlib.crc32(f"{i}#1".encode()))[0] for i in ids))

    def test_ekran_denetimi(self):
        ist = kuru.KuruIstemci(hata=False)
        soru_ = [{"role": "user", "content": prompts.SCREEN_CHECK.format(request="x", state="y")}]
        istem = TOK.apply_chat_template(soru_, add_generation_prompt=True, enable_thinking=False)
        beklenen_durum = ist.tamamla(istem + prompts.SCREEN_CHECK_PREFIX)[0]
        self.assertIn("\n", beklenen_durum)
        karar = ist.tamamla(istem + f"{prompts.SCREEN_CHECK_PREFIX} {beklenen_durum.strip()}\nKarar:")[0]
        self.assertEqual(karar.strip(), "EVET")

    def test_yazar_istemleri(self):
        tohum = {"id": "t-yazar-1", "yedek_cumle": "Yarın Van'da hava nasıl olacak?",
                 "yazar_istemi": YAZAR_CERCEVE.format(yonerge="Van için yarınki havayı soran mesajlar.", n=4)}
        ist = kuru.KuruIstemci(vakalar=[tohum])   # geçerli vaka yok: yazar isteminden bulunur
        cumleler = json.loads(ist.sohbet(tohum["yazar_istemi"]))
        self.assertEqual(len(cumleler), 4)
        self.assertEqual(cumleler[0], tohum["yedek_cumle"])
        self.assertTrue(all("Van" in c for c in cumleler))
        araclar = ZamanliAraclar(datetime(2026, 3, 11, 10, 0))
        bilgi = {"tarih": "11 Mart 2026", "kullanici": "x"}
        arama = _ISTEMLER["search_web"].format(**bilgi, sorgu="Van kahvaltı", cevap_kurali="-")
        self.assertIsNotNone(araclar.benzetim_bicimle("search_web", {"sorgu": "Van kahvaltı"}, ist.sohbet(arama)))
        video = _ISTEMLER["youtube"].format(**bilgi, sorgu="lofi", adet=3, kanal_bilgisi="", kanal_kurali="")
        bicimli = araclar.benzetim_bicimle("youtube_search", {"sorgu": "lofi", "adet": 3}, ist.sohbet(video))
        self.assertIn("3. ", bicimli)
        sayfa = _ISTEMLER["read_url"].format(**bilgi, url="https://ornek.example.com/a")
        self.assertIsNotNone(araclar.benzetim_bicimle("read_url", {"url": "u"}, ist.sohbet(sayfa)))

    def test_fiksturler(self):
        testler = ortak.test_cumleleri()
        self.assertGreaterEqual(len(kuru.DOLGU_FIKSTUR), 20)
        self.assertFalse([c for c in kuru.DOLGU_FIKSTUR if ortak.test_benzeri(c, testler)])
        kayitlar = kuru.massive_ornek()
        self.assertEqual({k["partition"] for k in kayitlar}, {"train", "dev", "test"})
        self.assertTrue(all(k["locale"] == "tr-TR" and "[" not in k["utt"] for k in kayitlar))

    def test_stub(self):
        self.assertTrue(hasattr(llm_manager, "LLMManager") and hasattr(main_agent, "LeadAgent"))
        torch = sys.modules["torch"]
        self.assertFalse(kuru.stub_modulleri())   # ikinci çağrı bir şey değiştirmez
        self.assertIs(sys.modules["torch"], torch)
        # transformers hiç içe aktarılamıyorsa (kurulu değil ya da torch'suz sürümü hata veriyor) sahtesi kurulur
        kod = (f"import sys; sys.modules['transformers'] = None; sys.path.insert(0, {str(ortak.V2)!r}); "
               "import ortak, kuru; assert kuru.stub_modulleri(); import main_agent, transformers; "
               "assert transformers.__kuru__; print('tamam')")
        r = subprocess.run([sys.executable, "-c", kod], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.stdout.strip(), "tamam", r.stderr[-1500:])


# ---------------------------------------------------------------- Istemci (yerel sahte sunucu)
class _Isleyici(http.server.BaseHTTPRequestHandler):
    cevaplar: list = []
    govdeler: list = []

    def do_POST(self):
        govde = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).govdeler.append((self.path, govde))
        kod, veri = type(self).cevaplar.pop(0)
        self.send_response(kod)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(veri.encode("utf-8"))

    def log_message(self, *a):
        pass


def bos_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class TestIstemci(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sunucu = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Isleyici)
        threading.Thread(target=cls.sunucu.serve_forever, daemon=True).start()
        cls.adres = f"http://127.0.0.1:{cls.sunucu.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.sunucu.shutdown()

    def setUp(self):
        _Isleyici.govdeler.clear()
        self.istemci = Istemci(self.adres, "oz", bekleme=0.01)

    def test_tamamla_500_sonra_basari(self):
        tamam = json.dumps({"choices": [{"text": "Merhaba!", "finish_reason": "stop"}]})
        _Isleyici.cevaplar = [(500, '{"error": "gecici"}'), (200, tamam)]
        self.assertEqual(self.istemci.tamamla("istem", max_tokens=12, temperature=0.3, top_p=0.8, top_k=20, seed=5),
                         ("Merhaba!", "stop"))
        self.assertEqual(len(_Isleyici.govdeler), 2)
        yol, g = _Isleyici.govdeler[-1]
        self.assertEqual(yol, "/v1/completions")
        self.assertEqual(g, {"model": "oz", "prompt": "istem", "max_tokens": 12, "temperature": 0.3, "top_p": 0.8,
                             "top_k": 20, "stop_token_ids": [151645, 151643], "skip_special_tokens": True, "seed": 5,
                             "bad_words": Istemci.YASAK})

    def test_bozuk_baslangic_yasagi_istemde_geciyorsa_kalkar(self):
        tamam = json.dumps({"choices": [{"text": "Bilgi vereyim.", "finish_reason": "stop"}]})
        _Isleyici.cevaplar = [(200, tamam)]
        self.istemci.tamamla("Cumhurbaşkanı kimdir")
        self.assertNotIn("bad_words", _Isleyici.govdeler[-1][1])

    def test_4xx_hemen_hata(self):
        _Isleyici.cevaplar = [(400, '{"message": "maximum context length is 8192"}')]
        with self.assertRaisesRegex(RuntimeError, "400.*maximum context"):
            self.istemci.tamamla("istem")
        self.assertEqual(len(_Isleyici.govdeler), 1)

    def test_baglanti_yok(self):
        istemci = Istemci(f"http://127.0.0.1:{bos_port()}", "oz", bekleme=0.001)
        with self.assertRaisesRegex(ConnectionError, "5 denemede"):
            istemci.tamamla("istem")

    def test_sohbet(self):
        _Isleyici.cevaplar = [(200, json.dumps({"choices": [{"text": '["a"]', "finish_reason": "stop"}]}))]
        self.assertEqual(self.istemci.sohbet("yaz", tokenizer=TOK), '["a"]')
        g = _Isleyici.govdeler[-1][1]
        self.assertEqual(g["prompt"], "<|im_start|>user\nyaz<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n")
        self.assertEqual((g["temperature"], g["top_p"]), (0.9, 0.95))

    def test_es_zamanli(self):
        tamam = json.dumps({"choices": [{"text": "x", "finish_reason": "stop"}]})
        _Isleyici.cevaplar = [(200, tamam)] * 16
        sonuc = []
        isler = [threading.Thread(target=lambda: sonuc.append(self.istemci.tamamla("i"))) for _ in range(16)]
        for t in isler:
            t.start()
        for t in isler:
            t.join()
        self.assertEqual(sonuc, [("x", "stop")] * 16)


# ---------------------------------------------------------------- Sunucu (vLLM yerine sahte modül)
SAHTE_VLLM = textwrap.dedent("""
    import http.server, os, sys
    arg = sys.argv[1:]
    if os.environ.get("SAHTE_KIP") == "coker":
        print("torch.OutOfMemoryError: CUDA out of memory", flush=True)
        sys.exit(1)
    if "--attention-backend" in arg:
        print("api_server.py: error: unrecognized arguments: --attention-backend TRITON_ATTN", file=sys.stderr)
        sys.exit(2)
    assert os.environ["VLLM_ATTENTION_BACKEND"] == "TRITON_ATTN"
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200 if self.path == "/health" else 404)
            self.end_headers()
        def log_message(self, *a):
            pass
    print("hazır", flush=True)
    http.server.HTTPServer(("127.0.0.1", int(arg[arg.index("--port") + 1])), H).serve_forever()
""")


class TestSunucu(unittest.TestCase):
    def test_komut(self):
        s = Sunucu("Qwen/Qwen3-32B-AWQ", 8123, gpu_util=0.92, batched_tokens=4096, max_num_seqs=32)
        k = s.komut()
        self.assertEqual(k[:3], [sys.executable, "-m", "vllm.entrypoints.openai.api_server"])
        for bayrak, deger in [("--model", "Qwen/Qwen3-32B-AWQ"), ("--served-model-name", "Qwen/Qwen3-32B-AWQ"),
                              ("--tensor-parallel-size", "2"), ("--dtype", "half"), ("--max-model-len", "8192"),
                              ("--gpu-memory-utilization", "0.92"), ("--max-num-seqs", "32"),
                              ("--max-num-batched-tokens", "4096"), ("--port", "8123"), ("--host", "127.0.0.1"),
                              ("--attention-backend", "TRITON_ATTN")]:
            self.assertEqual(k[k.index(bayrak) + 1], deger, bayrak)
        self.assertIn("--enable-prefix-caching", k)
        self.assertIn("--disable-custom-all-reduce", k)
        self.assertEqual(s.gunluk.name, "sunucu_Qwen3-32B-AWQ.log")
        self.assertEqual(s.ortam()["PYTORCH_CUDA_ALLOC_CONF"], os.environ.get("PYTORCH_CUDA_ALLOC_CONF",
                                                                               "expandable_segments:True"))
        self.assertNotIn("--max-num-batched-tokens", Sunucu("Qwen/Qwen3-8B").komut())

    def _sunucu(self, dizin):
        Path(dizin, "sahte_vllm.py").write_text(SAHTE_VLLM, encoding="utf-8")
        s = Sunucu("Qwen/Qwen3-8B", bos_port(), gunluk=Path(dizin) / "sunucu.log")
        s.MODUL, s.ARALIK = "sahte_vllm", 0.05
        return s

    def test_bayrak_taninmazsa_ortam_degiskeni(self):
        with tempfile.TemporaryDirectory() as dizin, mock.patch.dict(os.environ, {"PYTHONPATH": dizin}):
            s = self._sunucu(dizin)
            try:
                s.baslat().bekle(60)
                self.assertFalse(s.bayrakla)
                self.assertTrue(s.saglikli())
                surec = s.surec
            finally:
                s.durdur(gpu_bekle=0)
            self.assertIsNotNone(surec.poll())
            self.assertIsNone(s.surec)
            gunluk = s.gunluk.read_text(encoding="utf-8")
            self.assertIn("unrecognized arguments", gunluk)
            self.assertIn("VLLM_ATTENTION_BACKEND=TRITON_ATTN", gunluk)
            self.assertFalse(s.saglikli())

    def test_erken_kapanma_gunlukle_hata(self):
        with tempfile.TemporaryDirectory() as dizin, \
                mock.patch.dict(os.environ, {"PYTHONPATH": dizin, "SAHTE_KIP": "coker"}):
            s = self._sunucu(dizin)
            with self.assertRaisesRegex(RuntimeError, "(?s)çıkış kodu 1.*CUDA out of memory"):
                with s:
                    pass
            self.assertIsNone(s.surec)
            self.assertTrue(s.bayrakla)   # OOM bayrak sorunu sayılmaz


if __name__ == "__main__":
    unittest.main()
