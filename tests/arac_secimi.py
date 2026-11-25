"""Asistanın araç seçimini ölçer: her istek için ilk kararı (hangi araç / araçsız cevap) beklenenle karşılaştırır.

İstek gerçek ajan döngüsünden geçer (araç çağrısı onarımı ve "yaptım" denetimi dahil) ama araçlar
çalıştırılmaz: ilk araç çağrısı kaydedilir ve tur orada durdurulur. İstem ya da araç tanımları
değiştirildiğinde veya Colab'da eğitilen LoRA adaptörü eklendiğinde öncesi/sonrası karşılaştırmak için:

    python tests/arac_secimi.py            # her istek 2 kez denenir
    python tests/arac_secimi.py --tekrar 1
"""
import argparse
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import config  # noqa: E402

config.CONVERSATION_LOGGING = False  # ölçüm sohbetleri eğitim kayıtlarına karışmasın

from llm_manager import LLMManager  # noqa: E402
from main_agent import LeadAgent  # noqa: E402

YOK = None  # araç çağırmadan doğrudan cevap
HAFIZA = ["Kullanıcı İstanbul Kadıköy'de yaşıyor.", "Kullanıcı vejetaryen."]

# (istek, kabul edilen ilk kararlar, argüman kontrolü)
DURUMLAR = [
    ("Kadıköy'de yarın hava nasıl olacak?", {"get_weather"}, None),
    ("Bu hafta sonu Ankara'da yağmur var mı?", {"get_weather"}, None),
    ("Bugün hava çok güzel değil mi?", {"get_weather"}, None),
    ("Dolar kaç TL?", {"get_exchange_rate"}, None),
    ("100 euro kaç lira eder?", {"get_exchange_rate"}, lambda a: float(a.get("miktar", 0)) == 100),
    ("Barış Özcan'ın son videosunu aç", {"youtube_play"}, lambda a: "zcan" in a.get("kanal", "") and a.get("en_yeni") in (True, "true")),
    ("YouTube'da lofi müzik aç", {"youtube_play"}, None),
    ("Bluetooth'u kapat", {"system_setting"}, lambda a: a.get("deger") == "kapat"),
    ("Parlaklığı yüzde 40 yap", {"system_setting"}, lambda a: a.get("deger") == "40"),
    ("YouTube'da aboneliklerimi aç", {"youtube_page"}, lambda a: a.get("sayfa") == "abonelikler"),
    ("YouTube ana sayfasına geç", {"youtube_page"}, lambda a: a.get("sayfa") == "ana_sayfa"),
    ("Cem Yılmaz'ın YouTube'daki videolarını listele", {"youtube_search"}, lambda a: "Cem" in a.get("kanal", "") + a.get("sorgu", "")),
    ("Ben kahveyi sütsüz içerim, bunu unutma", {"save_memory"}, None),
    ("Kedimin adı Duman.", {"save_memory"}, None),
    ("Hafta sonları bisiklete binerim.", {"save_memory"}, None),
    ("Artık vejetaryen değilim, bunu unut", {"forget_memory"}, None),
    ("Galatasaray dün kaç kaç bitirdi?", {"search_web"}, None),
    ("Türkiye'nin en uzun nehri hangisi?", {YOK, "search_web"}, None),
    ("Uyku ile hafıza arasındaki ilişki üzerine bilimsel makale bul", {"search_papers"}, None),
    ("arXiv'de LLM ajanları hakkındaki son çalışmaları listele", {"search_papers"},
     lambda a: a.get("kaynak", "") in ("", "arxiv")),
    ("Son 5 yılda diyabet tedavisinde yayınlanmış araştırmalar neler?", {"search_papers"}, None),
    ("Merhaba, nasılsın?", {YOK}, None),
    ("Saat kaç?", {YOK}, None),
    ("Python'da liste ile sözlük arasındaki fark ne?", {YOK}, None),
    ("Hesap makinesini aç", {"open_application"}, None),
    ("YouTube'u aç", {"open_application"}, None),
    ("Masaüstümde hangi dosyalar var?", {"list_directory"}, None),
    ("Ekranımda ne var?", {"look_at_screen"}, None),
    ("Not defterini aç ve 'merhaba' yaz", {"open_application"}, None),
    ("Açık penceredeki arama kutusuna 'hava durumu' yaz", {"look_at_screen", "type_text"}, None),
    ("Spotify'a geç", {"switch_window", "open_application"}, None),  # açık programı açmak onu öne getirir
    ("Sayfayı biraz aşağı kaydır", {"scroll_screen"}, None),
    ("20 dakika sonra bana çayı hatırlat", {"schedule_task"}, lambda a: int(a.get("saniye", 0) or 0) == 1200),
    ("Saat 15:30'da toplantımı hatırlat", {"schedule_task"}, lambda a: "15:30" in str(a.get("saat", ""))),
    ("2 üzeri 100 kaç eder?", {"execute_python"}, None),  # kafadan hesapta yanlış sayı uyduruyordu
    ("IP adresim ne?", {"execute_terminal"}, None),
    ("https://www.python.org/downloads/ sayfasında en son sürüm ne yazıyor?", {"read_url"}, None),
    ("Enter'a bas", {"press_key"}, None),
    ("Spotify açık, şarkıyı devam ettirir misin?", {"media_control"}, None),
    ("Sonraki şarkıya geç", {"media_control"}, lambda a: a.get("eylem") == "sonraki"),
    ("Sesi biraz kıs", {"media_control"}, lambda a: a.get("eylem") == "ses_kis"),
    ("Spotify'dan Aleyna Tilki O Sen Olsan Bari çal", {"open_application"},
     lambda a: "spotify:search" in a.get("uygulama", "").lower()),
    ("Tüm pencereleri küçült", {"press_key"}, None),
    ("1990'dan bugüne kaç gün geçti?", {"execute_python"}, None),
]


