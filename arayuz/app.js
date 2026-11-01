"use strict";

// ---------------- Simgeler ----------------
const ICONS = {
  plus: "M12 5v14M5 12h14",
  panel: "M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zM9 3v18",
  mic: "M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3",
  "arrow-up": "M12 19V5M5 12l7-7 7 7",
  stop: "M6 6h12v12H6z",
  volume: "M11 5 6 9H2v6h4l5 4V5zM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  "thumb-up": "M7 10v11M15 5.9 14 10h5.8a2 2 0 0 1 1.9 2.6l-2.3 8A2 2 0 0 1 17.5 22H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2h2.8a2 2 0 0 0 1.8-1.1L12 2a3.1 3.1 0 0 1 3 3.9z",
  "thumb-down": "M17 14V3M9 18.1 10 14H4.2a2 2 0 0 1-1.9-2.6l2.3-8A2 2 0 0 1 6.5 2H20a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-2.8a2 2 0 0 0-1.8 1.1L12 22a3.1 3.1 0 0 1-3-3.9z",
  trash: "M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2",
  sliders: "M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3M1 14h6M9 8h6M17 16h6",
  bookmark: "M19 21l-7-4-7 4V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z",
  chev: "M9 18l6-6-6-6",
  x: "M18 6 6 18M6 6l12 12",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3",
  globe: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM2 12h20M12 2a15 15 0 0 1 4 10 15 15 0 0 1-4 10 15 15 0 0 1-4-10 15 15 0 0 1 4-10z",
  cloud: "M17.5 19H9a7 7 0 1 1 6.7-9h1.8a4.5 4.5 0 1 1 0 9z",
  coins: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM15 8.5h-4.5a2 2 0 0 0 0 4h3a2 2 0 0 1 0 4H9M12 6v2.5M12 16.5V18",
  play: "M22 8a3 3 0 0 0-2-2C18 5.5 12 5.5 12 5.5S6 5.5 4 6a3 3 0 0 0-2 2 30 30 0 0 0 0 8 3 3 0 0 0 2 2c2 .5 8 .5 8 .5s6 0 8-.5a3 3 0 0 0 2-2 30 30 0 0 0 0-8zM10 15l5-3-5-3z",
  monitor: "M2 3h20v14H2zM8 21h8M12 17v4",
  pointer: "M4 4l7 17 2.5-7.5L21 11z",
  keyboard: "M2 6h20v12H2zM6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10",
  folder: "M4 20h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-8l-2-3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2z",
  file: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M16 13H8M16 17H8",
  terminal: "M4 17l6-6-6-6M12 19h8",
  code: "M16 18l6-6-6-6M8 6l-6 6 6 6",
  clock: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM12 6v6l4 2",
  open: "M15 3h6v6M10 14 21 3M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6",
  camera: "M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  scroll: "M7 15l5 5 5-5M7 9l5-5 5 5",
  layers: "M12 2 2 7l10 5 10-5zM2 17l10 5 10-5M2 12l10 5 10-5",
  shield: "M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z",
  brain: "M9.5 2A2.5 2.5 0 0 0 7 4.5v.3A3 3 0 0 0 4 8v1a3 3 0 0 0 0 6v1a3 3 0 0 0 3 3.2v.3a2.5 2.5 0 0 0 5 0V4.5A2.5 2.5 0 0 0 9.5 2zM14.5 2A2.5 2.5 0 0 1 17 4.5v.3A3 3 0 0 1 20 8v1a3 3 0 0 1 0 6v1a3 3 0 0 1-3 3.2v.3a2.5 2.5 0 0 1-5 0",
  sparkle: "M12 2l2.4 7.3L22 12l-7.6 2.7L12 22l-2.4-7.3L2 12l7.6-2.7z",
};
function icon(name, cls = "") {
  const path = ICONS[name] || ICONS.sparkle;
  return `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${path}"/></svg>`;
}
function hydrateIcons(root = document) {
  root.querySelectorAll("[data-icon]").forEach((el) => {
    if (!el.querySelector("svg")) el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon));
  });
}

