"""Sunucu ve sohbet deposu testleri: sahte bir ajanla WebSocket akışı, sohbetlerin kaydı ve API."""
import sys
import tempfile
import time
import unittest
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
        self.assertIn("Corvus", self.client.get("/").text)
        self.assertTrue(self.client.get("/api/durum").json()["llm_ready"])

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


class MiniWindowTests(unittest.TestCase):
    """Küçük pencere: sayfa, pencere türünün izlenmesi, sunucudan küçük pencereye mesaj, pencere açma isteği."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.opened = []
        desktop = type("D", (), {"ac": lambda s, tur: self.opened.append(tur)})()
        self.app = create_app(FakeAgent(), ConversationStore(Path(self.tmp.name)), masaustu=desktop)
        self.client = TestClient(self.app)

    def test_page(self):
        from masaustu import MINI_TITLE
        page = self.client.get("/mini").text
        # Pencere Windows'ta bu başlıkla bulunup sağ alta yerleştirilir.
        self.assertIn(f"<title>{MINI_TITLE}</title>", page)

    def test_mini_is_tracked_and_receives_messages(self):
        with self.client:  # lifespan: olay döngüsü kaydedilsin
            self.assertFalse(self.app.state.mini_acik())
            with self.client.websocket_connect("/ws"):
                self.assertFalse(self.app.state.mini_acik())  # büyük pencere sayılmaz
            with self.client.websocket_connect("/ws?tur=mini") as ws:
                self.assertTrue(self.app.state.mini_acik())
                self.assertTrue(self.app.state.mini_mesaj({"tip": "dinle"}))
                self.assertEqual(ws.receive_json(), {"tip": "dinle"})
            self.assertFalse(self.app.state.mini_acik())
            self.assertFalse(self.app.state.mini_mesaj({"tip": "dinle"}))

    def test_open_window_request(self):
        self.assertTrue(self.client.post("/api/pencere", json={"tur": "tam"}).json()["ok"])
        self.assertEqual(self.client.post("/api/pencere", json={"tur": "baska"}).status_code, 400)
        for _ in range(50):
            if self.opened:
                break
            time.sleep(0.02)
        self.assertEqual(self.opened, ["tam"])

    def test_open_window_needs_desktop(self):
        client = TestClient(create_app(FakeAgent(), ConversationStore(Path(self.tmp.name))))
        self.assertEqual(client.post("/api/pencere", json={"tur": "mini"}).status_code, 404)


class WakeWordTests(unittest.TestCase):
    def test_missing_model_is_reported_not_raised(self):
        from uyandirma import model_dosyalari
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(model_dosyalari(Path(tmp) / "yok"))
            for name in ["encoder-epoch-12-avg-2-chunk-16-left-64.onnx", "encoder-epoch-12-avg-2-chunk-16-left-64.int8.onnx",
                         "decoder-epoch-12-avg-2-chunk-16-left-64.onnx", "joiner-epoch-12-avg-2-chunk-16-left-64.onnx",
                         "tokens.txt"]:
                (Path(tmp) / name).write_text("")
            self.assertIsNone(model_dosyalari(Path(tmp)))  # bpe.model eksik
            (Path(tmp) / "bpe.model").write_text("")
            found = model_dosyalari(Path(tmp))
            self.assertIn("int8", found["encoder"].name)

    def test_non_ascii_model_path_is_copied(self):
        from uyandirma import _ascii_yol
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "kişisel asistan"
            folder.mkdir()
            (folder / "bpe.model").write_text("x")
            copied = _ascii_yol({"bpe": folder / "bpe.model"})
            self.assertTrue(str(copied["bpe"]).isascii())
            self.assertEqual(copied["bpe"].read_text(), "x")


if __name__ == "__main__":
    unittest.main()
