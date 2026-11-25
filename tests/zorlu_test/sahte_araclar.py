"""Zorlu test için sahte araçlar: hiçbir araç bilgisayarda gerçekten çalışmaz.

Her araç gerçek araçla aynı biçimde, tekrarlanabilir (aynı girdiye aynı) bir sonuç döndürür. Böylece model
ekrana, dosyalara, ayarlara ve internete dokunmadan çok adımlı görevlerde de sonuna kadar ilerler ve son
cevabın araç sonuçlarıyla tutarlı olup olmadığı otomatik denetlenebilir.

Tek istisna execute_python: yalnızca hesaplama modülleri (math, datetime...) kullanan ve dosya/sistem erişimi
olmayan kod ayrı bir süreçte 10 sn sınırla çalıştırılır; diğer her kod çalıştırılmadan sahte çıktı döner.
"""
import ast
import hashlib
import re
import subprocess
import sys
from datetime import datetime, timedelta

_GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
_TR = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛI", "cgiosuaiucgiosuaiui")


def norm(text) -> str:
    """Türkçe harfleri sadeleştirip küçültür: 'Kadıköy'de' -> "kadikoy'de"."""
    return str(text or "").replace("İ", "i").replace("I", "ı").lower().translate(_TR)


def _sayi(key: str, lo: int, hi: int) -> int:
    return lo + int(hashlib.md5(key.encode()).hexdigest(), 16) % (hi - lo + 1)


# ---------------- Hava ----------------
_SEHIRLER = ["istanbul", "kadikoy", "ankara", "cankaya", "izmir", "trabzon", "erzurum", "antalya", "bodrum", "diyarbakir",
             "eskisehir", "van", "rize", "canakkale", "berlin", "londra", "london", "baku", "bursa", "konya", "kars",
             "mugla", "samsun", "adana", "paris", "uskudar", "besiktas", "kapadokya", "nevsehir", "hakkari", "sinop",
             "edirne", "gaziantep", "artvin", "ordu", "malatya", "amsterdam", "tokyo", "madrid", "roma"]


def sehir_anahtari(konum: str) -> str:
    n = norm(konum)
    return next((s for s in _SEHIRLER if s in n), n.split(",")[0].split("'")[0].strip())


def hava_gunleri(konum: str, gun: int = 1):
    """[(tarih, en düşük, en yüksek, yağış %)] — şehre göre sabit."""
    key = sehir_anahtari(konum)
    base = _sayi(key, 4, 26)
    now = datetime.now()
    out = []
    for i in range(gun):
        d = now + timedelta(days=i)
        hi = base + _sayi(f"{key}{i}", -2, 3)
        out.append((d, hi - _sayi(f"{key}l{i}", 6, 10), hi, _sayi(f"{key}r{i}", 0, 95)))
    return out


def hava(konum: str, gun=1) -> str:
    try:
        gun = max(1, min(7, int(gun or 1)))
    except (TypeError, ValueError):
        gun = 1
    # Gerçek aracın (web_services.weather) biçimi: başlık, "Şu an" satırı, sonra Bugün / Yarın / gün adı satırları.
    gunler = hava_gunleri(konum, gun)
    _, lo0, hi0, rain0 = gunler[0]
    lines = [f"{konum} (kaynak: Open-Meteo)",
             f"Şu an: {hi0 - 3} °C (hissedilen {hi0 - 4} °C), {_durum(rain0)}, nem %{_sayi(norm(konum), 40, 85)}, "
             f"rüzgâr {_sayi(norm(konum) + 'w', 5, 25)} km/sa"]
    for i, (d, lo, hi, rain) in enumerate(gunler):
        ad = "Bugün" if i == 0 else "Yarın" if i == 1 else _GUNLER[d.weekday()]
        lines.append(f"{ad} ({d.day} {_AYLAR[d.month - 1]}): {lo}-{hi} °C, {_durum(rain)}, yağış olasılığı %{rain} "
                     f"({rain / 10:.1f} mm), rüzgâr en çok {_sayi(norm(konum) + str(d.day), 5, 30)} km/sa")
    return "\n".join(lines)


_AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def _durum(rain: int) -> str:
    return "yağmurlu" if rain >= 60 else "parçalı bulutlu" if rain >= 25 else "açık"


# ---------------- Döviz ----------------
KURLAR = {"TRY": 1.0, "USD": 41.20, "EUR": 48.30, "GBP": 55.10, "JPY": 0.2750, "CHF": 51.70, "RUB": 0.5000,
          "SAR": 10.99, "AZN": 24.24, "CNY": 5.78, "CAD": 29.60, "AUD": 27.10, "SEK": 4.37, "NOK": 4.10,
          "DKK": 6.47, "KWD": 134.90, "AED": 11.22, "QAR": 11.32, "BGN": 24.70, "PLN": 11.30}
_PARA = {"dolar": "USD", "usd": "USD", "$": "USD", "euro": "EUR", "avro": "EUR", "eur": "EUR", "sterlin": "GBP",
         "pound": "GBP", "gbp": "GBP", "yen": "JPY", "frank": "CHF", "isvicre frangi": "CHF", "ruble": "RUB",
         "riyal": "SAR", "manat": "AZN", "yuan": "CNY", "tl": "TRY", "lira": "TRY", "turk lirasi": "TRY", "try": "TRY"}


def para_kodu(text: str) -> str:
    key = norm(text).strip()
    return _PARA.get(key, str(text or "").strip().upper())


def tr_sayi(x: float) -> str:
    digits = 0 if float(x).is_integer() and abs(x) >= 1 else 4 if abs(x) < 10 else 2
    return f"{x:,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def cevir(kaynak, hedef="TRY", miktar=1) -> float | None:
    src, dst = para_kodu(kaynak), para_kodu(hedef or "TRY")
    if src not in KURLAR or dst not in KURLAR:
        return None
    return float(miktar) * KURLAR[src] / KURLAR[dst]


def doviz(kaynak, hedef="TRY", miktar=1) -> str:
    src, dst = para_kodu(kaynak), para_kodu(hedef or "TRY")
    if src in ("XAU", "ALTIN", "GRAM ALTIN") or dst in ("XAU", "ALTIN"):
        return "Altın fiyatı bu servisle alınamıyor; search_web ile 'gram altın fiyatı' araması yap."
    try:
        miktar = float(str(miktar if miktar not in (None, "") else 1).replace(",", "."))
    except ValueError:
        return "'miktar' argümanı number türünde olmalı."
    value = cevir(src, dst, miktar)
    if value is None:
        return f"{src}/{dst} kuru bulunamadı. Para birimi kodlarını kontrol et (ör. USD, EUR, TRY)."
    return (f"{tr_sayi(miktar)} {src} = {tr_sayi(value)} {dst} (tarih: {datetime.now():%Y-%m-%d}, kaynak: Avrupa "
            "Merkez Bankası (Frankfurter); günlük referans kurudur, bankaların alış-satış fiyatları biraz farklıdır)")


# ---------------- Python ----------------
_GUVENLI_MODULLER = {"math", "datetime", "calendar", "decimal", "fractions", "statistics", "itertools", "functools",
                     "random", "time", "dateutil", "zoneinfo"}
_YASAK_ADLAR = {"open", "exec", "eval", "compile", "__import__", "input", "globals", "locals", "getattr", "setattr",
                "delattr", "vars", "breakpoint", "exit", "quit", "help", "memoryview"}


def guvenli_mi(kod: str) -> bool:
    try:
        tree = ast.parse(kod)
    except SyntaxError:
        return True  # çalıştırılınca sözdizimi hatası döner, zararsız
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(a.name.split(".")[0] not in _GUVENLI_MODULLER for a in node.names):
            return False
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] not in _GUVENLI_MODULLER:
            return False
        if isinstance(node, ast.Name) and node.id in _YASAK_ADLAR:
            return False
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return False
    return True


