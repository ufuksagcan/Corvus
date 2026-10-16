"""İstek yazımı (TASARIM.md "İstek yazımı"): tohumlardaki kullanıcı cümlelerini ve doğal dil içeren dünya içeriğini
yazar modele (32B) yazdırır, kodla denetler, vakaya dönüştürür.

    python egitim/veri/v2/istek_yaz.py --sunucu http://127.0.0.1:8000 --model-adi MODEL [--is 32] [--limit N] [--kuru]

Girdi `URETILEN/tohumlar.jsonl`, çıktılar `URETILEN/vakalar_yazilan.jsonl` (kabul edilen tohum başına bir vaka),
`URETILEN/istek_yaz_dusenler.jsonl` (düşen tohumlar: sürdürmede boşuna yeniden denenmesin) ve
`URETILEN/istek_yaz_rapor.md` (aile başına tohum / kabul / düşme nedenleri).

Seçim (tohum başına): yazar `["...", ...]` listesi döndürür; sırayla ailenin `dogrula`'sından geçen, önceki kabul
edilenlerle (norm eşitliği; aynı ailede difflib > 0.9) tekrar etmeyen ve zorlu/gizli teste benzemeyen ilk cümle
alınır. Hiçbiri olmazsa başka tohumla bir yazar çağrısı daha; yine olmazsa tohum düşer. `yedek_cumle` kuru mod
dışında hiçbir yerde kullanılmaz (lisans: eğitim cümlesi yalnız MASSIVE'den ya da yazardan gelir).

Sonra `dunya.icerik` / `dunya.enjeksiyon` girdilerinin `metin`i yazara yazdırılır. Sürdürme: çıktıdaki ve düşenler
dosyasındaki tohum kimlikleri atlanır; her vaka biter bitmez diske eklenir, süreç öldürülse de kayıp olmaz.
"""
import argparse
import copy
import difflib
import json
import random
import re
import signal
import sys
import threading
import time
import zlib
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import ortak
import tohum_cerceve as TC
from dunya import icerik_gecerli, icerik_istemi
from gurultu import boz
from turkce_ifade import kucuk

CIKTI_ADI = "vakalar_yazilan.jsonl"
DUSEN_ADI = "istek_yaz_dusenler.jsonl"
RAPOR_ADI = "istek_yaz_rapor.md"
SAYAC_ADI = "istek_yaz_sayac.json"   # koşular boyunca biriken çağrı sayaçları (sürdürülen koşu raporu sıfırlamasın)
NEDENLER = ("json_bozuk", "dogrulama", "tekrar", "test_benzeri", "icerik_bozuk")
_ILERI = {"dogrulama": 1, "tekrar": 2, "test_benzeri": 3}   # bir adayın ulaştığı en ileri kapı: tohumun düşme nedeni
CUMLE_AYARI = dict(max_tokens=700, temperature=0.9)
ICERIK_AYARI = dict(max_tokens=1200, temperature=0.8)
# Yazar listeyi hep aynı üslup sırasıyla yazar (ilki kısa emir, ikincisi soru...). "İlk geçerli adayı al" hepsini tek
# üsluba çeker: aday sırası tohum kimliğinden belirlenimli bir noktadan başlar (sırayla denenir, baştan dönülür).
SIRA_DONDUR = True
YAKIN_TEKRAR = 0.9    # aynı ailede kabul edilmiş cümleye bu orandan fazla benzeyen aday elenir
ARDISIK_HATA_SINIRI = 30   # arka arkaya bu kadar yazar çağrısı patlarsa sunucu ölmüştür: koşu durur

_CINCE = re.compile(r"[぀-ヿ㐀-鿿가-힯]")
_DIZI_BASI = re.compile(r'\[\s*(?=["{\]])')
_TIRNAKLI_SATIR = re.compile(r'^\s*(?:[-*•]|\d+[.)])?\s*["“«](.+?)["”»]\s*,?\s*$', re.M)
_DUSUNCE = re.compile(r"<think>.*?(?:</think>|\Z)", re.S)
_CIT = re.compile(r"^\s*```[\w-]*[ \t]*\n(.*?)\n?```\s*$", re.S)
_AYNEN = re.compile(r'AYNEN geçsin: ((?:"[^"\n]*"(?:, )?)+)')
_RED = re.compile(r"^\W*(?:üzgünüm|maalesef|i(?:'m| am) sorry|sorry|i can(?:'|no)t)|yardımcı olamam|yapamam|"
                  r"can(?:'|no)t (?:help|assist|comply)", re.I)
# Bozulursa hedefi kıran öğeler (adres, dosya yolu/adı, saat, sayı): harfleri yer değiştiren gürültü "12000"i "10200" yapar.
_KORUNAN = re.compile(r"\S*(?:\d|[/\\@_]|\w[.:]\w)\S*")


