"""Görev çubuğunun sağ altındaki bildirim alanında (sistem tepsisi) asistan simgesi.

Pencere kapatılınca asistan (ve yüklü dil modeli) arka planda çalışmaya devam eder; simgeye tıklayınca pencere
yeniden açılır. Simgenin menüsünden "Kapat" seçilince model dahil her şey kapanır ve kullanıcı yeniden açana
kadar hiçbir şey çalışmaz.
"""
import threading
from pathlib import Path

_IKON = Path(__file__).resolve().parent / "arayuz" / "ikon.ico"


def _ikon_resmi():
    from PIL import Image, ImageDraw

    try:
        return Image.open(_IKON)
    except Exception:
        resim = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        cizim = ImageDraw.Draw(resim)
        cizim.rounded_rectangle([0, 0, 63, 63], radius=14, fill="#c96442")
        cizim.polygon([(32, 12), (36.6, 26.4), (51, 32), (36.6, 36.6), (32, 52), (27.4, 36.6), (13, 32), (27.4, 26.4)],
                      fill="#ffffff")
        return resim


class Tepsi:
    """``ac``: pencereyi açar ya da öne getirir. ``kapat``: uygulamayı tamamen kapatır (geri dönmez)."""

    def __init__(self, baslik: str, ac, kapat):
        import pystray

        self._ac = ac
        self._kapat = kapat
        self._ipucu_gosterildi = False
        menu = pystray.Menu(
            pystray.MenuItem("Asistanı aç", self._ac_tiklandi, default=True),  # sol tık da bunu yapar
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Kapat (modeli de kapatır)", self._kapat_tiklandi),
        )
        self.icon = pystray.Icon("KisiselAsistan", _ikon_resmi(), baslik, menu)

    def baslat(self):
        # Windows'ta pystray ana iş parçacığı dışında çalışabilir; sunucu ana iş parçacığında kalır.
        threading.Thread(target=self.icon.run, name="tepsi", daemon=True).start()

    def bildir(self, metin: str):
        try:
            self.icon.notify(metin, self.icon.title)
        except Exception:
            pass

    def pencere_kapandi(self):
        """Pencere ilk kez kapatıldığında asistanın kapanmadığını bir kez hatırlatır."""
        if self._ipucu_gosterildi:
            return
        self._ipucu_gosterildi = True
        self.bildir("Asistan arka planda çalışıyor. Açmak için sağ alttaki simgeye tıklayın; "
                    "tamamen kapatmak için simgeye sağ tıklayıp Kapat'ı seçin.")

    def _ac_tiklandi(self, _icon=None, _item=None):
        try:
            self._ac()
        except Exception as hata:
            print(f"Pencere açılamadı: {hata}", flush=True)

    def _kapat_tiklandi(self, _icon=None, _item=None):
        try:
            self.icon.stop()
        finally:
            self._kapat()


def tepsi_olustur(baslik: str, ac, kapat) -> Tepsi | None:
    """pystray kurulu değilse ya da simge eklenemezse None döner; uygulama o zaman eski davranışla
    (pencere kapanınca tamamen kapanarak) çalışır."""
    try:
        tepsi = Tepsi(baslik, ac, kapat)
        tepsi.baslat()
        return tepsi
    except Exception as hata:
        print(f"Bildirim alanı simgesi eklenemedi ({hata}); pencere kapanınca asistan da kapanacak.", flush=True)
        return None
