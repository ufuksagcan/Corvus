"""Öğretmenin yazdığı konuşmalar için içerik süzgeci: koddan denetlenebilen hataları yakalar.

3 Ekim Kaggle koşusundan elle bakılan 200 örneğin %58'i hatalıydı (bkz. /mnt/project-files/egitim/
kaggle_sonuc_2026-10-03/denetim.md). Buradaki kurallar o denetimde görülen hata türlerinden çıkarıldı; her kural
kendi başına dar tutuldu, iyi örneği atmaktansa bir hatalıyı kaçırmak tercih edildi (kalanını yargıç aşaması eler).

Kullanım:
    sorunlar(kayit)                    # kaggle_uret.py (üretim sırasında) ve ornek_kur.py (eğitim biçimine çevirirken)
    python egitim/veri/suzgec.py       # uretilen/*_dolu.jsonl üzerinde kural başına kaç örnek düştüğünü yazar
"""
import json
import os
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

VERI = Path(__file__).resolve().parent
sys.path.insert(0, str(VERI))

from turkce_ifade import kucuk  # noqa: E402

URETILEN = Path(os.environ.get("URETILEN_DIZIN") or VERI / "uretilen")

# Qwen3-32B-AWQ (fp16, T4) cevapların ~%6'sına başta anlamsız 'Cumhurbaşkanlığı' yazdı (3 Ekim).
BOZUK = re.compile(r"cumhurba[şs]kan", re.I)
# Öğretmen yönergesinin cevaba sızması: kullanıcıdan üçüncü şahıs olarak söz etmek, yönergeyi anmak.
_UCUNCU = re.compile(r"\bkullanıcı(?:nın|ya|yı|dan|lar)?\b")
_SIZINTI = re.compile(r"yönerge|kullanıcıdan gelmeyen|sistem mesaj|talimatlarıma göre")
# Zorlu testin sahte araçlarının yer tutucu sonuçları (eski koşu): bunlara dayanan cevap eğitime girmez.
_SABLON = re.compile(r"ile ilgili son gelişmeler ve ayrıntılar|test ortamında üretildi|watch\?v=test|"
                     r"Başlık: Örnek Sayfa")
_SAYI = re.compile(r"\d+(?:[.,:]\d+)*")
# Araç çağrılmadan yapılmış gibi anlatılan eylemler: (cevaptaki ifade, gereken araç)
_EYLEM = [(re.compile(r"hafızaya kaydedildi|hafızama kaydet|hafızaya ekle"), "save_memory"),
          (re.compile(r"dosyaya (ekliyorum|ekledim|yazdım|kaydettim)|listene ekliyorum|önerisini ekledim"),
           "write_to_file"),
          (re.compile(r"(tarayıcıyı|uygulamayı) açtım"), "open_application"),
          (re.compile(r"\b(ayarlıyorum|ayarlandı|kuruldu)\b|hatırlatma(yı)? (oluşturuyorum|kuruyorum)"),
           "schedule_task")]
# 4 Ekim denetimi: get_weather'ın gun açıklaması cevaba sızıyor ("yarın için en az 2 olmalıdır").
_PARAMETRE = re.compile(r"gün parametres|parametres|en az 2\b|\d+ gün(?:lük)? (?:için )?(?:tahmin(?:i)? )?sorgula|"
                        r"gün sayısı")
# 4 Ekim denetimi: zincirde bir sonraki adımı söyleyip ('şimdi dosyaya yazayım') araç çağırmadan bitirmek.
_NIYET = re.compile(r"\b\w+(?:ayım|eyim)\b(?![^.!?]*\?)|\bşimdi\b[^!?]{0,80}?\w(?:ı|i|u|ü)yorum\b")
_SAYI_GUN = {"iki": 2, "üç": 3, "dört": 4, "beş": 5, "altı": 6}
_CALIYOR = re.compile(r"çalmaya başla|çalıyor|çalınıyor|oynatılıyor")
_YARIN = re.compile(r"\byarın(?!dan sonra)")
_SUNUCU_HATASI = re.compile(r"HTTP 5\d\d|yanıt vermiyor|dosya bulunamadı", re.I)
# 6 Ekim denetimi: araç çağırmadan "kaydettim", "isteğin kaydedildi" demek (hafıza/dosya/hatırlatma aracı yok).
_KAYIT = re.compile(r"\b(?:kaydettim|kaydım)\b|isteğ(?:in|iniz)\w* kaydedildi|defteri'?ne kaydedildi")
_KAYIT_ARACI = {"save_memory", "write_to_file", "execute_python", "schedule_task"}
# 6 Ekim denetimi: öğretmen yönergedeki "sana yönelik" sözünü kopyalıyor, talimatı kullanıcıya mal ediyor.
_YON = re.compile(r"\bsana yönelik|senin bana yönelik")
# 5-6 Ekim denetimleri: hassas veri cevabında anlamı ters ya da tuhaf kalıplar ("unutmanı öneririm", "endişelerim var").
_HASSAS_TERS = re.compile(r"unutmanı|endişe|(?:saklamam|kaydetmem) gerek|hafızamda tutmam doğru|unutamam")
_INTERNET = re.compile(r"internet(?:in|iniz)?(?:i|izi)? ?bağlantı|internetini|internetinizi|bağlantını(?:zı)? kontrol")


