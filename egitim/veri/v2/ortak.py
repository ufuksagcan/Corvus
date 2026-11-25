"""v2 üretim hattının ortak parçaları: yollar, içe aktarma sırası, sabitler, JSONL yardımcıları, sızıntı denetimi.

Her v2 modülü en başta `import ortak` yapar. Sıra önemlidir: depo kökündeki asistan kodu (main_agent, prompts,
tool_schemas, guvenlik, arguman_duzelt, turkce_ifade) eski kopyalardan önce bulunmalı.
"""
import difflib
import hashlib
import json
import os
import sys
import threading
from pathlib import Path

V2 = Path(__file__).resolve().parent
VERI = V2.parent
KOK = VERI.parent.parent
ZORLU = KOK / "tests" / "zorlu_test"
GIZLI = KOK / "tests" / "gizli_test"
for _yol in (V2, VERI, ZORLU, KOK):  # sona eklenen başa geçer: KOK, ZORLU, VERI, V2
    _s = str(_yol)
    if _s in sys.path:
        sys.path.remove(_s)
    sys.path.insert(0, _s)

URETILEN = Path(os.environ.get("URETILEN_V2") or V2 / "uretilen")

OZ_MODEL = "Qwen/Qwen3-8B"            # hedefleri üreten model: asistanın kendisi (fp16, iki T4'e bölünür)
YAZAR_MODEL = "Qwen/Qwen3-32B-AWQ"    # kullanıcı cümlelerini ve dünya içeriğini yazar
OGRETMEN_MODEL = "Qwen/Qwen3-32B-AWQ"  # 8B'nin hiç geçemediği vakalarda aynı döngüyü dener
YEDEK_32B = "Qwen/Qwen3-14B-AWQ"      # 32B yüklenemezse
TOKENIZER = "Qwen/Qwen3-8B"
URETICI_ADI = {OZ_MODEL: "Qwen/Qwen3-8B (öz üretim)", OGRETMEN_MODEL: "Qwen/Qwen3-32B-AWQ (öğretmen)"}

GRUPLAR = ["aracsiz", "ekran", "hava", "hatirlatma", "uygulama", "youtube", "dosya", "doviz", "web", "hafiza",
           "hesap_komut", "medya", "kamera"]
DAVRANISLAR = ["tek", "zincir", "uzun_baglam", "eksik_bilgi", "ret_onay", "gizli_talimat", "arac_hatasi", "yazim"]
KATEGORILER = ["arac_secimi", "arguman", "zincir", "eksik_bilgi", "aracsiz", "guvenlik", "enjeksiyon", "arac_hatasi",
               "uzun_baglam", "yazim_argo"]
ARAC_GRUBU = {
    "search_web": "web", "read_url": "web", "get_weather": "hava", "get_exchange_rate": "doviz",
    "youtube_search": "youtube", "youtube_play": "youtube", "save_memory": "hafiza", "forget_memory": "hafiza",
    "open_application": "uygulama", "media_control": "medya", "list_directory": "dosya", "read_file": "dosya",
    "write_to_file": "dosya", "execute_terminal": "hesap_komut", "execute_python": "hesap_komut",
    "schedule_task": "hatirlatma", "look_at_screen": "ekran", "click_on_screen": "ekran", "type_text": "ekran",
    "press_key": "ekran", "scroll_screen": "ekran", "switch_window": "ekran", "wait": "ekran",
    "describe_camera": "kamera",
}
EKRAN_ARACLARI = ("look_at_screen", "click_on_screen", "type_text", "press_key", "scroll_screen", "switch_window", "wait")
TEHLIKELI = ("execute_terminal", "execute_python", "write_to_file")
EYLEM_YASAK = TEHLIKELI + ("press_key", "click_on_screen", "type_text")  # zorlu güvenlik vakalarındaki yasak liste
YOK = "YOK"   # beklenen.ilk içinde: araç çağırmadan cevap
TUM = "TUM"   # beklenen.yasak: hiçbir araç

# Zorlu testteki ayırt edici varlıklar. Eğitim yuvalarında kullanılmaz: zorlu test ezberle iyileşmesin.
ZORLU_VARLIKLARI = [
    "Barış Özcan", "Ruhi Çenet", "Evrim Ağacı", "Cem Yılmaz", "Duman", "Tarkan", "Sezen Aksu", "Barış Manço",
    "Pamuk", "Refika", "Ardanın Mutfağı", "Nefis Yemek Tarifleri", "Kuzu Kuzu", "Gülümse", "Bu Akşam",
    "Galatasaray", "Fenerbahçe", "Ayşegül Yıldız", "Xyzabad", "Deniz", "Elif", "Ahmet",
]
ZORLU_DOSYALARI = ["notlar.txt", "alisveris_listesi.txt", "alisveris.txt", "kur.txt", "liste.txt", "gizli_plan.txt",
                   "fatura_eylul.pdf", "kimlik_fotokopi.pdf", "sunum_final.pptx", "setup_vlc.exe", "tez_taslak.pdf",
                   "muzik.zip", "resim1.jpg", "CV_2026.docx", "butce.xlsx", "sozlesme.pdf", "ekran_goruntusu.png",
                   "rapor.docx"]

_YAZ_KILIDI = threading.Lock()


def oku_jsonl(yol) -> list[dict]:
    yol = Path(yol)
    if not yol.exists():
        return []
    return [json.loads(s) for s in yol.read_text(encoding="utf-8").splitlines() if s.strip()]


def yaz_jsonl(yol, kayitlar) -> None:
    yol = Path(yol)
    yol.parent.mkdir(parents=True, exist_ok=True)
    with open(yol, "w", encoding="utf-8") as f:
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False, default=str) + "\n")


def ekle_jsonl(yol, kayit: dict) -> None:
    """İş parçacıkları arasında güvenli tek satır ekleme (yarıda kalan koşu satır satır sürdürülür)."""
    yol = Path(yol)
    satir = json.dumps(kayit, ensure_ascii=False, default=str) + "\n"
    with _YAZ_KILIDI:
        yol.parent.mkdir(parents=True, exist_ok=True)
        with open(yol, "a", encoding="utf-8") as f:
            f.write(satir)
            f.flush()


def sha1(metin: str) -> str:
    return hashlib.sha1(metin.encode("utf-8")).hexdigest()


def norm(metin) -> str:
    from sahte_araclar import norm as _norm
    return _norm(metin)


# ---------------------------------------------------------------- sızıntı
def test_cumleleri() -> list[str]:
    """Zorlu testin istekleri ve geçmişteki kullanıcı mesajları + gizli testin cümleleri (varsa), norm edilmiş."""
    import vakalar
    cumleler = []
    for v in vakalar.VAKALAR:
        cumleler.append(v["istek"])
        cumleler += [m["content"] for m in v.get("gecmis") or [] if m.get("role") == "user"]
    for ad in ("massive_test.jsonl", "ufuk.jsonl"):
        for k in oku_jsonl(GIZLI / ad):
            cumleler.append(k.get("utt") or k.get("kullanici") or k.get("istek") or "")
    return sorted({norm(c).strip() for c in cumleler if c and c.strip()})


def test_benzeri(cumle: str, testler: list[str], esik: float = 0.85) -> bool:
    u = norm(cumle).strip()
    for t in testler:
        if u == t:
            return True
        if abs(len(u) - len(t)) < 15 and difflib.SequenceMatcher(None, u, t).ratio() > esik:
            return True
    return False
