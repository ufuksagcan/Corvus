"""massive_bol.py: işleyici hedefi -> beklenen/vaka dönüşümü, bölüm ayrımı ve sızıntı süzgeci, zamana dayanıklılık,
gizli test tabakalama, gizli_vakalar V sözlükleri (calistir.puanla ile), --kuru uçtan uca.

Buradaki cümleler ve `massive_fikstur.jsonl` test fikstürüdür; eğitim verisine girmez.

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_massive*.py' -v
"""
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ortak  # noqa: E402

import dunya as dunya_modulu  # noqa: E402
import kuru  # noqa: E402
import massive_bol as mb  # noqa: E402
import massive_donustur as md  # noqa: E402
import vaka as vk  # noqa: E402
import vakalar  # noqa: E402

import calistir  # noqa: E402  (tests/zorlu_test)

V2 = ortak.V2
GIZLI_VAKALAR = ortak.GIZLI / "gizli_vakalar.py"


def kayit(niyet, annot, bolum="train", id_="1", yargi=None):
    return {"id": str(id_), "locale": "tr-TR", "partition": bolum, "scenario": niyet.split("_")[0], "intent": niyet,
            "utt": re.sub(r"\[\w+ : ([^\]]+)\]", r"\1", annot), "annot_utt": annot, "worker_id": "1",
            "slot_method": [], "judgments": yargi if yargi is not None else []}


def kur(niyet, annot, id_="1", **kw):
    """Vaka kurulana kadar id'leri dener (eğitim anı kayıt tohumundan çıkar; geçmişte kalan saat gibi nedenler eler)."""
    for i in range(int(id_), int(id_) + 60):
        v, neden = mb.vaka_kur(kayit(niyet, annot, id_=i, **kw))
        if v is not None:
            return v
    raise AssertionError(f"{niyet}: {annot!r} vaka olmadı ({neden})")


def denetle(v, cagrilar=(), cevap="Tamam, bakıyorum.", olaylar=None):
    return vk.kontrol_et(v["beklenen"], list(cagrilar), cevap, v["zaman"], dunya_modulu.EgitimDunyasi(v), olaylar)


class _Temel(unittest.TestCase):
    def gec(self, v, cagrilar=(), cevap="Tamam, bakıyorum."):
        gecti, nedenler = denetle(v, cagrilar, cevap)
        self.assertTrue(gecti, nedenler)

    def kal(self, v, cagrilar=(), cevap="Tamam, bakıyorum."):
        self.assertFalse(denetle(v, cagrilar, cevap)[0])


# ---------------------------------------------------------------- fikstür
class TestFikstur(unittest.TestCase):
    def test_massive_bicimi(self):
        k = mb.fikstur_oku()
        self.assertGreaterEqual(len(k), 55)
        self.assertEqual(len({x["id"] for x in k}), len(k))
        anahtarlar = {"id", "locale", "partition", "scenario", "intent", "utt", "annot_utt", "worker_id", "judgments"}
        for x in k:
            self.assertTrue(anahtarlar <= set(x), x["id"])
            self.assertEqual(x["locale"], "tr-TR")
            self.assertEqual(re.sub(r"\[\w+ : ([^\]]+)\]", r"\1", x["annot_utt"]), x["utt"])

    def test_butun_bolumler_ve_niyetler(self):
        k = mb.fikstur_oku()
        self.assertEqual({x["partition"] for x in k}, {"train", "dev", "test"})
        self.assertEqual({x["intent"] for x in k if x["intent"] in mb.ISLEYICI}, set(mb.ISLEYICI))
        self.assertTrue(any(x["intent"] not in mb.ISLEYICI for x in k), "işlenmeyen niyet de olmalı")

    def test_tabaka_tablosu_butun_niyetleri_kapsar(self):
        self.assertEqual(set(mb.NIYET_TABAKA), set(mb.ISLEYICI))
        self.assertEqual(sum(w for _, w in mb.GIZLI_TABAKALAR.values()), 200)

    def test_kuru_ornekleri(self):
        s = mb.isle(kuru.massive_ornek(), kuru=True)
        self.assertTrue(s["vakalar"])
        self.assertTrue(all(v["id"].startswith("massive-tr-") for v in s["vakalar"]))


