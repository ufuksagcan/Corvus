"""Görme modeli (Qwen3-VL), yazı tanıma (EasyOCR) ve kamera.

Ekran kontrolü screen_control.py'dedir; bu modül orada UI Automation'ın göremediği durumlar için
yedek olarak ve görüntüyle ilgili sorular için kullanılır.
"""
import json
import re
import threading
import time

import numpy as np
from PIL import Image

from config import config

_DESCRIBE_PROMPT = "Bu ekran görüntüsünde ne olduğunu Türkçe ve kısa olarak anlat: açık pencereler, önemli yazılar ve butonlar."
_CAMERA_PROMPT = "Bu kamera görüntüsünde ne olduğunu Türkçe ve kısa olarak anlat."
_GROUNDING_PROMPT = (
    'Locate the UI element "{target}" in this screenshot. '
    'Output its bounding box in JSON format: [{{"bbox_2d": [x1, y1, x2, y2], "label": "..."}}]. '
    "If it is not visible, output []."
)


def _tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower().strip()


class VisionActionManager:
    def __init__(self):
        self.model = None
        self.processor = None
        self.device = None
        self.load_error = None
        self._ocr = None
        self._load_lock = threading.Lock()
        self._infer_lock = threading.Lock()

    # ---------------- Model yükleme ----------------
    def _pick_device(self) -> str:
        import torch
        if config.VISION_DEVICE != "auto":
            return config.VISION_DEVICE
        if torch.cuda.is_available():
            free, _ = torch.cuda.mem_get_info()
            if free > 5.5 * 1024**3:  # bf16 model (~4.3 GB) + çalışma payı
                return "cuda"
        return "cpu"

    def ensure_loaded(self) -> bool:
        with self._load_lock:
            if self.model is not None or self.load_error:
                return self.model is not None
            try:
                import torch
                from transformers import AutoModelForImageTextToText, AutoProcessor

                from llm_manager import disable_power_throttling
                disable_power_throttling()  # CPU'da çalışırken yavaş çekirdeklere itilmesin
                self.device = self._pick_device()
                # CPU'da float32, bfloat16'dan ~3 kat hızlı (ölçüldü); 8-bit ise kaliteyi bozuyor.
                dtype = torch.bfloat16 if self.device == "cuda" else torch.float32
                self.processor = AutoProcessor.from_pretrained(config.VISION_MODEL_ID)
                self.model = AutoModelForImageTextToText.from_pretrained(
                    config.VISION_MODEL_ID, dtype=dtype, device_map={"": self.device}
                ).eval()
                print(f"Görme modeli yüklendi: {config.VISION_MODEL_ID} -> {self.device}")
            except Exception as e:
                self.load_error = f"{type(e).__name__}: {e}"
                if isinstance(e, OSError):
                    self.load_error = ("Model dosyaları bulunamadı veya eksik indirilmiş. İnternete bağlıyken "
                                       f"`python data_fetcher.py` çalıştırın. (Ayrıntı: {e})")
                print(f"Görme modeli yüklenemedi: {self.load_error}")
            return self.model is not None

    def _read_text(self, image: Image.Image) -> list:
        """EasyOCR ile yazıları okur; OCR kullanılamıyorsa boş liste döner.

        Görüntü dosya yolu olarak değil dizi olarak verilir: OpenCV, "kişisel asistan" gibi
        Türkçe karakter içeren yollardaki dosyaları açamıyor."""
        if self._ocr is None:
            try:
                import easyocr
                # GPU'yu dil modeline bırakmak için OCR işlemcide çalışır.
                self._ocr = easyocr.Reader(["tr", "en"], gpu=False, verbose=False)
            except Exception as e:
                print(f"OCR kullanılamıyor ({type(e).__name__}: {e}). Modelleri indirmek için: python data_fetcher.py")
                self._ocr = False
        if not self._ocr:
            return []
        bgr = np.ascontiguousarray(np.asarray(image.convert("RGB"))[:, :, ::-1])
        return self._ocr.readtext(bgr)

    # ---------------- Model çıkarımı ----------------
    def _resize(self, image: Image.Image) -> Image.Image:
        image = image.convert("RGB")
        scale = config.VISION_MAX_SIDE / max(image.size)
        if scale < 1:
            image = image.resize((round(image.width * scale), round(image.height * scale)), Image.LANCZOS)
        return image

    def ask(self, image: Image.Image, prompt: str, max_new_tokens: int = 200) -> str:
        if not self.ensure_loaded():
            raise RuntimeError(f"Görme modeli yüklenemedi: {self.load_error}")
        import torch

        messages = [{"role": "user", "content": [{"type": "image", "image": self._resize(image)},
                                                 {"type": "text", "text": prompt}]}]
        with self._infer_lock, torch.inference_mode():
            inputs = self.processor.apply_chat_template(
                messages, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt"
            ).to(self.model.device)
            output = self.model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
        new_tokens = output[0][inputs["input_ids"].shape[1]:]
        return self.processor.decode(new_tokens, skip_special_tokens=True).strip()

    def describe(self, image: Image.Image, question: str = "", camera: bool = False) -> str:
        prompt = question.strip() or (_CAMERA_PROMPT if camera else _DESCRIBE_PROMPT)
        return self.ask(image, prompt)

    def locate_with_model(self, image: Image.Image, target: str) -> tuple[int, int] | None:
        answer = self.ask(image, _GROUNDING_PROMPT.format(target=target), max_new_tokens=128)
        match = re.search(r"\[\s*\{.*?\}\s*\]|\{.*?\}", answer, re.S)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError:
            return None
        item = data[0] if isinstance(data, list) and data else data
        if not isinstance(item, dict):
            return None
        # Qwen3-VL koordinatları görüntü boyutundan bağımsız olarak 0-1000 aralığında verir (ölçüldü:
        # OCR konumlarından 6-15 piksel sapma).
        if isinstance(item.get("bbox_2d"), list) and len(item["bbox_2d"]) == 4:
            x1, y1, x2, y2 = item["bbox_2d"]
            cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
        elif isinstance(item.get("point_2d"), list) and len(item["point_2d"]) == 2:
            cx, cy = item["point_2d"]
        else:
            return None
        return round(cx / 1000 * image.width), round(cy / 1000 * image.height)

    def locate_with_ocr(self, image: Image.Image, target: str) -> tuple[int, int] | None:
        wanted = _tr_lower(target)
        best, best_score = None, 0.0
        for bbox, text, prob in self._read_text(image):
            found = _tr_lower(text)
            if not found:
                continue
            if found == wanted:
                score = 2 + prob
            elif wanted in found or (len(found) >= 3 and found in wanted):
                score = 1 + prob * min(len(found), len(wanted)) / max(len(found), len(wanted))
            else:
                continue
            if score > best_score:
                (x1, y1), _, (x2, y2), _ = bbox
                best, best_score = (round((x1 + x2) / 2), round((y1 + y2) / 2)), score
        return best

    # ---------------- Kamera ----------------
    def capture_camera(self) -> tuple[Image.Image | None, str | None]:
        import cv2
        cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        try:
            if not cap.isOpened():
                return None, None
            frame = None
            for _ in range(8):  # ilk kareler genelde karanlık olur; pozlamanın oturmasını bekle
                ok, current = cap.read()
                if ok:
                    frame = current
                time.sleep(0.05)
            if frame is None:
                return None, None
            image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            path = config.OUTPUT_DIR / "kamera.jpg"
            image.save(path, quality=85)  # cv2.imwrite Türkçe karakterli yollara yazamıyor
            return image, str(path)
        finally:
            cap.release()

    def describe_camera(self, question: str = "") -> tuple[str, str | None]:
        image, path = self.capture_camera()
        if image is None:
            return "Kamera açılamadı. Kameranın bağlı olduğundan ve başka bir programın kullanmadığından emin olun.", None
        return f"Kamera görüntüsü: {self.describe(image, question, camera=True)}", path
