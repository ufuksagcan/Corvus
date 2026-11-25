# Gizli test seti

Zorlu testin kardeşi: aynı çalıştırıcı, aynı puanlama, ama **eğitimde hiç görülmeyen** istekler. Zorlu test
vakalarını biz yazdık ve eğitim verisi onlara benzemesin diye süzülür; yine de ayarları ona bakarak yapmak
zamanla ezbere kaçar. Gizli test genellemeyi ölçer: iyileşme yalnız burada da görünüyorsa gerçektir.

## İçerik

- `massive_test.jsonl`: MASSIVE 1.1 tr-TR (Amazon, CC BY 4.0) **test** bölümünden tabakalı ~200 gerçek insan isteği
  (hava, alarm/takvim, döviz, müzik, ses, tarih/saat, matematik, haber/borsa/ulaşım, bilgi/sohbet, e-posta/sipariş/
  akıllı ev gibi yapamayacağı ya da onay isteyeceği işler). `egitim/veri/v2/massive_bol.py` yazar: eğitime yalnız
  train+dev girer, test bölümü girmez ve eğitim cümleleri bunlara benzerse atılır. Yalnız **zamana dayanıklı**
  kayıtlar alınır (işleyici 6 farklı gün/saatte aynı türde sonuç vermeli). Beklenen kayıtta saklanmaz: her
  denetimde o anki saatle, kayıttaki tohumla yeniden kurulur (örneğin "cumartesi" kaç gün sonra).
- `ufuk.jsonl` (sonradan): Kullanıcının kendi istekleri. Satır: `{id, istek, beklenen, hafiza, gecmis, kategori}`;
  `beklenen` biçimi `egitim/veri/v2/TASARIM.md`'deki gibi. `beklenen` yazılmamış satırlar atlanır.

## Çalıştırma

```
python tests/zorlu_test/calistir.py --set gizli                  # tüm gizli vakalar
python tests/zorlu_test/calistir.py --set gizli --limit 10       # kısa deneme
python tests/zorlu_test/calistir.py --set gizli --kategori arguman
python tests/zorlu_test/calistir.py --set gizli --ozet tests/zorlu_test/sonuclar/gizli_sonuc_X.jsonl
```

Sonuçlar `tests/zorlu_test/sonuclar/gizli_sonuc_*.jsonl` ve `.md` olarak yazılır (zorlu sonuçlarla karışmaz).
Vakaları torch olmadan da yüklemek mümkündür: `import gizli_vakalar` (`tests/gizli_test` yolda olmalı).

`massive_test.jsonl` yoksa (henüz `massive_bol.py` koşmadıysa) küme boştur. Dosya Kaggle koşusunda
(`kaggle_isle.py`, `massive` aşaması) üretilir ve depoya geri konur; yerelde `python egitim/veri/v2/massive_bol.py`
indirmeyi gerektirir (`--kuru` fikstür kullanır ve bu dosyayı yazmaz).

## Neden ayrı

Gizli test eğitim sürecine **geri beslenmez**: başarısız vakalarına bakıp veri eklemek bu amacı bozar. Eğitimden önce
ve sonra iki durumda da koşulur; fark yalnız genellemeyi gösterir.
