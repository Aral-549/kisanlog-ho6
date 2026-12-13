// Saved theme goes on <html> now, while this script is still in <head>, so a dark page never paints white.
(function applySavedThemeEarly() {
  try {
    if (localStorage.getItem("cm-theme") === "dark") {
      document.documentElement.setAttribute("data-theme", "dark");
      const m = document.querySelector('meta[name="theme-color"]');
      if (m) m.setAttribute("content", "#141413");
    }
  } catch {
    // Storage blocked: stay light
  }
})();

// The rest needs the page body, so it boots once the DOM is parsed.
const bootKisanLog = () => {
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
      savedOnPhone: "Saved on phone · Syncs when signal returns",
      syncing: "Signal back · Syncing saved turns…",
      synced: "Saved turns synced.",
      voiceSaved: "Voice note saved on phone",
      queueDropped: "A saved turn could not be sent and was removed.",
      callNeedsSignal: "Live call needs signal. Use the mic button instead.",
      you: "You",
      callListening: "Listening…",
      callThinking: "Checking…",
      callSpeaking: "Speaking…",
      callMuted: "Muted",
      callHint: "Tap orb to interrupt",
      callRetry: "Didn't catch that. Please say it again.",
      connReset: "कनेक्शन रीसेट हुआ, फिर भेजें · Connection reset, please send again",
      sessionRestarted: "नई रिपोर्ट शुरू हुई, पहले की जानकारी फिर बताएं · Session restarted, please repeat earlier details",
      retry: "Retry",
      micTitle: "Microphone is blocked",
      micHow: "माइक की अनुमति दें → Chrome ⋮ › Site settings › Microphone",
      tryAgain: "Try again",
      typeInstead: "Type instead",
      callBusy: "Finish this message first, then start the call.",
      callMicDenied: "Call could not start. Allow the microphone and try again.",
      placeholder: "Type, or hold the mic to speak",
      heard: "Heard",
      usePtt: "Press to talk",
      callReport: "Report",
      mute: "Mute",
      unmute: "Unmute",
      endCallLabel: "End",
      typedOnly: "Odia has no voice support yet. Please type your report.",
      typedOnlyPlaceholder: "Type in Odia…",
    },
    hi: {
      pttIdle: "बोलने के लिए दबाएँ",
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
      savedOnPhone: "फ़ोन में सेव · सिग्नल आने पर भेजा जाएगा",
      syncing: "सिग्नल आ गया · सेव बातें भेजी जा रही हैं…",
      synced: "सेव बातें भेज दी गईं।",
      voiceSaved: "आवाज़ फ़ोन में सेव है",
      queueDropped: "एक सेव बात भेजी नहीं जा सकी और हटा दी गई।",
      callNeedsSignal: "लाइव कॉल के लिए सिग्नल चाहिए। माइक बटन से बोलें।",
      you: "आप",
      callListening: "सुन रहा है…",
      callThinking: "देख रहा है…",
      callSpeaking: "बोल रहा है…",
      callMuted: "माइक बंद है",
      callHint: "रोकने के लिए गोले को दबाएँ",
      callRetry: "सुनाई नहीं दिया। फिर से बोलें।",
      connReset: "कनेक्शन रीसेट हुआ, फिर भेजें · Connection reset, please send again",
      sessionRestarted: "नई रिपोर्ट शुरू हुई, पहले की जानकारी फिर बताएं · Session restarted, please repeat earlier details",
      retry: "फिर भेजें",
      micTitle: "माइक की अनुमति दें",
      micHow: "माइक की अनुमति दें → Chrome ⋮ › Site settings › Microphone",
      tryAgain: "फिर कोशिश करें",
      typeInstead: "लिखकर भेजें",
      callBusy: "पहले यह संदेश पूरा होने दें, फिर कॉल शुरू करें।",
      callMicDenied: "कॉल शुरू नहीं हुई। माइक की अनुमति देकर फिर कोशिश करें।",
      placeholder: "लिखें, या माइक दबाकर बोलें",
      heard: "सुना",
      usePtt: "बटन दबाकर बोलें",
      callReport: "रिपोर्ट",
      mute: "म्यूट",
      unmute: "माइक चालू",
      endCallLabel: "खत्म",
      typedOnly: "ओड़िया में आवाज़ अभी उपलब्ध नहीं है। कृपया टाइप करें।",
      typedOnlyPlaceholder: "ओड़िया में टाइप करें…",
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
  let wasConfirming = false;
  let lastFieldDeltas = [];
  let lastShakyKey = "";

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
  const elBlockSelect = $("block-select");
  const elBadSignalBtn = $("btn-bad-signal");
  const elOfflinePill = $("offline-pill");
  const elOfflinePillText = $("offline-pill-text");
  const elClusterList = $("cluster-list");
  const elReportToggle = $("report-toggle");
  const elReportBody = $("report-body");

  // Demo-only controls (bad-signal toggle, block picker) show only with ?demo=1.
  const DEMO_UI = new URLSearchParams(location.search).get("demo") === "1";
  const elRadarControls = document.querySelector(".radar-controls");
  if (elRadarControls) elRadarControls.hidden = !DEMO_UI;

  // Field radar (contracts/field-radar.md): offline queue, block, receipt.
  let simulateBadSignal = false;
  let queueSyncing = false;
  let receiptShownFor = null;
  let offlineKey = null;
  const offlineSessions = new Map();
  const BLOCK_KEY = "kisanlog-block";
  const SYMPTOM_KEY_LABELS = {
    yellowing: "Yellowing leaves",
    wilting: "Wilting or drying",
    pests: "Pests or insects",
    holes: "Holes in leaves",
    spots: "Spots on leaves",
    burn: "Burn or browning",
    rot: "Rotting",
  };
  const signalDown = () => simulateBadSignal || navigator.onLine === false;

  const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const uiLang = () => (elLangSelect.value.startsWith("hi") ? "hi" : "en");
  const t = (key) => COPY[uiLang()][key] || COPY.en[key] || key;
  const speechLang = () => elLangSelect.value.split(",")[0] || "hi-IN";
  // Languages without Gnani speech (Odia) are typed text only: no mic, no call, no TTS.
  const isTypedOnly = () => Boolean(elLangSelect.selectedOptions[0]?.dataset.typedOnly);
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
    // #officer is the outbreak dashboard; its data needs the /officer sign-in cookie.
    return h === "chat" || h === "officer" ? h : "home";
  }

  function applyView() {
    const view = currentView();
    if (view === "officer") { location.replace("/officer"); return; }
    if (view !== "call" && callActive) endCall({ navigate: false });
    elHero.hidden = view !== "home";
    elViewFarmer.hidden = view !== "chat";
    elViewCall.hidden = view !== "call";
    elViewOfficer.hidden = view !== "officer";
    elBack.hidden = view === "home";
    elLedgerToggle.hidden = true;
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
    if (view === "chat") {
      if (elChatMessages.children.length) scrollChatToBottom(false);
      else window.scrollTo(0, 0);
    } else window.scrollTo(0, 0);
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
    elTextInput.placeholder = isTypedOnly() ? t("typedOnlyPlaceholder") : t("placeholder");
    $("report-title-text").textContent = lang === "hi" ? "रिपोर्ट" : "Crop report";
    $("report-of").textContent = lang === "hi" ? "/6" : " of 6";
    $("call-use-ptt").textContent = t("usePtt");
    $("call-end-label").textContent = t("endCallLabel");
    $("call-report-label").textContent = t("callReport");
    $("call-mute-label").textContent = callMuted ? t("unmute") : t("mute");
    renderCallFieldsPill();
    if (window.ClaudeMotion && window.ClaudeMotion.captions && window.ClaudeMotion.captions.setLabels) {
      window.ClaudeMotion.captions.setLabels({ farmer: t("you"), assistant: "KisanLog" });
    }
    refreshPttLabel();
    relabelFields();
  }

  function renderCallFieldsPill() {
    elCallFieldsCount.textContent = t("callReport") + " " + elCallReportCount.textContent + "/6";
  }

  const FIELD_LABELS_HI = new Map([
    ["crop", "फसल"],
    ["sowing_date", "बुवाई की तारीख"],
    ["growth_stage", "बढ़वार की अवस्था"],
    ["symptom", "लक्षण"],
    ["area_affected", "प्रभावित क्षेत्र"],
    ["since_when", "कब से"],
  ]);
  const fieldLabel = (key) => (uiLang() === "hi" ? FIELD_LABELS_HI.get(key) : FIELD_LABELS.get(key)) || key;
  function relabelFields() {
    for (const grid of [elFieldsGrid, elCallFieldsGrid]) {
      [...grid.children].forEach((card, i) => {
        const n = card.querySelector(".field-name");
        if (n && FIELD_ORDER[i]) n.textContent = fieldLabel(FIELD_ORDER[i][0]);
      });
    }
  }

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

  function appendNoticeRow({ text, actions = [], cls = "" }) {
    const row = document.createElement("div");
    row.className = "msg-row msg-assistant msg-notice " + cls;
    const card = document.createElement("div");
    card.className = "notice-card";
    card.setAttribute("role", "alert");
    const p = document.createElement("p");
    p.className = "notice-text";
    p.textContent = text;
    card.appendChild(p);
    if (actions.length) {
      const bar = document.createElement("div");
      bar.className = "notice-actions";
      for (const a of actions) {
        const b = document.createElement("button");
        b.type = "button";
        b.className = "btn btn-small " + (a.primary ? "btn-primary" : "btn-secondary");
        b.textContent = a.label;
        b.addEventListener("click", () => {
          if (row.parentNode) row.parentNode.removeChild(row);
          a.onClick();
        });
        bar.appendChild(b);
      }
      card.appendChild(bar);
    }
    row.appendChild(card);
    elChatMessages.appendChild(row);
    scrollChatToBottom();
    return row;
  }

  const elToast = $("ks-toast");
  let toastTimer = 0;
  function showToast(text) {
    elToast.textContent = text;
    elToast.hidden = false;
    void elToast.offsetWidth;
    elToast.classList.add("is-in");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      elToast.classList.remove("is-in");
      setTimeout(() => { elToast.hidden = true; }, 220);
    }, 3400);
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
    return row;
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
        const prev = prevFieldValues[key];
        const lbl = fieldLabel(key);
        tag.textContent = prev && fv && !fv.missing && prev !== valText ? lbl + ": " + prev + " → " + valText : lbl + ": " + valText;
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
      if (reply.phrase) qs.set("phrase", reply.phrase);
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
    elFieldsGrid.innerHTML = "";
    let filledCount = 0;
    const nextFieldValues = {};
    const fieldDeltas = [];
    const shakySet = new Set(session.shakyFields || []);

    for (const [key] of FIELD_ORDER) {
      const fv = session.report[key] || { missing: true };
      const curDisp = fv.missing ? "" : fv.display || String(fv.value ?? "");
      if (!fv.missing) {
        filledCount += 1;
        nextFieldValues[key] = curDisp;
      }
      const prevDisp = prevFieldValues[key];
      const wasUpdated = changedSet.has(key) && !fv.missing;
      const hasOldValueDiff = Boolean(wasUpdated && prevDisp && curDisp && prevDisp !== curDisp);
      if (hasOldValueDiff) fieldDeltas.push(`${fieldLabel(key)}: ${prevDisp} → ${curDisp}`);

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
      nameEl.textContent = fieldLabel(key);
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
        rawEl.textContent = t("heard") + ': "' + fv.raw + '"';
        card.appendChild(rawEl);
      }
      elFieldsGrid.appendChild(card);
    }

    prevFieldValues = nextFieldValues;
    lastFieldDeltas = fieldDeltas;
    // The report card is collapsed by default; open it when a new doubtful value needs a look.
    const shakyKey = [...shakySet].filter((k) => !(session.report[k] || { missing: true }).missing).join(",");
    if (shakyKey && shakyKey !== lastShakyKey) {
      elReportBody.setAttribute("data-open", "true");
      elReportToggle.setAttribute("aria-expanded", "true");
    }
    lastShakyKey = shakyKey;
    elReportCount.textContent = String(filledCount);
    elReportCard.hidden = filledCount === 0;
    if (fieldDeltas.length) {
      elReportCard.classList.remove("flash-turmeric");
      void elReportCard.offsetWidth;
      elReportCard.classList.add("flash-turmeric");
    }
    elLedgerSummary.textContent = `${filledCount}/6 fields`;

    // Same cards in the live-call sheet (plain DOM clones, no listeners on them).
    elCallFieldsGrid.innerHTML = "";
    for (const node of elFieldsGrid.children) elCallFieldsGrid.appendChild(node.cloneNode(true));
    elCallReportCount.textContent = String(filledCount);
    renderCallFieldsPill();
  }

  function updateSaveButton() {
    const busy = isSendingTurn || isRecording || Boolean(pendingVoiceTurn);
    elSaveBtn.disabled = !SAVE_STATES.has(sessionState) || busy;
    for (const id of ["btn-yes", "btn-no", "btn-repeat"]) $(id).disabled = busy;
    const confirming = SAVE_STATES.has(sessionState);
    $("btn-yes").hidden = !confirming;
    $("btn-no").hidden = !confirming;
    if (confirming && !wasConfirming && window.ClaudeMotion) window.ClaudeMotion.composer.toggleTray(true);
    wasConfirming = confirming;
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
  if (elJudgeToggle && elJudgePanel) {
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
      // The first reply of a session is the fixed greeting; /api/tts can rebuild it from the phrase.
      if (!session.lastTurn) lastReply = { ...session.reply, phrase: "greeting" };
      const skipGreeting = suppressInitialGreeting && !session.lastTurn && elChatMessages.children.length > 0;
      if (!skipGreeting) appendAssistantMessage(session);
    }

    markReplyText(session);
    renderJudge(session);
    renderEscalation(session.report.escalation);
    renderFields(session);
    updateSaveButton();
    if (sessionState === "LOGGED") {
      setStatus(t("logged"));
      showSavedReport(session);
      void showReceipt(session.sessionId);
    }

    scrollChatToBottom();
    void refreshOfficerLog();
  }

  function filterOfficerCards() {
    const q = $("officer-search").value.trim().toLowerCase();
    for (const card of elOfficerList.querySelectorAll(".officer-card")) card.hidden = !card.textContent.toLowerCase().includes(q);
  }

  // ---------- My saved reports (kept in this browser) ----------
  const userKey = () => `kisanlog-reports:${localStorage.getItem("kisanlog-user") || ""}`;
  function savedReports() {
    try { return JSON.parse(localStorage.getItem(userKey())) || []; } catch { return []; }
  }
  function reportTable(item) {
    const dl = document.createElement("dl");
    for (const [label, value] of item.rows) {
      const wrap = document.createElement("div");
      const dt = document.createElement("dt"); dt.textContent = label;
      const dd = document.createElement("dd"); dd.textContent = value;
      wrap.append(dt, dd); dl.append(wrap);
    }
    return dl;
  }
  function renderMyReports() {
    const list = savedReports();
    $("my-count").textContent = list.length;
    $("menu-my-count").textContent = String(list.length);
    $("my-list").replaceChildren(...list.map((item) => {
      const d = document.createElement("details");
      const s = document.createElement("summary"); s.textContent = item.title;
      d.append(s, reportTable(item));
      return d;
    }));
  }
  function showSavedReport(session) {
    const rows = FIELD_ORDER.map(([key, label]) => {
      const fv = session.report[key] || { missing: true };
      return [typeof label === "string" ? label : label.en || key, fv.missing ? "Not provided" : fv.display || String(fv.value ?? "")];
    });
    const item = { id: session.sessionId, title: `${new Date().toLocaleString()} · ${rows[0][1]}`, rows };
    const list = savedReports();
    if (list.some((r) => r.id === item.id)) return;
    try { localStorage.setItem(userKey(), JSON.stringify([item, ...list].slice(0, 20))); } catch { /* storage blocked */ }
    renderMyReports();
    const card = document.createElement("section");
    card.className = "saved-card";
    const title = document.createElement("h3"); title.textContent = "Report saved";
    const again = document.createElement("button");
    again.type = "button"; again.className = "btn btn-primary"; again.textContent = "Start another report";
    again.addEventListener("click", () => void startNewReport());
    card.append(title, reportTable(item), again);
    elChatMessages.appendChild(card);
  }

  // ---------- Officer queue ----------
  function fieldText(rep, key) {
    const fv = rep && rep[key];
    return fv && !fv.missing && fv.display ? fv.display : "-";
  }

  function symptomKeyLabel(key) {
    if (SYMPTOM_KEY_LABELS[key]) return SYMPTOM_KEY_LABELS[key];
    return key.startsWith("text:") ? `"${key.slice(5)}"` : key;
  }

  function shortTime(iso) {
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "-";
    return d.toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  }

  function renderClusters(clusters) {
    elClusterList.innerHTML = "";
    elClusterList.hidden = clusters.length === 0;
    for (const c of clusters) {
      const card = document.createElement("article");
      card.className = "cluster-card";
      const strip = document.createElement("p");
      strip.className = "cluster-strip";
      strip.textContent = "Block-level outbreak cluster";
      const title = document.createElement("h2");
      title.className = "cluster-title";
      title.textContent = `${c.block} · ${symptomKeyLabel(c.symptomKey)}`;
      const meta = document.createElement("p");
      meta.className = "cluster-meta";
      meta.textContent = `${c.farmerRefs.length} farmers within 48 h of each other · ${shortTime(c.firstAt)} to ${shortTime(c.lastAt)}`;
      const who = document.createElement("p");
      who.className = "cluster-farmers";
      who.textContent = c.farmerRefs.join(", ");
      const note = document.createElement("p");
      note.className = "cluster-note";
      note.textContent = "Each report may look mild alone. Review the block together.";
      card.append(strip, title, meta, who, note);
      elClusterList.appendChild(card);
    }
  }

  function historyDiffs(rep) {
    return (rep.history || [])
      .filter((h) => h && h.old !== null && h.old !== undefined && h.old !== "" && String(h.old) !== String(h.new))
      .map((h) => ({ label: FIELD_LABELS.get(h.field) || String(h.field), old: String(h.old), new: String(h.new) }));
  }

  function showOfficerSignIn() {
    elClusterList.hidden = true;
    const p = document.createElement("p");
    p.className = "muted";
    p.append("Reports are for signed-in officers. ");
    const a = document.createElement("a");
    a.href = "/officer";
    a.textContent = "Sign in on the officer portal";
    p.append(a, ", then come back here.");
    elOfficerList.replaceChildren(p);
    if (window.OfficerDashboard) window.OfficerDashboard.setLogs([], { clusters: [] });
  }

  async function refreshOfficerLog() {
    // Reports need the officer cookie (PR #9); farmers never call this, so no 401 noise.
    if (elViewOfficer.hidden) return;
    let reports;
    let clusters = [];
    try {
      const [resp, cResp] = await Promise.all([
        fetch("/api/reports"),
        fetch("/api/clusters").catch(() => null),
      ]);
      if (resp.status === 401) {
        showOfficerSignIn();
        return;
      }
      if (!resp.ok) return;
      reports = await resp.json();
      if (cResp && cResp.ok) {
        const c = await cResp.json();
        if (Array.isArray(c)) clusters = c;
      }
    } catch {
      return;
    }
    if (!Array.isArray(reports)) return;
    elOfficerCount.textContent = String(reports.length);
    const flaggedCount = reports.filter((r) => r.escalation && r.escalation.flagged).length;
    $("officer-stats").replaceChildren(...[["Total reports", reports.length], ["Need review", flaggedCount], ["Not flagged", reports.length - flaggedCount]].map(([label, value]) => {
      const box = document.createElement("div");
      const num = document.createElement("strong"); num.textContent = value;
      const cap = document.createElement("span"); cap.textContent = label;
      box.append(num, cap);
      return box;
    }));
    if (elViewOfficer.hidden) return;

    renderClusters(clusters);
    if (window.OfficerDashboard) window.OfficerDashboard.setLogs(reports, { clusters });
    const inCluster = new Set(clusters.flatMap((c) => c.reportIds || []));
    elOfficerList.innerHTML = "";
    if (reports.length === 0) {
      const p = document.createElement("p");
      p.className = "muted";
      p.textContent = "No reports logged yet.";
      elOfficerList.appendChild(p);
      return;
    }
    queueMicrotask(filterOfficerCards);
    for (const rep of reports) {
      const flagged = Boolean(rep.escalation && rep.escalation.flagged);
      const clustered = inCluster.has(rep.reportId);
      const card = document.createElement("article");
      card.className = "officer-card";
      if (flagged) card.classList.add("flagged");
      if (clustered) card.classList.add("clustered");

      const head = document.createElement("div");
      head.className = "officer-card-head";
      const name = document.createElement("span");
      name.textContent = `${rep.farmerRef || "Farmer"} · ${fieldText(rep, "crop")}${rep.block ? ` · ${rep.block}` : ""}`;
      const tags = document.createElement("span");
      tags.className = "officer-tags";
      const tag = document.createElement("span");
      tag.className = "status-tag";
      tag.textContent = flagged ? "Possible outbreak" : String(rep.status || "draft");
      tags.appendChild(tag);
      if (clustered) {
        const ctag = document.createElement("span");
        ctag.className = "status-tag cluster-tag";
        ctag.textContent = "Block cluster";
        tags.appendChild(ctag);
      }
      head.appendChild(name);
      head.appendChild(tags);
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

      card.dataset.flagged = String(flagged);
      // Fields to check first on the call-back: heard in noise or with low STT confidence.
      const verify = FIELD_ORDER.filter(([key]) => rep[key] && !rep[key].missing && rep[key].lowConfidence);
      if (verify.length > 0) {
        const box = document.createElement("ul");
        box.className = "officer-verify";
        for (const [key, label] of verify) {
          const li = document.createElement("li");
          const vtag = document.createElement("span");
          vtag.className = "verify-tag";
          vtag.textContent = "Verify";
          li.appendChild(vtag);
          li.appendChild(document.createTextNode(` ${label}: ${rep[key].verifyReason || "check on call-back"}`));
          box.appendChild(li);
        }
        card.appendChild(box);
      }

      // Voice corrections, kept as said (history is append-only on the server).
      const diffs = historyDiffs(rep);
      if (diffs.length > 0) {
        const box = document.createElement("ul");
        box.className = "officer-diffs";
        box.setAttribute("aria-label", "Voice corrections");
        for (const d of diffs) {
          const li = document.createElement("li");
          const lbl = document.createElement("span");
          lbl.className = "diff-label";
          lbl.textContent = `${d.label}: `;
          const del = document.createElement("del");
          del.textContent = d.old;
          const ins = document.createElement("ins");
          ins.textContent = d.new;
          li.append(lbl, del, document.createTextNode(" → "), ins);
          box.appendChild(li);
        }
        card.appendChild(box);
      }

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
    return;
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
    if ((!isRecording && !finalFlush) || turnMissedWsFrames || signalDown()) return;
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
    if (simulateBadSignal) return;
    if (isTypedOnly()) {
      // No speech service for this language: keep no socket open.
      if (ws) {
        try {
          ws.close();
        } catch {
          // ignore
        }
      }
      ws = null;
      wsReady = false;
      return;
    }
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
        if (!isRecording) setStatus(t("ready"));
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
    if (mustQueue()) {
      await queueClip(pcmBytes, durationMs, requestId, sessionId);
      return;
    }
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
      const resp = await withSessionRecovery((sid) => {
        if (sid) fd.set("sessionId", sid);
        return fetch("/api/stt-clip", { method: "POST", body: fd });
      }, sessionId);
      if (reqEpoch !== sessionEpoch) return;
      if (!resp.ok) {
        clearDraftFarmerBubble();
        setStatus(t("ready"));
        showToast(resp.status === 503 ? t("sttDown") : t("connReset"));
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
      // Network dropped: keep the clip on the phone under the same requestId.
      await queueClip(pcmBytes, durationMs, requestId, fd.get("sessionId") || null);
    }
  }

  async function queueClip(pcmBytes, durationMs, requestId, sid) {
    clearDraftFarmerBubble();
    const row = appendFarmerMessage(t("voiceSaved"), "saved on phone", durationMs);
    row.classList.add("is-queued");
    await enqueueTurn(
      {
        id: requestId,
        kind: "clip",
        sessionId: sid,
        sttLang: elLangSelect.value,
        lang: speechLang(),
        pcm: pcmBytes.buffer.slice(pcmBytes.byteOffset, pcmBytes.byteOffset + pcmBytes.byteLength),
        durationMs: Math.round(durationMs),
      },
      row,
    );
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

  function isMicDenied(err) {
    const n = err && err.name;
    return n === "NotAllowedError" || n === "SecurityError" || n === "NotFoundError";
  }

  function showMicBlockedCard(onRetry) {
    const old = elChatMessages.querySelector(".msg-mic-blocked");
    if (old && old.parentNode) old.parentNode.removeChild(old);
    appendNoticeRow({
      cls: "msg-mic-blocked",
      text: t("micTitle") + "\n" + t("micHow"),
      actions: [
        { label: t("tryAgain"), primary: true, onClick: onRetry },
        { label: t("typeInstead"), onClick: () => elTextInput.focus() },
      ],
    });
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
        if (!window.ClaudeMotion) showDraftFarmerBubble(t("listening"));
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

    if (!signalDown() && (!ws || ws.readyState !== WebSocket.OPEN)) connectSttSocket();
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
        setStatus(t("ready"));
        if (isMicDenied(err)) showMicBlockedCard(() => { tapLatched = true; void startRecording(); });
        else showToast(t("sttDown"));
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

    if (mustQueue()) {
      // No signal (real or simulated): keep the whole clip on the phone.
      if (socketOk && sentFrameCount > 0) ws.send(JSON.stringify({ type: "cancel" }));
      const pcm = mergeInt16Buffers(turnPcmChunks);
      turnPcmChunks = [];
      await queueClip(pcm, elapsedMs, crypto.randomUUID(), sessionId);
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

  // ---------- Offline field queue (IndexedDB, memory fallback) ----------
  const QUEUE_DB = "kisanlog-queue";
  const QUEUE_STORE = "turns";
  let queueDbPromise = null;
  let queueSeq = 0;
  let queuedCount = 0;
  const memQueue = new Map();
  const queuedRows = new Map();

  function openQueueDb() {
    if (queueDbPromise) return queueDbPromise;
    queueDbPromise = new Promise((resolve) => {
      if (!("indexedDB" in window)) {
        resolve(null);
        return;
      }
      let req;
      try {
        req = indexedDB.open(QUEUE_DB, 1);
      } catch {
        resolve(null);
        return;
      }
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(QUEUE_STORE)) db.createObjectStore(QUEUE_STORE, { keyPath: "id" });
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
      req.onblocked = () => resolve(null);
    });
    return queueDbPromise;
  }

  function idbRun(db, mode, fn) {
    return new Promise((resolve, reject) => {
      const tx = db.transaction(QUEUE_STORE, mode);
      const req = fn(tx.objectStore(QUEUE_STORE));
      tx.oncomplete = () => resolve(req ? req.result : undefined);
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
    });
  }

  async function queueAll() {
    const byId = new Map(memQueue);
    const db = await openQueueDb();
    if (db) {
      try {
        for (const it of await idbRun(db, "readonly", (s) => s.getAll())) byId.set(it.id, it);
      } catch {
        // Private mode or quota: memory copy only
      }
    }
    const items = [...byId.values()].sort((a, b) => a.seq - b.seq);
    queuedCount = items.length;
    return items;
  }

  async function queuePut(item) {
    queueSeq += 1;
    item.seq = Date.now() * 1000 + (queueSeq % 1000);
    queuedCount += 1;
    const db = await openQueueDb();
    if (db) {
      try {
        await idbRun(db, "readwrite", (s) => s.put(item));
        return;
      } catch {
        // Fall through to memory
      }
    }
    memQueue.set(item.id, item);
  }

  async function queueDelete(id) {
    memQueue.delete(id);
    const db = await openQueueDb();
    if (db) {
      try {
        await idbRun(db, "readwrite", (s) => s.delete(id));
      } catch {
        // Already gone
      }
    }
  }

  async function refreshOfflinePill() {
    const n = (await queueAll()).length;
    const down = signalDown();
    elOfflinePill.hidden = n === 0 && !down && !queueSyncing;
    elOfflinePill.classList.toggle("is-syncing", queueSyncing);
    if (queueSyncing) elOfflinePillText.textContent = t("syncing");
    else if (n > 0) elOfflinePillText.textContent = `${t("savedOnPhone")} (${n})`;
    else elOfflinePillText.textContent = t("savedOnPhone");
  }

  async function enqueueTurn(item, row) {
    if (!item.sessionId) {
      item.offlineKey = item.offlineKey || currentOfflineKey();
      item.block = item.block || elBlockSelect.value;
    }
    if (row) queuedRows.set(item.id, row);
    await queuePut(item);
    setStatus(t("savedOnPhone"));
    await refreshOfflinePill();
    // Signal may already be back (a fetch failed on a flaky link); try at once.
    if (!signalDown()) void syncQueue();
  }

  const mustQueue = () => signalDown() || queueSyncing || queuedCount > 0;

  // Each report started without signal gets its own key, so two offline farmers never share a session.
  function currentOfflineKey() {
    if (sessionId) return null;
    if (!offlineKey) offlineKey = crypto.randomUUID();
    return offlineKey;
  }

  async function sessionForOfflineKey(item) {
    const key = item.offlineKey || "legacy";
    if (offlineSessions.has(key)) return offlineSessions.get(key);
    try {
      const resp = await fetch("/api/session/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang: item.lang || speechLang(), block: item.block || elBlockSelect.value }),
      });
      if (!resp.ok) return null;
      const session = await resp.json();
      if (!session || !session.sessionId || !session.report) return null;
      offlineSessions.set(key, session.sessionId);
      if (!sessionId && item.offlineKey && item.offlineKey === offlineKey) {
        // The report on screen: adopt its new server session.
        offlineKey = null;
        renderSession(session, { suppressInitialGreeting: true });
        connectSttSocket(true);
      }
      return session.sessionId;
    } catch {
      return null;
    }
  }

  async function sendQueuedItem(item) {
    let resp;
    try {
      if (item.kind === "clip") {
        const fd = new FormData();
        fd.append("audio_file", new Blob([item.pcm], { type: "application/octet-stream" }), "clip.pcm");
        fd.append("lang", item.sttLang || "hi-IN,en-IN");
        fd.append("isRawPcm", "true");
        fd.append("sessionId", item.sessionId);
        fd.append("requestId", item.id);
        resp = await fetch("/api/stt-clip", { method: "POST", body: fd });
      } else {
        resp = await fetch("/api/turn-text", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sessionId: item.sessionId, requestId: item.id, text: item.text, lang: item.lang }),
        });
      }
    } catch {
      return { result: "retry" };
    }
    if (resp.ok) {
      try {
        return { result: "ok", data: await resp.json() };
      } catch {
        return { result: "retry" };
      }
    }
    // 5xx and 429 may pass; keep the turn. Other errors will never succeed.
    if (resp.status >= 500 || resp.status === 429) return { result: "retry" };
    return { result: "drop" };
  }

  function markRowSynced(row, transcript) {
    if (!row) return;
    const meta = row.querySelector(".msg-meta");
    if (meta) meta.textContent = meta.textContent.replace("saved on phone", "synced");
    if (transcript !== undefined) {
      const bubble = row.querySelector(".bubble");
      if (bubble) bubble.textContent = transcript || t("noSpeech");
    }
    row.classList.remove("is-queued");
  }

  async function syncQueue() {
    if (queueSyncing || signalDown()) return;
    let items = await queueAll();
    if (items.length === 0) {
      await refreshOfflinePill();
      return;
    }
    queueSyncing = true;
    await refreshOfflinePill();
    setStatus(t("syncing"));
    let lastView = null;
    let dropped = false;
    let stopped = false;
    try {
      while (!signalDown()) {
        items = await queueAll();
        if (items.length === 0) break;
        const item = items[0];
        if (!item.sessionId) {
          const sid = await sessionForOfflineKey(item);
          if (!sid) {
            stopped = true;
            break;
          }
          item.sessionId = sid;
        }
        const res = await sendQueuedItem(item);
        if (res.result === "retry") {
          stopped = true;
          break;
        }
        await queueDelete(item.id);
        const row = queuedRows.get(item.id);
        queuedRows.delete(item.id);
        if (res.result === "drop") {
          dropped = true;
          if (row) row.classList.add("is-dropped");
          continue;
        }
        const view = item.kind === "clip" ? res.data.state : res.data;
        markRowSynced(row, item.kind === "clip" ? res.data.turn_final?.text : undefined);
        if (view && view.sessionId === sessionId) {
          renderSession(view);
          lastView = view;
        }
      }
    } finally {
      queueSyncing = false;
    }
    await refreshOfflinePill();
    if (dropped) setStatus(t("queueDropped"));
    else if (stopped) setStatus(signalDown() ? t("savedOnPhone") : t("offline"));
    else if (sessionState !== "LOGGED") setStatus(t("synced"));
    if (lastView && !stopped) autoPlayReply(lastView.reply, lastView.sessionId);
  }

  function setBadSignal(on) {
    simulateBadSignal = on;
    elBadSignalBtn.setAttribute("aria-pressed", String(on));
    elBadSignalBtn.textContent = on ? "Bad signal on · tap to restore" : "Simulate bad signal";
    document.body.classList.toggle("signal-down", signalDown());
    if (on) {
      if (ws) {
        try {
          ws.close();
        } catch {
          // Ignore
        }
      }
      setStatus(t("savedOnPhone"));
      void refreshOfflinePill();
    } else {
      onSignalBack();
    }
  }

  function onSignalBack() {
    document.body.classList.toggle("signal-down", signalDown());
    if (signalDown()) return;
    void (async () => {
      if (!sessionId && queuedCount === 0) {
        await startNewReport();
      } else {
        // With no session yet, a socket would make a stray server session; sync adopts one first.
        if (sessionId) connectSttSocket(true);
        await syncQueue();
        if (!sessionId && queuedCount === 0) await startNewReport();
      }
      await refreshOfflinePill();
    })();
  }

  // ---------- Field receipt (shown once the report is logged) ----------
  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // Older browser or no permission: textarea fallback
    }
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch {
      ok = false;
    }
    ta.remove();
    return ok;
  }

  async function showReceipt(sid) {
    if (!sid || receiptShownFor === sid) return;
    receiptShownFor = sid;
    const reqEpoch = sessionEpoch;
    let rc;
    try {
      const resp = await fetch(`/api/receipt/${encodeURIComponent(sid)}`);
      if (!resp.ok) throw new Error(String(resp.status));
      rc = await resp.json();
    } catch {
      receiptShownFor = null;
      return;
    }
    if (reqEpoch !== sessionEpoch || sid !== sessionId || !rc || !rc.text) return;

    const card = document.createElement("article");
    card.className = "receipt-card";
    if (rc.escalated) card.classList.add("is-escalated");
    card.setAttribute("aria-label", "Field receipt");

    const head = document.createElement("header");
    head.className = "receipt-head";
    const kicker = document.createElement("span");
    kicker.className = "receipt-kicker";
    kicker.textContent = "Field receipt";
    const caseEl = document.createElement("span");
    caseEl.className = "receipt-case";
    caseEl.textContent = `#${rc.caseNo}`;
    const tag = document.createElement("span");
    tag.className = "status-tag";
    tag.textContent = rc.escalated ? "Escalated" : "Logged";
    head.append(kicker, caseEl, tag);

    const body = document.createElement("p");
    body.className = "receipt-text";
    if ((rc.lang || "").startsWith("hi")) body.setAttribute("lang", "hi");
    body.textContent = rc.text;

    const actions = document.createElement("div");
    actions.className = "receipt-actions";
    const playBtn = document.createElement("button");
    playBtn.type = "button";
    playBtn.className = "btn btn-primary btn-small";
    playBtn.appendChild(createSpeakerIcon());
    playBtn.appendChild(document.createTextNode(" Play audio summary"));
    playBtn.addEventListener("click", () => {
      unlockMobileAudio();
      void playReplyTts({ replyId: rc.replyId, text: rc.text, lang: rc.lang }, sid);
    });
    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "btn btn-secondary btn-small";
    copyBtn.textContent = "Copy for WhatsApp/SMS";
    copyBtn.addEventListener("click", async () => {
      const ok = await copyText(rc.text);
      copyBtn.textContent = ok ? "Copied" : "Copy failed";
      setTimeout(() => {
        copyBtn.textContent = "Copy for WhatsApp/SMS";
      }, 2000);
    });
    actions.append(playBtn, copyBtn);
    card.append(head, body, actions);

    const row = document.createElement("div");
    row.className = "msg-row msg-assistant msg-receipt";
    row.appendChild(card);
    elChatMessages.appendChild(row);
    scrollChatToBottom();
  }

  // ---------- Text turns ----------
  async function sendTextTurn(text, { reuseRow = null } = {}) {
    const trimmed = text.trim();
    if (!trimmed || isSendingTurn || isRecording || pendingVoiceTurn) return;
    if (mustQueue()) {
      const row = appendFarmerMessage(trimmed, "saved on phone");
      row.classList.add("is-queued");
      void enqueueTurn(
        { id: crypto.randomUUID(), kind: "text", sessionId, lang: speechLang(), text: trimmed.slice(0, 1000) },
        row,
      );
      return;
    }
    const reqEpoch = sessionEpoch;
    const requestId = crypto.randomUUID();
    let farmerRow = null;
    isSendingTurn = true;
    updateSaveButton();
    unlockMobileAudio();
    setStatus(t("thinking"));
    markTurnStart();
    farmerRow = reuseRow || appendFarmerMessage(trimmed, "text");
    showThinkingBubble();
    const turnSessionId = sessionId;

    try {
      const resp = await withSessionRecovery(
        (sid) => fetch("/api/turn-text", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ sessionId: sid, requestId, text: trimmed.slice(0, 1000), lang: speechLang() }),
        }),
        turnSessionId,
      );
      if (reqEpoch !== sessionEpoch) return;
      if (!resp.ok) {
        clearThinkingBubble();
        setStatus(t("ready"));
        appendNoticeRow({
          text: t("connReset"),
          actions: [{ label: t("retry"), primary: true, onClick: () => void sendTextTurn(trimmed, { reuseRow: farmerRow }) }],
        });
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
        // Network dropped mid-send: keep the turn on the phone with the same requestId,
        // so the server answers once even if the first try did arrive.
        if (farmerRow) {
          farmerRow.classList.add("is-queued");
          const meta = farmerRow.querySelector(".msg-meta");
          if (meta) meta.textContent = `saved on phone · ${formatTimeNow()}`;
        }
        void enqueueTurn(
          { id: requestId, kind: "text", sessionId: turnSessionId, lang: speechLang(), text: trimmed.slice(0, 1000) },
          farmerRow,
        );
      }
    } finally {
      if (reqEpoch === sessionEpoch) {
        isSendingTurn = false;
        updateSaveButton();
      }
    }
  }

  async function createFreshSession() {
    try {
      const resp = await fetch("/api/session/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang: speechLang(), block: elBlockSelect.value }),
      });
      if (!resp.ok) return null;
      const s = await resp.json();
      return s && s.sessionId && s.report ? s : null;
    } catch {
      return null;
    }
  }

  // send(sid) must return a fetch() promise. On 409 make ONE new session, adopt it, resend once.
  // Earlier answers lived in the lost session, so tell the farmer to repeat them (one toast).
  async function withSessionRecovery(send, sid) {
    const resp = await send(sid);
    if (resp.status !== 409) return resp;
    const fresh = await createFreshSession();
    if (!fresh) return resp;
    sessionId = fresh.sessionId;
    sessionState = fresh.state || "IDLE";
    offlineKey = null;
    prevFieldValues = {};
    connectSttSocket(true);
    const again = await send(fresh.sessionId);
    showToast(t("sessionRestarted"));
    return again;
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
    if (signalDown()) {
      // Start an offline report: the server session is made when signal returns.
      sessionId = null;
      offlineKey = crypto.randomUUID();
      sessionState = "IDLE";
      lastReply = null;
      prevFieldValues = {};
      wasEscalated = false;
      renderedReplyIds.clear();
      elChatMessages.innerHTML = "";
      elReportCard.hidden = true;
      elFieldsGrid.innerHTML = "";
      elReportCount.textContent = "0";
      elLedgerSummary.textContent = "0/6 fields";
      elFarmerRef.textContent = "—";
      renderEscalation(null);
      if (window.ClaudeMotion) window.ClaudeMotion.greeting.show();
      updateSaveButton();
      setStatus(t("savedOnPhone"));
      void refreshOfflinePill();
      return;
    }
    setStatus(t("connecting"));
    let session = null;
    let httpFail = false;
    try {
      const resp = await fetch("/api/session/reset", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lang: speechLang(), block: elBlockSelect.value }),
      });
      httpFail = !resp.ok;
      if (resp.ok) session = await resp.json();
    } catch {
      session = null;
    }
    if (reqEpoch !== sessionEpoch) return;
    if (!session || !session.report || !session.sessionId) {
      // Offline, server error, or a captive portal answering with HTML.
      // Later turns queue under a fresh offline key, not the previous farmer's session.
      sessionId = null;
      offlineKey = crypto.randomUUID();
      setStatus(httpFail ? t("connReset") : t("offline"));
      return;
    }
    {
      offlineKey = null;
      lastReply = null;
      prevFieldValues = {};
      wasEscalated = false;
      renderedReplyIds.clear();
      clearDraftFarmerBubble();
      clearThinkingBubble();
      elChatMessages.innerHTML = "";
      elReportCard.hidden = true;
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
    let resp = null;
    let netFail = false;
    fd.append("requestId", crypto.randomUUID());
    try {
      resp = await withSessionRecovery((sid) => {
        if (sid) fd.set("sessionId", sid);
        return fetch("/api/stt-clip", { method: "POST", body: fd });
      }, sessionId);
      if (resp.ok) payload = await resp.json();
    } catch {
      netFail = true;
      payload = null;
    }
    if (stale()) return;

    const text = payload && payload.turn_final ? String(payload.turn_final.text || "").trim() : "";
    if (!payload || !text) {
      setCallCaption(""); // drop the farmer's "…" placeholder line first
      setCallCaption(payload ? t("callRetry") : netFail ? t("offline") : t("connReset"));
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
    if (callActive) return;
    if (isRecording || isSendingTurn || pendingVoiceTurn) {
      showToast(t("callBusy"));
      return;
    }
    if (mustQueue()) {
      showToast(t("callNeedsSignal"));
      return;
    }
    unlockMobileAudio();
    primeCaptureCtxInGesture();
    stopPlayback();

    const mySeq = ++callSeq;
    callActive = true;
    callMuted = false;
    vad = null;
    elCallMute.setAttribute("aria-pressed", "false");
    elCallMute.setAttribute("aria-label", "Mute mic");
    $("call-mute-label").textContent = t("mute");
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
        if (isMicDenied(err)) showMicBlockedCard(() => void startCall());
        else showToast(t("callMicDenied"));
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
    $("call-mute-label").textContent = callMuted ? t("unmute") : t("mute");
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

  function applyTypedOnlyMode() {
    const typed = isTypedOnly();
    for (const b of [elPttBtn, $("btn-live-call")]) {
      if (!b) continue;
      b.disabled = typed;
      b.classList.toggle("typed-only", typed);
    }
    if (typed) {
      stopPlayback();
      elTextForm.hidden = false;
    }
    refreshPttLabel();
  }

  elLangSelect.addEventListener("change", () => {
    applyCopy();
    applyTypedOnlyMode();
    connectSttSocket(true);
  });

  elReportToggle.addEventListener("click", () => {
    const open = elReportBody.getAttribute("data-open") !== "true";
    elReportBody.setAttribute("data-open", String(open));
    elReportToggle.setAttribute("aria-expanded", String(open));
  });

  $("brand-link").addEventListener("click", (e) => {
    e.preventDefault();
    goTo("home");
  });
  elBack.addEventListener("click", () => {
    if (currentView() === "officer" && sessionId) goTo("chat");
    else goTo("home");
  });

  const USER_KEY = "kisanlog-user";
  function enterChat() {
    unlockMobileAudio();
    goTo("chat");
    elPttBtn.focus({ preventScroll: true });
    if (lastReply && sessionState !== "LOGGED" && !isRecording) void playReplyTts(lastReply, sessionId);
  }
  $("btn-start-voice-log").addEventListener("click", () => {
    unlockMobileAudio();
    if (!localStorage.getItem(USER_KEY)) {
      openLoginSheet();
      return;
    }
    enterChat();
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

  // Demo data: synthetic farmers spoken through the real pipeline (reset -> turn-text),
  // so every field, flag and cluster comes from the server, not from this list.
  const DEMO_FARMERS = [
    ["SYN-BLOCK-A", ["Mere dhan ke patte peele ho rahe hain, 2 acre mein, 1 hafte se", "Nahi, teen acre"]],
    ["SYN-BLOCK-A", ["Dhan mein patte peele pad gaye hain, 1 acre mein, 5 din se"]],
    ["SYN-BLOCK-A", ["Poore khet mein dhan ke patte peele ho gaye hain, 2 hafte se"]],
    ["SYN-BLOCK-B", ["Makka mein keede lag gaye hain, patton mein ched hain, 2 acre mein"]],
    ["SYN-BLOCK-B", ["Makke ke patte keede kha gaye, 1 acre mein, 4 din se"]],
    ["SYN-BLOCK-B", ["Tamatar ke paudhe murjha rahe hain, aadha acre mein, 3 din se"]],
    ["SYN-BLOCK-C", ["Gehun ke patton par bhure dhabbe hain, 3 acre mein, 10 din se", "Nahi, chaar acre"]],
    ["SYN-BLOCK-C", ["Aloo ke patton par kaale dhabbe hain, 1 acre mein, 1 hafte se"]],
  ];

  async function loadDemoReports() {
    const btn = $("load-demo-btn");
    btn.disabled = true;
    let done = 0;
    try {
      for (const [block, turns] of DEMO_FARMERS) {
        btn.textContent = `Loading ${done + 1} of ${DEMO_FARMERS.length}…`;
        const resp = await fetch("/api/session/reset", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ lang: "hi-IN", block }),
        });
        if (!resp.ok) throw new Error(String(resp.status));
        const s = await resp.json();
        for (const text of turns) {
          const r = await fetch("/api/turn-text", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ sessionId: s.sessionId, requestId: crypto.randomUUID(), text, lang: "hi-IN" }),
          });
          if (!r.ok) throw new Error(String(r.status));
        }
        done += 1;
        await refreshOfficerLog();
      }
      btn.textContent = "Demo reports loaded";
    } catch {
      btn.textContent = done ? `Loaded ${done}, then failed · retry` : "Could not load · retry";
      btn.disabled = false;
      return;
    }
    setTimeout(() => {
      btn.textContent = "Load demo reports";
      btn.disabled = false;
    }, 3000);
  }

  $("load-demo-btn").addEventListener("click", () => void loadDemoReports());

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

  // ---------- Sign-in sheet (opens from Start voice log; never on its own) ----------
  const login = $("login");
  const elLoginForm = $("login-form");
  const elLoginName = $("login-name");
  const elPassword = $("ks-password");
  const elLoginError = $("login-error");
  const elSubmit = $("ks-submit");
  const pageParts = () => [...document.body.children].filter((el) => el !== login && !el.contains(login) && el !== elToast);
  const sheetMs = () => (prefersReducedMotion() ? 0 : 280);

  function openLoginSheet() {
    login.hidden = false;
    pageParts().forEach((el) => { el.inert = true; });
    void login.offsetWidth;
    login.classList.add("is-open");
    setTimeout(() => elLoginName.focus({ preventScroll: true }), sheetMs());
  }
  function closeLoginSheet() {
    login.classList.remove("is-open");
    pageParts().forEach((el) => { el.inert = false; });
    setTimeout(() => { login.hidden = true; }, sheetMs());
  }
  function setRole(role) {
    elLoginForm.dataset.role = role;
    for (const b of elLoginForm.querySelectorAll(".ks-seg-btn")) b.setAttribute("aria-selected", String(b.dataset.role === role));
    for (const c of elLoginForm.querySelectorAll(".ks-collapse")) {
      c.querySelector(".ks-collapse-inner").inert = c.dataset.for !== role;
    }
    $("ks-submit-label").textContent = role === "farmer" ? "बोलना शुरू करें · Start speaking" : "साइन इन · Sign in";
    $("ks-foot").textContent = role === "farmer" ? "डेमो · पासवर्ड नहीं चाहिए" : "Officer portal · extension officers only";
    clearLoginError();
  }
  function clearLoginError() {
    elLoginError.textContent = "";
    for (const f of elLoginForm.querySelectorAll(".ks-field")) f.classList.remove("is-error");
  }
  function showLoginError(input, message) {
    const field = input.closest(".ks-field");
    elLoginError.textContent = message;
    field.classList.remove("is-error");
    void field.offsetWidth; // restart the shake
    field.classList.add("is-error");
    input.focus({ preventScroll: true });
  }
  function setSubmitState(state) {
    elSubmit.dataset.state = state;
    elSubmit.disabled = state === "loading" || state === "success";
  }
  function enterChatAfterLogin() {
    closeLoginSheet();
    setSubmitState("idle");
    enterChat();
  }
  function finishFarmerLogin(name) {
    try {
      localStorage.setItem(USER_KEY, name + "|");
    } catch {
      // Storage blocked: still continue
    }
    renderMyReports();
    renderProfile();
    setSubmitState("success");
    setTimeout(enterChatAfterLogin, prefersReducedMotion() ? 0 : 300);
  }
  function officerLoginMessage(status) {
    if (status === 503) return "Officer sign-in is unavailable right now.";
    if (status === 401) return "गलत पासवर्ड · Wrong password";
    if (status === 429) return "Too many tries. Please wait 5 minutes.";
    return "Sign-in failed. Please try again.";
  }
  async function officerSignIn(password) {
    setSubmitState("loading");
    let resp = null;
    try {
      resp = await fetch("/api/officer/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password }),
      });
    } catch {
      setSubmitState("idle");
      showLoginError(elPassword, "इंटरनेट नहीं है · No connection");
      return;
    }
    if (!resp.ok) {
      setSubmitState("idle");
      showLoginError(elPassword, officerLoginMessage(resp.status));
      return;
    }
    try { localStorage.setItem("kisanlog-officer", String(Date.now() + 8 * 60 * 60 * 1000)); } catch { /* storage blocked */ }
    setSubmitState("success");
    setTimeout(() => { location.href = "/officer"; }, prefersReducedMotion() ? 0 : 300);
  }

  elLoginForm.addEventListener("submit", (e) => {
    e.preventDefault();
    clearLoginError();
    if (elLoginForm.dataset.role === "officer") {
      if (!elPassword.value) return showLoginError(elPassword, "पासवर्ड लिखें · Please enter the password");
      void officerSignIn(elPassword.value);
      return;
    }
    const name = elLoginName.value.trim();
    if (!name) return showLoginError(elLoginName, "नाम लिखें · Please enter your name");
    finishFarmerLogin(name);
  });
  $("ks-try").addEventListener("click", () => finishFarmerLogin("Kisan"));
  for (const b of elLoginForm.querySelectorAll(".ks-seg-btn")) b.addEventListener("click", () => setRole(b.dataset.role));
  $("ks-pw-toggle").addEventListener("click", (e) => {
    const show = elPassword.type === "password";
    elPassword.type = show ? "text" : "password";
    e.currentTarget.setAttribute("aria-pressed", String(show));
    e.currentTarget.textContent = show ? "Hide" : "Show";
  });
  elLoginName.addEventListener("input", clearLoginError);
  elPassword.addEventListener("input", clearLoginError);
  $("ks-backdrop").addEventListener("click", closeLoginSheet);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !login.hidden) closeLoginSheet();
  });
  setRole("farmer");

  $("btn-logout").addEventListener("click", () => {
    localStorage.removeItem("kisanlog-user");
    location.hash = "";
    location.reload();
  });
  function renderProfile() {
    $("profile").hidden = !localStorage.getItem(USER_KEY);
    const [name = "", village = ""] = (localStorage.getItem("kisanlog-user") || "").split("|");
    $("profile-name").textContent = name;
    $("profile-village").textContent = village || "Village not added";
    $("profile-initial").textContent = (name[0] || "K").toUpperCase();
  }
  $("officer-search").addEventListener("input", filterOfficerCards);
  const onScroll = () => {
    const max = document.documentElement.scrollHeight - window.innerHeight;
    const p = elHero.hidden || max <= 0 ? 0 : Math.min(1, window.scrollY / max);
    const farm = $("farm");
    farm.hidden = elHero.hidden;
    farm.style.setProperty("--p", p.toFixed(3));
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  window.addEventListener("hashchange", onScroll);

  renderMyReports();
  renderProfile();

  if (!prefersReducedMotion() && "IntersectionObserver" in window) {
    const seen = new IntersectionObserver((entries) => entries.forEach((en) => en.target.classList.toggle("in-view", en.isIntersecting)), { threshold: 0.12 });
    document.querySelectorAll(".landing-section").forEach((el) => { el.classList.add("reveal"); seen.observe(el); });
  }

  // Motion layer. Loaded from here because the page keeps exactly one <script> tag
  // (frozen golden test). Same origin, so the CSP allows it; app.js works without it.
  const cmScript = document.createElement("script");
  cmScript.src = "/claude-motion.js";
  cmScript.async = false;
  // Without the motion layer the send arrow stays hidden and Enter adds a newline;
  // keep text sending working on our own.
  // The script loads after the first applyCopy(), so relabel once it is ready.
  cmScript.onload = () => applyCopy();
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

  // Officer dashboard (same one-<script>-tag rule). Once loaded, feed it the current queue.
  const odScript = document.createElement("script");
  odScript.src = "/officer-dashboard.js";
  odScript.async = false;
  odScript.onload = () => {
    if (!elViewOfficer.hidden) void refreshOfficerLog();
  };
  document.head.appendChild(odScript);

  // Field radar wiring: synthetic block, bad-signal demo toggle, offline sync.
  try {
    const savedBlock = localStorage.getItem(BLOCK_KEY);
    if (savedBlock && [...elBlockSelect.options].some((o) => o.value === savedBlock)) elBlockSelect.value = savedBlock;
  } catch {
    // Storage blocked: default block
  }
  elBlockSelect.addEventListener("change", () => {
    try {
      localStorage.setItem(BLOCK_KEY, elBlockSelect.value);
    } catch {
      // Storage blocked
    }
    void startNewReport();
  });
  elBadSignalBtn.addEventListener("click", () => setBadSignal(!simulateBadSignal));
  window.addEventListener("online", onSignalBack);
  window.addEventListener("offline", () => {
    document.body.classList.add("signal-down");
    setStatus(t("savedOnPhone"));
    void refreshOfflinePill();
  });
  // A flaky link can drop requests while navigator.onLine stays true; retry now and then.
  setInterval(() => {
    if (queuedCount > 0 && !queueSyncing && !signalDown()) void syncQueue();
  }, 15000);
  void refreshOfflinePill().then(() => {
    if (queuedCount > 0 && !signalDown()) void syncQueue();
  });

  const elProfile = $("profile");
  document.addEventListener("click", (e) => {
    if (elProfile.open && !elProfile.contains(e.target)) elProfile.open = false;
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") elProfile.open = false;
  });
  elProfile.addEventListener("click", (e) => {
    if (e.target.closest("a.menu-item, button.menu-item")) elProfile.open = false;
  });
  $("menu-my-reports").addEventListener("click", () => {
    goTo("chat");
    const wrap = document.querySelector(".my-reports");
    wrap.classList.add("is-shown");
    $("my-reports").open = true;
    wrap.scrollIntoView({ behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start" });
  });

  registerServiceWorker();
  applyCopy();
  // /#login (linked from other pages) opens the sign-in sheet on the Farmer tab. The hash is cleared at once,
  // so the landing page stays the history entry behind chat and Back never returns to a login URL.
  const openLoginFromHash = location.hash === "#login";
  // A direct /#chat visit without a name shows the landing page first.
  if (openLoginFromHash || (!localStorage.getItem(USER_KEY) && location.hash && location.hash !== "#officer")) {
    history.replaceState(null, "", location.pathname + location.search);
  }
  applyView();
  void startNewReport();
  if (openLoginFromHash) {
    // Same choice as the Start voice log button: a signed-in farmer goes straight to chat.
    if (localStorage.getItem(USER_KEY)) enterChat();
    else {
      setRole("farmer");
      openLoginSheet();
    }
  }
};
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bootKisanLog);
else bootKisanLog();