// ---------------- Yardımcılar ----------------
const $ = (id) => document.getElementById(id);
const esc = Markdown.escape;
const short = (s, n = 70) => { s = String(s ?? "").replace(/\s+/g, " ").trim(); return s.length > n ? s.slice(0, n - 1) + "…" : s; };
const store = {
  get(key, fallback) { try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* gizli pencere */ } },
};
async function api(path, options = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  if (!res.ok) throw new Error(`${res.status} ${await res.text()}`);
  return res.json();
}
let toastTimer;
function toast(text, ms = 3500) {
  const el = $("toast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.hidden = true; }, ms);
}

// ---------------- Durum ----------------
const state = {
  convId: null,
  convs: [],
  busy: false,
  current: null,        // yazılmakta olan asistan mesajı
  voiceMode: false,
  autoSpeak: store.get("autoSpeak", false),
};
const listener = new Ses.Dinleyici();
const speaker = new Ses.Konusmaci();
speaker.voiceName = store.get("voiceName", "");
speaker.rate = store.get("rate", 1.05);

// ---------------- Araç adımlarının görünümü ----------------
function stepView(step) {
  const a = step.argumanlar || {};
  const done = "sonuc" in step;
  const t = (running, finished) => (done ? finished : running);
  switch (step.arac) {
    case "search_web": return ["search", t("Web'de aranıyor", "Web'de arandı") + `: ${a.sorgu ?? ""}`];
    case "search_papers": return ["search", t("Makale aranıyor", "Makale arandı") + `: ${a.sorgu ?? ""}${a.kaynak ? " · " + a.kaynak : ""}`];
    case "read_url": return ["globe", t("Sayfa okunuyor", "Sayfa okundu") + `: ${short((a.url || "").replace(/^https?:\/\/(www\.)?/, ""), 50)}`];
    case "get_weather": return ["cloud", t("Hava durumuna bakılıyor", "Hava durumu") + `: ${a.konum ?? ""}`];
    case "get_exchange_rate": return ["coins", t("Kur alınıyor", "Döviz kuru") + `: ${a.miktar ? a.miktar + " " : ""}${a.kaynak ?? ""} → ${a.hedef || "TRY"}`];
    case "youtube_search": return ["play", t("YouTube'da aranıyor", "YouTube'da arandı") + `: ${[a.kanal, a.sorgu].filter(Boolean).join(" · ")}`];
    case "youtube_play": return ["play", t("Video açılıyor", "Video açıldı") + `: ${[a.kanal, a.en_yeni ? "en yeni video" : a.sorgu].filter(Boolean).join(" · ")}`];
    case "youtube_page": return ["play", t("YouTube açılıyor", "YouTube açıldı") + `: ${[(a.sayfa || "").replace(/_/g, " "), a.kanal, a.sorgu].filter(Boolean).join(" · ")}`];
    case "system_setting": return ["monitor", t("Ayar değiştiriliyor", "Ayar") + `: ${(a.ayar || "").replace(/_/g, " ")}${a.deger ? " · " + a.deger : ""}`];
    case "save_memory": return ["bookmark", t("Hafızaya kaydediliyor", "Hafızaya kaydedildi") + `: ${a.bilgi ?? ""}`];
    case "forget_memory": return ["bookmark", t("Hafızadan siliniyor", "Hafızadan silindi") + `: ${a.bilgi ?? ""}`];
    case "open_application": return ["open", t("Açılıyor", "Açıldı") + `: ${a.uygulama ?? ""}`];
    case "media_control": return ["play", t("Medya kontrol ediliyor", "Medya kontrolü") + `: ${(a.eylem || "").replace("_", " ")}`];
    case "list_directory": return ["folder", t("Klasöre bakılıyor", "Klasör listelendi") + `: ${a.klasor ?? ""}`];
    case "read_file": return ["file", t("Dosya okunuyor", "Dosya okundu") + `: ${a.dosya_yolu ?? ""}`];
    case "write_to_file": return ["file", t("Dosyaya yazılıyor", "Dosyaya yazıldı") + `: ${a.dosya_yolu ?? ""}`];
    case "execute_terminal": return ["terminal", t("Komut çalışıyor", "Komut çalıştırıldı") + `: ${a.komut ?? ""}`];
    case "execute_python": return ["code", t("Python çalışıyor", "Python çalıştırıldı")];
    case "schedule_task": return ["clock", t("Hatırlatma kuruluyor", "Hatırlatma kuruldu") + `: ${a.mesaj ?? ""}`];
    case "look_at_screen": return ["monitor", t("Ekrana bakılıyor", "Ekrana bakıldı") + (a.soru ? `: ${a.soru}` : "")];
    case "click_on_screen": return ["pointer", t("Tıklanıyor", "Tıklandı") + `: ${a.hedef ?? ""}`];
    case "type_text": return ["keyboard", t("Yazılıyor", "Yazıldı") + `: “${short(a.metin, 40)}”`];
    case "press_key": return ["keyboard", t("Tuşa basılıyor", "Tuşa basıldı") + `: ${a.tus ?? ""}`];
    case "scroll_screen": return ["scroll", t("Kaydırılıyor", "Kaydırıldı") + `: ${a.yon ?? ""}`];
    case "switch_window": return ["layers", t("Pencereye geçiliyor", "Pencereye geçildi") + `: ${a.pencere ?? ""}`];
    case "wait": return ["clock", t("Bekleniyor", "Beklendi") + `: ${a.saniye ?? ""} sn`];
    case "describe_camera": return ["camera", t("Kameraya bakılıyor", "Kameraya bakıldı")];
    default: return ["sparkle", `${step.arac}`];
  }
}

function renderStep(step, el) {
  el = el || document.createElement("div");
  const done = "sonuc" in step;
  const [ico, label] = stepView(step);
  const args = Object.entries(step.argumanlar || {}).map(([k, v]) => `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`).join("\n");
  el.className = `step ${done ? "done" : "running"}${step.engellendi ? " blocked" : ""}${el.classList.contains("open") ? " open" : ""}`;
  el.innerHTML =
    `<button class="step-head" type="button">${step.engellendi ? icon("shield", "ico") : icon(ico, "ico")}` +
    `<span class="label">${esc(step.engellendi ? "Güvenlik nedeniyle engellendi · " + label : label)}</span>` +
    `${done && step.sure != null ? `<span class="dur">${String(step.sure).replace(".", ",")} sn</span>` : ""}${icon("chev", "chev")}</button>` +
    `<div class="step-body" ${el.classList.contains("open") ? "" : "hidden"}>${args ? `<div class="args">${esc(args)}</div>` : ""}` +
    `${done ? `<pre>${esc(step.sonuc || "")}</pre>` : ""}</div>` +
    `${step.gorsel ? `<img class="step-shot" src="${esc(step.gorsel)}" alt="Ekran görüntüsü" loading="lazy">` : ""}`;
  return el;
}

// ---------------- Mesajlar ----------------
const thread = $("thread");
const messagesEl = $("messages");

function nearBottom() { return messagesEl.scrollHeight - messagesEl.scrollTop - messagesEl.clientHeight < 120; }
function scrollToBottom(force = false) { if (force || nearBottom()) messagesEl.scrollTop = messagesEl.scrollHeight; }

function showThread(on) { messagesEl.classList.toggle("has-thread", on); }

function addUserMessage(text, voice = false) {
  const el = document.createElement("div");
  el.className = "msg user";
  el.innerHTML = `<div class="bubble">${voice ? `<span class="voice-tag" title="Sesle söylendi">${icon("mic")}</span>` : ""}${esc(text)}</div>`;
  thread.appendChild(el);
  showThread(true);
  scrollToBottom(true);
  return el;
}

function actionsHtml(message) {
  return `<div class="msg-actions${message.begeni != null ? " voted" : ""}">` +
    `<button class="icon-btn" data-act="copy" title="Kopyala">${icon("copy")}</button>` +
    `<button class="icon-btn" data-act="speak" title="Sesli oku">${icon("volume")}</button>` +
    `<button class="icon-btn${message.begeni === true ? " on" : ""}" data-act="like" title="İyi cevap">${icon("thumb-up")}</button>` +
    `<button class="icon-btn${message.begeni === false ? " on" : ""}" data-act="dislike" title="Kötü cevap">${icon("thumb-down")}</button></div>`;
}

function addAssistantMessage(message, index) {
  const el = document.createElement("div");
  el.className = "msg assistant";
  el.dataset.index = index ?? "";
  el.innerHTML = `<div class="steps"></div><div class="body"></div>`;
  const steps = el.querySelector(".steps");
  (message.adimlar || []).forEach((s) => steps.appendChild(renderStep(s)));
  const body = el.querySelector(".body");
  body.innerHTML = message.hata ? `<p class="error-text">${esc(message.metin)}</p>` : Markdown.render(message.metin || "");
  if (message.metin) el.insertAdjacentHTML("beforeend", actionsHtml(message));
  el._text = message.metin || "";
  thread.appendChild(el);
  return el;
}

function startAssistantMessage() {
  const el = addAssistantMessage({ metin: "", adimlar: [] });
  el.querySelector(".body").innerHTML = `<div class="thinking"><span class="spinner"></span>Düşünüyor…</div>`;
  state.current = { el, raw: "", steps: [], frame: 0 };
  scrollToBottom(true);
}

function renderCurrent() {
  const cur = state.current;
  if (!cur || cur.frame) return;
  cur.frame = requestAnimationFrame(() => {
    cur.frame = 0;
    const body = cur.el.querySelector(".body");
    body.innerHTML = Markdown.render(cur.raw);
    const last = body.lastElementChild;
    if (last) last.classList.add("cursor");
    scrollToBottom();
  });
}

function finishAssistantMessage(text, isError, index) {
  const cur = state.current;
  if (!cur) return;
  cancelAnimationFrame(cur.frame);
  const el = cur.el;
  el.dataset.index = index ?? "";
  el._text = text;
  el.querySelector(".body").innerHTML = isError ? `<p class="error-text">${esc(text)}</p>` : Markdown.render(text);
  if (text) el.insertAdjacentHTML("beforeend", actionsHtml({ begeni: null }));
  state.current = null;
  scrollToBottom();
}

function clearThread() {
  thread.innerHTML = "";
  showThread(false);
}

// ---------------- Sohbet listesi ----------------
function groupName(iso) {
  const d = new Date(iso), now = new Date();
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = (day(now) - day(d)) / 86400000;
  if (diff < 1) return "Bugün";
  if (diff < 2) return "Dün";
  if (diff < 7) return "Son 7 gün";
  if (diff < 30) return "Son 30 gün";
  return "Daha eski";
}

function renderConvList() {
  const list = $("convList");
  list.innerHTML = "";
  let group = "";
  for (const c of state.convs) {
    const g = groupName(c.guncelleme);
    if (g !== group) { group = g; list.insertAdjacentHTML("beforeend", `<div class="conv-group">${g}</div>`); }
    const item = document.createElement("div");
    item.className = "conv" + (c.id === state.convId ? " active" : "");
    item.innerHTML = `<span class="conv-title" title="${esc(c.baslik)}">${esc(c.baslik)}</span>` +
      `<button class="icon-btn conv-del" title="Sohbeti sil">${icon("trash")}</button>`;
    item.querySelector(".conv-title").onclick = () => openConversation(c.id);
    item.querySelector(".conv-del").onclick = async (e) => {
      e.stopPropagation();
      if (!confirm(`“${c.baslik}” sohbeti silinsin mi?`)) return;
      await api(`/api/sohbetler/${c.id}`, { method: "DELETE" });
      if (c.id === state.convId) newConversation();
      refreshConvs();
    };
    list.appendChild(item);
  }
}

async function refreshConvs() {
  try { state.convs = await api("/api/sohbetler"); renderConvList(); } catch { /* sunucu yeniden başlıyor */ }
}

async function openConversation(id) {
  if (state.busy) { toast("Önce mevcut cevabın bitmesini bekle ya da durdur."); return; }
  speaker.cancel();
  const conv = await api(`/api/sohbetler/${id}`);
  state.convId = id;
  clearThread();
  conv.mesajlar.forEach((m, i) => (m.rol === "user" ? addUserMessage(m.metin, m.sesli) : addAssistantMessage(m, i)));
  showThread(conv.mesajlar.length > 0);
  $("chatTitle").textContent = conv.baslik;
  history.replaceState(null, "", "#" + id);  // sayfa yenilenince aynı sohbet açılsın
  renderConvList();
  closeSidebarIfNarrow();
  scrollToBottom(true);
  $("input").focus();
}

function newConversation() {
  if (state.busy) { toast("Önce mevcut cevabın bitmesini bekle ya da durdur."); return; }
  speaker.cancel();
  state.convId = null;
  clearThread();
  $("chatTitle").textContent = "";
  history.replaceState(null, "", location.pathname);
  renderConvList();
  closeSidebarIfNarrow();
  $("input").focus();
}

const narrow = () => window.innerWidth < 760;
function closeSidebarIfNarrow() { if (narrow()) $("app").classList.add("collapsed"); }

// ---------------- Sunucu bağlantısı ----------------
let ws = null;
function connect() {
  ws = new WebSocket(`ws://${location.host}/ws`);
  ws.onopen = () => refreshStatus();
  ws.onclose = () => {
    if (state.busy) {
      finishAssistantMessage("Bağlantı koptu, yeniden bağlanılıyor…", true);
      setBusy(false);
    }
    setStatus("error", "Bağlantı koptu, yeniden bağlanılıyor…");
    setTimeout(connect, 1500);
  };
  ws.onmessage = (e) => handleEvent(JSON.parse(e.data));
}

function handleEvent(ev) {
  const cur = state.current;
  switch (ev.tip) {
    case "sohbet":
      state.convId = ev.sohbet.id;
      $("chatTitle").textContent = ev.sohbet.baslik;
      history.replaceState(null, "", "#" + ev.sohbet.id);
      refreshConvs();
      break;
    case "durum":
      if (cur && !cur.raw) cur.el.querySelector(".body").innerHTML = `<div class="thinking"><span class="spinner"></span>${esc(ev.metin)}</div>`;
      break;
    case "parca":
      if (!cur) break;
      cur.raw = ev.metin;
      renderCurrent();
      speaker.feed(cur.raw);
      break;
    case "arac": {
      if (!cur) break;
      // Araçtan önce yazılmış metin artık "ara açıklama"dır; cevap araçtan sonra yeniden yazılır.
      cur.raw = "";
      speaker.spokenUpTo = 0;
      const stepEl = renderStep(ev.adim);
      cur.steps[ev.index] = stepEl;
      cur.el.querySelector(".steps").appendChild(stepEl);
      cur.el.querySelector(".body").innerHTML = `<div class="thinking"><span class="spinner"></span>${esc(stepView(ev.adim)[1])}…</div>`;
      if (state.voiceMode) setVoiceState("working");
      scrollToBottom();
      break;
    }
    case "arac_sonuc":
      if (!cur) break;
      renderStep(ev.adim, cur.steps[ev.index]);
      cur.el.querySelector(".body").innerHTML = `<div class="thinking"><span class="spinner"></span>Düşünüyor…</div>`;
      scrollToBottom();
      break;
    case "son":
      finishAssistantMessage(ev.metin, ev.hata, ev.mesaj_index);
      if (!ev.hata) speaker.feed(ev.metin, true); else speaker.cancel();
      setBusy(false);
      refreshConvs();
      if (state.voiceMode && !speaker.speaking) listen();
      break;
    case "hatirlatma":
      toast("⏰ Hatırlatma: " + ev.metin, 12000);
      if (speaker.supported) speaker.say("Hatırlatma: " + ev.metin);
      if (window.Notification?.permission === "granted") new Notification("Hatırlatma", { body: ev.metin });
      break;
    case "uyari":
      toast(ev.metin);
      break;
  }
}

// ---------------- Gönderme ----------------
function setBusy(on) {
  state.busy = on;
  const btn = $("sendBtn");
  btn.classList.toggle("stop", on);
  btn.innerHTML = icon(on ? "stop" : "arrow-up");
  btn.title = on ? "Durdur (Esc)" : "Gönder";
  updateSendEnabled();
}
function updateSendEnabled() { $("sendBtn").disabled = !state.busy && !$("input").value.trim(); }

function send(text, { voice = false } = {}) {
  text = text.trim();
  if (!text || state.busy) return;
  if (!ws || ws.readyState !== WebSocket.OPEN) { toast("Sunucuya bağlanılamadı, birazdan tekrar dene."); return; }
  addUserMessage(text, voice);
  startAssistantMessage();
  setBusy(true);
  speaker.beginResponse(state.voiceMode || state.autoSpeak);
  ws.send(JSON.stringify({ tip: "gonder", sohbet_id: state.convId, metin: text, sesli: voice }));
  if (state.voiceMode) setVoiceState("thinking");
}

function stop() {
  if (state.busy && ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ tip: "durdur" }));
  speaker.cancel();
}

