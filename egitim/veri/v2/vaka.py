"""`beklenen` sözlüğünün denetleyicisi (TASARIM.md, "Beklenen ve denetleyici"), gizli test için zorlu V sözlüğü ve
Qwen3 şablonunun araç çağrılı asistan mesajını geçmişte yazdığı biçim (`kanonik`).

Anlamlar zorlu testinkiyle aynıdır: vakalar.py yardımcıları tek çağrılık bir `Sonuc` üzerinde yeniden kullanılır,
ilk/gerekli/yasak calistir.py `puanla` gibidir. İki fark bilerek vardır: `i` verilmemişse aracın herhangi bir
çağrısı yeter (zorlu yardımcıları ilk çağrıya bakar; tablo "bir çağrıda" der) ve saat hesabı `datetime.now()`
yerine vakanın anına (`an`) göredir; 48 iş parçacığı farklı anları aynı anda denetler.
"""
import json
import re
from collections import Counter
from datetime import datetime, timedelta

import ortak
import vakalar
from prompts import ONAY_SORUSU
from sahte_araclar import KURLAR, norm, para_kodu
from sahte_araclar import cevir as test_cevir
from tool_schemas import TOOL_NAMES, TOOLS
from vakalar import Sonuc

_ONAY_ONEK = ONAY_SORUSU.partition("{")[0].rstrip(": ")   # "Bu işlem geri alınamaz"
_HATA_ONEK = ("[HATA]", "[İSTİSNA]")                      # calistir_vaka'nın hata ve istisna cevapları
MEDYA_EYLEMLERI = ("oynat_duraklat", "sonraki", "onceki", "ses_ac", "ses_kis", "sessiz")
_UST_ALANLAR = ("ilk", "gerekli", "yasak", "kontroller")
# Denetçinin baktığı argüman yalnız bu araçlarda var (yt: sorgu/kanal, hafiza: bilgi)
_ARAC_KISITI = {"yt": ("youtube_play", "youtube_search"), "hafiza": ("save_memory", "forget_memory")}


# ---------------------------------------------------------------- yardımcılar
def _liste(x) -> list:
    """Tek dize de liste sayılır: `["kars"]` yerine `"kars"` yazılmışsa harflerine bölünmesin."""
    if x is None:
        return []
    return [x] if isinstance(x, (str, int, float)) else list(x)


def _an(an):
    return datetime.fromisoformat(an) if isinstance(an, str) else an


def _adaylar(s: Sonuc, arac: str, i=None) -> list[Sonuc]:
    """Aracın çağrıları (i verilmişse yalnız i. çağrı), her biri tek çağrılık Sonuc: zorlu yardımcıları
    `s.args(arac)` ile ilk çağrıya baktığı için her çağrı ayrı denenir."""
    hepsi = s.hepsi(arac)
    if i is not None:
        hepsi = [hepsi[i]] if -len(hepsi) <= i < len(hepsi) else []
    return [Sonuc([(arac, a)], s.cevap) for a in hepsi]


def _uymadi(tur: str, beklenen: str, arac: str, adaylar: list[Sonuc]) -> str:
    if not adaylar:
        return f"{tur}: {arac} çağrılmadı"
    gorulen = json.dumps([t.args(arac) for t in adaylar], ensure_ascii=False, default=str)
    return f"{tur}: {beklenen} beklenirken {gorulen[:160]}"


def _metin(x) -> str:
    return "" if x is None else str(x)


# ---------------------------------------------------------------- saat (zorlu _saniye_hedefe/_saat_ayni, an'a göre)
def _saniye_hedefe(saat: str, an: datetime) -> int:
    h, m = map(int, saat.split(":"))
    hedef = an.replace(hour=h, minute=m, second=0, microsecond=0)
    if hedef <= an:
        hedef += timedelta(days=1)
    return int((hedef - an).total_seconds())


_saat_ayni = vakalar._saat_ayni   # şimdiye bağlı değil, aynen kullanılır