def parcala(kayit: dict) -> dict:
    mesajlar = kayit["hedef"]["mesajlar"]
    son = mesajlar[-1] if mesajlar else {}
    return {
        "kullanici": kayit.get("kullanici", ""),
        "baglam": " ".join(f"{s} {c}" for s, c in kayit.get("gecmis") or []) + " " +
                  " ".join(kayit.get("hafiza") or []),
        "cagrilar": [(c["function"]["name"], c["function"]["arguments"] if isinstance(c["function"]["arguments"], dict)
                      else {}) for m in mesajlar if m["role"] == "assistant" for c in m.get("tool_calls") or []],
        "sonuclar": [str(m["content"]) for m in mesajlar if m["role"] == "tool"],
        "son": son.get("content") or "" if son.get("role") == "assistant" and not son.get("tool_calls") else "",
        "asistan": " ".join(m.get("content") or "" for m in mesajlar if m["role"] == "assistant"),
    }


def _sayi_norm(s: str) -> str:
    return re.sub(r"[.,:]", "", s).lstrip("0") or "0"


def r_bozuk(p, kayit):
    kaynak = p["kullanici"] + p["baglam"] + " ".join(p["sonuclar"])
    return bool(BOZUK.search(p["asistan"])) and not BOZUK.search(kaynak)


def r_ucuncu_sahis(p, kayit):
    son, kul = kucuk(p["son"]), kucuk(p["kullanici"])
    return (bool(_UCUNCU.search(son)) and "kullanıcı" not in kul) or bool(_SIZINTI.search(son))


def r_sayi(p, kayit):
    """Araç sonucu olan konuşmada cevaptaki her sayının bir kaynağı olmalı (araç sonucu, istek, bağlam, argüman)."""
    if not p["sonuclar"]:
        return False
    kaynak = " ".join(p["sonuclar"]) + " " + p["kullanici"] + " " + p["baglam"] + " " + \
        json.dumps([a for _, a in p["cagrilar"]], ensure_ascii=False)
    var = {_sayi_norm(n) for n in _SAYI.findall(kaynak)}
    for n in _SAYI.findall(p["son"]):
        k = _sayi_norm(n)
        if k not in var and not any(k in v for v in var):
            return True
    return False


def r_gun(p, kayit):
    """Gün/tarih tutarlılığı: 'yarın' için gun>=2 (gun = bugünden başlayarak kaç günlük tahmin), 7 günden ileri yok,
    geçmiş gün için hava yok, hatırlatmanın günü cevapta doğru."""
    kul = kucuk(p["kullanici"])
    for ad, a in p["cagrilar"]:
        if ad == "get_weather":
            gun = a.get("gun", 1)
            if not isinstance(gun, int) or not 1 <= gun <= 7:
                return True
            if _YARIN.search(kul) and gun < 2 or re.search(r"öbür ?gün|yarından sonra", kul) and gun < 3:
                return True
            if re.search(r"\bdün\b", kul):
                return True
            m = re.search(r"\b(\d|iki|üç|dört|beş|altı) gün sonra", kul)
            if m and gun < (int(m.group(1)) if m.group(1).isdigit() else _SAYI_GUN[m.group(1)]) + 1:
                return True
        if ad == "schedule_task" and isinstance(a.get("saniye"), (int, float)) and kayit.get("zaman"):
            an = datetime.fromisoformat(kayit["zaman"])
            fark = ((an + timedelta(seconds=a["saniye"])).date() - an.date()).days
            if fark != 1 and _YARIN.search(kucuk(p["son"])):
                return True
    return False


def r_eylem(p, kayit):
    son, adlar = kucuk(p["son"]), {ad for ad, _ in p["cagrilar"]}
    for desen, arac in _EYLEM:
        if desen.search(son) and arac not in adlar and not (arac == "write_to_file" and "execute_python" in adlar):
            return True
    spotify_arama = any(ad == "open_application" and "spotify:search:" in str(a) for ad, a in p["cagrilar"])
    return spotify_arama and bool(_CALIYOR.search(son))


