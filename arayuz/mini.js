"use strict";
// Corvus'un küçük penceresi: tek sütunlu hızlı sohbet. Büyük pencereyle aynı sunucuyu ve WebSocket
// protokolünü kullanır; sohbetler aynı listeye kaydedilir. "Hey Corvus" ile açılınca hemen dinlemeye başlar.

const $ = (id) => document.getElementById(id);
const ICONS = {
  plus: "M12 5v14M5 12h14",
  expand: "M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7",
  x: "M18 6 6 18M6 6l12 12",
  mic: "M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3",
  "arrow-up": "M12 19V5M5 12l7-7 7 7",
  stop: "M6 6h12v12H6z",
};
const icon = (name) => `<svg class="i" viewBox="0 0 24 24"><path d="${ICONS[name]}"/></svg>`;
document.querySelectorAll("[data-icon]").forEach((el) => { el.innerHTML = icon(el.dataset.icon); });
const esc = (s) => Markdown.escape(String(s ?? ""));

const store = {
  get(key, fallback) { try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* yok say */ } },
};
const theme = store.get("theme", "system");
if (theme !== "system") document.documentElement.dataset.theme = theme;

const listener = new Ses.Dinleyici();
const speaker = new Ses.Konusmaci();
speaker.voiceName = store.get("voiceName", "");
speaker.rate = store.get("rate", 1.05);

// Küçük pencerede son 30 dakikadaki sohbet sürdürülür; daha eskiyse yeni sohbet başlar.
const KEEP_MS = 30 * 60 * 1000;
const saved = store.get("miniSohbet", null);
const state = {
  convId: saved && Date.now() - saved.t < KEEP_MS ? saved.id : null,
  busy: false,
  current: null,     // { el, raw }
  voiceTurn: false,  // son mesaj sesle mi geldi (cevap okunur, sonra bir kez daha dinlenir)
  ready: false,
};
const rememberConv = () => state.convId && store.set("miniSohbet", { id: state.convId, t: Date.now() });

// ---------------- Durum (küre + yazı) ----------------
function setMood(kind, text) {
  $("orb").className = "orb " + kind;
  if (text !== undefined) $("state").textContent = text;
}
function idle() {
  if (state.busy) return;
  setMood(state.ready ? "" : "error", state.ready ? "Hazır" : $("state").textContent);
}

// ---------------- Mesajlar ----------------
const thread = $("thread");
function scrollDown() { thread.scrollTop = thread.scrollHeight; }
function addMsg(kind, html) {
  $("empty").hidden = true;
  const el = document.createElement("div");
  el.className = "msg " + kind;
  el.innerHTML = html;
  thread.appendChild(el);
  scrollDown();
  return el;
}
const working = (text) => `<div class="working"><span class="dots"><i></i><i></i><i></i></span>${esc(text)}</div>`;

const TOOL_LABELS = {
  search_web: "Web'de arıyor", read_url: "Sayfayı okuyor", get_weather: "Hava durumuna bakıyor",
  get_exchange_rate: "Kura bakıyor", youtube_search: "YouTube'da arıyor", youtube_play: "Videoyu açıyor",
  save_memory: "Hafızaya kaydediyor", forget_memory: "Hafızadan siliyor", open_application: "Açıyor",
  media_control: "Medyayı kontrol ediyor", list_directory: "Klasöre bakıyor", read_file: "Dosyayı okuyor",
  write_to_file: "Dosyaya yazıyor", execute_terminal: "Komut çalıştırıyor", execute_python: "Hesaplıyor",
  schedule_task: "Hatırlatma kuruyor", look_at_screen: "Ekrana bakıyor", click_on_screen: "Tıklıyor",
  type_text: "Yazıyor", press_key: "Tuşa basıyor", scroll_screen: "Kaydırıyor", switch_window: "Pencereye geçiyor",
  wait: "Bekliyor", describe_camera: "Kameraya bakıyor",
};

