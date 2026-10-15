"""llama.cpp'nin hazır derlenmiş llama-server programını indirir, başlatır ve kapatır.

Program ayrı bir süreç olarak çalışır; asistan onunla yerel HTTP üzerinden konuşur. Hazır sürümler
NVIDIA (CUDA), AMD/Intel (Vulkan) ve işlemci için ayrı paketlerdir; donanim.py hangisinin
kullanılacağını seçer. İlk açılışta indirilir, sonra config.LLAMA_CPP_DIR altında tekrar kullanılır.
"""
import atexit
import os
import re
import shutil
import socket
import subprocess
import tarfile
import time
import zipfile
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_XET", "1")  # yavaş bağlantılarda düz HTTP daha güvenilir

import requests  # noqa: E402

from config import config  # noqa: E402

_GITHUB = "https://api.github.com/repos/ggml-org/llama.cpp/releases"
_EXE = "llama-server.exe" if os.name == "nt" else "llama-server"
# Bu kelimeleri içeren paketler istenen arka uç değilse elenir.
_DIGER = ("cuda", "vulkan", "rocm", "hip", "sycl", "openvino", "kompute", "opencl", "s390", "arm64", "aarch64")


def _paket_uygun(ad: str, arka_uc: str) -> bool:
    if not (ad.endswith(".zip") or ad.endswith(".tar.gz")) or ad.startswith("cudart"):
        return False
    isletim = ("win" in ad) if os.name == "nt" else ("ubuntu" in ad or "linux" in ad)
    if not isletim or "x64" not in ad:
        return False
    if arka_uc == "cpu":
        return not any(k in ad for k in _DIGER)
    return arka_uc in ad and not any(k in ad for k in _DIGER if k != arka_uc)


def _cuda_surumu(ad: str) -> tuple:
    eslesme = re.search(r"cuda-?([\d.]+)", ad)
    return tuple(int(p) for p in eslesme.group(1).strip(".").split(".")) if eslesme else ()


def _surum_bul(arka_uc: str) -> tuple[dict, list[dict]]:
    """İstenen arka uç için paketi olan sürümü ve indirilecek dosyaları döndürür."""
    if config.LLAMA_CPP_SURUM:
        surumler = [requests.get(f"{_GITHUB}/tags/{config.LLAMA_CPP_SURUM}", timeout=30).json()]
    else:
        # En yeni "sürüm" bazen yalnızca etiket dosyası içeriyor; paketi olan ilk sürüm alınır.
        surumler = requests.get(_GITHUB, params={"per_page": 15}, timeout=30).json()
    for surum in surumler:
        varliklar = surum.get("assets", [])
        adaylar = [v for v in varliklar if _paket_uygun(v["name"], arka_uc)]
        if not adaylar:
            continue
        # Birden çok CUDA sürümü varsa en yenisi: yeni kartlar (RTX 50) eski CUDA ile çalışmayabilir.
        paket = max(adaylar, key=lambda v: _cuda_surumu(v["name"]))
        dosyalar = [paket]
        if arka_uc == "cuda" and os.name == "nt":
            # Windows CUDA paketi, CUDA çalışma kütüphanelerini ayrı bir pakette getirir.
            cuda = _cuda_surumu(paket["name"])
            dosyalar += [v for v in varliklar if v["name"].startswith("cudart") and _cuda_surumu(v["name"]) == cuda]
        return surum, dosyalar
    raise RuntimeError(f"llama.cpp sürümlerinde bu bilgisayar için ({arka_uc}) hazır paket bulunamadı.")


def _indir(url: str, hedef: Path):
    with requests.get(url, stream=True, timeout=60) as yanit:
        yanit.raise_for_status()
        gecici = hedef.with_name(hedef.name + ".part")
        with open(gecici, "wb") as f:
            for blok in yanit.iter_content(1 << 20):
                f.write(blok)
    gecici.replace(hedef)


