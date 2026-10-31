"""Sohbetlerin diskte saklanması (her sohbet sohbetler/<id>.json dosyasında).

Görünen mesaj biçimi:
  kullanıcı: {"rol": "user", "metin": ..., "zaman": ..., "sesli": bool}
  asistan:   {"rol": "assistant", "metin": ..., "adimlar": [...], "zaman": ..., "begeni": None|True|False, "hata": bool}
"""
from __future__ import annotations
import json
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from config import config


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def make_title(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= 48 else text[:47].rsplit(" ", 1)[0] + "…"


class ConversationStore:
    def __init__(self, folder: Path | None = None):
        self.folder = Path(folder or config.CONVERSATIONS_DIR)
        self.folder.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def _path(self, conversation_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{12}", conversation_id or ""):
            raise KeyError(conversation_id)
        return self.folder / f"{conversation_id}.json"

    def create(self, first_message: str) -> dict:
        conversation = {"id": uuid.uuid4().hex[:12], "baslik": make_title(first_message) or "Yeni sohbet",
                        "olusturma": _now(), "guncelleme": _now(), "mesajlar": []}
        self.save(conversation)
        return conversation

    def get(self, conversation_id: str) -> dict | None:
        try:
            path = self._path(conversation_id)
        except KeyError:
            return None
        if not path.exists():
            return None
        for delay in (0.05, 0.2, 0.5, 0):
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except PermissionError:  # OneDrive dosyayı kısa süre kilitlemiş olabilir
                time.sleep(delay)
            except (OSError, ValueError):
                return None
        return None

    def save(self, conversation: dict):
        conversation["guncelleme"] = _now()
        path = self._path(conversation["id"])
        text = json.dumps(conversation, ensure_ascii=False, indent=1)
        with self._lock:
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            # Yarım yazılmış dosya kalmasın diye önce .tmp yazılıp yerine konur. Windows'ta OneDrive ya da
            # virüs tarayıcısı yeni oluşan dosyayı kısa süre kilitler: replace PermissionError veriyordu, hata
            # sohbet akışını sessizce durduruyor, arayüz cevabı sonsuza kadar bekliyordu ("bayadır düşünüyor").
            for delay in (0.05, 0.1, 0.2, 0.4, 0.8, 1.5):
                try:
                    tmp.replace(path)
                    return
                except PermissionError:
                    time.sleep(delay)
            try:
                path.write_text(text, encoding="utf-8")  # son çare: doğrudan yaz
                tmp.unlink(missing_ok=True)
            except OSError as e:
                print(f"[sohbet] {path.name} kaydedilemedi: {e}", flush=True)

    def delete(self, conversation_id: str) -> bool:
        try:
            path = self._path(conversation_id)
        except KeyError:
            return False
        if path.exists():
            path.unlink()
            return True
        return False

    def rename(self, conversation_id: str, title: str) -> bool:
        conversation = self.get(conversation_id)
        if not conversation or not title.strip():
            return False
        conversation["baslik"] = make_title(title)
        self.save(conversation)
        return True

    def list(self) -> list[dict]:
        items = []
        for path in self.folder.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                items.append({"id": data["id"], "baslik": data["baslik"], "guncelleme": data["guncelleme"]})
            except (OSError, ValueError, KeyError):
                continue
        return sorted(items, key=lambda c: c["guncelleme"], reverse=True)

    @staticmethod
    def history(conversation: dict) -> list[dict]:
        """Modele verilecek geçmiş: yalnızca kullanıcı mesajları ve asistanın son cevapları."""
        return [{"role": m["rol"], "content": m["metin"]} for m in conversation["mesajlar"]
                if m.get("metin") and not m.get("hata")]
