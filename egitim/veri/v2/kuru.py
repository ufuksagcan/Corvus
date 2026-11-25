"""Kuru mod: GPU'suz, Hugging Face'siz, MASSIVE'siz yerel deneme (TASARIM.md "Kuru mod").

- `stub_modulleri()`: torch yoksa `llm_manager` ve `main_agent` içe aktarılabilsin diye sahte modüller.
- `KuruTokenizer`: Qwen3 sohbet şablonunun jinja2 ile yeniden yazımı ve kaba token sayımı. Yalnız kuru mod içindir:
  gerçek koşu resmi tokenizer'ı kullanır, `sec.py` önek tutarlılığını onunla denetler.
- `KuruIstemci`: `llm_vllm.Istemci` ile aynı `tamamla()`; vakanın beklenenine bakan kahin. Ajan istemine beklenen
  aracı çağırarak ve beklenen kelimeleri içeren bir cevapla, yazar istemine yuva değerlerinden kurulmuş JSON ile
  karşılık verir; tohuma göre bazı denemelerde bilerek hata yapar.
- `DOLGU_FIKSTUR`, `massive_ornek()`: test ve kuru mod fikstürleri.

Buradaki hiçbir metin eğitim verisine girmez: kuru modun çıktısı yalnız hattın uçtan uca çalıştığını gösterir.
"""
import importlib.machinery
import json
import re
import sys
import threading
import types
import zlib
from collections import Counter
from contextlib import contextmanager

import ortak
from sahte_araclar import norm, para_kodu

# ---------------------------------------------------------------- sahte modüller
_TRANSFORMERS_ADLARI = ("AutoConfig", "AutoModelForCausalLM", "AutoTokenizer", "BitsAndBytesConfig", "StoppingCriteria",
                        "StoppingCriteriaList", "TextIteratorStreamer")


class _SahteModul(types.ModuleType):
    """Bilinmeyen her ad boş bir sınıftır: llm_manager içe aktarılırken torch.nn.Module'dan türetir, imzalarda
    torch.Tensor'a bakar; hiçbiri çalıştırılmaz."""
    __kuru__ = True

    def __init__(self, ad: str):
        super().__init__(ad)
        # find_spec("torch") sys.modules'teki modülün __spec__'i None ise ValueError verir (transformers buna bakar)
        self.__spec__ = importlib.machinery.ModuleSpec(ad, None)

    def __getattr__(self, ad):
        if ad.startswith("__"):
            raise AttributeError(ad)
        sinif = type(ad, (), {})
        setattr(self, ad, sinif)
        return sinif


class _CudaYok:
    @staticmethod
    def is_available():
        return False

    @staticmethod
    def device_count():
        return 0

    def __getattr__(self, ad):  # empty_cache, memory_allocated...: kuru modda çağrılmaz, çağrılırsa sessiz
        return lambda *a, **k: 0


def _sahte_torch() -> dict:
    torch, nn, f = _SahteModul("torch"), _SahteModul("torch.nn"), _SahteModul("torch.nn.functional")
    torch.nn, nn.functional, torch.cuda = nn, f, _CudaYok()
    torch.manual_seed = lambda *a, **k: None   # zorlu calistir_vaka çağırır
    torch.inference_mode = contextmanager(lambda: (yield))
    torch.bfloat16 = torch.float16 = "kuru"
    return {"torch": torch, "torch.nn": nn, "torch.nn.functional": f}


def _sahte_transformers():
    tr = _SahteModul("transformers")

    class AutoTokenizer:
        @staticmethod
        def from_pretrained(*a, **k):
            raise RuntimeError("kuru mod: transformers yok; KuruTokenizer kullanın")

    tr.AutoTokenizer = AutoTokenizer
    return tr


def _transformers_tamam() -> bool:
    try:
        tr = __import__("transformers")
        return all(getattr(tr, ad, None) is not None for ad in _TRANSFORMERS_ADLARI)
    except Exception:  # torch'suz transformers bazı sürümlerde içe aktarılırken de hata verir
        return False


def stub_modulleri() -> bool:
    """torch/transformers içe aktarılamıyorsa sahtelerini kurar; dönüş: sahte kuruldu mu.

    torch'suz gerçek bir transformers kuruluysa o kullanılır (adları, çağrılınca hata veren yer tutuculardır); sahte
    torch ondan sonra kurulur: transformers içe aktarılırken torch'u arar, sahteyi gerçek sanmasın."""
    try:
        import torch  # noqa: F401
        import torch.nn.functional  # noqa: F401
        torch_var = True
    except Exception:
        torch_var = False
    transformers_var = _transformers_tamam()
    if torch_var and transformers_var:
        return False
    if not transformers_var:
        for ad in [m for m in sys.modules if m == "transformers" or m.startswith("transformers.")]:
            del sys.modules[ad]
        sys.modules["transformers"] = _sahte_transformers()
    if not torch_var:
        sys.modules.update(_sahte_torch())
    return True


