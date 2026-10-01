# MASSIVE tr-TR dönüşüm raporu

Kesin hedefli örnek: **1342** | cevap metni yazılacak örnek: **1760**

## Kesin hedefli örnekler: kategori
| Kategori | Adet |
|---|---|
| arguman | 799 |
| arac_secimi | 343 |
| aracsiz | 104 |
| uzun_baglam | 96 |

## Kesin hedefli örnekler: araç
| Araç | Adet |
|---|---|
| open_application | 286 |
| get_weather | 279 |
| search_web | 250 |
| schedule_task | 237 |
| (araçsız cevap) | 104 |
| media_control | 93 |
| get_exchange_rate | 93 |

## Metni yazılacak örnekler: görev
| Görev | Adet |
|---|---|
| genel_bilgi_ya_da_arama | 300 |
| genel_bilgi | 250 |
| sohbet | 250 |
| yetenek_disi | 200 |
| sor_zaman | 150 |
| mesaj_onay | 150 |
| sor_konum | 150 |
| sor_saat | 100 |
| satin_alma_onay | 80 |
| sor_sabah_aksam | 70 |
| tekrarlayan_yok | 60 |

## Niyet başına alınan / elenen
| Niyet | Alınan | Elenen (en sık neden) |
|---|---|---|
| alarm_query | 14 | 169 (metin görevi sınırı doldu: 165, tekrar cümle: 4) |
| alarm_remove | 13 | 100 (metin görevi sınırı doldu: 95, tekrar cümle: 5) |
| alarm_set | 167 | 87 (metin görevi sınırı doldu: 26, zaman çözülemedi ya da geçmişte: 22, tekrar cümle: 15) |
| audio_volume_down | 15 | 56 (tekrar cümle: 18, asistanın kendi sesi (medya değil): 14, ses isteği değil ya da süreli: 9) |
| audio_volume_mute | 52 | 105 (ses isteği değil ya da süreli: 55, tekrar cümle: 32, asistanın kendi sesi (medya değil): 9) |
| audio_volume_up | 26 | 109 (asistanın kendi sesi (medya değil): 31, ses isteği değil ya da süreli: 25, tekrar cümle: 22) |
| calendar_set | 450 | 700 (metin görevi sınırı doldu: 406, erteleme/iptal/sorgu/'önce' (araç desteklemiyor): 97, zaman çözülemedi ya da geçmişte: 80) |
| cooking_recipe | 96 | 224 (metin görevi sınırı doldu: 221, tekrar cümle: 3) |
| datetime_query | 81 | 421 (başka gün/saat dilimi (hesap gerekir): 306, tekrar cümle: 76, soru türü belirsiz: 37) |
| email_query | 75 | 535 (metin görevi sınırı doldu: 512, tekrar cümle: 19, değerlendiriciler niyeti yanlış buldu: 4) |
| email_sendemail | 85 | 446 (metin görevi sınırı doldu: 429, değerlendiriciler niyeti yanlış buldu: 11, tekrar cümle: 6) |
| general_greet | 9 | 19 (metin görevi sınırı doldu: 11, tekrar cümle: 6, zorlu testteki bir isteğe çok benziyor: 2) |
| general_joke | 19 | 87 (metin görevi sınırı doldu: 73, zorlu testteki bir isteğe çok benziyor: 9, tekrar cümle: 5) |
| general_quirky | 222 | 607 (metin görevi sınırı doldu: 584, tekrar cümle: 22, değerlendiriciler niyeti yanlış buldu: 1) |
| iot_cleaning | 15 | 123 (metin görevi sınırı doldu: 88, tekrar cümle: 34, değerlendiriciler niyeti yanlış buldu: 1) |
| iot_coffee | 24 | 150 (metin görevi sınırı doldu: 124, tekrar cümle: 26) |
| iot_hue_lightoff | 21 | 192 (metin görevi sınırı doldu: 131, tekrar cümle: 61) |
| iot_hue_lighton | 5 | 25 (metin görevi sınırı doldu: 21, tekrar cümle: 4) |
| iot_wemo_off | 8 | 67 (metin görevi sınırı doldu: 44, tekrar cümle: 23) |
| iot_wemo_on | 5 | 60 (metin görevi sınırı doldu: 51, tekrar cümle: 9) |
| news_query | 184 | 525 (arama sınırı doldu: 498, tekrar cümle: 17, çok kısa: 6) |
| play_music | 286 | 652 (şarkı/sanatçı yok: 551, ekli ad (eki ayıklanamadı): 33, tekrar cümle: 31) |
| qa_currency | 108 | 105 (para birimi çözülemedi/kripto/tekrarlı: 44, 'karşı' yönü belirsiz: 28, metin görevi sınırı doldu: 28) |
| qa_definition | 111 | 268 (metin görevi sınırı doldu: 264, tekrar cümle: 4) |
| qa_factoid | 300 | 475 (metin görevi sınırı doldu: 444, tekrar cümle: 25, değerlendiriciler niyeti yanlış buldu: 4) |
| qa_maths | 23 | 93 (iki sayılı işlem değil: 71, sayı çözülemedi: 16, kesirli sonuç: 2) |
| qa_stock | 66 | 136 (arama sınırı doldu: 133, tekrar cümle: 2, çok kısa: 1) |
| recommendation_movies | 28 | 74 (metin görevi sınırı doldu: 73, tekrar cümle: 1) |
| social_post | 65 | 349 (metin görevi sınırı doldu: 348, değerlendiriciler niyeti yanlış buldu: 1) |
| takeaway_order | 39 | 138 (metin görevi sınırı doldu: 135, zorlu testteki bir isteğe çok benziyor: 2, tekrar cümle: 1) |
| transport_taxi | 20 | 130 (metin görevi sınırı doldu: 124, tekrar cümle: 6) |
| transport_ticket | 41 | 146 (metin görevi sınırı doldu: 142, tekrar cümle: 4) |
| weather_query | 429 | 426 (tarih çözülemedi ya da 7 günden ileri: 110, tekrar cümle: 83, hava sözcüğü yok: 83) |
