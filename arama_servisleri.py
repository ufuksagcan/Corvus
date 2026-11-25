"""Web araması ve bilimsel literatür taraması. Varsayılan servislerin hepsi ücretsiz ve anahtarsızdır.

Web araması sırayla denenir; biri hata verir ya da boş dönerse sıradaki kullanılır:
  1. DuckDuckGo ve diğer arama motorları (ddgs kütüphanesi, anahtarsız)
  2. SearXNG: yalnızca .env'de SEARXNG_URL verilirse (kendi kurduğunuz ya da JSON'a izin veren bir sunucu)
  3. Brave Search API: yalnızca .env'de BRAVE_API_KEY verilirse (ücretsiz katman anahtar ister)
Ansiklopedik sorgularda ("kara delik nedir", "Atatürk kimdir") Wikipedia'nın giriş paragrafı aynı anda alınır ve
ilk sonuç olarak eklenir; yeni araç yoktur, model aynı search_web çıktısını görür.

Literatür taraması (search_papers) yapılandırılmış veri döndürür: başlık, yıl, yazarlar, dergi, atıf, özet,
bağlantı. Model arama sonucu özetlerinden makale uydurmak yerine gerçek kayıtları görür.
  OpenAlex (genel, 250 milyon+ yayın) -> Semantic Scholar -> Crossref -> arXiv; tıp ve sağlıkta önce PubMed.
"""
import html
import os
from concurrent.futures import ThreadPoolExecutor
import re
import xml.etree.ElementTree as ET

import requests

import canli_veri
from canli_veri import norm as _norm

_HEADERS = {"User-Agent": "KisiselAsistan/1.0 (yerel masaustu asistani; https://github.com/ufuksagcan927-star/personal-assistan)"}
_TIMEOUT = 15
_OZET = 280  # her yayının özetinden modele verilen en fazla karakter (5 yayın ~3.000 karakter)


def _env(name: str) -> str:
    return (os.getenv(name) or "").strip()


def _kisalt(metin: str, n: int) -> str:
    metin = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", metin or ""))).strip()
    return metin if len(metin) <= n else metin[:n].rsplit(" ", 1)[0] + "…"


# ====================================================================== web araması
def _ddgs(sorgu: str, adet: int) -> list[dict]:
    from ddgs import DDGS
    return [{"title": r.get("title", ""), "body": r.get("body", ""), "url": r.get("href", "")}
            for r in DDGS().text(sorgu, region="tr-tr", max_results=adet) or []]


def _searxng(sorgu: str, adet: int) -> list[dict]:
    url = _env("SEARXNG_URL")
    if not url:
        return []
    r = requests.get(url.rstrip("/") + "/search", headers=_HEADERS, timeout=_TIMEOUT,
                     params={"q": sorgu, "format": "json", "language": "tr"})
    r.raise_for_status()
    return [{"title": x.get("title", ""), "body": x.get("content", ""), "url": x.get("url", "")}
            for x in r.json().get("results", [])[:adet]]


def _brave(sorgu: str, adet: int) -> list[dict]:
    key = _env("BRAVE_API_KEY")
    if not key:
        return []
    r = requests.get("https://api.search.brave.com/res/v1/web/search", timeout=_TIMEOUT,
                     headers={"Accept": "application/json", "X-Subscription-Token": key},
                     params={"q": sorgu, "count": adet, "country": "tr", "search_lang": "tr"})
    r.raise_for_status()
    return [{"title": x.get("title", ""), "body": x.get("description", ""), "url": x.get("url", "")}
            for x in r.json().get("web", {}).get("results", [])[:adet]]


WEB_ARAYICILAR = [("DuckDuckGo", _ddgs), ("SearXNG", _searxng), ("Brave", _brave)]


