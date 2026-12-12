(() => {
  "use strict";

  const FIELD_ORDER = [
    ["crop", "Crop"],
    ["sowing_date", "Sowing Date"],
    ["growth_stage", "Growth Stage"],
    ["symptom", "Symptom"],
    ["area_affected", "Area Affected"],
    ["since_when", "Since When"],
  ];

  const FIELD_LABELS = Object.fromEntries(FIELD_ORDER);
  const MAX_RECORD_MS = 28000;
  const MIN_RECORD_MS = 400;

  let sessionId = null;
  let lastReply = null;
  let audioUnlocked = false;
  let isRecording = false;
  let isAgentSpeaking = false;
  let recordStartedAt = 0;
  let recordingSeq = 0;
  let autoStopTimer = null;

  let ws = null;
  let wsReady = false;
  let audioCtx = null;
  let mediaStream = null;
  let workletNode = null;
  let turnPcmChunks = [];
  let activePlayer = null;
  let draftFarmerBubble = null;
  let thinkingBubble = null;
  let isSendingTurn = false;
  const renderedReplyIds = new Set();

  const $ = (id) => document.getElementById(id);

  const elTabFarmer = $("tab-farmer");
  const elTabOfficer = $("tab-officer");
  const elViewFarmer = $("view-farmer");
  const elViewOfficer = $("view-officer");
  const elOfficerCount = $("officer-count");
  const elOfficerList = $("officer-list");
  const elLangSelect = $("lang-select");
  const elStatusPill = $("status-pill");
  const elSttPath = $("stt-path-badge");
  const elPttBtn = $("ptt-btn");
  const elPttLabel = $("ptt-label");
  const elTapMode = $("tap-mode-toggle");
  const elMicMeter = $("mic-meter");
  const elChatMessages = $("chat-messages");
  const elReplayTts = $("replay-tts-btn");
  const elTtsMode = $("tts-mode-label");
  const elFieldsGrid = $("fields-grid");
  const elLedgerToggle = $("ledger-toggle-btn");
  const elLedgerSummary = $("ledger-summary");
  const elFarmerRef = $("farmer-ref");
  const elStateBadge = $("dialog-state-badge");
  const elEscBanner = $("escalation-banner");
  const elEscMsg = $("escalation-msg");
  const elEscRules = $("escalation-rules");
  const elMetricsChip = $("metrics-chip");
  const elTextInput = $("text-fallback-input");

  function registerServiceWorker() {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register("/sw.js").catch(() => {});
    }
  }

  function unlockMobileAudio() {
    if (audioUnlocked) return;
    audioUnlocked = true;
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      gain.gain.value = 0;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(0);
      osc.stop(ctx.currentTime + 0.01);
      setTimeout(() => ctx.close().catch(() => {}), 50);
    } catch {
      // Ignore if AudioContext cannot pre-unlock
    }
  }

  function formatTimeNow() {
    return new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function scrollChatToBottom() {
    if (!elChatMessages) return;
    elChatMessages.scrollTop = elChatMessages.scrollHeight;
  }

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

  function showDraftFarmerBubble(text, badgeText) {
    if (!draftFarmerBubble) {
      const row = document.createElement("div");
      row.className = "msg-row msg-farmer msg-draft";
      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";
      const meta = document.createElement("div");
      meta.className = "msg-meta";
      const sender = document.createElement("span");
      sender.className = "msg-sender";
      sender.textContent = "You (Speaking)";
      const tag = document.createElement("span");
      tag.textContent = badgeText || "MIC";
      meta.appendChild(sender);
      meta.appendChild(tag);
      const body = document.createElement("p");
      body.className = "msg-text";
      body.textContent = text;
      bubble.appendChild(meta);
      bubble.appendChild(body);
      row.appendChild(bubble);
      elChatMessages.appendChild(row);
      draftFarmerBubble = row;
    } else {
      const body = draftFarmerBubble.querySelector(".msg-text");
      if (body) body.textContent = text;
    }
    scrollChatToBottom();
  }

  function showThinkingBubble() {
    clearThinkingBubble();
    const row = document.createElement("div");
    row.className = "msg-row msg-assistant msg-thinking";
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    const meta = document.createElement("div");
    meta.className = "msg-meta";
    const sender = document.createElement("span");
    sender.className = "msg-sender";
    sender.textContent = "KisanLog";
    meta.appendChild(sender);
    const body = document.createElement("p");
    body.className = "msg-text";
    body.textContent = "Checking crop details...";
    bubble.appendChild(meta);
    bubble.appendChild(body);
    row.appendChild(bubble);
    elChatMessages.appendChild(row);
    thinkingBubble = row;
    scrollChatToBottom();
  }

  function appendFarmerMessage(text, sttPath) {
    clearDraftFarmerBubble();
    const row = document.createElement("div");
    row.className = "msg-row msg-farmer";
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";

    const meta = document.createElement("div");
    meta.className = "msg-meta";
    const sender = document.createElement("span");
    sender.className = "msg-sender";
    sender.textContent = "Farmer";
    const info = document.createElement("span");
    info.textContent = `${String(sttPath || "text").toUpperCase()} · ${formatTimeNow()}`;
    meta.appendChild(sender);
    meta.appendChild(info);

    const body = document.createElement("p");
    body.className = "msg-text";
    body.textContent = text;

    bubble.appendChild(meta);
    bubble.appendChild(body);
    row.appendChild(bubble);
    elChatMessages.appendChild(row);
    scrollChatToBottom();
  }

  function appendAssistantMessage(session) {
    clearThinkingBubble();
    const reply = session.reply;
    if (!reply || !reply.text || renderedReplyIds.has(reply.replyId)) {
      return;
    }
    renderedReplyIds.add(reply.replyId);

    const esc = session.report?.escalation;
    const isEsc = Boolean(esc && esc.escalate);

    const row = document.createElement("div");
    row.className = "msg-row msg-assistant";
    if (isEsc) row.classList.add("msg-escalated");

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";

    const meta = document.createElement("div");
    meta.className = "msg-meta";
    const sender = document.createElement("span");
    sender.className = "msg-sender";
    sender.textContent = isEsc ? "KisanLog · ALERT" : "KisanLog";
    const stamp = document.createElement("span");
    stamp.textContent = `${session.state} · ${formatTimeNow()}`;
    meta.appendChild(sender);
    meta.appendChild(stamp);

    const body = document.createElement("p");
    body.className = "msg-text";
    body.textContent = reply.text;

    bubble.appendChild(meta);
    bubble.appendChild(body);

    const changed = session.changedFields || [];
    if (changed.length > 0) {
      const deltas = document.createElement("div");
      deltas.className = "msg-deltas";
      for (const key of changed) {
        const fv = session.report[key];
        const tag = document.createElement("span");
        tag.className = "delta-tag";
        const valText = fv && !fv.missing ? (fv.display || String(fv.value || "")) : "updated";
        tag.textContent = `${FIELD_LABELS[key] || key}: ${valText}`;
        deltas.appendChild(tag);
      }
      bubble.appendChild(deltas);
    }

    if (isEsc) {
      const alertBox = document.createElement("div");
      alertBox.className = "msg-alert-inline";
      const rules = (esc.matchedRules || [])
        .map((r) => `${r.ruleId}[${(r.sourceIds || []).join(",")}]`)
        .join(", ");
      const via = (esc.decidedBy || []).join("+");
      alertBox.textContent = `Flagged (${via})${rules ? ` · ${rules}` : ""}`;
      bubble.appendChild(alertBox);
    }

    const actions = document.createElement("div");
    actions.className = "msg-actions";
    const playBtn = document.createElement("button");
    playBtn.type = "button";
    playBtn.className = "msg-play-btn";
    playBtn.textContent = "Play Audio";
    playBtn.addEventListener("click", () => {
      unlockMobileAudio();
      void playReplyTts(reply, session.sessionId);
    });
    actions.appendChild(playBtn);
    bubble.appendChild(actions);

    row.appendChild(bubble);
    elChatMessages.appendChild(row);
    scrollChatToBottom();
  }

  function setSpeakingState(speaking) {
    isAgentSpeaking = speaking;
    elPttBtn.classList.toggle("speaking", speaking);
    elPttBtn.disabled = speaking;
  }

  function speakBrowserFallback(text, lang) {
    if (!("speechSynthesis" in window)) {
      elTtsMode.textContent = "Captions only";
      setSpeakingState(false);
      return;
    }
    elTtsMode.textContent = "Browser voice";
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = lang.startsWith("hi") ? "hi-IN" : "en-IN";
    utter.onend = () => setSpeakingState(false);
    utter.onerror = () => setSpeakingState(false);
    setSpeakingState(true);
    window.speechSynthesis.speak(utter);
  }

  async function playReplyTts(reply, targetSessionId) {
    if (!reply || !reply.text) return;
    lastReply = reply;
    elReplayTts.disabled = false;

    if (activePlayer) {
      activePlayer.pause();
      activePlayer = null;
    }
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }

    setSpeakingState(true);
    try {
      const qs = new URLSearchParams({
        replyId: reply.replyId,
        sessionId: targetSessionId || sessionId || "",
        lang: reply.lang || "hi-IN",
      });
      const resp = await fetch(`/api/tts?${qs.toString()}`);
      if (!resp.ok) {
        throw new Error(`TTS ${resp.status}`);
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      activePlayer = audio;
      elTtsMode.textContent = "Gnani Timbre v3.0";
      audio.onended = () => {
        URL.revokeObjectURL(url);
        setSpeakingState(false);
      };
      audio.onerror = () => {
        URL.revokeObjectURL(url);
        speakBrowserFallback(reply.text, reply.lang || "hi-IN");
      };
      await audio.play();
    } catch {
      speakBrowserFallback(reply.text, reply.lang || "hi-IN");
    }
  }

  function renderSession(session, { suppressInitialGreeting = false } = {}) {
    if (!session) return;
    sessionId = session.sessionId;
    elFarmerRef.textContent = session.report.farmerRef;
    elStateBadge.textContent = session.state;

    if (session.reply) {
      lastReply = session.reply;
      elReplayTts.disabled = false;
      const skipGreeting =
        suppressInitialGreeting && !session.lastTurn && elChatMessages.children.length > 0;
      if (!skipGreeting) {
        appendAssistantMessage(session);
      }
    }

    const esc = session.report.escalation;
    if (esc && esc.escalate) {
      elEscBanner.classList.remove("hidden");
      elEscMsg.textContent = esc.farmerMessage;
      const rules = (esc.matchedRules || [])
        .map((r) => `${r.ruleId} [${(r.sourceIds || []).join(",")}] (${r.evidence})`)
        .join(" · ");
      const via = (esc.decidedBy || []).join("+");
      elEscRules.textContent = `Flagged via ${via}${rules ? ` · ${rules}` : ""}`;
    } else {
      elEscBanner.classList.add("hidden");
    }

    const changedSet = new Set(session.changedFields || []);
    elFieldsGrid.innerHTML = "";
    let filledCount = 0;
    for (const [key, label] of FIELD_ORDER) {
      const fv = session.report[key] || { missing: true };
      if (!fv.missing) filledCount += 1;

      const card = document.createElement("div");
      card.className = "field-card";
      if (fv.missing) card.classList.add("missing");
      if (changedSet.has(key)) card.classList.add("changed");

      const nameEl = document.createElement("div");
      nameEl.className = "field-name";
      nameEl.textContent = changedSet.has(key) ? `${label} (updated)` : label;

      const valEl = document.createElement("div");
      valEl.className = "field-val";
      valEl.textContent = fv.missing ? "Not stated yet" : (fv.display || String(fv.value || ""));

      card.appendChild(nameEl);
      card.appendChild(valEl);

      if (!fv.missing && fv.raw && fv.raw !== valEl.textContent) {
        const rawEl = document.createElement("div");
        rawEl.className = "field-raw";
        rawEl.textContent = `Heard: "${fv.raw}"`;
        card.appendChild(rawEl);
      }
      elFieldsGrid.appendChild(card);
    }

    if (elLedgerSummary) {
      elLedgerSummary.textContent = `${filledCount}/6 filled`;
    }

    scrollChatToBottom();
    void refreshOfficerLog();
    void refreshMetrics();
  }

  async function refreshOfficerLog() {
    try {
      const resp = await fetch("/api/reports");
      if (!resp.ok) return;
      const reports = await resp.json();
      elOfficerCount.textContent = String(reports.length);
      elOfficerList.innerHTML = "";
      if (reports.length === 0) {
        const p = document.createElement("p");
        p.className = "brand-sub";
        p.textContent = "No reports logged yet.";
        elOfficerList.appendChild(p);
        return;
      }
      for (const rep of reports) {
        const card = document.createElement("article");
        card.className = "officer-card";
        if (rep.escalation && rep.escalation.flagged) {
          card.classList.add("flagged");
        }
        const title = document.createElement("div");
        title.className = "esc-head";
        title.textContent = `${rep.farmerRef} · ${rep.crop.display || "unknown crop"} · ${
          rep.escalation && rep.escalation.flagged ? "FLAGGED OUTBREAK" : rep.status.toUpperCase()
        }`;

        const meta = document.createElement("div");
        meta.className = "brand-sub";
        const ruleStr = (rep.escalation?.matchedRules || [])
          .map((r) => `${r.ruleId}(${(r.sourceIds || []).join(",")})`)
          .join(", ");
        meta.textContent = `Symptom: ${rep.symptom.display || "-"} | Area: ${
          rep.area_affected.display || "-"
        } | Since: ${rep.since_when.display || "-"}${ruleStr ? ` | Rules: ${ruleStr}` : ""}`;

        card.appendChild(title);
        card.appendChild(meta);
        elOfficerList.appendChild(card);
      }
    } catch {
      // Ignore offline error
    }
  }

  async function refreshMetrics() {
    try {
      const resp = await fetch("/api/metrics");
      if (!resp.ok) return;
      const m = await resp.json();
      const providers = Object.entries(m.byProvider || {})
        .map(([k, v]) => `${k}:${v}`)
        .join(" ");
      elMetricsChip.textContent = `LLM calls: ${m.calls}${providers ? ` (${providers})` : ""}${
        m.cacheHits ? ` · Cache hits: ${m.cacheHits}` : ""
      }`;
    } catch {
      // Ignore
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
      try {
        const msg = JSON.parse(evt.data);
        if (msg.type === "ready") {
          wsReady = true;
          sessionId = msg.sessionId || sessionId;
          elStatusPill.textContent = "Ready · Streaming STT";
          elSttPath.textContent = "STREAM";
        } else if (msg.type === "fallback") {
          wsReady = false;
          elStatusPill.textContent = "REST Fallback Ready";
          elSttPath.textContent = "REST";
        } else if (msg.type === "partial") {
          showDraftFarmerBubble(msg.text, "STREAM");
        } else if (msg.type === "turn_final") {
          appendFarmerMessage(msg.text || "(No speech detected)", msg.sttPath || "stream");
          elSttPath.textContent = String(msg.sttPath || "stream").toUpperCase();
          showThinkingBubble();
        } else if (msg.type === "state") {
          renderSession(msg.session, { suppressInitialGreeting: true });
          if (msg.session && msg.session.reply && msg.session.lastTurn) {
            void playReplyTts(msg.session.reply, msg.session.sessionId);
          }
        }
      } catch {
        // Ignore malformed WS message
      }
    };

    socket.onclose = () => {
      if (socket === ws) {
        wsReady = false;
      }
    };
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

  async function sendRestClipFallback(pcmBytes) {
    elSttPath.textContent = "REST";
    elStatusPill.textContent = "Uploading voice note...";
    showDraftFarmerBubble("Uploading voice clip...", "REST");
    const fd = new FormData();
    fd.append("audio_file", new Blob([pcmBytes], { type: "application/octet-stream" }), "clip.pcm");
    fd.append("lang", elLangSelect.value);
    fd.append("isRawPcm", "true");
    if (sessionId) fd.append("sessionId", sessionId);

    try {
      const resp = await fetch("/api/stt-clip", { method: "POST", body: fd });
      if (!resp.ok) {
        clearDraftFarmerBubble();
        clearThinkingBubble();
        elStatusPill.textContent = "STT unavailable — type in chat";
        return;
      }
      const payload = await resp.json();
      if (payload.turn_final) {
        appendFarmerMessage(payload.turn_final.text || "(No speech detected)", "rest");
      }
      if (payload.state) {
        renderSession(payload.state);
        if (payload.state.reply) {
          void playReplyTts(payload.state.reply, payload.state.sessionId);
        }
      }
      elStatusPill.textContent = "Ready";
    } catch {
      clearDraftFarmerBubble();
      clearThinkingBubble();
      elStatusPill.textContent = "Network error — type in chat";
    }
  }

  async function startRecording() {
    if (isRecording || isAgentSpeaking) return;
    unlockMobileAudio();
    if ("vibrate" in navigator) navigator.vibrate(30);

    const mySeq = ++recordingSeq;
    turnPcmChunks = [];
    recordStartedAt = performance.now();
    isRecording = true;
    elPttBtn.classList.add("recording");
    elPttLabel.textContent = elTapMode.checked ? "Tap to Finish" : "Release to Send";
    elStatusPill.textContent = "Listening...";
    showDraftFarmerBubble("Listening...", "MIC");

    if (!ws || ws.readyState !== WebSocket.OPEN) {
      connectSttSocket();
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          noiseSuppression: true,
          autoGainControl: true,
          echoCancellation: true,
        },
      });
      if (!isRecording || mySeq !== recordingSeq) {
        for (const t of stream.getTracks()) t.stop();
        return;
      }
      mediaStream = stream;
      const ctx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 });
      audioCtx = ctx;
      await ctx.audioWorklet.addModule("/audio-worklet.js");
      if (!isRecording || mySeq !== recordingSeq) {
        for (const t of stream.getTracks()) t.stop();
        if (mediaStream === stream) mediaStream = null;
        await ctx.close().catch(() => {});
        if (audioCtx === ctx) audioCtx = null;
        return;
      }

      const source = ctx.createMediaStreamSource(stream);
      const hp1 = ctx.createBiquadFilter();
      hp1.type = "highpass";
      hp1.frequency.value = 130;
      hp1.Q.value = 0.707;

      const hp2 = ctx.createBiquadFilter();
      hp2.type = "highpass";
      hp2.frequency.value = 130;
      hp2.Q.value = 0.707;

      workletNode = new AudioWorkletNode(ctx, "pcm-frames");
      workletNode.port.onmessage = (evt) => {
        if (!isRecording || mySeq !== recordingSeq || !evt.data) return;
        const { buffer, rms } = evt.data;
        const pct = Math.min(100, Math.round((rms || 0) * 420));
        elMicMeter.style.width = `${pct}%`;

        turnPcmChunks.push(buffer);
        if (ws && wsReady && ws.readyState === WebSocket.OPEN) {
          ws.send(buffer);
        }
      };

      const silentGain = ctx.createGain();
      silentGain.gain.value = 0;

      source.connect(hp1);
      hp1.connect(hp2);
      hp2.connect(workletNode);
      workletNode.connect(silentGain);
      silentGain.connect(ctx.destination);

      autoStopTimer = setTimeout(() => {
        void stopRecording();
      }, MAX_RECORD_MS);
    } catch {
      if (mySeq === recordingSeq) {
        isRecording = false;
        clearDraftFarmerBubble();
        elPttBtn.classList.remove("recording");
        elPttLabel.textContent = elTapMode.checked ? "Tap to Speak" : "Hold to Speak";
        elStatusPill.textContent = "Mic denied — type in chat below";
      }
    }
  }

  async function stopRecording() {
    if (!isRecording) return;
    isRecording = false;
    if (autoStopTimer) clearTimeout(autoStopTimer);
    elPttBtn.classList.remove("recording");
    elPttLabel.textContent = elTapMode.checked ? "Tap to Speak" : "Hold to Speak";
    elMicMeter.style.width = "0%";

    const elapsedMs = performance.now() - recordStartedAt;

    if (workletNode) {
      workletNode.disconnect();
      workletNode = null;
    }
    if (mediaStream) {
      for (const t of mediaStream.getTracks()) t.stop();
      mediaStream = null;
    }
    if (audioCtx) {
      await audioCtx.close().catch(() => {});
      audioCtx = null;
    }

    if (elapsedMs < MIN_RECORD_MS) {
      clearDraftFarmerBubble();
      elStatusPill.textContent = "Too short (<0.4s) — hold slightly longer";
      if (ws && wsReady && ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: "cancel" }));
      }
      return;
    }

    if (ws && wsReady && ws.readyState === WebSocket.OPEN) {
      elStatusPill.textContent = "Processing...";
      ws.send(JSON.stringify({ type: "end_turn" }));
    } else {
      const pcm = mergeInt16Buffers(turnPcmChunks);
      if (pcm.byteLength > 0) {
        await sendRestClipFallback(pcm);
      } else {
        clearDraftFarmerBubble();
        elStatusPill.textContent = "Ready";
      }
    }
  }

  async function sendTextTurn(text) {
    const trimmed = text.trim();
    if (!trimmed || isSendingTurn) return;
    isSendingTurn = true;
    unlockMobileAudio();
    elSttPath.textContent = "TEXT";
    elStatusPill.textContent = "Thinking...";
    appendFarmerMessage(trimmed, "text");
    showThinkingBubble();

    const lang = elLangSelect.value.split(",")[0] || "hi-IN";
    try {
      const resp = await fetch("/api/turn-text", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ sessionId, text: trimmed, lang }),
      });
      if (!resp.ok) {
        clearThinkingBubble();
        elStatusPill.textContent = "Error sending turn";
        return;
      }
      const session = await resp.json();
      elStatusPill.textContent = "Ready";
      renderSession(session);
      if (session.reply) {
        void playReplyTts(session.reply, session.sessionId);
      }
    } catch {
      clearThinkingBubble();
      elStatusPill.textContent = "Network error — try again";
    } finally {
      isSendingTurn = false;
    }
  }

  async function startNewReport() {
    const lang = elLangSelect.value.split(",")[0] || "hi-IN";
    const resp = await fetch("/api/session/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lang }),
    });
    if (resp.ok) {
      const session = await resp.json();
      lastReply = null;
      elReplayTts.disabled = true;
      renderedReplyIds.clear();
      clearDraftFarmerBubble();
      clearThinkingBubble();
      elChatMessages.innerHTML = "";
      renderSession(session);
      connectSttSocket(true);
    }
  }

  // Event wiring
  elPttBtn.addEventListener("pointerdown", (e) => {
    if (elTapMode.checked) return;
    e.preventDefault();
    try {
      elPttBtn.setPointerCapture(e.pointerId);
    } catch {
      // Ignore if pointer capture is unavailable
    }
    void startRecording();
  });

  elPttBtn.addEventListener("pointerup", () => {
    if (elTapMode.checked) return;
    void stopRecording();
  });

  elPttBtn.addEventListener("pointercancel", () => {
    if (elTapMode.checked) return;
    void stopRecording();
  });

  elPttBtn.addEventListener("click", () => {
    if (!elTapMode.checked) return;
    if (isRecording) {
      void stopRecording();
    } else {
      void startRecording();
    }
  });

  elTapMode.addEventListener("change", () => {
    elPttLabel.textContent = elTapMode.checked ? "Tap to Speak" : "Hold to Speak";
  });

  elLangSelect.addEventListener("change", () => {
    connectSttSocket(true);
  });

  elReplayTts.addEventListener("click", () => {
    unlockMobileAudio();
    if (lastReply) void playReplyTts(lastReply, sessionId);
  });

  if (elLedgerToggle) {
    elLedgerToggle.addEventListener("click", () => {
      if (window.matchMedia("(min-width: 860px)").matches) return;
      const collapsed = elFieldsGrid.classList.toggle("collapsed-mobile");
      elLedgerToggle.setAttribute("aria-expanded", String(!collapsed));
    });
  }

  $("btn-yes").addEventListener("click", () => void sendTextTurn("Haan, sahi hai"));
  $("btn-no").addEventListener("click", () => void sendTextTurn("Nahi"));
  $("btn-repeat").addEventListener("click", () => void sendTextTurn("Repeat"));
  $("btn-new-report").addEventListener("click", () => void startNewReport());

  $("text-fallback-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const val = elTextInput.value;
    elTextInput.value = "";
    void sendTextTurn(val);
  });

  $("reset-demo-btn").addEventListener("click", async () => {
    await fetch("/api/reports/reset", { method: "POST" });
    await startNewReport();
    await refreshOfficerLog();
  });

  elTabFarmer.addEventListener("click", () => {
    elTabFarmer.classList.add("active");
    elTabOfficer.classList.remove("active");
    elTabFarmer.setAttribute("aria-selected", "true");
    elTabOfficer.setAttribute("aria-selected", "false");
    elViewFarmer.classList.remove("hidden");
    elViewOfficer.classList.add("hidden");
  });

  elTabOfficer.addEventListener("click", () => {
    elTabOfficer.classList.add("active");
    elTabFarmer.classList.remove("active");
    elTabOfficer.setAttribute("aria-selected", "true");
    elTabFarmer.setAttribute("aria-selected", "false");
    elViewOfficer.classList.remove("hidden");
    elViewFarmer.classList.add("hidden");
    void refreshOfficerLog();
  });

  registerServiceWorker();
  void startNewReport();
})();
