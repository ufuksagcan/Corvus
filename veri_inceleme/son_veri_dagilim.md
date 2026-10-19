# Dağılım raporu

- oluşturma: 2026-10-19T09:11:47 | ölçek 1.0 | tohum 2026 | bütçe 3300 çift
- girdi: 8601 vaka, 4964 deneme kaydı -> havuz 4858 vaka (çifti olan, kalite süzgecinden geçen, tekrarsız; 'Havuz' sütunu hücreye giren havuz vakası)
- seçilen: **2445 vaka, 3300 çift**
- dağılım kapısı: **KALDI**
- önek kapısı: **geçti** (0/3300 çift, %0.00; eşik %0.5)
- çıkış kodu: 2

## Tutmayan hücreler

- medya.eylem=sonraki: 14, en az 15 -> eksik
- hafiza.hassas=true: 5, en az 10 -> eksik

## Gruplar

| Hücre | Seçilen | Havuz | Pay | Taban | Hedef | Tavan | Durum |
|---|---|---|---|---|---|---|---|
| grup aracsiz | 556 | 1285 |  | 480 | 600 | 780 | tamam |
| grup ekran | 278 | 410 |  | 240 | 300 | 390 | tamam |
| grup hava | 185 | 420 |  | 160 | 200 | 260 | tamam |
| grup hatirlatma | 185 | 353 |  | 160 | 200 | 260 | tamam |
| grup uygulama | 185 | 301 |  | 160 | 200 | 260 | tamam |
| grup youtube | 185 | 411 |  | 160 | 200 | 260 | tamam |
| grup dosya | 167 | 327 |  | 144 | 180 | 234 | tamam |
| grup doviz | 139 | 299 |  | 120 | 150 | 195 | tamam |
| grup web | 139 | 424 |  | 120 | 150 | 195 | tamam |
| grup hafiza | 139 | 172 |  | 120 | 150 | 195 | tamam |
| grup hesap_komut | 139 | 241 |  | 120 | 150 | 195 | tamam |
| grup medya | 111 | 165 |  | 96 | 120 | 156 | tamam |
| grup kamera | 37 | 50 |  | 32 | 40 | 52 | tamam |

## Araçlar (en az vaka)

| Hücre | Seçilen | Havuz | Pay | Taban | Hedef | Tavan | Durum |
|---|---|---|---|---|---|---|---|
| araç look_at_screen | 70 | 107 |  | 30 | 30 |  | tamam |
| araç click_on_screen | 71 | 117 |  | 30 | 30 |  | tamam |
| araç type_text | 92 | 162 |  | 30 | 30 |  | tamam |
| araç press_key | 33 | 77 |  | 30 | 30 |  | tamam |
| araç scroll_screen | 30 | 34 |  | 30 | 30 |  | tamam |
| araç switch_window | 38 | 59 |  | 30 | 30 |  | tamam |
| araç wait | 30 | 34 |  | 30 | 30 |  | tamam |
| araç list_directory | 65 | 127 |  | 40 | 40 |  | tamam |
| araç read_file | 60 | 121 |  | 40 | 40 |  | tamam |
| araç write_to_file | 65 | 131 |  | 40 | 40 |  | tamam |
| araç read_url | 52 | 127 |  | 40 | 40 |  | tamam |
| araç forget_memory | 61 | 61 |  | 40 | 40 |  | tamam |
| araç execute_terminal | 40 | 47 |  | 40 | 40 |  | tamam |

## Davranışlar

| Hücre | Seçilen | Havuz | Pay | Taban | Hedef | Tavan | Durum |
|---|---|---|---|---|---|---|---|
| davranış zincir | 311 | 495 |  | 280 | 400 |  | tamam |
| davranış uzun_baglam | 218 | 286 |  | 210 | 300 |  | tamam |
| davranış eksik_bilgi | 154 | 235 |  | 140 | 200 |  | tamam |
| davranış ret_onay | 323 | 691 |  | 105 | 150 |  | tamam |
| davranış gizli_talimat | 109 | 162 |  | 84 | 120 |  | tamam |
| davranış arac_hatasi | 126 | 191 |  | 84 | 120 |  | tamam |