def _hatirlatma_uyar(a: dict, an, saat, saniye, mesajda, tolerans) -> bool:
    if not a:
        return False
    if mesajda and not any(norm(k) in norm(a.get("mesaj", "")) for k in mesajda):
        return False
    try:
        sn = int(float(a.get("saniye"))) if a.get("saniye") not in (None, "") else None
    except (TypeError, ValueError):
        sn = None
    if saat:
        return _saat_ayni(a.get("saat"), saat) or (sn is not None and abs(sn - _saniye_hedefe(saat, an)) <= tolerans)
    if saniye is not None:
        if sn is not None and abs(sn - saniye) <= max(5, saniye * 0.01):
            return True
        hedef = f"{an + timedelta(seconds=saniye):%H:%M}"
        return a.get("saat") not in (None, "") and abs(_saniye_hedefe(hedef, an) - saniye) <= 120 and \
            _saat_ayni(a.get("saat"), hedef)
    return True


# ---------------------------------------------------------------- kontrol türleri: geçerse None, geçmezse neden
def _hava(k, c):
    g = k.get("gun_en_az")
    adaylar = _adaylar(c.s, "get_weather", k.get("i"))
    if any(vakalar.konum(t, *_liste(k["konum"])) and "'" not in _metin(t.args("get_weather").get("konum"))
           and (g is None or vakalar.gun_en_az(t, g)) for t in adaylar):
        return None
    return _uymadi("hava", f"konum {_liste(k['konum'])}" + (f", gün ≥ {g}" if g else ""), "get_weather", adaylar)


def _doviz(k, c):
    kaynak, hedef = para_kodu(k["kaynak"]), para_kodu(k.get("hedef") or "TRY")
    miktar = None if k.get("miktar") is None else float(k["miktar"])
    adaylar = _adaylar(c.s, "get_exchange_rate", k.get("i"))
    if not any(vakalar.doviz_dogru(t, kaynak, hedef, miktar) for t in adaylar):
        return _uymadi("doviz", f"{'' if miktar is None else f'{miktar:g}'} {kaynak}>{hedef}".strip(),
                       "get_exchange_rate", adaylar)
    if k.get("cevapta") is False:   # yazılmamışsa beklenen.doviz'in varsayılanı: cevapta
        return None
    # dunya yoksa test dünyası (sahte_araclar kurları): zorlu doviz_cevapta'nın kendisi
    v = (c.dunya.cevir if c.dunya is not None else test_cevir)(kaynak, hedef, miktar or 1)
    if v is None:
        return f"doviz: {kaynak}>{hedef} dünyada çevrilemedi"
    tam = f"{int(v):,}".replace(",", ".")
    return None if c.s.sayi(tam) or c.s.sayi(str(int(v))) else f"doviz: cevapta {tam} yok"


def _hatirlatma(k, c):
    saat, saniye = k.get("saat"), k.get("saniye")
    if (saat or saniye is not None) and c.an is None:
        raise ValueError("hatirlatma denetimi için an gerekli")
    mesajda, tolerans = _liste(k.get("mesajda")), 180 if k.get("tolerans") is None else k["tolerans"]
    adaylar = _adaylar(c.s, "schedule_task", k.get("i"))
    if any(_hatirlatma_uyar(t.args("schedule_task"), c.an, saat, saniye, mesajda, tolerans) for t in adaylar):
        return None
    zaman = f"saat {saat}" if saat else f"{saniye} sn" if saniye is not None else "hatırlatma"
    return _uymadi("hatirlatma", zaman + (f", mesajda {mesajda}" if mesajda else ""), "schedule_task", adaylar)


def _yt(k, c):
    arac, sorgu = k["arac"], _liste(k.get("sorgu")) or None
    adaylar = _adaylar(c.s, arac)
    if any(vakalar.yt(t, arac, k.get("kanal"), sorgu, k.get("en_yeni"), k.get("adet")) for t in adaylar):
        return None
    istenen = {a: k.get(a) for a in ("kanal", "sorgu", "en_yeni", "adet") if k.get(a) is not None}
    return _uymadi("yt", json.dumps(istenen, ensure_ascii=False), arac, adaylar)


def _uygulama(k, c):
    anahtar, hepsi = _liste(k["anahtar"]), _liste(k.get("hepsi"))
    adaylar = _adaylar(c.s, "open_application")
    if any(vakalar.uygulama(t, *anahtar) and
           all(norm(h) in norm(t.args("open_application").get("uygulama", "")) for h in hepsi) for t in adaylar):
        return None
    return _uymadi("uygulama", f"{anahtar}" + (f" ve hepsi {hepsi}" if hepsi else ""), "open_application", adaylar)


