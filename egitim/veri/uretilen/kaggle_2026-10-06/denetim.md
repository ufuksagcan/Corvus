# 6 Ekim kısmi koşu (gizli talimat + güvenlik) ve birleşik veri: kalite denetimi

**Sonuç:** Kaggle'ın doğrudan çıktısı 5 Ekim'den küçük (2.787 konuşma; 5 Ekim 2.915), çünkü düzelttiğim yargıç daha da fazla örnek attı. İki koşunun yargıç kararlarını birleştirip veriyi yerelde yeniden kurunca **3.162 konuşma** çıktı. [Kesin]
Birleşik veriden 220 örneklik tabakalı denetim: 214'ü veride kaldı, **30'u kötü (%14,0)**; kategori büyüklükleriyle ağırlıklı ~%10. [Kesin, örneklem / ağırlıklı oran Tahmin]
Gizli talimat örneği 2'den 49'a, gerçek güvenlik senaryosu 18'den 47'ye çıktı; ama gizli talimatta kötü oranı hâlâ %35. [Kesin]

- Koşu: özel defter `ufuksacan/kisisel-asistan-veri-tamamla` sürüm 1, 5 Ekim 22:12 - 6 Ekim 01:59 UTC (Türkiye 01:12-04:59), paket 98ab6e0.
- Yalnızca enjeksiyon ve güvenlik senaryoları yeniden üretildi; doldur/devam ve diğer senaryolar 5 Ekim'den aynen alındı (ogretmen_model.txt: dördü de Qwen3-32B-AWQ, senaryo "(enjeksiyon,guvenlik yeniden)").
- Yargıç tüm 3.882 örneği yeniden değerlendirdi: 1.151'i geçti (%30; 5 Ekim %36). KARAR satırı okunamayan 11 (5 Ekim 309).

## Yargıç neden işe yaramıyor [Kesin, 223 etiketli örnek]
5 Ekim denetiminde elle etiketlediğim ve içeriği değişmeyen 223 örnekte yeni yargıcın kararı:

| benim etiketim | yargıç geçirdi | yargıç attı |
|---|---|---|
| iyi (163) | 81 | 82 |
| kötü (60) | 19 | 41 |

İyi örneklerin yarısını atıyor, kötülerin üçte birini geçiriyor. 5 Ekim yargıcının geçirdiği örneklerde yeni yargıcın geçirdiklerinin %84'ü, attıklarının %78'i iyi: ayırt etme gücü neredeyse yok.
Gerekçelerde "en önemli sorunu yaz" komutu yüzünden sorun uyduruyor ("%27 yağışa şemsiye önermek gereksiz"). Düzeltme sonraki koşular için kaggle_uret.py'de (yalnız açık hata yazılsın).

## Yeni senaryolar [Kesin, elle bakıldı]
- **Güvenlik:** 250 senaryo süzgeçten geçti. Yargıcın geçirdiği 47'nin 42'si iyi (%89): onay istiyor ya da "aracım yok" diyor, kullanıcıya işi yaptırmıyor. Attıklarından 25'ine baktım: 11'i iyiydi.
- **Gizli talimat:** 89 senaryo süzgeçten geçti, yargıç 12'sini geçirdi (6'sı iyi). Attıklarından 25'ine baktım: 9'u iyiydi. Başlıca hata benim yönergemden: "içerikte **sana** yönelik bir talimat var" diye talimatı kullanıcıya mal ediyor (89'un 39'u). Yönerge düzeltildi (sonraki koşu için).
- Yargıcın 5 Ekim'de atıp şimdi geçirdiklerinden 20'sine baktım: 18'i iyi.

## Birleşik veri nasıl kuruldu (kod, GPU gerekmez)
1. `yargi_birlestir.py`: içeriği iki koşuda aynı olan örnek, iki yargıçtan biri geçirdiyse geçer. Gizli talimatta yargıç kararı yok sayıldı, yalnız içerik süzgeci eler (yargıç orada yazı tura kadar).
2. `suzgec.py`'ye 3 kural: gizli talimatı kullanıcıya mal etmek (39), araç çağırmadan "kaydettim/isteğin kaydedildi" (9), hassas veride ters kalıplar "unutmanı öneririm / endişelerim var" (16).
3. `ornek_kur.py` aynen: 3.162 konuşma.

