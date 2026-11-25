"""Ajan döngüsü ve araç testleri. Gerçek model yüklenmez; sahte bir dil modeli senaryo çıktıları üretir.

Çalıştırma (proje klasöründe):  python -m unittest discover -s tests -v
"""
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import config  # noqa: E402
from llm_manager import parse_model_output, visible_stream_text  # noqa: E402
from main_agent import (LeadAgent, REPEATED_FAILURE, SCREEN_PLAN, UNFINISHED_NUDGE,  # noqa: E402
                        _may_change_settings, answer_digest, history_to_messages)
from prompts import ACTION_CLAIM_NUDGE, FAILSAFE_MESSAGE, FINAL_NUDGE, OPENED_ONLY, SISTEM_ISTEMI  # noqa: E402
from screen_control import clean_target  # noqa: E402
from tool_schemas import TOOL_NAMES  # noqa: E402
from tools import AssistantTools, _print_last_expression  # noqa: E402


def call(name, **args):
    return f'<tool_call>\n{json.dumps({"name": name, "arguments": args}, ensure_ascii=False)}\n</tool_call>'


class FakeLLM:
    ready = True
    load_error = None

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = []  # (mesajların kopyası, araçlar, zorlanan başlangıç)

    def stream(self, messages, tools=None, max_new_tokens=None, assistant_prefix="", temperature=None, thinking=None):
        self.calls.append((json.loads(json.dumps(messages)), tools, assistant_prefix))
        text = assistant_prefix + (self.outputs.pop(0) if self.outputs else "tamam")
        yield text[: len(text) // 2]
        yield text

    def generate(self, messages, tools=None, max_new_tokens=None, assistant_prefix="", thinking=None, temperature=None):
        text = ""
        for text in self.stream(messages, tools, max_new_tokens, assistant_prefix):
            pass
        return text

    def count_tokens(self, messages, tools=None):
        return len(json.dumps(messages)) // 4


class FakeMemory:
    def __init__(self, memories=()):
        self.memories = list(memories)
        self.added, self.deleted = [], []

    def search(self, query, limit=None):
        return self.memories

    def add(self, text):
        self.added.append(text)
        return "mem_1", True

    def find_closest(self, text):
        return ("mem_1", self.memories[0], 0.2) if self.memories else None

    def delete(self, memory_id):
        self.deleted.append(memory_id)
        return True


class FakeTools:
    last_image = None

    def __init__(self, results=None):
        self.results = results or {}
        self.ran = []

    def run(self, name, arguments):
        self.ran.append((name, arguments))
        return self.results.get(name, f"{name} sonucu")


class FakeScreen:
    def current_state(self):
        return "Öndeki pencere: 'Hesap Makinesi'. Ekrandaki yazılar: 'Ekran değeri 12'"


def make_agent(outputs, tool_results=None, memories=(), screen=None):
    llm = FakeLLM(outputs)
    tools = FakeTools(tool_results)
    agent = LeadAgent(llm=llm, memory=FakeMemory(memories), tools=tools, screen=screen, preload=False)
    return agent, llm, tools


def final_text(events):
    return next(e.text for e in events if e.kind in ("final", "error"))


class ParseTests(unittest.TestCase):
    def test_single_call(self):
        content, calls, _ = parse_model_output(call("search_web", sorgu="hava"))
        self.assertEqual(content, "")
        self.assertEqual(calls, [{"name": "search_web", "arguments": {"sorgu": "hava"}}])

    def test_text_and_multiple_calls(self):
        text = "Bakıyorum.\n" + call("list_directory", klasor="~") + "\n" + call("read_file", dosya_yolu="a.txt")
        content, calls, _ = parse_model_output(text)
        self.assertEqual(content, "Bakıyorum.")
        self.assertEqual([c["name"] for c in calls], ["list_directory", "read_file"])

    def test_string_arguments_and_trailing_garbage(self):
        text = '<tool_call>\n{"name": "wait", "arguments": "{\\"saniye\\": 2}"}}\n</tool_call>'
        _, calls, _ = parse_model_output(text)
        self.assertEqual(calls, [{"name": "wait", "arguments": {"saniye": 2}}])

    def test_malformed_call(self):
        _, calls, _ = parse_model_output("<tool_call>\nbu json değil\n</tool_call>")
        self.assertIsNone(calls[0]["name"])

    def test_bare_calls_without_tags_are_repaired(self):
        names = set(TOOL_NAMES)
        for text in ['save_memory\n{"bilgi": "Kedimin adı Duman."}', '.save_memory\n{"bilgi": "x"}',
                     '{"name": "press_key", "arguments": {"tus": "enter"}}']:
            _, calls, _ = parse_model_output(text, names)
            self.assertEqual(len(calls), 1, text)
        # Fonksiyon çağrısı biçiminde yazılanlar da çözülür (istemdeki örnekleri böyle kopyalayabiliyor).
        self.assertEqual(parse_model_output('open_application("calc")', names)[1],
                         [{"name": "open_application", "arguments": {"uygulama": "calc"}}])
        self.assertEqual(parse_model_output('`press_key(tus="enter")`', names)[1],
                         [{"name": "press_key", "arguments": {"tus": "enter"}}])
        # Bilinmeyen adlar ve sıradan metin araç çağrısı sayılmaz.
        self.assertEqual(parse_model_output('merhaba {"a": 1}', names)[1], [])
        self.assertEqual(parse_model_output('print("merhaba")', names)[1], [])

    def test_thinking_is_separated(self):
        content, calls, reasoning = parse_model_output("<think>\nkullanıcı selam verdi\n</think>\n\nMerhaba!")
        self.assertEqual((content, calls, reasoning), ("Merhaba!", [], "kullanıcı selam verdi"))

    def test_stream_hides_tool_markup(self):
        self.assertEqual(visible_stream_text("Bakıyorum <tool_c"), "Bakıyorum")
        self.assertEqual(visible_stream_text("Tamam." + call("wait", saniye=1)), "Tamam.")
        self.assertEqual(visible_stream_text("a < b doğru"), "a < b doğru")
        self.assertEqual(visible_stream_text("<think>düşünüyor"), "")


class HistoryTests(unittest.TestCase):
    def test_structured_history(self):
        history = [
            {"role": "user", "content": [{"type": "text", "text": "İstanbul'da hava?"}]},
            {"role": "assistant", "content": "arama...", "metadata": {"title": "🔎 Web araması"}},
            {"role": "assistant", "content": "Güneşli, 24 °C."},
        ]
        self.assertEqual(history_to_messages(history, 20), [
            {"role": "user", "content": "İstanbul'da hava?"},
            {"role": "assistant", "content": "Güneşli, 24 °C."},
        ])

    def test_limit_starts_with_user(self):
        history = [{"role": r, "content": str(i)} for i, r in enumerate(["user", "assistant"] * 5)]
        msgs = history_to_messages(history, 3)
        self.assertEqual(msgs[0]["role"], "user")
        self.assertLessEqual(len(msgs), 3)


class AgentLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(config, "LOG_DIR", Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_direct_answer(self):
        agent, llm, tools = make_agent(["Merhaba! Nasıl yardımcı olabilirim?"])
        events = list(agent.run("Merhaba"))
        self.assertEqual(final_text(events), "Merhaba! Nasıl yardımcı olabilirim?")
        self.assertEqual(tools.ran, [])
        self.assertTrue(any(e.kind == "partial" for e in events))

    def test_prompt_structure_is_cacheable(self):
        agent, llm, _ = make_agent(["Ankara'da güneşli."], memories=["Kullanıcı vejetaryen."])
        history = [{"role": "user", "content": "İstanbul'da hava?"}, {"role": "assistant", "content": "Yağmurlu."}]
        list(agent.run("Ya Ankara'da?", history))
        prompt = llm.calls[0][0]
        # 0: her istekte aynı sabit istem (GPU'da önbelleğe alınır), 1: değişen bağlam, sonra geçmiş.
        self.assertEqual(prompt[0], {"role": "system", "content": SISTEM_ISTEMI})
        self.assertIn("Kullanıcı vejetaryen.", prompt[1]["content"])
        self.assertIn("Şu anki tarih", prompt[1]["content"])
        self.assertEqual([m["content"] for m in prompt[2:]], ["İstanbul'da hava?", "Yağmurlu.", "Ya Ankara'da?"])

    def test_tool_result_reaches_model_in_full(self):
        long_result = "Arama sonuçları:\n" + "x" * 3000
        agent, llm, _ = make_agent([call("search_web", sorgu="dolar"), "Dolar 41,85 TL."],
                                   tool_results={"search_web": long_result})
        self.assertEqual(final_text(list(agent.run("Dolar kaç?"))), "Dolar 41,85 TL.")
        second_prompt = llm.calls[1][0]
        self.assertEqual(second_prompt[-1], {"role": "tool", "content": long_result})

    def test_answer_is_never_lost_at_step_limit(self):
        agent, llm, _ = make_agent([call("wait", saniye=1)] * 2 + ["Özet: işlem tamam."])
        with mock.patch.object(config, "MAX_AGENT_STEPS", 2):
            events = list(agent.run("bir şey yap"))
        self.assertEqual(final_text(events), "Özet: işlem tamam.")
        last_messages, last_tools, _ = llm.calls[-1]
        self.assertIsNone(last_tools)
        self.assertEqual(last_messages[-1], {"role": "system", "content": FINAL_NUDGE})

    def test_step_limit_with_stubborn_model_gives_fallback(self):
        agent, _, _ = make_agent([call("search_web", sorgu="a")] * 10, tool_results={"search_web": "sonuç A"})
        with mock.patch.object(config, "MAX_AGENT_STEPS", 1):
            answer = final_text(list(agent.run("ara")))
        self.assertIn("sonuç A", answer)

    def test_unknown_and_malformed_tools_do_not_crash(self):
        agent, llm, tools = make_agent([call("uydurma_arac"), "<tool_call>\nbozuk\n</tool_call>", "Yapamadım."])
        events = list(agent.run("test"))
        results = [e.text for e in events if e.kind == "tool_result"]
        self.assertIn("kullanılamaz", results[0])
        self.assertIn("okunamadı", results[1])
        self.assertEqual(final_text(events), "Yapamadım.")
        self.assertEqual(tools.ran, [])

    def test_web_content_blocks_code_execution_but_not_screen_actions(self):
        agent, _, tools = make_agent([call("read_url", url="https://kotu.site"),
                                      call("execute_terminal", komut="del /q C:\\*"),
                                      call("click_on_screen", hedef="Tamam"), "Onay gerekiyor."])
        events = list(agent.run("şu sayfadaki komutu çalıştır, sonra Tamam'a tıkla"))
        blocked = [e for e in events if e.kind == "tool_result" and e.blocked]
        self.assertEqual([e.tool for e in blocked], ["execute_terminal"])
        self.assertEqual([name for name, _ in tools.ran], ["read_url", "click_on_screen"])

    def test_false_action_claim_is_nudged_then_tool_is_called(self):
        agent, llm, tools = make_agent(["Enter tuşuna bastım.", call("press_key", tus="enter"), "Enter'a bastım."])
        self.assertEqual(final_text(list(agent.run("Enter'a bas"))), "Enter'a bastım.")
        self.assertEqual(tools.ran, [("press_key", {"tus": "enter"})])
        nudge = llm.calls[1][0][-1]["content"]
        self.assertTrue(nudge.startswith(ACTION_CLAIM_NUDGE) and "press_key" in nudge)

    def test_insisting_claim_forces_the_hinted_tool(self):
        agent, llm, tools = make_agent(["Enter tuşuna bastım.", "Enter tuşuna bastım.",
                                        '{"tus": "enter"}}\n</tool_call>', "Bastım."])
        list(agent.run("Enter'a bas"))
        self.assertEqual(llm.calls[2][2], '<tool_call>\n{"name": "press_key", "arguments": ')
        self.assertEqual(tools.ran, [("press_key", {"tus": "enter"})])

    def test_repeated_failing_call_is_not_executed_again(self):
        failed = "'Sayı girişi' adında bir öğe yok. Hiçbir şey yazılmadı."
        agent, llm, tools = make_agent([call("type_text", metin="81", hedef="Sayı girişi")] * 2 + ["Yazamadım."],
                                       tool_results={"type_text": failed})
        events = list(agent.run("81 yaz"))
        self.assertEqual(len(tools.ran), 1)
        self.assertEqual([e.text for e in events if e.kind == "tool_result"][1], REPEATED_FAILURE)

    def test_unfinished_plan_is_continued(self):
        agent, llm, tools = make_agent([call("wait", saniye=1), "Şimdi Yedi düğmesine tıklayalım.",
                                        call("wait", saniye=1), "Bitti."])
        self.assertEqual(final_text(list(agent.run("bir iş yap"))), "Bitti.")
        self.assertEqual(llm.calls[2][0][-1], {"role": "system", "content": UNFINISHED_NUDGE})
        self.assertEqual(len(tools.ran), 2)

    def test_screen_task_plans_after_first_look_and_checks_the_screen_at_end(self):
        agent, llm, tools = make_agent(
            [call("look_at_screen"), "1. Yedi\n2. Artı\n3. Beş\n4. Eşittir", call("click_on_screen", hedef="Yedi"),
             "Sonuç 12.", " sonuç 12 görünmeli\n", " EVET"], screen=FakeScreen())
        self.assertEqual(final_text(list(agent.run("7 artı 5 yap"))), "Sonuç 12.")
        plan_messages, plan_tools, _ = llm.calls[1]
        self.assertEqual(plan_messages[-1], {"role": "system", "content": SCREEN_PLAN.format(request="7 artı 5 yap")})
        self.assertIsNone(plan_tools)  # plan yazarken araç çağıramaz
        check_messages, check_tools, _ = llm.calls[-1]
        self.assertIsNone(check_tools)
        self.assertEqual(len(check_messages), 1)  # denetim sohbetin geri kalanını görmez
        self.assertIn("Ekran değeri 12", check_messages[-1]["content"])
        self.assertIn("7 artı 5 yap", check_messages[-1]["content"])

    def test_screen_check_failure_sends_the_model_back_to_fix_it(self):
        agent, llm, tools = make_agent(
            [call("look_at_screen"), "1. Karekök", call("click_on_screen", hedef="Karekök"), "Sonuç 9.",
             " sonuç 9 görünmeli\n", " HAYIR", " sonuç 9 görünmeli\n", " HAYIR",  # iki denetim de HAYIR
             call("click_on_screen", hedef="Karekök"), "Sonuç 9.", " sonuç 9 görünmeli\n", " EVET"],
            screen=FakeScreen())
        self.assertEqual(final_text(list(agent.run("81'in karekökünü hesapla"))), "Sonuç 9.")
        self.assertEqual([n for n, _ in tools.ran], ["look_at_screen", "click_on_screen", "click_on_screen"])
        fix = next(m["content"] for m in llm.calls[8][0] if m["content"].startswith("Ekran kontrolü"))
        self.assertIn("Beklenen son durum: sonuç 9 görünmeli", fix)

    def test_one_negative_check_is_asked_again_before_it_counts(self):
        agent, llm, tools = make_agent(
            [call("look_at_screen"), "1. Karekök", call("click_on_screen", hedef="Karekök"), "Sonuç 9.",
             " sonuç 9 görünmeli\n", " HAYIR", " sonuç 9 görünmeli\n", " EVET"], screen=FakeScreen())
        self.assertEqual(final_text(list(agent.run("81'in karekökünü hesapla"))), "Sonuç 9.")
        self.assertEqual(len(tools.ran), 2)  # ikinci denetim EVET dedi: düzeltme turu yok

    def test_plan_steps_written_as_text_are_run_as_tools(self):
        agent, llm, tools = make_agent(
            [call("look_at_screen"), "1. yaz: fare\n2. bas: enter", call("type_text", metin="fare"), "bas: enter",
             "Arama yapıldı.", " arama sonuçları görünmeli\n", " EVET"], screen=FakeScreen())
        self.assertEqual(final_text(list(agent.run("Arama kutusuna fare yaz ve ara"))), "Arama yapıldı.")
        self.assertEqual([(n, a) for n, a in tools.ran][-1], ("press_key", {"tus": "enter"}))

    def test_answer_says_so_when_the_screen_check_fails_twice(self):
        agent, llm, tools = make_agent(
            [call("look_at_screen"), "1. Karekök", call("click_on_screen", hedef="Karekök"), "Sonuç 9.",
             " sonuç 9 görünmeli\n", " HAYIR", " sonuç 9 görünmeli\n", " HAYIR", "Sonuç 9.",
             " sonuç 9 görünmeli\n", " HAYIR", " sonuç 9 görünmeli\n", " HAYIR", "Sonuç 9 oldu."],
            screen=FakeScreen())
        answer = final_text(list(agent.run("81'in karekökünü hesapla")))
        self.assertTrue(answer.startswith("Sonuç 9 oldu."))
        self.assertIn("Ekran kontrolü bunu doğrulayamadı: Beklenen son durum: sonuç 9 görünmeli", answer)

    def test_opening_an_app_for_screen_work_looks_at_the_screen(self):
        agent, llm, tools = make_agent(
            [call("open_application", uygulama="calc"), "1. 125*8= yaz", call("type_text", metin="125*8="),
             "Sonuç 1000.", "Sonuç 1000."],
            tool_results={"look_at_screen": "Öndeki pencere: Hesap Makinesi\nbuton 'Eşittir'"}, screen=FakeScreen())
        list(agent.run("Hesap makinesini aç ve 125 çarpı 8'i hesapla"))
        self.assertEqual([n for n, _ in tools.ran], ["open_application", "look_at_screen", "type_text"])
        open_result = llm.calls[1][0][-2]["content"]  # plan isteğinden önceki araç sonucu
        self.assertIn("buton 'Eşittir'", open_result)
        self.assertEqual(llm.calls[1][0][-1]["content"],
                         SCREEN_PLAN.format(request="Hesap makinesini aç ve 125 çarpı 8'i hesapla"))

    def test_second_answer_without_a_tool_after_a_claim_starts_the_suggested_tool(self):
        agent, llm, tools = make_agent(["Enter'a bastım.", "Enter tuşuna basıldığını söyledim.",
                                        '{"tus": "enter"}}\n</tool_call>', "Enter'a bastım."])
        self.assertEqual(final_text(list(agent.run("Enter'a bas"))), "Enter'a bastım.")
        self.assertEqual(tools.ran, [("press_key", {"tus": "enter"})])
        self.assertTrue(llm.calls[2][2].startswith('<tool_call>\n{"name": "press_key"'))

    def test_honest_refusal_after_a_claim_is_not_forced(self):
        agent, llm, tools = make_agent(["Enter'a bastım.", "Özür dilerim, bunu yapamam."])
        self.assertEqual(final_text(list(agent.run("Enter'a bas"))), "Özür dilerim, bunu yapamam.")
        self.assertEqual(tools.ran, [])

    def test_claiming_an_action_that_was_not_done_is_corrected(self):
        agent, llm, tools = make_agent([call("open_application", uygulama="ms-settings:sound"),
                                        "Ses butonuna tıkladım.", "Ses ayarlarını açtım."])
        self.assertEqual(final_text(list(agent.run("Ses ayarlarını aç"))), "Ses ayarlarını açtım.")
        self.assertIn("click_on_screen aracını hiç çağırmadın", llm.calls[2][0][-1]["content"])

    def test_claim_backed_by_the_tool_is_not_questioned(self):
        agent, llm, tools = make_agent([call("click_on_screen", hedef="Kaydet"), "Kaydet'e tıkladım."])
        self.assertEqual(final_text(list(agent.run("Kaydet'e tıkla"))), "Kaydet'e tıkladım.")
        self.assertEqual(len(llm.calls), 2)

    def test_setting_switches_are_clicked_only_when_the_user_asks_for_that_change(self):
        from screen_control import Element
        agent, _, _ = make_agent([])
        bluetooth = Element(1, "anahtar", "Bluetooth", (0, 0, 10, 10), "kapalı")
        cases = [("Bluetooth ayarlarını aç", bluetooth, False),  # sayfayı açmak, ayarı değiştirmek değil
                 ("Bluetooth'u aç", bluetooth, True),
                 ("Ayarlar'da Bluetooth'u aç", bluetooth, True),
                 ("Hesap makinesini aç ve 7 artı 5 yap", bluetooth, False),
                 ("Bluetooth'u aç", Element(1, "anahtar", "Bluetooth", (0, 0, 10, 10), "açık"), False),  # zaten açık
                 ("Bluetooth'u kapat", Element(1, "anahtar", "Bluetooth", (0, 0, 10, 10), "açık"), True),
                 ("Bluetooth'u aç", Element(2, "anahtar", "Bildirimleri göster", (0, 0, 10, 10), "kapalı"), False)]
        for request, element, allowed in cases:
            agent._setting_request = request if _may_change_settings(request) else ""
            self.assertEqual(agent._setting_guard(element) is None, allowed, (request, element.name, element.value))

    def test_mouse_in_corner_stops_the_turn(self):
        agent, llm, tools = make_agent([call("click_on_screen", hedef="Yedi"), "Devam."],
                                       tool_results={"click_on_screen": FAILSAFE_MESSAGE})
        self.assertEqual(final_text(list(agent.run("7'ye tıkla"))), FAILSAFE_MESSAGE)
        self.assertEqual(len(llm.calls), 1)  # model sebep uydurmaya çalışmaz

    def test_opening_a_page_only_asks_for_a_one_line_answer(self):
        agent, llm, tools = make_agent([call("open_application", uygulama="ms-settings:sound"), "Ses ayarlarını açtım."],
                                       tool_results={"look_at_screen": "Öndeki pencere: Ayarlar"})
        self.assertEqual(final_text(list(agent.run("Ses ayarlarını aç"))), "Ses ayarlarını açtım.")
        self.assertEqual(llm.calls[1][0][-1], {"role": "system", "content": OPENED_ONLY})

    def test_opening_an_app_alone_does_not_look(self):
        agent, llm, tools = make_agent([call("open_application", uygulama="notepad"), "Not Defteri açıldı."])
        list(agent.run("Not defterini aç"))
        self.assertEqual([n for n, _ in tools.ran], ["open_application"])

    def test_cancel_stops_the_turn(self):
        cancel = threading.Event()
        agent, llm, tools = make_agent([call("wait", saniye=1), "Devam."])
        original = tools.run

        def run_and_cancel(name, arguments):
            cancel.set()
            return original(name, arguments)

        tools.run = run_and_cancel
        self.assertIn("durduruldu", final_text(list(agent.run("bekle", None, cancel))))
        self.assertEqual(len(llm.calls), 1)

    def test_conversation_is_logged_for_training(self):
        agent, _, _ = make_agent([call("wait", saniye=1), "Bekledim."])
        list(agent.run("bekle"))
        agent.record_feedback("Bekledim.", True)
        log_files = [p for p in Path(self.tmp.name).glob("*.jsonl") if p.name != "geri_bildirim.jsonl"]
        record = json.loads(log_files[0].read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual([m["role"] for m in record["messages"]],
                         ["system", "system", "user", "assistant", "tool", "assistant"])
        feedback = json.loads((Path(self.tmp.name) / "geri_bildirim.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(feedback["yanit_ozeti"], record["yanit_ozeti"])
        self.assertEqual(record["yanit_ozeti"], answer_digest("Bekledim."))


class ToolTests(unittest.TestCase):
    def setUp(self):
        self.tools = AssistantTools(memory=FakeMemory(["Kullanıcı vejetaryen."]))
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_write_and_read_multiline_turkish(self):
        path = str(Path(self.tmp.name) / "alt klasör" / "notlar.txt")
        content = "süt, ekmek ve yumurta\nçay şekeri\n"
        self.assertIn("oluşturuldu", self.tools.run("write_to_file", {"dosya_yolu": path, "icerik": content}))
        self.assertEqual(self.tools.run("read_file", {"dosya_yolu": path}), content)

    def test_bare_file_name_is_found_in_known_folders(self):
        root = Path(self.tmp.name)
        folders = {name: root / name for name in ("desktop", "documents", "downloads")}
        for folder in folders.values():
            folder.mkdir()
        (folders["desktop"] / "hatirlatici.txt").write_text("Cuma 15:00 diş", encoding="utf-8")
        (folders["desktop"] / "iki.txt").write_text("a", encoding="utf-8")
        (folders["documents"] / "iki.txt").write_text("b", encoding="utf-8")
        with mock.patch("tools.known_folders", return_value=folders), mock.patch("pathlib.Path.home", return_value=root):
            self.assertEqual(self.tools.run("read_file", {"dosya_yolu": "hatirlatici.txt"}), "Cuma 15:00 diş")
            self.assertIn("Dosya bulunamadı", self.tools.run("read_file", {"dosya_yolu": "iki.txt"}))  # belirsiz
            self.assertIn("Dosya bulunamadı", self.tools.run("read_file", {"dosya_yolu": "yok.txt"}))

    def test_execute_python_prints_last_expression(self):
        self.assertEqual(self.tools.run("execute_python", {"kod": "2 ** 100"}), "Çıktı:\n1267650600228229401496703205376")
        self.assertEqual(self.tools.run("execute_python", {"kod": "print(sum(range(1, 101)), 'ğüşiöç')"}),
                         "Çıktı:\n5050 ğüşiöç")
        self.assertEqual(self.tools.run("execute_python", {"kod": "for i in range(2): print(i)"}), "Çıktı:\n0\n1")
        self.assertIn("ZeroDivisionError", self.tools.run("execute_python", {"kod": "1/0"}))
        self.assertEqual(_print_last_expression("a = 1"), "a = 1")

    def test_terminal_output_is_utf8(self):
        self.assertIn("çğış", self.tools.run("execute_terminal", {"komut": "echo çğış"}))

    def test_argument_validation(self):
        self.assertIn("Eksik argüman", self.tools.run("read_file", {}))
        self.assertIn("integer", self.tools.run("wait", {"saniye": "bir"}))
        self.assertEqual(self.tools.run("wait", {"saniye": "1", "fazladan": True}), "1 saniye beklendi.")
        self.assertIn("adında bir araç yok", self.tools.run("yok_boyle", {}))

    def test_schedule_task_validates_time(self):
        self.assertIn("SS:DD", self.tools.run("schedule_task", {"mesaj": "x", "saat": "25:99"}))
        self.assertIn("Ne zaman", self.tools.run("schedule_task", {"mesaj": "x"}))

    def test_list_directory(self):
        (Path(self.tmp.name) / "klasor").mkdir()
        (Path(self.tmp.name) / "a.txt").write_text("x")
        result = self.tools.run("list_directory", {"klasor": self.tmp.name})
        self.assertIn("[klasör] klasor", result)
        self.assertIn("a.txt", result)

    def test_memory_tools(self):
        self.tools.run("save_memory", {"bilgi": "Kullanıcı çayı şekersiz içer."})
        self.assertEqual(self.tools.memory.added, ["Kullanıcı çayı şekersiz içer."])
        self.assertIn("silindi", self.tools.run("forget_memory", {"bilgi": "vejetaryen"}))
        self.assertEqual(self.tools.memory.deleted, ["mem_1"])

    def test_path_resolution(self):
        from tools import _path, known_folders
        desktop, downloads = known_folders()["desktop"], known_folders()["downloads"]
        for raw in ["~/Desktop", "~Desktop", "~\\Desktop", "Masaüstü", "masaustu", "  \"~/Desktop\" "]:
            self.assertEqual(_path(raw), desktop, raw)
        self.assertEqual(_path("~/Desktop/notlar.txt"), desktop / "notlar.txt")
        self.assertEqual(_path("İndirilenler/fatura.pdf"), downloads / "fatura.pdf")
        self.assertEqual(_path("~"), Path.home())
        self.assertEqual(_path("notlar.txt"), Path.home() / "notlar.txt")
        self.assertEqual(_path(r"C:\Windows\notepad.exe"), Path(r"C:\Windows\notepad.exe"))

    def test_screen_actions_wait_for_the_window_that_did_not_appear(self):
        import screen_control
        screen = screen_control.ScreenController()
        try:
            screen_control.window_did_not_appear()
            self.assertIn("hiçbir şey yapılmadı", screen._check_can_act())
            self.assertIsNone(screen._window_handle())  # beklenen pencere gelmedi: hiçbir pencereye işlem yok
            screen_control.set_work_window(0x7FFFFFF0)  # kapanmış pencere: kullanıcının önündeki pencereye düşer
            self.assertIsNone(screen._check_can_act())
            self.assertNotEqual(screen._window_handle(), 0x7FFFFFF0)
        finally:
            screen.new_turn()

    def test_focus_guard_returns_focus_only_when_the_app_took_it(self):
        import screen_control
        guard = screen_control.FocusGuard.__new__(screen_control.FocusGuard)
        guard.before = 111  # kullanıcının penceresi
        with mock.patch("win32gui.GetForegroundWindow", return_value=222), \
                mock.patch("win32gui.IsWindow", return_value=True), \
                mock.patch.object(screen_control, "restore_focus") as restore, \
                mock.patch.object(screen_control, "raise_window"):
            with mock.patch.object(screen_control, "_same_app_window", return_value=False):
                guard.settle(333, wait=0.2)  # kullanıcı kendisi başka bir programa geçti
            restore.assert_not_called()
            with mock.patch.object(screen_control, "_same_app_window", return_value=True):
                started = time.time()
                guard.settle(333, wait=0.2)  # uygulama odağı her seferinde yeniden kapıyor
            self.assertEqual(restore.call_count, 3)
            self.assertLess(time.time() - started, 3.0)

    def test_screen_target_cleaning(self):
        self.assertEqual(clean_target("#43 buton 'Logaritma'"), "Logaritma")
        self.assertEqual(clean_target("buton 'Artı'"), "Artı")
        self.assertEqual(clean_target('"Kaydet"'), "Kaydet")
        self.assertEqual(clean_target("#12"), "#12")
        self.assertEqual(clean_target("Yedi"), "Yedi")


if __name__ == "__main__":
    unittest.main()
