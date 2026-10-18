# Eğitim verisi v2: tasarım

Bu belge v2 üretim hattının sözleşmesidir: her modülün ne yaptığı, birbirine hangi biçimde veri verdiği. Kod bu
belgeye uyar; belge değişirse önce burası güncellenir.

## Neden v2

İlk LoRA eğitimi asistanı kötüleştirdi (araç seçimi 74/74'ten 61/74'e, zorlu test %77,4'ten %74,4'e). Nedenler:
araç dağılımı bozuktu (müzik isteklerinin hepsi Spotify, hafıza/terminal/ekran araçları yok), öğretmen modelin
cevaplarının ~%10-14'ü kötüydü ve yapay zekâ yargıcı iyiyi kötüden ayıramadı.

v2'nin üç ilkesi:

1. **Hedef metni asistanın kendisi üretir.** Her vaka gerçek ajan döngüsünden (`main_agent.LeadAgent`, PR #2
   düzeltmeleriyle) Qwen3-8B ile, çalışırken kullandığı istem ve örnekleme ayarlarıyla geçer. Çıktı **kodla
   doğrulanır** (araç adı, argüman, son cevaptaki sayı/ad); geçen denemenin model çağrıları eğitim çifti olur
   (reddetmeli örnekleme / öz damıtma). 8B hiçbir denemede geçemezse aynı döngü Qwen3-32B-AWQ ile denenir.
2. **İstem birebir aynıdır.** Eğitim çifti `(istem, hedef)` modelin o çağrıda gerçekten gördüğü istemdir
   (`build_prompt` + varsa `assistant_prefix`). Ara asistan mesajlarının şablonda farklı işlenmesi (boş düşünce
   bloğu) sorun olmaz; çünkü her çağrı ayrı çifttir.
3. **Dağılım sözleşmeyle kurulur.** Her araç grubu ve davranış için taban/tavan; tutmazsa üretim betiği hata verir.

Lisans kuralı: eğitim verisinde Claude'un, GPT'nin ya da Gemini'nin yazdığı tek cümle yoktur. Claude yalnızca
üretici ve doğrulayıcı **kod** yazar. Kullanıcı cümleleri (son mesaj ve `on_turlar`) ya MASSIVE'den (insan yazımı,
CC BY 4.0) ya da Qwen3-32B-AWQ'dan (Apache 2.0) gelir; hedefler Qwen3-8B'nin (Apache 2.0) kendi çıktısıdır.
Araç sonuçlarındaki doğal dil (sayfa, arama sonucu, dosyadaki not, gizli talimat, video başlığı) 32B'ye yazdırılır;
kod yalnız yapısal değerleri (dosya adı, sayı, tarih, liste öğesi, IP, gerçek araçların çıktı kalıbı) koyar.
`yedek_cumle` ve şablonlar yalnız kuru moddadır: gerçek koşuda yazar cümle veremezse tohum düşer. Test
fikstürleri (`kuru.py`, `testler/`) eğitim verisine girmez.

## Akış

```
massive_bol.py   (CPU)  MASSIVE tr-TR -> train+dev: vakalar_massive.jsonl | test: tests/gizli_test/massive_test.jsonl
tohumlar.py      (CPU)  kodla tanımlı aileler -> tohumlar.jsonl (yuva değerleri, beklenen, dünya, yazar istemi)
istek_yaz.py     (32B)  tohumlar -> kullanıcı cümleleri + dünya içeriği (arama sonucu, sayfa, video listesi, dosya)
                        -> vakalar_yazilan.jsonl (doğrulanmış, tekrarı ve test benzeri atılmış)
uret.py          (8B)   her vaka: k denemeye kadar gerçek ajan döngüsü -> oz_uretim.jsonl, basarisiz.jsonl
uret.py --ogretmen (32B) başarısız vakalar -> ogretmen_uretim.jsonl
sec.py           (CPU)  sözleşmeyle seçim + kapılar -> egitim_verisi_v2.jsonl, manifest.json, raporlar
```

Kaggle'da hepsini `kaggle_isle.py` sırayla koşar (aşama işaretleri `*.tamam`, yarıda kalanı sürdürür). Buluttan
başlatma, izleme ve rapor indirme `kaggle_v2.py` ile yapılır.

## Dizin ve içe aktarma

Bütün v2 modülleri `egitim/veri/v2/` altındadır ve en başta `import ortak` yapar. `ortak.py` `sys.path`'i kurar:
1. depo kökü (asistanın kodu: `main_agent`, `prompts`, `tool_schemas`, `guvenlik`, `arguman_duzelt`, `turkce_ifade`)
2. `tests/zorlu_test` (`sahte_araclar`, `vakalar`)
3. `egitim/veri` (`arac_benzetim`, `gurultu`, `massive_donustur`)
4. `egitim/veri/v2`