# Güncel bilgi isteyen sorgularda ansiklopedi yanıltır (fiyat, skor, hava, haber...): Wikipedia denenmez.
_GUNCEL_RE = re.compile(
    r"\b(bugun|yarin|dun|simdi|anlik|guncel|son dakika|haber|fiyat|kac tl|kur|borsa|hava|mac|skor|puan durumu|"
    r"sonuc|deprem|trafik|yol durumu|vizyon|bilet|indirim|kampanya|nobetci|acik mi|saat kac|20[2-9][0-9])")
_DOLGU = {"nedir", "kimdir", "ne", "kim", "hakkinda", "bilgi", "ver", "anlat", "nerede", "nedenir", "demek",
          "anlami", "tanimi", "ozellikleri", "tarihi", "kisaca", "hayati", "biyografi", "kimdi", "neydi", "wikipedia", "vikipedi", "bir", "ve", "ile",
          "the", "what", "who", "is", "of"}


def ansiklopedik(sorgu: str) -> bool:
    n = _norm(sorgu)
    return 0 < len(n.split()) <= 7 and not _GUNCEL_RE.search(n)


def _wikipedia(sorgu: str) -> dict | None:
    """Önce Türkçe, yoksa İngilizce Vikipedi'den sorguyla örtüşen maddenin giriş paragrafı."""
    # aramaya özgün yazım gider (Vikipedi aramasında "ataturk" ile "Atatürk" farklı sonuç verir); kesme işaretli
    # ek atılır: "Atatürk'ün" -> "Atatürk"
    sozcukler = [w for w in re.findall(r"\w+(?:['’]\w+)?", sorgu or "")]
    sozcukler = [re.split(r"['’]", w)[0] for w in sozcukler if _norm(re.split(r"['’]", w)[0]) not in _DOLGU]
    sozcukler = [w for w in sozcukler if len(w) > 2]
    anlamli = [_norm(w) for w in sozcukler]
    if not anlamli:
        return None
    for dil in ("tr", "en"):
        r = requests.get(f"https://{dil}.wikipedia.org/w/api.php", headers=_HEADERS, timeout=6, params={
            "action": "query", "format": "json", "generator": "search", "gsrsearch": " ".join(sozcukler),
            "gsrlimit": 3, "prop": "extracts", "exintro": 1, "explaintext": 1, "exsentences": 4, "exlimit": 3,
            "redirects": 1})
        r.raise_for_status()
        sayfalar = sorted(((r.json().get("query") or {}).get("pages") or {}).values(), key=lambda p: p.get("index", 0))
        for sayfa in sayfalar:
            baslik, metin = sayfa.get("title") or "", sayfa.get("extract") or ""
            # arama motoru her sorguya bir madde döndürür: sorgunun her anlamlı kelimesi (kökü) başlıkta ya da
            # ilk cümlelerde geçmiyorsa madde başka bir şeydir ve eklenmez
            yer = _norm(baslik + " " + metin[:400])
            if metin and all(t[:max(4, len(t) - 3)] in yer for t in anlamli):
                return {"title": f"{baslik} - Vikipedi" if dil == "tr" else f"{baslik} - Wikipedia", "body": metin,
                        "url": f"https://{dil}.wikipedia.org/wiki/" + baslik.replace(" ", "_")}
    return None


def _ek_sonuclar(sorgu: str) -> list[dict]:
    """Sorgu canlı veri konusuysa (altın, kripto, deprem, namaz, haber) o servis; ansiklopedikse Vikipedi."""
    if canli_veri.konu_bul(sorgu):
        return canli_veri.canli_veri(sorgu)
    if ansiklopedik(sorgu):
        madde = _wikipedia(sorgu)
        return [madde] if madde else []
    return []