// ---------------- Sesli sohbet ----------------
let draftEl = null;
function setVoiceState(kind) {
  const bar = $("voiceBar");
  bar.hidden = !state.voiceMode;
  bar.className = "voice-bar " + kind;
  $("voiceState").textContent = {
    listening: "Dinliyorum… konuşabilirsin",
    thinking: "Düşünüyor…",
    working: "Çalışıyor…",
    speaking: "Konuşuyor… sözünü kesmek için mikrofona dokun",
  }[kind] || "";
  $("micBtn").classList.toggle("on", state.voiceMode);
}

function listen() {
  if (!state.voiceMode || state.busy || listener.active) return;
  if (!listener.supported) { toast("Bu tarayıcı konuşma tanımayı desteklemiyor. Uygulamayı baslat.bat ile açın."); stopVoiceMode(); return; }
  setVoiceState("listening");
  listener.start({
    onInterim(text) {
      if (!draftEl) { draftEl = addUserMessage(""); draftEl.classList.add("draft"); }
      draftEl.querySelector(".bubble").textContent = text;
      scrollToBottom(true);
    },
    onFinal(text) {
      draftEl?.remove();
      draftEl = null;
      send(text, { voice: true });
    },
    onEnd() {
      draftEl?.remove();
      draftEl = null;
      if (state.voiceMode) setTimeout(listen, 250); // sessizlikte dinlemeye devam
    },
    onError(err) {
      draftEl?.remove();
      draftEl = null;
      toast(err === "not-allowed" ? "Mikrofon izni verilmedi." : err === "network" ? "Konuşma tanıma için internet gerekiyor." : "Mikrofon hatası: " + err);
      stopVoiceMode();
    },
  });
}

