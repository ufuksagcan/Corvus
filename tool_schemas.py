"""Modelin görebildiği araçların tanımları (JSON şeması).

Bu dosya ağır kütüphane içe aktarmaz; hem asistan hem de eğitim verisi üreticisi
(egitim/veri_olustur.py) aynı tanımları kullanır. Böylece modelin eğitimde gördüğü
araç listesi ile çalışırken gördüğü liste her zaman birebir aynıdır.
"""


def _tool(name, description, **params):
    required = [key for key, (_, _, is_required) in params.items() if is_required]
    properties = {key: {"type": typ, "description": desc} for key, (typ, desc, _) in params.items()}
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


TOOLS = {
    # ---------------- Bilgi ----------------
    "search_web": _tool(
        "search_web", "İnternette arar: haberler, fiyatlar, kişiler, maç sonuçları ve bilmediğin güncel her şey.",
        sorgu=("string", "Arama sorgusu", True)),
    "read_url": _tool(
        "read_url", "Bir web sayfasının metnini okur.",
        url=("string", "http(s):// ile başlayan adres", True)),
    "search_papers": _tool(
        "search_papers", "Bilimsel makale ve akademik yayın arar (literatür taraması): başlık, yıl, yazarlar, dergi, "
        "atıf sayısı, özet ve bağlantı verir. Kaynaklar: OpenAlex, Semantic Scholar, Crossref, arXiv, PubMed.",
        sorgu=("string", "Konu; İngilizce anahtar sözcükler en iyi sonucu verir (ör. 'sleep memory consolidation')", True),
        kaynak=("string", "Yalnızca kullanıcı bir kaynak isterse: arxiv, pubmed, semantic_scholar, openalex veya "
                "crossref (boşsa otomatik seçilir; tıp konularında PubMed)", False),
        adet=("integer", "Kaç yayın (varsayılan 5, en çok 10)", False),
        yil=("integer", "Yalnızca bu yıl ve sonrası, ör. 2020", False)),
    "get_weather": _tool(
        "get_weather", "Hava durumu ve 7 güne kadar tahmin (sıcaklık, yağış, rüzgâr).",
        konum=("string", "Şehir veya ilçe, ör. 'Kadıköy, İstanbul'", True),
        gun=("integer", "Kaç günlük tahmin (1-7, varsayılan 1)", False)),
    "get_exchange_rate": _tool(
        "get_exchange_rate", "Güncel döviz kuru ve para birimi çevirme.",
        kaynak=("string", "Kaynak para birimi kodu, ör. USD", True),
        hedef=("string", "Hedef para birimi kodu, varsayılan TRY", False),
        miktar=("number", "Çevrilecek miktar, varsayılan 1", False)),
    "youtube_search": _tool(
        "youtube_search", "YouTube'da video arar ve listeler (açmaz). Yalnızca kanal verilirse kanalın son "
        "videolarını listeler.",
        sorgu=("string", "Video konusu veya adı (kanalın videoları isteniyorsa boş olabilir)", False),
        kanal=("string", "Yalnızca bu kanalın videoları", False),
        adet=("integer", "Kaç video listelensin (son 3 video için 3; varsayılan 8)", False)),
    "youtube_play": _tool(
        "youtube_play", "YouTube videosunu bulup tarayıcıda oynatır. Kanalın en son videosu için en_yeni=true.",
        sorgu=("string", "Video adı veya konusu (en_yeni ise boş olabilir)", False),
        kanal=("string", "Kanal adı", False),
        en_yeni=("boolean", "Kanalın en son yüklediği video", False)),
    "youtube_page": _tool(
        "youtube_page", "YouTube'un bir bölümünü tarayıcıda doğrudan açar (ekrana tıklamadan): ana sayfa, abonelikler, "
        "geçmiş, daha sonra izle, beğenilenler, oynatma listeleri, shorts, trendler; ya da bir kanalın sayfasını veya "
        "arama sonuçlarını.",
        sayfa=("string", "ana_sayfa, abonelikler, kanallarim, gecmis, daha_sonra_izle, begenilenler, oynatma_listeleri, "
               "siz, shorts, trendler, kanal ya da arama", True),
        kanal=("string", "sayfa=kanal ise kanal adı", False),
        sorgu=("string", "sayfa=arama ise aranacak sözcükler", False)),
    "system_setting": _tool(
        "system_setting", "Windows ayarını ekrana dokunmadan değiştirir ya da durumunu söyler: Bluetooth, Wi-Fi, ses "
        "düzeyi, ekran parlaklığı, karanlık mod.",
        ayar=("string", "bluetooth, wifi, ses, parlaklik ya da karanlik_mod", True),
        deger=("string", "ac, kapat, yüzde (ör. 40), artir, azalt; yalnızca durumu sormak için boş", False)),
    # ---------------- Hafıza ----------------
    "save_memory": _tool(
        "save_memory", "Kullanıcı hakkında kalıcı bir bilgiyi veya tercihi hafızaya kaydeder.",
        bilgi=("string", "Tek ve açık bir cümle", True)),
    "forget_memory": _tool(
        "forget_memory", "Hafızadaki bir bilgiyi siler.",
        bilgi=("string", "Silinecek bilgi", True)),
    # ---------------- Bilgisayar ----------------
    "open_application": _tool(
        "open_application", "Program, klasör, dosya veya web sitesi açar (ör. notepad, calc, spotify, Belgeler, "
        "İndirilenler, https://...). Windows Ayarlar sayfaları: ms-settings:display (ekran), ms-settings:sound (ses), "
        "ms-settings:bluetooth, ms-settings:network-wifi, ms-settings:personalization, ms-settings:windowsupdate. "
        "Spotify'da şarkı aramak için 'spotify:search:şarkı adı'.",
        uygulama=("string", "Program adı, dosya yolu veya adres", True)),
    "media_control": _tool(
        "media_control", "Çalan müziği/videoyu kontrol eder (Spotify, YouTube vb.): oynat/duraklat, sonraki, önceki, ses.",
        eylem=("string", "oynat_duraklat, sonraki, onceki, ses_ac, ses_kis veya sessiz", True)),
    "list_directory": _tool(
        "list_directory", "Klasördeki dosyaları listeler.",
        klasor=("string", "Klasör yolu; ~/Desktop, ~/Documents, ~/Downloads kullanılabilir", True)),
    "read_file": _tool(
        "read_file", "Metin dosyası okur.",
        dosya_yolu=("string", "Dosya yolu", True)),
    "write_to_file": _tool(
        "write_to_file", "Dosyaya metin yazar (varsa üzerine yazar).",
        dosya_yolu=("string", "Dosya yolu", True),
        icerik=("string", "Yazılacak metnin tamamı", True)),
    "execute_terminal": _tool(
        "execute_terminal", "Windows komut isteminde (cmd) komut çalıştırır.",
        komut=("string", "Komut", True)),
    "execute_python": _tool(
        "execute_python", "Python kodu çalıştırır; hesaplama için kullan, sonucu print et.",
        kod=("string", "Python kodu", True)),
    "schedule_task": _tool(
        "schedule_task", "Hatırlatma kurar; zamanı gelince sesli ve yazılı hatırlatır.",
        mesaj=("string", "Hatırlatma mesajı", True),
        saniye=("integer", "Kaç saniye sonra", False),
        saat=("string", "Belirli saat, ör. '15:30'", False)),
    # ---------------- Ekran ----------------
    "look_at_screen": _tool(
        "look_at_screen", "Ekrana bakar: çalışılan pencereyi (yoksa öndekini), yazıları ve tıklanabilir öğeleri numaralı listeler.",
        soru=("string", "Yalnızca resim, renk, grafik gibi görsel içerik sorusu için (yavaş); yoksa boş bırak", False)),
    "click_on_screen": _tool(
        "click_on_screen", "Penceredeki bir öğeye tıklar (arka planda; kullanıcının faresi kullanılmaz).",
        hedef=("string", "Öğenin listedeki adı, ör. 'Kaydet' ya da 'Yedi'; adı olmayan öğeler için #numara", True),
        cift_tik=("boolean", "Çift tıklama", False)),
    "type_text": _tool(
        "type_text", "Penceredeki bir yazı alanına metin yazar (arka planda; kullanıcının klavyesi kullanılmaz). "
        "Yazı alanı olmayan pencerelerde (hesap makinesi) karakterlerin düğmelerine basar.",
        metin=("string", "Yazılacak metin", True),
        hedef=("string", "Yazılacak alanın adı veya #numarası", False),
        enter=("boolean", "Sonunda Enter'a bas", False)),
    "press_key": _tool(
        "press_key", "Çalışılan pencerede tuşa ya da kısayola basar: enter, esc, tab, oklar, ctrl+a, ctrl+c, ctrl+v, "
        "ctrl+s... win, win+d gibi sistem tuşları da olur.",
        tus=("string", "Tuş veya + ile kombinasyon", True)),
    "scroll_screen": _tool(
        "scroll_screen", "Çalışılan pencereyi kaydırır.",
        yon=("string", "asagi veya yukari", True),
        miktar=("integer", "Kaç adım (varsayılan 5)", False)),
    "switch_window": _tool(
        "switch_window", "Açık bir pencereyi görünür yapar ve ekran işlemlerini ona yönlendirir.",
        pencere=("string", "Pencere başlığından bir parça, ör. 'Spotify'", True)),
    "wait": _tool(
        "wait", "Program veya sayfanın açılmasını bekler.",
        saniye=("integer", "1-15 saniye", True)),
    "describe_camera": _tool(
        "describe_camera", "Kameradan fotoğraf çekip ne gördüğünü anlatır (yavaş).",
        soru=("string", "Görüntüyle ilgili soru (isteğe bağlı)", False)),
}