def program_yolu(arka_uc: str) -> Path:
    """llama-server'ın yolunu döndürür; yoksa indirir."""
    dizin = Path(config.LLAMA_CPP_DIR) / arka_uc
    mevcut = next(dizin.rglob(_EXE), None) if dizin.exists() else None
    if mevcut:
        return mevcut
    surum, dosyalar = _surum_bul(arka_uc)
    print(f"llama.cpp {surum['tag_name']} ({arka_uc}) indiriliyor: {', '.join(d['name'] for d in dosyalar)}")
    gecici = dizin.with_name(dizin.name + ".indiriliyor")
    shutil.rmtree(gecici, ignore_errors=True)
    gecici.mkdir(parents=True)
    for d in dosyalar:
        arsiv = gecici / d["name"]
        _indir(d["browser_download_url"], arsiv)
        if arsiv.name.endswith(".zip"):
            with zipfile.ZipFile(arsiv) as z:
                z.extractall(gecici)
        else:
            with tarfile.open(arsiv) as t:
                t.extractall(gecici)
        arsiv.unlink()
    exe = next(gecici.rglob(_EXE), None)
    if exe is None:
        raise RuntimeError(f"İndirilen llama.cpp paketinde {_EXE} yok.")
    # cudart DLL'leri llama-server ile aynı klasörde olmalı.
    for dll in gecici.glob("*.dll"):
        if dll.parent != exe.parent:
            shutil.move(str(dll), exe.parent / dll.name)
    if os.name != "nt":
        for f in exe.parent.iterdir():
            f.chmod(0o755)
    (gecici / "SURUM.txt").write_text(surum["tag_name"], encoding="utf-8")
    shutil.rmtree(dizin, ignore_errors=True)
    gecici.rename(dizin)
    return next(dizin.rglob(_EXE))


def model_yolu(anahtar: str) -> Path:
    """Modelin GGUF dosyasını döndürür; yoksa Hugging Face'ten indirir (kesilirse kaldığı yerden sürer)."""
    m = config.LLM_MODELLER[anahtar]
    yol = Path(config.LLM_MODEL_DIR) / m["dosya"]
    if yol.exists():
        return yol
    from huggingface_hub import hf_hub_download
    print(f"Dil modeli indiriliyor: {m['ad']} (~{m['boyut_gb']:.1f} GB). Yalnızca ilk açılışta.")
    return Path(hf_hub_download(m["repo"], m["dosya"], local_dir=config.LLM_MODEL_DIR, token=config.HF_TOKEN))


def _bos_port(baslangic: int) -> int:
    for port in range(baslangic, baslangic + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("llama-server için boş port bulunamadı.")


class LlamaSunucu:
    def __init__(self, program: Path, model: Path, baglam: int, gpu_katman: int, lora: Path | None = None):
        self.program, self.model, self.baglam, self.gpu_katman, self.lora = program, model, baglam, gpu_katman, lora
        self.surec: subprocess.Popen | None = None
        self.port = None
        self.kayit = Path(config.LLAMA_CPP_DIR) / "sunucu.log"

    @property
    def adres(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def baslat(self, bekleme: int = 600):
        self.port = _bos_port(config.LLAMA_PORT)
        komut = [str(self.program), "-m", str(self.model), "-c", str(self.baglam), "-ngl", str(self.gpu_katman),
                 "--host", "127.0.0.1", "--port", str(self.port),
                 "-np", "1"]  # tek kullanıcı: bağlamın tamamı tek sohbete
        if self.lora:
            komut += ["--lora", str(self.lora)]
        self.kayit.parent.mkdir(parents=True, exist_ok=True)
        kayit = open(self.kayit, "w", encoding="utf-8", errors="replace")
        bayrak = 0
        if os.name == "nt":
            bayrak = subprocess.CREATE_NO_WINDOW | 0x8000  # ABOVE_NORMAL_PRIORITY_CLASS
        self.surec = subprocess.Popen(komut, stdout=kayit, stderr=subprocess.STDOUT, cwd=self.program.parent,
                                      creationflags=bayrak)
        atexit.register(self.durdur)
        from llm_manager import disable_power_throttling
        disable_power_throttling(self.surec.pid)

        son = time.time() + bekleme
        while time.time() < son:
            if self.surec.poll() is not None:
                raise RuntimeError(f"llama-server kapandı (kod {self.surec.returncode}). Son satırlar:\n{self.son_satirlar()}")
            try:
                if requests.get(f"{self.adres}/health", timeout=2).status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(0.5)
        self.durdur()
        raise RuntimeError(f"llama-server {bekleme} sn içinde hazır olmadı. Son satırlar:\n{self.son_satirlar()}")

    def son_satirlar(self, n: int = 15) -> str:
        try:
            return "\n".join(self.kayit.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])
        except OSError:
            return ""

    def durdur(self):
        if self.surec and self.surec.poll() is None:
            self.surec.terminate()
            try:
                self.surec.wait(10)
            except subprocess.TimeoutExpired:
                self.surec.kill()
