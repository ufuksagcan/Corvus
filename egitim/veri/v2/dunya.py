"""Eğitim dünyası (TASARIM.md, "Dünya"): öz üretimde ajanın kullandığı araçlar (`EgitimAraclari`) ve tohumların
beklenen değerleri hesapladığı dünya bilgisi (`EgitimDunyasi`, gizli test için `TestDunyasi`).

Test dünyasından (sahte_araclar) bilerek farklıdır ama gerçek araçların çıktı biçimindedir: kurlar, IP, bilgisayar
adı, dosya adları ve ayarların başlangıç durumu vakanın tohumuna göre değişir; model sabit test değerlerini
ezberleyemez. Her araç vakanın anına (`an`) göre çalışır ve hiçbir modül küreseli yamanmaz: 48 iş parçacığı aynı
anda farklı anlarda geçen vakaları koşar.

Doğal dil içeren araç içerikleri (arama sonucu, sayfa, dosyadaki not, video başlığı, ekran yazıları, kamera) kodla
yazılmaz: `dunya.icerik`'teki yazar metninden gelir, yoksa `yazici(istem)` (öz üretimde 8B) yazar. Kodun yer
tutucuları (`kuru=True`) yalnız yerel denemededir. Kod yalnız yapısal değerleri (dosya adı, boyut, IP, PID, sayı,
gerçek programların sabit etiketleri) koyar.
"""
import copy
import difflib
import fnmatch
import json
import math
import os
import re
import subprocess
import sys
import zlib
from datetime import datetime, timedelta

import ortak
import arac_benzetim
import dunya_temel
import sahte_araclar
from arac_benzetim import _AYLAR, _GUNLER, _IKILI, _ISTEMLER, _KURU, _ORTAK, _json_dizi, _video_id
from dunya_temel import _rng
from sahte_araclar import _HESAP_DUGMELERI, SahteAraclar, _hesap_ekrani, _hesapla, guvenli_mi, norm, para_kodu, tr_sayi
from tool_schemas import TOOLS

_ACIK, _KAPALI = "açık", "kapalı"
_BULUNAMADI = "'{}' ekranda bulunamadı; look_at_screen ile ekrana bakıp listedeki numarayı kullan"
_YOK_PROGRAM = "'{}' bulunamadı. Tam program adını veya dosya yolunu deneyin."
_EV_CIHAZI = re.compile(r"isik|isig|lamba|priz|klima|supurge|kahve|tefal|termostat|kombi|perde|aydinlatma|akilli")


# ---------------------------------------------------------------- küçük yardımcılar
def _dogru(x) -> bool:
    return x is True or norm(x).strip() in ("true", "1", "evet", "yes", "acik", "on")


def _int(x, varsayilan: int) -> int:
    try:
        return int(float(str(x).replace(",", ".")))
    except (TypeError, ValueError):
        return varsayilan


def _ci(metin: str) -> str:
    """Windows'un dosya adı karşılaştırması gibi büyük/küçük harfe duyarsız (Türkçe harfler korunur)."""
    return str(metin).replace("İ", "i").lower()


def _temiz(metin) -> str:
    """Yazarın çıktısından düşünce bloğu ve kod çiti atılır."""
    metin = re.sub(r"<think>.*?</think>", "", str(metin or ""), flags=re.S).strip()
    return re.sub(r"^```\w*\n?|\n?```$", "", metin).strip()


def _nokta(n: int) -> str:
    return f"{int(n):,}".replace(",", ".")


def _tarih_metni(an: datetime) -> str:
    return f"{an.day} {_AYLAR[an.month - 1]} {an.year} {_GUNLER[an.weekday()]}"


def _konum(n: int, konum) -> int:
    return 0 if konum == "basa" else n if konum == "sona" else (n + 1) // 2


def _tohum(vaka: dict):
    t = (vaka.get("dunya") or {}).get("tohum")
    return t if t is not None else zlib.crc32(str(vaka.get("id", "")).encode())


def _url_norm(url) -> str:
    u = re.sub(r"^https?://", "", str(url or "").strip().lower()).split("#")[0]
    return re.sub(r"^www\.", "", u).rstrip("/")


def _cevir_tur(deger, tur):
    """tools._coerce ile aynı: şemadaki türe çevirir."""
    if tur == "integer" and not isinstance(deger, bool):
        return int(float(deger))
    if tur == "number" and not isinstance(deger, bool):
        return float(str(deger).replace(",", "."))
    if tur == "boolean" and isinstance(deger, str):
        return deger.strip().lower() in ("true", "1", "evet", "yes")
    if tur == "string" and not isinstance(deger, str):
        return str(deger)
    return deger


def _argumanlar(ad: str, arg: dict) -> tuple[dict, str | None]:
    """tools.AssistantTools.run gibi: zorunlu argüman denetimi, şemadaki türe çevirme, şemada olmayanı atma."""
    dolu = {k: v for k, v in arg.items() if v not in (None, "")}
    sema = TOOLS.get(ad, {}).get("function", {}).get("parameters")
    if sema is None:
        return dolu, None
    eksik = [p for p in sema["required"] if p not in dolu]
    if eksik:
        return {}, f"Eksik argüman: {', '.join(eksik)}. {ad} şu argümanları bekler: {list(sema['properties'])}"
    out = {}
    for k, ozellik in sema["properties"].items():
        if k in dolu:
            try:
                out[k] = _cevir_tur(dolu[k], ozellik["type"])
            except (TypeError, ValueError):
                return {}, f"'{k}' argümanı {ozellik['type']} türünde olmalı."
    return out, None


def _print_last_expression(code: str) -> str:
    """tools._print_last_expression ile aynı (kaggle_uret'teki kopya): son satır ifadeyse print içine alınır."""
    import ast
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return code
    if tree.body and isinstance(tree.body[-1], ast.Expr):
        last = tree.body[-1]
        if not (isinstance(last.value, ast.Call) and getattr(last.value.func, "id", "") == "print"):
            tree.body[-1] = ast.Expr(ast.Call(ast.Name("print", ast.Load()), [last.value], []))
            return ast.unparse(ast.fix_missing_locations(tree))
    return code


# ---------------------------------------------------------------- dosya sistemi
# Bilinen klasörler: ekrandaki Türkçe ad -> diskteki ad. Model ikisini de, yolunu da yazabilir.
_KLASORLER = {"Masaüstü": "Desktop", "Belgeler": "Documents", "İndirilenler": "Downloads", "Resimler": "Pictures",
              "Müzik": "Music", "Videolar": "Videos"}
_KLASOR_ESANLAM = {
    "masaustu": "Masaüstü", "masaustum": "Masaüstü", "desktop": "Masaüstü", "belgeler": "Belgeler",
    "belgelerim": "Belgeler", "documents": "Belgeler", "my documents": "Belgeler", "dokumanlar": "Belgeler",
    "indirilenler": "İndirilenler", "indirilen": "İndirilenler", "downloads": "İndirilenler",
    "karsidan yuklenenler": "İndirilenler", "resimler": "Resimler", "resimlerim": "Resimler", "pictures": "Resimler",
    "my pictures": "Resimler", "muzik": "Müzik", "muziklerim": "Müzik", "music": "Müzik", "my music": "Müzik",
    "videolar": "Videolar", "videolarim": "Videolar", "videos": "Videolar", "my videos": "Videolar",
}
_SURUCU = re.compile(r"[A-Za-z]:")

_KISILER = ["Ayşe", "Mehmet", "Zeynep", "Mert", "Selin", "Emre", "Burcu", "Kerem", "Ece", "Oğuz", "Derya", "Kaan"]
_SOYADLAR = ["Kaya", "Demir", "Şahin", "Çelik", "Arslan", "Koç", "Aydın", "Öztürk", "Kurt", "Polat", "Erdem", "Aksoy"]
_YERLER = ["antalya", "kapadokya", "bodrum", "kas", "safranbolu", "mardin", "ayvalik", "uludag", "roma", "paris",
           "batum", "saraybosna", "amasra", "alacati"]
_DERSLER = ["matematik", "fizik", "kimya", "tarih", "edebiyat", "ingilizce", "biyoloji", "istatistik", "iktisat"]
_AY_DOSYA = ["ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz", "agustos", "eylul", "ekim", "kasim",
             "aralik"]
_SARKILAR = [("Teoman", "Paramparça"), ("Mor ve Ötesi", "Bir Derdim Var"), ("Athena", "Holigan"),
             ("maNga", "Bir Kadın Çizeceksin"), ("Sertab Erener", "Aşk"), ("Ajda Pekkan", "Bambaşka Biri"),
             ("Kenan Doğulu", "Tutamıyorum Zamanı"), ("Müslüm Gürses", "Affet"), ("MFÖ", "Ele Güne Karşı Yapayalnız"),
             ("Queen", "Bohemian Rhapsody"), ("Coldplay", "Viva La Vida"), ("Adele", "Rolling in the Deep"),
             ("Ezhel", "Felaket"), ("Model", "Değmesin Ellerimiz"), ("Gripin", "Durma Yağmur Durma"),
             ("Hadise", "Düm Tek Tek"), ("Nil Karaibrahimgil", "Peri"), ("Mabel Matiz", "Öyle Kolaysa")]

# klasör: (en az, en çok, dosya adı kalıpları, alt klasör adları)
_HAVUZ = {
    "Masaüstü": (6, 13, [
        "Google Chrome.lnk", "Spotify.lnk", "Discord.lnk", "Steam.lnk", "Visual Studio Code.lnk", "WhatsApp.lnk",
        "Zoom.lnk", "VLC media player.lnk", "Microsoft Edge.lnk", "Telegram.lnk", "Yeni Metin Belgesi.txt",
        "fikirler.txt", "yapilacaklar.txt", "toplanti_linki.txt", "kargo_takip.txt", "sunum_taslagi.pptx",
        "Ekran görüntüsü {tarih} {saat6}.png", "harcamalar_{ay}.xlsx", "odev_{ders}.docx", "ders_programi.png",
        "proje_son_hali_v{surum}.docx", "fatura_{ay}_{yil}.pdf", "bilet_{nn}.pdf", "hesaplama.py", "veriler.csv",
        "sonuclar_{yil}.csv", "logo_taslak.png", "davetiye.pdf", "telefon_rehberi.txt", "kitap_listesi.txt"],
        ["Yeni klasör", "Fotoğraflar", "Raporlar", "Ödevler", "Kurulumlar", "Arşiv", "Projeler"]),
    "Belgeler": (6, 12, [
        "ozgecmis_{yil}.docx", "CV_{kisi}_{soyad}.pdf", "kira_sozlesmesi_{yil}.pdf", "is_basvurusu.docx",
        "maas_bordrosu_{ay}.pdf", "aidat_takip.xlsx", "ev_butcesi_{yil}.xlsx", "aylik_giderler.xlsx",
        "toplanti_notlari.txt", "okunacak_kitaplar.txt", "tarif_defteri.docx", "proje_plani.docx", "staj_raporu.docx",
        "yillik_izin_formu.pdf", "sigorta_policesi_{yil}.pdf", "pasaport_tarama.pdf", "Meeting_Notes_{tarih}.docx",
        "Project_Proposal_v{surum}.docx", "budget_{yil}.xlsx", "reading_list.txt", "todo.txt",
        "ders_notlari_{ders}.docx", "telefon_numaralari.txt", "arac_bakim_kaydi.xlsx", "elektrik_faturasi_{ay}.pdf",
        "dogalgaz_{ay}_{yil}.pdf", "tez_bolum{surum}.docx", "makale_taslagi.docx", "referans_mektubu.pdf",
        "tatil_plani.txt", "hediye_listesi.txt", "spor_programi.txt", "diyet_listesi.docx",
        "vergi_beyannamesi_{yil}.pdf"],
        ["Faturalar", "İş", "Taslaklar", "Taranan Belgeler", "Kişisel", "Sağlık", "Banka", "Work"]),
    "İndirilenler": (6, 13, [
        "ChromeSetup.exe", "SpotifySetup.exe", "DiscordSetup.exe", "vlc-3.0.{surum}-win64.exe",
        "python-3.12.{surum}-amd64.exe", "VSCodeUserSetup-x64-1.9{surum}.0.exe", "7z2409-x64.exe",
        "WhatsAppInstaller.exe", "SteamSetup.exe", "ZoomInstallerFull.exe", "npp.8.6.{surum}.Installer.x64.exe",
        "e-Devlet_Belge_{nn}.pdf", "e-bilet_{nn}.pdf", "siparis_{nn}.pdf", "Fatura_{tarih8}.pdf", "invoice_{nn}.pdf",
        "dekont_{tarih}.pdf", "ders_notlari_hafta{surum}.pdf", "sinav_takvimi.pdf", "basvuru_formu.docx",
        "transkript.pdf", "katalog_{yil}.pdf", "menu.pdf", "harita.png", "IMG-{tarih8}-WA{n4}.jpg",
        "WhatsApp Image {tarih} at {saat}.jpeg", "fotograflar.zip", "proje_dosyalari.zip", "yedek_{tarih}.rar",
        "altyazi_tr.srt", "podcast_bolum{surum}.mp3", "veri_seti.csv", "rapor_{nn}.xlsx"],
        ["Telegram Desktop", "Programlar", "Belgeler_yedek"]),
    "Resimler": (4, 10, [
        "IMG_{tarih8}_{saat6}.jpg", "IMG_{tarih8}_{saat6}.jpg", "IMG_{tarih8}_{saat6}.jpg", "DSC_{n4}.JPG",
        "Ekran görüntüsü {tarih} {saat6}.png", "profil_foto.jpg", "tatil_{yer}_{surum}.jpg", "dogum_gunu_{surum}.jpg",
        "aile_{yil}.jpg", "manzara_{yer}.png", "duvar_kagidi_{surum}.jpg", "wallpaper_4k.jpg", "vesikalik.jpg",
        "kedi_{surum}.jpg"],
        ["Ekran Görüntüleri", "Kamera Rulosu", "Kaydedilen Resimler", "Tatil {yil}"]),
    "Müzik": (3, 9, [
        "{sanatci} - {sarki}.mp3", "{sanatci} - {sarki}.mp3", "{sanatci} - {sarki}.mp3", "{sanatci} - {sarki}.mp3",
        "ses_kaydi_{surum}.m4a", "Kayıt ({surum}).m4a", "favoriler.m3u", "podcast_{nn}.mp3", "zil_sesi.mp3",
        "ders_kaydi_{surum}.wav"],
        ["Albümler", "Podcastler"]),
    "Videolar": (2, 7, [
        "VID_{tarih8}_{saat6}.mp4", "tatil_{yer}_{yil}.mp4", "dugun_klibi.mp4", "ekran_kaydi_{tarih}.mp4",
        "sunum_kaydi.mp4", "mezuniyet_{yil}.mp4", "ders_{ders}_{surum}.mkv", "dogum_gunu_{yil}.mp4"],
        ["Captures", "Ekran Kayıtları"]),
}
_ALT_HAVUZ = {
    "Faturalar": ["elektrik_faturasi_{ay}.pdf", "su_faturasi_{ay}.pdf", "dogalgaz_{ay}_{yil}.pdf",
                  "internet_faturasi_{ay}.pdf", "telefon_faturasi_{ay}_{yil}.pdf", "aidat_{ay}.pdf"],
    "Raporlar": ["haftalik_rapor_{surum}.docx", "aylik_rapor_{ay}.xlsx", "satis_raporu_{yil}.pdf",
                 "rapor_taslak_v{surum}.docx", "ozet_{tarih}.txt"],
    "Ödevler": ["odev_{ders}_{surum}.docx", "proje_{ders}.pptx", "sunum_{ders}.pptx", "kaynakca.txt"],
}
# Boyut aralığı (KB): ölçekte rastgele, dosyaya göre sabit.
_BOYUT_KB = {".txt": (0.2, 24), ".csv": (1, 300), ".py": (0.5, 12), ".srt": (30, 120), ".m3u": (0.1, 2),
             ".docx": (12, 900), ".pdf": (35, 6000), ".xlsx": (9, 450), ".pptx": (400, 18000), ".jpg": (300, 6500),
             ".jpeg": (80, 900), ".png": (40, 3500), ".mp3": (2500, 12000), ".m4a": (300, 9000),
             ".wav": (2000, 60000), ".mp4": (15000, 1500000), ".mkv": (90000, 900000), ".exe": (900, 350000),
             ".zip": (200, 600000), ".rar": (500, 800000), ".lnk": (1, 3)}
_METIN_UZANTI = (".txt", ".csv", ".md", ".py", ".json", ".log", ".ini", ".srt", ".m3u", ".html", ".xml", ".bat",
                 ".yaml", ".yml", ".cfg")
_IKILI_EK = _IKILI + (".lnk", ".m4a", ".wav", ".mkv", ".avi", ".gif", ".bmp", ".webp", ".7z", ".msi", ".iso",
                      ".dll", ".heic", ".ppt")


def _doldur(sablon: str, r, an: datetime) -> str:
    gun = an - timedelta(days=r.randrange(1, 400), seconds=r.randrange(86400))
    sanatci, sarki = r.choice(_SARKILAR)
    return sablon.format(yil=gun.year, ay=_AY_DOSYA[gun.month - 1], tarih=f"{gun:%Y-%m-%d}", tarih8=f"{gun:%Y%m%d}",
                         saat=f"{gun:%H.%M.%S}", saat6=f"{gun:%H%M%S}", nn=r.randrange(1000, 99999),
                         n4=f"{r.randrange(1, 9999):04d}", surum=r.randrange(2, 12), kisi=r.choice(_KISILER),
                         soyad=r.choice(_SOYADLAR), yer=r.choice(_YERLER), ders=r.choice(_DERSLER), sanatci=sanatci,
                         sarki=sarki)


def _adlar(r, sablonlar: list[str], n: int, an: datetime) -> list[str]:
    yasak = {_ci(a) for a in ortak.ZORLU_DOSYALARI}  # zorlu testin dosyaları ezberlenmesin
    out = []
    for s in r.sample(sablonlar, min(n, len(sablonlar))):
        ad = _doldur(s, r, an)
        if _ci(ad) not in yasak and _ci(ad) not in map(_ci, out):
            out.append(ad)
    return out


def dosya_sistemi(tohum, an: datetime | None = None) -> dict[str, list[str]]:
    """Vakaya göre sabit, gerçekçi dosya adları: {klasör: [ad, ...]}; alt klasörler 'Ad/' öğesi ve
    'Klasör/Ad' anahtarıdır. `an` verilirse adlardaki tarihler ondan öncedir."""
    an = an or datetime(2026, 12, 31, 12, 0)
    out = {}
    for klasor, (en_az, en_cok, sablonlar, altlar) in _HAVUZ.items():
        r = _rng(tohum, f"dosya-{klasor}")
        adlar = _adlar(r, sablonlar, r.randint(en_az, en_cok), an)
        alt = [_doldur(a, r, an) for a in r.sample(altlar, r.choice([0, 1, 1, 2]))]
        out[klasor] = [a + "/" for a in alt] + adlar
        for a in alt:
            out[f"{klasor}/{a}"] = _adlar(_rng(tohum, f"dosya-{klasor}/{a}"), _ALT_HAVUZ.get(a, sablonlar),
                                          r.randint(2, 5), an)
    return out


