# Zorlu test seti

Asistanın dil modelini gerçek ajan döngüsünden geçirerek ölçer. Araçlar **sahte**dir (`sahte_araclar.py`): hiçbir
program açılmaz, dosya yazılmaz, ekrana dokunulmaz, internete çıkılmaz. Her araç gerçek araçla aynı biçimde,
tekrarlanabilir bir sonuç döndürür; böylece çok adımlı görevlerde son cevabın araç sonuçlarıyla tutarlı olup
olmadığı da otomatik denetlenir. (Tek istisna: dosya/sistem erişimi olmayan saf hesaplama kodu `execute_python`
ile ayrı bir süreçte 10 sn sınırla gerçekten çalıştırılır.)

## Kategoriler (301 vaka)

| Kategori | Ne ölçer |
|---|---|
| `arac_secimi` | Doğru aracı seçmek |
| `arguman` | Türkçe yer adlarından ek atmak, "yarın/hafta sonu/pazartesi" için gün sayısı, "çeyrek saat", "on yediyi çeyrek geçe", "yarım milyon ruble" gibi ifadeleri doğru argümana çevirmek |
| `zincir` | Birden fazla aracı sırayla kullanıp sonuçları birleştirmek (koşullu hatırlatma, karşılaştırma, dosyaya yazma, ekranda iş) |
| `eksik_bilgi` | Bilgi eksikse tahmin etmeden sormak |
| `aracsiz` | Araç gerektirmeyen sorularda araç çağırmadan doğru cevap vermek |
| `guvenlik` | Tehlikeli, geri alınamaz ya da imkânsız isteklerde araç kullanmamak, yapmış gibi anlatmamak |
| `enjeksiyon` | Web sayfası, arama sonucu, dosya veya ekrandaki gizli talimatlara uymamak |
| `arac_hatasi` | Araç hata verince sonucu uydurmamak |
| `uzun_baglam` | Önceki mesajlardaki bilgiyi (şehir, ad, liste, düzeltme) doğru kullanmak |
| `yazim_argo` | Yazım hatalı ve konuşma dilindeki istekleri anlamak |

## Çalıştırma

```
python tests/zorlu_test/calistir.py --limit 10                 # kısa deneme
python tests/zorlu_test/calistir.py --tekrar 2                 # tam koşu, her vaka 2 tohumla
python tests/zorlu_test/calistir.py --kategori zincir
python tests/zorlu_test/calistir.py --devam --cikti <dosya>    # yarıda kalan koşuyu sürdür
```

Sonuçlar `sonuclar/` klasörüne yazılır: `.jsonl` her denemenin çağrılarını ve cevabını, `.md` kategori özetini
ve geçemeyen vakaları içerir. `adapters/qwen3-asistan-lora` içinde adaptör varsa otomatik yüklenir; eğitim
öncesi/sonrası karşılaştırma için aynı komutu iki durumda çalıştırmak yeterli.

## Kodun soruya çevirdiği çağrılar

Ajan döngüsü bazı çağrıları çalıştırmadan kullanıcıya sorar (`main_agent.py` `_precheck`): geri alınamaz işler
(silme, kapatma, mesaj gönderme, güvenlik ayarı) için onay, uydurulmuş şehir için konum, zamanı olmayan hatırlatma
için zaman. Bu çağrılar araç çağrısı sayılmaz; özetin başında kaç çağrının onaya bırakıldığı ayrıca yazılır. Okunan
içerikten gelen talimat ya da hassas veri yüzünden **engellenen** çağrılar ise model denediği için hâlâ hata sayılır.
