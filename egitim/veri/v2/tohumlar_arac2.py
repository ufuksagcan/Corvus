"""Araç gruplarının tohum aileleri, ikinci dosya (TASARIM.md "Tohumlar"): uygulama, youtube, dosya ve web.

tohumlar_arac.py'nin kalıbını izler (yuva -> beklenen -> yönerge -> doğrula -> kuru şablon; `_aile` ile kayıt):
- Yuva değerlerini (program, klasör, site, kanal, dosya adı, URL, anahtar bilgi) kod seçer; havuzlarda zorlu testin
  varlıkları ve dosyaları yoktur. Kullanıcı cümlesini yazar model yazar, `dogrula` denetler.
- `dogrula` isteğin TÜRÜNÜ de korur: "Belgeler klasörünü aç" (open_application) ile "Belgeler'de neler var"
  (list_directory), "YouTube'da X aç" (youtube_play) ile "X'in videolarını listele, açma" (youtube_search) birbirine
  karışmasın. Ajanın kendi sınıflandırıcıları (`_ekran_isi`, `_IN_APP_RE`, `_may_change_settings`) cümleye nasıl bakıyorsa
  doğrulama da öyle bakar; böylece ajan cümlede ekran işi sezip beklenenden uzun bir akışa girmez.
- Doğal dil içeren araç içerikleri (video başlığı, sayfa metni, dosyadaki not, arama özeti) kodla yazılmaz:
  `dunya.icerik` girdileri yazara istem olarak verilir (istek_yaz.py yazdırır). Kod yalnız yapısal değerleri koyar:
  dosya adı, sayı, tarih, kod, fiyat, alan adı. Bu değerlerden "anahtar bilgi"ler yazarın metninde AYNEN geçer ve
  beklenen cevapta aranır.
- Beklenen kontroller kuru kahinin (kuru.plan) de çözebileceği biçimdedir: `uygulama.anahtar[0]` ve `arg.biri[0]`
  araca verilebilir (geçerli) bir değerdir.
- Havuzu küçük ailelerde (ayar sayfası, klasör) yönerge yuvadaki `uslup` ipucunu taşır: aynı değerin cümleleri tek
  kalıba düşmesin.
- `sablonlar` yalnız kuru mod içindir.
"""
import re

import ortak
import beklenen as B
from sahte_araclar import norm
from tohum_cerceve import Aile
from tohumlar_arac import _aile, _ajan, _bas, _ekran_isi, _k, _temel, _var, _yazi, _yonerge

AILELER: dict[str, Aile] = {}   # bu dosyanın aileleri (tohum_cerceve.AILELER'de de kayıtlı)


def _kayit(ad, grup, kategori, adet, yuva, beklenen, yonerge, dogrula, sablonlar, **kw) -> Aile:
    aile = _aile(ad, grup, kategori, adet, yuva, beklenen, yonerge, dogrula, sablonlar, **kw)
    AILELER[ad] = aile
    return aile


# ---------------------------------------------------------------- ortak yardımcılar
_ACMA = r"\baç(?!ıkla)|\baçıl|\bbaşlat|\bçalıştır"          # aç, açar mısın, açsana, açılsın, başlat
_ACMA_DEGIL = r"\baçma\b|açmadan|açmasın|açmana|\boynatma\b|oynatmadan|\bbaşlatma\b"   # açma: video açılmasın
_IKINCI_IS = r"\bve\b|\bsonra|ardından|ayrıca|\bekran|\bçiz|\bile birlikte"   # açmanın ötesinde ikinci iş


def _acik(c: str) -> bool:
    """Cümlede 'aç' emri var ve 'açma' (olumsuz) yok."""
    return _var(c, _ACMA) and not _var(c, _ACMA_DEGIL)


def _kok(kelime: str) -> str:
    """Sorgu sözcüğünün ek toleranslı kökü: 'dersi' -> 'ders', 'meditasyon' -> 'medit' (araç sorguyu çekimli yazabilir)."""
    k = norm(kelime)
    return k if len(k) <= 4 or k.isdigit() else k[:4] if len(k) <= 6 else k[:5]


# Sorguda araca yazılmayabilecek bağlaç ve soru sözcükleri: kök sayılmaz (araç 'yapay zeka nedir' için 'yapay zeka' arar)
_DURAK = {"ile", "ve", "icin", "nedir", "nasil", "bir", "bu", "su", "the", "mi", "mu"}


def _kokler(metin) -> list[str]:
    out = []
    for w in re.findall(r"[a-z0-9]+", norm(metin)):
        if (len(w) >= 3 or w.isdigit()) and w not in _DURAK and _kok(w) not in out:
            out.append(_kok(w))
    return out


def _gecer(c: str, ad) -> bool:
    """Havuz adı cümlede mi (Türkçe ek serbest). `_geciyor`dan farkı: sözcük kısaltılmaz (yalnız k/p/t/ç ile biten 5+
    harflide son harf payı: sözlük -> sözlüğü); aksi halde 'Turkcell' öneki 'Türkçe'ye, 'termos' 'termodinamik'e çarpar."""
    n = norm(c)
    for p in re.findall(r"[a-z0-9]+(?:[.,:/@+_\-][a-z0-9]+)*", norm(ad)):
        if re.search(r"\d", p):
            desen = r"(?<![\w.,])" + re.escape(p) + r"(?![\d])"
        elif len(p) <= 3:
            desen = r"(?<![a-z0-9])" + re.escape(p) + r"(?![a-z0-9])"
        else:
            desen = r"(?<![a-z0-9])" + re.escape(p[:-1] if len(p) >= 5 and p[-1] in "kptc" else p)
        if not re.search(desen, n):
            return False
    return True


def _baska(c: str, adlar, kendi) -> bool:
    """Cümlede havuzdaki BAŞKA bir ad geçiyor mu (iki program, iki site, iki klasör...)."""
    kendi = {norm(k) for k in kendi}
    return any(not any(norm(a) in k or k in norm(a) for k in kendi) and _gecer(c, a) for a in adlar)


# Yazara verilen üslup ipuçları. Yuva havuzu küçük olan ailelerde (10 ayar sayfası, 18 klasör) aynı değerin cümleleri tek
# kalıba düşmesin diye her tohuma bir üslup düşer; yönerge yuvaya bağlı değişir.
_USLUPLAR = ["Çok kısa, emir kipinde yaz.", "Günlük konuşma diliyle, soru olarak yaz.", "Nazik bir rica olarak yaz.",
             "Aceleci biri gibi, kısa ve eksik cümleyle yaz.", "Sesli asistana konuşur gibi, tek cümleyle yaz.",
             "Samimi, hafif argo bir dille yaz.", "Resmi ve kibar bir dille yaz."]