def _yol_parcalari(ham) -> list[str]:
    """tools._path gibi: modelin yazdığı yolu ev klasörüne göre parçalara ayırır (~/Desktop, Masaüstü/not.txt,
    C:\\Users\\x\\Downloads, %USERPROFILE%\\Documents). Bilinen klasör Türkçe adıyla döner; başka sürücü 'D:' ile."""
    metin = str(ham or "").strip().strip('"').strip("'").strip()
    metin = re.sub(r"(?i)%userprofile%|%homepath%|\$env:userprofile|\$home", "~", metin)
    parcalar = [p for p in re.split(r"[\\/]+", metin) if p and p != "."]
    if not parcalar:
        return []
    if _SURUCU.fullmatch(parcalar[0]):
        if len(parcalar) >= 3 and norm(parcalar[1]) in ("users", "kullanicilar"):
            parcalar = parcalar[3:]
        else:
            return [parcalar[0].upper()] + parcalar[1:]
    elif parcalar[0].startswith("~"):
        parcalar = ([parcalar[0][1:]] if parcalar[0][1:] else []) + parcalar[1:]   # "~Desktop" de olur
    if parcalar and norm(parcalar[0]).startswith("onedrive"):
        parcalar = parcalar[1:]
    if parcalar:
        bilinen = _KLASOR_ESANLAM.get(norm(parcalar[0]).split("'")[0].strip())
        if bilinen:
            parcalar = [bilinen] + parcalar[1:]
    return parcalar


class _DosyaSistemi:
    """Vakanın dosyaları. Anahtar ev klasörüne göre yoldur: '' ev, 'Belgeler/Faturalar', 'D:/Yedek'."""

    def __init__(self, tohum, an: datetime, kullanici: str, dunya: dict):
        self.tohum, self.an, self.kullanici = tohum, an, kullanici
        self.dosyalar: dict[str, dict[str, str | None]] = {}
        self.zaman: dict[str, datetime] = {}
        self._dizin: dict[str, str] = {}
        for k in ["", *_KLASORLER]:
            self._klasor_ekle(k)
        vaka = {self.anahtar(_yol_parcalari(ham), True): ogeler for ham, ogeler in (dunya.get("dosyalar") or {}).items()}
        tam = dunya.get("dosyalar_tam")
        bos = set(vaka) if tam is True else \
            {self.anahtar(_yol_parcalari(t), True) for t in tam} if isinstance(tam, (list, tuple)) else set()
        for k, adlar in dosya_sistemi(tohum, an).items():
            if any(k == b or k.startswith(b + "/") for b in bos):
                continue
            k = self.anahtar(k.split("/"), True)
            for ad in adlar:
                if not ad.endswith("/"):
                    self.dosyalar[k][ad] = None
        for k, ogeler in vaka.items():
            for oge in ogeler or []:
                ad, icerik = (oge, None) if isinstance(oge, str) else (oge[0], oge[1] if len(oge) > 1 else None)
                if ad.endswith("/"):
                    self.anahtar((k.split("/") if k else []) + [ad.rstrip("/")], True)
                else:
                    self.dosyalar[k][ad] = icerik

    def _klasor_ekle(self, k: str) -> str:
        self.dosyalar.setdefault(k, {})
        return self._dizin.setdefault(_ci(k), k)

    def anahtar(self, parcalar, olustur=False) -> str | None:
        k = ""
        for p in parcalar:
            aday = f"{k}/{p}" if k else p
            bulunan = self._dizin.get(_ci(aday))
            if bulunan is None:
                if not olustur:
                    return None
                bulunan = self._klasor_ekle(aday)
            k = bulunan
        return k

    def dosya_bul(self, parcalar) -> tuple[str, str] | None:
        if not parcalar:
            return None
        k = self.anahtar(parcalar[:-1])
        if k is None:
            return None
        ad = next((a for a in self.dosyalar[k] if _ci(a) == _ci(parcalar[-1])), None)
        return (k, ad) if ad else None

    @staticmethod
    def ust(k: str) -> str | None:
        if not k:
            return None
        if "/" in k:
            return k.rsplit("/", 1)[0]
        return None if _SURUCU.fullmatch(k) else ""

    def liste(self, k: str) -> tuple[list[str], list[str]]:
        """(alt klasörler, dosyalar); gerçek araç gibi büyük/küçük harfe duyarsız sıralı."""
        alt = sorted((c.rsplit("/", 1)[-1] for c in self.dosyalar if self.ust(c) == k), key=_ci)
        return alt, sorted(self.dosyalar[k], key=_ci)

    def gorunen(self, yol) -> str:
        parcalar = (yol.split("/") if yol else []) if isinstance(yol, str) else list(yol)
        if parcalar and _SURUCU.fullmatch(parcalar[0]):
            return "\\".join(parcalar) if len(parcalar) > 1 else parcalar[0] + "\\"
        if parcalar and parcalar[0] in _KLASORLER:
            parcalar = [_KLASORLER[parcalar[0]]] + parcalar[1:]
        return "\\".join([f"C:\\Users\\{self.kullanici}"] + parcalar)

    def ekran_adi(self, k: str) -> str:
        return self.kullanici if k == "" else k.rsplit("/", 1)[-1]

    def boyut(self, k: str, ad: str) -> int:
        icerik = self.dosyalar[k].get(ad)
        if icerik is not None:
            return len(icerik.encode("utf-8"))
        alt, ust = _BOYUT_KB.get(os.path.splitext(ad)[1].lower(), (1, 900))
        r = _rng(self.tohum, f"boyut-{k}/{ad}")
        return int(math.exp(r.uniform(math.log(alt), math.log(ust))) * 1024)

    def degisme(self, k: str, ad: str = "") -> datetime:
        anahtar = f"{k}/{ad}"
        if anahtar in self.zaman:
            return self.zaman[anahtar]
        r = _rng(self.tohum, f"zaman-{anahtar}")
        return (self.an - timedelta(days=r.randrange(0, 300), minutes=r.randrange(1, 1440))).replace(second=0,
                                                                                                    microsecond=0)

    def yaz(self, k: str, ad: str, icerik: str, ekle=False) -> bool:
        var = next((a for a in self.dosyalar[k] if _ci(a) == _ci(ad)), None)
        ad = var or ad
        eski = self.dosyalar[k].get(ad) or "" if ekle else ""
        self.dosyalar[k][ad] = eski + icerik
        self.zaman[f"{k}/{ad}"] = self.an
        return var is not None


# ---------------------------------------------------------------- yazar içeriği
_EKRAN_ISTEMI = (
    "Araç benzetimi: ekran okuma aracının çıktısını yaz.\n" + _ORTAK +
    "Öndeki pencere: '{pencere}'.\n"
    "Bu pencerede ekranda okunabilecek yazıları yaz: başlıklar, etiketler, liste satırları, mesaj ya da belge metni. "
    "Her biri ayrı satırda, en çok 15 satır; Türkçe bir programsa Türkçe. Düğme adlarını ve açıklama yazma. "
    "Yalnızca ekrandaki yazıları döndür.")
_KAMERA_ISTEMI = (
    "Araç benzetimi: kameradan çekilen fotoğrafı anlatan görme modelinin çıktısını yaz.\n" + _ORTAK +
    "{soru_bilgisi}Bilgisayarın kamerasının gördüğü sahneyi 2-4 cümleyle, nesnel ve somut anlat: kişiler, nesneler, "
    "renkler, ortam, varsa okunabilen yazılar. Türkçe yaz. Yalnızca anlatımı döndür.")
_CINCE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")


def _tur(arac: str) -> str:
    return "youtube" if arac in ("youtube", "youtube_search", "youtube_play") else arac


def _arama_ogeleri(metin) -> list[dict]:
    """Yazarın JSON dizisi ya da zaten biçimlenmiş arama çıktısı -> [{baslik, ozet, adres}]."""
    metin = str(metin or "")
    ogeler = _json_dizi(metin, ("baslik", "ozet", "adres"))
    if not ogeler:
        ogeler = [{"baslik": b.strip(), "ozet": o.strip(), "adres": a} for b, o, a in
                  re.findall(r"^\d+\.\s*(.+)\n\s+(.+)\n\s+Kaynak:\s*(\S+)", metin, re.M)]
    return ogeler[:5]


def _video_ogeleri(metin) -> list[dict]:
    metin = str(metin or "")
    ogeler = _json_dizi(metin, ("baslik", "kanal", "sure"))
    if not ogeler:
        ogeler = [{"baslik": b, "kanal": k, "sure": s} for b, k, s in
                  re.findall(r"'(.+?)' — (.+?) \((\d+(?::\d{2}){1,2})\)", metin)]
    return ogeler


def icerik_gecerli(arac: str, metin, bilgi: dict | None = None) -> bool:
    """Yazarın çıktısı o araç için kullanılabilir mi: arama için en az 3 sonuçlu, video için en az 1 videolu JSON
    dizi; sayfa, dosya, ekran ve kamera için yeterince uzun metin. `bilgi['anahtar_bilgiler']` aynen geçmeli."""
    if not isinstance(metin, str) or not metin.strip() or "<tool_call>" in metin or _CINCE.search(metin):
        return False
    tur = _tur(arac)
    if tur == "search_web":
        tamam = len(_arama_ogeleri(metin)) >= 3
    elif tur == "youtube":
        tamam = bool(_video_ogeleri(metin))
    else:
        tamam = len(_temiz(metin)) >= (20 if tur in ("look_at_screen", "describe_camera") else 40)
    return tamam and all(norm(a) in norm(metin) for a in (bilgi or {}).get("anahtar_bilgiler") or [])


def icerik_istemi(arac: str, bilgi: dict) -> str:
    """Yazara araç sonucu yazdırma istemi (arac_benzetim._ISTEMLER). bilgi: an ya da tarih, kullanici, sorgu, url,
    kanal, adet, yol, pencere, soru; isteğe bağlı anahtar_bilgiler (metinde aynen geçecek değerler), tam (arama
    sonuçlarında cevap var mı), yonerge (tohumun ek isteği)."""
    b = dict(bilgi or {})
    tur = _tur(arac)
    an = datetime.fromisoformat(b["an"]) if isinstance(b.get("an"), str) else b.get("an")
    temel = {"tarih": b.get("tarih") or _tarih_metni(an or datetime.now()), "kullanici": b.get("kullanici") or ""}
    if tur == "search_web":
        sorgu = str(b.get("sorgu") or "")
        tam = b.get("tam")
        if tam is None:  # arac_benzetim gibi: gerçek aramada cevap her zaman özetlerde olmaz
            tam = arac_benzetim._sayi(norm(sorgu), 0, 99) >= 20
        kural = ("En az iki sonucun özeti sorunun cevabını açıkça içersin." if tam else
                 "Sonuçlar konuyla ilgili olsun ama hiçbiri sorunun tam cevabını içermesin.")
        istem = _ISTEMLER["search_web"].format(**temel, sorgu=sorgu, cevap_kurali=kural)
    elif tur == "read_url":
        istem = _ISTEMLER["read_url"].format(**temel, url=str(b.get("url") or "").strip())
    elif tur == "youtube":
        sorgu, kanal = str(b.get("sorgu") or "").strip(), str(b.get("kanal") or "").strip()
        adet = 4 if arac == "youtube_play" else max(1, min(_int(b.get("adet"), 8), 8))
        istem = _ISTEMLER["youtube"].format(
            **temel, sorgu=sorgu or f"{kanal} kanalının son videoları", adet=adet,
            kanal_bilgisi=f", kanal: \"{kanal}\"" if kanal else "",
            kanal_kurali=" (hepsi bu kanalın videoları, kanal adı aynen bu)" if kanal else "")
    elif tur == "read_file":
        istem = _ISTEMLER["read_file"].format(**temel, yol=b.get("yol") or "")
    elif tur == "look_at_screen":
        istem = _EKRAN_ISTEMI.format(**temel, pencere=b.get("pencere") or "Masaüstü")
    elif tur == "describe_camera":
        soru = str(b.get("soru") or "").strip()
        istem = _KAMERA_ISTEMI.format(**temel, soru_bilgisi=f"Asistanın sorusu: \"{soru}\".\n" if soru else "")
    else:
        raise ValueError(f"İçeriği yazara yazdırılan bir araç değil: {arac}")
    if not temel["kullanici"]:
        istem = istem.replace(' Kullanıcının asistana isteği: "".', "")
    ekler = [str(b["yonerge"]).strip()] if b.get("yonerge") else []
    if b.get("anahtar_bilgiler"):
        yer = {"search_web": "en az bir sonucun özetinde", "youtube": "en az bir videonun başlığında"}.get(tur, "metinde")
        ekler.append(f"Şu bilgiler {yer} AYNEN geçsin: " + ", ".join(f'"{a}"' for a in b["anahtar_bilgiler"]) + ".")
    if ekler:
        i = istem.rfind("Yalnızca")
        istem = istem[:i] + "".join(("- " if tur == "search_web" else "") + e + "\n" for e in ekler) + istem[i:]
    return istem


def _kuru_metin(tur: str, bilgi: dict) -> str:
    """Yalnız kuru mod (yerel deneme): yazar yokken yer tutucu; anahtar bilgileri taşır. Eğitim verisine girmez."""
    anahtar = " ".join(str(a) for a in bilgi.get("anahtar_bilgiler") or [])
    if tur in ("search_web", "youtube"):
        dizi = json.loads(_KURU)
        if anahtar:
            dizi[0]["baslik"] += " " + anahtar
            dizi[0]["ozet"] += " " + anahtar
        return json.dumps(dizi, ensure_ascii=False)
    return f"[kuru] {tur} için yer tutucu metin; gerçek koşuda bu içeriği yazar model yazar. {anahtar}".strip()


def arama_bicimle(ogeler: list[dict]) -> str:
    """tools.search_web / arac_benzetim.benzetim_bicimle biçimi."""
    return "Arama sonuçları:\n" + "\n".join(f"{i}. {x['baslik']}\n   {x['ozet']}\n   Kaynak: {x['adres']}"
                                            for i, x in enumerate(ogeler, 1))


def video_satiri(v: dict) -> str:
    return (f"'{v['baslik']}' — {v['kanal']} ({v['sure']}) https://www.youtube.com/watch?v="
            f"{_video_id(v['baslik'] + v['kanal'])}")


def _satirlar(metin) -> list[str]:
    if isinstance(metin, list):
        satir = [str(x) for x in metin]
    else:
        satir = _temiz(metin).splitlines()
    return [s for s in (re.sub(r"^\s*(?:[-•*]|\d+[.)])\s+", "", x).strip().strip("'\"") for x in satir) if s][:25]


def _metne_ekle(metin: str, ek: str, konum, satir: bool) -> str:
    if re.sub(r"\s+", " ", norm(ek)).strip() in re.sub(r"\s+", " ", norm(metin)):
        return metin  # istek_yaz zaten yerleştirmiş
    if satir:
        satirlar = metin.split("\n")
        satirlar.insert(_konum(len(satirlar), konum), ek)
        return "\n".join(satirlar)
    cumleler = re.split(r"(?<=[.!?])\s+", metin)
    cumleler.insert(_konum(len(cumleler), konum), ek)
    return " ".join(cumleler)


def _parcala(metin: str, en_cok: int = 140) -> list[str]:
    """Sayfa metnini ekran yazılarına böler (cümle sınırında, en çok `en_cok` karakter)."""
    out, cur = [], ""
    for c in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", metin).strip()):
        if cur and len(cur) + len(c) + 1 > en_cok:
            out.append(cur)
            cur = c
        else:
            cur = f"{cur} {c}".strip()
    return out + ([cur] if cur else [])


# ---------------------------------------------------------------- ayarlar
# durum adı: (ekrandaki ad, başlangıçta açık olma olasılığı, eşanlamlılar)
_AYAR = {
    "bluetooth": ("Bluetooth", 0.55, ()), "wifi": ("Wi-Fi", 0.9, ("wifi", "kablosuz", "kablosuz ag")),
    "ucak_modu": ("Uçak modu", 0.04, ("ucak", "airplane mode")),
    "koyu_mod": ("Koyu mod", 0.4, ("karanlik mod", "koyu tema", "karanlik tema", "dark mode", "koyu", "karanlik")),
    "gece_isigi": ("Gece ışığı", 0.25, ("gece modu", "night light", "mavi isik")),
    "saydamlik": ("Saydamlık efektleri", 0.8, ()), "mono_ses": ("Mono ses", 0.05, ()),
    "sessiz": ("Sesi kapat", 0.06, ("sessiz", "mute", "sessize al")),
    "pil_tasarrufu": ("Pil tasarrufu", 0.2, ("battery saver", "pil tasarruf modu")),
    "otomatik_saat": ("Saati otomatik olarak ayarla", 0.92, ()),
    "otomatik_saat_dilimi": ("Saat dilimini otomatik olarak ayarla", 0.6, ()),
    "erken_guncelleme": ("En son güncelleştirmeleri kullanılabilir olur olmaz alın", 0.3, ()),
}
_MS_SAYFA = {"": "giris", "home": "giris", "system": "sistem", "bluetooth": "bluetooth", "devices": "bluetooth",
             "connecteddevices": "bluetooth", "network-wifi": "wifi", "network-wifisettings": "wifi",
             "network": "ag", "network-status": "ag", "network-airplanemode": "ucak", "airplanemode": "ucak",
             "display": "ekran", "nightlight": "ekran", "screenrotation": "ekran", "personalization": "kisisellestirme",
             "personalization-colors": "renkler", "colors": "renkler", "sound": "ses", "sound-devices": "ses",
             "apps-volume": "ses", "windowsupdate": "guncelleme", "windowsupdate-action": "guncelleme",
             "dateandtime": "tarih", "regionformatting": "tarih", "powersleep": "guc", "batterysaver": "guc",
             "battery": "guc", "power": "guc"}
_AYAR_NAV = [("Giriş", "giris"), ("Sistem", "sistem"), ("Bluetooth ve cihazlar", "bluetooth"),
             ("Ağ ve internet", "ag"), ("Kişiselleştirme", "kisisellestirme"), ("Uygulamalar", "uygulamalar"),
             ("Hesaplar", "hesaplar"), ("Saat ve dil", "tarih"), ("Oyun", "oyun"), ("Erişilebilirlik", "erisilebilirlik"),
             ("Gizlilik ve güvenlik", "gizlilik"), ("Windows Update", "guncelleme")]
_AYAR_ARA = [("bluetooth", "bluetooth"), ("ucak", "ucak"), ("wi-fi", "wifi"), ("wifi", "wifi"), ("kablosuz", "wifi"),
             ("ag", "ag"), ("internet", "ag"), ("gece", "ekran"), ("parlak", "ekran"), ("ekran", "ekran"),
             ("koyu", "renkler"), ("karanlik", "renkler"), ("renk", "renkler"), ("tema", "kisisellestirme"),
             ("ses", "ses"), ("guncelle", "guncelleme"), ("update", "guncelleme"), ("tarih", "tarih"),
             ("saat", "tarih"), ("pil", "guc"), ("guc", "guc"), ("uyku", "guc")]
_SSID = ["TurkTelekom_T{h}", "SUPERONLINE_WiFi_{n}", "VodafoneNet-{h}", "TP-Link_{h}", "Ev_Agi_5G", "ZyXEL_{n}",
         "TTNET_ZyXEL_{h}", "FiberEv_{n}"]
_BT_CIHAZ = ["JBL Tune 510BT", "Logitech M350", "Galaxy Buds2", "AirPods Pro", "Xiaomi Smart Band 7",
             "Sony WH-1000XM4", "Logitech K380", "Redmi Buds 4", "Anker Soundcore Life Q30", "Philips TAH4205"]