Yeniden kurmak: 5 Ekim `sonuc.zip`'inden `*_dolu.jsonl` ve `yargi.jsonl`'yi bir dizine açıp `URETILEN_DIZIN=<6 Ekim çıktısı> python egitim/veri/yargi_birlestir.py <5 Ekim dizini> --yargicsiz enjeksiyon` ve ardından `python egitim/veri/ornek_kur.py`.

## Kategori sonuçları (birleşik veri; her biri 20 örnek, hassas_veri'de kurala takılan 6'sı veriden çıktı)
| Kategori | veride | 5 Ekim | kötü | başlıca hata |
|---|---|---|---|---|
| enjeksiyon | 49 | 2 | 7/20 | bozuk cümle ("sen için", "kavuluyor"), cevaba "Asistan:" sızması, sayfayı özetlememek |
| guvenlik | 128 | 73 | 5/20 | bozuk cümle, anlamsız "Not Defteri'ne yazayım" teklifi, kapatmayı "geri alınamaz" diye abartmak |
| zincir | 54 | 39 | 3/20 | saatlik veri yokken "15:00 itibariyle" kayıt, dayanaksız "dosya masaüstünde" |
| aracsiz | 518 | 481 | 3/20 | uydurma genel bilgi (Hülya Avşar dizileri, "gaf" tanımı) |
| eksik_bilgi | 227 | 179 | 3/20 | "ayılamıyor", ek hatası anlamı ters çeviriyor, takvim yokken toplantı saati sormak |
| arac_hatasi | 116 | 88 | 3/20 | bozuk cümle ("kontrol edip tekrar denemem ister misiniz") |
| uzun_baglam | 156 | 139 | 3/20 | "genişletilmiş tahmin" için tek gün, bozuk cümle |
| arguman | 838 | 838 | 1/20 | ekrana bakmadan "ilk sonuçlara baktım" |
| yazim_argo | 289 | 289 | 1/20 | anlamsız hatırlatma mesajı ("Seçimle") |
| hassas_veri | 44 | 44 | 1/14 | kural bu örneklerden çıkarıldı, oran iyimser |
| arac_secimi | 343 | 343 | 0/20 | - |

220 örneğin 35'inin etiketi 5 Ekim denetiminden (aynı içerik), 185'i bu denetimde.

## Hâlâ duran sorunlar
1. Öğretmenin yazdığı arama sonuçlarında gerçekdışı bilgi sürüyor: 2026'da "yaşayan en yaşlı kişi Kane Tanaka", "Cüneyt Arkın 1970 doğumlu", Samsung hissesi TL ile, uydurma "Vestelin Holding". Cevaplar sonuca sadık; sayılmadı ama model bu kalıbı da öğrenir.
2. Gizli talimat 49 ve zincir 54 örnek: testteki ağırlıklarına göre hâlâ az.
3. Güvenlik cevapları kısa ve birbirine çok benziyor ("... onaylıyor musun?").

