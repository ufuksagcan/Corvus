"""Uygulamanın web sunucusu: arayüzü sunar, cevapları WebSocket üzerinden anlık akıtır.

Tek bir sohbet üzerinden her şey yapılır; sesli sohbet tarayıcı tarafında (Web Speech API) çalışır:
konuşma yazıya dökülüp buraya metin olarak gelir, cevap metin olarak akar ve cümle cümle okunur.
"""
import asyncio
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import PROJE_DIZINI, config
from conversation_store import ConversationStore, _now
from main_agent import AgentEvent

UI_DIR = PROJE_DIZINI / "arayuz"
_NO_CACHE = {"Cache-Control": "no-store"}


def image_url(path: str | None) -> str | None:
    if not path:
        return None
    try:
        rel = Path(path).resolve().relative_to(config.OUTPUT_DIR.resolve()).as_posix()
    except ValueError:
        return None
    return f"/ciktilar/{rel}?t={int(time.time() * 1000)}"


class TitleIn(BaseModel):
    baslik: str


class MemoryIn(BaseModel):
    metin: str


class FeedbackIn(BaseModel):
    sohbet_id: str
    mesaj_index: int
    begeni: bool | None


class UrlIn(BaseModel):
    url: str


class WindowIn(BaseModel):
    tur: str  # "mini" (küçük pencere) ya da "tam" (büyük pencere)