function startVoiceMode() {
  state.voiceMode = true;
  setVoiceState("listening");
  listen();
}
function stopVoiceMode() {
  state.voiceMode = false;
  listener.abort();
  draftEl?.remove();
  draftEl = null;
  speaker.cancel();
  setVoiceState("");
}
speaker.onStart = () => { if (state.voiceMode) setVoiceState("speaking"); };
speaker.onIdle = () => { if (state.voiceMode && !state.busy) listen(); };

$("micBtn").onclick = () => {
  if (!state.voiceMode) return startVoiceMode();
  if (speaker.speaking || state.busy) {  // sözünü kes ve dinle
    stop();
    setTimeout(listen, 200);
    return;
  }
  stopVoiceMode();
};
$("voiceEndBtn").onclick = stopVoiceMode;

function setAutoSpeak(on) {
  state.autoSpeak = on;
  store.set("autoSpeak", on);
  $("speakBtn").classList.toggle("on", on);
  $("speakLabel").textContent = on ? "Sesli okuma açık" : "Sesli okuma kapalı";
  if (!on && !state.voiceMode) speaker.cancel();
}
$("speakBtn").onclick = () => setAutoSpeak(!state.autoSpeak);

// ---------------- Yazma kutusu ----------------
const input = $("input");
function autosize() { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 220) + "px"; }
input.addEventListener("input", () => { autosize(); updateSendEnabled(); });
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("composer").requestSubmit(); }
});
$("composer").addEventListener("submit", (e) => {
  e.preventDefault();
  if (state.busy) { stop(); return; }
  const text = input.value;
  input.value = "";
  autosize();
  updateSendEnabled();
  send(text);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (!$("lightbox").hidden) { $("lightbox").hidden = true; return; }
    if (state.busy || speaker.speaking) stop();
  }
});

