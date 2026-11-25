import copy
import json
import os
import re
import threading
from pathlib import Path

import torch
import torch.nn.functional as F
from transformers import (
    AutoConfig,
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    StoppingCriteria,
    StoppingCriteriaList,
    TextIteratorStreamer,
)

from config import config

# Model bazen <tool_call> yerine <function_call> etiketi yazıyor (Kaggle, 2026-11-02: "yaşadığım yerde hava"
# isteğinde çağrı doğru, etiket yanlıştı ve kullanıcıya ham JSON gitti); ikisi de çağrı sayılır.
_TOOL_CALL_RE = re.compile(r"<(?:tool_call|function_call)>\s*(.*?)\s*(?:</(?:tool_call|function_call)>|\Z)", re.S)
_TOOL_TAG = "<tool_call>"
_TOOL_TAGS = ("<tool_call>", "<function_call>")

# Qwen3 model kartında önerilen örnekleme ayarları.
_SAMPLING = {
    True: {"temperature": 0.6, "top_p": 0.95, "top_k": 20},   # düşünme modu
    False: {"temperature": 0.7, "top_p": 0.8, "top_k": 20},   # hızlı mod
}


def _split_thinking(text: str) -> tuple[str, str]:
    """(düşünce, geri kalan metin) döndürür."""
    if "</think>" in text:
        reasoning, rest = text.split("</think>", 1)
        return reasoning.replace("<think>", "").strip(), rest
    if "<think>" in text:  # düşünme henüz bitmedi
        return text.split("<think>", 1)[1].strip(), ""
    return "", text


# JSON içinde işlem yazılmış sayı: {"saniye": 8*3600}. Zorlu testte hatırlatma çağrısı bu yüzden okunamıyordu.
_ARITH_VALUE_RE = re.compile(r'(:\s*)([\d.]+(?:\s*[-+*/]\s*[\d.()]+)+)(?=\s*[,}])')


def _arith_to_numbers(text: str) -> str:
    def calc(m):
        expr = m.group(2)
        if not re.fullmatch(r"[\d.\s+\-*/()]+", expr):
            return m.group(0)
        try:
            value = eval(expr, {"__builtins__": {}})  # yalnızca rakam ve dört işlem
        except Exception:
            return m.group(0)
        return m.group(1) + (str(int(value)) if float(value).is_integer() else str(value))
    return _ARITH_VALUE_RE.sub(calc, text)


def _parse_call(raw: str) -> dict:
    obj = None
    start = raw.find("{")
    if start != -1:
        for candidate in (raw[start:], _arith_to_numbers(raw[start:])):
            try:
                # raw_decode ilk geçerli JSON nesnesini okur, sondaki fazlalıkları ("}}" gibi) yok sayar.
                obj, _ = json.JSONDecoder().raw_decode(candidate)
                break
            except json.JSONDecodeError:
                pass
    if not isinstance(obj, dict) or not isinstance(obj.get("name"), str):
        return {"name": None, "arguments": {}, "raw": raw}
    args = obj.get("arguments") or {}
    if isinstance(args, str):
        try:
            args = json.loads(args)
        except json.JSONDecodeError:
            args = {}
    return {"name": obj["name"], "arguments": args if isinstance(args, dict) else {}}


# Model bazen aracı <tool_call> etiketi olmadan yazıyor: `save_memory {"bilgi": ...}` ya da çıplak JSON.
_BARE_CALL_RE = re.compile(r"^\s*[.`]?\s*([a-z_]+)`?\s*[:(]?\s*(\{.*\})\s*\)?\s*$", re.S)


_PY_CALL_RE = re.compile(r"^\s*`*\s*([a-z_]+)\((.*)\)\s*`*\s*$", re.S)


def _python_style_call(content: str, tool_names) -> dict | None:
    """`open_application("calc")` ya da `press_key(tus="enter")` gibi yazılmış çağrıyı çözer."""
    import ast

    from tool_schemas import TOOLS
    match = _PY_CALL_RE.match(content)
    if not match or match.group(1) not in tool_names:
        return None
    name = match.group(1)
    try:
        node = ast.parse(f"f({match.group(2)})", mode="eval").body
        positional = [ast.literal_eval(a) for a in node.args]
        args = {k.arg: ast.literal_eval(k.value) for k in node.keywords if k.arg}
    except (SyntaxError, ValueError):
        return None
    params = TOOLS[name]["function"]["parameters"]
    order = params["required"] + [p for p in params["properties"] if p not in params["required"]]
    args.update({key: value for key, value in zip(order, positional) if key not in args})
    return {"name": name, "arguments": args}