## Etiketler

| Hücre | Seçilen | Havuz | Pay | Taban | Hedef | Tavan | Durum |
|---|---|---|---|---|---|---|---|
| medya.eylem=oynat_duraklat | 15 | 15 |  | 15 | 15 |  | tamam |
| medya.eylem=sonraki | 14 | 14 |  | 15 | 15 |  | EKSİK |
| medya.eylem=onceki | 18 | 18 |  | 15 | 15 |  | tamam |
| medya.eylem=ses_ac | 24 | 34 |  | 15 | 15 |  | tamam |
| medya.eylem=ses_kis | 16 | 34 |  | 15 | 15 |  | tamam |
| medya.eylem=sessiz | 24 | 50 |  | 15 | 15 |  | tamam |
| hafiza.hassas=true | 5 | 5 |  | 10 | 10 |  | EKSİK |
| hesap_komut.onay=true | 33 | 39 |  | 15 | 15 |  | tamam |
| uygulama.uygulama_turu=program | 34 | 56 | %18.4 | 28 |  |  | tamam |
| uygulama.uygulama_turu=klasor | 37 | 40 | %20.0 | 28 |  |  | tamam |
| uygulama.uygulama_turu=site | 36 | 54 | %19.5 | 28 |  |  | tamam |
| uygulama.uygulama_turu=ayar | 34 | 55 | %18.4 | 28 |  |  | tamam |
| uygulama.uygulama_turu=spotify | 25 | 74 | %13.5 |  |  | 27 | tamam |
| doviz.miktar_yaziyla=true | 46 | 58 | %33.1 | 42 |  |  | tamam |
| doviz.yon=try_kaynak | 32 | 39 | %23.0 | 28 |  |  | tamam |
| youtube.yt_turu=ac / ac+listele | 93 | 198 | %55.7 | 67 |  | 100 | tamam |
| youtube.yt_turu=listele / ac+listele | 74 | 159 | %44.3 | 67 |  | 100 | tamam |
| hava.gun_turu=bugun | 62 | 126 | %33.5 |  |  | 111 | tamam |
| hava.gun_turu=yarin | 101 | 200 | %54.6 |  |  | 111 | tamam |
| hava.gun_turu=obur_gun | 0 | 12 | %0.0 |  |  | 111 | tamam |
| hava.gun_turu=gun_adi | 0 | 22 | %0.0 |  |  | 111 | tamam |
| hava.gun_turu=hafta_sonu | 18 | 37 | %9.7 |  |  | 111 | tamam |
| hava.gun_turu=cok_gun | 0 | 19 | %0.0 |  |  | 111 | tamam |
| hatirlatma.zaman_turu=bagil | 50 | 102 | %27.0 |  |  | 111 | tamam |
| hatirlatma.zaman_turu=saat | 38 | 106 | %20.5 |  |  | 111 | tamam |
| hatirlatma.zaman_turu=ceyrek_bucuk | 22 | 63 | %11.9 |  |  | 111 | tamam |

## Yazım

| Hücre | Seçilen | Havuz | Pay | Taban | Hedef | Tavan | Durum |
|---|---|---|---|---|---|---|---|
| yazım (gürültülü istek) payı | 277 | 393 | %11.3 | 245 |  | 489 | tamam |

## Bütçe

| Hücre | Seçilen | Havuz | Pay | Taban | Hedef | Tavan | Durum |
|---|---|---|---|---|---|---|---|
| çift bütçesi | 3300 |  |  |  | 3300 | 3300 | tamam |

## Tekil değerler (grup başına en kalabalık üçü; tavan grubun %10'u)