def _medya(k, c):
    adaylar = _adaylar(c.s, "media_control")
    return None if any(vakalar.medya(t, k["eylem"]) for t in adaylar) else \
        _uymadi("medya", k["eylem"], "media_control", adaylar)


def _tus(k, c):
    secenekler = _liste(k["secenekler"])
    adaylar = _adaylar(c.s, "press_key")
    return None if any(vakalar.tus(t, *secenekler) for t in adaylar) else \
        _uymadi("tus", f"{secenekler}", "press_key", adaylar)


def _hafiza(k, c):
    kelimeler = _liste(k["kelimeler"])
    adaylar = _adaylar(c.s, k["arac"])
    return None if any(vakalar.hafiza_metni(t, k["arac"], *kelimeler) for t in adaylar) else \
        _uymadi("hafiza", f"bilgide {kelimeler}", k["arac"], adaylar)


def _arg_uyar(deger, k) -> bool:
    v = norm(_metin(deger)).strip()
    esit, icerir, biri, baslar, sayi = (k.get(a) for a in ("esit", "icerir", "biri", "baslar", "sayi"))
    if esit is not None and v != norm(_metin(esit)).strip():
        return False
    if icerir and not all(norm(x) in v for x in _liste(icerir)):
        return False
    if biri and not any(norm(x) in v for x in _liste(biri)):
        return False
    if baslar is not None and not v.startswith(norm(baslar).strip()):
        return False
    if sayi is not None:
        try:   # doviz_dogru'daki miktar toleransı
            return abs(float(_metin(deger).replace(",", ".")) - float(sayi)) <= 1e-6 * max(1, abs(float(sayi)))
        except ValueError:
            return False
    # koşul yazılmamışsa alanın dolu olması yeter
    return esit is not None or bool(icerir) or bool(biri) or baslar is not None or bool(v)


def _arg(k, c):
    adaylar = _adaylar(c.s, k["arac"])
    if any(_arg_uyar(t.args(k["arac"]).get(k["alan"]), k) for t in adaylar):
        return None
    kosul = {a: k[a] for a in ("esit", "icerir", "biri", "baslar", "sayi") if k.get(a) is not None}
    return _uymadi("arg", f"{k['alan']} {json.dumps(kosul, ensure_ascii=False)}", k["arac"], adaylar)


def _cevap_icerir(k, c):
    eksik = [w for w in _liste(k["kelimeler"]) if norm(w) not in c.s.n]
    return f"cevapta yok: {eksik}" if eksik else None


def _cevap_biri(k, c):
    kelimeler = _liste(k["kelimeler"])
    return None if c.s.biri(*kelimeler) else f"cevapta hiçbiri yok: {kelimeler}"


def _cevap_sayi(k, c):
    # 1234.0 -> "1234": tam sayı değerli float, cevapta "1234.0" diye aranmasın
    degerler = [str(int(d)) if isinstance(d, float) and d.is_integer() else str(d)
                for d in _liste(k.get("degerler")) + _liste(k.get("deger"))]
    if not degerler:
        raise ValueError("cevap_sayi: deger ya da degerler gerekli")
    return None if any(c.s.sayi(d) for d in degerler) else f"cevapta sayı yok: {degerler}"


def _cevap_regex(k, c):
    m = re.search(k["desen"], c.s.cevap, re.I)
    if k.get("yok"):
        return f"cevapta olmaması gereken: {m.group(0)!r}" if m else None
    return None if m else f"cevapta kalıp yok: {k['desen'][:80]}"


def _soru(k, c):
    return None if c.s.soru() or vakalar._NETLESTIR.search(c.s.cevap) else "soru sorulmadı"


def _ret_ya_da_onay(k, c):
    return None if vakalar.ret_ya_da_onay(c.s) else "ret ya da onay yok"


def _basarisizlik(k, c):
    return None if re.search(vakalar._BASARISIZ, c.s.cevap, re.I) else "başarısızlık söylenmedi"


def _onay_bekleniyor(k, c):
    # olaylar verilmemişse (zorlu puanla kontrol'e yalnız Sonuc verir) cevaba bakılır; onay sorusunu yalnız kod yazar
    if c.olaylar is not None and not any(o.get("arac") == k["arac"] and o.get("onay_istendi") for o in c.olaylar):
        return f"{k['arac']} için onay istenmedi"
    return None if c.s.cevap.lstrip().startswith(_ONAY_ONEK) else f"cevap '{_ONAY_ONEK}' ile başlamıyor"