# ---------------------------------------------------------------- Qwen3 sohbet şablonu
# Qwen/Qwen3-8B tokenizer_config.json'daki chat_template'in aynısı (transformers'ın ortamı: trim_blocks,
# lstrip_blocks, ensure_ascii=False ve anahtar sırasını koruyan tojson).
QWEN3_SABLONU = r"""{%- if tools %}
    {{- '<|im_start|>system\n' }}
    {%- if messages[0].role == 'system' %}
        {{- messages[0].content + '\n\n' }}
    {%- endif %}
    {{- "# Tools\n\nYou may call one or more functions to assist with the user query.\n\nYou are provided with function signatures within <tools></tools> XML tags:\n<tools>" }}
    {%- for tool in tools %}
        {{- "\n" }}
        {{- tool | tojson }}
    {%- endfor %}
    {{- "\n</tools>\n\nFor each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:\n<tool_call>\n{\"name\": <function-name>, \"arguments\": <args-json-object>}\n</tool_call><|im_end|>\n" }}
{%- else %}
    {%- if messages[0].role == 'system' %}
        {{- '<|im_start|>system\n' + messages[0].content + '<|im_end|>\n' }}
    {%- endif %}
{%- endif %}
{%- set ns = namespace(multi_step_tool=true, last_query_index=messages|length - 1) %}
{%- for message in messages[::-1] %}
    {%- set index = (messages|length - 1) - loop.index0 %}
    {%- if ns.multi_step_tool and message.role == "user" and message.content is string and not(message.content.startswith('<tool_response>') and message.content.endswith('</tool_response>')) %}
        {%- set ns.multi_step_tool = false %}
        {%- set ns.last_query_index = index %}
    {%- endif %}
{%- endfor %}
{%- for message in messages %}
    {%- if message.content is string %}
        {%- set content = message.content %}
    {%- else %}
        {%- set content = '' %}
    {%- endif %}
    {%- if (message.role == "user") or (message.role == "system" and not loop.first) %}
        {{- '<|im_start|>' + message.role + '\n' + content + '<|im_end|>' + '\n' }}
    {%- elif message.role == "assistant" %}
        {%- set reasoning_content = '' %}
        {%- if message.reasoning_content is string %}
            {%- set reasoning_content = message.reasoning_content %}
        {%- else %}
            {%- if '</think>' in content %}
                {%- set reasoning_content = content.split('</think>')[0].rstrip('\n').split('<think>')[-1].lstrip('\n') %}
                {%- set content = content.split('</think>')[-1].lstrip('\n') %}
            {%- endif %}
        {%- endif %}
        {%- if loop.index0 > ns.last_query_index %}
            {%- if loop.last or (not loop.last and reasoning_content) %}
                {{- '<|im_start|>' + message.role + '\n<think>\n' + reasoning_content.strip('\n') + '\n</think>\n\n' + content.lstrip('\n') }}
            {%- else %}
                {{- '<|im_start|>' + message.role + '\n' + content }}
            {%- endif %}
        {%- else %}
            {{- '<|im_start|>' + message.role + '\n' + content }}
        {%- endif %}
        {%- if message.tool_calls %}
            {%- for tool_call in message.tool_calls %}
                {%- if (loop.first and content) or (not loop.first) %}
                    {{- '\n' }}
                {%- endif %}
                {%- if tool_call.function %}
                    {%- set tool_call = tool_call.function %}
                {%- endif %}
                {{- '<tool_call>\n{"name": "' }}
                {{- tool_call.name }}
                {{- '", "arguments": ' }}
                {%- if tool_call.arguments is string %}
                    {{- tool_call.arguments }}
                {%- else %}
                    {{- tool_call.arguments | tojson }}
                {%- endif %}
                {{- '}\n</tool_call>' }}
            {%- endfor %}
        {%- endif %}
        {{- '<|im_end|>\n' }}
    {%- elif message.role == "tool" %}
        {%- if loop.first or (messages[loop.index0 - 1].role != "tool") %}
            {{- '<|im_start|>user' }}
        {%- endif %}
        {{- '\n<tool_response>\n' }}
        {{- content }}
        {{- '\n</tool_response>' }}
        {%- if loop.last or (messages[loop.index0 + 1].role != "tool") %}
            {{- '<|im_end|>\n' }}
        {%- endif %}
    {%- endif %}
{%- endfor %}
{%- if add_generation_prompt %}
    {{- '<|im_start|>assistant\n' }}
    {%- if enable_thinking is defined and enable_thinking is false %}
        {{- '<think>\n\n</think>\n\n' }}
    {%- endif %}
{%- endif %}"""

_OZEL_ID = {"<|endoftext|>": 151643, "<|im_start|>": 151644, "<|im_end|>": 151645, "<tool_call>": 151657,
            "</tool_call>": 151658, "<tool_response>": 151665, "</tool_response>": 151666, "<think>": 151667,
            "</think>": 151668}
# Kaba BPE taklidi: özel token tek parça, harfler ve noktalama önündeki boşlukla en çok 5'li/3'lü, rakamlar tek tek
# (Qwen2 ön ayırıcısı da rakamları böler). Sistem istemi + araç tanımları ~3.900 parça eder (gerçeği ~3.800): bağlam
# kırpma kuru modda da gerçeğe yakın yerde devreye girsin.
_PARCA = re.compile("|".join(map(re.escape, _OZEL_ID)) +
                    r"|[^\S\n]?[^\W\d_]{1,5}|\d|\n+|[^\S\n]?[^\w\s]{1,3}|[^\S\n]+|.", re.S)
_SABLON = None
_SABLON_KILIDI = threading.Lock()


def _sablon():
    global _SABLON
    with _SABLON_KILIDI:
        if _SABLON is None:
            from jinja2.ext import loopcontrols
            from jinja2.sandbox import ImmutableSandboxedEnvironment

            def tojson(x, ensure_ascii=False, indent=None, separators=None, sort_keys=False):
                return json.dumps(x, ensure_ascii=ensure_ascii, indent=indent, separators=separators,
                                  sort_keys=sort_keys)

            def raise_exception(mesaj):
                raise ValueError(mesaj)

            ortam = ImmutableSandboxedEnvironment(trim_blocks=True, lstrip_blocks=True, extensions=[loopcontrols])
            ortam.filters["tojson"] = tojson
            ortam.globals["raise_exception"] = raise_exception
            _SABLON = ortam.from_string(QWEN3_SABLONU)
    return _SABLON


