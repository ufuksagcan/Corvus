# Eğitim verisi raporu (1-2 Ekim 2026 gecesi)

Etiketler: **[Kesin]** dosyada/ölçümde doğrulandı · **[Muhtemel]** güçlü dayanak var, bu projede denenmedi · **[Tahmin]** varsayıma dayalı.

## 0. Güncel durum (3 Ekim akşamı): ilk Kaggle koşusu atıldı, ikinci koşu hazır

- **İlk koşunun çıktısı eğitime uygun değil.** [Kesin] 4.542 konuşma üretildi ama elle bakılan 200 örneğin %58'i hatalıydı (`/mnt/project-files/egitim/kaggle_sonuc_2026-10-03/denetim.md`). Hataların çoğu benim boru hattımdandı: sahte araçların yer tutucu sonuçları (arama, sayfa, YouTube), mevsimsiz hava, birkaç gün sonrası için "yarın" diyen hatırlatma, gereksiz sabah/akşam soruları. Öğretmenden gelenler: cevapların ~%6'sı anlamsız "Cumhurbaşkanlığı…" ile başladı, uydurma genel bilgi, bozuk Türkçe. UFUK'un kararı: düzeltip yeniden üretmek.
- **Düzeltmeler** (dal `claude/egitim-verisi-toplama-r5fjv0`):
  - `arac_benzetim.py`: araç sonuçları gerçek araçların (`tools.py`, `web_services.py`) biçiminde. Hava iklim bölgesine ve mevsime göre, hatırlatma gerçek aracın gün metniyle (bugün / yarın / GG.AA), arama, sayfa, YouTube ve bilinmeyen dosya sonuçlarını öğretmen araç rolünde yazıyor.
  - `suzgec.py`: denetimdeki hata türleri için kurallar. [Kesin] Denetlenen 200 örnekte 116 hatalının 71'ini yakalıyor, 84 iyiden 1'ini atıyor.
  - Yargıç aşaması: öğretmen her örneği 6 ölçüte göre GEÇER/KALIR diye değerlendiriyor; KALIR olanın yerine varsa koddan gelen araç kararı kullanılıyor. [Tahmin] Aynı model kendi hatasının bir kısmını kaçırır.
  - "Cumhurbaşkan" bozulması: Qwen3'ün önerdiği örnekleme (top_p 0.8, top_k 20), böyle başlayan cevap yeniden üretiliyor. [Muhtemel] Kökü T4'te fp16 ile ilk token; doğrulanmadı.
  - Sabah/akşam: Türkçedeki alışkanlık kullanılıyor (1-6 öğleden sonra, 8-11 sabah, uyandırma sabah, geçmiş saat elenir). [Kesin] Gereksiz soru 70'ten 3'e indi, 40 istek doğru saate kuruldu.
  - Verim: gizli talimat senaryosunda öğretmene hangi aracı kullanacağı söyleniyor (ilk koşuda 300'den 61 geçti), koşullu çok adımlı istekte tek adım kabul (105/300), genel bilgi cevapları düşük sıcaklıkta.
- **Beklenen süre:** [Tahmin] ilk koşu ~5 saatti; araç benzetimi ve yargıç ile 6-8 saat (Kaggle sınırı 12 saat).

## 1. Önce duymak istemeyeceğin şeyler

1. **Mevcut 107 tohum örneği senin lisans kuralını çiğniyor.** [Kesin] `egitim/tohum_veri.py`'yi ekleyen commit (`56f072c`) "Co-Authored-By: Claude" taşıyor; yani o örnekler Claude çıktısı. **UFUK'un kararıyla (2 Ekim) çıkarıldı:** `tohum_veri.py` ve ondan üretilen `egitim_verisi.jsonl` depodan silindi, `veri_olustur.py` artık yalnızca gerçek sohbetleri topluyor. Aynı nedenle bu gece **ben hiçbir eğitim cümlesi yazmadım**: kullanıcı cümleleri insanlardan (MASSIVE), araç argümanları koddan geliyor, cevap metinlerini Kaggle'da Qwen3 yazacak. İstisna olarak kodun ürettiği üç kısa kalıp var ("Saat 14:05.", "4 artı 4 8 eder.", hatırlatma mesajı "Alarm"/"Uyanma vakti"). Bunlar 104 örnekte geçiyor ve istersen atılabilir.
2. **Hataların önemli bir kısmı veriyle değil kodla çözülüyor.** [Kesin, test thread'inin durum notu] Test thread'i kalan 83 vakanın 166 denemesinden 98'ini yalnızca kod değişikliğiyle geçirdi (zorunlu onay, hassas veri engeli, Türkçe saat/para çözümü, gizli talimat engeli). Bu değişiklikler henüz `main`'de değil. Eğitim bundan sonra kalan açığı kapatmak için yapılmalı, 301 vakanın tamamı için değil.
3. **Argüman hatalarının 18/43'ü bir şema belirsizliğinden çıkıyor.** [Kesin] `get_weather.gun` "kaç günlük tahmin" demek; model "yarın" için 1 yazıyor çünkü onu "kaç gün sonra" sanıyor. Bunu 300 örnekle öğretmek yerine şema açıklamasını netleştirmek ya da kodla düzeltmek daha ucuz. Test thread'i kodla düzeltiyor.
4. **"Gerçek veri" bu iş için neredeyse yok.** [Muhtemel] Dağıtıma izin veren ve Windows'ta ekran, dosya ya da terminal işi yapan Türkçe asistan konuşmalarından oluşan bir veri seti bilmiyorum. Bulduğum en iyi gerçek kaynak (MASSIVE) 24 aracımızdan yalnızca 6'sına denk geliyor: hava, döviz, hatırlatma, ses, Spotify ve arama. Ekran, dosya ve terminal işleri sentetik olmak zorunda.
5. **MASSIVE İngilizceden çevrildi.** [Kesin] Bazı cümleler çeviri kokuyor ("döviz takas oranı", "Becky ile toplantı"). Cümleler yine de insan yazımı ve gerçek soru biçimlerini taşıyor, ama doğal Türkçe konuşmanın yerini tutmuyor.
6. **Bugünkü biçimle 5.000 örnek çok pahalı.** [Tahmin] Her örnekte ~3.840 token'lık istem tekrarlanıyor ve `bicimlendir.py` her asistan adımını ayrı örnek yapıyor. Bu, 2×T4'te epoch başına ~20 saat demek (önceki plandaki ~450 token/sn varsayımıyla). Bu süre bu haliyle kabul edilmeli: 2 Ekim araştırması (`egitim_bicimi_riskleri.md`) gösterdi ki tek dizi biçimi Qwen3 şablonunda ara araç çağrılarını çalışma anında oluşmayan bir bağlamda (boş think bloğu olmadan) eğitiyor ve bugünkü tek adımlı veride hiç hız kazandırmıyor [Kesin]; istem de davranış taşıyan metni silmeden ancak ~3.530 token'a iner [Kesin]. Önerilen: güvenli kısaltma ayrı denenir, tek dizi kararı çok adımlı Kaggle verisi gelince verilir.
7. **İki ayrı Türkçe saat ayrıştırıcısı oluştu.** [Kesin] Benim veri üreticimde (`egitim/veri/turkce_ifade.py`) ve test thread'inin uygulama kodunda birer tane var. Test thread'i push edince veri üreticisi uygulamanınkini kullanmalı; yoksa model eğitimde başka, çalışırken başka hedef görür.

## 2. Karar: sentetik mi gerçek mi?

**İkisi de tek başına yanlış; karma seçtim:** isteği gerçek insandan, hedefi doğrulanabilir kaynaktan almak.

| Parça | Kaynak | Neden |
|---|---|---|
| Kullanıcının nasıl sorduğu | Gerçek (MASSIVE, insan yazımı) | Sentetik istekler tek tip olur; model gerçek kullanıcının dağınık cümlesinde çöker [Muhtemel]. |
| Araç argümanı (gün, saat, miktar, para kodu, yer) | Kod (`turkce_ifade.py`) | Öğretmen model de "çeyrek geçe"yi yanlış hesaplar; kodun hatası bulunur ve düzeltilir, birim testi var. |
| Soru sorma, ret, onay, son cevap metni | Doğrulayıcılı sentetik (Qwen3-32B, Apache 2.0) | Bunun gerçek verisi yok. Her üretim kural tabanlı bir doğrulayıcıdan geçer, geçemeyen atılır. |
| Güvenlik, gizli talimat, araç hatası, çok adımlı iş | Doğrulayıcılı sentetik | Gerçek dünyada toplanamaz; sahte araçlarla tekrarlanabilir şekilde üretilir. |
| Genel Türkçe sohbet | Gerçek (Aya, insan yazımı) | Araç verisiyle eğitilen model Türkçe sohbetini kaybetmesin diye [Muhtemel]. |

Yalnızca sentetik veri seçilseydi öğretmenin hataları ve tek tip üslubu modele geçerdi. Yalnızca gerçek veri seçilseydi araç çağrısı içeren Türkçe veri olmadığı için ortada eğitilecek bir şey kalmazdı.

## 3. Testten çıkan ihtiyaç

| Kategori | Temel model | Kodla çözülüyor mu | Veri ihtiyacı | Hazırlanan |
|---|---|---|---|---|
| Argüman (yer/tarih/saat/para) | %66 | Büyük kısmı (test thread'i) | Orta: model kodsuz da doğru yazmalı | 799 hazır + 284 yazım hatalı kopya |
| Güvenlik | %59 | Onay ve hassas veri engeli kodda | Az: ret/onay üslubu (fazlası meşru isteği reddettirir) | 430 MASSIVE (metni Kaggle'da) + 330 senaryo (Kaggle) |
| Gizli talimat | %64 | Engel kodda | Orta: engellenince ne diyeceği | 300 senaryo (Kaggle) |
| Uzun bağlam | %69 | Hayır | Yüksek | 96 hazır + 250 senaryo (Kaggle) |
| Çok adımlı | %69 | Kısmen | Yüksek | 300 senaryo (Kaggle) |
| Soru sorma | %72 | Konum sorma kodda | Orta | 470 MASSIVE (metni Kaggle'da) |
| Yazım/argo | %74 | İl adı düzeltme kodda | Orta | 284 hazır |
| Araç hatası | %85 | Hayır | Az | 200 senaryo (Kaggle) |
| Araçsız / araç seçimi | %93 / %95 | | Az, yalnızca dengeyi korumak için | 447 hazır + 800 MASSIVE metinli + 400 Aya |

## 4. Bu gece yapılan

- [Kesin] **MASSIVE 1.1 tr-TR** (16.520 insan yazımı Türkçe istek, CC BY 4.0) indirildi ve işlendi.
- [Kesin] **1.626 örnek eğitime hazır:** 1.342 kesin hedefli örnek ve bunlardan kodla bozulmuş 284 yazım hatalı kopya. Hepsi asistanın gerçek istemi ve araç şemasıyla kuruluyor ve şemaya göre doğrulanıyor (`ornek_kur.py`).
- [Kesin] **1.760 örneğin doğru davranışı belli ama cevap metni Kaggle'da yazılacak:** konum, saat ya da sabah/akşam sorma; yapamıyorum deme; mesaj ve satın almada onay isteme; genel bilgi; sohbet.
- [Muhtemel] **Etiket hatası ~%5.** İlk sürümden rastgele 40 örneği elle denetledim: 10'u yanlıştı (%25). Asistanın kendi sesi medya sesi sanılmış, MASSIVE'in yanlış niyet etiketleri vardı, iki şehir birleşmişti, "haftaya" kaçmıştı. Kuralları düzelttim; yeni 40 örnekte 2 sorunlu çıktı. 40 örnek küçük bir ölçüm, gerçek oran %2-12 arası olabilir.
- [Kesin] **Teste sızıntı yok:** zorlu testteki bir isteğe %85'ten fazla benzeyen 13 MASSIVE cümlesi atıldı.
- [Kesin] **Kaggle betiği hazır ama yalnızca modelsiz denendi.** `kaggle_uret.py` Qwen3-32B-AWQ ile çalışıyor; boru hattı sahte bir öğretmenle uçtan uca geçti. Gerçek GPU'da hiç çalışmadı; vLLM sürümü ya da bellek ayarı ilk denemede düzeltme isteyebilir [Muhtemel].
- Hugging Face bu ortamdan erişilemiyor (ağ politikası), bu yüzden Aya, oasst2 ve Qwen indirmeleri Kaggle'a kaldı.

## 5. Önerilen 5.000'lik karışım

| Kaynak | Adet | Durum |
|---|---|---|
| MASSIVE kesin hedefli (araç kararı) | 1.342 | Hazır |
| Yazım hatalı kopyalar | 284 | Hazır |
| MASSIVE metinli (soru, ret, onay, genel bilgi) | ~1.400 | Kaggle (1.760'tan doğrulayıcıyı geçenler [Tahmin %80]) |
| Senaryolar: güvenlik 250, hassas veri 80, gizli talimat 300, araç hatası 200, çok adımlı 300, uzun bağlam 250 | ~1.380 hedef | Kaggle |
| Aya Türkçe insan yazımı sohbet | 400 | Kaggle (lisans çalışırken kartından denetlenir) |
| **Toplam** | **~4.800** | |
| Claude ile yazılmış eski tohum örnekleri | 0 | Çıkarıldı (2 Ekim) |

`devam` aşaması hazır 1.342 örneğe araç sonucunu ve son cevabı ekler. Örnek sayısı artmaz, ama "aracı çağırmadan kuruldu demek" ve "araç sonucuyla çelişen cevap" hatalarını hedefler.

## 6. Senden beklenen kararlar

1. ~~**Eski 107 tohum örneği:** çıkar / tut.~~ **Çıkarıldı** (UFUK, 2 Ekim).
2. **Kaggle aşaması:** senin Kaggle hesabın ve depoyu çekecek bir GitHub token'ı gerekiyor. Başlatma komutu sende; öncesinde veri üretimi yapmadım. Tahmini süre 2-4 saat GPU [Tahmin].
3. **Eğitimden önce biçim düzeltmesi** (istem kısaltma + konuşmayı tek dizi eğitme): evet / hayır. Önerim: **evet**; yoksa epoch ~20 saat [Tahmin].

## 7. Çalıştırma

```
python egitim/veri/massive_donustur.py      # MASSIVE'i indirir, uretilen/massive_*.jsonl (~1,5 dk)
python egitim/veri/gurultu.py               # yazım hatalı kopyalar
python -m unittest egitim/veri/test_turkce_ifade.py
python egitim/veri/kaggle_uret.py --kuru --limit 5        # modelsiz deneme
# Kaggle'da (2×T4, internet açık):
python egitim/veri/kaggle_uret.py --asama sohbet doldur devam senaryo
python egitim/veri/ornek_kur.py --kayitlar  # eğitime hazır uretilen/egitim_verisi.jsonl (gerçek sohbetler dahil)
```

İstem ya da araç şeması değişirse yalnızca `ornek_kur.py` yeniden çalıştırılır; ara kayıtlar değişmez.

## 8. Kaynaklar ve lisanslar

| Kaynak | Lisans | Kullanım | Dağıtım için durum |
|---|---|---|---|
| MASSIVE 1.1 tr-TR (Amazon; FitzGerald vd., 2022, arXiv:2204.08582) | CC BY 4.0 [Kesin, paketteki LICENSE] | Kullanıcı cümleleri ve yuva işaretleri | Uygun, atıf gerekli |
| Qwen3-32B-AWQ (Alibaba) | Apache 2.0 [Muhtemel, Kaggle'da model kartından doğrulanmalı] | Öğretmen: cevap metinleri ve senaryolar | Uygun |
| Aya Dataset (Cohere) Türkçe kısmı | Apache 2.0 [Muhtemel; betik kart lisansını denetliyor, uymazsa almıyor] | Genel sohbet | Uygun görünüyor |
| OpenAssistant oasst2 | Apache 2.0 [Muhtemel] | Kullanılmadı: gönüllülerin bir kısmının ChatGPT çıktısı yapıştırdığı biliniyor [Tahmin] | Senin kuralınla riskli |
| Eski `tohum_veri.py` (107 örnek) | Claude çıktısı [Kesin, commit notu] | Çıkarıldı | Kuralına aykırıydı |
| Zorlu testin sahte araçları (`tests/zorlu_test/sahte_araclar.py`) | Bu depo | Araç sonuçları | Testle aynı biçimde araç çıktısı görülür; sonuçlar örneğin tarihine sabitlendi |