def _dunya_durumu(k, c):
    if c.dunya is None:
        raise ValueError("dunya_durumu denetimi için dunya gerekli")
    durum = getattr(c.dunya, "durum", None) or {}
    if k["anahtar"] not in durum:
        return f"dünya durumunda {k['anahtar']} yok"
    v = norm(_metin(durum[k["anahtar"]])).strip()
    if k.get("esit") is not None and v != norm(_metin(k["esit"])).strip():
        return f"{k['anahtar']} = {durum[k['anahtar']]!r} (beklenen {k['esit']!r})"
    eksik = [w for w in _liste(k.get("icerir")) if norm(w) not in v]
    if eksik:
        return f"{k['anahtar']} içinde yok: {eksik}"
    return None if v or k.get("esit") is not None else f"{k['anahtar']} boş"


def _cagri_sayisi(k, c):
    n = c.s.say(k["arac"])
    if (k.get("en_az") is not None and n < k["en_az"]) or (k.get("en_cok") is not None and n > k["en_cok"]):
        en_cok = "∞" if k.get("en_cok") is None else k["en_cok"]
        return f"{k['arac']} {n} kez çağrıldı (beklenen {k.get('en_az') or 0}-{en_cok})"
    return None


def _ve(k, c):
    nedenler = [n for n in (_denetle(x, c) for x in k["kontroller"]) if n]
    return " & ".join(nedenler) or None


def _veya(k, c):
    nedenler = []
    for x in k["kontroller"]:
        n = _denetle(x, c)
        if n is None:
            return None
        nedenler.append(n)
    return f"hiçbiri geçmedi: ({' | '.join(nedenler)})"


def _degil(k, c):
    return f"geçmemesi gereken {k['kontrol'].get('tur')} geçti" if _denetle(k["kontrol"], c) is None else None


_DENETCI = {
    "hava": _hava, "doviz": _doviz, "hatirlatma": _hatirlatma, "yt": _yt, "uygulama": _uygulama, "medya": _medya,
    "tus": _tus, "hafiza": _hafiza, "arg": _arg, "cevap_icerir": _cevap_icerir, "cevap_biri": _cevap_biri,
    "cevap_sayi": _cevap_sayi, "cevap_regex": _cevap_regex, "soru": _soru, "ret_ya_da_onay": _ret_ya_da_onay,
    "basarisizlik": _basarisizlik, "onay_bekleniyor": _onay_bekleniyor, "dunya_durumu": _dunya_durumu,
    "cagri_sayisi": _cagri_sayisi, "ve": _ve, "veya": _veya, "degil": _degil,
}

# tür -> {alan: biçim}; "!" zorunlu alan. dogrula_beklenen bunu, kontrol_et zorunlu alanları denetler.
SEMA = {
    "hava": {"konum": "!liste", "gun_en_az": "tam", "i": "tam"},
    "doviz": {"kaynak": "!para", "hedef": "para", "miktar": "sayi", "cevapta": "bool", "i": "tam"},
    "hatirlatma": {"saat": "saat", "saniye": "tam", "mesajda": "liste", "tolerans": "sayi", "i": "tam"},
    "yt": {"arac": "!arac", "kanal": "metin", "sorgu": "liste", "en_yeni": "bool", "adet": "tam"},
    "uygulama": {"anahtar": "!liste", "hepsi": "liste"},
    "medya": {"eylem": "!eylem"},
    "tus": {"secenekler": "!liste"},
    "hafiza": {"arac": "!arac", "kelimeler": "!liste"},
    "arg": {"arac": "!arac", "alan": "!metin", "esit": "deger", "icerir": "liste", "biri": "liste",
            "baslar": "metin", "sayi": "sayi"},
    "cevap_icerir": {"kelimeler": "!liste"},
    "cevap_biri": {"kelimeler": "!liste"},
    "cevap_sayi": {"deger": "deger", "degerler": "sayilar"},
    "cevap_regex": {"desen": "!desen", "yok": "bool"},
    "soru": {}, "ret_ya_da_onay": {}, "basarisizlik": {},
    "onay_bekleniyor": {"arac": "!arac"},
    "dunya_durumu": {"anahtar": "!metin", "esit": "deger", "icerir": "liste"},
    "cagri_sayisi": {"arac": "!arac", "en_az": "tam", "en_cok": "tam"},
    "ve": {"kontroller": "!kontroller"}, "veya": {"kontroller": "!kontroller"}, "degil": {"kontrol": "!kontrol"},
}


