import os
from pathlib import Path

from dotenv import load_dotenv

# Tüm yollar proje klasörüne göre: asistan hangi klasörden başlatılırsa başlatılsın
# aynı hafızayı ve aynı dosyaları kullanır.
PROJE_DIZINI = Path(__file__).resolve().parent
load_dotenv(PROJE_DIZINI / ".env")


class Config:
    # --- Dil modeli (LLM) ---
    # Qwen3-8B'nin önceden 4-bit'e (NF4) sıkıştırılmış hali: ~6 GB indirme, ~6.5 GB VRAM.
    # Tam sürüm için "Qwen/Qwen3-8B" yazılabilir (16 GB indirir, yüklenirken 4-bit'e çevrilir).
    LLM_MODEL_ID = "unsloth/Qwen3-8B-bnb-4bit"
    # Sohbet şablonu resmi depodan alınır; Colab eğitimi de aynı şablonu kullanır.
    LLM_TOKENIZER_ID = "Qwen/Qwen3-8B"
    # Colab'da eğitilen LoRA adaptörü bu klasöre konur. Klasör yoksa temel model kullanılır.
    LORA_ADAPTER_DIR = PROJE_DIZINI / "adapters" / "qwen3-asistan-lora"
    # True: model cevaplamadan önce "düşünür" (daha isabetli ama birkaç kat yavaş).
    THINKING = False
    # Kelime tablosu (~1,2 GB) GPU yerine RAM'de tutulur; hız değişmez, uzun sohbetlere VRAM kalır.
    EMBEDDINGS_ON_CPU = True
    # İstem + cevabın GPU belleğine sığan toplam uzunluğu. Bu bir tercih değil donanım sınırı:
    # RTX 5050 (8 GB) ölçümü: ~7.900 token 8,9 sn (7,0 GB), ~11.000 token 40,7 sn (8,2 GB, sistem
    # RAM'ine taşıyor). Sınıra yaklaşınca önce sohbetin en eski mesajları, sonra eski araç çıktıları kısaltılır.
    MAX_CONTEXT_TOKENS = 8192
    # Cevaba ayrılan en az yer. Cevabın sabit bir uzunluk sınırı yoktur: istemden sonra kalan yerin
    # tamamını kullanabilir (kısa bir soruda ~5.000 token).
    ANSWER_RESERVE_TOKENS = 1024

    # --- Ajan ---
    MAX_AGENT_STEPS = 12        # bir mesajda en fazla kaç araç adımı atılabilir (ekran görevleri için geniş)
    TOOL_STEP_TEMPERATURE = 0.3  # araç sonuçlarından sonraki adımlarda daha kararlı davranış için
    # True: ekran aracı kullanıldıktan sonraki adımlarda model düşünme moduna geçer. Çok adımlı ekran
    # işlerinde daha isabetli düğme seçiyor ama bu donanımda adım başına 20-60 sn sürdü ve bazen düşünce
    # token sınırını aşıyor; daha hızlı bir GPU'da açılabilir.
    SCREEN_THINKING = False
    TOOL_RESULT_CHAR_LIMIT = 4000  # araç çıktısının modele verilen en fazla uzunluğu (~1.200 token)
    HISTORY_MESSAGES = 20       # modele verilen önceki sohbet mesajı sayısı
    # Terminal, Python, dosya yazma, klavye/fare araçları. False yapılırsa model bunları hiç görmez.
    DANGEROUS_TOOLS_ENABLED = True

    # --- Görme ---
    VISION_MODEL_ID = "Qwen/Qwen3-VL-2B-Instruct"
    # "auto": LLM yüklendikten sonra yeterli VRAM kalırsa GPU, yoksa CPU. "cuda" veya "cpu" da yazılabilir.
    VISION_DEVICE = "auto"
    VISION_MAX_SIDE = 1280      # ekran görüntüsü modele verilmeden önce en uzun kenarı bu boyuta küçültülür
    # Ekran kontrolü önce Windows UI Automation ile (hızlı ve kesin) yapılır; görme modeli yalnızca
    # görüntüyle ilgili sorularda ve adı olmayan simgelerde kullanılır, bu yüzden ilk gerektiğinde yüklenir.
    PRELOAD_VISION = False

    # --- Uygulama ---
    APP_TITLE = "Corvus"
    APP_HOST = "127.0.0.1"
    APP_PORT = 7860
    CONVERSATIONS_DIR = PROJE_DIZINI / "sohbetler"

    # --- Küçük pencere, görev çubuğu simgesi, "Hey Corvus" ---
    # Görev çubuğunun sağ altında (bildirim alanı) Corvus simgesi. Simgeye tıklayınca küçük pencere açılır;
    # simge varken pencereler kapatılınca Corvus arka planda çalışmaya devam eder (çıkış simgenin menüsünden).
    TRAY_ICON = True
    MINI_WIDTH, MINI_HEIGHT = 380, 560     # küçük pencere, ölçeklenmiş piksel
    # "Hey Corvus" denince küçük pencere açılır ve dinlemeye başlar. Tamamen bu bilgisayarda çalışan küçük bir
    # anahtar sözcük modeli (sherpa-onnx, ~15 MB, işlemcide) kullanılır; ses hiçbir yere gönderilmez.
    WAKE_WORD = True
    WAKE_PHRASES = ["HEY CORVUS", "HEY KORVUS", "HI CORVUS"]
    # Düşük eşik daha kolay uyanır ama yanlışlıkla da açılabilir; çok sık yanlış açılıyorsa yükseltin (0.1-0.5).
    WAKE_THRESHOLD = 0.25
    WAKE_MODEL_URL = ("https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/"
                      "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2")
    WAKE_MODEL_DIR = PROJE_DIZINI / "modeller" / "uyandirma"

    # --- Hafıza ---
    CHROMA_DB_DIR = PROJE_DIZINI / "memory_db"
    MEMORY_COLLECTION = "kullanici_hafizasi"
    LEGACY_MEMORY_COLLECTION = "user_memory"   # eski sürümün koleksiyonu; kayıtlar bir kez taşınır
    EMBEDDING_MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    # İsteme en fazla bu kadar hafıza kaydı eklenir (en alakalılar önce). Kayıt sayısı bunun
    # altındaysa hepsi eklenir; model hangisinin işe yaradığına kendisi karar verir.
    MEMORY_PROMPT_LIMIT = 30

    # --- Eğitim verisi ---
    # Sohbetler Colab eğitimi için egitim/kayitlar/ klasörüne kaydedilir (yalnızca bu bilgisayarda).
    CONVERSATION_LOGGING = True
    LOG_DIR = PROJE_DIZINI / "egitim" / "kayitlar"

    OUTPUT_DIR = PROJE_DIZINI / "ciktilar"   # ekran görüntüleri, kamera fotoğrafları, ses yanıtları

    HF_TOKEN = os.getenv("HF_TOKEN") or None  # Qwen modelleri için gerekmez


config = Config()
config.OUTPUT_DIR.mkdir(exist_ok=True)
