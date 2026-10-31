"""Sunucu ve sohbet deposu testleri: sahte bir ajanla WebSocket akışı, sohbetlerin kaydı ve API."""
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from conversation_store import ConversationStore, make_title  # noqa: E402
from main_agent import AgentEvent  # noqa: E402
from server import create_app  # noqa: E402


class FakeAgent:
    def __init__(self):
        self.tools = type("T", (), {"notify": None})()
        self.memory = type("M", (), {"list_all": lambda s: [("mem_1", "Kahveyi sütsüz içer.")],
                                     "delete": lambda s, i: i == "mem_1"})()
        self.feedback = []
        self.histories = []

    def status(self):
        return {"llm_ready": True, "llm_loading": False, "llm_error": None, "llm_device": "test", "adapter": False}

    def run(self, text, history, cancel):
        self.histories.append(history)
        yield AgentEvent("tool_call", tool="get_weather", arguments={"konum": "Kadıköy"})
        yield AgentEvent("tool_result", text="Kadıköy: 22 °C", tool="get_weather")
        yield AgentEvent("partial", "Kadıköy'de")
        yield AgentEvent("final", f"Cevap: {text}")

    def remember(self, text):
        return "Hafızaya kaydedildi."

    def record_feedback(self, answer, liked):
        self.feedback.append((answer, liked))


class StoreTests(unittest.TestCase):
    def test_create_list_history_rename_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ConversationStore(Path(tmp))
            conv = store.create("Bu hafta İstanbul'da yağmur yağacak mı acaba, bir bakar mısın lütfen?")
            self.assertTrue(conv["baslik"].endswith("…") and len(conv["baslik"]) <= 48)
            conv["mesajlar"] += [{"rol": "user", "metin": "soru"},
                                 {"rol": "assistant", "metin": "hata", "hata": True},
                                 {"rol": "assistant", "metin": "cevap"}]
            store.save(conv)
            self.assertEqual(store.history(store.get(conv["id"])),
                             [{"role": "user", "content": "soru"}, {"role": "assistant", "content": "cevap"}])
            self.assertTrue(store.rename(conv["id"], "Hava"))
            self.assertEqual(store.list()[0]["baslik"], "Hava")
            self.assertIsNone(store.get("../../etc"))  # geçersiz kimlik dosya yoluna dönüşmez
            self.assertTrue(store.delete(conv["id"]))
            self.assertEqual(store.list(), [])

    def test_title(self):
        self.assertEqual(make_title("  Merhaba   dünya "), "Merhaba dünya")


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.agent = FakeAgent()
        self.store = ConversationStore(Path(self.tmp.name))
        self.client = TestClient(create_app(self.agent, self.store))

    def _turn(self, ws, text, conversation_id=None):
        ws.send_json({"tip": "gonder", "sohbet_id": conversation_id, "metin": text})
        events = []
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["tip"] == "son":
                return events

    def test_page_and_status(self):
        self.assertIn("Kişisel Asistan", self.client.get("/").text)
        self.assertTrue(self.client.get("/api/durum").json()["llm_ready"])
        self.assertEqual(self.client.get("/api/durum").json()["acik_pencere"], 0)
        with self.client.websocket_connect("/ws"):
            self.assertEqual(self.client.get("/api/durum").json()["acik_pencere"], 1)

    def test_chat_flow_is_streamed_and_saved(self):
        with self.client.websocket_connect("/ws") as ws:
            events = self._turn(ws, "Kadıköy'de hava nasıl?")
            kinds = [e["tip"] for e in events]
            self.assertEqual(kinds[0], "sohbet")
            self.assertIn("arac", kinds)
            self.assertIn("arac_sonuc", kinds)
            self.assertEqual(events[-1]["metin"], "Cevap: Kadıköy'de hava nasıl?")
            conversation_id = events[0]["sohbet"]["id"]
            self._turn(ws, "Ya yarın?", conversation_id)  # aynı sohbette devam: geçmiş ajana gider
        self.assertEqual(self.agent.histories[1][0], {"role": "user", "content": "Kadıköy'de hava nasıl?"})
        conv = self.client.get(f"/api/sohbetler/{conversation_id}").json()
        self.assertEqual([m["rol"] for m in conv["mesajlar"]], ["user", "assistant", "user", "assistant"])
        self.assertEqual(conv["mesajlar"][1]["adimlar"][0]["arac"], "get_weather")
        self.assertEqual(self.client.get("/api/sohbetler").json()[0]["id"], conversation_id)

        self.client.post("/api/geri-bildirim", json={"sohbet_id": conversation_id, "mesaj_index": 1, "begeni": True})
        self.assertEqual(self.agent.feedback, [("Cevap: Kadıköy'de hava nasıl?", True)])
        self.assertTrue(self.client.get(f"/api/sohbetler/{conversation_id}").json()["mesajlar"][1]["begeni"])
        self.assertTrue(self.client.delete(f"/api/sohbetler/{conversation_id}").json()["ok"])

    def test_memory_api(self):
        self.assertEqual(self.client.get("/api/hafiza").json(), [{"id": "mem_1", "metin": "Kahveyi sütsüz içer."}])
        self.assertTrue(self.client.delete("/api/hafiza/mem_1").json()["ok"])
        self.assertEqual(self.client.post("/api/hafiza", json={"metin": "x"}).json()["mesaj"], "Hafızaya kaydedildi.")

    def test_only_web_links_can_be_opened(self):
        self.assertEqual(self.client.post("/api/ac", json={"url": "file:///C:/Windows/system32"}).status_code, 400)