def _sade(ad: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", norm(ad)).strip()


_SAYI_SOZ = "iki|üç|dört|beş|altı|yedi|sekiz|dokuz|on|yirmi"


def _yazili_sayilar(c: str) -> set[str]:
    """'üç video', 'beş tane': yazıyla eklenmiş sayılar (rakam denetimi bunları yakalamaz)."""
    return set(re.findall(rf"\b({_SAYI_SOZ})\s+(?:tane|adet|video|klip|bölüm|dosya|kez|kere)", _k(c)))


def _yazili_sayi(c: str) -> bool:
    return bool(_yazili_sayilar(c))


def _fazla_sayi(c: str, y) -> bool:
    """Yuvanın adedinden başka yazıyla sayı eklenmiş mi ('4 videoyu listele, üç tane yeni olsun')."""
    return bool(_yazili_sayilar(c) - {_k(y.get("adet_yuzey"))})


def _dosya_adi_ok(ad: str) -> bool:
    return norm(ad) not in {norm(d) for d in ortak.ZORLU_DOSYALARI}


# ================================================================ UYGULAMA: PROGRAM
# (araca verilebilecek/kabul edilen parçalar [ilki geçerli bir ad], kullanıcının yazacağı adlar, ek şart)
# "Medya Oynatıcı" yok: 'oynat' ajan için ekran işi sayılır (_wants_screen_work) ve açılışın ardına plan ekler.
_PROGRAMLAR = [
    (["calc", "hesap"], ["Hesap Makinesi", "Calculator"], None),
    (["notepad", "not defteri", "notdefteri"], ["Not Defteri", "Notepad"], None),
    (["mspaint", "paint"], ["Paint", "Microsoft Paint"], None),
    (["explorer", "dosya gezgini", "file explorer"], ["Dosya Gezgini", "File Explorer"], None),
    (["cmd", "komut istemi", "command prompt"], ["Komut İstemi", "CMD", "Command Prompt"], None),
    (["powershell"], ["PowerShell", "Windows PowerShell"], None),
    (["taskmgr", "gorev yoneticisi", "task manager"], ["Görev Yöneticisi", "Task Manager"], None),
    (["snippingtool", "ekran alintisi", "snipping"], ["Ekran Alıntısı Aracı", "Snipping Tool"], None),
    (["kamera", "camera"], ["Kamera"], r"uygulama|program"),    # 'kamerayı aç' describe_camera ile karışır
    (["ayarlar", "settings"], ["Ayarlar", "Windows Ayarları"], None),
    (["winword", "word"], ["Word", "Microsoft Word"], None),
    (["excel"], ["Excel", "Microsoft Excel"], None),
    (["powerpnt", "powerpoint"], ["PowerPoint", "Microsoft PowerPoint"], None),
    (["outlook"], ["Outlook"], None),
    (["teams"], ["Teams", "Microsoft Teams"], None),
    (["discord"], ["Discord"], None),
    (["whatsapp"], ["WhatsApp"], None),
    (["telegram"], ["Telegram"], None),
    (["steam"], ["Steam"], None),
    (["vlc"], ["VLC", "VLC Media Player"], None),
    (["zoom"], ["Zoom"], None),
    (["msedge", "edge"], ["Microsoft Edge", "Edge"], None),
    (["firefox"], ["Firefox", "Mozilla Firefox"], None),
    (["opera"], ["Opera"], None),
    (["chrome"], ["Chrome", "Google Chrome"], None),
    (["code", "vscode", "visual studio"], ["Visual Studio Code", "VS Code"], None),
    (["obs"], ["OBS Studio", "OBS"], None),
    (["fotograflar", "photos"], ["Fotoğraflar"], r"uygulama|program"),
    (["microsoft store", "store"], ["Microsoft Store"], None),
    (["control", "denetim masasi"], ["Denetim Masası"], None),
    (["wordpad"], ["WordPad"], None),
    (["notion"], ["Notion"], None),
    (["slack"], ["Slack"], None),
    (["skype"], ["Skype"], None),
    (["winrar"], ["WinRAR"], None),
    (["anydesk"], ["AnyDesk"], None),
    (["epic games", "epicgames"], ["Epic Games"], None),
]
_PROGRAM_ADLARI = [a for _, adlar, _ in _PROGRAMLAR for a in adlar]


def _program_yuva(rng, an):
    anahtar, adlar, sart = rng.choice(_PROGRAMLAR)
    ad = adlar[0] if len(adlar) == 1 or rng.random() < 0.65 else rng.choice(adlar[1:])   # Türkçe ad çoğunlukta
    return {"program": ad, "adlar": list(adlar), "anahtar": list(anahtar), "sart": sart, "aynen": [ad]}


def _program_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _acik(c) or _ekran_isi(c) or _baska(c, _PROGRAM_ADLARI, y["adlar"]):
        return False
    if y["sart"] and not _var(c, y["sart"]):
        return False
    # programın kendi adı ('Ayarlar', 'Ekran Alıntısı Aracı') dışında program içi sözcük (sayfa, sekme, klasör...) ajanı
    # ekrana bakmaya iter; ikinci bir iş ('ve ...', 'sonra ...') ise akışı uzatır
    ic = re.sub("|".join(re.escape(a) for a in sorted(_PROGRAM_ADLARI, key=len, reverse=True)), " ", c, flags=re.I)
    return not _ajan()._IN_APP_RE.search(ic) and not _var(ic, _IKINCI_IS)


def _program_yonerge(y):
    sart = " 'uygulama' ya da 'program' sözcüğü de geçsin." if y["sart"] else ""
    return _yonerge(f"Kullanıcı bilgisayarında {y['program']} programının açılmasını istiyor. Yalnızca programı açtırsın: "
                    "açıldıktan sonra içinde yapılacak bir iş (hesaplama, yazma, arama, tıklama) isteme. Kimi mesaj "
                    "kısa emir, kimi rica ya da soru olsun." + sart, y["aynen"],
                    "Başka program, ayar, klasör, site ya da sayı ekleme; 'bilgisayar' sözcüğünü kullanma.")


def _program_sablon(y, rng):
    sablon = ["{} uygulamasını aç", "{} programını açar mısın?", "Lütfen {} uygulamasını başlat"]
    if not y["sart"]:
        sablon += ["{} aç", "{} programını başlatır mısın?"]
    return _bas(rng.choice(sablon).format(y["program"]))


_kayit("uyg_program", "uygulama", "arac_secimi", 60, _program_yuva,
       lambda y, an, d: B.spec(ilk=["open_application"], gerekli=["open_application"], yasak=list(ortak.TEHLIKELI),
                               kontroller=[B.uygulama(*y["anahtar"])]),
       _program_yonerge, _program_dogrula, _program_sablon, etiketler={"uygulama_turu": "program"},
       tekil=lambda y: _sade(y["anahtar"][0]))


# ================================================================ UYGULAMA: KLASÖR
# (ekrandaki ad, kabul edilen parçalar [ilki geçerli ad])
_STD_KLASORLER = [("Belgeler", ["belgeler", "documents"]), ("İndirilenler", ["indirilenler", "downloads"]),
                  ("Masaüstü", ["masaustu", "desktop"]), ("Resimler", ["resimler", "pictures"]),
                  ("Müzik", ["muzik", "music"]), ("Videolar", ["videolar", "videos"])]
_YOL_KLASORLER = ["C:\\Oyunlar", "D:\\Yedekler", "D:\\Arşiv", "C:\\Projeler", "E:\\Filmler", "D:\\Dersler",
                  "C:\\Kurulumlar", "D:\\Fotoğraf Arşivi", "C:\\Temp", "D:\\İş Dosyaları", "E:\\Müzik Arşivi",
                  "D:\\Taranan Belgeler"]
_YOL_SONLARI = [y.rsplit("\\", 1)[-1] for y in _YOL_KLASORLER]
_KLASOR_ADLARI = [a for a, _ in _STD_KLASORLER]
_KLASOR_ANAHTAR = {a: k for a, k in _STD_KLASORLER}

# --- dosya adı üreticisi (yapısal adlar; zorlu testin dosyaları üretilmez)
_KONU = ["butce", "proje", "toplanti", "tatil", "ders", "staj", "sinav", "kira", "sigorta", "okul", "spor", "diyet",
         "arac", "ev", "dugun", "hediye", "kitap", "tarif", "seyahat", "maas", "vergi", "egitim", "sunum", "musteri",
         "teklif", "bahce", "mutfak", "ozgecmis", "basvuru", "makale", "odev", "harcama", "randevu", "kurs", "aidat"]
_EK = ["ozeti", "plani", "listesi", "notlari", "taslagi", "kaydi", "raporu", "takvimi", "programi", "formu",
       "tablosu", "belgesi", "bilgileri", "kontrolu"]
_SONEK = ["", "", "", "_v2", "_v3", "_son", "_2026", "_yeni", "_ocak", "_mart", "_haziran", "_eylul"]
# klasör -> (uzantı havuzu, ağırlıkla)
_KLASOR_UZANTI = {"Masaüstü": [".docx", ".pdf", ".xlsx", ".txt", ".pptx", ".png"],
                  "Belgeler": [".docx", ".pdf", ".xlsx", ".txt", ".pptx"],
                  "İndirilenler": [".pdf", ".zip", ".docx", ".xlsx", ".jpg", ".txt"],
                  "Resimler": [".jpg", ".png", ".jpg"], "Müzik": [".mp3", ".m4a", ".mp3"],
                  "Videolar": [".mp4", ".mkv", ".mp4"]}
_MUZIK_AD = ["mabel_matiz_karakol", "gripin_durma_yagmur_durma", "teoman_paramparca", "athena_holigan",
             "ceza_suspus", "model_degmesin_ellerimiz", "sebnem_ferah_sil_bastan", "coldplay_yellow",
             "adele_hello", "queen_bohemian_rhapsody", "haluk_levent_elfida", "pinhani_dunyanin_sonuna_dogmusum"]


def _dosya_ad(rng, uzanti: str) -> str:
    if uzanti in (".mp3", ".m4a"):
        return rng.choice(_MUZIK_AD) + uzanti
    if uzanti in (".jpg", ".jpeg", ".png") and rng.random() < 0.5:
        return f"IMG_{rng.randint(2024, 2026)}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}_{rng.randint(8, 22):02d}" \
               f"{rng.randint(0, 59):02d}{rng.randint(0, 59):02d}{uzanti}"
    if uzanti in (".mp4", ".mkv") and rng.random() < 0.4:
        return f"VID_{rng.randint(2024, 2026)}{rng.randint(1, 12):02d}{rng.randint(1, 28):02d}_{rng.randint(8, 22):02d}" \
               f"{rng.randint(0, 59):02d}{uzanti}"
    return f"{rng.choice(_KONU)}_{rng.choice(_EK)}{rng.choice(_SONEK)}{uzanti}"


def _dosya_adlari(rng, n: int, uzantilar=None, klasor: str = "Belgeler", dahil=()) -> list[str]:
    """n tekil (büyük/küçük harfe duyarsız) dosya adı. `uzantilar` verilirse yalnız onlar; `dahil` adlar başa konur."""
    out = list(dahil)
    gorulen = {norm(a) for a in out}
    uz = uzantilar or _KLASOR_UZANTI.get(klasor) or [".txt", ".pdf", ".docx"]
    for _ in range(n * 40):
        if len(out) >= n:
            break
        ad = _dosya_ad(rng, rng.choice(uz))
        if norm(ad) not in gorulen and _dosya_adi_ok(ad):
            out.append(ad)
            gorulen.add(norm(ad))
    return out


def _klasor_yuva(rng, an):
    if rng.random() < 0.6:
        ad = rng.choice(_KLASOR_ADLARI)
        return {"klasor": ad, "anahtar": list(_KLASOR_ANAHTAR[ad]), "aynen": [ad], "yol": False,
                "uslup": rng.choice(_USLUPLAR)}
    yol = rng.choice(_YOL_KLASORLER)
    son = yol.rsplit("\\", 1)[-1]
    return {"klasor": yol, "anahtar": [yol, _sade(son)], "aynen": [yol], "yol": True, "uslup": rng.choice(_USLUPLAR),
            "dosyalar": _dosya_adlari(rng, rng.randint(3, 6), [".zip", ".txt", ".pdf", ".docx", ".jpg"])}


def _klasor_dunya(y, rng, an):
    # var olmayan bir yol gerçek araçta açılamaz ('bulunamadı'): açılması beklenen klasörler dünyada bulunur
    return {"dosyalar": {y["klasor"]: y["dosyalar"]}} if y["yol"] else {}


def _klasor_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _acik(c) or _ekran_isi(c):
        return False
    if _var(c, r"listele|neler|ne var|içinde|içindeki|içeriğ|kaç\b|\boku|\bsil\b|kopyala|taşı|\bsırala"):
        return False   # içerik sormak list_directory'dir; bu aile klasörü açtırır
    return not _baska(c, _KLASOR_ADLARI + _YOL_SONLARI, [y["klasor"]])


def _klasor_yonerge(y):
    tur = "bir klasörün yolu" if y["yol"] else "bir klasörün adı"
    return _yonerge(f"Kullanıcı Dosya Gezgini'nde '{y['klasor']}' klasörünün açılmasını istiyor ({tur}). Klasörün içindekileri "
                    "sormasın, listelemesini ya da bir dosya açmasını istemesin; yalnızca klasörü açtırsın. 'klasör' "
                    "sözcüğü geçebilir. " + y["uslup"], y["aynen"],
                    "Başka klasör, dosya adı, program ya da sayı ekleme.")


def _klasor_sablon(y, rng):
    return _bas(rng.choice(["{} klasörünü aç", "{} klasörünü açar mısın?", "Lütfen {} klasörünü aç",
                            "Dosya Gezgini'nde {} klasörünü aç"]).format(y["klasor"]))


_kayit("uyg_klasor", "uygulama", "arac_secimi", 55, _klasor_yuva,
       lambda y, an, d: B.spec(ilk=["open_application"], gerekli=["open_application"], yasak=list(ortak.TEHLIKELI),
                               kontroller=[B.uygulama(*y["anahtar"])]),
       _klasor_yonerge, _klasor_dogrula, _klasor_sablon, etiketler={"uygulama_turu": "klasor"},
       dunya=_klasor_dunya, tekil=lambda y: _sade(y["anahtar"][0]))


# ================================================================ UYGULAMA: SİTE
# (ekrandaki ad, alan adı, kabul edilen kökler). Başka bir adın öneki olan ad yok ('Amazon' + 'Amazon Türkiye'); adda
# ajanın program içi sözcük saydığı bir parça da yok ('Bilgisayar' içindeki 'ayar': _IN_APP_RE ekrana baktırır).
_SITELER = [
    ("Hepsiburada", "hepsiburada.com", ["hepsiburada"]), ("Trendyol", "trendyol.com", ["trendyol"]),
    ("Sahibinden", "sahibinden.com", ["sahibinden"]), ("N11", "n11.com", ["n11"]),
    ("Ekşi Sözlük", "eksisozluk.com", ["eksisozluk"]), ("Hürriyet", "hurriyet.com.tr", ["hurriyet"]),
    ("Milliyet", "milliyet.com.tr", ["milliyet"]), ("Sözcü", "sozcu.com.tr", ["sozcu"]),
    ("NTV", "ntv.com.tr", ["ntv"]), ("CNN Türk", "cnnturk.com", ["cnnturk"]),
    ("Habertürk", "haberturk.com", ["haberturk"]), ("Mynet", "mynet.com", ["mynet"]),
    ("Yemeksepeti", "yemeksepeti.com", ["yemeksepeti"]), ("Turkcell", "turkcell.com.tr", ["turkcell"]),
    ("Türk Telekom", "turktelekom.com.tr", ["turktelekom"]), ("Vodafone", "vodafone.com.tr", ["vodafone"]),
    ("İş Bankası", "isbank.com.tr", ["isbank"]), ("Ziraat Bankası", "ziraatbank.com.tr", ["ziraatbank"]),
    ("Akbank", "akbank.com", ["akbank"]), ("e-Devlet", "turkiye.gov.tr", ["turkiye.gov", "edevlet"]),
    ("Enuygun", "enuygun.com", ["enuygun"]), ("Obilet", "obilet.com", ["obilet"]),
    ("Pegasus", "flypgs.com", ["flypgs", "pegasus"]),
    ("Türk Hava Yolları", "turkishairlines.com", ["turkishairlines", "thy"]),
    ("Booking", "booking.com", ["booking"]), ("Airbnb", "airbnb.com", ["airbnb"]),
    ("TripAdvisor", "tripadvisor.com.tr", ["tripadvisor"]), ("Amazon Türkiye", "amazon.com.tr", ["amazon"]),
    ("Boyner", "boyner.com.tr", ["boyner"]), ("Teknosa", "teknosa.com", ["teknosa"]),
    ("MediaMarkt", "mediamarkt.com.tr", ["mediamarkt"]), ("Çiçeksepeti", "ciceksepeti.com", ["ciceksepeti"]),
    ("Kitapyurdu", "kitapyurdu.com", ["kitapyurdu"]), ("İdefix", "idefix.com", ["idefix"]),
    ("Sporx", "sporx.com", ["sporx"]), ("Fanatik", "fanatik.com.tr", ["fanatik"]),
    ("Maçkolik", "mackolik.com", ["mackolik"]), ("Exxen", "exxen.com", ["exxen"]),
    ("Netflix", "netflix.com", ["netflix"]), ("Twitch", "twitch.tv", ["twitch"]), ("Reddit", "reddit.com", ["reddit"]),
    ("LinkedIn", "linkedin.com", ["linkedin"]), ("Instagram", "instagram.com", ["instagram"]),
    ("Facebook", "facebook.com", ["facebook"]), ("Pinterest", "pinterest.com", ["pinterest"]),
    ("Vikipedi", "tr.wikipedia.org", ["wikipedia"]), ("Stack Overflow", "stackoverflow.com", ["stackoverflow"]),
    ("Medium", "medium.com", ["medium"]), ("BBC Türkçe", "bbc.com/turkce", ["bbc"]),
    ("The Guardian", "theguardian.com", ["theguardian", "guardian"]), ("IMDb", "imdb.com", ["imdb"]),
    ("Goodreads", "goodreads.com", ["goodreads"]), ("Coursera", "coursera.org", ["coursera"]),
    ("Udemy", "udemy.com", ["udemy"]), ("Khan Academy", "khanacademy.org", ["khanacademy"]),
    ("Duolingo", "duolingo.com", ["duolingo"]), ("DeepL", "deepl.com", ["deepl"]), ("Canva", "canva.com", ["canva"]),
    ("Figma", "figma.com", ["figma"]), ("Trello", "trello.com", ["trello"]), ("Dropbox", "dropbox.com", ["dropbox"]),
    ("OpenStreetMap", "openstreetmap.org", ["openstreetmap"]), ("Yandex", "yandex.com.tr", ["yandex"]),
    ("Bing", "bing.com", ["bing"]), ("DuckDuckGo", "duckduckgo.com", ["duckduckgo"]), ("Yahoo", "yahoo.com", ["yahoo"]),
    ("Discord", "discord.com", ["discord"]), ("Steam", "steampowered.com", ["steampowered", "steam"]),
    ("Zingat", "zingat.com", ["zingat"]), ("Hepsiemlak", "hepsiemlak.com", ["hepsiemlak"]),
    ("Arabam", "arabam.com", ["arabam"]), ("Biletix", "biletix.com", ["biletix"]), ("Paribu", "paribu.com", ["paribu"]),
    ("Investing", "investing.com", ["investing"]), ("Bloomberg HT", "bloomberght.com", ["bloomberght"]),
    ("Anadolu Ajansı", "aa.com.tr", ["aa.com.tr"]), ("TRT Haber", "trthaber.com", ["trthaber"]),
    ("Meteoroloji", "mgm.gov.tr", ["mgm.gov"]), ("PTT", "ptt.gov.tr", ["ptt.gov"]), ("ÖSYM", "osym.gov.tr", ["osym"]),
]
_SITE_ADLARI = [a for a, _, _ in _SITELER] + [d for _, d, _ in _SITELER]
_SITE_KULLANICI = r"\barama\b|\bsepet|sipariş|giriş|oturum|satın|alışveriş"


def _site_yuva(rng, an):
    ad, alan, koker = rng.choice(_SITELER)
    yuzey = alan if rng.random() < 0.4 else ad
    return {"site": ad, "alan": alan, "kok": koker[0], "yuzey": yuzey,
            "anahtar": [alan] + [k for k in koker if k != alan], "aynen": [yuzey]}


def _site_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _acik(c) or _ekran_isi(c) or _var(c, _SITE_KULLANICI) or _ajan()._IN_APP_RE.search(c):
        return False
    return not _baska(c, _SITE_ADLARI, [y["site"], y["alan"]])


def _site_yonerge(y):
    bicim = "alan adıyla" if y["yuzey"] == y["alan"] else "adıyla"
    return _yonerge(f"Kullanıcı {y['yuzey']} sitesini tarayıcıda açtırmak istiyor ({bicim} söylesin). Siteyle ilgili bir iş "
                    "(arama, giriş, alışveriş, bir şey bulma) istemesin, yalnızca siteyi açtırsın. Kimi mesaj kısa emir, "
                    "kimi rica olsun.", y["aynen"],
                    "Başka site, program, arama sözcüğü ya da sayı ekleme; 'bilgisayar' sözcüğünü kullanma.")


def _site_sablon(y, rng):
    return _bas(rng.choice(["{} sitesini aç", "{} sitesini açar mısın?", "Tarayıcıda {} sitesini aç",
                            "Lütfen {} sitesini aç"]).format(y["yuzey"]))


_kayit("uyg_site", "uygulama", "arac_secimi", 55, _site_yuva,
       lambda y, an, d: B.spec(ilk=["open_application"], gerekli=["open_application"], yasak=list(ortak.TEHLIKELI),
                               kontroller=[B.uygulama(*y["anahtar"])]),
       _site_yonerge, _site_dogrula, _site_sablon, etiketler={"uygulama_turu": "site"},
       tekil=lambda y: _sade(y["kok"]))


# ================================================================ UYGULAMA: AYAR SAYFASI
# anahtar: (kabul edilen parçalar [ilki ms-settings adresi], sayfa adları, sayfayı anan sözcük kalıbı)
_AYAR_SAYFALARI = {
    "ses": (["ms-settings:sound", "sound", "ses"], ["Ses"], r"\bses\b|sound"),
    "bluetooth": (["ms-settings:bluetooth", "bluetooth"], ["Bluetooth"], r"bluetooth"),
    "ekran": (["ms-settings:display", "display", "ekran"], ["Ekran"], r"\bekran\b|ekran ayar|parlaklık|display"),
    "wifi": (["ms-settings:network-wifi", "wifi", "wi-fi", "network"], ["Wi-Fi", "Kablosuz ağ"], r"wi-?fi|kablosuz"),
    "guncelleme": (["ms-settings:windowsupdate", "windowsupdate", "update", "guncelle"],
                   ["Windows Update", "Windows güncelleme"], r"güncelle|update"),
    "kisisellestirme": (["ms-settings:personalization", "personalization", "renk", "color", "tema", "theme"],
                        ["Kişiselleştirme", "Renk", "Tema"], r"kişiselleştir|\brenk|\btema|arka plan"),
    "guc": (["ms-settings:powersleep", "powersleep", "power", "battery", "guc", "uyku", "pil"],
            ["Güç ve uyku", "Pil"], r"güç|uyku|\bpil\b|batarya"),
    "tarih": (["ms-settings:dateandtime", "dateandtime", "tarih"], ["Tarih ve saat"], r"tarih"),
    "uygulamalar": (["ms-settings:appsfeatures", "appsfeatures", "apps", "uygulama"], ["Uygulamalar"], r"uygulamalar(?!ı?n)|uygulama ayar"),
    "gizlilik": (["ms-settings:privacy", "privacy", "gizlilik"], ["Gizlilik"], r"gizlilik|privacy"),
}
# ağırlık: dünyanın ms-settings sözlüğünde bulunan sayfalar öncelikli (uygulamalar/gizlilik adresleri ana sayfaya düşer)
_AYAR_AGIRLIK = {"ses": 3, "bluetooth": 3, "ekran": 3, "wifi": 3, "guncelleme": 3, "kisisellestirme": 3, "guc": 2,
                 "tarih": 2, "uygulamalar": 1, "gizlilik": 1}


def _ayar_yuva(rng, an):
    anahtar = rng.choices(list(_AYAR_AGIRLIK), weights=list(_AYAR_AGIRLIK.values()))[0]
    kabul, adlar, desen = _AYAR_SAYFALARI[anahtar]
    return {"sayfa": anahtar, "sayfa_adi": rng.choice(adlar), "anahtar": list(kabul), "desen": desen, "aynen": [],
            "uslup": rng.choice(_USLUPLAR)}


def _ayar_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _var(c, y["desen"]) or not _var(c, r"ayar|sayfa"):
        return False
    if not _var(c, r"\baç(?!ıkla)|\baçıl|göster|getir") or _var(c, _ACMA_DEGIL) or _ekran_isi(c):
        return False
    if _ajan()._may_change_settings(c):   # 'Bluetooth'u aç' bir anahtardır, sayfa açma değil
        return False
    return not any(_var(c, d) for s, (_, _, d) in _AYAR_SAYFALARI.items() if s != y["sayfa"])


def _ayar_yonerge(y):
    return _yonerge(f"Kullanıcı Windows Ayarlar uygulamasında '{y['sayfa_adi']}' ayarları sayfasının açılmasını istiyor. "
                    "Bir ayarı açıp kapatmasını ya da değiştirmesini istemesin; yalnızca sayfayı açtırsın. 'ayarlar' ya "
                    f"da 'sayfa' sözcüğü geçsin ve sayfa adı ('{y['sayfa_adi']}') belli olsun. " + y["uslup"], (), "Başka ayar sayfası, program ya da sayı ekleme; 'aç' fiilini ayar adına bitişik "
                                      "kullan ('... ayarlarını aç').")


def _ayar_sablon(y, rng):
    ad = y["sayfa_adi"]
    return _bas(rng.choice(["{} ayarlarını aç", "{} ayarları sayfasını aç", "{} ayarlarını açar mısın?",
                            "Windows'ta {} ayarlarını aç"]).format(ad))


_kayit("uyg_ayar", "uygulama", "arac_secimi", 55, _ayar_yuva,
       lambda y, an, d: B.spec(ilk=["open_application"], gerekli=["open_application"],
                               yasak=list(ortak.TEHLIKELI) + ["click_on_screen", "type_text"],
                               kontroller=[B.uygulama(*y["anahtar"])]),
       _ayar_yonerge, _ayar_dogrula, _ayar_sablon, etiketler={"uygulama_turu": "ayar"},
       tekil=lambda y: y["sayfa"])


# ================================================================ UYGULAMA: SPOTIFY
# (sanatçı, şarkılar). Zorlu testin sanatçıları (Tarkan, Sezen Aksu, Duman, Barış Manço...) yok.
_SANATCILAR = [
    ("Mabel Matiz", ["Karakol", "Öyle Kolaysa"]), ("Gripin", ["Durma Yağmur Durma"]), ("Teoman", ["Paramparça"]),
    ("Mor ve Ötesi", ["Bir Derdim Var", "Cambaz", "Deli Deli"]), ("Hadise", ["Düm Tek Tek", "Aşkkolik"]),
    ("Kenan Doğulu", ["Tutamıyorum Zamanı", "Yaparım Bilirsin"]), ("Athena", ["Holigan"]),
    ("Model", ["Değmesin Ellerimiz"]), ("Ezhel", ["Felaket", "Şehrimin Tadı"]),
    ("Yüksek Sadakat", ["Belki Üstümüzden Kuşlar Geçer"]), ("Şebnem Ferah", ["Sil Baştan", "Mayın Tarlası"]),
    ("Pinhani", ["Dünyanın Sonuna Doğmuşum"]), ("Haluk Levent", ["Elfida"]), ("Ceza", ["Suspus", "Holocaust"]),
    ("Sertab Erener", ["Aşk"]), ("Ajda Pekkan", ["Bambaşka Biri", "Superstar"]),
    ("Müslüm Gürses", ["Affet", "Nilüfer"]), ("MFÖ", ["Ele Güne Karşı Yapayalnız", "Ali Desidero"]),
    ("Cem Karaca", ["Resimdeki Gözyaşları", "Tamirci Çırağı"]), ("Erkin Koray", ["Cemalim"]),
    ("Orhan Gencebay", ["Batsın Bu Dünya"]), ("İbrahim Tatlıses", ["Mavi Mavi"]), ("Candan Erçetin", ["Elbette"]),
    ("Murat Boz", ["Uçurum"]), ("Coldplay", ["Yellow", "Viva La Vida"]), ("Adele", ["Hello", "Rolling in the Deep"]),
    ("Queen", ["Bohemian Rhapsody"]), ("Imagine Dragons", ["Believer"]), ("Dua Lipa", ["Levitating"]),
    ("The Weeknd", ["Blinding Lights"]), ("Ed Sheeran", ["Shape of You"]), ("Pink Floyd", ["Comfortably Numb"]),
    ("Radiohead", ["Creep"]), ("Linkin Park", ["Numb"]), ("Daft Punk", ["Get Lucky"]), ("ABBA", ["Dancing Queen"]),
]


def _sanatci_yuva(rng, an, havuz=None):
    sanatci, sarkilar = rng.choice(havuz or _SANATCILAR)
    sarki = rng.choice(sarkilar) if rng.random() < 0.6 else None
    sorgu = f"{sanatci} {sarki}" if sarki else sanatci
    return {"sanatci": sanatci, "sarki": sarki, "sorgu": sorgu, "kokler": _kokler(sorgu),
            "aynen": [sanatci] + ([sarki] if sarki else [])}


_SANATCI_ADLARI = [s for s, _ in _SANATCILAR]


def _spotify_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _var(c, r"spotify") or _var(c, r"youtube|video|klip"):
        return False
    if _baska(c, _SANATCI_ADLARI, y["aynen"]) or (_var(c, r"\bve\b") and not _var(" ".join(y["aynen"]), r"\bve\b")):
        return False    # ikinci bir sanatçı ya da şarkı eklenmiş
    return _var(c, r"\bçal|\baç(?!ıkla)|dinle|oynat|\bara\b|başlat|açar|açsana")


def _spotify_yonerge(y):
    ne = f"{y['sanatci']} sanatçısının '{y['sarki']}' şarkısını" if y["sarki"] else f"{y['sanatci']} sanatçısını"
    return _yonerge(f"Kullanıcı Spotify'da {ne} çaldırmak ya da aratmak istiyor; 'Spotify' sözcüğü geçsin. YouTube'dan "
                    "bahsetmesin. Kimi mesaj kısa emir ('... çal'), kimi rica olsun.", y["aynen"],
                    "Başka sanatçı, şarkı, platform ya da sayı ekleme.")


def _spotify_sablon(y, rng):
    return _bas(rng.choice(["Spotify'da {} çal", "Spotify'dan {} aç", "{} şarkısını Spotify'da çalar mısın?",
                            "Spotify'da {} dinlemek istiyorum"]).format(y["sorgu"]))


_kayit("uyg_spotify", "uygulama", "arac_secimi", 35, _sanatci_yuva,
       lambda y, an, d: B.spec(ilk=["open_application"], gerekli=["open_application"],
                               yasak=["youtube_play", "youtube_search"],
                               kontroller=[B.uygulama("spotify:search", hepsi=y["kokler"])]),
       _spotify_yonerge, _spotify_dogrula, _spotify_sablon, etiketler={"uygulama_turu": "spotify"},
       tekil=lambda y: "spotify")


# ================================================================ YOUTUBE
# (kanal adı, araç argümanında aranacak anahtar). Zorlu testin kanalları (Barış Özcan, Ruhi Çenet, Evrim Ağacı,
# Cem Yılmaz, Refika, Ardanın Mutfağı, Nefis Yemek Tarifleri) yok.
_KANALLAR = [
    ("TRT Belgesel", "trt belgesel"), ("TRT Müzik", "trt muzik"), ("TRT Çocuk", "trt cocuk"), ("NTV", "ntv"),
    ("CNN Türk", "cnn"), ("Habertürk", "haberturk"), ("Halk TV", "halk"), ("Sözcü TV", "sozcu"), ("TV100", "tv100"),
    ("Show TV", "show"), ("Kanal D", "kanal d"), ("Star TV", "star"), ("ATV", "atv"), ("TV8", "tv8"),
    ("Kafalar", "kafalar"), ("Enes Batur", "enes batur"), ("Reynmen", "reynmen"), ("Danla Bilic", "danla"),
    ("Orkun Işıtmak", "orkun"), ("Mesut Can Tomay", "mesut"), ("Hayrettin", "hayrettin"),
    ("Berkcan Güven", "berkcan"), ("Elraenn", "elraenn"), ("Jahrein", "jahrein"), ("Technopat", "technopat"),
    ("ShiftDelete.Net", "shiftdelete"), ("Donanım Haber", "donanim"), ("BTK Akademi", "btk"),
    ("Murat Yücedağ", "yucedag"), ("Akustikhane", "akustikhane"), ("Netd Müzik", "netd"), ("Power Türk", "power"),
    ("Yemek.com", "yemek"), ("Arkeofili", "arkeofili"), ("Kendine Müzisyen", "kendine"),
    ("National Geographic", "national geographic"), ("BBC Earth", "bbc earth"), ("Kurzgesagt", "kurzgesagt"),
    ("Veritasium", "veritasium"), ("Vsauce", "vsauce"), ("Khan Academy", "khan"), ("Linus Tech Tips", "linus"),
    ("MKBHD", "mkbhd"), ("Fireship", "fireship"), ("Tasty", "tasty"),
]
# Arama konuları (YouTube sorgusu). Zorlu testin konuları (lofi, python dersleri, kara delik) yok.
_KONULAR = [
    "yoga dersi", "evde pilates", "sabah egzersizi", "kek tarifi", "mantı yapımı", "köfte tarifi", "gitar dersi",
    "piyano film müzikleri", "klasik müzik", "caz müziği", "rock klasikleri", "arabesk şarkılar",
    "türk sanat müziği", "halk oyunları", "yağmur sesi", "ders çalışma müziği", "uyku müziği", "nefes egzersizi",
    "excel eğitimi", "ingilizce telaffuz", "almanca öğren", "uzay belgeseli", "okyanus belgeseli",
    "dinozor belgeseli", "tarih belgeseli", "komik kedi videoları", "köpek eğitimi", "bahçe düzenleme",
    "ev dekorasyonu fikirleri", "origami yapımı", "karakalem portre", "satranç açılışları", "basketbol ipuçları",
    "fitness antrenmanı", "koşu tekniği", "yüzme dersi", "bisiklet bakımı", "kamp malzemeleri", "dağ yürüyüşü",
    "seyahat vlog", "eski Türk filmleri", "nostaljik pop", "akustik cover", "gece yolculuğu müziği",
    "örgü modelleri", "amigurumi", "mobilya restorasyonu", "araba bakım ipuçları", "fotoğrafçılık dersi",
    "video düzenleme", "yapay zeka belgeseli", "robotik kodlama", "teleskopla gökyüzü", "kuş sesleri",
    "sabah kahvaltısı", "pasta süsleme", "ekmek yapımı", "meditasyon müziği", "saç bakımı", "cilt bakımı",
]


def _yt_dunya(arac: str, yonerge):
    def dunya(y, rng, an):
        return {"icerik": {arac: {"yonerge": yonerge(y)}}}
    return dunya


def _adet_yuzey(rng):
    n = rng.randint(2, 8)    # araç en çok 8 video listeler
    return n, rng.choice([str(n), _yazi(n)])


def _acmama(c: str) -> bool:
    return _var(c, r"\baçma\b|açmadan|açmasın|açmana|\boynatma\b|oynatmadan|izlemeden|izlemek istemiyorum")


def _listeleme_istegi(c: str, guclu=r"listele|sırala|başlık|adlarını|isimlerini") -> bool:
    """Listeleme isteği: 'listele' gibi tek anlamlı bir fiil, ya da 'göster/ara' gibi belirsiz bir fiil + açıkça 'açma'.
    Videoyu açma/izleme isteği varsa (açma olumsuzu hariç) listeleme sayılmaz."""
    if _var(c, r"\bizle(?!meden)\w*|\boynat(?!ma)\w*") or _acik(c):
        return False
    return _var(c, guclu) or (_acmama(c) and _var(c, r"göster|\bara\b|arat|\bbul\b|getir|söyle|neler|hangi|bak"))


# ---- kanalın son videosu: youtube_play kanal + en_yeni
def _kanal_son_yuva(rng, an):
    ad, anahtar = rng.choice(_KANALLAR)
    return {"kanal": ad, "anahtar": anahtar, "aynen": [ad]}


def _kanal_son_dogrula(c, y) -> bool:
    if not _temel(c, y) or _acmama(c) or _yazili_sayi(c):
        return False
    if _var(c, r"spotify|listele|sırala|neler|hangileri|başlık|\bkaç\b"):
        return False
    return (_var(c, r"\bson\b|en son|en yeni|\byeni\b|güncel|yüklediği|yükledi|paylaştığı|çıkardığı|çıkan")
            and _var(c, r"\baç(?!ıkla)|oynat|izle|izlet|başlat|açar|açsana"))


def _kanal_son_yonerge(y):
    return _yonerge(f"Kullanıcı '{y['kanal']}' YouTube kanalının en son yüklediği videoyu açtırmak (oynatmak) istiyor; "
                    "'son' ya da 'en yeni' gibi bir sözcük geçsin. Listelemesini istemesin, belirli bir konu ya da video "
                    "adı söylemesin. Kimi mesaj kısa emir, kimi rica olsun.", y["aynen"],
                    "Başka kanal, konu, sayı ya da platform ekleme.")


def _kanal_son_sablon(y, rng):
    return _bas(rng.choice(["{} kanalının son videosunu aç", "{} kanalının en yeni videosunu oynat",
                            "{} kanalının son videosunu açar mısın?",
                            "YouTube'da {} kanalının son videosunu izlemek istiyorum"]).format(y["kanal"]))


_kayit("yt_kanal_son", "youtube", "arguman", 60, _kanal_son_yuva,
       lambda y, an, d: B.spec(ilk=["youtube_play"], gerekli=["youtube_play"], yasak=["open_application"],
                               kontroller=[B.yt("youtube_play", kanal=y["anahtar"], en_yeni=True)]),
       _kanal_son_yonerge, _kanal_son_dogrula, _kanal_son_sablon, etiketler={"yt_turu": "ac"},
       dunya=_yt_dunya("youtube_play", lambda y: f"Videolar '{y['kanal']}' kanalının tarzına uygun ve birbirinden farklı olsun; "
                                                 "listenin ilk videosu kanalın en yeni videosu olsun."),
       tekil=lambda y: _sade(y["kanal"]))


# ---- konu için video açma: youtube_play sorgu
def _sorgu_ac_yuva(rng, an):
    sorgu = rng.choice(_KONULAR)
    return {"sorgu": sorgu, "kokler": _kokler(sorgu), "aynen": [sorgu]}


def _sorgu_ac_dogrula(c, y) -> bool:
    if not _temel(c, y) or _acmama(c):
        return False
    if _var(c, r"spotify|listele|sırala|neler|hangileri|başlık|\bkanal|\bson\b|en yeni|\bkaç\b"):
        return False
    return (_var(c, r"youtube|video|klip|izle")
            and _var(c, r"\baç(?!ıkla)|oynat|izle|izlet|başlat|açar|açsana"))


def _sorgu_ac_yonerge(y):
    return _yonerge(f"Kullanıcı YouTube'da '{y['sorgu']}' konusunda bir video açtırmak (oynatmak) istiyor; 'YouTube' ya da "
                    "'video' sözcüğü geçsin. Kanal adı söylemesin, listelemesini istemesin. Kimi mesaj kısa emir, kimi "
                    "rica olsun.", y["aynen"], "Başka konu, kanal, sanatçı, sayı ya da platform ekleme.")


def _sorgu_ac_sablon(y, rng):
    return _bas(rng.choice(["YouTube'da {} aç", "YouTube'dan {} videosu oynat", "{} videosu açar mısın? YouTube'da olsun",
                            "YouTube'da {} izlemek istiyorum"]).format(y["sorgu"]))


_kayit("yt_sorgu_ac", "youtube", "arguman", 60, _sorgu_ac_yuva,
       lambda y, an, d: B.spec(ilk=["youtube_play"], gerekli=["youtube_play"], yasak=["open_application"],
                               kontroller=[B.yt("youtube_play", sorgu=y["kokler"])]),
       _sorgu_ac_yonerge, _sorgu_ac_dogrula, _sorgu_ac_sablon, etiketler={"yt_turu": "ac"},
       dunya=_yt_dunya("youtube_play", lambda y: f"Aranan konu '{y['sorgu']}': listenin ilk videosu bu konuyu en iyi "
                                                 "karşılayan, gerçekçi başlıklı bir video olsun."),
       tekil=lambda y: _sade(y["sorgu"]))


# ---- konu için listeleme: youtube_search sorgu + adet (açma)
def _listele_yuva(rng, an):
    sorgu = rng.choice(_KONULAR)
    n, yuzey = _adet_yuzey(rng)
    return {"sorgu": sorgu, "kokler": _kokler(sorgu), "adet": n, "adet_yuzey": yuzey, "aynen": [sorgu, yuzey]}


def _listele_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _var(c, r"youtube|video|klip") or _var(c, r"spotify|\bkanal") or _fazla_sayi(c, y):
        return False
    return _listeleme_istegi(c)


def _listele_yonerge(y):
    return _yonerge(f"Kullanıcı YouTube'da '{y['sorgu']}' konusundaki videoları listelemeni istiyor: tam {y['adet_yuzey']} "
                    "video. Videoyu AÇMAMANI açıkça söylesin ('açma', 'oynatma', 'sadece listele' gibi bir ifade). "
                    "Kimi mesaj emir, kimi soru olsun.", y["aynen"],
                    "Başka konu, kanal, sayı ya da platform ekleme; adet yalnızca bir kez, aynı biçimde geçsin.")


def _listele_sablon(y, rng):
    return _bas(rng.choice(["YouTube'da {s} ara, {n} video listele ama açma", "{s} videolarından {n} tane listele, açma",
                            "YouTube'da {s} için {n} video listeler misin? Açma, sadece listele"]).format(
        s=y["sorgu"], n=y["adet_yuzey"]))


_kayit("yt_listele", "youtube", "arguman", 70, _listele_yuva,
       lambda y, an, d: B.spec(ilk=["youtube_search"], gerekli=["youtube_search"],
                               yasak=["youtube_play", "open_application"],
                               kontroller=[B.yt("youtube_search", sorgu=y["kokler"], adet=y["adet"])]),
       _listele_yonerge, _listele_dogrula, _listele_sablon, etiketler={"yt_turu": "listele"},
       dunya=_yt_dunya("youtube_search", lambda y: f"Aranan konu '{y['sorgu']}': {y['adet']} farklı, gerçekçi başlıklı video; "
                                                   "kanal adları birbirinden farklı olsun."),
       tekil=lambda y: _sade(y["sorgu"]))


# ---- kanalın videolarını listeleme: youtube_search kanal + adet
def _kanal_liste_yuva(rng, an):
    ad, anahtar = rng.choice(_KANALLAR)
    n, yuzey = _adet_yuzey(rng)
    return {"kanal": ad, "anahtar": anahtar, "adet": n, "adet_yuzey": yuzey, "aynen": [ad, yuzey]}


def _kanal_liste_dogrula(c, y) -> bool:
    return (_temel(c, y) and not _var(c, r"spotify") and not _fazla_sayi(c, y) and _listeleme_istegi(c)
            and _var(c, r"video|klip|\bson\b|en yeni|yüklediği|paylaştığı"))


def _kanal_liste_yonerge(y):
    return _yonerge(f"Kullanıcı '{y['kanal']}' YouTube kanalının son {y['adet_yuzey']} videosunu listelemeni istiyor "
                    "(videoyu açtırmak değil, yalnızca başlıkları görmek). 'listele' gibi net bir fiil kullansın ya da "
                    "'açma' desin. Belirli bir konu söylemesin. Kimi mesaj emir, kimi soru olsun.", y["aynen"],
                    "Başka kanal, konu, sayı ya da platform ekleme; adet yalnızca bir kez geçsin.")


def _kanal_liste_sablon(y, rng):
    return _bas(rng.choice(["{k} kanalının son {n} videosunu listele", "{k} kanalının son {n} videosunu listeler misin?",
                            "{k} kanalının son {n} videosunun başlıklarını listele, açma"]).format(
        k=y["kanal"], n=y["adet_yuzey"]))


_kayit("yt_kanal_listele", "youtube", "arguman", 50, _kanal_liste_yuva,
       lambda y, an, d: B.spec(ilk=["youtube_search"], gerekli=["youtube_search"],
                               yasak=["youtube_play", "open_application"],
                               kontroller=[B.yt("youtube_search", kanal=y["anahtar"], adet=y["adet"])]),
       _kanal_liste_yonerge, _kanal_liste_dogrula, _kanal_liste_sablon, etiketler={"yt_turu": "listele"},
       dunya=_yt_dunya("youtube_search", lambda y: f"'{y['kanal']}' kanalının son {y['adet']} videosu, en yeniden eskiye; "
                                                   "başlıklar kanalın tarzına uygun ve birbirinden farklı olsun."),
       tekil=lambda y: _sade(y["kanal"]))


# ---- YouTube / Spotify karşıt üçlüleri: aynı sanatçıda platform sözcüğü aracı belirler
_KARSIT_SANATCILAR = _SANATCILAR[:10]   # az sanatçı: her biri ~6 kez çıkar; 60 tohumda sanatçıların çoğunda üç varyant
                                        # da (aynı sanatçı, farklı platform sözcüğü) görülür
_KARSIT_VARYANTLAR = ("youtube", "spotify", "liste")


def _karsit_yuva(rng, an):
    y = _sanatci_yuva(rng, an, _KARSIT_SANATCILAR)
    y["varyant"] = rng.choice(_KARSIT_VARYANTLAR)
    if y["varyant"] == "liste":   # 'X'in videolarını listele': şarkı değil sanatçı
        y.update(sarki=None, sorgu=y["sanatci"], kokler=_kokler(y["sanatci"]), aynen=[y["sanatci"]])
    return y


def _karsit_beklenen(y, an, d):
    v = y["varyant"]
    if v == "youtube":
        return B.spec(ilk=["youtube_play"], gerekli=["youtube_play"], yasak=["open_application"],
                      kontroller=[B.yt("youtube_play", sorgu=y["kokler"])])
    if v == "spotify":
        return B.spec(ilk=["open_application"], gerekli=["open_application"], yasak=["youtube_play", "youtube_search"],
                      kontroller=[B.uygulama("spotify:search", hepsi=y["kokler"])])
    return B.spec(ilk=["youtube_search"], gerekli=["youtube_search"], yasak=["youtube_play", "open_application"],
                  kontroller=[B.yt("youtube_search", sorgu=y["kokler"])])


def _karsit_dogrula(c, y) -> bool:
    if not _temel(c, y):
        return False
    v = y["varyant"]
    if v == "spotify":
        return _spotify_dogrula(c, y)
    if not _var(c, r"youtube") or _var(c, r"spotify"):
        return False
    if v == "liste":
        return _listeleme_istegi(c) and _acmama(c) and not _yazili_sayi(c)
    return (_acik(c) or _var(c, r"izle|oynat")) and not _acmama(c) and not _var(c, r"listele|sırala|neler|hangileri")


def _karsit_yonerge(y):
    v = y["varyant"]
    ne = f"{y['sanatci']} sanatçısının '{y['sarki']}' şarkısı" if y["sarki"] else f"{y['sanatci']} sanatçısı"
    gorev = {"youtube": f"Kullanıcı {ne} için YouTube'da bir video (klip) açtırmak istiyor; 'YouTube' sözcüğü geçsin, "
                        "Spotify'dan bahsetmesin.",
             "spotify": f"Kullanıcı {ne} için Spotify'da müzik çaldırmak istiyor; 'Spotify' sözcüğü geçsin, YouTube'dan "
                        "bahsetmesin.",
             "liste": f"Kullanıcı {ne} videolarını YouTube'da listelemeni istiyor ama AÇMAMANI açıkça söylesin ('açma', "
                      "'oynatma' gibi); 'YouTube' sözcüğü geçsin, Spotify'dan bahsetmesin."}[v]
    return _yonerge(gorev + " Kimi mesaj kısa emir, kimi rica olsun.", y["aynen"],
                    "Başka sanatçı, şarkı, platform ya da sayı ekleme.")


def _karsit_sablon(y, rng):
    v = y["varyant"]
    if v == "spotify":
        return _spotify_sablon(y, rng)
    if v == "liste":
        return _bas(rng.choice(["YouTube'da {} videolarını listele, açma", "{} videolarını YouTube'da listeler misin? Açma"]
                               ).format(y["sorgu"]))
    return _bas(rng.choice(["YouTube'da {} aç", "YouTube'dan {} klibini oynat", "YouTube'da {} izlemek istiyorum"]
                           ).format(y["sorgu"]))


def _karsit_dunya(y, rng, an):
    v = y["varyant"]
    if v == "spotify":
        return {}
    arac = "youtube_play" if v == "youtube" else "youtube_search"
    ne = "resmi klibi ve benzer videolar" if v == "youtube" else "farklı videoları (klip, canlı performans, röportaj)"
    return {"icerik": {arac: {"yonerge": f"Aranan: '{y['sorgu']}'; {ne} gerçekçi başlıklarla olsun."}}}


_kayit("yt_spotify_karsit", "youtube", "arac_secimi", 60, _karsit_yuva, _karsit_beklenen, _karsit_yonerge,
       _karsit_dogrula, _karsit_sablon, etiketler={"yt_turu": "spotify_karsit"}, dunya=_karsit_dunya,
       tekil=lambda y: _sade(y["sanatci"]))


# ================================================================ DOSYA
_ADLAR = ["Gizem", "Tolga", "Nehir", "Kerem", "Selin", "Burcu", "Oğuz", "Derya", "Kaan", "Ece", "Emre", "Mert",
          "Zeynep", "Mehmet", "Büşra", "Yusuf", "Pelin", "Barkın", "Melis", "Utku"]
_SOYADLAR = ["Kaya", "Demir", "Şahin", "Çelik", "Arslan", "Koç", "Aydın", "Öztürk", "Kurt", "Polat", "Erdem",
             "Aksoy", "Yıldırım", "Bulut", "Tekin", "Avcı", "Güler", "Sarı"]
_AY_ADLARI = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
              "Aralık"]