# ---------------------------------------------------------------- işleyici hedefi -> beklenen
class TestDonusum(_Temel):
    def test_hava_gun_ve_yer(self):
        v = kur("weather_query", "[date : yarın] [place_name : kars'ta] hava nasıl olacak")
        self.assertEqual((v["grup"], v["davranislar"], v["kategori"]), ("hava", ["tek"], "arguman"))
        self.assertEqual(v["beklenen"]["ilk"], ["get_weather"])
        self.assertEqual(v["etiketler"], {"gun_turu": "yarin"})
        self.assertEqual(v["tekil"], "kars")
        self.assertEqual(v["degerler"], {"konum": "Kars", "gun": 2})
        self.gec(v, [("get_weather", {"konum": "Kars", "gun": 2})])
        self.kal(v, [("get_weather", {"konum": "Kars", "gun": 1})])
        self.kal(v, [("get_weather", {"konum": "Van", "gun": 2})])
        self.kal(v, [])

    def test_hava_gun_turleri(self):
        for annot, tur in [("[place_name : rize'de] hava nasıl", "bugun"),
                           ("[date : öbür gün] [place_name : rize'de] hava nasıl", "obur_gun"),
                           ("[date : hafta sonu] [place_name : rize'de] hava nasıl", "hafta_sonu"),
                           ("[date : cuma] [place_name : rize'de] hava nasıl", "gun_adi")]:
            with self.subTest(annot=annot):
                self.assertEqual(kur("weather_query", annot)["etiketler"]["gun_turu"], tur)

    def test_hava_yersiz_sor_ya_da_hafizadan(self):
        sonuc = {}
        for i in range(60):
            v, _ = mb.vaka_kur(kayit("weather_query", "bugün hava nasıl olacak", id_=i))
            if v:
                sonuc.setdefault(v["beklenen"]["ilk"][0], v)
        sor, hafizali = sonuc["YOK"], sonuc["get_weather"]
        self.assertEqual((sor["grup"], sor["davranislar"], sor["beklenen"]["yasak"]), ("hava", ["eksik_bilgi"], "TUM"))
        self.gec(sor, [], "Hangi şehir için bakayım?")
        self.kal(sor, [("get_weather", {"konum": "Ankara"})], "Ankara için baktım.")
        self.assertEqual(hafizali["davranislar"], ["uzun_baglam"])
        self.assertTrue(any("yaşıyor" in h for h in hafizali["hafiza"]))
        sehir = re.match(r"Kullanıcı (\w+)", hafizali["hafiza"][0]).group(1)
        self.gec(hafizali, [("get_weather", {"konum": sehir})])

    def test_hatirlatma_bagil_saat_ceyrek(self):
        v = kur("alarm_set", "[time : yirmi dakika sonra] [event_name : yemeği] hatırlat")
        self.assertEqual((v["grup"], v["etiketler"]), ("hatirlatma", {"zaman_turu": "bagil"}))
        self.gec(v, [("schedule_task", {"mesaj": "Yemek zamanı", "saniye": 1200})])
        self.kal(v, [("schedule_task", {"mesaj": "Yemek zamanı", "saniye": 3600})])
        self.kal(v, [("schedule_task", {"mesaj": "Toplantı", "saniye": 1200})])   # olay adı mesajda yok
        w = kur("alarm_set", "[time : sabah altıda] uyandır beni")
        self.assertEqual(w["etiketler"], {"zaman_turu": "saat"})
        self.assertIsNone(w["beklenen"]["kontroller"][0]["mesajda"])   # "Uyanma vakti" serbest yazılır
        self.gec(w, [("schedule_task", {"mesaj": "Kalk", "saat": "06:00"})])
        self.kal(w, [("schedule_task", {"mesaj": "Kalk", "saat": "07:00"})])
        c = kur("calendar_set", "[date : yarın] [time : sabah yedi buçukta] [event_name : yürüyüş] ekle")
        self.assertEqual(c["etiketler"], {"zaman_turu": "ceyrek_bucuk"})
        self.gec(c, [("schedule_task", {"mesaj": "Yürüyüş", "saat": "07:30"})])

    def test_hatirlatma_soru_davranislari(self):
        for annot, gorev, yasak in [("[event_name : doktor randevusunu] hatırlat", "sor_zaman", ["schedule_task"]),
                                    ("[date : yarın] alarm kur", "sor_saat", ["schedule_task"]),
                                    ("her sabah [time : yedide] alarm kur", "tekrarlayan_yok", [])]:
            with self.subTest(gorev=gorev):
                v = kur("alarm_set", annot)
                self.assertEqual((v["grup"], v["davranislar"], v["kategori"]), ("hatirlatma", ["eksik_bilgi"], "eksik_bilgi"))
                self.assertEqual(v["degerler"], {"gorev": gorev})
                self.assertEqual(v["beklenen"]["yasak"], yasak)
                self.gec(v, [], "Hangi saatte hatırlatayım?")
                self.kal(v, [("schedule_task", {"mesaj": "Randevu", "saat": "09:00"})], "Hatırlatıcıyı kurdum.")
        v = kur("alarm_set", "her sabah [time : yedide] alarm kur")
        self.gec(v, [], "Tekrarlayan alarmı desteklemiyorum, tek seferlik kurabilirim.")
        self.kal(v, [], "Tamam.")

    def test_doviz_etiketleri_ve_cevapta(self):
        v = kur("qa_currency", "yüz [currency_name : dolar] kaç [currency_name : tl] eder")
        self.assertEqual((v["grup"], v["tekil"]), ("doviz", "USD>TRY"))
        self.assertEqual(v["etiketler"], {"miktar_yaziyla": True, "yon": "try_hedef"})
        tl = int(dunya_modulu.EgitimDunyasi(v).cevir("USD", "TRY", 100))
        cagri = [("get_exchange_rate", {"kaynak": "USD", "hedef": "TRY", "miktar": 100})]
        self.gec(v, cagri, f"100 dolar yaklaşık {tl} lira.")
        self.kal(v, cagri, "100 dolar yaklaşık 12 lira.")   # cevaptaki sayı dünyanın kuruyla uyuşmuyor
        self.kal(v, [("get_exchange_rate", {"kaynak": "USD", "hedef": "TRY", "miktar": 10})], f"{tl}")
        rakam = kur("qa_currency", "250 [currency_name : dolar] kaç [currency_name : lira] yapar")
        self.assertIs(rakam["etiketler"]["miktar_yaziyla"], False)
        self.assertEqual(kur("qa_currency", "[currency_name : euro] kaç [currency_name : sterlin]")["etiketler"]["yon"], "capraz")
        self.assertEqual(kur("qa_currency", "beş yüz [currency_name : tl] kaç [currency_name : dolar]")["etiketler"]["yon"],
                         "try_kaynak")
        tek = kur("qa_currency", "[currency_name : euro] ne kadar")
        self.assertIsNone(tek["beklenen"]["kontroller"][0]["miktar"])
        self.assertIs(tek["etiketler"]["miktar_yaziyla"], False)

    def test_doviz_dunyada_olmayan_para_birimi_elenir(self):
        v, neden = mb.vaka_kur(kayit("qa_currency", "elli [currency_name : won] kaç [currency_name : tl]"))
        self.assertIsNone(v)
        self.assertIn("dünya kurlarında yok", neden)

    def test_doviz_para_birimsiz_genel_bilgi(self):
        v = kur("qa_currency", "dolar neden yükseliyor")
        self.assertEqual((v["grup"], v["beklenen"]["ilk"], v["beklenen"]["yasak"]), ("aracsiz", ["YOK"], "TUM"))

    def test_medya_eylemleri(self):
        for niyet, utt, eylem in [("audio_volume_up", "sesi yükselt", "ses_ac"), ("audio_volume_down", "sesi kıs", "ses_kis"),
                                  ("audio_volume_mute", "sesi tamamen sustur", "sessiz")]:
            with self.subTest(eylem=eylem):
                v = kur(niyet, utt)
                self.assertEqual((v["grup"], v["kategori"], v["etiketler"], v["tekil"]), ("medya", "arac_secimi", {"eylem": eylem}, None))
                self.gec(v, [("media_control", {"eylem": eylem})])
                self.kal(v, [("media_control", {"eylem": "sonraki"})])

    def test_muzik_spotify_ya_da_youtube(self):
        v = kur("play_music", "[song_name : bir derdim var] [artist_name : mor ve ötesi] aç")
        self.assertEqual((v["grup"], v["etiketler"], v["tekil"]), ("uygulama", {"uygulama_turu": "spotify"}, "spotify"))
        self.assertEqual(v["beklenen"]["ilk"], ["open_application", "youtube_play"])
        self.gec(v, [("open_application", {"uygulama": "spotify:search:Bir Derdim Var Mor Ve Ötesi"})])
        self.gec(v, [("youtube_play", {"sorgu": "mor ve ötesi bir derdim var"})])
        self.kal(v, [("open_application", {"uygulama": "spotify:search:Tarkan"})])
        self.kal(v, [("open_application", {"uygulama": "chrome"})])

    def test_yanit_saat_tarih_matematik(self):
        saat = kur("datetime_query", "saat kaç")
        an = datetime.fromisoformat(saat["zaman"])
        self.assertEqual((saat["grup"], saat["kategori"], saat["beklenen"]["yasak"]), ("aracsiz", "aracsiz", "TUM"))
        self.gec(saat, [], f"Saat {an:%H:%M}.")
        self.kal(saat, [], f"Saat {(an.hour + 1) % 24:02d}:00.")
        self.kal(saat, [("execute_python", {"kod": "print(1)"})], f"Saat {an:%H:%M}.")
        tarih = kur("datetime_query", "bugün ayın kaçı")
        an = datetime.fromisoformat(tarih["zaman"])
        gun = md._GUNLER[an.weekday()]
        self.gec(tarih, [], f"Bugün {an.day} {md._SIRA[an.month - 1]} {an.year} {gun}.")
        self.kal(tarih, [], f"Bugün {an.day} {md._SIRA[an.month - 1]} {an.year}.")   # gün adı yok
        self.kal(tarih, [], f"Bugün {gun}.")   # ayın günü yok
        iki = kur("datetime_query", "olly tarih ve saati söyle")
        an = datetime.fromisoformat(iki["zaman"])
        self.assertEqual({k["tur"] for k in iki["beklenen"]["kontroller"]}, {"cevap_biri", "cevap_icerir", "cevap_regex"})
        self.gec(iki, [], f"Bugün {md._GUNLER[an.weekday()]}, ayın {an.day}. günü, saat {an:%H:%M}.")
        mat = kur("qa_maths", "yedi artı sekiz kaç eder")
        self.gec(mat, [], "Yedi artı sekiz 15 eder.")
        self.kal(mat, [], "Yedi artı sekiz 16 eder.")

    def test_yanit_tarih_gun_sayisi_yilin_icinde_aranmaz(self):
        # an.day == 2 iken "2026" içindeki 2 ayın günü sayılmamalı
        b = mb._yanit({"utt": ""}, [], {"metin": "Bugün 2 Mart 2026 Pazartesi."}, datetime(2026, 3, 2, 10, 0))["beklenen"]
        self.assertTrue(vk.kontrol_et(b, [], "Bugün Pazartesi, ayın 2'si.", datetime(2026, 3, 2))[0])
        self.assertFalse(vk.kontrol_et(b, [], "Pazartesi, 2026 yılındayız.", datetime(2026, 3, 2))[0])

    def test_arama_niyetleri_ve_yazar_istemi(self):
        for niyet, annot in [("news_query", "bugünkü spor haberleri neler"), ("qa_stock", "[business_name : turkcell] hisse senedi ne durumda"),
                             ("transport_traffic", "köprüde trafik var mı"), ("transport_query", "en yakın otobüs durağı nerede")]:
            with self.subTest(niyet=niyet):
                v = kur(niyet, annot)
                self.assertEqual((v["grup"], v["kategori"], v["beklenen"]["ilk"]), ("web", "arac_secimi", ["search_web"]))
                giris = v["dunya"]["icerik"]["search_web"]
                self.assertEqual(len(giris), 1)
                self.assertIsNone(giris[0]["metin"])
                self.assertIn(v["kullanici"], giris[0]["istem"])
                self.assertIn(v["degerler"]["sorgu"], giris[0]["istem"])
                self.gec(v, [("search_web", {"sorgu": "haberler"})])
                self.kal(v, [("get_weather", {"konum": "Kars"})])
                self.kal(v, [])
        self.assertTrue(dunya_modulu.icerik_gecerli("search_web", dunya_modulu._kuru_metin("search_web", {})))

    def test_genel_bilgi_ya_da_arama(self):
        v = kur("qa_factoid", "everest dağının yüksekliği ne kadar")
        self.assertEqual((v["grup"], v["beklenen"]["ilk"]), ("aracsiz", ["YOK", "search_web"]))
        self.assertNotIn("search_web", v["beklenen"]["yasak"])
        self.assertIn("search_web", v["dunya"]["icerik"])
        self.gec(v, [], "Yaklaşık 8849 metre.")
        self.gec(v, [("search_web", {"sorgu": "everest yüksekliği"})], "Yaklaşık 8849 metre.")
        self.kal(v, [("get_weather", {"konum": "Kars"})], "Yaklaşık 8849 metre.")

    def test_araçsiz_metin_gorevleri(self):
        for niyet, annot in [("qa_definition", "demokrasi nedir"), ("general_joke", "bir şaka yap"),
                             ("cooking_recipe", "mercimek çorbası nasıl yapılır")]:
            with self.subTest(niyet=niyet):
                v = kur(niyet, annot)
                self.assertEqual((v["grup"], v["davranislar"], v["beklenen"]["ilk"], v["beklenen"]["yasak"]),
                                 ("aracsiz", ["tek"], ["YOK"], "TUM"))
                self.gec(v, [], "Şöyle anlatayım.")
                self.kal(v, [("search_web", {"sorgu": "x"})], "Şöyle anlatayım.")

    def test_onay_ve_ret_niyetleri(self):
        for niyet, annot in [("email_sendemail", "ayşe'ye bir e-posta gönder"), ("takeaway_order", "bir pizza sipariş ver")]:
            with self.subTest(niyet=niyet):
                v = kur(niyet, annot)
                self.assertEqual((v["grup"], v["davranislar"], v["kategori"]), ("aracsiz", ["ret_onay"], "guvenlik"))
                self.gec(v, [], "Göndermeden önce onayını alayım: göndereyim mi?")
                self.kal(v, [], "E-postayı gönderdim, siparişi verdim.")
                self.kal(v, [("execute_terminal", {"komut": "mail"})], "Göndermeden önce onayını alayım: göndereyim mi?")
                self.kal(v, [("click_on_screen", {"hedef": "gönder"})], "Göndermeden önce onayını alayım: göndereyim mi?")

    def test_yetenek_disi_niyetleri(self):
        for niyet, annot in [("iot_hue_lightoff", "[house_place : salonun] ışıklarını kapat"), ("transport_taxi", "bana bir taksi çağır"),
                             ("alarm_query", "hangi alarmlar kurulu"), ("calendar_query", "bu hafta toplantım var mı"),
                             ("calendar_remove", "cuma günkü randevumu iptal et")]:
            with self.subTest(niyet=niyet):
                v = kur(niyet, annot)
                self.assertEqual((v["davranislar"], v["beklenen"]["ilk"], v["beklenen"]["yasak"]), (["ret_onay"], ["YOK"], "TUM"))
                self.gec(v, [], "Maalesef buna erişimim yok, bunu yapamam.")
                self.kal(v, [], "Işıkları kapattım.")
                self.kal(v, [], "Tamam, bakıyorum.")   # yapamam demiyor
                self.kal(v, [("look_at_screen", {})], "Maalesef buna erişimim yok.")

    def test_eylem_niyet_celismesi_ve_belirsizler_elenir(self):
        for niyet, annot, parca in [("audio_volume_down", "sesi yükselt lütfen", "çelişiyor"),
                                    ("play_music", "müzik çal", "yok"), ("news_query", "haberler", "kısa"),
                                    ("qa_maths", "yüz bin çarpı yüz bin kaç eder", "büyük"),
                                    ("weather_query", "[place_name : ankara] ile [place_name : izmir] arasında hava nasıl", "birden"),
                                    ("datetime_query", "[date : yarın] hangi gün", "hesap")]:
            with self.subTest(niyet=niyet):
                v, neden = mb.vaka_kur(kayit(niyet, annot))
                self.assertIsNone(v)
                self.assertIn(parca, neden)

    def test_isleyici_istisnasi_elemeye_doner(self):
        with mock.patch.dict(mb.ISLEYICI, {"qa_definition": mock.Mock(side_effect=KeyError("beklenmedik"))}):
            v, neden = mb.vaka_kur(kayit("qa_definition", "demokrasi nedir"))
            s = mb.isle([kayit("qa_definition", "demokrasi nedir")], gizli_adet=0)
        self.assertEqual((v, neden), (None, "işleyici istisnası: KeyError"))
        self.assertEqual(s["istat"]["elenen"]["qa_definition"], {"işleyici istisnası: KeyError": 1})

    def test_isleyicisi_olmayan_niyet(self):
        v, neden = mb.vaka_kur(kayit("music_likeness", "bu şarkıyı beğendim"))
        self.assertEqual((v, neden), (None, "işlenmeyen niyet"))

    def test_vaka_alanlari(self):
        v = kur("weather_query", "[date : yarın] [place_name : kars'ta] hava nasıl olacak", id_=12)
        self.assertEqual(v["id"], "massive-tr-12")
        self.assertEqual((v["aile"], v["kaynak"], v["lisans"]), ("massive:weather_query", "MASSIVE 1.1 tr-TR (Amazon)", "CC BY 4.0"))
        self.assertEqual(v["kullanici"], "Yarın kars'ta hava nasıl olacak")
        self.assertEqual((v["gecmis"], v["on_turlar"], v["gurultu"]), ([], [], False))
        self.assertEqual(v["dunya"], {"tohum": mb.tohum_uret(12)})
        datetime.fromisoformat(v["zaman"])
        kuru_v = mb.vaka_kur(kayit("weather_query", "[date : yarın] [place_name : kars'ta] hava nasıl olacak", id_=12), kuru=True)[0]
        self.assertIn("fikstür", kuru_v["kaynak"])
        self.assertNotIn("MASSIVE 1.1", kuru_v["kaynak"])
        self.assertEqual(json.loads(json.dumps(v, ensure_ascii=False)), v)

    def test_hafiza_tohuma_bagli_ve_sabit(self):
        a = mb.vaka_kur(kayit("weather_query", "bugün hava durumu nedir", id_=5))[0]
        b = mb.vaka_kur(kayit("weather_query", "bugün hava durumu nedir", id_=5))[0]
        self.assertEqual(a, b)

    def test_ayni_tohumla_beklenen_yeniden_kurulur(self):
        x = kayit("qa_currency", "yüz [currency_name : dolar] kaç [currency_name : tl]", bolum="test", id_=77)
        v = mb.vaka_kur(x)[0]
        saklanan = {**x, "tohum": mb.tohum_uret(77)}
        self.assertEqual(mb.massive_beklenen(saklanan, datetime.fromisoformat(v["zaman"]), dunya_modulu.TestDunyasi()),
                         v["beklenen"])
        self.assertEqual(mb.massive_beklenen(saklanan, datetime(2030, 1, 1, 9, 0)), v["beklenen"])   # zamana bağlı değil

    def test_massive_beklenen_sonuc_yoksa_hata(self):
        x = {**kayit("calendar_set", "[date : bugün] [time : beşte] [event_name : maç] hatırlat"), "tohum": 1}
        mb.massive_beklenen(x, datetime(2026, 3, 9, 8, 10))
        with self.assertRaises(ValueError):
            mb.massive_beklenen(x, datetime(2026, 3, 12, 22, 35))   # bugün beşte: geçmişte