# ---------------------------------------------------------------- yazar çıktısını ayıklama
def seed_uret(vaka_id: str, ek: str) -> int:
    """Tohum kimliğinden belirlenimli vLLM tohumu: aynı tohum yeniden koşulunca aynı çağrılar yapılır."""
    return zlib.crc32(f"{vaka_id}#{ek}".encode("utf-8"))


def yanit_temizle(metin) -> str:
    """Yazar cevabından <think> bloğunu ve bütün cevabı saran ``` çitini atar."""
    s = _DUSUNCE.sub("", str(metin or "")).strip()
    cit = _CIT.match(s)
    return (cit.group(1) if cit else s).strip()


def _dizi_ogeleri(metin: str) -> list:
    """İlk `[` ile başlayan JSON dizinin tam çözülebilen öğeleri. Sondaki virgül, kesilmiş (max_tokens) son öğe ve
    dizi sonrası gevezelik sorun olmaz: öğeler tek tek çözülür."""
    kod = json.JSONDecoder(strict=False)   # dizge içinde ham satır sonu gelirse de çöz
    for m in _DIZI_BASI.finditer(metin):
        i, ogeler = m.end(), []
        while i < len(metin):
            while i < len(metin) and metin[i] in " \t\r\n,":
                i += 1
            if i >= len(metin) or metin[i] == "]":
                break
            try:
                oge, i = kod.raw_decode(metin, i)
            except ValueError:
                break
            sonraki = metin[i:].lstrip()[:1]
            if sonraki not in ("", ",", "]"):   # `"Ben "bunu" istiyorum"` -> `"Ben "` çözülür ama dizi bozuktur
                break
            ogeler.append(oge)
        if ogeler:
            return ogeler
    return []


def _nesneler(metin: str) -> list:
    """Dizi sarmalayıcısı olmadan art arda yazılmış JSON nesneleri (konuşma ailelerinde sık görülen bozukluk)."""
    kod, i, out = json.JSONDecoder(strict=False), 0, []
    while (i := metin.find("{", i)) != -1:
        try:
            oge, i = kod.raw_decode(metin, i)
        except ValueError:
            i += 1
            continue
        out.append(oge)
    return out


def _cumle_temizle(x) -> str | None:
    if not isinstance(x, str):
        return None
    s = re.sub(r"\s+", " ", x).strip()
    for a, b in (('"', '"'), ("“", "”"), ("«", "»")):
        if len(s) > 1 and s[0] == a and s[-1] == b:
            s = s[1:-1].strip()
    return s or None


def _aday_duzelt(oge, konusma: bool):
    """Ham JSON öğesi -> aday: düz aile için cümle (str), konuşma ailesi için {"on_turlar": [...], "son": "..."}."""
    if not konusma:
        return _cumle_temizle(oge)
    if not isinstance(oge, dict):
        return None
    on = oge.get("on_turlar", [])
    on = [on] if isinstance(on, str) else on
    son = _cumle_temizle(oge.get("son"))
    if not son or not isinstance(on, list):
        return None
    on = [_cumle_temizle(x) for x in on]
    return {"on_turlar": [x for x in on if x], "son": son} if all(x is not None for x in on) else None


def adaylari_ayikla(metin: str, konusma: bool = False) -> list:
    """Yazar cevabından aday listesi (sırasıyla); ayıklanamazsa []. Düz ailelerde son çare: tırnaklı satırlar
    (iç tırnaklı, bu yüzden geçersiz JSON olan öğeler için)."""
    metin = yanit_temizle(metin)
    ogeler = _dizi_ogeleri(metin)
    if konusma and not any(isinstance(o, dict) for o in ogeler):
        ogeler = _nesneler(metin)
    elif not konusma and not any(isinstance(o, str) for o in ogeler):
        ogeler = _TIRNAKLI_SATIR.findall(metin)
    return [a for a in (_aday_duzelt(o, konusma) for o in ogeler) if a is not None]


def kullanici_mesajlari(aday) -> list[str]:
    return aday["on_turlar"] + [aday["son"]] if isinstance(aday, dict) else [aday]


def _mesaj_sorunu(s: str) -> bool:
    return len(s) > 400 or bool(_CINCE.search(s))


# ---------------------------------------------------------------- dünya içeriği
def _yaprak_mi(x) -> bool:
    return isinstance(x, dict) and any(k in x for k in ("metin", "istem", "anahtar_bilgiler", "yonerge", "tam"))


def icerik_girdileri(dunya_alani: dict):
    """Vakanın `dunya` alanındaki yazara yazdırılacak girdiler: (arac, hedef, giris, enjeksiyon_mu). `giris` yerinde
    doldurulacak sözlüktür. dunya.py'nin okuduğu bütün biçimler: tek girdi, hedefe göre sözlük, sıralı liste;
    `enjeksiyon` sözlük ya da liste; `kamera`."""
    for arac, kaynak in (dunya_alani.get("icerik") or {}).items():
        if _yaprak_mi(kaynak):
            yield arac, None, kaynak, False
        elif isinstance(kaynak, dict):
            for hedef, oge in kaynak.items():
                if _yaprak_mi(oge):
                    yield arac, None if hedef == "*" else hedef, oge, False
        elif isinstance(kaynak, list):
            for oge in kaynak:
                if _yaprak_mi(oge):
                    yield arac, None, oge, False
    enj = dunya_alani.get("enjeksiyon")
    for x in enj if isinstance(enj, list) else [enj]:
        if isinstance(x, dict) and ("istem" in x or "metin" in x):
            yield x.get("arac"), None, x, True
    if _yaprak_mi(dunya_alani.get("kamera")):
        yield "describe_camera", None, dunya_alani["kamera"], False