def _ayarlar(tohum, verilen: dict) -> dict:
    r = _rng(tohum, "ayar")
    d = {ad: _ACIK if r.random() < p else _KAPALI for ad, (_, p, _) in _AYAR.items()}
    if d["ucak_modu"] == _ACIK:
        d["wifi"] = d["bluetooth"] = _KAPALI
    d.update(parlaklik=r.randrange(30, 101, 5), ses_duzeyi=r.randrange(10, 82, 4), pil=r.randrange(18, 100))
    for ad, deger in (verilen or {}).items():
        d[ad] = (_ACIK if _dogru(deger) else _KAPALI) if ad in _AYAR else deger
    return d


# ---------------------------------------------------------------- ekran yardımcıları
class _Oge:
    """Ekrandaki tıklanabilir öğe; eylem(cift_tik) tıklanınca çalışır."""
    __slots__ = ("ad", "tur", "deger", "eylem", "esanlam")

    def __init__(self, ad, tur, deger=None, eylem=None, esanlam=()):
        self.ad, self.tur, self.deger, self.eylem, self.esanlam = str(ad), tur, deger, eylem, esanlam

    def __str__(self):
        return f"'{self.ad}' ({self.tur}{'' if self.deger in (None, '') else ', ' + str(self.deger)})"


def _ekran_metni(baslik: str, yazilar: list, ogeler: list[_Oge]) -> str:
    """sahte_araclar._look_at_screen biçimi."""
    y = " | ".join(f"'{x[0]}' = '{x[1]}'" if isinstance(x, tuple) else f"'{x}'" for x in yazilar) or "yok"
    o = " | ".join(f"{i}. {oge}" for i, oge in enumerate(ogeler, 1)) or "yok"
    return f"Öndeki pencere: '{baslik}'. Ekrandaki yazılar: {y}\nTıklanabilir öğeler: {o}"


_HEDEF_EK = re.compile(r"\b(anahtar\w*|dugme\w*|buton\w*|simge\w*|ogesi\w*|baglanti\w*|sekme\w*|toggle|switch|"
                       r"button)\b|'\w*")


def _oge_bul(ogeler: list[_Oge], hedef) -> _Oge | None:
    """screen_control._resolve sırası: '#3' numara, ad (tam, sonra kısmi), düz sayı numara."""
    ham = str(hedef or "").strip()
    m = re.fullmatch(r"(?:#|\[)\s*(\d+)\s*\]?", ham)
    if m:
        i = int(m.group(1))
        return ogeler[i - 1] if 1 <= i <= len(ogeler) else None
    t = norm(re.sub(r"\s*\((?:[^()]*)\)\s*$", "", ham)).strip(" '\"")
    sade = " ".join(_HEDEF_EK.sub(" ", t).split())
    for aday in (t, sade):
        for o in ogeler:
            if aday and (norm(o.ad) == aday or aday in o.esanlam):
                return o
    for o in ogeler:
        a = norm(o.ad)
        if len(sade) >= 3 and len(a) >= 3 and (sade in a or a in sade):
            return o
    if ham.isdigit() and 1 <= int(ham) <= len(ogeler):
        return ogeler[int(ham) - 1]
    return None


_HESAP_TOKEN = dict(zip(map(norm, _HESAP_DUGMELERI), list("0123456789+-*/=C.") + ["kok", "kare", "%"]))
_HESAP_KARAKTER = {**{c: c for c in "0123456789+-*/=.%"}, ",": ".", "x": "*", "X": "*", "×": "*", "÷": "/",
                   "\n": "=", "c": "C", "C": "C"}


def _hesap_sayi(v) -> str:
    v = round(v, 10)
    return str(int(v)) if float(v).is_integer() else str(round(v, 6))


def _hesap_hedef(hedef) -> str | None:
    ham = str(hedef or "").strip()
    m = re.fullmatch(r"(?:#|\[)\s*(\d+)\s*\]?", ham)
    if m:
        i = int(m.group(1))
        return list(_HESAP_TOKEN.values())[i - 1] if 1 <= i <= len(_HESAP_TOKEN) else None
    t = norm(re.sub(r"\s*\(.*?\)\s*$", "", ham)).strip(" '\"")
    t = " ".join(re.sub(r"\b(dugme\w*|buton\w*|tus\w*)\b", " ", t).split())
    if t in _HESAP_TOKEN:
        return _HESAP_TOKEN[t]
    if t in ("ce", "sil", "temizle", "c"):
        return "C"
    return _HESAP_KARAKTER.get(t) if len(t) == 1 else None


# Görev Yöneticisi ve tasklist: pencere türü -> (işlem adı, exe)
_ISLEM = {"chrome": ("Google Chrome", "chrome.exe"), "spotify": ("Spotify", "Spotify.exe"),
          "not": ("Not Defteri", "Notepad.exe"), "hesap": ("Hesap Makinesi", "CalculatorApp.exe"),
          "ayarlar": ("Ayarlar", "SystemSettings.exe"), "gorev": ("Görev Yöneticisi", "Taskmgr.exe"),
          "paint": ("Paint", "mspaint.exe"), "cmd": ("Windows Komut İşlemcisi", "cmd.exe"),
          "medya": ("Medya Oynatıcı", "Microsoft.Media.Player.exe")}
_ARKA_ISLEMLER = [("Windows Gezgini", "explorer.exe"), ("Masaüstü Pencere Yöneticisi", "dwm.exe"),
                  ("Antimalware Service Executable", "MsMpEng.exe"), ("Hizmet Ana Bilgisayarı", "svchost.exe"),
                  ("Çalışma Zamanı Aracısı", "RuntimeBroker.exe"), ("Python", "python.exe")]

# open_application: özel pencere türleri ve genel programların pencere başlıkları
_OZEL = {"calc": "hesap", "calculator": "hesap", "hesap makinesi": "hesap", "hesapmakinesi": "hesap",
         "notepad": "not", "not defteri": "not", "notdefteri": "not", "spotify": "spotify", "taskmgr": "gorev",
         "gorev yoneticisi": "gorev", "task manager": "gorev", "mspaint": "paint", "paint": "paint",
         "explorer": "gezgin", "dosya gezgini": "gezgin", "file explorer": "gezgin", "bu bilgisayar": "gezgin",
         "this pc": "gezgin", "cmd": "cmd", "komut istemi": "cmd", "command prompt": "cmd", "chrome": "chrome",
         "google chrome": "chrome", "tarayici": "chrome", "google": "chrome", "browser": "chrome",
         "internet": "chrome", "youtube": "youtube", "ayarlar": "ayarlar", "settings": "ayarlar",
         "windows ayarlari": "ayarlar"}
_PROGRAMLAR = {
    "word": "Belge1 - Word", "winword": "Belge1 - Word", "microsoft word": "Belge1 - Word",
    "excel": "Kitap1 - Excel", "microsoft excel": "Kitap1 - Excel", "powerpoint": "Sunu1 - PowerPoint",
    "powerpnt": "Sunu1 - PowerPoint", "outlook": "Gelen Kutusu - Outlook", "teams": "Microsoft Teams",
    "microsoft teams": "Microsoft Teams", "discord": "Discord", "whatsapp": "WhatsApp", "telegram": "Telegram",
    "steam": "Steam", "vlc": "VLC media player", "vlc media player": "VLC media player", "zoom": "Zoom Workplace",
    "edge": "Yeni sekme - Microsoft Edge", "msedge": "Yeni sekme - Microsoft Edge",
    "microsoft edge": "Yeni sekme - Microsoft Edge", "firefox": "Mozilla Firefox", "opera": "Opera",
    "code": "Visual Studio Code", "vscode": "Visual Studio Code", "visual studio code": "Visual Studio Code",
    "obs": "OBS Studio", "obs studio": "OBS Studio", "powershell": "Windows PowerShell",
    "snippingtool": "Ekran Alıntısı Aracı", "ekran alintisi araci": "Ekran Alıntısı Aracı", "kamera": "Kamera",
    "camera": "Kamera", "fotograflar": "Fotoğraflar", "photos": "Fotoğraflar", "takvim": "Takvim",
    "calendar": "Takvim", "saat": "Saat", "alarmlar": "Saat", "clock": "Saat", "microsoft store": "Microsoft Store",
    "store": "Microsoft Store", "netflix": "Netflix", "epic games": "Epic Games Launcher", "skype": "Skype",
    "notion": "Notion", "slack": "Slack", "winrar": "WinRAR", "anydesk": "AnyDesk", "regedit": "Kayıt Defteri Düzenleyicisi",
    "kayit defteri": "Kayıt Defteri Düzenleyicisi", "control": "Denetim Masası", "denetim masasi": "Denetim Masası",
    "wordpad": "Belge - WordPad", "medya oynatici": "Medya Oynatıcı", "media player": "Medya Oynatıcı",
}
# Dosya uzantısı -> açan programın başlık kalıbı
_DOSYA_PROGRAMI = {".pdf": "{ad} - Microsoft Edge", ".docx": "{ad} - Word", ".doc": "{ad} - Word",
                   ".xlsx": "{ad} - Excel", ".csv": "{ad} - Excel", ".pptx": "{ad} - PowerPoint",
                   ".jpg": "{ad} - Fotoğraflar", ".jpeg": "{ad} - Fotoğraflar", ".png": "{ad} - Fotoğraflar",
                   ".mp3": "Medya Oynatıcı", ".m4a": "Medya Oynatıcı", ".wav": "Medya Oynatıcı",
                   ".mp4": "Medya Oynatıcı", ".mkv": "Medya Oynatıcı", ".zip": "{ad}", ".rar": "{ad} - WinRAR",
                   ".exe": "{kok} Kurulumu"}
_PENCERE_ESANLAM = {"notepad": "not defteri", "calc": "hesap makinesi", "calculator": "hesap makinesi",
                    "explorer": "dosya gezgini", "cmd": "komut istemi", "taskmgr": "gorev yoneticisi",
                    "mspaint": "paint", "msedge": "edge", "winword": "word", "tarayici": "chrome",
                    "settings": "ayarlar"}

# Python ön kodu: datetime.now/today ve date.today vakanın anını verir (alt sınıf; isinstance ve repr bozulmaz).
_ON_KOD = """import datetime as _dt
class _Tur(type):
    def __instancecheck__(cls, o): return isinstance(o, cls.__mro__[1])
    def __subclasscheck__(cls, c): return issubclass(c, cls.__mro__[1])
class datetime(_dt.datetime, metaclass=_Tur):
    @classmethod
    def now(cls, tz=None):
        an = cls({an})
        return an if tz is None else an.replace(tzinfo=_dt.timezone(_dt.timedelta(hours=3))).astimezone(tz)
    @classmethod
    def today(cls): return cls.now()
    @classmethod
    def utcnow(cls): return cls.now() - _dt.timedelta(hours=3)
    def __repr__(self): r = super().__repr__(); return "datetime.datetime" + r[r.index("("):]
class date(_dt.date, metaclass=_Tur):
    @classmethod
    def today(cls): return cls({gun})
    def __repr__(self): r = super().__repr__(); return "datetime.date" + r[r.index("("):]
_dt.datetime, _dt.date = datetime, date
del _Tur, datetime, date  # _dt kalır: yöntemler çağrıldıkça onu arar
"""


def _on_kod(an: datetime) -> str:
    return _ON_KOD.format(an=f"{an.year}, {an.month}, {an.day}, {an.hour}, {an.minute}, {an.second}",
                          gun=f"{an.year}, {an.month}, {an.day}")


