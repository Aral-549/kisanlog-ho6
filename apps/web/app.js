(() => {
  "use strict";

  const FIELD_ORDER = [
    ["crop", "Crop"],
    ["sowing_date", "Sowing date"],
    ["growth_stage", "Growth stage"],
    ["symptom", "Symptom"],
    ["area_affected", "Area affected"],
    ["since_when", "Since when"],
  ];
  const FIELD_LABELS = new Map(FIELD_ORDER);

  const MAX_RECORD_MS = 28000;
  const MIN_RECORD_MS = 400;
  const HOLD_THRESHOLD_MS = 350;
  const WAVE_INTERVAL_MS = 90;
  // Server worst case: 2.5 s STT commit wait + REST STT (35 s) + dialog/LLM call.
  const VOICE_TURN_TIMEOUT_MS = 45000;
  const SAVE_STATES = new Set(["READBACK", "CONFIRMING", "ESCALATED"]);

  const COPY = {
    en: {
      pttIdle: "Hold or tap to speak",
      pttStarting: "Starting mic…",
      pttHold: "Release to send",
      pttTap: "Tap again to send",
      listening: "Listening · microphone on",
      speaking: "Stop agent audio before speaking",
      alertTitle: "Flagged for officer review",
      ready: "Ready",
      connecting: "Connecting…",
      processing: "Processing…",
      uploading: "Uploading voice note…",
      thinking: "Checking crop details…",
      tooShort: "Too short. Hold a little longer.",
      micDenied: "Mic blocked. Type your message below.",
      offline: "No connection. Check data and try again.",
      sttDown: "Voice not available. Type your message below.",
      logged: "Report saved.",
      listen: "Listen",
      noSpeech: "(No speech heard)",
      you: "Farmer",
    },
    hi: {
      pttIdle: "बोलने के लिए दबाएँ",
      pttStarting: "माइक चालू हो रहा है…",
      pttHold: "भेजने के लिए छोड़ें",
      pttTap: "भेजने के लिए फिर दबाएँ",
      listening: "सुन रहा है…",
      speaking: "बीच में बोलने के लिए माइक दबाएँ",
      alertTitle: "अधिकारी की समीक्षा के लिए चिह्नित",
      ready: "तैयार",
      connecting: "जुड़ रहा है…",
      processing: "समझ रहा है…",
      uploading: "आवाज़ भेजी जा रही है…",
      thinking: "फसल की जानकारी देख रहा है…",
      tooShort: "बहुत छोटा। थोड़ी देर दबाकर बोलें।",
      micDenied: "माइक बंद है। नीचे लिखकर भेजें।",
      offline: "इंटरनेट नहीं है। फिर कोशिश करें।",
      sttDown: "आवाज़ अभी नहीं चल रही। नीचे लिखें।",
      logged: "रिपोर्ट सेव हो गई।",
      listen: "सुनें",
      noSpeech: "(कोई आवाज़ नहीं सुनी)",
      you: "आप",
    },
  };

  // ---------- State ----------
  let sessionId = null;
  let sessionEpoch = 0;
  let sessionState = "IDLE";
  let lastReply = null;
  let audioUnlocked = false;
  let sharedAudioCtx = null;
  let sharedAudioEl = null;

  let isRecording = false;
  let isAgentSpeaking = false;
  let ttsLoading = false;
  let sessionStarting = false;
  let sessionPromise = null;
  let latestSession = null;
  let streamingAvailable = true;
  let voiceConfigured = false;
  let serviceChecked = false;
  let activeTurnId = null;
  const controllers = new Set();
  let recordStartedAt = 0;
  let lastTurnDurationMs = 0;
  let recordingSeq = 0;
  let autoStopTimer = null;
  let turnMissedWsFrames = false;
  let turnSocket = null;
  let sentFrameCount = 0;
  let micLive = false;
  let pendingVoiceTurn = null;

  let pressStartedAt = 0;
  let pressStartedRecording = false;
  let tapLatched = false;

  let ws = null;
  let wsReady = false;
  let captureCtx = null;
  let workletLoadedFor = null;
  let workletLoading = null;
  let sourceNode = null;
  let filterNodes = [];
  let analyserNode = null;
  let waveformTimer = null;
  let silentWaveTicks = 0;
  let mediaStream = null;
  let workletNode = null;
  let turnPcmChunks = [];

  let playToken = 0;
  let activePlayer = null;
  let activeBufferSource = null;
  let activeUrl = null;

  let draftFarmerBubble = null;
  let thinkingBubble = null;
  let isSendingTurn = false;
  let prevFieldValues = {};
  let wasEscalated = false;
  const renderedReplyIds = new Set();

  const $ = (id) => document.getElementById(id);

  const elHero = $("landing-hero");
  const elViewFarmer = $("view-farmer");
  const elViewOfficer = $("view-officer");
  const elBack = $("btn-back");
  const elTabOfficer = $("tab-officer");
  const elOfficerCount = $("officer-count");
  const elOfficerList = $("officer-list");
  const elLangSelect = $("lang-select");
  const elStatusPill = $("status-pill");
  const elPttBtn = $("ptt-btn");
  const elPttLabel = $("ptt-label");
  const elDock = elViewFarmer.querySelector(".composer-dock");
  const elWaveformBars = $("waveform-bars");
  const elListenLabel = $("listen-label");
  const elChatMessages = $("chat-messages");
  const elReportCard = $("report-card");
  const elReportCount = $("report-count");
  const elFieldsGrid = $("fields-grid");
  const elLedgerToggle = $("ledger-toggle-btn");
  const elLedgerSummary = $("ledger-summary");
  const elFarmerRef = $("farmer-ref");
  const elEscBanner = $("escalation-banner");
  const elAlertTitle = $("alert-title");
  const elAlertPin = $("alert-pin");
  const elAlertPinText = $("alert-pin-text");
  const elEscMsg = $("escalation-msg");
  const elEscRules = $("escalation-rules");
  const elMetricsChip = $("metrics-chip");
  const elTextForm = $("text-fallback-form");
  const elTextInput = $("text-fallback-input");
  const elTypeBtn = $("btn-focus-type");
  const elSaveBtn = $("btn-save-log");

  const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const uiLang = () => "en"; // Interface language is separate from speech recognition.
  const t = (key) => COPY[uiLang()][key] || COPY.en[key] || key;
  const speechLang = () => elLangSelect.value === "indic-auto" ? "hi-IN" : elLangSelect.value.split(",")[0];
  const vibrate = (pattern) => {
    if (typeof navigator.vibrate === "function") navigator.vibrate(pattern);
  };

  function setStatus(text) {
    elStatusPill.textContent = text;
  }

  async function apiFetch(url, options = {}, timeout = 45000) {
    const controller = new AbortController();
    controllers.add(controller);
    const timer = setTimeout(() => controller.abort(), timeout);
    try { return await fetch(url, { ...options, signal: controller.signal }); }
    finally { clearTimeout(timer); controllers.delete(controller); }
  }

  function closeSocket() {
    const socket = ws; ws = null; wsReady = false;
    if (socket) { socket.onclose = null; socket.onmessage = null; socket.close(); }
  }

  function releaseSessionResources() {
    sessionEpoch += 1;
    cancelRecording(); clearPendingVoiceTurn(); stopPlayback(); closeSocket();
    for (const controller of controllers) controller.abort();
    controllers.clear(); isSendingTurn = false; sessionStarting = false;
    clearThinkingBubble(); clearDraftFarmerBubble();
    if (captureCtx) { captureCtx.close().catch(() => {}); captureCtx = null; workletLoadedFor = null; }
    if (sharedAudioCtx) { sharedAudioCtx.close().catch(() => {}); sharedAudioCtx = null; audioUnlocked = false; }
    updateSaveButton();
  }

  async function checkServices() {
    try {
      const response = await apiFetch("/api/health", {}, 10000);
      if (!response.ok) throw new Error("Service unavailable");
      const health = await response.json();
      streamingAvailable = health.streamingAvailable !== false;
      voiceConfigured = health.gnaniConfigured && !health.demoMode;
      serviceChecked = true;
      $("call-transport").textContent = streamingAvailable ? "Streaming with clip fallback" : "Recorded turns · sent after each pause";
      if (health.demoMode) $("call-notice").textContent = "Synthetic server mode: use typing or the local example. Real speech is disabled.";
      else if (!voiceConfigured) $("call-notice").textContent = "Speech service is not configured. You can type a report.";
      return health;
    } catch { serviceChecked = false; throw new Error("Cannot reach KisanLog. Check your connection, then try again."); }
  }

  async function ensureSession() {
    if (sessionPromise) return sessionPromise;
    if (sessionId) return true;
    sessionPromise = startNewReport();
    try { return await sessionPromise; } finally { sessionPromise = null; }
  }

  function failVoice(message) {
    if (inCall) finishCall(message, "Error");
    else { cancelRecording(); closeSocket(); stopPlayback(); clearPendingVoiceTurn(); clearThinkingBubble(); setStatus(message); }
    openTypeBox();
  }

  function registerServiceWorker() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
  }

  function unlockMobileAudio() {
    if (!audioUnlocked) {
      audioUnlocked = true;
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (AudioCtx) {
          sharedAudioCtx = new AudioCtx();
          const osc = sharedAudioCtx.createOscillator();
          const gain = sharedAudioCtx.createGain();
          gain.gain.value = 0;
          osc.connect(gain);
          gain.connect(sharedAudioCtx.destination);
          osc.start(0);
          osc.stop(sharedAudioCtx.currentTime + 0.01);
        }
        sharedAudioEl = new Audio();
      } catch {
        // AudioContext pre-unlock is best effort
      }
    }
    if (sharedAudioCtx && sharedAudioCtx.state === "suspended") {
      sharedAudioCtx.resume().catch(() => {});
    }
  }

  // ---------- Views (hash routed so Android back works) ----------
  function currentView() {
    const h = location.hash.replace("#", "");
    return h === "chat" || h === "officer" ? h : "home";
  }

  function applyView() {
    const view = currentView();
    elHero.hidden = view !== "home";
    elViewFarmer.hidden = view !== "chat";
    elViewOfficer.hidden = view !== "officer";
    elBack.hidden = view === "home";
    elLedgerToggle.hidden = view !== "chat";
    document.body.classList.toggle("in-chat", view === "chat");
    document.body.classList.toggle("in-officer", view === "officer");
    document.body.classList.toggle("in-home", view === "home");
    if (view !== "chat") {
      if (inCall) finishCall("Session ended. Your report remains available.");
      else releaseSessionResources();
      if (elCall.open) elCall.close();
    }
    if (view === "officer") {
      void refreshOfficerLog();
      void refreshMetrics();
    }
    if (view === "chat") { void ensureSession(); }
    else if (location.hash && document.getElementById(location.hash.slice(1))) document.getElementById(location.hash.slice(1)).scrollIntoView();
    else window.scrollTo(0, 0);
  }

  function goTo(view) {
    const target = view === "home" ? "" : `#${view}`;
    if (location.hash === target || (view === "home" && !location.hash)) {
      applyView();
      return;
    }
    if (view === "home") {
      history.pushState(null, "", location.pathname + location.search);
      applyView();
    } else {
      location.hash = view;
    }
  }

  function scrollChatToBottom(smooth = true) {
    if (elViewFarmer.hidden) return;
    const behavior = smooth && !prefersReducedMotion() ? "smooth" : "auto";
    if (inCall) return;
    elChatMessages.lastElementChild?.scrollIntoView({ block: "nearest", behavior });
  }

  function formatTimeNow() {
    return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  // ---------- Copy that depends on UI language ----------
  function applyCopy() {
    const lang = uiLang();
    elDock.lang = lang;
    elStatusPill.lang = lang;
    elEscBanner.lang = lang;
    elAlertTitle.textContent = t("alertTitle");
    elAlertPinText.textContent = t("alertTitle");
    elListenLabel.textContent = t("listening");
    refreshPttLabel();
  }

  function refreshPttLabel() {
    let label = t("pttIdle");
    if (isRecording && !micLive) label = t("pttStarting");
    else if (isRecording) label = tapLatched ? t("pttTap") : t("pttHold");
    else if (isAgentSpeaking) label = t("speaking");
    elPttLabel.textContent = label;
    elPttBtn.setAttribute("aria-label", label);
    elPttBtn.setAttribute("aria-pressed", String(isRecording));
  }

  // ---------- Waveform (transform only, 90 ms) ----------
  function resetWaveformBars() {
    if (waveformTimer) {
      clearInterval(waveformTimer);
      waveformTimer = null;
    }
    elWaveformBars.classList.remove("is-idle-fallback");
    for (const bar of elWaveformBars.children) bar.style.transform = "";
  }

  function startWaveform() {
    resetWaveformBars();
    silentWaveTicks = 0;
    const bars = Array.from(elWaveformBars.children);
    waveformTimer = setInterval(() => {
      if (!isRecording || !analyserNode) return;
      const bins = new Uint8Array(analyserNode.frequencyBinCount);
      analyserNode.getByteFrequencyData(bins);
      const step = Math.max(1, Math.floor(bins.length / bars.length));
      let peak = 0;
      bars.forEach((bar, i) => {
        const sample = bins[Math.min(bins.length - 1, i * step)] || 0;
        peak = Math.max(peak, sample);
        bar.style.transform = `scaleY(${(0.25 + (sample / 255) * 0.75).toFixed(2)})`;
      });
      silentWaveTicks = peak < 8 ? silentWaveTicks + 1 : 0;
      // Silence stays still; never substitute a decorative waveform.
    }, WAVE_INTERVAL_MS);
  }

  // ---------- Chat bubbles ----------
  function clearDraftFarmerBubble() {
    if (draftFarmerBubble && draftFarmerBubble.parentNode) {
      draftFarmerBubble.parentNode.removeChild(draftFarmerBubble);
    }
    draftFarmerBubble = null;
  }

  function clearThinkingBubble() {
    if (thinkingBubble && thinkingBubble.parentNode) {
      thinkingBubble.parentNode.removeChild(thinkingBubble);
    }
    thinkingBubble = null;
  }

  function buildRow(kind, text, metaText) {
    const row = document.createElement("div");
    row.className = `msg-row msg-${kind}`;
    const bubble = document.createElement("p");
    bubble.className = `bubble bubble-${kind === "farmer" ? "farmer" : "assistant"}`;
    bubble.textContent = text;
    row.appendChild(bubble);
    if (metaText) {
      const meta = document.createElement("span");
      meta.className = "msg-meta";
      meta.textContent = metaText;
      row.appendChild(meta);
    }
    return row;
  }

  function showDraftFarmerBubble(text) {
    if (!draftFarmerBubble) {
      draftFarmerBubble = buildRow("farmer", text, "");
      draftFarmerBubble.classList.add("msg-draft");
      draftFarmerBubble.setAttribute("aria-live", "off");
      elChatMessages.appendChild(draftFarmerBubble);
    } else {
      const body = draftFarmerBubble.querySelector(".bubble");
      if (body) body.textContent = text;
    }
    scrollChatToBottom();
  }

  function showThinkingBubble() {
    clearThinkingBubble();
    thinkingBubble = buildRow("assistant", t("thinking"), "");
    thinkingBubble.classList.add("msg-thinking");
    thinkingBubble.setAttribute("aria-hidden", "true");
    if (isRecording && draftFarmerBubble && draftFarmerBubble.parentNode) {
      elChatMessages.insertBefore(thinkingBubble, draftFarmerBubble);
    } else {
      elChatMessages.appendChild(thinkingBubble);
    }
    scrollChatToBottom();
  }

  function appendFarmerMessage(text, sttPath, durationMs = 0) {
    addCallLine("farmer", text);
    const parts = ["Farmer"];
    if (durationMs > 0) parts.push(`${(durationMs / 1000).toFixed(1)} s`);
    if (sttPath && sttPath !== "text") parts.push(String(sttPath));
    parts.push(formatTimeNow());
    const row = buildRow("farmer", text, parts.join(" · "));
    if (isRecording && draftFarmerBubble && draftFarmerBubble.parentNode) {
      // A newer recording owns the draft bubble; put the older turn above it.
      elChatMessages.insertBefore(row, draftFarmerBubble);
    } else {
      clearDraftFarmerBubble();
      elChatMessages.appendChild(row);
    }
    scrollChatToBottom();
  }

  function createSpeakerIcon() {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("width", "18");
    svg.setAttribute("height", "18");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("aria-hidden", "true");
    const p1 = document.createElementNS(ns, "polygon");
    p1.setAttribute("points", "11 5 6 9 2 9 2 15 6 15 11 19 11 5");
    const p2 = document.createElementNS(ns, "path");
    p2.setAttribute("d", "M15.54 8.46a5 5 0 0 1 0 7.07");
    svg.appendChild(p1);
    svg.appendChild(p2);
    return svg;
  }

  function appendAssistantMessage(session) {
    clearThinkingBubble();
    const reply = session.reply;
    if (!reply || !reply.text || renderedReplyIds.has(reply.replyId)) return;
    renderedReplyIds.add(reply.replyId);

    const row = buildRow("assistant", reply.text, "KisanLog");
    const bubble = row.querySelector(".bubble");
    if (reply.lang && reply.lang.startsWith("hi")) bubble.setAttribute("lang", "hi");

    const changed = session.changedFields || [];
    if (changed.length > 0) {
      const deltas = document.createElement("div");
      deltas.className = "msg-deltas";
      for (const key of changed) {
        if (!FIELD_LABELS.has(key)) continue;
        const fv = session.report[key];
        const tag = document.createElement("span");
        tag.className = "delta-tag";
        const valText = fv && !fv.missing ? fv.display || String(fv.value ?? "") : "updated";
        tag.textContent = `${FIELD_LABELS.get(key) || String(key)}: ${valText}`;
        deltas.appendChild(tag);
      }
      row.appendChild(deltas);
    }

    const actions = document.createElement("div");
    actions.className = "msg-actions";
    const playBtn = document.createElement("button");
    playBtn.type = "button";
    playBtn.className = "msg-play-btn";
    playBtn.appendChild(createSpeakerIcon());
    const playLabel = document.createElement("span");
    playLabel.textContent = t("listen");
    playBtn.appendChild(playLabel);
    playBtn.addEventListener("click", () => {
      unlockMobileAudio();
      void playReplyTts(reply, session.sessionId);
    });
    actions.appendChild(playBtn);

    const meta = document.createElement("span");
    meta.className = "msg-meta";
    meta.textContent = ` ${formatTimeNow()}`;
    actions.appendChild(meta);
    row.appendChild(actions);

    if (isRecording && draftFarmerBubble && draftFarmerBubble.parentNode) {
      elChatMessages.insertBefore(row, draftFarmerBubble);
    } else {
      elChatMessages.appendChild(row);
    }
    scrollChatToBottom();
  }

  // ---------- TTS playback (one voice at a time) ----------
  function setSpeakingState(speaking) {
    isAgentSpeaking = speaking;
    elPttBtn.classList.toggle("speaking", speaking);
    $("stop-audio").hidden = !speaking && !ttsLoading;
    refreshPttLabel();
    updateSaveButton();
  }

  function stopPlayback() {
    playToken += 1;
    ttsLoading = false;
    if (activeUrl) {
      URL.revokeObjectURL(activeUrl);
      activeUrl = null;
    }
    if (activePlayer) {
      activePlayer.onended = null;
      activePlayer.onerror = null;
      activePlayer.pause();
      activePlayer = null;
    }
    if (activeBufferSource) {
      try {
        activeBufferSource.onended = null;
        activeBufferSource.stop();
      } catch {
        // Already stopped
      }
      activeBufferSource = null;
    }
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    setSpeakingState(false);
  }

  function speakBrowserFallback(text, lang, token) {
    // Competition flow stays Gnani-only; keep readable text on TTS failure.
    if (token !== playToken) return;
    ttsLoading = false; setSpeakingState(false);
    if (inCall) {
      callMuted = true;
      $("call-mute").textContent = "Unmute mic";
      $("call-mute").setAttribute("aria-pressed", "true");
      $("call-notice").textContent = "Agent audio is unavailable. Read the reply, then unmute or type to continue.";
      setCallState("Muted");
    } else setStatus("Agent audio is unavailable. The reply is shown in text.");
  }

  async function playAudioBufferFallback(blob, token) {
    if (!sharedAudioCtx) return false;
    try {
      if (sharedAudioCtx.state === "suspended") await sharedAudioCtx.resume();
      const arr = await blob.arrayBuffer();
      const decoded = await sharedAudioCtx.decodeAudioData(arr);
      if (token !== playToken) return true;
      const src = sharedAudioCtx.createBufferSource();
      src.buffer = decoded;
      src.connect(sharedAudioCtx.destination);
      activeBufferSource = src;
      src.onended = () => {
        if (activeBufferSource === src) activeBufferSource = null;
        if (token === playToken) setSpeakingState(false);
      };
      ttsLoading = false; setSpeakingState(true);
      src.start(0);
      return true;
    } catch {
      return false;
    }
  }

  async function playReplyTts(reply, targetSessionId) {
    if (!reply || !reply.text) return;
    lastReply = reply;
    if (isRecording || sessionStarting) return;
    stopPlayback();
    const token = playToken;
    const lang = reply.lang || "hi-IN";
    ttsLoading = true;
    updateSaveButton();
    $("stop-audio").hidden = false;

    let blob;
    try {
      const qs = new URLSearchParams({
        replyId: reply.replyId,
        sessionId: targetSessionId || sessionId || "",
        lang,
      });
      const resp = await apiFetch(`/api/tts?${qs.toString()}`, {}, 20000);
      if (!resp.ok) throw new Error(`TTS ${resp.status}`);
      blob = await resp.blob();
    } catch {
      speakBrowserFallback(reply.text, lang, token);
      return;
    }
    if (token !== playToken) return;

    const url = URL.createObjectURL(blob);
    activeUrl = url;
    const audio = sharedAudioEl || new Audio();
    let settled = false;
    const fallback = async () => {
      if (settled) return;
      settled = true;
      URL.revokeObjectURL(url);
      if (token !== playToken) return;
      const ok = await playAudioBufferFallback(blob, token);
      if (!ok) speakBrowserFallback(reply.text, lang, token);
    };
    audio.onended = () => {
      settled = true;
      URL.revokeObjectURL(url);
      if (token === playToken) setSpeakingState(false);
    };
    audio.onerror = () => void fallback();
    audio.src = url;
    activePlayer = audio;
    try {
      await audio.play();
      if (token === playToken) { ttsLoading = false; setSpeakingState(true); }
    } catch {
      activePlayer = null;
      await fallback();
    }
  }

  // ---------- Report rendering ----------
  function renderEscalation(esc) {
    const active = Boolean(esc && esc.escalate);
    const callAlert = $("call-alert");
    if (active) {
      if (!wasEscalated) vibrate([40, 50, 40]);
      elEscMsg.textContent = esc.farmerMessage || "";
      const rules = (esc.matchedRules || [])
        .map((r) => `${r.ruleId}: ${r.evidence || "matched observation"} [${(r.sourceIds || []).join(", ")}]`)
        .join(" · ");
      elEscRules.textContent = rules ? `Matched: ${rules}` : "";
      callAlert.textContent = [
        "Flagged for officer review. This is not a diagnosis; no notification has been sent.",
        rules ? `Reason and sources: ${rules}` : "",
      ].filter(Boolean).join(" ");
    }
    elEscBanner.hidden = !active;
    callAlert.hidden = !active;
    elAlertPin.hidden = !active;
    elReportCard.classList.toggle("is-escalated", active);
    elLedgerToggle.classList.toggle("is-alert", active);
    wasEscalated = active;
  }

  function renderFields(session) {
    const changedSet = new Set(session.changedFields || []);
    elFieldsGrid.innerHTML = "";
    let filledCount = 0;
    const nextFieldValues = {};

    for (const [key, label] of FIELD_ORDER) {
      const fv = session.report[key] || { missing: true };
      const curDisp = fv.missing ? "" : fv.display || String(fv.value ?? "");
      if (!fv.missing) {
        filledCount += 1;
        nextFieldValues[key] = curDisp;
      }
      const prevDisp = prevFieldValues[key];
      const wasUpdated = changedSet.has(key) && !fv.missing;
      const hasOldValueDiff = Boolean(wasUpdated && prevDisp && curDisp && prevDisp !== curDisp);

      const card = document.createElement("div");
      card.className = "field-card";
      if (fv.missing) card.classList.add("missing");
      if (wasUpdated) card.classList.add("changed", "flash-turmeric");

      const headRow = document.createElement("div");
      headRow.className = "field-head-row";
      const nameEl = document.createElement("span");
      nameEl.className = "field-name";
      nameEl.textContent = label;
      headRow.appendChild(nameEl);
      if (hasOldValueDiff) {
        const updPill = document.createElement("span");
        updPill.className = "field-updated-pill";
        updPill.textContent = "Updated";
        headRow.appendChild(updPill);
      }

      const valEl = document.createElement("div");
      valEl.className = "field-val";
      if (hasOldValueDiff) {
        const oldDel = document.createElement("del");
        oldDel.className = "field-old";
        oldDel.textContent = prevDisp;
        valEl.appendChild(oldDel);
        const curSpan = document.createElement("span");
        curSpan.textContent = curDisp;
        valEl.appendChild(curSpan);
      } else {
        valEl.textContent = fv.missing ? "Not provided yet" : curDisp;
      }
      card.appendChild(headRow);
      card.appendChild(valEl);

      if (!fv.missing && fv.raw && fv.raw !== curDisp) {
        const rawEl = document.createElement("div");
        rawEl.className = "field-raw";
        rawEl.textContent = `Heard: "${fv.raw}"`;
        card.appendChild(rawEl);
      }
      elFieldsGrid.appendChild(card);
    }

    prevFieldValues = nextFieldValues;
    elReportCount.textContent = String(filledCount);
    elLedgerSummary.textContent = `${filledCount}/6 fields`;
  }

  function updateSaveButton() {
    const busy = isSendingTurn || isRecording || Boolean(pendingVoiceTurn) || restInFlight > 0 || sessionStarting || ttsLoading || isAgentSpeaking;
    const ready = SAVE_STATES.has(sessionState);
    const saved = sessionState === "LOGGED";
    const filled = Object.keys(prevFieldValues).length;
    elSaveBtn.disabled = !ready || busy;
    $("btn-yes").disabled = !ready || busy;
    for (const id of ["btn-no", "btn-repeat"]) $(id).disabled = busy || saved;
    elPttBtn.disabled = Boolean(pendingVoiceTurn) || isSendingTurn || restInFlight > 0 || sessionStarting || saved;
    $("send-text-btn").disabled = busy || saved;
    elLangSelect.disabled = busy || inCall;
    $("report-state").textContent = saved ? "Saved · confirmed report" : ready ? `Ready to confirm · ${filled} of 6 details` : `Incomplete · ${filled} of 6 details`;
    $("save-help").textContent = saved ? "This report is saved on this server. Choose New report to start another." : busy ? "Wait for the current turn to finish before confirming." : ready ? "Review all six details. Missing details remain marked as not provided." : "Describe your crop first. Save becomes available after KisanLog reads back the report.";
    $("call-confirm").disabled = !ready || busy;
    $("call-text-send").disabled = isSendingTurn || isRecording || Boolean(pendingVoiceTurn) || restInFlight > 0 || saved;
    $("call-report-state").textContent = $("report-state").textContent + ". " + $("save-help").textContent;
    $("call-progress").textContent = `${filled} / 6`;
    $("call-fields").replaceChildren();
    FIELD_ORDER.forEach(([key,label]) => {
      const row = document.createElement("div"); const dt = document.createElement("dt"); const dd = document.createElement("dd");
      dt.textContent = label; dd.textContent = prevFieldValues[key] || "Not provided yet";
      if (latestSession?.changedFields?.includes(key)) dd.append(document.createTextNode(" · Updated"));
      row.append(dt,dd); $("call-fields").append(row);
    });
  }

  function renderSession(session, { suppressInitialGreeting = false } = {}) {
    if (!session) return;
    latestSession = session;
    sessionId = session.sessionId;
    sessionState = session.state || "IDLE";
    elFarmerRef.textContent = session.report.farmerRef || "—";

    if (session.reply) {
      lastReply = session.reply;
      const skipGreeting = suppressInitialGreeting && !session.lastTurn && elChatMessages.children.length > 0;
      if (!skipGreeting) {
        appendAssistantMessage(session);
        addCallLine("agent", session.reply.text, session.reply.replyId);
      }
    }

    renderEscalation(session.report.escalation);
    renderFields(session);
    if (sessionState === "LOGGED" && elCall.open) $("call-new").hidden = false;
    updateSaveButton();
    if (sessionState === "LOGGED") { setStatus(t("logged")); if (inCall) finishCall("Report saved on this server. No officer notification was sent."); }

    scrollChatToBottom();
    void refreshOfficerLog();
  }

  // ---------- Officer queue ----------
  function fieldText(rep, key) {
    const fv = rep && rep[key];
    return fv && !fv.missing && fv.display ? fv.display : "-";
  }

  async function refreshOfficerLog() {
    let reports;
    try {
      const resp = await fetch("/api/reports");
      if (!resp.ok) return;
      reports = await resp.json();
    } catch {
      return;
    }
    if (!Array.isArray(reports)) return;
    elOfficerCount.textContent = String(reports.length);
    if (elViewOfficer.hidden) return;

    elOfficerList.innerHTML = "";
    if (reports.length === 0) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No reports logged yet.";
      elOfficerList.appendChild(p);
      return;
    }
    for (const rep of reports) {
      const flagged = Boolean(rep.escalation && rep.escalation.flagged);
      const card = document.createElement("article");
      card.className = "officer-card";
      if (flagged) card.classList.add("flagged");

      const head = document.createElement("div");
      head.className = "officer-card-head";
      const name = document.createElement("span");
      name.textContent = `${rep.farmerRef || "Farmer"} · ${fieldText(rep, "crop")}`;
      const tag = document.createElement("span");
      tag.className = "status-tag";
      tag.textContent = flagged ? "Possible outbreak" : String(rep.status || "draft");
      head.appendChild(name);
      head.appendChild(tag);
      card.appendChild(head);

      const dl = document.createElement("dl");
      dl.className = "officer-fields";
      for (const [key, label] of FIELD_ORDER.slice(1)) {
        const wrap = document.createElement("div");
        const dt = document.createElement("dt");
        dt.textContent = label;
        const dd = document.createElement("dd");
        dd.textContent = fieldText(rep, key);
        wrap.appendChild(dt);
        wrap.appendChild(dd);
        dl.appendChild(wrap);
      }
      card.appendChild(dl);

      const ruleStr = (rep.escalation?.matchedRules || [])
        .map((r) => `${r.ruleId} (${(r.sourceIds || []).join(", ")})`)
        .join(" · ");
      if (ruleStr) {
        const rules = document.createElement("p");
        rules.className = "officer-rules";
        rules.textContent = `Rules: ${ruleStr}`;
        card.appendChild(rules);
      }
      elOfficerList.appendChild(card);
    }
  }

  async function refreshMetrics() {
    try {
      const resp = await fetch("/api/metrics");
      if (!resp.ok) return;
      const m = await resp.json();
      const providers = Object.entries(m.byProvider || {})
        .map(([k, v]) => `${k}: ${v}`)
        .join(", ");
      elMetricsChip.textContent = `LLM calls: ${m.calls}${providers ? ` (${providers})` : ""}${
        m.cacheHits ? ` · cache hits: ${m.cacheHits}` : ""
      }`;
    } catch {
      // Metrics are optional
    }
  }

  // ---------- STT WebSocket ----------
  function flushPendingFrames(finalFlush = false) {
    if ((!isRecording && !finalFlush) || turnMissedWsFrames) return;
    if (!ws || !wsReady || ws.readyState !== WebSocket.OPEN) return;
    if (sentFrameCount > 0 && turnSocket !== ws) {
      // Part of this turn went to an older socket; the new one cannot rebuild it.
      turnMissedWsFrames = true;
      return;
    }
    turnSocket = ws;
    while (sentFrameCount < turnPcmChunks.length) {
      ws.send(turnPcmChunks[sentFrameCount]);
      sentFrameCount += 1;
    }
  }

  function connectSttSocket(forceReconnect = false) {
    if (!streamingAvailable || !voiceConfigured || !sessionId) return;
    if (ws && !forceReconnect && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    if (ws && forceReconnect) {
      try {
        ws.close();
      } catch {
        // Ignore close error on reconnect
      }
      ws = null;
    }
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const qs = new URLSearchParams({ lang: elLangSelect.value });
    if (sessionId) qs.set("sessionId", sessionId);

    wsReady = false;
    const socket = new WebSocket(`${proto}//${location.host}/ws/stt?${qs.toString()}`);
    ws = socket;
    socket.binaryType = "arraybuffer";

    socket.onmessage = (evt) => {
      if (socket !== ws) return;
      let msg;
      try {
        msg = JSON.parse(evt.data);
      } catch {
        return;
      }
      if (msg.type === "ready") {
        wsReady = true;
        sessionId = msg.sessionId || sessionId;
        if (!isRecording) setStatus(t("ready"));
        // Opening-audio fix: frames captured before the handshake go out now, in order.
        flushPendingFrames();
      } else if (msg.type === "fallback") {
        wsReady = false;
        turnMissedWsFrames = true;
        $("call-transport").textContent = "Recorded turns · sent after each pause";
      } else if (msg.type === "partial") {
        setCallPartial(msg.text);
        if (!isRecording) showDraftFarmerBubble(msg.text);
      } else if (msg.type === "turn_final") {
        if (pendingVoiceTurn && pendingVoiceTurn.socket === socket) pendingVoiceTurn.gotFinal = true;
        appendFarmerMessage(msg.text || t("noSpeech"), msg.sttPath || "stream", lastTurnDurationMs);
        showThinkingBubble();
      } else if (msg.type === "error") {
        // Upstream error text is not for farmers; keep it in the console only.
        console.warn("STT stream error:", msg.message);
        failVoice("Speech service failed. Your report is kept; type to continue.");
      } else if (msg.type === "state") {
        const endsTurn = Boolean(pendingVoiceTurn && pendingVoiceTurn.socket === socket) || Boolean(msg.session && msg.session.lastTurn);
        if (endsTurn && pendingVoiceTurn && pendingVoiceTurn.socket === socket) clearPendingVoiceTurn();
        clearThinkingBubble();
        renderSession(msg.session, { suppressInitialGreeting: true });
        if (endsTurn && sessionState !== "LOGGED") {
          if (!isRecording && sessionState !== "LOGGED") setStatus(t("ready"));
          autoPlayReply(msg.session.reply, msg.session.sessionId);
        }
      }
    };

    socket.onclose = () => {
      if (socket === ws) {
        wsReady = false;
      }
      if (isRecording && socket === turnSocket && sentFrameCount > 0) {
        turnMissedWsFrames = true;
      }
      // end_turn went out on this socket but no answer came back: recover via REST.
      if (pendingVoiceTurn && pendingVoiceTurn.socket === socket) {
        void recoverPendingVoiceTurn();
      }
    };
  }

  // ---------- Voice turn sent over WS, waiting for its answer ----------
  function clearPendingVoiceTurn() {
    if (pendingVoiceTurn && pendingVoiceTurn.timer) clearTimeout(pendingVoiceTurn.timer);
    pendingVoiceTurn = null;
    updateSaveButton();
  }

  function startPendingVoiceTurn(chunks, durationMs) {
    clearPendingVoiceTurn();
    const turn = { socket: ws, chunks, durationMs, requestId: activeTurnId, gotFinal: false, epoch: sessionEpoch, timer: null };
    turn.timer = setTimeout(() => {
      if (pendingVoiceTurn !== turn) return;
      // Drop the stuck socket so a late answer cannot double-render, then use REST.
      void recoverPendingVoiceTurn();
    }, VOICE_TURN_TIMEOUT_MS);
    pendingVoiceTurn = turn;
    updateSaveButton();
  }

  async function recoverPendingVoiceTurn() {
    const turn = pendingVoiceTurn;
    if (!turn) return;
    clearPendingVoiceTurn();
    if (turn.epoch !== sessionEpoch) return;
    clearThinkingBubble();
    closeSocket();
    if (inCall) setCallState("Reconnecting");
    await sendRestClipFallback(mergeInt16Buffers(turn.chunks), turn.durationMs, turn.requestId);
  }

  function autoPlayReply(reply, sid) {
    // Never talk over an open mic; the Listen button still plays it later.
    if (!reply || isRecording || sessionState === "LOGGED" || currentView() !== "chat" || (elCall.open && !inCall)) {
      if (reply) lastReply = reply;
      return;
    }
    void playReplyTts(reply, sid);
  }

  function mergeInt16Buffers(chunks) {
    let totalBytes = 0;
    for (const ab of chunks) totalBytes += ab.byteLength;
    const merged = new Uint8Array(totalBytes);
    let offset = 0;
    for (const ab of chunks) {
      merged.set(new Uint8Array(ab), offset);
      offset += ab.byteLength;
    }
    return merged;
  }

  async function sendRestClipFallback(pcmBytes, durationMs = 0, requestId = activeTurnId) {
    restInFlight += 1;
    updateSaveButton();
    $("call-transport").textContent = "Recorded turn · sending clip";
    try {
      await uploadClip(pcmBytes, durationMs, requestId);
    } finally {
      restInFlight -= 1;
      updateSaveButton();
    }
  }

  async function uploadClip(pcmBytes, durationMs, requestId) {
    const reqEpoch = sessionEpoch;
    setStatus(t("uploading"));
    showDraftFarmerBubble(t("uploading"));
    const fd = new FormData();
    fd.append("audio_file", new Blob([pcmBytes], { type: "application/octet-stream" }), "clip.pcm");
    fd.append("lang", elLangSelect.value);
    if (requestId) fd.append("requestId", requestId);
    fd.append("isRawPcm", "true");
    if (sessionId) fd.append("sessionId", sessionId);

    try {
      const resp = await apiFetch("/api/stt-clip", { method: "POST", body: fd });
      if (reqEpoch !== sessionEpoch) return;
      if (!resp.ok) {
        clearDraftFarmerBubble();
        failVoice("Speech service failed. Your report is kept; type to continue.");
        return;
      }
      const payload = await resp.json();
      if (reqEpoch !== sessionEpoch) return;
      if (payload.turn_final) {
        appendFarmerMessage(payload.turn_final.text || t("noSpeech"), "rest", durationMs);
      } else {
        clearDraftFarmerBubble();
      }
      if (payload.state) {
        renderSession(payload.state);
        autoPlayReply(payload.state.reply, payload.state.sessionId);
      }
      if (sessionState !== "LOGGED" && !isRecording) setStatus(t("ready"));
    } catch {
      if (reqEpoch !== sessionEpoch) return;
      clearDraftFarmerBubble();
      failVoice("Connection interrupted. Your report is kept; type to continue.");
    }
  }

  // ---------- Capture ----------
  // Called synchronously inside the press, so Safari lets the context run.
  function primeCaptureCtxInGesture() {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    try {
      if (!captureCtx || captureCtx.state === "closed") {
        captureCtx = new AudioCtx({ sampleRate: 16000 });
        workletLoadedFor = null;
      }
      if (captureCtx.state !== "running") captureCtx.resume().catch(() => {});
    } catch {
      captureCtx = null;
    }
  }

  async function ensureCaptureCtx(preferDeviceRate) {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) throw new Error("no-audio-context");
    if (captureCtx && captureCtx.state !== "closed" && !(preferDeviceRate && captureCtx.sampleRate === 16000)) {
      if (captureCtx.state !== "running") await captureCtx.resume().catch(() => {});
      return captureCtx;
    }
    if (captureCtx && captureCtx.state !== "closed") await captureCtx.close().catch(() => {});
    captureCtx = preferDeviceRate ? new AudioCtx() : new AudioCtx({ sampleRate: 16000 });
    workletLoadedFor = null;
    return captureCtx;
  }

  // One addModule per context, shared by overlapping presses.
  function loadWorklet(ctx) {
    if (workletLoadedFor === ctx) return Promise.resolve();
    if (workletLoading && workletLoading.ctx === ctx) return workletLoading.promise;
    const promise = ctx.audioWorklet.addModule("/audio-worklet.js").then(
      () => {
        workletLoadedFor = ctx;
        workletLoading = null;
      },
      (err) => {
        workletLoading = null;
        throw err;
      },
    );
    workletLoading = { ctx, promise };
    return promise;
  }

  // Stops only this attempt's stream; a newer recording may own the globals.
  function dropStaleStream(stream) {
    for (const tr of stream.getTracks()) tr.stop();
    if (mediaStream === stream) mediaStream = null;
  }

  function captureErrorText(err) {
    const name = err && err.name;
    if (name === "NotAllowedError" || name === "SecurityError") return "Microphone permission denied. Allow it in browser settings, or type instead.";
    if (name === "NotFoundError") return "No microphone found. Connect one, or type instead.";
    if (name === "NotReadableError") return "Microphone is busy. Close other recording apps, or type instead.";
    if (!navigator.mediaDevices?.getUserMedia || !(window.AudioContext || window.webkitAudioContext)) return "Voice capture is unsupported here. Use HTTPS or localhost in a supported browser, or type instead.";
    return t("sttDown");
  }

  function teardownGraph() {
    for (const node of [sourceNode, ...filterNodes, analyserNode, workletNode]) {
      if (node) {
        try {
          node.disconnect();
        } catch {
          // Already disconnected
        }
      }
    }
    if (workletNode) workletNode.port.onmessage = null;
    sourceNode = null;
    filterNodes = [];
    analyserNode = null;
    workletNode = null;
    if (mediaStream) {
      for (const tr of mediaStream.getTracks()) tr.stop();
      mediaStream = null;
    }
  }

  function buildGraph(ctx, stream, mySeq) {
    const source = ctx.createMediaStreamSource(stream);
    // Two 130 Hz high-pass stages cut wind rumble before STT.
    const hp1 = ctx.createBiquadFilter();
    hp1.type = "highpass";
    hp1.frequency.value = 130;
    hp1.Q.value = 0.707;
    const hp2 = ctx.createBiquadFilter();
    hp2.type = "highpass";
    hp2.frequency.value = 130;
    hp2.Q.value = 0.707;

    const analyser = ctx.createAnalyser();
    analyser.fftSize = 32;

    const worklet = new AudioWorkletNode(ctx, "pcm-frames");
    worklet.port.onmessage = (evt) => {
      if (!isRecording || mySeq !== recordingSeq || !evt.data) return;
      if (!micLive) {
        micLive = true;
        recordStartedAt = performance.now();
        setStatus(t("listening"));
        elPttBtn.classList.remove("starting");
        elPttBtn.classList.add("recording");
        elDock.classList.add("is-recording");
        vibrate(25);
        refreshPttLabel();
        showDraftFarmerBubble(t("listening"));
      }
      turnPcmChunks.push(evt.data.buffer);
      flushPendingFrames();
    };

    const silentGain = ctx.createGain();
    silentGain.gain.value = 0;
    source.connect(hp1);
    hp1.connect(hp2);
    hp2.connect(analyser);
    hp2.connect(worklet);
    worklet.connect(silentGain);
    silentGain.connect(ctx.destination);

    sourceNode = source;
    filterNodes = [hp1, hp2, silentGain];
    analyserNode = analyser;
    workletNode = worklet;
  }

  function resetRecordingUi() {
    elPttBtn.classList.remove("recording", "starting");
    elDock.classList.remove("is-recording");
    resetWaveformBars();
    refreshPttLabel();
    updateSaveButton();
  }

  async function startRecording() {
    if (isRecording || isSendingTurn || pendingVoiceTurn || restInFlight > 0 || sessionStarting || sessionState === "LOGGED") return;
    if (isAgentSpeaking || ttsLoading) stopPlayback();
    const startEpoch = sessionEpoch;
    if (!serviceChecked) { try { await checkServices(); } catch (error) { failVoice(error.message); return; } }
    if (startEpoch !== sessionEpoch || currentView() !== "chat") return;
    if (!voiceConfigured) { failVoice("Speech is unavailable on this server. Type a report instead."); return; }
    unlockMobileAudio();
    primeCaptureCtxInGesture();
    vibrate(25);

    const mySeq = ++recordingSeq;
    activeTurnId = crypto.randomUUID();
    turnPcmChunks = [];
    sentFrameCount = 0;
    turnSocket = null;
    turnMissedWsFrames = false;
    micLive = false;
    recordStartedAt = performance.now();
    isRecording = true;
    elPttBtn.classList.add("starting");
    refreshPttLabel();
    updateSaveButton();
    setStatus(t("pttStarting"));

    if (!ws || ws.readyState !== WebSocket.OPEN) connectSttSocket();
    // Armed now, so a hung permission prompt or slow mic cannot record forever.
    autoStopTimer = setTimeout(() => {
      void stopRecording();
    }, MAX_RECORD_MS);

    let attemptStream = null;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          noiseSuppression: true,
          autoGainControl: true,
          echoCancellation: true,
        },
      });
      attemptStream = stream;
      if (!isRecording || mySeq !== recordingSeq) {
        dropStaleStream(stream);
        return;
      }
      mediaStream = stream;

      let ctx = await ensureCaptureCtx(false);
      try {
        await loadWorklet(ctx);
        if (!isRecording || mySeq !== recordingSeq) {
          dropStaleStream(stream);
          return;
        }
        buildGraph(ctx, stream, mySeq);
      } catch (err) {
        if (!isRecording || mySeq !== recordingSeq) {
          dropStaleStream(stream);
          return;
        }
        // Firefox refuses a 16 kHz context fed by a 48 kHz mic (NotSupportedError).
        // The worklet resamples, so retry once at the device rate. Other errors bubble up.
        if (ctx.sampleRate === 16000 && err && err.name === "NotSupportedError") {
          ctx = await ensureCaptureCtx(true);
          await loadWorklet(ctx);
          if (!isRecording || mySeq !== recordingSeq) {
            dropStaleStream(stream);
            return;
          }
          buildGraph(ctx, stream, mySeq);
        } else {
          throw err;
        }
      }

      startWaveform();
    } catch (err) {
      if (attemptStream) dropStaleStream(attemptStream);
      if (mySeq === recordingSeq && isRecording) {
        console.warn("Mic capture failed:", err && err.name, err && err.message);
        isRecording = false;
        tapLatched = false;
        if (autoStopTimer) {
          clearTimeout(autoStopTimer);
          autoStopTimer = null;
        }
        teardownGraph();
        clearDraftFarmerBubble();
        resetRecordingUi();
        failVoice(captureErrorText(err));
      }
    }
  }

  function endCapture() {
    isRecording = false;
    micLive = false;
    recordingSeq += 1;
    tapLatched = false;
    pressStartedRecording = false;
    if (autoStopTimer) {
      clearTimeout(autoStopTimer);
      autoStopTimer = null;
    }
    teardownGraph();
    resetRecordingUi();
    if (captureCtx && captureCtx.state === "running") captureCtx.suspend().catch(() => {});
  }

  // Leaving the chat, hiding the app or starting over throws the clip away instead of sending half a sentence.
  function cancelRecording() {
    if (!isRecording) return;
    endCapture();
    if (ws && wsReady && ws.readyState === WebSocket.OPEN && turnSocket === ws && sentFrameCount > 0) {
      ws.send(JSON.stringify({ type: "cancel" }));
    }
    turnPcmChunks = [];
    closeSocket(); // A late upstream transcript from a cancelled clip must not enter the next turn.
    clearDraftFarmerBubble();
    setStatus(t("ready"));
  }

  async function stopRecording() {
    if (!isRecording) return;
    const elapsedMs = performance.now() - recordStartedAt;
    lastTurnDurationMs = Math.round(elapsedMs);
    vibrate(25);

    // Send every captured frame before the socket hears end_turn.
    flushPendingFrames(true);
    endCapture();

    const socketOk = ws && wsReady && ws.readyState === WebSocket.OPEN;
    if (elapsedMs < MIN_RECORD_MS || turnPcmChunks.length === 0) {
      clearDraftFarmerBubble();
      setStatus(elapsedMs < MIN_RECORD_MS ? t("tooShort") : t("ready"));
      if (socketOk && sentFrameCount > 0) ws.send(JSON.stringify({ type: "cancel" }));
      return;
    }

    if (!turnMissedWsFrames && socketOk && turnSocket === ws && sentFrameCount === turnPcmChunks.length) {
      setStatus(t("processing"));
      if (draftFarmerBubble) showDraftFarmerBubble(t("processing"));
      ws.send(JSON.stringify({ type: "end_turn", requestId: activeTurnId }));
      startPendingVoiceTurn(turnPcmChunks, elapsedMs);
    } else {
      if (socketOk && sentFrameCount > 0) ws.send(JSON.stringify({ type: "cancel" }));
      await sendRestClipFallback(mergeInt16Buffers(turnPcmChunks), elapsedMs);
    }
  }

  // ---------- Text turns ----------
  async function sendTextTurn(text) {
    const trimmed = text.trim();
    if (!trimmed || isSendingTurn || isRecording || pendingVoiceTurn || restInFlight > 0 || sessionStarting || sessionState === "LOGGED") return false;
    stopPlayback();
    const reqEpoch = sessionEpoch;
    isSendingTurn = true;
    updateSaveButton();
    unlockMobileAudio();
    setStatus(t("thinking"));
    appendFarmerMessage(trimmed, "text");
    showThinkingBubble();

    try {
      const resp = await apiFetch("/api/turn-text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sessionId, requestId: crypto.randomUUID(), text: trimmed.slice(0, 1000), lang: speechLang() }),
      });
      if (reqEpoch !== sessionEpoch) return;
      if (!resp.ok) {
        clearThinkingBubble();
        throw new Error("Text service failed");
      }
      const session = await resp.json();
      if (reqEpoch !== sessionEpoch) return;
      clearThinkingBubble();
      renderSession(session);
      if (sessionState !== "LOGGED") setStatus(t("ready"));
      autoPlayReply(session.reply, session.sessionId);
      return true;
    } catch {
      if (reqEpoch === sessionEpoch) {
        clearThinkingBubble();
        elTextInput.value = trimmed;
        if (elCall.open) $("call-text").value = trimmed;
        failVoice("Message could not be confirmed. Your text is kept; check your connection and retry.");
      }
      return false;
    } finally {
      if (reqEpoch === sessionEpoch) {
        isSendingTurn = false;
        updateSaveButton();
      }
    }
  }

  async function startNewReport() {
    closeSocket();
    sessionStarting = true;
    sessionEpoch += 1;
    isSendingTurn = false;
    const reqEpoch = sessionEpoch;
    cancelRecording();
    clearPendingVoiceTurn();
    stopPlayback();
    clearThinkingBubble();
    clearDraftFarmerBubble();
    updateSaveButton();
    setStatus(t("connecting"));
    let session = null;
    try {
      const resp = await apiFetch("/api/session/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang: speechLang() }),
      });
      if (resp.ok) session = await resp.json();
    } catch {
      session = null;
    }
    if (reqEpoch !== sessionEpoch) return false;
    sessionStarting = false;
    if (!session || !session.report || !session.sessionId) {
      // Offline, server error, or a captive portal answering with HTML.
      setStatus(t("offline"));
      updateSaveButton();
      return false;
    }
    {
      lastReply = null;
      prevFieldValues = {};
      wasEscalated = false;
      renderedReplyIds.clear();
      clearDraftFarmerBubble();
      clearThinkingBubble();
      elChatMessages.innerHTML = "";
      renderSession(session);
      setStatus(t("ready"));
      if (inCall) connectSttSocket(true);
      return true;
    }
  }

  function openTypeBox() {
    elTextForm.hidden = false;
    elTypeBtn.setAttribute("aria-expanded", "true");
  }

  // ---------- Event wiring ----------
  // One button: hold >= 350 ms then release = hold-to-talk; quick tap = latch on, tap again to send.
  elPttBtn.addEventListener("pointerdown", (e) => {
    if (e.button !== undefined && e.button !== 0) return;
    e.preventDefault();
    if (!e.isPrimary) return; // a second finger must not stop the recording
    try {
      elPttBtn.setPointerCapture(e.pointerId);
    } catch {
      // Pointer capture is optional
    }
    if (isRecording) {
      pressStartedRecording = false;
      void stopRecording();
      return;
    }
    pressStartedAt = performance.now();
    pressStartedRecording = true;
    tapLatched = false;
    void startRecording();
  });

  elPttBtn.addEventListener("pointerup", () => {
    if (!pressStartedRecording) return;
    pressStartedRecording = false;
    if (!isRecording) return;
    // Hold counts only once the mic is live; a release before that latches instead of discarding.
    if (micLive && performance.now() - pressStartedAt >= HOLD_THRESHOLD_MS) {
      void stopRecording();
    } else {
      tapLatched = true;
      refreshPttLabel();
    }
  });

  elPttBtn.addEventListener("pointercancel", () => {
    if (!pressStartedRecording) return;
    pressStartedRecording = false;
    void stopRecording();
  });

  elPttBtn.addEventListener("contextmenu", (e) => e.preventDefault());

  // A held Enter auto-repeats clicks; only the first press counts.
  elPttBtn.addEventListener("keydown", (e) => {
    if (e.repeat && (e.key === "Enter" || e.key === " ")) e.preventDefault();
  });

  // Keyboard (Enter / Space) produces a click with detail 0.
  elPttBtn.addEventListener("click", (e) => {
    if (e.detail !== 0) return;
    if (isRecording) {
      void stopRecording();
    } else {
      tapLatched = true;
      void startRecording();
    }
  });

  elLangSelect.addEventListener("change", () => {
    closeSocket();
    serviceChecked = false;
    applyCopy();
  });

  elLedgerToggle.addEventListener("click", () => {
    elReportCard.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
    elReportCard.setAttribute("tabindex", "-1");
    elReportCard.focus({ preventScroll: true });
  });

  $("brand-link").addEventListener("click", (e) => {
    e.preventDefault();
    goTo("home");
  });
  elBack.addEventListener("click", () => {
    if (currentView() === "officer" && sessionId) goTo("chat");
    else goTo("home");
  });

  $("btn-start-voice-log").addEventListener("click", () => {
    unlockMobileAudio();
    goTo("chat");
    openTypeBox();
    elTextInput.focus({ preventScroll: true });
  });

  $("btn-hero-officer").addEventListener("click", () => goTo("officer"));

  const elReplay = $("replay");
  const elReplayToggle = $("replay-toggle");
  elReplayToggle.addEventListener("click", () => {
    const paused = elReplay.classList.toggle("is-paused");
    elReplayToggle.setAttribute("aria-pressed", String(paused));
    elReplayToggle.textContent = paused ? "Replay illustration" : "Pause illustration";
  });
  elTabOfficer.addEventListener("click", () => goTo("officer"));
  $("btn-alert-officer").addEventListener("click", () => goTo("officer"));
  elAlertPin.addEventListener("click", () => {
    elEscBanner.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
  });

  elTypeBtn.addEventListener("click", () => {
    const open = elTextForm.hidden;
    elTextForm.hidden = !open;
    elTypeBtn.setAttribute("aria-expanded", String(open));
    if (open) elTextInput.focus();
  });

  elSaveBtn.addEventListener("click", () => void sendTextTurn("Haan, sahi hai"));
  $("btn-yes").addEventListener("click", () => void sendTextTurn("Haan, sahi hai"));
  $("btn-no").addEventListener("click", () => void sendTextTurn("Nahi"));
  $("btn-repeat").addEventListener("click", () => void sendTextTurn("Repeat"));
  $("btn-new-report").addEventListener("click", () => { if (sessionState === "LOGGED" || !latestSession?.lastTurn || confirm("Start a new report? The current draft remains on the server.")) void startNewReport(); });

  $("text-fallback-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const val = elTextInput.value;
    if (!val.trim() || isSendingTurn || isRecording || pendingVoiceTurn || restInFlight > 0 || sessionStarting || sessionState === "LOGGED") return;
    elTextInput.value = "";
    void sendTextTurn(val);
  });

  $("reset-demo-btn").hidden = true;

  window.addEventListener("hashchange", applyView);
  window.addEventListener("popstate", applyView);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      cancelRecording();
      stopPlayback();
    }
  });

  // ---------- Call mode: hands-free turns on top of push-to-talk ----------
  const elCall = $("call-screen");
  const callLines = [];
  const callSeen = new Set();
  let inCall = false;
  let callMuted = false;
  let callState = "Ready";
  let callLaunching = false;
  let callTimer = null;
  let callStartedAt = 0;
  let starting = false;
  let restInFlight = 0;
  let heard = 0;
  let quiet = 0;
  let readChunks = 0;
  let noiseFloor = 300;

  function addCallLine(who, text, id) {
    if (!inCall || !text || (id && callSeen.has(id))) return;
    if (id) callSeen.add(id);
    const name = who === "agent" ? "KisanLog" : "Farmer";
    callLines.push(`${name}: ${text}`);
    const li = document.createElement("li");
    li.className = who;
    const label = document.createElement("strong");
    label.textContent = name;
    li.append(label, document.createTextNode(text));
    $("call-log").append(li);
    li.scrollIntoView({ block: "end" });
    $("call-partial").textContent = "";
  }

  function setCallPartial(text) {
    if (inCall) $("call-partial").textContent = text || "";
  }

  // RMS of new mic frames against a slowly adapting wind-noise floor.
  function detectPause() {
    if (turnPcmChunks.length < readChunks) readChunks = 0;
    for (; readChunks < turnPcmChunks.length; readChunks += 1) {
      const pcm = new Int16Array(turnPcmChunks[readChunks]);
      let sum = 0;
      for (const v of pcm) sum += v * v;
      const rms = Math.sqrt(sum / (pcm.length || 1));
      if (rms > Math.max(600, noiseFloor * 2.5)) {
        heard += 1;
        quiet = 0;
      } else {
        quiet += 1;
        noiseFloor = noiseFloor * 0.95 + rms * 0.05;
      }
    }
    // Frames are 32 ms: about 0.25 s of speech followed by 1.3 s of pause.
    return heard > 8 && quiet > 40;
  }

  function setCallState(state) {
    callState = state;
    $("call-state").textContent = state;
  }

  async function callTick() {
    if (!inCall) return;
    const secs = callStartedAt ? Math.floor((Date.now() - callStartedAt) / 1000) : 0;
    $("call-time").textContent = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2,"0")}`;
    const thinking = Boolean(pendingVoiceTurn) || isSendingTurn || restInFlight > 0 || ttsLoading;
    const next = isAgentSpeaking ? "Speaking" : thinking ? "Processing" : callMuted ? "Muted" : micLive && isRecording ? "Listening" : "Connecting";
    if (next !== callState) setCallState(next);
    $("call-send").textContent = isAgentSpeaking || ttsLoading ? "Stop agent audio" : "Done speaking";
    $("call-send").disabled = !isRecording && !isAgentSpeaking && !ttsLoading;
    if (isRecording) {
      if (detectPause()) void stopRecording();
      else if (micLive && heard <= 8 && performance.now() - recordStartedAt > 15000) {
        cancelRecording(); callMuted = true;
        $("call-notice").textContent = "No speech heard. Unmute when you are ready, or type below.";
        $("call-mute").textContent = "Unmute mic"; $("call-mute").setAttribute("aria-pressed","true");
        setCallState("Muted");
      }
      return;
    }
    if (starting || thinking || isAgentSpeaking || callMuted || sessionStarting) return;
    if (sessionState === "LOGGED") { finishCall("Report saved on this server."); return; }
    starting = true; heard = 0; quiet = 0; readChunks = 0;
    await startRecording();
    starting = false;
  }

  function openCall() {
    goTo("chat");
    if (!elCall.open) elCall.showModal();
    $("call-preflight").hidden = false;
    $("call-active").hidden = true;
    $("call-start").disabled = false;
    $("call-start").textContent = sessionState === "LOGGED" ? "New voice report" : "Start voice session";
    $("call-notice").textContent = "";
    $("call-time").textContent = "0:00";
    $("call-end").textContent = "Close";
    $("call-send").hidden = true; $("call-mute").hidden = true;
    $("call-save").hidden = true; $("call-new").hidden = true;
    setCallState("Ready");
    $("call-start").focus();
  }

  async function startCall() {
    if (callLaunching || inCall) return;
    callLaunching = true; inCall = true; callMuted = false;
    callStartedAt = 0; $("call-start").disabled = true;
    $("call-end").textContent = "End call";
    setCallState("Connecting");
    unlockMobileAudio(); primeCaptureCtxInGesture();
    try {
      await checkServices();
      if (!inCall || !elCall.open) return;
      if (!voiceConfigured) throw new Error("Speech is not configured for this server. Use Type instead.");
      if (sessionState === "LOGGED") { if (!await startNewReport()) throw new Error("Could not start a report. Try again."); }
      else if (!await ensureSession()) throw new Error("Could not connect. Try again.");
      if (!inCall) return;
      // Refresh a preserved draft after a cancelled request without starting a new report.
      const response = await apiFetch(`/api/session/${encodeURIComponent(sessionId)}`, {}, 10000);
      if (!response.ok) throw new Error("This session expired. Close and choose New report.");
      const snapshot = await response.json();
      if (!inCall) return;
      callLines.length = 0; callSeen.clear(); $("call-log").replaceChildren();
      $("call-partial").textContent = "";
      renderSession(snapshot);
      if (!inCall) return;
      $("call-preflight").hidden = true; $("call-active").hidden = false;
      $("call-send").hidden = false; $("call-mute").hidden = false;
      $("call-mute").textContent = "Mute mic"; $("call-mute").setAttribute("aria-pressed","false");
      callStartedAt = Date.now();
      connectSttSocket(true);
      void playReplyTts(lastReply, sessionId);
      clearInterval(callTimer); callTimer = setInterval(() => void callTick(), 150);
      updateSaveButton();
    } catch (error) { if (inCall) finishCall(error.message || "Connection failed. Try typing instead.", "Error"); }
    finally { callLaunching = false; }
  }

  function finishCall(message, state = "Ended") {
    inCall = false; starting = false;
    clearInterval(callTimer); callTimer = null;
    releaseSessionResources();
    setCallState(state);
    $("call-notice").textContent = message;
    $("call-partial").textContent = "";
    $("call-send").hidden = true; $("call-mute").hidden = true;
    $("call-end").textContent = "Close";
    $("call-save").hidden = callLines.length === 0;
    $("call-new").hidden = sessionState !== "LOGGED";
    $("call-start").disabled = false;
    setStatus(state === "Error" ? message : sessionState === "LOGGED" ? "Report saved." : "Ended · draft kept on this server");
  }

  for (const id of ["btn-call","btn-hero-call","header-talk","final-talk"]) $(id).addEventListener("click", openCall);
  $("call-start").addEventListener("click", () => void startCall());
  $("call-type-entry").addEventListener("click", () => { if (inCall) finishCall("Voice ended. Continue by typing."); elCall.close(); openTypeBox(); elTextInput.focus(); });
  $("call-end").addEventListener("click", () => {
    if (inCall) finishCall("Session ended. Unconfirmed details remain a draft. If a save was processing, reopen the session to check its result.");
    else elCall.close();
  });
  $("call-mute").addEventListener("click", () => {
    callMuted = !callMuted;
    if (callMuted) cancelRecording();
    $("call-mute").textContent = callMuted ? "Unmute mic" : "Mute mic";
    $("call-mute").setAttribute("aria-pressed",String(callMuted));
    $("call-notice").textContent = callMuted ? "Microphone off. The current unsent clip was discarded. You can type below." : "";
    if (!isAgentSpeaking) setCallState(callMuted ? "Muted" : "Connecting");
  });
  $("call-send").addEventListener("click", () => {
    if (isAgentSpeaking || ttsLoading) stopPlayback(); else void stopRecording();
  });
  $("stop-audio").addEventListener("click",stopPlayback);
  $("call-confirm").addEventListener("click", () => { if (!$("call-confirm").disabled) void sendTextTurn("Haan, sahi hai"); });
  $("call-text").addEventListener("focus", () => {
    if (!inCall) return;
    callMuted = true; cancelRecording();
    $("call-mute").textContent = "Unmute mic"; $("call-mute").setAttribute("aria-pressed","true");
    setCallState("Muted");
  });
  $("call-text-form").addEventListener("submit", async (event) => {
    event.preventDefault(); const input = $("call-text"); const value = input.value;
    if (!value.trim() || $("call-text-send").disabled) return;
    if (await sendTextTurn(value)) input.value = "";
  });
  $("call-new").addEventListener("click", async () => { if (await startNewReport()) openCall(); });
  elCall.addEventListener("cancel", () => { if (inCall) finishCall("Session ended. Draft kept on this server."); });
  elCall.addEventListener("close", () => { if (inCall) finishCall("Session ended. Draft kept on this server."); });
  window.addEventListener("pagehide", () => { if (inCall) finishCall("Session ended."); else releaseSessionResources(); });
  window.addEventListener("offline", () => failVoice("You are offline. Capture stopped; your current report is kept."));
  $("call-save").addEventListener("click", () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([callLines.join("\n")], { type: "text/plain" }));
    a.download = "kisanlog-call.txt";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && inCall) finishCall("Call ended");
  });

  registerServiceWorker();
  applyCopy();
  applyView();
})();

(() => {
  "use strict";
  const fields = [["Crop","Paddy"],["Sowing date","1 November 2026"],["Growth stage","Tillering"],["Symptom","Yellow leaves"],["Area affected","2 acres"],["Since when","2 weeks"]];
  const instructions = ["Start by filling the report from this example.", "All six details are filled. Now correct only the area.", "Area corrected to 5 acres. The other five details are unchanged.", "Review all six details. Nothing has been saved.", "Example confirmed locally. No report was saved to the server."];
  const actions = ["1. Fill example report", "2. Change area to 5 acres", "3. Review the details", "4. Confirm example", "Example complete"];
  let step = 0;
  const $ = (id) => document.getElementById(id);
  function render() {
    $("demo-fields").replaceChildren();
    fields.forEach(([label,value],i) => {
      const wrap = document.createElement("div");
      const dt = document.createElement("dt"); dt.textContent = label;
      const dd = document.createElement("dd"); dd.textContent = step ? value : "Not provided yet";
      if (i === 4 && step >= 2) { wrap.className = "corrected"; const old = document.createElement("del"); old.textContent = "2 acres"; dd.replaceChildren(old,document.createTextNode(" → 5 acres · Corrected")); }
      wrap.append(dt,dd); $("demo-fields").append(wrap);
    });
    $("demo-status").textContent = ["Not started","6 / 6 details","Area corrected","Ready to confirm","Example confirmed"][step];
    $("demo-instruction").textContent = instructions[step];
    $("demo-next").textContent = actions[step]; $("demo-next").disabled = step === 4;
  }
  $("demo-next").addEventListener("click",() => { step = Math.min(4,step + 1); render(); });
  $("demo-reset").addEventListener("click",() => { step = 0; render(); });
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  function pauseForPreference() { if (motion.matches) { $("replay").classList.add("is-paused"); $("replay-toggle").setAttribute("aria-pressed","true"); $("replay-toggle").textContent = "Replay illustration"; } }
  motion.addEventListener("change", pauseForPreference); pauseForPreference(); render();
})();