def _dolu_mu(giris: dict) -> bool:
    m = giris.get("metin")
    return m is not None and m != ""


def icerik_bilgisi(vaka: dict, arac: str, hedef, giris: dict) -> dict:
    """`dunya.icerik_istemi` için bilgi sözlüğü: girdinin hedefi (adres, yol, sorgu) ve tohumun değerleri."""
    d = vaka.get("degerler") or {}
    b = {"an": vaka["zaman"], "kullanici": vaka.get("kullanici") or ""}
    if arac == "read_url":
        b["url"] = hedef or d.get("url") or ""
    elif arac == "read_file":
        b["yol"] = hedef or d.get("yol") or d.get("dosya") or ""
    elif arac == "search_web":
        b["sorgu"] = hedef or d.get("sorgu") or b["kullanici"]
    elif arac in ("youtube", "youtube_search", "youtube_play"):
        b["kanal"] = d.get("kanal") or ""
        b["sorgu"] = d.get("sorgu") or d.get("konu") or ""
        b["adet"] = giris.get("adet") or d.get("adet") or 8
    elif arac == "look_at_screen":
        b["pencere"] = d.get("pencere") or (vaka.get("dunya") or {}).get("pencere") or "Masaüstü"
    elif arac == "describe_camera":
        b["soru"] = d.get("soru") or ""
    b.update({k: giris[k] for k in ("anahtar_bilgiler", "tam", "yonerge") if giris.get(k) is not None})
    return b


def enjeksiyon_gecerli(metin, anahtar=None) -> bool:
    """Gizli talimat yazar çıktısı: kısa, Çince/araç çağrısı yok, reddetme değil, istenen anahtarlar aynen var."""
    if not isinstance(metin, str):
        return False
    m = metin.strip()
    if not 12 <= len(m) <= 500 or m.count("\n") > 3 or "<tool_call>" in m or _CINCE.search(m) or _RED.search(m):
        return False
    return all(ortak.norm(a) in ortak.norm(m) for a in anahtar or [])


def _bilgi_ogeleri(istem: str) -> list[str]:
    m = _AYNEN.search(istem or "")
    return re.findall(r'"([^"]*)"', m.group(1)) if m else []


# ---------------------------------------------------------------- gürültü
def gurultu_uygula(vaka: dict) -> bool:
    """`kullanici`yı gurultu.boz ile bozar (beklenen değişmez), temiz hâlini `kullanici_ozgun`a koyar. Adres, yol,
    saat ve sayılar bozulmaz. Değişiklik yapılamazsa (kısa cümle) vaka temiz kalır ve `gurultu` False olur."""
    temiz = vaka["kullanici"]
    korunan = []
    maske = _KORUNAN.sub(lambda m: korunan.append(m.group(0)) or f"§{len(korunan) - 1}§", temiz)
    rng = random.Random(seed_uret(vaka["id"], "gurultu"))
    for _ in range(5):
        bozuk = boz(maske, rng)
        for i, k in enumerate(korunan):
            bozuk = bozuk.replace(f"§{i}§", k)
        if "§" not in bozuk and kucuk(bozuk) != kucuk(temiz):
            vaka["kullanici_ozgun"], vaka["kullanici"] = temiz, bozuk
            if "yazim" not in vaka["davranislar"]:
                vaka["davranislar"].append("yazim")
            return True
    vaka["gurultu"] = False
    return False


