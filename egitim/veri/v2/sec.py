"""Sözleşmeyle seçim ve kapılar (TASARIM.md "Seçim ve kapılar"): üretilen denemelerden eğitim verisini kurar.

    python egitim/veri/v2/sec.py [--olcek 1.0] [--butce 3300] [--kuru] [--tohum 2026] [--dagilim-uyari]

Girdi (URETILEN): vakalar_massive.jsonl, vakalar_yazilan.jsonl, oz_uretim.jsonl, ogretmen_uretim.jsonl.
Çıktı (URETILEN): egitim_verisi_v2.jsonl, manifest.json, dagilim_raporu.md, denetim_ornekleri.md.
Çıkış kodu: 0 tamam; 2 dağılım kapısı (sözleşmenin bir hücresi tutmadı; --dagilim-uyari ile yalnız raporlanır);
3 önek tutarlılığı (istemlerin %0,5'inden fazlası eğitim tarafında aynı kurulamıyor). Kapı kaybetse de bütün çıktılar
önce yazılır.

Seçim (Secici):
  1. Vaka başına en iyi deneme: öz temiz > öğretmen temiz > öz kirli > öğretmen kirli (çifti olmayan ya da kalite
     süzgecinden geçmeyen deneme sayılmaz). Aynı kullanıcı mesajı bir kez girer.
  2. Taban: en kıt hücreden başlayarak (araç, davranış, etiket payı, yazım; grup tabanları en son) her hücrenin
     tabanı; adaylar zor > orta > kolay, sonra çeşitlilik (aile, tekil değer) sırasıyla.
  3. Hedef: davranışlar ve gruplar hedefe kadar doldurulur. Her ekleme grup hedefini/tavanını, tekil tavanını ve
     etiketlerin üst paylarını aşmaz.
  4. Onarım: kesin sayılar üzerinden fazlalar çıkarılır, eksik paylar tamamlanır.
  5. Çift bütçesi: aşılırsa önce kolay vakaların araç sonrası `cevap` çiftleri düşer (araç kararı kalır), sonra
     gruplar tabanlarına doğru oranlı küçülür (tabanı bozmayan, kolay ve en yinelenen vakadan başlayarak).
Hepsi tohumla deterministiktir.
"""
import argparse
import heapq
import json
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import ortak
import kapilar
import sozlesme
from sozlesme import Aday, Sozlesme

ZORLUK_SIRA = {"zor": 0, "orta": 1, "kolay": 2}
KARAR_CIFTLERI = {"arac", "onay", "aktarim"}      # aracı seçme kararını öğreten çiftler (cevap çifti düşse de kalır)
MANIFEST_DOSYALARI = ("prompts.py", "tool_schemas.py", "main_agent.py", "guvenlik.py", "arguman_duzelt.py", "config.py")
DENETIM_ADEDI = 20


# ---------------------------------------------------------------- yükleme
def yukle(uretilen: Path) -> tuple[dict, list[tuple[str, dict]]]:
    """(vakalar: id -> vaka, denemeler: [(kaynak, kayıt)]); kaynak "oz" ya da "ogretmen" (dosyadan)."""
    vakalar = {}
    for ad in ("vakalar_massive.jsonl", "vakalar_yazilan.jsonl"):
        for v in ortak.oku_jsonl(uretilen / ad):
            vakalar[v["id"]] = v
    denemeler = [(kaynak, k) for kaynak, ad in (("oz", "oz_uretim.jsonl"), ("ogretmen", "ogretmen_uretim.jsonl"))
                 for k in ortak.oku_jsonl(uretilen / ad)]
    return vakalar, denemeler


def deneme_sirasi(kaynak: str, d: dict) -> int:
    """Küçük iyi: öz temiz 0 < öğretmen temiz 1 < öz kirli 2 < öğretmen kirli 3."""
    return (0 if d.get("sinif") == "temiz" else 2) + (1 if kaynak == "ogretmen" else 0)


def cagri_adlari(iz: dict | None) -> frozenset:
    ad_listesi = set()
    for c in (iz or {}).get("cagrilar") or []:
        ad = c.get("name") or c.get("arac") if isinstance(c, dict) else c[0] if c else None
        if isinstance(ad, str) and ad in ortak.ARAC_GRUBU:
            ad_listesi.add(ad)
    return frozenset(ad_listesi)


def adaylari_kur(vakalar: dict, denemeler: list, tohum: int, istat: Counter,
                 ayrintilar: dict | None = None) -> list[Aday]:
    """Her vakadan en iyi, kalite süzgecinden geçen denemeyle bir `Aday`. Elenenler `istat`'a (neden -> sayı),
    ayrıntılar `ayrintilar`'a ("kalite": [{"id", "sorunlar"}]) yazılır."""
    ayrintilar = {} if ayrintilar is None else ayrintilar
    denemeler_id = defaultdict(list)
    for kaynak, d in denemeler:
        denemeler_id[d["id"]].append((kaynak, d))
    istat["uretimsiz_vaka"] = sum(1 for i, v in vakalar.items() if i not in denemeler_id and v.get("kullanici"))
    adaylar = []
    for id_ in sorted(denemeler_id):
        v = vakalar.get(id_)
        if v is None:
            istat["vaka_kaydi_yok"] += 1
            continue
        if v.get("grup") not in sozlesme.GRUP_HEDEF:
            istat["bilinmeyen_grup"] += 1
            continue
        secenekler = sorted(denemeler_id[id_], key=lambda kd: (deneme_sirasi(*kd), -len(kd[1].get("ciftler") or [])))
        secilen, sorunlar = None, []
        for kaynak, d in secenekler:
            if not d.get("gecti", True) or not d.get("ciftler"):
                continue
            sorun = kapilar.ciftler_sorunlari(d["ciftler"])
            if sorun:
                sorunlar.append(sorun)
                continue
            secilen = (kaynak, d)
            break
        if secilen is None:
            if sorunlar:
                istat["kalite"] += 1
                ayrintilar.setdefault("kalite", []).append({"id": id_, "sorunlar": sorunlar[0]})
            else:
                istat["cift_yok"] += 1
            continue
        kaynak, d = secilen
        ciftler = []
        for c in d["ciftler"]:
            neden = uydurma_nedeni(c) or bicim_nedeni(c)
            if neden:
                istat[neden] += 1
            else:
                ciftler.append(c)
        if not ciftler:
            continue
        davranislar = list(v.get("davranislar") or ["tek"])
        if v.get("gurultu") and "yazim" not in davranislar:  # gürültülü istek = yazım davranışı
            davranislar.append("yazim")
        tekil = v.get("tekil")
        adaylar.append(Aday(
            id=id_, grup=v["grup"], davranislar=davranislar, kategori=v.get("kategori") or d.get("kategori"),
            aile=str(v.get("aile") or "?"), etiketler=dict(v.get("etiketler") or {}),
            tekil=str(tekil) if tekil not in (None, "") else None, araclar=cagri_adlari(d.get("iz")),
            zorluk=d.get("zorluk") if d.get("zorluk") in ZORLUK_SIRA else "orta",
            uretici=d.get("uretici") or (ortak.OGRETMEN_MODEL if kaynak == "ogretmen" else ortak.OZ_MODEL),
            kaynak=kaynak, sinif=d.get("sinif") or "kirli", tum_ciftler=ciftler, vaka=v, deneme=d,
            tie=random.Random(f"{tohum}#{id_}").random()))
    return tekrarlari_ele(adaylar, istat)



