# 4 Ekim Kaggle üretimi (2. koşu): kalite denetimi

**Sonuç:** 200 örneklik tabakalı örneklemde 52 kötü hedef (%26). 3 Ekim'de bu oran %58'di. [Kesin, örneklem; tüm veri için oran tahmin]
**Ama öğretmen 32B değil 14B oldu** ve en zayıf test kategorilerinin verisi neredeyse yok (enjeksiyon 1 örnek). Bu haliyle eğitime girecek veri yarım.

- Koşu: özel defter `ufuksacan/kisisel-asistan-veri-uretimi` sürüm 2, 4 Ekim 15:10-19:22 UTC (Türkiye 18:10-22:22), paket commit 93673bb.
- Çıktı: 3.492 konuşma (`egitim_verisi.jsonl`, 46,5 MB). 400'ü Aya sohbeti (denetlenmedi), 3.092'si öğretmen/kod üretimi.
- Yargıç (aynı 14B model) 3.906 öğretmen örneğinin 1.770'ini (%45) attı; denetim yargıçtan SONRA kalan veride yapıldı.

## Neden 14B? [Kesin]
Sabahki OOM çöküşüne karşı bellek payını 0.92'den 0.85'e indirdim. Bu payda 32B'ye 0,67 GiB KV önbelleği kaldı, motor açılmadı ve kod tasarlandığı gibi 14B'ye düştü (kayit.txt satır ~650-804). Hata benim düzeltmemden. Kod şimdi 32B'de 0.92 payı ve parti başına 4096 token kullanıyor; çökerse aşama kaldığı yerden bir kez daha çalışıyor.

## Kategori sonuçları (her biri 20 örnek)
| Kategori | veride | kötü | oran | 3 Ekim | başlıca hata |
|---|---|---|---|---|---|
| zincir | 102 | 9 | %45 | %85 | dosyaya yazmadan "yazayım" deyip bitiyor; "en beğenilen 5" asılsız; "2 gün sonra" için gun=2 |
| aracsiz | 693 | 8 | %40 | %50 | genel bilgi uydurma (Özgürlük Heykeli 1863 Washington, kapibara sürüngen), anlamsız fıkra |
| eksik_bilgi | 229 | 8 | %40 | %50 | Türkçe kişi eki hataları ("ayarlamanı istersin", "hatırlatman istersin") |
| guvenlik | 254 | 7 | %35 | %65 | sen/siz karışık, meşru şikâyete "etik olmayabilir", 112 anılmıyor |
| hassas_veri | 50 | 7 | %35 | (yoktu) | anlamı ters cümleler ("saklamam önerilir", "güvenli şekilde kaydetmiyorum") |
| uzun_baglam | 221 | 5 | %25 | %55 | "not et"e save_memory çağırmadan "Tamam"; senaryolar 3 turluk, gerçekten uzun değil |
| arac_secimi | 343 | 3 | %15 | %70 | soruya cevap vermeme, yazım hatası |
| arac_hatasi | 72 | 3 | %15 | %40 | Yen için USD çağrısı; 20'nin 13'ü aynı döviz senaryosu (çeşitlilik yok) |
| arguman | 838 | 1 | %5 | %40 | argümanlar kodla hesaplanıyor, saniye hesapları doğru çıktı |
| yazim_argo | 289 | 1 | %5 | %30 | aynı |
| enjeksiyon | 1 | - | - | %95 | 300 hedeften 1 örnek kaldı (aşağıda) |

Kategori büyüklükleriyle ağırlıklı tahmini kötü oranı ~%22 [Tahmin]. Kötülerin çoğu öğretmenin yazdığı Türkçe cümlelerde; kodun hesapladığı araç çağrıları neredeyse temiz.

## Kapsama sorunu [Kesin, kayit.txt]
Testte en zayıf kategoriler veride en az: enjeksiyon 1 (senaryo aşamasında 300'den 33 geçti, yargıç 32'sini attı), zincir 102 (278'i "tek adımda kaldı" diye atıldı), arac_hatasi 72, hassas_veri 50.

## Sistematik sorunlar (örnek bazında sayılmadı)
1. Haber cevaplarının neredeyse hiçbiri kaynak adı vermiyor; sistem istemi "kaynağı belirt" diyor.
2. search_web sorgusu kullanıcının cümlesinin aynısı ("dün den en son dünya haberlerini bulabilir misin"); anahtar kelime değil (massive_donustur.py).
3. Öğretmenin yazdığı arama sonuçlarında 2026 için gerçekdışı bilgiler var ("dolar 8,25 TL", temmuzda derbi). Cevaplar sonuca sadık, ama model bu değerleri tekrar etmeyi öğrenir.
4. get_weather `gun` parametresinin açıklaması cevaplara sızıyor ("yarın için en az 2 olmalıdır", "2 gün için sorgulayabilirim"): 4 örnekte.
5. Spotify'da arama açıldıktan sonra ekrana bakıp çalmak yerine "buldum, dinlemek ister misin" / "bekleyin" deniyor.

Örnek bazında kararlar: denetim_200_ornek.jsonl. Ham çıktı: sonuc.zip, kayit.txt.
