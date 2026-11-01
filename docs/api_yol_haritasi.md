# API yol haritası

Amaç: asistan mümkün olan her işi ekran görüntüsü alıp tıklayarak değil, doğrudan bir API ya da sistem çağrısıyla yapsın. Ekran kontrolü yalnızca API'si olmayan işler için yedek yol olarak kalır.

## Seçim kuralları

1. **Önce anahtarsız ve ücretsiz servis.** Anahtar gerektiren servis yalnızca yedek olur ve `.env`'de anahtar yoksa sessizce atlanır.
2. **Her servis için ayrı araç değil, konu başına bir araç.** 8 GB'lık modelde araç sayısı arttıkça seçim bozulur. Aynı konudaki servisler tek aracın arkasında sırayla denenir (`search_web`: DuckDuckGo → SearXNG → Brave).
3. **Yeni araç önce "kod aracı" olarak gelir.** Kaggle ölçümünde (2026-11-01) iki yeni aracı modelin listesine eklemek eski işlerde başarıyı düşürdü (aynı 17 vaka x 5 denemede 58/85 → 46/85). Bu yüzden yeni araçlar `tool_schemas.KOD_ARACLARI` içinde başlar: çalışırlar ama model görmez, `arguman_duzelt.py` modelin seçtiği genel aracı (search_web, open_application, ekran araçları) isteğe bakıp bunlara çevirir. Eğitim verisi bu araçları içerir; yeni LoRA adaptörü eğitilince `config.KOD_ARACLARINI_GOSTER = True` yapılır.
4. **Kesin istekleri kod düzeltir.** Model yanlış araç seçerse `arguman_duzelt.py` isteğe bakıp doğru araca çevirir (ör. "makale bul" → `search_papers`, "YouTube'da ana sayfaya geç" → `youtube_page`).
5. **Her yeni araç ölçülür.** `tests/arac_secimi.py` ve `tests/zorlu_test` Kaggle'da araçtan önce ve sonra koşulur; seçim düşerse araç birleştirilir ya da istem düzeltilir.
6. **Dışarıdan metin getiren her araç** `UNTRUSTED_SOURCE_TOOLS` kümesine eklenir (sayfadaki talimatlar komut sayılmaz).

## Durum

| Sıra | Konu | Araç | Servis (anahtarsız) | Durum |
|---|---|---|---|---|
| 1 | Web araması | `search_web` | ddgs (DuckDuckGo vb.), SearXNG, Brave (anahtarlı) | Bu PR |
| 2 | Literatür taraması | `search_papers` | OpenAlex, Semantic Scholar, Crossref, arXiv, PubMed | Bu PR |
| 3 | YouTube gezinme | `youtube_page` | youtube.com adresleri (ana sayfa, abonelikler, geçmiş...) | Bu PR |
| 4 | Müzik | `spotify_play` | Spotify | PR #7 |
| 5 | Windows ayarları | `system_setting` | Windows API: Bluetooth ve Wi-Fi (Windows.Devices.Radios), ses (Core Audio), parlaklık (WMI), karanlık mod (kayıt defteri); yönetici izni gerekmez | Bu PR (kod aracı) |
| 6 | Ansiklopedik bilgi | `wiki_summary` | Wikipedia REST (tr, yoksa en), Wikidata | Planlandı |
| 7 | Haberler | `get_news` | AA, BBC Türkçe, TRT Haber RSS akışları; GDELT | Planlandı |
| 8 | Deprem | `get_earthquakes` | AFAD olay API'si, Kandilli | Planlandı |
| 9 | Namaz vakitleri | `get_prayer_times` | Aladhan (Diyanet yöntemi) | Planlandı |
| 10 | Altın, kripto, borsa | `get_exchange_rate` genişletilir | Truncgil finans (altın), CoinGecko (kripto) | Planlandı |
| 11 | Yol süresi ve mesafe | `get_route` | OSRM + Nominatim (mevcut) | Planlandı |
| 12 | Sözlük ve çeviri | `dictionary` | TDK Güncel Türkçe Sözlük, MyMemory | Planlandı |
| 13 | Spor skorları | `get_scores` | TheSportsDB | Planlandı |
| 14 | Takvim ve e-posta | ayrı araçlar | Google Calendar / Gmail (OAuth gerekir) | Kullanıcı onayıyla, en son |

Sıra, ekran kontrolünün en çok hata verdiği ve en sık istenen işlere göre: Windows ayarları (Bluetooth, Wi-Fi, ses) şu an ekrandan yapılıyor ve en kırılgan yol bu, o yüzden ilk sırada.

## Kendi API'si olmayan işler

Nöbetçi eczane, bilet ve kargo takibi gibi işlerin ücretsiz resmi API'si yok; bunlar `search_web` + `read_url` ile kalır.
