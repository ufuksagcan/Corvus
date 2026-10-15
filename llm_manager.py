import json
import os
import re
import threading

import requests

from config import config

_TOOL_CALL_RE = re.compile(r"<tool_call>\s*(.*?)\s*(?:</tool_call>|\Z)", re.S)
_TOOL_TAG = "<tool_call>"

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


def _parse_call(raw: str) -> dict:
    obj = None
    start = raw.find("{")
    if start != -1:
        try:
            # raw_decode ilk geçerli JSON nesnesini okur, sondaki fazlalıkları ("}}" gibi) yok sayar.
            obj, _ = json.JSONDecoder().raw_decode(raw[start:])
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
    idx = text.find(_TOOL_TAG)
    if idx != -1:
        text = text[:idx]
    lt = text.rfind("<")
    if lt != -1 and _TOOL_TAG.startswith(text[lt:]):  # yarım kalmış "<tool_c" etiketi
        text = text[:lt]
    return text.strip()


def disable_power_throttling(pid: int | None = None):
    """Windows'un bu süreci (ya da pid verilen süreci) güç tasarrufu için kısmasını engeller.

    Windows, odaktaki pencereye ait olmayan süreçleri Intel hibrit işlemcilerde yavaş verimlilik
    çekirdeklerine iter. Asistan tarayıcıdan kullanıldığı için Python süreci ve llama-server hep arka
    planda sayılır. Ölçümde token başına işlemci süresi bu yüzden ~3 kat uzuyordu.
    """
    if os.name != "nt":
        return
    import ctypes
    from ctypes import wintypes

    class _ThrottlingState(ctypes.Structure):
        _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.GetCurrentProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel32.SetPriorityClass.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    # PROCESS_SET_INFORMATION
    process = kernel32.GetCurrentProcess() if pid is None else kernel32.OpenProcess(0x0200, False, pid)
    if not process:
        return
    # ControlMask: EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION, StateMask 0 = ikisi de kapalı.
    state = _ThrottlingState(1, 0x1 | 0x4, 0)
    kernel32.SetProcessInformation(process, 4, ctypes.byref(state), ctypes.sizeof(state))  # ProcessPowerThrottling
    kernel32.SetPriorityClass(process, 0x8000)  # ABOVE_NORMAL_PRIORITY_CLASS
    if pid is not None:
        kernel32.CloseHandle(process)


class LLMManager:
    """Dil modelini llama.cpp (llama-server) ile çalıştırır.

    İstem, eğitimdekiyle birebir aynı olsun diye resmi Qwen sohbet şablonuyla burada kurulur ve sunucuya
    token olarak verilir. Sunucu, bir önceki istemle ortak başlangıcı (sistem istemi + araç tanımları)
    yeniden hesaplamaz (cache_prompt)."""

    def __init__(self):
        self.tokenizer = None
        self.load_error = None
        self.adapter_loaded = False
        self.device_desc = ""
        self.profile = None
        self.context_tokens = config.MAX_CONTEXT_TOKENS or 8192
        self.seed = None  # testlerde tekrarlanabilirlik için verilebilir
        self._server = None
        self._lock = threading.Lock()  # tek sohbet yuvası: aynı anda tek üretim
        self._load()

    def _load(self):
        disable_power_throttling()
        try:
            import donanim
            import llama_sunucu
            from transformers import AutoTokenizer

            hw = donanim.oku()
            self.profile = donanim.profil_sec(hw)
            print(f"Donanım: {hw.ozet()}\nSeçilen ayar: {self.profile.aciklama} ({self.profile.arka_uc})")
            self.tokenizer = AutoTokenizer.from_pretrained(config.LLM_TOKENIZER_ID, token=config.HF_TOKEN)
            model_path = llama_sunucu.model_yolu(self.profile.model)
            program = llama_sunucu.program_yolu(self.profile.arka_uc)
            lora = config.LORA_ADAPTER_GGUF
            lora = lora if self.profile.model == config.LORA_ADAPTER_MODEL and lora.exists() else None
            self._server = llama_sunucu.LlamaSunucu(program, model_path, self.profile.baglam,
                                                    self.profile.gpu_katman, lora)
            self._server.baslat()
            self.adapter_loaded = lora is not None
            if self.adapter_loaded:
                print(f"LoRA adaptörü yüklendi: {lora}")
            self.context_tokens = self.profile.baglam
            device = hw.gpu.ad if hw.gpu and self.profile.gpu_katman else "İşlemci"
            self.device_desc = f"{device} · {self.profile.aciklama}"
            self._warmup()
            print(f"Dil modeli hazır: {self.device_desc}")
        except Exception as e:
            self.load_error = f"{type(e).__name__}: {e}"
            if isinstance(e, OSError):  # requests hataları da OSError
                self.load_error = ("Model ya da llama.cpp dosyaları indirilemedi veya eksik. İnternete bağlıyken "
                                   f"`python data_fetcher.py` çalıştırın. (Ayrıntı: {e})")
            print(f"Dil modeli yüklenemedi: {self.load_error}")
            if self._server:
                self._server.durdur()
                self._server = None

    def _warmup(self):
        """Asistanın sabit istemi (~2.800 token) kullanıcının ilk mesajında değil yükleme sırasında
        hesaplansın diye kısa bir üretim yapılır."""
        from prompts import SISTEM_ISTEMI
        from tool_schemas import tools_list

        messages = [{"role": "system", "content": SISTEM_ISTEMI}, {"role": "user", "content": "Merhaba"}]
        self.generate(messages, tools_list(config.DANGEROUS_TOOLS_ENABLED), max_new_tokens=1)

    @property
    def ready(self) -> bool:
        return self._server is not None and self.load_error is None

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
        prompt_ids = self.tokenizer(prompt, add_special_tokens=False)["input_ids"]
        # Cevap uzunluğunu model belirler (bitince kendisi durur); üst sınır bağlamda kalan yerdir.
        room = self.context_tokens - len(prompt_ids)
        if room <= 0:
            raise RuntimeError(f"İstem bağlama sığmıyor ({len(prompt_ids)} > {self.context_tokens} token).")
        sampling = {**_SAMPLING[thinking], **({"temperature": temperature} if temperature and not thinking else {})}
        payload = {
            "prompt": prompt_ids,
            "n_predict": min(max_new_tokens or room, room),
            "stream": True,
            "cache_prompt": True,
            "stop": ["<|im_end|>", "<|endoftext|>"],
            **sampling,
        }
        if self.seed is not None:
            payload["seed"] = self.seed

        with self._lock:
            response = requests.post(f"{self._server.adres}/completion", json=payload, stream=True,
                                     timeout=(10, 600))
            try:
                if response.status_code != 200:
                    raise RuntimeError(f"llama-server hata verdi ({response.status_code}): {response.text[:500]}")
                text = assistant_prefix
                for line in response.iter_lines():
                    if not line.startswith(b"data: "):
                        continue
                    chunk = json.loads(line[6:])
                    if chunk.get("content"):
                        text += chunk["content"]
                        yield text
                    if chunk.get("stop"):
                        break
            finally:
                # Arayüzde "durdur"a basılırsa bağlantı kapanır, sunucu da üretimi bırakır.
                response.close()

    def generate(self, messages: list[dict], tools: list[dict] | None = None, max_new_tokens: int | None = None,
                 assistant_prefix: str = "", thinking: bool | None = None, temperature: float | None = None) -> str:
        text = ""
        for text in self.stream(messages, tools, max_new_tokens, assistant_prefix, temperature, thinking):
            pass
        return text