class SingleInstanceTests(unittest.TestCase):
    """Simgeye ikinci kez tıklanınca ikinci pencere ve ikinci model yüklemesi olmamalı."""

    def _run(self, *, another, server_up, focused, windows=0):
        import app

        opened = []
        with mock.patch.object(app, "_another_instance_running", return_value=another), \
                mock.patch.object(app, "_server_up", return_value=server_up), \
                mock.patch.object(app, "_focus_existing_window", return_value=focused), \
                mock.patch.object(app, "_open_window_count", return_value=windows), \
                mock.patch.object(app, "open_window", side_effect=lambda *a, **k: opened.append(k)), \
                mock.patch.object(sys, "argv", ["app.py"]):
            app.main()
        return opened

    def test_second_click_while_loading_opens_nothing(self):
        self.assertEqual(self._run(another=True, server_up=False, focused=True), [])
        self.assertEqual(self._run(another=True, server_up=False, focused=False), [])

    def test_click_while_window_open_only_focuses(self):
        self.assertEqual(self._run(another=True, server_up=True, focused=True), [])

    def test_server_without_window_gets_one_window(self):
        self.assertEqual(self._run(another=False, server_up=True, focused=False), [{"wait": False}])
        self.assertEqual(self._run(another=False, server_up=True, focused=False, windows=1), [])


class TrayTests(unittest.TestCase):
    def test_tray_click_focuses_or_opens(self):
        import app

        opened = []
        with mock.patch.object(app, "open_window", side_effect=lambda *a, **k: opened.append(k)), \
                mock.patch.object(app, "_focus_existing_window", return_value=True):
            app.show_window("http://x")
        self.assertEqual(opened, [])
        for up in (True, False):
            with mock.patch.object(app, "open_window", side_effect=lambda *a, **k: opened.append(k)), \
                    mock.patch.object(app, "_focus_existing_window", return_value=False), \
                    mock.patch.object(app, "_server_up", return_value=up):
                app.show_window("http://x")
        self.assertEqual(opened, [{"wait": False}, {"wait": True}])

    def _fake_pystray(self):
        class Icon:
            def __init__(self, name, image, title, menu):
                self.title, self.menu, self.stopped, self.notes = title, menu, False, []

            def run(self):
                pass

            def stop(self):
                self.stopped = True

            def notify(self, text, title):
                self.notes.append(text)

        class MenuItem:
            def __init__(self, text, action, default=False):
                self.text, self.action, self.default = text, action, default

        class Menu:
            SEPARATOR = None

            def __init__(self, *items):
                self.items = [i for i in items if i]

        return type("pystray", (), {"Icon": Icon, "MenuItem": MenuItem, "Menu": Menu})

    def test_tray_menu_opens_and_closes(self):
        import tepsi

        calls = []
        with mock.patch.dict(sys.modules, {"pystray": self._fake_pystray()}):
            tray = tepsi.tepsi_olustur("Kişisel Asistan", ac=lambda: calls.append("ac"),
                                       kapat=lambda: calls.append("kapat"))
        self.assertIsNotNone(tray)
        ac, kapat = tray.icon.menu.items
        self.assertTrue(ac.default)  # sol tık pencereyi açar
        ac.action()
        kapat.action()
        self.assertEqual(calls, ["ac", "kapat"])
        self.assertTrue(tray.icon.stopped)
        tray.pencere_kapandi()
        tray.pencere_kapandi()
        self.assertEqual(len(tray.icon.notes), 1)  # ipucu yalnızca bir kez

    def test_without_pystray_falls_back(self):
        import tepsi

        with mock.patch.dict(sys.modules, {"pystray": None}):
            self.assertIsNone(tepsi.tepsi_olustur("x", ac=lambda: None, kapat=lambda: None))


if __name__ == "__main__":
    unittest.main()
