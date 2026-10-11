# Asistanı Colab'da eğitme

Bilgisayardaki RTX 5050 (8 GB) Qwen3-8B'yi **çalıştırmaya** yeter ama **eğitmeye** yetmez: eğitimde model,
LoRA katmanları, gradyanlar ve optimizer aynı anda belleğe sığmalı (~12-15 GB). Bu yüzden eğitim Google
Colab'ın ücretsiz T4 GPU'sunda (16 GB) yapılır, çıkan küçük adaptör (~170 MB) bilgisayara geri getirilir.

## Adımlar

1. **Veriyi hazırla** (proje klasöründe):
   ```
   python egitim/veri/massive_donustur.py     # gerçek Türkçe isteklerden araç örnekleri (bkz. egitim/veri/RAPOR.md)
   python egitim/veri/gurultu.py
   python egitim/veri_olustur.py              # isteğe bağlı: asistanda 👍 verdiğiniz gerçek sohbetler
   python egitim/veri/ornek_kur.py --kayitlar
   ```
   `egitim/veri/uretilen/egitim_verisi.jsonl` oluşur. Cevap metni gereken örnekler ve güvenlik/çok adımlı
   senaryolar Kaggle'da Qwen3 ile üretilir (`egitim/veri/kaggle_uret.py`). Eski elle yazılmış tohum örnekleri
   Claude ile yazıldığı için kaldırıldı: model dağıtılacak ve eğitim verisinde Claude/ChatGPT/Gemini çıktısı olmamalı.
   👍/👎 vermediğiniz sohbetleri de eklemek için `veri_olustur.py --degerlendirilmemis` (önce `kayitlar/` içinde
   göz atın; kötü cevapları eğitime katmak modeli kötüleştirir).

2. **Kaggle'da eğit** (Claude bulut ortamından, tarayıcısız): `python egitim/kaggle_egitim.py baslat --veri ...`. Aynı eğitim kodu; veri defterin içine gömülür, en fazla 2 epoch, 10,5 saatte ara kaydı yazıp durur ve `--onceki-defter` ile kaldığı yerden sürer. Ayrıntı dosyanın başında. Ya da:

2. **Colab'da eğit**: [colab.research.google.com](https://colab.research.google.com) → *Dosya → Not defteri yükle*
   → `egitim/qwen3_asistan_egitimi.ipynb`. *Çalışma zamanı → Çalışma zamanı türünü değiştir → T4 GPU*, sonra
   hücreleri sırayla çalıştırın. Defter `egitim_verisi.jsonl` dosyasını sizden ister.

3. **En uygun epoch sayısı**: Defter her epoch sonunda doğrulama kaybını ölçer, kayıp 2 epoch üst üste
   iyileşmezse durur ve en iyi epoch'u kaydeder. 8. hücre tabloyu, grafiği ve
   "✅ En uygun epoch sayısı: N" sonucunu gösterir. Süre veri büyüklüğüne ve biçimine bağlıdır; yeni
   ~5.000 örneklik karışımın hesabı `egitim/veri/RAPOR.md` içinde.
   Her epoch'un ara kaydı Drive'a yazılır; bağlantı koparsa defteri yeniden çalıştırınca kaldığı yerden sürer.

4. **Adaptörü kur**: İnen `qwen3-asistan-lora.zip` dosyasını projedeki `adapters/` klasörüne çıkarın
   (sonuç: `adapters/qwen3-asistan-lora/adapter_config.json`). Asistanı yeniden başlatın; üstte
   "eğitilmiş LoRA adaptörü yüklü" yazar. Adaptörü kaldırmak için klasörü silmek yeterli.

5. **Karşılaştır**: Adaptörü kurmadan önce ve sonra `python tests/arac_secimi.py` çalıştırın; asistanın 37
   farklı istekte (her biri 2 kez) doğru aracı seçip seçmediğini ölçer (temel model: %100). Eğitim bu oranı düşürdüyse
   adaptörü kaldırın (`adapters/qwen3-asistan-lora` klasörünü silin).

## Neden bu şekilde?

- **Veri kalitesi her şeyden önemli.** Hazır veri modele biçimi ve araç kullanımını öğretir; asıl iyileşme sizin
  gerçek kullanımınızdan gelir. Asistanı bir süre kullanıp iyi cevaplara 👍, kötülere 👎 verin, sonra
  yeniden eğitin.
- **Eğitim ile kullanım birebir aynı.** Sistem istemi (`prompts.py`), araç tanımları (`tool_schemas.py`)
  ve sohbet şablonu hem veri üretiminde hem asistanda aynı dosyalardan gelir; model eğitimde ne gördüyse
  kullanımda da onu görür.
- **Kayıtlar yalnızca bu bilgisayarda** `egitim/kayitlar/` klasöründe tutulur (klasör OneDrive ile
  eşitlenir). Kaydı kapatmak için `config.py` içinde `CONVERSATION_LOGGING = False` yapın.