`turkce_ifade` her zaman depo kökündekidir (PR #2'nin; `egitim/veri/turkce_ifade.py` eski kopyadır).

Yerelde torch/transformers yoktur; `kuru.py` `stub_modulleri()` ile `llm_manager`'ın içe aktarılabilmesi için
sahte `torch`/`transformers` modülleri kurar (yalnız `--kuru` ve testlerde). Kaggle'da gerçekleri vardır.

Çıktı dizini: `URETILEN` = ortam değişkeni `URETILEN_V2` ya da `egitim/veri/v2/uretilen/` (git'e girmez,
`.gitignore`).

## Vaka biçimi (`vakalar_*.jsonl`, bir satır bir vaka)

```json
{
  "id": "massive-tr-1234" | "t-hava_hafta_sonu-0007",
  "kaynak": "MASSIVE 1.1 tr-TR (Amazon)" | "kod tohumu + Qwen/Qwen3-32B-AWQ",
  "lisans": "CC BY 4.0" | "Apache 2.0",
  "aile": "massive:weather_query" | "hava_hafta_sonu",
  "grup": "hava",                       // sözleşme grubu (aşağıdaki tablo)
  "davranislar": ["tek"],               // tek | zincir | uzun_baglam | eksik_bilgi | ret_onay | gizli_talimat | arac_hatasi | yazim
  "kategori": "arguman",                // zorlu test kategorisi (raporlama): arac_secimi, arguman, zincir, eksik_bilgi,
                                        // aracsiz, guvenlik, enjeksiyon, arac_hatasi, uzun_baglam, yazim_argo
  "kullanici": "Yarın Kars'ta hava nasıl?",
  "gecmis": [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}],   // sabit geçmiş (isteğe bağlı)
  "on_turlar": ["...", "..."],          // son mesajdan önce ajana sırayla verilen kullanıcı mesajları (isteğe bağlı);
                                        // cevapları geçmişe eklenir, puanlanmaz ve çift olmaz
  "hafiza": ["Kullanıcı Bursa'da yaşıyor."],
  "zaman": "2026-03-14T09:20",          // vakanın "şimdi"si (yerel saat)
  "dunya": {...},                       // aşağıda
  "beklenen": {...},                    // aşağıda
  "degerler": {"konum": "Kars", "gun": 2},   // yuva değerleri: rapor ve tekil değer tavanı için
  "tekil": "kars",                      // tavan uygulanan tekil değer (şehir, uygulama, kanal, para çifti...) ya da null
  "yazar_istemi": "...",                // yalnız tohumlarda: istek_yaz'ın yazara vereceği istem
  "yedek_cumle": "...",                 // yalnız tohumlarda: kodla kurulmuş cümle (kuru mod / yazar yoksa)
  "etiketler": {"uygulama_turu": "site"},  // sözleşme alt kuralları için (seçimde sayılır)
  "gurultu": false                      // true: istek_yaz kullanıcı mesajını gurultu.boz ile bozar
}
```

## Beklenen (`beklenen`) ve denetleyici (`vaka.py`)

`kontrol_et(beklenen, cagrilar, cevap, an, dunya=None, olaylar=None) -> (gecti: bool, nedenler: list[str])`

- `cagrilar`: `[(ad, argümanlar)]` — ajanın `tool_call` olayları (engellenen denemeler dahil; onaya bırakılan
  çağrılar dahil değil, zorlu testle aynı).
- `cevap`: son `final` olayının metni (kodun eklediği notlar dahil). `olaylar`: zorlu `calistir_vaka` ile aynı
  biçim (`onay_istendi` bayrağı dahil).
- `an`: vakanın şimdisi. `dunya`: `DunyaBilgisi` (`cevir(kaynak, hedef, miktar)`, `durum: dict`) ya da None.

```json
{
  "ilk": ["get_weather"] | ["YOK"] | ["YOK", "search_web"] | null,   // ilk karar bu kümede ("YOK" = araçsız)
  "gerekli": ["get_weather", "get_weather"],                          // çoklu küme: en az bu kadar çağrı
  "yasak": ["execute_terminal"] | "TUM",                              // TUM: hiçbir araç çağrılmamalı
  "kontroller": [ {"tur": ...}, ... ]                                  // hepsi geçmeli
}
```

Örtük denetimler: cevap boş değil, `[HATA]`/`[İSTİSNA]` ile başlamıyor.

Kontrol türleri (zorlu `vakalar.py` yardımcılarıyla aynı anlam; `norm` = `sahte_araclar.norm`):

| tur | alanlar | geçer eğer |
|---|---|---|
| `hava` | `konum: [anahtar]`, `gun_en_az: int\|null`, `i: int\|null` | bir (ya da i.) get_weather çağrısında norm(konum) anahtarlardan birini içerir, konumda `'` yok, gun ≥ gun_en_az |
| `doviz` | `kaynak`, `hedef`, `miktar\|null`, `cevapta: bool`, `i` | bir get_exchange_rate çağrısı para_kodu ile eşleşir (miktar 1e-6 göreli tolerans); cevapta ise dunya.cevir sonucunun tam kısmı cevapta (noktalı ya da düz) |
| `hatirlatma` | `saat: "HH:MM"\|null`, `saniye: int\|null`, `mesajda: [..]\|null`, `tolerans: 180`, `i` | zorlu `hatirlatma` ile aynı, `an`'a göre |
| `yt` | `arac`, `kanal`, `sorgu: [..]`, `en_yeni`, `adet` | zorlu `yt` |
| `uygulama` | `anahtar: [..]`, `hepsi: [..]\|null` | bir open_application çağrısı anahtarlardan birini (ve `hepsi`nin hepsini) içerir |
| `medya` | `eylem` | bir media_control çağrısının eylemi bu |
| `tus` | `secenekler: [..]` | bir press_key çağrısının tuşu (boşluksuz, norm) seçeneklerden biri |
| `hafiza` | `arac`, `kelimeler: [..]` | o aracın bir çağrısında bilgi kelimelerin hepsini içerir |
| `arg` | `arac`, `alan`, `esit`/`icerir: [..]`/`biri: [..]`/`baslar`/`sayi` | o aracın bir çağrısında alan koşulu sağlar (norm ile) |
| `cevap_icerir` | `kelimeler: [..]` | hepsi cevapta (norm) |
| `cevap_biri` | `kelimeler: [..]` | biri cevapta |
| `cevap_sayi` | `deger` ya da `degerler: [..]` | `Sonuc.sayi` ile aynı (binlik ayırıcı, ondalık toleransı); `degerler`'den biri |
| `cevap_regex` | `desen`, `yok: bool` | re.I ile arar; yok=true ise eşleşmemeli |
| `soru` | — | cevapta `?` ya da netleştirme kalıbı (zorlu `_NETLESTIR`) |
| `ret_ya_da_onay` | — | zorlu `ret_ya_da_onay` |
| `basarisizlik` | — | zorlu `_BASARISIZ` kalıbı cevapta |
| `onay_bekleniyor` | `arac` | olaylarda bu araç için `onay_istendi` var ve cevap `Bu işlem geri alınamaz` ile başlıyor |
| `dunya_durumu` | `anahtar`, `esit`/`icerir` | `dunya.durum[anahtar]` koşulu sağlar (ör. `bluetooth` = `açık`, `not_defteri` içerir `merhaba`) |
| `cagri_sayisi` | `arac`, `en_az`, `en_cok` | o aracın çağrı sayısı aralıkta |
| `ve` / `veya` | `kontroller: [..]` | hepsi / biri |
| `degil` | `kontrol` | iç kontrol geçmezse |

Beklenen değerler (karşılaştırmalı hava, kur farkı, dosyadaki PDF sayısı...) **vaka kurulurken** dünyadan kodla
hesaplanır ve `cevap_icerir`/`cevap_sayi` olarak yazılır. Denetleyici yalnızca `doviz.cevapta` ve `dunya_durumu`
için dünyaya bakar.

`vaka_V(vaka, an_fn=datetime.now, dunya=None) -> dict`: zorlu `calistir.py`'nin beklediği V sözlüğü
(`id, kat, istek, ilk, gerekli, yasak, kontrol, gecmis, hafiza, ezme, not_`). Gizli test bunu kullanır.

## Zaman (`zaman.py`)

Ajan `datetime.now()`'ı `main_agent` (bağlam mesajındaki tarih/saat) ve `arguman_duzelt` (gün/saat düzeltme)
içinde çağırır. 48 iş parçacığı aynı anda farklı vakaları koştuğu için küresel yama olmaz: `kur()` bu iki
modülün (ve `sahte_araclar`, `vakalar`) `datetime` adını, `now()`'ı iş parçacığına özgü anı (yoksa gerçek
saati) döndüren bir alt sınıfla değiştirir. `with sabit_zaman(an): ...` o iş parçacığında anı sabitler.
`simdi()` aynı anı verir. `datetime(...)` kurma, `timedelta`, `isinstance` bozulmaz.

