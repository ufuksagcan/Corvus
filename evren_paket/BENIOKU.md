# EVREN'de asistan eğitimi

Eğitim kodu Kaggle'dakiyle birebir aynı: Qwen3-8B (4 bit) üzerine LoRA, aynı ayarlar, aynı doğrulama.
Veri: 2451 vaka, 3300 çift.

## Adımlar

1. Bu klasörü EVREN'deki çalışma alanına yükleyin (zip'i açın).
2. Konteyneri kurun (bir kez, internetli düğümde): `apptainer build egitim.sif egitim.def`
   EVREN hazır bir PyTorch konteyneri sunuyorsa onu da kullanabilirsiniz; içinde `unsloth`, `peft`,
   `bitsandbytes`, `accelerate` kurulu olmalı.
3. Modeli indirin (bir kez, internetli düğümde): `bash model_indir.sh`
4. İşi gönderin: `sbatch egitim.sbatch` — durum: `squeue -u $USER`, kayıt: `cikti/egitim_<iş no>.log`
5. Bitince adaptör `cikti/qwen3-asistan-lora.zip` olur. İndirip projedeki `adapters/` klasörüne çıkarın.

## Veriyi değiştirirseniz

`girdi/uretilen_v2/egitim_verisi_v2.jsonl` içinde satır (vaka) silmek ya da bir çiftin `hedef` metnini düzeltmek
güvenlidir. `mesajlar` alanını değiştirmeyin: her çiftin istemi eğitimde yeniden kurulup `istem_sha1` ile
karşılaştırılır; tutmayan çift binde 5'i geçerse eğitim bilerek durur. `manifest.json` olduğu gibi kalmalı.

## Süre

Kaggle'daki T4'te bu veri ~13 saat sürüyordu. H200 çok daha hızlıdır; `egitim.sbatch` içindeki süre sınırı
(8 saat) bol tutuldu. Eğitim kesilirse `cikti/checkpoints/` kalır; aynı klasörde `sbatch egitim.sbatch` kaldığı
adımdan sürdürür.