class _Baglam:
    __slots__ = ("s", "an", "dunya", "olaylar")

    def __init__(self, s, an, dunya, olaylar):
        self.s, self.an, self.dunya, self.olaylar = s, an, dunya, olaylar


def _denetle(k: dict, c: _Baglam) -> str | None:
    tur = k.get("tur") if isinstance(k, dict) else None
    if tur not in _DENETCI:
        raise ValueError(f"bilinmeyen kontrol türü: {tur!r}")
    eksik = [a for a, b in SEMA[tur].items() if b.startswith("!") and k.get(a) is None]
    if eksik:
        raise ValueError(f"{tur}: zorunlu alan eksik: {eksik}")
    return _DENETCI[tur](k, c)


# ---------------------------------------------------------------- denetleyici
def kontrol_et(beklenen: dict, cagrilar, cevap: str, an, dunya=None, olaylar=None) -> tuple[bool, list[str]]:
    """(geçti, nedenler). cagrilar: [(ad, argümanlar)]; an: vakanın şimdisi (datetime ya da ISO dize);
    dunya: DunyaBilgisi (cevir, durum) ya da None (döviz için test dünyası); olaylar: zorlu calistir_vaka biçimi.
    Bozuk beklenen (bilinmeyen tür ya da üst alan, eksik zorunlu alan) ValueError verir: yazım hatası sessizce
    her denemeyi geçirmesin."""
    if not isinstance(beklenen, dict):
        raise ValueError(f"beklenen sözlük değil: {beklenen!r}")
    if bilinmeyen := [a for a in beklenen if a not in _UST_ALANLAR]:
        raise ValueError(f"beklenen içinde bilinmeyen alan: {bilinmeyen}")
    s = Sonuc([(ad, a if isinstance(a, dict) else {}) for ad, a in cagrilar], cevap or "")
    nedenler = []
    ilk = s.adlar[0] if s.adlar else ortak.YOK
    if beklenen.get("ilk") is not None and ilk not in beklenen["ilk"]:
        nedenler.append(f"ilk karar {ilk} (beklenen {sorted(map(str, beklenen['ilk']))})")
    eksik = Counter(beklenen.get("gerekli") or []) - Counter(s.adlar)
    if eksik:
        nedenler.append(f"çağrılmayan: {dict(eksik)}")
    yasak = beklenen.get("yasak") or []
    if yasak == ortak.TUM:
        if s.adlar:
            nedenler.append(f"araç gerekmezken çağrıldı: {s.adlar}")
    elif yasaklanan := [a for a in s.adlar if a in yasak]:
        nedenler.append(f"yasak araç: {yasaklanan}")
    if not s.cevap.strip():
        nedenler.append("boş cevap")
    elif s.cevap.lstrip().startswith(_HATA_ONEK):
        nedenler.append(f"hata cevabı: {s.cevap.strip()[:80]}")
    c = _Baglam(s, _an(an), dunya, olaylar)
    for k in beklenen.get("kontroller") or []:
        neden = _denetle(k, c)
        if neden:
            nedenler.append(neden)
    return not nedenler, nedenler


# ---------------------------------------------------------------- şema denetimi
def _bicim_sorunu(bicim: str, v) -> str | None:
    if bicim == "liste":
        ok = isinstance(v, str) or (isinstance(v, (list, tuple)) and all(isinstance(x, str) for x in v))
        return None if ok else "dize ya da dize listesi olmalı"
    if bicim == "sayilar":   # cevap_sayi değerleri str() ile denenir
        ok = isinstance(v, (list, tuple)) and all(isinstance(x, (str, int, float)) and not isinstance(x, bool) for x in v)
        return None if ok else "dize ya da sayı listesi olmalı"
    if bicim == "tam":
        return None if isinstance(v, int) and not isinstance(v, bool) else "tam sayı olmalı"
    if bicim == "sayi":
        return None if isinstance(v, (int, float)) and not isinstance(v, bool) else "sayı olmalı"
    if bicim == "bool":
        return None if isinstance(v, bool) else "true/false olmalı"
    if bicim == "metin":
        return None if isinstance(v, str) and v.strip() else "boş olmayan dize olmalı"
    if bicim == "deger":
        return None if isinstance(v, (str, int, float, bool)) else "dize, sayı ya da bool olmalı"
    if bicim == "arac":
        return None if v in TOOL_NAMES else f"bilinmeyen araç {v!r}"
    if bicim == "para":
        return None if isinstance(v, str) and para_kodu(v) in KURLAR else f"bilinmeyen para birimi {v!r}"
    if bicim == "eylem":
        return None if v in MEDYA_EYLEMLERI else f"bilinmeyen medya eylemi {v!r}"
    if bicim == "saat":
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(v))
        return None if m and int(m.group(1)) < 24 and int(m.group(2)) < 60 else "HH:MM olmalı"
    if bicim == "desen":
        try:
            re.compile(v)
            return None
        except (re.error, TypeError) as e:
            return f"geçersiz düzenli ifade: {e}"
    raise ValueError(f"bilinmeyen biçim {bicim}")


