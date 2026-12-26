"""Corvus'u başlatır: pencereyi hemen açar, sunucuyu çalıştırır, hazır olunca arayüze geçer.

    python kisayol_olustur.py     # masaüstüne terminal penceresiz kısayol ekler (normal kullanım)
    python app.py                 # terminalde hata ayıklamak için (baslat.bat de bunu çalıştırır)
    python app.py --pencere-acma  # yalnızca sunucu; arayüz http://127.0.0.1:7860 adresinde
"""
import argparse
import os
import sys
import traceback
from pathlib import Path

_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "KisiselAsistan"  # masaustu.DATA_DIR ile aynı
_LOG_FILE = _DATA_DIR / "asistan.log"
# Kısayol pythonw ile açılır: terminal olmadığı için çıktılar günlüğe yazılır (yoksa print ve uvicorn hata verir).
if sys.stdout is None or sys.stderr is None:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(_LOG_FILE, "w", encoding="utf-8", buffering=1)

from config import config  # noqa: E402
from masaustu import Masaustu, open_window, server_up  # noqa: E402


def _show_error(text: str):
    """Terminal yokken (kısayolla açılınca) hatanın görünmesi için."""
    print(text, flush=True)
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, f"Corvus başlatılamadı.\n\n{text[-600:]}\n\nGünlük: {_LOG_FILE}",
                                         config.APP_TITLE, 0x10)


def main():
    parser = argparse.ArgumentParser(description="Corvus")
    parser.add_argument("--pencere-acma", action="store_true", help="arayüz penceresini açma, yalnızca sunucuyu çalıştır")
    parser.add_argument("--port", type=int, default=config.APP_PORT)
    args = parser.parse_args()
    url = f"http://{config.APP_HOST}:{args.port}"

    if server_up(url):  # zaten çalışıyorsa yalnızca yeni bir pencere aç
        print("Corvus zaten çalışıyor, pencere açılıyor.")
        open_window(url, wait=False)
        return

    if not args.pencere_acma:
        open_window(url)  # ağır içe aktarmalardan önce: pencere hemen görünsün

    import uvicorn

    from conversation_store import ConversationStore
    from main_agent import LeadAgent
    from server import create_app

    print("Corvus başlatılıyor... (dil modeli arka planda yükleniyor)")
    agent = LeadAgent()
    desktop = Masaustu(url)
    # Görev çubuğu simgesi varken pencereler kapatılınca Corvus arka planda kalır; simgeden ya da "Hey Corvus"
    # ile yeniden açılır, çıkış simgenin menüsünden. Simge yoksa eskisi gibi pencere kapanınca uygulama kapanır.
    tray = (not args.pencere_acma) and config.TRAY_ICON and os.name == "nt" and desktop.tepsi_baslat()
    on_all_closed = None if (args.pencere_acma or tray) else (lambda: os._exit(0))
    app = create_app(agent, ConversationStore(), on_all_closed=on_all_closed, masaustu=desktop)
    desktop.bind(app.state)
    if config.WAKE_WORD and not args.pencere_acma and os.name == "nt":
        desktop.uyandirma_baslat()
    print(f"Arayüz: {url}")
    uvicorn.run(app, host=config.APP_HOST, port=args.port, log_level="warning")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        _show_error(traceback.format_exc())
        sys.exit(1)
