(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const FIELDS = [["crop", "Crop"], ["sowing_date", "Sowing date"], ["growth_stage", "Growth stage"], ["symptom", "Symptom"], ["area_affected", "Area affected"], ["since_when", "Since when"]];
  let timer = null;
  let known = null;

  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const value = (rep, key) => (!rep[key] || rep[key].missing ? "Not provided" : rep[key].display || String(rep[key].value ?? ""));

  function show(signedIn) {
    $("login-form").hidden = signedIn;
    $("dashboard").hidden = !signedIn;
    if (!signedIn) { clearInterval(timer); timer = null; known = null; $("list").replaceChildren(); }
  }
  function filter() {
    const q = $("search").value.trim().toLowerCase();
    for (const card of $("list").children) card.hidden = !card.textContent.toLowerCase().includes(q);
  }
  function ping(count) {
    const text = `${count} new report${count > 1 ? "s" : ""} flagged for review`;
    $("ping").textContent = text;
    $("ping").hidden = false;
    if ("Notification" in window && Notification.permission === "granted") new Notification("KisanLog alert", { body: text });
  }
  async function load() {
    let resp;
    try { resp = await fetch("/api/reports", { cache: "no-store" }); } catch { resp = null; }
    if (resp && resp.status === 401) { show(false); return false; }
    if (!resp || !resp.ok) { $("status").textContent = "Cannot reach the server. Retrying."; return false; }
    const reports = await resp.json();
    show(true);
    const flagged = reports.filter((r) => r.escalation && r.escalation.flagged);
    const keys = flagged.map((r) => r.reportId || r.id || r.sessionId || r.farmerRef);
    const fresh = known ? keys.filter((k) => !known.has(k)).length : 0;
    known = new Set([...(known || []), ...keys]);
    if (fresh) ping(fresh);
    $("status").textContent = `Updated ${new Date().toLocaleTimeString()}`;
    $("stats").replaceChildren(...[["Total reports", reports.length], ["Need review", flagged.length], ["Not flagged", reports.length - flagged.length]].map(([label, n]) => {
      const box = el("div");
      box.append(el("strong", n), el("span", label));
      return box;
    }));
    const ordered = [...flagged, ...reports.filter((r) => !flagged.includes(r))];
    $("list").replaceChildren(...ordered.map((rep) => {
      const isFlagged = flagged.includes(rep);
      const card = el("article", undefined, isFlagged ? "officer-card flagged" : "officer-card");
      const head = el("div", undefined, "officer-card-head");
      head.append(el("span", `${rep.farmerRef || "Farmer"} · ${value(rep, "crop")}`), el("span", isFlagged ? "Needs review" : rep.status || "draft", "status-tag"));
      const dl = el("dl", undefined, "officer-fields");
      for (const [key, label] of FIELDS.slice(1)) {
        const wrap = el("div");
        wrap.append(el("dt", label), el("dd", value(rep, key)));
        dl.append(wrap);
      }
      card.append(head, dl);
      return card;
    }));
    filter();
    return true;
  }
  async function start() {
    if (await load() && !timer) timer = setInterval(load, 10000);
  }
  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const resp = await fetch("/api/officer/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: $("password").value }) });
    $("password").value = "";
    const data = resp.ok ? null : await resp.json().catch(() => null);
    $("login-error").textContent = resp.ok ? "" : (data && ((data.error && data.error.message) || data.detail || data.message)) || "Sign-in failed";
    if (resp.ok) await start();
  });
  $("logout").addEventListener("click", async () => { await fetch("/api/officer/logout", { method: "POST" }); show(false); });
  $("enable-alerts").addEventListener("click", () => { if ("Notification" in window) void Notification.requestPermission(); });
  $("search").addEventListener("input", filter);
  void start();
})();