_SAYI = re.compile(r"\d+(?:[.,]\d+)*")


def dayanaksiz_sayilar(cift: dict) -> list[str]:
    """Araç sonucu görmüş bir cevap çiftinde, bağlamın hiçbir yerinde geçmeyen (2+ haneli, yıl olmayan) sayılar.

    Dünyayı üretici modelin kendisi doldurduğunda cevap, sonuçta olmayan bir rakam uydurabilir; böyle bir
    hedef modele "araç sonucunu değil hafızanı söyle" öğretir. Biçim farkı (1.234 / 1234, 3,5 / 3.5) sayılmaz.
    """
    if cift.get("tur") != "cevap" or not any(m.get("role") == "tool" for m in cift.get("mesajlar") or []):
        return []
    baglam = json.dumps(cift.get("mesajlar") or [], ensure_ascii=False)
    kaynak = {re.sub(r"\D", "", x) for x in _SAYI.findall(baglam)}
    sonuc = []
    for s in _SAYI.findall(cift.get("hedef") or ""):
        rakam = re.sub(r"\D", "", s)
        if len(rakam) >= 2 and rakam not in kaynak and not re.fullmatch(r"(19|20)\d\d", rakam):
            sonuc.append(s)
    return sonuc


_BOS_SONUC = re.compile(r"döndürmedi|bulunamadı|hata verdi|Traceback|zaman aşımı|ReadTimeout|açılamadı|erişilemedi", re.I)
_TAHMIN = re.compile(r"\bbelki\b|\bolabilir\b(?!\s*mi)|muhtemelen|büyük ihtimalle|tahminen", re.I)
_OZEL_AD = re.compile(r"(?<![.!?:\n]\s)(?<!^)(?<!\*\*)\b([A-ZÇĞİÖŞÜ][a-zçğıöşü]{2,})")


def _kok(kelime: str) -> str:
    """Türkçe ek farkını kaba yutmak için kesme işaretinden önceki ilk 5 harf (Ankara'da ~ Ankara)."""
    return kelime.split("'")[0].split("’")[0].replace("İ", "i").replace("I", "ı").lower()[:5]


def dayanaksiz_adlar(cift: dict) -> list[str]:
    """Arama/sayfa sonucuna dayanan cevapta, bağlamın hiçbir yerinde geçmeyen özel adlar (cümle başı sayılmaz)."""
    mesajlar = cift.get("mesajlar") or []
    araclar = {t.get("function", {}).get("name") for m in mesajlar for t in m.get("tool_calls") or []}
    if cift.get("tur") != "cevap" or not araclar & {"search_web", "read_url"}:
        return []
    kaynak = {_kok(w) for w in re.findall(r"\w+", json.dumps(mesajlar, ensure_ascii=False))}
    return [w for w in _OZEL_AD.findall(cift.get("hedef") or "") if _kok(w) not in kaynak]


def tahmin_yurutuyor(cift: dict) -> bool:
    """Araç boş ya da hatalı döndükten sonra cevap "belki, olabilir" diye sonuçta olmayan bir açıklama uyduruyor mu."""
    araclar = [m for m in cift.get("mesajlar") or [] if m.get("role") == "tool"]
    if cift.get("tur") != "cevap" or not araclar:
        return False
    return bool(_BOS_SONUC.search(str(araclar[-1].get("content") or "")[:200]) and _TAHMIN.search(cift.get("hedef") or ""))


def uydurma_nedeni(cift: dict) -> str | None:
    """Cevap çifti araç sonucunun söylemediği bir şeyi söylüyorsa istatistik anahtarı, yoksa None."""
    if dayanaksiz_sayilar(cift):
        return "dayanaksiz_sayi"
    if tahmin_yurutuyor(cift):
        return "bos_sonucta_tahmin"
    if dayanaksiz_adlar(cift):
        return "dayanaksiz_ad"
    return None


_CAGRI = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)
_TIRNAK = re.compile(r'"[^"]*"|“[^”]*”')
_BIRINCI_SAHIS = re.compile(r"\b(benim|ben|bana)\b|\b\w{3,}(ım|im|um|üm|yorum)\b", re.I)
_KARISIK_SAHIS = re.compile(r"\b(kedim|köpeğim|kuşum|eşim|kızım|oğlum|kardeşim|arabam|doğum günüm|alerjim)"
                            r"(in|ın|un|ün|iz|ız)?\b|\bsenin adım\b|\b(arkamda|etrafımda)\b", re.I)
_UYDURMA_YOL = re.compile(r"C:\\Users\\(Kullanici|Public|<|\$)|<kullan", re.I)