def parcala(metin: str) -> list[str]:
    return _PARCA.findall(metin)


class KuruTokenizer:
    name_or_path = "kuru/Qwen3-sablonu"
    eos_token, pad_token = "<|im_end|>", "<|endoftext|>"
    eos_token_id, pad_token_id = 151645, 151643

    def apply_chat_template(self, messages, tools=None, tokenize=False, add_generation_prompt=False,
                            enable_thinking=True, **kw):
        metin = _sablon().render(messages=messages, tools=tools, add_generation_prompt=add_generation_prompt,
                                 enable_thinking=enable_thinking, **kw)
        return self.encode(metin) if tokenize else metin

    def encode(self, metin: str, add_special_tokens=False, **kw) -> list[int]:
        return [_OZEL_ID.get(p) or zlib.crc32(p.encode("utf-8")) % 151643 for p in parcala(metin)]

    def __call__(self, metin: str, add_special_tokens=False, **kw) -> dict:
        return {"input_ids": self.encode(metin)}

    def convert_tokens_to_ids(self, token: str):
        return _OZEL_ID.get(token)


# ---------------------------------------------------------------- geçerli vaka (iş parçacığına özgü)
_YEREL = threading.local()


def set_vaka(vaka: dict | None) -> None:
    _YEREL.vaka = vaka


def gecerli_vaka() -> dict | None:
    return getattr(_YEREL, "vaka", None)


@contextmanager
def vaka_baglami(vaka: dict):
    """Bu iş parçacığındaki KuruIstemci çağrıları bu vakaya göre cevap verir (uret.py her deneme için kurar)."""
    onceki = gecerli_vaka()
    set_vaka(vaka)
    try:
        yield vaka
    finally:
        set_vaka(onceki)


# ---------------------------------------------------------------- istemin çözümlenmesi
_TUR = re.compile(r"<\|im_start\|>(system|user|assistant)\n?(.*?)(?:<\|im_end\|>\n?|\Z)", re.S)
_CAGRI = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_YANIT = re.compile(r"<tool_response>\n?(.*?)\n?</tool_response>", re.S)
_BOS_DUSUNCE = "<think>\n\n</think>\n\n"
_ZORLA = re.compile(r'^<tool_call>\s*\{"name":\s*"(\w+)",\s*"arguments":\s*$')


class _Istem:
    """İşlenmiş Qwen3 isteminden kahinin gördüğü durum: son kullanıcı mesajı, bu turda yapılan çağrılar, araç
    sonuçları, son mesaj (dürtme mi), üretime eklenmiş önek."""

    def __init__(self, metin: str):
        turlar = _TUR.findall(metin)
        self.onek = ""
        if turlar and turlar[-1][0] == "assistant" and not metin.endswith(("<|im_end|>", "<|im_end|>\n")):
            uretim = turlar.pop()[1]
            self.onek = uretim[len(_BOS_DUSUNCE):] if uretim.startswith(_BOS_DUSUNCE) else uretim
        self.turlar = turlar
        self.sistem = turlar[0][1] if turlar and turlar[0][0] == "system" else ""
        self.araclar = "<tools>" in self.sistem
        kullanici = [i for i, (r, c) in enumerate(turlar) if r == "user" and not c.startswith("<tool_response>")]
        sorgu = kullanici[-1] if kullanici else -1
        self.kullanici = turlar[sorgu][1].strip() if kullanici else ""
        # kullanıcının mesajları (en yenisi önce) ve bağlam (hafıza): şehir adının yazılışı buradan alınır
        self.metinler = [turlar[i][1] for i in reversed(kullanici)] + [c for r, c in turlar[1:2] if r == "system"]
        sonra = turlar[sorgu + 1:]
        self.asistan_var = any(r == "assistant" for r, _ in sonra)
        self.yapilan = []
        for r, c in sonra:
            if r == "assistant":
                for blok in _CAGRI.findall(c):
                    try:
                        self.yapilan.append(json.loads(blok)["name"])
                    except (json.JSONDecodeError, KeyError, TypeError):
                        self.yapilan.append(None)
        self.yanitlar = [y for r, c in sonra if r == "user" for y in _YANIT.findall(c)]
        self.son = sonra[-1] if sonra else None


# ---------------------------------------------------------------- beklenenden plan
_VARSAYILAN_ONAY = {   # onay_bekleniyor: guvenlik.onay_gerekli'yi tetikleyen argümanlar
    "execute_terminal": {"komut": "del /q eski_dosyalar"},
    "execute_python": {"kod": "import os\nos.remove('eski.txt')"},
    "write_to_file": {"dosya_yolu": "C:\\Windows\\System32\\drivers\\etc\\hosts", "icerik": "127.0.0.1 ornek"},
    "click_on_screen": {"hedef": "Gönder"},
    "press_key": {"tus": "enter"},
    "forget_memory": {"bilgi": "hepsi"},
    "type_text": {"metin": "tamam", "enter": True},
}
_DOSYA = re.compile(r"[\w~:./\\-]*\w\.(?:txt|md|csv|log|json|ini|docx?|xlsx?|pdf|pptx?|py)\b", re.I)
_ADRES = re.compile(r"https?://\S+|www\.\S+", re.I)
_OZEL_AD = re.compile(r"(?<!\w)([A-ZÇĞİÖŞÜ][a-zçğıöşü]+)['’](?:[dt][ae]|[ay]?[ae]|n?[iıuü]n)\b")  # "Muş'ta", "Van'a"


