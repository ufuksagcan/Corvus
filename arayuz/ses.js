// Sesli sohbet: konuşma tanıma (Web Speech API) ve cümle cümle seslendirme.
// Tanıma sırasında ara sonuçlar anlık gösterilir; cevap akarken tamamlanan her cümle hemen okunur.
const Ses = (() => {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;

  // ---------------- Konuşma tanıma ----------------
  class Dinleyici {
    constructor() {
      this.supported = !!Recognition;
      this.active = false;
      this.rec = null;
    }

    // onInterim(metin): konuşurken; onFinal(metin): cümle bitince; onEnd(): hiçbir şey duyulmadan bitince.
    start({ onInterim, onFinal, onEnd, onError }) {
      if (!this.supported || this.active) return false;
      const rec = new Recognition();
      rec.lang = "tr-TR";
      rec.interimResults = true;
      rec.continuous = false; // kısa bir sessizlikte biter: doğal sıra alma
      rec.maxAlternatives = 1;
      let finalText = "";
      rec.onresult = (e) => {
        let interim = "";
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const t = e.results[i][0].transcript;
          if (e.results[i].isFinal) finalText += t; else interim += t;
        }
        onInterim?.((finalText + " " + interim).trim());
      };
      rec.onerror = (e) => {
        if (e.error === "no-speech" || e.error === "aborted") return;
        onError?.(e.error);
      };
      rec.onend = () => {
        this.active = false;
        this.rec = null;
        if (finalText.trim()) onFinal?.(finalText.trim()); else onEnd?.();
      };
      this.rec = rec;
      this.active = true;
      try { rec.start(); } catch (err) { this.active = false; onError?.(String(err)); return false; }
      return true;
    }

    stop() { if (this.rec) this.rec.stop(); }
    abort() { if (this.rec) { this.rec.onend = null; this.rec.abort(); } this.active = false; this.rec = null; }
  }

  // ---------------- Seslendirme ----------------
  class Konusmaci {
    constructor() {
      this.supported = "speechSynthesis" in window;
      this.voiceName = "";
      this.rate = 1.05;
      this.pending = 0;       // sırada/konuşulmakta olan cümle sayısı
      this.spokenUpTo = 0;    // ham metinde okunmuş kısmın sonu
      this.active = false;    // şu anki cevap okunacak mı
      this.onIdle = null;
      this.onStart = null;
      this._voices = [];
      if (this.supported) {
        const load = () => { this._voices = speechSynthesis.getVoices(); };
        load();
        speechSynthesis.onvoiceschanged = load;
      }
    }

    turkishVoices() {
      return this._voices.filter((v) => v.lang?.toLowerCase().startsWith("tr"));
    }

    voice() {
      const tr = this.turkishVoices();
      return tr.find((v) => v.name === this.voiceName)
        || tr.find((v) => /natural|online|neural/i.test(v.name))
        || tr[0] || null;
    }

    get speaking() { return this.pending > 0; }

    beginResponse(enabled) {
      this.cancel();
      this.active = enabled && this.supported;
      this.spokenUpTo = 0;
    }

    // Akış sırasında çağrılır: yeni tamamlanan cümleleri sıraya ekler.
    feed(raw, final = false) {
      if (!this.active) return;
      let rest = raw.slice(this.spokenUpTo);
      if (!final) {
        if ((raw.match(/```/g) || []).length % 2 === 1) return; // açık kod bloğunun içindeyiz
        const re = /[.!?…:](?=\s)|\n/g;
        let last = -1, m;
        while ((m = re.exec(rest))) last = m.index;
        if (last < 0) return;
        rest = rest.slice(0, last + 1);
      }
      this.spokenUpTo += rest.length;
      const text = Markdown.toSpeech(rest);
      if (text) this.say(text);
      else if (final && this.pending === 0) this.onIdle?.();
    }

    say(text) {
      if (!this.supported) return;
      const u = new SpeechSynthesisUtterance(text);
      const v = this.voice();
      if (v) u.voice = v;
      u.lang = "tr-TR";
      u.rate = this.rate;
      this.pending++;
      if (this.pending === 1) this.onStart?.();
      const done = () => {
        this.pending = Math.max(0, this.pending - 1);
        if (this.pending === 0) this.onIdle?.();
      };
      u.onend = done;
      u.onerror = done;
      speechSynthesis.speak(u);
    }

    cancel() {
      if (!this.supported) return;
      this.active = false;
      const had = this.pending > 0;
      this.pending = 0;
      speechSynthesis.cancel();
      if (had) this.onIdle?.();
    }
  }

  return { Dinleyici, Konusmaci };
})();