def bicim_nedeni(cift: dict) -> str | None:
    """Elle temizlikte en sık çıkan, kurala dökülebilen hatalar; istatistik anahtarı ya da None.

    Hafıza kaydı üçüncü şahıs yazılır ("Kullanıcının kedisinin adı Duman."); cevapta asistan kullanıcının
    eşyasını kendininmiş gibi anmaz ("kedimin adı"), sistem istemindeki "asistansın"ı kopyalamaz. Tırnak içi
    (kullanıcıdan ya da hafızadan alıntı) cevapta sayılmaz.
    """
    hedef = cift.get("hedef") or ""
    kullanici = [m.get("content") or "" for m in cift.get("mesajlar") or [] if m.get("role") == "user"]
    on = hedef.split("<tool_call>")[0].strip()
    if on and "<tool_call>" in hedef and len(on.split()) <= 2:
        return "cagri_oncesi_kirinti"
    for m in _CAGRI.finditer(hedef):
        try:
            cagri = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        arg = cagri.get("arguments") or {}
        if cagri.get("name") == "save_memory":
            bilgi = str(arg.get("bilgi") or "")
            if not bilgi.startswith("Kullanıcı") and _BIRINCI_SAHIS.search(bilgi):
                return "hafiza_birinci_sahis"
            if kullanici and bilgi.strip(" .").lower() == kullanici[-1].strip(" .").lower():
                return "hafiza_aynen_kopya"
        if any(isinstance(v, str) and _UYDURMA_YOL.search(v) for v in arg.values()):
            return "uydurma_yol"
    if cift.get("tur") != "cevap":
        return None
    dis = _TIRNAK.sub(" ", hedef)
    if "asistansın" in dis or re.search(r"rol yapmam gerek|girmem gerek", dis):
        return "ters_kimlik"
    if _KARISIK_SAHIS.search(dis) or re.search(r"\bKullanıcının\b", dis):
        return "karisik_sahis"
    return None


def tekrarlari_ele(adaylar: list[Aday], istat: Counter) -> list[Aday]:
    """Aynı kullanıcı mesajı (ve aynı on_turlar) birden çok vakada geliyorsa en iyi denemeli olan kalır."""
    def sade(metin):    # büyük/küçük harf, fazla boşluk ve uçtaki noktalama farkı aynı mesajdır
        return " ".join(ortak.norm(metin).split()).strip(" .,!?;:")

    en_iyi = {}
    for a in adaylar:
        anahtar = (a.grup, sade(a.vaka.get("kullanici")), tuple(sade(m) for m in a.vaka.get("on_turlar") or []))
        eski = en_iyi.get(anahtar)
        if eski is None or (deneme_sirasi(a.kaynak, a.deneme), -len(a.tum_ciftler), a.id) < \
                (deneme_sirasi(eski.kaynak, eski.deneme), -len(eski.tum_ciftler), eski.id):
            en_iyi[anahtar] = a
    kalan = {id(a) for a in en_iyi.values()}
    istat["tekrar"] += sum(1 for a in adaylar if id(a) not in kalan)
    return [a for a in adaylar if id(a) in kalan]