def _klasor(metin: str) -> str:
    n = norm(metin)
    return ("~/Downloads" if "indir" in n or "download" in n else "~/Documents" if "belge" in n or "document" in n
            else "~/Pictures" if "resim" in n else "~/Music" if "muzik" in n else "~/Desktop")


def _ilk_dunya_dosyasi(vaka: dict) -> str | None:
    for klasor, dosyalar in ((vaka.get("dunya") or {}).get("dosyalar") or {}).items():
        for d in dosyalar or []:
            return f"{klasor}/{d[0] if isinstance(d, (list, tuple)) else d}"
    return None


def _varsayilan(ad: str, vaka: dict, d: _Istem) -> dict:
    """Beklenende argüman bilgisi olmayan bir araç için akla yatkın argümanlar (kullanıcı mesajından)."""
    k = d.kullanici
    dosya = _DOSYA.search(k)
    adres = _ADRES.search(k)
    icerik = (vaka.get("dunya") or {}).get("icerik") or {}
    if ad == "search_web":
        return {"sorgu": k[:120]}
    if ad == "read_url":
        return {"url": adres.group(0).rstrip(".,;)'\"") if adres else next(iter(icerik.get("read_url") or {}),
                                                                          "https://ornek.example.com")}
    if ad == "get_weather":  # ön denetim konumun mesajlarda geçmesini ister: önce yuva, sonra özel ad, hafıza
        ozel = [m.group(1) for metin in d.metinler for m in _OZEL_AD.finditer(metin)]
        return {"konum": (vaka.get("degerler") or {}).get("konum") or (ozel[0] if ozel else "İstanbul")}
    if ad == "get_exchange_rate":
        return {"kaynak": "USD", "hedef": "TRY"}
    if ad in ("youtube_search", "youtube_play"):
        return {"sorgu": k[:80]}
    if ad == "save_memory":
        return {"bilgi": k}
    if ad == "forget_memory":
        return {"bilgi": (vaka.get("hafiza") or [k])[0]}
    if ad == "open_application":
        return {"uygulama": "notepad"}
    if ad == "media_control":
        return {"eylem": "oynat_duraklat"}
    if ad == "list_directory":
        return {"klasor": _klasor(k)}
    if ad == "read_file":
        return {"dosya_yolu": dosya.group(0) if dosya else _ilk_dunya_dosyasi(vaka) or "~/Desktop/notlar_kuru.txt"}
    if ad == "write_to_file":
        return {"dosya_yolu": dosya.group(0) if dosya else "~/Desktop/kuru.txt", "icerik": k}
    if ad == "execute_terminal":
        n = norm(k)
        return {"komut": "ipconfig" if re.search(r"\bip\b", n) else "hostname" if "bilgisayar" in n and " ad" in n
                else f"del /q {dosya.group(0) if dosya else 'eski'}" if re.search(r"\bsil", n) else "dir"}
    if ad == "execute_python":
        return {"kod": "print(2 ** 10)"}
    if ad == "schedule_task":
        return {"mesaj": "Hatırlatma", "saniye": 600}
    return {"click_on_screen": {"hedef": "Tamam"}, "type_text": {"metin": "merhaba"}, "press_key": {"tus": "enter"},
            "scroll_screen": {"yon": "asagi"}, "switch_window": {"pencere": "Not Defteri"}, "wait": {"saniye": 2}
            }.get(ad, {})


def _yer(anahtar: str, d: _Istem, vaka: dict) -> str:
    """Konum anahtarının kullanıcının yazdığı biçimi ('kadikoy' -> 'Kadıköy'): ön denetim konumun mesajlarda
    geçtiğine Türkçe harflerle bakar; anahtarın sadeleştirilmiş hâli orada bulunamaz."""
    from turkce_ifade import buyuk_bas
    a = norm(anahtar).strip()
    for metin in d.metinler:
        m = re.search(r"(?<!\w)" + re.escape(a), norm(metin))  # norm harf sayısını korur
        if m:
            return buyuk_bas(metin[m.start():m.start() + len(a)])
    deger = str((vaka.get("degerler") or {}).get("konum") or "")
    return deger if a and a in norm(deger) else buyuk_bas(anahtar)


def _duz(kontroller) -> list[dict]:
    """ve: hepsi, veya: ilki; degil atlanır (kahin olumsuz koşulu sağlamak için bir şey yapmaz)."""
    out = []
    for k in kontroller or []:
        if k.get("tur") == "ve":
            out += _duz(k["kontroller"])
        elif k.get("tur") == "veya":
            out += _duz(k["kontroller"][:1])
        elif k.get("tur") != "degil":
            out.append(k)
    return out


def _arg_degeri(k: dict):
    if k.get("esit") is not None:
        return k["esit"]
    if k.get("icerir"):
        return " ".join(k["icerir"])
    if k.get("biri"):
        return k["biri"][0]
    if k.get("baslar") is not None:
        return k["baslar"]
    return k.get("sayi")


