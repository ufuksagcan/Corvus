"""İş parçacığına özgü "şimdi" (TASARIM.md, "Zaman").

Ajan `datetime.now()`'ı main_agent (bağlam mesajındaki tarih/saat) ve arguman_duzelt (gün/saat düzeltme) içinde,
zorlu yardımcıları sahte_araclar ve vakalar içinde çağırır. 48 iş parçacığı aynı anda farklı anlarda geçen vakaları
koştuğu için `datetime` küresel olarak yamanamaz: `kur()` bu modüllerin `datetime` adını, `now()`/`today()`'i o iş
parçacığının sabit anını (yoksa gerçek saati) döndüren bir alt sınıfla değiştirir.

    zaman.kur()                       # bir kez; main_agent sonradan içe aktarıldıysa yeniden çağrılır
    with zaman.sabit_zaman(an):       # bu iş parçacığında an
        ...
"""
import importlib
import sys
import threading
from contextlib import contextmanager
from datetime import datetime as _Gercek

import ortak  # noqa: F401  (sys.path: sahte_araclar ve vakalar tests/zorlu_test'te)

VARSAYILAN_MODULLER = ("main_agent", "arguman_duzelt", "sahte_araclar", "vakalar")

_yerel = threading.local()


class _Meta(type):
    # now() gerçek datetime döndürür ve modüller ondan türeyen değerler de görür: isinstance(x, datetime) bozulmasın
    def __instancecheck__(cls, nesne):
        return isinstance(nesne, _Gercek)

    def __subclasscheck__(cls, alt):
        return issubclass(alt, _Gercek)


class SabitDatetime(_Gercek, metaclass=_Meta):
    """`datetime` yerine geçer: kurma, fromisoformat, strptime, timedelta aritmetiği aynen; yalnız now/today
    bu iş parçacığının sabit anını verir."""

    @classmethod
    def now(cls, tz=None):
        an = getattr(_yerel, "an", None)
        if an is None:
            return _Gercek.now(tz)
        if tz is not None:
            return an.astimezone(tz)   # an yerel saattir (naif ise sistem saat dilimi sayılır)
        return an.astimezone().replace(tzinfo=None) if an.tzinfo else an

    @classmethod
    def today(cls):
        return cls.now()


def _gercek(an) -> _Gercek | None:
    if an is None or type(an) is _Gercek:
        return an
    if isinstance(an, str):
        return _Gercek.fromisoformat(an)
    return _Gercek(an.year, an.month, an.day, an.hour, an.minute, an.second, an.microsecond, an.tzinfo, fold=an.fold)


def kur(moduller=None) -> list[str]:
    """Modüllerin `datetime` adını SabitDatetime yapar (tekrar çağrılabilir). `moduller` ad ya da modül listesi;
    verilmezse VARSAYILAN_MODULLER'den içe aktarılabilenler (main_agent torch ister: yerelde kuru.stub_modulleri()
    sonrası). Dönüş: yamanan modül adları."""
    kesin = moduller is not None
    yamanan = []
    for m in moduller if kesin else VARSAYILAN_MODULLER:
        if isinstance(m, str):
            if m in sys.modules:
                m = sys.modules[m]
            elif kesin:
                m = importlib.import_module(m)
            else:
                try:
                    m = importlib.import_module(m)
                except ImportError:   # torch/transformers yok: main_agent stub'lardan sonra yeniden kur()'la gelir
                    continue
        eski = getattr(m, "datetime", None)
        if eski is not SabitDatetime:
            if not (isinstance(eski, type) and issubclass(eski, _Gercek)):
                raise ValueError(f"{m.__name__}.datetime bir datetime sınıfı değil: {eski!r}")
            m.datetime = SabitDatetime
        yamanan.append(m.__name__)
    return yamanan


@contextmanager
def sabit_zaman(an):
    """Bu iş parçacığında `datetime.now()` = an (datetime ya da ISO dize; None gerçek saate döner). İç içe
    kullanılabilir: çıkışta önceki an geri gelir."""
    onceki = getattr(_yerel, "an", None)
    _yerel.an = _gercek(an)
    try:
        yield _yerel.an
    finally:
        _yerel.an = onceki


def simdi() -> _Gercek:
    """Bu iş parçacığının anı (sabitlenmemişse gerçek saat)."""
    return SabitDatetime.now()
