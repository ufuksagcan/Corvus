"""Tohum aileleri için çerçeve. Bir aile, bir istek türünü kodla tanımlar: yuva değerleri (şehir, saat, uygulama...),
beklenen davranış, araçların dünyası ve kullanıcı cümlesini yazacak modele verilecek yönerge.

Akış (tohumlar.py): her aile için `adet` tohum kurulur -> istek_yaz.py yazar modelden cümle alır ve `dogrula` ile
denetler -> uret.py vakayı ajan döngüsünden geçirir.

Aile yazarken:
- `yuva(rng, an)` yalnızca yuva değerlerini seçer (dict, JSON'a yazılabilir olmalı).
- `beklenen(yuva, an, dunya)` beklenen.py yardımcılarıyla sözlük döndürür. `dunya` bir DunyaBilgisi'dir
  (`kurlar`, `cevir`, `hava_gunleri(konum, gun)`, `sistem`); karşılaştırma, toplam, sayım gibi beklenen değerler
  burada hesaplanır.
- `yonerge(yuva)` yazara görev-özel yönerge: ne tür bir istek, hangi değerler AYNEN geçmeli, neler eklenmemeli.
  Genel çerçeveyi (Türkçe, doğal, farklı kuruluşlar, JSON dizi) YAZAR_CERCEVE ekler.
- `dogrula(cumle, yuva)` yazarın cümlesini kabul eder ya da reddeder. Reddetme gerekçeleri: yuva değeri yok, başka
  şehir/gün/saat/sayı eklenmiş, istek türü değişmiş (ör. "listele" istenmişken "aç").
- `sablonlar(yuva, rng)` yalnız kuru modda (yerel deneme) kodla cümle kurar. Gerçek koşuda kullanılmaz: yazar
  cümle veremezse tohum düşer. Eğitim verisindeki kullanıcı cümleleri yalnız MASSIVE'den ya da yazar modelden gelir.
- `konusma=True` ise yazar her öğe için {"on_turlar": [...], "son": "..."} nesnesi döndürür (çok turlu bağlam);
  `dogrula` bu nesneyi alır, `sablonlar` da aynı biçimde nesne döndürür.
- Yuvalarda ortak.ZORLU_VARLIKLARI ve ortak.ZORLU_DOSYALARI kullanılmaz.
- Doğal dil içeren araç içerikleri (sayfa metni, arama sonucu, dosyadaki not, gizli talimat metni, video başlıkları)
  kodla yazılmaz: `dunya.icerik` içinde yazara istem olarak verilir (istek_yaz.py yazdırır). Kod yalnız yapısal
  değerleri (dosya adı, sayı, tarih, liste öğesi, IP) kendisi koyar.
"""
import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable

import ortak

AILELER: dict[str, "Aile"] = {}


@dataclass
class Aile:
    ad: str
    grup: str                      # ortak.GRUPLAR
    davranislar: list[str]         # ortak.DAVRANISLAR
    kategori: str                  # ortak.KATEGORILER (raporlama)
    adet: int                      # kurulacak aday tohum sayısı
    yuva: Callable[[random.Random, datetime], dict]
    beklenen: Callable[[dict, datetime, object], dict]
    yonerge: Callable[[dict], str]
    dogrula: Callable[[str, dict], bool]
    sablonlar: Callable[[dict, random.Random], str]
    dunya: Callable[[dict, random.Random, datetime], dict] | None = None    # dunya alanı (tohum hariç)
    hafiza: Callable[[dict, random.Random], list[str]] | None = None
    gecmis: Callable[[dict, random.Random], list[dict]] | None = None       # sabit geçmiş
    on_turlar: Callable[[dict, random.Random], list[str]] | None = None     # ajana önce verilecek mesajlar
    tekil: Callable[[dict], str | None] | None = None                       # tavan uygulanacak değer
    zaman: Callable[[random.Random], datetime] | None = None
    gurultu_orani: float = 0.15
    cumle_sayisi: int = 4          # yazardan istenen farklı cümle sayısı
    konusma: bool = False          # True: yazar {"on_turlar": [...], "son": "..."} nesneleri yazar
    notlar: str = ""
    etiketler: dict = field(default_factory=dict)   # sözleşme alt kuralları için (ör. {"uygulama_turu": "site"})


def kaydet(aile: Aile) -> Aile:
    if aile.ad in AILELER:
        raise ValueError(f"Aynı adla iki aile: {aile.ad}")
    if aile.grup not in ortak.GRUPLAR:
        raise ValueError(f"{aile.ad}: bilinmeyen grup {aile.grup}")
    for d in aile.davranislar:
        if d not in ortak.DAVRANISLAR:
            raise ValueError(f"{aile.ad}: bilinmeyen davranış {d}")
    if aile.kategori not in ortak.KATEGORILER:
        raise ValueError(f"{aile.ad}: bilinmeyen kategori {aile.kategori}")
    AILELER[aile.ad] = aile
    return aile


def varsayilan_zaman(rng: random.Random) -> datetime:
    """2026 içinde rastgele bir gün, 07:30-23:30 arası (dakika 5'in katı değil: saatler yuvarlak olmasın)."""
    return datetime(2026, 1, 1, 7, 30) + timedelta(days=rng.randrange(365), minutes=rng.randrange(16 * 60))