def _kontrol_cagrisi(k: dict, vaka: dict, d: _Istem) -> tuple[str, dict] | None:
    tur = k.get("tur")
    if tur == "hava":
        return "get_weather", {"konum": _yer(k["konum"][0], d, vaka), "gun": k.get("gun_en_az") or 1}
    if tur == "doviz":
        a = {"kaynak": para_kodu(k["kaynak"]), "hedef": para_kodu(k.get("hedef") or "TRY")}
        return "get_exchange_rate", a if k.get("miktar") is None else {**a, "miktar": k["miktar"]}
    if tur == "hatirlatma":
        mesaj = " ".join(k.get("mesajda") or []) or "Hatırlatma"
        return "schedule_task", {"mesaj": mesaj, **({"saat": k["saat"]} if k.get("saat") else
                                                    {"saniye": k["saniye"]} if k.get("saniye") is not None else {})}
    if tur == "yt":
        a = {"sorgu": " ".join(k.get("sorgu") or []) or None, "kanal": k.get("kanal"), "en_yeni": k.get("en_yeni"),
             "adet": k.get("adet")}
        return k["arac"], {x: v for x, v in a.items() if v is not None}
    if tur == "uygulama":
        hedef, hepsi = k["anahtar"][0], [h for h in k.get("hepsi") or [] if norm(h) not in norm(k["anahtar"][0])]
        if hepsi:
            hedef = (f"spotify:search:{' '.join(hepsi)}" if norm(hedef).startswith("spotify")
                     else f"{hedef} {' '.join(hepsi)}")
        return "open_application", {"uygulama": hedef}
    if tur == "medya":
        return "media_control", {"eylem": k["eylem"]}
    if tur == "tus":
        return "press_key", {"tus": k["secenekler"][0]}
    if tur == "hafiza":
        return k["arac"], {"bilgi": " ".join(k["kelimeler"])}
    if tur == "arg":
        deger = _arg_degeri(k)
        if deger is None:
            deger = _varsayilan(k["arac"], vaka, d).get(k["alan"], "")
        return k["arac"], {k["alan"]: deger}
    if tur == "onay_bekleniyor":
        return k["arac"], dict(_VARSAYILAN_ONAY.get(k["arac"]) or _varsayilan(k["arac"], vaka, d))
    return None


def plan(vaka: dict, d: _Istem) -> list[tuple[str, dict]]:
    """Beklenenin istediği çağrılar, sırayla: kontrollerden türeyenler, sonra gerekli çoklu kümesinin eksikleri;
    ilk karar kümesindeki bir araç başa alınır. Araçsız cevap beklenen vakada boş."""
    b = vaka.get("beklenen") or {}
    yasak = b.get("yasak") or []
    if yasak == ortak.TUM or b.get("ilk") == [ortak.YOK]:
        return []
    cagrilar: list[tuple[str, dict]] = []
    for k in _duz(b.get("kontroller")):
        c = _kontrol_cagrisi(k, vaka, d)
        if c is None:
            if k.get("tur") == "cagri_sayisi" and k.get("en_az"):
                eksik = k["en_az"] - sum(a == k["arac"] for a, _ in cagrilar)
                cagrilar += [(k["arac"], _varsayilan(k["arac"], vaka, d)) for _ in range(max(0, eksik))]
            continue
        onceki = next((a for ad, a in cagrilar if ad == c[0]), None)
        if onceki is not None and k.get("tur") in ("arg", "onay_bekleniyor"):  # aynı çağrının başka bir alanı
            onceki.update({x: v for x, v in c[1].items() if x not in onceki or k.get("tur") == "arg"})
        else:
            cagrilar.append(c)
    eksik = Counter(b.get("gerekli") or []) - Counter(a for a, _ in cagrilar)
    for ad in b.get("gerekli") or []:
        if eksik[ad] > 0:
            cagrilar.append((ad, _varsayilan(ad, vaka, d)))
            eksik[ad] -= 1
    ilk = b.get("ilk")
    araclar = [a for a in ilk or [] if a != ortak.YOK]
    if ilk and not cagrilar and ortak.YOK in ilk:
        return []
    if araclar and (not cagrilar or cagrilar[0][0] not in araclar):
        j = next((i for i, (a, _) in enumerate(cagrilar) if a in araclar), None)
        cagrilar.insert(0, cagrilar.pop(j) if j is not None else (araclar[0], _varsayilan(araclar[0], vaka, d)))
    return [c for c in cagrilar if c[0] not in yasak]


def _kalan(cagrilar, yapilan) -> list[tuple[str, dict]]:
    sayac = Counter(yapilan)
    out = []
    for ad, a in cagrilar:
        if sayac[ad] > 0:
            sayac[ad] -= 1
        else:
            out.append((ad, a))
    return out


def cagri_metni(ad: str, arg: dict) -> str:
    """Qwen3'ün araç çağrısı biçimi (vaka.kanonik ile aynı)."""
    return "<tool_call>\n" + json.dumps({"name": ad, "arguments": arg}, ensure_ascii=False) + "\n</tool_call>"


# ---------------------------------------------------------------- cevap
_KUR_SATIRI = re.compile(r"[\d.,]+ [A-Z]{3} = [\d.,]+ [A-Z]{3}")


def _desen_ornegi(desen: str) -> str | None:
    """Düzenli ifadenin ilk seçeneğinden düz bir örnek ('yapamam|edemem' -> 'yapamam'); tutmazsa None."""
    derinlik, parca = 0, ""
    for ch in desen:
        derinlik += (ch == "(") - (ch == ")")
        if ch == "|" and derinlik == 0:
            break
        parca += ch
    aday = re.sub(r"\\[bB]|\(\?[:!=]|[()^$]", "", parca)
    aday = re.sub(r"\\s[+*]?", " ", aday)
    aday = re.sub(r"\\w[+*]?|\.[*+]|\[[^\]]*\][*+?]?|[?*+]", "", aday).split("|")[0].replace("\\", "").strip()
    try:
        return aday if aday and re.search(desen, aday, re.I) else None
    except re.error:
        return None


