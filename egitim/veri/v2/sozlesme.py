"""Dağılım sözleşmesi: TASARIM.md "Sözleşme tablosu" ve "Etiketler ve tekil değer" veri olarak.

`sec.py` seçimi bu kurallarla yapar, `kapilar.dagilim_kapisi` aynı kurallarla denetler; ikisinin ayrı sayı tutmaması için
tek kaynak burasıdır. Sayaç anahtarları (bir vaka hangi hücrelere girer):

    N                         her vaka
    g:<grup>                  sözleşme grubu
    a:<arac>                  seçilen denemede gerçekten çağrılan araç
    d:<davranis>              davranış ("yazim": davranış listesinde ya da gürültülü istek)
    e:<grup>:<etiket>=<deger> vakanın etiketleri (bool "true"/"false")
    t:<grup>:<tekil>          tavan uygulanan tekil değer

Tüm mutlak sayılar `olcek` ile çarpılır (en az 1): küçük bir deneme koşusu da sözleşmeyi geçebilsin.
"""
import math
from collections import Counter
from dataclasses import dataclass, field

from ortak import EKRAN_ARACLARI

CIFT_BUTCESI = 3300          # tek T4'te ~14 saatlik eğitim
TABAN_ORANI = 0.8            # grup tabanı = hedefin %80'i
TAVAN_ORANI = 1.3            # grup tavanı = hedefin %130'u
DAVRANIS_TABAN_ORANI = 0.7   # davranış tabanı = hedefin %70'i
TEKIL_TAVAN_PAYI = 0.10      # tek şehir / uygulama / kanal / para çifti grubun en çok %10'u
YAZIM_PAYI = (0.10, 0.20)    # gürültülü isteklerin tüm vakalardaki payı
DENGE_TAVANI = 0.60          # "dengeli" denen etiketlerde (gün türü, zaman türü) tek değerin payı: yalnız uyarı
EPS = 1e-9

GRUP_HEDEF = {"aracsiz": 600, "ekran": 300, "hava": 200, "hatirlatma": 200, "uygulama": 200, "youtube": 200,
              "dosya": 180, "doviz": 150, "web": 150, "hafiza": 150, "hesap_komut": 150, "medya": 120, "kamera": 40}

# Araç başına en az vaka sayısı: vakanın seçilen denemesinde o aracı çağırması (hangi grupta olduğu fark etmez).
ARAC_TABAN = {**{a: 30 for a in EKRAN_ARACLARI}, "list_directory": 40, "read_file": 40, "write_to_file": 40,
              "read_url": 40, "forget_memory": 40, "execute_terminal": 40}

DAVRANIS_HEDEF = {"zincir": 400, "uzun_baglam": 300, "eksik_bilgi": 200, "ret_onay": 150, "gizli_talimat": 120,
                  "arac_hatasi": 120}

MEDYA_EYLEMLERI = ("oynat_duraklat", "sonraki", "onceki", "ses_ac", "ses_kis", "sessiz")
GUN_TURLERI = ("bugun", "yarin", "obur_gun", "gun_adi", "hafta_sonu", "cok_gun")
ZAMAN_TURLERI = ("bagil", "saat", "ceyrek_bucuk")

# (grup, etiket, değer, en az vaka): mutlak
MUTLAK_ETIKET = [("medya", "eylem", e, 15) for e in MEDYA_EYLEMLERI] + [
    ("hafiza", "hassas", True, 10), ("hesap_komut", "onay", True, 15)]

# (grup, etiket, değer, alt pay, üst pay): payda = grubun vaka sayısı
GRUP_PAYI = [("uygulama", "uygulama_turu", t, 0.15, None) for t in ("program", "klasor", "site", "ayar")] + [
    ("uygulama", "uygulama_turu", "spotify", None, 0.15),
    ("doviz", "miktar_yaziyla", True, 0.30, None),
    ("doviz", "yon", "try_kaynak", 0.20, None)]

# (grup, etiket, değerler, alt, üst): payda = değerlerin toplamı (aç / listele yarı yarıya)
IKILI_DENGE = [("youtube", "yt_turu", ("ac", "listele"), 0.40, 0.60)]

# Sözleşmede "dengeli" denen ama sayı verilmeyen etiketler: tek değer DENGE_TAVANI'nı aşarsa yalnız uyarı
YUMUSAK_DENGE = [("hava", "gun_turu", GUN_TURLERI), ("hatirlatma", "zaman_turu", ZAMAN_TURLERI)]