# ---------------------------------------------------------------- seçim
class Secici:
    """Sözleşmeye göre aday havuzundan seçim. Sayaç anahtarları ve kurallar sozlesme.py'dedir; burada yalnız
    algoritma var. `testler`: sızıntı için zorlu/gizli test cümleleri (None: denetleme)."""

    def __init__(self, soz: Sozlesme, adaylar: list[Aday], testler: list[str] | None = None):
        self.soz, self.adaylar = soz, adaylar
        self.denetci = kapilar.denetci_kur(testler) if testler is not None else None
        self.id_aday = {a.id: a for a in adaylar}
        self.sayac, self.secili = Counter(), {}
        self.elenen = {}             # id -> testlere benzeyen kullanıcı mesajı (seçim sırasında sızıntı)
        self.cikarilan = set()       # seçilip sonra çıkarılanlar: yeniden eklenmez (onarım dönüp durmasın)
        self.aile_say, self.tekil_say = Counter(), Counter()
        self.istat = Counter()
        self.fazlar = {}             # faz -> (vaka, çift)
        self.indeks = defaultdict(list)
        self.kural_idx = defaultdict(list)
        for r in soz.kurallar:
            self.kural_idx[r.anahtar].append(r)
        for a in adaylar:
            for k in a.anahtarlar:
                self.indeks[k].append(a)
            r = soz.tekil_kurali(a.grup, a.tekil) if a.tekil else None
            if r and not self.kural_idx[r.anahtar]:
                self.kural_idx[r.anahtar].append(r)
        self._yiginlar = {}
        self._kurbanlar = {}
        self._ust_kurallari = []

    # ---- durum
    def _tekil_anahtari(self, a):
        return (a.grup, a.tekil) if a.tekil else None

    def _ekle(self, a):
        self.secili[a.id] = a
        self.sayac.update(a.anahtarlar)
        self.aile_say[a.aile] += 1
        if a.tekil:
            self.tekil_say[self._tekil_anahtari(a)] += 1

    def _cikar(self, a):
        del self.secili[a.id]
        self.cikarilan.add(a.id)
        self.sayac.subtract(a.anahtarlar)
        self.aile_say[a.aile] -= 1
        if a.tekil:
            self.tekil_say[self._tekil_anahtari(a)] -= 1

    def _payda(self, r) -> int:
        return sum(self.sayac[k] for k in r.payda)

    def _oncelik(self, a):
        """Küçük önce: zor > orta > kolay, sonra az seçilmiş aile, az seçilmiş tekil değer, sabit rastgele."""
        return (ZORLUK_SIRA[a.zorluk], self.aile_say[a.aile],
                self.tekil_say[self._tekil_anahtari(a)] if a.tekil else 0, a.tie)

    def _yigin(self, faz, anahtar):
        k = (faz, anahtar)
        if k not in self._yiginlar:
            yigin = [(self._oncelik(a), a.id) for a in self.indeks.get(anahtar, ()) if a.id not in self.secili]
            heapq.heapify(yigin)
            self._yiginlar[k] = yigin
        return self._yiginlar[k]

    def _ust_sinir(self, r) -> int:
        """Eklerken uygulanan üst sınır: payda henüz bilinmediği için beklenen payda (grup hedefi) ya da, ikili
        dengede, anlık payda (küçük sayılarda tohum payıyla) kullanılır. Kesin denetim onarımda ve kapıdadır."""
        if not r.payda:
            return r.ust
        if r.beklenen is not None:
            return r.ust_say(r.beklenen)
        return max(2, r.ust_say(self._payda(r) + 1) + 1)

    def _uygun(self, a, faz) -> bool:
        if a.id in self.secili or a.id in self.elenen or a.id in self.cikarilan:
            return False
        g = a.grup
        sinir = self.soz.grup_hedef[g] if faz == "doldur" else self.soz.grup_tavan[g]
        if self.sayac[f"g:{g}"] >= sinir:
            return False
        for k in a.anahtarlar:
            for r in self.kural_idx.get(k, ()):
                if r.ust is None or r.tur == "grup" or (r.yumusak and faz != "doldur"):
                    continue
                if self.sayac[k] + 1 > self._ust_sinir(r):
                    return False
        if self.denetci is not None:
            cumle = kapilar.sizinti_var_mi(a, self.denetci)
            if cumle:
                self.elenen[a.id] = cumle
                return False
        return True

    def _sonraki(self, yigin, faz):
        while yigin:
            onc, id_ = heapq.heappop(yigin)
            a = self.id_aday[id_]
            if id_ in self.secili or id_ in self.elenen or id_ in self.cikarilan:
                continue
            simdi = self._oncelik(a)
            if simdi != onc:        # sayaçlar arttı: sırası geriledi (monoton), yeniden yerleştir
                heapq.heappush(yigin, (simdi, id_))
                continue
            if self._uygun(a, faz):
                return a
        return None

    def _cek(self, anahtar, hedef, faz):
        yigin = self._yigin(faz, anahtar)
        while self.sayac[anahtar] < hedef:
            a = self._sonraki(yigin, faz)
            if a is None:
                return False
            self._ekle(a)
        return True

    # ---- 1. taban
    def _gerekli(self, r) -> int | None:
        """r.anahtar için şu an gereken en az sayı (pay kurallarında beklenen paydaya göre)."""
        if r.alt is None:
            return None
        if not r.payda:
            return r.alt
        payda = self._payda(r)
        return r.alt_say(max(payda, r.beklenen) if r.beklenen is not None else payda)

    def taban_doldur(self):
        """En kıt hücreden başlayıp her hücrenin tabanını sağlar. Gruplar sona kalır: her aday bir gruba girer, onların
        taban sayısı kendiliğinden çok adayla dolar; araç/davranış/etiket hücreleri ise kıt ve gruplar arası kesişir."""
        tukendi = set()
        kurallar = [r for r in self.soz.kurallar if r.alt is not None]
        while True:
            eksik = []
            for r in kurallar:
                gerek = self._gerekli(r)
                if r.ad in tukendi or self.sayac[r.anahtar] >= gerek:
                    continue
                kitlik = len(self.indeks.get(r.anahtar, ())) / max(1, gerek - self.sayac[r.anahtar])
                eksik.append((r.tur == "grup", kitlik, r.ad, r))
            if not eksik:
                return
            r = min(eksik, key=lambda x: x[:3])[3]
            yigin = self._yigin("taban", r.anahtar)
            while self.sayac[r.anahtar] < self._gerekli(r):
                a = self._sonraki(yigin, "taban")
                if a is None:
                    tukendi.add(r.ad)
                    break
                self._ekle(a)

    # ---- 2. hedef
    def doldur(self):
        for r in self.soz.kurallar:
            if r.tur == "davranis":
                self._cek(r.anahtar, r.hedef, "doldur")
        for g in sorted(self.soz.grup_hedef):
            self._cek(f"g:{g}", self.soz.grup_hedef[g], "doldur")

    # ---- 3. onarım (kesin sayılarla)
    def _kurban_anahtari(self, a):
        """Küçük önce atılır: kolay, çok yinelenen aile, çok çiftli, sabit rastgele."""
        return (-ZORLUK_SIRA[a.zorluk], -self.aile_say[a.aile], -len(a.ciftler), a.tie)

    def _birakilabilir(self, a) -> bool:
        """a çıkınca hiçbir taban (grup, araç, davranış, etiket sayısı ve payı, yazım) bozulmuyor mu?"""
        for k in a.anahtarlar:
            for r in self.kural_idx.get(k, ()):
                if r.alt is None or r.tur == "tekil":
                    continue
                if not r.payda:
                    gerek = r.alt
                else:
                    payda = self._payda(r) - sum(1 for x in r.payda if x in a.anahtarlar)
                    gerek = r.alt_say(payda)
                if self.sayac[k] - 1 < gerek:
                    return False
        return True

    def _ust_ihlali_olur(self, a) -> bool:
        """a çıkınca bir üst pay (tekil %10, Spotify %15, yazım %20...) aşılır mı? Grup küçülünce payda küçülür ve
        sınır sıkışır; budanırken bunu yaratmayan vaka seçilir (onarım sonra daha çok çıkarmasın, taban bozulmasın)."""
        for r in self._ust_kurallari:
            pay_var = r.anahtar in a.anahtarlar
            payda_dus = sum(1 for k in r.payda if k in a.anahtarlar)
            if pay_var or not payda_dus:
                continue
            if self.sayac[r.anahtar] > r.ust_say(self._payda(r) - payda_dus):
                return True
        return False

    def _kurban(self, anahtar):
        uyeler = sorted((a for a in self.secili.values() if anahtar in a.anahtarlar), key=self._kurban_anahtari)
        return next((a for a in uyeler if self._birakilabilir(a)), uyeler[0] if uyeler else None)

    def _kurallar(self):
        tekiller = [self.soz.tekil_kurali(*k[2:].split(":", 1)) for k in sorted(self.sayac)
                    if k.startswith("t:") and self.sayac[k] > 0]
        return self.soz.kurallar + [r for r in tekiller if r]

    def onar(self, ekleme=True, tur=6):
        """Kesin paydalarla üst sınırı aşanları çıkarır (yumuşak kurallar hariç), `ekleme` ise eksik payları/sayıları
        tamamlar. Çıkarılan aday bir daha eklenmez; döngü değişim kalmayınca ya da `tur` sonunda biter."""
        for _ in range(tur):
            # çıkarmalar bazı adayların önündeki engeli kaldırır: eklemeler için yığınlar her turda yeniden kurulur
            self._yiginlar = {k: v for k, v in self._yiginlar.items() if k[0] != "onar"}
            degisti = False
            for r in self._kurallar():
                if r.ust is not None and r.tur != "grup" and not r.yumusak:
                    while self.sayac[r.anahtar] > r.ust_say(self._payda(r) if r.payda else None):
                        kurban = self._kurban(r.anahtar)
                        if kurban is None:
                            break
                        self._cikar(kurban)
                        self.istat["onar_cikarilan"] += 1
                        degisti = True
                if ekleme and r.alt is not None and r.tur != "tekil":
                    yigin = self._yigin("onar", r.anahtar)
                    while self.sayac[r.anahtar] < r.alt_say(self._payda(r) if r.payda else None):
                        a = self._sonraki(yigin, "onar")
                        if a is None:
                            break
                        self._ekle(a)
                        self.istat["onar_eklenen"] += 1
                        degisti = True
            if not degisti:
                return

    # ---- 4. çift bütçesi
    def cift_say(self) -> int:
        return sum(len(a.ciftler) for a in self.secili.values())

    def _grup_kurbani(self, g):
        """Grubun sıradaki çıkarılabilir vakası (kolay ve en yinelenen önce); listeyi bir kez sıralar."""
        if g not in self._kurbanlar:
            self._ust_kurallari = [r for r in self._kurallar() if r.ust is not None and r.tur != "grup" and r.payda
                                   and not r.yumusak]
            self._kurbanlar[g] = sorted((a for a in self.secili.values() if a.grup == g),
                                        key=self._kurban_anahtari, reverse=True)   # pop() sondan alır
        liste = self._kurbanlar[g]
        while liste:
            a = liste.pop()
            if a.id in self.secili and self._birakilabilir(a) and not self._ust_ihlali_olur(a):
                return a
        return None

    def butce_kirp(self):
        butce, toplam = self.soz.butce, self.cift_say()
        if toplam <= butce:
            return
        # a) kolay vakaların araç sonrası cevap çifti: araç kararı çifti kalır
        adaylar = [a for a in self.secili.values() if a.zorluk == "kolay" and any(t in KARAR_CIFTLERI for t in a.cift_turleri)
                   and "cevap" in a.cift_turleri]
        adaylar.sort(key=lambda a: (0 if set(a.davranislar) <= {"tek", "yazim"} else 1, -self.aile_say[a.aile], a.tie))
        for a in adaylar:
            if toplam <= butce:
                return
            dusen = sum(1 for t in a.cift_turleri if t == "cevap")
            a.ciftler = [c for c in a.ciftler if c.get("tur") != "cevap"]
            toplam -= dusen
            self.istat["butce_cevap_cifti"] += dusen
        # b) gruplar tabanlarına doğru oranlı küçülür
        while toplam > butce:
            oranlar = sorted(((self.sayac[f"g:{g}"] - self.soz.grup_taban[g]) /
                              max(1, self.soz.grup_hedef[g] - self.soz.grup_taban[g]), g)
                             for g in self.soz.grup_hedef if self.sayac[f"g:{g}"] > self.soz.grup_taban[g])
            kurban = next((k for k in (self._grup_kurbani(g) for _, g in reversed(oranlar)) if k), None)
            if kurban is None:
                self.istat["butce_asildi"] = toplam - butce   # tabanlar bütçeye sığmıyor
                return
            self._cikar(kurban)
            toplam -= len(kurban.ciftler)
            self.istat["butce_vaka"] += 1

    # ---- hepsi
    def _faz(self, ad):
        self.fazlar[ad] = (len(self.secili), self.cift_say())

    def calistir(self) -> list[Aday]:
        self.taban_doldur()
        self._faz("taban")
        self.doldur()
        self._faz("hedef")
        self.onar(ekleme=True)
        self._faz("onarim")
        self.butce_kirp()
        self.onar(ekleme=False)
        self._faz("butce")
        return sorted(self.secili.values(), key=lambda a: a.id)


