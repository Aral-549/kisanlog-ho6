/*! claude-motion.js — KisanLog (kisanlog-ho6) calm Claude-style motion layer.
 * Zero dependencies, no build step. Exposes window.ClaudeMotion.
 * Every public method is safe to call even when its element is missing (it no-ops),
 * so app.js can call it unconditionally without risking a crash.
 *
 * Public API (singletons, auto-mounted on DOMContentLoaded):
 *   ClaudeMotion.transcript.pushInterim(text, { lang })   live STT strip above the composer
 *   ClaudeMotion.transcript.commitAndDismiss({ delayMs }) fade + collapse, then DOM cleanup
 *   ClaudeMotion.transcript.clear({ immediate })
 *   ClaudeMotion.captions.push(text, { speaker: "farmer"|"assistant", lang, newTurn })
 *   ClaudeMotion.captions.clear()
 *   ClaudeMotion.composer.sync() / .setRecording(bool) / .toggleTray(force)
 *   ClaudeMotion.callOrb.setState("idle"|"listening"|"thinking"|"speaking"|"muted") / .setLevel(0..1)
 *   ClaudeMotion.greeting.dismiss() / .show()
 *   ClaudeMotion.setTheme("light"|"dark") / .toggleTheme()
 *   new ClaudeMotion.Waveform(barsEl).start(analyserNode|null) / .stop()
 * Set window.CLAUDE_MOTION_MANUAL = true before this script to skip auto-mount and call
 * ClaudeMotion.init({...selectors}) yourself.
 */
