"""Model sunucusu (TASARIM.md "Model sunucusu"): vLLM'in OpenAI uyumlu sunucusu, ona istek atan istemci ve
`main_agent.LeadAgent`'ın beklediği `LLMManager` arayüzünü sunucu üzerinden veren `SunucuLLM`.

Neden sunucu: 48 iş parçacığı aynı anda farklı vakaları gerçek ajan döngüsünden geçirir; vLLM bu istekleri sürekli
toplu işler ve sistem istemi + araç tanımlarını (her istekte aynı) önek önbelleğinde bir kez hesaplar.

    with Sunucu("Qwen/Qwen3-8B", 8000) as s:
        llm = SunucuLLM(Istemci(s.adres, s.ad), tokenizer_yukle(), seed=1, kayit=[])
"""
import atexit
import copy
import http.client
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import ortak

VARSAYILAN_YENI_TOKEN = 1536   # max_new_tokens verilmeyen adımlarda (ajanın ana döngüsü) üst sınır
_SAGLIK_ZAMAN_ASIMI = 5
# argparse: "error: unrecognized arguments: --attention-backend TRITON_ATTN" (bayrağı tanımayan vLLM sürümü)
_BAYRAK_TANINMADI = re.compile(r"(unrecognized|unknown|no such option|invalid choice).{0,300}attention.backend|"
                               r"attention.backend.{0,300}(unrecognized|unknown|invalid choice)", re.I | re.S)