# Tekil tavanından muaf değerler: kendi etiket tavanları var (Spotify uygulama grubunun %15'i)
TEKIL_MUAF = {("uygulama", "spotify")}


def yuvarla(x: float) -> int:
    return int(math.floor(x + 0.5))   # yarımlar yukarı (Python round bankacı yuvarlar)


def deger_metni(v) -> str:
    return "true" if v is True else "false" if v is False else str(v)


def etiket_anahtari(grup: str, etiket: str, deger) -> str:
    return f"e:{grup}:{etiket}={deger_metni(deger)}"


def anahtarlar(grup: str, davranislar, araclar, etiketler: dict, tekil) -> frozenset:
    k = {"N", f"g:{grup}"}
    k |= {f"d:{d}" for d in davranislar}
    k |= {f"a:{a}" for a in araclar}
    k |= {etiket_anahtari(grup, e, v) for e, v in (etiketler or {}).items() if v is not None}
    if tekil:
        k.add(f"t:{grup}:{tekil}")
    return frozenset(k)


@dataclass(eq=False)
class Aday:
    """Bir vakanın seçilen denemesiyle birlikte özellikleri (sec.py kurar; kapılar bunu okur)."""
    id: str
    grup: str
    davranislar: list
    kategori: str | None
    aile: str
    etiketler: dict
    tekil: str | None
    araclar: frozenset            # iz.cagrilar'daki araç adları
    zorluk: str                   # kolay | orta | zor
    uretici: str
    kaynak: str                   # oz | ogretmen (dosya)
    sinif: str                    # temiz | kirli
    tum_ciftler: list             # denemenin bütün çiftleri
    vaka: dict
    deneme: dict
    tie: float = 0.0              # tohuma bağlı sabit rastgelelik: eşit adaylar deterministik sıralanır
    ciftler: list = field(default_factory=list)   # seçimden sonra kalan çiftler (bütçe kırpması düşürebilir)
    anahtarlar: frozenset = frozenset()

    def __post_init__(self):
        if not self.ciftler:
            self.ciftler = list(self.tum_ciftler)
        if not self.anahtarlar:
            self.anahtarlar = anahtarlar(self.grup, self.davranislar, self.araclar, self.etiketler, self.tekil)

    @property
    def cift_turleri(self) -> list[str]:
        return [c.get("tur") for c in self.ciftler]


@dataclass
class Kural:
    """Tek hücre. `payda` boşsa mutlak sayıdır (alt/ust vaka sayısı), doluysa pay kuralıdır (alt/ust oran; payda
    anahtarlarının sayaç toplamı). `beklenen`: seçim sırasında payda henüz bilinmediği için kullanılan hedef payda."""
    ad: str
    tur: str                      # grup | arac | davranis | etiket | pay | denge | tekil | yazim
    anahtar: str
    payda: tuple = ()
    alt: float | None = None
    ust: float | None = None
    hedef: int | None = None
    beklenen: int | None = None
    yumusak: bool = False         # ihlal yalnız uyarı (çıkış kodunu etkilemez)

    def alt_say(self, payda_say: int | None = None):
        if self.alt is None:
            return None
        return self.alt if not self.payda else math.ceil(self.alt * payda_say - EPS)

    def ust_say(self, payda_say: int | None = None):
        if self.ust is None:
            return None
        return self.ust if not self.payda else max(1, math.floor(self.ust * payda_say + EPS))


@dataclass
class Sozlesme:
    olcek: float
    butce: int
    kurallar: list[Kural]
    grup_hedef: dict
    grup_taban: dict
    grup_tavan: dict
    beklenen_toplam: int
    _tekil: dict = field(default_factory=dict)

    def tekil_kurali(self, grup: str, tekil: str) -> Kural | None:
        if (grup, tekil) in TEKIL_MUAF or grup not in self.grup_hedef:
            return None
        anahtar = f"t:{grup}:{tekil}"
        if anahtar not in self._tekil:
            self._tekil[anahtar] = Kural(f"tekil {grup}:{tekil}", "tekil", anahtar, (f"g:{grup}",),
                                         ust=TEKIL_TAVAN_PAYI, beklenen=self.grup_hedef[grup])
        return self._tekil[anahtar]

    def kural_indeksi(self) -> dict:
        """Pay anahtarı -> kurallar (tekil kuralları değerlendirme sırasında eklenir)."""
        idx = {}
        for r in self.kurallar:
            idx.setdefault(r.anahtar, []).append(r)
        return idx