// ---------------- Mesaj üzerindeki tıklamalar ----------------
thread.addEventListener("click", async (e) => {
  const link = e.target.closest("a[href]");
  if (link) {  // bağlantılar kullanıcının kendi tarayıcısında açılır
    e.preventDefault();
    api("/api/ac", { method: "POST", body: JSON.stringify({ url: link.href }) }).catch(() => toast("Bağlantı açılamadı."));
    return;
  }
  const shot = e.target.closest(".step-shot");
  if (shot) { $("lightbox").querySelector("img").src = shot.src; $("lightbox").hidden = false; return; }
  const head = e.target.closest(".step-head");
  if (head) {
    const step = head.parentElement;
    step.classList.toggle("open");
    step.querySelector(".step-body").hidden = !step.classList.contains("open");
    return;
  }
  const copyCode = e.target.closest(".copy-code");
  if (copyCode) {
    navigator.clipboard.writeText(copyCode.parentElement.querySelector("code").textContent);
    copyCode.textContent = "Kopyalandı";
    setTimeout(() => { copyCode.textContent = "Kopyala"; }, 1500);
    return;
  }
  const btn = e.target.closest("[data-act]");
  if (!btn) return;
  const msg = btn.closest(".msg");
  const text = msg._text || "";
  if (btn.dataset.act === "copy") { navigator.clipboard.writeText(text); toast("Kopyalandı"); }
  if (btn.dataset.act === "speak") { speaker.beginResponse(true); speaker.feed(text, true); }
  if (btn.dataset.act === "like" || btn.dataset.act === "dislike") {
    const liked = btn.dataset.act === "like";
    const wasOn = btn.classList.contains("on");
    const index = parseInt(msg.dataset.index, 10);
    if (!state.convId || Number.isNaN(index)) return;
    await api("/api/geri-bildirim", { method: "POST", body: JSON.stringify({ sohbet_id: state.convId, mesaj_index: index, begeni: wasOn ? null : liked }) });
    msg.querySelectorAll("[data-act=like],[data-act=dislike]").forEach((b) => b.classList.remove("on"));
    if (!wasOn) btn.classList.add("on");
    btn.closest(".msg-actions").classList.toggle("voted", !wasOn);
    if (!wasOn) toast(liked ? "Teşekkürler! Bu cevap eğitim verisine eklenecek." : "Not edildi, bu cevap eğitime katılmayacak.");
  }
});
$("lightbox").onclick = () => { $("lightbox").hidden = true; };