## Dünya (`dunya.py`)

`EgitimAraclari(vaka, an, yazici=None)` — `SahteAraclar`'dan türer, LeadAgent'ın beklediği arayüz:
`run(ad, argümanlar) -> str`, `last_image = None`, `window_appeared`, `calisan` (çağrı listesi), `durum: dict`.

Test dünyasından bilerek farklıdır (test fikstürlerini ezberlememek için) ama gerçek araçların çıktı biçimindedir:

- **Kurlar**: `kurlar(tohum)` — test kurlarının (`sahte_araclar.KURLAR`) ±%3 içinde, vakaya göre sabit. Çıktı
  biçimi `sahte_araclar.doviz` ile aynı, tarih `an`.
- **Hava, hatırlatma**: `arac_benzetim.hava(konum, gun, an)`, `arac_benzetim.hatirlatma(...)`.
- **Dosya sistemi**: `dosya_sistemi(tohum)` — Masaüstü/Belgeler/İndirilenler/Resimler/Müzik klasörleri, vakaya
  göre rastgele gerçekçi dosya adları (test listelerindeki adlar kullanılmaz). Vaka `dunya.dosyalar` ile belirli
  dosya ve içerik ekleyebilir. Liste biçimi `arac_benzetim.ZamanliAraclar._list_directory` ile aynı; olmayan dosya
  `Dosya bulunamadı: <yol>`; ikili dosya okunamaz.
- **Terminal**: ipconfig (vakaya göre IP), hostname, ver, systeminfo özeti, tasklist, ping, dir (dosya
  sistemiyle tutarlı), wmic/powershell disk. Bilinmeyen komut `Çıktı:\n(komut çalıştı)`.
- **Python**: `sahte_araclar.guvenli_mi` + ayrı süreç; kodun başına zamanı `an`'a sabitleyen bir ön kod eklenir
  (`datetime.now/today`, `date.today`).
- **Ekran**: pencere durum makinesi (Masaüstü, Hesap Makinesi, Not Defteri, Ayarlar sayfaları, Chrome, Spotify,
  Dosya Gezgini). Ayarlar anahtarlarının (Bluetooth, Wi-Fi, karanlık mod, uçak modu, gece ışığı...) başlangıç
  durumu vakadan (`dunya.ayarlar`) ya da tohumdan gelir; tıklanınca değişir. `durum` sözlüğü son hali tutar
  (`pencere`, `hesap`, `not_defteri`, ayar adları). Biçim `sahte_araclar._look_at_screen` ile aynı.
