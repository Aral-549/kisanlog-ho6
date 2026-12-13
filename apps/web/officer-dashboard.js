/*! officer-dashboard.js — KisanLog (kisanlog-ho6) Officer "Outbreak Constellation".
   KisanLog edits (2026-12-13): no seed or simulated logs, clusters come from GET /api/clusters,
   severity is High only when the server flagged a report (else "Not rated"), trend uses real
   daily counts, no made-up waveform, correction diff comes from report.history.
   Zero dependencies, no innerHTML with log text, synthetic farmers only, observation/triage only (no treatment advice).
   API: window.OfficerDashboard.{mount, ingestLog, setLogs, fromReport, setGroupBy, setFilter, simulate, open, close, getState}
   Auto-mounts on any element with [data-officer-dashboard] (data-seed="false" to start empty). */
(function () {
  "use strict";
  var SVGNS = "http://www.w3.org/2000/svg";
  var HOUR = 3600e3, H48 = 48 * HOUR;
  var FACTORS = [["symptom", "Symptom"], ["crop", "Crop"], ["block", "Block / Village"], ["severity", "Severity"]];
  var FILTERS = [["all", "All"], ["outbreak", "Outbreak clusters"], ["high", "Flagged"], ["recent", "Last 48h"]];
  var SEV = ["High", "Unrated"];
  var VB = { w: 640, h: 470, cx: 320, cy: 235, rx: 172, ry: 142 };

  // KisanLog edit: the package's 10 seed logs and 4 scripted "live" logs were removed.
  // The officer view shows only reports the server returns (contracts/field-radar.md).

  var S = null;
  var reduced = function () { return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches); };

  /* ---------- tiny DOM helpers ---------- */
  function h(tag, a, kids) {
    var e = document.createElement(tag);
    if (a) for (var k in a) {
      if (a[k] == null) continue;
      if (k === "class") e.className = a[k];
      else if (k === "text") e.textContent = a[k];
      else if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), a[k]);
      else e.setAttribute(k, a[k]);
    }
    (kids || []).forEach(function (c) { if (c != null) e.appendChild(typeof c === "string" ? document.createTextNode(c) : c); });
    return e;
  }
  function s(tag, a, kids) {
    var e = document.createElementNS(SVGNS, tag);
    if (a) for (var k in a) { if (a[k] == null) continue; if (k === "class") e.setAttribute("class", a[k]); else if (k === "text") e.textContent = a[k]; else e.setAttribute(k, a[k]); }
    (kids || []).forEach(function (c) { if (c) e.appendChild(c); });
    return e;
  }
  function setT(el, x, y) { el.style.transform = "translate(" + x.toFixed(1) + "px," + y.toFixed(1) + "px)"; el._x = x; el._y = y; }
  function cls(el, name, on) { if (el) el.classList.toggle(name, !!on); }
  function ago(ts) { var m = Math.max(1, Math.round((Date.now() - ts) / 60000)); return m < 60 ? m + "m ago" : (m < 2880 ? Math.round(m / 60) + "h ago" : Math.round(m / 1440) + "d ago"); }
  function trunc(t, n) { t = String(t || ""); return t.length > n ? t.slice(0, n - 1) + "…" : t; }
  function hash(str) { var x = 2166136261; for (var i = 0; i < str.length; i++) { x ^= str.charCodeAt(i); x = Math.imul(x, 16777619); } return x >>> 0; }
  function cap(v) { v = String(v || "").trim(); return v ? v.charAt(0).toUpperCase() + v.slice(1).toLowerCase() : v; }

  /* ---------- data ---------- */
  // Own keyword table (not from a source): short group tags so the same symptom in different words lands in one hub.
  var TAGS = [
    ["Stem Borer", /borer|tana\s*ched|तना\s*छेद|stem/i],
    ["Leaf Curl", /curl|mud\s*(gay|rah)|मुड़|सिकुड़|sikud/i],
    ["Yellowing", /peel|pila|pile|yellow|पील|पीला/i],
    ["Wilt", /murjh|wilt|sukh|sookh|drooping|मुरझ|सूख/i],
    ["Pests", /keed|keet|kida|insect|pest|tiddi|locust|swarm|sundi|कीड़|कीट|इल्ली/i],
    ["Holes", /ched|chhed|hole|छेद/i],
    ["Spots", /dhabb|spot|धब्ब/i],
    ["Burn", /jhuls|burn|scorch|झुलस/i],
    ["Rot", /sad\s*(gay|rah|an)|rot|सड़/i]
  ];
  function tagSymptom(t) {
    t = String(t || ""); if (!t || t === "Unspecified") return "Other";
    for (var i = 0; i < TAGS.length; i++) if (TAGS[i][1].test(t)) return TAGS[i][0];
    t = t.trim().split(/\s+/).slice(0, 2).join(" "); return t.length > 12 ? t.slice(0, 11) + "…" : cap(t);
  }
  function hubText(key) {
    var m = /^SYN-BLOCK-([A-Z0-9]+)$/i.exec(String(key)); if (m) return "Block " + m[1].toUpperCase();
    if (key === "Unrated") return "Not rated"; if (key === "High") return "Flagged";
    return trunc(key, 12);
  }
  function normalize(raw) {
    var sev = cap(raw.severity); if (SEV.indexOf(sev) < 0) sev = "Unrated";
    var ts = raw.ts != null ? +raw.ts : (raw.hoursAgo != null ? Date.now() - raw.hoursAgo * HOUR : (Date.parse(raw.createdAt) || Date.now()));
    var farmer = raw.farmer || raw.farmerRef || "SYN-FARMER-000";
    return {
      id: String(raw.id || (farmer + "@" + ts)), farmer: farmer,
      district: raw.district || "", block: raw.block || "Unassigned", village: raw.village || raw.block || "",
      crop: raw.crop || "Unknown crop", symptomText: raw.symptom || "", symptom: tagSymptom(raw.symptom), severity: sev,
      acres: +raw.acres || 0, areaText: raw.areaText || "", ts: ts, transcript: raw.transcript || "", transcriptFromFields: !!raw.transcriptFromFields, lang: raw.lang || "hi-Latn",
      correction: raw.correction || null, audioUrl: raw.audioUrl || null, flagged: !!raw.flagged, seed: !!raw.seed
    };
  }
  // Adapter for kisanlog-ho6 GET /api/reports items.
  function fromReport(rep) {
    rep = rep || {};
    var d = function (v) { return v == null ? "" : (typeof v === "object" ? String(v.display != null ? v.display : (v.value != null && typeof v.value !== "object" ? v.value : "")) : String(v)); };
    var flagged = !!(rep.escalation && rep.escalation.flagged);
    var area = d(rep.area_affected), m = area.match(/([\d.]+)\s*(acre|ac\b|एकड़)/i);
    // FieldReport has no transcript; the only spoken text is each field's raw value. Joined and labelled as such in the inspector.
    var raws = []; ["symptom", "crop", "area_affected", "since_when", "growth_stage", "sowing_date"].forEach(function (k) { var r = rep[k] && !rep[k].missing && rep[k].raw ? String(rep[k].raw).trim() : ""; if (r && raws.indexOf(r) < 0) raws.push(r); });
    var real = rep.transcriptRaw || rep.transcript || "";
    var transcript = real || raws.join(" · ");
    return {
      id: rep.reportId || rep.id || rep.farmerRef, farmer: rep.farmerRef || "SYN-FARMER-000",
      district: d(rep.district), block: d(rep.block) || d(rep.location) || d(rep.village) || "Unassigned",
      village: d(rep.village), crop: d(rep.crop) || "Unknown crop", symptom: d(rep.symptom) || "Unspecified",
      severity: flagged ? "High" : "Unrated", acres: m ? parseFloat(m[1]) : 0, areaText: area,
      createdAt: rep.createdAt, transcript: transcript, transcriptFromFields: !real && !!transcript, lang: /[\u0900-\u097F]/.test(transcript) ? "hi" : "hi-Latn",
      correction: historyCorrection(rep), audioUrl: null, flagged: flagged
    };
  }
  var FIELD_NAMES = { crop: "Crop", sowing_date: "Sowing date", growth_stage: "Growth stage", symptom: "Symptom", area_affected: "Area", since_when: "Since" };
  function historyCorrection(rep) {
    var hist = (rep.history || []).filter(function (x) { return x && x.old != null && x.old !== "" && String(x.old) !== String(x.new); });
    var last = hist[hist.length - 1];
    return last ? { field: FIELD_NAMES[last.field] || String(last.field), from: String(last.old), to: String(last.new) } : null;
  }
  function keyOf(l, by) { by = by || S.groupBy; return by === "block" ? l.block : by === "crop" ? l.crop : by === "severity" ? l.severity : l.symptom; }
  function computeClusters() {
    var byId = {}; S.logs.forEach(function (l) { byId[l.id] = l; });
    S.clusters = {}; S.outbreakIds = new Set();
    (S.serverClusters || []).forEach(function (c) {
      var members = (c.reportIds || []).map(function (id) { return byId[id]; }).filter(Boolean);
      if (!members.length) return;
      var k = c.block + " · " + symptomLabel(c.symptomKey);
      S.clusters[k] = (S.clusters[k] || []).concat(members);
      members.forEach(function (l) { S.outbreakIds.add(l.id); });
    });
  }
  var SYMPTOM_LABELS = { yellowing: "Yellowing", wilting: "Wilt", pests: "Pests", holes: "Holes", spots: "Spots", burn: "Burn", rot: "Rot" };
  function symptomLabel(key) { key = String(key || ""); return SYMPTOM_LABELS[key] || (key.indexOf("text:") === 0 ? key.slice(5) : key); }
  function matches(l) {
    var f = S.filter, ok = f === "all" || (f === "outbreak" && S.outbreakIds.has(l.id)) || (f === "high" && l.severity === "High") || (f === "recent" && Date.now() - l.ts <= H48);
    return ok && (S.hub == null || keyOf(l) === S.hub);
  }

  /* ---------- layout (deterministic radial) ---------- */
  function layout() {
    var groups = {}, keys;
    S.logs.forEach(function (l) { var k = keyOf(l); (groups[k] = groups[k] || []).push(l); });
    keys = Object.keys(groups);
    if (S.groupBy === "severity") keys.sort(function (a, b) { return SEV.indexOf(a) - SEV.indexOf(b); });
    else keys.sort(function (a, b) { return groups[b].length - groups[a].length || a.localeCompare(b); });
    var n = keys.length, hubs = [], pos = {};
    keys.forEach(function (k, i) {
      var ang = -Math.PI / 2 + i * 2 * Math.PI / Math.max(1, n);
      var hx = n === 1 ? VB.cx : VB.cx + VB.rx * Math.cos(ang), hy = n === 1 ? VB.cy : VB.cy + VB.ry * Math.sin(ang);
      var list = groups[k].slice().sort(function (a, b) { return a.ts - b.ts || (a.id < b.id ? -1 : 1); });
      var step = 0.6, per = 8;
      list.forEach(function (l, j) {
        var ring = Math.floor(j / per), idx = j % per, cnt = Math.min(per, list.length - ring * per);
        var a = ang + (idx - (cnt - 1) / 2) * step, rr = 44 + ring * 20;
        pos[l.id] = { x: hx + rr * Math.cos(a), y: hy + rr * Math.sin(a) };
      });
      var out = list.some(function (l) { return S.outbreakIds.has(l.id); });
      hubs.push({ key: k, x: hx, y: hy, ang: ang, logs: list, outbreak: out });
    });
    return { hubs: hubs, pos: pos, single: n === 1 };
  }

  /* ---------- line tween (only used when nodes shift during an ingest) ---------- */
  function tweenLine(el, to) {
    var from = { x1: +el.getAttribute("x1"), y1: +el.getAttribute("y1"), x2: +el.getAttribute("x2"), y2: +el.getAttribute("y2") };
    if (reduced()) { for (var k in to) el.setAttribute(k, to[k]); return; }
    var t0 = performance.now(), dur = 420;
    (function step(t) {
      var p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 5);
      for (var k in to) el.setAttribute(k, (from[k] + (to[k] - from[k]) * e).toFixed(1));
      if (p < 1) requestAnimationFrame(step);
    })(t0);
  }
  function makeLine(className, c, delay) {
    var ln = s("line", { class: className + " is-pre", x1: c.x1, y1: c.y1, x2: c.x2, y2: c.y2, pathLength: 1 });
    var go = function () { ln.classList.remove("is-pre"); };
    setTimeout(function () { requestAnimationFrame(function () { requestAnimationFrame(go); }); }, delay || 0);
    return ln;
  }
  function fadeRemove(el, ms) { if (!el) return; el.classList.add("is-leaving"); setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, ms || 220); }

  /* ---------- graph render ---------- */
  function hubLabelPos(hb) {
    if (S.layout.single) return { x: hb.x, y: hb.y + 34, anchor: "middle" };
    var c = Math.cos(hb.ang), sn = Math.sin(hb.ang), d = 32;
    var anchor = c > 0.35 ? "end" : (c < -0.35 ? "start" : "middle");
    return { x: hb.x - c * d, y: hb.y - sn * d + (sn < -0.35 ? 10 : (sn > 0.35 ? -8 : 4)), anchor: anchor };
  }
  function makeHub(hb) {
    var g = s("g", { class: "od-hub", tabindex: 0, role: "button" });
    var inner = s("g", { class: "od-hub-inner" });
    inner.appendChild(s("circle", { class: "od-hub-c", r: 14 }));
    inner.appendChild(s("text", { class: "od-hub-n", "text-anchor": "middle", dy: "0.35em" }));
    g.appendChild(inner);
    var lab = s("g", { class: "od-hub-lab" });
    lab.appendChild(s("text", { class: "od-hub-label" }));
    lab.appendChild(s("text", { class: "od-hub-meta", dy: "1.25em" }));
    g.appendChild(lab);
    g.addEventListener("click", function () { toggleHub(g._key); });
    g.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleHub(g._key); } });
    var hEnter = function () { var k = g._key; var logs = S.logs.filter(function (x) { return keyOf(x) === k; }); spot(function (x) { return keyOf(x) === k; }, groupLine(k, logs)); };
    g.addEventListener("pointerenter", hEnter); g.addEventListener("focus", hEnter);
    g.addEventListener("pointerleave", function () { spot(null); }); g.addEventListener("blur", function () { spot(null); });
    return g;
  }
  function updateHub(g, hb) {
    g._key = hb.key;
    var n = hb.logs.length, r = Math.min(22, 11 + n * 2);
    g.querySelector(".od-hub-c").setAttribute("r", r);
    g.querySelector(".od-hub-n").textContent = String(n); g._n = n;
    var lp = hubLabelPos(hb), dx = lp.x - hb.x, dy = lp.y - hb.y;
    // keep label clear of the hub circle
    var t1 = g.querySelector(".od-hub-label"), t2 = g.querySelector(".od-hub-meta");
    [t1, t2].forEach(function (t) { t.setAttribute("x", dx.toFixed(1)); t.setAttribute("y", (dy - (S.layout.single ? 0 : 0)).toFixed(1)); t.setAttribute("text-anchor", lp.anchor); });
    t1.textContent = hubText(hb.key);
    t2.textContent = hb.outbreak ? "Outbreak" : (n + (n === 1 ? " log" : " logs"));
    g.setAttribute("aria-label", hubText(hb.key) + ", " + n + " logs" + (hb.outbreak ? ", outbreak cluster" : ""));
    cls(g, "is-outbreak", hb.outbreak);
    cls(g, "is-selected", S.hub === hb.key);
  }
  function makeNode(l) {
    var g = s("g", { class: "od-node sev-" + l.severity, tabindex: 0, role: "button", "aria-label": l.farmer + ", " + l.symptom + ", " + l.crop + ", " + l.block + ", " + l.severity + " severity" });
    var dot = s("g", { class: "od-dot" });
    dot.appendChild(s("circle", { class: "od-dot-c", r: 6 }));
    g.appendChild(s("circle", { class: "od-hit", r: 22 }));
    g.appendChild(dot);
    g.addEventListener("click", function () { open(l.id); });
    g.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(l.id); } });
    var enter = function () { hot(l.id, true); var c = spotGroupOf(l.id); if (c) showTip(c); };
    var leave = function () { hot(l.id, false); spot(null); hideTip(); };
    g.addEventListener("pointerenter", enter); g.addEventListener("focus", enter);
    g.addEventListener("pointerleave", leave); g.addEventListener("blur", leave);
    return g;
  }
  function edgeCoords(hb, p) { return { x1: hb.x, y1: hb.y, x2: p.x, y2: p.y }; }

  function renderGraph(mode, newIds) {
    newIds = newIds || [];
    var L = layout(); S.layout = L;
    var hubByKey = {}; L.hubs.forEach(function (hb) { hubByKey[hb.key] = hb; });
    var regroup = mode === "regroup" || mode === "init";

    // center node
    S.center.style.opacity = L.single ? "0" : "1";
    S.centerN.textContent = String(S.logs.length);

    // hubs
    if (mode === "regroup") { S.hubEls.forEach(function (g) { fadeRemove(g, 220); }); S.hubEls = new Map(); }
    var seen = new Set();
    L.hubs.forEach(function (hb, i) {
      var g = S.hubEls.get(hb.key), fresh = !g;
      if (fresh) { g = makeHub(hb); S.hubEls.set(hb.key, g); setT(g, hb.x, hb.y); S.gHubs.appendChild(g); }
      updateHub(g, hb); setT(g, hb.x, hb.y); seen.add(hb.key);
      if (fresh && mode !== "init") { g.style.setProperty("--d", (mode === "regroup" ? 120 + i * 40 : 0) + "ms"); g.classList.add("is-enter"); }
    });
    S.hubEls.forEach(function (g, k) { if (!seen.has(k)) { fadeRemove(g, 220); S.hubEls.delete(k); } });

    // nodes (persistent: the SAME <g> moves to its new cluster)
    var live = new Set();
    S.logs.forEach(function (l) {
      live.add(l.id);
      var g = S.nodeEls.get(l.id), p = L.pos[l.id], isNew = newIds.indexOf(l.id) >= 0;
      if (!g) {
        g = makeNode(l); S.nodeEls.set(l.id, g);
        var hb0 = hubByKey[keyOf(l)];
        setT(g, isNew ? p.x : (mode === "init" ? p.x : hb0.x), isNew ? p.y : (mode === "init" ? p.y : hb0.y));
        S.gNodes.appendChild(g);
        if (isNew) g.classList.add("is-spawn");
      }
      g.setAttribute("class", "od-node sev-" + l.severity + (g.classList.contains("is-spawn") ? " is-spawn" : ""));
      setT(g, p.x, p.y);
    });
    S.nodeEls.forEach(function (g, id) { if (!live.has(id)) { fadeRemove(g, 220); S.nodeEls.delete(id); } });

    // spokes + edges
    if (regroup) {
      S.spokeEls.forEach(function (e) { fadeRemove(e, 180); }); S.edgeEls.forEach(function (e) { fadeRemove(e, 180); });
      S.spokeEls = new Map(); S.edgeEls = new Map();
      var base = mode === "init" ? 60 : 300;
      L.hubs.forEach(function (hb, i) {
        if (!L.single) { var sp = makeLine("od-spoke", { x1: VB.cx, y1: VB.cy, x2: hb.x, y2: hb.y }, base + i * 30); S.spokeEls.set(hb.key, sp); S.gEdges.appendChild(sp); }
      });
      var j = 0;
      L.hubs.forEach(function (hb) { hb.logs.forEach(function (l) {
        var e = makeLine("od-edge sev-" + l.severity + (S.outbreakIds.has(l.id) ? " is-outbreak" : ""), edgeCoords(hb, L.pos[l.id]), base + 120 + (j++) * 12);
        e.setAttribute("data-id", l.id); S.edgeEls.set(l.id, e); S.gEdges.appendChild(e);
      }); });
    } else {
      L.hubs.forEach(function (hb) {
        if (L.single) return;
        var sp = S.spokeEls.get(hb.key), c = { x1: VB.cx, y1: VB.cy, x2: hb.x, y2: hb.y };
        if (sp) tweenLine(sp, c); else { sp = makeLine("od-spoke", c, 0); S.spokeEls.set(hb.key, sp); S.gEdges.appendChild(sp); }
      });
      S.spokeEls.forEach(function (e, k) { if (!hubByKey[k]) { fadeRemove(e, 180); S.spokeEls.delete(k); } });
      L.hubs.forEach(function (hb) { hb.logs.forEach(function (l) {
        var e = S.edgeEls.get(l.id), c = edgeCoords(hb, L.pos[l.id]);
        var klass = "od-edge sev-" + l.severity + (S.outbreakIds.has(l.id) ? " is-outbreak" : "");
        if (e) { e.setAttribute("class", klass); tweenLine(e, c); }
        else { e = makeLine(klass, c, newIds.indexOf(l.id) >= 0 ? 140 : 0); e.setAttribute("data-id", l.id); S.edgeEls.set(l.id, e); S.gEdges.appendChild(e); }
      }); });
      S.edgeEls.forEach(function (e, id) { if (!live.has(id)) { fadeRemove(e, 180); S.edgeEls.delete(id); } });
    }
    applyHighlight();
    fitLabels();
  }

  // Labels sit on the inner side of each hub. If two labels (or a label and the centre) overlap,
  // first drop the second line, then the smaller hub's label (its count stays in the circle).
  function fitLabels() {
    if (!S || !S.svg || !S.layout) return;
    var w = S.svg.getBoundingClientRect().width || VB.w, k = Math.max(0.4, w / VB.w);
    S.svg.style.setProperty("--k", k.toFixed(3));        // CSS divides font sizes by --k so text is >= 13 px on screen
    cls(S.svg, "od-narrow", k < 0.7);                    // narrow: centre "LOGS" word hidden by CSS
    var gs = []; S.hubEls.forEach(function (g) { g.classList.remove("no-meta", "no-label"); gs.push(g); });
    var half = k < 0.7 ? 26 : 34, cen = { x: VB.cx - half, y: VB.cy - half, w: half * 2, h: half * 2 };
    var hit = function (a, b) { return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h; };
    var box = function (g) { var b = g.querySelector(".od-hub-lab").getBBox(); return { x: g._x + b.x, y: g._y + b.y, w: b.width, h: b.height }; };
    function clashes() {
      var bad = new Set(), bx = gs.map(function (g) { return g.classList.contains("no-label") ? null : box(g); });
      gs.forEach(function (g, i) {
        if (!bx[i]) return;
        if (hit(bx[i], cen)) bad.add(i);
        for (var j = i + 1; j < gs.length; j++) if (bx[j] && hit(bx[i], bx[j])) bad.add((gs[j]._n || 0) <= (g._n || 0) ? j : i);
      });
      return bad;
    }
    clashes().forEach(function (i) { gs[i].classList.add("no-meta"); });   // pass 1: drop the second line
    clashes().forEach(function (i) { gs[i].classList.add("no-label"); });  // pass 2: drop the smaller hub's label
  }

  function ripple(x, y) {
    if (reduced()) return;
    for (var i = 0; i < 3; i++) (function (i) {
      var c = s("circle", { class: "od-ripple", cx: x, cy: y, r: 14 });
      c.style.animationDelay = (i * 200) + "ms";
      S.gFx.appendChild(c);
      setTimeout(function () { if (c.parentNode) c.parentNode.removeChild(c); }, 1400 + i * 200 + 60);
    })(i);
  }

  /* ---------- highlight / filter ---------- */
  function applyHighlight() {
    var visible = 0;
    S.logs.forEach(function (l) {
      var m = matches(l); if (m) visible++;
      cls(S.nodeEls.get(l.id), "is-dim", !m);
      cls(S.edgeEls.get(l.id), "is-dim", !m);
      cls(S.rowEls.get(l.id), "is-gone", !m);
    });
    (S.layout ? S.layout.hubs : []).forEach(function (hb) {
      var g = S.hubEls.get(hb.key); if (!g) return;
      cls(g, "is-dim", !hb.logs.some(matches)); cls(g, "is-selected", S.hub === hb.key);
      var sp = S.spokeEls.get(hb.key); cls(sp, "is-dim", !hb.logs.some(matches));
    });
    cls(S.empty, "is-on", visible === 0);
    cls(S.graphEmpty, "is-on", visible === 0);
    cls(S.center, "is-empty", visible === 0);
    S.feedCount.textContent = visible + " of " + S.logs.length;
    cls(S.scope, "is-on", S.hub != null);
    if (S.hub != null) S.scopeText.textContent = labelFor(S.groupBy) + ": " + hubText(S.hub);
  }
  function labelFor(k) { for (var i = 0; i < FACTORS.length; i++) if (FACTORS[i][0] === k) return FACTORS[i][1]; return k; }
  function hot(id, on) { cls(S.nodeEls.get(id), "is-hot", on); cls(S.rowEls.get(id), "is-hot", on); }
  function toggleHub(key) { S.hub = S.hub === key ? null : key; applyHighlight(); if (S.hub) { var first = S.list.querySelector(".od-row:not(.is-gone)"); if (first && first.scrollIntoView) first.scrollIntoView({ block: "nearest" }); } }

  /* ---------- hover spotlight, tooltip, headline (KisanLog addition) ---------- */
  function spot(pred, line) {
    var on = typeof pred === "function";
    cls(S.root, "has-spot", on);
    S.logs.forEach(function (l) {
      var keep = !on || pred(l);
      cls(S.nodeEls.get(l.id), "is-faded", !keep);
      cls(S.edgeEls.get(l.id), "is-faded", !keep);
      cls(S.rowEls.get(l.id), "is-faded", !keep);
    });
    (S.layout ? S.layout.hubs : []).forEach(function (hb) {
      var g = S.hubEls.get(hb.key); if (!g) return;
      var keep = !on || hb.logs.some(pred);
      cls(g, "is-faded", !keep); cls(S.spokeEls.get(hb.key), "is-faded", !keep);
    });
    setHeadline(on ? line : null);
  }
  function defaultHeadline() {
    var n = S.logs.length, keys = Object.keys(S.clusters);
    if (!n) return "No reports yet. Farmer voice logs appear here as they arrive.";
    if (!keys.length) return n + (n === 1 ? " report" : " reports") + ", no block cluster yet.";
    var k = keys[0], c = S.clusters[k], farmers = new Set(c.map(function (l) { return l.farmer; })).size;
    return k.replace(/^SYN-BLOCK-([A-Z0-9]+)/i, function (m, b) { return "Block " + b.toUpperCase(); }) + ": " + farmers + " farmers within 48 h" + (keys.length > 1 ? " · " + (keys.length - 1) + " more cluster" + (keys.length > 2 ? "s" : "") : "") + ".";
  }
  function setHeadline(line) {
    var text = line || defaultHeadline();
    if (S.headline.textContent === text) return;
    S.headline.classList.remove("is-swap"); void S.headline.offsetWidth;
    S.headline.textContent = text; S.headline.classList.add("is-swap");
  }
  function groupLine(key, logs) {
    var farmers = new Set(logs.map(function (l) { return l.farmer; })).size;
    var flagged = logs.filter(function (l) { return l.flagged; }).length;
    var acres = logs.reduce(function (a, l) { return a + (l.acres || 0); }, 0);
    return hubText(key) + ": " + farmers + (farmers === 1 ? " farmer" : " farmers") + (acres ? " · " + acres.toFixed(1) + " acre" : "") + (flagged ? " · " + flagged + " flagged" : "");
  }
  function showTip(l) {
    var g = S.nodeEls.get(l.id); if (!g || !S.svg.getBoundingClientRect) return;
    var box = S.svg.getBoundingClientRect(), wrap = S.tip.parentNode.getBoundingClientRect(), k = box.width / VB.w;
    S.tipTitle.textContent = (l.symptomText || l.symptom) + " · " + l.crop;
    S.tipRows.textContent = "";
    [["Farmer", l.farmer], ["Block", hubText(l.block)], ["Area", l.acres ? l.acres + " acre" : "—"], ["Logged", ago(l.ts)], ["Status", l.flagged ? "Flagged" : (S.outbreakIds.has(l.id) ? "In block cluster" : "Not rated")]]
      .forEach(function (r) { S.tipRows.appendChild(h("div", null, [h("dt", { text: r[0] }), h("dd", { text: r[1] })])); });
    var x = box.left - wrap.left + g._x * k, y = box.top - wrap.top + g._y * k;
    var flip = x > wrap.width - 200;
    S.tip.style.transform = "translate(" + (flip ? x - 14 : x + 14).toFixed(0) + "px," + (y - 12).toFixed(0) + "px)" + (flip ? " translateX(-100%)" : "");
    S.tip.classList.add("is-on");
  }
  function cur(id) { for (var i = 0; i < S.logs.length; i++) if (S.logs[i].id === id) return S.logs[i]; return null; }
  function spotGroupOf(id) {
    var l = cur(id); if (!l) return null;
    var k = keyOf(l); spot(function (x) { return keyOf(x) === k; }, groupLine(k, S.logs.filter(function (x) { return keyOf(x) === k; })));
    return l;
  }
  function hideTip() { S.tip.classList.remove("is-on"); }

  /* ---------- feed ---------- */
  function renderFeed(newIds) {
    newIds = newIds || [];
    var sorted = S.logs.slice().sort(function (a, b) { return b.ts - a.ts; });
    var keep = new Map();
    sorted.forEach(function (l) {
      var li = S.rowEls.get(l.id);
      if (!li) {
        var btn = h("button", { type: "button", class: "od-row", onclick: function () { open(l.id); }, onpointerenter: function () { hot(l.id, true); spotGroupOf(l.id); }, onpointerleave: function () { hot(l.id, false); spot(null); } }, [
          h("span", { class: "od-row-dot sev-b-" + l.severity }),
          h("span", { class: "od-row-main" }, [h("span", { class: "od-row-title", text: l.symptom + " · " + l.crop }), h("span", { class: "od-row-sub" })]),
          h("span", { class: "od-row-tag sev-c-" + l.severity, text: l.severity === "Unrated" ? "Not rated" : "Flagged" })
        ]);
        li = btn; if (newIds.indexOf(l.id) >= 0) li.classList.add("is-new");
      }
      li.querySelector(".od-row-sub").textContent = l.farmer + " · " + hubText(l.block) + " · " + ago(l.ts) + (S.outbreakIds.has(l.id) ? " · Cluster" : "");
      keep.set(l.id, li);
      S.list.appendChild(li);
    });
    S.rowEls.forEach(function (li, id) { if (!keep.has(id) && li.parentNode) li.parentNode.removeChild(li); });
    S.rowEls = keep;
  }

  /* ---------- KPIs (NumberFlow-style rolling digits) ---------- */
  function roll(el, str) {
    str = String(str);
    if (el._str === str) return;
    var old = el._str || "";
    if (old && old !== str) { var kc = el.closest && el.closest(".od-kpi"); if (kc) { kc.classList.add("is-bump"); setTimeout(function () { kc.classList.remove("is-bump"); }, 240); } }
    if (old.length !== str.length) {
      el.textContent = "";
      for (var i = 0; i < str.length; i++) {
        var ch = str[i];
        if (/\d/.test(ch)) { var col = h("span", { class: "od-col" }); for (var d = 0; d <= 9; d++) col.appendChild(h("span", { text: String(d) })); el.appendChild(col); col.style.transform = "translateY(0)"; }
        else el.appendChild(h("span", { class: "od-roll-static", text: ch }));
      }
      void el.offsetWidth;
    }
    var kids = el.children;
    for (var j = 0; j < str.length; j++) if (/\d/.test(str[j]) && kids[j].classList.contains("od-col")) kids[j].style.transform = "translateY(" + (-1.1 * +str[j]) + "em)";
    el._str = str; el.setAttribute("aria-label", str);
  }
  function renderKpis() {
    var now = Date.now(), recent = S.logs.filter(function (l) { return now - l.ts <= H48; });
    var acres = S.logs.reduce(function (a, l) { return a + (l.acres || 0); }, 0);
    var blocks = new Set(S.logs.map(function (l) { return l.block; }));
    var nC = Object.keys(S.clusters).length;
    roll(S.kpi.reports, recent.length);
    roll(S.kpi.clusters, nC);
    roll(S.kpi.acres, acres.toFixed(1));
    roll(S.kpi.blocks, blocks.size);
    S.kpi.blocksUnit.textContent = "/ " + Math.max(S.opts.totalBlocks, blocks.size);
    cls(S.kpi.clustersCard, "is-alert", nC > 0);
  }

  /* ---------- insights: sparkline + ring ---------- */
  function renderInsights() {
    var now = Date.now(), today = S.logs.filter(function (l) { return now - l.ts <= 24 * HOUR; }).length;
    var vals = [6, 5, 4, 3, 2, 1, 0].map(function (d) { return S.logs.filter(function (l) { var age = now - l.ts; return age >= d * 24 * HOUR && age < (d + 1) * 24 * HOUR; }).length; });
    var max = Math.max.apply(null, vals.concat([1])), W = 240, H = 48;
    var pts = vals.map(function (v, i) { return [i * W / (vals.length - 1), H - 4 - (v / max) * (H - 10)]; });
    var d = pts.map(function (p, i) { return (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1); }).join(" ");
    var path = S.sparkPath;
    path.setAttribute("d", d);
    path.style.transition = "none"; path.style.strokeDashoffset = "1"; void path.getBoundingClientRect();
    path.style.transition = ""; requestAnimationFrame(function () { path.style.strokeDashoffset = "0"; });
    S.sparkPts = pts; S.sparkVals = vals;
    var last = pts[pts.length - 1]; S.sparkEnd.setAttribute("cx", last[0]); S.sparkEnd.setAttribute("cy", last[1]);
    S.sparkToday.textContent = today + " in last 24h";
    var total = S.logs.length || 1, high = S.logs.filter(function (l) { return l.severity === "High"; }).length;
    var pct = S.logs.length ? Math.round(100 * (1 - high / total)) : 100;
    S.ringVal.setAttribute("stroke-dasharray", pct + " 100");
    S.ringVal.setAttribute("class", "od-ring-val" + (pct < 50 ? " is-bad" : (pct < 75 ? " is-warn" : "")));
    roll(S.ringPct, pct);
  }

  /* ---------- summary line: the one cluster surface next to the KPI (both read S.clusters) ---------- */
  function renderSummary(snap) {
    var keys = Object.keys(S.clusters), seen = new Set(), acres = 0, blocks = new Set();
    keys.forEach(function (k) { S.clusters[k].forEach(function (l) { if (!seen.has(l.id)) { seen.add(l.id); acres += l.acres || 0; } blocks.add(hubText(l.block).replace(/^Block /, "")); }); });
    var text = !S.logs.length ? "No reports yet"
      : !keys.length ? S.logs.length + (S.logs.length === 1 ? " report" : " reports") + " · no block outbreaks"
      : keys.length + (keys.length === 1 ? " block outbreak" : " block outbreaks") + " · " + acres.toFixed(1) + " acres · Block " + Array.from(blocks).sort().join(", ");
    S.summary.textContent = text; cls(S.summary, "is-alert", keys.length > 0);
    if (snap) { S.summary.classList.remove("is-snap"); void S.summary.offsetWidth; S.summary.classList.add("is-snap"); }
  }

  /* ---------- apply a new log set ---------- */
  function apply(nextLogs, newIds, mode) {
    var before = new Set(Object.keys(S.clusters || {})), hadLogs = S.logs.length > 0;
    S.logs = nextLogs;
    computeClusters();
    renderGraph(mode || "update", newIds);
    renderFeed(newIds);
    renderKpis(); renderInsights(); setHeadline(null);
    var newInCluster = (newIds || []).filter(function (id) { return S.outbreakIds.has(id); });
    var fresh = Object.keys(S.clusters).filter(function (k) { return !before.has(k); });
    if ((fresh.length || newInCluster.length) && hadLogs && mode !== "init" && mode !== "regroup") {
      var tgt = newInCluster.length ? cur(newInCluster[newInCluster.length - 1]) : S.clusters[fresh[0]][S.clusters[fresh[0]].length - 1];
      var hb = null; S.layout.hubs.forEach(function (x) { if (tgt && x.key === keyOf(tgt)) hb = x; });
      setTimeout(function () { if (hb) ripple(hb.x, hb.y); renderSummary(true); }, 380);
      S.root.dispatchEvent(new CustomEvent("officer:outbreak", { detail: { logs: newInCluster.length || 1 } }));
    } else renderSummary(false);
  }

  /* ---------- public API ---------- */
  function ingestLog(raw) {
    if (!S) return null;
    var l = normalize(raw);
    var next = S.logs.filter(function (x) { return x.id !== l.id; }).concat([l]);
    apply(next, [l.id]);
    return l.id;
  }
  function setLogs(list, o) {
    if (!S) return;
    if (o && o.clusters) S.serverClusters = o.clusters;
    var incoming = (list || []).map(function (x) { return normalize(x.farmerRef && !x.farmer ? fromReport(x) : x); });
    var groupOf = {};
    (S.serverClusters || []).forEach(function (c) { (c.reportIds || []).forEach(function (id) { groupOf[id] = symptomLabel(c.symptomKey); }); });
    incoming.forEach(function (l) { if (groupOf[l.id]) { l.symptomText = l.symptomText || l.symptom; l.symptom = groupOf[l.id]; } });
    var next = incoming;
    var newIds = incoming.filter(function (l) { return !S.nodeEls.has(l.id); }).map(function (l) { return l.id; });
    apply(next, newIds);
  }
  function setGroupBy(key) {
    if (!S || S.groupBy === key) return;
    S.groupBy = key; S.hub = null;
    S.segBtns.forEach(function (b) { b.setAttribute("aria-pressed", String(b._key === key)); });
    moveIndicator();
    renderGraph("regroup");
    var ab = S.segBtns.filter(function (b) { return b._key === key; })[0];
    if (ab && ab.scrollIntoView) ab.scrollIntoView({ inline: "center", block: "nearest", behavior: reduced() ? "auto" : "smooth" });
  }
  function setFilter(key) {
    if (!S) return;
    S.filter = key;
    S.chipBtns.forEach(function (b) { b.setAttribute("aria-pressed", String(b._key === key)); });
    applyHighlight();
  }
  function simulate() { return null; } // removed: it injected fake farmer logs
  function moveIndicator() {
    var b = S.segBtns.filter(function (x) { return x._key === S.groupBy; })[0];
    if (!b || !b.offsetWidth) return;
    S.segInd.style.width = b.offsetWidth + "px";
    S.segInd.style.transform = "translateX(" + (b.offsetLeft - 3) + "px)";
  }

  /* ---------- inspector ---------- */
  function open(id) {
    var l = S.logs.filter(function (x) { return x.id === id; })[0]; if (!l) return;
    S.openId = id; stopAudio();
    var body = S.inspBody; body.textContent = "";
    S.inspId.textContent = l.farmer;
    S.inspPlace.textContent = [l.village && l.village !== l.block ? l.village : null, hubText(l.block), l.district].filter(Boolean).join(" · ") + " · " + ago(l.ts);
    var fact = function (k, v, c) { return h("div", { class: "od-fact" }, [h("dt", { text: k }), h("dd", { class: c || null, text: v })]); };
    // 1. The farmer's words, only when there are some. The label says where they come from.
    if (l.transcript) body.appendChild(h("section", null, [
      h("p", { class: "od-sec-t", text: l.transcriptFromFields ? "Farmer's words, from the report fields" : "In the farmer's words" }),
      h("blockquote", { class: "od-quote", lang: /[\u0900-\u097F]/.test(l.transcript) ? "hi" : "hi-Latn", text: l.transcript })
    ]));
    // 2. Voice correction
    var diff = l.correction
      ? h("div", { class: "od-diff" }, [h("span", { class: "od-diff-field", text: l.correction.field + ":" }), h("span", { class: "od-diff-from", text: l.correction.from }), h("span", { class: "od-diff-arrow", text: "→", "aria-hidden": "true" }), h("span", { class: "od-diff-to", text: l.correction.to })])
      : h("p", { class: "od-diff-none", text: "No corrections in this log." });
    body.appendChild(h("section", null, [h("p", { class: "od-sec-t", text: "Voice correction" }), diff]));
    // 3. Playback only if a log ever carries real audio. No audio is stored today, so nothing is drawn.
    if (l.audioUrl) {
      var wave = h("div", { class: "od-wave" });
      var play = h("button", { type: "button", class: "od-play", "aria-label": "Play voice log" }, [svgIcon("M4 2.5v11l9-5.5z")]);
      play.addEventListener("click", function () { togglePlay(l, wave, play, 10); });
      wave.appendChild(play);
      body.appendChild(wave);
    }
    // 4. Facts: only the ones the report actually has
    var facts = [["Crop", l.crop === "Unknown crop" ? "" : l.crop], ["Symptom", l.symptomText || l.symptom], ["Severity", l.severity === "Unrated" ? "Not rated" : "Flagged"], ["Area", l.areaText || (l.acres ? l.acres + " acre" : "")]]
      .filter(function (f) { return f[1] && f[1] !== "Other"; });
    if (facts.length) body.appendChild(h("dl", { class: "od-facts" }, facts.map(function (f) { return fact(f[0], f[1], f[0] === "Severity" ? "sev-c-" + l.severity : null); })));
    // 5. Cluster badge
    if (S.outbreakIds.has(l.id)) body.appendChild(h("div", { class: "od-badge is-on" }, [h("span", { class: "od-badge-mark" }), "Part of block outbreak cluster"]));
    // 6. No-advice note
    body.appendChild(h("p", { class: "od-note", text: "Observation and cluster triage only. KisanLog does not give pesticide, chemical or treatment advice. Synthetic farmer data." }));
    S.lastFocus = document.activeElement;
    S.insp.classList.add("is-open"); S.scrim.classList.add("is-open"); S.insp.setAttribute("aria-hidden", "false");
    setTimeout(function () { S.inspClose.focus({ preventScroll: true }); }, 60);
  }
  function legendItem(dotClass, label, pred, line) {
    var el = h("span", { class: "od-leg-item", tabindex: 0 }, [h("i", { class: dotClass }), label]);
    var on = function () { var n = S.logs.filter(pred).length; spot(pred, line + ": " + n); };
    el.addEventListener("pointerenter", on); el.addEventListener("focus", on);
    el.addEventListener("pointerleave", function () { spot(null); }); el.addEventListener("blur", function () { spot(null); });
    return el;
  }
  function svgIcon(d) { var sv = s("svg", { viewBox: "0 0 16 16", "aria-hidden": "true" }); sv.appendChild(s("path", { d: d })); return sv; }
  function stopAudio() { if (S.audio) { try { S.audio.pause(); } catch (e) {} S.audio = null; } clearTimeout(S.playT); }
  function togglePlay(l, wave, btn, secs) {
    if (wave.classList.contains("is-playing")) { wave.classList.remove("is-playing"); stopAudio(); return; }
    wave.classList.add("is-playing");
    if (l.audioUrl) { try { S.audio = new Audio(l.audioUrl); S.audio.play().catch(function () {}); } catch (e) {} }
    S.playT = setTimeout(function () { wave.classList.remove("is-playing"); }, secs * 1000 + 200);
  }
  function close() {
    if (!S) return; stopAudio();
    S.insp.classList.remove("is-open"); S.scrim.classList.remove("is-open"); S.insp.setAttribute("aria-hidden", "true"); S.openId = null;
    if (S.lastFocus && S.lastFocus.focus) try { S.lastFocus.focus({ preventScroll: true }); } catch (e) {}
  }

  /* ---------- mount ---------- */
  function mount(target, opts) {
    var root = typeof target === "string" ? document.querySelector(target) : target;
    if (!root) return null;
    if (S && S.root === root) return api;
    opts = Object.assign({ totalBlocks: 3, groupBy: "symptom" }, opts || {});
    root.classList.add("od"); root.textContent = "";
    S = { root: root, opts: opts, logs: [], groupBy: opts.groupBy, filter: "all", hub: null, clusters: {}, outbreakIds: new Set(),
      nodeEls: new Map(), hubEls: new Map(), edgeEls: new Map(), spokeEls: new Map(), rowEls: new Map(), simIdx: 0 };

    // header
    S.summary = h("p", { class: "od-summary", role: "status", "aria-live": "polite" });
    root.appendChild(h("header", { class: "od-head" }, [
      h("div", null, [h("p", { class: "od-eyebrow", text: "Officer desk · synthetic farmers" }), h("h2", { class: "od-title", text: "Outbreak constellation" }), S.summary])
    ]));

    // KPIs
    var kpi = function (label, unit) { var v = h("span", { class: "od-roll" }), u = unit != null ? h("span", { class: "od-kpi-unit", text: unit }) : null; var card = h("div", { class: "od-kpi" }, [h("p", { class: "od-kpi-label", text: label }), h("div", { class: "od-kpi-value" }, [v, u])]); return { card: card, v: v, u: u }; };
    var k1 = kpi("Reports (48h)"), k2 = kpi("Active outbreak clusters"), k3 = kpi("Affected acres", "acre"), k4 = kpi("Blocks reporting", "/ 3");
    S.kpi = { reports: k1.v, clusters: k2.v, clustersCard: k2.card, acres: k3.v, blocks: k4.v, blocksUnit: k4.u };
    root.appendChild(h("section", { class: "od-kpis", "aria-label": "Key numbers" }, [k1.card, k2.card, k3.card, k4.card]));

    // toolbar
    S.segInd = h("span", { class: "od-seg-ind", "aria-hidden": "true" });
    S.segBtns = FACTORS.map(function (f) { var b = h("button", { type: "button", class: "od-seg-btn", "aria-pressed": String(f[0] === S.groupBy), "data-group": f[0], text: f[1], onclick: function () { setGroupBy(f[0]); } }); b._key = f[0]; return b; });
    S.chipBtns = FILTERS.map(function (f) { var b = h("button", { type: "button", class: "od-chip", "aria-pressed": String(f[0] === "all"), "data-filter": f[0], text: f[1], onclick: function () { setFilter(f[0]); } }); b._key = f[0]; return b; });
    var toolbar = h("div", { class: "od-toolbar" }, [
      h("div", { class: "od-tool-group" }, [h("span", { class: "od-tool-label", text: "Group by" }), h("div", { class: "od-seg", role: "group", "aria-label": "Group logs by" }, [S.segInd].concat(S.segBtns))]),
      h("div", { class: "od-chips", role: "group", "aria-label": "Filter logs" }, S.chipBtns)
    ]);

    // svg
    var svg = s("svg", { class: "od-svg", viewBox: "0 0 " + VB.w + " " + VB.h, role: "img", "aria-label": "Outbreak constellation graph of farmer voice logs" });
    S.gEdges = s("g"); S.gHubs = s("g"); S.gNodes = s("g"); S.gFx = s("g", { "pointer-events": "none" });
    S.center = s("g", { class: "od-center", transform: "translate(" + VB.cx + " " + VB.cy + ")" });
    S.center.appendChild(s("circle", { r: 28 }));
    S.centerN = s("text", { class: "od-center-n", "text-anchor": "middle", y: -2 });
    S.center.appendChild(S.centerN);
    S.center.appendChild(s("text", { class: "od-center-l", "text-anchor": "middle", y: 17, text: "LOGS" }));
    [S.gEdges, S.center, S.gHubs, S.gNodes, S.gFx].forEach(function (g) { svg.appendChild(g); });
    S.svg = svg;
    S.graphEmpty = h("div", { class: "od-graph-empty" }, [h("span", { text: "No logs match this view" })]);
    var legend = h("div", { class: "od-legend" }, [
      legendItem("sev-b-High", "Flagged", function (l) { return l.flagged; }, "Flagged reports"),
      legendItem("sev-b-Unrated", "Not rated", function (l) { return !l.flagged; }, "Reports not flagged")
    ]);

    // insights
    var spark = s("svg", { class: "od-spark", viewBox: "-4 -4 248 56", preserveAspectRatio: "none", "aria-hidden": "true" });
    spark.appendChild(s("line", { class: "od-spark-base", x1: 0, y1: 47, x2: 240, y2: 47 }));
    S.sparkPath = s("path", { class: "od-spark-path", pathLength: 1 }); spark.appendChild(S.sparkPath);
    S.sparkEnd = s("circle", { class: "od-spark-end", r: 3 }); spark.appendChild(S.sparkEnd);
    S.sparkCross = s("line", { class: "od-spark-cross", x1: 0, x2: 0, y1: -4, y2: 48 }); spark.appendChild(S.sparkCross);
    S.sparkRing = s("circle", { class: "od-spark-ring", r: 4 }); spark.appendChild(S.sparkRing);
    spark.addEventListener("pointermove", function (e) {
      if (!S.sparkPts) return;
      var b = spark.getBoundingClientRect(), x = (e.clientX - b.left) / b.width * 248 - 4;
      var i = Math.max(0, Math.min(6, Math.round(x / 40))), pt = S.sparkPts[i];
      S.sparkCross.setAttribute("x1", pt[0]); S.sparkCross.setAttribute("x2", pt[0]);
      S.sparkRing.setAttribute("cx", pt[0]); S.sparkRing.setAttribute("cy", pt[1]);
      cls(spark, "is-scrub", true);
      var day = new Date(Date.now() - (6 - i) * 24 * HOUR);
      S.sparkToday.textContent = (i === 6 ? "Today" : day.toLocaleDateString([], { day: "numeric", month: "short" })) + ": " + S.sparkVals[i] + (S.sparkVals[i] === 1 ? " report" : " reports");
      cls(S.sparkToday, "is-pill", true);
    });
    spark.addEventListener("pointerleave", function () { cls(spark, "is-scrub", false); cls(S.sparkToday, "is-pill", false); S.sparkToday.textContent = S.sparkVals ? S.sparkVals[6] + " in last 24h" : ""; });
    S.sparkToday = h("span", { class: "od-ins-note" });
    var ring = s("svg", { viewBox: "0 0 40 40", "aria-hidden": "true" });
    ring.appendChild(s("circle", { class: "od-ring-track", cx: 20, cy: 20, r: 15.9155 }));
    S.ringVal = s("circle", { class: "od-ring-val", cx: 20, cy: 20, r: 15.9155, pathLength: 100, "stroke-dasharray": "0 100" }); ring.appendChild(S.ringVal);
    S.ringPct = h("span", { class: "od-roll" });
    var insights = h("div", { class: "od-insights" }, [
      h("div", null, [h("p", { class: "od-ins-label", text: "Reports per day · last 7 days" }), spark, S.sparkToday]),
      h("div", { class: "od-ring" }, [ring, h("div", null, [h("div", { class: "od-ring-pct" }, [S.ringPct, "%"]), h("span", { class: "od-ins-note", text: "logs not flagged" })])])
    ]);
    S.headline = h("p", { class: "od-headline", "aria-live": "polite" });
    S.tipTitle = h("p", { class: "od-tip-title" }); S.tipRows = h("dl", { class: "od-tip-rows" });
    S.tip = h("div", { class: "od-tip", "aria-hidden": "true" }, [S.tipTitle, S.tipRows]);
    var graphPanel = h("section", { class: "od-panel od-graph-panel", "aria-label": "Outbreak constellation" }, [toolbar, S.headline, h("div", { class: "od-graph-wrap" }, [svg, S.graphEmpty, S.tip]), legend, insights]);

    // feed
    S.feedCount = h("span", { class: "od-feed-count" });
    S.scopeText = h("span");
    S.scope = h("div", { class: "od-scope" }, [S.scopeText, h("button", { type: "button", "aria-label": "Clear group selection", text: "×", onclick: function () { S.hub = null; applyHighlight(); } })]);
    S.list = h("div", { class: "od-list", role: "list" });
    S.empty = h("div", { class: "od-empty", role: "status" });
    var es = s("svg", { viewBox: "0 0 56 56", "aria-hidden": "true" });
    es.appendChild(s("circle", { cx: 28, cy: 28, r: 20 })); es.appendChild(s("circle", { cx: 28, cy: 28, r: 3 })); es.appendChild(s("line", { x1: 28, y1: 8, x2: 28, y2: 25 }));
    S.empty.appendChild(es);
    S.empty.appendChild(h("p", { class: "od-empty-t", text: "Nothing here right now" }));
    S.empty.appendChild(h("p", { class: "od-empty-s", text: "No logs match this filter. Try All, or clear the group selection." }));
    var feed = h("aside", { class: "od-panel od-feed", "aria-label": "Live log feed" }, [h("div", { class: "od-feed-head" }, [h("h3", { class: "od-feed-title", text: "Live log feed" }), S.feedCount]), S.scope, S.list, S.empty]);
    root.appendChild(h("div", { class: "od-main" }, [graphPanel, feed]));

    // inspector
    S.inspId = h("h3", { class: "od-insp-id" }); S.inspPlace = h("p", { class: "od-insp-place" });
    S.inspClose = h("button", { type: "button", class: "od-x", "aria-label": "Close inspector", text: "×", onclick: close });
    S.inspBody = h("div", { class: "od-insp-body" });
    S.insp = h("aside", { class: "od-insp", role: "dialog", "aria-modal": "true", "aria-label": "Voice log inspector", "aria-hidden": "true", id: "od-inspector" }, [
      h("div", { class: "od-insp-head" }, [h("div", null, [h("p", { class: "od-eyebrow", text: "Voice log inspector" }), S.inspId, S.inspPlace]), S.inspClose]), S.inspBody]);
    S.scrim = h("div", { class: "od-scrim", onclick: close });
    root.appendChild(S.scrim); root.appendChild(S.insp);
    document.addEventListener("keydown", function (e) { if (e.key === "Escape" && S && S.openId) close(); });

    apply([], [], "init");
    requestAnimationFrame(function () { moveIndicator(); fitLabels(); });
    if (window.ResizeObserver) new ResizeObserver(function () { moveIndicator(); fitLabels(); }).observe(root);
    window.addEventListener("resize", function () { moveIndicator(); fitLabels(); });
    root.dispatchEvent(new CustomEvent("officer:ready"));
    return api;
  }

  var api = {
    mount: mount, ingestLog: ingestLog, setLogs: setLogs, fromReport: fromReport, setGroupBy: setGroupBy, setFilter: setFilter,
    simulate: simulate, open: open, close: close,
    getState: function () { return S ? { groupBy: S.groupBy, filter: S.filter, hub: S.hub, logs: S.logs.length, clusters: Object.keys(S.clusters), outbreakIds: Array.from(S.outbreakIds) } : null; }
  };
  window.OfficerDashboard = api;
  function auto() { var el = document.querySelector("[data-officer-dashboard]"); if (el && !S) mount(el); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", auto); else auto();
})();