def secimi_yap(adaylar: list[Aday], soz: Sozlesme, testler: list[str] | None = None) -> tuple[list[Aday], Secici]:
    s = Secici(soz, adaylar, testler)
    return s.calistir(), s


# ---------------------------------------------------------------- manifest ve çıktılar
def manifest_kur(tokenizer_adi: str, sayilar: dict, kok: Path = ortak.KOK) -> dict:
    """Eğitim tarafının okuduğu istem öğeleri (sistem_istemi, araclar) ve kodun hangi sürümle üretildiğinin izi."""
    import prompts
    import tool_schemas
    from config import config
    sha = {}
    for ad in MANIFEST_DOSYALARI:
        yol = Path(kok) / ad
        sha[ad] = ortak.sha1(yol.read_text(encoding="utf-8")) if yol.exists() else None
    return {"sistem_istemi": prompts.SISTEM_ISTEMI, "araclar": tool_schemas.tools_list(config.DANGEROUS_TOOLS_ENABLED),
            "tokenizer": tokenizer_adi, "sha1": sha, "sayilar": sayilar,
            "olusturma": datetime.now().isoformat(timespec="seconds")}


def vaka_kaydi(a: Aday) -> dict:
    return {"id": a.id, "grup": a.grup, "davranislar": a.davranislar, "kategori": a.kategori, "uretici": a.uretici,
            "zorluk": a.zorluk, "ciftler": a.ciftler}


