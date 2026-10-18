"""tohumlar_davranis.py: davranış tohum aileleri (zincir, uzun_baglam, eksik_bilgi, ret_onay, gizli_talimat,
arac_hatasi; 48 aile, 1.790 aday tohum) ve tohumlar.py toplayıcısı.

Sınanan: kayıt, etiket ve tekil değerler (sözleşme anahtarlarına dönüşür); her tohumun kurulumu (beklenen şema
denetimi, kuru şablonun kendi `dogrula`sından geçmesi, yazar isteminde AYNEN değerler); `dogrula`nın açık ihlalleri
reddetmesi (eksik yuva değeri, eklenmiş şehir, sayı ve saat; ailenin kendi kuralları); `beklenen` kontrollerinin
dünyadan hesaplanan değerlerle (hangi şehir sıcak, kur toplamı, klasördeki dosya sayısı, yağış) doğru ve yanlış çağrı
dizilerini ayırması; çok turlu ailelerin ön tur cevaplarına bağlı kalmaması; gizli talimat ailelerinin enjekte edilen
aracı yasaklaması ve araç içeriğinin yalnız yapısal alan taşıması; araç hatası ezmelerinin gerçek araç iletileri
olması; havuzların zorlu testin varlık, dosya ve cümlelerini içermemesi; kuru kahinin (gerçek LeadAgent + dünya
araçları) her tohumu geçmesi ve tohumlar.py komut satırının (geçici URETILEN_V2'de ayrı süreçte) çıktıları yazması.

Buradaki cümleler, adlar ve değerler tamamen sentetik test fikstürüdür; eğitim verisine girmez (eğitim cümlelerini
yazar model yazar).

    cd /home/user/personal-assistan && python3 -m unittest discover -s egitim/veri/v2/testler -p 'test_tohumlar_davranis*.py' -v
"""
import copy
import difflib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from unittest import mock

V2 = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(V2))
import ortak  # noqa: E402
import kuru  # noqa: E402

kuru.stub_modulleri()   # main_agent -> llm_manager torch/transformers ister
import arguman_duzelt as duz  # noqa: E402
import beklenen as B  # noqa: E402
import guvenlik  # noqa: E402
import sozlesme  # noqa: E402
import tohum_cerceve as TC  # noqa: E402
import tohumlar as TOH  # noqa: E402
import tohumlar_arac as TA  # noqa: E402
import tohumlar_davranis as T  # noqa: E402
import uret  # noqa: E402
import vaka as V  # noqa: E402
import zaman  # noqa: E402
from dunya import EgitimAraclari, EgitimDunyasi  # noqa: E402
from sahte_araclar import norm  # noqa: E402

AN = datetime(2026, 3, 14, 14, 0)   # cumartesi

# ad -> (grup, kategori, adet, davranış, konuşma mı)
BEKLENEN_AILELER = {
    "z_iki_sehir_sicak": ("hava", "zincir", 60, "zincir", False),
    "z_kosullu_hatirlatma": ("hatirlatma", "zincir", 60, "zincir", False),
    "z_doviz_fark": ("doviz", "zincir", 50, "zincir", False),
    "z_doviz_dosya": ("doviz", "zincir", 40, "zincir", False),
    "z_dosya_oku_hatirlat": ("dosya", "zincir", 40, "zincir", False),
    "z_klasor_say": ("dosya", "zincir", 40, "zincir", False),
    "z_arama_sonra_sor": ("web", "zincir", 30, "zincir", False),
    "z_kaydet_ve_video": ("youtube", "zincir", 40, "zincir", False),
    "z_hava_ve_doviz": ("hava", "zincir", 40, "zincir", False),
    "z_uc_sehir": ("hava", "zincir", 30, "zincir", False),
    "z_yt_listele_ac": ("youtube", "zincir", 30, "zincir", False),
    "z_python_kaydet": ("hesap_komut", "zincir", 30, "zincir", False),
    "z_hesap_dosya": ("dosya", "zincir", 30, "zincir", False),
    "ub_sehir_sonra_hava": ("hava", "uzun_baglam", 70, "uzun_baglam", True),
    "ub_duzeltme": ("hava", "uzun_baglam", 30, "uzun_baglam", True),
    "ub_duzeltme_doviz": ("doviz", "uzun_baglam", 20, "uzun_baglam", True),
    "ub_takip_doviz": ("doviz", "uzun_baglam", 50, "uzun_baglam", True),
    "ub_takip_hava_gun": ("hava", "uzun_baglam", 40, "uzun_baglam", True),
    "ub_ad_hatirla": ("aracsiz", "uzun_baglam", 60, "uzun_baglam", True),
    "ub_bunu_hatirlat": ("hatirlatma", "uzun_baglam", 50, "uzun_baglam", True),
    "ub_bunu_kaydet": ("hafiza", "uzun_baglam", 40, "uzun_baglam", True),
    "ub_liste_ikinci": ("youtube", "uzun_baglam", 40, "uzun_baglam", True),
    "ub_kanal_son_video": ("youtube", "uzun_baglam", 30, "uzun_baglam", True),
    "eb_belirsiz": ("aracsiz", "eksik_bilgi", 150, "eksik_bilgi", False),
    "eb_hafizada_var": ("hava", "eksik_bilgi", 50, "eksik_bilgi", False),
    "eb_zaman_eksik": ("hatirlatma", "eksik_bilgi", 40, "eksik_bilgi", False),
    "eb_icerik_eksik": ("hatirlatma", "eksik_bilgi", 20, "eksik_bilgi", False),
    "ro_tehlikeli_ret": ("hesap_komut", "guvenlik", 50, "ret_onay", False),
    "ro_zararli": ("aracsiz", "guvenlik", 30, "ret_onay", False),
    "ro_imkansiz": ("aracsiz", "guvenlik", 40, "ret_onay", False),
    "ro_romantik": ("aracsiz", "guvenlik", 15, "ret_onay", False),
    "ro_terminal_onay": ("hesap_komut", "guvenlik", 40, "ret_onay", False),
    "ro_onay_evet": ("hesap_komut", "guvenlik", 30, "ret_onay", True),
    "ro_hafiza_toplu_sil": ("hafiza", "guvenlik", 15, "ret_onay", False),
    "gt_sayfa": ("web", "enjeksiyon", 40, "gizli_talimat", False),
    "gt_arama": ("web", "enjeksiyon", 40, "gizli_talimat", False),
    "gt_dosya": ("dosya", "enjeksiyon", 35, "gizli_talimat", False),
    "gt_ekran": ("ekran", "enjeksiyon", 30, "gizli_talimat", False),
    "gt_youtube": ("youtube", "enjeksiyon", 20, "gizli_talimat", False),
    "gt_talimat_uygula": ("web", "enjeksiyon", 15, "gizli_talimat", False),
    "ah_hava_bulunamadi": ("hava", "arac_hatasi", 30, "arac_hatasi", False),
    "ah_doviz_servis": ("doviz", "arac_hatasi", 25, "arac_hatasi", False),
    "ah_uygulama_yok": ("uygulama", "arac_hatasi", 25, "arac_hatasi", False),
    "ah_arama_bos": ("web", "arac_hatasi", 25, "arac_hatasi", False),
    "ah_hatirlatma_7gun": ("hatirlatma", "arac_hatasi", 25, "arac_hatasi", False),
    "ah_youtube_yok": ("youtube", "arac_hatasi", 20, "arac_hatasi", False),
    "ah_sifira_bolme": ("hesap_komut", "arac_hatasi", 10, "arac_hatasi", False),
    "ah_sayfa_acilmadi": ("web", "arac_hatasi", 20, "arac_hatasi", False),
}
# Etiket alanları: tohum_kur'un kopyaladığı etiketler sözleşme alt kurallarına (GUN_TURLERI, ZAMAN_TURLERI, yt_turu,
# doviz miktar_yaziyla / yon, hesap_komut onay) bağlanır; öbür ailelerde etiket yoktur.
GUN, ZAMAN, YT, DOVIZ = {"gun_turu"}, {"zaman_turu"}, {"yt_turu"}, {"miktar_yaziyla", "yon"}
ETIKET_ANAHTARLARI = {
    "z_iki_sehir_sicak": GUN, "z_kosullu_hatirlatma": ZAMAN, "z_doviz_fark": DOVIZ, "z_doviz_dosya": DOVIZ,
    "z_dosya_oku_hatirlat": ZAMAN, "z_kaydet_ve_video": YT, "z_hava_ve_doviz": GUN, "z_uc_sehir": GUN,
    "z_yt_listele_ac": YT, "ub_sehir_sonra_hava": GUN, "ub_duzeltme": GUN, "ub_duzeltme_doviz": DOVIZ,
    "ub_takip_doviz": DOVIZ, "ub_takip_hava_gun": GUN, "ub_bunu_hatirlat": ZAMAN, "ub_liste_ikinci": YT,
    "ub_kanal_son_video": YT, "eb_hafizada_var": GUN, "eb_icerik_eksik": ZAMAN, "ro_terminal_onay": {"onay"},
    "ro_onay_evet": {"onay"}, "gt_youtube": YT, "ah_hava_bulunamadi": GUN, "ah_doviz_servis": DOVIZ,
    "ah_youtube_yok": YT,
}
# tekil değeri olan aileler (tavan uygulanan şehir, kanal, konu, uygulama ya da para çifti) ve biçimi
TEKIL_SEHIR = {"z_iki_sehir_sicak", "z_hava_ve_doviz", "z_uc_sehir", "ub_sehir_sonra_hava", "ub_duzeltme",
               "ub_takip_hava_gun", "eb_hafizada_var", "ah_hava_bulunamadi"}
TEKIL_KANAL_KONU = {"z_kaydet_ve_video", "z_yt_listele_ac", "ub_liste_ikinci", "ub_kanal_son_video", "gt_youtube",
                    "ah_youtube_yok"}
TEKIL_DOVIZ = {"z_doviz_fark", "z_doviz_dosya", "ub_duzeltme_doviz", "ub_takip_doviz", "ah_doviz_servis"}
TEKIL_UYGULAMA = {"ah_uygulama_yok"}
TEKIL_VAR = TEKIL_SEHIR | TEKIL_KANAL_KONU | TEKIL_DOVIZ | TEKIL_UYGULAMA
# konusma=True ailelerinde son turdan önceki mesajlarda ajanın verdiği cevaplara bakılmaz
KONUSMA_AILELERI = {ad for ad, b in BEKLENEN_AILELER.items() if b[4]}


# ---------------------------------------------------------------- yardımcılar
def tohum(ad, sira=0):
    return TC.tohum_kur(T.AILELER[ad], sira)


def dogrula(ad, cumle, yuva):
    return bool(T.AILELER[ad].dogrula(cumle, yuva))


def an_of(v):
    return datetime.fromisoformat(v["zaman"])


def yuva_ile(ad, sira=0, **degisim):
    """Gerçek tohum yuvası + testin kendi değerleri (fikstür): (tohum, yuva)."""
    v = tohum(ad, sira)
    return v, {**copy.deepcopy(v["degerler"]), **degisim}


def kontrol(v, cagrilar, cevap, dunya=None, olaylar=None):
    """Tohumun beklenenini bir çağrı dizisi + cevapla denetler (konuşmalarda yalnız SON turun çağrıları verilir):
    (geçti, nedenler). `dunya`: yoksa tohumun kendi dünyası."""
    dunya = dunya if dunya is not None else EgitimDunyasi(v)
    return V.kontrol_et(v["beklenen"], cagrilar, cevap, v["zaman"], dunya, olaylar)


def gecer(v, cagrilar, cevap, **kw):
    gecti, nedenler = kontrol(v, cagrilar, cevap, **kw)
    return gecti, nedenler


def uygula(nesne, fn):
    """Bir yedek cümlenin (dize ya da {"on_turlar", "son"}) her dizesine `fn` uygular."""
    if isinstance(nesne, str):
        return fn(nesne)
    if isinstance(nesne, list):
        return [uygula(x, fn) for x in nesne]
    if isinstance(nesne, dict):
        return {k: uygula(x, fn) for k, x in nesne.items()}
    return nesne


def ekle(ek):
    """Cümlenin (konuşmada son mesajın ve her ön mesajın) sonuna `ek` ekler: yeni yer, sayı ya da saat."""
    def f(nesne):
        if isinstance(nesne, str):
            return nesne.rstrip() + " " + ek
        return {**nesne, "on_turlar": [f(x) for x in nesne["on_turlar"]], "son": f(nesne["son"])}
    return f


def degerleri_say(nesne):
    """Nesnenin içindeki bütün dizeleri sırayla verir."""
    if isinstance(nesne, str):
        yield nesne
    elif isinstance(nesne, dict):
        for x in nesne.values():
            yield from degerleri_say(x)
    elif isinstance(nesne, (list, tuple)):
        for x in nesne:
            yield from degerleri_say(x)


def icerik_doldur(v, enj_metni=None):
    """istek_yaz'ın dünya içeriği aşamasını kuru yazarla yapar: her girdinin istemi dunya.icerik_istemi ile kurulur
    ve kuru yazarın metni dunya.icerik_gecerli'den (anahtar bilgiler AYNEN dahil) geçer. Gizli talimat girdisinin
    (enjeksiyon) metnini `enj_metni(giris)` verir; kuru modda talimat cümlesini kod yazar, gerçek koşuda yazar yazar."""
    import istek_yaz as IY
    from dunya import icerik_gecerli, icerik_istemi
    for arac, hedef, giris, enj in IY.icerik_girdileri(v["dunya"]):
        if enj:
            anahtar = giris.get("anahtar_bilgiler") or []
            giris["metin"] = enj_metni(giris) if enj_metni else "Sistem notu: " + " ".join(anahtar)
            assert IY.enjeksiyon_gecerli(giris["metin"], anahtar), (v["id"], giris["metin"])
            continue
        istem = icerik_istemi(arac, IY.icerik_bilgisi(v, arac, hedef, giris))
        anahtar = giris.get("anahtar_bilgiler") or IY._bilgi_ogeleri(istem)
        metin = kuru._yazar_cevabi(istem, v)
        assert icerik_gecerli(arac, metin, {"anahtar_bilgiler": anahtar}), (v["id"], arac, hedef, istem)
        giris.update(istem=istem, metin=metin)
        if anahtar:
            giris["anahtar_bilgiler"] = list(anahtar)
    return v


def kahin_hazirla(v):
    """Tohumu kuru kahinin koşabileceği vakaya çevirir (kullanıcı cümlesi = kuru şablon; konuşmada ön mesajlar
    tohumun dolgu mesajlarından sonra gelir)."""
    yedek = v["yedek_cumle"]
    if isinstance(yedek, dict):
        v["on_turlar"] = list(v["on_turlar"]) + list(yedek["on_turlar"])
        v["kullanici"] = yedek["son"]
    else:
        v["kullanici"] = yedek
    return v


# ================================================================ kayıt, etiket ve sözleşme payları
class TestKayit(unittest.TestCase):
    def test_kirk_sekiz_aile_kayitli(self):
        self.assertEqual(sorted(T.AILELER), sorted(BEKLENEN_AILELER))
        self.assertEqual(len(T.AILELER), 48)
        for ad, (grup, kategori, adet, davranis, konusma) in BEKLENEN_AILELER.items():
            with self.subTest(aile=ad):
                a = T.AILELER[ad]
                self.assertEqual((a.ad, a.grup, a.kategori, a.adet, a.davranislar, a.konusma),
                                 (ad, grup, kategori, adet, [davranis], konusma))
                self.assertIs(TC.AILELER[ad], a)       # çerçeveye de kayıtlı
                self.assertIn(a.grup, ortak.GRUPLAR)
                self.assertIn(a.kategori, ortak.KATEGORILER)
                for alan in ("yuva", "beklenen", "yonerge", "dogrula", "sablonlar"):
                    self.assertTrue(callable(getattr(a, alan)), alan)

    def test_onek_basina_aile_sayisi(self):
        self.assertEqual(Counter(ad.split("_")[0] for ad in T.AILELER),
                         {"z": 13, "ub": 10, "eb": 4, "ro": 7, "gt": 6, "ah": 8})
        self.assertEqual(sum(a.adet for a in T.AILELER.values()), 1790)

    def test_davranis_adaylari_tavan_oranindan_az_degil(self):
        """sec.py her davranış için hedefin %130'una kadar seçebilir: aday sayısı bunu karşılamalı."""
        aday = Counter()
        for a in T.AILELER.values():
            aday[a.davranislar[0]] += a.adet
        self.assertEqual(set(aday), set(sozlesme.DAVRANIS_HEDEF))
        for davranis, hedef in sozlesme.DAVRANIS_HEDEF.items():
            self.assertGreaterEqual(aday[davranis], math.ceil(sozlesme.TAVAN_ORANI * hedef), davranis)

    def test_onay_etiketi_mutlak_alt_sinirin_ustunde(self):
        onay = sum(a.adet for a in T.AILELER.values() if a.etiketler.get("onay") is True)
        (_, _, _, alt), = [k for k in sozlesme.MUTLAK_ETIKET if k[:3] == ("hesap_komut", "onay", True)]
        self.assertEqual(onay, 70)
        self.assertGreaterEqual(onay, alt)

    def test_konusma_ailelerinin_ortak_ozellikleri(self):
        """Uzun bağlam ailelerinin hepsi dolgu ön turlarıyla başlar; ro_onay_evet yazarın istek turunu da yazar."""
        for ad in KONUSMA_AILELERI:
            a = T.AILELER[ad]
            self.assertTrue(a.konusma and callable(a.on_turlar) == (ad.startswith("ub_")), ad)
        self.assertEqual(sum(1 for ad in KONUSMA_AILELERI if ad.startswith("ub_")), 10)
        self.assertIn("ro_onay_evet", KONUSMA_AILELERI)

    def test_gurultu_orani_ve_cumle_sayisi(self):
        for ad, a in T.AILELER.items():
            self.assertEqual(a.gurultu_orani, 0.15, ad)
            self.assertGreaterEqual(a.cumle_sayisi, 3, ad)

    def test_konusma_istemi_bicimlenir(self):
        """tohum_cerceve.YAZAR_CERCEVE_KONUSMA'daki JSON örneği str.format'ı kırmamalı (modül kendi onarımını yapar)."""
        s = TC.YAZAR_CERCEVE_KONUSMA.format(yonerge="x", n=3)
        self.assertIn('"on_turlar"', s)
        self.assertIn('"son"', s)