async function loadRecent() {
  if (!state.convId) return;
  try {
    const res = await fetch(`/api/sohbetler/${state.convId}`);
    if (!res.ok) { state.convId = null; return; }
    const conv = await res.json();
    for (const m of conv.mesajlar.slice(-4)) {
      if (m.rol === "user") addMsg("user", esc(m.metin));
      else if (m.metin) addMsg("bot" + (m.hata ? " err" : ""), Markdown.render(m.metin));
    }
  } catch { /* sunucu yoksa boş başla */ }
}

// ---------------- Sunucu ----------------
let ws = null;
function connect() {
  ws = new WebSocket(`ws://${location.host}/ws?tur=mini`);
  ws.onopen = refreshStatus;
  ws.onclose = () => {
    if (state.busy) finish("Bağlantı koptu.", true);
    state.ready = false;
    setMood("error", "Bağlantı koptu, yeniden bağlanılıyor…");
    setTimeout(connect, 1500);
  };
  ws.onmessage = (e) => handle(JSON.parse(e.data));
}

let statusTimer;
async function refreshStatus() {
  clearTimeout(statusTimer);
  try {
    const s = await (await fetch("/api/durum")).json();
    state.ready = !!s.llm_ready;
    if (!state.busy && !listener.active) {
      if (s.llm_ready) setMood("", "Hazır");
      else if (s.llm_loading) setMood("thinking", "Model yükleniyor…");
      else setMood("error", "Model yüklenemedi");
    }
    statusTimer = setTimeout(refreshStatus, s.llm_ready ? 30000 : 2000);
  } catch {
    statusTimer = setTimeout(refreshStatus, 3000);
  }
}

function handle(ev) {
  const cur = state.current;
  switch (ev.tip) {
    case "sohbet":
      state.convId = ev.sohbet.id;
      rememberConv();
      break;
    case "durum":
      if (cur && !cur.raw) cur.el.innerHTML = working(ev.metin);
      break;
    case "parca":
      if (!cur) break;
      cur.raw = ev.metin;
      cur.el.innerHTML = Markdown.render(cur.raw);
      speaker.feed(cur.raw);
      if (speaker.speaking) setMood("speaking", "Konuşuyor…");
      scrollDown();
      break;
    case "arac":
      if (!cur) break;
      cur.raw = "";
      speaker.spokenUpTo = 0;
      cur.el.innerHTML = working((TOOL_LABELS[ev.adim.arac] || "Çalışıyor") + "…");
      setMood("thinking", "Çalışıyor…");
      break;
    case "arac_sonuc":
      if (cur) cur.el.innerHTML = working("Düşünüyor…");
      break;
    case "son":
      finish(ev.metin, ev.hata);
      if (!ev.hata) speaker.feed(ev.metin, true); else speaker.cancel();
      if (!speaker.speaking) afterTurn();
      break;
    case "hatirlatma":
      addMsg("bot", "⏰ " + esc(ev.metin));
      if (speaker.supported) speaker.say("Hatırlatma: " + ev.metin);
      break;
    case "uyari":
      addMsg("bot err", esc(ev.metin));
      break;
    case "dinle":  // pencere açıkken yeniden "Hey Corvus" denildi
      if (!state.busy && !listener.active) { speaker.cancel(); listen(); }
      break;
    case "kapat":
      closeWindow();
      break;
  }
}

// ---------------- Gönderme ----------------
function setBusy(on) {
  state.busy = on;
  $("sendBtn").innerHTML = icon(on ? "stop" : "arrow-up");
  $("sendBtn").title = on ? "Durdur (Esc)" : "Gönder";
  updateSend();
}
function updateSend() { $("sendBtn").disabled = !state.busy && !$("input").value.trim(); }

function send(text, voice = false) {
  text = text.trim();
  if (!text || state.busy) return;
  if (!ws || ws.readyState !== WebSocket.OPEN) { addMsg("bot err", "Sunucuya bağlanılamadı, birazdan tekrar dene."); return; }
  addMsg("user", esc(text));
  state.current = { el: addMsg("bot", working("Düşünüyor…")), raw: "" };
  state.voiceTurn = voice;
  setBusy(true);
  setMood("thinking", "Düşünüyor…");
  speaker.beginResponse(voice || store.get("autoSpeak", false));
  ws.send(JSON.stringify({ tip: "gonder", sohbet_id: state.convId, metin: text, sesli: voice }));
}