def web_ara(sorgu: str, adet: int = 5) -> str:
    """Çıktı biçimi eğitim verisindekiyle (egitim/tohum_veri.py: arama) birebir aynıdır. Canlı veri ya da
    Vikipedi sonucu web aramasıyla aynı anda alınır ve listenin başına eklenir."""
    havuz = None
    if canli_veri.konu_bul(sorgu) or ansiklopedik(sorgu):
        havuz = ThreadPoolExecutor(max_workers=1)
        ek_is = havuz.submit(_ek_sonuclar, sorgu)
    hatalar, sonuclar = [], []
    for ad, fn in WEB_ARAYICILAR:
        try:
            sonuclar = [s for s in fn(sorgu, adet) if s.get("title") or s.get("body")]
        except Exception as e:  # ağ hatası, hız sınırı, kütüphane yok: sıradaki servis denenir
            hatalar.append(f"{ad}: {type(e).__name__}")
            continue
        if sonuclar:
            break
    ek = []
    if havuz:
        try:
            ek = ek_is.result(timeout=10)
        except Exception:  # ek servis erişilemezse arama sonuçları tek başına döner
            ek = []
        havuz.shutdown(wait=False)
    if ek:
        adresler = {e["url"] for e in ek}
        tekrar = ("wikipedia.org",) if any("wikipedia.org" in u for u in adresler) else ()
        web = [s for s in sonuclar if s.get("url") not in adresler and not any(t in (s.get("url") or "") for t in tekrar)]
        sonuclar = ek + web[:max(2, adet - len(ek))]
    if sonuclar:
        satirlar = [f"{i}. {_kisalt(s['title'], 150)}\n   {_kisalt(s['body'], 700 if i <= len(ek) else 300)}"
                    f"\n   Kaynak: {s['url']}" for i, s in enumerate(sonuclar, 1)]
        return "Arama sonuçları:\n" + "\n".join(satirlar)
    if hatalar:
        return "Arama yapılamadı (" + ", ".join(hatalar) + "). İnternet bağlantısını kontrol et."
    return "Arama sonuç döndürmedi."


# ====================================================================== literatür
def _yazarlar(adlar: list[str]) -> str:
    adlar = [a for a in adlar if a]
    if not adlar:
        return ""
    return ", ".join(adlar[:3]) + (" ve diğerleri" if len(adlar) > 3 else "")


def _openalex_ozet(ters_dizin: dict | None) -> str:
    """OpenAlex özeti {sözcük: [konumlar]} biçiminde verir; düz metne çevrilir."""
    if not ters_dizin:
        return ""
    konumlar = {i: w for w, idx in ters_dizin.items() for i in idx}
    return " ".join(konumlar[i] for i in sorted(konumlar))


