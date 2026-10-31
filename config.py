import os
from pathlib import Path

from dotenv import load_dotenv

# Tüm yollar proje klasörüne göre: asistan hangi klasörden başlatılırsa başlatılsın
# aynı hafızayı ve aynı dosyaları kullanır.
PROJE_DIZINI = Path(__file__).resolve().parent
load_dotenv(PROJE_DIZINI / ".env")


class Config:
    # --- Dil modeli (LLM) ---
    # Model llama.cpp (llama-server) ile çalışır: NVIDIA'da CUDA, AMD/Intel'de Vulkan, GPU yoksa işlemci.
    # "auto": donanim.py boş GPU belleğine göre aşağıdaki listeden sığan en büyük modeli seçer.
    # Belirli bir model istenirse anahtarı yazılır: "8b", "4b" ya da "1.7b".
    LLM_MODEL = os.getenv("ASISTAN_MODEL", "auto")
    # Büyükten küçüğe. boyut_gb: dosya; kv_mb_1k: 1.000 token bağlamın bellek maliyeti (f16 KV önbelleği).
    LLM_MODELLER = {
        "8b": {"ad": "Qwen3-8B Q4_K_M", "repo": "Qwen/Qwen3-8B-GGUF", "dosya": "Qwen3-8B-Q4_K_M.gguf",
               "boyut_gb": 4.7, "kv_mb_1k": 144, "katman": 36},
        "4b": {"ad": "Qwen3-4B Q4_K_M", "repo": "Qwen/Qwen3-4B-GGUF", "dosya": "Qwen3-4B-Q4_K_M.gguf",
               "boyut_gb": 2.4, "kv_mb_1k": 144, "katman": 36},
        # Otomatik seçilmez: Kaggle ölçümünde araç seçimi %65'te kaldı (4B: %92). Yalnızca elle seçilirse.
        "1.7b": {"ad": "Qwen3-1.7B Q8_0", "repo": "Qwen/Qwen3-1.7B-GGUF", "dosya": "Qwen3-1.7B-Q8_0.gguf",
                 "boyut_gb": 1.7, "kv_mb_1k": 112, "katman": 28, "otomatik": False},
    }
    # GPU'suz bilgisayarda kullanılan model. Kaggle'ın 4 çekirdekli işlemcisinde 8B 3,3 token/sn, 4B 6,2 token/sn
    # üretti (llama-bench); 4B araç seçiminde 37 isteğin 34'ünü doğru yaptı.
    CPU_MODEL = "4b"
    # "auto", "cuda", "vulkan" ya da "cpu".
    LLM_ARKA_UC = "auto"
    # GPU'da model ve bağlam dışında ayrılan pay (llama.cpp ara bellekleri, Windows masaüstü, görme modeli değil).
    GPU_BELLEK_PAYI_GB = 0.8
    # Sığan en uzun bağlam seçilir. Sabit bir değer istenirse MAX_CONTEXT_TOKENS'a yazılır (ör. 8192).
    BAGLAM_ADAYLARI = [16384, 12288, 8192, 6144, 4096]
    MAX_CONTEXT_TOKENS = None
    LLM_MODEL_DIR = PROJE_DIZINI / "modeller"
    # Sohbet şablonu ve token sayımı resmi depodan alınır (Qwen3 boyutlarının hepsinde aynı); eğitim de
    # aynı şablonu kullanır.
    LLM_TOKENIZER_ID = "Qwen/Qwen3-8B"
    # llama.cpp programı buraya indirilir. LLAMA_CPP_SURUM boşsa son derlenmiş sürüm alınır.
    LLAMA_CPP_DIR = PROJE_DIZINI / "llama.cpp"
    LLAMA_CPP_SURUM = ""
    LLAMA_PORT = 7861
    # Kaggle'da eğitilen LoRA adaptörünün GGUF'a çevrilmiş hali. Dosya yoksa temel model kullanılır.
    # Adaptör yalnızca eğitildiği modelde (8b) yüklenir.
    LORA_ADAPTER_GGUF = PROJE_DIZINI / "adapters" / "qwen3-asistan-lora.gguf"
    LORA_ADAPTER_MODEL = "8b"
    # True: model cevaplamadan önce "düşünür" (daha isabetli ama birkaç kat yavaş).
    THINKING = False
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
    APP_TITLE = "Kişisel Asistan"
    APP_HOST = "127.0.0.1"
    APP_PORT = 7860
    CONVERSATIONS_DIR = PROJE_DIZINI / "sohbetler"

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
