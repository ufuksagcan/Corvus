"""Bilgisayarın donanımını okur ve dil modeli için ayar (model, bağlam uzunluğu, GPU katmanı) seçer.

Amaç her bilgisayarda benzer bir deneyim: güçlü kartta büyük model ve uzun bağlam, zayıf kartta ya da
GPU'suz bilgisayarda daha küçük model. PyTorch'a bağlı değildir; NVIDIA kartı nvidia-smi ile okunur.
"""
import os
import shutil
import subprocess
from dataclasses import dataclass

from config import config

_GB = 1024 ** 3


@dataclass
class GPU:
    ad: str
    toplam_gb: float
    bos_gb: float


@dataclass
class Donanim:
    gpu: GPU | None
    ram_gb: float | None
    cekirdek: int

    def ozet(self) -> str:
        gpu = f"{self.gpu.ad} ({self.gpu.bos_gb:.1f}/{self.gpu.toplam_gb:.1f} GB boş)" if self.gpu else "GPU yok"
        ram = f"{self.ram_gb:.0f} GB RAM" if self.ram_gb else "RAM bilinmiyor"
        return f"{gpu}, {ram}, {self.cekirdek} çekirdek"


@dataclass
class Profil:
    model: str              # config.LLM_MODELLER anahtarı
    baglam: int             # token
    gpu_katman: int         # llama.cpp -ngl; 0 = tamamen işlemcide
    arka_uc: str            # "cuda", "vulkan" ya da "cpu"
    aciklama: str


def nvidia_gpu() -> GPU | None:
    komut = shutil.which("nvidia-smi")
    if not komut:
        return None
    try:
        cikti = subprocess.run(
            [komut, "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.strip().splitlines()
    except (OSError, subprocess.SubprocessError):
        return None
    if not cikti:
        return None
    ad, toplam, bos = [p.strip() for p in cikti[0].split(",")]
    return GPU(ad, float(toplam) / 1024, float(bos) / 1024)


def gpu_bellek_kullanimi_gb() -> float | None:
    """GPU'da şu an kullanılan bellek (tüm süreçler). llama-server ayrı süreç olduğu için ölçümde bu kullanılır."""
    gpu = nvidia_gpu()
    return round(gpu.toplam_gb - gpu.bos_gb, 2) if gpu else None


def _ram_gb() -> float | None:
    try:
        import psutil
        return psutil.virtual_memory().total / _GB
    except ImportError:
        pass
    if hasattr(os, "sysconf") and "SC_PHYS_PAGES" in os.sysconf_names:
        return os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") / _GB
    return None


def oku() -> Donanim:
    return Donanim(nvidia_gpu(), _ram_gb(), os.cpu_count() or 4)


def _kv_gb(model: dict, baglam: int) -> float:
    return model["kv_mb_1k"] * baglam / 1024 / 1024


def profil_sec(d: Donanim) -> Profil:
    """config'teki tercihlere ve donanıma göre ayar seçer. config'te "auto" olmayan her değer olduğu gibi kullanılır."""
    arka_uc = config.LLM_ARKA_UC
    if arka_uc == "auto":
        # NVIDIA'da CUDA en hızlısı. Diğer kartlarda (AMD, Intel) Vulkan; Vulkan sürümü uygun kart
        # bulamazsa işlemcide çalışır.
        arka_uc = "cuda" if d.gpu else ("vulkan" if os.name == "nt" else "cpu")

    adaylar = ([config.LLM_MODEL] if config.LLM_MODEL != "auto"
               else [ad for ad, m in config.LLM_MODELLER.items() if m.get("otomatik", True)])
    sabit_baglam = config.MAX_CONTEXT_TOKENS

    # 1) GPU'ya tamamen sığan en büyük model, sığan en uzun bağlamla.
    if d.gpu and arka_uc != "cpu":
        kullanilabilir = d.gpu.bos_gb - config.GPU_BELLEK_PAYI_GB
        for ad in adaylar:
            m = config.LLM_MODELLER[ad]
            for baglam in ([sabit_baglam] if sabit_baglam else config.BAGLAM_ADAYLARI):
                if m["boyut_gb"] + _kv_gb(m, baglam) <= kullanilabilir:
                    return Profil(ad, baglam, 999, arka_uc,
                                  f"{m['ad']} tamamen GPU'da, {baglam} token bağlam")
        # 2) Sığmıyorsa: GPU'ya sığdığı kadar katman, kalanı RAM'de. Hız katman oranıyla düşer.
        ad = adaylar[-1] if config.LLM_MODEL == "auto" else adaylar[0]
        m = config.LLM_MODELLER[ad]
        baglam = sabit_baglam or 8192
        katman_gb = m["boyut_gb"] / m["katman"]
        sigan = int((kullanilabilir - _kv_gb(m, baglam)) / katman_gb)
        if sigan >= m["katman"] // 3:
            return Profil(ad, baglam, sigan, arka_uc,
                          f"{m['ad']}, {sigan}/{m['katman']} katman GPU'da (kalanı RAM'de), {baglam} token bağlam")

    # 3) İşlemcide: hız bellek bant genişliğiyle sınırlı olduğu için küçük model seçilir.
    ad = config.LLM_MODEL if config.LLM_MODEL != "auto" else config.CPU_MODEL
    m = config.LLM_MODELLER[ad]
    baglam = sabit_baglam or 8192
    if d.ram_gb and m["boyut_gb"] + _kv_gb(m, baglam) + 3 > d.ram_gb:
        baglam = 4096
    if arka_uc == "vulkan" and not d.gpu:
        # AMD/Intel kartın belleği okunamıyor; küçük model tümüyle karta verilir. Tümleşik kartlar
        # sistem RAM'ini kullandığı için sığar. Sorun çıkarsa config'te LLM_ARKA_UC = "cpu" yapılır.
        return Profil(ad, baglam, 999, arka_uc, f"{m['ad']} Vulkan ile, {baglam} token bağlam")
    # CUDA sürümü 0 katmanda da istemi GPU'da işler; bu yüzden NVIDIA'da arka uç değiştirilmez.
    return Profil(ad, baglam, 0, arka_uc, f"{m['ad']} işlemcide, {baglam} token bağlam")
