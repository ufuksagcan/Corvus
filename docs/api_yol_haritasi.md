# API yol haritası

Amaç: asistan mümkün olan her işi ekran görüntüsü alıp tıklayarak değil, doğrudan bir API ya da sistem çağrısıyla yapsın. Ekran kontrolü yalnızca API'si olmayan işler için yedek yol olarak kalır.

## Seçim kuralları

1. **Önce anahtarsız ve ücretsiz servis.** Anahtar gerektiren servis yalnızca yedek olur ve `.env`'de anahtar yoksa sessizce atlanır.
2. **Her servis için ayrı araç değil, konu başına bir araç.** 8 GB'lık modelde araç sayısı arttıkça seçim bozulur. Aynı konudaki servisler tek aracın arkasında sırayla denenir (`search_web`: DuckDuckGo → SearXNG → Brave).
3. **Yeni araç önce "kod aracı" olarak gelir.** Kaggle ölçümünde (2026-11-01) iki yeni aracı modelin listesine eklemek eski işlerde başarıyı düşürdü (aynı 17 vaka x 5 denemede 58/85 → 46/85). Bu yüzden yeni araçlar `tool_schemas.KOD_ARACLARI` içinde başlar: çalışırlar ama model görmez, `arguman_duzelt.py` modelin seçtiği genel aracı (search_web, open_application, ekran araçları) isteğe bakıp bunlara çevirir. Eğitim verisi bu araçları içerir; yeni LoRA adaptörü eğitilince `config.KOD_ARACLARINI_GOSTER = True` yapılır.
4. **Mümkünse yeni araç yerine mevcut araca veri eklenir.** Vikipedi, altın, kripto, deprem, namaz vakti, manşetler, yol mesafesi ve TDK sözlüğü ayrı araç değildir: `search_web` sorgusu bu konulardan birine uyuyorsa ilgili API web aramasıyla aynı anda sorgulanır ve sonucu listenin ilk sırasına konur (`canli_veri.py`). Model aynı aracı aynı biçimde görür, eğitim ve istem değişmez; yalnızca ilk sonuç tahmin yerine kaynağın kendi verisi olur.
5. **Kesin istekleri kod düzeltir.** Model yanlış araç seçerse `arguman_duzelt.py` isteğe bakıp doğru araca çevirir (ör. "makale bul" → `search_papers`, "YouTube'da ana sayfaya geç" → `youtube_page`).
6. **Her yeni araç ölçülür.** `tests/arac_secimi.py` ve `tests/zorlu_test` Kaggle'da araçtan önce ve sonra koşulur; seçim düşerse araç birleştirilir ya da istem düzeltilir.
7. **Dışarıdan metin getiren her araç** `UNTRUSTED_SOURCE_TOOLS` kümesine eklenir (sayfadaki talimatlar komut sayılmaz).

## Durum

| Sıra | Konu | Araç | Servis (anahtarsız) | Durum |
|---|---|---|---|---|
| 1 | Web araması | `search_web` | ddgs (DuckDuckGo vb.), SearXNG, Brave (anahtarlı) | Bu PR |
| 2 | Literatür taraması | `search_papers` | OpenAlex, Semantic Scholar, Crossref, arXiv, PubMed | Bu PR |
| 3 | YouTube gezinme | `youtube_page` | youtube.com adresleri (ana sayfa, abonelikler, geçmiş...) | Bu PR |
| 4 | Müzik | `spotify_play` | Spotify | PR #7 |
| 5 | Windows ayarları | `system_setting` | Windows API: Bluetooth ve Wi-Fi (Windows.Devices.Radios), ses (Core Audio), parlaklık (WMI), karanlık mod (kayıt defteri); yönetici izni gerekmez | Bu PR (kod aracı) |
| 6 | Ansiklopedik bilgi | `search_web` içinde (yeni araç yok) | Vikipedi API (tr, yoksa en): "nedir / kimdir" sorgularında giriş paragrafı ilk sonuç olur; fiyat, hava, maç gibi güncel sorgularda denenmez | Bu PR |
| 7 | Haberler | `search_web` içinde | AA, TRT Haber, BBC Türkçe RSS: "haber / son dakika / gündem" sorgularında en yeni manşetler (ajans başına en çok 2), konu varsa o konudaki haberler | Bu PR |
| 8 | Deprem | `search_web` içinde | AFAD olay servisi (saatler UTC'den Türkiye saatine), erişilemezse Kandilli; il adı varsa o ile süzülür | Bu PR |
| 9 | Namaz vakitleri | `search_web` içinde | Aladhan, Diyanet yöntemi (method 13; imsak = Fajr). Şehir yoksa eklenmez | Bu PR |
| 10 | Altın, kripto | `search_web` içinde; kripto `get_exchange_rate` ile de | Truncgil Finans (gram, çeyrek, yarım, tam, Cumhuriyet, ata, bilezik, gümüş), CoinGecko, sınırlanırsa Binance | Bu PR |
| 11 | Yol süresi ve mesafe | `search_web` içinde | OSRM + Nominatim: sorguda iki il ve "arası / kaç km / kaç saat" varsa karayolu mesafesi ve süresi | Bu PR |
| 12 | Sözlük | `search_web` içinde | TDK Güncel Türkçe Sözlük: "X ne demek / anlamı" sorgularında ilk üç anlam ve örnek. Çeviri için API eklenmedi: MyMemory çalışıyor ama model çeviriyi kendisi daha iyi yapıyor | Bu PR |
| 13 | Spor skorları | `get_scores` | TheSportsDB (eski "3" anahtarı kapandı; ücretsiz deneme anahtarı "123") | Planlandı |
| 14 | Takvim ve e-posta | ayrı araçlar | Google Calendar / Gmail (OAuth gerekir) | Kullanıcı onayıyla, en son |

Sıra, ekran kontrolünün en çok hata verdiği ve en sık istenen işlere göre: Windows ayarları (Bluetooth, Wi-Fi, ses) şu an ekrandan yapılıyor ve en kırılgan yol bu, o yüzden ilk sırada.

## Derin araştırma

"X hakkında detaylı / kapsamlı araştırma yap", "rapor hazırla" isteklerinde adımları kod yürütür (`derin_arastirma.py`, `config.DERIN_ARASTIRMA`): model 3 arama sorgusu yazar, 4 web araması ve bilimsel yayın taraması yapılır, en iyi 5 sayfa okunur, model her sayfadan ayrı not çıkarır (ilgisiz sayfayı atar), sonra notlardan [n] atıflı, başlıklı bir rapor yazar. Kaynakça kodla ve gerçek bağlantılarla eklenir. Kaggle T4'te 8B modelle bir rapor 3,5-4 dakika sürdü.

## Kendi API'si olmayan işler

Nöbetçi eczane, bilet ve kargo takibi gibi işlerin ücretsiz resmi API'si yok; bunlar `search_web` + `read_url` ile kalır.