def _kisalt(metin, n=240) -> str:
    metin = " ".join(str(metin if metin is not None else "").split())
    return metin if len(metin) <= n else metin[:n - 1] + "…"


def denetim_yaz(yol: Path, secilen: list[Aday], tohum: int, adet: int = DENETIM_ADEDI) -> int:
    """Her kategoriden `adet` rastgele vaka: elle okunup yargılanacak biçimde (istek, çağrılar, son cevap, çift türleri)."""
    rng = random.Random(f"denetim#{tohum}")
    kategoriler = defaultdict(list)
    for a in secilen:
        kategoriler[a.kategori or "?"].append(a)
    satirlar = ["# Elle denetim örnekleri", "",
                f"Her kategoriden en çok {adet} rastgele vaka (tohum {tohum}). Okurken bakılacaklar: araç ve argümanlar "
                "isteğe uyuyor mu, son cevap araç sonuçlarıyla tutarlı mı, uydurma ya da bozuk Türkçe var mı.", ""]
    n = 0
    for kat in sorted(kategoriler):
        uyeler = sorted(kategoriler[kat], key=lambda a: a.id)
        rng.shuffle(uyeler)
        satirlar += [f"## {kat} ({len(kategoriler[kat])} vaka)", ""]
        for a in uyeler[:adet]:
            v, iz = a.vaka, a.deneme.get("iz") or {}
            satirlar.append(f"### {a.id}")
            satirlar.append(f"- aile: {a.aile} | kaynak: {v.get('kaynak')} | üretici: {a.uretici} | sınıf: {a.sinif} | "
                            f"zorluk: {a.zorluk} | grup: {a.grup} | davranışlar: {', '.join(a.davranislar)}")
            if v.get("gecmis"):
                satirlar.append("- geçmiş: " + " / ".join(f"{m.get('role')}: {_kisalt(m.get('content'), 80)}"
                                                           for m in v["gecmis"][-4:]))
            if v.get("on_turlar"):
                satirlar.append("- ön turlar: " + " / ".join(_kisalt(m, 90) for m in v["on_turlar"]))
            satirlar.append(f"- kullanıcı: {_kisalt(v.get('kullanici'))}")
            cagrilar = [f"`{c[0] if isinstance(c, (list, tuple)) else c}`"
                        f" {_kisalt(json.dumps(c[1], ensure_ascii=False), 200) if isinstance(c, (list, tuple)) and len(c) > 1 else ''}"
                        for c in iz.get("cagrilar") or []]
            satirlar.append("- çağrılar: " + (" ; ".join(cagrilar) if cagrilar else "(yok)"))
            for o in iz.get("olaylar") or []:  # cevabın araç sonuçlarıyla tutarlılığı ancak sonuçla birlikte okunur
                if isinstance(o, dict) and o.get("arac"):
                    satirlar.append(f"  - sonuç `{o['arac']}`{' (onay istendi)' if o.get('onay_istendi') else ''}: "
                                    f"{_kisalt(o.get('sonuc'), 300)}")
            satirlar.append(f"- son cevap: {_kisalt(iz.get('cevap'), 600)}")
            satirlar.append(f"- çift türleri: {', '.join(map(str, a.cift_turleri))}")
            satirlar.append("")
            n += 1
    yol.write_text("\n".join(satirlar) + "\n", encoding="utf-8")
    return n


def _tablo(basliklar, satirlar) -> list[str]:
    out = ["| " + " | ".join(basliklar) + " |", "|" + "---|" * len(basliklar)]
    return out + ["| " + " | ".join(str(x) for x in s) + " |" for s in satirlar]


def _pay(n, toplam) -> str:
    return f"%{100 * n / toplam:.1f}" if toplam else "-"