def _openalex(sorgu: str, adet: int, yil: int | None) -> list[dict]:
    params = {"search": sorgu, "per-page": adet,
              "select": "display_name,publication_year,authorships,primary_location,cited_by_count,doi,id,"
                        "abstract_inverted_index,open_access"}
    if yil:
        params["filter"] = f"from_publication_date:{yil}-01-01"
    if _env("OPENALEX_EMAIL"):
        params["mailto"] = _env("OPENALEX_EMAIL")
    r = requests.get("https://api.openalex.org/works", headers=_HEADERS, timeout=_TIMEOUT, params=params)
    r.raise_for_status()
    out = []
    for w in r.json().get("results", []):
        kaynak = ((w.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
        out.append({
            "baslik": w.get("display_name") or "", "yil": w.get("publication_year"),
            "yazarlar": [(a.get("author") or {}).get("display_name", "") for a in w.get("authorships") or []],
            "dergi": kaynak, "atif": w.get("cited_by_count"),
            "ozet": _openalex_ozet(w.get("abstract_inverted_index")),
            "url": w.get("doi") or (w.get("open_access") or {}).get("oa_url") or w.get("id") or "",
        })
    return out


def _semantic_scholar(sorgu: str, adet: int, yil: int | None) -> list[dict]:
    params = {"query": sorgu, "limit": adet,
              "fields": "title,year,authors,venue,citationCount,abstract,externalIds,url"}
    if yil:
        params["year"] = f"{yil}-"
    headers = dict(_HEADERS)
    if _env("S2_API_KEY"):
        headers["x-api-key"] = _env("S2_API_KEY")
    r = requests.get("https://api.semanticscholar.org/graph/v1/paper/search", headers=headers,
                     timeout=_TIMEOUT, params=params)
    r.raise_for_status()
    out = []
    for p in r.json().get("data", []) or []:
        doi = (p.get("externalIds") or {}).get("DOI")
        out.append({"baslik": p.get("title") or "", "yil": p.get("year"),
                    "yazarlar": [a.get("name", "") for a in p.get("authors") or []],
                    "dergi": p.get("venue") or "", "atif": p.get("citationCount"), "ozet": p.get("abstract") or "",
                    "url": f"https://doi.org/{doi}" if doi else p.get("url") or ""})
    return out


def _crossref(sorgu: str, adet: int, yil: int | None) -> list[dict]:
    params = {"query": sorgu, "rows": adet,
              "select": "title,author,issued,container-title,DOI,is-referenced-by-count,abstract"}
    if yil:
        params["filter"] = f"from-pub-date:{yil}"
    if _env("OPENALEX_EMAIL"):  # Crossref de iletişim adresi verenlere daha hızlı sunucu ayırır
        params["mailto"] = _env("OPENALEX_EMAIL")
    r = requests.get("https://api.crossref.org/works", headers=_HEADERS, timeout=_TIMEOUT, params=params)
    r.raise_for_status()
    out = []
    for it in r.json().get("message", {}).get("items", []):
        tarih = ((it.get("issued") or {}).get("date-parts") or [[None]])[0]
        out.append({"baslik": (it.get("title") or [""])[0], "yil": tarih[0] if tarih else None,
                    "yazarlar": [" ".join(filter(None, [a.get("given"), a.get("family")])) or a.get("name", "")
                                 for a in it.get("author") or []],
                    "dergi": (it.get("container-title") or [""])[0], "atif": it.get("is-referenced-by-count"),
                    "ozet": it.get("abstract") or "",
                    "url": f"https://doi.org/{it['DOI']}" if it.get("DOI") else ""})
    return out


_ATOM = {"a": "http://www.w3.org/2005/Atom"}


def _arxiv(sorgu: str, adet: int, yil: int | None) -> list[dict]:
    # Yıl süzgeci API'de tarih aralığıyla yapılır; fazladan istenip burada da süzülür.
    q = "all:" + " AND all:".join(re.findall(r"[\w\-]+", sorgu)) if sorgu.strip() else "all:*"
    if yil:
        q = f"({q}) AND submittedDate:[{yil}01010000 TO 299912312359]"
    r = requests.get("https://export.arxiv.org/api/query", headers=_HEADERS, timeout=_TIMEOUT,
                     params={"search_query": q, "start": 0, "max_results": adet, "sortBy": "relevance"})
    r.raise_for_status()
    out = []
    for e in ET.fromstring(r.content).findall("a:entry", _ATOM):
        yayin = e.findtext("a:published", "", _ATOM)
        out.append({"baslik": e.findtext("a:title", "", _ATOM), "yil": int(yayin[:4]) if yayin[:4].isdigit() else None,
                    "yazarlar": [a.findtext("a:name", "", _ATOM) for a in e.findall("a:author", _ATOM)],
                    "dergi": "arXiv ön baskı", "atif": None, "ozet": e.findtext("a:summary", "", _ATOM),
                    "url": e.findtext("a:id", "", _ATOM)})
    return out


def _pubmed(sorgu: str, adet: int, yil: int | None) -> list[dict]:
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    term = f"({sorgu}) AND {yil}:3000[dp]" if yil else sorgu
    ortak = {"db": "pubmed", "retmode": "json", "tool": "KisiselAsistan"}
    if _env("NCBI_API_KEY"):
        ortak["api_key"] = _env("NCBI_API_KEY")
    r = requests.get(base + "esearch.fcgi", headers=_HEADERS, timeout=_TIMEOUT,
                     params={**ortak, "term": term, "retmax": adet, "sort": "relevance"})
    r.raise_for_status()
    ids = r.json().get("esearchresult", {}).get("idlist", [])
    if not ids:
        return []
    r = requests.get(base + "esummary.fcgi", headers=_HEADERS, timeout=_TIMEOUT, params={**ortak, "id": ",".join(ids)})
    r.raise_for_status()
    sonuc = r.json().get("result", {})
    out = []
    for uid in ids:
        p = sonuc.get(uid) or {}
        doi = next((x.get("value") for x in p.get("articleids", []) if x.get("idtype") == "doi"), "")
        yil_s = re.match(r"\d{4}", p.get("pubdate") or "")
        out.append({"baslik": p.get("title") or "", "yil": int(yil_s.group()) if yil_s else None,
                    "yazarlar": [a.get("name", "") for a in p.get("authors") or []],
                    "dergi": p.get("fulljournalname") or p.get("source") or "", "atif": None, "ozet": "",
                    "url": f"https://pubmed.ncbi.nlm.nih.gov/{uid}/"})
        if doi:
            out[-1]["doi"] = doi
    return out


LITERATUR = {
    "openalex": ("OpenAlex", _openalex),
    "semantic_scholar": ("Semantic Scholar", _semantic_scholar),
    "crossref": ("Crossref", _crossref),
    "arxiv": ("arXiv", _arxiv),
    "pubmed": ("PubMed", _pubmed),
}
_GENEL_SIRA = ["openalex", "semantic_scholar", "crossref", "arxiv"]
_TIP_RE = re.compile(
    r"hastal|tedavi|ilaç|kanser|tümör|diyabet|şeker hastal|klinik|hasta\b|hastalar|sağlık|tıp\b|tıbb|\başı\b|aşılar|virüs|enfeksiyon|"
    r"covid|alzheimer|demans|kalp|tansiyon|obezite|depresyon|semptom|teşhis|cerrah|beslenme|gebelik|hamile|"
    r"disease|clinical|patient|drug|therapy|treatment|cancer|tumou?r|diabet|vaccine|infection|medical|medicine|"
    r"health|syndrome|diagnos|surgery|pregnan|randomi[sz]ed|placebo|obesity|weight loss|fasting|diet\b|nutrition", re.I)
_KAYNAK_ESANLAM = {"semantic scholar": "semantic_scholar", "semanticscholar": "semantic_scholar", "s2": "semantic_scholar",
                   "open alex": "openalex", "pub med": "pubmed", "medline": "pubmed", "cross ref": "crossref",
                   "doi": "crossref", "ön baskı": "arxiv", "preprint": "arxiv", "otomatik": "", "auto": "", "hepsi": ""}


def kaynak_adi(kaynak: str) -> str:
    """Modelin yazdığı kaynak adını anahtara çevirir ('Semantic Scholar' -> 'semantic_scholar'); bilinmiyorsa ''."""
    k = re.sub(r"\s+", " ", (kaynak or "").strip().lower().replace("-", " ").replace("_", " "))
    if k.replace(" ", "_") in LITERATUR:
        return k.replace(" ", "_")
    return _KAYNAK_ESANLAM.get(k, k.replace(" ", "") if k.replace(" ", "") in LITERATUR else "")


def literatur_sirasi(sorgu: str, kaynak: str = "") -> list[str]:
    k = kaynak_adi(kaynak)
    if k:
        return [k] + [x for x in _GENEL_SIRA if x != k]
    if _TIP_RE.search(sorgu):
        return ["pubmed"] + _GENEL_SIRA
    return list(_GENEL_SIRA)


def _yayin_satiri(i: int, y: dict) -> str:
    bas = _kisalt(y["baslik"], 200) or "(başlıksız)"
    if y.get("yil"):
        bas += f" ({y['yil']})"
    bilgi = [x for x in [
        f"Yazarlar: {_yazarlar(y.get('yazarlar') or [])}" if y.get("yazarlar") else "",
        f"Yayın yeri: {_kisalt(y['dergi'], 80)}" if y.get("dergi") else "",
        f"Atıf: {y['atif']}" if y.get("atif") is not None else ""] if x]
    satirlar = [f"{i}. {bas}"]
    if bilgi:
        satirlar.append("   " + " | ".join(bilgi))
    if y.get("ozet"):
        satirlar.append("   Özet: " + _kisalt(y["ozet"], _OZET))
    baglanti = y.get("url") or ""
    if y.get("doi") and "doi.org" not in baglanti:
        baglanti += f" (DOI: {y['doi']})"
    if baglanti:
        satirlar.append(f"   Bağlantı: {baglanti}")
    return "\n".join(satirlar)


def _tekillestir(yayinlar: list[dict]) -> list[dict]:
    gorulen, out = set(), []
    for y in yayinlar:
        anahtar = re.sub(r"\W+", "", _kisalt(y["baslik"], 500).lower())
        if anahtar not in gorulen:
            gorulen.add(anahtar)
            out.append(y)
    return out


def _sirala(yayinlar: list[dict], atifla: bool) -> list[dict]:
    """Servisin alaka sırası korunur ama çok atıf alan temel yayınlar öne çıkar (canlı denemede OpenAlex 'sleep
    memory consolidation' için 0 atıflı yeni yayınları başa koyuyordu). Yıl verildiyse yeni yayınlar arandığı için
    atıfa bakılmaz."""
    if not atifla:
        return yayinlar
    import math
    puan = {id(y): -i + 2.5 * math.log1p(y.get("atif") or 0) for i, y in enumerate(yayinlar)}
    return sorted(yayinlar, key=lambda y: puan[id(y)], reverse=True)


def literatur_ara(sorgu: str, kaynak: str = "", adet: int = 5, yil: int | None = None) -> str:
    sorgu = (sorgu or "").strip()
    if not sorgu:
        return "Aranacak konu boş."
    adet = max(1, min(int(adet or 5), 10))
    yil = int(yil) if yil and 1800 <= int(yil) <= 2100 else None
    hatalar = []
    for anahtar in literatur_sirasi(sorgu, kaynak):
        ad, fn = LITERATUR[anahtar]
        try:
            # Fazladan istenip tekrarlar (ön baskı + dergi sürümü) atılır ve sıralama atıfla güçlendirilir.
            yayinlar = _sirala(_tekillestir([y for y in fn(sorgu, min(adet * 3, 25), yil) if y.get("baslik")]),
                               atifla=yil is None)
        except Exception as e:  # hız sınırı (429), ağ hatası, bozuk yanıt: sıradaki servis
            hatalar.append(f"{ad}: {type(e).__name__}")
            continue
        if yayinlar:
            ust = f"Literatür sonuçları (kaynak: {ad}, '{sorgu}'" + (f", {yil} ve sonrası" if yil else "") + "):"
            if hatalar:
                ust += f" [{', '.join(hatalar)} yanıt vermedi]"
            return ust + "\n" + "\n".join(_yayin_satiri(i, y) for i, y in enumerate(yayinlar[:adet], 1))
    if hatalar and len(hatalar) == len(literatur_sirasi(sorgu, kaynak)):
        return "Literatür servislerine ulaşılamadı (" + ", ".join(hatalar) + "). İnternet bağlantısını kontrol et."
    return (f"'{sorgu}' için yayın bulunamadı. Daha genel ya da İngilizce anahtar sözcüklerle tekrar dene "
            "(ör. 'uyku ve hafıza' yerine 'sleep memory consolidation').")
