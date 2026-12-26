"""Masaüstüne ve Başlat menüsüne "Corvus" kısayolu ekler; asistan terminal penceresi olmadan açılır.
Eski "Kişisel Asistan" kısayolu varsa kaldırılır.

    python kisayol_olustur.py
"""
import subprocess
import sys
from pathlib import Path

PROJE = Path(__file__).resolve().parent
IKON = PROJE / "arayuz" / "ikon.ico"


def ikon_olustur():
    """arayuz/ikon.svg'nin aynısını birkaç boyutta .ico olarak çizer."""
    from PIL import Image, ImageDraw

    olcek = 4
    boyut = 256 * olcek
    resim = Image.new("RGBA", (boyut, boyut), (0, 0, 0, 0))
    cizim = ImageDraw.Draw(resim)
    birim = boyut / 64
    cizim.rounded_rectangle([0, 0, boyut - 1, boyut - 1], radius=14 * birim, fill="#c96442")
    yildiz = [(32, 12), (36.6, 26.4), (51, 32), (36.6, 36.6), (32, 52), (27.4, 36.6), (13, 32), (27.4, 26.4)]
    cizim.polygon([(x * birim, y * birim) for x, y in yildiz], fill="#ffffff")
    resim.resize((256, 256), Image.LANCZOS).save(IKON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (256, 256)])


def _pythonw() -> str:
    calisan = Path(sys.executable)
    pencere_siz = calisan.with_name("pythonw.exe")
    return str(pencere_siz if pencere_siz.exists() else calisan)


def kisayol_olustur() -> list[Path]:
    import win32com.client

    kabuk = win32com.client.Dispatch("WScript.Shell")
    yerler = [Path(kabuk.SpecialFolders("Desktop")), Path(kabuk.SpecialFolders("Programs"))]
    olusan = []
    for yer in yerler:
        eski = yer / "Kişisel Asistan.lnk"
        if eski.exists():
            eski.unlink()
        yol = yer / "Corvus.lnk"
        kisayol = kabuk.CreateShortcut(str(yol))
        kisayol.TargetPath = _pythonw()
        kisayol.Arguments = f'"{PROJE / "app.py"}"'
        kisayol.WorkingDirectory = str(PROJE)
        kisayol.IconLocation = str(IKON)
        kisayol.Description = "Corvus"
        kisayol.Save()
        olusan.append(yol)
    return olusan


if __name__ == "__main__":
    ikon_olustur()
    for yol in kisayol_olustur():
        print(f"Kısayol oluşturuldu: {yol}")
    # Windows simge önbelleği eski simgeyi göstermesin.
    subprocess.run(["ie4uinit.exe", "-show"], check=False, capture_output=True)