def rapor_yaz(yol: Path, secilen: list[Aday], soz: Sozlesme, dagilim: dict, ozet: dict) -> None:
    """dagilim_raporu.md: her hücre için seçilen / taban / hedef / tavan, çift toplamları, zorluk ve üretici payları,
    nelerin neden atıldığı. `ozet`: calistir()'ın topladığı sayımlar ve kapı sonuçları."""
    durum = {"tamam": "tamam", "eksik": "EKSİK", "fazla": "FAZLA"}

    def hucre_satiri(h):
        pay = _pay(h["say"], h["payda"]) if h["payda"] else ""
        ad = h["durum"] if not h["yumusak"] or h["durum"] == "tamam" else "uyarı"
        return [h["ad"], h["say"], havuz.get(h["anahtar"], ""), pay, "" if h["alt"] is None else h["alt"],
                "" if h["hedef"] is None else h["hedef"], "" if h["ust"] is None else h["ust"], durum.get(ad, ad)]

    ust = ["Hücre", "Seçilen", "Havuz", "Pay", "Taban", "Hedef", "Tavan", "Durum"]
    havuz = ozet["havuz_say"]
    s = ["# Dağılım raporu", ""]
    s += [f"- oluşturma: {ozet['tarih']} | ölçek {soz.olcek} | tohum {ozet['tohum']} | bütçe {soz.butce} çift",
          f"- girdi: {ozet['girdi_vaka']} vaka, {ozet['girdi_deneme']} deneme kaydı -> havuz {ozet['havuz']} vaka "
          "(çifti olan, kalite süzgecinden geçen, tekrarsız; 'Havuz' sütunu hücreye giren havuz vakası)",
          f"- seçilen: **{len(secilen)} vaka, {dagilim['cift_say']} çift**",
          f"- dağılım kapısı: **{'geçti' if dagilim['gecti'] else 'KALDI'}**"
          + (" (--dagilim-uyari: yalnız raporlandı)" if ozet["dagilim_uyari"] and not dagilim["gecti"] else ""),
          f"- önek kapısı: **{'geçti' if ozet['onek']['gecti'] else 'KALDI'}** "
          f"({len(ozet['onek']['uyusmayan'])}/{ozet['onek']['toplam']} çift, %{100 * ozet['onek']['pay']:.2f}; "
          f"eşik %{100 * ozet['onek']['esik']:.1f})",
          f"- çıkış kodu: {ozet['kod']}", ""]
    if dagilim["basarisiz"] or dagilim["uyarilar"]:
        s += ["## Tutmayan hücreler", ""]
        s += [f"- {kapilar.hucre_metni(h)}" for h in dagilim["basarisiz"]]
        s += [f"- (uyarı) {kapilar.hucre_metni(h)}" for h in dagilim["uyarilar"]]
        s.append("")
    hucreler = dagilim["hucreler"]
    for baslik, turler in (("Gruplar", ("grup",)), ("Araçlar (en az vaka)", ("arac",)), ("Davranışlar", ("davranis",)),
                           ("Etiketler", ("etiket", "pay", "denge")), ("Yazım", ("yazim",)), ("Bütçe", ("butce",))):
        satirlar = [hucre_satiri(h) for h in hucreler if h["tur"] in turler]
        if satirlar:
            s += [f"## {baslik}", ""] + _tablo(ust, satirlar) + [""]
    # tekil değerler: grup başına en kalabalık üçü ve tavanı aşanlar
    tekiller = defaultdict(list)
    for h in hucreler:
        if h["tur"] == "tekil":
            tekiller[h["anahtar"].split(":")[1]].append(h)
    satirlar = []
    for g in sorted(tekiller):
        sirali = sorted(tekiller[g], key=lambda h: -h["say"])
        satirlar += [hucre_satiri(h) for h in sirali if h is sirali[0] or h in sirali[:3] or h["durum"] != "tamam"]
    if satirlar:
        s += ["## Tekil değerler (grup başına en kalabalık üçü; tavan grubun %10'u)", ""] + _tablo(ust, satirlar) + [""]

    ciftler = Counter((c.get("tur"), a.uretici) for a in secilen for c in a.ciftler)
    turler = sorted({t for t, _ in ciftler}, key=str)
    ureticiler = sorted({u for _, u in ciftler})
    s += ["## Çiftler (tür x üretici)", ""]
    s += _tablo(["Tür"] + ureticiler + ["Toplam"],
                [[t] + [ciftler[(t, u)] for u in ureticiler] + [sum(ciftler[(t, u)] for u in ureticiler)] for t in turler]
                + [["**toplam**"] + [sum(ciftler[(t, u)] for t in turler) for u in ureticiler] + [dagilim["cift_say"]]])
    s.append("")
    n = len(secilen)
    for baslik, sayac in (("Zorluk (vaka)", Counter(a.zorluk for a in secilen)),
                          ("Üretici (vaka)", Counter(a.uretici for a in secilen)),
                          ("Deneme sınıfı (vaka)", Counter(a.sinif for a in secilen)),
                          ("Kategori (vaka)", Counter(a.kategori for a in secilen)),
                          ("Kaynak (vaka)", Counter(str(a.vaka.get("kaynak"))[:40] for a in secilen))):
        s += [f"## {baslik}", ""] + _tablo(["Değer", "Vaka", "Pay"], [[k, v, _pay(v, n)] for k, v in
                                                                      sorted(sayac.items(), key=lambda x: -x[1])]) + [""]
    s += ["## Neler atıldı", ""]
    atilan = [[ad, v] for ad, v in ozet["atilan"].items() if v]
    s += _tablo(["Neden", "Sayı"], atilan or [["(yok)", 0]]) + [""]
    s += ["### Seçim aşamaları (kümülatif)", ""]
    s += _tablo(["Aşama", "Vaka", "Çift"], [[f, v, c] for f, (v, c) in ozet["fazlar"].items()]) + [""]
    for ad, liste in ozet["ayrinti"].items():
        if liste:
            s += [f"### {ad} (ilk 15)", ""] + [f"- {_kisalt(json.dumps(x, ensure_ascii=False), 220)}" for x in liste[:15]] + [""]
    yol.write_text("\n".join(s) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- ana akış
def calistir(uretilen: Path = ortak.URETILEN, olcek: float = 1.0, butce: int | None = None, kuru: bool = False,
             tohum: int = 2026, dagilim_uyari: bool = False, tokenizer=None, tokenizer_adi: str | None = None,
             testler: list[str] | None = None, yaz=print) -> int:
    """Hattın tamamı; çıkış kodunu döndürür (0, 2 dağılım, 3 önek). `tokenizer`/`testler` verilmezse kurulur."""
    uretilen = Path(uretilen)
    uretilen.mkdir(parents=True, exist_ok=True)
    soz = sozlesme.sozlesme_kur(olcek, butce)
    if tokenizer is None:
        if kuru:
            import kuru as _kuru
            tokenizer, tokenizer_adi = _kuru.KuruTokenizer(), tokenizer_adi or _kuru.KuruTokenizer.name_or_path
        else:
            from llm_vllm import tokenizer_yukle
            tokenizer_adi = tokenizer_adi or ortak.TOKENIZER
            tokenizer = tokenizer_yukle(tokenizer_adi)
    tokenizer_adi = tokenizer_adi or getattr(tokenizer, "name_or_path", None) or ortak.TOKENIZER
    testler = ortak.test_cumleleri() if testler is None else testler

    vakalar, denemeler = yukle(uretilen)
    istat, ayrinti = Counter(), {}
    adaylar = adaylari_kur(vakalar, denemeler, tohum, istat, ayrinti)
    yaz(f"{len(vakalar)} vaka, {len(denemeler)} deneme kaydı -> {len(adaylar)} aday "
        f"(elenen: {dict(istat)}) | ölçek {olcek}, bütçe {soz.butce} çift")

    secilen, secici = secimi_yap(adaylar, soz, testler)
    istat.update(secici.istat)
    istat["sizinti_secimde"] = len(secici.elenen)
    ayrinti["sızıntı (seçim sırasında elenen)"] = [{"id": i, "cumle": c} for i, c in sorted(secici.elenen.items())]

    # kapılar: önce vakaları eleyenler (sızıntı, kalite), sonra çift düzeyindeki önek, en son dağılım
    secilen, sizinti = kapilar.sizinti_kapisi(secilen, secici.denetci or testler)
    secilen, kalite = kapilar.kalite_kapisi(secilen)
    istat["sizinti_kapida"], istat["kalite_kapida"] = len(sizinti), len(kalite)
    ayrinti["sızıntı (kapıda atılan)"], ayrinti["kalite (kapıda atılan)"] = sizinti, kalite
    ayrinti["kalite (aday elenen)"] = ayrinti.pop("kalite", [])

    manifest = manifest_kur(tokenizer_adi, {})
    onek = kapilar.onek_kapisi(secilen, manifest, tokenizer)
    if onek["gecti"] and onek["uyusmayan"]:   # eşik altındaki uyuşmazlık: eğitim tarafı da atlayacağı çiftleri atarız
        kotu = defaultdict(set)
        for u in onek["uyusmayan"]:
            kotu[u["id"]].add(u["sira"])
        for a in secilen:
            a.ciftler = [c for i, c in enumerate(a.ciftler) if i not in kotu.get(a.id, ())]
        secilen = [a for a in secilen if a.ciftler]
        istat["onek_cift"] = len(onek["uyusmayan"])
    ayrinti["önek uyuşmayan çiftler (ilk 15)"] = onek["uyusmayan"]

    dagilim = kapilar.dagilim_kapisi(secilen, soz)
    kod = 0
    if not onek["gecti"]:
        kod = 3
    if not dagilim["gecti"] and not dagilim_uyari:
        kod = 2

    # çıktılar: kapı kaybetse de hepsi yazılır
    n_cift = dagilim["cift_say"]
    manifest["sayilar"] = {
        "vaka": len(secilen), "cift": n_cift, "cift_turleri": dict(Counter(t for a in secilen for t in a.cift_turleri)),
        "uretici_vaka": dict(Counter(a.uretici for a in secilen)), "zorluk_vaka": dict(Counter(a.zorluk for a in secilen)),
        "grup_vaka": dict(Counter(a.grup for a in secilen)), "olcek": olcek, "butce": soz.butce, "tohum": tohum,
        "kuru": kuru, "dagilim_gecti": dagilim["gecti"], "onek_gecti": onek["gecti"]}
    ortak.yaz_jsonl(uretilen / "egitim_verisi_v2.jsonl", (vaka_kaydi(a) for a in secilen))
    (uretilen / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    atilan = {"üretim kaydı olmayan vaka": istat["uretimsiz_vaka"], "vaka kaydı bulunamayan deneme": istat["vaka_kaydi_yok"],
              "bilinmeyen grup": istat["bilinmeyen_grup"], "geçen denemede çift yok": istat["cift_yok"],
              "kalite süzgecine takılan (aday)": istat["kalite"], "aynı kullanıcı mesajı (tekrar)": istat["tekrar"],
              "araç sonucunda geçmeyen sayı (cevap çifti)": istat["dayanaksiz_sayi"],
              "boş/hatalı sonuçtan sonra tahmin (cevap çifti)": istat["bos_sonucta_tahmin"],
              "arama/sayfa sonucunda geçmeyen ad (cevap çifti)": istat["dayanaksiz_ad"],
              "sızıntı (seçim sırasında)": istat["sizinti_secimde"], "sızıntı (kapıda)": istat["sizinti_kapida"],
              "kalite (kapıda)": istat["kalite_kapida"], "onarımda çıkarılan (tavan/pay)": istat["onar_cikarilan"],
              "onarımda eklenen": istat["onar_eklenen"], "bütçe: düşen cevap çifti (kolay vaka)": istat["butce_cevap_cifti"],
              "bütçe: çıkarılan vaka": istat["butce_vaka"], "bütçe: tabanlara rağmen aşan çift": istat["butce_asildi"],
              "önek uyuşmazlığı: atılan çift": istat["onek_cift"]}
    havuz_say = Counter()
    for a in adaylar:
        havuz_say.update(a.anahtarlar)
    ozet = {"tarih": manifest["olusturma"], "tohum": tohum, "havuz": len(adaylar), "dagilim_uyari": dagilim_uyari,
            "girdi_vaka": len(vakalar), "girdi_deneme": len(denemeler), "havuz_say": havuz_say,
            "onek": onek, "kod": kod, "atilan": atilan, "fazlar": secici.fazlar, "ayrinti": ayrinti}
    rapor_yaz(uretilen / "dagilim_raporu.md", secilen, soz, dagilim, ozet)
    denetim_yaz(uretilen / "denetim_ornekleri.md", secilen, tohum)

    yaz(f"seçilen: {len(secilen)} vaka, {n_cift} çift | dağılım {'tamam' if dagilim['gecti'] else 'KALDI'} | "
        f"önek {'tamam' if onek['gecti'] else 'KALDI'} (%{100 * onek['pay']:.2f}) | çıkış kodu {kod}")
    for h in dagilim["basarisiz"]:
        yaz("  tutmayan hücre: " + kapilar.hucre_metni(h))
    for h in dagilim["uyarilar"]:
        yaz("  uyarı: " + kapilar.hucre_metni(h))
    return kod


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--olcek", type=float, default=1.0, help="sözleşme sayılarının çarpanı (küçük deneme koşusu)")
    p.add_argument("--butce", type=int, help=f"çift bütçesi (varsayılan {sozlesme.CIFT_BUTCESI})")
    p.add_argument("--kuru", action="store_true", help="KuruTokenizer ile (GPU'suz yerel deneme)")
    p.add_argument("--tohum", type=int, default=2026)
    p.add_argument("--dagilim-uyari", action="store_true", help="dağılım kapısı yalnız raporlanır, çıkış kodunu etkilemez")
    p.add_argument("--uretilen", default=str(ortak.URETILEN))
    p.add_argument("--tokenizer", default=ortak.TOKENIZER)
    a = p.parse_args(argv)
    return calistir(Path(a.uretilen), a.olcek, a.butce, a.kuru, a.tohum, a.dagilim_uyari,
                    tokenizer_adi=None if a.kuru else a.tokenizer, yaz=lambda m: print(m, flush=True))


if __name__ == "__main__":
    sys.exit(main())