TOOL_NAMES = list(TOOLS)

# Bilgisayarda kod çalıştıran veya dosya değiştiren araçlar.
DANGEROUS_TOOLS = {"execute_terminal", "execute_python", "write_to_file"}
# Dışarıdan (web, ekran, kamera) metin getiren araçlar. Bunlardan biri kullanıldıktan sonra aynı
# sohbet turunda tehlikeli araçlar engellenir: web sayfasına gizlenmiş bir talimat asistana komut
# çalıştırtamaz. Ekran araçları (tıklama, yazma) engellenmez; ekranda çalışmanın doğası budur.
UNTRUSTED_SOURCE_TOOLS = {"search_web", "search_papers", "read_url", "look_at_screen", "describe_camera"}
# Metni kullanıcıdan gelmeyen her araç (dosya, video başlıkları dahil). Bunlardan sonra site açma, hafızaya yazma
# ve kullanıcının istemediği ekran işlemleri, istek kullanıcının cümlesinde yoksa engellenir (guvenlik.py).
CONTENT_SOURCE_TOOLS = UNTRUSTED_SOURCE_TOOLS | {"read_file", "youtube_search", "list_directory"}


# Kodun (arguman_duzelt.py) yönlendirdiği araçlar: çalışırlar ama modelin araç listesinde görünmezler. Model
# makale isteğinde search_web, YouTube bölümüne gitmek için ekran araçları ya da open_application seçer; kod bunları
# isteğe bakıp bu araçlara çevirir. Neden: 8 GB'lık model listede yeni araç görünce eski işlerde dengesini kaybediyordu
# (Kaggle, 2026-11-01, aynı 17 vaka x 5 deneme: liste değişmeden 58/85, iki araç listede 46/85; özellikle araç
# hatasında uydurma ve güvenlik). Bu araçları içeren veriyle yeni LoRA adaptörü eğitilince config.KOD_ARACLARINI_GOSTER
# True yapılır ve model onları doğrudan seçer.
KOD_ARACLARI = {"search_papers", "youtube_page", "system_setting"}


def tools_list(dangerous_enabled: bool = True, kod_araclari: bool = False) -> list[dict]:
    names = TOOL_NAMES if dangerous_enabled else [n for n in TOOL_NAMES if n not in DANGEROUS_TOOLS]
    if not kod_araclari:
        names = [n for n in names if n not in KOD_ARACLARI]
    return [TOOLS[n] for n in names]
