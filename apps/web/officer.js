(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const DEMO = new URLSearchParams(location.search).get("demo") === "1";
  const FLAG_KEY = "kisanlog-officer"; // value = expiry in ms; mirrors the 8 h cookie, so we never probe with a 401
  const SESSION_MS = 8 * 60 * 60 * 1000;
  const THEME_KEY = "cm-theme"; // same key as the farmer app
  const FIELDS = [
    ["sowing_date", "Sowing date"],
    ["growth_stage", "Growth stage"],
    ["symptom", "Symptom"],
    ["area_affected", "Area"],
    ["since_when", "Since"],
  ];
  const SVGNS = "http://www.w3.org/2000/svg";
  const EYE = "M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12Zm10-3a3 3 0 1 0 0 6 3 3 0 0 0 0-6Z";
  const EYE_OFF = "M3 3l18 18M10.6 6.7A10 10 0 0 1 12 6.5c6.4 0 10 5.5 10 5.5a17 17 0 0 1-3.2 3.7M6.6 8.1A17 17 0 0 0 2 12s3.6 6.5 10 6.5c1.6 0 3-.3 4.3-.9M9.9 10a3 3 0 0 0 4.1 4.1";
  const reduced = () => !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  let timer = null;
  let known = null;
  let flaggedOnly = false;
  let shown = false;
  let toastT = 0;

  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text !== undefined) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  };
  const svgPath = (d, size = 20) => {
    const s = document.createElementNS(SVGNS, "svg");
    s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("width", size); s.setAttribute("height", size);
    s.setAttribute("fill", "none"); s.setAttribute("stroke", "currentColor"); s.setAttribute("stroke-width", "1.8");
    s.setAttribute("stroke-linecap", "round"); s.setAttribute("stroke-linejoin", "round"); s.setAttribute("aria-hidden", "true");
    const p = document.createElementNS(SVGNS, "path"); p.setAttribute("d", d); s.appendChild(p);
    return s;
  };
  const wait = (ms) => new Promise((r) => setTimeout(r, reduced() ? 0 : ms));

  /* ---------- toast ---------- */
  function toast(msg) {
    const t = $("toast");
    t.textContent = msg; t.hidden = false;
    void t.offsetWidth;
    t.classList.add("is-in");
    clearTimeout(toastT);
    toastT = setTimeout(() => { t.classList.remove("is-in"); setTimeout(() => { t.hidden = true; }, 220); }, 3200);
  }

  /* ---------- theme (shares cm-theme with the farmer app) ---------- */
  function applyTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    try { localStorage.setItem(THEME_KEY, t); } catch { /* storage blocked */ }
    const m = document.querySelector('meta[name="theme-color"]');
    if (m) m.setAttribute("content", t === "dark" ? "#141413" : "#FAF7F0");
    $("theme-toggle").setAttribute("aria-pressed", String(t === "dark"));
    $("theme-toggle").setAttribute("aria-label", t === "dark" ? "Switch to light mode" : "Switch to dark mode");
  }
  (function initTheme() {
    let t = null;
    try { t = localStorage.getItem(THEME_KEY); } catch { /* storage blocked */ }
    applyTheme(t === "dark" ? "dark" : "light");
    $("theme-toggle").addEventListener("click", () => applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark"));
  })();

  /* ---------- session flag (no pre-auth GET /api/reports) ---------- */
  const hasSession = () => { try { return Number(localStorage.getItem(FLAG_KEY)) > Date.now(); } catch { return false; } };
  const markSession = () => { try { localStorage.setItem(FLAG_KEY, String(Date.now() + SESSION_MS)); } catch { /* storage blocked */ } };
  const clearSession = () => { try { localStorage.removeItem(FLAG_KEY); } catch { /* storage blocked */ } };

  /* ---------- show / hide ---------- */
  function show(signedIn) {
    const wrap = $("login-wrap");
    $("op-topbar").hidden = !signedIn; // signed out: only the login card and its Back to home link
    if (signedIn) {
      wrap.classList.remove("is-open", "is-leaving"); wrap.hidden = true;
      if (!shown) { $("dashboard").hidden = false; $("dashboard").classList.add("op-enter"); shown = true; }
      return;
    }
    shown = false;
    clearInterval(timer); timer = null; known = null;
    $("dashboard").hidden = true; $("dashboard").classList.remove("op-enter");
    $("list").replaceChildren();
    wrap.hidden = false; wrap.classList.remove("is-leaving");
    requestAnimationFrame(() => requestAnimationFrame(() => { wrap.classList.add("is-open"); }));
    setTimeout(() => $("password").focus({ preventScroll: true }), reduced() ? 0 : 300);
  }

  /* ---------- tabs: Constellation | Queue ---------- */
  function setTab(tab) {
    const q = tab === "queue";
    $("tabs").dataset.tab = q ? "queue" : "map";
    $("tab-map").setAttribute("aria-selected", String(!q));
    $("tab-queue").setAttribute("aria-selected", String(q));
    $("panel-map").hidden = q;
    $("panel-queue").hidden = !q;
    history.replaceState(null, "", location.pathname + location.search + (q ? "#queue" : ""));
  }
  $("tab-map").addEventListener("click", () => setTab("map"));
  $("tab-queue").addEventListener("click", () => setTab("queue"));

  /* ---------- queue ---------- */
  const val = (rep, key) => (!rep[key] || rep[key].missing ? "" : rep[key].display || String(rep[key].value ?? ""));
  const blockTag = (b) => { const m = /^SYN-BLOCK-([A-Z0-9]+)$/i.exec(b || ""); return m ? "Block " + m[1].toUpperCase() : (b || ""); };
  function age(iso) {
    const m = Math.max(1, Math.round((Date.now() - (Date.parse(iso) || Date.now())) / 60000));
    return m < 60 ? m + "m ago" : m < 2880 ? Math.round(m / 60) + "h ago" : Math.round(m / 1440) + "d ago";
  }
  function buildCard(rep, isFlagged, inCluster, idx) {
    const card = el("article", undefined, "op-card" + (isFlagged ? " is-flagged" : ""));
    card.dataset.flagged = String(isFlagged);
    const bodyId = "op-body-" + idx;
    const sev = isFlagged ? "Flagged" : "Not rated";
    const head = el("button", undefined, "op-card-head");
    head.type = "button"; head.setAttribute("aria-expanded", "false"); head.setAttribute("aria-controls", bodyId);
    const line = [val(rep, "crop") || "Crop not said", blockTag(rep.block), sev, age(rep.createdAt)].filter(Boolean).join(" · ");
    const chev = svgPath("M6 9l6 6 6-6", 18); chev.classList.add("op-chev");
    head.append(el("span", undefined, "op-dot"), el("span", line, "op-card-line"), chev);
    const body = el("div", undefined, "op-card-body"); body.id = bodyId;
    const inner = el("div", undefined, "op-card-inner");
    const dl = el("dl", undefined, "op-fields");
    dl.append(...[["Farmer", rep.farmerRef || ""]].concat(FIELDS.map(([k, label]) => [label, val(rep, k)]))
      .filter(([, v]) => v).map(([label, v]) => { const w = el("div"); w.append(el("dt", label), el("dd", v)); return w; }));
    inner.append(dl);
    const matched = (rep.escalation && rep.escalation.matchedRules) || [];
    if (inCluster) inner.append(el("p", "Part of a block outbreak cluster", "op-note"));
    if (isFlagged && (matched.length || (rep.escalation && rep.escalation.farmerMessage))) {
      const ids = matched.map((r) => r.ruleId + (r.sourceIds && r.sourceIds.length ? " (" + r.sourceIds.join(", ") + ")" : "")).join(" · ");
      inner.append(el("p", ids ? "Escalation triggers: " + ids : rep.escalation.farmerMessage, "op-note"));
    }
    const map = el("button", "Show on map", "op-link"); map.type = "button";
    map.addEventListener("click", () => { setTab("map"); if (window.OfficerDashboard) window.OfficerDashboard.open(rep.reportId || rep.id || rep.farmerRef); });
    inner.append(map);
    body.append(inner);
    head.addEventListener("click", () => { const o = head.getAttribute("aria-expanded") !== "true"; head.setAttribute("aria-expanded", String(o)); card.classList.toggle("is-open", o); });
    card.append(head, body);
    return card;
  }
  function filter() {
    const q = $("search").value.trim().toLowerCase();
    let visible = 0;
    for (const card of $("list").querySelectorAll(".op-card")) {
      const ok = (!q || card.textContent.toLowerCase().includes(q)) && (!flaggedOnly || card.dataset.flagged === "true");
      card.hidden = !ok; if (ok) visible += 1;
    }
    const e = $("list").querySelector(".op-empty");
    if (e) e.hidden = visible > 0;
  }
  function renderQueue(reports, clusters) {
    const flagged = reports.filter((r) => r.escalation && r.escalation.flagged);
    const inCluster = new Set(clusters.flatMap((c) => c.reportIds || []));
    const ordered = [...flagged, ...reports.filter((r) => !flagged.includes(r))];
    const nodes = ordered.map((rep, i) => buildCard(rep, flagged.includes(rep), inCluster.has(rep.reportId), i));
    const empty = el("p", reports.length ? "No reports match your filter." : "No field reports yet. New voice logs appear here as farmers send them.", "op-empty");
    empty.hidden = ordered.length > 0;
    nodes.push(empty);
    $("list").replaceChildren(...nodes);
    $("queue-count").textContent = reports.length + (reports.length === 1 ? " report" : " reports") + " · " + flagged.length + " flagged";
    filter();
  }

  function ping(count) {
    const text = count + " new report" + (count > 1 ? "s" : "") + " flagged for review";
    $("ping").textContent = text; $("ping").hidden = false;
    if ("Notification" in window && Notification.permission === "granted") new Notification("KisanLog alert", { body: text });
  }

  async function load() {
    if (!hasSession()) { show(false); return false; }
    let resp, cResp = null;
    try {
      [resp, cResp] = await Promise.all([fetch("/api/reports", { cache: "no-store" }), fetch("/api/clusters", { cache: "no-store" }).catch(() => null)]);
    } catch { resp = null; }
    if (resp && resp.status === 401) { clearSession(); show(false); return false; }
    if (!resp || !resp.ok) { $("status").textContent = "Cannot reach the server. Retrying…"; return false; }
    const reports = await resp.json();
    let clusters = [];
    if (cResp && cResp.ok) { const c = await cResp.json(); if (Array.isArray(c)) clusters = c; }
    if (!reports.length) clusters = []; // one source of truth: no reports, no clusters
    show(true);
    const flagged = reports.filter((r) => r.escalation && r.escalation.flagged);
    const keys = flagged.map((r) => r.reportId || r.id || r.sessionId || r.farmerRef);
    const fresh = known ? keys.filter((k) => !known.has(k)).length : 0;
    known = new Set([...(known || []), ...keys]);
    if (fresh && !seeding) ping(fresh);
    $("status").textContent = "Updated " + new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    if (window.OfficerDashboard) window.OfficerDashboard.setLogs(reports, { clusters });
    renderQueue(reports, clusters);
    paintBadge(reports);

    return true;
  }
  async function start() { if ((await load()) && !timer) timer = setInterval(load, 10000); }

  /* ---------- sign-in sheet ---------- */
  function officerLoginMessage(status) {
    if (status === 503) return "Officer sign-in is unavailable right now.";
    if (status === 401) return "गलत पासवर्ड · Wrong password";
    if (status === 429) return "Too many tries. Please wait 5 minutes.";
    return "Sign-in failed. Please try again.";
  }
  const setSubmit = (s) => { $("ks-submit").dataset.state = s; $("ks-submit").disabled = s !== "idle"; };
  function showError(msg) {
    const f = $("password").closest(".ks-field");
    $("login-error").textContent = msg;
    $("password").setAttribute("aria-invalid", "true");
    f.classList.remove("is-error"); void f.offsetWidth; f.classList.add("is-error");
  }
  function clearError() { $("login-error").textContent = ""; $("password").removeAttribute("aria-invalid"); $("password").closest(".ks-field").classList.remove("is-error"); }
  $("password").addEventListener("input", clearError);

  // Judged demo: the server shares the password only when OFFICER_SHOW_PASSWORD=1 is set.
  fetch("/api/officer/demo-hint")
    .then((r) => (r.ok ? r.json() : null))
    .then((d) => {
      if (!d || typeof d.password !== "string" || !d.password) return;
      $("login-hint-pw").textContent = d.password;
      $("login-hint").hidden = false;
      $("login-hint-use").addEventListener("click", () => {
        $("password").value = d.password;
        clearError();
        $("password").focus({ preventScroll: true });
      });
    })
    .catch(() => { /* no hint: normal sign-in */ });

  $("ks-pw-toggle").addEventListener("click", (e) => {
    const on = $("password").type === "password";
    $("password").type = on ? "text" : "password";
    e.currentTarget.setAttribute("aria-pressed", String(on));
    e.currentTarget.setAttribute("aria-label", on ? "Hide password" : "Show password");
    e.currentTarget.replaceChildren(svgPath(on ? EYE_OFF : EYE, 20));
  });
  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    clearError();
    const pw = $("password").value;
    if (!pw) return showError("पासवर्ड लिखें · Please enter the password");
    setSubmit("loading");
    let resp = null;
    try {
      resp = await fetch("/api/officer/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: pw }) });
    } catch { setSubmit("idle"); return showError("इंटरनेट नहीं है · No connection"); }
    $("password").value = "";
    if (!resp.ok) { setSubmit("idle"); return showError(officerLoginMessage(resp.status)); }
    markSession();
    setSubmit("success");
    await wait(260); // check mark draws for 240 ms
    $("login-wrap").classList.add("is-leaving");
    await wait(200);
    setSubmit("idle");
    await start();
  });
  $("logout").addEventListener("click", async () => {
    try { await fetch("/api/officer/logout", { method: "POST" }); } catch { /* offline: still drop local state */ }
    clearSession(); show(false);
  });

  /* ---------- alerts ---------- */
  function paintAlerts() {
    const on = "Notification" in window && Notification.permission === "granted";
    $("enable-alerts").textContent = on ? "Alerts on" : "Turn on alerts";
    $("enable-alerts").setAttribute("aria-pressed", String(on));
    $("enable-alerts").classList.toggle("is-on", on);
  }
  $("enable-alerts").addEventListener("click", async () => {
    if (!("Notification" in window)) return toast("This browser cannot show alerts.");
    if (Notification.permission === "granted") return toast("Alerts are on for this browser.");
    if (Notification.permission === "denied") return toast("Alerts are blocked. Allow them in the browser's site settings.");
    toast("Choose Allow in your browser's prompt to get alerts.");
    const p = await Notification.requestPermission();
    paintAlerts();
    toast(p === "granted" ? "Alerts on. You will see new flagged reports here." : "Alerts not allowed.");
  });
  paintAlerts();

  /* ---------- search / filter ---------- */
  $("filter-flagged").addEventListener("click", () => {
    flaggedOnly = !flaggedOnly;
    $("filter-flagged").setAttribute("aria-pressed", String(flaggedOnly));
    filter();
  });
  $("search").addEventListener("input", filter);

  /* ---------- demo seeding ---------- */
  // Synthetic farmers go through the real pipeline (reset -> turn-text); nothing is faked client-side.
  // Runs automatically once per page load when a signed-in officer sees zero reports, and from the Seed button.
  const DEMO_FARMERS = [
    ["SYN-BLOCK-A", ["Mere dhan ke patte peele ho rahe hain, 2 acre mein, 1 hafte se", "Nahi, teen acre"]],
    ["SYN-BLOCK-A", ["Dhan mein patte peele pad gaye hain, 1 acre mein, 5 din se"]],
    ["SYN-BLOCK-A", ["Poore khet mein dhan ke patte peele ho gaye hain, 2 hafte se"]],
    ["SYN-BLOCK-B", ["Makka mein keede lag gaye hain, patton mein ched hain, 2 acre mein"]],
    ["SYN-BLOCK-B", ["Tamatar ke paudhe murjha rahe hain, aadha acre mein, 3 din se"]],
    ["SYN-BLOCK-C", ["Gehun ke patton par bhure dhabbe hain, 3 acre mein, 10 din se", "Nahi, chaar acre"]],
    ["SYN-BLOCK-C", ["Aloo ke patton par kaale dhabbe hain, 1 acre mein, 1 hafte se"]],
    ["SYN-BLOCK-C", ["Tamatar ke paudhe murjha rahe hain, 1 acre mein, 2 din se"]],
  ];
  // Held back on purpose: the second Block B pest log forms a NEW cluster live (ripple + KPI roll).
  const SIM_QUEUE = [
    ["SYN-BLOCK-B", ["Makke ke patte keede kha gaye, 1 acre mein, 4 din se"]],
    ["SYN-BLOCK-A", ["Dhan ke patte peele ho rahe hain, 1 acre mein, 3 din se"]],
    ["SYN-BLOCK-C", ["Gehun ke patton par bhure dhabbe hain, 2 acre mein, 2 din se"]],
  ];
  let simIdx = 0;
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  // Vercel can lose the in-memory session between requests: on 409 make ONE fresh session and replay that farmer's turns.
  async function runFarmer(block, turns) {
    for (let attempt = 0; attempt < 2; attempt += 1) {
      const r0 = await post("/api/session/reset", { lang: "hi-IN", block });
      if (!r0.ok) throw new Error(String(r0.status));
      const s = await r0.json();
      seeded.add(s.sessionId); saveSeeded();
      let lost = false;
      for (const text of turns) {
        const r = await post("/api/turn-text", { sessionId: s.sessionId, requestId: crypto.randomUUID(), text, lang: "hi-IN" });
        if (r.status === 409) { lost = true; break; }
        if (!r.ok) throw new Error(String(r.status));
      }
      if (!lost) return;
    }
    throw new Error("409");
  }
  function busy(btn, label, on) { btn.disabled = on; if (label) btn.textContent = label; }

  /* Demo badge: remember which sessions the seeder created (this browser only), so the badge shows
     exactly while a listed report came from it. Reports themselves always come from the server. */
  const SEEDED_KEY = "kisanlog-demo-sessions";
  const seeded = new Set((() => { try { const a = JSON.parse(localStorage.getItem(SEEDED_KEY) || "[]"); return Array.isArray(a) ? a : []; } catch { return []; } })());
  const saveSeeded = () => { try { localStorage.setItem(SEEDED_KEY, JSON.stringify([...seeded])); } catch { /* storage blocked */ } };
  let seeding = false;
  function paintBadge(reports) {
    if (!seeding) { // a session can exist before its report does, so only prune between runs
      const live = new Set(reports.map((r) => r.sessionId));
      let changed = false;
      for (const id of [...seeded]) if (!live.has(id)) { seeded.delete(id); changed = true; }
      if (changed) saveSeeded();
    }
    $("demo-badge").hidden = !reports.some((r) => seeded.has(r.sessionId));
  }
  async function seedDemo() {
    if (seeding) return;
    seeding = true;
    const btn = $("seed-demo-btn");
    busy(btn, null, true);
    let done = 0;
    try {
      for (const [block, turns] of DEMO_FARMERS) {
        btn.textContent = "Seeding " + (done + 1) + " of " + DEMO_FARMERS.length + "…";
        await runFarmer(block, turns); done += 1; await load();
      }
      seeding = false;
      await load();
      btn.textContent = "Demo reports seeded";
      setTimeout(() => busy(btn, "Seed demo reports", false), 2500);
    } catch {
      seeding = false;
      busy(btn, done ? "Seeded " + done + ", then failed · retry" : "Could not seed · retry", false);
    }
  }
  $("seed-demo-btn").addEventListener("click", () => void seedDemo());
  // Reset is always shown (plain text button beside Log out); it clears every report on this server.
  const resetBtn = $("reset-demo-btn");
  resetBtn.addEventListener("click", async () => {
    busy(resetBtn, null, true);
    try { const r = await post("/api/reports/reset", {}); if (!r.ok) throw new Error(String(r.status)); simIdx = 0; seeded.clear(); saveSeeded(); await load(); toast("Demo reports cleared."); } catch { toast("Could not reset. Try again."); }
    busy(resetBtn, null, false);
  });
  if (DEMO) {
    $("demo-bar").hidden = false;
    const simBtn = $("simulate-btn");
    simBtn.addEventListener("click", async () => {
      busy(simBtn, "Listening…", true);
      const [block, turns] = SIM_QUEUE[simIdx % SIM_QUEUE.length]; simIdx += 1;
      try { await runFarmer(block, turns); setTab("map"); await load(); } catch { toast("Could not add the log. Try again."); }
      busy(simBtn, "Simulate live farmer log", false);
    });
  }

  setTab(location.hash === "#queue" ? "queue" : "map");
  if (hasSession()) void start(); else show(false);
})();