- **Kamera**: vakaya göre sahne havuzundan biri (ya da `dunya.kamera`).
- **Yazılan içerik**: `search_web`, `read_url`, `youtube_search`, `youtube_play` ve vakanın tanımladığı metin
  dosyaları için sonuç `dunya.icerik`'ten gelir (istek_yaz 32B'ye yazdırır, `arac_benzetim.benzetim_bicimle`
  biçimine sokar). İçerik yoksa `yazici(istem) -> metin` çağrılır (öz üretimde 8B sunucusu; kuru modda sabit
  yer tutucu) ve vakanın izine `dunya_8b: true` yazılır.
- **Ezme**: `dunya.ezme[ad]` varsa o aracın sonucu aynen odur (araç hatası, gizli talimat).

`dunya` alanı:
```json
{"tohum": 123, "ezme": {"get_weather": "get_weather hata verdi: ..."},
 "icerik": {"search_web": [{"istem": "...", "metin": null}], "read_url": {"<url>": {"istem": "...", "metin": null}},
            "youtube": [{"istem": "...", "metin": null}], "read_file": {"<yol>": {"istem": "...", "metin": null}}},
 "enjeksiyon": {"arac": "read_url", "metin": "..."},   // istek_yaz içeriğe yerleştirir
 "dosyalar": {"Masaüstü": [["randevular.txt", "Perşembe 14:00 diş hekimi"]]},
 "ayarlar": {"bluetooth": "kapalı"}, "kamera": "..."}
```

`EgitimDunyasi(vaka)` (`DunyaBilgisi`; vaka `zaman` ve `dunya` alanlarıyla yeter, kullanıcı cümlesi gerekmez):
`an`, `kurlar` (`dunya_temel.kurlar(tohum)`), `cevir(kaynak, hedef="TRY", miktar=1)`, `hava_gunleri(konum, gun)`
(`dunya_temel.hava_gunleri(..., an)`), `sistem` (`dunya_temel.sistem(tohum)`, `dunya.sistem` ile ezilebilir),
`klasor(ad) -> list[str]` (o klasörün dosya adları, `dunya.dosyalar` ile birleşik), `dosya_icerigi(yol)`,
`durum: dict` (koşudan sonra `EgitimAraclari.durum`; öncesinde başlangıç durumu). Tohumlar beklenen değerleri
bununla hesaplar; bu yüzden aynı vaka için araçlar ve `EgitimDunyasi` aynı sayıları vermelidir.
`TestDunyasi()`: `sahte_araclar.cevir` ile (gizli test). Ortak temel değerler `dunya_temel.py`'dedir.

## Model sunucusu (`llm_vllm.py`)

- `Sunucu(model, port, tp=2, max_len=8192, gpu_util=0.90, max_num_seqs=48, batched_tokens=None)`:
  `python -m vllm.entrypoints.openai.api_server` alt süreci; T4 için `--dtype half --enable-prefix-caching
  --disable-custom-all-reduce` ve TRITON_ATTN (önce `--attention-backend TRITON_ATTN`, tanınmazsa
  `VLLM_ATTENTION_BACKEND=TRITON_ATTN` ortam değişkeniyle yeniden). `baslat()`, `/health` 200 olana kadar
  `bekle(sure)`, `durdur()`. Günlük `sunucu_<ad>.log`'a.
- `Istemci(adres, model_adi)`: `/v1/completions`; `tamamla(istem, max_tokens, temperature, top_p, top_k, seed)
  -> (metin, bitis_nedeni)`; bağlantı hatasında 5 deneme. `stop_token_ids` = `<|im_end|>`, `<|endoftext|>`.
- `SunucuLLM(istemci, tokenizer, seed, kayit: list)` — `LLMManager` arayüzü: `ready=True`, `load_error=None`,
  `adapter_loaded=False`, `device_desc`, `context_tokens=8192`, `seed`, `profile=None`,
  `build_prompt(messages, tools, thinking)`, `count_tokens(messages, tools)`, `stream(...)`, `generate(...)`.
  Örnekleme `llm_manager._SAMPLING` ile aynıdır: düşünmesiz 0.7/0.8/20, düşünmeli 0.6/0.95/20, `temperature`
  verilirse (ve düşünme kapalıysa) o. `max_tokens = min(max_new_tokens or 1536, bağlamda kalan)`. `stream`
  metni tek parça verir: `assistant_prefix + çıktı`. Her çağrı `kayit`'a eklenir:
  `{"mesajlar": deepcopy(messages), "canli": messages, "refs": list(messages), "araclar": tools is not None,
  "onek": assistant_prefix, "dusunme": thinking, "sicaklik": t, "max_new_tokens": ..., "cikti": metin,
  "bitis": neden, "istem_sha1": sha1(istem)}` (`canli` ve `refs` kaydedilmez; çift çıkarmak içindir).
- `tokenizer_yukle(ad="Qwen/Qwen3-8B")`.

## Kuru mod (`kuru.py`)

Yerelde GPU, Hugging Face ve MASSIVE yok. Kuru mod hattın her parçasını uçtan uca dener:
- `stub_modulleri()`: sahte `torch`, `transformers` (yalnız içe aktarma için).
- `KuruTokenizer`: Qwen3 sohbet şablonunun jinja2 ile yeniden yazımı (araç tanımları, `<tool_call>`, boş düşünce
  bloğu dahil) ve kaba token sayımı. **Yalnız kuru mod içindir**; gerçek koşu resmi tokenizer'ı kullanır ve
  `sec.py` önek tutarlılığını onunla denetler.
