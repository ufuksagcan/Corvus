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
from datetime import datetime
from pathlib import Path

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
import tohumlar_arac as TA  # noqa: E402
import tohumlar_davranis as T  # noqa: E402
import uret  # noqa: E402
import vaka as V  # noqa: E402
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
        testler = ortak.test_cumleleri()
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
