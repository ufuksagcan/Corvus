# Kişisel Asistan

Windows bilgisayarda yerel çalışan, Türkçe konuşan kişisel asistan: sohbet eder, hava/döviz/web araması yapar,
hatırlatma kurar, dosya ve uygulamalarla çalışır, gerekirse ekranı görüp tıklar. Model bilgisayarda çalışır;
8 GB VRAM'li bir ekran kartı yeter.

## Kurulum

1. Python 3.11+ ve NVIDIA sürücüsü kurulu olsun.
2. GPU destekli PyTorch'u kurun (komut `requirements.txt` dosyasının başında), ardından:
   `pip install -r requirements.txt`
3. (İsteğe bağlı) `.env.example` dosyasını `.env` adıyla kopyalayıp ayarları doldurun.
4. Modelleri önceden indirin: `python data_fetcher.py` (asistan ilk açılışta kendisi de indirir).
5. LoRA adaptörünü `adapters/` altına çıkarın (aşağıya bakın). Adaptör yoksa temel model kullanılır.
6. Başlatın: `Asistanı Başlat.bat` ya da `python app.py`.

## Model

Varsayılan model **Qwen3-4B** (4-bit) ve bu projede eğitilen LoRA adaptörüdür. `.env` dosyasında
`ASISTAN_MODEL` ile değiştirilir:

| `ASISTAN_MODEL` | Model | Adaptör klasörü | Zorlu test (316 vaka) |
|---|---|---|---|
| `4b` (varsayılan) | unsloth/Qwen3-4B-bnb-4bit | `adapters/qwen3-4b-asistan-lora` | %89,6 (temel %84,5) |
| `8b` | unsloth/Qwen3-8B-bnb-4bit | `adapters/qwen3-asistan-lora` | temel %91,3 (eski kod, 312 vaka) |
| `0.6b` | unsloth/Qwen3-0.6B-bnb-4bit | `adapters/qwen3-0.6b-asistan-lora` | %77,2 (temel %50,6), mobil denemesi |

Eğitim ve test Kaggle'da yapılır: `egitim/kaggle_egitim.py`, `egitim/kaggle_test.py`, `egitim/kaggle_unutma.py`.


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
