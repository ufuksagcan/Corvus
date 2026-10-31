"""llama.cpp geçişinin donanım seçimi, paket seçimi ve sunucuyla konuşma kısımları (GPU ve model gerekmez)."""
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import donanim  # noqa: E402
import llama_sunucu  # noqa: E402
from config import config  # noqa: E402
from donanim import GPU, Donanim, profil_sec  # noqa: E402
from llm_manager import LLMManager  # noqa: E402


def _gpu(bos_gb, toplam_gb=8.0):
    return Donanim(GPU("NVIDIA GeForce RTX 5050", toplam_gb, bos_gb), 16.0, 8)


class ProfilTests(unittest.TestCase):
    def test_8gb_kart_8b_modeli_tamamen_gpuya_koyar(self):
        p = profil_sec(_gpu(7.4))
        self.assertEqual((p.model, p.gpu_katman, p.arka_uc), ("8b", 999, "cuda"))
        self.assertGreaterEqual(p.baglam, 8192)

    def test_buyuk_kart_daha_uzun_baglam_alir(self):
        self.assertEqual(profil_sec(_gpu(11.5, 12.0)).baglam, 16384)

    def test_kucuk_kartta_sigan_daha_kucuk_model_secilir(self):
        p = profil_sec(_gpu(5.5, 6.0))
        self.assertNotEqual(p.model, "8b")
        self.assertEqual(p.gpu_katman, 999)

    def test_zayif_kartta_bile_1_7b_otomatik_secilmez(self):
        p = profil_sec(_gpu(3.5, 4.0))
        self.assertEqual(p.model, "4b")
        self.assertLess(p.gpu_katman, 999)

    def test_gpu_yoksa_islemci_modeli(self):
        p = profil_sec(Donanim(None, 16.0, 8))
        self.assertEqual((p.model, p.gpu_katman), (config.CPU_MODEL, 0))

    def test_sabit_model_sigmazsa_katmanlar_bolunur(self):
        with mock.patch.object(config, "LLM_MODEL", "8b"), mock.patch.object(config, "MAX_CONTEXT_TOKENS", 8192):
            p = profil_sec(_gpu(4.5, 6.0))
        self.assertEqual((p.model, p.baglam), ("8b", 8192))
        self.assertTrue(0 < p.gpu_katman < 36, p.gpu_katman)

    def test_az_ramde_islemci_baglami_kisalir(self):
        self.assertEqual(profil_sec(Donanim(None, 6.0, 4)).baglam, 4096)

    def test_islemci_zorlanirsa_gpu_kullanilmaz(self):
        with mock.patch.object(config, "LLM_ARKA_UC", "cpu"):
            p = profil_sec(_gpu(7.4))
        self.assertEqual((p.gpu_katman, p.arka_uc), (0, "cpu"))

    def test_nvidia_smi_ciktisi_okunur(self):
        cikti = SimpleNamespace(stdout="NVIDIA GeForce RTX 5050, 8151, 7400\n")
        with mock.patch.object(donanim.shutil, "which", return_value="nvidia-smi"), \
                mock.patch.object(donanim.subprocess, "run", return_value=cikti):
            gpu = donanim.nvidia_gpu()
        self.assertEqual(gpu.ad, "NVIDIA GeForce RTX 5050")
        self.assertAlmostEqual(gpu.bos_gb, 7400 / 1024)