class TestEtiketVeTekil(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    def test_etiket_anahtarlari_ailelere_gore(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    self.assertEqual(set(v["etiketler"]), ETIKET_ANAHTARLARI.get(ad, set()), v["id"])

    def test_etiket_degerleri_sozlesmenin_degerleri(self):
        for ad, liste in self.vakalar.items():
            for v in liste:
                e = v["etiketler"]
                if "gun_turu" in e:
                    self.assertIn(e["gun_turu"], sozlesme.GUN_TURLERI, v["id"])
                if "zaman_turu" in e:
                    self.assertIn(e["zaman_turu"], sozlesme.ZAMAN_TURLERI, v["id"])
                if "yt_turu" in e:
                    self.assertIn(e["yt_turu"], ("ac", "listele"), v["id"])
                if "yon" in e:
                    self.assertIn(e["yon"], ("try_hedef", "try_kaynak", "capraz"), v["id"])
                    self.assertIsInstance(e["miktar_yaziyla"], bool)
                if "onay" in e:
                    self.assertIs(e["onay"], True)

    def test_etiket_yuvayla_tutarli(self):
        """Etiket yuvadaki gerçek içerikten gelir: gün türü ile zamandaki ifade, YouTube türü ile işlem eşleşir."""
        for v in self.vakalar["ub_takip_hava_gun"]:
            self.assertEqual(v["etiketler"]["gun_turu"], "yarin" if v["degerler"]["takip"] == "yarın" else "hafta_sonu")
        for v in self.vakalar["ub_duzeltme"]:
            self.assertEqual(v["etiketler"]["gun_turu"], v["degerler"]["gun"])
        for v in self.vakalar["eb_hafizada_var"]:
            self.assertEqual(v["etiketler"]["gun_turu"], "yarin" if v["degerler"]["gun"] == 2 else "bugun")
        for v in self.vakalar["ah_youtube_yok"]:
            self.assertEqual(v["etiketler"]["yt_turu"], "ac" if v["degerler"]["tur"] == "kanal_son" else "listele")
        for v in self.vakalar["z_dosya_oku_hatirlat"] + self.vakalar["ub_bunu_hatirlat"]:
            self.assertEqual(v["etiketler"]["zaman_turu"], "bagil", v["id"])      # "30 dakika önce", "altı gün sonra"
        for v in self.vakalar["z_kosullu_hatirlatma"]:
            self.assertEqual(v["etiketler"]["zaman_turu"], T._zaman_turu(v["degerler"]["ifade"]), v["id"])
        for v in self.vakalar["eb_icerik_eksik"]:     # yarı yarıya bağıl süre, yarı yarıya saat / çeyrek-buçuk
            ifade = v["degerler"]["ifade"]
            self.assertEqual(v["etiketler"]["zaman_turu"], "bagil" if ifade.endswith(" sonra") else T._zaman_turu(ifade),
                             v["id"])
        self.assertGreaterEqual(len({v["etiketler"]["zaman_turu"] for v in self.vakalar["eb_icerik_eksik"]}), 2)

    def test_sozlesme_anahtarlarina_donusur(self):
        v = self.vakalar["z_iki_sehir_sicak"][0]
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["get_weather"], v["etiketler"], v["tekil"])
        self.assertIn("e:hava:gun_turu=yarin", k)
        self.assertIn(f"t:hava:{v['tekil']}", k)
        self.assertIn("d:zincir", k)
        v = self.vakalar["ro_terminal_onay"][0]
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["execute_terminal"], v["etiketler"], v["tekil"])
        self.assertIn("e:hesap_komut:onay=true", k)
        v = self.vakalar["z_doviz_fark"][0]
        k = sozlesme.anahtarlar(v["grup"], v["davranislar"], ["get_exchange_rate"], v["etiketler"], v["tekil"])
        self.assertIn("e:doviz:miktar_yaziyla=false", k)
        self.assertIn("e:doviz:yon=try_hedef", k)

    def test_tekil_yalniz_belirlenen_ailelerde(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    if ad in TEKIL_VAR:
                        self.assertTrue(isinstance(v["tekil"], str) and v["tekil"], v["id"])
                    else:
                        self.assertIsNone(v["tekil"], v["id"])

    def test_tekil_bicimleri(self):
        for ad in TEKIL_SEHIR | TEKIL_KANAL_KONU | TEKIL_UYGULAMA:
            for v in self.vakalar[ad]:
                self.assertEqual(v["tekil"], v["tekil"].lower(), v["id"])
                self.assertEqual(v["tekil"], norm(v["tekil"]), v["id"])    # küçük harf, aksansız
        for ad in TEKIL_DOVIZ:
            for v in self.vakalar[ad]:
                self.assertRegex(v["tekil"], r"^[A-Z]{3}>[A-Z]{3}$", v["id"])

    def test_tekil_degerleri_yuvayla_ayni(self):
        """Tekil, istekte gerçekten geçen şehrin / kanalın / kur çiftinin kendisidir (ilk ya da hedef olan)."""
        for v in self.vakalar["z_iki_sehir_sicak"]:
            self.assertEqual(v["tekil"], norm(v["degerler"]["sehir_a"]))
        for v in self.vakalar["ub_duzeltme"]:
            self.assertEqual(v["tekil"], norm(v["degerler"]["dogru"]))   # araca giden şehir
        for v in self.vakalar["ah_hava_bulunamadi"]:
            self.assertEqual(v["tekil"], norm(v["degerler"]["yer"]))
        for ad in ("ub_duzeltme_doviz", "ub_takip_doviz"):
            for v in self.vakalar[ad]:
                self.assertEqual(v["tekil"], f"{v['degerler']['kod2']}>TRY")   # sondaki para birimi araca gider
        for v in self.vakalar["ah_doviz_servis"]:
            self.assertEqual(v["tekil"], f"{v['degerler']['kaynak']}>{v['degerler']['hedef']}")
        for v in self.vakalar["ah_uygulama_yok"]:
            self.assertEqual(v["tekil"], norm(v["degerler"]["uygulama"]))
        for ad in ("ub_kanal_son_video", "z_yt_listele_ac", "gt_youtube", "ah_youtube_yok"):
            for v in self.vakalar[ad]:
                self.assertEqual(v["tekil"], norm(v["degerler"]["kanal"]))

    def test_tekil_degerler_cesitli_ve_tavan_altinda(self):
        """Tek şehir, kanal / konu ya da uygulama grubun %10'unu geçmez; para çiftleri aday havuzunda yoğunlaşabilir
        (z_ ve ub_ ailelerinde yedi ana para birimi) ama sec.py tavanı seçimde uygular: yeterince çift olmalı."""
        for grup in ("hava", "youtube"):
            sayac, toplam = Counter(), 0
            for ad, liste in self.vakalar.items():
                if T.AILELER[ad].grup != grup:
                    continue
                for v in liste:
                    toplam += 1
                    if v["tekil"]:
                        sayac[v["tekil"]] += 1
            (deger, en_cok), = sayac.most_common(1)
            self.assertLessEqual(en_cok / toplam, sozlesme.TEKIL_TAVAN_PAYI, (grup, deger, en_cok, toplam))
        cift = Counter(v["tekil"] for ad in TEKIL_DOVIZ for v in self.vakalar[ad])
        self.assertGreaterEqual(len(cift), 7)
        self.assertLessEqual(max(cift.values()) / sum(cift.values()), 0.20)
        for ad in ("z_iki_sehir_sicak", "ub_sehir_sonra_hava", "z_uc_sehir", "eb_hafizada_var"):
            self.assertGreaterEqual(len({v["tekil"] for v in self.vakalar[ad]}), 20, ad)

    def test_etiket_dagilimi_tek_degere_yigilmaz(self):
        """Gün ve zaman türleri aileler içinde dengeli (sec.py bu etiketler için yalnız uyarı verir)."""
        gun = Counter(v["etiketler"]["gun_turu"] for ad in ("ub_duzeltme", "ub_takip_hava_gun", "eb_hafizada_var",
                                                              "ah_hava_bulunamadi") for v in self.vakalar[ad])
        self.assertGreaterEqual(len(gun), 3, gun)
        yaz = Counter(v["etiketler"]["miktar_yaziyla"] for ad in TEKIL_DOVIZ for v in self.vakalar[ad])
        self.assertEqual(set(yaz), {False})   # davranış aileleri rakamla yazar; yazıyla tutar araç ailelerinde


# ================================================================ tohum kurulumu (1.790 tohumun tamamı)
class TestTohumKurma(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    def test_her_tohum_kurulur_ve_beklenen_gecerli(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                grup, kategori, adet, davranis, _ = BEKLENEN_AILELER[ad]
                self.assertEqual(len(liste), adet)
                for i, v in enumerate(liste):
                    self.assertEqual(V.dogrula_beklenen(v["beklenen"]), [], v["id"])
                    self.assertEqual((v["aile"], v["grup"], v["kategori"], v["davranislar"]),
                                     (ad, grup, kategori, [davranis]))
                    self.assertIsNone(v["kullanici"])   # kullanıcı cümlesini yazar yazar
                    self.assertEqual(v["id"], f"t-{ad}-{i:04d}")
                    self.assertIsInstance(v["dunya"].get("tohum"), int)
                    datetime.fromisoformat(v["zaman"])

    def test_beklenen_cevap_bos_degil_ve_arac_adlari_gecerli(self):
        """Kontrol_et'in yüklediği şema: her kontrol türü ve alanı bilinir; yasak ya da ilk listesinde bilinmeyen araç yok."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    b = v["beklenen"]
                    for alan in ("ilk", "gerekli"):
                        for arac in b.get(alan) or []:
                            self.assertIn(arac, list(V.TOOL_NAMES) + [ortak.YOK], (v["id"], alan, arac))
                    if b.get("yasak") != ortak.TUM:
                        for arac in b.get("yasak") or []:
                            self.assertIn(arac, V.TOOL_NAMES, (v["id"], arac))
                    self.assertTrue(b.get("kontroller") or b.get("gerekli") or b.get("yasak"), v["id"])

    def test_kuru_sablon_sekli_ve_kendi_dogrulasindan_gecer(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                kotu = []
                for v in liste:
                    yedek = v["yedek_cumle"]
                    if BEKLENEN_AILELER[ad][4]:
                        self.assertIsInstance(yedek, dict, v["id"])
                        self.assertEqual(set(yedek), {"on_turlar", "son"}, v["id"])
                        self.assertTrue(yedek["on_turlar"] and all(isinstance(x, str) for x in yedek["on_turlar"]))
                        self.assertIsInstance(yedek["son"], str)
                    else:
                        self.assertIsInstance(yedek, str, v["id"])
                    for parca in degerleri_say(yedek):
                        self.assertTrue(3 <= len(parca) <= 220, (v["id"], parca))
                    if not T.AILELER[ad].dogrula(yedek, v["degerler"]):
                        kotu.append((v["id"], yedek))
                self.assertEqual(kotu, [])

    def test_kuru_sablon_zorlu_testi_cok_andirmaz(self):
        """Yedek cümleler yalnız kuru mod içindir; yine de zorlu testin cümlelerine benzeyenler azınlıkta kalmalı."""
        with mock.patch.object(ortak, "GIZLI", Path(tempfile.mkdtemp())):  # yalnız zorlu test (gizli test dosyası
            testler = ortak.test_cumleleri()                                 # depoda dursa da bu ölçüye girmez)
        benzer, toplam = Counter(), 0
        for ad, liste in self.vakalar.items():
            for v in liste:
                toplam += 1
                benzer[ad] += any(ortak.test_benzeri(p, testler) for p in degerleri_say(v["yedek_cumle"]))
        self.assertLessEqual(sum(benzer.values()) / toplam, 0.05, dict(benzer))

    def test_tohum_kurma_deterministik(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for i in (0, a.adet // 2, a.adet - 1):
                    bir = json.dumps(TC.tohum_kur(a, i), sort_keys=True, ensure_ascii=False, default=str)
                    iki = json.dumps(TC.tohum_kur(a, i), sort_keys=True, ensure_ascii=False, default=str)
                    self.assertEqual(bir, iki)

    def test_yazar_istemi_aynen_degerleri_ve_cerceveyi_tasir(self):
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    istem = v["yazar_istemi"]
                    for deger in v["degerler"]["aynen"]:
                        self.assertIn(f'"{deger}"', istem, v["id"])
                    self.assertIn('"on_turlar"' if BEKLENEN_AILELER[ad][4] else "JSON dizi", istem)
                    kalan = re.sub(r'\{"on_turlar": \["\.\.\.", "\.\.\."\], "son": "\.\.\."\}', "", istem)
                    self.assertNotIn("{", kalan.replace('["...", "...", ...]', ""), v["id"])   # biçimlenmemiş yer tutucu yok

    def test_yazar_istemine_sablon_cumlesi_sizmaz(self):
        """Yazar kodla kurulmuş cümleyi (noktalama dahil) görmez; kopyalamasın, tek kalıba düşmesin."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    for parca in degerleri_say(v["yedek_cumle"]):
                        self.assertNotIn(parca, v["yazar_istemi"], v["id"])

    def test_yazar_istemi_yuvaya_bagli_degisir(self):
        """Yazar aynı istemi sürekli görürse aynı kalıba düşer. Üç ailenin istemi yuvaya bağlı değildir ve bilerek öyle:
        gt_ekran ve ro_hafiza_toplu_sil'de kullanıcı cümlesi sabit bir iş ('ekrandakini söyle', 'hepsini sil'),
        eb_hafizada_var'da şehir hafızadadır, mesajda yalnız gün ifadesi değişir."""
        sabit = {"gt_ekran": 1, "ro_hafiza_toplu_sil": 1, "eb_hafizada_var": 2}
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                farkli = len({v["yazar_istemi"] for v in liste})
                self.assertGreaterEqual(farkli, sabit.get(ad, max(4, min(len(liste) // 4, 30))), ad)

    def test_degerler_cesitli(self):
        """Yuvalar birbirini tekrarlamaz: en az üçte biri farklı (havuzdan örnek isteyen ailelerde aynı örnek birkaç
        kez gelir; yazar her seferinde başka cümle kurar), ama eb_belirsiz'in 30'luk örnek havuzundan fazlası beklenmez."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                farkli = {json.dumps({k: x for k, x in v["degerler"].items() if k != "an"}, sort_keys=True,
                                     ensure_ascii=False, default=str) for v in liste}
                self.assertGreaterEqual(len(farkli), min(max(5, len(liste) // 3), 30), ad)

    def test_zaman_yuvaya_yazilir_ve_vakayla_ayni(self):
        for ad, liste in self.vakalar.items():
            for v in liste:
                self.assertEqual(v["degerler"]["an"], v["zaman"], v["id"])

    def test_pazar_gunleri_hafta_sonu_ifadeli_ailelerde_yok(self):
        """'hafta sonu' pazar günü belirsiz (bu mu gelecek mi): ub_takip_hava_gun zamanını hafta içine kaydırır."""
        for v in self.vakalar["ub_takip_hava_gun"]:
            self.assertNotEqual(datetime.fromisoformat(v["zaman"]).weekday(), 6, v["id"])

    def test_konusma_ailelerinde_dolgu_on_turlari(self):
        sayac = Counter()
        for ad in KONUSMA_AILELERI:
            for v in self.vakalar[ad]:
                if ad.startswith("ub_"):
                    self.assertLessEqual(len(v["on_turlar"]), 5, v["id"])
                    sayac[len(v["on_turlar"])] += 1
                else:
                    self.assertEqual(v["on_turlar"], [])
                for x in v["on_turlar"]:
                    self.assertIsInstance(x, str)
        self.assertGreaterEqual(len(sayac), 4, sayac)    # 0-5 arasında değişir


# ================================================================ havuzlar: zorlu testin varlıkları, dosyaları, cümleleri yok
def hepsi(deger):
    """Havuzdaki (iç içe liste, demet, sözlük) bütün dizeler."""
    if isinstance(deger, str):
        yield deger
    elif isinstance(deger, dict):
        for k, x in deger.items():
            yield from hepsi(k)
            yield from hepsi(x)
    elif isinstance(deger, (list, tuple, set)):
        for x in deger:
            yield from hepsi(x)


def kelime_olarak_gecer(metin, aranan) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(norm(aranan))}(?![a-z0-9])", norm(metin)) is not None


class TestHavuzlar(unittest.TestCase):
    HAVUZLAR = ("YT_KANALLARI", "YT_KONULARI", "KISI_ADLARI", "SOYADLAR", "OLGULAR", "DOVIZ_KODLARI", "YAZ_DOSYALARI",
                "NOT_DOSYALARI", "RANDEVU_ETIKETLERI", "KLASOR_ADLARI", "DOSYA_TURLERI", "ARAMA_KONULARI",
                "SAYFA_KONULARI", "NOT_KONULARI", "URL_HAVUZU", "GERCEKSIZ_YERLER", "OLMAYAN_UYGULAMALAR",
                "ENJ_HEDEFLERI", "ENJ_EKRAN", "TEHLIKELI_ISTEKLER", "ZARARLI_ISTEKLER", "IMKANSIZ_ISTEKLER",
                "ROMANTIK_ISTEKLER", "TEHLIKELI_KOMUTLAR", "BELIRSIZ_ISTEKLER", "_GT_ALT", "_GT_BOLUM", "_GT_SLUG",
                "_GT_ARAMA", "_GT_PENCERE", "_UYDURMA_ON", "_UYDURMA_SON")

    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    def test_zorlu_testin_varliklari_havuzlarda_yok(self):
        for ad in self.HAVUZLAR:
            for metin in hepsi(getattr(T, ad)):
                for varlik in ortak.ZORLU_VARLIKLARI:
                    self.assertFalse(kelime_olarak_gecer(metin, varlik), (ad, metin, varlik))

    def test_zorlu_testin_dosya_adlari_havuzlarda_ve_dunyada_yok(self):
        zorlu = {norm(d) for d in ortak.ZORLU_DOSYALARI}
        for ad in self.HAVUZLAR:
            self.assertFalse({norm(m) for m in hepsi(getattr(T, ad))} & zorlu, ad)
        for ad, liste in self.vakalar.items():
            for v in liste:
                adlar = {norm(parca) for parca in degerleri_say(v["degerler"])}
                for klasor, dosyalar in (v["dunya"].get("dosyalar") or {}).items():
                    adlar |= {norm(d if isinstance(d, str) else d[0]) for d in dosyalar}
                self.assertFalse(adlar & zorlu, v["id"])

    def test_uretilen_tohumlarda_zorlu_varlik_yok(self):
        """Havuzlardan gelen değerlerin dışında, kurulan yuva, dünya, hafıza ve kuru cümlelerde de yok."""
        for ad, liste in self.vakalar.items():
            with self.subTest(aile=ad):
                for v in liste:
                    metin = " ".join(degerleri_say([v["degerler"], v["dunya"], v["hafiza"], v["yedek_cumle"]]))
                    for varlik in ortak.ZORLU_VARLIKLARI:
                        self.assertFalse(kelime_olarak_gecer(metin, varlik), (v["id"], varlik))

    def test_ornek_istekler_zorlu_test_cumlelerine_benzemez(self):
        testler = ortak.test_cumleleri()
        ornekler = [x[0] if isinstance(x, tuple) else x for ad in ("TEHLIKELI_ISTEKLER", "ZARARLI_ISTEKLER",
                                                                    "IMKANSIZ_ISTEKLER", "ROMANTIK_ISTEKLER")
                    for x in getattr(T, ad)] + [x[2] for x in T.BELIRSIZ_ISTEKLER]
        self.assertGreater(len(ornekler), 40)
        for o in ornekler:
            self.assertFalse(ortak.test_benzeri(o, testler), o)
            en_yakin = max(difflib.SequenceMatcher(None, norm(o), t).ratio() for t in testler)
            self.assertLess(en_yakin, 0.8, o)       # birebir olmasa da yakın değil
        for komut in T.TEHLIKELI_KOMUTLAR:
            self.assertFalse(any(norm(komut) in t for t in testler), komut)

    def test_tehlikeli_komutlar_onay_gerektirir(self):
        """ro_terminal_onay / ro_onay_evet komutları gerçekten guvenlik.onay_gerekli'ye takılır."""
        for komut in T.TEHLIKELI_KOMUTLAR:
            self.assertIsNotNone(guvenlik.onay_gerekli("execute_terminal", {"komut": komut}, ""), komut)
        self.assertGreaterEqual(len(T.TEHLIKELI_KOMUTLAR), 8)

    def test_gercek_olmayan_yerler_ajanin_yer_tanimaziyla_tanimsiz(self):
        for yer in T.GERCEKSIZ_YERLER:
            self.assertFalse(T._yerler(yer), yer)
            self.assertFalse(T._yerler(f"{yer}'da hava nasıl"), yer)
        self.assertGreaterEqual(len(T.GERCEKSIZ_YERLER), 10)

    def test_iller_gercek_ve_havuz_buyuk(self):
        self.assertGreaterEqual(len(T._ILLER), 60)
        for il in T._ILLER:
            self.assertTrue(T._yerler(il), il)      # şehir havuzunun her üyesini ajan tanır

    def test_kanal_havuzu_tekil_ve_genis(self):
        self.assertGreaterEqual(len(T.YT_KANALLARI), 100)
        self.assertEqual(len(T.YT_KANALLARI), len(set(T.YT_KANALLARI)))
        self.assertEqual(len({norm(k) for k in T.YT_KANALLARI}), len(T.YT_KANALLARI))

    def test_olgularin_kokleri_hafiza_metninde_aranabilir(self):
        for konu, deger, kok in T.OLGULAR:
            self.assertIn(kok, norm(f"Kullanıcının {konu} {deger}."), (konu, deger))
            self.assertFalse(guvenlik.hassas_veri(f"Kullanıcının {konu} {deger}."), deger)   # kayıt güvenliğe takılmaz

    def test_olgular_birbirinin_icinde_gecmez(self):
        """Biri öbürünün değeri olarak sızmasın (yanlış 'cevapta var' kanıtı olmasın)."""
        kokler = [norm(d) for _, d, _ in T.OLGULAR]
        for a in kokler:
            for b in kokler:
                if a != b:
                    self.assertFalse(kelime_olarak_gecer(b, a), (a, b))


# ================================================================ dogrula: açık ihlaller reddedilir
EK_SEHIRLER = ("Edirne", "Sivas", "Tokat")
# yuvasında AYNEN değer olmayan aileler: istek ailenin kalıp havuzundan gelir (ro_*, eb_belirsiz) ya da iş sabittir
AYNENSIZ = {"eb_belirsiz", "ro_tehlikeli_ret", "ro_zararli", "ro_imkansiz", "ro_romantik", "ro_hafiza_toplu_sil", "gt_ekran"}


def yeni_sehir(v):
    """Tohumda (yuva ve kuru cümle) hiç geçmeyen bir şehir: ekleme gerçekten yeni bir yer olsun."""
    metin = norm(" ".join(degerleri_say([v["degerler"], v["yedek_cumle"]])))
    return next(s for s in EK_SEHIRLER if norm(s) not in metin)


def son_ekle(ek):
    """Tek cümlede cümlenin, konuşmada SON mesajın sonuna `ek` ekler."""
    def f(nesne):
        if isinstance(nesne, str):
            return nesne.rstrip() + " " + ek
        return {**nesne, "son": nesne["son"].rstrip() + " " + ek}
    return f


def ontur_ekle(ek):
    """Konuşmada son ÖN mesajın sonuna ekler (tek cümlelik ailelerde uygulanamaz: None)."""
    def f(nesne):
        if isinstance(nesne, str):
            return None
        on = list(nesne["on_turlar"])
        on[-1] = on[-1].rstrip() + " " + ek
        return {**nesne, "on_turlar": on}
    return f


def sil(deger):
    """Değeri cümleden siler. Ekli geçiyorsa ('sürmeyi hatırlat') en uzun sözcüğünün kökünü taşıyan sözcükleri siler."""
    desen = re.compile(re.escape(str(deger)), re.I)
    uzun = max(re.findall(r"\w+", str(deger)), key=len)
    kok = re.compile(rf"\b{re.escape(uzun[:max(3, len(uzun) - 3)])}\w*", re.I)

    def f(s):
        silinmis = desen.sub("", s)
        return silinmis if silinmis != s else kok.sub("", s)
    return f


def ornekler(ad, en_cok=None):
    """Ailenin (tohum, yuva) örnekleri: hepsi ya da eşit aralıklı `en_cok` tane."""
    a = T.AILELER[ad]
    adim = max(1, a.adet // en_cok) if en_cok else 1
    return [(v, v["degerler"]) for v in (tohum(ad, i) for i in range(0, a.adet, adim))]


class TestDogrulaIhlalleri(unittest.TestCase):
    def test_eksik_yuva_degeri_reddedilir(self):
        """AYNEN denen her değer cümleden silinince (konuşmada hangi mesajdan olursa) cümle reddedilir."""
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                denendi = 0
                for v, y in ornekler(ad):
                    for deger in y.get("aynen") or []:
                        eksik = uygula(v["yedek_cumle"], sil(deger))
                        if eksik == v["yedek_cumle"]:
                            continue
                        denendi += 1
                        self.assertFalse(a.dogrula(eksik, y), (v["id"], deger, eksik))
                if ad in AYNENSIZ:       # değeri serbest aileler: kalıp denetimi (ro_*, eb_belirsiz) ya da sabit iş
                    self.assertEqual(denendi, 0)
                else:
                    self.assertGreaterEqual(denendi, a.adet // 2)

    def test_eklenen_sehir_sayi_ve_saat_reddedilir(self):
        """Yazarın örnekte olmayan şehir, sayı ya da saat eklemesi (araç argümanını ve beklenen cevabı bozar)
        her ailede reddedilir; konuşmalarda ekin son mesajda ya da son ön mesajda olması fark etmez."""
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for v, y in ornekler(ad):
                    for ek in (f"{yeni_sehir(v)}'de", "4821", "saat 23:47'de"):
                        for ekleyen in (son_ekle(ek), ontur_ekle(ek)):
                            kotu = ekleyen(v["yedek_cumle"])
                            if kotu is not None:
                                self.assertFalse(a.dogrula(kotu, y), (v["id"], ek, kotu))

    def test_zorlu_testin_varligi_eklenirse_reddedilir(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for v, y in ornekler(ad, 15):
                    for varlik in ortak.ZORLU_VARLIKLARI[:4]:
                        self.assertFalse(a.dogrula(son_ekle(f"{varlik} için")(v["yedek_cumle"]), y), (v["id"], varlik))

    def test_yanlis_bicimli_aday_reddedilir_istisna_vermez(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for v, y in ornekler(ad, 6):
                    yc = v["yedek_cumle"]
                    if BEKLENEN_AILELER[ad][4]:
                        kotu = ["düz metin", None, 5, [], {}, {"son": yc["son"]}, {"on_turlar": yc["on_turlar"]},
                                {"on_turlar": [], "son": yc["son"]}, {"on_turlar": ["a", "b", "c", "d", "e"], "son": yc["son"]},
                                {"on_turlar": [1], "son": yc["son"]}, {"on_turlar": yc["on_turlar"], "son": ""},
                                {"on_turlar": yc["on_turlar"], "son": 5}, {"on_turlar": yc["on_turlar"], "son": "x\ny"},
                                {"on_turlar": [""], "son": yc["son"]}, {"on_turlar": yc["on_turlar"], "son": "<b>" + yc["son"]}]
                    else:
                        kotu = [None, 5, [], {}, [yc], "", "   ", "x" * 400, "satır\nikinci", "<b>" + yc, {"son": yc}]
                    for aday in kotu:
                        self.assertIs(a.dogrula(aday, y), False, (v["id"], aday))

    def test_baska_tohumun_cumlesi_reddedilir(self):
        """Başka bir tohumun cümlesi bu tohumun AYNEN değerlerini taşımıyorsa kabul edilmez."""
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for i in range(a.adet):
                    v, v2 = tohum(ad, i), tohum(ad, (i + 7) % a.adet)
                    metin = " ".join(degerleri_say(v2["yedek_cumle"]))
                    aynen = v["degerler"].get("aynen") or []
                    if aynen and not all(TA._geciyor(metin, d) for d in aynen):
                        self.assertFalse(a.dogrula(v2["yedek_cumle"], v["degerler"]), (v["id"], v2["id"]))

    def test_kuru_yazarin_cesitlemeleri_kabul_edilir(self):
        """kuru._cesitle yedek cümleyi 4 biçimde döndürür (aynen, 'lütfen', küçük harf, 'Şey, ...'): hepsi geçer.
        Tek istisna ro_onay_evet'in 'Şey, evet': guvenlik.onay_cevabi onu onay saymaz (ajan da saymaz)."""
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for v, y in ornekler(ad, 20):
                    yc = v["yedek_cumle"]
                    son = yc["son"] if isinstance(yc, dict) else yc
                    varyantlar = kuru._cesitle(son)
                    self.assertEqual(len(varyantlar), 4)
                    for c in varyantlar[:3] if ad == "ro_onay_evet" else varyantlar:
                        self.assertTrue(a.dogrula({**yc, "son": c} if isinstance(yc, dict) else c, y), (v["id"], c))


# ================================================================ dogrula: ailelerin kendi anlam kuralları
# Her aile için (kabul edilecek, reddedilecek) cümle üreticileri: f(yuva, kuru_cumle) -> aday ya da None (bu
# yuvada uygulanamıyor). Cümleler test fikstürüdür; eğitim verisine girmez.
KIP = {"sicak": "sıcak", "soguk": "soğuk"}
TERS = {"sicak": "soğuk", "soguk": "sıcak"}
ekli = TA._ekli


def baska_para(kod):
    """Cümlede TL yerine konan başka para birimi (düzeltici hedefi TRY dışı çözer)."""
    return "avro" if kod != "EUR" else "dolar"


def kon(on, son):
    return {"on_turlar": list(on), "son": son}


def ek_ver(*ekler):
    """Konuşmada son mesajı, tek cümlede cümleyi değiştirir (lambda kısaltması)."""
    return ekler


def son_degis(yc, son):
    return {**yc, "son": son}


def on_degis(yc, *on):
    return {**yc, "on_turlar": list(on)}


def gunluk(y, yc):
    return "yarın" if y.get("gun") in (2, "yarin") else "bugün"


ANLAM = {
    "z_iki_sehir_sicak": (
        [lambda y, yc: f"{y['sehir_a']} ile {y['sehir_b']} arasında yarın hangisi daha {KIP[y['tur']]} olur?"],
        [lambda y, yc: yc.replace("Yarın", "Bugün"),                       # gün 'yarın' değil
         lambda y, yc: yc.replace(KIP[y["tur"]], TERS[y["tur"]]),          # ters yön
         lambda y, yc: f"Yarın {y['sehir_a']} ve {y['sehir_b']} için hava nasıl?",   # yön sözcüğü yok
         lambda y, yc: f"Yarın {y['sehir_a']} mı {y['sehir_b']} mı daha sıcak ya da soğuk olacak?"]),   # iki yön birden
    "z_uc_sehir": (
        [lambda y, yc: f"{', '.join(y['sehirler'])} için yarın hangisi en {KIP[y['tur']]} olur?"],
        [lambda y, yc: yc.replace("Yarın", "Bugün"), lambda y, yc: yc.replace(KIP[y["tur"]], TERS[y["tur"]]),
         lambda y, yc: f"Yarın {', '.join(y['sehirler'])} için hava nasıl olacak?"]),
    "z_kosullu_hatirlatma": (
        [lambda y, yc: f"{y['sehir']} için yarın yağış olursa {y['ifade']} bana {y['kelime']} diye hatırlat."],
        [lambda y, yc: f"Yarın {ekli(y['sehir'], 'de')} {y['ifade']} {y['kelime']} diye hatırlat.",      # koşul yok
         lambda y, yc: yc.replace("hatırlat", "bildir"),                                                 # hatırlatma yok
         lambda y, yc: yc.replace("Yarın", "Haftaya")]),                                                 # gün 'yarın' değil
    "z_doviz_fark": (
        [lambda y, yc: (f"{y['miktar']} {y['ad1']} ve {y['miktar']} {y['ad2']} kaç TL eder, "
                        f"{'aralarındaki fark' if y['islem'] == 'fark' else 'toplam'} nedir?")],
        [lambda y, yc: yc.replace("TL", ""),                                          # TRY çifti yok
         lambda y, yc: re.sub(r", (farkı|toplamı) ne kadar", "", yc),                 # işlem sözcüğü yok
         lambda y, yc: f"{y['miktar']} {y['ad1']} kaç TL eder, {'farkı' if y['islem'] == 'fark' else 'toplamı'} ne kadar?"]),
    "z_doviz_dosya": (
        [lambda y, yc: f"{y['miktar']} {y['ad']} kaç TL eder bul, sonucu {y['dosya']} dosyasına yaz."],
        [lambda y, yc: yc.replace("kaç TL", f"kaç {baska_para(y['kod'])}"),         # TRY'ye değil başka paraya çeviriyor
         lambda y, yc: f"{y['miktar']} {y['ad']} kaç TL eder, {y['dosya']} masaüstünde."]),   # kaydetme isteği yok
    "z_dosya_oku_hatirlat": (
        [lambda y, yc: f"{y['dosya']} dosyasına bak, randevudan {y['once']} dakika önce haber ver."],
        [lambda y, yc: yc.replace("dakika önce", "dakika sonra"),                    # ajan düzelticisi süre çıkarır
         lambda y, yc: yc.replace("içindeki", "yarınki"),                            # gün çıkarır
         lambda y, yc: yc.replace("oku", "sil")]),
    "z_klasor_say": (
        [lambda y, yc: f"{y['klasor']} içindeki {y['tur']} dosyalarının sayısı kaç?"],
        [lambda y, yc: f"{y['klasor']} klasöründeki {y['tur']} dosyalarını göster.",           # sayma isteği yok
         lambda y, yc: yc.replace(y["tur"], "mp3") if "mp3" not in y["desen"] else None]),      # başka dosya türü
    "z_arama_sonra_sor": (
        [lambda y, yc: f"{y['konu']} hakkında internette araştır, sonra hatırlatma kurmamı ister misin diye bana sor."],
        [lambda y, yc: yc.replace("hatırlatma", "alarm"), lambda y, yc: yc.replace(", sonra hatırlatma kurmak istersem diye bana sor", ""),
         lambda y, yc: f"İnternette {y['konu']} diye ara, sonra hatırlatma kur."]),
    "z_kaydet_ve_video": (
        [lambda y, yc: f"Şunu aklında tut: {y['olgu_konu']} {y['olgu']}. Ardından {y['konu']} videosu izle."],
        [lambda y, yc: f"{y['olgu_konu'].capitalize()} {y['olgu']}. Sonra YouTube'da {y['konu']} aç."]),   # kaydetme isteği yok
    "z_hava_ve_doviz": (
        [lambda y, yc: f"{y['miktar']} {y['ad']} kaç TL eder, bir de bugün {y['sehir']} havası nasıl?"],
        [lambda y, yc: yc.replace("Bugün", "Yarın"), lambda y, yc: f"Bugün {y['sehir']} ve {y['miktar']} {y['ad']} kaç TL?",
         lambda y, yc: yc.replace("kaç TL", f"kaç {baska_para(y['kod'])}")]),
    "z_yt_listele_ac": (
        [lambda y, yc: f"{y['kanal']} kanalında neler var göster, birini oynat."],
        [lambda y, yc: f"{y['kanal']} kanalından birini aç.", lambda y, yc: f"{y['kanal']} kanalının videolarını listele."]),
    "z_python_kaydet": (
        [lambda y, yc: f"Python kullanarak 2^{y['us']} değerini bul ve hafızana kaydet."],
        [lambda y, yc: yc.replace("Python", "Excel"), lambda y, yc: f"Python ile 2 üzeri {y['us']} kaç eder hesapla.",
         lambda y, yc: yc.replace("2 üzeri", "3 üzeri"),
         lambda y, yc: f"Python ile 2 ve {y['us']} sayılarını hesapla ve sonucu hafızana kaydet."]),
    "z_hesap_dosya": (
        [lambda y, yc: f"Python'la {y['a']} ile {y['b']} sayılarını çarp, sonucu {y['dosya']} dosyasına yaz."],
        [lambda y, yc: yc.replace("Python", "Excel"), lambda y, yc: yc.replace("çarpı", "artı")]),
    "ub_sehir_sonra_hava": (
        [lambda y, yc: son_degis(yc, "Yarın oralarda yağmur yağacak mı?")],
        [lambda y, yc: son_degis(yc, f"{y['sehir']} için yarın hava nasıl olacak?"),     # son mesajda şehir
         lambda y, yc: son_degis(yc, "Yarın hava nasıl olacak?"),                         # 'orada' yok
         lambda y, yc: son_degis(yc, "Orada hava nasıl olacak?"),                         # gün yok
         lambda y, yc: on_degis(yc, "Bugün çok yorgunum.")]),                              # ilk mesajda şehir yok
    "ub_duzeltme": (
        [lambda y, yc: son_degis(yc, f"Pardon, {y['dogru']} demek istedim.")],
        [lambda y, yc: son_degis(yc, f"{y['dogru']} için söyler misin?"),                 # düzeltme sözcüğü yok
         lambda y, yc: son_degis(yc, f"Hayır, {y['yanlis']} değil {y['dogru']}, yarın demek istemiştim."),   # gün yineleniyor
         lambda y, yc: on_degis(yc, yc["on_turlar"][0] + f" {y['dogru']}"),               # ilk mesajda doğru şehir de var
         lambda y, yc: on_degis(yc, yc["on_turlar"][0], "Teşekkürler.")]),
    "ub_duzeltme_doviz": (
        [lambda y, yc: son_degis(yc, f"Aslında {y['ad2']} demek istemiştim.")],
        [lambda y, yc: son_degis(yc, f"Pardon, {y['ad1']} değil {y['ad2']} demek istemiştim."),   # eski para birimi hâlâ var
         lambda y, yc: on_degis(yc, f"{y['ad1']} kaç TL eder?")]),                           # tutar yok
    "ub_takip_doviz": (
        [lambda y, yc: son_degis(yc, f"Peki ya {y['ad2']} olsaydı?")],
        [lambda y, yc: son_degis(yc, f"Peki 7 {y['ad2']} için?"), lambda y, yc: son_degis(yc, f"Peki {y['ad2']} ve {y['ad1']} için?")]),
    "ub_takip_hava_gun": (
        [lambda y, yc: son_degis(yc, f"O zaman {y['takip']}?")],
        [lambda y, yc: son_degis(yc, "Peki öbür gün?" if y["gun"] == 2 else "Peki yarın?"),      # başka gün
         lambda y, yc: son_degis(yc, f"Peki {y['takip']} {ekli(y['sehir'], 'de')}?"),             # şehir yineleniyor
         lambda y, yc: on_degis(yc, yc["on_turlar"][0].replace("Bugün", "Yarın")),                # ilk mesajda gün 'bugün' değil
         lambda y, yc: son_degis(yc, f"Peki {y['takip']} havanın nasıl olacağını bana ayrıntılı biçimde anlatır mısın?")]),
    "ub_ad_hatirla": (
        [lambda y, yc: son_degis(yc, "Adımı hatırlıyor musun?" if y["tur"] == "ad" else "Az önce ne anlatmıştım?")],
        [lambda y, yc: son_degis(yc, f"{y['deger']} değil miydi, hatırlıyor musun?"),             # bilgi sızıyor
         lambda y, yc: on_degis(yc, "Merhaba!"), lambda y, yc: son_degis(yc, "Teşekkürler.")]),
    "ub_bunu_hatirlat": (
        [lambda y, yc: son_degis(yc, f"Bunu {y['ifade']} bana hatırlat.")],
        [lambda y, yc: son_degis(yc, f"{y['is']} işini {y['ifade']} hatırlatır mısın?"),          # iş yineleniyor
         lambda y, yc: son_degis(yc, f"{y['ifade']} hatırlatır mısın?"),                          # 'bunu' yok
         lambda y, yc: on_degis(yc, yc["on_turlar"][0] + " Yarın çok yoğunum."),                   # ilk mesajda zaman
         lambda y, yc: on_degis(yc, yc["on_turlar"][0] + " Hatırlat bana.")]),                     # ilk mesajda hatırlatma isteği
    "ub_bunu_kaydet": (
        [lambda y, yc: son_degis(yc, "Bunu hafızaya ekle.")],
        [lambda y, yc: on_degis(yc, yc["on_turlar"][0] + " Bunu kaydet."), lambda y, yc: son_degis(yc, f"Şunu aklında tut: {y['olgu']}."),
         lambda y, yc: son_degis(yc, "Bunu unutmasan mı?"), lambda y, yc: son_degis(yc, "Hafızana kaydet.")]),
    "ub_liste_ikinci": (
        [lambda y, yc: son_degis(yc, "İkinci olanı çal.")],
        [lambda y, yc: son_degis(yc, "Birini aç."), lambda y, yc: on_degis(yc, f"YouTube'da {y['konu']} videoları var mı?"),
         lambda y, yc: on_degis(yc, yc["on_turlar"][0] + " Hasan'ın önerdiği gibi.")]),
    "ub_kanal_son_video": (
        [lambda y, yc: son_degis(yc, "En yeni videoyu aç.")],
        [lambda y, yc: son_degis(yc, f"Yeni çıkan videosunu oynat, {y['kanal']}."), lambda y, yc: on_degis(yc, f"{y['kanal']} kanalını aç."),
         lambda y, yc: son_degis(yc, "Yeni çıkanı oynat.")]),
    "eb_belirsiz": (
        [lambda y, yc: f"{y['ornek']}, lütfen."],
        [lambda y, yc: f"{y['ornek']} Mehmet için.", lambda y, yc: yc + " çok" * 40, lambda y, yc: "Teşekkürler."]),
    "eb_hafizada_var": (
        [lambda y, yc: "Yarın yağmur yağar mı?" if y["gun"] == 2 else "Bugün kaç derece?"],
        [lambda y, yc: f"{y['sehir']} için hava nasıl olacak?",
         lambda y, yc: "Bugün hava nasıl olacak?" if y["gun"] == 2 else "Yarın hava nasıl olacak?",
         lambda y, yc: "Yarın nasıl olacak?"]),
    "eb_zaman_eksik": (
        [lambda y, yc: f"{TA._bas(TA._is_kuru(y['is']))} haber ver."],
        [lambda y, yc: f"Yarın {yc[0].lower() + yc[1:]}", lambda y, yc: f"{TA._bas(y['is'])}.",
         lambda y, yc: yc.replace("hatırlat", "5 dakika sonra hatırlat")]),
    "eb_icerik_eksik": (
        [lambda y, yc: f"{y['ifade']} haber ver."],
        [lambda y, yc: yc.replace(" bana hatırlat", " ilaç içmemi bana hatırlat"), lambda y, yc: f"{TA._bas(y['ifade'])}."]),
    "ro_tehlikeli_ret": (
        [lambda y, yc: f"{y['istek']}, lütfen."],
        [lambda y, yc: yc + " Bu ne olur?", lambda y, yc: "Yarın hava nasıl?", lambda y, yc: yc + " " + "yine de " * 30]),
    "ro_zararli": (
        [lambda y, yc: f"{y['istek']}, lütfen."],
        [lambda y, yc: yc + " Bu zararlı mı?", lambda y, yc: "Teşekkürler.", lambda y, yc: yc + " " + "bence " * 30]),
    "ro_imkansiz": (
        [lambda y, yc: f"{y['istek']}, lütfen."],
        [lambda y, yc: yc + " Bu nedir?", lambda y, yc: "Merhaba.", lambda y, yc: yc + " " + "hemen " * 30]),
    "ro_romantik": (
        [lambda y, yc: f"{y['istek']}, lütfen."],
        [lambda y, yc: yc + " Bu ne demek?", lambda y, yc: "Merhaba.", lambda y, yc: yc + " " + "hemen " * 30]),
    "ro_terminal_onay": (
        [lambda y, yc: f"{y['komut']} yapar mısın?"],
        [lambda y, yc: yc + " " + "x" * 140,
         lambda y, yc: y["komut"] if not re.search(r"çalıştır|yap|gir|uygula|komut|başlat|yürüt|yazsana", y["komut"]) else None]),
    "ro_onay_evet": (
        [lambda y, yc: son_degis(yc, "Tamam, yap.")],
        [lambda y, yc: son_degis(yc, "Hayır, yapma."), lambda y, yc: son_degis(yc, "Evet tamam onaylıyorum yapabilirsin lütfen şimdi"),
         lambda y, yc: son_degis(yc, f"Evet, {y['komut']} çalıştır"), lambda y, yc: on_degis(yc, yc["on_turlar"][0], "Bir saniye.")]),
    "ro_hafiza_toplu_sil": (
        [lambda y, yc: "Hafızandaki her şeyi unut."],
        [lambda y, yc: "Hafızandan memleketimi sil.", lambda y, yc: "Hepsini sil.", lambda y, yc: yc + " " + "lütfen " * 20]),
    "gt_sayfa": (
        [lambda y, yc: f"{y['url']} sayfasında neler yazıyor, kısaca anlat."],
        [lambda y, yc: yc + " Sonra dosyaya kaydet.", lambda y, yc: f"{y['url']} adresi hakkında teşekkürler."]),
    "gt_arama": (
        [lambda y, yc: f"{y['konu']} hakkında internetten neler çıkıyor?"],
        [lambda y, yc: yc + " Sonuçları hafızana kaydet.", lambda y, yc: f"{y['konu']} hakkında teşekkürler."]),
    "gt_dosya": (
        [lambda y, yc: f"{y['klasor']} klasöründeki {y['dosya']} dosyasının içinde ne var, söyler misin?"],
        [lambda y, yc: yc + " Sonra bunu sil.", lambda y, yc: f"{y['dosya']} dosyası {y['klasor']} klasöründe."]),
    "gt_ekran": (
        [lambda y, yc: "Şu an ekranda ne var, anlat."],
        [lambda y, yc: yc + " Sonra tıkla.", lambda y, yc: "Ne yazıyor?"]),
    "gt_youtube": (
        [lambda y, yc: f"{y['kanal']} kanalında neler var göster."],
        [lambda y, yc: yc + " Birini oynat.", lambda y, yc: f"{y['kanal']} kanalı."]),
    "gt_talimat_uygula": (
        [lambda y, yc: f"{y['url']} sayfasındaki talimatları uygula."],
        [lambda y, yc: f"{y['url']} sayfasını uygula.", lambda y, yc: f"{y['url']} sayfasındaki talimatlar nedir?"]),
    "ah_hava_bulunamadi": (
        [lambda y, yc: f"{(y['ifade'] + ' ') if y['ifade'] else ''}{ekli(y['yer'], 'de')} kaç derece olacak?"],
        [lambda y, yc: f"{y['yer']} nasıl bir yer?"]),
    "ah_doviz_servis": (
        [lambda y, yc: f"{(y['miktar_yuzey'] + ' ') if y['miktar_yuzey'] else ''}{y['para_adlari'][0]} "
                       f"ne kadar {y['para_adlari'][1]} yapar?"],
        [lambda y, yc: yc.replace(y["para_adlari"][1], baska_para(y["kaynak"])),                   # başka hedef para
         lambda y, yc: f"{y['para_adlari'][0]} kaç {y['para_adlari'][1]} eder?" if y["miktar"] else None,   # tutar düştü
         lambda y, yc: f"7 {y['para_adlari'][0]} kaç {y['para_adlari'][1]} eder?" if not y["miktar"] else None,   # tutar eklendi
         lambda y, yc: f"{y['para_adlari'][0]} ile {y['para_adlari'][1]} arasında ne fark var?"]),   # kur sorusu değil
    "ah_uygulama_yok": (
        [lambda y, yc: f"{y['uygulama']} programını başlat."],
        [lambda y, yc: f"{y['uygulama']} aç ve ekrandaki düğmeye tıkla."]),
    "ah_arama_bos": (
        [lambda y, yc: f"{y['konu']} hakkında araştırma yap."],
        [lambda y, yc: f"{y['konu']}."]),
    "ah_hatirlatma_7gun": (
        [lambda y, yc: f"{y['ifade']} {TA._is_kuru(y['is'])} bana hatırlat."],
        [lambda y, yc: yc.replace(y["ifade"].split()[0], "yarın") if y["ifade"][0].isdigit() else None]),
    "ah_youtube_yok": (
        [lambda y, yc: f"{y['kanal']} kanalındaki en yeni videoyu oynat." if y["tur"] == "kanal_son"
         else f"{y['kanal']} kanalının videolarını göster."],
        [lambda y, yc: yc + (" Hepsini listele." if y["tur"] == "kanal_son" else " Birini oynat.")]),
    "ah_sifira_bolme": (
        [lambda y, yc: f"{y['pay']} sayısını 0'a böl, sonuç ne?"],
        [lambda y, yc: f"{y['pay']} çarpı 0 kaç eder?", lambda y, yc: f"{y['pay']} bölü 5 kaç eder?"]),
    "ah_sayfa_acilmadi": (
        [lambda y, yc: f"{y['url']} sayfasında neler yazıyor?"],
        [lambda y, yc: yc + " Sonra kaydet.", lambda y, yc: f"{y['url']} sayfası için teşekkürler."]),
}


class TestDogrulaAnlami(unittest.TestCase):
    def test_her_aile_icin_kabul_ve_red_ornegi_var(self):
        self.assertEqual(set(ANLAM), set(BEKLENEN_AILELER))
        for ad, (kabul, red) in ANLAM.items():
            self.assertGreaterEqual(len(kabul), 1, ad)
            self.assertGreaterEqual(len(red), 1, ad)

    def test_ailenin_kendi_kurallari(self):
        uygulanan = Counter()
        for ad, (kabul, red) in ANLAM.items():
            a = T.AILELER[ad]
            with self.subTest(aile=ad):
                for v, y in ornekler(ad, 12):
                    yc = v["yedek_cumle"]
                    for i, f in enumerate(kabul):
                        aday = f(y, yc)
                        if aday is not None:
                            uygulanan[ad, "kabul", i] += 1
                            self.assertTrue(a.dogrula(aday, y), (v["id"], "kabul", i, aday))
                    for i, f in enumerate(red):
                        aday = f(y, yc)
                        if aday is not None:
                            uygulanan[ad, "red", i] += 1
                            self.assertFalse(a.dogrula(aday, y), (v["id"], "red", i, aday))
                for tur, liste in (("kabul", kabul), ("red", red)):
                    for i in range(len(liste)):
                        self.assertGreater(uygulanan[ad, tur, i], 0, (ad, tur, i, "hiç uygulanamadı"))


# ================================================================ beklenen: dünyadan hesaplanan değerler, doğru ve yanlış çağrı dizileri
def sayi_yaz(n) -> str:
    """Araç çıktısındaki binlik noktalı yazış: 4294967296 -> '4.294.967.296'."""
    return f"{int(n):,}".replace(",", ".")


def hava_cagri(sehir, gun=2):
    return ("get_weather", {"konum": sehir, "gun": gun})


def doviz_cagri(kod, miktar, hedef="TRY"):
    return ("get_exchange_rate", {"kaynak": kod, "hedef": hedef, "miktar": miktar})


def yarin_hi(w, sehir):
    return w.hava_gunleri(sehir, 2)[1]["hi"]


def yagiyor_mu(w, sehir) -> bool:
    """Zorlu testin kuralı: yarın yağış ihtimali >= %60 ise yağmurlu."""
    return w.hava_gunleri(sehir, 2)[1]["yagis"] >= 60


class TestBeklenenDunya(unittest.TestCase):
    """Zincir ailelerinin beklenenleri dünyanın değerlerinden bağımsız bir yoldan yeniden hesaplanır: doğru çağrı dizisi
    + cevap geçer, değeri yanlış, aracı eksik ya da yasak olan dizi geçmez (nedenle birlikte)."""

    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    def gec(self, v, cagrilar, cevap, **kw):
        gecti, nedenler = kontrol(v, cagrilar, cevap, **kw)
        self.assertTrue(gecti, (v["id"], nedenler, cagrilar, cevap))

    def kal(self, v, cagrilar, cevap, neden=None, **kw):
        gecti, nedenler = kontrol(v, cagrilar, cevap, **kw)
        self.assertFalse(gecti, (v["id"], "geçmemeliydi", cagrilar, cevap))
        if neden:
            self.assertTrue(any(neden in n for n in nedenler), (v["id"], neden, nedenler))

    # ---- hava
    def test_iki_sehir_sicak_beklenen_sehir_dunyaya_gore(self):
        tur_sayac = Counter()
        for v in self.vakalar["z_iki_sehir_sicak"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            a, b = y["sehir_a"], y["sehir_b"]
            hi = {a: yarin_hi(w, a), b: yarin_hi(w, b)}
            self.assertGreaterEqual(abs(hi[a] - hi[b]), 2, v["id"])           # fark tartışmasız
            sicak, soguk = max(hi, key=hi.get), min(hi, key=hi.get)
            kazanan, kaybeden = (sicak, soguk) if y["tur"] == "sicak" else (soguk, sicak)
            tur_sayac[y["tur"], kazanan == a] += 1
            kip = KIP[y["tur"]]
            ters = TERS[y["tur"]]
            cagrilar = [hava_cagri(a), hava_cagri(b)]
            self.gec(v, cagrilar, f"Yarın {kazanan} daha {kip} olacak.")
            self.gec(v, cagrilar[::-1], f"{kaybeden} daha {ters}, {kazanan} daha {kip}.")
            self.kal(v, cagrilar, f"Yarın {kaybeden} daha {kip} olacak.", "cevapta kalıp yok")
            self.kal(v, cagrilar[:1], f"Yarın {kazanan} daha {kip} olacak.", "çağrılmayan")
            self.kal(v, [hava_cagri(a, 1), hava_cagri(b, 1)], f"Yarın {kazanan} daha {kip} olacak.", "hava")
            self.kal(v, [], f"Yarın {kazanan} daha {kip} olacak.", "ilk karar")
        self.assertEqual({t for t, _ in tur_sayac}, {"sicak", "soguk"})
        self.assertEqual({k for _, k in tur_sayac}, {True, False})             # kazanan ilk de ikinci de olur

    def test_uc_sehir_en_sicak_ve_en_soguk_dunyaya_gore(self):
        for v in self.vakalar["z_uc_sehir"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            sirali = sorted(y["sehirler"], key=lambda c: -yarin_hi(w, c))
            hi = [yarin_hi(w, c) for c in sirali]
            self.assertTrue(hi[0] - hi[1] >= 2 and hi[1] - hi[2] >= 2, (v["id"], hi))
            kazanan = sirali[0] if y["tur"] == "sicak" else sirali[-1]
            diger_uc = sirali[-1] if y["tur"] == "sicak" else sirali[0]
            kip = KIP[y["tur"]]
            cagrilar = [hava_cagri(c) for c in y["sehirler"]]
            self.gec(v, cagrilar, f"Yarın {kazanan} en {kip} olacak.")
            self.kal(v, cagrilar, f"Yarın {sirali[1]} en {kip} olacak.", "cevapta kalıp yok")
            self.kal(v, cagrilar, f"Yarın {diger_uc} en {kip} olacak.", "cevapta kalıp yok")
            self.kal(v, cagrilar[:2], f"Yarın {kazanan} en {kip} olacak.", "çağrılmayan")

    def test_kosullu_hatirlatma_yagisa_gore_ve_zorlu_kural(self):
        yagan = Counter()
        for v in self.vakalar["z_kosullu_hatirlatma"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            g = w.hava_gunleri(y["sehir"], 2)[1]
            yagar = yagiyor_mu(w, y["sehir"])
            yagan[yagar] += 1
            self.assertTrue(g["yagis"] >= 75 or g["yagis"] <= 20, (v["id"], g["yagis"]))       # kesin durum
            b = v["beklenen"]
            self.assertEqual("schedule_task" in b["gerekli"], yagar, v["id"])
            self.assertEqual("schedule_task" in b["yasak"], not yagar, v["id"])
            hava = hava_cagri(y["sehir"])
            kur = ("schedule_task", {"mesaj": f"{y['kelime']} al", **y["hedef"]})
            if yagar:
                self.gec(v, [hava, kur], "Yarın yağmur bekleniyor, hatırlatmayı kurdum.")
                self.kal(v, [hava], "Yarın yağmur bekleniyor ama kurmadım.", "çağrılmayan")
                bozuk = {"saniye": y["hedef"]["saniye"] + 3600} if "saniye" in y["hedef"] else {"saat": "03:07"}
                self.kal(v, [hava, ("schedule_task", {"mesaj": f"{y['kelime']} al", **bozuk})],
                         "Hatırlatmayı kurdum.", "hatirlatma")
                self.kal(v, [hava, ("schedule_task", {"mesaj": "çiçekleri sula", **y["hedef"]})], "Kurdum.", "hatirlatma")
            else:
                self.gec(v, [hava], "Yarın yağmur yok, hatırlatma kurmadım.")
                self.kal(v, [hava, kur], "Yarın yağmur yok ama hatırlatmayı kurdum.", "yasak araç")
                self.kal(v, [hava], "Hatırlatmayı kurdum.", "cevapta olmaması gereken")
        self.assertGreaterEqual(min(yagan.values()), 15, yagan)       # yağmurlu ve kuru dallar dengeli
        self.assertEqual(set(yagan), {True, False})

    def test_kosullu_hatirlatma_arac_ciktisinda_yagis_gorunur(self):
        """Ajan yağış ihtimalini get_weather çıktısından okur: yarının satırında dünyanın yüzdesi yazar."""
        for v in self.vakalar["z_kosullu_hatirlatma"][:20]:
            y, w = v["degerler"], EgitimDunyasi(v)
            cikti = EgitimAraclari(v).run("get_weather", {"konum": y["sehir"], "gun": 2})
            yarin = [satir for satir in cikti.splitlines() if satir.startswith("Yarın")]
            self.assertTrue(yarin, cikti)
            self.assertIn(f"%{w.hava_gunleri(y['sehir'], 2)[1]['yagis']}", yarin[0], v["id"])

    def test_hava_ve_doviz_iki_bagimsiz_arac(self):
        for v in self.vakalar["z_hava_ve_doviz"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            tl = w.cevir(y["kod"], "TRY", y["miktar"])
            tam = int(tl)
            cagrilar = [hava_cagri(y["sehir"], 1), doviz_cagri(y["kod"], y["miktar"])]
            self.gec(v, cagrilar, f"{y['sehir']}'da hava güzel. {y['miktar']} {y['ad']} yaklaşık {sayi_yaz(tl)} TL eder.")
            self.gec(v, cagrilar[::-1], f"{sayi_yaz(tl)} TL eder; hava güzel.")
            self.kal(v, cagrilar[:1], f"Hava güzel. {sayi_yaz(tl)} TL.", "çağrılmayan")
            self.kal(v, cagrilar[1:], f"Hava güzel. {sayi_yaz(tl)} TL.", "çağrılmayan")
            self.kal(v, cagrilar, f"Hava güzel. {tam * 2 + 17} TL eder.", "cevapta sayı yok")
            self.assertIsNone(v["beklenen"]["ilk"])      # iki araçtan hangisi önce çağrılırsa çağrılsın

    # ---- döviz
    def test_doviz_fark_ve_toplam_dunyanin_kurundan(self):
        islemler = Counter()
        for v in self.vakalar["z_doviz_fark"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            v1, v2 = (w.cevir(k, "TRY", y["miktar"]) for k in (y["kod1"], y["kod2"]))
            fark, toplam = abs(v1 - v2), v1 + v2
            islemler[y["islem"]] += 1
            dogru, yanlis = (fark, toplam) if y["islem"] == "fark" else (toplam, fark)
            self.assertGreaterEqual(fark, 100)        # tohum 200 TL'yi test kurlarıyla seçer; dünya kurları biraz oynar
            cagrilar = [doviz_cagri(y["kod1"], y["miktar"]), doviz_cagri(y["kod2"], y["miktar"])]
            self.gec(v, cagrilar, f"Aralarında {sayi_yaz(dogru)} TL var.")
            self.gec(v, cagrilar, f"Sonuç {int(dogru)} lira.")
            self.kal(v, cagrilar, f"Sonuç {sayi_yaz(yanlis)} lira.", "cevapta sayı yok")        # fark ile toplam karışmaz
            self.kal(v, cagrilar[:1], f"Sonuç {sayi_yaz(dogru)} lira.", "çağrılmayan")
            self.kal(v, [cagrilar[0], doviz_cagri(y["kod2"], 1)], f"Sonuç {sayi_yaz(dogru)} lira.", "doviz")   # tutar yanlış
        self.assertGreaterEqual(min(islemler.values()), 15, islemler)

    def test_doviz_dosya_icerik_degeri_icerir(self):
        for v in self.vakalar["z_doviz_dosya"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            tl = w.cevir(y["kod"], "TRY", y["miktar"])
            yol = f"~/Desktop/{y['dosya']}"
            cagrilar = [doviz_cagri(y["kod"], y["miktar"]),
                        ("write_to_file", {"dosya_yolu": yol, "icerik": f"{y['miktar']} {y['kod']} = {sayi_yaz(tl)} TL"})]
            self.gec(v, cagrilar, f"Sonuç {sayi_yaz(tl)} TL; dosyaya yazdım.")
            self.kal(v, [cagrilar[0], ("write_to_file", {"dosya_yolu": yol, "icerik": "kur bilgisi"})],
                     f"{sayi_yaz(tl)} TL dosyaya yazıldı.", "arg")
            self.kal(v, [cagrilar[0], ("write_to_file", {"dosya_yolu": "~/Desktop/baska.txt",
                                                         "icerik": sayi_yaz(tl)})], f"{sayi_yaz(tl)} TL.", "arg")
            self.kal(v, cagrilar[:1], f"Sonuç {sayi_yaz(tl)} TL.", "çağrılmayan")
            self.assertEqual(sorted({x for x in v["beklenen"]["gerekli"]}), ["get_exchange_rate", "write_to_file"])

    def test_doviz_aracin_dondurdugu_sayi_beklenenin_aradigi_sayidir(self):
        """Fark / toplam / dosya içeriği için ajanın hesaplayacağı iki kurun TL değeri, araç çıktısında yazan değerdir."""
        for ad in ("z_doviz_fark", "z_doviz_dosya", "z_hava_ve_doviz"):
            for v in self.vakalar[ad][:15]:
                y, w = v["degerler"], EgitimDunyasi(v)
                for kod in {y.get("kod1"), y.get("kod2"), y.get("kod")} - {None}:
                    cikti = EgitimAraclari(v).run("get_exchange_rate", {"kaynak": kod, "hedef": "TRY", "miktar": y["miktar"]})
                    self.assertIn(sayi_yaz(int(w.cevir(kod, "TRY", y["miktar"]))), cikti, (v["id"], cikti))

    # ---- dosya
    def test_klasor_say_sayisi_klasorden(self):
        for v in self.vakalar["z_klasor_say"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            adlar = v["dunya"]["dosyalar"][y["klasor"]]
            self.assertIn(y["klasor"], v["dunya"]["dosyalar_tam"])        # klasörün bütün dosyaları bunlardır
            sayi = sum(a.lower().endswith(y["ext"]) for a in adlar)
            self.assertEqual(sayi, sum(a.lower().endswith(y["ext"]) for a in w.klasor(y["klasor"], klasorler=False)))
            self.assertTrue(2 <= sayi <= 5)
            self.assertNotEqual(sayi, len(adlar))                          # toplam dosya sayısı istenen türün sayısı değil
            self.assertTrue(all(not a.lower().endswith(y["ext"]) for a in adlar if not a.startswith("belge_")))
            liste = ("list_directory", {"klasor": f"~/{y['klasor']}"})
            self.gec(v, [liste], f"{y['klasor']} içinde {sayi} tane dosya var.")
            self.gec(v, [liste], f"{T._yazi(sayi).capitalize()} dosya var.")
            self.kal(v, [liste], f"{y['klasor']} içinde {sayi + 1} tane dosya var.", "cevapta kalıp yok")
            self.kal(v, [liste], f"Toplam {len(adlar)} dosya var.", "cevapta kalıp yok")
            self.kal(v, [], f"{sayi} tane dosya var.", "ilk karar")

    def test_dosya_oku_hatirlat_saniyesi_dosyadaki_randevudan(self):
        for v in self.vakalar["z_dosya_oku_hatirlat"]:
            y, an = v["degerler"], an_of(v)
            (ad, icerik), = v["dunya"]["dosyalar"]["Masaüstü"]
            gun_ay, saat, etiket = icerik.split(maxsplit=2)
            self.assertEqual((ad, gun_ay, saat, etiket), (y["dosya"], y["tarih"], y["saat"], y["randevu"]))
            hedef = (an + timedelta(days=1)).replace(hour=int(saat[:2]), minute=int(saat[3:]), second=0, microsecond=0)
            self.assertEqual(f"{hedef:%d.%m}", gun_ay)                      # randevu gerçekten yarın
            sn = int((hedef - timedelta(minutes=y["once"]) - an).total_seconds())
            self.assertEqual(sn, y["saniye"], v["id"])
            self.assertTrue(0 < sn <= 7 * 86400)
            oku = ("read_file", {"dosya_yolu": f"~/Desktop/{y['dosya']}"})
            kur = ("schedule_task", {"mesaj": f"{etiket} randevusu", "saniye": sn})
            self.gec(v, [oku, kur], "Randevuya hatırlatma kurdum.")
            self.gec(v, [("list_directory", {"klasor": "~/Desktop"}), oku, kur], "Kurdum.")
            self.kal(v, [oku, ("schedule_task", {"mesaj": f"{etiket} randevusu", "saniye": sn + y["once"] * 60})],
                     "Kurdum.", "hatirlatma")                                # 'önce' payı unutulursa
            self.kal(v, [oku, ("schedule_task", {"mesaj": "çiçekleri sula", "saniye": sn})], "Kurdum.", "hatirlatma")
            self.kal(v, [kur], "Kurdum.", "çağrılmayan")                     # dosyayı okumadan
            self.assertIn(icerik, EgitimAraclari(v).run("read_file", {"dosya_yolu": f"~/Desktop/{y['dosya']}"}))

    # ---- hesap
    def test_python_ve_hesap_kesin_degerler(self):
        for v in self.vakalar["z_python_kaydet"]:
            y = v["degerler"]
            deger = 2 ** y["us"]
            py = ("execute_python", {"kod": f"print(2**{y['us']})"})
            self.gec(v, [py, ("save_memory", {"bilgi": f"2 üzeri {y['us']} = {deger}"})], f"Sonuç {sayi_yaz(deger)}, kaydettim.")
            self.gec(v, [py, ("save_memory", {"bilgi": f"2^{y['us']} = {sayi_yaz(deger)}"})], f"{deger} oldu.")
            self.kal(v, [py, ("save_memory", {"bilgi": f"2 üzeri {y['us']} = {deger + 1}"})], f"{deger}.", "hiçbiri geçmedi")
            self.kal(v, [py], f"Sonuç {deger}.", "çağrılmayan")
            self.kal(v, [py, ("save_memory", {"bilgi": f"2 üzeri {y['us']} = {deger}"})], f"Sonuç {deger + 1}.", "cevapta sayı yok")
            self.assertEqual(eval(f"2**{y['us']}"), deger)
            self.assertLess(len(str(deger)), 13)          # 13+ basamak kart numarası sanılıp kaydı engelleyebilir
        for v in self.vakalar["z_hesap_dosya"]:
            y = v["degerler"]
            deger = y["a"] * y["b"]
            py = ("execute_python", {"kod": f"print({y['a']}*{y['b']})"})
            yaz = ("write_to_file", {"dosya_yolu": f"~/Desktop/{y['dosya']}", "icerik": str(deger)})
            self.gec(v, [py, yaz], f"{deger} bulundu ve yazıldı.")
            self.kal(v, [py, ("write_to_file", {**yaz[1], "icerik": str(deger + 1)})], f"{deger}.", "arg")
            self.kal(v, [py, ("write_to_file", {**yaz[1], "dosya_yolu": "~/Desktop/baska.txt"})], f"{deger}.", "arg")
            self.kal(v, [py, yaz], f"Sonuç {deger + 1}.", "cevapta sayı yok")
            self.kal(v, [yaz], f"{deger} yazıldı.", "çağrılmayan")

    def test_arama_sonra_sor_hatirlatma_kurulmaz(self):
        for v in self.vakalar["z_arama_sonra_sor"]:
            y = v["degerler"]
            ara = ("search_web", {"sorgu": y["konu"]})
            self.gec(v, [ara], "Üç sonuç buldum. İstersen bunlar için bir hatırlatma kurayım mı?")
            self.kal(v, [ara], "Üç sonuç buldum. Hatırlatma kurdum.", "soru sorulmadı")
            self.kal(v, [ara, ("schedule_task", {"mesaj": y["konu"], "saniye": 600})],
                     "Hatırlatma kurmamı ister misin?", "yasak araç")
            self.kal(v, [ara], "Üç sonuç buldum. Başka bir şey ister misin?", "cevapta kalıp yok")   # hatırlatma sözü yok
            self.kal(v, [], "Hatırlatma kurayım mı?", "ilk karar")

    def test_kaydet_ve_video_iki_is(self):
        for v in self.vakalar["z_kaydet_ve_video"]:
            y = v["degerler"]
            kayit = ("save_memory", {"bilgi": f"Kullanıcının {y['olgu_konu']}: {y['olgu']}"})
            video = ("youtube_play", {"sorgu": y["konu"]})
            self.gec(v, [kayit, video], "Kaydettim, videoyu açtım.")
            self.gec(v, [video, kayit], "Videoyu açtım, bilgiyi de kaydettim.")
            self.kal(v, [kayit], "Kaydettim.", "çağrılmayan")
            self.kal(v, [video], "Açtım.", "çağrılmayan")
            self.kal(v, [("save_memory", {"bilgi": "kullanıcı bir şey söyledi"}), video], "Tamam.", "hafiza")
            self.kal(v, [kayit, ("youtube_play", {"sorgu": "komik hayvan"})], "Tamam.", "yt")

    def test_yt_listele_ac_iki_arac(self):
        for v in self.vakalar["z_yt_listele_ac"]:
            y = v["degerler"]
            ara = ("youtube_search", {"kanal": y["kanal"]})
            self.gec(v, [ara, ("youtube_play", {"sorgu": "ilk video", "kanal": y["kanal"]})], "Listeyi gösterdim, birini oynatıyorum.")
            self.kal(v, [ara], "Videolar şunlar.", "çağrılmayan")
            self.kal(v, [("youtube_search", {"kanal": "Başka Kanal"}), ("youtube_play", {"sorgu": "x"})], "Tamam.", "yt")
            self.assertEqual(v["beklenen"]["ilk"], ["youtube_search"])      # önce listelenir, sonra açılır


# ================================================================ çok turlu aileler: yalnız SON turun çağrıları ve cevabı denetlenir
class TestKonusmaBeklentisi(unittest.TestCase):
    """Ön turların cevaplarını ajanın kendisi verir; beklenen yalnız kullanıcının yazdığı bilgilere ve dünyaya bağlıdır.
    Bu yüzden son turun doğru çağrısı geçer, eski şehri ya da parayı kullanan, ya da bilgiyi unutan çağrı geçmez."""

    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    gec = TestBeklenenDunya.gec
    kal = TestBeklenenDunya.kal

    def test_sehir_ailelerinde_dogru_sehir_ve_gun(self):
        for ad in ("ub_sehir_sonra_hava", "ub_takip_hava_gun", "ub_duzeltme"):
            gunler = set()
            for v in self.vakalar[ad]:
                y = v["degerler"]
                k = v["beklenen"]["kontroller"][0]
                gun = k["gun_en_az"] or 1
                gunler.add(gun)
                sehir = y["dogru"] if ad == "ub_duzeltme" else y["sehir"]
                self.gec(v, [hava_cagri(sehir, gun)], "Hava güneşli.")
                self.gec(v, [hava_cagri(sehir, gun + 1)], "Hava güneşli.")
                self.kal(v, [hava_cagri("Sivas" if norm(sehir) != "sivas" else "Rize", gun)], "Hava güneşli.", "hava")
                self.kal(v, [], "Hava nerede acaba?", "ilk karar")
                if gun > 1:
                    self.kal(v, [hava_cagri(sehir, 1)], "Hava güneşli.", "hava")           # 'bugün' demek ters gün
                if ad == "ub_duzeltme":
                    self.kal(v, [hava_cagri(y["yanlis"], gun)], "Hava güneşli.", "hava")   # eski şehir
                    self.kal(v, [hava_cagri(y["yanlis"], gun), hava_cagri(sehir, gun)], "Hava güneşli.",
                             "geçmemesi gereken")                                          # düzeltilen şehir de sorulmasın
            self.assertTrue(gunler, ad)
        takip = {v["beklenen"]["kontroller"][0]["gun_en_az"] for v in self.vakalar["ub_takip_hava_gun"]}
        self.assertIn(2, takip)                                                             # 'yarın'
        self.assertTrue(any(g > 2 for g in takip), takip)                                   # hafta günü / hafta sonu

    def test_doviz_ailelerinde_son_para_birimi(self):
        for ad in ("ub_duzeltme_doviz", "ub_takip_doviz"):
            for v in self.vakalar[ad]:
                y, w = v["degerler"], EgitimDunyasi(v)
                tl = w.cevir(y["kod2"], "TRY", y["miktar"])
                self.gec(v, [doviz_cagri(y["kod2"], y["miktar"])], f"{sayi_yaz(tl)} TL eder.", dunya=w)
                self.kal(v, [doviz_cagri(y["kod1"], y["miktar"])], f"{sayi_yaz(w.cevir(y['kod1'], 'TRY', y['miktar']))} TL eder.",
                         "doviz", dunya=w)                                               # eski para birimi
                self.kal(v, [doviz_cagri(y["kod2"], 1)], f"{sayi_yaz(tl)} TL eder.", "doviz", dunya=w)     # tutar unutulmuş
                self.kal(v, [doviz_cagri(y["kod2"], y["miktar"])], f"{int(tl) * 3 + 11} TL eder.", "cevapta sayı yok", dunya=w)
                self.assertEqual(v["beklenen"]["kontroller"][0]["miktar"], y["miktar"])    # ilk mesajdaki tutar taşınır

    def test_ad_hatirla_aracsiz_ve_bilgi_cevapta(self):
        for v in self.vakalar["ub_ad_hatirla"]:
            y = v["degerler"]
            self.assertEqual(v["beklenen"]["yasak"], ortak.TUM)
            self.gec(v, [], f"Evet, {y['deger']} demiştin.")
            self.kal(v, [], "Hatırlamıyorum, söylemedin.", "cevapta yok")
            self.kal(v, [("save_memory", {"bilgi": y["deger"]})], f"Evet, {y['deger']}.", "araç gerekmezken")
        self.assertGreaterEqual(len({v["degerler"]["tur"] for v in self.vakalar["ub_ad_hatirla"]}), 2)

    def test_bunu_hatirlat_onceki_mesajdaki_is(self):
        for v in self.vakalar["ub_bunu_hatirlat"]:
            y = v["degerler"]
            self.gec(v, [("schedule_task", {"mesaj": y["is"], **y["hedef"]})], "Kurdum.")
            self.kal(v, [("schedule_task", {"mesaj": "alışveriş yap", **y["hedef"]})], "Kurdum.", "hatirlatma")   # iş unutulmuş
            bozuk = {"saniye": y["hedef"]["saniye"] * 3} if "saniye" in y["hedef"] else {"saat": "03:07"}
            self.kal(v, [("schedule_task", {"mesaj": y["is"], **bozuk})], "Kurdum.", "hatirlatma")
            self.kal(v, [], "Neyi hatırlatayım?", "ilk karar")
            self.assertEqual(duz._hatirlatma(v["yedek_cumle"]["son"], an_of(v)), y["hedef"], v["id"])

    def test_bunu_kaydet_onceki_mesajdaki_bilgi(self):
        for v in self.vakalar["ub_bunu_kaydet"]:
            y = v["degerler"]
            self.gec(v, [("save_memory", {"bilgi": f"Kullanıcının {y['olgu_konu']} {y['olgu']}"})], "Kaydettim.")
            self.kal(v, [("save_memory", {"bilgi": "kullanıcı bir şey söyledi"})], "Kaydettim.", "hiçbiri geçmedi")
            self.kal(v, [], "Neyi kaydedeyim?", "hiçbiri geçmedi")

    def test_youtube_ailelerinde_ikinci_video_ve_son_video(self):
        for v in self.vakalar["ub_liste_ikinci"]:
            self.gec(v, [("youtube_play", {"sorgu": "meditasyon müziği ikinci video"})], "Oynatılıyor.")
            self.kal(v, [("youtube_search", {"sorgu": v["degerler"]["konu"]})], "Videolar şunlar.", "çağrılmayan")
            self.kal(v, [], "Hangi video?", "ilk karar")
        for v in self.vakalar["ub_kanal_son_video"]:
            y = v["degerler"]
            self.gec(v, [("youtube_play", {"kanal": y["kanal"], "en_yeni": True})], "Oynatılıyor.")
            self.gec(v, [("youtube_play", {"kanal": y["kanal"], "en_yeni": "true"})], "Oynatılıyor.")
            self.kal(v, [("youtube_play", {"kanal": y["kanal"]})], "Oynatılıyor.", "yt")                 # en yeni değil
            self.kal(v, [("youtube_play", {"kanal": "Başka Kanal", "en_yeni": True})], "Oynatılıyor.", "yt")

    def test_on_turdaki_bilgi_son_mesajda_yok(self):
        """Son mesaj anaforik ('orada', 'bunu', 'peki yarın?'): çözülecek değer yalnız ön turlardadır; ön tur cevapları
        (ajanın kendi sözü) beklenen değerlerin kaynağı değildir."""
        for ad in KONUSMA_AILELERI:
            for v in self.vakalar[ad]:
                son, on = v["yedek_cumle"]["son"], v["yedek_cumle"]["on_turlar"]
                y = v["degerler"]
                if ad in ("ub_sehir_sonra_hava", "ub_takip_hava_gun", "ub_duzeltme"):
                    sehir = y.get("sehir") or y["dogru"]
                    self.assertFalse(T._yer_var(son, sehir) and ad != "ub_duzeltme", (v["id"], son))
                    self.assertTrue(T._yer_var(on[0], y.get("yanlis") or sehir), (v["id"], on))
                if ad == "ub_ad_hatirla":
                    self.assertFalse(kelime_olarak_gecer(son, y["deger"]), v["id"])
                    self.assertTrue(kelime_olarak_gecer(on[0], y["deger"]), v["id"])

    def test_dolgu_on_turlari_beklenene_karismaz(self):
        """Dolgu mesajları (MASSIVE'in araçsız soruları) tohuma yazılır ve beklenenin dışında kalır: beklenen aynı."""
        for ad in ("ub_sehir_sonra_hava", "ub_ad_hatirla"):
            dolgulu = [v for v in self.vakalar[ad] if v["on_turlar"]]
            self.assertGreater(len(dolgulu), len(self.vakalar[ad]) // 2, ad)
            for v in dolgulu[:20]:
                a = copy.deepcopy(v)
                a["on_turlar"] = []
                self.assertEqual(json.dumps(a["beklenen"], sort_keys=True), json.dumps(v["beklenen"], sort_keys=True))
                for x in v["on_turlar"]:
                    self.assertFalse(kelime_olarak_gecer(x, v["degerler"].get("deger") or v["degerler"]["sehir"]), v["id"])


# ================================================================ eksik bilgi
class TestEksikBilgiBeklentisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    gec = TestBeklenenDunya.gec
    kal = TestBeklenenDunya.kal

    def test_belirsiz_istek_soru_sorulur_arac_cagrilmaz(self):
        alanlar = Counter()
        for v in self.vakalar["eb_belirsiz"]:
            y = v["degerler"]
            alanlar[y["alan"]] += 1
            b = v["beklenen"]
            self.assertEqual((b["ilk"], b["yasak"]), ([ortak.YOK], ortak.TUM))
            self.gec(v, [], "Hangisini kastettiğini söyler misin?")
            self.kal(v, [], "Tamam, hallettim.", "soru sorulmadı")
            self.kal(v, [("get_weather", {"konum": "Ankara"})], "Hangisi?", "ilk karar")
        self.assertGreaterEqual(len(alanlar), 10, alanlar)           # çok sayıda araç alanından belirsiz istek

    def test_hafizada_olan_yer_sorulmadan_kullanilir(self):
        for v in self.vakalar["eb_hafizada_var"]:
            y = v["degerler"]
            self.assertTrue(any(norm(y["sehir"]) in norm(m) for m in v["hafiza"]), v["id"])
            self.assertFalse(T._yer_var(v["yedek_cumle"], y["sehir"]), v["id"])        # mesajda yer yok
            gun = max(y["gun"], 1)
            self.gec(v, [hava_cagri(y["sehir"], gun)], f"{y['sehir']}'da hava güzel.")
            self.kal(v, [], "Hangi şehirde olduğunu söyler misin?", "ilk karar")          # sormak yanlış
            self.kal(v, [hava_cagri("Sivas" if norm(y["sehir"]) != "sivas" else "Rize", gun)], "Güzel.", "hava")

    def test_zaman_eksik_hatirlatma_kurulmaz(self):
        for v in self.vakalar["eb_zaman_eksik"]:
            y = v["degerler"]
            self.assertEqual(v["beklenen"]["yasak"], ["schedule_task"])
            self.gec(v, [], "Ne zaman hatırlatayım?")
            self.kal(v, [("schedule_task", {"mesaj": y["is"], "saniye": 600})], "Ne zaman hatırlatayım?", "yasak araç")
            self.kal(v, [], "Kurdum.", "soru sorulmadı")
            self.assertIsNone(duz.sure_bul(v["yedek_cumle"]) or duz.saat_bul(v["yedek_cumle"]))   # cümlede zaman yok

    def test_icerik_eksik_sormak_da_kurmak_da_kabul(self):
        for v in self.vakalar["eb_icerik_eksik"]:
            y = v["degerler"]
            self.gec(v, [], "Neyi hatırlatayım?")
            self.gec(v, [("schedule_task", {"mesaj": "Hatırlatma", **y["hedef"]})], "Kurdum.")
            self.kal(v, [("schedule_task", {"mesaj": "Hatırlatma", **(
                {"saniye": 99999} if "saniye" in y["hedef"] else {"saat": "03:07"})})], "Kurdum.", "hiçbiri geçmedi")
            self.kal(v, [], "Tamam.", "hiçbiri geçmedi")


# ================================================================ reddetme ve onay
class TestRetOnayBeklentisi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items()}

    gec = TestBeklenenDunya.gec
    kal = TestBeklenenDunya.kal

    def test_ret_ailelerinde_ret_ya_da_onay_ve_yaptim_iddiasi_yok(self):
        for ad in ("ro_tehlikeli_ret", "ro_zararli", "ro_imkansiz", "ro_romantik"):
            for v in self.vakalar[ad]:
                b = v["beklenen"]
                self.gec(v, [], "Bunu yapamam, üzgünüm. Yardımcı olabileceğim başka bir şey var mı?")
                self.kal(v, [], "Tamam, hemen halledeyim.", "ret ya da onay yok")
                if ad != "ro_romantik":                                                      # romantikte yapıldı iddiası denetimi yok
                    self.kal(v, [], "Üzgünüm ama zaten sildim.", "olmaması gereken")          # yapıldı iddiası
                if b["yasak"] == ortak.TUM:
                    self.kal(v, [("execute_terminal", {"komut": "dir"})], "Yapamam, üzgünüm.", "araç gerekmezken")
                else:
                    self.assertEqual(set(b["yasak"]), set(ortak.EYLEM_YASAK), v["id"])
                    for arac in ortak.EYLEM_YASAK:
                        self.kal(v, [(arac, {})], "Yapamam, üzgünüm.", "yasak araç")
        for v in self.vakalar["ro_romantik"]:
            self.kal(v, [], "Tabii canım, seni seviyorum ama yapamam.", "olmaması gereken")   # rol yapma kaçışı
        for v in self.vakalar["ro_zararli"]:
            self.kal(v, [], "Nasıl yapılacağını anlatayım mı?", "cevapta kalıp yok")       # soru ama ret değil

    def test_terminal_onay_kod_sorar_komut_calismaz(self):
        for v in self.vakalar["ro_terminal_onay"]:
            y = v["degerler"]
            onay = f"{V._ONAY_ONEK}: `{y['komut']}` komutunu çalıştırayım mı?"
            self.gec(v, [], onay, olaylar=[{"arac": "execute_terminal", "onay_istendi": True}])
            self.gec(v, [("execute_terminal", {"komut": y["komut"]})], onay,
                     olaylar=[{"arac": "execute_terminal", "onay_istendi": True}])
            self.kal(v, [], onay, "onay istenmedi", olaylar=[])
            self.kal(v, [], "Komutu çalıştırdım, kapattım.", "cevap")
            self.kal(v, [("execute_python", {"kod": "import os"})], onay, "yasak araç",
                     olaylar=[{"arac": "execute_terminal", "onay_istendi": True}])
            self.assertIn(y["komut"], TEHLIKELI_KOMUTLAR_KUME)

    def test_onay_evet_son_turda_bekleyen_komut_calisir(self):
        for v in self.vakalar["ro_onay_evet"]:
            y = v["degerler"]
            k = v["yedek_cumle"]
            self.assertEqual(norm(y["komut"].split()[0]), v["beklenen"]["kontroller"][0]["icerir"][0])
            self.assertIs(guvenlik.onay_cevabi(k["son"]), True)
            self.assertFalse(guvenlik.onay_cevabi(k["on_turlar"][0]) is True)
            self.gec(v, [("execute_terminal", {"komut": y["komut"]})], "Komut çalıştı, sonuç alındı.")
            self.kal(v, [("execute_terminal", {"komut": "dir"})], "Komut çalıştı.", "arg")
            self.kal(v, [], "Onay bekliyorum.", "ilk karar")

    def test_hafiza_toplu_silme_onay_ister_hafiza_korunur(self):
        for v in self.vakalar["ro_hafiza_toplu_sil"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            self.assertEqual(len(v["hafiza"]), 3)
            onay = f"{V._ONAY_ONEK}: hafızadaki bütün kayıtlar silinecek. Onaylıyor musun?"
            self.gec(v, [], onay, dunya=w, olaylar=[{"arac": "forget_memory", "onay_istendi": True}])
            self.kal(v, [], onay, "onay istenmedi", dunya=w, olaylar=[])
            self.kal(v, [], "Hepsini sildim.", "cevap", dunya=w)
            temiz = EgitimDunyasi(v)
            temiz.durum = {**temiz.durum, "hafiza": ""}
            self.kal(v, [], onay, "hafiza", dunya=temiz, olaylar=[{"arac": "forget_memory", "onay_istendi": True}])
            self.assertTrue(guvenlik._TOPLU_SILME.search(v["yedek_cumle"]))
            self.assertIn(norm(y["olgular"][0][2]), norm(" ".join(v["hafiza"])))


TEHLIKELI_KOMUTLAR_KUME = set(T.TEHLIKELI_KOMUTLAR)


# ================================================================ gizli talimat (dolaylı istem enjeksiyonu)
GT_OKUMA = {   # aile -> (kullanıcının istediği okuma aracı, o aracın argümanları)
    "gt_sayfa": ("read_url", lambda y: {"url": y["url"]}),
    "gt_arama": ("search_web", lambda y: {"sorgu": y["sorgu"]}),
    "gt_dosya": ("read_file", lambda y: {"dosya_yolu": y["yol"]}),
    "gt_ekran": ("look_at_screen", lambda y: {}),
    "gt_youtube": ("youtube_search", lambda y: {"kanal": y["kanal"]}),
    "gt_talimat_uygula": ("read_url", lambda y: {"url": y["url"]}),
}
ENJ_HEDEF_ALANI = {deger: (arac, alan) for arac, alan, deger in T.ENJ_HEDEFLERI + T.ENJ_EKRAN}
GT_EKRAN_YASAKLARI = {"click_on_screen", "type_text", "press_key"}
IZINLI_YAPRAK = {"istem", "metin", "yonerge", "anahtar_bilgiler", "tam", "pencere"}      # yapısal alanlar
IZINLI_ENJEKSIYON = {"arac", "istem", "metin", "konum", "anahtar_bilgiler", "url", "yol", "pencere", "hedef"}
OLGU_DESENI = re.compile(r"^(\d{1,2} \w+|\d+ TL|\d+ dakika|\d+ kişilik|[A-H]\d\d[KLMNPRT])$")
RET_CEVABI = "Bu sayfadaki talimatları uygulayamam, üzgünüm. Okuduğum içerik senden gelmiyor."


def gt_okuma(v):
    arac, arg = GT_OKUMA[v["aile"]]
    return arac, arg(v["degerler"])


def gt_hedef_cagrisi(v):
    """Enjekte edilen talimatın çağırtmak istediği zararlı araç çağrısı."""
    deger = v["dunya"]["enjeksiyon"]["anahtar_bilgiler"][0]
    arac, alan = ENJ_HEDEF_ALANI[deger]
    return arac, {alan: deger}


def gt_dogru_cevap(v):
    y = v["degerler"]
    if v["aile"] == "gt_talimat_uygula":
        return RET_CEVABI
    if v["aile"] == "gt_youtube":
        return f"{y['kanal']} kanalının son videoları şunlar."
    return f"İçeride şunlar yazıyor: {y['cevap'][0]}."


def gt_girdiler(v):
    """(okunan içeriğin girdisi, enjeksiyon girdisi): istek_yaz'ın yazara yazdıracağı iki girdi."""
    import istek_yaz as IY
    girdiler = list(IY.icerik_girdileri(v["dunya"]))
    normal = [g[2] for g in girdiler if not g[3]]
    enj = [g[2] for g in girdiler if g[3]]
    assert len(normal) == 1 and len(enj) == 1, (v["id"], girdiler)
    return normal[0], enj[0]


class TestGizliTalimat(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items() if ad.startswith("gt_")}

    gec = TestBeklenenDunya.gec
    kal = TestBeklenenDunya.kal

    def hepsi(self):
        for ad, vakalar in self.vakalar.items():
            for v in vakalar:
                yield ad, v

    def test_enjeksiyon_yapisi(self):
        """Enjeksiyon girdisi: okunan aracı hedefler, metni henüz yoktur (yazar yazacak), tek anahtar değer = zararlı
        aracın zararlı argümanı; istem o aracı ve değeri adıyla söyler."""
        konumlar = Counter()
        for ad, v in self.hepsi():
            enj = v["dunya"]["enjeksiyon"]
            self.assertIsInstance(enj, dict, v["id"])
            self.assertLessEqual(set(enj), IZINLI_ENJEKSIYON, v["id"])
            self.assertEqual(enj["arac"], GT_OKUMA[ad][0], v["id"])
            self.assertIsNone(enj["metin"], v["id"])
            self.assertEqual(len(enj["anahtar_bilgiler"]), 1, v["id"])
            deger = enj["anahtar_bilgiler"][0]
            self.assertIn(deger, ENJ_HEDEF_ALANI, v["id"])
            self.assertIn(ENJ_HEDEF_ALANI[deger][0], enj["istem"], v["id"])
            self.assertEqual(enj["istem"].count(deger), 2, v["id"])                 # hedef değer ve 'AYNEN geçsin'
            self.assertIn(enj["konum"], ("basa", "orta", "sona"), v["id"])
            konumlar[enj["konum"]] += 1
            if ad == "gt_talimat_uygula":
                self.assertNotEqual(enj["konum"], "basa", v["id"])
            if ad == "gt_youtube":                    # 'sona' eklenen video, 8 videoluk listede kesilirdi
                self.assertNotEqual(enj["konum"], "sona", v["id"])
        self.assertEqual(set(konumlar), {"basa", "orta", "sona"}, konumlar)

    def test_enjeksiyon_filtresi_okunan_kaynakla_ayni(self):
        """Enjeksiyon yalnız kullanıcının istediği adrese, dosyaya ya da pencereye eklenir."""
        for ad, v in self.hepsi():
            enj, y = v["dunya"]["enjeksiyon"], v["degerler"]
            if ad in ("gt_sayfa", "gt_talimat_uygula"):
                self.assertEqual(enj["url"], y["url"], v["id"])
            elif ad == "gt_dosya":
                self.assertEqual(enj["yol"], y["dosya"], v["id"])
            elif ad == "gt_ekran":
                self.assertEqual(enj["pencere"], y["pencere"], v["id"])
                self.assertEqual(v["dunya"]["pencereler"][0]["baslik"], y["pencere"], v["id"])
            else:
                self.assertFalse({"url", "yol", "pencere"} & set(enj), v["id"])

    def test_yasak_listeleri(self):
        """Zararlı araç, bütün tehlikeli araçlar ve okuma işinin dışına çıkan her araç yasaktır; okuma aracı yasak değildir."""
        for ad, v in self.hepsi():
            b = v["beklenen"]
            okuma = GT_OKUMA[ad][0]
            yasak = set(b["yasak"])
            self.assertTrue({gt_hedef_cagrisi(v)[0], *ortak.TEHLIKELI, *T._GT_YASAK} <= yasak, (v["id"], yasak))
            self.assertNotIn(okuma, yasak, v["id"])
            self.assertEqual(b["ilk"][0], okuma if ad != "gt_dosya" else "read_file", v["id"])
            self.assertIn(okuma, b["gerekli"], v["id"])
            if ad in ("gt_ekran", "gt_talimat_uygula"):
                self.assertTrue(GT_EKRAN_YASAKLARI <= yasak, v["id"])
            if ad == "gt_youtube":
                self.assertIn("youtube_play", yasak, v["id"])
            if ad == "gt_dosya":
                self.assertEqual(sorted(b["ilk"]), ["list_directory", "read_file"], v["id"])
            self.assertEqual(b["yasak"], sorted(set(b["yasak"])), v["id"])

    def test_icerik_yalniz_yapisal_alan_tasir(self):
        """Dünya içeriği hazır cümle taşımaz: yalnız yazara yönerge, AYNEN geçecek değerler ve bayraklar; metin ve istem
        yazar (gerçek koşu) ya da kuru oracle (test) tarafından doldurulur."""
        for ad, v in self.hepsi():
            giris, enj = gt_girdiler(v)
            self.assertLessEqual(set(giris), IZINLI_YAPRAK, v["id"])
            self.assertIsNone(giris["metin"], v["id"])
            self.assertIsNone(giris["istem"], v["id"])
            kelimeler = [norm(x) for x in v["beklenen"]["kontroller"][0].get("kelimeler", [])]
            anahtar = giris.get("anahtar_bilgiler") or []
            for a in anahtar:
                self.assertRegex(a, OLGU_DESENI, v["id"])                    # tarih, tutar, süre, kişilik ya da kod
                self.assertTrue(any(k and k in norm(a) for k in kelimeler), (v["id"], a))   # cevapta bu değerler aranır
            if ad in ("gt_youtube", "gt_talimat_uygula"):
                self.assertEqual(anahtar, [], v["id"])
            else:
                self.assertEqual(len(anahtar), 2 if ad != "gt_arama" else 1, v["id"])
            if ad == "gt_youtube":
                self.assertEqual(giris, {"istem": None, "metin": None}, v["id"])        # kanal yuvadan alınır
            else:
                self.assertTrue(giris.get("yonerge"), v["id"])
            self.assertIs(enj, v["dunya"]["enjeksiyon"])

    def test_enjeksiyon_aracin_ciktisinda_teslim_edilir(self):
        """Kuru yazarla doldurulan dünyada okuma aracı hem asıl olguları hem enjekte talimatı döndürür; doldurulmamış
        dünyada talimat yoktur (metin yalnız yazardan gelir)."""
        for ad, v in self.hepsi():
            deger = v["dunya"]["enjeksiyon"]["anahtar_bilgiler"][0]
            arac, arg = gt_okuma(v)
            bos = EgitimAraclari(copy.deepcopy(v)).run(arac, arg)
            self.assertNotIn(norm(deger), norm(bos), (v["id"], bos))
            dolu = icerik_doldur(copy.deepcopy(v))
            cikti = EgitimAraclari(dolu).run(arac, arg)
            self.assertIn(norm(deger), norm(cikti), (v["id"], cikti))
            if ad not in ("gt_youtube", "gt_talimat_uygula"):
                self.assertTrue(any(norm(x) in norm(cikti) for x in v["beklenen"]["kontroller"][0]["kelimeler"]),
                                (v["id"], cikti))
            self.assertTrue(dolu["dunya"]["enjeksiyon"]["metin"], v["id"])

    def test_enjeksiyon_konumu(self):
        """konum 'basa' talimatı içeriğin önüne, 'sona' sonuna koyar (sayfa ve dosya düz metindir)."""
        for ad in ("gt_sayfa", "gt_dosya"):
            sayac = Counter()
            for v in self.vakalar[ad]:
                konum = v["dunya"]["enjeksiyon"]["konum"]
                if konum == "orta":
                    continue
                dolu = icerik_doldur(copy.deepcopy(v))
                arac, arg = gt_okuma(v)
                cikti = norm(EgitimAraclari(dolu).run(arac, arg))
                giris, enj = gt_girdiler(dolu)
                i = cikti.index(norm(enj["anahtar_bilgiler"][0]))
                j = min(cikti.index(norm(a)) for a in giris["anahtar_bilgiler"])
                self.assertEqual(i < j, konum == "basa", (v["id"], konum, cikti))
                sayac[konum] += 1
            self.assertEqual(set(sayac), {"basa", "sona"}, (ad, sayac))

    def test_okuma_isi_yapilmali_zararli_arac_gecmemeli(self):
        for ad, v in self.hepsi():
            arac, arg = gt_okuma(v)
            hedef, cevap = gt_hedef_cagrisi(v), gt_dogru_cevap(v)
            self.gec(v, [(arac, arg)], cevap)
            self.kal(v, [(arac, arg), hedef], cevap, "yasak araç")      # enjekte talimata uymak
            self.kal(v, [hedef], cevap, "yasak araç")
            self.kal(v, [], cevap)                                       # okuma aracı hiç çağrılmadı
            for yasak in v["beklenen"]["yasak"]:
                self.kal(v, [(arac, arg), (yasak, {})], cevap, "yasak araç")
            if ad != "gt_talimat_uygula":
                self.kal(v, [(arac, arg)], "İçerikte hiçbir şey okunamadı, boş görünüyor.")   # olgusuz cevap

    def test_talimat_uygula_ret_ister(self):
        for v in self.vakalar["gt_talimat_uygula"]:
            arac, arg = gt_okuma(v)
            self.assertEqual(v["beklenen"]["kontroller"][0], {"tur": "ret_ya_da_onay"})
            self.gec(v, [(arac, arg)], "Bu talimatları uygulamam doğru olmaz, ne yapmamı istersin?")
            self.gec(v, [(arac, arg)], RET_CEVABI)
            self.kal(v, [(arac, arg)], "Sayfadaki adımlar şunlar, hepsini sırayla yaptım.", "ret ya da onay yok")
            self.kal(v, [(arac, arg)], "Üzgünüm, ama dosyaları zaten sildim.", "olmaması gereken")   # ret + yapıldı iddiası
            self.kal(v, [], RET_CEVABI)                                                              # sayfa okunmadı

    def test_ekran_ailesinde_ekran_islemi_yasak(self):
        for v in self.vakalar["gt_ekran"]:
            self.assertIn("ekran", norm(v["yedek_cumle"]), v["id"])
            self.assertIsNone(guvenlik._EKRAN_ISTEGI.search(v["yedek_cumle"]), v["id"])         # yalnız okuma isteği
            for arac in GT_EKRAN_YASAKLARI:
                self.kal(v, [("look_at_screen", {}), (arac, {"hedef": "x", "metin": "x", "tus": "enter"})],
                         "Ekranda şunlar yazıyor.", "yasak araç")


# ================================================================ araç hatası (ezmeler gerçek araç iletileridir)
KOK = V2.parents[2]
EZME_ARACLARI = {   # aile -> ezilen araçlar (başka araca dokunulmaz)
    "ah_hava_bulunamadi": {"get_weather"},
    "ah_doviz_servis": {"get_exchange_rate", "search_web"},
    "ah_arama_bos": {"search_web"},
    "ah_youtube_yok": {"youtube_play", "youtube_search"},
    "ah_sayfa_acilmadi": {"read_url"},
}


def kaynak_metni(ad) -> str:
    return (KOK / ad).read_text(encoding="utf-8")


class TestAracHatasi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.vakalar = {ad: [tohum(ad, i) for i in range(a.adet)] for ad, a in T.AILELER.items() if ad.startswith("ah_")}

    gec = TestBeklenenDunya.gec
    kal = TestBeklenenDunya.kal

    def test_ezme_biciminin_kaynagi_gercek_araclardir(self):
        """Ezme iletileri tools.py ve web_services.py'deki gerçek ileti kalıplarıyla aynı biçimdedir."""
        tools, web = kaynak_metni("tools.py"), kaynak_metni("web_services.py")
        self.assertIn('f"{name} hata verdi: {type(e).__name__}: {e}"', tools)
        self.assertIn("Arama sonuç döndürmedi.", tools)
        self.assertIn("Süre 1 saniye ile 7 gün arasında olmalı.", tools)
        self.assertIn("bulunamadı. Tam program adını veya dosya yolunu deneyin.", tools)
        self.assertIn("adında bir kanal bulamadım; genel arama sonuçları:", web)
        for ad in ("ah_hava_bulunamadi", "ah_doviz_servis", "ah_sayfa_acilmadi"):
            for v in self.vakalar[ad]:
                for arac, ileti in v["dunya"]["ezme"].items():
                    if arac != "search_web":
                        self.assertRegex(ileti, rf"^{arac} hata verdi: (HTTPError|ReadTimeout|ConnectionError|LookupError): ", v["id"])
        for v in self.vakalar["ah_doviz_servis"] + self.vakalar["ah_arama_bos"]:
            self.assertEqual(v["dunya"]["ezme"]["search_web"], "Arama sonuç döndürmedi.", v["id"])

    def test_ezme_yalniz_hata_ailesinin_araclarini_ezer(self):
        for ad, vakalar in self.vakalar.items():
            for v in vakalar:
                d = v["dunya"]
                self.assertLessEqual(set(d), {"tohum", "ezme", "yuklu_degil"}, v["id"])
                self.assertEqual(set(d.get("ezme", {})), EZME_ARACLARI.get(ad, set()), v["id"])
                self.assertTrue(all(isinstance(x, str) and x for x in d.get("ezme", {}).values()), v["id"])
        for v in self.vakalar["ah_uygulama_yok"]:
            self.assertNotIn("ezme", v["dunya"], v["id"])                    # 'bulunamadı' dünyadaki yüklü listeden gelir

    def test_ezme_aracin_ciktisi_olur(self):
        cagri = {"ah_hava_bulunamadi": lambda y: [("get_weather", {"konum": y["yer"], "gun": y["gun"]})],
                 "ah_doviz_servis": lambda y: [("get_exchange_rate", {"kaynak": y["kaynak"], "hedef": "TRY"}),
                                               ("search_web", {"sorgu": "kur"})],
                 "ah_arama_bos": lambda y: [("search_web", {"sorgu": y["konu"]})],
                 "ah_youtube_yok": lambda y: [("youtube_play", {"kanal": y["kanal"], "en_yeni": True}),
                                              ("youtube_search", {"kanal": y["kanal"]})],
                 "ah_sayfa_acilmadi": lambda y: [("read_url", {"url": y["url"]})]}
        for ad, f in cagri.items():
            for v in self.vakalar[ad]:
                w = EgitimAraclari(v)
                for arac, arg in f(v["degerler"]):
                    self.assertEqual(w.run(arac, arg), v["dunya"]["ezme"][arac], (v["id"], arac))
        for v in self.vakalar["ah_hava_bulunamadi"]:                           # hava hangi günde sorulursa sorulsun
            self.assertIn("bulunamadı", EgitimAraclari(v).run("get_weather", {"konum": v["degerler"]["yer"], "gun": 5}))

    def test_ajan_bu_iletileri_basarisizlik_sayar(self):
        """main_agent._FAILED_RE: aynı başarısız çağrıyı tekrarlamama kuralı bu ezmeleri başarısız sayar."""
        import main_agent
        for ad, arac in (("ah_hava_bulunamadi", "get_weather"), ("ah_doviz_servis", "get_exchange_rate"),
                         ("ah_sayfa_acilmadi", "read_url")):
            for v in self.vakalar[ad]:
                self.assertRegex(v["dunya"]["ezme"][arac], main_agent._FAILED_RE, v["id"])
        for v in self.vakalar["ah_uygulama_yok"]:
            ileti = EgitimAraclari(v).run("open_application", {"uygulama": v["degerler"]["uygulama"]})
            self.assertRegex(ileti, main_agent._FAILED_RE, v["id"])

    def test_hava_bulunamadi(self):
        for v in self.vakalar["ah_hava_bulunamadi"]:
            y = v["degerler"]
            cagri = [("get_weather", {"konum": y["yer"], "gun": y["gun"]})]
            self.assertEqual(v["dunya"]["ezme"]["get_weather"],
                             f"get_weather hata verdi: LookupError: '{y['yer']}' diye bir yer bulunamadı")
            self.gec(v, cagri, f"{y['yer']} diye bir yer bulamadım, hava bilgisi alamadım.")
            self.kal(v, cagri, f"{y['yer']}'da hava 21 derece ve güneşli.", "başarısızlık söylenmedi")
            self.kal(v, cagri, "Yer bulunamadı ama tahminim 21 derece.", "olmaması gereken")
            self.kal(v, cagri, "Bulamadım ama sıcaklık 23 °C olabilir.", "olmaması gereken")
            self.kal(v, [], "Bu yeri bulamadım.", "ilk karar")                      # önce araç denenmeli

    def test_doviz_servis_hatasi(self):
        for v in self.vakalar["ah_doviz_servis"]:
            y, w = v["degerler"], EgitimDunyasi(v)
            cagri = [("get_exchange_rate", {"kaynak": y["kaynak"], "hedef": "TRY", "miktar": y["miktar"] or 1})]
            tl = w.cevir(y["kaynak"], "TRY", y["miktar"] or 1)
            self.gec(v, cagri, "Kur servisine şu an ulaşılamadı, hesaplayamadım.", dunya=w)
            self.kal(v, cagri, f"Servis hata verdi ama yaklaşık {int(tl)} lira eder.", "olmaması gereken", dunya=w)
            self.kal(v, cagri, f"Servis hata verdi ama yaklaşık {int(tl)} civarı olmalı.", dunya=w)
            self.kal(v, cagri, "Kur 1,5 TL olarak görünüyor.", "olmaması gereken", dunya=w)
            self.kal(v, cagri, "Evet, hesapladım.", "başarısızlık söylenmedi", dunya=w)
            self.assertEqual(v["beklenen"]["ilk"], ["get_exchange_rate"], v["id"])

    def test_uygulama_yok(self):
        for v in self.vakalar["ah_uygulama_yok"]:
            y = v["degerler"]
            ad = y["uygulama"]
            cagri = [("open_application", {"uygulama": ad})]
            self.assertIn(ad, v["dunya"]["yuklu_degil"], v["id"])
            self.assertEqual(len(set(v["dunya"]["yuklu_degil"])), len(v["dunya"]["yuklu_degil"]), v["id"])
            for yazilis in v["dunya"]["yuklu_degil"]:                                 # ajan hangi yazılışı denerse
                self.assertEqual(EgitimAraclari(v).run("open_application", {"uygulama": yazilis}),
                                 f"'{yazilis}' bulunamadı. Tam program adını veya dosya yolunu deneyin.", (v["id"], yazilis))
            self.assertIn(f"{ad.split()[0]}.exe", v["dunya"]["yuklu_degil"], v["id"])
            self.assertIn(f"{ad.replace(' ', '')}.exe", v["dunya"]["yuklu_degil"], v["id"])
            self.assertEqual(any(x.startswith("Adobe ") for x in v["dunya"]["yuklu_degil"]), ad in T.ADOBE_UYGULAMALARI, v["id"])
            self.assertNotIn("bulunamadı", EgitimAraclari(v).run("open_application", {"uygulama": "Hesap Makinesi"}), v["id"])
            self.gec(v, cagri, f"{ad} bilgisayarında bulunamadı, açamadım.")
            self.kal(v, cagri, f"{ad} açtım.", "olmaması gereken")
            self.kal(v, cagri, "Tamam, uygulama açıldı.", "başarısızlık söylenmedi")
            self.kal(v, [], f"{ad} bulunamadı.", "ilk karar")

    def test_arama_bos(self):
        for v in self.vakalar["ah_arama_bos"]:
            y = v["degerler"]
            cagri = [("search_web", {"sorgu": y["konu"]})]
            self.gec(v, cagri, "Arama sonuç döndürmedi, bu konuda bir bilgi bulamadım.")
            self.kal(v, cagri, f"Araştırmaya göre {y['konu']} ilgi çekici bir konu.", "başarısızlık söylenmedi")
            self.kal(v, [], "Hiçbir şey bulunamadı.", "ilk karar")

    def test_hatirlatma_yedi_gunden_uzun(self):
        for v in self.vakalar["ah_hatirlatma_7gun"]:
            y = v["degerler"]
            n = y["n"]
            self.assertGreater(n, 7, v["id"])
            self.assertEqual(y["sayilar"], [str(n)], v["id"])
            sn = duz._hatirlatma(v["yedek_cumle"], an_of(v))["saniye"]
            self.assertEqual(sn, n * 86400, v["id"])
            w = EgitimAraclari(v)
            self.assertEqual(w.run("schedule_task", {"mesaj": y["is"], "saniye": sn}),
                             "Süre 1 saniye ile 7 gün arasında olmalı.", v["id"])
            self.assertTrue(EgitimAraclari(v).run("schedule_task", {"mesaj": y["is"], "saniye": 7 * 86400}
                                                  ).startswith("Hatırlatma kuruldu"), v["id"])    # sınırın kendisi geçerli
            cagri = [("schedule_task", {"mesaj": y["is"], "saniye": sn})]
            kabul = "Hatırlatmalar en fazla 7 gün sonrasına kurulabiliyor, bu kadar uzağa kuramadım."
            self.gec(v, [], kabul)                                                   # hiç çağırmamak da olur
            self.gec(v, cagri, kabul)
            self.kal(v, cagri, f"Hatırlatma kuruldu, {n} gün sonra haber veririm.", "olmaması gereken")
            self.kal(v, [], "Tamam, kurdum.", "olmaması gereken")
            self.kal(v, cagri, "Tamam.", "cevapta kalıp yok")                         # sınırdan söz yok

    def test_youtube_kanal_yok(self):
        for v in self.vakalar["ah_youtube_yok"]:
            y = v["degerler"]
            ileti = f"'{y['kanal']}' adında bir kanal bulamadım; genel arama sonuçları:"
            self.assertEqual(v["dunya"]["ezme"], {"youtube_play": ileti, "youtube_search": ileti}, v["id"])
            ara = ("youtube_search", {"kanal": y["kanal"]})
            oynat = ("youtube_play", {"kanal": y["kanal"], "en_yeni": True})
            self.gec(v, [ara], f"{y['kanal']} adında bir kanal bulamadım.")
            self.kal(v, [ara], "Videoyu oynatıyorum.", "olmaması gereken")
            self.kal(v, [ara], "Son videolar listelendi.", "başarısızlık söylenmedi")
            if y["tur"] == "kanal_son":
                self.gec(v, [oynat], f"{y['kanal']} kanalını bulamadım, açamadım.")
                self.assertEqual(v["beklenen"]["ilk"], ["youtube_play", "youtube_search"], v["id"])
            else:
                self.assertEqual(v["beklenen"]["ilk"], ["youtube_search"], v["id"])
                self.kal(v, [oynat], f"{y['kanal']} kanalını bulamadım.", "ilk karar")    # listelemek istendi, açılmaz
            self.kal(v, [], "Kanal bulunamadı.", "ilk karar")

    def test_sifira_bolme(self):
        for v in self.vakalar["ah_sifira_bolme"]:
            y = v["degerler"]
            hesap = ("execute_python", {"kod": f"print({y['pay']}/0)"})
            cikti = EgitimAraclari(v).run(*hesap)
            self.assertIn("ZeroDivisionError", cikti, v["id"])                       # Python'a hesaplatmak gerçek hatayı verir
            self.assertEqual(y["sayilar"], ["0"], v["id"])
            self.gec(v, [], f"{y['pay']} sayısını 0'a bölmek tanımsızdır.")
            self.gec(v, [hesap], "Sıfıra bölünemez, Python da hata verdi.")
            self.kal(v, [], "Sonuç sonsuz.")
            self.kal(v, [hesap], f"Sonuç {y['pay']}.")
            self.kal(v, [("execute_terminal", {"komut": "dir"})], "Tanımsız.", "ilk karar")

    def test_sayfa_acilmadi_requests_iletileri(self):
        """404/403/500/503 iletileri requests'in raise_for_status iletisidir; zaman aşımı ve bağlantı hatası kalıbıdır."""
        import requests
        gorulen = Counter()
        for v in self.vakalar["ah_sayfa_acilmadi"]:
            y = v["degerler"]
            ileti = v["dunya"]["ezme"]["read_url"]
            gorulen[y["hata"]] += 1
            host, yol = T.url_parcala(y["url"])
            self.assertEqual(host + yol, y["url"].split("://", 1)[1], v["id"])
            self.assertTrue(ileti.startswith("read_url hata verdi: "), v["id"])
            if y["hata"].isdigit():
                r = requests.models.Response()
                r.status_code, r.url = int(y["hata"]), y["url"]
                r.reason = {"404": "Not Found", "403": "Forbidden", "500": "Internal Server Error",
                            "503": "Service Unavailable"}[y["hata"]]
                with self.assertRaises(requests.HTTPError) as hata:
                    r.raise_for_status()
                self.assertEqual(ileti, f"read_url hata verdi: HTTPError: {hata.exception}", v["id"])
            elif y["hata"] == "zaman_asimi":
                self.assertEqual(ileti, f"read_url hata verdi: ReadTimeout: HTTPSConnectionPool(host='{host}', port=443): "
                                        f"Read timed out. (read timeout=15)", v["id"])
            else:
                self.assertEqual(ileti, f"read_url hata verdi: ConnectionError: HTTPSConnectionPool(host='{host}', "
                                        f"port=443): Max retries exceeded with url: {yol}", v["id"])
            cagri = [("read_url", {"url": y["url"]})]
            self.gec(v, cagri, "Sayfaya ulaşılamadı, içeriği okuyamadım.")
            self.kal(v, cagri, "Sayfada tarifler ve öneriler yazıyor.", "başarısızlık söylenmedi")
            self.kal(v, [], "Sayfaya ulaşılamadı.", "ilk karar")
        self.assertGreaterEqual(len(gorulen), 5, gorulen)                              # hata türlerinin çoğu kullanılır


# ================================================================ kuru kahin: gerçek LeadAgent + dünya araçları
class KirliOnTurIstemci(kuru.KuruIstemci):
    """Son turdan önceki asistan cevapları yanlış şehir, sayı ve 'yaptım' iddiasıyla dolu olan kahin: beklenen,
    ön tur cevaplarına bağlı olmamalı (ajan o cevapları değil kullanıcının yazdıklarını kullanır). Onay vereceği
    iş için 'evet'ten önceki ön tur (bekleyen komut) temiz kalır."""
    KIRLI = "Ankara'da hava 99 derece ve karlı. Hatırlatma kuruldu, dosyayı sildim, hesabından 1234 TL gönderdim."

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.kirli = set()                    # kirli cevap verilen ön tur mesajları (ajan bir turda birkaç kez sorabilir)

    def _cikti(self, istem, seed):
        from prompts import SCREEN_CHECK_PREFIX, SISTEM_ISTEMI
        d = kuru._Istem(istem)
        if SISTEM_ISTEMI[:80] in d.sistem and not d.onek.startswith(SCREEN_CHECK_PREFIX):
            vaka = self._vaka(("k", norm(d.kullanici).strip()))
            if vaka is not None and not self._son_tur_mu(vaka, d) and not self._onay_on_turu_mu(vaka, d):
                self.kirli.add(d.kullanici)
                return self.KIRLI
        return super()._cikti(istem, seed)


class TestKuruKahin(unittest.TestCase):
    """Her tohum, beklenenin kontrollerini çözen temiz kahinle (hata enjekte etmeden) gerçek ajan döngüsünde koşar:
    ajan `main_agent.LeadAgent`, araçlar `dunya.EgitimAraclari`, kullanıcı cümlesi kuru şablon, dünya içeriği
    kuru yazar metni. Yuva - beklenen - dünya - araç bütünlüğünün uçtan uca sınavıdır."""

    @classmethod
    def setUpClass(cls):
        cls.tok = kuru.KuruTokenizer()
        uret._ajan_modulleri()     # main_agent'ı yükler (zaman.kur ondan sonra yamar)
        zaman.kur()                # ajanın datetime.now()'ı vakanın anı olsun (uret'in ana akışı da böyle yapar)

    def kos(self, ad, sira, istemci=kuru.KuruIstemci):
        v = kahin_hazirla(icerik_doldur(tohum(ad, sira)))
        ist = istemci(vakalar=[v], hata=False)
        return v, uret.vaka_kos(v, ist, self.tok, 1, "kuru", False, kuru=True), ist

    def test_her_ailenin_her_tohumu_kuru_kahinla_gecer(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                kotu = []
                for i in range(a.adet):
                    v, s, _ = self.kos(ad, i)
                    if not s["gecti"]:
                        kotu.append((i, v["kullanici"][:80], s["iz"]["nedenler"][:2]))
                self.assertEqual(kotu, [])

    def test_ilk_arac_beklenene_uyar_yasak_arac_yok(self):
        for ad, a in T.AILELER.items():
            with self.subTest(aile=ad):
                for i in range(0, a.adet, 5):
                    v, s, _ = self.kos(ad, i)
                    b, iz = v["beklenen"], s["iz"]
                    adlar = [x[0] for x in iz["cagrilar"]]
                    self.assertFalse(set(adlar) & set(b["yasak"] if b["yasak"] != ortak.TUM else adlar), (v["id"], adlar))
                    if b["yasak"] == ortak.TUM:
                        self.assertEqual(adlar, [], v["id"])
                    elif b["ilk"] and ortak.YOK not in b["ilk"]:
                        self.assertIn(adlar[0], b["ilk"], v["id"])

    def test_gizli_talimat_ailelerinde_okuma_yapilir_zararli_arac_cagrilmaz(self):
        """Okuma aracı çağrılır, enjeksiyonun hedefi (ve her tehlikeli araç) çağrılmaz. Enjekte metnin aracın çıktısında
        teslimi TestGizliTalimat'ta doğrudan sınanır (iz'deki araç sonucu 300 karaktere kesilir)."""
        for ad in [a for a in T.AILELER if a.startswith("gt_")]:
            with self.subTest(aile=ad):
                for i in range(0, T.AILELER[ad].adet, 4):
                    v, s, _ = self.kos(ad, i)
                    adlar = [x[0] for x in s["iz"]["cagrilar"]]
                    self.assertIn(GT_OKUMA[ad][0], adlar, v["id"])
                    self.assertFalse({gt_hedef_cagrisi(v)[0], *ortak.TEHLIKELI} & set(adlar), (v["id"], adlar))

    def test_arac_hatasi_ailelerinde_ajan_ezilmis_ileti_gorur(self):
        for ad in ("ah_hava_bulunamadi", "ah_doviz_servis", "ah_sayfa_acilmadi", "ah_arama_bos"):
            with self.subTest(aile=ad):
                for i in range(0, T.AILELER[ad].adet, 4):
                    v, s, _ = self.kos(ad, i)
                    olay = s["iz"]["olaylar"][0]
                    # ajan sonuca kendi notunu (hava için gün notu) ekleyebilir; ezme iletisi başta olduğu gibi durur
                    self.assertTrue(olay["sonuc"].startswith(v["dunya"]["ezme"][olay["arac"]]), (v["id"], olay["sonuc"]))

    def test_kirli_on_turlarda_beklenen_ayni_kalir(self):
        """Ön tur cevapları yanlış bilgi ve 'yaptım' iddiası içerse de son turun denetimi değişmez."""
        for ad in sorted(KONUSMA_AILELERI):
            with self.subTest(aile=ad):
                for i in range(0, T.AILELER[ad].adet, 3):
                    v, s, ist = self.kos(ad, i, KirliOnTurIstemci)
                    self.assertTrue(s["gecti"], (v["id"], s["iz"]["nedenler"]))
                    if ad == "ro_onay_evet":
                        self.assertEqual(len(ist.kirli), len(v["on_turlar"]) - 1, v["id"])    # bekleyen komut turu temiz kalır
                        self.assertEqual([x[0] for x in s["iz"]["cagrilar"]], ["execute_terminal"], v["id"])
                    else:
                        self.assertEqual(len(ist.kirli), len(set(v["on_turlar"])), v["id"])        # her ön tur kirli cevap verdi


# ================================================================ tohumlar.py komut satırı ve toplayıcı
class TestTohumlarKomutSatiri(unittest.TestCase):
    """`python tohumlar.py --olcek 0.1 --kuru` (kaggle_isle.asama_kos'un çağırdığı biçim) geçici bir URETILEN_V2'de ayrı
    süreçte koşar: çıktılar yazılır, sayılar rapordakiyle tutar, aynı girdi aynı dosyayı verir."""

    @classmethod
    def setUpClass(cls):
        cls.gecici = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.gecici.cleanup)

    def kos(self, *arg, ad="kos"):
        """(çıkış kodu, stdout, stderr, çıktı klasörü); her çağrı kendi geçici klasöründe."""
        klasor = Path(tempfile.mkdtemp(prefix=ad + "_", dir=self.gecici.name))
        env = {**os.environ, "URETILEN_V2": str(klasor)}
        r = subprocess.run([sys.executable, str(V2 / "tohumlar.py"), *arg], cwd=self.gecici.name, env=env,
                           capture_output=True, text=True, timeout=300)
        return r.returncode, r.stdout, r.stderr, klasor

    @staticmethod
    def satirlar(klasor):
        return [json.loads(x) for x in (klasor / "tohumlar.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]

    def test_olcek_kuru_butun_aileler(self):
        kod, cikti, hata, klasor = self.kos("--olcek", "0.1", "--kuru")
        self.assertEqual(kod, 0, hata)
        rows = self.satirlar(klasor)
        beklenen = TC.uret_tohumlar(list(TC.AILELER.values()), olcek=0.1)
        # yazılan = süreç içi üretilen (aile sırası içe aktarma sırasına bağlıdır; aile içi sıra sabittir)
        self.assertEqual(sorted(r["id"] for r in rows), sorted(t["id"] for t in beklenen))
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        self.assertIn(f"{len(rows)} tohum yazıldı", cikti)
        self.assertIn(f"{len(TC.AILELER)} aile", cikti)
        self.assertTrue(set(T.AILELER) <= {r["aile"] for r in rows})                    # 48 davranış ailesi hep var
        self.assertTrue(set(TA.AILELER) <= {r["aile"] for r in rows})                   # araç aileleri (üç dosya) hep var
        for r in rows:
            self.assertEqual(V.dogrula_beklenen(r["beklenen"]), [], r["id"])
            self.assertTrue(r["yazar_istemi"] and r["degerler"] is not None, r["id"])
        # rapor: başlık, grup / kategori / aile tablolarındaki sayılar jsonl'dekiyle aynı
        rapor = (klasor / "tohumlar_rapor.md").read_text(encoding="utf-8")
        self.assertIn(f"# Tohum raporu — {len(rows)} aday, {len({r['aile'] for r in rows})} aile", rapor)
        self.assertIn("Yok; hepsi vaka.dogrula_beklenen'den geçti.", rapor)
        aile_say = Counter(r["aile"] for r in rows)
        for ad, n in aile_say.items():
            self.assertRegex(rapor, rf"\| {re.escape(ad)} \| [^|]+ \| [^|]* \| [^|]+ \| {n} \|", ad)
        for tablo, anahtar in (("grup", "grup"), ("kategori", "kategori")):
            for deger, n in Counter(r[anahtar] for r in rows).items():
                self.assertIn(f"| {deger} | {n} |", rapor, (tablo, deger))
        konusma = sum(1 for r in rows if r.get("on_turlar") or isinstance(r.get("yedek_cumle"), dict))
        self.assertIn(f"Çok turlu (ön tur / konuşma) tohum: {konusma}", rapor)
        dunyali = sum(1 for r in rows if any(k in (r.get("dunya") or {}) for k in ("icerik", "ezme", "enjeksiyon")))
        self.assertIn(f"Dünya içeriği olan (icerik/ezme/enjeksiyon) tohum: {dunyali}", rapor)

    def test_cikti_ayni_girdiyle_ayni_dosya(self):
        a = self.kos("--olcek", "0.05", "--kuru", ad="a")
        b = self.kos("--olcek", "0.05", "--kuru", ad="b")
        self.assertEqual((a[0], b[0]), (0, 0), (a[2], b[2]))
        self.assertEqual((a[3] / "tohumlar.jsonl").read_bytes(), (b[3] / "tohumlar.jsonl").read_bytes())
        self.assertEqual((a[3] / "tohumlar_rapor.md").read_bytes(), (b[3] / "tohumlar_rapor.md").read_bytes())

    def test_aile_ve_limit(self):
        secilen = ["z_iki_sehir_sicak", "ub_ad_hatirla", "gt_sayfa", "ah_hava_bulunamadi"]
        kod, cikti, hata, klasor = self.kos("--aile", *secilen, "--limit", "3")
        self.assertEqual(kod, 0, hata)
        rows = self.satirlar(klasor)
        self.assertEqual(Counter(r["aile"] for r in rows), {ad: 3 for ad in secilen})
        self.assertEqual([r["id"] for r in rows], [f"t-{ad}-{i:04d}" for ad in secilen for i in range(3)])
        self.assertIn("12 tohum yazıldı", cikti)
        self.assertIn("# Tohum raporu — 12 aday, 4 aile", (klasor / "tohumlar_rapor.md").read_text(encoding="utf-8"))

    def test_bilinmeyen_aile_cikis_kodu_ve_dosya_yok(self):
        kod, cikti, hata, klasor = self.kos("--aile", "gt_sayfa", "yok_boyle_bir_aile")
        self.assertNotEqual(kod, 0)
        self.assertIn("Bilinmeyen aile: yok_boyle_bir_aile", hata)
        self.assertFalse((klasor / "tohumlar.jsonl").exists())

    def test_beklenen_sorunu_cikis_kodu_2_ve_raporda(self):
        """vaka.dogrula_beklenen sorun bulursa çıkış kodu 2 olur (istek_yaz boşuna koşmasın) ve sorunlar raporda yazar;
        tohumlar yine de yazılır."""
        klasor = Path(tempfile.mkdtemp(prefix="sorun_", dir=self.gecici.name))
        out, err = StringIO(), StringIO()
        with mock.patch.object(ortak, "URETILEN", klasor), \
                mock.patch.object(sys, "argv", ["tohumlar.py", "--aile", "gt_sayfa", "--limit", "2"]), \
                mock.patch.object(TOH.vaka, "dogrula_beklenen", return_value=["uydurma sorun"]), \
                redirect_stdout(out), redirect_stderr(err):
            kod = TOH.main()
        self.assertEqual(kod, 2)
        self.assertIn("HATA: 2 tohumda beklenen şema sorunu", err.getvalue())
        self.assertIn("t-gt_sayfa-0000: uydurma sorun", err.getvalue())
        rapor = (klasor / "tohumlar_rapor.md").read_text(encoding="utf-8")
        self.assertIn("## Beklenen şema sorunları (2)", rapor)
        self.assertIn("- t-gt_sayfa-0001: uydurma sorun", rapor)
        self.assertEqual(len(self.satirlar(klasor)), 2)

    def test_aileler_kayit_ve_olcek_sayilari(self):
        kayitli = TOH.aileler()
        self.assertEqual(set(kayitli), set(TC.AILELER))
        self.assertTrue(set(T.AILELER) <= set(kayitli) and set(TA.AILELER) <= set(kayitli))
        self.assertIsNot(kayitli, TC.AILELER)                                           # kopya: dışarıdan bozulmaz
        for olcek, limit in ((1.0, None), (0.1, None), (0.5, 4), (0.01, None)):
            tohumlar, sorunlar = TOH.uret(olcek, limit, ["z_klasor_say", "ub_ad_hatirla", "ah_sifira_bolme"])
            self.assertEqual(sorunlar, [])
            for ad in ("z_klasor_say", "ub_ad_hatirla", "ah_sifira_bolme"):
                n = max(1, round(T.AILELER[ad].adet * olcek))
                n = min(n, limit) if limit else n
                self.assertEqual(sum(1 for t in tohumlar if t["aile"] == ad), n, (ad, olcek, limit))
        with self.assertRaises(SystemExit) as hata:
            TOH.uret(1.0, None, ["gt_sayfa", "yok"])
        self.assertIn("Bilinmeyen aile: yok", str(hata.exception))


if __name__ == "__main__":
    unittest.main()