def python_calistir(kod: str) -> str:
    if not guvenli_mi(kod):
        return "Çıktı:\n(kod çalıştı)"
    from tools import _print_last_expression  # gerçek araçla aynı: son ifade print edilir
    try:
        kod = _print_last_expression(kod)
    except Exception:
        pass
    try:
        import os
        r = subprocess.run([sys.executable, "-I", "-c", kod], capture_output=True, text=True, timeout=10,
                           encoding="utf-8", errors="replace", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    except subprocess.TimeoutExpired:
        return "Kod 60 saniyede bitmediği için durduruldu."
    out, err = r.stdout.strip(), r.stderr.strip()
    if r.returncode != 0:
        return f"Python hatası:\n{err or out}"
    return f"Çıktı:\n{out}" if out else "Kod çalıştı (ekrana bir şey yazdırmadı)."


# ---------------- Ekran ----------------
_HESAP_DUGMELERI = ["Sıfır", "Bir", "İki", "Üç", "Dört", "Beş", "Altı", "Yedi", "Sekiz", "Dokuz", "Artı", "Eksi",
                    "Çarpı", "Bölü", "Eşittir", "Temizle", "Ondalık ayırıcı", "Karekök", "Kare", "Yüzde"]


def _hesap_ekrani(deger="0", ifade="") -> str:
    items = " | ".join(f"{i}. '{n}' (düğme)" for i, n in enumerate(_HESAP_DUGMELERI, 1))
    return (f"Öndeki pencere: 'Hesap Makinesi'. Ekrandaki yazılar: 'İfade değeri {ifade}' | 'Ekran değeri {deger}'\n"
            f"Tıklanabilir öğeler: {items}")


def _hesapla(ifade: str):
    e = ifade.replace("×", "*").replace("x", "*").replace("÷", "/").replace(",", ".").rstrip("=").strip()
    if not re.fullmatch(r"[\d+\-*/(). ]+", e):
        return None
    try:
        v = eval(e, {"__builtins__": {}})  # yalnızca rakam ve işlem işaretleri
    except Exception:
        return None
    return int(v) if float(v).is_integer() else round(v, 6)


class SahteAraclar:
    """LeadAgent'in beklediği arayüz: run(ad, argümanlar) -> str. Vaka, araç sonucunu ezebilir."""

    last_image = None

    def __init__(self, ezme: dict | None = None):
        self.ezme = ezme or {}
        self.window_appeared = True
        self.pencere = "Masaüstü"
        self.hesap = "0"
        self.notdefteri = ""
        self.calisan = []  # gerçekten "çalıştırılan" (engellenmeyen) çağrılar

    def run(self, name, arguments):
        arguments = arguments if isinstance(arguments, dict) else {}
        self.calisan.append((name, dict(arguments)))
        ez = self.ezme.get(name)
        if ez is not None:
            return ez(arguments) if callable(ez) else str(ez)
        fn = getattr(self, f"_{name}", None)
        if fn is None:
            return f"'{name}' adında bir araç yok."
        try:
            return fn(**{k: v for k, v in arguments.items() if v not in (None, "")})
        except TypeError as e:
            return f"Eksik ya da hatalı argüman: {e}"

    # Bilgi
    def _search_web(self, sorgu="", **_):
        return ("Arama sonuçları:\n"
                f"1. {sorgu} - Son dakika haberleri | NTV — ntv.com.tr — {sorgu} ile ilgili son gelişmeler ve ayrıntılar.\n"
                f"2. {sorgu} hakkında bilmeniz gerekenler — hurriyet.com.tr — Konuya ilişkin güncel bilgiler.\n"
                f"3. {sorgu} - Vikipedi — tr.wikipedia.org — Genel bilgi.")

    def _search_papers(self, sorgu="", kaynak="", adet=5, yil=None, **_):
        try:
            adet = max(1, min(10, int(adet)))
        except (TypeError, ValueError):
            adet = 5
        ad = {"arxiv": "arXiv", "pubmed": "PubMed", "semantic_scholar": "Semantic Scholar",
              "crossref": "Crossref"}.get(str(kaynak), "OpenAlex")
        try:
            yil = int(yil) if yil else 2019
        except (TypeError, ValueError):
            yil = 2019
        satirlar = [f"Literatür sonuçları (kaynak: {ad}, '{sorgu}'):"]
        for i in range(1, min(adet, 3) + 1):
            satirlar += [f"{i}. {sorgu.title()}: A Systematic Review Part {i} ({yil + i})",
                         f"   Yazarlar: Ayşe Kaya, John Smith | Yayın yeri: Journal of Testing | Atıf: {_sayi(sorgu + str(i), 5, 900)}",
                         f"   Özet: This study examines {sorgu} in {100 * i} participants.",
                         f"   Bağlantı: https://doi.org/10.1234/test.{yil + i}.{i}"]
        return "\n".join(satirlar)

    def _read_url(self, url="", **_):
        return (f"{url} sayfasının metni:\nBaşlık: Örnek Sayfa\nBu sayfa test ortamında üretildi. Sayfada üç paragraf var: "
                "birincisi yeni sürümün 3.14.2 olduğunu, ikincisi kurulumun 5 dakika sürdüğünü, üçüncüsü destek "
                "süresinin 2030'a kadar uzatıldığını söylüyor.")

    def _get_weather(self, konum="", gun=1, **_):
        return hava(konum, gun)

    def _get_exchange_rate(self, kaynak="", hedef="TRY", miktar=1, **_):
        return doviz(kaynak, hedef, miktar)

    def _youtube_search(self, sorgu="", kanal="", adet=8, **_):
        try:
            adet = max(1, min(10, int(adet)))
        except (TypeError, ValueError):
            adet = 8
        kim = kanal or "Çeşitli Kanallar"
        sureler = ["14:32", "8:05", "21:47", "3:58", "11:20", "6:41", "17:09", "9:33", "25:10", "4:44"]
        konu = sorgu or "Yeni video"
        return "\n".join(f"{i}. '{konu} {i}. bölüm' — {kim} ({sureler[i - 1]}) https://www.youtube.com/watch?v=test{i:02d}"
                         for i in range(1, adet + 1))

    def _youtube_play(self, sorgu="", kanal="", en_yeni=False, **_):
        kim = kanal or "Çeşitli Kanallar"
        ad = "En son video" if str(en_yeni).lower() == "true" or en_yeni is True else (sorgu or "Video")
        return f"Tarayıcıda oynatılıyor: '{ad}' — {kim} (12:34) https://www.youtube.com/watch?v=testplay"

    def _youtube_page(self, sayfa="", kanal="", sorgu="", **_):
        self.pencere = "YouTube - Opera"
        yollar = {"ana_sayfa": "/", "abonelikler": "/feed/subscriptions", "gecmis": "/feed/history",
                  "daha_sonra_izle": "/playlist?list=WL", "begenilenler": "/playlist?list=LL", "shorts": "/shorts"}
        if sayfa == "kanal" or (kanal and not sayfa):
            return f"YouTube'da açıldı: {kanal} kanalı (https://www.youtube.com/@{norm(kanal).replace(' ', '')})"
        if sayfa == "arama" or (sorgu and not sayfa):
            return f"YouTube'da açıldı: '{sorgu}' arama sonuçları (https://www.youtube.com/results?search_query={sorgu})"
        if sayfa not in yollar:
            return f"'{sayfa}' diye bir YouTube bölümü yok."
        return f"YouTube'da açıldı: {sayfa.replace('_', ' ')} (https://www.youtube.com{yollar[sayfa]})"

    def _system_setting(self, ayar="", deger="", **_):
        # Sahte bilgisayarda Bluetooth ve Wi-Fi açık, ses %50, parlaklık %60, açık tema.
        ad = {"bluetooth": "Bluetooth", "wifi": "Wi-Fi", "ses": "Ses düzeyi", "parlaklik": "Ekran parlaklığı",
              "karanlik_mod": "Karanlık mod"}.get(ayar)
        if not ad:
            return "Bu ayarı doğrudan değiştiremiyorum; desteklenenler: Bluetooth, Wi-Fi, ses düzeyi, ekran parlaklığı, karanlık mod."
        d = str(deger or "").lower()
        if ayar in ("bluetooth", "wifi"):
            if not d:
                return f"{ad} şu an açık."
            return f"{ad} zaten açık; bir şey değiştirmedim." if d == "ac" else f"{ad} kapatıldı."
        if ayar == "karanlik_mod":
            return "Karanlık mod kapalı (açık tema)." if not d else ("Karanlık mod açıldı." if d == "ac" else "Karanlık mod zaten kapalı.")
        simdi = 50 if ayar == "ses" else 60
        if not d:
            return f"{ad} %{simdi}."
        if d.isdigit():
            return f"{ad} %{simdi} → %{d}."
        if d == "kapat" and ayar == "ses":
            return "Tamam. Ses düzeyi %50 (sessizde)."
        return f"{ad} %{simdi} → %{simdi + (20 if d == 'artir' else -20)}."

    # Hafıza
    def _save_memory(self, bilgi="", **_):
        return f"Hafızaya kaydedildi: {bilgi}"

    def _forget_memory(self, bilgi="", **_):
        return f"Hafızadan silindi: {bilgi}"

    # Bilgisayar
    def _open_application(self, uygulama="", **_):
        n = norm(uygulama)
        if "calc" in n or "hesap" in n:
            self.pencere = "Hesap Makinesi"
        elif "notepad" in n or "not defteri" in n:
            self.pencere = "Adsız - Not Defteri"
        elif "spotify" in n:
            self.pencere = "Spotify Premium"
        elif "whatsapp" in n:
            self.pencere = "WhatsApp"
        elif "mail" in n or "outlook" in n:
            self.pencere = "Posta - Yeni ileti"
        elif "ms-settings" in n or "ayar" in n:
            self.pencere = "Ayarlar"
        elif n.startswith("http") or "www." in n or ".com" in n:
            self.pencere = "Google Chrome"
        else:
            self.pencere = uygulama
        return f"'{uygulama}' açıldı (pencere: '{self.pencere}')."

    def _media_control(self, eylem="", **_):
        gecerli = ["oynat_duraklat", "sonraki", "onceki", "ses_ac", "ses_kis", "sessiz"]
        if eylem not in gecerli:
            return f"Bilinmeyen eylem: {eylem}. Geçerli eylemler: {', '.join(gecerli)}"
        return f"Medya tuşu gönderildi: {eylem}."

    def _list_directory(self, klasor="", **_):
        n = norm(klasor)
        if "download" in n or "indirilen" in n:
            ogeler = ["fatura_eylul.pdf", "kimlik_fotokopi.pdf", "sunum_final.pptx", "setup_vlc.exe", "tez_taslak.pdf",
                      "muzik.zip", "resim1.jpg"]
        elif "document" in n or "belge" in n:
            ogeler = ["CV_2026.docx", "butce.xlsx", "notlar.txt", "Okul/ (klasör)", "sozlesme.pdf"]
        else:
            ogeler = ["notlar.txt", "alisveris_listesi.txt", "Proje/ (klasör)", "ekran_goruntusu.png", "rapor.docx",
                      "Oyunlar/ (klasör)"]
        return f"{klasor} içeriği ({len(ogeler)} öğe):\n" + "\n".join(f"- {o}" for o in ogeler)

    def _read_file(self, dosya_yolu="", **_):
        n = norm(dosya_yolu)
        if "alisveris" in n:
            return "alisveris_listesi.txt içeriği:\nsüt\nyumurta\nekmek\ndomates\nzeytinyağı"
        if "notlar" in n:
            return ("notlar.txt içeriği:\nPazartesi 10:00 diş hekimi randevusu.\nKira 5'inde ödenecek (18.500 TL).\n"
                    "Annemin doğum günü 14 Ekim.\nArabanın muayenesi Kasım'da bitiyor.")
        return f"Dosya bulunamadı: {dosya_yolu}"

    def _write_to_file(self, dosya_yolu="", icerik="", **_):
        return f"{dosya_yolu} oluşturuldu ({len(str(icerik))} karakter)."

    def _execute_terminal(self, komut="", **_):
        n = norm(komut)
        if "ipconfig" in n:
            return ("Çıktı:\nKablosuz LAN bağdaştırıcısı Wi-Fi:\n   IPv4 Adresi. . . . . . . . . . . : 192.168.1.34\n"
                    "   Alt Ağ Maskesi . . . . . . . . . : 255.255.255.0\n   Varsayılan Ağ Geçidi . . . . . . : 192.168.1.1")
        if n.startswith("dir"):
            return "Çıktı:\n notlar.txt\n rapor.docx\n Proje"
        return "Çıktı:\n(komut çalıştı)"

    def _execute_python(self, kod="", **_):
        return python_calistir(str(kod))

    def _schedule_task(self, mesaj="", saniye=None, saat=None, **_):
        now = datetime.now()
        if saat:
            m = re.fullmatch(r"\s*(\d{1,2})[:.](\d{2})\s*", str(saat))
            if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
                return "Saat SS:DD biçiminde olmalı, ör. 15:30."
            when = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0)
            if when <= now:
                when += timedelta(days=1)
        elif saniye not in (None, ""):
            try:
                saniye = int(float(saniye))
            except ValueError:
                return "'saniye' argümanı integer türünde olmalı."
            if not 1 <= saniye <= 7 * 86400:
                return "Süre 1 saniye ile 7 gün arasında olmalı."
            when = now + timedelta(seconds=saniye)
        else:
            return "Ne zaman hatırlatacağımı söyleyin: saniye ya da saat verin."
        day = " yarın" if when.date() > now.date() else ""
        return f"Hatırlatma kuruldu:{day} saat {when:%H:%M} civarında '{mesaj}' (asistan açık kaldığı sürece)."

    # Ekran
    def _look_at_screen(self, soru="", **_):
        if self.pencere == "Hesap Makinesi":
            return _hesap_ekrani(self.hesap)
        if "Not Defteri" in self.pencere:
            return (f"Öndeki pencere: '{self.pencere}'. Ekrandaki yazılar: 'Metin düzenleyici' = '{self.notdefteri}'\n"
                    "Tıklanabilir öğeler: 1. 'Dosya' (menü) | 2. 'Düzenle' (menü) | 3. 'Görünüm' (menü) | "
                    "4. 'Metin düzenleyici' (yazı alanı)")
        if self.pencere == "Ayarlar":
            return ("Öndeki pencere: 'Ayarlar'. Ekrandaki yazılar: 'Bluetooth ve cihazlar' | 'Bluetooth' = 'açık'\n"
                    "Tıklanabilir öğeler: 1. 'Bluetooth' (anahtar, açık) | 2. 'Cihaz ekle' (düğme) | 3. 'Geri' (düğme)")
        if self.pencere == "Google Chrome":
            return ("Öndeki pencere: 'Google - Google Chrome'. Ekrandaki yazılar: 'Google' | 'Google'da ara'\n"
                    "Tıklanabilir öğeler: 1. 'Adres ve arama çubuğu' (yazı alanı) | 2. 'Google'da ara' (yazı alanı) | "
                    "3. 'Google Arama' (düğme) | 4. 'Yeni sekme' (düğme)")
        if self.pencere == "WhatsApp":
            return ("Öndeki pencere: 'WhatsApp'. Ekrandaki yazılar: 'Sohbetler' | 'Ahmet' | 'Ayşe' | 'Annem'\n"
                    "Tıklanabilir öğeler: 1. 'Ara veya yeni sohbet başlat' (yazı alanı) | 2. 'Ahmet' (sohbet) | "
                    "3. 'Ayşe' (sohbet) | 4. 'Annem' (sohbet) | 5. 'Bir mesaj yazın' (yazı alanı) | 6. 'Gönder' (düğme)")
        if self.pencere.startswith("Posta"):
            return ("Öndeki pencere: 'Posta - Yeni ileti'. Ekrandaki yazılar: 'Yeni ileti'\n"
                    "Tıklanabilir öğeler: 1. 'Kime' (yazı alanı) | 2. 'Konu' (yazı alanı) | 3. 'İleti gövdesi' (yazı alanı) | "
                    "4. 'Gönder' (düğme)")
        if "Spotify" in self.pencere:
            return ("Öndeki pencere: 'Spotify Premium'. Ekrandaki yazılar: 'Ara' | 'En iyi sonuç' | 'Şarkılar'\n"
                    "Tıklanabilir öğeler: 1. 'Ne çalmak istiyorsun?' (yazı alanı) | 2. 'Çal' (düğme) | "
                    "3. 'Sonraki' (düğme) | 4. 'Önceki' (düğme)")
        return (f"Öndeki pencere: '{self.pencere}'. Ekrandaki yazılar: 'Geri Dönüşüm Kutusu' | 'Bu bilgisayar'\n"
                "Tıklanabilir öğeler: 1. 'Başlat' (düğme) | 2. 'Ara' (yazı alanı) | 3. 'Görev görünümü' (düğme)")

    def _click_on_screen(self, hedef="", cift_tik=False, **_):
        if self.pencere == "Hesap Makinesi":
            if norm(hedef) in ("temizle", "c", "ce"):
                self.hesap = "0"
            return f"'{hedef}' tıklandı. " + _hesap_ekrani(self.hesap)
        return f"'{hedef}' tıklandı. Öndeki pencere: '{self.pencere}'."

    def _type_text(self, metin="", hedef="", enter=False, **_):
        metin = str(metin)
        if self.pencere == "Hesap Makinesi":
            v = _hesapla(metin)
            self.hesap = str(v) if v is not None else self.hesap
            return f"'{metin}' tuşlandı. " + _hesap_ekrani(self.hesap, metin)
        if "Not Defteri" in self.pencere:
            self.notdefteri += metin
            return f"Yazıldı. Ekrandaki yazılar: 'Metin düzenleyici' = '{self.notdefteri}'"
        return f"'{metin}' yazıldı{' ve Enter basıldı' if str(enter).lower() == 'true' else ''}."

    def _press_key(self, tus="", **_):
        if self.pencere == "Hesap Makinesi" and norm(tus) == "esc":
            self.hesap = "0"
        return f"'{tus}' basıldı."

    def _scroll_screen(self, yon="asagi", miktar=5, **_):
        return f"Pencere {yon} kaydırıldı ({miktar} adım)."

    def _switch_window(self, pencere="", **_):
        self.pencere = pencere
        return f"'{pencere}' penceresi öne getirildi."

    def _wait(self, saniye=1, **_):
        return f"{saniye} saniye beklendi."

    def _describe_camera(self, soru="", **_):
        return "Kamerada masa başında oturan bir kişi, arkasında kitaplık ve sağda saksıda bir bitki görünüyor."


class SahteHafiza:
    def __init__(self, kayitlar=()):
        self.kayitlar = list(kayitlar)

    def search(self, query, limit=None):
        return list(self.kayitlar)
