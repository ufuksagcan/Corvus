"""'Hey Corvus' dinleyicisi: mikrofonu sürekli dinler, anahtar sözcük duyulunca bir fonksiyon çağırır.

Tamamen yerel çalışır: sherpa-onnx'in küçük (~3,3 milyon parametre) açık sözcük dağarcıklı anahtar sözcük
modeli işlemcide koşar, ses hiçbir yere gönderilmez ve kaydedilmez. Model, istenen herhangi bir sözcüğü
(burada "HEY CORVUS") alt sözcük parçalarına ayırarak arar; ayrıca eğitim gerekmez.

Gereken paketler: sherpa-onnx, sentencepiece, sounddevice. Biri eksikse ya da mikrofon yoksa dinleyici
başlamaz, uygulamanın geri kalanı çalışmaya devam eder.

Elle deneme (model yoksa indirir, duyduğunu yazar):  python uyandirma.py
"""
import os
import tarfile
import tempfile
import threading
import time
from pathlib import Path

from config import config

_ORNEKLEME = 16000


def _bul(klasor: Path, desen: str) -> Path | None:
    """Model dosyasını adından bağımsız bulur; int8 sürümü varsa önce o (daha hızlı, doğruluk aynı)."""
    adaylar = sorted(klasor.rglob(desen))
    int8 = [p for p in adaylar if "int8" in p.name]
    return (int8 or adaylar or [None])[0]


def model_dosyalari(klasor: Path | None = None) -> dict | None:
    klasor = klasor or config.WAKE_MODEL_DIR
    if not klasor.exists():
        return None
    dosyalar = {
        "encoder": _bul(klasor, "encoder*.onnx"), "decoder": _bul(klasor, "decoder*.onnx"),
        "joiner": _bul(klasor, "joiner*.onnx"), "tokens": _bul(klasor, "tokens.txt"), "bpe": _bul(klasor, "bpe.model"),
    }
    return dosyalar if all(dosyalar.values()) else None


def _ascii_yol(dosyalar: dict) -> dict:
    """sentencepiece ve onnxruntime Windows'ta Türkçe harfli yolları ('kişisel asistan') açamıyor
    ('NOT_FOUND ... bpe.model'). Yol ASCII değilse dosyalar geçici klasördeki ASCII bir kopyadan okunur."""
    if all(str(p).isascii() for p in dosyalar.values()):
        return dosyalar
    import shutil
    hedef = Path(tempfile.gettempdir()) / "corvus-uyandirma"
    if not str(hedef).isascii():
        hedef = Path(os.environ.get("PUBLIC", r"C:\Users\Public")) / "corvus-uyandirma"
    hedef.mkdir(parents=True, exist_ok=True)
    kopya = {}
    for ad, yol in dosyalar.items():
        yeni = hedef / yol.name
        if not yeni.exists() or yeni.stat().st_size != yol.stat().st_size:
            shutil.copyfile(yol, yeni)
        kopya[ad] = yeni
    return kopya


def model_indir(klasor: Path | None = None, url: str | None = None) -> dict:
    """Anahtar sözcük modelini (~15 MB) indirip açar. Zaten varsa bir şey yapmaz."""
    klasor = klasor or config.WAKE_MODEL_DIR
    if (mevcut := model_dosyalari(klasor)):
        return mevcut
    import requests
    klasor.mkdir(parents=True, exist_ok=True)
    print("'Hey Corvus' modeli indiriliyor (~15 MB)...", flush=True)
    with tempfile.TemporaryDirectory() as gecici:
        arsiv = Path(gecici) / "model.tar.bz2"
        with requests.get(url or config.WAKE_MODEL_URL, stream=True, timeout=60) as yanit:
            yanit.raise_for_status()
            with open(arsiv, "wb") as f:
                for parca in yanit.iter_content(1 << 16):
                    f.write(parca)
        with tarfile.open(arsiv) as tar:
            # 'data' süzgeci arşivin klasör dışına dosya yazmasını engeller.
            tar.extractall(klasor, filter="data")
    if not (dosyalar := model_dosyalari(klasor)):
        raise RuntimeError(f"İndirilen arşivde beklenen model dosyaları yok: {klasor}")
    return dosyalar