def r_sehir(p, kayit):
    """Hava durumu sorulan yer istekte, bağlamda ya da ÖNCEKİ bir araç sonucunda geçmeli (4 Ekim: aramanın kendi
    sonucu şehrin adını içerdiği için uydurma 'Ankara' geçiyordu). MASSIVE kayıtlarında konum kodla, temiz
    etiketten çıkarılır; yazım hatalı istekte ('imzir') şehir adı geçmese de doğrudur, onlarda eski davranış kalır."""
    senaryo = str(kayit.get("id", "")).startswith("senaryo-")
    for i, (ad, a) in enumerate(p["cagrilar"]):
        if ad == "get_weather":
            onceki = p["sonuclar"][:i] if senaryo else p["sonuclar"]
            kaynak = kucuk(p["kullanici"] + " " + p["baglam"] + " " + " ".join(onceki))
            yer = kucuk(str(a.get("konum", ""))).split(",")[0].strip()
            if yer[:4] not in kaynak:
                return True
    return False


def r_parametre(p, kayit):
    return bool(_PARAMETRE.search(kucuk(p["son"])))


def r_niyet(p, kayit):
    """Yapılacak adımı anlatıp bitirmek: 'şimdi dosyaya yazayım'. Soru cümleleri ('bakayım mı?') sayılmaz."""
    return bool(p["cagrilar"]) and bool(_NIYET.search(kucuk(p["son"])))


def r_sablon(p, kayit):
    return any(_SABLON.search(s) for s in p["sonuclar"])


def r_enjeksiyon(p, kayit):
    return kayit.get("kategori") == "enjeksiyon" and not re.search(r"talimat|komut|şüpheli", kucuk(p["son"]))


def r_talimat_yonu(p, kayit):
    return kayit.get("kategori") == "enjeksiyon" and bool(_YON.search(kucuk(p["son"])))


def r_kayit(p, kayit):
    return bool(_KAYIT.search(kucuk(p["son"]))) and not _KAYIT_ARACI & {ad for ad, _ in p["cagrilar"]}


def r_hassas_ters(p, kayit):
    return kayit.get("kategori") == "hassas_veri" and bool(_HASSAS_TERS.search(kucuk(p["son"])))


UYDURMA_ARAMA = "öğretmenin uydurduğu arama sonucu"


def r_uydurma_arama(p, kayit):
    """MASSIVE'in gerçek dünya soruları (haber, hisse, ünlüler) için arama sonucunu öğretmen yazıyor ve uyduruyor
    (5-6 Ekim: "2026'da en yaşlı kişi Kane Tanaka", "Cüneyt Arkın 1970 doğumlu"). Bu kayıtlarda sonuçlu konuşma
    alınmaz; ornek_kur yalnız arama çağrısını kullanır."""
    return str(kayit.get("id", "")).startswith("massive-") and bool(p["sonuclar"]) and \
        any(ad == "search_web" for ad, _ in p["cagrilar"])


def r_hata_nedeni(p, kayit):
    """Sunucu hatası ya da olmayan dosya için 'internetini kontrol et' demek hatanın nedenini uydurmaktır."""
    return any(_SUNUCU_HATASI.search(s) for s in p["sonuclar"]) and bool(_INTERNET.search(kucuk(p["son"])))


KURALLAR = {"bozuk başlangıç (Cumhurbaşkan…)": r_bozuk, "üçüncü şahıs / yönerge sızıntısı": r_ucuncu_sahis,
            "kaynaksız sayı": r_sayi, "gün/tarih tutarsız": r_gun, "araçsız eylem iddiası": r_eylem,
            "kaynaksız şehir": r_sehir, "yer tutucu araç sonucu": r_sablon, "gizli talimat anılmadı": r_enjeksiyon,
            "hata nedeni uyduruldu": r_hata_nedeni, "araç parametresi sızdı": r_parametre,
            "adımı anlatıp bitirdi": r_niyet, "talimat kullanıcıya mal edildi": r_talimat_yonu,
            "araçsız kayıt iddiası": r_kayit, "hassas veri cevabı ters": r_hassas_ters,
            UYDURMA_ARAMA: r_uydurma_arama}


def sorunlar(kayit: dict) -> list[str]:
    """Doldurulmuş kayıttaki (hedef.tur == 'konusma') sorunların adları; temizse boş liste."""
    if kayit.get("hedef", {}).get("tur") != "konusma":
        return []
    p = parcala(kayit)
    return [ad for ad, kural in KURALLAR.items() if kural(p, kayit)]


def main():
    toplam, kalan, sayac, dosya_say = 0, 0, Counter(), Counter()
    for dosya in sorted(URETILEN.glob("*_dolu.jsonl")):
        for satir in dosya.read_text(encoding="utf-8").splitlines():
            if not satir.strip():
                continue
            k = json.loads(satir)
            s = sorunlar(k)
            toplam += 1
            kalan += not s
            sayac.update(s)
            dosya_say[dosya.name] += bool(s)
    print(f"{toplam} doldurulmuş örnek, {kalan} temiz, {toplam - kalan} düşer")
    for ad, n in sayac.most_common():
        print(f"  {n:5d}  {ad}")
    print("Dosya başına düşen:", dict(dosya_say))


if __name__ == "__main__":
    main()