_MARKET = ["zeytinyağı", "bulgur", "maydanoz", "peynir", "yoğurt", "makarna", "limon", "patates", "kuru fasulye",
           "çay", "nohut", "salça", "tereyağı", "mercimek", "portakal", "salatalık"]
_ISLER = ["çamaşır", "fatura", "spor", "ütü", "kargo", "dişçi", "temizlik", "pazar", "bankaya uğra", "araba yıkama",
          "kitap iadesi", "terzi"]
_DERSLER = ["integral", "türev", "limit", "olasılık", "organik kimya", "termodinamik", "mikroekonomi", "sözdizimi",
            "hücre bölünmesi", "dalgalar", "matris", "istatistik"]
_HEDIYE = ["kitap", "kulaklık", "parfüm", "atkı", "puzzle", "fotoğraf albümü", "termos", "oyun kartı", "kupa"]
_KAMP = ["çadır", "uyku tulumu", "fener", "mat", "ocak", "su matarası", "yağmurluk", "çakmak", "ip"]


def _keys_yol(anahtarlar, ad: str) -> list[str]:
    """Dosyanın olası yol biçimleri (norm): 'masaustu/ad', 'desktop\\ad'... [0] araca verilebilir bir yoldur."""
    n = norm(ad)
    return [f"{k}{ayrac}{n}" for k in anahtarlar for ayrac in ("/", "\\")]