function finish(text, error) {
  const cur = state.current;
  if (cur) {
    cur.el.className = "msg bot" + (error ? " err" : "");
    cur.el.innerHTML = text ? Markdown.render(text) : esc("(boş cevap)");
  }
  state.current = null;
  setBusy(false);
  rememberConv();
  scrollDown();
}

function stop() {
  if (state.busy && ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ tip: "durdur" }));
  speaker.cancel();
}

// Sesli sorulan bir sorunun cevabı okunduktan sonra bir kez daha dinlenir (devam sorusu için);
// bir şey söylenmezse küre boşa döner.
function afterTurn() {
  if (state.voiceTurn) { state.voiceTurn = false; listen(); }
  else idle();
}
speaker.onStart = () => setMood("speaking", "Konuşuyor…");
speaker.onIdle = () => { if (!state.busy) afterTurn(); };

// ---------------- Dinleme ----------------
let draft = null;
function listen() {
  if (state.busy || listener.active) return;
  if (!listener.supported) { addMsg("bot err", "Bu pencerede konuşma tanıma yok."); return; }
  $("micBtn").classList.add("on");
  setMood("listening", "Dinliyorum…");
  listener.start({
    onInterim(text) {
      if (!draft) { draft = addMsg("user draft", ""); }
      draft.textContent = text;
      scrollDown();
    },
    onFinal(text) {
      draft?.remove(); draft = null;
      $("micBtn").classList.remove("on");
      send(text, true);
    },
    onEnd() {
      draft?.remove(); draft = null;
      $("micBtn").classList.remove("on");
      idle();
    },
    onError(err) {
      draft?.remove(); draft = null;
      $("micBtn").classList.remove("on");
      idle();
      if (err === "not-allowed") addMsg("bot err", "Mikrofon izni verilmedi. Büyük pencerede bir kez mikrofona dokunup izin ver.");
    },
  });
}

// ---------------- Pencere ----------------
function closeWindow() {
  stop();
  listener.abort();
  $("card").classList.add("closing");
  setTimeout(() => window.close(), 170);
}

// ---------------- Olaylar ----------------
const input = $("input");
input.addEventListener("input", () => {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 120) + "px";
  updateSend();
});
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
});
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  if (state.busy) { stop(); return; }
  const text = input.value;
  input.value = "";
  input.style.height = "auto";
  send(text);
  updateSend();
});
$("micBtn").onclick = () => {
  if (listener.active) { listener.stop(); return; }
  if (speaker.speaking) { speaker.cancel(); }
  listen();
};
$("closeBtn").onclick = closeWindow;
$("newBtn").onclick = () => {
  if (state.busy) return;
  state.convId = null;
  store.set("miniSohbet", null);
  thread.querySelectorAll(".msg").forEach((el) => el.remove());
  $("empty").hidden = false;
  input.focus();
};
$("expandBtn").onclick = async () => {
  if (state.convId) store.set("acilacakSohbet", state.convId);
  try {
    await fetch("/api/pencere", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ tur: "tam" }) });
    closeWindow();
  } catch { /* sunucu yoksa açık kalsın */ }
};
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  if (state.busy || speaker.speaking || listener.active) { stop(); listener.abort(); idle(); $("micBtn").classList.remove("on"); }
  else closeWindow();
});
thread.addEventListener("click", (e) => {
  const link = e.target.closest("a[href]");
  if (!link) return;
  e.preventDefault();  // bağlantılar kullanıcının kendi tarayıcısında açılır
  fetch("/api/ac", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url: link.href }) });
});

// ---------------- Başlangıç ----------------
loadRecent();
connect();
input.focus();
if (new URLSearchParams(location.search).get("dinle")) {
  history.replaceState(null, "", "/mini");
  setTimeout(listen, 250);  // açılış animasyonu bitsin
}