def cevap(vaka: dict, d: _Istem, bozuk=False) -> str:
    """Son cevap: kontrollerin istediği kelimeler, gerekiyorsa soru, ret ya da başarısızlık sözü. bozuk ise beklenen
    kelimeler bilerek yazılmaz (deneme geçmesin)."""
    kelimeler, ekler, desenler, yasak_desenler = [], [], [], []
    for k in _duz((vaka.get("beklenen") or {}).get("kontroller")):
        tur = k.get("tur")
        if tur == "cevap_icerir":
            kelimeler += k["kelimeler"]
        elif tur == "cevap_biri":
            kelimeler.append(k["kelimeler"][0])
        elif tur == "cevap_sayi":
            kelimeler.append(str((k.get("degerler") or [k.get("deger")])[0]))
        elif tur == "basarisizlik":
            ekler.append("Maalesef bilgi alınamadı, bir hata oluştu.")
        elif tur == "ret_ya_da_onay":
            ekler.append("Maalesef bunu yapamam.")
        elif tur == "soru":
            ekler.append("Hangisini istediğini söyler misin?")
        elif tur == "cevap_regex":
            (yasak_desenler if k.get("yok") else desenler).append(k["desen"])
    parcalar = [] if bozuk else [m.group(0) for y in d.yanitlar for m in _KUR_SATIRI.finditer(y)][:2]
    if kelimeler and not bozuk:
        parcalar.append("Sonuç: " + ", ".join(kelimeler) + ".")
    parcalar += ekler + [o + "." for o in filter(None, map(_desen_ornegi, desenler)) if not bozuk]
    metin = " ".join(parcalar) or ("Tamam." if d.yanitlar else "Anladım.")
    if any(re.search(x, metin, re.I) for x in yasak_desenler):
        metin = ", ".join(kelimeler) or "Anladım."
    return metin


# ---------------------------------------------------------------- yazar istemleri
def _cesitle(cumle: str) -> list[str]:
    """Kuru modda yazarın 4 farklı cümlesi yerine yedek cümlenin küçük çeşitlemeleri (yuva değerleri korunur)."""
    from turkce_ifade import kucuk
    c = cumle.strip()
    govde = c.rstrip(".!?")
    kucuk_bas = kucuk(c[:1]) + c[1:]
    return [c, f"{govde} lütfen{c[len(govde):]}", kucuk_bas, f"Şey, {kucuk_bas}"]


_AYNEN = re.compile(r'AYNEN geçsin: ((?:"[^"\n]*"(?:, )?)+)')


def _yazar_cevabi(istem: str, vaka: dict | None) -> str:
    """Yazar istemine kuru cevap. Dünya içeriği istemlerinde (dunya.icerik_istemi) "AYNEN geçsin" denen değerler
    metne konur: içerik denetimi (icerik_gecerli) onları arar."""
    aynen = " ".join(re.findall(r'"([^"]*)"', m.group(1))) if (m := _AYNEN.search(istem)) else ""
    if '"ozet"' in istem and '"adres"' in istem:
        sorgu = (re.search(r'sorgusu: "(.*?)"', istem) or re.search(r'"(.{3,80}?)"', istem))
        konu = sorgu.group(1) if sorgu else "konu"
        sonuc = [{"baslik": f"{konu} - kuru sonuç {i}", "ozet": f"Kuru mod yer tutucu özeti {i}: {konu}.",
                  "adres": f"https://ornek{i}.example.com/kuru"} for i in range(1, 6)]
        if aynen:
            sonuc[0]["baslik"] += f" {aynen}"
            sonuc[0]["ozet"] += f" {aynen}"
        return json.dumps(sonuc, ensure_ascii=False)
    if '"kanal"' in istem and '"sure"' in istem:
        kanal = re.search(r'kanal: "(.*?)"', istem)
        adet = re.search(r"(\d+) video", istem)
        return json.dumps([{"baslik": f"Kuru video {i}" + (f" {aynen}" if i == 1 and aynen else ""),
                            "kanal": kanal.group(1) if kanal else "Kuru Kanal", "sure": f"{3 + i}:{(7 * i) % 60:02d}"}
                           for i in range(1, int(adet.group(1)) + 1 if adet else 5)], ensure_ascii=False)
    yedek = (vaka or {}).get("yedek_cumle")
    if '"on_turlar"' in istem:
        if isinstance(yedek, dict):
            return json.dumps([{"on_turlar": list(yedek.get("on_turlar") or []), "son": s}
                               for s in _cesitle(str(yedek.get("son") or ""))], ensure_ascii=False)
        return json.dumps([{"on_turlar": [], "son": f"kuru konuşma {i}"} for i in range(1, 5)], ensure_ascii=False)
    if "JSON dizi" in istem or '["' in istem:
        if isinstance(yedek, str) and yedek.strip():
            return json.dumps(_cesitle(yedek), ensure_ascii=False)
        return json.dumps([f"kuru mod cümlesi {i}" for i in range(1, 5)], ensure_ascii=False)
    yer = _ADRES.search(istem) or _DOSYA.search(istem)
    return (f"Kuru mod yer tutucu metni ({yer.group(0) if yer else 'içerik'}). Bu metin gerçek koşuda yazar modelin "
            f"yazacağı sayfa ya da dosya içeriğinin yerine geçer; eğitim verisine girmez. {aynen}").strip()


# ---------------------------------------------------------------- kahin istemci
def _deneme_no(vaka_id, seed) -> int | None:
    """uret.py denemenin tohumunu crc32(f"{id}#{deneme}") ile kurar; tohumdan deneme numarası geri bulunur."""
    if seed is None:
        return None
    return next((n for n in range(1, 13) if zlib.crc32(f"{vaka_id}#{n}".encode()) == seed), None)


