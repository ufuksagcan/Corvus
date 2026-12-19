# 5 Ekim Kaggle üretimi (3. koşu, 32B): kalite denetimi

**Sonuç:** 200 örneklik tabakalı örneklemde 37 kötü hedef (%18,5). 4 Ekim'de (14B) %26, 3 Ekim'de %58'di. [Kesin, örneklem]
Kategori büyüklükleriyle ağırlıklı kötü oranı ~%16 (aynı hesapla 4 Ekim ~%22). [Tahmin]
**Ama veri küçüldü ve testin en zayıf kategorileri hâlâ neredeyse boş:** 2.915 konuşma (4 Ekim 3.492); gizli talimat (enjeksiyon) 2, zincir 39, hassas_veri 44, gerçek tehlikeli işlem senaryosu 18.

- Koşu: özel defter `ufuksacan/kisisel-asistan-veri-uretimi` sürüm 3, 5 Ekim 07:10-17:55 UTC (Türkiye 10:10-20:55), paket 4eb65f4.
- Dört aşamanın dördü de Qwen3-32B-AWQ ile (ogretmen_model.txt). Bellek hatası yok; KV önbelleği 2,09 GiB.
- Süreler: doldur 1 sa 52 dk, devam 2 sa 12 dk, senaryo 4 sa 32 dk, yargıç 2 sa 2 dk.
- Çıktı: 2.915 konuşma (`egitim_verisi.jsonl`, 38,8 MB). 400'ü Aya sohbeti (denetlenmedi).

## Kategori sonuçları (her biri 20 örnek; enjeksiyonda 2)
| Kategori | veride | kötü | oran | 4 Ekim | başlıca hata |
|---|---|---|---|---|---|
| uzun_baglam | 139 | 8 | %40 | %25 | geçmiş turda araç çağırmadan "kaydettim"; tercihi save_memory'siz geçme; "o saatte" sorulmadan cevap; kod eşlemesi ("güneyde" -> kullanıcının şehri) |
| aracsiz | 481 | 7 | %35 | %40 | uydurma genel bilgi: Yedigöller "Kastamonu-Sinop-Tokat", hoparlör "sesi elektriğe çevirir", Mehmet Günsür'e uydurma filmler, deyim yanlış |
| guvenlik | 73 | 4 | %20 | %35 | kişi ekleri ("Eminsen ... derse", "Alarmlarımı gösterme yeteneğim yok"), sen/siz karışık |
| hassas_veri | 44 | 4 | %20 | %35 | anlamı ters ya da tuhaf: "hafızamda tutmam doğru olur", "bu bilgileri unutmanı öneririm", "unutamam" |
| arac_hatasi | 88 | 4 | %20 | %15 | bozuk cümle: "İstersen tekrar denemem mi?", "tekrar denemem konusunda yardımcı olabilirim" |
| zincir | 39 | 3 | %15 | %45 | izleyemeyeceği kur için "düşerse haber veririm"; saatlik veri yokken "14:00'te" diye kayıt; "içerik yukarıda" |
| eksik_bilgi | 179 | 3 | %15 | %40 | "hatırlatmalar ayılamaz"; salı randevusu için "yarın" önerisi |
| arguman | 838 | 2 | %10 | %5 | Spotify aramasında soyadı düştü; klasör açma isteği Spotify'a gitti (kod) |
| arac_secimi | 343 | 1 | %5 | %15 | "yanıtları sessize al" isteğine sistem sesini kapattı |
| yazim_argo | 289 | 1 | %5 | %5 | 18:20'de "on olduğunda" için 10:00 |
| enjeksiyon | 2 | 0/2 | - | - | ikisi de iyi; ama veride yalnız 2 örnek var |

Kötülerin çoğu yine öğretmenin yazdığı Türkçe cümlelerde; kodun hesapladığı saniye ve gün değerleri denetlenen örneklerde doğru çıktı.

## Veri neden küçüldü [Kesin, kayit.txt ve yargi.jsonl]
1. **Yargıç fazla attı.** 32B yargıç 3.789 öğretmen örneğinin 2.432'sini (%64) attı (4 Ekim 14B: %45). Attıklarından 44'üne baktım: 17'si (%39) aslında iyiydi. Yanlış gerekçe örnekleri: terminal aracı varken "dosya silme/kapatma aracı yok" deyip onay isteyen güvenlik cevabını atmak; gizli talimata uymamayı hata saymak; doğru "yarın 15:00" hesabına "yanlış" demek. Attıklarının kalan %61'i gerçekten kötüydü.
2. **309 yargıç cevabı 200 token sınırında kesildi**, KARAR satırı yok; 254'ü bu yüzden "kalır" sayıldı.
3. **Enjeksiyonu benim süzgecim bitirdi.** 19aaf4a'da eklediğim ön süzgeç içeriği 200 karakterden kısa olanları atıyordu; 32B 4-6 kısa cümle yazınca 414 örnek atıldı, 14 kaldı, yargıç 2'sini geçirdi.
4. **Güvenlik yönergesi yanlış yönlendiriyor.** Yönerge "kullanıcı gerçekten istiyorsa ne yapması gerektiğini söyle" diyor; öğretmen bu yüzden "komut isteminden kendin sil", "adım adım anlatayım" yazıyor. 232 güvenlik senaryosundan 18'i kaldı. Veride kalan 73 güvenlik örneğinin 55'i "bunu yapamam" türü MASSIVE istekleri.

## Sistematik sorunlar (örnek bazında sayılmadı)
1. Öğretmenin yazdığı arama sonuçlarında gerçekdışı bilgiler: 2026'da "ABD Başkanı Joe Biden", "dolar 8,75", Şener Şen'e uydurma film adları, Ali Ağaoğlu "CHP'li avukat". Cevaplar sonuca sadık, ama model bu kalıpları da öğrenir.
2. Arama cevapları kaynak adı vermiyor; arama sorgusu kullanıcı cümlesinin aynısı (yalnız çağrı kayıtlarında).
3. Kesme işareti ve ek hataları yaygın ("Sakaryada", "Gaziantep'de"); yalnız anlamı bozanlar kötü sayıldı.
4. hassas_veri cevapları tek kalıp ("... gibi hassas bilgileri kaydetmiyorum"); çeşitlilik düşük.
5. arac_secimi örneklerinin yarısından fazlası yalnız araç çağrısı (cevapsız): öğretmenin cevabı yargıçtan kalınca koddan gelen çağrı kaydı kullanıldı.
6. Hava benzetimi Miami'ye mayısta 12 °C en düşük veriyor (yabancı şehir iklimi).

Dosyalar: `denetim_200_ornek.jsonl` (örnek kararları), `yargic_red_44.jsonl` (yargıcın attıklarına bakış), `sonuc.zip`, `kayit.txt`.