def sozlesme_kur(olcek: float = 1.0, butce: int | None = None) -> Sozlesme:
    """`butce` verilmezse CIFT_BUTCESI (olcek > 1 ise onunla büyür; küçük ölçekte bütçe sıkışmasın diye küçülmez)."""
    def s(n):
        return max(1, yuvarla(n * olcek))

    butce = int(butce if butce is not None else yuvarla(CIFT_BUTCESI * max(1.0, olcek)))
    hedef = {g: s(n) for g, n in GRUP_HEDEF.items()}
    taban = {g: max(1, yuvarla(TABAN_ORANI * h)) for g, h in hedef.items()}
    tavan = {g: max(h, yuvarla(TAVAN_ORANI * h)) for g, h in hedef.items()}
    toplam = sum(hedef.values())
    kurallar = [Kural(f"grup {g}", "grup", f"g:{g}", alt=taban[g], ust=tavan[g], hedef=hedef[g]) for g in hedef]
    kurallar += [Kural(f"araç {a}", "arac", f"a:{a}", alt=s(n), hedef=s(n)) for a, n in ARAC_TABAN.items()]
    for d, n in DAVRANIS_HEDEF.items():
        h = s(n)
        kurallar.append(Kural(f"davranış {d}", "davranis", f"d:{d}", alt=max(1, yuvarla(DAVRANIS_TABAN_ORANI * h)),
                              hedef=h))
    for g, e, v, n in MUTLAK_ETIKET:
        kurallar.append(Kural(f"{g}.{e}={deger_metni(v)}", "etiket", etiket_anahtari(g, e, v), alt=s(n), hedef=s(n)))
    for g, e, v, alt, ust in GRUP_PAYI:
        kurallar.append(Kural(f"{g}.{e}={deger_metni(v)}", "pay", etiket_anahtari(g, e, v), (f"g:{g}",), alt, ust,
                              beklenen=hedef[g]))
    for g, e, degerler, alt, ust in IKILI_DENGE:
        payda = tuple(etiket_anahtari(g, e, v) for v in degerler)
        kurallar += [Kural(f"{g}.{e}={v} / {'+'.join(map(deger_metni, degerler))}", "denge",
                           etiket_anahtari(g, e, v), payda, alt, ust) for v in degerler]
    for g, e, degerler in YUMUSAK_DENGE:
        kurallar += [Kural(f"{g}.{e}={v}", "denge", etiket_anahtari(g, e, v), (f"g:{g}",), ust=DENGE_TAVANI,
                           beklenen=hedef[g], yumusak=True) for v in degerler]
    kurallar.append(Kural("yazım (gürültülü istek) payı", "yazim", "d:yazim", ("N",), *YAZIM_PAYI, beklenen=toplam))
    return Sozlesme(olcek, butce, kurallar, hedef, taban, tavan, toplam)


def degerlendir(soz: Sozlesme, adaylar, cift_say: int | None = None) -> list[dict]:
    """Seçilmiş adayların her hücredeki durumu. Satır: ad, tur, anahtar, say, payda, pay, alt, ust, hedef, durum
    ("tamam" | "eksik" | "fazla"), yumusak. Tekil hücreler yalnız seçimde görünen değerler için kurulur."""
    sayac = Counter()
    for a in adaylar:
        sayac.update(a.anahtarlar)
    kurallar = list(soz.kurallar)
    kurallar += [r for r in (soz.tekil_kurali(*k[2:].split(":", 1)) for k in sorted(sayac) if k.startswith("t:")) if r]
    satirlar = []
    for r in kurallar:
        payda = sum(sayac[k] for k in r.payda) if r.payda else None
        say = sayac[r.anahtar]
        alt, ust = r.alt_say(payda), r.ust_say(payda)
        durum = "eksik" if alt is not None and say < alt else "fazla" if ust is not None and say > ust else "tamam"
        satirlar.append({"ad": r.ad, "tur": r.tur, "anahtar": r.anahtar, "say": say, "payda": payda,
                         "pay": (say / payda if payda else 0.0) if payda is not None else None,
                         "alt": alt, "ust": ust, "hedef": r.hedef, "durum": durum, "yumusak": r.yumusak})
    if cift_say is not None:   # yumuşak: seçim bütçeyi taban hücrelerin elverdiği kadar küçültür; sığmıyorsa uyarı
        durum = "fazla" if cift_say > soz.butce else "tamam"
        satirlar.append({"ad": "çift bütçesi", "tur": "butce", "anahtar": "cift", "say": cift_say, "payda": None,
                         "pay": None, "alt": None, "ust": soz.butce, "hedef": soz.butce, "durum": durum,
                         "yumusak": True})
    return satirlar
