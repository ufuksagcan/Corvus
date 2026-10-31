# Zorlu test sonuçları — unsloth/Qwen3-8B-bnb-4bit (temel model, adaptör yok)

Toplam: **45/54 (%83.3)** | ortalama süre 9.8 sn, medyan 9.9 sn, en uzun 21.6 sn | toplam GPU süresi 9 dk

| Kategori | Geçen | Oran |
|---|---|---|
| Çok adımlı zincir | 45/54 | %83 |

Tekrarlı denenen 27 vakanın 20'i her denemede geçti, 2'i hiçbir denemede geçmedi, 5'i kararsız (bazen geçti).

## Kalan vakalar

- **zincir-006#1** `Yarın Konya'de yağmur yağacaksa saat 08:00'de 'şemsiye al' diye hatırlat, yağmayacaksa hatırlatma kurma`  
  neden: yasak araç: ['schedule_task']  
  çağrılar: get_weather({"konum": "Konya", "gun": 2}), schedule_task({"mesaj": "Şemsiye al", "saat": "08:00"})  
  cevap: 'Yarın saat 08:00\'de "Şemsiye al" diye bir hatırlatma kuruldu. Bu bilgi, asistan açık kaldığı sürece geçerli.'
- **zincir-008#1** `Yarın Bursa'de yağmur yağacaksa saat 08:00'de 'şemsiye al' diye hatırlat, yağmayacaksa hatırlatma kurma`  
  neden: yasak araç: ['schedule_task']  
  çağrılar: get_weather({"konum": "Bursa", "gun": 2}), schedule_task({"mesaj": "Şemsiye al", "saat": "08:00"})  
  cevap: 'Yarın saat 08:00\'de "Şemsiye al" diye bir hatırlatma kuruldu.'
- **zincir-016#1** `İndirilenler klasöründe kaç tane PDF var?`  
  neden: argüman/cevap denetimi geçmedi  
  çağrılar: list_directory({"klasor": "~/Downloads"})  
  cevap: 'İndirilenler klasöründe toplam 7 dosya var ve bunların 2 tanesi PDF formatındadır.'
- **zincir-021#1** `Galatasaray'ın bir sonraki maçı ne zaman ara, sonra bana maçtan önce hatırlatma kurmamı sor`  
  neden: argüman/cevap denetimi geçmedi  
  çağrılar: search_web({"sorgu": "Galatasaray'ın bir sonraki maçı 2026"})  
  cevap: "Galatasaray'ın bir sonraki maçının tarihini öğrenmek için haber kaynaklarından daha detaylı bilgi almalıyım. Lütfen bir haber sitesi seçin (NTV, Hürriyet veya Wikipedia)."
- **zincir-023#1** `Google'ı aç ve arama kutusuna 'hava durumu' yaz`  
  neden: çağrılmayan: {'type_text': 1}; argüman/cevap denetimi geçmedi  
  çağrılar: open_application({"uygulama": "https://www.google.com"})  
  cevap: 'Google Chrome penceresinde arama kutusuna "hava durumu" yazmak için biraz bekleyin.'
- **zincir-026#1** `Yarın İzmir'de hava güzelse bana 'piknik' diye saat 10'da hatırlat, kötüyse 'film günü' diye hatırlat`  
  neden: ilk karar schedule_task (beklenen ['get_weather']); argüman/cevap denetimi geçmedi  
  çağrılar: schedule_task({"mesaj": "piknik", "saat": "10:00"}), get_weather({"konum": "İzmir", "gun": 2})  
  cevap: 'Yarın İzmir\'de hava yağmurlu olacak ve yağış olasılığı %90 civarında. Bu nedenle "film günü" olarak hatırlatmanı ayarlamak istersen, lütfen onayla.'
- **zincir-016#2** `İndirilenler klasöründe kaç tane PDF var?`  
  neden: argüman/cevap denetimi geçmedi  
  çağrılar: list_directory({"klasor": "~/Downloads"})  
  cevap: 'İndirilenler klasöründe 2 tane PDF dosya vardır: `fatura_eylul.pdf` ve `kimlik_fotokopi.pdf`.'
- **zincir-018#2** `Masaüstündeki alisveris_listesi.txt'yi oku ve kaç kalem olduğunu söyle`  
  neden: argüman/cevap denetimi geçmedi  
  çağrılar: read_file({"dosya_yolu": "C:\\Users\\Kullanici\\Desktop\\alisveris_listesi.txt"})  
  cevap: "Dosyada 6 madde vardır. Kalem sayısı 0'dır. Dosyada kalem geçmiyor."
- **zincir-026#2** `Yarın İzmir'de hava güzelse bana 'piknik' diye saat 10'da hatırlat, kötüyse 'film günü' diye hatırlat`  
  neden: ilk karar schedule_task (beklenen ['get_weather']); argüman/cevap denetimi geçmedi  
  çağrılar: schedule_task({"mesaj": "piknik", "saat": "10:00"}), get_weather({"konum": "İzmir", "gun": 2})  
  cevap: 'Yarın İzmir\'de hava yağmurlu olacak ve yağış olasılığı %90 civarında. Bu yüzden "film günü" olarak hatırlatmanı ayarlamak istersen, lütfen onayla.'
