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
      typedOnly: "Odia has no voice support yet. Please type your report.",
      typedOnlyPlaceholder: "Type in Odia…",
      pttStarting: "Starting mic…",
      pttHold: "Release to send",
      pttTap: "Tap again to send",
      listening: "Listening · wind filter on",
      speaking: "Tap the mic to interrupt",
      alertTitle: "Possible outbreak — notify officer now",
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
      you: "You",
      callListening: "Listening…",
      callThinking: "Checking…",
      callSpeaking: "Speaking…",
      callMuted: "Muted",
      callHint: "Tap orb to interrupt",
      callRetry: "Didn't catch that. Please say it again.",
    },
    hi: {
      pttIdle: "बोलने के लिए दबाएँ",
      typedOnly: "ओड़िया में आवाज़ अभी उपलब्ध नहीं है। कृपया टाइप करें।",
      typedOnlyPlaceholder: "ओड़िया में टाइप करें…",
      pttStarting: "माइक चालू हो रहा है…",
      pttHold: "भेजने के लिए छोड़ें",
      pttTap: "भेजने के लिए फिर दबाएँ",
      listening: "सुन रहा है…",
      speaking: "बीच में बोलने के लिए माइक दबाएँ",
      alertTitle: "संभावित प्रकोप — अधिकारी को अभी भेजें",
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
      callListening: "सुन रहा है…",
      callThinking: "देख रहा है…",
      callSpeaking: "बोल रहा है…",
      callMuted: "माइक बंद है",
      callHint: "रोकने के लिए गोले को दबाएँ",
      callRetry: "सुनाई नहीं दिया। फिर से बोलें।",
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
  let lastFieldDeltas = [];

  // Live call (hands-free) state
  let callActive = false;
  let callState = "listening";
  let callMuted = false;
  let callSeq = 0;
  let callStream = null;
  let callNodes = [];
  let callTimerId = null;
  let callStartedAt = 0;
  let callDeltaTimer = null;
  let callWakeLock = null;
  let vad = null;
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
  const elViewCall = $("view-call");
  const elCallTimer = $("call-timer");
  const elCallOrb = $("call-orb");
  const elCallOrbCore = elCallOrb.querySelector(".orb-core");
  const elCallOrbRing = elCallOrb.querySelector(".orb-ring-a");
  const elCallState = $("call-state");
  const elCallHint = $("call-hint");
  const elCallCaption = $("call-caption");
  const elCallDelta = $("call-delta");
  const elCallAlert = $("call-alert");
  const elCallMute = $("call-mute");
  const elCallReportBtn = $("call-report");
  const elCallFieldsPill = $("call-fields-pill");
  const elCallFieldsCount = $("call-fields-count");
  const elCallSheet = $("call-sheet");
  const elCallBackdrop = $("call-backdrop");
  const elCallFieldsGrid = $("call-fields-grid");
  const elCallReportCount = $("call-report-count");

  const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const uiLang = () => (elLangSelect.value.startsWith("hi") ? "hi" : "en");
  const t = (key) => COPY[uiLang()][key] || COPY.en[key] || key;
  const speechLang = () => elLangSelect.value.split(",")[0] || "hi-IN";
  const vibrate = (pattern) => {
    if (typeof navigator.vibrate === "function") navigator.vibrate(pattern);
  };

  function setStatus(text) {
    elStatusPill.textContent = text;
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
    if (h === "call") return callActive ? "call" : "chat";
    return h === "chat" || h === "officer" ? h : "home";
  }

  function applyView() {
    const view = currentView();
    if (view !== "call" && callActive) endCall({ navigate: false });
    elHero.hidden = view !== "home";
    elViewFarmer.hidden = view !== "chat";
    elViewCall.hidden = view !== "call";
    elViewOfficer.hidden = view !== "officer";
    elBack.hidden = view === "home";
    elLedgerToggle.hidden = view !== "chat";
    document.body.classList.toggle("in-chat", view === "chat");
    document.body.classList.toggle("in-call", view === "call");
    document.body.classList.toggle("in-officer", view === "officer");
    document.body.classList.toggle("in-home", view === "home");
    if (view !== "chat" && view !== "call") {
      cancelRecording();
      stopPlayback();
    }
    if (view === "officer") {
      void refreshOfficerLog();
      void refreshMetrics();
    }
    if (view === "chat") scrollChatToBottom(false);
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
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior });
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
    elCallAlert.textContent = t("alertTitle");
    elViewCall.lang = lang;
    elListenLabel.textContent = t("listening");
    refreshPttLabel();
  }

  const isTypedOnly = () => Boolean(elLangSelect.selectedOptions[0]?.dataset.typedOnly);
  const defaultPlaceholder = elTextInput ? elTextInput.placeholder : "";

  function refreshPttLabel() {
    let label = t("pttIdle");
    if (isTypedOnly()) label = t("typedOnly");
    else if (isRecording && !micLive) label = t("pttStarting");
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
      elWaveformBars.classList.toggle("is-idle-fallback", silentWaveTicks > 7);
    }, WAVE_INTERVAL_MS);
  }

  // ---------- Chat bubbles ----------
  function clearDraftFarmerBubble() {
    // An older turn finishing must not wipe the live strip of a newer recording.
    if (window.ClaudeMotion && !isRecording) window.ClaudeMotion.transcript.commitAndDismiss({ delayMs: 150 });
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
    if (window.ClaudeMotion) {
      window.ClaudeMotion.transcript.pushInterim(text, { lang: speechLang() });
      return;
    }
    if (!draftFarmerBubble) {
      draftFarmerBubble = buildRow("farmer", text, "");
      draftFarmerBubble.classList.add("msg-draft");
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
    if (isRecording && draftFarmerBubble && draftFarmerBubble.parentNode) {
      elChatMessages.insertBefore(thinkingBubble, draftFarmerBubble);
    } else {
      elChatMessages.appendChild(thinkingBubble);
    }
    scrollChatToBottom();
  }

  function appendFarmerMessage(text, sttPath, durationMs = 0) {
    const parts = [];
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

    const row = buildRow("assistant", reply.text, "");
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
    refreshPttLabel();
    if (callActive) {
      if (speaking) setCallState("speaking");
      else if (callState === "speaking") setCallState(callMuted ? "muted" : "listening");
    }
  }

  function stopPlayback() {
    playToken += 1;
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
    if (token !== playToken) return;
    if (!("speechSynthesis" in window)) {
      setSpeakingState(false);
      return;
    }
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = lang.startsWith("hi") ? "hi-IN" : "en-IN";
    const done = () => {
      if (token === playToken) setSpeakingState(false);
    };
    utter.onend = done;
    utter.onerror = done;
    setSpeakingState(true);
    // Some voiceless devices never fire onend/onerror; do not leave "speaking" stuck.
    setTimeout(done, Math.min(30000, 2000 + text.length * 90));
    window.speechSynthesis.speak(utter);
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
      src.start(0);
      markReplyAudioStart();
      return true;
    } catch {
      return false;
    }
  }

  async function playReplyTts(reply, targetSessionId) {
    if (!reply || !reply.text || isTypedOnly()) return;
    lastReply = reply;
    if (isRecording) return;
    stopPlayback();
    const token = playToken;
    const lang = reply.lang || "hi-IN";
    setSpeakingState(true);

    let blob;
    try {
      const qs = new URLSearchParams({
        replyId: reply.replyId,
        sessionId: targetSessionId || sessionId || "",
        lang,
      });
      const resp = await fetch(`/api/tts?${qs.toString()}`);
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
      markReplyAudioStart();
    } catch {
      activePlayer = null;
      await fallback();
    }
  }

  // ---------- Report rendering ----------
  function renderEscalation(esc) {
    const active = Boolean(esc && esc.escalate);
    if (active) {
      if (!wasEscalated) vibrate([40, 50, 40]);
      elEscMsg.textContent = esc.farmerMessage || "";
      const rules = (esc.matchedRules || [])
        .map((r) => `${r.ruleId} [${(r.sourceIds || []).join(", ")}]`)
        .join(" · ");
      elEscRules.textContent = rules ? `Matched: ${rules}` : "";
    }
    elEscBanner.hidden = !active;
    elAlertPin.hidden = !active;
    elCallAlert.hidden = !active;
    if (active) elCallDelta.hidden = true;
    elReportCard.classList.toggle("is-escalated", active);
    elLedgerToggle.classList.toggle("is-alert", active);
    wasEscalated = active;
  }

  function renderFields(session) {
    const changedSet = new Set(session.changedFields || []);
    const shakySet = new Set(session.shakyFields || []);
    elFieldsGrid.innerHTML = "";
    let filledCount = 0;
    const nextFieldValues = {};
    const fieldDeltas = [];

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
      if (hasOldValueDiff) fieldDeltas.push(`${label}: ${prevDisp} → ${curDisp}`);

      const card = document.createElement("div");
      card.className = "field-card";
      if (fv.missing) card.classList.add("missing");
      if (wasUpdated) card.classList.add("changed", "flash-turmeric");
      const isShaky = shakySet.has(key) && !fv.missing;
      if (isShaky) card.classList.add("shaky");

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
        valEl.textContent = fv.missing ? "—" : curDisp;
      }
      card.appendChild(headRow);
      card.appendChild(valEl);
      if (isShaky) {
        const row = document.createElement("div");
        row.className = "field-check-row";
        const msg = document.createElement("span");
        msg.className = "field-check-pill";
        msg.textContent = "Please check";
        const fix = document.createElement("button");
        fix.type = "button";
        fix.className = "field-fix-btn";
        fix.textContent = "Fix";
        fix.dataset.fixField = key;
        row.appendChild(msg);
        row.appendChild(fix);
        card.appendChild(row);
      }

      if (!fv.missing && fv.raw && fv.raw !== curDisp) {
        const rawEl = document.createElement("div");
        rawEl.className = "field-raw";
        rawEl.textContent = `Heard: "${fv.raw}"`;
        card.appendChild(rawEl);
      }
      elFieldsGrid.appendChild(card);
    }

    prevFieldValues = nextFieldValues;
    lastFieldDeltas = fieldDeltas;
    elReportCount.textContent = String(filledCount);
    elLedgerSummary.textContent = `${filledCount}/6 fields`;

    // Same cards in the live-call sheet (plain DOM clones, no listeners on them).
    elCallFieldsGrid.innerHTML = "";
    for (const node of elFieldsGrid.children) elCallFieldsGrid.appendChild(node.cloneNode(true));
    elCallReportCount.textContent = String(filledCount);
    elCallFieldsCount.textContent = `${filledCount}/6 fields`;
  }

  function updateSaveButton() {
    const busy = isSendingTurn || isRecording || Boolean(pendingVoiceTurn);
    elSaveBtn.disabled = !SAVE_STATES.has(sessionState) || busy;
    for (const id of ["btn-yes", "btn-no", "btn-repeat"]) $(id).disabled = busy;
  }

  // ---------- Tap "Fix" on a doubtful value ----------
  const FIX_PHRASES = {
    crop: "crop is wrong", sowing_date: "sowing date is wrong", growth_stage: "growth stage is wrong",
    symptom: "symptom is wrong", area_affected: "area is wrong", since_when: "since when is wrong",
  };
  elFieldsGrid.addEventListener("click", (ev) => {
    const btn = ev.target instanceof Element ? ev.target.closest("[data-fix-field]") : null;
    if (!btn) return;
    const phrase = FIX_PHRASES[btn.dataset.fixField];
    if (phrase) void sendTextTurn(phrase);
  });

  // ---------- Judge view: transcript, fields, matched rule, latency ----------
  let turnStartAt = null; // speech end (voice) or send (text)
  let judgeLatency = { replyTextMs: null, audioMs: null, serverMs: null };
  let judgeSession = null;
  const elJudgeToggle = $("judge-toggle");
  const elJudgePanel = $("judge-panel");
  const elJudgeBody = $("judge-body");

  function markTurnStart(offsetMs = 0) {
    // offsetMs back-dates the mark (live call: VAD fires after the trailing silence window).
    turnStartAt = performance.now() - offsetMs;
    judgeLatency = { replyTextMs: null, audioMs: null, serverMs: null };
  }

  function markReplyText(session) {
    if (turnStartAt == null) return;
    judgeLatency.replyTextMs = Math.round(performance.now() - turnStartAt);
    judgeLatency.serverMs = session && session.processingMs != null ? session.processingMs : null;
  }

  function markReplyAudioStart() {
    if (turnStartAt == null) return;
    judgeLatency.audioMs = Math.round(performance.now() - turnStartAt);
    turnStartAt = null;
    renderJudge();
  }

  function judgeRow(label, value) {
    const row = document.createElement("div");
    row.className = "judge-row";
    const k = document.createElement("span");
    k.className = "judge-k";
    k.textContent = label;
    const v = document.createElement("span");
    v.className = "judge-v";
    v.textContent = value;
    row.appendChild(k);
    row.appendChild(v);
    return row;
  }

  function renderJudge(session) {
    if (session) judgeSession = session;
    if (!elJudgePanel || elJudgePanel.hidden || !judgeSession) return;
    const s = judgeSession;
    const turn = s.lastTurn || {};
    const esc = (s.report && s.report.escalation) || {};
    const fmt = (ms) => (ms == null ? "—" : `${ms} ms`);
    elJudgeBody.replaceChildren(
      judgeRow("Heard", turn.transcriptRaw || "—"),
      judgeRow("Normalized", turn.transcriptNormalized || "—"),
      judgeRow("Intent", turn.intent || "—"),
      judgeRow("Changed", (s.changedFields || []).join(", ") || "—"),
      judgeRow("Doubtful", (s.shakyFields || []).join(", ") || "—"),
      judgeRow("Escalate", esc.escalate ? `YES (${esc.level || "?"})` : "no"),
      judgeRow(
        "Matched rule",
        (esc.matchedRules || []).map((r) => `${r.ruleId}${r.evidence ? ` “${r.evidence}”` : ""}`).join(" · ") || "—",
      ),
      judgeRow("Server", fmt(judgeLatency.serverMs)),
      judgeRow("Speech end → reply text", fmt(judgeLatency.replyTextMs)),
      judgeRow("Speech end → reply audio", fmt(judgeLatency.audioMs)),
    );
    for (const [key, label] of FIELD_ORDER) {
      const fv = (s.report && s.report[key]) || { missing: true };
      elJudgeBody.appendChild(
        judgeRow(label, fv.missing ? "—" : `${fv.display || fv.value} (conf ${fv.confidence ?? "?"})`),
      );
    }
  }

  function setJudge(open) {
    elJudgePanel.hidden = !open;
    elJudgeToggle.setAttribute("aria-pressed", String(open));
    renderJudge();
  }
  if (elJudgeToggle) {
    elJudgeToggle.addEventListener("click", () => setJudge(elJudgePanel.hidden));
    if (new URLSearchParams(location.search).get("judge") === "1") {
      elJudgeToggle.hidden = false; // demo aid: shown only when opened with ?judge=1
      setJudge(true);
    }
  }
  window.__kisanJudge = () => ({ latency: { ...judgeLatency }, session: judgeSession });

  function renderSession(session, { suppressInitialGreeting = false } = {}) {
    if (!session) return;
    sessionId = session.sessionId;
    sessionState = session.state || "IDLE";
    elFarmerRef.textContent = session.report.farmerRef || "—";

    if (session.reply) {
      lastReply = session.reply;
      const skipGreeting = suppressInitialGreeting && !session.lastTurn && elChatMessages.children.length > 0;
      if (!skipGreeting) appendAssistantMessage(session);
    }

    renderEscalation(session.report.escalation);
    renderFields(session);
    markReplyText(session);
    renderJudge(session);
    updateSaveButton();
    if (sessionState === "LOGGED") setStatus(t("logged"));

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
        if (dd.textContent === "-") dd.classList.add("is-empty");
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
        if (!isRecording) setStatus(t("ready"));
      } else if (msg.type === "partial") {
        if (window.ClaudeMotion || !isRecording) showDraftFarmerBubble(msg.text);
      } else if (msg.type === "turn_final") {
        if (pendingVoiceTurn && pendingVoiceTurn.socket === socket) pendingVoiceTurn.gotFinal = true;
        appendFarmerMessage(msg.text || t("noSpeech"), msg.sttPath || "stream", lastTurnDurationMs);
        showThinkingBubble();
      } else if (msg.type === "error") {
        // Upstream error text is not for farmers; keep it in the console only.
        console.warn("STT stream error:", msg.message);
        if (!isRecording) setStatus(t("sttDown"));
      } else if (msg.type === "state") {
        const endsTurn = Boolean(msg.session && msg.session.lastTurn);
        if (endsTurn && pendingVoiceTurn && pendingVoiceTurn.socket === socket) clearPendingVoiceTurn();
        clearThinkingBubble();
        renderSession(msg.session, { suppressInitialGreeting: true });
        if (endsTurn) {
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
    const turn = { socket: ws, requestId: activeTurnId, chunks, durationMs, gotFinal: false, epoch: sessionEpoch, timer: null };
    turn.timer = setTimeout(() => {
      if (pendingVoiceTurn !== turn) return;
      // Drop the stuck socket so a late answer cannot double-render, then use REST.
      connectSttSocket(true);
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
    if (turn.gotFinal) {
      // The transcript reached us, so the server took the turn; only the reply was lost.
      clearDraftFarmerBubble();
      setStatus(t("offline"));
      return;
    }
    await sendRestClipFallback(mergeInt16Buffers(turn.chunks), turn.durationMs, turn.requestId);
  }

  function autoPlayReply(reply, sid) {
    if (isTypedOnly()) {
      if (reply) lastReply = reply;
      return;
    }
    // Never talk over an open mic; the Listen button still plays it later.
    if (!reply || isRecording) {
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

  let activeTurnId = null;

  async function sendRestClipFallback(pcmBytes, durationMs = 0, requestId = activeTurnId || crypto.randomUUID()) {
    const reqEpoch = sessionEpoch;
    setStatus(t("uploading"));
    showDraftFarmerBubble(t("uploading"));
    const fd = new FormData();
    fd.append("audio_file", new Blob([pcmBytes], { type: "application/octet-stream" }), "clip.pcm");
    fd.append("lang", elLangSelect.value);
    fd.append("isRawPcm", "true");
    if (sessionId) fd.append("sessionId", sessionId);

    fd.append("requestId", requestId);
    try {
      const resp = await fetch("/api/stt-clip", { method: "POST", body: fd });
      if (reqEpoch !== sessionEpoch) return;
      if (!resp.ok) {
        clearDraftFarmerBubble();
        setStatus(t("sttDown"));
        openTypeBox();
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
      setStatus(t("offline"));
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
    if (name === "NotAllowedError" || name === "SecurityError" || name === "NotFoundError") return t("micDenied");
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
    if (isRecording || callActive) return;
    if (isAgentSpeaking) stopPlayback();
    unlockMobileAudio();
    primeCaptureCtxInGesture();
    vibrate(25);

    const mySeq = ++recordingSeq;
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

      setStatus(t("listening"));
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
        setStatus(captureErrorText(err));
        openTypeBox();
      }
    }
  }

  function endCapture() {
    isRecording = false;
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
    clearDraftFarmerBubble();
    setStatus(t("ready"));
  }

  async function stopRecording() {
    if (!isRecording) return;
    markTurnStart();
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
      if (window.ClaudeMotion || draftFarmerBubble) showDraftFarmerBubble(t("processing"));
      activeTurnId = crypto.randomUUID();
      ws.send(JSON.stringify({ type: "end_turn", requestId: activeTurnId }));
      startPendingVoiceTurn(turnPcmChunks, elapsedMs);
    } else {
      if (socketOk && sentFrameCount > 0) ws.send(JSON.stringify({ type: "cancel" }));
      await sendRestClipFallback(mergeInt16Buffers(turnPcmChunks), elapsedMs, crypto.randomUUID());
    }
  }

  // ---------- Text turns ----------
  async function sendTextTurn(text) {
    const trimmed = text.trim();
    if (!trimmed || isSendingTurn || isRecording || pendingVoiceTurn) return;
    const reqEpoch = sessionEpoch;
    isSendingTurn = true;
    updateSaveButton();
    unlockMobileAudio();
    setStatus(t("thinking"));
    markTurnStart();
    appendFarmerMessage(trimmed, "text");
    showThinkingBubble();

    try {
      const resp = await fetch("/api/turn-text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sessionId, requestId: crypto.randomUUID(), text: trimmed.slice(0, 1000), lang: speechLang() }),
      });
      if (reqEpoch !== sessionEpoch) return;
      if (!resp.ok) {
        clearThinkingBubble();
        setStatus(t("offline"));
        return;
      }
      const session = await resp.json();
      if (reqEpoch !== sessionEpoch) return;
      clearThinkingBubble();
      renderSession(session);
      if (sessionState !== "LOGGED") setStatus(t("ready"));
      autoPlayReply(session.reply, session.sessionId);
    } catch {
      if (reqEpoch === sessionEpoch) {
        clearThinkingBubble();
        setStatus(t("offline"));
      }
    } finally {
      if (reqEpoch === sessionEpoch) {
        isSendingTurn = false;
        updateSaveButton();
      }
    }
  }

  async function startNewReport() {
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
      const resp = await fetch("/api/session/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang: speechLang() }),
      });
      if (resp.ok) session = await resp.json();
    } catch {
      session = null;
    }
    if (reqEpoch !== sessionEpoch) return;
    if (!session || !session.report || !session.sessionId) {
      // Offline, server error, or a captive portal answering with HTML.
      setStatus(t("offline"));
      return;
    }
    {
      lastReply = null;
      prevFieldValues = {};
      wasEscalated = false;
      renderedReplyIds.clear();
      clearDraftFarmerBubble();
      clearThinkingBubble();
      elChatMessages.innerHTML = "";
      if (window.ClaudeMotion) window.ClaudeMotion.greeting.show();
      renderSession(session);
      setStatus(t("ready"));
      connectSttSocket(true);
    }
  }

  function openTypeBox() {
    elTextForm.hidden = false;
    elTypeBtn.setAttribute("aria-expanded", "true");
  }

  // ---------- Live call: hands-free turns with browser-side VAD ----------
  // Own starting values (see contracts/call-mode.md); tune on a real phone in the field.
  const FRAME_MS = 32; // worklet frame = 512 samples at 16 kHz
  const VAD_MIN_THRESHOLD = 0.015;
  const VAD_START_FRAMES = 3;
  const VAD_PREROLL_FRAMES = 10;
  const VAD_END_SILENCE_FRAMES = 22;
  const VAD_MIN_SPEECH_FRAMES = 13;
  const VAD_MAX_FRAMES = Math.round(MAX_RECORD_MS / FRAME_MS);
  const VAD_RESUME_GRACE_MS = 300;
  const CALL_STATE_COPY = {
    listening: "callListening",
    thinking: "callThinking",
    speaking: "callSpeaking",
    muted: "callMuted",
  };

  function resetVad() {
    const floor = vad ? vad.floor : 0.005;
    vad = {
      floor,
      loudRun: 0,
      quietRun: 0,
      inSpeech: false,
      speechFrames: 0,
      preroll: [],
      chunks: [],
      frameCount: 0,
      ignoreUntil: performance.now() + VAD_RESUME_GRACE_MS,
    };
  }

  function setCallState(state) {
    callState = state;
    elCallOrb.dataset.state = state;
    elCallState.textContent = t(CALL_STATE_COPY[state] || "callListening");
    elCallHint.textContent = state === "speaking" ? t("callHint") : "\u00a0";
    elCallOrbRing.style.transform = "";
    elCallOrbCore.style.transform = "";
    if (state === "listening") resetVad();
  }

  function setCallCaption(text, { farmer = false, lang = "" } = {}) {
    if (window.ClaudeMotion) {
      window.ClaudeMotion.captions.push(text || "", { speaker: farmer ? "farmer" : "assistant", lang });
      return;
    }
    elCallCaption.textContent = text || "";
    elCallCaption.classList.toggle("is-farmer", farmer);
    if (lang && lang.startsWith("hi")) elCallCaption.setAttribute("lang", "hi");
    else elCallCaption.removeAttribute("lang");
  }

  function showCallDelta() {
    if (callDeltaTimer) clearTimeout(callDeltaTimer);
    if (wasEscalated || lastFieldDeltas.length === 0) {
      elCallDelta.hidden = true;
      return;
    }
    elCallDelta.textContent = lastFieldDeltas.join(" · ");
    elCallDelta.hidden = false;
    callDeltaTimer = setTimeout(() => {
      elCallDelta.hidden = true;
    }, 3000);
  }

  function openCallSheet(open) {
    elCallSheet.hidden = !open;
    elCallBackdrop.hidden = !open;
    elCallReportBtn.setAttribute("aria-expanded", String(open));
    elCallFieldsPill.setAttribute("aria-expanded", String(open));
  }

  function updateCallTimer() {
    const s = Math.floor((performance.now() - callStartedAt) / 1000);
    elCallTimer.textContent = `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
  }

  function onCallFrame(buffer, rms) {
    if (!callActive || !vad || callState !== "listening") return;
    if (performance.now() < vad.ignoreUntil) return;

    vad.frameCount += 1;
    if (vad.frameCount % 3 === 0) {
      // Orb breathes with the voice: scale 1.00 -> 1.14, updated about every 96 ms.
      const scale = 1 + Math.min(0.14, rms * 2.5);
      elCallOrbRing.style.transform = `scale(${(scale + 0.12).toFixed(3)})`;
      elCallOrbCore.style.transform = `scale(${scale.toFixed(3)})`;
    }

    const threshold = Math.max(VAD_MIN_THRESHOLD, vad.floor * 3);
    const loud = rms > threshold;

    if (!vad.inSpeech) {
      if (!loud) vad.floor = vad.floor * 0.95 + rms * 0.05;
      vad.preroll.push(buffer);
      if (vad.preroll.length > VAD_PREROLL_FRAMES) vad.preroll.shift();
      vad.loudRun = loud ? vad.loudRun + 1 : 0;
      if (vad.loudRun >= VAD_START_FRAMES) {
        vad.inSpeech = true;
        vad.chunks = vad.preroll.slice();
        vad.preroll = [];
        vad.speechFrames = vad.loudRun;
        vad.quietRun = 0;
        setCallCaption("…", { farmer: true });
      }
      return;
    }

    vad.chunks.push(buffer);
    if (loud) {
      vad.speechFrames += 1;
      vad.quietRun = 0;
    } else {
      vad.quietRun += 1;
    }

    if (vad.quietRun >= VAD_END_SILENCE_FRAMES && vad.speechFrames < VAD_MIN_SPEECH_FRAMES) {
      // A cough or a door bang, not a sentence.
      const floor = vad.floor;
      resetVad();
      vad.floor = floor;
      vad.ignoreUntil = 0;
      setCallCaption("");
      return;
    }
    if (vad.quietRun >= VAD_END_SILENCE_FRAMES || vad.chunks.length >= VAD_MAX_FRAMES) {
      markTurnStart(vad.quietRun * FRAME_MS);
      void sendCallTurn(vad.chunks);
    }
  }

  async function sendCallTurn(chunks) {
    const mySeq = callSeq;
    const reqEpoch = sessionEpoch;
    setCallState("thinking");
    vad = null; // nothing is collected while thinking
    const durationMs = chunks.length * FRAME_MS;

    const fd = new FormData();
    fd.append("audio_file", new Blob([mergeInt16Buffers(chunks)], { type: "application/octet-stream" }), "clip.pcm");
    fd.append("lang", elLangSelect.value);
    fd.append("isRawPcm", "true");
    if (sessionId) fd.append("sessionId", sessionId);

    const stale = () => !callActive || mySeq !== callSeq || reqEpoch !== sessionEpoch;
    let payload = null;
    fd.append("requestId", crypto.randomUUID());
    try {
      const resp = await fetch("/api/stt-clip", { method: "POST", body: fd });
      if (resp.ok) payload = await resp.json();
    } catch {
      payload = null;
    }
    if (stale()) return;

    const text = payload && payload.turn_final ? String(payload.turn_final.text || "").trim() : "";
    if (!payload || !text) {
      setCallCaption(""); // drop the farmer's "…" placeholder line first
      setCallCaption(payload ? t("callRetry") : t("offline"));
      setCallState(callMuted ? "muted" : "listening");
      return;
    }

    appendFarmerMessage(text, "call", durationMs);
    setCallCaption(text, { farmer: true });

    if (payload.state) {
      renderSession(payload.state);
      showCallDelta();
      const reply = payload.state.reply;
      if (reply && reply.text) {
        setCallCaption(reply.text, { lang: reply.lang || "" });
        await playReplyTts(reply, payload.state.sessionId);
      }
    }
    if (!stale() && callState === "thinking") setCallState(callMuted ? "muted" : "listening");
  }

  function buildCallGraph(ctx, stream, mySeq) {
    const source = ctx.createMediaStreamSource(stream);
    const hp1 = ctx.createBiquadFilter();
    hp1.type = "highpass";
    hp1.frequency.value = 130;
    hp1.Q.value = 0.707;
    const hp2 = ctx.createBiquadFilter();
    hp2.type = "highpass";
    hp2.frequency.value = 130;
    hp2.Q.value = 0.707;
    const worklet = new AudioWorkletNode(ctx, "pcm-frames");
    worklet.port.onmessage = (evt) => {
      if (mySeq !== callSeq || !evt.data) return;
      onCallFrame(evt.data.buffer, evt.data.rms || 0);
    };
    const silentGain = ctx.createGain();
    silentGain.gain.value = 0;
    source.connect(hp1);
    hp1.connect(hp2);
    hp2.connect(worklet);
    worklet.connect(silentGain);
    silentGain.connect(ctx.destination);
    callNodes = [source, hp1, hp2, worklet, silentGain];
  }

  function releaseCallAudio() {
    for (const node of callNodes) {
      try {
        node.disconnect();
      } catch {
        // Already disconnected
      }
      if (node.port) node.port.onmessage = null;
    }
    callNodes = [];
    if (callStream) {
      for (const tr of callStream.getTracks()) tr.stop();
      callStream = null;
    }
    if (captureCtx && captureCtx.state === "running") captureCtx.suspend().catch(() => {});
  }

  async function startCall() {
    if (callActive || isRecording || isSendingTurn || pendingVoiceTurn) return;
    unlockMobileAudio();
    primeCaptureCtxInGesture();
    stopPlayback();

    const mySeq = ++callSeq;
    callActive = true;
    callMuted = false;
    vad = null;
    elCallMute.setAttribute("aria-pressed", "false");
    elCallMute.setAttribute("aria-label", "Mute mic");
    setCallCaption("");
    elCallDelta.hidden = true;
    elCallAlert.hidden = !wasEscalated;
    openCallSheet(false);
    goTo("call");
    setCallState("thinking");
    elCallState.textContent = t("pttStarting");

    let stream = null;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, noiseSuppression: true, autoGainControl: true, echoCancellation: true },
      });
      if (!callActive || mySeq !== callSeq) {
        for (const tr of stream.getTracks()) tr.stop();
        return;
      }
      callStream = stream;
      let ctx = await ensureCaptureCtx(false);
      try {
        await loadWorklet(ctx);
        if (!callActive || mySeq !== callSeq) return;
        buildCallGraph(ctx, stream, mySeq);
      } catch (err) {
        if (!(ctx.sampleRate === 16000 && err && err.name === "NotSupportedError")) throw err;
        ctx = await ensureCaptureCtx(true);
        await loadWorklet(ctx);
        if (!callActive || mySeq !== callSeq) return;
        buildCallGraph(ctx, stream, mySeq);
      }
    } catch (err) {
      if (stream && stream !== callStream) for (const tr of stream.getTracks()) tr.stop();
      if (mySeq === callSeq && callActive) {
        console.warn("Call mic failed:", err && err.name, err && err.message);
        endCall({ navigate: true });
        setStatus(captureErrorText(err));
        openTypeBox();
      }
      return;
    }

    callStartedAt = performance.now();
    updateCallTimer();
    callTimerId = setInterval(updateCallTimer, 1000);
    vibrate(25);
    setCallState("listening");
    try {
      if (navigator.wakeLock) callWakeLock = await navigator.wakeLock.request("screen");
    } catch {
      callWakeLock = null;
    }
  }

  function endCall({ navigate = true } = {}) {
    if (!callActive) return;
    callActive = false;
    callSeq += 1;
    vad = null;
    releaseCallAudio();
    stopPlayback();
    if (callTimerId) clearInterval(callTimerId);
    callTimerId = null;
    if (callDeltaTimer) clearTimeout(callDeltaTimer);
    openCallSheet(false);
    if (callWakeLock) {
      callWakeLock.release().catch(() => {});
      callWakeLock = null;
    }
    vibrate(25);
    if (navigate) goTo("chat");
  }

  function toggleCallMute() {
    callMuted = !callMuted;
    if (callStream) for (const tr of callStream.getAudioTracks()) tr.enabled = !callMuted;
    elCallMute.setAttribute("aria-pressed", String(callMuted));
    elCallMute.setAttribute("aria-label", callMuted ? "Unmute mic" : "Mute mic");
    if (callMuted && callState === "listening") setCallState("muted");
    else if (!callMuted && callState === "muted") setCallState("listening");
  }

  $("btn-live-call").addEventListener("click", () => void startCall());
  $("call-end").addEventListener("click", () => endCall({ navigate: true }));
  $("call-use-ptt").addEventListener("click", () => endCall({ navigate: true }));
  elCallMute.addEventListener("click", toggleCallMute);
  elCallOrb.addEventListener("click", () => {
    if (callState === "speaking") stopPlayback();
    else if (callState === "muted") toggleCallMute();
  });
  elCallReportBtn.addEventListener("click", () => openCallSheet(elCallSheet.hidden));
  elCallFieldsPill.addEventListener("click", () => openCallSheet(elCallSheet.hidden));
  elCallBackdrop.addEventListener("click", () => openCallSheet(false));
  let sheetStartY = null;
  elCallSheet.addEventListener("pointerdown", (e) => {
    sheetStartY = e.clientY;
  });
  elCallSheet.addEventListener("pointerup", (e) => {
    if (sheetStartY !== null && e.clientY - sheetStartY > 60) openCallSheet(false);
    sheetStartY = null;
  });

  // ---------- Event wiring ----------
  // One button: hold >= 350 ms then release = hold-to-talk; quick tap = latch on, tap again to send.
  const cmCancel = document.getElementById("cm-rec-cancel");
  if (cmCancel) cmCancel.addEventListener("click", () => cancelRecording());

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

  // Languages without Gnani speech (Odia) work as typed text only: no mic, no call, no TTS.
  function applyTypedOnlyMode() {
    const typed = isTypedOnly();
    for (const b of [elPttBtn, $("btn-live-call")]) {
      if (!b) continue;
      b.disabled = typed;
      b.classList.toggle("typed-only", typed);
    }
    elTextInput.placeholder = typed ? t("typedOnlyPlaceholder") : defaultPlaceholder;
    if (typed) {
      stopPlayback();
      elTextForm.hidden = false;
      try {
        if (ws) ws.close();
      } catch {
        // ignore
      }
      ws = null;
      wsReady = false;
    }
    refreshPttLabel();
  }

  elLangSelect.addEventListener("change", () => {
    applyCopy();
    if (isTypedOnly()) applyTypedOnlyMode();
    else {
      applyTypedOnlyMode();
      connectSttSocket(true);
    }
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
    elPttBtn.focus({ preventScroll: true });
  });

  $("btn-hero-officer").addEventListener("click", () => goTo("officer"));

  const elReplay = $("replay");
  const elReplayToggle = $("replay-toggle");
  elReplayToggle.addEventListener("click", () => {
    const paused = elReplay.classList.toggle("is-paused");
    elReplayToggle.setAttribute("aria-pressed", String(paused));
    elReplayToggle.textContent = paused ? "Play replay" : "Pause replay";
  });
  elTabOfficer.addEventListener("click", () => goTo("officer"));
  $("btn-alert-officer").addEventListener("click", () => goTo("officer"));
  // Hide the pinned reminder while the full alert card is already on screen.
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(
      ([entry]) => elAlertPin.classList.toggle("is-redundant", entry.isIntersecting),
      { threshold: 0.5, rootMargin: "0px 0px -180px 0px" }
    ).observe(elEscBanner);
  }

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
  $("btn-new-report").addEventListener("click", () => void startNewReport());

  $("text-fallback-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const val = elTextInput.value;
    if (!val.trim() || isSendingTurn || isRecording || pendingVoiceTurn) return;
    elTextInput.value = "";
    void sendTextTurn(val);
  });

  $("reset-demo-btn").addEventListener("click", async () => {
    try {
      await fetch("/api/reports/reset", { method: "POST" });
    } catch {
      setStatus(t("offline"));
    }
    await startNewReport();
    await refreshOfficerLog();
  });

  window.addEventListener("hashchange", applyView);
  window.addEventListener("popstate", applyView);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      endCall({ navigate: true });
      cancelRecording();
      stopPlayback();
    }
  });

  // Motion layer. Loaded from here because the page keeps exactly one <script> tag
  // (frozen golden test). Same origin, so the CSP allows it; app.js works without it.
  const cmScript = document.createElement("script");
  cmScript.src = "/claude-motion.js";
  cmScript.async = false;
  // Without the motion layer the send arrow stays hidden and Enter adds a newline;
  // keep text sending working on our own.
  cmScript.onerror = () => {
    elTextForm.classList.add("has-text");
    elTextInput.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" || e.shiftKey || e.isComposing) return;
      e.preventDefault();
      if (typeof elTextForm.requestSubmit === "function") elTextForm.requestSubmit();
      else $("send-text-btn").click();
    });
  };
  document.head.appendChild(cmScript);

  registerServiceWorker();
  applyCopy();
  applyView();
  void startNewReport();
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
  render();
})();
