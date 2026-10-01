# Asistanı Colab'da eğitme

Bilgisayardaki RTX 5050 (8 GB) Qwen3-8B'yi **çalıştırmaya** yeter ama **eğitmeye** yetmez: eğitimde model,
LoRA katmanları, gradyanlar ve optimizer aynı anda belleğe sığmalı (~12-15 GB). Bu yüzden eğitim Google
Colab'ın ücretsiz T4 GPU'sunda (16 GB) yapılır, çıkan küçük adaptör (~170 MB) bilgisayara geri getirilir.

## Adımlar

1. **Veriyi hazırla** (proje klasöründe):
   ```
   python egitim/veri_olustur.py
   ```
   `egitim/egitim_verisi.jsonl` oluşur: 107 elle yazılmış tohum sohbet (hava, döviz, YouTube, müzik, hafıza,
   dosya, ekranda bak-planla-tıkla örnekleri dahil), iş bitince ekranın doğru sonucu gösterip göstermediğini
   denetleyen 14 örnek + asistanda 👍 verdiğiniz gerçek sohbetler.
   👍/👎 vermediğiniz sohbetleri de eklemek için `--degerlendirilmemis` ekleyin (önce `kayitlar/` içinde
   göz atın; kötü cevapları eğitime katmak modeli kötüleştirir).

2. **Colab'da eğit**: [colab.research.google.com](https://colab.research.google.com) → *Dosya → Not defteri yükle*
   → `egitim/qwen3_asistan_egitimi.ipynb`. *Çalışma zamanı → Çalışma zamanı türünü değiştir → T4 GPU*, sonra
   hücreleri sırayla çalıştırın. Defter `egitim_verisi.jsonl` dosyasını sizden ister.

3. **En uygun epoch sayısı**: Defter her epoch sonunda doğrulama kaybını ölçer, kayıp 2 epoch üst üste
   iyileşmezse durur ve en iyi epoch'u kaydeder. 8. hücre tabloyu, grafiği ve
   "✅ En uygun epoch sayısı: N" sonucunu gösterir. Bir epoch ~810 bin token (206 örnek × ~4.000 token);
   eğitim genelde 4-5 epoch çalışır: T4'te toplam ~3-4 saat, L4'te ~1-1,5 saat, A100'de ~30-40 dk (tahmin).
   Her epoch'un ara kaydı Drive'a yazılır; bağlantı koparsa defteri yeniden çalıştırınca kaldığı yerden sürer.

4. **Adaptörü kur**: İnen `qwen3-asistan-lora.zip` dosyasını projedeki `adapters/` klasörüne çıkarın
   (sonuç: `adapters/qwen3-asistan-lora/adapter_config.json`). Asistanı yeniden başlatın; üstte
   "eğitilmiş LoRA adaptörü yüklü" yazar. Adaptörü kaldırmak için klasörü silmek yeterli.

5. **Karşılaştır**: Adaptörü kurmadan önce ve sonra `python tests/arac_secimi.py` çalıştırın; asistanın 37
   farklı istekte (her biri 2 kez) doğru aracı seçip seçmediğini ölçer (temel model: %100). Eğitim bu oranı düşürdüyse
   adaptörü kaldırın (`adapters/qwen3-asistan-lora` klasörünü silin).

## Neden bu şekilde?

- **Veri kalitesi her şeyden önemli.** Tohum veri modele biçimi ve üslubu öğretir; asıl iyileşme sizin
  gerçek kullanımınızdan gelir. Asistanı bir süre kullanıp iyi cevaplara 👍, kötülere 👎 verin, sonra
  yeniden eğitin.
- **Eğitim ile kullanım birebir aynı.** Sistem istemi (`prompts.py`), araç tanımları (`tool_schemas.py`)
  ve sohbet şablonu hem veri üretiminde hem asistanda aynı dosyalardan gelir; model eğitimde ne gördüyse
  kullanımda da onu görür.
- **Kayıtlar yalnızca bu bilgisayarda** `egitim/kayitlar/` klasöründe tutulur (klasör OneDrive ile
  eşitlenir). Kaydı kapatmak için `config.py` içinde `CONVERSATION_LOGGING = False` yapın.