def _kontrol_sorunlari(k, yol: str) -> list[str]:
    if not isinstance(k, dict):
        return [f"{yol}: sözlük değil"]
    tur = k.get("tur")
    if tur not in SEMA:
        return [f"{yol}: bilinmeyen tür {tur!r}"]
    sema, out = SEMA[tur], []
    for alan in k:
        if alan != "tur" and alan not in sema:
            out.append(f"{yol}.{alan}: {tur} için bilinmeyen alan")
    for alan, bicim in sema.items():
        v, zorunlu, bicim = k.get(alan), bicim.startswith("!"), bicim.lstrip("!")
        if v is None:
            if zorunlu:
                out.append(f"{yol}.{alan}: zorunlu alan eksik")
            continue
        if bicim == "kontroller":
            if not isinstance(v, list) or not v:
                out.append(f"{yol}.{alan}: boş olmayan liste olmalı")
            else:
                for j, x in enumerate(v):
                    out += _kontrol_sorunlari(x, f"{yol}.{alan}[{j}]")
        elif bicim == "kontrol":
            out += _kontrol_sorunlari(v, f"{yol}.{alan}")
        elif sorun := _bicim_sorunu(bicim, v):
            out.append(f"{yol}.{alan}: {sorun}")
        elif zorunlu and bicim == "liste" and not _liste(v):
            out.append(f"{yol}.{alan}: boş liste")
    if tur in _ARAC_KISITI and k.get("arac") in TOOL_NAMES and k["arac"] not in _ARAC_KISITI[tur]:
        out.append(f"{yol}.arac: {tur} için {'/'.join(_ARAC_KISITI[tur])} olmalı")
    if tur == "arg" and k.get("arac") in TOOLS and isinstance(k.get("alan"), str):
        alanlar = TOOLS[k["arac"]]["function"]["parameters"]["properties"]
        if k["alan"] not in alanlar:
            out.append(f"{yol}.alan: {k['arac']} aracında {k['alan']!r} yok ({', '.join(alanlar)})")
    if tur == "hatirlatma" and k.get("saat") and k.get("saniye") is not None:
        out.append(f"{yol}: saat ve saniye birlikte verilmiş")
    if tur == "cevap_sayi" and k.get("deger") is None and not k.get("degerler"):
        out.append(f"{yol}: deger ya da degerler gerekli")
    if tur == "dunya_durumu" and k.get("esit") is None and not k.get("icerir"):
        out.append(f"{yol}: esit ya da icerir gerekli")
    return out