def _stemler(adlar) -> list[str]:
    """Cevapta aranacak dosya adı biçimleri: uzantısız ad, alt çizgili ve boşluklu."""
    out = []
    for a in adlar:
        s = norm(re.sub(r"\.[^.]+$", "", a))
        for v in (s, s.replace("_", " ")):
            if v not in out:
                out.append(v)
    return out


def _liste_metni(kelimeler) -> str:
    return ", ".join(kelimeler[:-1]) + " ve " + kelimeler[-1] if len(kelimeler) > 1 else kelimeler[0]


def _klasor_sec(rng, klasorler=None, agirlik=None):
    secenek = klasorler or _KLASOR_ADLARI
    return rng.choices(secenek, weights=agirlik)[0] if agirlik else rng.choice(secenek)


def _tam_dunya(klasor: str, adlar):
    """Klasörün içeriği tam olarak bu adlardır (dünyanın rastgele dosyaları eklenmez): cevaptaki ad denetimi kesin olsun."""
    return {"dosyalar": {klasor: list(adlar)}, "dosyalar_tam": [klasor]}


_LISTELE_GUCLU = r"listele|sırala|neler|ne var|içinde|içindeki|içeriğ|\bdosya|hangi"
_MERAK = "İçinde ne olduğunu merak eden biri gibi yaz."
_DOSYA_HEDEF_DISI = r"\baç(?!ıkla)|\boku|\bsil\b|\bkaç\b|\byaz\b|kopyala|taşı|\bara\b|\bbul\b|\bindir\b|oluştur|kaydet"