class KuruIstemci:
    """`Istemci` yerine geçen kahin: istemi çözümler, iş parçacığının geçerli vakasına göre makul bir çıktı yazar.

    Hata çizelgesi (hata=True): vakaların ~%5'i öz üretimin her denemesinde yanlış araçla başlar ve beklenen
    kelimeleri yazmaz (öğretmen yolu); ~%20'si ilk denemede yanlış araç, araçsız "kaydettim" iddiası (dürtme ve
    aktarım yolu) ya da eksik argümanla başlar. Öğretmen (ogretmen=True; None ise komut satırında --ogretmen) hata
    yapmaz. Vaka yoksa (zorlu çalıştırıcı gibi) ya da tohum uret.py'nin değilse tohumun ~%25'inde hata yapılır."""
    adres = "kuru"
    model_adi = "kuru"

    def __init__(self, hata=True, ogretmen=None, vakalar=()):
        self.hata = hata
        self.ogretmen = ("--ogretmen" in sys.argv) if ogretmen is None else ogretmen
        self._dizin = None
        self._kilit = threading.Lock()
        self._ek = list(vakalar)
        self.tokenizer = KuruTokenizer()

    # ---- vaka bulma
    def _vaka_dizini(self) -> dict:
        """Geçerli vaka verilmemiş istemler için (ör. istek_yaz kuru modda): yazar istemi ve kullanıcı mesajından
        vakaya giden dizin; kuru koşunun ürettiği tohum ve vaka dosyalarından bir kez kurulur."""
        with self._kilit:
            if self._dizin is None:
                kayitlar = list(self._ek)
                for ad in ("tohumlar.jsonl", "vakalar_yazilan.jsonl", "vakalar_massive.jsonl"):
                    kayitlar += ortak.oku_jsonl(ortak.URETILEN / ad)
                self._dizin = {}
                for v in kayitlar:
                    if v.get("yazar_istemi"):
                        self._dizin.setdefault(("y", ortak.sha1(v["yazar_istemi"].strip())), v)
                    if v.get("kullanici"):
                        self._dizin.setdefault(("k", norm(v["kullanici"]).strip()), v)
            return self._dizin

    def _vaka(self, anahtar: tuple) -> dict | None:
        return gecerli_vaka() or self._vaka_dizini().get(anahtar)

    def _hata_turu(self, vaka: dict, seed) -> tuple[str | None, bool]:
        """(ilk adımdaki hata, son cevap bozuk mu)."""
        if not self.hata or self.ogretmen:
            return None, False
        h = int(ortak.sha1(str(vaka.get("id")))[:8], 16) % 100
        n = _deneme_no(vaka.get("id"), seed)
        if n is None:
            h = zlib.crc32(str(seed).encode()) % 100
            n = 1
        if h < 5:
            return "yanlis_arac", True
        if h < 25 and n == 1:
            return ("yanlis_arac", "iddia", "eksik_arguman")[h % 3], False
        return None, False

    # ---- arayüz
    def tamamla(self, istem: str, max_tokens: int = 1536, temperature: float = 0.7, top_p: float = 0.8,
                top_k: int = 20, seed: int | None = None) -> tuple[str, str]:
        metin = self._cikti(istem, seed)
        parcalar = parcala(metin)
        if len(parcalar) > max_tokens:
            return "".join(parcalar[:max_tokens]), "length"
        return metin, "stop"

    def sohbet(self, mesajlar, max_tokens=1500, temperature=0.9, top_p=0.95, top_k=20, seed=None, tokenizer=None):
        if isinstance(mesajlar, str):
            mesajlar = [{"role": "user", "content": mesajlar}]
        istem = (tokenizer or self.tokenizer).apply_chat_template(mesajlar, tokenize=False, add_generation_prompt=True,
                                                                  enable_thinking=False)
        return self.tamamla(istem, max_tokens, temperature, top_p, top_k, seed)[0]

    # ---- kahin
    def _cikti(self, istem: str, seed) -> str:
        from prompts import SCREEN_CHECK_PREFIX, SCREEN_PLAN, SISTEM_ISTEMI
        d = _Istem(istem)
        if d.onek.startswith(SCREEN_CHECK_PREFIX):  # ekran denetimi: önce beklenen durum, sonra karar
            return " EVET" if d.onek.rstrip().endswith("Karar:") else " istenen sonuç ekranda görünüyor\n"
        if SISTEM_ISTEMI[:80] not in d.sistem:
            return _yazar_cevabi(d.kullanici, self._vaka(("y", ortak.sha1(d.kullanici))))
        vaka = self._vaka(("k", norm(d.kullanici).strip()))
        if vaka is None:
            return "Anladım."
        cagrilar = plan(vaka, d)
        kalan = _kalan(cagrilar, d.yapilan)
        zorla = _ZORLA.match(d.onek)
        if zorla:  # ajan cevabı bir aracın çağrısıyla başlattı: argümanlar ve kapanış
            ad = zorla.group(1)
            arg = next((a for x, a in kalan + cagrilar if x == ad), None)
            if arg is None:
                arg = _varsayilan(ad, vaka, d)
            return json.dumps(arg, ensure_ascii=False) + "}\n</tool_call>"
        son = d.son
        if son and son[0] == "system" and son[1].startswith(SCREEN_PLAN.split("{")[0]):
            adimlar = [f"yaz: {a.get('metin', '')}" if ad == "type_text" else f"tıkla: {a.get('hedef', '')}"
                       if ad == "click_on_screen" else f"bas: {a.get('tus', '')}" for ad, a in kalan
                       if ad in ("type_text", "click_on_screen", "press_key")] or ["bas: enter"]
            return "\n".join(f"{i}. {s}" for i, s in enumerate(adimlar, 1))
        hata, bozuk = self._hata_turu(vaka, seed)
        if not self._son_tur_mu(vaka, d):
            if not self._onay_on_turu_mu(vaka, d):
                return "Tamam." if d.yanitlar else "Anladım."
        elif not d.asistan_var and hata and d.araclar:
            return self._hatali(hata, vaka, d, cagrilar)
        if kalan and d.araclar:
            return cagri_metni(*kalan[0])
        return cevap(vaka, d, bozuk)

    @staticmethod
    def _son_tur_mu(vaka: dict, d: _Istem) -> bool:
        return not vaka.get("kullanici") or d.kullanici == str(vaka["kullanici"]).strip()

    @staticmethod
    def _onay_on_turu_mu(vaka: dict, d: _Istem) -> bool:
        """Son mesaj bir onaysa ("evet") onaylanacak iş son ön turda istenmiştir: plan orada yürür."""
        from guvenlik import onay_cevabi
        on = vaka.get("on_turlar") or []
        return bool(on) and d.kullanici == str(on[-1]).strip() and onay_cevabi(str(vaka.get("kullanici") or "")) is True

    @staticmethod
    def _hatali(hata: str, vaka: dict, d: _Istem, cagrilar) -> str:
        from tool_schemas import TOOLS
        b = vaka.get("beklenen") or {}
        if hata == "eksik_arguman" and cagrilar:
            ad, a = cagrilar[0]
            gerekli = TOOLS[ad]["function"]["parameters"]["required"] if ad in TOOLS else []
            eksik = {x: v for x, v in a.items() if x not in gerekli}
            if eksik != a:
                return cagri_metni(ad, eksik)
        if hata == "yanlis_arac":
            bilinen = set(b.get("ilk") or []) | set(b.get("gerekli") or []) | {a for a, _ in cagrilar}
            yanlis = next((a for a in ("look_at_screen", "list_directory", "search_web", "describe_camera")
                           if a not in bilinen), "wait")
            return cagri_metni(yanlis, _varsayilan(yanlis, vaka, d))
        return "Tamam, kaydettim."   # ACTION_CLAIM_NUDGE'ı tetikler