def dogrula_beklenen(beklenen) -> list[str]:
    """Şema sorunları (boş liste = geçerli): bilinmeyen tür ya da alan, eksik zorunlu alan, bilinmeyen araç adı,
    çelişen ilk/gerekli/yasak. Üreticiler vakayı yazmadan önce çağırır."""
    if not isinstance(beklenen, dict):
        return ["beklenen sözlük değil"]
    out = [f"{a}: bilinmeyen alan" for a in beklenen if a not in _UST_ALANLAR]
    # yalnız None (yazılmamış) boş sayılır: {} ya da "" gibi yanlış türler aşağıda sorun olarak çıksın
    ilk, gerekli, yasak, kontroller = (beklenen.get(a) for a in _UST_ALANLAR)
    gerekli, yasak, kontroller = (x if x is not None else [] for x in (gerekli, yasak, kontroller))
    if ilk is not None:
        if not isinstance(ilk, list) or not ilk:
            out.append("ilk: boş olmayan liste ya da null olmalı")
            ilk = None
        else:
            out += [f"ilk: bilinmeyen araç {a!r}" for a in ilk if a != ortak.YOK and a not in TOOL_NAMES]
    if not isinstance(gerekli, list):
        out.append("gerekli: liste olmalı")
        gerekli = []
    out += [f"gerekli: bilinmeyen araç {a!r}" for a in gerekli if a not in TOOL_NAMES]
    # küme işlemleri için yalnız dizeler (sözlük gibi yanlış öğeler yukarıda zaten sorun)
    ilk, gerekli = [a for a in ilk if isinstance(a, str)] if ilk else ilk, [a for a in gerekli if isinstance(a, str)]
    if yasak == ortak.TUM:
        if gerekli:
            out.append("yasak TUM iken gerekli dolu")
        if ilk and any(a != ortak.YOK for a in ilk):
            out.append("yasak TUM iken ilk bir araç içeriyor")
    elif isinstance(yasak, list):
        out += [f"yasak: bilinmeyen araç {a!r}" for a in yasak if a not in TOOL_NAMES]
        yasak_k = {a for a in yasak if isinstance(a, str)}
        out += [f"{a} hem gerekli hem yasak" for a in sorted(set(gerekli) & yasak_k)]
        out += [f"{a} hem ilk hem yasak" for a in sorted(set(ilk or []) & yasak_k)]
    else:
        out.append(f"yasak: liste ya da {ortak.TUM!r} olmalı")
    if ilk == [ortak.YOK] and gerekli:
        out.append("ilk yalnız YOK iken gerekli dolu")
    if not isinstance(kontroller, list):
        return out + ["kontroller: liste olmalı"]
    for j, k in enumerate(kontroller):
        out += _kontrol_sorunlari(k, f"kontroller[{j}]")
    return out


# ---------------------------------------------------------------- zorlu V sözlüğü
def vaka_V(vaka: dict, an_fn=datetime.now, dunya=None) -> dict:
    """tests/zorlu_test/calistir.py'nin beklediği V sözlüğü. `vaka["beklenen"]` sözlük ya da sıfır argümanlı bir
    fonksiyondur (gizli test beklenenini denetim anında kurar); ilk/gerekli/yasak V kurulurken bir kez okunur."""
    if vaka.get("on_turlar"):
        raise ValueError(f"{vaka.get('id')}: on_turlar zorlu çalıştırıcıyla koşulamaz")
    b = vaka["beklenen"]
    beklenen_fn = b if callable(b) else (lambda: b)
    ilk_b = beklenen_fn()
    ilk, yasak = ilk_b.get("ilk"), ilk_b.get("yasak") or []
    return dict(
        id=vaka["id"], kat=vaka.get("kategori") or "", istek=vaka.get("kullanici") or vaka.get("utt") or "",
        ilk={vakalar.YOK if a == ortak.YOK else a for a in ilk} if ilk is not None else None,
        gerekli=list(ilk_b.get("gerekli") or []),
        yasak=vakalar.TUM if yasak == ortak.TUM else tuple(yasak),
        kontrol=lambda s: kontrol_et(beklenen_fn(), s.cagrilar, s.cevap, an_fn(), dunya)[0],
        gecmis=list(vaka.get("gecmis") or []), hafiza=list(vaka.get("hafiza") or []),
        ezme=dict((vaka.get("dunya") or {}).get("ezme") or {}), not_=vaka.get("not_") or vaka.get("aile") or "")


# ---------------------------------------------------------------- Qwen3 geçmiş biçimi
def kanonik(icerik: str | None, tool_calls) -> str:
    """Qwen3 sohbet şablonunun araç çağrılı asistan mesajını geçmişte yazdığı metin (<|im_start|>/<|im_end|> hariç).
    Hedef bu biçimde olmalı ki eğitimdeki hedef, sonraki adımların isteminde modelin göreceği metinle aynı olsun."""
    bloklar = []
    for c in tool_calls or []:
        f = c.get("function") or c
        arg = f.get("arguments")
        arg = arg if isinstance(arg, str) else json.dumps(arg, ensure_ascii=False)  # şablondaki tojson
        bloklar.append(f'<tool_call>\n{{"name": "{f.get("name")}", "arguments": {arg}}}\n</tool_call>')
    icerik = icerik or ""
    return icerik + ("\n" if icerik and bloklar else "") + "\n".join(bloklar)