// ---------------- Kenar çubuğu ----------------
$("newChatBtn").onclick = newConversation;
$("collapseBtn").onclick = () => { $("app").classList.add("collapsed"); if (!narrow()) store.set("collapsed", true); };
$("expandBtn").onclick = () => { $("app").classList.remove("collapsed"); if (!narrow()) store.set("collapsed", false); };
if (store.get("collapsed", false) || narrow()) $("app").classList.add("collapsed");

// ---------------- Hafıza paneli ----------------
async function loadMemory() {
  const list = $("memoryList");
  const items = await api("/api/hafiza");
  list.innerHTML = items.length ? "" : `<li class="empty">Henüz bir şey kaydedilmedi.</li>`;
  for (const m of items) {
    const li = document.createElement("li");
    li.innerHTML = `<span>${esc(m.metin)}</span><button class="icon-btn" title="Sil">${icon("trash")}</button>`;
    li.querySelector("button").onclick = async () => { await api(`/api/hafiza/${encodeURIComponent(m.id)}`, { method: "DELETE" }); loadMemory(); };
    list.appendChild(li);
  }
}
$("memoryBtn").onclick = () => { $("memoryDialog").showModal(); loadMemory(); };
$("memoryForm").onsubmit = async (e) => {
  e.preventDefault();
  const text = $("memoryInput").value.trim();
  if (!text) return;
  const res = await api("/api/hafiza", { method: "POST", body: JSON.stringify({ metin: text }) });
  $("memoryInput").value = "";
  toast(res.mesaj);
  loadMemory();
};

