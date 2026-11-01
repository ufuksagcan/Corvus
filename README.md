# personal assistan
An AI model capable of performing any kind of function.

## API araçları (ekran kontrolü yalnızca yedek yol)

Asistan bir işi yapabilen doğrudan bir araç varsa onu kullanır; programı açıp ekrana tıklamak yalnızca araç olmayan işler içindir. Varsayılan servislerin hepsi ücretsiz ve anahtarsızdır.

| Araç | Ne yapar | Servis |
|---|---|---|
| `search_web` | Web araması; biri çalışmazsa sıradakine geçer. Konu uyarsa ilk sonuç kaynağın kendi verisidir: "X nedir / kimdir" için Vikipedi, altın, kripto, son depremler, namaz vakitleri, manşetler, iki il arası yol, "X ne demek" | DuckDuckGo (ddgs) → SearXNG → Brave; Vikipedi, Truncgil, CoinGecko / Binance / Coinbase, AFAD / Kandilli, Aladhan, AA / TRT / BBC Türkçe RSS, OSRM, TDK |
| `search_papers` | Bilimsel makale arar: başlık, yıl, yazar, atıf, özet, DOI | OpenAlex → Semantic Scholar → Crossref → arXiv; tıpta önce PubMed |
| `system_setting` | Bluetooth, Wi-Fi, ses düzeyi, parlaklık, karanlık mod (ekrana dokunmadan) | Windows sistem arayüzleri (PowerShell) |
| `youtube_page` | YouTube ana sayfa, abonelikler, geçmiş, daha sonra izle, kanal ya da arama sayfasını adresle açar | youtube.com adresleri |

İsteğe bağlı ayarlar (`.env`):

```
SEARXNG_URL=          # kendi SearXNG sunucunuz (JSON çıktısı açık olmalı)
BRAVE_API_KEY=        # https://brave.com/search/api/ ücretsiz katman
OPENALEX_EMAIL=       # OpenAlex ve Crossref'te daha hızlı sıra için iletişim adresi
S2_API_KEY=           # Semantic Scholar anahtarı (anahtarsız da çalışır, hız sınırı daha düşük)
NCBI_API_KEY=         # PubMed anahtarı (anahtarsız da çalışır)
```

**Derin araştırma:** "X hakkında detaylı araştırma yap" ya da "kapsamlı rapor hazırla" denirse asistan birkaç arama yapar, makaleleri tarar, en iyi beş sayfayı okur ve [1], [2] atıflı, başlıklı bir rapor yazar; kaynakça gerçek bağlantılarla sona eklenir (`derin_arastirma.py`).

`search_papers`, `youtube_page` ve `system_setting` şimdilik modelin araç listesinde görünmez; kod, modelin seçtiği `search_web` ya da `open_application` / ekran çağrısını isteğe bakıp bunlara çevirir (`config.KOD_ARACLARINI_GOSTER`). Bu araçları içeren veriyle yeni adaptör eğitilince açılır.

Sıradaki API'ler için yol haritası: `docs/api_yol_haritasi.md`.