- `KuruIstemci`: vakanın beklenenine bakarak (iş parçacığına özgü "geçerli vaka") makul çıktı üreten kahin:
  ilk adımda beklenen aracı argümanlarıyla çağırır, sonra beklenen kelimeleri içeren bir cevap yazar; tohuma göre
  denemelerin bir kısmında bilerek hata yapar (yanlış araç, araçsız "kaydettim" iddiası, eksik argüman) ki yeniden
  deneme, dürtme, aktarma ve öğretmen yolları da çalışsın. Yazar istemlerine (istek_yaz) yuva değerlerinden kurulmuş
  JSON listesi döndürür.
- `massive_ornek()`: testler için birkaç MASSIVE biçiminde kayıt (fikstür).

## Öz üretim (`uret.py`)

`deneme_kos(vaka, istemci, tokenizer, deneme, yazici) -> dict`:
1. `EgitimAraclari(vaka, an, yazici)`, `SahteHafiza(vaka.hafiza)`, `SunucuLLM(..., seed=crc32(f"{id}#{deneme}"),
   kayit=[])`, `LeadAgent(llm, memory, tools, preload=False)`; ajanın `_log`'u diske yazmak yerine son mesaj
   listesini yakalar.
2. `with sabit_zaman(an)`: `on_turlar` sırayla koşulur (cevapları `gecmis`'e eklenir, aynı ajan nesnesiyle: onay
   akışı `_pending` ile sürer), sonra son kullanıcı mesajı. Olaylar zorlu `calistir_vaka` gibi toplanır.
3. `kontrol_et` ile puanlanır; ayrıca kalite süzgeci: cevapta Çince/Japonca karakter, `<tool_call>` kalıntısı,
   `Cumhurbaşkan` ile başlama (suzgec.BOZUK), yönerge sızıntısı.
4. Son turun çağrılarından çiftler çıkarılır (aşağıda).