def _acici():
    """Vekil sunucusuz açıcı: ortamdaki HTTP(S)_PROXY yerel sunucuya giden isteği dışarı yönlendirmesin."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


# ---------------------------------------------------------------- sunucu
class Sunucu:
    """`python -m vllm.entrypoints.openai.api_server` alt süreci, Kaggle T4 x2 için.

    Ayarların gerekçesi (kaggle_uret.Ogretmen'de denenmiş): T4 bf16 desteklemez (half); sistem istemi + araç tanımları
    her istekte aynı (önek önbelleği); T4'ler arasında NVLink yok (özel all-reduce kapalı, NCCL); T4'te (sm_75)
    FlashAttention yok, FlashInfer bozuk: dikkat çekirdeği TRITON_ATTN. 32B'de pay 0.92 ve parti başına 4096 token
    (4 Ekim OOM dersi); parçalanmaya karşı expandable_segments (kaggle_calistir.py)."""
    MODUL = "vllm.entrypoints.openai.api_server"
    ARALIK = 2.0   # /health yoklama aralığı (sn)

    def __init__(self, model: str, port: int = 8000, tp: int = 2, max_len: int = 8192, gpu_util: float = 0.90,
                 max_num_seqs: int = 48, batched_tokens: int | None = None, ad: str | None = None,
                 gunluk: str | Path | None = None):
        self.model, self.port, self.tp, self.max_len = model, port, tp, max_len
        self.gpu_util, self.max_num_seqs, self.batched_tokens = gpu_util, max_num_seqs, batched_tokens
        self.ad = ad or model   # --served-model-name; kaggle_isle istemciye modelin kendi adını verir
        self.adres = f"http://127.0.0.1:{port}"
        kisa = re.sub(r"[^\w.-]+", "_", model.rstrip("/").split("/")[-1])
        self.gunluk = Path(gunluk) if gunluk else ortak.URETILEN / f"sunucu_{kisa}.log"
        self.surec: subprocess.Popen | None = None
        self.bayrakla = True    # TRITON_ATTN önce komut satırı bayrağıyla; tanınmazsa ortam değişkeniyle
        self._gunluk_basi = 0   # bu başlatmanın günlükteki yeri (önceki denemelerin satırları karışmasın)
        self._atexit = False

    def komut(self) -> list[str]:
        k = [sys.executable, "-m", self.MODUL, "--model", self.model, "--served-model-name", self.ad,
             "--tensor-parallel-size", str(self.tp), "--dtype", "half", "--max-model-len", str(self.max_len),
             "--gpu-memory-utilization", str(self.gpu_util), "--enable-prefix-caching", "--disable-custom-all-reduce",
             "--max-num-seqs", str(self.max_num_seqs), "--host", "127.0.0.1", "--port", str(self.port)]
        if self.batched_tokens:
            k += ["--max-num-batched-tokens", str(self.batched_tokens)]
        if self.bayrakla:
            k += ["--attention-backend", "TRITON_ATTN"]
        return k

    def ortam(self) -> dict:
        env = {**os.environ, "PYTHONUNBUFFERED": "1", "TOKENIZERS_PARALLELISM": "false"}
        env.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
        if not self.bayrakla:
            env["VLLM_ATTENTION_BACKEND"] = "TRITON_ATTN"
        return env

    def baslat(self) -> "Sunucu":
        if self.surec is not None and self.surec.poll() is None:
            return self
        self.gunluk.parent.mkdir(parents=True, exist_ok=True)
        with open(self.gunluk, "ab") as f:
            self._gunluk_basi = f.tell()
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} {' '.join(self.komut())}"
                    f"{'' if self.bayrakla else ' (VLLM_ATTENTION_BACKEND=TRITON_ATTN)'}\n".encode("utf-8"))
            f.flush()
            # Kendi süreç grubunda: durdur() TP işçilerini de öldürebilsin (GPU belleği ancak öyle boşalır).
            self.surec = subprocess.Popen(self.komut(), stdout=f, stderr=subprocess.STDOUT, env=self.ortam(),
                                          start_new_session=True)
        if not self._atexit:
            atexit.register(self.durdur, 0)   # defter hata verip çıkarsa sunucu GPU'yu tutmasın
            self._atexit = True
        return self

    def kuyruk(self, n: int = 4000) -> str:
        try:
            with open(self.gunluk, "rb") as f:
                f.seek(self._gunluk_basi)
                return f.read().decode("utf-8", "replace")[-n:]
        except OSError:
            return ""

    def saglikli(self) -> bool:
        try:
            with _acici().open(self.adres + "/health", timeout=_SAGLIK_ZAMAN_ASIMI) as y:
                return y.status == 200
        except (OSError, http.client.HTTPException):
            return False

    def bekle(self, sure: float = 1800.0) -> "Sunucu":
        """/health 200 olana kadar bekler. Süreç erken kapanırsa: bayrak tanınmadıysa ortam değişkeniyle yeniden
        başlatır, değilse günlüğün sonuyla hata verir."""
        son = time.time() + sure
        while time.time() < son:
            if self.surec is None:
                raise RuntimeError("Sunucu başlatılmadı (önce baslat()).")
            kod = self.surec.poll()
            if kod is not None:
                kuyruk = self.kuyruk()
                if self.bayrakla and _BAYRAK_TANINMADI.search(kuyruk):
                    self.bayrakla = False
                    self.surec = None
                    self.baslat()
                    continue
                raise RuntimeError(f"vLLM sunucusu açılırken kapandı (çıkış kodu {kod}). Günlüğün sonu "
                                   f"({self.gunluk}):\n{kuyruk}")
            if self.saglikli():
                return self
            time.sleep(self.ARALIK)
        raise TimeoutError(f"vLLM sunucusu {sure:.0f} sn içinde hazır olmadı. Günlüğün sonu ({self.gunluk}):\n"
                           f"{self.kuyruk()}")

    def durdur(self, gpu_bekle: float = 120.0) -> None:
        """Süreç grubunu kapatır (SIGTERM, olmazsa SIGKILL) ve GPU belleğinin boşalmasını bekler: hemen ardından
        başka bir model yüklenecek; vLLM boş belleği açılışta ölçer, artık bellek KV önbelleğinden düşerdi."""
        p, self.surec = self.surec, None
        if p is None:
            return
        if p.poll() is None:
            _sinyal(p, signal.SIGTERM)
            try:
                p.wait(timeout=90)
            except subprocess.TimeoutExpired:
                _sinyal(p, getattr(signal, "SIGKILL", signal.SIGTERM))
                p.wait(timeout=30)
        _sinyal(p, getattr(signal, "SIGKILL", signal.SIGTERM))   # ana süreç çıktıysa geride kalan işçiler
        if gpu_bekle:
            gpu_bosalmasini_bekle(gpu_bekle)

    def __enter__(self) -> "Sunucu":
        try:
            return self.baslat().bekle()
        except BaseException:
            self.durdur()
            raise

    def __exit__(self, *_):
        self.durdur()


def _sinyal(p: subprocess.Popen, sinyal) -> None:
    try:
        os.killpg(p.pid, sinyal)   # start_new_session: grup kimliği sürecin kimliği
    except (AttributeError, ProcessLookupError, PermissionError, OSError):
        try:
            p.send_signal(sinyal)
        except (ProcessLookupError, OSError):
            pass


def gpu_bellegi() -> list[int] | None:
    """GPU başına kullanılan bellek (MiB); nvidia-smi yoksa None."""
    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=20)
        return [int(s.strip()) for s in r.stdout.splitlines() if s.strip()] if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def gpu_bosalmasini_bekle(sure: float = 120.0, esik_mib: int = 1024) -> bool:
    """En iyi çaba: her GPU'da kullanılan bellek eşiğin altına inene kadar (nvidia-smi yoksa hemen) döner."""
    son = time.time() + sure
    while True:
        bellek = gpu_bellegi()
        if not bellek or max(bellek) < esik_mib:
            return True
        if time.time() > son:
            return False
        time.sleep(2)


# ---------------------------------------------------------------- istemci
class Istemci:
    """vLLM `/v1/completions` istemcisi. İstem hazır metindir (sohbet şablonu çağıran tarafta uygulanır): eğitim çifti
    tam da bu metinle kurulur. İş parçacıkları arasında paylaşılabilir; her çağrı kendi bağlantısını açar."""
    DURDURMA = [151645, 151643]   # <|im_end|>, <|endoftext|> (llm_manager'ın eos_token_id kümesi)
    # Qwen3-32B-AWQ (fp16, T4) cevapların bir kısmına anlamsız 'Cumhurbaşkanlığı…' ile başlıyor (v1 3-4 Ekim, v2 18 Ekim
    # denemesi); aynı istemle yeniden üretmek bunu çoğunlukla tekrarlıyor. İstemde geçmiyorsa sözcük baştan yasaklanır.
    YASAK = ["Cumhurbaşkan", " Cumhurbaşkan", "Cumhurbaşkanlığı", " Cumhurbaşkanlığı"]

    def __init__(self, adres: str = "http://127.0.0.1:8000", model_adi: str = "oz", zaman_asimi: float = 900.0,
                 deneme: int = 5, bekleme: float = 2.0, tokenizer=None):
        self.adres, self.model_adi = adres.rstrip("/"), model_adi
        self.zaman_asimi, self.deneme, self.bekleme = zaman_asimi, deneme, bekleme
        self.tokenizer = tokenizer
        self._acici = _acici()
        self._kilit = threading.Lock()

    def _gonder(self, yol: str, govde: dict) -> dict:
        """Bağlantı hatası ve 5xx'te üstel bekleyerek yeniden dener; 4xx istemin kendisindeki bir sorundur (bağlama
        sığmayan istem, bilinmeyen model adı): gövdesiyle hemen hata verir."""
        veri = json.dumps(govde, ensure_ascii=False).encode("utf-8")
        son_hata = ""
        for i in range(self.deneme):
            istek = urllib.request.Request(self.adres + yol, data=veri, headers={"Content-Type": "application/json"})
            try:
                with self._acici.open(istek, timeout=self.zaman_asimi) as y:
                    return json.loads(y.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                metin = e.read().decode("utf-8", "replace")[:3000]
                if e.code < 500:
                    raise RuntimeError(f"vLLM {e.code} döndürdü: {metin}") from None
                son_hata = f"HTTP {e.code}: {metin[:500]}"
            except (urllib.error.URLError, OSError, http.client.HTTPException, json.JSONDecodeError) as e:
                son_hata = f"{type(e).__name__}: {e}"
            if i + 1 < self.deneme:
                time.sleep(self.bekleme * 2 ** i)
        raise ConnectionError(f"vLLM'e {self.deneme} denemede ulaşılamadı ({self.adres}{yol}): {son_hata}")

    def tamamla(self, istem: str, max_tokens: int = VARSAYILAN_YENI_TOKEN, temperature: float = 0.7,
                top_p: float = 0.8, top_k: int = 20, seed: int | None = None) -> tuple[str, str]:
        """(üretilen metin, bitiş nedeni: "stop" | "length" | ...). Özel token'lar atlanır (<tool_call> ve <think>
        Qwen3'te özel değildir, metinde kalır): llm_manager'ın skip_special_tokens akışıyla aynı metin."""
        govde = {"model": self.model_adi, "prompt": istem, "max_tokens": int(max_tokens), "temperature": temperature,
                 "top_p": top_p, "top_k": top_k, "stop_token_ids": self.DURDURMA, "skip_special_tokens": True}
        if seed is not None:
            govde["seed"] = int(seed)
        if "umhurbaşkan" not in istem:
            govde["bad_words"] = self.YASAK
        cevap = self._gonder("/v1/completions", govde)
        secenekler = cevap.get("choices") or []
        if not secenekler:
            raise RuntimeError(f"vLLM cevabında seçenek yok: {json.dumps(cevap, ensure_ascii=False)[:500]}")
        return secenekler[0].get("text") or "", secenekler[0].get("finish_reason") or ""

    def sohbet(self, mesajlar, max_tokens: int = 1500, temperature: float = 0.9, top_p: float = 0.95, top_k: int = 20,
               seed: int | None = None, tokenizer=None) -> str:
        """Yazar modele tek istek (istek_yaz): mesajlar sohbet şablonuyla düşünmesiz istem olur; dönüş yalnız metin.
        Varsayılan örnekleme TASARIM'daki yazar ayarıdır (0.9 / 0.95)."""
        if isinstance(mesajlar, str):
            mesajlar = [{"role": "user", "content": mesajlar}]
        istem = self._tokenizer(tokenizer).apply_chat_template(mesajlar, tokenize=False, add_generation_prompt=True,
                                                                enable_thinking=False)
        return self.tamamla(istem, max_tokens, temperature, top_p, top_k, seed)[0]

    def _tokenizer(self, verilen=None):
        if verilen is not None:
            return verilen
        with self._kilit:
            if self.tokenizer is None:  # Qwen3 ailesinin sohbet şablonu 8B ve 32B'de aynı
                self.tokenizer = tokenizer_yukle()
            return self.tokenizer


def tokenizer_yukle(ad: str = ortak.TOKENIZER):
    from transformers import AutoTokenizer
    return AutoTokenizer.from_pretrained(ad, token=os.environ.get("HF_TOKEN") or None)


# ---------------------------------------------------------------- LLMManager arayüzü
class SunucuLLM:
    """`llm_manager.LLMManager`'ın ajanın kullandığı yüzü, model yerine sunucuyla. İstem `build_prompt` +
    `assistant_prefix`'tir (llm_manager.stream ile aynı); örnekleme `_SAMPLING`'dendir, `temperature` yalnız
    düşünme kapalıyken geçerlidir. Her çağrı `kayit`'a eklenir: çift çıkarma (uret.py) modelin o çağrıda gördüğü
    istemi ve ajanın canlı mesaj listesini buradan okur.

    Tohum her çağrıda denemenin tohumudur: bir denemede aynı istem iki kez gönderilmez (her adımda mesajlar büyür),
    deneme baştan koşulursa aynı çıktılar gelir; kuru kahin de deneme numarasını bu tohumdan bulur."""

    def __init__(self, istemci, tokenizer, seed: int = 0, kayit: list | None = None, context_tokens: int = 8192):
        self.istemci, self.tokenizer, self.seed = istemci, tokenizer, seed
        self.kayit = [] if kayit is None else kayit
        self.ready, self.load_error, self.adapter_loaded, self.profile = True, None, False, None
        self.context_tokens = context_tokens
        self.device_desc = f"vLLM {getattr(istemci, 'model_adi', '?')} @ {getattr(istemci, 'adres', '?')}"
        from config import config
        from llm_manager import _SAMPLING
        self._config, self._sampling = config, _SAMPLING

    def _dusunme(self, thinking) -> bool:
        return bool(self._config.THINKING if thinking is None else thinking)

    def build_prompt(self, messages: list[dict], tools: list[dict] | None = None, thinking: bool | None = None) -> str:
        return self.tokenizer.apply_chat_template(messages, tools=tools or None, tokenize=False,
                                                  add_generation_prompt=True, enable_thinking=self._dusunme(thinking))

    def _say(self, metin: str) -> int:
        return len(self.tokenizer(metin, add_special_tokens=False)["input_ids"])

    def count_tokens(self, messages: list[dict], tools: list[dict] | None = None) -> int:
        return self._say(self.build_prompt(messages, tools))

    def stream(self, messages: list[dict], tools: list[dict] | None = None, max_new_tokens: int | None = None,
               assistant_prefix: str = "", temperature: float | None = None, thinking: bool | None = None):
        """Metni tek parça verir: assistant_prefix + çıktı (ajan yalnız son metne bakar)."""
        if not self.ready:
            raise RuntimeError(f"Dil modeli yüklenemedi: {self.load_error}")
        dusunme = self._dusunme(thinking)
        istem = self.build_prompt(messages, tools, dusunme) + assistant_prefix
        n = self._say(istem)
        kalan = self.context_tokens - n
        if kalan <= 0:
            raise RuntimeError(f"İstem bağlama sığmıyor: {n} token (sınır {self.context_tokens})")
        ornekleme = {**self._sampling[dusunme], **({"temperature": temperature} if temperature and not dusunme else {})}
        metin, bitis = self.istemci.tamamla(istem, max_tokens=min(max_new_tokens or VARSAYILAN_YENI_TOKEN, kalan),
                                            seed=self.seed, **ornekleme)
        self.kayit.append({"mesajlar": copy.deepcopy(messages), "canli": messages, "refs": list(messages),
                           "araclar": bool(tools), "onek": assistant_prefix, "dusunme": dusunme,
                           "sicaklik": ornekleme["temperature"], "max_new_tokens": max_new_tokens, "cikti": metin,
                           "bitis": bitis, "istem_sha1": ortak.sha1(istem)})
        yield assistant_prefix + metin

    def generate(self, messages: list[dict], tools: list[dict] | None = None, max_new_tokens: int | None = None,
                 assistant_prefix: str = "", thinking: bool | None = None, temperature: float | None = None) -> str:
        text = ""
        for text in self.stream(messages, tools, max_new_tokens, assistant_prefix, temperature, thinking):
            pass
        return text