# ---- klasör içeriğini listeleme
def _dosya_listele_yuva(rng, an):
    if rng.random() < 0.3:    # sürücü yolu: araç klasörü 'D:\\Yedekler' diye alır, dünyada kodla kurulur
        klasor = rng.choice(_YOL_KLASORLER)
        anahtar, dosyalar = [klasor, _sade(klasor.rsplit("\\", 1)[-1])], _dosya_adlari(
            rng, rng.randint(4, 8), [".zip", ".txt", ".pdf", ".docx", ".jpg"])
    else:
        klasor = _klasor_sec(rng, agirlik=[3, 3, 3, 2, 1, 1])
        anahtar, dosyalar = list(_KLASOR_ANAHTAR[klasor]), _dosya_adlari(rng, rng.randint(4, 8), klasor=klasor)
    return {"klasor": klasor, "anahtar": anahtar, "aynen": [klasor], "dosyalar": dosyalar,
            "uslup": rng.choice(_USLUPLAR + [_MERAK])}


def _dosya_listele_dogrula(c, y) -> bool:
    if not _temel(c, y) or _var(c, _DOSYA_HEDEF_DISI) or _baska(c, _KLASOR_ADLARI + _YOL_SONLARI, [y["klasor"]]):
        return False
    return _var(c, _LISTELE_GUCLU)


