"""Spotify masaüstü uygulamasında müzik çalma (spotify_play aracı).

İki yol vardır:
1. Spotify Web API (önerilen): .env dosyasında SPOTIFY_CLIENT_ID varsa kullanılır. Kullanıcının kendi çalma
   listeleri adıyla bulunur ("Türkçe şarkılarım" -> "Türkçe" listesi), çalma bilgisayardaki Spotify
   uygulamasında başlatılır ve çalan şarkı Spotify'dan sorularak doğrulanır. Kurulum README'de.
2. Ekran yolu (anahtar yoksa): Spotify uygulaması açılır, sol taraftaki Kitaplık'ta ya da aramada istenen öğe
   bulunup çalınır. Spotify çalarken pencere başlığı "Sanatçı - Şarkı" olur; çalmanın başlayıp başlamadığı
   buradan anlaşılır.

Önceden müzik istekleri genel ekran araçlarıyla (ekrana bak, tıkla, denetle) yapılıyordu: Spotify'ın
öğeleri iyi okunamayınca görme modeli CPU'da yükleniyor, iş dakikalarca sürüp çoğu zaman bitmiyordu.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

from config import PROJE_DIZINI

API = "https://api.spotify.com/v1"
_AUTH_URL = "https://accounts.spotify.com/authorize"
_TOKEN_URL = "https://accounts.spotify.com/api/token"
_SCOPES = ("user-read-playback-state user-modify-playback-state user-read-currently-playing "
           "playlist-read-private playlist-read-collaborative user-library-read")
TOKEN_FILE = PROJE_DIZINI / "spotify_token.json"  # .gitignore'da; yalnızca bu bilgisayarda kalır

KURULUM = ("Daha güvenilir çalma için Spotify bağlantısı kurulabilir: developer.spotify.com/dashboard adresinde "
           "bir uygulama oluşturup Redirect URI olarak {redirect} ekleyin, Client ID'yi .env dosyasına "
           "SPOTIFY_CLIENT_ID=... diye yazın ve asistanı yeniden başlatın.")


# ---------------------------------------------------------------- metin eşleştirme
def sade(text: str) -> str:
    """Karşılaştırma için: küçük harf, Türkçe karakterler sadeleştirilmiş, noktalama yok."""
    text = (text or "").replace("İ", "i").replace("I", "ı").lower()
    text = text.translate(str.maketrans("çğıöşü", "cgiosu"))
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


# Sorgudaki ve liste adlarındaki dolgu sözcükler: "Türkçe şarkılarım" ile "Türkçe" listesi aynı şeydir.
_DOLGU = re.compile(r"^(sarki\w*|muzi\w*|calma|liste\w*|playlist\w*|parca\w*|benim|bana|ait|spotify\w*|spotfy\w*|"
                    r"uygulama\w*|oradan|ordan|cal\w*|dinle\w*|oynat\w*|ac|acar\w*|gec\w*|biraz|bi|bir|da|de|"
                    r"icin|lutfen|sunu|su|o|bu|ve|my|songs?|music)$")
# Kullanıcının kendi kitaplığını kastettiği ifadeler: "şarkılarım", "listem", "beğendiklerim"...
_KENDI = re.compile(r"\b\w*(larim|lerim|listem|listemi|listemden|larimi|lerimi|larima|lerime|larimdan|lerimden|"
                    r"klerim|klerimi|diklerim\w*|digim\w*)\b|\bbenim\b|\bkitapli\w*|\bmy\b")
_BEGENILEN = re.compile(r"\bbegen\w*|\bliked\b|\bfavori\w*|\bkaydettig\w*")


def anlamli_sozcukler(text: str) -> list[str]:
    words = sade(text).split()
    kept = [w for w in words if not _DOLGU.match(w)]
    return kept or words


def kendi_kitapligi_mi(sorgu: str) -> bool:
    return bool(_KENDI.search(sade(sorgu)))


def begenilenler_mi(sorgu: str) -> bool:
    return bool(_BEGENILEN.search(sade(sorgu)))


def _ayni_kok(a: str, b: str) -> bool:
    """Türkçe ekler için kaba kök karşılaştırması: 'turkce' ~ 'turkcem', 'rock' ~ 'rocklar'."""
    n = min(len(a), len(b), 5)
    return n >= 3 and a[:n] == b[:n] or a == b


def eslesme_puani(sorgu: str, ad: str) -> float:
    """0..1: sorgunun anlamlı sözcüklerinin ne kadarı adda geçiyor (adda fazla sözcük varsa biraz düşer)."""
    q, n = anlamli_sozcukler(sorgu), anlamli_sozcukler(ad)
    if not q or not n:
        return 0.0
    if sade(sorgu) == sade(ad):
        return 1.0
    hit = sum(1 for w in q if any(_ayni_kok(w, x) for x in n))
    extra = sum(1 for x in n if not any(_ayni_kok(w, x) for w in q))
    return hit / len(q) - 0.1 * extra / len(n)


def en_iyi_eslesme(sorgu: str, adlar: list[str], esik: float = 0.6) -> int | None:
    """En iyi eşleşen adın sırası; yeterince benzeyen yoksa None."""
    best, best_score = None, esik
    for i, ad in enumerate(adlar):
        score = eslesme_puani(sorgu, ad)
        if score > best_score or (best is None and score >= esik):
            best, best_score = i, score
    return best


# ---------------------------------------------------------------- Web API
class SpotifyAPI:
    def __init__(self, client_id: str, port: int = 8888, opener=None):
        self.client_id = client_id
        self.redirect = f"http://127.0.0.1:{port}/callback"
        self.port = port
        self._opener = opener  # tarayıcıda adres açan fonksiyon (izin ekranı için)
        self._token: dict | None = None
        self._lock = threading.Lock()

    # ----- yetki
    def _save(self, data: dict):
        data["expires_at"] = time.time() + int(data.get("expires_in", 3600)) - 60
        if self._token and "refresh_token" not in data:
            data["refresh_token"] = self._token.get("refresh_token")
        self._token = data
        try:
            TOKEN_FILE.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass

    def _load(self) -> dict | None:
        if self._token is None and TOKEN_FILE.exists():
            try:
                self._token = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self._token = None
        return self._token

    def _post_token(self, data: dict) -> dict:
        import requests
        r = requests.post(_TOKEN_URL, data={**data, "client_id": self.client_id}, timeout=10)
        r.raise_for_status()
        return r.json()

    def _authorize(self, timeout: float = 120) -> str | None:
        """Tarayıcıda izin ekranı açılır; kullanıcı onaylayınca dönen kodla anahtar alınır."""
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        result: dict = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if query.get("state", [""])[0] == state:
                    result["code"] = query.get("code", [""])[0]
                    result["error"] = query.get("error", [""])[0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write("<h2>Spotify bağlandı. Bu sekmeyi kapatabilirsiniz.</h2>".encode())

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", self.port), Handler)
        server.timeout = 1
        url = _AUTH_URL + "?" + urllib.parse.urlencode({
            "client_id": self.client_id, "response_type": "code", "redirect_uri": self.redirect,
            "code_challenge_method": "S256", "code_challenge": challenge, "scope": _SCOPES, "state": state})
        (self._opener or os.startfile)(url)
        deadline = time.time() + timeout
        try:
            while time.time() < deadline and "code" not in result:
                server.handle_request()
        finally:
            server.server_close()
        if not result.get("code"):
            return result.get("error") or "zaman aşımı"
        self._save(self._post_token({"grant_type": "authorization_code", "code": result["code"],
                                     "redirect_uri": self.redirect, "code_verifier": verifier}))
        return None

    def access_token(self) -> str:
        with self._lock:
            token = self._load()
            if token and token.get("expires_at", 0) > time.time():
                return token["access_token"]
            if token and token.get("refresh_token"):
                try:
                    self._save(self._post_token({"grant_type": "refresh_token",
                                                 "refresh_token": token["refresh_token"]}))
                    return self._token["access_token"]
                except Exception:
                    self._token = None
            error = self._authorize()
            if error:
                raise PermissionError(f"Spotify izni alınamadı ({error}). Tarayıcıda açılan Spotify sayfasında "
                                      "izin verip tekrar deneyin.")
            return self._token["access_token"]

    # ----- istekler
    def call(self, method: str, path: str, params=None, body=None):
        import requests
        r = requests.request(method, API + path, params=params, json=body, timeout=10,
                             headers={"Authorization": f"Bearer {self.access_token()}"})
        if r.status_code == 401:  # anahtar süresi dolmuş
            self._token = None
            if TOKEN_FILE.exists():
                self._token = json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
                self._token["expires_at"] = 0
            r = requests.request(method, API + path, params=params, json=body, timeout=10,
                                 headers={"Authorization": f"Bearer {self.access_token()}"})
        if r.status_code >= 400:
            try:
                message = r.json().get("error", {}).get("message", r.text)
            except ValueError:
                message = r.text
            raise RuntimeError(f"Spotify {r.status_code}: {message}")
        return r.json() if r.content else {}

    def my_playlists(self) -> list[dict]:
        items, offset = [], 0
        while offset < 500:
            page = self.call("GET", "/me/playlists", {"limit": 50, "offset": offset})
            items += [p for p in page.get("items", []) if p]
            if not page.get("next"):
                break
            offset += 50
        return items

    def computer_device(self, start_app) -> dict | None:
        """Bu bilgisayardaki Spotify uygulaması; kapalıysa açılır ve görünmesi beklenir."""
        for attempt in range(25):
            devices = self.call("GET", "/me/player/devices").get("devices", [])
            computers = [d for d in devices if d.get("type") == "Computer"]
            if computers:
                return next((d for d in computers if d.get("is_active")), computers[0])
            if attempt == 0:
                start_app()
            time.sleep(0.6)
        return None


# ---------------------------------------------------------------- araç
class SpotifyPlayer:
    def __init__(self, screen_getter=None, starter=None):
        self._get_screen = screen_getter
        self._start = starter or (lambda uri: os.startfile(uri))
        client_id = os.getenv("SPOTIFY_CLIENT_ID", "").strip()
        port = int(os.getenv("SPOTIFY_REDIRECT_PORT", "8888") or 8888)
        self.api = SpotifyAPI(client_id, port) if client_id else None

    def play(self, sorgu: str, tur: str = "") -> str:
        sorgu, tur = (sorgu or "").strip(), sade(tur)
        if self.api:
            try:
                return self._play_api(sorgu, tur)
            except PermissionError as e:
                return str(e)
            except Exception as e:  # ağ yok vb.: ekran yoluyla denenir
                fallback = self._play_screen(sorgu, tur)
                return f"{fallback} (Spotify bağlantısı kullanılamadı: {e})"
        return self._play_screen(sorgu, tur)

    # ----- Web API yolu
    def _play_api(self, sorgu: str, tur: str) -> str:
        api = self.api
        device = api.computer_device(lambda: self._start("spotify:"))
        if not device:
            return "Spotify uygulaması açılamadı ya da bu bilgisayarda görünmüyor; uygulamanın yüklü olduğundan emin ol."
        body, what = None, ""
        if tur.startswith("begen") or begenilenler_mi(sorgu) and not anlamli_sozcukler_harici(sorgu):
            tracks = api.call("GET", "/me/tracks", {"limit": 50}).get("items", [])
            uris = [t["track"]["uri"] for t in tracks if t.get("track")]
            if not uris:
                return "Beğenilen şarkılar listen boş görünüyor."
            body, what = {"uris": uris}, "Beğenilen Şarkılar"
        if body is None and sorgu and (tur.startswith("list") or kendi_kitapligi_mi(sorgu) or not tur):
            playlists = api.my_playlists()
            # Kendi listesi açıkça istenmediyse yalnızca adı birebir uyan liste seçilir ("Tarkan çal" isteği
            # kullanıcının "Tarkan" listesini çalabilir ama "rock" araması rastgele bir kendi listesine gitmez).
            esik = 0.6 if (tur.startswith("list") or kendi_kitapligi_mi(sorgu)) else 0.95
            i = en_iyi_eslesme(sorgu, [p.get("name", "") for p in playlists], esik)
            if i is not None:
                body, what = {"context_uri": playlists[i]["uri"]}, f"'{playlists[i]['name']}' çalma listen"
        own_missing = body is None and kendi_kitapligi_mi(sorgu)
        if body is None:
            if not sorgu:
                api.call("PUT", "/me/player/play", {"device_id": device["id"]}, {})
                return self._now_playing("Kaldığın yerden çalmaya devam ettim")
            types = {"sarki": "track", "sanatci": "artist", "album": "album", "liste": "playlist"}
            kind = next((v for k, v in types.items() if tur.startswith(k)), "")
            query = " ".join(anlamli_sozcukler(sorgu)) if own_missing else sorgu
            found = api.call("GET", "/search", {"q": query, "type": kind or "track,artist,playlist", "limit": 5,
                                                "market": "from_token"})
            body, what = self._pick(found, kind, query)
            if body is None:
                return f"Spotify'da '{sorgu}' için sonuç bulunamadı."
        api.call("PUT", "/me/player/play", {"device_id": device["id"]}, body)
        note = (" Kitaplığında bu adla bir çalma listesi bulamadığım için Spotify'da aradım." if own_missing else "")
        return self._now_playing(f"Spotify uygulamasında {what} çalınıyor") + note

    @staticmethod
    def _pick(found: dict, kind: str, query: str):
        tracks = [t for t in found.get("tracks", {}).get("items", []) if t]
        artists = [a for a in found.get("artists", {}).get("items", []) if a]
        playlists = [p for p in found.get("playlists", {}).get("items", []) if p]
        albums = [a for a in found.get("albums", {}).get("items", []) if a]
        if kind == "artist" or (not kind and artists and eslesme_puani(query, artists[0]["name"]) >= 0.99):
            if artists:
                return {"context_uri": artists[0]["uri"]}, f"{artists[0]['name']} şarkıları"
        if kind == "playlist" and playlists:
            return {"context_uri": playlists[0]["uri"]}, f"'{playlists[0]['name']}' çalma listesi"
        if kind == "album" and albums:
            return {"context_uri": albums[0]["uri"]}, f"'{albums[0]['name']}' albümü"
        if tracks:
            t = tracks[0]
            return {"uris": [t["uri"]]}, f"'{t['name']}' ({', '.join(a['name'] for a in t['artists'])})"
        if playlists:
            return {"context_uri": playlists[0]["uri"]}, f"'{playlists[0]['name']}' çalma listesi"
        if artists:
            return {"context_uri": artists[0]["uri"]}, f"{artists[0]['name']} şarkıları"
        return None, ""

    def _now_playing(self, prefix: str) -> str:
        for _ in range(6):
            time.sleep(0.5)
            try:
                now = self.api.call("GET", "/me/player/currently-playing")
            except Exception:
                break
            item = (now or {}).get("item")
            if now.get("is_playing") and item:
                artists = ", ".join(a["name"] for a in item.get("artists", []))
                return f"{prefix}. Şu an çalan: {artists} - {item['name']}."
        return f"{prefix}; çalan şarkı henüz doğrulanamadı."

    # ----- ekran yolu
    def _play_screen(self, sorgu: str, tur: str) -> str:
        from screen_control import spotify_window
        before = spotify_window()
        before_title = before[1] if before else ""
        if not before:
            self._start("spotify:")
            for _ in range(30):
                time.sleep(0.5)
                if spotify_window():
                    break
            else:
                return "Spotify uygulaması açılamadı; yüklü olduğundan emin ol."
            time.sleep(2.0)  # kitaplık listesi yüklensin
        hwnd = spotify_window()[0]
        screen = self._get_screen() if self._get_screen else None
        if screen is None:
            return "Spotify açıldı ama ekran araçları kullanılamıyor; çalmayı başlatamadım."
        if not sorgu:
            self._media_play()
            return self._screen_result(before_title, "Spotify'da kaldığın yerden çalmaya devam ettim")
        # 1) Kitaplıktaki çalma listesi ("Türkçe şarkılarım" -> sol taraftaki "Türkçe" listesi). Önce listenin
        # kendi çal düğmesi ("Türkçe öğesini çal"), yoksa liste açılıp sayfadaki büyük "Çal" düğmesi.
        kendi = tur.startswith("list") or kendi_kitapligi_mi(sorgu) or begenilenler_mi(sorgu)
        if kendi or not tur:
            esik = 0.6 if kendi else 0.95
            ad = "Beğenilen Şarkılar" if begenilenler_mi(sorgu) and not anlamli_sozcukler_harici(sorgu) else sorgu
            pressed = screen.press_matching(hwnd, lambda name: _liste_cal_puani(ad, name, esik))
            if pressed:
                return self._screen_result(before_title, f"Spotify'da kitaplığındaki listeyi çaldım ({pressed})")
            pressed = screen.press_matching(hwnd, lambda name: _kitaplik_puani(ad, name, esik))
            if pressed:
                time.sleep(1.5)
                if screen.press_matching(hwnd, _buyuk_cal_dugmesi):
                    return self._screen_result(before_title, f"Spotify'da '{pressed}' listesini çalmaya başladım")
                return (f"Spotify'da '{pressed}' listesini açtım ama çal düğmesini bulamadım. "
                        + KURULUM.format(redirect="http://127.0.0.1:8888/callback"))
        # 2) Arama: ilk sonucun "Çal" düğmesi.
        self._start("spotify:search:" + sorgu)
        time.sleep(2.5)
        hwnd = spotify_window()[0]
        pressed = screen.press_matching(hwnd, lambda name: _arama_cal_puani(sorgu, name))
        if not pressed:
            return ("Spotify'da '" + sorgu + "' araması açıldı ama çal düğmesini bulamadım. "
                    + KURULUM.format(redirect="http://127.0.0.1:8888/callback"))
        return self._screen_result(before_title, f"Spotify'da '{sorgu}' aramasındaki ilk sonucu çaldım")

    @staticmethod
    def _media_play():
        import pyautogui
        pyautogui.press("playpause")

    @staticmethod
    def _screen_result(before_title: str, prefix: str) -> str:
        from screen_control import spotify_window
        for _ in range(8):
            time.sleep(0.5)
            window = spotify_window()
            title = window[1] if window else ""
            if " - " in title and title != before_title:
                return f"{prefix}; çalmaya başladı. Şu an çalan: {title}."
        window = spotify_window()
        title = window[1] if window else ""
        if " - " in title:
            return f"{prefix}. Spotify'da çalan: {title} (şarkı değişmedi, yeniden başlamamış olabilir)."
        return f"{prefix} ama çalmanın başladığını doğrulayamadım (Spotify duraklatılmış görünüyor)."


def anlamli_sozcukler_harici(sorgu: str) -> list[str]:
    """Beğenilenler isteğinde 'beğendiğim' dışında başka bir şey de söylenmiş mi ('beğendiğim rock şarkılar')."""
    return [w for w in anlamli_sozcukler(sorgu) if not _BEGENILEN.match(w)]


# Ekran yolunda öğe seçimi. Spotify'ın erişilebilirlik adları: kitaplık satırı "Türkçe Çalma listesi • UFUK",
# satırdaki düğme "Türkçe öğesini çal" / "Play Türkçe", sayfadaki büyük düğme "Çal" / "Play".
_CAL = re.compile(r"\b(cal|play|oynat)\b")


def _kitaplik_puani(sorgu: str, name: str, esik: float) -> float:
    base = sade(name)
    if not base or _CAL.search(base):
        return 0.0
    title = re.split(r"\s(calma listesi|playlist|album|sanatci|artist)\b", base)[0]
    score = eslesme_puani(sorgu, title)
    return score if score >= esik else 0.0


def _liste_cal_puani(sorgu: str, name: str, esik: float) -> float:
    """Kitaplık satırındaki çal düğmesi: adında hem "çal/play" hem listenin adı geçer."""
    base = sade(name)
    if not _CAL.search(base) or base in ("cal", "play", "oynat"):
        return 0.0
    score = eslesme_puani(sorgu, _CAL.sub(" ", re.sub(r"\b(ogesini|adli|listesini)\b", " ", base)))
    return score if score >= esik else 0.0


def _buyuk_cal_dugmesi(name: str) -> float:
    return 1.0 if sade(name) in ("cal", "play", "oynat") else 0.0


def _arama_cal_puani(sorgu: str, name: str) -> float:
    base = sade(name)
    if not _CAL.search(base) or base in ("cal", "play", "oynat"):
        return 0.0  # tek başına "Çal" alttaki oynatıcının düğmesidir
    return 0.5 + 0.5 * max(eslesme_puani(sorgu, base), 0.0)