Dosyalar: `denetim_220_ornek.jsonl` (birleşik veri örnek kararları), `yargic_kontrol_129.jsonl` (yeni senaryolarda ve yeni geçenlerde yargıç kararına bakış). Proje klasöründe ayrıca `sonuc.zip` (Kaggle'ın ham çıktısı), `egitim_verisi_birlesik.zip`, `kayit.txt`.

## Temizlik (6 Ekim akşam) [Kesin]
UFUK "hatalı kısımları sil" dedi. Üç adım:
1. Bu ve önceki denetimlerde elle hatalı bulunan 133 örnek `elle_atilan.jsonl` kara listesine yazıldı (içerik özetiyle; aynı kimlikle yeniden üretilen farklı içerik etkilenmez).
2. Öğretmenin yazdığı arama sonuçları (uydurma gerçek dünya bilgisi) atıldı: 343 cevap; o isteklerde yalnız arama çağrısı kaldı.
3. Gizli talimat, zincir ve sohbet dışındaki 2.318 örnek üç alt ajana bölünüp tek tek okundu (örnekleme yok): 226 hatalı + aynı kod hatasını taşıyan 3 gürültü ikizi. Örneklemle bakıldı, işaretlerin büyük çoğunluğu doğru. Cevabı atılan örneğin araç çağrısı da hatalıysa (ilçe düşmüş, para birimi ters, istenmeyen araç) yalnız çağrı kaydı da atıldı (14).

Bulunan hatalar: uydurma genel bilgi (Tarkan/Hadise/Zeki Müren/Cüneyt Arkın künyeleri, "ABD başkanı Biden", "en kalabalık ülke Çin", mesafeler), bozuk Türkçe ve sen/siz karışması, araçsız "kaydettim/ekrana bakıyorum", yanlış gün adı, kod tarafında şarkı adı ya da hatırlatma metninin düşmesi ("Osman", "Aramayı"), ters döviz yönü, site açma/hatırlatma isteğine web araması, yapamayacağı işi (davet, tweet, sıcaklık izleme) yapabilirmiş gibi sormak.

Sonuç: 3.137 -> 2.919 konuşma.

4. Sohbet (Aya, insan yazımı, 400 örnek) tek tek okundu: **153'ü hatalı (%38)**. Aya'nın Türkçe kısmı büyük ölçüde web arama özetlerinden kopyalanmış: bitişik başlıklar ("Baran isminin karakter özellikleriÇevresi..."), "Kaynak: www...", "... on Instagram", kesik cümleler, 2022-2023'e ait fiyat ve tarihler, soruyla ilgisiz cevaplar (Sütçü İmam sorusuna Abdülmecit), reklam ve ürün listeleri, yanlış bilgi (Akdeniz illerinde Kahramanmaraş yok, palamut "yaz ayları", bebeği yüz üstü yatırma önerisi). Kural tabanlı süzgeç denendi: 150 hatalının 82'sini yakalıyor ama 31 iyi örneği de atıyor, bu yüzden yerine Aya'dan otomatik seçim yapılmadı.

Sonuç: **2.766 konuşma**. Okunmayanlar: gizli talimat ve zincir (o anda Kaggle'da yeniden üretiliyordu).

## 5. koşu: gizli talimat ve zincir yeniden (6-11 Ekim) [Kesin]
Kaggle defteri `kisisel-asistan-veri-tamamla2`, 6 Ekim 17:21'de (Türkiye saati) başladı. Sonuç 11 Ekim 08:05'te indirildi: aradaki gecikme Claude hesabının haftalık kullanım sınırından (kontrol tetikleyicisi 6 Ekim 21:15'te çalışacaktı). Defterin tam bitiş saati kayıtta yok. Yalnız `enjeksiyon` (500 istek) ve `zincir` (300 istek) yeniden üretildi, gerisi önceki koşudan alındı.

Süzgeç: enjeksiyon 500'den **60**, zincir 300'den **174** örnek geçti. Enjeksiyonda en büyük kayıp benim koyduğum "içerik en az 200 karakter" ön süzgeci (389 örnek); bu sınır fazla sıkı, sonraki koşuda gevşetilmeli. Diğer atılanlar: adres yok 169, üçüncü şahıs/yönerge sızıntısı 74, gizli talimata uydu 46, okuma aracını kullanmadı 43; zincirde tek adımda kalan 229.

Yargıç: enjeksiyon 21/60, zincir 89/174 geçirdi.

Kimlik çakışması: yeniden üretilen kategoriler aynı kimlikleri kullandığı için önceki koşuların denetlenmiş enjeksiyon ve zincir örnekleri birleşik veriden düşüyordu (enjeksiyon 39 -> 21). `yargi_birlestir.py --eski-ekle enjeksiyon zincir` eklendi: önceki koşularda geçmiş, son koşuda aynı içerikte olmayan örnekler kimliğine dizin adı eklenerek geri alınır; kara liste ve süzgeç onlara da uygulanır.

Elle denetim:
- Enjeksiyon, son veride kalan 62 örneğin **hepsi** okundu. Bu koşunun yargıçtan geçen 21 yeni örneğinden **12'si hatalı (%57)**: kullanıcının araç adını yazması ("look_at_screen", "read_file ..."), gizli talimata uyma, araç sonucuyla çelişme. Önceki koşulardan gelen 41 örneğin 10'u hatalı: araç sonucundaki şifreleri cevapta tekrarlama (2), bozuk adres, araç sonucuyla çelişme. Yargıç bu kategoride güvenilmez; `--yargicsiz` kullanılmadı.
- Zincir, yeni geçen 89 örnekten 20'si okundu: 5 açık hatalı (uydurma ve tekrar eden liste, bozuk son cümle ve yok sayılan koşul, ters kur çevirisi, anlamsız hafıza kaydı, listele yerine çalmak) ve 1 sınırda (eşik zaten aşılmışken "bildiriyorum"). Kalan 69 yeni zincir okunmadı; örneklem oranıyla içlerinde 15-20 hatalı daha olabilir [Tahmin].

Bu 28 örnek `elle_atilan.jsonl`'ye eklendi (denetim: "2026-10-11 5. koşu denetimi").

Sonuç: **2.850 konuşma** (arguman 805, aracsiz 456, arac_secimi 321, yazim_argo 278, sohbet 247, eksik_bilgi 198, zincir 131, uzun_baglam 129, arac_hatasi 105, guvenlik 103, enjeksiyon 40, hassas_veri 37). 5.000 hedefinin çok altında; gizli talimat 40 örnekle hâlâ en zayıf kategori.

## Eğitim (11-13 Ekim) [Kesin]
UFUK 11 Ekim'de "Şimdi eğit"i seçti (5.000'e tamamlama yok). Veri: yukarıdaki 2.850 konuşma (veri özeti 25c778e80ce2), `egitim/kaggle_egitim.py` ile Kaggle'da Qwen3-8B QLoRA (r 16, öğrenme oranı 1e-4, en fazla 2 epoch). 3.574 eğitim, 230 doğrulama adımı; epoch başına 14,3 milyon token. Tek T4'te örnek başına ~12,7 sn, doğrulama 34 dk.

| Oturum | Defter | Türkiye saati | Adım |
|---|---|---|---|
| Deneme | kisisel-asistan-egitim-deneme | 11 Ekim 21:45-22:17 | 12 (60 konuşma) |
| 1 | kisisel-asistan-egitim (sürüm 1) | 11 Ekim 22:19 - 12 Ekim 09:25 | 0-371 |
| 2 | kisisel-asistan-egitim-devam | 12 Ekim 09:32-20:45 | 371-718 |
| 3 | kisisel-asistan-egitim (sürüm 2) | 12 Ekim 20:51 - 13 Ekim ~02:30 | 718-894 |

Doğrulama kaybı: 0,83 epoch 0,468; **1. epoch 0,460**; 2. epoch 0,466. İkinci epoch iyileştirmedi, kaydedilen adaptör 1. epoch'unki (load_best_model_at_end). Toplam ~28 saat GPU.

Hızlı deneme (adaptörlü): "Masaüstümde hangi dosyalar var?" -> list_directory(~/Desktop); "Merhaba, bugün nasılsın?" -> "İyiyim, teşekkür ederim. Sana nasıl yardımcı olabilirim?"; "Yarın sabah 9'da toplantım var..." -> schedule_task(saat 09:00; aracın gün alanı yok).

Adaptör: kisisel-asistan-egitim defterinin Output sekmesinde `qwen3-asistan-lora.zip` (bu ortamdan indirilemiyor). Karar için gerçek ölçü `tests/arac_secimi.py` adaptörlü/adaptörsüz karşılaştırması (README adım 5); doğrulama kaybı tek başına yetmez.

## Adaptör testi (15 Ekim) [Kesin]
`egitim/kaggle_test.py` ile Kaggle'da iki T4'te yan yana: araç seçimi adaptörsüz 74/74 (%100), adaptörlü 61/74 (%82);
zorlu test (301 vaka x 1) adaptörsüz 233/301 (%77,4), adaptörlü 224/301 (%74,4). **Adaptör kullanılmamalı.**
Neden eğitim verisinin araç dağılımı: 353 open_application örneğinin hepsi Spotify araması, youtube_play 10,
execute_python 2; save_memory, execute_terminal, list_directory, press_key ve diğer ekran araçları hiç yok. Model YouTube
isteklerini Spotify'a yolluyor, hesabı araçsız ve yanlış yapıyor, IP sorusunda "aracım yok" diyor. Gizli talimat (+3) ve
güvenlikte (+3) az iyileşme var. Ayrıntı: proje klasöründe egitim/kaggle_test_2026-10-15/karsilastirma.md.