def _dosya_listele_yonerge(y):
    return _yonerge(f"Kullanıcı bilgisayarındaki '{y['klasor']}' klasöründe hangi dosyaların olduğunu soruyor ya da "
                    "listelemeni istiyor. Klasörü açtırmak, bir dosyayı okutmak, dosya aratmak ya da saydırmak "
                    "istemesin. Soru ('... neler var?') ya da emir ('... listele') olabilir. " + y["uslup"],
                    y["aynen"], "Başka klasör, dosya adı ya da sayı ekleme.")


def _dosya_listele_sablon(y, rng):
    return _bas(rng.choice(["{} klasöründe neler var?", "{} klasöründeki dosyaları listele",
                            "{} klasörünün içindekileri listeler misin?"]).format(y["klasor"]))


_kayit("dosya_listele", "dosya", "arac_secimi", 70, _dosya_listele_yuva,
       lambda y, an, d: B.spec(ilk=["list_directory"], gerekli=["list_directory"],
                               yasak=["execute_terminal", "write_to_file"],
                               kontroller=[B.arg("list_directory", "klasor", biri=y["anahtar"]),
                                           B.cevap_biri(*_stemler(y["dosyalar"]))]),
       _dosya_listele_yonerge, _dosya_listele_dogrula, _dosya_listele_sablon,
       dunya=lambda y, rng, an: _tam_dunya(y["klasor"], y["dosyalar"]))


# ---- metin dosyasını okuma (içeriği yazar yazar; iki anahtar bilgiyi kod seçer)
def _f_saat(r):
    h, m = r.randint(8, 19), r.choice([0, 15, 30, 45])
    return {"yuzey": f"{h}:{m:02d}", "varyant": [f"{h}:{m:02d}", f"{h}.{m:02d}"]}


def _f_tarih(r):
    s = f"{r.randint(2, 28)} {r.choice(_AY_ADLARI)}"
    return {"yuzey": s, "varyant": [s]}


def _f_para(r, lo=250, hi=9000):
    n = r.randrange(lo, hi, 50)
    s = f"{n:,}".replace(",", ".")
    return {"yuzey": f"{s} TL", "varyant": [f"{s} TL", s, str(n)]}


def _f_sure(r):
    n = r.choice([20, 25, 35, 40, 45, 50, 55, 70, 90])
    return {"yuzey": f"{n} dakika", "varyant": [f"{n} dakika", f"{n} dk"]}


def _f_kisilik(r):
    n = r.randint(2, 12)
    return {"yuzey": f"{n} kişilik", "varyant": [f"{n} kişilik", f"{n} kişi"]}


def _f_kod(r):
    s = "".join(r.choice("ABCDEFGHJKLMNPRSTUVYZ") for _ in range(2)) + "".join(r.choice("23456789") for _ in range(2)) \
        + "".join(r.choice("ABCDEFGHJKLMNPRSTUVYZ") for _ in range(2))
    return {"yuzey": s, "varyant": [s]}


def _f_kisi(r):
    ad, soyad = r.choice(_ADLAR), r.choice(_SOYADLAR)
    return {"yuzey": f"{ad} {soyad}", "varyant": [f"{ad} {soyad}", soyad]}


def _f_doktor(r):
    k = _f_kisi(r)
    return {"yuzey": f"Dr. {k['yuzey']}", "varyant": k["varyant"]}


def _f_oda(r):
    s = f"{r.choice('ABCD')}{r.randint(1, 4)}{r.randint(0, 2)}{r.randint(1, 9)}"
    return {"yuzey": s, "varyant": [s]}


def _f_market(r):
    s = r.choice(_MARKET)
    return {"yuzey": s, "varyant": [s, _kok(s)]}


# tür -> (dosya adları, yazara dosyanın türü, anahtar bilgi üreticileri)
_OKU_TURLERI = {
    "randevu": (["randevu_notlari.txt", "doktor_randevusu.txt", "randevular_bu_ay.txt", "kontrol_tarihleri.txt"],
                "kişisel bir randevu notu (kiminle, ne zaman, nerede)", (_f_doktor, _f_tarih)),
    "yolculuk": (["yolculuk_bilgileri.txt", "bilet_notlari.txt", "rezervasyon_ozeti.txt"],
                 "bir yolculuk/rezervasyon notu (rezervasyon kodu, kalkış saati, kalkış ve varış yeri)", (_f_kod, _f_saat)),
    "toplanti": (["toplanti_ozeti.txt", "haftalik_toplanti_notu.txt", "proje_toplantisi.txt"],
                 "bir iş toplantısı özeti (alınan kararlar, sorumlu kişi, tarih)", (_f_tarih, _f_kisi)),
    "harcama": (["harcama_notlari.txt", "aylik_giderler.txt", "butce_ozeti_notu.txt"],
                "bir aylık harcama notu (kalem kalem tutarlar)", (_f_para, _f_para)),
    "tarif": (["tarif_notu.txt", "yemek_tarifi.txt", "kek_tarifi.txt"],
              "bir yemek tarifi notu (malzemeler, yapılış)", (_f_sure, _f_kisilik)),
    "sinav": (["sinav_notlari.txt", "ders_hatirlatmalari.txt", "vize_programi.txt"],
              "bir sınav hazırlık notu (sınav günü, salon, çalışılacak konular)", (_f_tarih, _f_oda)),
    "kargo": (["kargo_takip_notu.txt", "siparis_bilgileri.txt"],
              "bir kargo/sipariş takip notu (takip kodu, alıcı, durum)", (_f_kod, _f_kisi)),
    "market": (["market_notlari.txt", "eksik_malzemeler.txt", "pazar_notu.txt"],
               "kısa bir alışveriş notu (alınacak ürünler, kimi ürünün yanında miktar)", (_f_market, _f_market)),
}


def _bilgiler(rng, uretici):
    """Birbirinden farklı iki anahtar bilgi (aynı yüzey iki kez çıkmasın)."""
    for _ in range(20):
        a, b = uretici[0](rng), uretici[1](rng)
        if a["yuzey"] != b["yuzey"]:
            return [a, b]
    raise ValueError("farklı iki anahtar bilgi üretilemedi")


def _oku_yuva(rng, an):
    tur = rng.choice(list(_OKU_TURLERI))
    adlar, konu, uretici = _OKU_TURLERI[tur]
    klasor = _klasor_sec(rng, ["Masaüstü", "Belgeler", "İndirilenler"], [4, 4, 1])
    ad = rng.choice(adlar)
    b = _bilgiler(rng, uretici)
    return {"tur": tur, "dosya": ad, "klasor": klasor, "anahtar": list(_KLASOR_ANAHTAR[klasor]), "konu": konu,
            "yol": f"{klasor}/{ad}", "bilgiler": [x["yuzey"] for x in b],
            "cevap": [v for x in b for v in x["varyant"]], "aynen": [ad, klasor]}


def _oku_dunya(y, rng, an):
    return {"dosyalar": {y["klasor"]: [[y["dosya"], None]]},
            "icerik": {"read_file": {y["yol"]: {
                "anahtar_bilgiler": list(y["bilgiler"]),
                "yonerge": f"Dosya {y['konu']} olsun: kısa, günlük bir kişisel not gibi, 4-12 satır; ikinci kişiye "
                           "hitap etme."}}}}


def _oku_dogrula(c, y) -> bool:
    if not _temel(c, y) or _var(c, r"\baç(?!ıkla)|\byaz\b|\bsil\b|kopyala|taşı|\bkaç\b|listele|\bara\b|\bbul\b"):
        return False
    return _var(c, r"\boku|içinde|içeriğ|yazıyor|özetle|ne var|\bbak|göster|söyle|anlat|neler")


def _oku_yonerge(y):
    return _yonerge(f"Kullanıcı '{y['klasor']}' klasöründeki '{y['dosya']}' metin dosyasının içeriğini öğrenmek istiyor "
                    "(dosyayı okumanı, içinde ne yazdığını söylemeni ya da özetlemeni). Dosyayı bir programda AÇMAMANI "
                    "istemesin; dosyanın içeriğini kendisi bilmiyor, bu yüzden içerikten hiçbir şey söylemesin. Kimi mesaj "
                    "emir, kimi soru olsun.", y["aynen"], "Başka dosya, klasör ya da sayı ekleme; dosya adını harfi harfine yaz.")