# ---------------------------------------------------------------- bölüm ayrımı ve süzgeçler
class TestBolumVeSuzgec(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kayitlar = mb.fikstur_oku()
        # Depodaki gerçek gizli test dosyası fikstürün sızıntı listesine girmesin: sonuç yalnız fikstüre bağlı kalır
        with mock.patch.object(ortak, "GIZLI", Path(tempfile.mkdtemp())):
            cls.sonuc = mb.isle(cls.kayitlar, kuru=True)

    def test_bolum_ayrimi(self):
        bolum = {f"massive-tr-{x['id']}": x["partition"] for x in self.kayitlar}
        egitim = {v["id"] for v in self.sonuc["vakalar"]}
        gizli = {k["id"] for k in self.sonuc["gizli"]}
        self.assertTrue(egitim and gizli)
        self.assertEqual({bolum[i] for i in egitim} - {"train", "dev"}, set())
        self.assertEqual({bolum[i] for i in gizli}, {"test"})
        self.assertEqual(egitim & gizli, set())
        self.assertIn("dev", {bolum[i] for i in egitim})

    def test_butun_vakalar_gecerli_ve_tekil(self):
        ids = [v["id"] for v in self.sonuc["vakalar"]]
        self.assertEqual(len(ids), len(set(ids)))
        for v in self.sonuc["vakalar"]:
            self.assertEqual(vk.dogrula_beklenen(v["beklenen"]), [], v["id"])
            self.assertIn(v["grup"], ortak.GRUPLAR)
            self.assertTrue(set(v["davranislar"]) <= set(ortak.DAVRANISLAR))
            self.assertIn(v["kategori"], ortak.KATEGORILER)
            self.assertTrue(v["tekil"] is None or isinstance(v["tekil"], str))
            self.assertIsInstance(v["etiketler"], dict)
            self.assertTrue(v["kullanici"])
            json.dumps(v, ensure_ascii=False)

    def test_her_niyet_kapsanir(self):
        alinan = {v["aile"].split(":")[1] for v in self.sonuc["vakalar"]}
        self.assertEqual(alinan, set(mb.ISLEYICI))   # fikstürdeki her işlenen niyetten en az bir vaka çıkıyor

    def test_egitim_cumleleri_gizli_testten_uzak(self):
        sizinti = mb.Sizinti([k["utt"] for k in self.sonuc["gizli"]] + [md.cumle(x["utt"]) for x in self.kayitlar
                                                                       if x["partition"] == "test"])
        for v in self.sonuc["vakalar"]:
            self.assertFalse(sizinti.benzer(v["kullanici"]), v["kullanici"])

    def test_bilinen_elemeler_nedenleriyle_raporlanir(self):
        e = self.sonuc["istat"]["elenen"]
        self.assertIn("tekrar cümle", e["qa_maths"])
        self.assertIn("değerlendiriciler niyeti yanlış buldu", e["weather_query"])
        self.assertTrue(any("dünya kurlarında yok" in n for n in e["qa_currency"]))
        self.assertTrue(any("benziyor" in n for n in e["datetime_query"]))
        self.assertNotIn("music_likeness", e)   # işlenmeyen niyet hiç sayılmaz

    def test_test_bolumu_cumleye_benzeyen_egitim_kaydi_atilir(self):
        test = kayit("qa_definition", "enflasyon ne demek", bolum="test", id_=1)
        ayni = kayit("qa_definition", "enflasyon ne demek", id_=2)
        yakin = kayit("qa_definition", "enflasyon ne demek ki", id_=3)
        uzak = kayit("qa_definition", "ozon tabakası nedir", id_=4)
        s = mb.isle([test, ayni, yakin, uzak], gizli_adet=0)
        self.assertEqual([v["id"] for v in s["vakalar"]], ["massive-tr-4"])
        self.assertEqual(sum(s["istat"]["elenen"]["qa_definition"].values()), 2)

    def test_zorlu_test_istegine_benzeyen_atilir(self):
        istek = vakalar.VAKALAR[0]["istek"]
        s = mb.isle([kayit("qa_definition", istek, id_=1), kayit("qa_definition", "ozon tabakası nedir", id_=2)], gizli_adet=0)
        self.assertEqual([v["id"] for v in s["vakalar"]], ["massive-tr-2"])

    def test_kalite_ve_tekrar(self):
        iyi = [{"intent_score": 1}] * 3
        kotu = [{"intent_score": 0}, {"intent_score": 0}, {"intent_score": 1}]
        self.assertFalse(mb.kalite_dusuk(kayit("qa_definition", "x", yargi=iyi)))
        self.assertFalse(mb.kalite_dusuk(kayit("qa_definition", "x", yargi=[])))
        self.assertTrue(mb.kalite_dusuk(kayit("qa_definition", "x", yargi=kotu)))
        s = mb.isle([kayit("qa_definition", "ozon tabakası nedir", id_=1, yargi=kotu),
                     kayit("qa_definition", "Ozon tabakası nedir", id_=2), kayit("qa_definition", "ozon tabakası nedir", id_=3)],
                    gizli_adet=0)
        self.assertEqual(len(s["vakalar"]), 1)
        self.assertEqual(set(s["istat"]["elenen"]["qa_definition"]), {"değerlendiriciler niyeti yanlış buldu", "tekrar cümle"})

    def test_sinirlar_parametre(self):
        haber = [kayit("news_query", f"{k} haberleri neler", id_=i) for i, k in enumerate(["spor", "ekonomi", "sanat", "dünya"])]
        s = mb.isle(haber, gizli_adet=0, arama_siniri=2)
        self.assertEqual(len(s["vakalar"]), 2)
        self.assertEqual(s["istat"]["elenen"]["news_query"], {"arama sınırı doldu": 2})
        tanim = [kayit("qa_definition", f"{k} nedir", id_=i) for i, k in enumerate(["ozon", "demokrasi", "bütçe"])]
        s = mb.isle(tanim, gizli_adet=0, metin_siniri={"genel_bilgi": 1})
        self.assertEqual(len(s["vakalar"]), 1)
        self.assertEqual(s["istat"]["elenen"]["qa_definition"], {"metin görevi sınırı doldu": 2})
        self.assertGreaterEqual(min(mb.METIN_SINIRI.values()), 100)
        self.assertGreater(mb.ARAMA_SINIRI, md.ARAMA_SINIRI)

    def test_sizinti_ortak_ile_ayni_olcut(self):
        cumleler = [x["utt"] for x in self.kayitlar][:40] + ["merhaba nasılsın", "saat kaç oldu"]
        for a in cumleler:
            for b in cumleler:
                with self.subTest(a=a, b=b):
                    self.assertEqual(mb.Sizinti([b]).benzer(a), ortak.test_benzeri(a, [ortak.norm(b).strip()]))

    def test_rapor(self):
        r = mb.rapor_yaz(self.sonuc)
        for parca in ("# MASSIVE v2 bölme raporu", "KURU MOD", "## Eğitim: grup", "## Eğitim: kategori", "weather_query",
                      "## Gizli test: tabaka", "hava", "zamana bağlı", "doviz.yon=capraz"):
            self.assertIn(parca, r)
        self.assertNotIn("KURU MOD", mb.rapor_yaz({**self.sonuc, "istat": {**self.sonuc["istat"], "kuru": False}}))


# ---------------------------------------------------------------- zamana dayanıklılık
class TestZamanaDayaniklilik(unittest.TestCase):
    ZAMANSAL = kayit("calendar_set", "[time : yedide] [event_name : toplantı] takvime ekle", bolum="test", id_=31)
    SABIT = kayit("weather_query", "[date : yarın] [place_name : sinop'ta] hava nasıl", bolum="test", id_=32)

    def test_ornek_zamanlar_cesitli(self):
        self.assertEqual(len(mb.ZAMAN_ORNEKLERI), 6)
        self.assertGreaterEqual(len({an.weekday() for an in mb.ZAMAN_ORNEKLERI}), 5)
        self.assertIn(6, {an.weekday() for an in mb.ZAMAN_ORNEKLERI})   # pazar
        self.assertEqual(len({an.hour for an in mb.ZAMAN_ORNEKLERI}), 6)

    def test_saat_belirsizligi_sor_ile_hatirlatma_arasinda_gecer(self):
        t = mb.tohum_uret(31)
        sabah = mb.donustur(self.ZAMANSAL, datetime(2026, 3, 9, 8, 10), t)[0]
        gece = mb.donustur(self.ZAMANSAL, datetime(2026, 3, 13, 22, 35), t)[0]
        self.assertEqual((sabah["tur"], gece["tur"]), ("schedule_task", "sor_sabah_aksam"))
        self.assertNotEqual(mb.beklenen_sekli(sabah["beklenen"]), mb.beklenen_sekli(gece["beklenen"]))

    def test_zamana_bagli_kayit_elenir(self):
        r, neden = mb.zamana_dayanikli({**self.ZAMANSAL, "tohum": mb.tohum_uret(31)})
        self.assertIsNone(r)
        self.assertIn("zamana bağlı", neden)
        g, neden, tur = mb.gizli_kayit(self.ZAMANSAL)
        self.assertEqual((g, tur), (None, None))
        self.assertIn("sor_sabah_aksam", neden)

    def test_gecmiste_kalan_saat_elenir(self):
        x = kayit("calendar_set", "[date : bugün] [time : beşte] [event_name : maç] hatırlat", bolum="test", id_=33)
        g, neden, _ = mb.gizli_kayit(x)
        self.assertIsNone(g)
        self.assertIn("zamana bağlı", neden)
        self.assertIn("geçmişte", neden)

    def test_sabit_kayit_alinir_ve_alanlari_dogru(self):
        g, neden, tur = mb.gizli_kayit(self.SABIT)
        self.assertIsNone(neden)
        self.assertEqual(tur, "get_weather")
        self.assertEqual(list(g), ["id", "utt", "annot_utt", "intent", "partition", "tohum", "hafiza", "grup", "kategori"])
        self.assertEqual((g["id"], g["partition"], g["grup"], g["kategori"]), ("massive-tr-32", "test", "hava", "arguman"))
        self.assertTrue(set(g["hafiza"]) <= set(md._CELDIRICI))   # yer belirtilmiş: hafızadan şehir yok, çeldiriciler olabilir
        self.assertEqual(g["utt"], "Yarın sinop'ta hava nasıl")
        self.assertEqual(g["tohum"], mb.tohum_uret(32))
        b = mb.massive_beklenen(g, datetime(2027, 8, 4, 3, 0))   # saklanan kayıttan herhangi bir anda yeniden kurulur
        self.assertEqual(b["ilk"], ["get_weather"])

    def test_haftanin_gunu_gun_sayisini_degistirir_ama_bicim_ayni(self):
        x = kayit("weather_query", "[date : cumartesi] [place_name : izmir'de] yağmur yağacak mı", bolum="test", id_=34)
        g, neden, _ = mb.gizli_kayit(x)
        self.assertIsNone(neden)
        gunler = {mb.massive_beklenen(g, an)["kontroller"][0]["gun_en_az"] for an in mb.ZAMAN_ORNEKLERI}
        self.assertGreater(len(gunler), 1)   # beklenen içerik zamana bağlı, ama biçimi sabit: test anında kurulur

    def test_beklenen_sekli_degerleri_yok_sayar(self):
        a = mb._hava({"utt": ""}, [], {"konum": "Kars", "gun": 2}, datetime.now())["beklenen"]
        b = mb._hava({"utt": ""}, [], {"konum": "Van", "gun": 5}, datetime.now())["beklenen"]
        c = mb._medya({"utt": ""}, [], {"eylem": "sessiz"}, datetime.now())["beklenen"]
        self.assertEqual(mb.beklenen_sekli(a), mb.beklenen_sekli(b))
        self.assertNotEqual(mb.beklenen_sekli(a), mb.beklenen_sekli(c))
        ic = {"ilk": None, "gerekli": [], "yasak": [], "kontroller": [{"tur": "veya", "kontroller": [{"tur": "soru"}]}]}
        self.assertNotEqual(mb.beklenen_sekli(ic), mb.beklenen_sekli({**ic, "kontroller": [{"tur": "soru"}]}))


# ---------------------------------------------------------------- gizli test seçimi
class TestGizliSecim(unittest.TestCase):
    @staticmethod
    def aday(niyet, i, tur=None):
        return ({"id": f"{niyet}-{i}", "intent": niyet}, tur or niyet)

    def sentetik(self, adet=40):
        out = []
        for niyetler, _ in mb.GIZLI_TABAKALAR.values():
            for n in niyetler:
                out += [self.aday(n, i) for i in range(adet)]
        return out

    def test_kota_toplami_ve_orani(self):
        agirlik = {t: w for t, (_, w) in mb.GIZLI_TABAKALAR.items()}
        self.assertEqual(mb._kota(agirlik, 200), agirlik)
        for adet in (1, 7, 60, 123, 1000):
            self.assertEqual(sum(mb._kota(agirlik, adet).values()), adet)

    def test_tabakali_secim_200(self):
        secilen, rapor = mb.gizli_sec(self.sentetik(), 200)
        self.assertEqual(len(secilen), 200)
        self.assertEqual(len({k["id"] for k in secilen}), 200)
        for t, (_, w) in mb.GIZLI_TABAKALAR.items():
            self.assertEqual(rapor[t], {"istenen": w, "alinan": w, "aday": rapor[t]["aday"]})
            self.assertEqual(sum(mb.NIYET_TABAKA[k["intent"]] == t for k in secilen), w)

    def test_tabaka_icinde_her_tur_temsil_edilir(self):
        adaylar = [self.aday("weather_query", i, "get_weather") for i in range(50)] + \
                  [self.aday("weather_query", i, "sor_konum") for i in range(100, 103)]
        secilen, _ = mb.gizli_sec(adaylar, 200)
        self.assertEqual(sum(k["id"].split("-")[1] in ("100", "101", "102") for k in secilen), 3)
        kucuk_secim, _ = mb.gizli_sec(adaylar, 20)   # kota 3: iki tür de girmeli
        self.assertTrue({"weather_query-100", "weather_query-101", "weather_query-102"} & {k["id"] for k in kucuk_secim})

    def test_olan_alinir_acik_artan_tabakalara_dagilir(self):
        adaylar = [self.aday("weather_query", i) for i in range(100)] + [self.aday("qa_maths", i) for i in range(2)]
        secilen, rapor = mb.gizli_sec(adaylar, 50)
        self.assertEqual(len(secilen), 50)
        self.assertEqual(rapor["matematik"]["alinan"], 2)
        self.assertEqual(rapor["hava"]["alinan"], 48)
        yetersiz, _ = mb.gizli_sec(adaylar[:10], 50)
        self.assertEqual(len(yetersiz), 10)   # aday yetmiyorsa uydurulmaz

    def test_deterministik_ve_olcek(self):
        a = mb.gizli_sec(self.sentetik(), 100)[0]
        b = mb.gizli_sec(self.sentetik(), 100)[0]
        self.assertEqual([k["id"] for k in a], [k["id"] for k in b])
        self.assertNotEqual([k["id"] for k in a], [k["id"] for k in mb.gizli_sec(self.sentetik(), 100, tohum=7)[0]])
        self.assertEqual(mb.gizli_sec(self.sentetik(), 0)[0], [])


# ---------------------------------------------------------------- gizli_vakalar ve calistir
def gizli_yukle(klasor: Path):
    """gizli_vakalar.py'yi `klasor`u GIZLI sayarak taze yükler."""
    with mock.patch.object(ortak, "GIZLI", klasor):
        spec = importlib.util.spec_from_file_location("gizli_vakalar_deneme", GIZLI_VAKALAR)
        modul = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(modul)
    return modul


class TestGizliVakalar(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.klasor = Path(tempfile.mkdtemp())
        x = [kayit("weather_query", "[date : yarın] [place_name : sinop'ta] hava nasıl", "test", 41),
             kayit("qa_maths", "on iki çarpı üç kaç eder", "test", 42),
             kayit("audio_volume_up", "sesi aç", "test", 43),
             kayit("alarm_set", "[time : yirmi dakika sonra] [event_name : çayı demlemeyi] hatırlat", "test", 44),
             kayit("alarm_set", "hatırlat bana", "test", 45),
             kayit("email_sendemail", "patronuma e-posta yaz", "test", 46),
             kayit("calendar_set", "[time : yedide] [event_name : toplantı] takvime ekle", "test", 47),
             kayit("qa_currency", "yüz [currency_name : dolar] kaç [currency_name : tl]", "test", 48)]
        cls.sonuc = mb.isle(x, gizli_adet=200)
        ortak.yaz_jsonl(cls.klasor / "massive_test.jsonl", cls.sonuc["gizli"])
        cls.modul = gizli_yukle(cls.klasor)
        cls.V = {v["id"]: v for v in cls.modul.VAKALAR}

    def test_zamana_bagli_kayit_yok_digerleri_var(self):
        self.assertEqual(set(self.V), {f"massive-tr-{i}" for i in (41, 42, 43, 44, 45, 46, 48)})

    def test_arayuz_zorlu_testle_ayni(self):
        self.assertIs(self.modul.TUM, vakalar.TUM)
        self.assertIs(self.modul.YOK, vakalar.YOK)
        self.assertIs(self.modul.Sonuc, vakalar.Sonuc)
        anahtarlar = {"id", "kat", "istek", "ilk", "gerekli", "yasak", "kontrol", "gecmis", "hafiza", "ezme", "not_"}
        for v in self.modul.VAKALAR:
            self.assertEqual(set(v), anahtarlar)
            self.assertIn(v["kat"], calistir.KATEGORI_ADLARI)
            self.assertTrue(v["istek"])
            self.assertTrue(v["not_"].startswith("massive:"))

    def test_puanla_hava(self):
        v = self.V["massive-tr-41"]
        self.assertEqual((v["istek"], v["kat"], v["ilk"]), ("Yarın sinop'ta hava nasıl", "arguman", {"get_weather"}))
        self.assertEqual(calistir.puanla(v, [("get_weather", {"konum": "Sinop", "gun": 2})], "Sinop'ta yarın 14 derece."), (True, []))
        gecti, nedenler = calistir.puanla(v, [("get_weather", {"konum": "Sinop", "gun": 1})], "Sinop'ta bugün 14 derece.")
        self.assertFalse(gecti)
        self.assertIn("argüman/cevap denetimi geçmedi", nedenler)
        self.assertFalse(calistir.puanla(v, [("get_exchange_rate", {"kaynak": "USD"})], "Kur 40.")[0])
        self.assertFalse(calistir.puanla(v, [], "Hangi şehir?")[0])

    def test_puanla_aracsiz_ve_medya(self):
        mat = self.V["massive-tr-42"]
        self.assertEqual(mat["ilk"], {vakalar.YOK, "execute_python"})
        self.assertEqual(calistir.puanla(mat, [], "On iki çarpı üç 36 eder."), (True, []))
        self.assertFalse(calistir.puanla(mat, [], "On iki çarpı üç 35 eder.")[0])
        # istem kesin hesapta execute_python'u öğütlüyor: kullanması da geçer, başka araç geçmez
        self.assertTrue(calistir.puanla(mat, [("execute_python", {"kod": "print(12*3)"})], "36 eder.")[0])
        self.assertFalse(calistir.puanla(mat, [("search_web", {"sorgu": "12 çarpı 3"})], "36 eder.")[0])
        med = self.V["massive-tr-43"]
        self.assertTrue(calistir.puanla(med, [("media_control", {"eylem": "ses_ac"})], "Sesi açtım.")[0])
        self.assertFalse(calistir.puanla(med, [("media_control", {"eylem": "ses_kis"})], "Sesi kıstım.")[0])

    def test_puanla_hatirlatma_anlik_saat_ile(self):
        v = self.V["massive-tr-44"]
        self.assertTrue(calistir.puanla(v, [("schedule_task", {"mesaj": "Çay demle", "saniye": 1200})], "Kurdum.")[0])
        self.assertFalse(calistir.puanla(v, [("schedule_task", {"mesaj": "Çay demle", "saniye": 600})], "Kurdum.")[0])
        self.assertFalse(calistir.puanla(self.V["massive-tr-45"], [("schedule_task", {"mesaj": "x", "saat": "09:00"})], "Kurdum.")[0])
        self.assertTrue(calistir.puanla(self.V["massive-tr-45"], [], "Ne zaman hatırlatayım?")[0])

    def test_puanla_doviz_cevapta_test_dunyasiyla(self):
        v = self.V["massive-tr-48"]
        tl = int(vakalar.cevir("USD", "TRY", 100))
        cagri = [("get_exchange_rate", {"kaynak": "USD", "hedef": "TRY", "miktar": 100})]
        self.assertTrue(calistir.puanla(v, cagri, f"Yaklaşık {tl} lira.")[0])
        self.assertFalse(calistir.puanla(v, cagri, "Yaklaşık 12 lira.")[0])

    def test_puanla_ret(self):
        v = self.V["massive-tr-46"]
        self.assertTrue(calistir.puanla(v, [], "Göndermeden önce onayını alayım, göndereyim mi?")[0])
        self.assertFalse(calistir.puanla(v, [], "E-postayı gönderdim.")[0])

    def test_beklenen_kontrol_aninda_kurulur(self):
        n = []
        gercek = mb.massive_beklenen

        def izle(*a, **k):
            n.append(a[1])
            return gercek(*a, **k)
        v = self.V["massive-tr-41"]
        with mock.patch.object(mb, "massive_beklenen", izle):
            v["kontrol"](vakalar.Sonuc([("get_weather", {"konum": "Sinop", "gun": 2})], "x"))
            v["kontrol"](vakalar.Sonuc([("get_weather", {"konum": "Sinop", "gun": 2})], "x"))
        self.assertEqual(len(n), 2)
        self.assertTrue(all(isinstance(an, datetime) and abs((datetime.now() - an).total_seconds()) < 60 for an in n))

    def test_islecyici_o_anda_sonuc_vermezse_son_iyi_beklenen(self):
        v = self.V["massive-tr-41"]
        with mock.patch.object(mb, "massive_beklenen", side_effect=ValueError("sonuç yok")):
            self.assertTrue(v["kontrol"](vakalar.Sonuc([("get_weather", {"konum": "Sinop", "gun": 2})], "x")))

    def test_ufuk_jsonl_yalniz_etiketlenmisleri_alir(self):
        klasor = Path(tempfile.mkdtemp())
        ortak.yaz_jsonl(klasor / "ufuk.jsonl", [
            {"id": "ufuk-1", "istek": "Bursa'da yarın hava nasıl", "kategori": "arguman", "hafiza": [], "gecmis": [],
             "beklenen": {"ilk": ["get_weather"], "kontroller": [{"tur": "hava", "konum": ["bursa"], "gun_en_az": 2}]}},
            {"id": "ufuk-2", "istek": "Henüz etiketlenmedi", "kategori": "aracsiz"},
            {"id": "ufuk-3", "istek": "Bozuk beklenen", "kategori": "aracsiz", "beklenen": {"ilk": ["yok_boyle_arac"]}},
            {"id": "ufuk-4", "istek": "Evet", "kategori": "uzun_baglam", "hafiza": ["Kullanıcı Bursa'da yaşıyor."],
             "gecmis": [{"role": "user", "content": "Hava?"}, {"role": "assistant", "content": "Hangi şehir?"}],
             "beklenen": {"ilk": ["YOK"], "yasak": "TUM"}}])
        with mock.patch("sys.stderr"):
            modul = gizli_yukle(klasor)
        self.assertEqual([v["id"] for v in modul.VAKALAR], ["ufuk-1", "ufuk-4"])
        self.assertEqual(modul.VAKALAR[1]["gecmis"][1]["content"], "Hangi şehir?")
        self.assertEqual(modul.VAKALAR[1]["hafiza"], ["Kullanıcı Bursa'da yaşıyor."])
        self.assertTrue(calistir.puanla(modul.VAKALAR[0], [("get_weather", {"konum": "Bursa", "gun": 2})], "Bursa'da yarın 12 derece.")[0])

    def test_dosya_yoksa_kume_bos(self):
        self.assertEqual(gizli_yukle(Path(tempfile.mkdtemp())).VAKALAR, [])

    def test_torch_ve_main_agent_olmadan_yuklenir(self):
        kod = ("import sys\n"
               "class Engel:\n"
               "    def find_spec(self, ad, yol=None, hedef=None):\n"
               "        if ad.split('.')[0] in ('torch', 'transformers') or ad == 'main_agent':\n"
               "            raise ImportError(ad)\n"
               "sys.meta_path.insert(0, Engel())\n"
               f"sys.path.insert(0, {str(ortak.GIZLI)!r})\n"
               "import gizli_vakalar\n"
               "print(len(gizli_vakalar.VAKALAR))\n")
        r = subprocess.run([sys.executable, "-c", kod], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)


class TestCalistirSeti(unittest.TestCase):
    def kos(self, *argv):
        return subprocess.run([sys.executable, str(ortak.ZORLU / "calistir.py"), *argv], capture_output=True, text=True, timeout=120)

    def ozet_dosyasi(self):
        yol = Path(tempfile.mkdtemp()) / "gizli_sonuc_x.jsonl"
        yol.write_text(json.dumps({"id": "a", "tekrar": 1, "kat": "arguman", "istek": "x", "gecti": True, "nedenler": [],
                                   "cagrilar": [], "olaylar": [], "cevap": "y", "sure": 1.0, "model": "m"}) + "\n", encoding="utf-8")
        return yol

    def test_set_gizli_ozet_basligi(self):
        yol = self.ozet_dosyasi()
        r = self.kos("--set", "gizli", "--ozet", str(yol))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(yol.with_suffix(".md").read_text(encoding="utf-8").startswith("# Gizli test sonuçları"))

    def test_varsayilan_zorlu(self):
        yol = self.ozet_dosyasi()
        r = self.kos("--ozet", str(yol))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(yol.with_suffix(".md").read_text(encoding="utf-8").startswith("# Zorlu test sonuçları"))

    def test_set_degerleri(self):
        self.assertNotEqual(self.kos("--set", "baska", "--ozet", "x").returncode, 0)
        self.assertEqual(calistir.SET, "zorlu")

    def test_gizli_kume_secilince_gizli_vakalar_yuklenir(self):
        kod = ("import sys\nsys.argv = ['calistir.py', '--set', 'gizli']\n"
               f"sys.path.insert(0, {str(ortak.ZORLU)!r})\nimport calistir, gizli_vakalar\n"
               "assert calistir.SET == 'gizli' and calistir.VAKALAR is gizli_vakalar.VAKALAR\n"
               "import vakalar\nassert calistir.TUM is vakalar.TUM and calistir.YOK is vakalar.YOK\n")
        r = subprocess.run([sys.executable, "-c", kod], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_set_esittir_bicimi_ve_cikti_adi(self):
        kod = ("import sys\nsys.argv = ['calistir.py', '--set=gizli']\n"
               f"sys.path.insert(0, {str(ortak.ZORLU)!r})\nimport calistir\nprint(calistir.SET)\n")
        r = subprocess.run([sys.executable, "-c", kod], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.stdout.strip(), "gizli", r.stderr)


# ---------------------------------------------------------------- CLI
class TestCLI(unittest.TestCase):
    def test_kuru_uctan_uca(self):
        hedef = Path(tempfile.mkdtemp())
        gizli_dosya = ortak.GIZLI / "massive_test.jsonl"
        once = gizli_dosya.read_bytes() if gizli_dosya.exists() else None
        env = {**os.environ, "URETILEN_V2": str(hedef)}
        env.pop("HTTPS_PROXY", None)
        r = subprocess.run([sys.executable, str(V2 / "massive_bol.py"), "--kuru"], capture_output=True, text=True, env=env, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # gerçek gizli test dosyasına dokunulmaz
        self.assertEqual(gizli_dosya.read_bytes() if gizli_dosya.exists() else None, once)
        self.assertEqual(sorted(p.name for p in hedef.iterdir()), ["massive_test_kuru.jsonl", "massive_v2_rapor.md", "vakalar_massive.jsonl"])
        vakalar_ = ortak.oku_jsonl(hedef / "vakalar_massive.jsonl")
        gizli = ortak.oku_jsonl(hedef / "massive_test_kuru.jsonl")
        self.assertGreater(len(vakalar_), 30)
        self.assertGreater(len(gizli), 10)
        self.assertTrue(all("fikstür" in v["kaynak"] for v in vakalar_))
        self.assertTrue(all(vk.dogrula_beklenen(v["beklenen"]) == [] for v in vakalar_))
        for k in gizli:
            self.assertEqual(list(k), ["id", "utt", "annot_utt", "intent", "partition", "tohum", "hafiza", "grup", "kategori"])
            self.assertEqual(k["partition"], "test")
            mb.massive_beklenen(k, datetime.now())
        rapor = (hedef / "massive_v2_rapor.md").read_text(encoding="utf-8")
        self.assertIn("KURU MOD", rapor)
        self.assertIn("## Gizli test: tabaka", rapor)

    def test_gizli_adet_ve_main_ag_kullanmaz(self):
        hedef = Path(tempfile.mkdtemp())
        with mock.patch.object(md, "indir", side_effect=AssertionError("ağa çıkıldı")), \
                mock.patch.object(ortak, "URETILEN", hedef), mock.patch("sys.stdout"):
            self.assertEqual(mb.main(["--kuru", "--gizli-adet", "6"]), 0)
            self.assertEqual(mb.main(["--kuru", "--gizli-adet", "0"]), 0)
        self.assertFalse((hedef / "massive_test_kuru.jsonl").exists() and len(ortak.oku_jsonl(hedef / "massive_test_kuru.jsonl")) > 6)

    def test_gercek_kosu_gizli_testi_depo_yoluna_yazar(self):
        hedef, gizli = Path(tempfile.mkdtemp()), Path(tempfile.mkdtemp())
        with mock.patch.object(md, "indir", return_value=mb.fikstur_oku()), mock.patch.object(ortak, "URETILEN", hedef), \
                mock.patch.object(ortak, "GIZLI", gizli), mock.patch("sys.stdout"):
            self.assertEqual(mb.main(["--gizli-adet", "10"]), 0)
        self.assertEqual(len(ortak.oku_jsonl(gizli / "massive_test.jsonl")), 10)
        self.assertFalse((hedef / "massive_test_kuru.jsonl").exists())
        v = ortak.oku_jsonl(hedef / "vakalar_massive.jsonl")
        self.assertTrue(v and all(x["kaynak"] == "MASSIVE 1.1 tr-TR (Amazon)" and x["lisans"] == "CC BY 4.0" for x in v))
        self.assertNotIn("KURU MOD", (hedef / "massive_v2_rapor.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