def _bare_call(content: str, tool_names) -> dict | None:
    python_style = _python_style_call(content, tool_names)
    if python_style:
        return python_style
    match = _BARE_CALL_RE.match(content)
    if match and match.group(1) in tool_names:
        try:
            args = json.loads(match.group(2))
        except json.JSONDecodeError:
            return None
        return {"name": match.group(1), "arguments": args if isinstance(args, dict) else {}}
    if content.startswith("{"):
        call = _parse_call(content)
        if call["name"] in tool_names:
            return call
    return None


def parse_model_output(text: str, tool_names=None) -> tuple[str, list[dict], str]:
    """Model çıktısını (kullanıcıya görünen metin, araç çağrıları, düşünce) olarak ayırır."""
    reasoning, text = _split_thinking(text)
    calls = [_parse_call(m.group(1)) for m in _TOOL_CALL_RE.finditer(text)]
    content = _TOOL_CALL_RE.sub("", text).strip()
    if not calls and tool_names:
        call = _bare_call(content, tool_names)
        if call:
            return "", [call], reasoning
    return content, calls, reasoning


def visible_stream_text(text: str) -> str:
    """Akış sırasında gösterilecek kısım: düşünce ve araç çağrısı blokları gizlenir."""
    _, text = _split_thinking(text)
    idx = min((i for i in (text.find(t) for t in _TOOL_TAGS) if i != -1), default=-1)
    if idx != -1:
        text = text[:idx]
    lt = text.rfind("<")
    if lt != -1 and any(t.startswith(text[lt:]) for t in _TOOL_TAGS):  # yarım kalmış "<tool_c" etiketi
        text = text[:lt]
    return text.strip()


