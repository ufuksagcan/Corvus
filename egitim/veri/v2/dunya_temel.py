"""Eğitim dünyasının vakaya göre sabit temel değerleri. Hem araçlar (dunya.py) hem de beklenen değerleri vaka
kurulurken hesaplayan üreticiler (tohumlar, massive_bol) bunları kullanır; ikisi aynı sayıyı görür.

Değerler test dünyasından (tests/zorlu_test/sahte_araclar.py) bilerek farklıdır: kurlar ±%3 oynar, IP ve bilgisayar
adı vakaya göre değişir. Model sabit test sayılarını ezberleyemez.
"""
import hashlib
import random
from datetime import datetime

import ortak  # noqa: F401  (sys.path)
from arac_benzetim import hava_gunleri as _hava_gunleri
from sahte_araclar import KURLAR as TEST_KURLARI
from sahte_araclar import para_kodu, tr_sayi  # noqa: F401  (dışarıya da verilir)


def _rng(tohum, ek: str) -> random.Random:
    return random.Random(int(hashlib.sha1(f"{tohum}-{ek}".encode()).hexdigest()[:12], 16))


def kurlar(tohum) -> dict[str, float]:
    """Test kurlarının ±%3 içinde, vakaya göre sabit kurlar (TRY = 1)."""
    r = _rng(tohum, "kur")
    out = {}
    for kod, deger in TEST_KURLARI.items():
        if kod == "TRY":
            out[kod] = 1.0
            continue
        oran = 1 + r.uniform(-0.03, 0.03)
        if abs(oran - 1) < 0.004:  # test kurunun aynısı çıkmasın
            oran += 0.006
        basamak = 4 if deger < 1 else 2
        out[kod] = round(deger * oran, basamak)
    return out


def cevir(kur: dict, kaynak, hedef="TRY", miktar=1) -> float | None:
    src, dst = para_kodu(kaynak), para_kodu(hedef or "TRY")
    if src not in kur or dst not in kur:
        return None
    try:
        return float(str(miktar).replace(",", ".")) * kur[src] / kur[dst]
    except ValueError:
        return None


_AD_ONEK = ["DESKTOP", "LAPTOP", "PC", "EV-PC", "OFIS"]


def sistem(tohum) -> dict:
    """Terminal araçlarının göstereceği bilgisayar bilgileri."""
    r = _rng(tohum, "sistem")
    ag = r.choice(["192.168.1", "192.168.0", "10.0.0", "192.168.2", "172.16.0"])
    ip = f"{ag}.{r.randrange(2, 250)}"
    if ip == "192.168.1.34":
        ip = f"{ag}.{r.randrange(35, 250)}"
    harf = "".join(r.choice("ABCDEFGHJKLMNPRSTUVYZ0123456789") for _ in range(7))
    disk_toplam = r.choice([237, 256, 476, 512, 931, 1000])
    return {
        "ip": ip, "ag_gecidi": f"{ag}.1", "maske": "255.255.255.0",
        "bilgisayar_adi": f"{r.choice(_AD_ONEK)}-{harf}",
        "kullanici": r.choice(["ayse", "mehmet", "zeynep", "can", "elifnaz", "burak", "selin", "emre", "user"]),
        "windows": r.choice(["Microsoft Windows [Version 10.0.22631.4890]", "Microsoft Windows [Version 10.0.26100.3194]",
                             "Microsoft Windows [Version 10.0.19045.5371]"]),
        "islemci": r.choice(["Intel(R) Core(TM) i5-12400F", "AMD Ryzen 5 5600X 6-Core Processor",
                             "Intel(R) Core(TM) i7-1165G7 @ 2.80GHz", "AMD Ryzen 7 7840HS"]),
        "bellek_gb": r.choice([8, 16, 16, 32]),
        "disk_toplam_gb": disk_toplam, "disk_bos_gb": round(disk_toplam * r.uniform(0.08, 0.7), 1),
    }


def hava_gunleri(konum: str, gun: int, an: datetime) -> list[dict]:
    """arac_benzetim.hava_gunleri: get_weather aracının göstereceği günler (tarih, lo, hi, yagis, kod, mm, ruzgar)."""
    return _hava_gunleri(konum, gun, an)