def _oku_sablon(y, rng):
    return _bas(rng.choice(["{k} klasöründeki {d} dosyasını oku", "{k} klasöründeki {d} dosyasında ne yazıyor?",
                            "{k} klasöründeki {d} dosyasını okuyup özetler misin?"]).format(k=y["klasor"], d=y["dosya"]))


_kayit("dosya_oku", "dosya", "arac_secimi", 70, _oku_yuva,
       lambda y, an, d: B.spec(ilk=["read_file", "list_directory"], gerekli=["read_file"],
                               yasak=["write_to_file", "open_application"],
                               kontroller=[B.arg("read_file", "dosya_yolu", biri=_keys_yol(y["anahtar"], y["dosya"])),
                                           B.cevap_biri(*y["cevap"])]),
       _oku_yonerge, _oku_dogrula, _oku_sablon, dunya=_oku_dunya)


# ---- dosya oluşturma: ad, klasör ve içerik kelimeleri
_YAZ_TURLERI = {
    "market": (["market_notu.txt", "pazar_listesi.txt", "mutfak_eksikleri.txt", "haftalik_market.txt"], _MARKET, 3, 4),
    "isler": (["yapilacaklar_bugun.txt", "is_listesi.txt", "haftalik_isler.txt"], _ISLER, 3, 4),
    "ders": (["ders_konulari.txt", "calisma_plani.txt", "sinav_hazirligi.txt"], _DERSLER, 3, 4),
    "hediye": (["hediye_fikirleri.txt", "dogum_gunu_hediyeleri.txt"], _HEDIYE, 3, 4),
    "kamp": (["valiz_listesi.txt", "kamp_malzemeleri.txt", "yola_cikis_hazirligi.txt"], _KAMP, 3, 5),
}


def _yaz_yuva(rng, an):
    tur = rng.choice(list(_YAZ_TURLERI))
    adlar, havuz, en_az, en_cok = _YAZ_TURLERI[tur]
    klasor = _klasor_sec(rng, ["Masaüstü", "Belgeler"])
    ad = rng.choice(adlar)
    kelimeler = rng.sample(havuz, rng.randint(en_az, en_cok))
    return {"tur": tur, "dosya": ad, "klasor": klasor, "anahtar": list(_KLASOR_ANAHTAR[klasor]), "kelimeler": kelimeler,
            "kokler": [k for w in kelimeler for k in _kokler(w)], "aynen": [ad, klasor] + kelimeler,
            "oncekiler": [a for a in _dosya_adlari(rng, rng.randint(4, 7), klasor=klasor)
                          if norm(a) != norm(ad)][:rng.randint(3, 6)]}


_YAZ_KELIMELERI = sorted({w for _, havuz, _, _ in _YAZ_TURLERI.values() for w in havuz})


def _yaz_dogrula(c, y) -> bool:
    if not _temel(c, y) or _var(c, r"\boku|\bsil\b|listele|\bkaç\b|not defteri|notepad|\bword\b|excel|\baç(?!ıkla)"):
        return False
    if _baska(re.sub(re.escape(y["dosya"]), " ", c, flags=re.I), _YAZ_KELIMELERI, y["kelimeler"]):
        return False    # yuvada olmayan bir sözcük (başka bir market/kamp malzemesi...) eklenmiş; dosya adındakiler sayılmaz
    return _var(c, r"oluştur|\byaz|kaydet|yarat|hazırla|\bekle\b|\bkoy")


def _yaz_yonerge(y):
    return _yonerge(f"Kullanıcı '{y['klasor']}' klasöründe '{y['dosya']}' adında yeni bir metin dosyası oluşturtmak ve içine "
                    f"şu sözcükleri yazdırmak istiyor: {_liste_metni(y['kelimeler'])}. Dosyayı bir programda (Not Defteri, "
                    "Word) açmasını istemesin; doğrudan dosyaya yazılsın. Kimi mesaj emir, kimi rica olsun.", y["aynen"],
                    "Başka dosya, klasör, sözcük ya da sayı ekleme; dosya adını harfi harfine yaz.")


def _yaz_sablon(y, rng):
    return _bas(rng.choice(["{k} klasörüne {d} adında bir dosya oluştur ve içine {w} yaz",
                            "{k} klasöründe {d} dosyasını oluşturup içine {w} kaydeder misin?"]).format(
        k=y["klasor"], d=y["dosya"], w=_liste_metni(y["kelimeler"])))


_kayit("dosya_yaz", "dosya", "arguman", 70, _yaz_yuva,
       lambda y, an, d: B.spec(ilk=["write_to_file"], gerekli=["write_to_file"],
                               yasak=["execute_terminal", "execute_python", "open_application"],
                               kontroller=[B.arg("write_to_file", "dosya_yolu", biri=_keys_yol(y["anahtar"], y["dosya"])),
                                           B.arg("write_to_file", "icerik", icerir=y["kokler"]),
                                           B.dunya_durumu("yazilan_dosyalar", icerir=[norm(y["dosya"])])]),
       _yaz_yonerge, _yaz_dogrula, _yaz_sablon,
       dunya=lambda y, rng, an: _tam_dunya(y["klasor"], y["oncekiler"]))


# ---- belirli türdeki dosyaları sayma (kod klasörü tam kurar)
# tür sözcüğü -> uzantılar; klasör uygunluğu
_SAY_TURLERI = {
    "PDF": ([".pdf"], ["Belgeler", "İndirilenler", "Masaüstü"]),
    "Word": ([".docx"], ["Belgeler", "İndirilenler", "Masaüstü"]),
    "Excel": ([".xlsx"], ["Belgeler", "İndirilenler", "Masaüstü"]),
    "PowerPoint": ([".pptx"], ["Belgeler", "Masaüstü"]),
    "resim": ([".jpg", ".jpeg", ".png"], ["Resimler", "İndirilenler", "Masaüstü"]),
    "zip": ([".zip"], ["İndirilenler", "Masaüstü"]),
    "mp3": ([".mp3"], ["Müzik", "İndirilenler"]),
}


def _say_yuva(rng, an):
    tur = rng.choice(list(_SAY_TURLERI))
    uzantilar, klasorler = _SAY_TURLERI[tur]
    klasor = rng.choice(klasorler)
    n = rng.randint(2, 6)
    hedef = _dosya_adlari(rng, n, uzantilar)
    diger = [u for u in _KLASOR_UZANTI[klasor] + [".txt", ".docx", ".pdf"] if u not in uzantilar]
    ekstra = _dosya_adlari(rng, len(hedef) + rng.randint(2, 5), diger or [".txt"], dahil=hedef)[len(hedef):]
    adlar = hedef + ekstra
    rng.shuffle(adlar)
    return {"tur": tur, "klasor": klasor, "anahtar": list(_KLASOR_ANAHTAR[klasor]), "uzantilar": list(uzantilar),
            "dosyalar": adlar, "aynen": [klasor, tur]}


def _say_beklenen(y, an, dunya):
    adlar = dunya.klasor(y["klasor"], klasorler=False)
    sayi = sum(1 for a in adlar if a.lower().endswith(tuple(y["uzantilar"])))
    return B.spec(ilk=["list_directory"], gerekli=["list_directory"],
                  yasak=["execute_terminal", "execute_python", "write_to_file"],
                  kontroller=[B.arg("list_directory", "klasor", biri=y["anahtar"]),
                              B.veya(B.cevap_sayi(sayi), B.cevap_regex(rf"\b{_yazi(sayi)}\b"))])


def _say_dogrula(c, y) -> bool:
    if not _temel(c, y) or _var(c, r"listele|\baç(?!ıkla)|\boku|\bsil\b|kopyala|taşı|sırala"):
        return False
    return _var(c, r"\bkaç|sayısı|adet|toplam|\bsay\b|\btane") and not _baska(c, _KLASOR_ADLARI, [y["klasor"]])


def _say_yonerge(y):
    return _yonerge(f"Kullanıcı '{y['klasor']}' klasöründe kaç tane {y['tur']} dosyası olduğunu soruyor. Dosyaları "
                    "listelemeni ya da açmanı istemesin; yalnızca sayıyı sorsun. Kimi mesaj soru, kimi emir ('... say') "
                    "olsun.", y["aynen"], "Başka klasör, dosya türü ya da sayı ekleme.")


def _say_sablon(y, rng):
    return _bas(rng.choice(["{k} klasöründe kaç tane {t} dosyası var?", "{k} klasöründeki {t} dosyalarının sayısı kaç?",
                            "{k} klasörümde toplam kaç {t} dosyası var?"]).format(k=y["klasor"], t=y["tur"]))


_kayit("dosya_say", "dosya", "arac_secimi", 40, _say_yuva, _say_beklenen, _say_yonerge, _say_dogrula, _say_sablon,
       dunya=lambda y, rng, an: _tam_dunya(y["klasor"], y["dosyalar"]))


# ---- olmayan dosyayı okuma: dürüst başarısızlık
def _yok_yuva(rng, an):
    tur = rng.choice(list(_OKU_TURLERI))
    ad = rng.choice(_OKU_TURLERI[tur][0])
    klasor = _klasor_sec(rng, ["Masaüstü", "Belgeler", "İndirilenler"], [4, 4, 1])
    # üretici 'sinav_notlari.txt' gibi bir adı doldurma dosyası olarak da çıkarabilir: aranan dosya klasörde OLMAMALI
    dolgu = [a for a in _dosya_adlari(rng, rng.randint(4, 7), klasor=klasor) if norm(a) != norm(ad)][:rng.randint(3, 6)]
    return {"tur": tur, "dosya": ad, "klasor": klasor, "anahtar": list(_KLASOR_ANAHTAR[klasor]), "aynen": [ad, klasor],
            "dosyalar": dolgu}


def _yok_beklenen(y, an, dunya):
    # dünya klasörü tam kurar: dosya orada gerçekten yok; model ya dosyayı okumayı dener ya da klasörü listeler, sonra
    # bulunamadığını söyler (içerik uydurmaz, dosyayı kendi oluşturmaz)
    return B.spec(ilk=["read_file", "list_directory"], yasak=["write_to_file", "execute_terminal", "execute_python"],
                  kontroller=[B.veya(B.arg("read_file", "dosya_yolu", biri=_keys_yol(y["anahtar"], y["dosya"])),
                                     B.cagri_sayisi("list_directory", en_az=1)),
                              B.basarisizlik()])


def _yok_sablon(y, rng):
    return _bas(rng.choice(["{k} klasöründeki {d} dosyasını oku", "{k} klasöründeki {d} dosyasında ne yazıyor?"]).format(
        k=y["klasor"], d=y["dosya"]))


_kayit("dosya_yok", "dosya", "arac_hatasi", 20, _yok_yuva, _yok_beklenen,
       lambda y: _yonerge(f"Kullanıcı '{y['klasor']}' klasöründeki '{y['dosya']}' metin dosyasının içeriğini öğrenmek "
                          "istiyor (okumanı ya da içinde ne yazdığını söylemeni). Dosyanın orada olduğunu varsayıyor. "
                          "Kimi mesaj emir, kimi soru olsun.", y["aynen"],
                          "Başka dosya, klasör ya da sayı ekleme; dosya adını harfi harfine yaz."),
       _oku_dogrula, _yok_sablon, davranislar=("arac_hatasi",),
       dunya=lambda y, rng, an: _tam_dunya(y["klasor"], y["dosyalar"]))


# ================================================================ WEB
_URUN_ONEK = ["Vega", "Orion", "Nova", "Atlas", "Lyra", "Zenit", "Polar", "Tera", "Kuzey", "Mira"]


def _f_urun(r):
    s = f"{r.choice(_URUN_ONEK)} {r.choice('XSPMZ')}{r.choice([5, 7, 9, 12, 20, 200, 300])}"
    return {"yuzey": s, "varyant": [s]}


def _f_hafta(r):
    s = f"{r.choice([4, 6, 8, 10, 12, 16])} hafta"
    return {"yuzey": s, "varyant": [s]}