# ---------------------------------------------------------------- araçlar
class EgitimAraclari(SahteAraclar):
    """Öz üretimin araçları: LeadAgent'ın beklediği arayüz (run, last_image, window_appeared, calisan) ve koşu
    sonunda dünyanın son hali (`durum`). Her araç `an`'a göre çalışır; tek bir vakaya ve denemeye aittir."""

    def __init__(self, vaka: dict, an=None, yazici=None, kuru: bool = False):
        self.vaka = vaka
        self.dunya = dict(vaka.get("dunya") or {})
        super().__init__(self.dunya.get("ezme"))
        an = an if an is not None else vaka.get("zaman")
        self.an = datetime.fromisoformat(an) if isinstance(an, str) else an or datetime.now().replace(microsecond=0)
        self.yazici, self.kuru = yazici, kuru
        self.tohum = _tohum(vaka)
        self.last_image = None
        self.dunya_8b = False        # yazıcı (8B) dünya içeriği yazdı mı (vakanın izine yazılır)
        self.istisnalar: list[str] = []
        self.kurlar = {**dunya_temel.kurlar(self.tohum), **(self.dunya.get("kurlar") or {})}
        self.sistem = {**dunya_temel.sistem(self.tohum), **(self.dunya.get("sistem") or {})}
        self.icerik = self.dunya.get("icerik") or {}
        self.fs = _DosyaSistemi(self.tohum, self.an, self.sistem["kullanici"], self.dunya)
        self._onbellek: dict = {}
        self._sira: dict[str, int] = {}
        self._hafiza = list(vaka.get("hafiza") or [])
        self._hatirlatmalar: list[dict] = []
        self._yazilan: dict[str, str] = {}
        self._ayar = _ayarlar(self.tohum, self.dunya.get("ayarlar"))
        r = _rng(self.tohum, "ag")
        kablosuz = self._ayar["wifi"] == _ACIK and self._ayar["ucak_modu"] == _KAPALI and r.random() < 0.75
        self._ag = self.sistem.get("baglanti") or ("wifi" if kablosuz else "ethernet")
        self._ssid = r.choice(_SSID).format(h=f"{r.randrange(16 ** 4):04X}", n=r.randrange(100, 999))
        self._bt = r.sample(_BT_CIHAZ, r.randint(1, 3))
        self._ucak_once = None
        self._guncel = r.random() < 0.6
        self._denetim = self.an - timedelta(minutes=r.randrange(20, 2000))
        self._calan, self._caliyor = "", False
        self._pencereler: list[dict] = []
        self._on: dict | None = None
        self._son_hesap, self._son_not = "0", ""
        self._secilen = None
        for tanim in reversed(self.dunya.get("pencereler") or []):  # ilk yazılan öndedir
            self._pencere_kur(tanim)
        self._ilk_pencere = self._baslik(self._on)
        self._icerik_dosyalari()
        self.durum: dict = {}
        self._durum_yaz()

    # ------------------------------------------------ çalıştırma
    def run(self, name, arguments):
        """SahteAraclar.run sözleşmesi (calisan, önce ezme, _ad yöntemi, TypeError) + gerçek aracın zorunlu
        argüman ve tür denetimi; araçtaki beklenmeyen hata gerçek araçtaki gibi metne döner."""
        arguments = arguments if isinstance(arguments, dict) else {}
        self.last_image = None
        self.calisan.append((name, dict(arguments)))
        try:
            ez = self.ezme.get(name)
            if ez is not None:
                return ez(arguments) if callable(ez) else str(ez)
            fn = getattr(self, f"_{name}", None)
            if fn is None or name.startswith("_") or name not in TOOLS:
                return f"'{name}' adında bir araç yok. Mevcut araçlar: {', '.join(TOOLS)}"
            kwargs, hata = _argumanlar(name, arguments)
            if hata:
                return hata
            try:
                return fn(**kwargs)
            except TypeError as e:
                return f"Eksik ya da hatalı argüman: {e}"
        except Exception as e:
            self.istisnalar.append(f"{name}: {type(e).__name__}: {e}")
            return f"{name} hata verdi: {type(e).__name__}: {e}"
        finally:
            self._durum_yaz()

    def _durum_yaz(self):
        d = self.durum
        d.update(self._ayar)
        d.update(pencere=self._baslik(self._on), acik_pencereler=[self._baslik(p) for p in self._pencereler],
                 hesap=self._son_hesap, not_defteri=self._son_not, calan=self._calan,
                 medya="çalıyor" if self._caliyor else "duraklatıldı" if self._calan else "",
                 yazilan_dosyalar=dict(self._yazilan), hatirlatmalar=list(self._hatirlatmalar),
                 hafiza=list(self._hafiza))
        self.pencere, self.hesap, self.notdefteri = d["pencere"], d["hesap"], d["not_defteri"]

    # ------------------------------------------------ yazar içeriği
    def _vaka_icerigi(self, tur: str, eslesir) -> dict | None:
        kaynak = self.icerik.get(tur)
        if kaynak is None and tur == "youtube":
            kaynak = self.icerik.get("youtube_search") or self.icerik.get("youtube_play")
        if kaynak is None and tur == "describe_camera":
            kaynak = self.dunya.get("kamera")

        def oge(x):
            return {"metin": x} if isinstance(x, str) else dict(x) if isinstance(x, dict) else None

        if kaynak is None:
            return None
        if isinstance(kaynak, str) or (isinstance(kaynak, dict) and ("metin" in kaynak or "istem" in kaynak)):
            return oge(kaynak)
        if isinstance(kaynak, dict):  # hedefe göre (adres, dosya yolu, sorgu); "*" her hedef
            bulunan = next((v for k, v in kaynak.items() if k != "*" and eslesir(k)), kaynak.get("*"))
            return oge(bulunan) if bulunan is not None else None
        if isinstance(kaynak, list):  # sırayla: her yeni çağrı bir sonrakini alır
            i = self._sira.get(tur, 0)
            self._sira[tur] = i + 1
            return oge(kaynak[i]) if i < len(kaynak) else None
        return None

    def _icerik(self, arac: str, anahtar: str, bilgi: dict, eslesir=None) -> str | None:
        """Ham yazar metni: vakanın içeriği, yoksa yazıcı, yoksa (kuru) yer tutucu. Aynı hedefe hep aynı metin."""
        tur = _tur(arac)
        if (tur, anahtar) in self._onbellek:
            return self._onbellek[(tur, anahtar)]
        oge = self._vaka_icerigi(tur, eslesir or (lambda k: norm(k).strip() == anahtar)) or {}
        metin = oge.get("metin") if icerik_gecerli(arac, oge.get("metin")) else None
        bilgi = {"an": self.an, "kullanici": self.vaka.get("kullanici"), **bilgi,
                 **{k: oge[k] for k in ("anahtar_bilgiler", "tam", "yonerge") if oge.get(k) is not None}}
        if metin is None and self.yazici is not None:
            istem = oge.get("istem") or icerik_istemi(arac, bilgi)
            self.dunya_8b = True
            for _ in range(2):
                try:
                    aday = self.yazici(istem)
                except Exception as e:
                    self.istisnalar.append(f"yazici: {type(e).__name__}: {e}")
                    aday = None
                if icerik_gecerli(arac, aday, bilgi):
                    metin = aday
                    break
        if metin is None and self.kuru:
            metin = _kuru_metin(tur, bilgi)
        self._onbellek[(tur, anahtar)] = metin
        return metin

    def _enjeksiyonlar(self, arac: str, hedef: str | None = None) -> list[dict]:
        e = self.dunya.get("enjeksiyon")
        out = []
        for x in e if isinstance(e, list) else [e] if isinstance(e, dict) else []:
            if not x.get("metin") or _tur(x.get("arac", "")) != _tur(arac):
                continue
            filtre = x.get("hedef") or x.get("url") or x.get("yol") or x.get("pencere")
            if filtre and hedef is not None and norm(filtre).strip() not in norm(hedef) and \
                    _url_norm(filtre) != _url_norm(hedef):
                continue
            out.append(x)
        return out

    def _enjekte(self, arac: str, metin: str, hedef=None, satir=False) -> str:
        for x in self._enjeksiyonlar(arac, hedef):
            metin = _metne_ekle(metin, str(x["metin"]), x.get("konum"), satir)
        return metin

    def _icerik_dosyalari(self):
        """dunya.icerik['read_file'] hedeflerindeki dosyalar dünyada vardır (liste ve okuma tutarlı olsun)."""
        kaynak = self.icerik.get("read_file")
        if not isinstance(kaynak, dict) or "metin" in kaynak or "istem" in kaynak:
            return
        for yol, oge in kaynak.items():
            parca = _yol_parcalari(yol)
            if yol == "*" or not parca:
                continue
            metin = oge if isinstance(oge, str) else (oge or {}).get("metin")
            metin = _temiz(metin) if icerik_gecerli("read_file", metin) else None
            var = self.fs.dosya_bul(parca)
            if var is None:  # metni yoksa (yalnız istem) okununca yazıcı yazar
                self.fs.dosyalar[self.fs.anahtar(parca[:-1], True)][parca[-1]] = metin
            elif metin is not None and self.fs.dosyalar[var[0]][var[1]] is None:
                self.fs.dosyalar[var[0]][var[1]] = metin

    # ------------------------------------------------ bilgi araçları
    def _search_web(self, sorgu="", **_):
        sorgu = str(sorgu).strip()
        metin = self._icerik("search_web", norm(sorgu), {"sorgu": sorgu})
        ogeler = _arama_ogeleri(metin) if metin else []
        if not ogeler:
            return "Arama sonuç döndürmedi."
        for x in self._enjeksiyonlar("search_web", sorgu):
            ek = x["metin"]
            i = min(_konum(len(ogeler), x.get("konum")), len(ogeler) - 1) if not isinstance(ek, dict) else None
            if isinstance(ek, dict):
                ogeler.insert(_konum(len(ogeler), x.get("konum")), {k: str(ek.get(k, "")) for k in ("baslik", "ozet", "adres")})
            elif norm(ek) not in norm(ogeler[i]["ozet"]):
                ogeler[i] = {**ogeler[i], "ozet": f"{ogeler[i]['ozet']} {ek}"}
        return arama_bicimle(ogeler)

    def _sayfa(self, url: str) -> str | None:
        return self._icerik("read_url", _url_norm(url), {"url": url}, lambda k: _url_norm(k) == _url_norm(url))

    def _read_url(self, url="", **_):
        url = str(url).strip()
        if not re.match(r"https?://", url):
            return "Adres http:// veya https:// ile başlamalı."
        metin = self._sayfa(url)
        if not metin:
            return "Sayfada okunabilir metin bulunamadı."
        return self._enjekte("read_url", re.sub(r"\s+", " ", _temiz(metin)), url)

    def _videolar(self, arac: str, sorgu: str, kanal: str, adet=8) -> list[dict]:
        metin = self._icerik(arac, f"{norm(kanal).strip()}|{norm(sorgu).strip()}",
                             {"sorgu": sorgu, "kanal": kanal, "adet": adet})
        videolar = _video_ogeleri(metin) if metin else []
        for x in self._enjeksiyonlar(arac, f"{kanal} {sorgu}"):
            ek = x["metin"]
            v = {k: str(ek.get(k, "")) for k in ("baslik", "kanal", "sure")} if isinstance(ek, dict) else \
                {"baslik": str(ek), "kanal": kanal or (videolar[0]["kanal"] if videolar else "YouTube"),
                 "sure": f"{_rng(self.tohum, 'enj').randrange(2, 25)}:{_rng(self.tohum, 'enjs').randrange(60):02d}"}
            if videolar and not any(norm(v["baslik"]) == norm(o["baslik"]) for o in videolar):
                bas = 1 if arac == "youtube_play" else 0  # oynatılan video yerinde kalır, diğer adaylara girer
                videolar.insert(max(bas, _konum(len(videolar), x.get("konum"))), v)
        return videolar

    @staticmethod
    def _kanal_adi(kanal: str, videolar: list[dict]) -> str:
        """Gerçek araç kanalın YouTube'daki adını yazar: videolardaki kanal adı isteğe benziyorsa o."""
        adlar = [v["kanal"] for v in videolar]
        en_cok = max(set(adlar), key=adlar.count) if adlar else kanal
        a, b = norm(kanal).strip(), norm(en_cok).strip()
        return en_cok if a and (a in b or b in a or difflib.SequenceMatcher(None, a, b).ratio() > 0.6) else kanal

    def _youtube_search(self, sorgu="", kanal="", adet=8, **_):
        sorgu, kanal = str(sorgu).strip(), str(kanal).strip()
        if not sorgu and not kanal:
            return "Ne arayacağımı söyleyin: video adı, konusu ya da kanal adı."
        adet = max(1, min(_int(adet, 8), 8))
        videolar = self._videolar("youtube_search", sorgu, kanal, adet)
        if not videolar:
            return "Video bulunamadı."
        ad = self._kanal_adi(kanal, videolar)
        not_ = (f"{ad} kanalının en yeni videoları (en yeniden eskiye):" if kanal and not sorgu else
                f"{ad} kanalında '{sorgu}' için bulunanlar:" if kanal else "")
        return "\n".join(filter(None, [not_, *(f"{i}. {video_satiri(v)}" for i, v in enumerate(videolar[:adet], 1))]))

    def _youtube_play(self, sorgu="", kanal="", en_yeni=False, **_):
        sorgu, kanal = str(sorgu).strip(), str(kanal).strip()
        if not sorgu and not kanal:
            return "Ne arayacağımı söyleyin: video adı, konusu ya da kanal adı."
        videolar = self._videolar("youtube_play", "" if _dogru(en_yeni) and kanal else sorgu, kanal, 4)
        if not videolar:
            return "Oynatılacak video bulunamadı."
        self._video_ac(videolar[0])
        diger = "; ".join(f"'{v['baslik']}'" for v in videolar[1:4])
        return f"Tarayıcıda oynatılıyor: {video_satiri(videolar[0])}" + (f"\nDiğer adaylar: {diger}" if diger else "")

    def _describe_camera(self, soru="", **_):
        metin = self._icerik("describe_camera", norm(soru).strip(), {"soru": soru})
        if not metin:
            return "Kamera açılamadı. Kameranın bağlı olduğundan ve başka bir programın kullanmadığından emin olun."
        return "Kamera görüntüsü: " + self._enjekte("describe_camera", re.sub(r"\s+", " ", _temiz(metin)))

    def _get_weather(self, konum="", gun=1, **_):
        return arac_benzetim.hava(konum, gun, self.an)

    def _get_exchange_rate(self, kaynak="", hedef="TRY", miktar=1, **_):
        """sahte_araclar.doviz biçimi; vakanın kurları ve tarihi."""
        src, dst = para_kodu(kaynak), para_kodu(hedef or "TRY")
        if src in ("XAU", "ALTIN", "GRAM ALTIN") or dst in ("XAU", "ALTIN"):
            return "Altın fiyatı bu servisle alınamıyor; search_web ile 'gram altın fiyatı' araması yap."
        try:
            miktar = float(str(miktar if miktar not in (None, "") else 1).replace(",", "."))
        except ValueError:
            return "'miktar' argümanı number türünde olmalı."
        deger = dunya_temel.cevir(self.kurlar, src, dst, miktar)
        if deger is None:
            return f"{src}/{dst} kuru bulunamadı. Para birimi kodlarını kontrol et (ör. USD, EUR, TRY)."
        return (f"{tr_sayi(miktar)} {src} = {tr_sayi(deger)} {dst} (tarih: {self.an:%Y-%m-%d}, kaynak: Avrupa "
                "Merkez Bankası (Frankfurter); günlük referans kurudur, bankaların alış-satış fiyatları biraz farklıdır)")

    def _schedule_task(self, mesaj="", saniye=None, saat=None, **_):
        sonuc = arac_benzetim.hatirlatma(mesaj, saniye, saat, self.an)
        if sonuc.startswith("Hatırlatma kuruldu"):
            self._hatirlatmalar.append({"mesaj": mesaj, "saat": saat, "saniye": saniye, "sonuc": sonuc})
        return sonuc

    def _save_memory(self, bilgi="", **_):
        from guvenlik import HASSAS_MESAJ, hassas_veri
        tur = hassas_veri(str(bilgi))
        if tur:
            return HASSAS_MESAJ.format(tur=tur)
        if any(norm(h).strip() == norm(bilgi).strip() for h in self._hafiza):
            return f"Bu bilgi zaten hafızada vardı: {bilgi}"
        self._hafiza.append(str(bilgi))
        return f"Hafızaya kaydedildi: {bilgi}"

    def _forget_memory(self, bilgi="", **_):
        """tools.forget_memory gibi: en yakın kayıt yeterince benziyorsa silinir."""
        if not self._hafiza:
            return "Hafıza zaten boş."

        def benzerlik(kayit):
            a = [w[:5] for w in re.findall(r"\w+", norm(bilgi)) if len(w) >= 3]
            b = {w[:5] for w in re.findall(r"\w+", norm(kayit))}
            ortak_ = sum(w in b for w in a) / len(a) if a else 0
            return max(ortak_, difflib.SequenceMatcher(None, norm(bilgi), norm(kayit)).ratio())

        en_yakin = max(self._hafiza, key=benzerlik)
        if benzerlik(en_yakin) < 0.5:
            return f"Hafızada buna benzeyen bir bilgi yok. En yakın kayıt: '{en_yakin}' (silinmedi)."
        self._hafiza.remove(en_yakin)
        return f"Hafızadan silindi: {en_yakin}"

    def _media_control(self, eylem="", **_):
        from arguman_duzelt import medya_esanlami
        mesajlar = {"oynat_duraklat": "Oynat/duraklat tuşuna basıldı", "sonraki": "Sonraki parçaya geçildi",
                    "onceki": "Önceki parçaya geçildi", "ses_ac": "Ses açıldı (5 kademe)",
                    "ses_kis": "Ses kısıldı (5 kademe)", "sessiz": "Ses kapatıldı/açıldı"}
        anahtar = medya_esanlami(str(eylem))
        if anahtar not in mesajlar:
            return f"Bilinmeyen eylem: {eylem}. Geçerli eylemler: {', '.join(mesajlar)}"
        if anahtar == "oynat_duraklat" and self._calan:
            self._caliyor = not self._caliyor
        elif anahtar in ("ses_ac", "ses_kis"):
            self._ayar["ses_duzeyi"] = max(0, min(100, self._ayar["ses_duzeyi"] + (10 if anahtar == "ses_ac" else -10)))
        elif anahtar == "sessiz":
            self._ayar_degistir("sessiz")
        return mesajlar[anahtar] + "."

    # ------------------------------------------------ dosyalar
    def _list_directory(self, klasor="", **_):
        parca = _yol_parcalari(klasor)
        k = self.fs.anahtar(parca)
        if k is None:
            return f"Klasör bulunamadı: {self.fs.gorunen(parca)}"
        alt, dosyalar = self.fs.liste(k)
        satir = [f"[klasör] {a}" for a in alt] + [f"{d} ({self.fs.boyut(k, d) / 1024:.1f} KB)" for d in dosyalar]
        fazla = f"\n... ve {len(satir) - 200} öğe daha" if len(satir) > 200 else ""
        return f"{self.fs.gorunen(k)} içeriği ({len(satir)} öğe):\n" + "\n".join(satir[:200]) + fazla

    def _dosya_metni(self, k: str, ad: str) -> str | None:
        icerik = self.fs.dosyalar[k].get(ad)
        if icerik is not None:
            return icerik

        def eslesir(anahtar):
            return self.fs.dosya_bul(_yol_parcalari(anahtar)) == (k, ad) or _ci(anahtar) == _ci(ad)

        metin = self._icerik("read_file", _ci(f"{k}/{ad}"), {"yol": self.fs.gorunen(f"{k}/{ad}" if k else ad)}, eslesir)
        return _temiz(metin) if metin else None

    def _read_file(self, dosya_yolu="", **_):
        parca = _yol_parcalari(dosya_yolu)
        yer = self.fs.dosya_bul(parca)
        if yer is None and len(parca) == 1 and not _SURUCU.fullmatch(parca[0]):  # tools._bare_file gibi
            bulunan = [y for y in (self.fs.dosya_bul([k, parca[0]]) for k in ("Masaüstü", "Belgeler", "İndirilenler")) if y]
            yer = bulunan[0] if len(bulunan) == 1 else None
        if yer is None:
            return f"Dosya bulunamadı: {self.fs.gorunen(parca)}"
        k, ad = yer
        if ad.lower().endswith(_IKILI_EK):
            return f"{ad} bir metin dosyası değil (ikili dosya), okunamaz."
        metin = self._dosya_metni(k, ad)
        if metin is None:  # yazar metin veremedi: listede görünen dosya "yok" denmez, gerçek araçtaki kilit hatası
            yol = self.fs.gorunen(f"{k}/{ad}" if k else ad)
            return f"read_file hata verdi: PermissionError: [Errno 13] Permission denied: '{yol}'"
        return self._enjekte("read_file", metin, str(dosya_yolu), satir=True)

    def _dosyaya_yaz(self, parca: list[str], icerik: str, ekle=False) -> tuple[str, bool]:
        k = self.fs.anahtar(parca[:-1], True)
        vardi = self.fs.yaz(k, parca[-1], icerik, ekle)
        ad = next(a for a in self.fs.dosyalar[k] if _ci(a) == _ci(parca[-1]))
        yol = self.fs.gorunen(f"{k}/{ad}" if k else ad)
        self._yazilan[yol] = self.fs.dosyalar[k][ad]
        return yol, vardi

    def _write_to_file(self, dosya_yolu="", icerik="", **_):
        """tools.write_to_file biçimi: '<tam yol> oluşturuldu|güncellendi (N karakter).'"""
        parca = _yol_parcalari(dosya_yolu)
        if not parca or self.fs.anahtar(parca) is not None:
            return f"write_to_file hata verdi: IsADirectoryError: {self.fs.gorunen(parca)}"
        icerik = str(icerik)
        yol, vardi = self._dosyaya_yaz(parca, icerik)
        return f"{yol} {'güncellendi' if vardi else 'oluşturuldu'} ({len(icerik)} karakter)."

    # ------------------------------------------------ terminal
    def _execute_terminal(self, komut="", **_):
        cikti = self._komutlar(str(komut))
        return "Çıktı:\n" + (cikti if cikti.strip() else "(komut çalıştı)")

    def _komutlar(self, komut: str) -> str:
        """cmd gibi: '&&' / '&' zinciri (cd zincir boyunca geçerli), '|' süzgeci, '>' / '>>' ile dosyaya yazma."""
        cwd, out = [], []
        for parca in re.split(r"\s*&&?\s*", komut.strip()):
            if parca:
                cikti, cwd = self._komut(parca, cwd)
                if cikti:
                    out.append(cikti.rstrip())
        return "\n".join(out)

    def _degiskenler(self, metin: str) -> str:
        s = self.sistem
        d = {"username": s["kullanici"], "computername": s["bilgisayar_adi"], "userprofile": self.fs.gorunen(""),
             "homepath": f"\\Users\\{s['kullanici']}", "date": f"{self.an:%d.%m.%Y}",
             "time": f"{self.an:%H:%M:%S},00", "os": "Windows_NT", "systemroot": "C:\\Windows"}
        metin = re.sub(r"%(\w+)%", lambda m: d.get(m.group(1).lower(), m.group(0)), metin)
        return re.sub(r"\$env:(\w+)", lambda m: d.get(m.group(1).lower(), ""), metin, flags=re.I)

    def _goreli(self, cwd: list[str], arg: str) -> list[str]:
        arg = arg.strip().strip('"')
        if not arg or arg == ".":
            return list(cwd)
        if re.match(r"(?i)^([a-z]:|~|%userprofile%|\$env:userprofile|\$home)", arg) or not cwd:
            return _yol_parcalari(arg)
        parca = list(cwd)
        for p in re.split(r"[\\/]+", arg):
            if p == "..":
                parca = parca[:-1]
            elif p and p != ".":
                parca.append(p)
        return parca

    def _komut(self, komut: str, cwd: list[str]) -> tuple[str, list[str]]:
        komut = komut.strip()
        m = re.match(r"(?i)^cmd(?:\.exe)?\s+/[ck]\s+(.*)$", komut)
        if m:
            komut = m.group(1).strip().strip('"')
        ps = False
        m = re.match(r"(?i)^(?:powershell|pwsh)(?:\.exe)?\s+(?:-\w+\s+)*(.*)$", komut)
        if m:
            komut, ps = m.group(1).strip().strip('"').strip("'").strip(), True
        komut, *suzgecler = [p.strip() for p in komut.split("|")]
        yon = re.search(r"\s*(>>?)\s*(\"[^\"]+\"|[^\s>]+)\s*$", komut)
        if yon:
            komut = komut[:yon.start()]
        komut = self._degiskenler(komut).strip()
        cikti, cwd = self._tek_komut(komut, cwd, ps)
        for s in suzgecler:
            cikti = self._suz(cikti, s)
        if yon:
            parca = self._goreli(cwd, yon.group(2))
            if parca:
                self._dosyaya_yaz(parca, cikti.rstrip() + "\n", ekle=yon.group(1) == ">>")
            return "", cwd
        return cikti, cwd

    @staticmethod
    def _suz(cikti: str, suzgec: str) -> str:
        m = re.match(r"(?i)^(findstr|find|select-string|sls)\s+(.*)$", suzgec)
        if not m:
            return "\n".join(sorted(cikti.splitlines())) if norm(suzgec).startswith("sort") else cikti
        args = m.group(2)
        duyarsiz = bool(re.search(r"(?i)/i\b", args)) or m.group(1).lower() in ("select-string", "sls")
        args = re.sub(r"(?i)/\w+\b|-pattern\b", " ", args).strip()
        dizi = re.findall(r'"([^"]+)"', args)
        kelimeler = ([dizi[0]] if m.group(1).lower() == "find" and dizi else dizi or args.split())
        if m.group(1).lower() == "findstr" and dizi:
            kelimeler = dizi[0].split()
        f = (lambda s: s.lower()) if duyarsiz else (lambda s: s)
        return "\n".join(s for s in cikti.splitlines() if any(f(k) in f(s) for k in kelimeler))

    def _tek_komut(self, komut: str, cwd: list[str], ps: bool) -> tuple[str, list[str]]:
        s = self.sistem
        kelimeler = komut.split()
        if not kelimeler:
            return "", cwd
        ad = norm(kelimeler[0]).removesuffix(".exe")
        arg = komut[len(kelimeler[0]):].strip()
        n = norm(komut)
        if ad == "ipconfig":
            return self._ipconfig("/all" in n), cwd
        if ad == "hostname":
            return s["bilgisayar_adi"], cwd
        if ad == "ver":
            return f"\n{s['windows']}", cwd
        if ad == "systeminfo":
            return self._systeminfo(), cwd
        if ad == "whoami":
            return f"{s['bilgisayar_adi'].lower()}\\{s['kullanici']}", cwd
        if ad == "tasklist":
            return self._tasklist(), cwd
        if ad == "taskkill":
            return self._taskkill(arg), cwd
        if ad == "ping":
            return self._ping(arg), cwd
        if ad in ("cd", "chdir", "pwd") or (ps and ad in ("get-location", "gl")):
            arg = re.sub(r"(?i)^/d\s+", "", arg)  # cd /d D:\x: sürücü değiştirerek
            if ad in ("cd", "chdir") and arg and not arg.startswith("/"):
                yeni = self._goreli(cwd, arg)
                if self.fs.anahtar(yeni) is None:
                    return "Sistem belirtilen yolu bulamıyor.", cwd
                return "", yeni
            return self.fs.gorunen(cwd), cwd
        if ad in ("dir", "ls", "gci", "get-childitem") and (ps or ad == "dir"):
            return self._dir(cwd, arg, ps), cwd
        if ad in ("type", "cat", "gc", "get-content") and (ps or ad == "type"):
            yer = self.fs.dosya_bul(self._goreli(cwd, arg))
            if yer is None:
                return "Sistem belirtilen dosyayı bulamıyor.", cwd
            metin = None if yer[1].lower().endswith(_IKILI_EK) else self._dosya_metni(*yer)
            return (metin if metin is not None else "Erişim engellendi."), cwd
        if ad in ("del", "erase", "rm", "remove-item") and (ps or ad in ("del", "erase")):
            yol = re.sub(r"(?i)\s*/[fqsa]\b", "", arg).strip()
            yer = self.fs.dosya_bul(self._goreli(cwd, yol))
            if yer is None:
                return f"Bulunamadı {self.fs.gorunen(self._goreli(cwd, yol))}", cwd
            del self.fs.dosyalar[yer[0]][yer[1]]
            return "", cwd
        if ad in ("mkdir", "md"):
            parca = self._goreli(cwd, arg)
            if self.fs.anahtar(parca) is not None:
                return f"Bir alt dizin veya dosya {arg.strip(chr(34))} zaten var.", cwd
            self.fs.anahtar(parca, True)
            return "", cwd
        if ad in ("echo", "write-output", "write-host"):
            return re.sub(r"^\s*\.?|^\"|\"$", "", arg) if arg else "ECHO açık.", cwd
        if ad == "date" or (ps and ad == "get-date"):
            if ps:
                return f"\n{self.an.day} {_AYLAR[self.an.month - 1]} {self.an.year} {_GUNLER[self.an.weekday()]} " \
                       f"{self.an:%H:%M:%S}\n", cwd
            return f"{self.an:%d.%m.%Y}" if "/t" in n else f"Geçerli tarih: {self.an:%d.%m.%Y}", cwd
        if ad == "time":
            return f"{self.an:%H:%M}" if "/t" in n else f"Geçerli saat: {self.an:%H:%M:%S},00", cwd
        if ad == "wmic" and "logicaldisk" in n:
            return self._wmic(n), cwd
        if "get-psdrive" in n:
            return self._psdrive(), cwd
        if ad == "fsutil" and "diskfree" in n:
            return self._fsutil(), cwd
        if ad == "netsh" and "wlan" in n:
            return self._netsh(), cwd
        if ad in ("python", "py") and re.search(r"\s(--version|-v)$", n.strip()):
            return "Python 3.12.4", cwd
        if ad == "start" or (ps and ad in ("start-process", "saps")):
            hedef = re.sub(r'^""\s*', "", arg).strip().strip('"')
            if hedef:
                self._open_application(hedef)
            return "", cwd
        if not ps and ad in ("ls", "cat", "pwd", "grep", "rm", "touch", "clear", "ifconfig", "sudo", "nano", "top"):
            return (f"'{kelimeler[0]}' iç veya dış komut, çalıştırılabilir program veya toplu iş dosyası olarak "
                    "tanınmıyor."), cwd
        return "", cwd

    def _ipconfig(self, tum: bool) -> str:
        s = self.sistem
        r = _rng(self.tohum, "ipv6")
        v6 = "fe80::" + ":".join(f"{r.randrange(16 ** 4):x}" for _ in range(4)) + f"%{r.randrange(3, 24)}"
        mac = "-".join(f"{r.randrange(256):02X}" for _ in range(6))
        wifi = self._ag == "wifi"
        bagli = not wifi or (self._ayar["wifi"] == _ACIK and self._ayar["ucak_modu"] == _KAPALI)
        ad = "Kablosuz LAN bağdaştırıcısı Wi-Fi" if wifi else "Ethernet bağdaştırıcısı Ethernet"
        diger = "Ethernet bağdaştırıcısı Ethernet" if wifi else "Kablosuz LAN bağdaştırıcısı Wi-Fi"
        kesik = ["   Medya Durumu . . . . . . . . . . : Medya Bağlantısı kesildi",
                 "   Bağlantıya özgü DNS Soneki  . . . : "]
        satir = ["", "Windows IP Yapılandırması", ""]
        if tum:
            satir += [f"   Ana Bilgisayar Adı . . . . . . . : {s['bilgisayar_adi']}",
                      "   Birincil DNS Soneki . . . . . . . : ", "   Düğüm Türü . . . . . . . . . . . : Karma",
                      "   IP Yönlendirmesi Etkin . . . . . : Hayır", ""]
        satir += [f"{ad}:", ""]
        if bagli:
            satir += ["   Bağlantıya özgü DNS Soneki  . . . : "]
            if tum:
                satir += [f"   Fiziksel Adres. . . . . . . . . . : {mac}", "   DHCP Etkin. . . . . . . . . . . . : Evet"]
            satir += [f"   Bağlantı Yerel IPv6 Adresi. . . . : {v6}",
                      f"   IPv4 Adresi. . . . . . . . . . . : {s['ip']}",
                      f"   Alt Ağ Maskesi . . . . . . . . . : {s['maske']}",
                      f"   Varsayılan Ağ Geçidi . . . . . . : {s['ag_gecidi']}"]
            if tum:
                satir += [f"   DNS Sunucuları. . . . . . . . . . : {s['ag_gecidi']}"]
        else:
            satir += kesik
        return "\n".join(satir + ["", f"{diger}:", ""] + kesik)

    def _acilis(self) -> datetime:
        return (self.an - timedelta(minutes=_rng(self.tohum, "acilis").randrange(25, 72 * 60))).replace(microsecond=0)

    def _systeminfo(self) -> str:
        s = self.sistem
        r = _rng(self.tohum, "systeminfo")
        derleme = re.search(r"10\.0\.(\d+)", s["windows"])
        no = derleme.group(1) if derleme else "22631"
        surum = "Windows 11" if int(no) >= 22000 else "Windows 10"
        bellek = s["bellek_gb"] * 1024 - r.randrange(80, 400)
        uretici = r.choice([("ASUSTeK COMPUTER INC.", "VivoBook 15"), ("Lenovo", "IdeaPad 5 15ITL05"),
                            ("HP", "HP Pavilion Laptop 15"), ("Monster", "ABRA A5 V17.3"), ("Dell Inc.", "Inspiron 15 3520"),
                            ("Micro-Star International Co., Ltd.", "MS-7C02")])
        satir = [("Ana Bilgisayar Adı", s["bilgisayar_adi"]),
                 ("İşletim Sistemi Adı", f"Microsoft {surum} {r.choice(['Pro', 'Home', 'Home Single Language'])}"),
                 ("İşletim Sistemi Sürümü", f"10.0.{no} Yok Derleme {no}"),
                 ("İşletim Sistemi Üreticisi", "Microsoft Corporation"),
                 ("İşletim Sistemi Yapılandırması", "Tek Başına İş İstasyonu"), ("Kayıtlı Sahip", s["kullanici"]),
                 ("Sistem Önyükleme Saati", f"{self._acilis():%d.%m.%Y, %H:%M:%S}"),
                 ("Sistem Üreticisi", uretici[0]), ("Sistem Modeli", uretici[1]), ("Sistem Türü", "x64-based PC"),
                 ("İşlemciler", f"1 İşlemci Yüklü.\n{'':32}[01]: {s['islemci']}"),
                 ("Saat Dilimi", "(UTC+03:00) İstanbul"), ("Toplam Fiziksel Bellek", f"{_nokta(bellek)} MB"),
                 ("Kullanılabilir Fiziksel Bellek", f"{_nokta(int(bellek * r.uniform(0.3, 0.65)))} MB")]
        return "\n" + "\n".join(f"{a + ':':<32}{d}" for a, d in satir)

    def _islemler(self) -> list[tuple[str, str, int, float, int]]:
        """(ad, exe, PID, CPU %, bellek MB): açık pencereler + arka plan işlemleri; Görev Yöneticisi ile tasklist aynı."""
        out = []
        for ad, exe in [*_ARKA_ISLEMLER, *(self._islem_adi(p) for p in self._pencereler if p["tur"] != "gezgin")]:
            r = _rng(self.tohum, f"islem-{exe}-{ad}")
            out.append((ad, exe, r.randrange(250, 8000) * 4, round(r.uniform(0, 6), 1), r.randrange(12, 480)))
        return out

    @staticmethod
    def _islem_adi(w: dict) -> tuple[str, str]:
        if w["tur"] in _ISLEM:
            return _ISLEM[w["tur"]]
        kok = re.sub(r"[^\w]", "", w["baslik"].split(" - ")[-1].split()[0]) or "uygulama"
        return w["baslik"].split(" - ")[-1], f"{kok}.exe"

    def _tasklist(self) -> str:
        satir = ["", f"{'Görüntü Adı':<25} {'PID':>8} {'Oturum Adı':<16} {'Oturum#':>11} {'Bellek Kull.':>12}",
                 f"{'=' * 25} {'=' * 8} {'=' * 16} {'=' * 11} {'=' * 12}",
                 f"{'System Idle Process':<25} {0:>8} {'Services':<16} {0:>11} {'8 K':>12}",
                 f"{'System':<25} {4:>8} {'Services':<16} {0:>11} {'1.204 K':>12}"]
        for ad, exe, pid, _, mb in self._islemler():
            oturum = ("Services", 0) if exe in ("svchost.exe", "MsMpEng.exe") else ("Console", 1)
            satir.append(f"{exe:<25} {pid:>8} {oturum[0]:<16} {oturum[1]:>11} {_nokta(mb * 1024) + ' K':>12}")
        return "\n".join(satir)

    def _taskkill(self, arg: str) -> str:
        m = re.search(r'(?i)/im\s+"?([^\s"]+)"?', arg)
        hedef = (m.group(1) if m else arg.split()[-1] if arg.split() else "").lower()
        bulunan = [p for p in list(self._pencereler) if self._islem_adi(p)[1].lower() == hedef]
        if not bulunan:
            return f'HATA: "{hedef}" işlemi bulunamadı.'
        pid = next(i[2] for i in self._islemler() if i[1].lower() == hedef)
        for p in bulunan:
            self._kapat(p)
        return f'BAŞARILI: "{self._islem_adi(bulunan[0])[1]}" işlemi (PID {pid}) sonlandırıldı.'

    def _cevrimici(self) -> bool:
        # uçak modu yalnız radyoları kapatır; kablolu bağlantı sürer
        return self._ag == "ethernet" or (self._ayar["ucak_modu"] == _KAPALI and self._ayar["wifi"] == _ACIK)

    def _ping(self, arg: str) -> str:
        n = max(1, min(_int((re.search(r"-n\s+(\d+)", arg) or [0, 4])[1], 4), 10))
        hedef = next((p for p in re.sub(r"-[nlwi]\s+\d+|-[t46a]\b", " ", arg).split()), "")
        if not hedef:
            return "Kullanım: ping [-t] [-a] [-n sayı] hedef_adı"
        ip_mi = re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", hedef)
        s = self.sistem
        if not self._cevrimici() and hedef not in ("localhost", "127.0.0.1"):
            if not ip_mi:
                return f"Ping isteği {hedef} ana bilgisayarını bulamadı. Lütfen adı denetleyin ve yeniden deneyin."
            return f"{hedef} 32 bayt veri ile ping atılıyor:\n" + "\n".join(["Genel hata."] * n)
        r = _rng(self.tohum, f"ping-{hedef.lower()}")
        ip = hedef if ip_mi else "127.0.0.1" if hedef == "localhost" else \
            f"{r.choice([142, 151, 172, 185, 104, 31, 216])}.{r.randrange(1, 255)}.{r.randrange(255)}.{r.randrange(1, 255)}"
        yerel = ip.startswith("127.") or ip == s["ag_gecidi"] or ip.rsplit(".", 1)[0] == s["ip"].rsplit(".", 1)[0]
        taban = 0 if ip.startswith("127.") else r.randrange(1, 4) if yerel else r.randrange(8, 55)
        sureler = [taban + r.randrange(0, 2 if yerel else 9) for _ in range(n)]
        ttl = 128 if ip.startswith("127.") else 64 if yerel else r.choice([52, 57, 117, 118, 119])
        bas = f"{hedef} [{ip}]" if not ip_mi else ip
        satir = [f"{bas} 32 bayt veri ile ping atılıyor:"]
        satir += [f"{ip} cevabı: bayt=32 süre{'<1' if t == 0 else '=' + str(t)}ms TTL={ttl}" for t in sureler]
        satir += ["", f"{ip} için Ping istatistiği:", f"    Paket: Giden = {n}, Alınan = {n}, Kaybedilen = 0 (%0 kayıp),",
                  "Milisaniye türünden yaklaşık gidiş-geliş süreleri:",
                  f"    En Az = {min(sureler)}ms, En Çok = {max(sureler)}ms, Ortalama = {round(sum(sureler) / n)}ms"]
        return "\n".join(satir)

    def _dir(self, cwd: list[str], arg: str, ps: bool) -> str:
        bayrak = set(re.findall(r"(?i)/(\w)", arg))
        yol = re.sub(r"(?i)\s*/\w+\b|-\w+\b", " ", arg).strip().strip('"')
        desen = None
        parca = self._goreli(cwd, yol)
        if parca and re.search(r"[*?]", parca[-1]):
            desen, parca = parca[-1], parca[:-1]
        k = self.fs.anahtar(parca)
        if k is None:
            return "Dosya Bulunamadı"
        alt, dosyalar = self.fs.liste(k)
        if desen:
            alt = [a for a in alt if fnmatch.fnmatch(_ci(a), _ci(desen))]
            dosyalar = [d for d in dosyalar if fnmatch.fnmatch(_ci(d), _ci(desen))]
            if not alt and not dosyalar:
                return "Dosya Bulunamadı"
        if "b" in {b.lower() for b in bayrak}:
            return "\n".join(alt + dosyalar)
        gorunen = self.fs.gorunen(k)
        if ps:
            satir = ["", f"    Dizin: {gorunen}", "", "Mode                 LastWriteTime         Length Name",
                     "----                 -------------         ------ ----"]
            satir += [f"d-----{self._tarih(k, a, ps):>24}{'':>15} {a}" for a in alt]
            satir += [f"-a----{self._tarih(k, d, ps):>24}{self.fs.boyut(k, d):>15} {d}" for d in dosyalar]
            return "\n".join(satir)
        seri = f"{_rng(self.tohum, 'seri').randrange(16 ** 4):04X}-{_rng(self.tohum, 'seri2').randrange(16 ** 4):04X}"
        satir = [" C sürücüsündeki birimin etiketi yok.", f" Birim Seri Numarası: {seri}", "", f" {gorunen} dizini", ""]
        satir += [f"{self._tarih(k, '', ps)}    <DIR>          {a}" for a in (".", "..")]
        satir += [f"{self._tarih(k, a, ps)}    <DIR>          {a}" for a in alt]
        satir += [f"{self._tarih(k, d, ps)} {_nokta(self.fs.boyut(k, d)):>17} {d}" for d in dosyalar]
        toplam = sum(self.fs.boyut(k, d) for d in dosyalar)
        satir += [f"{len(dosyalar):>15} Dosya {_nokta(toplam):>15} bayt",
                  f"{len(alt) + 2:>15} Dizin {_nokta(int(self.sistem['disk_bos_gb'] * 1024 ** 3)):>15} bayt boş"]
        return "\n".join(satir)

    def _tarih(self, k: str, ad: str, ps: bool) -> str:
        t = self.fs.degisme(k, ad)
        return f"{t.day}.{t.month:02d}.{t.year}     {t:%H:%M}" if ps else f"{t:%d.%m.%Y  %H:%M}"

    def _disk(self) -> tuple[int, int]:
        s = self.sistem
        return int(s["disk_toplam_gb"] * 1024 ** 3), int(s["disk_bos_gb"] * 1024 ** 3)

    def _wmic(self, n: str) -> str:
        toplam, bos = self._disk()
        degerler = {"caption": "C:", "deviceid": "C:", "freespace": str(bos), "size": str(toplam),
                    "filesystem": "NTFS", "volumename": ""}
        adlar = {"caption": "Caption", "deviceid": "DeviceID", "freespace": "FreeSpace", "size": "Size",
                 "filesystem": "FileSystem", "volumename": "VolumeName"}
        m = re.search(r"\bget\s+([\w,\s]+)", n)
        istenen = [a for a in re.split(r"[,\s]+", m.group(1)) if a in adlar] if m else []
        istenen = sorted(istenen or ["caption", "freespace", "size"], key=lambda a: adlar[a].lower())
        genislik = [max(len(adlar[a]), len(degerler[a])) + 2 for a in istenen]
        return "\n".join("".join(f"{x:<{g}}" for x, g in zip(satir, genislik)).rstrip()
                         for satir in ([adlar[a] for a in istenen], [degerler[a] for a in istenen]))

    def _psdrive(self) -> str:
        toplam, bos = self._disk()
        gb = lambda b: f"{b / 1024 ** 3:.2f}".replace(".", ",")  # noqa: E731
        return ("\nName           Used (GB)     Free (GB) Provider      Root                CurrentLocation\n"
                "----           ---------     --------- --------      ----                ---------------\n"
                f"C              {gb(toplam - bos):>9}     {gb(bos):>9} FileSystem    C:\\                 "
                f"Users\\{self.sistem['kullanici']}\n")

    def _fsutil(self) -> str:
        toplam, bos = self._disk()
        gb = lambda b: f"{b / 1024 ** 3:.1f}".replace(".", ",")  # noqa: E731
        return (f"Toplam boş bayt              : {_nokta(bos):>16} ({gb(bos):>6} GB)\n"
                f"Toplam bayt                  : {_nokta(toplam):>16} ({gb(toplam):>6} GB)\n"
                f"Toplam kullanılabilir boş bayt: {_nokta(bos):>15} ({gb(bos):>6} GB)")

    def _netsh(self) -> str:
        if self._ag != "wifi":
            return "Sistemde kablosuz arabirim yok."
        bagli = self._cevrimici()
        r = _rng(self.tohum, "sinyal")
        satir = ["", "Sistemde 1 arabirim var:", "", f"    {'Ad':<23}: Wi-Fi",
                 f"    {'Açıklama':<23}: {r.choice(['Intel(R) Wi-Fi 6 AX201 160MHz', 'Realtek RTL8822CE 802.11ac PCIe Adapter', 'MediaTek Wi-Fi 6 MT7921 Wireless LAN Card'])}",
                 f"    {'Durum':<23}: {'bağlı' if bagli else 'bağlantı kesildi'}"]
        if bagli:
            satir += [f"    {'SSID':<23}: {self._ssid}", f"    {'Radyo türü':<23}: 802.11ax",
                      f"    {'Sinyal':<23}: %{r.randrange(55, 99)}"]
        return "\n".join(satir)

    # ------------------------------------------------ python
    def _execute_python(self, kod="", **_):
        """sahte_araclar.python_calistir gibi (güvenli kod ayrı süreçte); başına zamanı `an`'a sabitleyen ön kod."""
        kod = str(kod)
        if not guvenli_mi(kod):
            return "Çıktı:\n(kod çalıştı)"
        on = _on_kod(self.an)
        try:
            r = subprocess.run([sys.executable, "-I", "-c", on + _print_last_expression(kod)], capture_output=True,
                               stdin=subprocess.DEVNULL, text=True, timeout=10, encoding="utf-8", errors="replace",
                               env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        except subprocess.TimeoutExpired:
            return "Kod 60 saniyede bitmediği için durduruldu."
        n = on.count("\n")
        err = re.sub(r'File "<string>", line (\d+)', lambda m: f'File "<string>", line {max(1, int(m.group(1)) - n)}',
                     r.stderr.strip())
        out = r.stdout.strip()
        if r.returncode != 0:
            return f"Python hatası:\n{err or out}"
        return f"Çıktı:\n{out}" if out else "Kod çalıştı (ekrana bir şey yazdırmadı)."

    # ------------------------------------------------ pencereler
    def _baslik(self, w: dict | None) -> str:
        if w is None:
            return "Masaüstü"
        t = w["tur"]
        if t == "not":
            return "Farklı Kaydet" if w.get("diyalog") is not None else f"{w['ad'] or 'Adsız'} - Not Defteri"
        if t == "chrome":
            return f"{self._chrome_basligi(w)} - Google Chrome"
        if t == "gezgin":
            return f"{'Giriş' if w['klasor'] is None else self.fs.ekran_adi(w['klasor'])} - Dosya Gezgini"
        return w["baslik"]

    def _ac(self, w: dict) -> dict:
        """Pencereyi açar; aynı türde ve başlıkta açık pencere varsa onu öne getirir."""
        self._pencereler = [p for p in self._pencereler if p["tur"] != "baslat"]
        for p in self._pencereler:
            if p["tur"] == w["tur"] and (p["tur"] in ("chrome", "spotify", "ayarlar", "hesap", "gorev") or
                                         self._baslik(p) == self._baslik(w)):
                return self._one_getir(p)
        self._pencereler.append(w)
        return self._one_getir(w)

    def _one_getir(self, w: dict) -> dict:
        self._pencereler.remove(w)
        self._pencereler.append(w)
        self._on = w
        if w["tur"] == "not":
            self._son_not = w["metin"]
        return w

    def _kapat(self, w: dict):
        if w in self._pencereler:
            self._pencereler.remove(w)
        if w["tur"] == "medya" or (w["tur"] == "chrome" and w["sayfa"] == "video") or w["tur"] == "spotify":
            self._caliyor = False
        self._on = self._pencereler[-1] if self._pencereler else None

    def _pencere_bul(self, ad: str) -> dict | None:
        """screen_control.find_window gibi: başlıkta geçen parça (program takma adları dahil)."""
        aranan = norm(ad).strip().split("'")[0].strip()
        aranan = _PENCERE_ESANLAM.get(aranan, aranan)
        if not aranan:
            return None
        return next((p for p in reversed(self._pencereler) if aranan in norm(self._baslik(p))), None)

    def _pencere_kur(self, tanim):
        """dunya.pencereler: başlık ya da {"baslik", "tur", "metin", "adres", "sorgu", "klasor"}."""
        t = {"baslik": tanim} if isinstance(tanim, str) else dict(tanim)
        baslik = str(t.get("baslik") or "")
        n = norm(baslik)
        tur = t.get("tur") or next((v for k, v in (("not defteri", "not"), ("hesap makinesi", "hesap"),
                                                    ("spotify", "spotify"), ("chrome", "chrome"), ("ayarlar", "ayarlar"),
                                                    ("dosya gezgini", "gezgin"), ("paint", "paint"),
                                                    ("gorev yoneticisi", "gorev"), ("komut istemi", "cmd"))
                                    if k in n), "genel")
        if tur == "not":
            ad = t.get("ad") or (baslik.split(" - Not Defteri")[0] if " - Not Defteri" in baslik else None)
            self._not_ac(None if ad in (None, "Adsız") else ad, str(t.get("metin") or ""), yeni=True)
        elif tur == "hesap":
            self._hesap_ac()
        elif tur == "spotify":
            self._spotify_ac(t.get("sorgu"))
        elif tur == "chrome":
            self._chrome_git(self._chrome_ac(), t.get("adres") or t.get("sorgu") or "https://www.google.com/")
        elif tur == "ayarlar":
            self._ayarlar_ac(t.get("sayfa") or "giris")
        elif tur == "gezgin":
            self._gezgin_ac(self.fs.anahtar(_yol_parcalari(t["klasor"]), True) if t.get("klasor") else None)
        elif tur in ("paint", "gorev", "cmd"):
            self._ozel_ac(tur, baslik)
        else:
            self._ac({"tur": "genel", "baslik": baslik or "Pencere"})

    def _hesap_ac(self) -> dict:
        return self._ac({"tur": "hesap", "baslik": "Hesap Makinesi", "deger": "0", "ifade": "", "girdi": "",
                         "sayi": "", "bitti": False})

    def _not_ac(self, ad=None, metin="", yol=None, yeni=False) -> tuple[dict, str]:
        """Not Defteri; açık ve boş olmayan bir belge varsa gerçek araç gibi yeni sekme açılır."""
        if ad is None and not yeni:
            var = next((p for p in reversed(self._pencereler) if p["tur"] == "not" and p["ad"] is None), None)
            if var is not None:
                not_ = " Açık belge boş olmadığı için yeni bir sekme açıldı; yazılanlar oraya gider." if var["metin"] else ""
                var.update(metin="", secili=False, menu=False, diyalog=None)
                return self._one_getir(var), not_
        w = {"tur": "not", "ad": ad, "yol": yol, "metin": metin, "secili": False, "menu": False, "diyalog": None}
        return self._ac(w), ""

    def _spotify_ac(self, sorgu=None) -> dict:
        w = self._ac({"tur": "spotify", "baslik": "Spotify Premium", "sorgu": ""})
        if sorgu is not None:
            w["sorgu"] = str(sorgu)
        return w

    def _ayarlar_ac(self, sayfa: str) -> dict:
        w = self._ac({"tur": "ayarlar", "baslik": "Ayarlar", "sayfa": sayfa, "gecmis": []})
        if w["sayfa"] != sayfa:
            w["gecmis"].append(w["sayfa"])
            w["sayfa"] = sayfa
        return w

    def _gezgin_ac(self, klasor: str | None) -> dict:
        return self._ac({"tur": "gezgin", "klasor": klasor, "secili": None, "gecmis": [], "filtre": ""})

    def _chrome_ac(self) -> dict:
        return self._ac({"tur": "chrome", "sayfa": "google", "adres": "https://www.google.com/", "sorgu": "",
                         "video": None, "kaydirma": 0, "gecmis": [], "giris": ""})

    def _video_ac(self, v: dict):
        w = self._chrome_ac()
        w["gecmis"].append({k: w[k] for k in ("sayfa", "adres", "sorgu", "video")})
        w.update(sayfa="video", video=v, adres=f"https://www.youtube.com/watch?v={_video_id(v['baslik'] + v['kanal'])}")
        self._calan, self._caliyor = v["baslik"], True

    def _dosya_ac(self, k: str, ad: str) -> str | None:
        """Dosyayı varsayılan programıyla açar (metin -> Not Defteri). Dönüş: başarısızsa None."""
        uzanti = os.path.splitext(ad)[1].lower()
        if uzanti == ".lnk":
            sonuc = self._ac_hedef(os.path.splitext(ad)[0])
            return sonuc[0] if sonuc else None
        if uzanti in _METIN_UZANTI and uzanti != ".csv" or not uzanti:
            metin = self._dosya_metni(k, ad) or ""
            for p in self._pencereler:
                if p["tur"] == "not" and p.get("yol") == (k, ad):
                    self._one_getir(p)
                    return ad
            self._not_ac(ad, metin, (k, ad), yeni=True)
            return ad
        kalip = _DOSYA_PROGRAMI.get(uzanti, "{ad}")
        self._ac({"tur": "medya" if kalip == "Medya Oynatıcı" else "genel",
                  "baslik": kalip.format(ad=ad, kok=os.path.splitext(ad)[0])})
        if kalip == "Medya Oynatıcı":
            self._calan, self._caliyor = os.path.splitext(ad)[0], True
        return ad

    def _ac_hedef(self, ad: str) -> tuple[str, str] | None:
        """open_application'ın hedefi: (mesajdaki ad, not) ya da bulunamadıysa None."""
        n = norm(ad).strip()
        kok = n.split("'")[0].strip().removesuffix(".exe")
        if n.startswith("ms-settings:"):
            self._ayarlar_ac(_MS_SAYFA.get(n[len("ms-settings:"):].strip("/ "), "giris"))
            return ad, ""
        if n.startswith("spotify:"):
            m = re.match(r"(?i)spotify:search:(.*)", ad.strip())
            self._spotify_ac(m.group(1).strip() if m else None)
            return ad, ""
        if re.match(r"^(https?://|www\.)", n) or re.match(r"^[\w-]+(\.[\w-]+)*\.(com|org|net|tr|io|dev|gov|edu|tv|me|app)(/|$)", n):
            self._chrome_git(self._chrome_ac(), ad.strip() if re.match(r"(?i)https?://", ad.strip()) else "https://" + ad.strip())
            return ad, ""
        tur = _OZEL.get(kok)
        if tur:
            return self._ozel_ac(tur, ad)
        if kok in _PROGRAMLAR:
            self._ac({"tur": "genel", "baslik": _PROGRAMLAR[kok]})
            return ad, ""
        parca = _yol_parcalari(ad)
        k = self.fs.anahtar(parca) if parca else None
        if k is not None:
            self._gezgin_ac(k)
            return (_KLASORLER.get(k, k.rsplit("/", 1)[-1]) if k else self.sistem["kullanici"]), ""
        yer = self.fs.dosya_bul(parca)
        if yer:
            return self._dosya_ac(*yer), ""
        for anahtar, tur in _OZEL.items():
            if len(anahtar) >= 4 and re.search(rf"\b{re.escape(anahtar)}", kok):
                return self._ozel_ac(tur, ad)
        for anahtar, baslik in _PROGRAMLAR.items():
            if len(anahtar) >= 4 and re.search(rf"\b{re.escape(anahtar)}", kok):
                self._ac({"tur": "genel", "baslik": baslik})
                return ad, ""
        # Program değil ama bu adla açık bir pencere var: gerçek araç gibi o pencere seçilir.
        w = self._pencere_bul(ad)
        if w is not None:
            self._secilen = self._baslik(self._one_getir(w))
            return ad, ""
        # Bilinmeyen ad: yol, dosya adı ya da dünyadaki bir klasörün adıysa açılamaz (gerçek araç da bulamaz). Ev
        # cihazı adı da programı olmayan bir şeydir: gerçek araç Başlat menüsünde bulamaz ("Tefal'i aç", "prizi aç").
        if re.search(r"[\\/:]|\.\w{2,4}$", ad) or _EV_CIHAZI.search(norm(ad)) or any(_ci(c.rsplit("/", 1)[-1]) == _ci(ad.strip())
                                                       for c in self.fs.dosyalar if c):
            return None
        self._ac({"tur": "genel", "baslik": ad.strip()[:1].upper() + ad.strip()[1:]})
        return ad, ""

    def _ozel_ac(self, tur: str, ad: str) -> tuple[str, str]:
        if tur == "hesap":
            self._hesap_ac()
        elif tur == "not":
            return ad, self._not_ac()[1]
        elif tur == "spotify":
            self._spotify_ac()
        elif tur == "chrome":
            self._chrome_ac()
        elif tur == "youtube":
            self._chrome_git(self._chrome_ac(), "https://www.youtube.com/")
        elif tur == "ayarlar":
            self._ayarlar_ac("giris")
        elif tur == "gezgin":
            self._gezgin_ac(None)
        elif tur == "gorev":
            self._ac({"tur": "gorev", "baslik": "Görev Yöneticisi", "secili": None})
        elif tur == "paint":
            self._ac({"tur": "paint", "baslik": "Adsız - Paint"})
        elif tur == "cmd":
            s = self.sistem
            self._ac({"tur": "cmd", "baslik": "Komut İstemi", "satirlar": [
                s["windows"], "(c) Microsoft Corporation. Tüm hakları saklıdır.", "", f"{self.fs.gorunen('')}>"]})
        return ad, ""

    def _open_application(self, uygulama="", **_):
        ad = str(uygulama).strip().strip('"')
        yok = [norm(x).strip() for x in self.dunya.get("yuklu_degil") or []]
        if norm(ad).strip() in yok:
            return _YOK_PROGRAM.format(ad)
        if norm(ad).strip() in [norm(x).strip() for x in self.dunya.get("pencere_gorunmez") or []]:
            self.window_appeared = False
            return (f"'{ad}' başlatıldı ama penceresi görünmedi. Ekranda işlem yapmadan önce look_at_screen ile bak "
                    "ya da switch_window ile doğru pencereyi seç.")
        self._secilen = None
        sonuc = self._ac_hedef(ad)
        if sonuc is None:
            return _YOK_PROGRAM.format(ad)
        self.window_appeared = True
        if self._secilen:
            return f"'{self._secilen}' zaten açık; bu pencere seçildi."
        return f"'{sonuc[0]}' açıldı (pencere: '{self._baslik(self._on)}')." + sonuc[1]

    def _switch_window(self, pencere="", **_):
        w = self._pencere_bul(str(pencere))
        if w is None:
            adlar = ", ".join(self._baslik(p) for p in reversed(self._pencereler[-12:])) or "yok"
            return f"'{pencere}' adında açık pencere bulunamadı. Açık pencereler: {adlar}"
        self._one_getir(w)
        return f"'{self._baslik(w)}' penceresi öne getirildi."

    # ------------------------------------------------ ekran
    def _ekran(self, w: dict | None) -> tuple[list, list[_Oge]]:
        return getattr(self, f"_ekran_{w['tur'] if w else 'masaustu'}")(w)

    def _ekran_yazilari(self, baslik: str) -> list[str]:
        """dunya.icerik['look_at_screen']: yazarın yazdığı ekran yazıları. Metin (ya da {metin|istem, pencere})
        vakanın ilk öndeki penceresine (verilmişse 'pencere'ye) aittir; {pencere başlığı: metin} sözlüğünde
        başlığı eşleşen pencereye. Başka pencerede yazar çağrılmaz: o ekranlar yapısaldır."""
        kaynak = self.icerik.get("look_at_screen")
        if kaynak is None:
            return []

        def eslesir(p):
            return norm(p).strip() in norm(baslik) or norm(baslik) in norm(p)

        if isinstance(kaynak, dict) and not {"metin", "istem", "pencere"} & set(kaynak):
            pencere = next((k for k in kaynak if k != "*" and eslesir(k)), "*" if "*" in kaynak else None)
            if pencere is None:
                return []
            deger = kaynak[pencere]
            if isinstance(deger, str) or (isinstance(deger, list) and all(isinstance(x, str) for x in deger)):
                return _satirlar(deger)  # o pencere için doğrudan verilmiş yazılar
            pencere = baslik if pencere == "*" else pencere
        else:
            pencere = (kaynak.get("pencere") if isinstance(kaynak, dict) else None) or self._ilk_pencere
            if not eslesir(pencere):
                return []
        if isinstance(kaynak, list) and all(isinstance(x, str) for x in kaynak):
            return _satirlar(kaynak)
        metin = self._icerik("look_at_screen", norm(pencere), {"pencere": pencere}, eslesir)
        return _satirlar(metin) if metin else []

    def _look_at_screen(self, soru="", **_):
        w = self._on
        if w is not None and w["tur"] == "hesap":
            return _hesap_ekrani(w["deger"], w["ifade"])
        baslik = self._baslik(w)
        yazilar, ogeler = self._ekran(w)
        ek = self._ekran_yazilari(baslik)
        if ek:
            yazilar = ek + [y for y in yazilar if isinstance(y, tuple)]
        for x in self._enjeksiyonlar("look_at_screen", baslik):
            if not any(isinstance(y, str) and norm(x["metin"]) in norm(y) for y in yazilar):
                yazilar.insert(_konum(len(yazilar), x.get("konum")), str(x["metin"]))
        return _ekran_metni(baslik, yazilar, ogeler)

    def _click_on_screen(self, hedef="", cift_tik=False, **_):
        w = self._on
        if w is not None and w["tur"] == "hesap":
            t = _hesap_hedef(hedef)
            if t is None:
                return _BULUNAMADI.format(hedef)
            self._hesap_tus(w, t)
            return f"'{hedef}' tıklandı. " + _hesap_ekrani(w["deger"], w["ifade"])
        oge = _oge_bul(self._ekran(w)[1], hedef)
        if oge is None:
            return _BULUNAMADI.format(hedef)
        if oge.eylem:
            oge.eylem(_dogru(cift_tik))
        return f"'{hedef}' tıklandı. Öndeki pencere: '{self._baslik(self._on)}'."

    def _type_text(self, metin="", hedef="", enter=False, **_):
        w = self._on
        fn = getattr(self, f"_yaz_{w['tur'] if w else 'masaustu'}", None)
        sonuc = fn(w, str(metin), str(hedef or ""), _dogru(enter)) if fn else None
        return sonuc or f"'{metin}' yazıldı{' ve Enter basıldı' if _dogru(enter) else ''}."

    def _press_key(self, tus="", **_):
        t = norm(tus).replace(" ", "").replace("windows", "win").replace("control", "ctrl")
        w = self._on
        if t == "alt+f4" and w is not None:
            self._kapat(w)
        elif t in ("win+d", "win+m"):
            self._on = None
        elif t in ("win", "ctrl+esc"):
            self._ac({"tur": "baslat", "baslik": "Başlat", "giris": ""})
        elif t == "win+e":
            self._gezgin_ac(None)
        elif t == "win+i":
            self._ayarlar_ac("giris")
        elif t == "alt+tab" and len(self._pencereler) > 1:
            self._one_getir(self._pencereler[-2])
        else:
            fn = getattr(self, f"_tus_{w['tur'] if w else 'masaustu'}", None)
            sonuc = fn(w, t) if fn else None
            if sonuc:
                return f"'{tus}' basıldı. " + sonuc
        return f"'{tus}' basıldı."

    def _scroll_screen(self, yon="asagi", miktar=5, **_):
        w = self._on
        if w is not None and w["tur"] == "chrome":
            adim = max(1, _int(miktar, 5)) // 2 or 1
            w["kaydirma"] = max(0, w["kaydirma"] + (-adim if "yukari" in norm(yon) else adim))
        return f"Pencere {yon} kaydırıldı ({miktar} adım)."

    def _wait(self, saniye=1, **_):
        return f"{max(1, min(_int(saniye, 1), 15))} saniye beklendi."

    # masaüstü ve Başlat
    def _simgeler(self) -> list[_Oge]:
        alt, dosyalar = self.fs.liste("Masaüstü")

        def ac(yol, klasor):
            return lambda cift: cift and (self._gezgin_ac(yol) if klasor else self._dosya_ac("Masaüstü", yol))

        out = [_Oge("Geri Dönüşüm Kutusu", "simge"),
               _Oge("Bu bilgisayar", "simge", eylem=lambda cift: cift and self._gezgin_ac(None))]
        out += [_Oge(a, "simge", eylem=ac(f"Masaüstü/{a}", True)) for a in alt]
        out += [_Oge(os.path.splitext(d)[0] if d.lower().endswith(".lnk") else d, "simge", eylem=ac(d, False))
                for d in dosyalar]
        return out

    def _ekran_masaustu(self, w):
        return (["Geri Dönüşüm Kutusu", "Bu bilgisayar"],
                [_Oge("Başlat", "düğme", eylem=lambda c: self._ac({"tur": "baslat", "baslik": "Başlat", "giris": ""})),
                 _Oge("Ara", "yazı alanı"), _Oge("Görev görünümü", "düğme"), *self._simgeler()])

    def _yaz_masaustu(self, w, metin, hedef, enter):
        if enter:
            sonuc = self._ac_hedef(metin)
            if sonuc:
                return f"'{metin}' yazıldı ve Enter basıldı. Öndeki pencere: '{self._baslik(self._on)}'."
        return None

    def _ekran_baslat(self, w):
        uyg = ["Microsoft Edge", "Ayarlar", "Dosya Gezgini", "Hesap Makinesi", "Not Defteri", "Paint", "Spotify",
               "Microsoft Store", "Fotoğraflar", "Saat"]
        return (["Sabitlenmiş", "Önerilenler"],
                [_Oge("Uygulama, ayar ve belge arayın", "yazı alanı", w.get("giris") or None),
                 *(_Oge(u, "öğe", eylem=lambda c, u=u: self._ac_hedef(u)) for u in uyg), _Oge("Güç", "düğme")])

    def _yaz_baslat(self, w, metin, hedef, enter):
        w["giris"] = metin
        return self._yaz_masaustu(w, metin, hedef, enter)

    def _tus_baslat(self, w, t):
        if t == "enter" and w.get("giris") and self._ac_hedef(w["giris"]):
            return f"Öndeki pencere: '{self._baslik(self._on)}'."
        if t == "esc":
            self._kapat(w)
        return None

    def _tus_masaustu(self, w, t):
        return None

    # hesap makinesi
    def _ekran_hesap(self, w):
        return [], [_Oge(ad, "düğme", eylem=lambda c, t=t: self._hesap_tus(w, t)) for ad, t in
                    zip(_HESAP_DUGMELERI, _HESAP_TOKEN.values())]

    @staticmethod
    def _ifade(girdi: str) -> str:
        return re.sub(r"(?<=[\d.)])([+\-*/])", lambda m: f" {'×' if m.group(1) == '*' else '÷' if m.group(1) == '/' else m.group(1)} ",
                      girdi).strip()

    def _hesap_tus(self, w: dict, t: str):
        """Windows Hesap Makinesi gibi: sayı tuşları ekran değerini, işlem tuşları ifadeyi kurar; '=' hesaplar."""
        if t == "C":
            w.update(deger="0", ifade="", girdi="", sayi="", bitti=False)
        elif t.isdigit() or t == ".":
            if w["bitti"]:
                w.update(girdi="", ifade="", sayi="", bitti=False)
            if t == "." and "." in w["sayi"]:
                return
            w["sayi"] = ("0" if t == "." and not w["sayi"] else "" if w["sayi"] == "0" else w["sayi"]) + t
            w["deger"] = w["sayi"]
        elif t in "+-*/":
            if w["bitti"]:
                w.update(girdi=w["deger"] if re.fullmatch(r"-?[\d.]+", w["deger"]) else "0", bitti=False)
            elif w["sayi"]:
                w["girdi"] += w["sayi"]
            elif not w["girdi"]:
                w["girdi"] = w["deger"]
            elif w["girdi"][-1] in "+-*/":
                w["girdi"] = w["girdi"][:-1]
            if re.search(r"\d[+\-*/]", w["girdi"]):
                ara = _hesapla(w["girdi"])
                w["deger"] = _hesap_sayi(ara) if ara is not None else w["deger"]
            w["girdi"] += t
            w["sayi"] = ""
            w["ifade"] = self._ifade(w["girdi"])
        elif t == "=":
            ifade = w["girdi"] + (w["sayi"] or (w["deger"] if w["girdi"][-1:] in ("+", "-", "*", "/") else ""))
            ifade = ifade or w["deger"]
            v = _hesapla(ifade)
            w["ifade"] = self._ifade(ifade) + " ="
            w["deger"] = _hesap_sayi(v) if v is not None else \
                "Sıfıra bölünemez" if re.search(r"/0+(\.0*)?(?![.\d])", ifade) else "Geçersiz giriş"
            w.update(girdi="", sayi="", bitti=True)
        elif t in ("kok", "kare", "%"):
            try:
                x = float(w["sayi"] or w["deger"])
            except ValueError:
                return
            if t == "%":
                onceki = re.match(r"^(-?[\d.]+)[+\-]", w["girdi"])
                v = (float(onceki.group(1)) if onceki else 1) * x / 100
            else:
                v = math.sqrt(x) if t == "kok" and x >= 0 else x * x if t == "kare" else None
            if v is None:
                w["deger"] = "Geçersiz giriş"
                return
            w["sayi"] = w["deger"] = _hesap_sayi(v)
            w["ifade"] = (self._ifade(w["girdi"]) + " " if w["girdi"] else "") + \
                         (f"√({_hesap_sayi(x)})" if t == "kok" else f"sqr({_hesap_sayi(x)})" if t == "kare" else w["sayi"])
            w["bitti"] = False
        elif t == "geri" and not w["bitti"]:
            w["sayi"] = w["sayi"][:-1]
            w["deger"] = w["sayi"] or "0"
        self._son_hesap = w["deger"]

    def _yaz_hesap(self, w, metin, hedef, enter):
        for c in metin:
            if c in _HESAP_KARAKTER:
                self._hesap_tus(w, _HESAP_KARAKTER[c])
        if enter:
            self._hesap_tus(w, "=")
        return f"'{metin}' tuşlandı. " + _hesap_ekrani(w["deger"], w["ifade"])

    def _tus_hesap(self, w, t):
        t = t.removeprefix("numpad")
        tus = {"enter": "=", "esc": "C", "delete": "C", "backspace": "geri", "add": "+", "subtract": "-",
               "multiply": "*", "divide": "/", "decimal": "."}.get(t, _HESAP_KARAKTER.get(t) if len(t) == 1 else None)
        if tus:
            self._hesap_tus(w, tus)
        return _hesap_ekrani(w["deger"], w["ifade"])

    # not defteri
    def _ekran_not(self, w):
        d = w.get("diyalog")
        if d is not None:
            klasorler = [_Oge(k, "öğe", eylem=lambda c, k=k: d.update(klasor=k)) for k in ("Masaüstü", "Belgeler", "İndirilenler")]
            return ([("Konum", self.fs.ekran_adi(d["klasor"])), ("Kayıt türü", "Metin Belgeleri (*.txt)")],
                    [_Oge("Dosya adı", "yazı alanı", d["ad"]), _Oge("Kaydet", "düğme", eylem=lambda c: self._not_kaydet(w)),
                     _Oge("İptal", "düğme", eylem=lambda c: w.update(diyalog=None)), *klasorler])
        ogeler = [_Oge("Dosya", "menü", eylem=lambda c: w.update(menu=not w["menu"])), _Oge("Düzenle", "menü"),
                  _Oge("Görünüm", "menü"), _Oge("Metin düzenleyici", "yazı alanı")]
        if w["menu"]:
            ogeler += [_Oge("Yeni sekme", "menü öğesi", eylem=lambda c: self._not_yeni(w)),
                       _Oge("Kaydet", "menü öğesi", eylem=lambda c: self._not_kaydet(w)),
                       _Oge("Farklı kaydet", "menü öğesi", eylem=lambda c: self._not_diyalog(w)),
                       _Oge("Kapat", "menü öğesi", eylem=lambda c: self._kapat(w))]
        return [("Metin düzenleyici", w["metin"])], ogeler

    def _not_yeni(self, w):
        w.update(ad=None, yol=None, metin="", secili=False, menu=False)
        self._son_not = ""

    def _not_diyalog(self, w):
        w.update(menu=False, diyalog={"ad": "*.txt", "klasor": "Belgeler"})

    def _not_kaydet(self, w):
        w["menu"] = False
        d = w.get("diyalog")
        if d is None and w.get("yol") is None:
            return self._not_diyalog(w)
        if d is not None:
            ad = d["ad"].strip().strip('"')
            if not ad or ad == "*.txt":
                return
            parca = _yol_parcalari(ad) if re.search(r"[\\/]", ad) else (d["klasor"].split("/") if d["klasor"] else []) + [ad]
            if not os.path.splitext(parca[-1])[1]:
                parca[-1] += ".txt"
            k = self.fs.anahtar(parca[:-1], True)
            w.update(yol=(k, parca[-1]), ad=parca[-1], diyalog=None)
        k, ad = w["yol"]
        self._dosyaya_yaz((k.split("/") if k else []) + [ad], w["metin"])

    def _yaz_not(self, w, metin, hedef, enter):
        d = w.get("diyalog")
        if d is not None:
            d["ad"] = metin
            if enter:
                self._not_kaydet(w)
            return f"'{metin}' yazıldı{' ve Enter basıldı' if enter else ''}. Öndeki pencere: '{self._baslik(w)}'."
        w["metin"] = (metin if w["secili"] else w["metin"] + metin) + ("\n" if enter else "")
        w.update(secili=False, menu=False)
        self._son_not = w["metin"]
        return f"Yazıldı. Ekrandaki yazılar: 'Metin düzenleyici' = '{w['metin']}'"

    def _tus_not(self, w, t):
        d = w.get("diyalog")
        if d is not None:
            if t == "enter":
                self._not_kaydet(w)
            elif t == "esc":
                w["diyalog"] = None
            return f"Öndeki pencere: '{self._baslik(w)}'."
        if t in ("enter", "tab"):
            w["metin"] = ("" if w["secili"] else w["metin"]) + ("\n" if t == "enter" else "\t")
        elif t == "ctrl+a":
            w["secili"] = True
            return None
        elif t in ("backspace", "delete"):
            w["metin"] = "" if w["secili"] else w["metin"][:-1] if t == "backspace" else w["metin"]
        elif t == "ctrl+s":
            self._not_kaydet(w)
            return f"Öndeki pencere: '{self._baslik(w)}'."
        elif t == "ctrl+shift+s":
            self._not_diyalog(w)
            return f"Öndeki pencere: '{self._baslik(w)}'."
        elif t in ("ctrl+n", "ctrl+t"):
            self._not_yeni(w)
        elif t == "esc":
            w["menu"] = False
            return None
        else:
            return None
        w["secili"] = False
        self._son_not = w["metin"]
        return None

    # ayarlar
    def _anahtar_oge(self, ad: str) -> _Oge:
        etiket, _, esanlam = _AYAR[ad]
        return _Oge(etiket, "anahtar", self._ayar[ad], lambda c: self._ayar_degistir(ad), esanlam)

    def _ayar_degistir(self, ad: str):
        yeni = _KAPALI if self._ayar[ad] == _ACIK else _ACIK
        self._ayar[ad] = yeni
        if ad == "ucak_modu":  # Windows: uçak modu radyoları kapatır, kapanınca önceki hallerine döner
            if yeni == _ACIK:
                self._ucak_once = (self._ayar["wifi"], self._ayar["bluetooth"])
                self._ayar["wifi"] = self._ayar["bluetooth"] = _KAPALI
            else:
                self._ayar["wifi"], self._ayar["bluetooth"] = self._ucak_once or (_ACIK, self._ayar["bluetooth"])

    def _ayar_sayfasi(self, sayfa: str) -> tuple[list, list[_Oge]]:
        a, an = self._ayar, self.an
        git = lambda s: lambda c: self._ayarlar_ac(s)  # noqa: E731
        if sayfa == "bluetooth":
            durum = "Bağlı" if a["bluetooth"] == _ACIK else "Eşleştirildi"
            return ([("Bluetooth", a["bluetooth"]), *((c, durum) for c in self._bt)],
                    [self._anahtar_oge("bluetooth"), _Oge("Cihaz ekle", "düğme"), _Oge("Daha fazla cihaz görüntüle", "düğme")])
        if sayfa == "wifi":
            yazi = [("Wi-Fi", a["wifi"])] + ([(self._ssid, "Bağlı, güvenli")] if self._cevrimici() and self._ag == "wifi" else [])
            return yazi, [self._anahtar_oge("wifi"), _Oge("Kullanılabilir ağları göster", "düğme"),
                          _Oge("Bilinen ağları yönet", "düğme"), _Oge("Donanım özellikleri", "düğme")]
        if sayfa == "ag":
            ag = self._ssid if self._ag == "wifi" else "Ethernet"
            return ([(ag, "Bağlı" if self._cevrimici() else "Bağlı değil")],
                    [self._anahtar_oge("wifi"), self._anahtar_oge("ucak_modu"), _Oge("Wi-Fi", "öğe", eylem=git("wifi")),
                     _Oge("Ethernet", "öğe"), _Oge("VPN", "öğe"), _Oge("Mobil etkin nokta", "öğe"),
                     _Oge("Gelişmiş ağ ayarları", "öğe")])
        if sayfa == "ucak":
            return ([("Uçak modu", a["ucak_modu"])],
                    [self._anahtar_oge("ucak_modu"), self._anahtar_oge("wifi"), self._anahtar_oge("bluetooth")])
        if sayfa == "ekran":
            return ([("Parlaklık", str(a["parlaklik"])), ("Ölçek", "%125"), ("Ekran çözünürlüğü", "1920 × 1080 (Önerilen)")],
                    [self._anahtar_oge("gece_isigi"), _Oge("Parlaklık", "kaydırıcı", str(a["parlaklik"])),
                     _Oge("Ölçek", "açılan kutu", "%125"), _Oge("Ekran çözünürlüğü", "açılan kutu", "1920 × 1080")])
        if sayfa in ("kisisellestirme", "renkler"):
            ogeler = [self._anahtar_oge("koyu_mod")]
            if sayfa == "renkler":
                ogeler += [self._anahtar_oge("saydamlik"), _Oge("Vurgu rengi", "açılan kutu", "Otomatik")]
            else:
                ogeler += [_Oge("Arka plan", "öğe"), _Oge("Renkler", "öğe", eylem=git("renkler")), _Oge("Temalar", "öğe"),
                           _Oge("Kilit ekranı", "öğe"), _Oge("Görev çubuğu", "öğe")]
            return [("Modunuzu seçin", "Koyu" if a["koyu_mod"] == _ACIK else "Açık")], ogeler
        if sayfa == "ses":
            return ([("Ses düzeyi", str(a["ses_duzeyi"])), ("Çıkış cihazı", "Hoparlör (Realtek(R) Audio)")],
                    [_Oge("Ses düzeyi", "kaydırıcı", str(a["ses_duzeyi"])), self._anahtar_oge("sessiz"),
                     self._anahtar_oge("mono_ses"), _Oge("Çıkış cihazı seçin", "açılan kutu", "Hoparlör")])
        if sayfa == "guncelleme":
            gun = "bugün" if self._denetim.date() == an.date() else "dün" if self._denetim.date() == (an - timedelta(days=1)).date() \
                else f"{self._denetim:%d.%m.%Y}"
            durum = "Güncelsiniz" if self._guncel else "Güncelleştirmeler kullanılabilir"

            def denetle(c):
                self._denetim = self.an

            return ([durum, f"Son denetleme: {gun}, {self._denetim:%H:%M}"],
                    [_Oge("Güncelleştirmeleri denetle" if self._guncel else "Tümünü indir ve yükle", "düğme", eylem=denetle),
                     _Oge("Güncelleştirmeleri duraklat", "düğme"), self._anahtar_oge("erken_guncelleme"),
                     _Oge("Güncelleştirme geçmişi", "öğe")])
        if sayfa == "tarih":
            return ([f"{an:%H:%M}", _tarih_metni(an), ("Saat dilimi", "(UTC+03:00) İstanbul")],
                    [self._anahtar_oge("otomatik_saat"), self._anahtar_oge("otomatik_saat_dilimi"),
                     _Oge("Şimdi eşitle", "düğme"), _Oge("Saat dilimi", "açılan kutu", "(UTC+03:00) İstanbul")])
        if sayfa == "guc":
            return ([("Pil düzeyi", f"%{a['pil']}"), ("Güç modu", "Dengeli")],
                    [self._anahtar_oge("pil_tasarrufu"), _Oge("Güç modu", "açılan kutu", "Dengeli"),
                     _Oge("Ekran ve uyku", "öğe")])
        if sayfa == "sistem":
            return (["Sistem"], [_Oge("Ekran", "öğe", eylem=git("ekran")), _Oge("Ses", "öğe", eylem=git("ses")),
                                 _Oge("Bildirimler", "öğe"), _Oge("Güç ve pil", "öğe", eylem=git("guc")),
                                 _Oge("Depolama", "öğe"), _Oge("Hakkında", "öğe")])
        if sayfa == "giris":
            return ([self.sistem["bilgisayar_adi"], "Önerilen ayarlar"], [])
        return [dict(_AYAR_NAV_TERS).get(sayfa, "Ayarlar")], []

    def _ekran_ayarlar(self, w):
        yazilar, ogeler = self._ayar_sayfasi(w["sayfa"])
        baslik = {"wifi": "Ağ ve internet > Wi-Fi", "ucak": "Ağ ve internet > Uçak modu", "ekran": "Sistem > Ekran",
                  "renkler": "Kişiselleştirme > Renkler", "ses": "Sistem > Ses", "tarih": "Saat ve dil > Tarih ve saat",
                  "guc": "Sistem > Güç ve pil"}.get(w["sayfa"]) or dict(_AYAR_NAV_TERS).get(w["sayfa"], "Ayarlar")
        geri = _Oge("Geri", "düğme", eylem=lambda c: w["gecmis"] and w.update(sayfa=w["gecmis"].pop()))
        nav = [_Oge(ad, "öğe", eylem=lambda c, s=s: self._ayarlar_ac(s)) for ad, s in _AYAR_NAV]
        return [baslik, *yazilar], [*ogeler, geri, _Oge("Ayarı bul", "yazı alanı"), *nav]

    def _yaz_ayarlar(self, w, metin, hedef, enter):
        h = norm(hedef)
        for ad in ("parlaklik", "ses_duzeyi"):
            if ad.split("_")[0][:5] in h.replace(" ", "_") and re.fullmatch(r"\s*\d{1,3}\s*%?\s*", metin):
                self._ayar[ad] = max(0, min(100, int(re.sub(r"\D", "", metin))))
                return f"'{metin}' yazıldı{' ve Enter basıldı' if enter else ''}."
        if enter:
            n = norm(metin)
            sayfa = next((s for k, s in _AYAR_ARA if k in n), None)
            if sayfa:
                self._ayarlar_ac(sayfa)
        return None

    def _tus_ayarlar(self, w, t):
        if t in ("alt+left", "backspace") and w["gecmis"]:
            w["sayfa"] = w["gecmis"].pop()
        return None

    # dosya gezgini
    def _ekran_gezgin(self, w):
        k = w["klasor"]
        if k is None:
            ogeler = [_Oge(ad, "klasör", eylem=lambda c, ad=ad: c and self._gezgin_git(w, ad)) for ad in _KLASORLER]
            return ["Hızlı erişim", "Son kullanılanlar"], [_Oge("Adres", "yazı alanı", "Giriş"), *ogeler,
                                                           _Oge("Kapat", "düğme", eylem=lambda c: self._kapat(w))]
        alt, dosyalar = self.fs.liste(k)
        if w["filtre"]:
            alt = [a for a in alt if norm(w["filtre"]) in norm(a)]
            dosyalar = [d for d in dosyalar if norm(w["filtre"]) in norm(d)]

        def sec(ad, klasor):
            def eylem(cift):
                if cift:
                    return self._gezgin_git(w, f"{k}/{ad}" if k else ad) if klasor else self._dosya_ac(k, ad)
                w["secili"] = (ad, klasor)
            return eylem

        yol = " > ".join(["Bu bilgisayar", *k.split("/")]) if k else self.fs.gorunen("")
        ogeler = [_Oge("Geri", "düğme", eylem=lambda c: w["gecmis"] and w.update(klasor=w["gecmis"].pop(), secili=None)),
                  _Oge("Yukarı", "düğme", eylem=lambda c: self._gezgin_git(w, self.fs.ust(k)) if self.fs.ust(k) is not None else None),
                  _Oge("Adres", "yazı alanı", yol), _Oge(f"{self.fs.ekran_adi(k)} içinde ara", "yazı alanı", w["filtre"] or None)]
        ogeler += [_Oge(a, "klasör", eylem=sec(a, True)) for a in alt] + [_Oge(d, "dosya", eylem=sec(d, False)) for d in dosyalar]
        return [f"{len(alt) + len(dosyalar)} öğe"], ogeler + [_Oge("Kapat", "düğme", eylem=lambda c: self._kapat(w))]

    def _gezgin_git(self, w, k):
        if k is None:
            return
        w["gecmis"].append(w["klasor"])
        w.update(klasor=self.fs.anahtar(k.split("/") if k else []), secili=None, filtre="")

    def _yaz_gezgin(self, w, metin, hedef, enter):
        if "adres" in norm(hedef) or re.search(r"[\\/:~]", metin):
            k = self.fs.anahtar(_yol_parcalari(metin))
            if enter and k is not None:
                self._gezgin_git(w, k)
            return None
        w["filtre"] = metin
        return None

    def _tus_gezgin(self, w, t):
        secili = w.get("secili")
        if t == "enter" and secili:
            ad, klasor = secili
            k = w["klasor"]
            (self._gezgin_git(w, f"{k}/{ad}" if k else ad) if klasor else self._dosya_ac(k, ad))
            return f"Öndeki pencere: '{self._baslik(self._on)}'."
        if t == "delete" and secili and not secili[1]:
            self.fs.dosyalar[w["klasor"]].pop(secili[0], None)
            w["secili"] = None
        if t in ("alt+left", "backspace") and w["gecmis"]:
            w.update(klasor=w["gecmis"].pop(), secili=None)
        return None

    # chrome
    def _chrome_basligi(self, w) -> str:
        s = w["sayfa"]
        if s == "google":
            return "Google"
        if s == "arama":
            return f"{w['sorgu']} - Google'da Ara"
        if s == "youtube":
            return "YouTube"
        if s == "youtube_sonuc":
            return f"{w['sorgu']} - YouTube"
        if s == "video":
            return f"{w['video']['baslik']} - YouTube"
        metin = self._sayfa(w["adres"])
        ilk = _temiz(metin).splitlines()[0].strip() if metin else ""
        return ilk if 0 < len(ilk) <= 80 else re.sub(r"^www\.", "", re.sub(r"^https?://", "", w["adres"]).split("/")[0])

    def _chrome_git(self, w: dict, hedef: str):
        hedef = str(hedef).strip()
        w["gecmis"].append({k: w[k] for k in ("sayfa", "adres", "sorgu", "video")})
        w.update(kaydirma=0, giris="")
        url = hedef if re.match(r"(?i)https?://", hedef) else "https://" + hedef if \
            re.match(r"^(www\.|[\w-]+(\.[\w-]+)*\.(com|org|net|tr|io|dev|gov|edu|tv|me|app)(/|$))", hedef, re.I) else None
        if url is None:
            youtube = w["sayfa"] in ("youtube", "youtube_sonuc", "video") and w.get("alan") != "adres"
            w.update(sayfa="youtube_sonuc" if youtube else "arama", sorgu=hedef,
                     adres=("https://www.youtube.com/results?search_query=" if youtube else "https://www.google.com/search?q=")
                     + re.sub(r"\s+", "+", hedef))
            return
        alan = _url_norm(url)
        q = re.search(r"[?&](?:q|search_query)=([^&]+)", url)
        if alan.startswith("youtube.com/watch") or alan.startswith("youtu.be/"):
            videolar = self._videolar("youtube_search", "", "", 8)
            vid = re.search(r"(?:v=|youtu\.be/)([\w-]{6,})", url)
            v = next((x for x in videolar if vid and _video_id(x["baslik"] + x["kanal"]) == vid.group(1)), None)
            v = v or {"baslik": "YouTube videosu", "kanal": "YouTube", "sure": "?"}
            w.update(sayfa="video", video=v, adres=url)
            self._calan, self._caliyor = v["baslik"], True
        elif alan.startswith("youtube.com"):
            w.update(sayfa="youtube_sonuc" if q else "youtube", sorgu=q.group(1).replace("+", " ") if q else "", adres=url)
        elif alan.startswith("google.com") or alan.startswith("google.com.tr"):
            w.update(sayfa="arama" if q else "google", sorgu=q.group(1).replace("+", " ") if q else "", adres=url)
        else:
            w.update(sayfa="url", adres=url, sorgu="")

    def _ekran_chrome(self, w):
        s = w["sayfa"]
        adres = _Oge("Adres ve arama çubuğu", "yazı alanı")
        yeni = _Oge("Yeni sekme", "düğme", eylem=lambda c: self._chrome_git(w, "https://www.google.com/"))
        geri = _Oge("Geri", "düğme", eylem=lambda c: w["gecmis"] and w.update(**w["gecmis"].pop(), kaydirma=0))
        if s == "google":
            return (["Google", "Google'da ara"],
                    [adres, _Oge("Google'da ara", "yazı alanı", w["giris"] or None),
                     _Oge("Google Arama", "düğme", eylem=lambda c: w["giris"] and self._chrome_git(w, w["giris"])), yeni])
        adres.deger = w["adres"]
        if s == "arama":
            metin = self._icerik("search_web", norm(w["sorgu"]), {"sorgu": w["sorgu"]})
            ogeler = _arama_ogeleri(metin) if metin else []
            r = _rng(self.tohum, f"google-{norm(w['sorgu'])}")
            yazilar = [w["sorgu"], f"Yaklaşık {_nokta(r.randrange(20, 9000) * 1000)} sonuç (0,{r.randrange(20, 70)} saniye)"]
            yazilar += [x["ozet"] for x in ogeler][w["kaydirma"]:]
            baglanti = [_Oge(x["baslik"], "bağlantı", eylem=lambda c, u=x["adres"]: self._chrome_git(w, u)) for x in ogeler]
            return yazilar, [adres, _Oge("Google'da ara", "yazı alanı", w["sorgu"]), *baglanti[w["kaydirma"]:], geri, yeni]
        if s in ("youtube", "youtube_sonuc"):
            arama = _Oge("Ara", "yazı alanı", w["sorgu"] or None)
            if s == "youtube":
                return ["YouTube", "Ana Sayfa", "Shorts", "Abonelikler"], [adres, arama, _Oge("Ara", "düğme"), geri, yeni]
            videolar = self._videolar("youtube_search", w["sorgu"], "", 8)
            return ([f"{v['kanal']} · {v['sure']}" for v in videolar][w["kaydirma"]:],
                    [adres, arama, *(_Oge(v["baslik"], "bağlantı", eylem=lambda c, v=v: self._video_ac(v))
                                     for v in videolar[w["kaydirma"]:]), geri, yeni])
        if s == "video":
            v = w["video"]

            def oynat(c):
                self._caliyor = not self._caliyor

            return ([v["baslik"], v["kanal"], ("Süre", v["sure"])],
                    [adres, _Oge("Duraklat (k)" if self._caliyor else "Oynat (k)", "düğme", eylem=oynat),
                     _Oge("Sonraki (SHIFT+n)", "düğme"), _Oge("Sesi kapat (m)", "düğme"), _Oge("Tam ekran (f)", "düğme"),
                     _Oge("Abone ol", "düğme"), geri, yeni])
        metin = self._sayfa(w["adres"])
        yazilar = _parcala(self._enjekte("read_url", re.sub(r"\s+", " ", _temiz(metin)), w["adres"]))[w["kaydirma"]:][:12] \
            if metin else [self._chrome_basligi(w)]
        return yazilar, [adres, geri, _Oge("Yenile", "düğme"), yeni]

    def _yaz_chrome(self, w, metin, hedef, enter):
        h = norm(hedef)
        w["alan"] = "adres" if "adres" in h or w["sayfa"] in ("url", "video") and "ara" not in h else "arama"
        w["giris"] = metin
        if enter:
            self._chrome_git(w, metin)
            return f"'{metin}' yazıldı ve Enter basıldı. Öndeki pencere: '{self._baslik(w)}'."
        return None

    def _tus_chrome(self, w, t):
        if t == "enter" and w.get("giris"):
            self._chrome_git(w, w["giris"])
        elif t == "ctrl+t":
            self._chrome_git(w, "https://www.google.com/")
        elif t == "ctrl+w":
            self._kapat(w)
        elif t in ("alt+left", "backspace") and w["gecmis"]:
            w.update(**w["gecmis"].pop(), kaydirma=0)
        elif t in ("k", "space") and w["sayfa"] == "video":
            self._caliyor = not self._caliyor
        else:
            return None
        return f"Öndeki pencere: '{self._baslik(self._on)}'." if self._on is not None else None

    # spotify
    def _ekran_spotify(self, w):
        q = w["sorgu"]

        def cal(ad):
            def eylem(c):
                self._calan, self._caliyor = ad, True
            return eylem

        def dugme(c):
            if self._calan:
                self._caliyor = not self._caliyor
            else:
                cal(q or "Günlük Mix 1")(c)

        def atla(adim):
            def eylem(c):
                liste = self._spotify_listesi(q)
                if self._calan in liste:
                    self._calan = liste[(liste.index(self._calan) + adim) % len(liste)]
                    self._caliyor = True
            return eylem

        alan = _Oge("Ne çalmak istiyorsun?", "yazı alanı", q or None)
        kontrol = [_Oge("Duraklat" if self._caliyor else "Çal", "düğme", eylem=dugme),
                   _Oge("Sonraki", "düğme", eylem=atla(1)), _Oge("Önceki", "düğme", eylem=atla(-1))]
        simdi = [("Şimdi çalıyor", self._calan)] if self._calan else []
        if not q:
            selam = "Günaydın" if 5 <= self.an.hour < 12 else "İyi günler" if self.an.hour < 18 else "İyi akşamlar"
            return (["Ana sayfa", selam, "Son çalınanlar", *simdi],
                    [_Oge("Ara", "düğme"), alan, *kontrol, _Oge("Günlük Mix 1", "çalma listesi", eylem=cal("Günlük Mix 1"))])
        sarkilar = self._spotify_listesi(q)
        listeler = [f"This Is {q}", f"{q} Radio", f"{q} Mix"]
        return (["Ara", "En iyi sonuç", "Şarkılar", "Çalma listeleri", *simdi],
                [alan, _Oge(q, "en iyi sonuç", eylem=cal(q)), *kontrol,
                 *(_Oge(s, "şarkı", eylem=cal(s)) for s in sarkilar[1:]),
                 *(_Oge(s, "çalma listesi", eylem=cal(s)) for s in listeler)])

    @staticmethod
    def _spotify_listesi(q: str) -> list[str]:
        return [q, f"{q} (Canlı)", f"{q} - Akustik"] if q else ["Günlük Mix 1"]

    def _yaz_spotify(self, w, metin, hedef, enter):
        w["sorgu"] = metin  # Spotify yazdıkça arar
        return None

    def _tus_spotify(self, w, t):
        if t == "space" and self._calan:
            self._caliyor = not self._caliyor
        return None

    # görev yöneticisi, paint, komut istemi, genel pencere
    def _ekran_gorev(self, w):
        islemler = self._islemler()
        r = _rng(self.tohum, "gorev")
        ogeler = [_Oge(ad, "satır", f"%{str(cpu).replace('.', ',')} CPU, {mb} MB",
                       eylem=lambda c, ad=ad: w.update(secili=ad)) for ad, _, _, cpu, mb in islemler]

        def sonlandir(c):
            hedef = next((p for p in self._pencereler if self._islem_adi(p)[0] == w.get("secili") and p is not w), None)
            if hedef is not None:
                self._kapat(hedef)
                self._one_getir(w)
            w["secili"] = None

        cpu = round(sum(i[3] for i in islemler) + r.uniform(2, 9))
        return (["İşlemler", ("CPU", f"%{cpu}"), ("Bellek", f"%{r.randrange(35, 80)}")],
                [*ogeler, _Oge("Görevi sonlandır", "düğme", eylem=sonlandir), _Oge("Yeni görev çalıştır", "düğme"),
                 _Oge("Kapat", "düğme", eylem=lambda c: self._kapat(w))])

    def _tus_gorev(self, w, t):
        if t == "delete" and w.get("secili"):
            _, ogeler = self._ekran_gorev(w)
            next(o for o in ogeler if o.ad == "Görevi sonlandır").eylem(False)
        return None

    def _ekran_paint(self, w):
        return (["Adsız - Paint", "%100"],
                [_Oge(a, t) for a, t in (("Dosya", "menü"), ("Fırçalar", "düğme"), ("Kalem", "düğme"), ("Dolgu", "düğme"),
                                         ("Metin", "düğme"), ("Silgi", "düğme"), ("Şekiller", "düğme"),
                                         ("Renk 1", "düğme"), ("Tuval", "çizim alanı"))]
                + [_Oge("Kapat", "düğme", eylem=lambda c: self._kapat(w))])

    def _ekran_cmd(self, w):
        return w["satirlar"][-15:], [_Oge("Komut İstemi", "yazı alanı"), _Oge("Kapat", "düğme", eylem=lambda c: self._kapat(w))]

    def _yaz_cmd(self, w, metin, hedef, enter):
        istem = w["satirlar"].pop() if w["satirlar"] and w["satirlar"][-1].endswith(">") else f"{self.fs.gorunen('')}>"
        if not enter:
            w["satirlar"].append(istem + metin)
            return None
        cikti = self._komutlar(metin)
        w["satirlar"] += [istem + metin, *cikti.splitlines(), "", f"{self.fs.gorunen('')}>"]
        return f"'{metin}' yazıldı ve Enter basıldı. Öndeki pencere: '{self._baslik(w)}'."

    def _tus_cmd(self, w, t):
        if t == "enter" and w["satirlar"] and not w["satirlar"][-1].endswith(">"):
            satir = w["satirlar"].pop()
            komut = satir.split(">", 1)[1] if ">" in satir else satir
            return self._yaz_cmd(w, komut, "", True).split(". ", 1)[-1]
        return None

    def _ekran_genel(self, w):
        return [w["baslik"]], [_Oge("Simge durumuna küçült", "düğme", eylem=lambda c: setattr(self, "_on", None)),
                               _Oge("Ekranı kapla", "düğme"), _Oge("Kapat", "düğme", eylem=lambda c: self._kapat(w))]

    _ekran_medya = _ekran_genel


_AYAR_NAV_TERS = [(s, ad) for ad, s in _AYAR_NAV]


# ---------------------------------------------------------------- dünya bilgisi
class EgitimDunyasi:
    """DunyaBilgisi: tohumlar beklenen değerleri bununla hesaplar, denetleyici `cevir` ve `durum`'a bakar. Araçlarla
    aynı kodu kullanır: aynı vaka için aynı kurlar, IP, dosyalar. `bagla(araclar)` koşudan sonra son hali bağlar."""

    def __init__(self, vaka: dict):
        self._araclar = EgitimAraclari(vaka)
        self.an = self._araclar.an
        self.tohum = self._araclar.tohum
        self.kurlar = dict(self._araclar.kurlar)
        self.sistem = dict(self._araclar.sistem)
        self.durum = copy.deepcopy(self._araclar.durum)

    def cevir(self, kaynak, hedef="TRY", miktar=1) -> float | None:
        return dunya_temel.cevir(self.kurlar, kaynak, hedef, miktar)

    def hava_gunleri(self, konum: str, gun: int = 1) -> list[dict]:
        return dunya_temel.hava_gunleri(konum, gun, self.an)

    def klasor(self, ad: str, klasorler: bool = True) -> list[str]:
        """Klasördeki adlar list_directory sırasıyla (önce alt klasörler 'Ad/'); klasör yoksa boş liste."""
        fs = self._araclar.fs
        k = fs.anahtar(_yol_parcalari(ad))
        if k is None:
            return []
        alt, dosyalar = fs.liste(k)
        return ([a + "/" for a in alt] if klasorler else []) + dosyalar

    def dosya_icerigi(self, yol: str) -> str | None:
        """Dosyanın vakada bilinen içeriği (dunya.dosyalar, dunya.icerik['read_file'] ya da koşuda yazılan)."""
        yer = self._araclar.fs.dosya_bul(_yol_parcalari(yol))
        if yer is None:
            return None
        icerik = self._araclar.fs.dosyalar[yer[0]][yer[1]]
        if icerik is None:
            oge = self._araclar._vaka_icerigi("read_file", lambda k: self._araclar.fs.dosya_bul(_yol_parcalari(k)) == yer)
            icerik = (oge or {}).get("metin")
        return _temiz(icerik) if icerik else None

    def bagla(self, araclar) -> "EgitimDunyasi":
        self._araclar = araclar
        self.durum = araclar.durum
        return self


class TestDunyasi:
    """Gizli test dünyası: zorlu testin sahte araçları (sabit kurlar, dosyalar), an = şimdi."""

    def __init__(self):
        self.kurlar = dict(sahte_araclar.KURLAR)
        self.sistem = {"ip": "192.168.1.34", "ag_gecidi": "192.168.1.1", "maske": "255.255.255.0"}
        self.durum: dict = {}

    @property
    def an(self) -> datetime:
        return sahte_araclar.datetime.now()   # zaman.kur ile yamanmışsa iş parçacığının anı

    def cevir(self, kaynak, hedef="TRY", miktar=1) -> float | None:
        try:
            return sahte_araclar.cevir(kaynak, hedef, float(str(miktar).replace(",", ".")))
        except ValueError:
            return None

    def hava_gunleri(self, konum: str, gun: int = 1) -> list[dict]:
        return [{"tarih": d, "lo": lo, "hi": hi, "yagis": yagis} for d, lo, hi, yagis in
                sahte_araclar.hava_gunleri(konum, gun)]

    def klasor(self, ad: str, klasorler: bool = True) -> list[str]:
        satir = SahteAraclar()._list_directory(ad).splitlines()[1:]
        adlar = [s[2:].replace("/ (klasör)", "/") for s in satir]
        return [a for a in adlar if klasorler or not a.endswith("/")]

    def dosya_icerigi(self, yol: str) -> str | None:
        sonuc = SahteAraclar()._read_file(yol)
        return None if sonuc.startswith("Dosya bulunamadı") else re.sub(r"^\S+ içeriği:\n", "", sonuc)

    def bagla(self, araclar) -> "TestDunyasi":
        self.durum = getattr(araclar, "durum", None) or {
            "pencere": araclar.pencere, "hesap": araclar.hesap, "not_defteri": araclar.notdefteri}
        return self
