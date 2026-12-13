(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const FIELDS = [
    ["crop", "Crop"],
    ["sowing_date", "Sowing date"],
    ["growth_stage", "Growth stage"],
    ["symptom", "Symptom"],
    ["area_affected", "Area affected"],
    ["since_when", "Since when"],
  ];
  let timer = null;
  let known = null;
  let flaggedOnly = false;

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
    if (!signedIn) {
      clearInterval(timer);
      timer = null;
      known = null;
      $("list").replaceChildren();
    }
  }

  function filter() {
    const q = $("search").value.trim().toLowerCase();
    let visible = 0;
    for (const card of $("list").querySelectorAll(".officer-card")) {
      const matchesQuery = !q || card.textContent.toLowerCase().includes(q);
      const matchesFlag = !flaggedOnly || card.dataset.flagged === "true";
      const showCard = matchesQuery && matchesFlag;
      card.hidden = !showCard;
      if (showCard) visible += 1;
    }
    const emptyEl = $("list").querySelector(".officer-empty");
    if (emptyEl) emptyEl.hidden = visible > 0;
  }

  function ping(count) {
    const text = `${count} new report${count > 1 ? "s" : ""} flagged for review`;
    $("ping").textContent = text;
    $("ping").hidden = false;
    if ("Notification" in window && Notification.permission === "granted") {
      new Notification("KisanLog alert", { body: text });
    }
  }

  async function load() {
    let resp;
    try {
      resp = await fetch("/api/reports", { cache: "no-store" });
    } catch {
      resp = null;
    }
    if (resp && resp.status === 401) {
      show(false);
      return false;
    }
    if (!resp || !resp.ok) {
      $("status").textContent = "Cannot reach the server. Retrying…";
      return false;
    }
    const reports = await resp.json();
    show(true);
    const flagged = reports.filter((r) => r.escalation && r.escalation.flagged);
    const keys = flagged.map((r) => r.reportId || r.id || r.sessionId || r.farmerRef);
    const fresh = known ? keys.filter((k) => !known.has(k)).length : 0;
    known = new Set([...(known || []), ...keys]);
    if (fresh) ping(fresh);

    $("status").textContent = `Updated ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`;
    $("stats").replaceChildren(
      ...[
        ["Total reports", reports.length],
        ["Need review", flagged.length],
        ["Not flagged", reports.length - flagged.length],
      ].map(([label, n]) => {
        const box = el("div");
        box.append(el("strong", String(n)), el("span", label));
        return box;
      }),
    );

    const ordered = [...flagged, ...reports.filter((r) => !flagged.includes(r))];
    const nodes = ordered.map((rep) => {
      const isFlagged = flagged.includes(rep);
      const card = el("article", undefined, isFlagged ? "officer-card flagged" : "officer-card");
      card.dataset.flagged = String(isFlagged);

      const head = el("div", undefined, "officer-card-head");
      const title = el("span", `${rep.farmerRef || "Farmer"} · ${value(rep, "crop")}`, "officer-card-title");
      const tag = el("span", isFlagged ? "Needs review" : rep.status || "logged", "status-tag");
      head.append(title, tag);

      const dl = el("dl", undefined, "officer-fields");
      for (const [key, label] of FIELDS.slice(1)) {
        const wrap = el("div");
        const val = value(rep, key);
        const dd = el("dd", val, val === "Not provided" ? "is-missing" : "");
        wrap.append(el("dt", label), dd);
        dl.append(wrap);
      }

      card.append(head, dl);

      const matched = (rep.escalation && rep.escalation.matchedRules) || [];
      if (isFlagged && (matched.length > 0 || (rep.escalation && rep.escalation.farmerMessage))) {
        const ruleStr = matched
          .map((r) => `${r.ruleId}${r.sourceIds && r.sourceIds.length ? ` (${r.sourceIds.join(", ")})` : ""}`)
          .join(" · ");
        const note = el(
          "p",
          ruleStr ? `Escalation triggers: ${ruleStr}` : rep.escalation.farmerMessage,
          "officer-rules",
        );
        card.append(note);
      }
      return card;
    });

    const empty = el(
      "p",
      reports.length === 0 ? "No field reports logged yet." : "No reports match your current filter.",
      "officer-empty muted",
    );
    empty.hidden = ordered.length > 0;
    nodes.push(empty);

    $("list").replaceChildren(...nodes);
    filter();
    return true;
  }

  async function start() {
    if ((await load()) && !timer) timer = setInterval(load, 10000);
  }

  function officerLoginMessage(status) {
    if (status === 503) return "Officer sign-in is unavailable right now.";
    if (status === 401) return "गलत पासवर्ड · Wrong password";
    if (status === 429) return "Too many tries. Please wait 5 minutes.";
    return "Sign-in failed. Please try again.";
  }

  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const resp = await fetch("/api/officer/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: $("password").value }),
    });
    $("password").value = "";
    $("login-error").textContent = resp.ok ? "" : officerLoginMessage(resp.status);
    if (resp.ok) await start();
  });

  $("logout").addEventListener("click", async () => {
    await fetch("/api/officer/logout", { method: "POST" });
    show(false);
  });

  $("enable-alerts").addEventListener("click", () => {
    if ("Notification" in window) void Notification.requestPermission();
  });

  const filterBtn = $("filter-flagged");
  if (filterBtn) {
    filterBtn.addEventListener("click", () => {
      flaggedOnly = !flaggedOnly;
      filterBtn.setAttribute("aria-pressed", String(flaggedOnly));
      filter();
    });
  }

  $("search").addEventListener("input", filter);
  void start();
})();