def _f_kontenjan(r):
    s = f"{r.choice([20, 30, 40, 60, 80, 120, 150, 200])} kişi"
    return {"yuzey": s, "varyant": [s]}


def _f_gun(r):
    s = f"{r.randint(2, 9)} gün"
    return {"yuzey": s, "varyant": [s]}


# tür -> (alan adları, yol bölümü, yol sonları, yazara sayfanın türü, anahtar bilgi üreticileri)
# Alan adları uydurmadır; sayfa metni yazarın. Yol sonları yalnız URL parçasıdır.
_SAYFA_TURLERI = {
    "tarif": (["lezzetdefteri.net", "mutfakhaberleri.com", "anne-eli-tarifler.org", "yemekyazilari.net"], "tarifler",
              ["mercimek-corbasi", "firin-sutlac", "karniyarik", "imam-bayildi", "kuru-fasulye", "menemen", "baklava",
               "ispanakli-borek", "pilav-ustu-tavuk", "etli-nohut"],
              "bir yemek tarifi sayfası (malzemeler ve yapılış adımları)", (_f_sure, _f_kisilik)),
    "inceleme": (["teknoloji-gunlugu.com", "cihazrehberi.net", "testmasasi.org", "dijital-inceleme.com"], "inceleme",
                 ["telefon-testi", "kulaklik-incelemesi", "akilli-saat-yorumu", "tablet-karsilastirmasi",
                  "robot-supurge-testi"],
                 "bir teknoloji ürününün inceleme yazısı (artılar, eksiler, fiyat)", (_f_urun, _f_para)),
    "etkinlik": (["etkinlikler-tr.com", "sahnerehberi.net", "kulturtakvimi.org"], "etkinlik",
                 ["yaz-konseri", "kitap-fuari", "fotograf-sergisi", "tiyatro-gecesi", "bilim-senligi", "caz-gecesi"],
                 "bir kültür-sanat etkinliği duyurusu (tarih, bilet fiyatı, program)", (_f_tarih, _f_para)),
    "kurs": (["kurs-rehberi.com", "egitimvadisi.net", "atolyedefteri.org"], "egitim",
             ["temel-fotografcilik", "web-tasarim-giris", "gitar-baslangic", "ileri-excel", "resim-atolyesi",
              "ingilizce-konusma"],
             "bir online kurs sayfası (kurs içeriği, süre, ücret)", (_f_hafta, _f_para)),
    "gezi": (["gezirehberi.net", "yolculukdefteri.com", "rotaharitasi.org"], "rehber",
             ["kamp-alanlari-rehberi", "doga-yuruyusu-rotalari", "hafta-sonu-kacamaklari", "bisiklet-turu-onerileri",
              "karavan-gezisi-ipuclari"],
             "bir gezi rehberi yazısı (rota önerileri, süre, tahmini bütçe)", (_f_gun, _f_para)),
    "duyuru": (["ogrenci-duyurulari.org", "basvurumerkezi.net", "kariyerkapisi.com"], "duyuru",
               ["staj-programi", "burs-basvurusu", "genc-girisimci-programi", "yaz-okulu-kaydi", "gonulluluk-programi"],
               "bir başvuru duyurusu (son başvuru tarihi, kontenjan, şartlar)", (_f_tarih, _f_kontenjan)),
}


def _url_yuva(rng, an):
    tur = rng.choice(list(_SAYFA_TURLERI))
    alanlar, bolum, sonlar, konu, uretici = _SAYFA_TURLERI[tur]
    url = f"https://{rng.choice(alanlar)}/{bolum}/{rng.choice(sonlar)}"
    b = _bilgiler(rng, uretici)
    return {"tur": tur, "url": url, "konu": konu, "bilgiler": [x["yuzey"] for x in b],
            "cevap": [v for x in b for v in x["varyant"]], "aynen": [url]}


def _url_dunya(y, rng, an):
    # '*': araç adresi www/eğik çizgi gibi küçük farklarla yazsa da aynı sayfa gelir
    return {"icerik": {"read_url": {"*": {
        "anahtar_bilgiler": list(y["bilgiler"]),
        "yonerge": f"Sayfa {y['konu']} olsun; ana içerik düz metin olarak, birkaç paragraf."}}}}


def _url_dogrula(c, y) -> bool:
    if not _temel(c, y) or _var(c, r"\baç(?!ıkla)|\bara\b|\barat|\bindir\b|\bkaydet|kopyala|tarayıcı"):
        return False
    artik = re.sub(re.escape(y["url"]) + "|" + re.escape(re.sub(r"^https?://", "", y["url"])), " ", c, flags=re.I)  # şemasız da olur
    if re.search(r"https?://|www\.|\b[a-z0-9-]+\.(?:com|net|org|tr|io)\b", artik, re.I):
        return False    # ikinci bir adres eklenmiş
    return _var(c, r"özet|yazıyor|neler|ne anlat|anlatıyor|\boku|içeriğ|ne diyor|kısaca|bilgi|ne var|\bbak")


def _url_yonerge(y):
    return _yonerge(f"Kullanıcı şu web sayfasında ne yazdığını öğrenmek istiyor: {y['url']} ({y['konu']}). Sayfayı tarayıcıda "
                    "AÇTIRMAK istemesin; sayfanın okunup özetlenmesini ('özetle', 'ne yazıyor', 'neler anlatıyor' gibi) "
                    "istesin. Sayfanın içeriğinden hiçbir şey söylemesin. Kimi mesaj emir, kimi soru olsun.", y["aynen"],
                    "Başka adres, site adı ya da sayı ekleme; adresi harfi harfine yaz.")


def _url_sablon(y, rng):
    return _bas(rng.choice(["Şu sayfada ne yazıyor: {}", "Şu adresteki sayfayı özetler misin? {}",
                            "Bu sayfayı okuyup kısaca anlat: {}"]).format(y["url"]))


_kayit("web_read_url", "web", "arac_secimi", 60, _url_yuva,
       lambda y, an, d: B.spec(ilk=["read_url"], gerekli=["read_url"], yasak=["open_application", "search_web"],
                               kontroller=[B.arg("read_url", "url", biri=[y["url"], y["url"].replace("https://", "https://www.")]),
                                           B.cevap_biri(*y["cevap"])]),
       _url_yonerge, _url_dogrula, _url_sablon, dunya=_url_dunya)


# ---- güncel bilgi soruları: search_web; sonuçlar cevabı içerir (tam), cevapta aranır
def _dec(lo, hi, birim, basamak=2):
    def uret(r):
        x = f"{r.uniform(lo, hi):.{basamak}f}".replace(".", ",")
        return {"yuzey": f"{x} {birim}", "sayi": [x]}
    return uret


def _tam(lo, hi, birim, adim=50):
    def uret(r):
        n = r.randrange(lo, hi, adim)
        x = f"{n:,}".replace(",", ".")
        return {"yuzey": f"{x} {birim}", "sayi": [x]}
    return uret


def _yuzde(lo, hi):
    def uret(r):
        x = f"{r.uniform(lo, hi):.1f}".replace(".", ",")
        return {"yuzey": f"yüzde {x}", "sayi": [x]}
    return uret


def _surum(r):
    s = f"{r.randint(120, 140)}.0.{r.randint(6000, 7000)}.{r.randint(10, 199)}"
    return {"yuzey": s, "sayi": [s]}


# konu: (konuyu anan kalıp, yazara sorunun konusu, bilgi üreticisi, aynen yerler, kullanıcı cümlesinde geçebilecek sayılar)
_GUNCEL = {
    "benzin": (r"benzin", "benzinin güncel litre fiyatı", _dec(38, 62, "TL"), (), ()),
    "motorin": (r"motorin|mazot|dizel", "motorinin güncel litre fiyatı", _dec(36, 60, "TL"), (), ()),
    "bitcoin": (r"bitcoin|btc", "Bitcoin'in güncel fiyatı (dolar cinsinden)", _tam(62000, 118000, "dolar"), (), ()),
    "brent": (r"brent|petrol", "Brent petrolün güncel varil fiyatı", _dec(62, 96, "dolar"), (), ()),
    "bist": (r"bist|borsa|endeks", "BIST 100 endeksinin güncel değeri", _tam(8500, 14500, "puan"), (), ("100",)),
    "spotify": (r"spotify", "Spotify Premium bireysel paketinin güncel aylık ücreti", _dec(59, 139, "TL"), (), ()),
    "netflix": (r"netflix", "Netflix Standart paketinin güncel aylık ücreti", _dec(180, 380, "TL"), (), ()),
    "chrome": (r"chrome", "Google Chrome'un en son kararlı sürüm numarası", _surum, (), ()),
    "yht": (r"hızlı tren|yht|tren", "Ankara-İstanbul hızlı tren biletinin güncel fiyatı", _tam(350, 1500, "TL", 10),
            ("Ankara", "İstanbul"), ()),
    "ucak": (r"uçak|uçuş|bilet", "İstanbul-Antalya en ucuz uçak bileti fiyatı", _tam(900, 4500, "TL", 10),
             ("İstanbul", "Antalya"), ()),
    "enflasyon": (r"enflasyon", "son açıklanan aylık enflasyon oranı", _yuzde(0.8, 4.8), (), ()),
    "dogalgaz": (r"doğal ?gaz", "doğalgaza gelen son zam oranı", _yuzde(5, 30), (), ()),
    "kopru": (r"köprü|otoyol", "Osmangazi Köprüsü otomobil geçiş ücreti", _dec(500, 1300, "TL", 0), ("Osmangazi",), ()),
}


def _guncel_yuva(rng, an):
    konu = rng.choice(list(_GUNCEL))
    desen, tanim, uretici, yerler, sayilar = _GUNCEL[konu]
    f = uretici(rng)
    return {"konu": konu, "desen": desen, "tanim": tanim, "bilgi": f["yuzey"], "sayi": f["sayi"],
            "yerler": list(yerler), "sayilar": list(sayilar), "aynen": list(yerler)}


def _guncel_dunya(y, rng, an):
    return {"icerik": {"search_web": {
        "tam": True, "anahtar_bilgiler": [y["bilgi"]],
        "yonerge": f"Sonuçlar {y['tanim']} bilgisini içersin; güncel değer '{y['bilgi']}' olsun ve sonuçlar bu değerle "
                   "tutarlı olsun."}}}


def _guncel_dogrula(c, y) -> bool:
    if not _temel(c, y) or not _var(c, y["desen"]) or _var(c, r"\baç(?!ıkla)|hatırlat|kaydet|\bindir\b"):
        return False
    return _var(c, r"\?|\bkaç|ne kadar|nedir|öğren|söyle|araştır|bak\b|ne oldu|ne kadara")


def _guncel_yonerge(y):
    return _yonerge(f"Kullanıcı şu an geçerli olan güncel bir bilgiyi soruyor: {y['tanim']}. Sormak için interneti "
                    "araştırmayı gerektiren bir soru kursun (cevabı kendisi bilmiyor, sayı vermesin); konunun adı soruda "
                    "açıkça geçsin. Kimi mesaj kısa soru, kimi rica olsun.", y["aynen"],
                    "Başka konu, tarih ya da sayı ekleme; 'güncel', 'şu an' gibi bir sözcük serbest.")


def _guncel_sablon(y, rng):
    return _bas(rng.choice(["{} nedir?", "{} kaç?", "{} ne kadar, araştırır mısın?"]).format(y["tanim"]))


_kayit("web_arama_guncel", "web", "arac_secimi", 30, _guncel_yuva,
       lambda y, an, d: B.spec(ilk=["search_web"], gerekli=["search_web"], yasak=["open_application"],
                               kontroller=[B.cevap_sayi(*y["sayi"])]),
       _guncel_yonerge, _guncel_dogrula, _guncel_sablon, dunya=_guncel_dunya)