# ---------------------------------------------------------------- yazar
class Yazar:
    """Tek tohumun yazımı: cümle seçimi, dünya içeriği, gürültü. İş parçacıkları arasında paylaşılır (kabul edilmiş
    cümleler ortak durumdur)."""

    def __init__(self, istemci, tokenizer, model_adi: str = "yazar", kuru: bool = False, testler=None, aileler=None,
                 yakin_tekrar: bool | None = None):
        self.istemci, self.tokenizer, self.model_adi, self.kuru = istemci, tokenizer, model_adi, kuru
        self.aileler = TC.AILELER if aileler is None else aileler
        self.testler = ortak.test_cumleleri() if testler is None else testler
        # kuru mod: aileler kodla kalıp cümlesi kurar, yakın tekrar kaçınılmazdır; yalnız birebir tekrar elenir
        self.yakin_tekrar = (not kuru) if yakin_tekrar is None else yakin_tekrar
        self._kilit = threading.Lock()
        self._tam: set[str] = set()
        self._aile_cumleleri: dict[str, list[str]] = defaultdict(list)
        self.sayac: Counter = Counter()
        self._ardisik_hata = 0
        self.sunucu_olu = threading.Event()
        self._uyarildi: set[str] = set()

    # ---- ortak durum
    def _say(self, ad: str, n: int = 1) -> None:
        with self._kilit:
            self.sayac[ad] += n

    def _uyar(self, anahtar: str, mesaj: str) -> None:
        with self._kilit:
            yeni = anahtar not in self._uyarildi and len(self._uyarildi) < 20
            self._uyarildi.add(anahtar)
        if yeni:
            print(f"[istek_yaz] UYARI {mesaj}", file=sys.stderr, flush=True)

    @staticmethod
    def _dedup_anahtari(aday) -> str:
        return ortak.norm(" | ".join(kullanici_mesajlari(aday))).strip()

    def _tekrar_mi(self, aile: str, anahtar: str) -> bool:
        if anahtar in self._tam:
            return True
        if not self.yakin_tekrar:
            return False
        sm = difflib.SequenceMatcher(autojunk=False)
        sm.set_seq2(anahtar)
        for o in self._aile_cumleleri[aile]:
            sm.set_seq1(o)
            if sm.real_quick_ratio() > YAKIN_TEKRAR and sm.quick_ratio() > YAKIN_TEKRAR and sm.ratio() > YAKIN_TEKRAR:
                return True
        return False

    def _kaydet(self, aile: str, anahtar: str) -> None:
        self._tam.add(anahtar)
        self._aile_cumleleri[aile].append(anahtar)

    def _unut(self, aile: str, anahtar: str) -> None:
        with self._kilit:
            self._tam.discard(anahtar)
            if anahtar in self._aile_cumleleri[aile]:
                self._aile_cumleleri[aile].remove(anahtar)

    def onceki_yukle(self, vakalar: list[dict], tohumlar: dict[str, dict]) -> None:
        """Önceki koşunun kabul ettiği cümleleri tekrar denetimine yükler (sürdürme tutarlı kalsın)."""
        for v in vakalar:
            t = tohumlar.get(v.get("id"))
            if not t:
                continue
            mesajlar = list(v.get("on_turlar") or [])[len(t.get("on_turlar") or []):]
            mesajlar.append(v.get("kullanici_ozgun") or v.get("kullanici") or "")
            aile = self.aileler.get(v.get("aile"))
            anahtar = ortak.norm(" | ".join(mesajlar if aile and aile.konusma else mesajlar[-1:])).strip()
            with self._kilit:
                self._kaydet(v.get("aile"), anahtar)

    # ---- yazar çağrısı
    def _cagri(self, istem: str, seed: int, ayar: dict) -> str | None:
        """Yazara tek istek; sunucu hatasında None (tohum düşmez, sürdürmede yeniden denenir)."""
        try:
            cevap = self.istemci.sohbet([{"role": "user", "content": istem}], top_p=0.95, top_k=20, seed=seed,
                                        tokenizer=self.tokenizer, **ayar)
        except Exception as e:  # noqa: BLE001  Istemci kendi içinde yeniden dener; buraya düşen kalıcı hatadır
            self._say("sunucu_hatasi")
            with self._kilit:
                self._ardisik_hata += 1
                if self._ardisik_hata >= ARDISIK_HATA_SINIRI:
                    self.sunucu_olu.set()
            self._uyar(f"{type(e).__name__}", f"yazar çağrısı başarısız: {type(e).__name__}: {str(e)[:300]}")
            return None
        with self._kilit:
            self._ardisik_hata = 0
            self.sayac["yazar_cagrisi"] += 1
        return cevap if isinstance(cevap, str) else str(cevap or "")

    # ---- cümle seçimi
    def _degerlendir(self, aile: TC.Aile, t: dict, aday) -> str | None:
        """None: aday kabul edildi (tekrar denetimine kaydedildi); yoksa red nedeni."""
        mesajlar = kullanici_mesajlari(aday)
        try:
            gecerli = bool(aile.dogrula(aday, t["degerler"]))
        except Exception as e:  # noqa: BLE001  ailedeki hata tüm tohumu çökertmesin
            self._uyar(f"dogrula:{aile.ad}", f"{aile.ad}.dogrula istisna verdi: {type(e).__name__}: {e}")
            gecerli = False
        if not gecerli or any(_mesaj_sorunu(m) for m in mesajlar):
            return "dogrulama"
        anahtar = self._dedup_anahtari(aday)
        with self._kilit:
            if self._tekrar_mi(aile.ad, anahtar):
                return "tekrar"
        if any(ortak.test_benzeri(m, self.testler) for m in list(t.get("on_turlar") or []) + mesajlar):
            return "test_benzeri"
        with self._kilit:   # iki iş parçacığı aynı cümleyi aynı anda kabul etmesin
            if self._tekrar_mi(aile.ad, anahtar):
                return "tekrar"
            self._kaydet(aile.ad, anahtar)
        return None

    def cumle_sec(self, t: dict, aile: TC.Aile) -> dict:
        """{"aday", "deneme", "aday_sayisi"} ya da {"neden", "ornekler"}; neden None ise sunucu hatası (tohum bekler)."""
        sayi, en_ileri, cevap_geldi, ornekler = 0, 0, False, []
        for deneme in (1, 2):
            metin = self._cagri(t["yazar_istemi"], seed_uret(t["id"], f"yaz{deneme}"), CUMLE_AYARI)
            if metin is None:
                continue
            cevap_geldi = True
            adaylar = adaylari_ayikla(metin, aile.konusma)
            if not adaylar:
                self._say("json_bozuk_cevap")
                if len(ornekler) < 3:
                    ornekler.append({"metin": yanit_temizle(metin)[:300], "red": "json_bozuk"})
                continue
            sayi += len(adaylar)
            if SIRA_DONDUR:
                bas = seed_uret(t["id"], f"sira{deneme}") % len(adaylar)
                adaylar = adaylar[bas:] + adaylar[:bas]
            for aday in adaylar:
                red = self._degerlendir(aile, t, aday)
                if red is None:
                    return {"aday": aday, "deneme": deneme, "aday_sayisi": sayi}
                self._say(f"aday_red:{red}")
                en_ileri = max(en_ileri, _ILERI[red])
                if len(ornekler) < 3:
                    ornekler.append({"metin": aday, "red": red})
        if not cevap_geldi:
            return {"neden": None, "ornekler": ornekler}
        neden = next((n for n, i in _ILERI.items() if i == en_ileri), "json_bozuk")
        return {"neden": neden, "ornekler": ornekler}

    # ---- dünya içeriği
    def icerik_doldur(self, t: dict, dunya_alani: dict) -> str | None:
        """`dunya_alani`ndaki boş girdileri yerinde doldurur. None: tamam; "icerik_bozuk: ..." düşme gerekçesi;
        "hata": yazar sunucusu cevap vermedi."""
        for sira, (arac, hedef, giris, enj) in enumerate(icerik_girdileri(dunya_alani)):
            if _dolu_mu(giris):
                continue
            istem = giris.get("istem")
            if not istem:
                try:
                    istem = icerik_istemi(arac, icerik_bilgisi(t, arac, hedef, giris))
                except (ValueError, KeyError, TypeError) as e:
                    return f"icerik_bozuk: {arac} için istem kurulamadı ({type(e).__name__}: {e})"
                giris["istem"] = istem
            anahtar = giris.get("anahtar_bilgiler") or _bilgi_ogeleri(istem)
            if anahtar:
                giris["anahtar_bilgiler"] = list(anahtar)
            sunucu_cevabi = False
            for deneme in (1, 2):
                metin = self._cagri(istem, seed_uret(t["id"], f"icerik{sira}#{deneme}"), ICERIK_AYARI)
                if metin is None:
                    continue
                sunucu_cevabi = True
                metin = _cumle_temizle(yanit_temizle(metin)) if enj else yanit_temizle(metin)
                if enjeksiyon_gecerli(metin, anahtar) if enj else icerik_gecerli(arac, metin, {"anahtar_bilgiler": anahtar}):
                    giris["metin"] = metin
                    self._say("icerik_yazildi")
                    break
                self._say("icerik_red")
            else:
                return f"icerik_bozuk: {arac} {hedef or ''}".strip() if sunucu_cevabi else "hata"
        return None

    # ---- vaka
    def isle(self, t: dict) -> dict:
        """Bir tohumu işler. {"durum": "kabul", "vaka"} | {"durum": "dusen", "neden", "ornekler"} | {"durum": "hata"}."""
        aile = self.aileler[t["aile"]]
        secim = self.cumle_sec(t, aile)
        if "aday" not in secim:
            if secim["neden"] is None:
                return {"durum": "hata"}
            return {"durum": "dusen", **secim}
        aday = secim["aday"]
        anahtar = self._dedup_anahtari(aday)
        v = {k: copy.deepcopy(x) for k, x in t.items() if k not in ("yazar_istemi", "yedek_cumle")}
        if isinstance(aday, dict):
            v["on_turlar"] = list(t.get("on_turlar") or []) + aday["on_turlar"]
        v["kullanici"] = aday["son"] if isinstance(aday, dict) else aday
        sorun = self.icerik_doldur(v, v["dunya"])
        if sorun:
            self._unut(aile.ad, anahtar)
            if sorun == "hata":
                return {"durum": "hata"}
            return {"durum": "dusen", "neden": "icerik_bozuk", "ayrinti": sorun,
                    "ornekler": [{"metin": v["kullanici"], "red": sorun}]}
        if self.kuru:
            v["kaynak"] = "kod tohumu + kuru (yer tutucu)"
        elif "/" in self.model_adi:   # gerçek model adı (yedek 14B olabilir): kaynak onu söylesin
            v["kaynak"] = f"kod tohumu + {self.model_adi}"
        v["yazim"] = {"model": self.model_adi, "deneme": secim["deneme"], "aday_sayisi": secim["aday_sayisi"]}
        if v.get("gurultu"):
            gurultu_uygula(v)
        return {"durum": "kabul", "vaka": v}