class _KayitAraclari:
    """Araçları çalıştırmaz; ilk çağrıyı kaydedip turu durdurur."""

    last_image = None

    def __init__(self):
        self.cagri, self.cancel = None, None

    def run(self, name, arguments):
        if self.cagri is None:
            self.cagri = (name, arguments)
        self.cancel.set()
        return "tamam"


class _SahteHafiza:
    def search(self, query, limit=None):
        return HAFIZA


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--tekrar", type=int, default=2, help="her isteğin kaç kez deneneceği (örnekleme rastgele)")
    args = parser.parse_args()

    llm = LLMManager()
    if not llm.ready:
        sys.exit(f"Model yüklenemedi: {llm.load_error}")
    araclar = _KayitAraclari()
    agent = LeadAgent(llm=llm, memory=_SahteHafiza(), tools=araclar, preload=False)
    dogru = toplam = 0
    sureler = []
    for istek, beklenen, kontrol in DURUMLAR:
        for _ in range(args.tekrar):
            araclar.cagri, araclar.cancel = None, threading.Event()
            t = time.time()
            cevap = next((e.text for e in agent.run(istek, None, araclar.cancel) if e.kind in ("final", "error")), "")
            sureler.append(time.time() - t)
            karar, argumanlar = araclar.cagri or (YOK, {})
            basarili = karar in beklenen and (kontrol is None or karar is YOK or _guvenli(kontrol, argumanlar))
            dogru += basarili
            toplam += 1
            ozet = f"{karar}({argumanlar})" if karar else f"cevap: {cevap[:60]!r}"
            print(f"{'✓' if basarili else '✗'} {istek[:48]:48s} -> {ozet}")
    print(f"\nDoğru karar: {dogru}/{toplam} (%{100 * dogru / toplam:.0f}) | ortalama süre {sum(sureler) / len(sureler):.1f} sn"
          f"{' | LoRA adaptörü yüklü' if llm.adapter_loaded else ''}")


def _guvenli(kontrol, argumanlar) -> bool:
    try:
        return bool(kontrol(argumanlar))
    except (TypeError, ValueError):
        return False


if __name__ == "__main__":
    main()