def anahtar_sozcukler(ifadeler: list[str], tokens: Path, bpe: Path) -> str:
    """'HEY CORVUS' gibi ifadeleri modelin parça biçimine çevirir: '▁HE Y ▁COR V US @HEY_CORVUS'."""
    import sherpa_onnx
    satirlar = []
    for ifade in ifadeler:
        ifade = ifade.strip().upper()
        if not ifade:
            continue
        parcalar = sherpa_onnx.text2token([ifade], tokens=str(tokens), tokens_type="bpe", bpe_model=str(bpe))[0]
        satirlar.append(" ".join(parcalar) + " @" + ifade.replace(" ", "_"))
    return "\n".join(satirlar)


class Uyandirma:
    """Arka planda mikrofonu dinler; anahtar sözcük duyulunca on_wake(ifade) çağrılır."""

    def __init__(self, on_wake, ifadeler: list[str] | None = None, esik: float | None = None):
        self.on_wake = on_wake
        self.ifadeler = ifadeler or config.WAKE_PHRASES
        self.esik = config.WAKE_THRESHOLD if esik is None else esik
        self.durdu = threading.Event()
        self.duraklat = threading.Event()  # örn. Corvus konuşurken kendi sesine uyanmasın diye
        self.hata: str | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> "Uyandirma":
        self._thread = threading.Thread(target=self._calistir, daemon=True, name="hey-corvus")
        self._thread.start()
        return self

    def stop(self):
        self.durdu.set()

    def _calistir(self):
        try:
            self._dinle()
        except Exception as e:  # dinleyici çökse de uygulama çalışmaya devam etsin
            self.hata = f"{type(e).__name__}: {e}"
            print(f"'Hey Corvus' kapalı: {self.hata}", flush=True)

    def _spotter(self):
        import sherpa_onnx
        dosyalar = _ascii_yol(model_indir())
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write(anahtar_sozcukler(self.ifadeler, dosyalar["tokens"], dosyalar["bpe"]))
            anahtar_dosyasi = f.name
        return sherpa_onnx.KeywordSpotter(
            tokens=str(dosyalar["tokens"]), encoder=str(dosyalar["encoder"]), decoder=str(dosyalar["decoder"]),
            joiner=str(dosyalar["joiner"]), keywords_file=anahtar_dosyasi, num_threads=1,
            keywords_threshold=self.esik, keywords_score=1.5, provider="cpu",
        )

    def _dinle(self):
        import sounddevice as sd
        spotter = self._spotter()
        akis = spotter.create_stream()
        son_uyanma = 0.0
        blok = int(0.1 * _ORNEKLEME)  # 100 ms
        print("'Hey Corvus' dinleniyor.", flush=True)
        with sd.InputStream(channels=1, dtype="float32", samplerate=_ORNEKLEME, blocksize=blok) as mikrofon:
            while not self.durdu.is_set():
                ornekler, _ = mikrofon.read(blok)
                if self.duraklat.is_set():
                    continue
                akis.accept_waveform(_ORNEKLEME, ornekler.reshape(-1))
                while spotter.is_ready(akis):
                    spotter.decode_stream(akis)
                    sonuc = spotter.get_result(akis)
                    if not sonuc:
                        continue
                    spotter.reset_stream(akis)
                    if time.monotonic() - son_uyanma < 2:  # aynı söyleyiş iki kez yakalanmasın
                        continue
                    son_uyanma = time.monotonic()
                    try:
                        self.on_wake(sonuc.replace("_", " "))
                    except Exception as e:
                        print(f"'Hey Corvus' işlenemedi: {e}", flush=True)


if __name__ == "__main__":
    u = Uyandirma(lambda ifade: print(f"Duyuldu: {ifade}", flush=True)).start()
    try:
        while u._thread.is_alive():
            time.sleep(0.5)
    except KeyboardInterrupt:
        u.stop()