class PaketTests(unittest.TestCase):
    WIN = ["llama-b7000-bin-win-cpu-x64.zip", "llama-b7000-bin-win-cpu-arm64.zip",
           "llama-b7000-bin-win-cuda-12.4-x64.zip", "llama-b7000-bin-win-cuda-13.1-x64.zip",
           "cudart-llama-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-13.1-x64.zip",
           "llama-b7000-bin-win-vulkan-x64.zip", "llama-b7000-bin-win-hip-radeon-x64.zip",
           "llama-b7000-bin-ubuntu-x64.zip", "llama-b7000-xcframework.zip"]

    def _sec(self, arka_uc):
        return [ad for ad in self.WIN if llama_sunucu._paket_uygun(ad, arka_uc)]

    @unittest.skipUnless(os.name == "nt", "Windows paket adları")
    def test_windows_paketleri(self):
        self.assertEqual(self._sec("cpu"), ["llama-b7000-bin-win-cpu-x64.zip"])
        self.assertEqual(self._sec("vulkan"), ["llama-b7000-bin-win-vulkan-x64.zip"])
        self.assertEqual(len(self._sec("cuda")), 2)

    @unittest.skipIf(os.name == "nt", "Linux paket adları")
    def test_linux_paketleri(self):
        self.assertEqual(self._sec("cpu"), ["llama-b7000-bin-ubuntu-x64.zip"])

    def test_en_yeni_cuda_ve_eslesen_cudart_secilir(self):
        varliklar = [{"name": ad, "browser_download_url": ad} for ad in self.WIN]
        surumler = [{"tag_name": "b7001", "assets": [{"name": "nightly-tag.txt"}]},
                    {"tag_name": "b7000", "assets": varliklar}]
        with mock.patch.object(llama_sunucu.os, "name", "nt"), \
                mock.patch.object(llama_sunucu.requests, "get",
                                  return_value=SimpleNamespace(json=lambda: surumler)):
            surum, dosyalar = llama_sunucu._surum_bul("cuda")
        self.assertEqual(surum["tag_name"], "b7000")
        self.assertEqual([d["name"] for d in dosyalar],
                         ["llama-b7000-bin-win-cuda-13.1-x64.zip", "cudart-llama-bin-win-cuda-13.1-x64.zip"])


class _SahteSunucu(BaseHTTPRequestHandler):
    istekler = []

    def do_POST(self):
        govde = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).istekler.append(govde)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for parca in ["Mer", "haba", "!"]:
            self.wfile.write(f"data: {json.dumps({'content': parca, 'stop': False})}\n\n".encode())
        self.wfile.write(f"data: {json.dumps({'content': '', 'stop': True})}\n\n".encode())

    def log_message(self, *args):
        pass


class _SahteTokenizer:
    def apply_chat_template(self, messages, tools=None, tokenize=False, add_generation_prompt=True, enable_thinking=False):
        return "".join(f"<{m['role']}>{m['content']}" for m in messages) + "<assistant>"

    def __call__(self, text, add_special_tokens=False):
        return {"input_ids": list(range(len(text)))}


class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = HTTPServer(("127.0.0.1", 0), _SahteSunucu)
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()

    def _llm(self, baglam=1000):
        llm = LLMManager.__new__(LLMManager)
        llm.tokenizer, llm.load_error, llm.seed, llm.context_tokens = _SahteTokenizer(), None, None, baglam
        llm._lock = threading.Lock()
        llm._server = SimpleNamespace(adres=f"http://127.0.0.1:{self.http.server_port}")
        _SahteSunucu.istekler.clear()
        return llm

    def test_akis_metni_birikerek_gelir(self):
        parcalar = list(self._llm().stream([{"role": "user", "content": "selam"}]))
        self.assertEqual(parcalar, ["Mer", "Merhaba", "Merhaba!"])
        istek = _SahteSunucu.istekler[0]
        self.assertTrue(istek["cache_prompt"])
        self.assertIn("<|im_end|>", istek["stop"])
        self.assertEqual(istek["n_predict"], 1000 - len(istek["prompt"]))

    def test_on_ek_ve_ayarlar_iletilir(self):
        llm = self._llm()
        llm.seed = 7
        cevap = llm.generate([{"role": "user", "content": "x"}], max_new_tokens=4, assistant_prefix="Karar:",
                             temperature=0.1)
        self.assertEqual(cevap, "Karar:Merhaba!")
        istek = _SahteSunucu.istekler[0]
        self.assertEqual((istek["n_predict"], istek["temperature"], istek["seed"]), (4, 0.1, 7))

    def test_baglama_sigmayan_istem_hata_verir(self):
        with self.assertRaises(RuntimeError):
            list(self._llm(baglam=5).stream([{"role": "user", "content": "uzun bir mesaj"}]))


if __name__ == "__main__":
    unittest.main()