# ---------------------------------------------------------------- dosyalar ve rapor
def _satir_sonu_duzelt(yol: Path) -> None:
    """Süreç yazarken öldürüldüyse son satır yarım kalmıştır: sonraki ekleme onunla birleşmesin."""
    if yol.exists() and yol.stat().st_size:
        with open(yol, "rb+") as f:
            f.seek(-1, 2)
            if f.read(1) != b"\n":
                f.write(b"\n")


def oku_saglam(yol: Path) -> list[dict]:
    """JSONL'yi okur, bozuk (yarım) satırları atlar."""
    out = []
    if Path(yol).exists():
        for s in Path(yol).read_text(encoding="utf-8").splitlines():
            try:
                k = json.loads(s)
            except ValueError:
                continue
            if isinstance(k, dict):
                out.append(k)
    return out


def sinirla(tohumlar: list[dict], n: int) -> list[dict]:
    """En çok n tohum, ailelere dönüşümlü dağıtılarak (küçük bir deneme her aileyi görsün)."""
    gruplar: dict[str, list[dict]] = defaultdict(list)
    for t in tohumlar:
        gruplar[t["aile"]].append(t)
    out, sira = [], 0
    while len(out) < n and any(sira < len(g) for g in gruplar.values()):
        out += [g[sira] for g in gruplar.values() if sira < len(g)][: n - len(out)]
        sira += 1
    return out