// ---------------- Ayarlar paneli ----------------
function applyTheme(theme) {
  if (theme === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
}
function fillVoices() {
  const sel = $("voiceSelect");
  const voices = speaker.turkishVoices();
  const current = speaker.voice();
  sel.innerHTML = voices.length ? voices.map((v) => `<option ${v === current ? "selected" : ""}>${esc(v.name)}</option>`).join("")
    : "<option>Türkçe ses bulunamadı</option>";
}
$("settingsBtn").onclick = async () => {
  fillVoices();
  $("rateInput").value = speaker.rate;
  $("rateValue").textContent = String(speaker.rate).replace(".", ",");
  $("themeSelect").value = store.get("theme", "system");
  try {
    const s = await api("/api/durum");
    $("modelInfo").textContent = s.llm_ready ? `Dil modeli: Qwen3-8B · ${s.llm_device}${s.adapter ? " · eğitilmiş LoRA adaptörü yüklü" : ""}` : "";
  } catch { /* önemli değil */ }
  $("settingsDialog").showModal();
};
$("voiceSelect").onchange = (e) => { speaker.voiceName = e.target.value; store.set("voiceName", e.target.value); };
$("rateInput").oninput = (e) => {
  speaker.rate = parseFloat(e.target.value);
  $("rateValue").textContent = e.target.value.replace(".", ",");
  store.set("rate", speaker.rate);
};
$("themeSelect").onchange = (e) => { store.set("theme", e.target.value); applyTheme(e.target.value); };
$("testVoiceBtn").onclick = () => { speaker.cancel(); speaker.say("Merhaba! Sesim böyle duyuluyor. Konuşma hızını buradan ayarlayabilirsin."); };
document.querySelectorAll("dialog [data-close]").forEach((b) => { b.onclick = () => b.closest("dialog").close(); });
document.querySelectorAll("dialog").forEach((d) => d.addEventListener("click", (e) => { if (e.target === d) d.close(); }));

// ---------------- Model durumu ----------------
function setStatus(kind, text, title = "") {
  const el = $("status");
  el.className = "status " + kind;
  $("statusText").textContent = text;
  el.title = title;
}
let statusTimer;
async function refreshStatus() {
  clearTimeout(statusTimer);
  try {
    const s = await api("/api/durum");
    if (s.llm_ready) setStatus("ready", "Hazır", `Qwen3-8B · ${s.llm_device}${s.adapter ? " · LoRA" : ""}`);
    else if (s.llm_loading) setStatus("loading", "Model yükleniyor…");
    else setStatus("error", "Model yüklenemedi", s.llm_error || "");
    statusTimer = setTimeout(refreshStatus, s.llm_ready ? 30000 : 2000);
  } catch {
    statusTimer = setTimeout(refreshStatus, 3000);
  }
}

// ---------------- Başlangıç ----------------
function greeting() {
  const h = new Date().getHours();
  return h < 5 ? "İyi geceler" : h < 12 ? "Günaydın" : h < 18 ? "İyi günler" : h < 23 ? "İyi akşamlar" : "İyi geceler";
}
const SUGGESTIONS = [
  ["cloud", "Bu hafta İstanbul'da yağmur yağacak mı?"],
  ["play", "Barış Özcan'ın son videosunu aç"],
  ["monitor", "Ekranımda ne var?"],
  ["keyboard", "Not Defteri'ni aç ve alışveriş listesi yaz: süt, ekmek, yumurta"],
];
function initWelcome() {
  $("greeting").textContent = `${greeting()}, ne yapalım?`;
  $("suggestions").innerHTML = SUGGESTIONS.map(([ic, t]) => `<button class="suggestion" type="button">${icon(ic)}<span>${esc(t)}</span></button>`).join("");
  $("suggestions").querySelectorAll(".suggestion").forEach((b, i) => { b.onclick = () => send(SUGGESTIONS[i][1]); });
}

applyTheme(store.get("theme", "system"));
hydrateIcons();
initWelcome();
setAutoSpeak(state.autoSpeak);
setBusy(false);
refreshConvs();
connect();
if (/^#[0-9a-f]{12}$/.test(location.hash)) openConversation(location.hash.slice(1)).catch(() => history.replaceState(null, "", location.pathname));
if ("Notification" in window && Notification.permission === "default") Notification.requestPermission().catch(() => {});
input.focus();