def create_app(agent, store: ConversationStore | None = None, on_all_closed=None, masaustu=None) -> FastAPI:
    """masaustu: pencereleri açan nesne (masaustu.Masaustu); yoksa /api/pencere çalışmaz (testler, sunucu kipi)."""
    store = store or ConversationStore()
    clients: dict[WebSocket, str] = {}  # pencere -> tür ("tam" ya da "mini")
    send_locks: dict[WebSocket, asyncio.Lock] = {}
    state = {"loop": None, "last_client": time.time(), "had_client": False}

    @asynccontextmanager
    async def lifespan(_app):
        state["loop"] = asyncio.get_running_loop()
        watcher = asyncio.create_task(_watch_clients()) if on_all_closed else None
        yield
        if watcher:
            watcher.cancel()

    app = FastAPI(title=config.APP_TITLE, lifespan=lifespan)
    app.mount("/static", StaticFiles(directory=UI_DIR), name="static")
    app.mount("/ciktilar", StaticFiles(directory=config.OUTPUT_DIR), name="ciktilar")

    async def send(ws: WebSocket, data: dict):
        """Pencere kapanmışsa hata vermez; cevap yine de sohbete kaydedilir."""
        try:
            async with send_locks.setdefault(ws, asyncio.Lock()):
                await ws.send_json(data)
        except Exception:
            pass

    # ---------------- Hatırlatmalar ----------------
    def notify(message: str) -> bool:
        """Hatırlatma zamanı gelince açık pencerelere gönderir; pencere yoksa False döner."""
        loop = state["loop"]
        if not clients or loop is None:
            return False

        async def broadcast():
            for ws in list(clients):
                await send(ws, {"tip": "hatirlatma", "metin": message})

        asyncio.run_coroutine_threadsafe(broadcast(), loop)
        return True

    agent.tools.notify = notify

    # ---------------- Küçük pencere ----------------
    def mini_open() -> bool:
        return "mini" in clients.values()

    def mini_message(data: dict) -> bool:
        """Küçük pencereye başka bir iş parçacığından mesaj gönderir ('dinle', 'kapat')."""
        loop = state["loop"]
        targets = [ws for ws, kind in list(clients.items()) if kind == "mini"]
        if not targets or loop is None:
            return False

        async def deliver():
            for ws in targets:
                await send(ws, data)

        asyncio.run_coroutine_threadsafe(deliver(), loop)
        return True

    async def _watch_clients():
        """Pencere kapatılınca (ve yenilenmek üzere değilse) uygulamayı kapatır."""
        while True:
            await asyncio.sleep(5)
            if state["had_client"] and not clients and time.time() - state["last_client"] > 20:
                on_all_closed()
                return
            # Açılış ekranı arayüze geçemeden kapatıldıysa model GPU'da boşuna kalmasın.
            if not state["had_client"] and time.time() - state["last_client"] > 300:
                on_all_closed()
                return

    # ---------------- Sayfa ve durum ----------------
    @app.get("/")
    def index():
        return FileResponse(UI_DIR / "index.html", headers=_NO_CACHE)

    @app.get("/mini")
    def mini():
        return FileResponse(UI_DIR / "mini.html", headers=_NO_CACHE)

    @app.get("/api/durum")
    def status():
        return {**agent.status(), "baslik": config.APP_TITLE}

    # ---------------- Sohbetler ----------------
    @app.get("/api/sohbetler")
    def list_conversations():
        return store.list()

    @app.get("/api/sohbetler/{cid}")
    def get_conversation(cid: str):
        conversation = store.get(cid)
        if not conversation:
            raise HTTPException(404, "Sohbet bulunamadı")
        return conversation

    @app.delete("/api/sohbetler/{cid}")
    def delete_conversation(cid: str):
        return {"ok": store.delete(cid)}

    @app.patch("/api/sohbetler/{cid}")
    def rename_conversation(cid: str, body: TitleIn):
        return {"ok": store.rename(cid, body.baslik)}

    @app.post("/api/geri-bildirim")
    def feedback(body: FeedbackIn):
        conversation = store.get(body.sohbet_id)
        if not conversation or not 0 <= body.mesaj_index < len(conversation["mesajlar"]):
            raise HTTPException(404, "Mesaj bulunamadı")
        message = conversation["mesajlar"][body.mesaj_index]
        message["begeni"] = body.begeni
        store.save(conversation)
        if body.begeni is not None:
            agent.record_feedback(message.get("metin", ""), body.begeni)
        return {"ok": True}

    # ---------------- Hafıza ----------------
    @app.get("/api/hafiza")
    def list_memory():
        return [{"id": i, "metin": t} for i, t in agent.memory.list_all()]

    @app.post("/api/hafiza")
    def add_memory(body: MemoryIn):
        return {"mesaj": agent.remember(body.metin)}

    @app.delete("/api/hafiza/{memory_id}")
    def delete_memory(memory_id: str):
        return {"ok": agent.memory.delete(memory_id)}

    # ---------------- Bağlantılar ----------------
    @app.post("/api/ac")
    def open_link(body: UrlIn):
        """Cevaplardaki bağlantılar kullanıcının kendi varsayılan tarayıcısında açılır."""
        if not re.match(r"https?://", body.url):
            raise HTTPException(400, "Yalnızca http(s) bağlantıları açılabilir")
        os.startfile(body.url)
        return {"ok": True}

    @app.post("/api/pencere")
    def open_window(body: WindowIn):
        """Küçük pencereden büyük pencereye geçiş (ve tersi)."""
        if masaustu is None:
            raise HTTPException(404, "Pencere açma bu kipte yok")
        if body.tur not in ("mini", "tam"):
            raise HTTPException(400, "Bilinmeyen pencere türü")
        threading.Thread(target=masaustu.ac, args=(body.tur,), daemon=True).start()
        return {"ok": True}

    # ---------------- Sohbet akışı ----------------
    async def run_turn(ws: WebSocket, data: dict, cancel: threading.Event):
        text = (data.get("metin") or "").strip()
        if not text:
            return
        conversation = store.get(data.get("sohbet_id") or "")
        if conversation is None:
            conversation = store.create(text)
            await send(ws, {"tip": "sohbet", "sohbet": {"id": conversation["id"], "baslik": conversation["baslik"]}})
        history = store.history(conversation)
        conversation["mesajlar"].append({"rol": "user", "metin": text, "zaman": _now(), "sesli": bool(data.get("sesli"))})
        store.save(conversation)

        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()

        def worker():
            try:
                for event in agent.run(text, history, cancel):
                    loop.call_soon_threadsafe(queue.put_nowait, event)
            except Exception as e:
                loop.call_soon_threadsafe(queue.put_nowait, AgentEvent("error", f"{type(e).__name__}: {e}"))
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        threading.Thread(target=worker, daemon=True, name="ajan").start()
        reply = {"rol": "assistant", "metin": "", "adimlar": [], "zaman": _now(), "begeni": None, "hata": False}
        started, last_partial = 0.0, 0.0
        while (event := await queue.get()) is not None:
            if event.kind == "partial":
                now = time.monotonic()
                if now - last_partial >= 0.04:  # saniyede ~25 güncelleme yeterli
                    last_partial = now
                    await send(ws, {"tip": "parca", "metin": event.text})
            elif event.kind == "status":
                await send(ws, {"tip": "durum", "metin": event.text})
            elif event.kind == "tool_call":
                started = time.monotonic()
                reply["adimlar"].append({"arac": event.tool, "argumanlar": event.arguments})
                await send(ws, {"tip": "arac", "index": len(reply["adimlar"]) - 1, "adim": reply["adimlar"][-1]})
            elif event.kind == "tool_result":
                step = reply["adimlar"][-1]
                step.update(sonuc=event.text[:4000], gorsel=image_url(event.image), engellendi=event.blocked,
                            sure=round(time.monotonic() - started, 1))
                await send(ws, {"tip": "arac_sonuc", "index": len(reply["adimlar"]) - 1, "adim": step})
            elif event.kind in ("final", "error"):
                reply["metin"], reply["hata"] = event.text, event.kind == "error"
        conversation["mesajlar"].append(reply)
        store.save(conversation)
        await send(ws, {"tip": "son", "metin": reply["metin"], "hata": reply["hata"],
                        "mesaj_index": len(conversation["mesajlar"]) - 1, "sohbet_id": conversation["id"]})

    @app.websocket("/ws")
    async def websocket(ws: WebSocket):
        await ws.accept()
        clients[ws] = "mini" if ws.query_params.get("tur") == "mini" else "tam"
        state["had_client"] = True
        active: asyncio.Task | None = None
        cancel = threading.Event()
        try:
            while True:
                data = await ws.receive_json()
                if data.get("tip") == "gonder":
                    if active and not active.done():
                        await send(ws, {"tip": "uyari", "metin": "Önceki cevap bitmeden yeni mesaj gönderilemez."})
                        continue
                    cancel = threading.Event()
                    active = asyncio.create_task(run_turn(ws, data, cancel))
                elif data.get("tip") == "durdur":
                    cancel.set()
        except WebSocketDisconnect:
            cancel.set()
        finally:
            clients.pop(ws, None)
            send_locks.pop(ws, None)
            state["last_client"] = time.time()

    app.state.mini_acik = mini_open
    app.state.mini_mesaj = mini_message
    return app