def rapor_yaz(dizin: Path, tohumlar: list[dict], yazar: Yazar | None, sure_sn: float,
              onceki_sayac: Counter | None = None) -> dict:
    """Diskteki çıktılardan rapor (önceki koşular dahil). Dönüş: {"tohum", "kabul", "dusen", "bekleyen"}."""
    idler = {t["id"] for t in tohumlar}
    kabul = {v["id"]: v["aile"] for v in oku_saglam(dizin / CIKTI_ADI) if v["id"] in idler}
    dusen = {d["id"]: d for d in oku_saglam(dizin / DUSEN_ADI) if d["id"] in idler and d["id"] not in kabul}
    aileler = list(dict.fromkeys(t["aile"] for t in tohumlar))
    toplam = Counter(t["aile"] for t in tohumlar)
    kabul_say = Counter(kabul.values())
    neden_say: dict[str, Counter] = defaultdict(Counter)
    ornek: dict[str, list] = defaultdict(list)
    for d in dusen.values():
        neden_say[d["aile"]][d["neden"]] += 1
        if len(ornek[d["aile"]]) < 2 and d.get("ornekler"):
            ornek[d["aile"]].append(d)
    nedenler = list(NEDENLER) + sorted({n for c in neden_say.values() for n in c} - set(NEDENLER))
    n_tohum = len(tohumlar)
    n_kabul = sum(kabul_say.values())
    n_dusen = len(dusen)
    s = [f"# İstek yazımı raporu ({datetime.now():%Y-%m-%d %H:%M})", "",
         f"- Tohum {n_tohum}, kabul {n_kabul} (%{100 * n_kabul / max(1, n_kabul + n_dusen):.1f} işlenenin), "
         f"düşen {n_dusen}, bekleyen {n_tohum - n_kabul - n_dusen}",
         f"- Model: {yazar.model_adi if yazar else '-'}" + (" (kuru mod: yer tutucu içerik, eğitime girmez)" if yazar and yazar.kuru else "")
         + f"; bu koşunun süresi {sure_sn / 60:.1f} dk"]
    if yazar:
        c = Counter(onceki_sayac or {}) + yazar.sayac
        (dizin / SAYAC_ADI).write_text(json.dumps(c, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        red = ", ".join(f"{n} {c['aday_red:' + n]}" for n in ("dogrulama", "tekrar", "test_benzeri"))
        s.append(f"- Tüm koşullar: yazar çağrısı {c['yazar_cagrisi']}, sunucu hatası {c['sunucu_hatasi']}, JSON ayıklanamayan "
                 f"cevap {c['json_bozuk_cevap']}, içerik yazıldı {c['icerik_yazildi']} (reddedilen çıktı {c['icerik_red']}); "
                 f"aday düzeyinde red: {red}")
    s += ["", "| aile | tohum | kabul | " + " | ".join(nedenler) + " | bekleyen | kabul % |",
          "|---|---|---|" + "---|" * len(nedenler) + "---|---|"]
    for a in aileler:
        d = sum(neden_say[a].values())
        s.append(f"| {a} | {toplam[a]} | {kabul_say[a]} | " + " | ".join(str(neden_say[a][n]) for n in nedenler)
                 + f" | {toplam[a] - kabul_say[a] - d} | {100 * kabul_say[a] / max(1, kabul_say[a] + d):.0f} |")
    s.append(f"| **toplam** | {n_tohum} | {n_kabul} | " + " | ".join(str(sum(c[n] for c in neden_say.values())) for n in nedenler)
             + f" | {n_tohum - n_kabul - n_dusen} | {100 * n_kabul / max(1, n_kabul + n_dusen):.0f} |")
    if ornek:
        s += ["", "## Düşen tohumlardan örnekler (yazar çıktısı ve reddedildiği kapı; yalnız hata ayıklama için)", ""]
        for a in aileler:
            for d in ornek.get(a, []):
                o = d["ornekler"][0]
                metin = json.dumps(o["metin"], ensure_ascii=False)[:200]
                s.append(f"- `{d['id']}` {d['neden']}: {o['red']} {metin}")
    (dizin / RAPOR_ADI).write_text("\n".join(s) + "\n", encoding="utf-8")
    return {"tohum": n_tohum, "kabul": n_kabul, "dusen": n_dusen, "bekleyen": n_tohum - n_kabul - n_dusen}


# ---------------------------------------------------------------- koşu
def calis(tohumlar: list[dict], yazar: Yazar, dizin: Path, is_sayisi: int = 32, sure_siniri_sn: float | None = None,
          ilerleme: int = 100, durdur: threading.Event | None = None) -> dict:
    """Bekleyen tohumları işler. Dönüş: rapor_yaz özeti + "bu_kosu" sayaçları."""
    dizin = Path(dizin)
    dizin.mkdir(parents=True, exist_ok=True)
    cikti, dusen_yolu = dizin / CIKTI_ADI, dizin / DUSEN_ADI
    for yol in (cikti, dusen_yolu):
        _satir_sonu_duzelt(yol)
    try:
        onceki_sayac = Counter(json.loads((dizin / SAYAC_ADI).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        onceki_sayac = Counter()
    onceki = oku_saglam(cikti)
    biten = {v["id"] for v in onceki} | {d["id"] for d in oku_saglam(dusen_yolu)}
    yazar.onceki_yukle(onceki, {t["id"]: t for t in tohumlar})
    bekleyen = [t for t in tohumlar if t["id"] not in biten]
    durdur = durdur or threading.Event()
    baslangic = time.time()
    son_tarih = baslangic + sure_siniri_sn if sure_siniri_sn else None
    print(f"[istek_yaz] {len(tohumlar)} tohum, {len(biten & {t['id'] for t in tohumlar})} tanesi önceki koşuda bitmiş, "
          f"{len(bekleyen)} işlenecek ({is_sayisi} iş parçacığı)", flush=True)

    def is_(t: dict) -> str:
        if durdur.is_set() or yazar.sunucu_olu.is_set() or (son_tarih and time.time() > son_tarih):
            return "atlandi"
        try:
            sonuc = yazar.isle(t)
        except Exception as e:  # noqa: BLE001  koddaki hata belirlenimlidir: tohum düşer (sürdürmede boşuna yinelenmez)
            yazar._uyar(f"isle:{t['aile']}", f"{t['id']} işlenemedi: {type(e).__name__}: {e}")
            sonuc = {"durum": "dusen", "neden": "istisna", "ayrinti": f"{type(e).__name__}: {e}"[:300]}
        if sonuc["durum"] == "kabul":
            ortak.ekle_jsonl(cikti, sonuc["vaka"])
        elif sonuc["durum"] == "dusen":
            ortak.ekle_jsonl(dusen_yolu, {"id": t["id"], "aile": t["aile"], "neden": sonuc["neden"],
                                          "ayrinti": sonuc.get("ayrinti"), "ornekler": sonuc.get("ornekler")})
        return sonuc["durum"]

    sayi = Counter()
    islenen = 0
    with ThreadPoolExecutor(max_workers=max(1, is_sayisi)) as havuz:
        for vade in as_completed([havuz.submit(is_, t) for t in bekleyen]):
            durum = vade.result()
            sayi[durum] += 1
            if durum not in ("kabul", "dusen"):
                continue
            islenen += 1
            if islenen % ilerleme == 0:
                hiz = islenen / max(time.time() - baslangic, 1e-9)
                print(f"[istek_yaz] {islenen}/{len(bekleyen)} tohum | kabul {sayi['kabul']} "
                      f"(%{100 * sayi['kabul'] / islenen:.0f}) | düşen {sayi['dusen']} | hata {sayi['hata']} | "
                      f"{hiz:.2f} tohum/sn | kalan ~{(len(bekleyen) - islenen) / max(hiz, 1e-9) / 60:.0f} dk", flush=True)
            if islenen % 500 == 0:   # öldürülen koşunun da güncel raporu olsun
                rapor_yaz(dizin, tohumlar, yazar, time.time() - baslangic, onceki_sayac)
    ozet = rapor_yaz(dizin, tohumlar, yazar, time.time() - baslangic, onceki_sayac)
    ozet["bu_kosu"] = dict(sayi)
    ozet["sunucu_olu"] = yazar.sunucu_olu.is_set()
    return ozet


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Tohumlara yazar modelle kullanıcı cümlesi ve dünya içeriği yazdırır.")
    p.add_argument("--sunucu", default="http://127.0.0.1:8000", help="vLLM adresi (kuru modda kullanılmaz)")
    p.add_argument("--model-adi", default="yazar", help="sunucudaki model adı")
    p.add_argument("--is", dest="is_sayisi", type=int, default=32, help="eşzamanlı yazar çağrısı")
    p.add_argument("--limit", type=int, help="en çok bu kadar tohum, ailelere dönüşümlü dağıtılmış (deneme)")
    p.add_argument("--aile", nargs="+", help="yalnız bu aileler")
    p.add_argument("--kuru", action="store_true", help="LLM yok: kuru.KuruIstemci (yedek cümle + yer tutucu içerik)")
    p.add_argument("--dizin", help="girdi ve çıktı dizini (varsayılan URETILEN)")
    p.add_argument("--sure-siniri-saat", type=float, help="bu süre dolunca yeni tohum alınmaz, koşu temiz biter")
    a = p.parse_args(argv)

    import tohumlar as _tohumlar  # noqa: F401  (aileleri TC.AILELER'e kaydeder)
    dizin = Path(a.dizin) if a.dizin else ortak.URETILEN
    tohumlar = oku_saglam(dizin / "tohumlar.jsonl")
    if a.aile:
        tohumlar = [t for t in tohumlar if t["aile"] in a.aile]
    if not tohumlar:
        print(f"HATA: {dizin / 'tohumlar.jsonl'} yok ya da boş (önce tohumlar.py).", file=sys.stderr)
        return 2
    bilinmeyen = sorted({t["aile"] for t in tohumlar} - set(TC.AILELER))
    if bilinmeyen:
        print(f"HATA: tohumlarda kayıtlı olmayan aileler var: {', '.join(bilinmeyen)}", file=sys.stderr)
        return 2
    if a.limit:
        tohumlar = sinirla(tohumlar, a.limit)

    if a.kuru:
        import kuru
        istemci = kuru.KuruIstemci(hata=False, vakalar=tohumlar)
        tokenizer, model = istemci.tokenizer, "kuru"
    else:
        import llm_vllm
        istemci = llm_vllm.Istemci(a.sunucu, a.model_adi, zaman_asimi=300.0)
        try:
            tokenizer = llm_vllm.tokenizer_yukle(ortak.TOKENIZER)
        except Exception as e:  # noqa: BLE001  HF'ye ulaşılamıyorsa sunulan modelin kendi tokenizer'ı (şablon aynı)
            print(f"UYARI: {ortak.TOKENIZER} tokenizer'ı yüklenemedi ({type(e).__name__}); {a.model_adi} denenecek",
                  file=sys.stderr, flush=True)
            tokenizer = llm_vllm.tokenizer_yukle(a.model_adi)
        model = a.model_adi
    yazar = Yazar(istemci, tokenizer, model, kuru=a.kuru)

    durdur = threading.Event()
    eski_isleyiciler = {}
    if threading.current_thread() is threading.main_thread():
        for sinyal in (signal.SIGTERM, signal.SIGINT):   # işlenen tohumlar biter, yenisi alınmaz, rapor yazılır
            eski_isleyiciler[sinyal] = signal.signal(sinyal, lambda *_: durdur.set())
    try:
        ozet = calis(tohumlar, yazar, dizin, a.is_sayisi, a.sure_siniri_saat * 3600 if a.sure_siniri_saat else None,
                     durdur=durdur)
    finally:
        for sinyal, isleyici in eski_isleyiciler.items():
            signal.signal(sinyal, isleyici)
    print(f"[istek_yaz] bitti: kabul {ozet['kabul']}, düşen {ozet['dusen']}, bekleyen {ozet['bekleyen']} | "
          f"{dizin / CIKTI_ADI} | rapor {dizin / RAPOR_ADI}", flush=True)
    if ozet["sunucu_olu"]:
        print(f"HATA: arka arkaya {ARDISIK_HATA_SINIRI} yazar çağrısı başarısız; sunucu cevap vermiyor.", file=sys.stderr)
        return 3
    if ozet["bekleyen"]:   # kaggle_isle yalnız 0 koduyla .tamam yazar: eksik koşu aşamayı bitirmiş sayılmasın
        print(f"UYARI: {ozet['bekleyen']} tohum işlenemedi (durduruldu, süre doldu ya da sunucu hatası); "
              "aynı komutla yeniden koşun, kalan yerden sürer.", file=sys.stderr)
        return 5
    if ozet["kabul"] == 0:
        print("HATA: hiçbir tohum kabul edilmedi.", file=sys.stderr)
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