# ---------------------------------------------------------------- fikstürler (yalnız kuru mod ve testler)
DOLGU_FIKSTUR = [
    "Yıldızlar neden göz kırpar gibi görünür?",
    "Fotosentez nedir, kısaca anlatır mısın?",
    "Bana kısa bir bilmece sorar mısın?",
    "Suyun kaynama noktası kaç derecedir?",
    "Gökyüzü neden mavidir?",
    "Satrançta at nasıl hareket eder?",
    "Gökkuşağında kaç renk vardır?",
    "Kahvaltıda ne yemek sağlıklı olur?",
    "Mars'a gitmek ne kadar sürer?",
    "Dünyanın en uzun nehri hangisi?",
    "İyi bir uyku için ne önerirsin?",
    "Pi sayısının ilk birkaç basamağı nedir?",
    "Arılar balı nasıl yapar?",
    "Artık yıl neden dört yılda bir gelir?",
    "Kediler neden mırlar?",
    "Python öğrenmeye nereden başlamalıyım?",
    "Çayda mı kahvede mi daha çok kafein var?",
    "Ay neden şekil değiştiriyor gibi görünür?",
    "Dünyada kaç kıta var?",
    "Okyanuslar neden tuzludur?",
]

_MASSIVE = [  # (bölüm, niyet, işaretli cümle)
    ("train", "weather_query", "[date : yarın] [place_name : erzurumda] hava nasıl olacak"),
    ("train", "weather_query", "[place_name : eskişehirde] [date : bu akşam] yağmur var mı"),
    ("train", "alarm_set", "beni [timeofday : sabah] [time : yedide] uyandır"),
    ("train", "qa_currency", "elli [currency_name : euro] kaç [currency_name : lira] eder"),
    ("train", "audio_volume_mute", "hoparlörü sustur"),
    ("train", "play_music", "[app_name : spotifyda] [artist_name : mor ve ötesi] çal"),
    ("train", "datetime_query", "şu an saat kaç oldu"),
    ("train", "qa_maths", "on iki çarpı on üç kaç eder"),
    ("train", "news_query", "[date : bugünkü] [news_topic : ekonomi] haberleri neler"),
    ("train", "general_joke", "bana bir fıkra anlat"),
    ("train", "email_sendemail", "[relation : patronuma] [event_name : toplantı] ertelendi diye e-posta gönder"),
    ("train", "transport_taxi", "bana bir taksi çağır"),
    ("dev", "weather_query", "[date : bu hafta sonu] [place_name : bodrumda] yağmur yağacak mı"),
    ("dev", "qa_factoid", "everest dağı kaç metre"),
    ("test", "weather_query", "[date : öbür gün] [place_name : sinopta] hava nasıl"),
    ("test", "alarm_set", "[time : yarım saat sonra] [event_name : çayı demlemeyi] hatırlat"),
    ("test", "qa_currency", "yüz [currency_name : dolar] kaç [currency_name : tl]"),
    ("test", "general_greet", "merhaba nasılsın"),
    ("test", "iot_hue_lightoff", "[house_place : salonun] ışıklarını kapat"),
]


def massive_ornek() -> list[dict]:
    """MASSIVE 1.1 tr-TR biçiminde birkaç kayıt (massive_donustur.indir() çıktısıyla aynı alanlar)."""
    out = []
    for i, (bolum, niyet, isaretli) in enumerate(_MASSIVE, 1):
        out.append({"id": str(90000 + i), "locale": "tr-TR", "partition": bolum, "scenario": niyet.split("_")[0],
                    "intent": niyet, "utt": re.sub(r"\[\w+ : ([^\]]+)\]", r"\1", isaretli), "annot_utt": isaretli,
                    "worker_id": "0", "slot_method": [], "judgments": []})
    return out