def disable_power_throttling():
    """Windows'un bu süreci güç tasarrufu için kısmasını engeller.

    Windows, odaktaki pencereye ait olmayan süreçleri Intel hibrit işlemcilerde yavaş verimlilik
    çekirdeklerine iter. Asistan tarayıcıdan kullanıldığı için Python süreci hep arka planda sayılır.
    Ölçümde token başına işlemci süresi bu yüzden ~3 kat uzuyordu (GPU 25 ms, işlemci ~210 ms).
    """
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class _ThrottlingState(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    process = kernel32.GetCurrentProcess()
    # ControlMask: EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION, StateMask 0 = ikisi de kapalı.
    state = _ThrottlingState(1, 0x1 | 0x4, 0)
    kernel32.SetProcessInformation(process, 4, ctypes.byref(state), ctypes.sizeof(state))  # ProcessPowerThrottling
    kernel32.SetPriorityClass(process, 0x8000)  # ABOVE_NORMAL_PRIORITY_CLASS


class _StopOnEvent(StoppingCriteria):
    def __init__(self, event: threading.Event):
        self.event = event

    def __call__(self, input_ids, scores, **kwargs):
        return self.event.is_set()


class _CpuEmbedding(torch.nn.Module):
    """Kelime tablosunu (151.936 x 4.096, ~1,2 GB) GPU yerine RAM'de tutar.

    Her adımda tablodan yalnızca birkaç satır okunduğu için hız değişmez; açılan VRAM daha uzun
    sohbetlere yer bırakır. Tablo parametre olarak kaydedilmez: kaydedilseydi model.device "cpu"
    görünür ve transformers konum bilgilerini yanlış cihazda üretirdi.
    """

    def __init__(self, embedding: torch.nn.Embedding):
        super().__init__()
        self.weight_cpu = embedding.weight.detach().to("cpu")

    def forward(self, input_ids):
        return F.embedding(input_ids.to("cpu"), self.weight_cpu).to(input_ids.device)


class LLMManager:
    def __init__(self):
        self.model = None
        self.tokenizer = None
        self.load_error = None
        self.adapter_loaded = False
        self.device_desc = ""
        self._lock = threading.Lock()  # tek GPU: aynı anda tek üretim
        # Sabit istem öneki (sistem istemi + araç tanımları) -> (token'lar, KV önbelleği)
        self._prefix_cache: dict[str, tuple[torch.Tensor, object]] = {}
        self._load()

    def _load(self):
        disable_power_throttling()
        cuda = torch.cuda.is_available()
        if not cuda:
            print("UYARI: PyTorch CUDA görmüyor, model CPU'da çok yavaş çalışır. "
                  "requirements.txt içindeki GPU kurulum komutunu çalıştırın.")
        try:
            self.tokenizer = AutoTokenizer.from_pretrained(config.LLM_TOKENIZER_ID, token=config.HF_TOKEN)
            kwargs = {"dtype": torch.bfloat16, "device_map": {"": 0} if cuda else "cpu", "token": config.HF_TOKEN}
            model_cfg = AutoConfig.from_pretrained(config.LLM_MODEL_ID, token=config.HF_TOKEN)
            if getattr(model_cfg, "quantization_config", None) is None:
                kwargs["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True,
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_compute_dtype=torch.bfloat16,
                )
            model = AutoModelForCausalLM.from_pretrained(config.LLM_MODEL_ID, **kwargs)
            if cuda and config.EMBEDDINGS_ON_CPU:
                model.model.embed_tokens = _CpuEmbedding(model.model.embed_tokens)
                torch.cuda.empty_cache()

            adapter_dir = Path(config.LORA_ADAPTER_DIR)
            if (adapter_dir / "adapter_config.json").exists():
                from peft import PeftModel
                model = PeftModel.from_pretrained(model, str(adapter_dir))
                self.adapter_loaded = True
                print(f"LoRA adaptörü yüklendi: {adapter_dir}")

            model.eval()
            self.model = model
            if cuda:
                self._warmup()
                used = torch.cuda.memory_allocated() / 1024**3
                self.device_desc = f"{torch.cuda.get_device_name(0)} ({used:.1f} GB VRAM)"
            else:
                self.device_desc = "CPU"
            print(f"Dil modeli yüklendi: {config.LLM_MODEL_ID} -> {self.device_desc}")
        except Exception as e:
            self.load_error = f"{type(e).__name__}: {e}"
            if isinstance(e, OSError):
                self.load_error = ("Model dosyaları bulunamadı veya eksik indirilmiş. İnternete bağlıyken "
                                   f"`python data_fetcher.py` çalıştırın. (Ayrıntı: {e})")
            print(f"Dil modeli yüklenemedi: {self.load_error}")

    def _warmup(self):
        """GPU çekirdekleri ilk kullanımda hazırlanır (~15-20 sn) ve asistanın sabit istemi önbelleğe
        alınır. Bunlar kullanıcının ilk mesajında değil yükleme sırasında olsun diye kısa bir üretim yapılır."""
        from prompts import SISTEM_ISTEMI
        from tool_schemas import tools_list

        messages = [{"role": "system", "content": SISTEM_ISTEMI}, {"role": "user", "content": "Merhaba"}]
        self.generate(messages, tools_list(config.DANGEROUS_TOOLS_ENABLED, config.KOD_ARACLARINI_GOSTER), max_new_tokens=4)
        torch.cuda.empty_cache()  # ısınmada ayrılan geçici belleği diğer programlara geri ver

    def _cached_prefix(self, messages: list[dict], tools: list[dict] | None, input_ids: torch.Tensor):
        """İstem, önbellekteki sabit önekle başlıyorsa önekin KV önbelleğinin bir kopyasını döndürür.
        Böylece ~2.800 token'lık sistem istemi ve araç tanımları her istekte yeniden hesaplanmaz."""
        if not messages or messages[0]["role"] != "system" or not torch.cuda.is_available():
            return None
        prefix_text = self.tokenizer.apply_chat_template(messages[:1], tools=tools or None, tokenize=False)
        entry = self._prefix_cache.get(prefix_text)
        if entry is None:
            prefix_ids = self.tokenizer(prefix_text, return_tensors="pt", add_special_tokens=False).input_ids
            prefix_ids = prefix_ids.to(self.model.device)
            with torch.inference_mode():
                cache = self.model(prefix_ids, use_cache=True, logits_to_keep=1).past_key_values
            if len(self._prefix_cache) >= 2:  # araçlı ve araçsız (son adım) önek yeterli
                self._prefix_cache.clear()
            entry = self._prefix_cache[prefix_text] = (prefix_ids, cache)
        prefix_ids, cache = entry
        n = prefix_ids.shape[1]
        if input_ids.shape[1] <= n or not torch.equal(input_ids[0, :n], prefix_ids[0]):
            return None
        return copy.deepcopy(cache)

    @property
    def ready(self) -> bool:
        return self.model is not None

    def build_prompt(self, messages: list[dict], tools: list[dict] | None = None, thinking: bool | None = None) -> str:
        return self.tokenizer.apply_chat_template(
            messages,
            tools=tools or None,
            tokenize=False,
            add_generation_prompt=True,
            enable_thinking=config.THINKING if thinking is None else thinking,
        )

    def count_tokens(self, messages: list[dict], tools: list[dict] | None = None) -> int:
        return len(self.tokenizer(self.build_prompt(messages, tools), add_special_tokens=False)["input_ids"])

    def stream(self, messages: list[dict], tools: list[dict] | None = None, max_new_tokens: int | None = None,
               assistant_prefix: str = "", temperature: float | None = None, thinking: bool | None = None):
        """Üretilen metni parça parça üretir; her seferinde o ana kadarki metnin tamamını verir.
        assistant_prefix verilirse cevap o metinle başlatılır (ör. belirli bir araç çağrısının başı).
        temperature ve thinking verilirse varsayılan ayarların yerine kullanılır."""
        if not self.ready:
            raise RuntimeError(f"Dil modeli yüklenemedi: {self.load_error}")

        thinking = config.THINKING if thinking is None else thinking
        prompt = self.build_prompt(messages, tools, thinking) + assistant_prefix
        inputs = self.tokenizer(prompt, return_tensors="pt", add_special_tokens=False).to(self.model.device)
        streamer = TextIteratorStreamer(self.tokenizer, skip_prompt=True, skip_special_tokens=True, timeout=600)
        stop_event = threading.Event()
        eos_ids = {self.tokenizer.convert_tokens_to_ids("<|im_end|>"),
                   self.tokenizer.convert_tokens_to_ids("<|endoftext|>"), self.tokenizer.eos_token_id}
        # Cevap uzunluğunu model belirler (bitince kendisi durur); üst sınır yalnızca GPU belleğidir.
        room = config.MAX_CONTEXT_TOKENS - inputs["input_ids"].shape[1]
        gen_kwargs = dict(
            **inputs,
            streamer=streamer,
            max_new_tokens=max_new_tokens or max(config.ANSWER_RESERVE_TOKENS, room),
            do_sample=True,
            # Düşünme modunda Qwen düşük sıcaklıkta tekrar döngüsüne girebilir; önerilen değerler kullanılır.
            **{**_SAMPLING[thinking], **({"temperature": temperature} if temperature and not thinking else {})},
            eos_token_id=[i for i in eos_ids if i is not None],
            pad_token_id=self.tokenizer.pad_token_id or self.tokenizer.eos_token_id,
            stopping_criteria=StoppingCriteriaList([_StopOnEvent(stop_event)]),
        )
        errors = []

        def _run():
            try:
                with torch.inference_mode():
                    self.model.generate(**gen_kwargs)
            except Exception as e:  # hata akışı kilitlemesin
                errors.append(e)
                streamer.end()

        with self._lock:
            cache = self._cached_prefix(messages, tools, inputs["input_ids"])
            if cache is not None:
                gen_kwargs["past_key_values"] = cache
            thread = threading.Thread(target=_run, daemon=True)
            thread.start()
            text = assistant_prefix
            try:
                for chunk in streamer:
                    text += chunk
                    yield text
            finally:
                # Arayüzde "durdur"a basılırsa üretim de durur.
                stop_event.set()
                thread.join()
        if errors:
            raise errors[0]

    def generate(self, messages: list[dict], tools: list[dict] | None = None, max_new_tokens: int | None = None,
                 assistant_prefix: str = "", thinking: bool | None = None, temperature: float | None = None) -> str:
        text = ""
        for text in self.stream(messages, tools, max_new_tokens, assistant_prefix, temperature, thinking):
            pass
        return text