(function (global) {
  "use strict";

  var doc = global.document;
  var RM = global.matchMedia ? global.matchMedia("(prefers-reduced-motion: reduce)") : { matches: false };
  var DEVANAGARI = /[\u0900-\u097F]/;
  var PLACEHOLDER = /(…|\.\.\.)\s*$/;
  var EASE = "cubic-bezier(0.22, 1, 0.36, 1)";

  function reduced() { return !!RM.matches; }
  function resolve(sel, root) {
    if (!sel) return null;
    if (typeof sel !== "string") return sel;
    return (root || doc).querySelector(sel);
  }
  function el(tag, cls, text) {
    var n = doc.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function remove(n) { if (n && n.parentNode) n.parentNode.removeChild(n); }
  function now() { return global.performance && performance.now ? performance.now() : Date.now(); }

  /** Run cb once, after the given property finishes transitioning on node (or after timeoutMs as a safety net). */
  function afterTransition(node, prop, cb, timeoutMs) {
    var done = false, timer = 0;
    function fin(e) {
      if (e && (e.target !== node || (prop && e.propertyName !== prop))) return;
      if (done) return;
      done = true;
      node.removeEventListener("transitionend", fin);
      clearTimeout(timer);
      cb();
    }
    node.addEventListener("transitionend", fin);
    timer = setTimeout(fin, reduced() ? 30 : timeoutMs);
  }

  function setLang(node, text, langHint) {
    var hi = DEVANAGARI.test(text || "") || (typeof langHint === "string" && langHint.toLowerCase().indexOf("hi") === 0);
    if (hi) node.setAttribute("lang", "hi"); else node.removeAttribute("lang");
  }

  /** Render streaming STT text: only the new suffix fades in; revisions swap without flicker. */
  function streamInto(body, prev, next, animate) {
    next = next == null ? "" : String(next);
    if (!next) { body.textContent = ""; return ""; }
    if (animate && prev && !PLACEHOLDER.test(prev) && next.indexOf(prev) === 0 && body.childNodes.length < 28) {
      var suffix = next.slice(prev.length);
      if (suffix) body.appendChild(el("span", "cm-word-in", suffix));
    } else if (animate && (!prev || PLACEHOLDER.test(prev))) {
      body.textContent = "";
      body.appendChild(el("span", "cm-word-in", next));
    } else {
      body.textContent = next;
    }
    return next;
  }

  // ------------------------------------------------------------------ Spark SVG
  var RAY_LEN = [41, 36, 44, 38, 42, 35, 43, 39, 37, 44, 36, 40];
  var RAY_JIT = [2, -3, 1, -2, 3, -1, 2, -3, 1, -2, 2, -1];
  var RAY_TIP = [3.0, 2.6, 3.2, 2.8, 3.1, 2.5, 3.0, 2.7, 2.9, 3.2, 2.6, 2.8];
  function f(n) { return Math.round(n * 100) / 100; }
  /** Organic 12-ray starburst (slightly irregular, rounded tapered rays). Pure markup, cached. */
  var sparkCache = "";
  function sparkSVG() {
    if (sparkCache) return sparkCache;
    var d = "";
    for (var i = 0; i < 12; i++) {
      var a = ((i * 30 + RAY_JIT[i]) * Math.PI) / 180;
      var ux = Math.cos(a), uy = Math.sin(a), px = -uy, py = ux;
      var r0 = 5, r1 = RAY_LEN[i], w0 = 5.4, w1 = RAY_TIP[i];
      d += "M" + f(ux * r0 + px * w0) + " " + f(uy * r0 + py * w0) +
        "L" + f(ux * r1 + px * w1) + " " + f(uy * r1 + py * w1) +
        "L" + f(ux * r1 - px * w1) + " " + f(uy * r1 - py * w1) +
        "L" + f(ux * r0 - px * w0) + " " + f(uy * r0 - py * w0) + "Z";
    }
    sparkCache = '<svg class="cm-spark-svg" viewBox="-50 -50 100 100" aria-hidden="true" focusable="false">' +
      '<path d="' + d + '" fill="currentColor" stroke="currentColor" stroke-width="3" stroke-linejoin="round"/>' +
      '<circle r="9" fill="currentColor"/></svg>';
    return sparkCache;
  }
  function mountSparks(root) {
    var nodes = (root || doc).querySelectorAll("[data-cm-spark]");
    for (var i = 0; i < nodes.length; i++) {
      if (!nodes[i].querySelector(".cm-spark-svg")) nodes[i].innerHTML = sparkSVG();
      nodes[i].classList.add("cm-spark");
    }
  }

  // ------------------------------------------------------------------ Transcript
  function Transcript(host, opts) {
    opts = opts || {};
    this._sel = host || "#cm-transcript";
    this.host = null;
    this.clip = null;
    this.card = null;
    this.body = null;
    this.p = null;
    this.text = "";
    this.label = opts.label || "Hearing you";
    this._timer = 0;
  }
  Transcript.prototype._ensure = function () {
    if (this.host && this.host.isConnected) return true;
    this.host = resolve(this._sel);
    if (!this.host) return false;
    this.host.classList.add("cm-transcript");
    this.clip = this.host.querySelector(".cm-transcript-clip");
    if (!this.clip) { this.clip = el("div", "cm-transcript-clip"); this.host.appendChild(this.clip); }
    this.card = null;
    return true;
  };
  Transcript.prototype._newCard = function () {
    if (this.card) remove(this.card);
    var card = el("div", "cm-transcript-card");
    var label = el("div", "cm-transcript-label");
    label.appendChild(el("span", "cm-rec-dot"));
    label.appendChild(el("span", "", this.label));
    var p = el("p", "cm-transcript-text");
    var body = el("span", "cm-tx-body");
    p.appendChild(body);
    card.appendChild(label);
    card.appendChild(p);
    this.clip.appendChild(card);
    this.card = card; this.p = p; this.body = body; this.text = "";
    void card.offsetWidth; // commit the start state so the entrance transitions
    card.classList.add("is-in");
  };
  Transcript.prototype.pushInterim = function (text, opts) {
    if (!this._ensure()) return;
    text = text == null ? "" : String(text).trim();
    if (!text) return;
    clearTimeout(this._timer);
    if (!this.card || this.card.classList.contains("is-leaving")) this._newCard();
    this.host.classList.add("is-open");
    this.text = streamInto(this.body, this.text, text, !reduced());
    this.card.classList.toggle("is-placeholder", PLACEHOLDER.test(text) && text.length < 24);
    setLang(this.p, text, opts && opts.lang);
    this.card.classList.toggle("is-overflowing", this.p.scrollHeight > this.p.clientHeight + 2);
    emit("cm:activity");
  };
  Transcript.prototype.commitAndDismiss = function (opts) {
    var self = this;
    var delay = opts && typeof opts.delayMs === "number" ? opts.delayMs : 400;
    return new Promise(function (res) {
      if (!self._ensure() || !self.card) return res();
      clearTimeout(self._timer);
      var card = self.card;
      self._timer = setTimeout(function () {
        if (card !== self.card) return res();
        card.classList.add("is-leaving");
        card.classList.remove("is-in");
        self.host.classList.remove("is-open");
        afterTransition(self.host, "grid-template-rows", function () {
          remove(card); // DOM cleanup: raw speech-to-text never lingers
          if (self.card === card) { self.card = null; self.body = null; self.p = null; self.text = ""; }
          res();
        }, 520);
      }, Math.max(0, delay));
    });
  };
  Transcript.prototype.clear = function (opts) {
    if (opts && opts.immediate) {
      clearTimeout(this._timer);
      if (!this._ensure()) return Promise.resolve();
      remove(this.card);
      this.card = null; this.text = "";
      this.host.classList.remove("is-open");
      return Promise.resolve();
    }
    return this.commitAndDismiss({ delayMs: 0 });
  };

  // ------------------------------------------------------------------ Call captions
  function Captions(host, opts) {
    opts = opts || {};
    this._sel = host || "#call-caption";
    this.host = null;
    this.max = opts.maxEntries || 2;
    this.entries = [];
    this.labels = { farmer: "You", assistant: "KisanLog" };
    if (opts.labels) this.setLabels(opts.labels);
  }
  Captions.prototype.setLabels = function (l) {
    if (l && l.farmer) this.labels.farmer = l.farmer;
    if (l && l.assistant) this.labels.assistant = l.assistant;
  };
  Captions.prototype._ensure = function () {
    if (this.host && this.host.isConnected) return true;
    this.host = resolve(this._sel);
    if (!this.host) return false;
    this.host.classList.add("cm-captions");
    this.host.textContent = "";
    this.entries = [];
    return true;
  };
  Captions.prototype.push = function (text, opts) {
    if (!this._ensure()) return;
    opts = opts || {};
    text = text == null ? "" : String(text);
    if (!text.trim()) { this.clear(); return; }
    var speaker = opts.speaker || (opts.farmer ? "farmer" : "assistant");
    var cur = this.entries[this.entries.length - 1];
    if (cur && !opts.newTurn && cur.speaker === speaker) {
      cur.text = streamInto(cur.body, cur.text, text, !reduced());
      setLang(cur.p, text, opts.lang);
      return;
    }
    this._add(speaker, text, opts.lang);
  };
  Captions.prototype._add = function (speaker, text, lang) {
    var host = this.host;
    var kids = Array.prototype.slice.call(host.children);
    var tops = kids.map(function (k) { return k.getBoundingClientRect().top; });

    var wrap = el("div", "cm-cap cm-cap-" + speaker);
    var inner = el("div", "cm-cap-inner is-entering");
    inner.appendChild(el("span", "cm-cap-label", this.labels[speaker] || ""));
    var p = el("p", "cm-cap-text");
    var body = el("span", "cm-cap-body");
    p.appendChild(body);
    inner.appendChild(p);
    wrap.appendChild(inner);
    host.appendChild(wrap);
    var entry = { speaker: speaker, text: "", el: wrap, inner: inner, body: body, p: p };
    entry.text = streamInto(body, "", text, false);
    setLang(p, text, lang);

    for (var i = 0; i < this.entries.length; i++) this.entries[i].inner.classList.add("is-past");
    this.entries.push(entry);
    while (this.entries.length > this.max) this._retire(this.entries.shift());

    if (!reduced()) { // FLIP: older lines glide up instead of jumping
      kids.forEach(function (k, idx) {
        var dy = tops[idx] - k.getBoundingClientRect().top;
        if (Math.abs(dy) < 1) return;
        k.style.transition = "none";
        k.style.transform = "translateY(" + dy + "px)";
      });
      void host.offsetWidth;
      kids.forEach(function (k) {
        if (!k.style.transform) return;
        k.style.transition = "transform 420ms " + EASE;
        k.style.transform = "";
      });
    }
    void inner.offsetWidth;
    inner.classList.remove("is-entering");
  };
  Captions.prototype._retire = function (entry) {
    entry.el.setAttribute("aria-hidden", "true");
    entry.inner.classList.remove("is-past");
    entry.inner.classList.add("is-leaving");
    afterTransition(entry.inner, "opacity", function () { remove(entry.el); }, 480);
  };
  Captions.prototype.clear = function () {
    if (!this._ensure()) return;
    while (this.entries.length) this._retire(this.entries.shift());
  };

  // ------------------------------------------------------------------ Waveform
  /** Drives .wave-bar children from a Web Audio AnalyserNode; organic sine fallback when silent/absent. */
  function Waveform(bars, opts) {
    opts = opts || {};
    this.el = resolve(bars);
    this.interval = opts.intervalMs || 60;
    this.analyser = null;
    this.data = null;
    this.levels = [];
    this.level = 0;
    this.running = false;
    this._raf = 0;
    this._last = 0;
    this._silentMs = 0;
  }
  Waveform.prototype.start = function (analyser) {
    if (!this.el) return this;
    this.stop();
    this.analyser = analyser || null;
    this.data = this.analyser ? new Uint8Array(this.analyser.frequencyBinCount) : null;
    this.levels = [];
    this._silentMs = 0;
    this._t0 = now();
    this.running = true;
    var self = this;
    function tick(t) {
      if (!self.running) return;
      if (t - self._last >= self.interval) { self._last = t; self._update(t); }
      self._raf = requestAnimationFrame(tick);
    }
    this._raf = requestAnimationFrame(tick);
    return this;
  };
  Waveform.prototype._update = function (t) {
    var bars = this.el.children, n = bars.length;
    if (!n) return;
    var vals = [], peak = 0, synth = !this.analyser, i;
    if (this.analyser) {
      this.analyser.getByteFrequencyData(this.data);
      var len = this.data.length;
      var usable = Math.min(len - 1, Math.max(n, Math.round(len * 0.18))); // ~voice band
      for (i = 0; i < n; i++) {
        var a = 1 + Math.floor((i * usable) / n), b = 1 + Math.floor(((i + 1) * usable) / n), sum = 0, c = 0;
        for (var k = a; k < Math.max(b, a + 1) && k < len; k++) { sum += this.data[k]; c++; }
        var v = Math.max(0, Math.min(1, ((c ? sum / c : 0) - 40) / 150));
        vals.push(v);
        if (v > peak) peak = v;
      }
      this._silentMs = peak < 0.04 ? this._silentMs + this.interval : 0;
      if (this._silentMs > 700) synth = true;
    }
    if (synth) {
      var s = (t - this._t0) / 1000;
      for (i = 0; i < n; i++) {
        vals[i] = reduced() ? 0.35 : 0.32 + 0.22 * Math.sin(s * 5.2 + i * 0.8) + 0.12 * Math.sin(s * 11.3 + i * 1.7);
      }
      peak = reduced() ? 0.2 : 0.25 + 0.15 * Math.sin(s * 4.1);
    }
    for (i = 0; i < n; i++) {
      var shape = 0.65 + 0.35 * Math.sin((Math.PI * (i + 0.5)) / n); // taller centre bars
      var target = Math.max(0, Math.min(1, vals[i] * shape * (synth ? 1 : 1.25)));
      var prev = this.levels[i] || 0;
      var next = prev + (target - prev) * 0.45;
      this.levels[i] = next;
      bars[i].style.transform = "scaleY(" + (0.18 + 0.82 * next).toFixed(3) + ")";
    }
    this.level = peak;
    this.el.classList.toggle("is-synth", synth);
  };
  Waveform.prototype.stop = function () {
    this.running = false;
    if (this._raf) cancelAnimationFrame(this._raf);
    this._raf = 0;
    this.level = 0;
    if (this.el) for (var i = 0; i < this.el.children.length; i++) this.el.children[i].style.transform = "";
    return this;
  };

  // ------------------------------------------------------------------ Composer
  function Composer(form, opts) {
    opts = opts || {};
    this.form = resolve(form);
    this.ok = !!this.form;
    if (!this.ok) return;
    var f = this.form;
    this.input = resolve(opts.input || "textarea", f);
    this.voiceBtn = f.querySelector(".cm-voice");
    this.sendBtn = f.querySelector(".cm-send");
    this.mic = resolve(opts.mic || ".cm-mic", f);
    this.timerEl = f.querySelector(".cm-rec-timer");
    this.minH = opts.minHeight || 44;
    this.maxH = opts.maxHeight || 140;
    this.enterToSend = opts.enterToSend !== false;
    this.recording = false;
    this._hasText = null;
    this._h = 0;
    if (!this.input) { this.ok = false; return; }

    var m = doc.createElement("textarea");
    m.setAttribute("aria-hidden", "true");
    m.setAttribute("tabindex", "-1");
    m.readOnly = true;
    m.className = "cm-mirror";
    m.style.cssText = "position:absolute;top:0;left:-9999px;height:0;min-height:0;max-height:none;visibility:hidden;overflow:hidden;pointer-events:none;resize:none;transition:none;";
    doc.body.appendChild(m);
    this.mirror = m;

    var self = this;
    this.input.style.height = this.minH + "px";
    this.input.addEventListener("input", function () { self.sync(); });
    this.input.addEventListener("keydown", function (e) {
      if (!self.enterToSend || e.key !== "Enter" || e.shiftKey || e.isComposing || e.keyCode === 229) return;
      e.preventDefault();
      if (!/\S/.test(self.input.value)) return;
      if (typeof f.requestSubmit === "function") f.requestSubmit();
      else if (self.sendBtn) self.sendBtn.click();
    });
    f.addEventListener("submit", function () {
      // app.js clears the value inside its own submit handler; re-measure after it runs.
      requestAnimationFrame(function () { self.sync(); });
      setTimeout(function () { self.sync(); }, 60);
    });
    var rz = 0;
    global.addEventListener("resize", function () {
      cancelAnimationFrame(rz);
      rz = requestAnimationFrame(function () { self.sync(); });
    });

    // Recording mirrors KisanLog's own state classes, so app.js needs no new calls.
    this.dock = resolve(opts.recordingSource || ".composer-dock");
    var watch = function () {
      var on = !!((self.dock && self.dock.classList.contains("is-recording")) ||
        (self.mic && (self.mic.classList.contains("recording") || self.mic.classList.contains("starting"))));
      if (on !== self.recording) self.setRecording(on);
    };
    if (global.MutationObserver) {
      var mo = new MutationObserver(watch);
      if (this.dock) mo.observe(this.dock, { attributes: true, attributeFilter: ["class"] });
      if (this.mic) mo.observe(this.mic, { attributes: true, attributeFilter: ["class"] });
    }
    this.sync();
  }
  Composer.prototype._measure = function () {
    var cs = global.getComputedStyle(this.input), m = this.mirror;
    var props = ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "paddingTop", "paddingBottom",
      "paddingLeft", "paddingRight", "borderTopWidth", "borderBottomWidth", "boxSizing", "wordBreak", "whiteSpace", "tabSize"];
    for (var i = 0; i < props.length; i++) m.style[props[i]] = cs[props[i]];
    m.style.width = this.input.offsetWidth + "px";
    m.value = this.input.value;
    return m.scrollHeight;
  };
  Composer.prototype.sync = function () {
    if (!this.ok) return;
    var h = this._measure();
    var target = Math.max(this.minH, Math.min(this.maxH, h));
    if (target !== this._h) { this.input.style.height = target + "px"; this._h = target; }
    this.input.style.overflowY = h > this.maxH ? "auto" : "hidden";
    this.form.classList.toggle("is-multiline", h > this.minH + 6);
    var has = /\S/.test(this.input.value);
    if (has !== this._hasText) {
      this._hasText = has;
      this.form.classList.toggle("has-text", has);
      if (this.sendBtn) { this.sendBtn.tabIndex = has ? 0 : -1; this.sendBtn.setAttribute("aria-hidden", String(!has)); }
      if (this.voiceBtn) { this.voiceBtn.tabIndex = has ? -1 : 0; this.voiceBtn.setAttribute("aria-hidden", String(has)); }
      if (has) emit("cm:activity");
    }
  };
  Composer.prototype.setRecording = function (on) {
    if (!this.ok) return;
    on = !!on;
    this.recording = on;
    this.form.classList.toggle("is-recording", on);
    var cancel = this.form.querySelector(".cm-rec-cancel");
    if (cancel) cancel.tabIndex = on ? 0 : -1;
    clearInterval(this._tick);
    if (on) {
      var t0 = now(), self = this;
      var paint = function () {
        if (!self.timerEl) return;
        var s = Math.floor((now() - t0) / 1000);
        self.timerEl.textContent = Math.floor(s / 60) + ":" + ("0" + (s % 60)).slice(-2);
      };
      paint();
      this._tick = setInterval(paint, 250);
      emit("cm:activity");
    } else if (this.timerEl) {
      var tEl = this.timerEl;
      setTimeout(function () { tEl.textContent = "0:00"; }, 260);
    }
  };
  Composer.prototype.toggleTray = function (force) {
    var btn = doc.querySelector("[data-cm-tray-toggle]");
    var tray = btn ? doc.getElementById(btn.getAttribute("aria-controls")) : doc.querySelector(".cm-tray");
    if (!tray) return;
    var open = typeof force === "boolean" ? force : tray.getAttribute("data-open") === "false";
    tray.setAttribute("data-open", String(open));
    if (btn) btn.setAttribute("aria-expanded", String(open));
  };

  // ------------------------------------------------------------------ Call orb
  function CallOrb(node) { this._sel = node || "#call-orb"; }
  CallOrb.prototype._el = function () { return resolve(this._sel); };
  CallOrb.prototype.setState = function (s) {
    var o = this._el();
    if (!o) return;
    o.setAttribute("data-state", s);
    var core = o.querySelector(".orb-core"), ring = o.querySelector(".orb-ring-a");
    if (core) core.style.transform = "";
    if (ring) ring.style.transform = "";
  };
  /** Same mapping KisanLog app.js uses: scale 1.00 -> 1.14 with the voice. */
  CallOrb.prototype.setLevel = function (v) {
    var o = this._el();
    if (!o || o.getAttribute("data-state") !== "listening") return;
    var scale = 1 + Math.min(0.14, Math.max(0, v) * 0.25);
    var core = o.querySelector(".orb-core"), ring = o.querySelector(".orb-ring-a");
    if (core) core.style.transform = "scale(" + scale.toFixed(3) + ")";
    if (ring) ring.style.transform = "scale(" + (scale + 0.12).toFixed(3) + ")";
  };

  // ------------------------------------------------------------------ Greeting
  var GREET = {
    en: ["Good morning", "Good afternoon", "Good evening"],
    hi: ["सुप्रभात", "नमस्ते", "शुभ संध्या"]
  };
  function Greeting(node, opts) {
    opts = opts || {};
    this.el = resolve(node);
    this.gone = false;
    if (!this.el) return;
    var hr = new Date().getHours(), idx = hr < 12 ? 0 : hr < 17 ? 1 : 2;
    var slots = this.el.querySelectorAll("[data-cm-greeting-time]");
    for (var i = 0; i < slots.length; i++) {
      var lang = (slots[i].getAttribute("lang") || "en").slice(0, 2);
      slots[i].textContent = (GREET[lang] || GREET.en)[idx];
    }
    this.stream = resolve(opts.stream || "#chat-messages");
    this.trigger = opts.dismissOn || ".msg-farmer";
    var self = this;
    if (this.stream && this.stream.querySelector(this.trigger)) this._hideNow();
    if (this.stream && global.MutationObserver) {
      new MutationObserver(function () {
        var has = !!self.stream.querySelector(self.trigger);
        if (has && !self.gone) self.dismiss();
        else if (!has && self.gone && !self.stream.children.length) self.show(); // "New report" emptied chat
      }).observe(this.stream, { childList: true });
    }
  }
  Greeting.prototype._hideNow = function () {
    if (!this.el) return;
    this.gone = true;
    this.el.classList.add("is-leaving");
    this.el.hidden = true;
  };
  Greeting.prototype.dismiss = function () {
    if (!this.el || this.gone) return;
    this.gone = true;
    var node = this.el, self = this;
    node.classList.add("is-leaving");
    afterTransition(node, "grid-template-rows", function () { if (self.gone) node.hidden = true; }, 700);
  };
  Greeting.prototype.show = function () {
    if (!this.el || !this.gone) return;
    this.gone = false;
    this.el.hidden = false;
    void this.el.offsetWidth;
    this.el.classList.remove("is-leaving");
  };

  // ------------------------------------------------------------------ Tab bar (optional)
  function Tabbar(node) {
    this.el = resolve(node);
    if (!this.el) return;
    this.tabs = Array.prototype.slice.call(this.el.querySelectorAll("[data-cm-tab]"));
    var self = this;
    this.tabs.forEach(function (tab, i) {
      tab.addEventListener("click", function (e) {
        var target = tab.getAttribute("data-cm-click");
        if (target) { e.preventDefault(); var t = resolve(target); if (t) t.click(); }
        else self.select(i);
      });
    });
    var sync = function () {
      var b = doc.body.classList;
      for (var i = 0; i < self.tabs.length; i++) {
        if (b.contains("in-" + self.tabs[i].getAttribute("data-cm-tab"))) { self.select(i); return; }
      }
    };
    if (global.MutationObserver) new MutationObserver(sync).observe(doc.body, { attributes: true, attributeFilter: ["class"] });
    sync();
  }
  Tabbar.prototype.select = function (i) {
    if (!this.el) return;
    this.el.style.setProperty("--cm-tab-i", String(i));
    this.tabs.forEach(function (t, j) { if (j === i) t.setAttribute("aria-current", "page"); else t.removeAttribute("aria-current"); });
  };

  // ------------------------------------------------------------------ Theme
  var THEME_KEY = "cm-theme";
  function setTheme(t) {
    t = t === "dark" ? "dark" : "light";
    doc.documentElement.setAttribute("data-theme", t);
    try { global.localStorage.setItem(THEME_KEY, t); } catch (e) { /* private mode */ }
    var meta = doc.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", t === "dark" ? "#141413" : "#FAF7F0");
    var btns = doc.querySelectorAll("[data-cm-theme-toggle]");
    for (var i = 0; i < btns.length; i++) btns[i].setAttribute("aria-pressed", String(t === "dark"));
    return t;
  }
  function getTheme() { return doc.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light"; }
  function toggleTheme() { return setTheme(getTheme() === "dark" ? "light" : "dark"); }

  // ------------------------------------------------------------------ Events + init
  var listeners = {};
  function emit(name) { (listeners[name] || []).forEach(function (fn) { try { fn(); } catch (e) { /* ignore */ } }); }
  function on(name, fn) { (listeners[name] = listeners[name] || []).push(fn); }

  var api = {
    version: "1.0.0",
    Transcript: Transcript, Captions: Captions, Waveform: Waveform, Composer: Composer,
    CallOrb: CallOrb, Greeting: Greeting, Tabbar: Tabbar,
    sparkSVG: sparkSVG, mountSparks: mountSparks,
    setTheme: setTheme, getTheme: getTheme, toggleTheme: toggleTheme,
    on: on, reducedMotion: reduced,
    transcript: new Transcript("#cm-transcript"),
    captions: new Captions("#call-caption"),
    callOrb: new CallOrb("#call-orb"),
    composer: { ok: false, sync: function () {}, setRecording: function () {}, toggleTray: function () {} },
    greeting: { dismiss: function () {}, show: function () {} },
    tabbar: null,
    _inited: false,
    init: function (o) {
      o = o || {};
      if (api._inited) return api;
      api._inited = true;
      var saved = null;
      try { saved = global.localStorage.getItem(THEME_KEY); } catch (e) { saved = null; }
      if (saved || o.theme) setTheme(saved || o.theme);
      mountSparks();
      if (o.transcript) api.transcript = new Transcript(o.transcript, { label: o.transcriptLabel });
      else if (o.transcriptLabel) api.transcript.label = o.transcriptLabel;
      if (o.captions || o.captionLabels) api.captions = new Captions(o.captions || "#call-caption", { labels: o.captionLabels });
      if (o.orb) api.callOrb = new CallOrb(o.orb);
      var form = resolve(o.composer || "[data-cm-composer]");
      if (form) api.composer = new Composer(form, o);
      var g = resolve(o.greeting || "[data-cm-greeting]");
      if (g) api.greeting = new Greeting(g, { stream: o.stream, dismissOn: o.dismissOn });
      on("cm:activity", function () { api.greeting.dismiss(); });
      var tb = resolve(o.tabbar || "[data-cm-tabbar]");
      if (tb) api.tabbar = new Tabbar(tb);
      doc.addEventListener("click", function (e) {
        var t = e.target && e.target.closest ? e.target.closest("[data-cm-tray-toggle],[data-cm-theme-toggle]") : null;
        if (!t) return;
        if (t.hasAttribute("data-cm-tray-toggle")) api.composer.toggleTray();
        else toggleTheme();
      });
      var dock = form && form.closest ? form.closest(".composer-dock") : null;
      if (dock) dock.classList.add("cm-dock");
      return api;
    }
  };
  global.ClaudeMotion = api;

  function autoInit() { if (!global.CLAUDE_MOTION_MANUAL) api.init(global.CLAUDE_MOTION_OPTIONS || {}); }
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", autoInit);
  else autoInit();
})(window);
