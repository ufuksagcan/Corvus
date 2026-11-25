import os
from pathlib import Path

from dotenv import load_dotenv

# Tüm yollar proje klasörüne göre: asistan hangi klasörden başlatılırsa başlatılsın
# aynı hafızayı ve aynı dosyaları kullanır.
PROJE_DIZINI = Path(__file__).resolve().parent
load_dotenv(PROJE_DIZINI / ".env")


class Config:
    # --- Dil modeli (LLM) ---
    # Model boyutu .env dosyasında ASISTAN_MODEL ile seçilir (4b, 8b, 0.6b); varsayılan 4b.
    # Hepsi önceden 4-bit'e (NF4) sıkıştırılmış Qwen3; her birinin kendi LoRA adaptörü adapters/ altındadır.
    # Kaggle ölçümü (zorlu test, 316 vaka): 4B + adaptör %89,6 ve 8B temel %91,3 (eski kod, 312 vaka).
    # 4B + adaptör 8B'ye yakın isabetle daha hızlı ve daha az VRAM ister (~3 GB indirme, ~3,5 GB VRAM).
    MODELLER = {
        "4b": ("unsloth/Qwen3-4B-bnb-4bit", "Qwen/Qwen3-4B", "qwen3-4b-asistan-lora"),
        "8b": ("unsloth/Qwen3-8B-bnb-4bit", "Qwen/Qwen3-8B", "qwen3-asistan-lora"),
        "0.6b": ("unsloth/Qwen3-0.6B-bnb-4bit", "Qwen/Qwen3-0.6B", "qwen3-0.6b-asistan-lora"),  # mobil denemesi
    }
    ASISTAN_MODEL = os.getenv("ASISTAN_MODEL", "4b").strip().lower()
    if ASISTAN_MODEL not in MODELLER:
        ASISTAN_MODEL = "4b"
    LLM_MODEL_ID, LLM_TOKENIZER_ID, _ADAPTOR = MODELLER[ASISTAN_MODEL]
    # Sohbet şablonu resmi depodan alınır (LLM_TOKENIZER_ID); eğitim de aynı şablonu kullanır.
    # Kaggle'da eğitilen LoRA adaptörü bu klasöre konur. Klasör yoksa temel model kullanılır.
    LORA_ADAPTER_DIR = PROJE_DIZINI / "adapters" / _ADAPTOR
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
    DERIN_ARASTIRMA = True  # "detaylı araştırma yap" isteklerinde çok adımlı araştırma (derin_arastirma.py)
    HISTORY_MESSAGES = 20       # modele verilen önceki sohbet mesajı sayısı
    # search_papers ve youtube_page modelin araç listesinde görünsün mü (tool_schemas.KOD_ARACLARI). False iken
    # yalnızca kod yönlendirir. Bu araçları içeren veriyle eğitilmiş bir LoRA adaptörü gelince True yapın.
    KOD_ARACLARINI_GOSTER = False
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