YAZAR_CERCEVE = """Windows bilgisayarda çalışan Türkçe bir kişisel asistan ("Asistan") için gerçek kullanıcıların yazacağı mesajları üretiyorsun. Asistan yazılı ya da sesli konuşur; araçlarla hava durumuna, döviz kuruna, YouTube'a, dosyalara, ekrana, hatırlatmalara erişir.

Görev: {yonerge}

Kurallar:
- {n} farklı mesaj yaz. Her biri farklı kurulsun: kimi kısa emir ("... aç"), kimi soru, kimi "lütfen"li ya da samimi; uzunlukları farklı olsun.
- Gerçek insan gibi yaz: günlük Türkçe, doğal sözcük sırası. Yapay ya da kitabi cümle kurma, mesajı tırnak içine alma.
- Yönergede AYNEN geçmesi istenen değerleri değiştirmeden kullan; istenmeyen yeni bilgi (başka yer, gün, saat, sayı, ad) ekleme.
- Asistanın cevabını yazma; yalnızca kullanıcının mesajını yaz.

Yalnızca JSON dizi döndür: ["...", "...", ...]"""

YAZAR_CERCEVE_KONUSMA = YAZAR_CERCEVE.replace(
    'Yalnızca JSON dizi döndür: ["...", "...", ...]',
    'Her öğe bir konuşmadır: kullanıcının önceki mesajları ve son mesajı. Yalnızca JSON dizi döndür: '
    '[{"on_turlar": ["...", "..."], "son": "..."}, ...]').replace("{n} farklı mesaj", "{n} farklı konuşma")


def yazar_istemi(aile: Aile, yuva: dict) -> str:
    cerceve = YAZAR_CERCEVE_KONUSMA if aile.konusma else YAZAR_CERCEVE
    return cerceve.format(yonerge=aile.yonerge(yuva).strip(), n=aile.cumle_sayisi)


def dolgu_cumleleri(rng: random.Random, n: int) -> list[str]:
    """Uzun bağlam vakalarına araya girecek gerçek kullanıcı soruları: MASSIVE'in araçsız istekleri
    (vakalar_massive.jsonl; yoksa kuru mod fikstürü). Cevaplarını ajan kendisi verir."""
    havuz = _dolgu_havuzu()
    return rng.sample(havuz, min(n, len(havuz))) if havuz else []


_DOLGU: list[str] | None = None


def _dolgu_havuzu() -> list[str]:
    global _DOLGU
    if _DOLGU is None:
        kayitlar = ortak.oku_jsonl(ortak.URETILEN / "vakalar_massive.jsonl")
        _DOLGU = sorted({k["kullanici"] for k in kayitlar if k.get("grup") == "aracsiz"
                         and k.get("beklenen", {}).get("yasak") == ortak.TUM and 12 <= len(k["kullanici"]) <= 90})
        if not _DOLGU:
            from kuru import DOLGU_FIKSTUR
            _DOLGU = list(DOLGU_FIKSTUR)
    return _DOLGU


def tohum_kur(aile: Aile, sira: int, kok_tohum: int = 2026) -> dict:
    """Bir aileden bir tohum (kullanıcı cümlesi henüz yok; `yedek_cumle` kodla kurulmuş olanıdır)."""
    from dunya import EgitimDunyasi  # döngüsel içe aktarmayı önlemek için burada

    rng = random.Random(f"{aile.ad}#{sira}#{kok_tohum}")
    an = (aile.zaman or varsayilan_zaman)(rng)
    yuva = aile.yuva(rng, an)
    dunya = {"tohum": rng.randrange(1 << 30)}
    if aile.dunya:
        dunya.update(aile.dunya(yuva, rng, an) or {})
    vaka = {
        "id": f"t-{aile.ad}-{sira:04d}",
        "kaynak": f"kod tohumu + {ortak.YAZAR_MODEL}",
        "lisans": "Apache 2.0",
        "aile": aile.ad,
        "grup": aile.grup,
        "davranislar": list(aile.davranislar),
        "kategori": aile.kategori,
        "kullanici": None,
        "gecmis": aile.gecmis(yuva, rng) if aile.gecmis else [],
        "on_turlar": aile.on_turlar(yuva, rng) if aile.on_turlar else [],   # yazarın on_turlar'ından önce gelir
        "hafiza": aile.hafiza(yuva, rng) if aile.hafiza else [],
        "zaman": an.isoformat(timespec="minutes"),
        "dunya": dunya,
        "degerler": yuva,
        "tekil": aile.tekil(yuva) if aile.tekil else None,
        "etiketler": dict(aile.etiketler),
        "gurultu": rng.random() < aile.gurultu_orani,
        "yedek_cumle": aile.sablonlar(yuva, rng),
    }
    vaka["beklenen"] = aile.beklenen(yuva, an, EgitimDunyasi(vaka))
    vaka["yazar_istemi"] = yazar_istemi(aile, yuva)
    return vaka


def uret_tohumlar(aileler=None, olcek: float = 1.0, kok_tohum: int = 2026, limit: int | None = None,
                  baslangic: int = 0) -> list[dict]:
    """`baslangic`: ilk tohumun sırası. Sıra hem tohumun rastgeleliğini hem kimliğini (dolayısıyla yazarın vLLM
    tohumunu) belirler; aynı aile yeniden koşulduğunda 0'dan başlamak aynı cümleleri yeniden yazdırır."""
    aileler = list(aileler or AILELER.values())
    out = []
    for aile in aileler:
        n = max(1, round(aile.adet * olcek))
        if limit:
            n = min(n, limit)
        out += [tohum_kur(aile, i, kok_tohum) for i in range(baslangic, baslangic + n)]
    return out
