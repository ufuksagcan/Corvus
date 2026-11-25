"""Gizli test vakaları: zorlu testin `vakalar.py` arayüzü (`TUM`, `VAKALAR`, `YOK`, `Sonuc`).

Kaynaklar (README.md):
  massive_test.jsonl  MASSIVE test bölümünden seçilen kayıtlar (egitim/veri/v2/massive_bol.py yazar). Beklenen,
                      zamana bağlı işleyicilerden çıktığı için kayıtta değil kontrol anında kurulur.
  ufuk.jsonl          Kullanıcının kendi istekleri; sonradan elle etiketlenir: {id, istek, beklenen, hafiza, gecmis,
                      kategori}. `beklenen` yazılmamış satırlar atlanır.

torch gerekmez: `main_agent` içe aktarılmaz.
"""
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "egitim" / "veri" / "v2"))
import ortak  # noqa: E402  (sys.path: depo kökü, tests/zorlu_test, egitim/veri, egitim/veri/v2)

import dunya as dunya_modulu  # noqa: E402
import massive_bol  # noqa: E402
import vaka as vaka_modulu  # noqa: E402
from vakalar import TUM, YOK, Sonuc  # noqa: E402,F401  (zorlu testle aynı nesneler: calistir.puanla bunlara bakar)

DUNYA = dunya_modulu.TestDunyasi()
VAKALAR: list[dict] = []


def _uyar(mesaj: str) -> None:
    print(f"gizli_vakalar: {mesaj}", file=sys.stderr)


def _beklenen_fn(kayit: dict):
    """Kontrol anında `massive_bol.massive_beklenen` ile (şimdiki zaman, aynı tohum) kurar. İşleyici o anda sonuç
    vermezse son iyi beklenen kullanılır; ilk çağrıda vermezse kayıt 6 anda dayanıklı çıktığı için o anlardan biri."""
    son = {}

    def kur():
        try:
            son["b"] = massive_bol.massive_beklenen(kayit, datetime.now(), DUNYA)
        except ValueError:
            if "b" not in son:
                for an in massive_bol.ZAMAN_ORNEKLERI:
                    try:
                        son["b"] = massive_bol.massive_beklenen(kayit, an, DUNYA)
                        break
                    except ValueError:
                        continue
                else:
                    raise
        return son["b"]
    kur()   # vaka_V ilk/gerekli/yasak'ı kurulurken okur: hata burada, import anında görünsün
    return kur


def _ekle(vaka: dict) -> None:
    VAKALAR.append(vaka_modulu.vaka_V(vaka, an_fn=datetime.now, dunya=DUNYA))


def _yukle() -> None:
    for k in ortak.oku_jsonl(ortak.GIZLI / "massive_test.jsonl"):
        try:
            _ekle({"id": k["id"], "kullanici": k["utt"], "kategori": k["kategori"], "hafiza": k.get("hafiza") or [],
                   "aile": f"massive:{k['intent']}", "beklenen": _beklenen_fn(k)})
        except (KeyError, ValueError) as e:
            _uyar(f"{k.get('id')} atlandı: {e}")
    for k in ortak.oku_jsonl(ortak.GIZLI / "ufuk.jsonl"):
        if not k.get("beklenen"):
            continue   # henüz etiketlenmemiş
        if sorunlar := vaka_modulu.dogrula_beklenen(k["beklenen"]):
            _uyar(f"{k.get('id')} atlandı: {'; '.join(sorunlar)}")
            continue
        _ekle({"id": k["id"], "kullanici": k["istek"], "kategori": k.get("kategori") or "", "hafiza": k.get("hafiza") or [],
               "gecmis": k.get("gecmis") or [], "aile": "ufuk", "beklenen": k["beklenen"]})


_yukle()