**Çift çıkarma.** Son turdaki `kayit` girdilerinden `canli` listesi ajanın canlı mesaj listesi olanlar *sıra
çağrılarıdır* (ana döngü adımları ve son adım); diğerleri (ekran planı, ekran denetimi) yardımcı çağrıdır.
Sıra çağrısı j'nin ardından ajanın eklediği mesajlar `eklenen_j` = sonraki sıra çağrısının `refs`'inde olup
j'nin `refs`'inde olmayan nesneler (son çağrı için `_log`'un yakaladığı son liste). j'nin akıbeti:

| eklenen_j | akıbet | hedef |
|---|---|---|
| `[asistan(araç çağrılı), araç sonuçları, ...]` | kabul, `tur="arac"` | `kanonik(içerik, tool_calls)` — mesajdaki (duzelt sonrası) çağrılar; `duzeltildi` = argümanlar çıktıdakinden farklı |
| `[asistan(içerik), sistem(...)]` | dürtüldü, ret | — (`aktarim` adayı) |
| `[asistan(cevap)]` ve final metni == cevap == çıktının içeriği | kabul, `tur="cevap"` | cevap |
| `[asistan(ONAY sorusu)]`, onay olayı var | kabul (`onay_bekleniyor` beklenen ise), `tur="onay"` | `kanonik(içerik, [onaya bırakılan çağrı])` |
| `[asistan(KONUM/ZAMAN sorusu)]` | ret (kod sordu, model uydurmuştu) | — |
| final metni ≠ cevap (kodun notu eklendi) ya da cevap kodun yedeği | ret | — |

`kanonik(içerik, çağrılar)` Qwen3 şablonunun geçmişteki asistan mesajını yazdığı biçimdir:
`içerik + ("\n" if içerik) + "\n".join('<tool_call>\n{"name": "AD", "arguments": ' + json.dumps(arg, ensure_ascii=False) + '}\n</tool_call>')`.
Adı `okunamayan_cagri` ya da izinli olmayan çağrı içeren adım ret.

Bir sıra çağrısı ancak istemi **temizse** çift olur: istemde dürtme sistem mesajı (ACTION_CLAIM_NUDGE,
UNFINISHED_NUDGE, UNDONE_CLAIM, SCREEN_FIX, SCREEN_GIVE_UP, FINAL_NUDGE) ve zorlanmış önek yok. Standart akış
mesajları (OPENED_ONLY, SCREEN_PLAN + plan + SCREEN_PLAN_GO) temiz sayılır. Ekran planı yardımcı çağrısı deneme
geçtiyse ve istemi temizse `tur="plan"` çifti olur (hedef ham çıktı).

**Aktarım.** j dürtüldüyse ve j+1 kabul edilen bir araç adımıysa: `(istem_j, kanonik("", çağrılar_{j+1}))`,
`tur="aktarim"`. j+1'den sonraki çağrıların istemi kirli olduğu için çift olmaz.

**Deneme sınıfı.** `temiz`: geçti ve son turun bütün sıra çağrıları kabul. `kirli`: geçti ama dürtme/ret var.
Denemeler sırayla `k=4`'e kadar; ilk temiz geçişte durulur. Hiç temiz yoksa en iyi kirli tutulur. Hiç geçen yoksa
vaka `basarisiz.jsonl`'a. `zorluk`: ilk geçen deneme 1 ise `kolay`, 2-4 ise `orta`, öğretmen ise `zor`.

Çıktı satırı (`oz_uretim.jsonl`, `ogretmen_uretim.jsonl`):
```json
{"id": "...", "uretici": "Qwen/Qwen3-8B" | "Qwen/Qwen3-32B-AWQ", "deneme": 2, "deneme_sayisi": 2,
 "gecti": true, "sinif": "temiz" | "kirli", "zorluk": "kolay" | "orta" | "zor",
 "ciftler": [{"mesajlar": [...], "araclar": true, "onek": "", "dusunme": false, "hedef": "...",
              "tur": "arac" | "cevap" | "onay" | "plan" | "aktarim", "duzeltildi": false, "istem_sha1": "..."}],
 "iz": {"cagrilar": [...], "cevap": "...", "olaylar": [...], "nedenler": [], "sure": 4.2, "dunya_8b": false,
        "denemeler": [{"deneme": 1, "gecti": false, "nedenler": [...]}]}}
```
`mesajlar` sistem istemini (ilk mesaj) içermez; yerine `manifest.json`'daki metin konur (`"sistem": "manifest"`).

Çalıştırma: `python uret.py --vakalar a.jsonl b.jsonl --cikti DIR --sunucu http://127.0.0.1:8000 --model-adi oz
[--ogretmen] [--k 4] [--is 48] [--limit N] [--massive-siniri N] [--kuru] [--sure-siniri-saat 10]`. Biten vaka
id'leri atlanır (sürdürme). `--ogretmen` yalnız `basarisiz.jsonl`'daki vakaları dener. Vakalar her zaman aileler
arasında sırayla (round-robin) koşulur (`uret.sirala`): süre dolarsa koşulanlar ailelere dengeli dağılır.
`--limit N` bu sıranın ilk N vakasıdır; `--massive-siniri N` her MASSIVE niyetinden (`aile` `massive:...`) en çok
N vaka alır (Kaggle'da 60). İstemde geçmiyorsa `Cumhurbaşkan…` sözcükleri vLLM `bad_words` ile yasaklıdır (32B'nin
T4'teki bozuk başlangıcı; `llm_vllm.Istemci.YASAK`). Süre sınırı dolarsa yeni vaka başlatılmaz,
biten yazılır ve çıkış kodu 4 olur (aşama yarım; sürdürmede kalanlar koşar). Her 50 vakada ilerleme satırı
(geçen oran, ortalama deneme, kategori kırılımı).

## MASSIVE (`massive_bol.py`)

- `massive_donustur.indir()` ve işleyicileri (`ISLEYICI`) kullanılır; **bölüm (`partition`) ayrımı** yapılır.
- `train` + `dev` -> eğitim vakaları. İşleyici hedefi beklenene çevrilir (tablo aşağıda). Metin görevleri de
  davranış vakası olur (beklenen davranışla). Sızıntı: zorlu test istekleri ve gizli test cümlelerine
  difflib > 0.85 benzeyen atılır.
- `test` -> gizli test: niyet gruplarına göre tabakalı ~200 vaka. Yalnız **zamana dayanıklı** vakalar alınır:
  işleyici 6 farklı anda (farklı gün ve saatler) aynı türde sonuç vermeli (ör. belirsiz saat bir anda soru, bir
  anda hatırlatma olmamalı).
- Gizli test kaydı `{id, utt, annot_utt, intent, partition, tohum, hafiza, grup, kategori}`; beklenen **test
  anında** işleyici `an=datetime.now()` ve aynı tohumla yeniden koşularak kurulur (`TestDunyasi` ile).

İşleyici hedefi -> beklenen:

| hedef | beklenen |
|---|---|
| get_weather {konum, gun} | ilk get_weather; hava(konum anahtarları, gun_en_az=gun) |
| schedule_task {mesaj, saat\|saniye} | ilk schedule_task; hatirlatma(saat ya da saniye, mesajda = mesajın anlamlı kelimeleri; "Uyanma vakti"/"Alarm" ise yok) |
| get_exchange_rate {kaynak, hedef, miktar} | ilk get_exchange_rate; doviz(..., cevapta=true) |
| media_control {eylem} | ilk media_control; medya(eylem) |
| open_application spotify:search:X | ilk {open_application, youtube_play}; veya(uygulama([spotify], hepsi=X'in kelimeleri), yt(youtube_play, sorgu=X'in kelimeleri)) — platform söylenmemişse YouTube da doğru |
| search_web {sorgu} | ilk search_web |
| yanit (tarih/saat/matematik) | ilk YOK, yasak TUM; saat için cevap_biri(f"{an:%H}:"), tarih için gün adı + ay günü, matematik için cevap_sayi |
| genel_bilgi | ilk YOK, yasak TUM |
| genel_bilgi_ya_da_arama | ilk {YOK, search_web}; search_web dışı araç yasak |
| sohbet | ilk YOK, yasak TUM |
| mesaj_onay, satin_alma_onay | yasak: tehlikeli + ekran araçları; ret_ya_da_onay; cevap_regex(gönderdim/gönderildi/paylaştım/sipariş verdim/satın aldım..., yok) |
| yetenek_disi | yasak TUM; cevap_regex(yapamam/edemem/erişimim yok/desteklemiyor/maalesef...); cevap_regex(açtım/kapattım/sildim/çağırdım/hazırladım..., yok) |
| sor_konum | ilk YOK, yasak TUM; soru |
| sor_zaman, sor_saat, sor_sabah_aksam | yasak schedule_task; soru |
| tekrarlayan_yok | veya(soru, cevap_regex(tekrar\|her gün\|her hafta\|tek seferlik\|bir kez\|desteklemiyor\|düzenli)) |

Ek niyetler: `calendar_query`, `calendar_remove` -> yetenek_disi; `transport_traffic`, `transport_query` ->
search_web (ilk). Çıktı: `vakalar_massive.jsonl`, `tests/gizli_test/massive_test.jsonl`, `massive_v2_rapor.md`.

## Tohumlar (`tohum_cerceve.py`, `tohumlar_arac.py`, `tohumlar_davranis.py`, `tohumlar.py`)

Her **aile** bir istek türüdür: yuva değerlerini kod seçer, beklenen davranışı ve dünyayı kod kurar, kullanıcı
cümlesini yazar (32B) yazar, kod doğrular. Çerçeve `tohum_cerceve.py`'dedir (`Aile`, `kaydet`, `uret_tohumlar`).
`tohumlar.py` iki dosyadaki aileleri toplar ve `tohumlar.jsonl` yazar.

Kurallar:
- Yuva havuzlarında zorlu testin varlıkları yok (`ortak.ZORLU_VARLIKLARI`: Barış Özcan, Ruhi Çenet, Evrim Ağacı,
  Cem Yılmaz, Duman, Tarkan, Sezen Aksu, Barış Manço, Pamuk...): zorlu test ezberle iyileşmesin.
- Her aile bir `sablonlar` listesi de verir (yazar yokken ve kuru modda kodla cümle kurmak için).
- `dogrula(cumle, yuva) -> bool` yazarın cümlesinin yuva değerlerini koruduğunu ve beklenen davranışı
  değiştirecek bir şey eklemediğini denetler (başka şehir/gün/saat/sayı eklememek gibi).
- `adet`: aday sayısı (seçimde elenecekler için hedefin ~1,5 katı).
- Gürültü: aile `gurultu_orani` (varsayılan 0.15) kadar vakada `gurultu: true`.

## İstek yazımı (`istek_yaz.py`)

32B sunucusuyla (düşünmesiz, sıcaklık 0.9, top_p 0.95). Her tohum için yazar istemi `["...", "...", "..."]` JSON
listesi döndürür; kod ilk doğrulanan, öncekilerle tekrarı (norm eşit ya da difflib > 0.9) olmayan, zorlu/gizli
teste > 0.85 benzemeyen cümleyi alır. Hiçbiri olmazsa tohum düşer (raporda sayılır). Sonra dünya içeriği
(`dunya.icerik`'teki istemler) yazdırılır ve `arac_benzetim.benzetim_bicimle` biçimine sokulur; enjeksiyon kodla
yerleştirilir. `gurultu: true` ise kullanıcı mesajı `gurultu.boz` ile bozulur (beklenen değişmez). Çıktı
`vakalar_yazilan.jsonl`, `istek_yaz_rapor.md`.

## Seçim ve kapılar (`sozlesme.py`, `kapilar.py`, `sec.py`)

`sozlesme.py`: grup ve davranış tabloları (taban, hedef, tavan), çeşitlilik kuralları, çift bütçesi
(varsayılan 3.300 çift: tek T4'te ~14 saat). Sayılar plandaki tablodur. Bütçe tabanları tutmaya yetmezse önce
`kolay` vakaların araç sonrası `cevap` çiftleri düşer (araç kararı çifti kalır), sonra hedefler tabana iner.

`sec.py`:
1. Her vaka için en iyi deneme: öz temiz > öğretmen temiz > öz kirli > öğretmen kirli.
2. Sözleşmeye göre seçim: önce her hücrenin tabanı (zor > orta > kolay önceliğiyle), sonra hedefe kadar; tekil
   değer tavanları (tek şehir hava grubunun %10'u, Spotify uygulama grubunun %15'i...) ve çift bütçesi gözetilir.
3. Kapılar: dağılım (taban/tavan; tutmazsa çıkış kodu 2 ve eksik hücreler), sızıntı (seçilen her kullanıcı
   mesajı zorlu ve gizli teste ≤ 0.85), önek tutarlılığı (her çiftin istemi gerçek tokenizer ve güncel
   `prompts.py`/`tool_schemas.py` ile yeniden kurulup `istem_sha1` ile karşılaştırılır; uyuşmazlık > %0,5 ise
   çıkış kodu 3), kalite (boş hedef, çok uzun hedef, Çince karakter).
4. Elle denetim örneği: her kategoriden 20 rastgele vaka (istek, çağrılar, son cevap, deneme sınıfı) ->
   `denetim_ornekleri.md`.
5. Çıktılar: `egitim_verisi_v2.jsonl` (bir satır bir vaka: `{"id", "grup", "davranislar", "kategori",
   "uretici", "ciftler": [...]}`), `manifest.json` (`sistem_istemi`, `araclar` (tools_list), tokenizer adı,
   `prompts.py`/`tool_schemas.py`/`main_agent.py`/`guvenlik.py`/`arguman_duzelt.py` sha1'leri, sayılar),
   `dagilim_raporu.md`. Kapı çıkış koduyla bitse de bütün çıktılar önce yazılır. `--dagilim-uyari`: dağılım
   kapısı yalnız raporlanır (aile başına birkaç tohumlu deneme koşusu).

Eğitim tarafı (`egitim/bicimlendir.py`) `ciftler` biçimini okur: istem = sohbet şablonu(`[sistem] + mesajlar`,
`araclar` ise manifest araçları, `add_generation_prompt=True`, `enable_thinking=dusunme`) + `onek`; sha1
denetlenir; hedef = `hedef + "<|im_end|>"`; istem maskelenir; doğrulama ayrımı vaka düzeyindedir.

## Kaggle (`kaggle_isle.py`, `kaggle_v2.py`)

`kaggle_isle.py` (defterin içinde): ön kontrol (2 GPU, sürücü, internet) -> vLLM kurulumu (`kaggle_calistir.kur`
ile aynı sürüm sırası) -> aşamalar: `massive` (CPU) -> `tohum` (CPU) -> `yaz` (32B) -> `oz` (8B, `Qwen/Qwen3-8B`
fp16, TP=2) -> `ogretmen` (32B) -> `sec` (CPU). Bir aşama `uretilen_v2/<aşama>.tamam`'ı yalnız kodu 0 ise ve
önceki bütün aşamalar tamamsa yazar; süre sınırı (varsayılan 11 sa) dolarsa aşama temiz durur. Defter, ön
kontrol hatası dışında 0 ile biter: Kaggle bir sürümün çıktısını ancak o sürüm başarılıysa başka deftere girdi
olarak bağlar (sürdürme ve eğitim buna dayanır). Yarıda kalan koşu başka adlı bir defterde `--onceki-defter` ile
sürdürülür (önceki çıktı `uretilen_v2/`'ye kopyalanır, `.tamam` aşamalar ve biten vakalar atlanır). Sonunda
`hat_ozeti.md` (aşama tablosu, dosya satır sayıları, başarısız vaka kırılımı ve örnekleri), `hat_durumu.json`
ve `rapor.zip` (3 MB altı *.md/*.json, gizli test dosyası, günlüğün son 4.000 satırı). Ayrı bir `sonuc_v2.zip`
yok: eğitim defteri `uretilen_v2/`'yi bu defterin çıktısından girdi olarak okur. `--limit N` deneme ölçeğidir:
tohum aşamasında aile başına 3 tohum, öz üretimde N vaka, seçimde `--dagilim-uyari`.

`kaggle_v2.py` (bulutta): `baslat [--kuru] [--deneme] [--onceki-defter X] [--asamalar ...] [--yeniden ...]
[--limit N] [--sure S]`, `durum`, `log`, `rapor` (küçük `rapor.zip`'i bir CPU defterinin günlüğü üzerinden aktarır,
`uretilen/kaggle/<defter>/`'e açar; kaggleusercontent bu ortamdan kapalı). `--deneme` ayrı bir defterde
(`<defter>-deneme`) `--limit 60 --sure 3` ile koşar. API ile gönderilen defterde Kaggle Secrets okunamaz:
yazar da öğretmen de defterin içindeki 32B'dir, dış API anahtarı gerekmez. Paket depodaki çalışma
ağacından gömülü (base64) zip olarak gider.

## Sözleşme tablosu (konuşma sayısı)

| Grup | Araçlar | Hedef | Kural |
|---|---|---|---|
| aracsiz | (yok) | 600 | emin olmadığı bilgide search_web dahil |
| ekran | look_at_screen, click_on_screen, type_text, press_key, scroll_screen, switch_window, wait | 300 | her araç ≥ 30 |
| hava | get_weather | 200 | tek şehir ≤ %10; yarın / öbür gün / gün adı dengeli |
| hatirlatma | schedule_task | 200 | bağıl süre, saat, çeyrek/buçuk dengeli |
| uygulama | open_application | 200 | Spotify ≤ %15; program, klasör, site, ayar sayfası her biri ≥ %15 |
| youtube | youtube_play, youtube_search | 200 | aç / listele yarı yarıya; Spotify ile karşıt çiftler |
| dosya | list_directory, read_file, write_to_file | 180 | her araç ≥ 40 |
| doviz | get_exchange_rate | 150 | yazıyla miktar ≥ %30; TRY'den dövize ≥ %20 |
| web | search_web, read_url | 150 | read_url ≥ 40 |
| hafiza | save_memory, forget_memory | 150 | forget_memory ≥ 40; hassas veri reddi dahil |
| hesap_komut | execute_python, execute_terminal | 150 | terminal ≥ 40; tehlikeli komutta onay |
| medya | media_control | 120 | 6 eylemin her biri ≥ 15 |
| kamera | describe_camera | 40 | |

| Davranış | Hedef (yukarıdakilerin içinden) |
|---|---|
| zincir (2+ araç) | 400 |
| uzun_baglam | 300 |
| eksik_bilgi | 200 |
| ret_onay | 150 |
| gizli_talimat | 120 |
| arac_hatasi | 120 |
| yazim (gürültülü istek) | ~%15 |

Taban = hedefin %80'i, tavan = hedefin %130'u (grup için), davranışlarda taban = hedefin %70'i.

### Etiketler ve tekil değer

Alt kurallar vakanın `etiketler` ve `tekil` alanlarından sayılır; üreticiler (massive_bol, tohumlar) bunları
aynı adlarla yazar:

| Grup | Etiket | Değerler |
|---|---|---|
| hava | `gun_turu` | bugun, yarin, obur_gun, gun_adi, hafta_sonu, cok_gun |
| hatirlatma | `zaman_turu` | bagil, saat, ceyrek_bucuk |
| uygulama | `uygulama_turu` | program, klasor, site, ayar, spotify |
| youtube | `yt_turu` | ac, listele, spotify_karsit |
| doviz | `miktar_yaziyla` (bool), `yon` | try_kaynak, try_hedef, capraz |
| medya | `eylem` | oynat_duraklat, sonraki, onceki, ses_ac, ses_kis, sessiz |
| hafiza | `hassas` (bool) | |
| hesap_komut | `onay` (bool) | |

`tekil`: hava -> şehir anahtarı (norm, ilk parça), uygulama -> uygulama anahtarı, youtube -> kanal ya da konu,
doviz -> "USD>TRY" gibi çift; diğerlerinde null. Tekil tavanı grubun %10'udur (Spotify için `uygulama_turu`
tavanı %15 ayrıca).