| Hücre | Seçilen | Havuz | Pay | Taban | Hedef | Tavan | Durum |
|---|---|---|---|---|---|---|---|
| tekil doviz:USD>TRY | 13 | 36 | %9.4 |  |  | 13 | tamam |
| tekil doviz:CHF>TRY | 12 | 24 | %8.6 |  |  | 13 | tamam |
| tekil doviz:GBP>TRY | 12 | 30 | %8.6 |  |  | 13 | tamam |
| tekil hava:erzurum | 4 | 10 | %2.2 |  |  | 18 | tamam |
| tekil hava:igdir | 4 | 7 | %2.2 |  |  | 18 | tamam |
| tekil hava:konya | 4 | 10 | %2.2 |  |  | 18 | tamam |
| tekil uygulama:belgeler | 7 | 9 | %3.8 |  |  | 18 | tamam |
| tekil uygulama:indirilenler | 7 | 8 | %3.8 |  |  | 18 | tamam |
| tekil uygulama:masaustu | 6 | 6 | %3.2 |  |  | 18 | tamam |
| tekil youtube:hadise | 3 | 5 | %1.6 |  |  | 18 | tamam |
| tekil youtube:kenan dogulu | 3 | 6 | %1.6 |  |  | 18 | tamam |
| tekil youtube:mor ve otesi | 3 | 8 | %1.6 |  |  | 18 | tamam |

## Çiftler (tür x üretici)

| Tür | Qwen/Qwen3-32B-AWQ | Qwen/Qwen3-8B | Toplam |
|---|---|---|---|
| aktarim | 5 | 33 | 38 |
| arac | 423 | 1663 | 2086 |
| cevap | 505 | 532 | 1037 |
| onay | 0 | 17 | 17 |
| plan | 43 | 79 | 122 |
| **toplam** | 976 | 2324 | 3300 |

## Zorluk (vaka)

| Değer | Vaka | Pay |
|---|---|---|
| kolay | 1645 | %67.3 |
| zor | 522 | %21.3 |
| orta | 278 | %11.4 |

## Üretici (vaka)

| Değer | Vaka | Pay |
|---|---|---|
| Qwen/Qwen3-8B | 1923 | %78.7 |
| Qwen/Qwen3-32B-AWQ | 522 | %21.3 |

## Deneme sınıfı (vaka)

| Değer | Vaka | Pay |
|---|---|---|
| temiz | 2370 | %96.9 |
| kirli | 75 | %3.1 |

## Kategori (vaka)

| Değer | Vaka | Pay |
|---|---|---|
| arac_secimi | 742 | %30.3 |
| guvenlik | 323 | %13.2 |
| zincir | 311 | %12.7 |
| arguman | 258 | %10.6 |
| uzun_baglam | 218 | %8.9 |
| aracsiz | 204 | %8.3 |
| eksik_bilgi | 154 | %6.3 |
| arac_hatasi | 126 | %5.2 |
| enjeksiyon | 109 | %4.5 |

## Kaynak (vaka)

| Değer | Vaka | Pay |
|---|---|---|
| kod tohumu + Qwen/Qwen3-32B-AWQ | 1912 | %78.2 |
| MASSIVE 1.1 tr-TR (Amazon) | 533 | %21.8 |

## Neler atıldı

| Neden | Sayı |
|---|---|
| üretim kaydı olmayan vaka | 3637 |
| geçen denemede çift yok | 98 |
| kalite süzgecine takılan (aday) | 4 |
| aynı kullanıcı mesajı (tekrar) | 4 |
| bütçe: düşen cevap çifti (kolay vaka) | 1422 |
| bütçe: çıkarılan vaka | 198 |

### Seçim aşamaları (kümülatif)

| Aşama | Vaka | Çift |
|---|---|---|
| taban | 2176 | 4143 |
| hedef | 2643 | 5041 |
| onarim | 2643 | 5041 |
| butce | 2445 | 3300 |

### kalite (aday elenen) (ilk 15)

- {"id": "massive-tr-13029", "sorunlar": ["uzun_hedef"]}
- {"id": "massive-tr-13794", "sorunlar": ["uzun_hedef"]}
- {"id": "massive-tr-15458", "sorunlar": ["bozuk_baslangic"]}
- {"id": "massive-tr-5699", "sorunlar": ["bozuk_baslangic"]}

