/**
 * AI Interview Shadow — Client Application
 * Self-contained interviewer-side audio capture, WebSocket streaming,
 * and real-time assessment dashboard.
 */

(() => {
  "use strict";

  // ── Constants ────────────────────────────────────────
  const WS_BASE = `ws://${location.host}/ws/audio`;
  const CHUNK_INTERVAL_MS = 1000;
  const RECONNECT_BASE_MS = 1000;
  const MAX_RECONNECT = 10;

  // ── State ────────────────────────────────────────────
  const state = {
    view: "setup",           // "setup" | "dashboard"
    sessionId: "",
    sessionName: "",
    topics: ["React", "System Design", "Data Structures", "APIs", "Testing"],
    answerKey: null,
    answerKeyName: "",
    // runtime
    ws: null,
    micRecorder: null,
    displayRecorder: null,
    displayStream: null,
    micStream: null,
    audioCtx: null,
    reconnectAttempts: 0,
    reconnectTimer: null,
    isRecording: false,
    connectionStatus: "disconnected",
    segments: [],
    metrics: { interviewer_talk_ratio: 0, candidate_talk_ratio: 0, covered_topics: [], total_segments: 0, elapsed_seconds: 0 },
    compareResult: null,
    summary: "",
    statusTimeout: null,
    visualizerActive: false,
  };

  // ── Helpers ──────────────────────────────────────────
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => document.querySelectorAll(sel);
  const formatTime = (s) => `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  const formatPct = (r) => `${Math.round(r * 100)}%`;
  const genId = () => `session-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

  function highlightKeywords(text, keywords) {
    if (!keywords.length) return escapeHtml(text);
    const escaped = keywords.map(k => k.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    const re = new RegExp(`(${escaped.join("|")})`, "gi");
    return escapeHtml(text).replace(re, '<mark class="keyword-highlight">$1</mark>');
  }

  function escapeHtml(str) {
    const d = document.createElement("div");
    d.textContent = str;
    return d.innerHTML;
  }

  function showToast(msg) {
    let t = $(".status-toast");
    if (!t) {
      t = document.createElement("div");
      t.className = "status-toast";
      document.body.appendChild(t);
    }
    t.textContent = msg;
    t.classList.remove("hidden");
    clearTimeout(state.statusTimeout);
    state.statusTimeout = setTimeout(() => t.classList.add("hidden"), 3000);
  }

  // ── Score Ring SVG Helper ────────────────────────────
  function scoreRingSvg(score, size = 80) {
    const r = (size - 12) / 2;
    const c = 2 * Math.PI * r;
    const offset = c - score * c;
    const color = score >= 0.7 ? "var(--candidate)" : score >= 0.4 ? "var(--warning)" : "var(--danger)";
    return `<div class="score-ring" style="width:${size}px;height:${size}px">
      <svg width="${size}" height="${size}">
        <circle class="track" cx="${size / 2}" cy="${size / 2}" r="${r}"/>
        <circle class="progress" cx="${size / 2}" cy="${size / 2}" r="${r}" stroke="${color}" stroke-dasharray="${c}" stroke-dashoffset="${offset}"/>
      </svg>
      <div class="label" style="color:${color}">${Math.round(score * 100)}</div>
    </div>`;
  }

  // ════════════════════════════════════════════════════
  //  SETUP VIEW
  // ════════════════════════════════════════════════════
  state.setupMode = "live"; // "live" | "upload"
  state.mediaFile = null;

  function initSetup() {
    renderTopicChips();

    // Mode Tabs
    const tLive = $("#tab-live");
    const tUpload = $("#tab-upload");
    const gName = $("#group-session-name");
    const gTopics = $("#group-topics");
    const gMedia = $("#group-media-upload");
    const sBtn = $("#start-btn");

    tLive.onclick = () => {
      state.setupMode = "live";
      tLive.classList.add("active");
      tUpload.classList.remove("active");
      gName.classList.remove("hidden");
      gTopics.classList.remove("hidden");
      gMedia.classList.add("hidden");
      sBtn.innerHTML = `Start Interview Session <span>→</span>`;
    };

    tUpload.onclick = () => {
      state.setupMode = "upload";
      tUpload.classList.add("active");
      tLive.classList.remove("active");
      gName.classList.add("hidden");
      gTopics.classList.add("hidden");
      gMedia.classList.remove("hidden");
      sBtn.innerHTML = `Analyze Uploaded Media <span>→</span>`;
    };

    // Add topic
    $("#topic-add-btn").onclick = addTopic;
    $("#topic-input").onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); addTopic(); } };

    // Answer Key upload
    const dz = $("#drop-zone");
    const fi = $("#file-input");
    dz.onclick = () => fi.click();
    dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("active"); };
    dz.ondragleave = () => dz.classList.remove("active");
    dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("active"); handleFile(e.dataTransfer.files[0]); };
    fi.onchange = (e) => handleFile(e.target.files[0]);

    // Media file upload
    const mz = $("#media-drop-zone");
    const mi = $("#media-input");
    mz.onclick = () => mi.click();
    mz.ondragover = (e) => { e.preventDefault(); mz.classList.add("active"); };
    mz.ondragleave = () => mz.classList.remove("active");
    mz.ondrop = (e) => { e.preventDefault(); mz.classList.remove("active"); handleMediaFile(e.dataTransfer.files[0]); };
    mi.onchange = (e) => handleMediaFile(e.target.files[0]);

    // Start session
    $("#start-btn").onclick = startSession;
  }

  function handleMediaFile(file) {
    if (!file) return;
    state.mediaFile = file;
    const zone = $("#media-zone");
    zone.innerHTML = `<div class="file-loaded">
      <span>🎥</span>
      <span>${escapeHtml(file.name)}</span>
      <button class="remove-file" id="remove-media-btn">&times;</button>
    </div>`;
    $("#remove-media-btn").onclick = () => {
      state.mediaFile = null;
      zone.innerHTML = `<div class="drop-zone" id="media-drop-zone">
        <div style="font-size:24px;margin-bottom:8px">🎥</div>
        <p>Drop audio/video file or <span class="browse-link">browse</span></p>
        <input type="file" id="media-input" accept="audio/*,video/*" style="display:none">
      </div>`;
      const mz = $("#media-drop-zone");
      const mi = $("#media-input");
      mz.onclick = () => mi.click();
      mz.ondragover = (e) => { e.preventDefault(); mz.classList.add("active"); };
      mz.ondragleave = () => mz.classList.remove("active");
      mz.ondrop = (e) => { e.preventDefault(); mz.classList.remove("active"); handleMediaFile(e.dataTransfer.files[0]); };
      mi.onchange = (e) => handleMediaFile(e.target.files[0]);
    };
  }

  function addTopic() {
    const inp = $("#topic-input");
    const t = inp.value.trim();
    if (t && !state.topics.includes(t)) {
      state.topics.push(t);
      renderTopicChips();
    }
    inp.value = "";
    inp.focus();
  }

  function removeTopic(topic) {
    state.topics = state.topics.filter(t => t !== topic);
    renderTopicChips();
  }

  function renderTopicChips() {
    const c = $("#topic-chips");
    c.innerHTML = state.topics.map(t =>
      `<span class="topic-chip">${escapeHtml(t)}<button class="remove-topic" data-topic="${escapeHtml(t)}">&times;</button></span>`
    ).join("");
    c.querySelectorAll(".remove-topic").forEach(btn => {
      btn.onclick = (e) => { e.stopPropagation(); removeTopic(btn.dataset.topic); };
    });
  }

  function handleFile(file) {
    if (!file || !file.name.endsWith(".json")) return;
    const reader = new FileReader();
    reader.onload = (e) => {
      try {
        state.answerKey = JSON.parse(e.target.result);
        state.answerKeyName = file.name;
        renderFileLoaded();
      } catch { alert("Invalid JSON file"); }
    };
    reader.readAsText(file);
  }

  function renderFileLoaded() {
    const zone = $("#answer-key-zone");
    if (state.answerKey) {
      zone.innerHTML = `<div class="file-loaded">
        <span>📄</span>
        <span>${escapeHtml(state.answerKeyName)}</span>
        <button class="remove-file" id="remove-file-btn">&times;</button>
      </div>`;
      $("#remove-file-btn").onclick = () => { state.answerKey = null; state.answerKeyName = ""; renderFileLoaded(); };
    } else {
      zone.innerHTML = `<div class="drop-zone" id="drop-zone">
        <div style="font-size:24px;margin-bottom:8px">📤</div>
        <p>Drop JSON answer key or <span class="browse-link">browse</span></p>
        <input type="file" id="file-input" accept=".json" style="display:none">
      </div>`;
      const dz = $("#drop-zone");
      const fi = $("#file-input");
      dz.onclick = () => fi.click();
      dz.ondragover = (e) => { e.preventDefault(); dz.classList.add("active"); };
      dz.ondragleave = () => dz.classList.remove("active");
      dz.ondrop = (e) => { e.preventDefault(); dz.classList.remove("active"); handleFile(e.dataTransfer.files[0]); };
      fi.onchange = (e) => handleFile(e.target.files[0]);
    }
  }

  async function startSession() {
    if (state.setupMode === "live") {
      state.sessionName = $("#session-name").value.trim() || "Untitled Interview";
      state.sessionId = genId();
      switchToDashboard();
    } else {
      if (!state.mediaFile) {
        showToast("Please upload an audio or video file first.");
        return;
      }
      
      const btn = $("#start-btn");
      btn.disabled = true;
      btn.innerHTML = `<span class="animate-spin">⏳</span> Uploading & Processing... (This may take a minute)`;
      
      const formData = new FormData();
      formData.append("file", state.mediaFile);
      if (state.answerKey) {
        formData.append("answer_key", JSON.stringify(state.answerKey));
      }
      
      try {
        const res = await fetch("/api/upload-media", {
          method: "POST",
          body: formData
        });
        
        if (!res.ok) {
          const errData = await res.json();
          throw new Error(errData.detail || "Upload failed");
        }
        
        const data = await res.json();
        
        // Populate state with offline data
        state.sessionName = state.mediaFile.name;
        state.sessionId = genId();
        state.segments = data.transcript || [];
        state.summary = data.summary || "";
        state.compareResult = data.semantic_match || null;
        
        switchToDashboard(true); // true = offline mode
      } catch (e) {
        showToast(`Error: ${e.message}`);
        btn.disabled = false;
        btn.innerHTML = `Analyze Uploaded Media <span>→</span>`;
      }
    }
  }

  // ════════════════════════════════════════════════════
  //  DASHBOARD VIEW
  // ════════════════════════════════════════════════════

  function switchToDashboard(isOffline = false) {
    state.view = "dashboard";
    $("#setup-view").classList.add("hidden");
    $("#dashboard-view").classList.remove("hidden");
    $("#dash-session-name").textContent = state.sessionName;
    $("#dash-session-id").textContent = `ID: ${state.sessionId.substring(0, 16)}...`;
    
    if (isOffline) {
      // Hide live controls
      $(".audio-controls")?.classList.add("hidden");
      $(".talk-card")?.classList.add("hidden");
      $(".coverage-card")?.classList.add("hidden");
      $(".comm-card")?.classList.add("hidden");
      
      // Render static data
      renderTranscript();
      renderSummary();
      renderMatchPanel();
    } else {
      renderCoverage();
      renderMatchPanel();
      connectWebSocket();
    }
  }

  function switchToSetup() {
    disconnectAll();
    state.view = "setup";
    state.segments = [];
    state.summary = "";
    state.compareResult = null;
    state.metrics = { interviewer_talk_ratio: 0, candidate_talk_ratio: 0, covered_topics: [], total_segments: 0, elapsed_seconds: 0 };
    $("#dashboard-view").classList.add("hidden");
    $("#setup-view").classList.remove("hidden");
  }

  function initDashboard() {
    $("#back-btn").onclick = switchToSetup;
    $("#record-btn").onclick = toggleRecording;
    $("#int-btn").onclick = () => sendJSON("assign_speaker", { speaker: "interviewer" });
    $("#cnd-btn").onclick = () => sendJSON("assign_speaker", { speaker: "candidate" });
    $("#summary-btn").onclick = () => sendJSON("request_summary", {});
    $("#compare-btn").onclick = () => sendJSON("request_compare", {});
  }

  // ── WebSocket ────────────────────────────────────────

  function connectWebSocket() {
    if (state.ws?.readyState === WebSocket.OPEN) return;
    const url = `${WS_BASE}/${state.sessionId}`;
    updateConnectionUI("connecting");

    const ws = new WebSocket(url);
    state.ws = ws;

    ws.onopen = () => {
      updateConnectionUI("connected");
      state.reconnectAttempts = 0;
      showToast("Connected to server");
      // Send config
      if (state.topics.length) sendJSON("set_topics", { topics: state.topics });
      if (state.answerKey) sendJSON("upload_answer_key", { answers: state.answerKey });
    };

    ws.onmessage = (evt) => {
      try {
        const msg = JSON.parse(evt.data);
        handleWSMessage(msg);
      } catch { /* ignore */ }
    };

    ws.onclose = () => {
      updateConnectionUI("disconnected");
      if (state.view === "dashboard" && state.reconnectAttempts < MAX_RECONNECT) {
        const delay = Math.min(RECONNECT_BASE_MS * Math.pow(2, state.reconnectAttempts), 30000);
        state.reconnectAttempts++;
        state.reconnectTimer = setTimeout(connectWebSocket, delay);
      }
    };

    ws.onerror = () => {
      updateConnectionUI("error");
      showToast("WebSocket connection error");
    };
  }

  function sendJSON(type, data) {
    if (state.ws?.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify({ type, data }));
    }
  }

  function handleWSMessage(msg) {
    switch (msg.type) {
      case "transcript":
        state.segments.push(msg.data);
        renderTranscript();
        break;
      case "metrics":
        state.metrics = msg.data;
        renderTalkBar();
        renderCoverage();
        break;
      case "summary":
        state.summary = msg.data.summary;
        renderSummary();
        break;
      case "comparison":
        state.compareResult = msg.data;
        renderMatchPanel();
        break;
      case "error":
        showToast(`Error: ${msg.data.message}`);
        break;
      case "status":
        showToast(msg.data.message || msg.data.status || "");
        break;
    }
  }

  function updateConnectionUI(status) {
    state.connectionStatus = status;
    const dot = $("#status-dot");
    const label = $("#status-label");
    dot.className = `status-dot ${status === "connected" ? "connected" : "disconnected"}`;
    label.textContent = status;
    // disable record btn if not connected
    $("#record-btn").disabled = status !== "connected";
  }

  // ── Audio Capture ────────────────────────────────────

  async function toggleRecording() {
    if (state.isRecording) {
      stopRecording();
    } else {
      await startRecording();
    }
  }

  async function startRecording() {
    try {
      showToast("Please select the tab/screen of your video call...");
      
      // 1. Capture system audio (candidate/call audio)
      let displayStream;
      try {
        displayStream = await navigator.mediaDevices.getDisplayMedia({
          video: true,
          audio: true,
        });
        displayStream.getVideoTracks().forEach(t => {
          t.stop();
          displayStream.removeTrack(t);
        });
      } catch (err) {
        showToast("Screen share cancelled. Cannot capture call audio.");
        return;
      }

      // 2. Capture local microphone (interviewer audio)
      let micStream;
      try {
        micStream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, sampleRate: 16000 }
        });
      } catch (err) {
        showToast("Microphone access denied. Cannot capture your voice.");
        displayStream.getTracks().forEach(t => t.stop());
        return;
      }

      // Keep references to stop them later
      state.displayStream = displayStream;
      state.micStream = micStream;

      // Initialize Web Audio API visualizer
      try {
        if (!state.audioCtx) {
          state.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        }
        if (state.audioCtx.state === "suspended") {
          await state.audioCtx.resume();
        }
        
        const source = state.audioCtx.createMediaStreamSource(micStream);
        const analyser = state.audioCtx.createAnalyser();
        analyser.fftSize = 256;
        source.connect(analyser);
        
        const bufferLength = analyser.frequencyBinCount;
        const dataArray = new Uint8Array(bufferLength);
        
        const canvas = $("#waveform-canvas");
        const ctx = canvas.getContext("2d");
        const container = $("#visualizer-container");
        container.classList.remove("hidden");
        
        canvas.width = container.clientWidth || 300;
        canvas.height = 60;
        
        state.visualizerActive = true;
        
        const drawWaveform = () => {
          if (!state.isRecording || !state.visualizerActive) {
            container.classList.add("hidden");
            return;
          }
          
          requestAnimationFrame(drawWaveform);
          analyser.getByteTimeDomainData(dataArray);
          
          // Clear canvas with deep card background color
          ctx.fillStyle = "#111118";
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          
          ctx.lineWidth = 2.5;
          
          // Create Indigo/Violet linear gradient for wave
          const gradient = ctx.createLinearGradient(0, 0, canvas.width, 0);
          gradient.addColorStop(0, "#6366f1");
          gradient.addColorStop(0.5, "#a78bfa");
          gradient.addColorStop(1, "#6366f1");
          ctx.strokeStyle = gradient;
          
          ctx.beginPath();
          const sliceWidth = canvas.width / bufferLength;
          let x = 0;
          
          for (let i = 0; i < bufferLength; i++) {
            const v = dataArray[i] / 128.0;
            const y = (v * canvas.height) / 2;
            
            if (i === 0) {
              ctx.moveTo(x, y);
            } else {
              ctx.lineTo(x, y);
            }
            x += sliceWidth;
          }
          
          ctx.lineTo(canvas.width, canvas.height / 2);
          ctx.stroke();
        };
        
        // Start animation loop
        drawWaveform();
      } catch (audioErr) {
        console.error("Visualizer initialization failed:", audioErr);
      }

      const mimeType = MediaRecorder.isTypeSupported("audio/webm;codecs=opus")
        ? "audio/webm;codecs=opus"
        : "audio/webm";

      // Mark recording BEFORE starting recorders
      state.isRecording = true;

      // 3. Mic recorder
      const micRecorder = new MediaRecorder(micStream, { mimeType });
      micRecorder.ondataavailable = async (e) => {
        // Guard: don't send if recording has been stopped
        if (!state.isRecording) return;
        if (e.data.size > 0 && state.ws?.readyState === WebSocket.OPEN) {
          const buffer = await e.data.arrayBuffer();
          // Double-check after async await
          if (!state.isRecording) return;
          const tagged = new Uint8Array(buffer.byteLength + 1);
          tagged[0] = 0; // 0 = Interviewer
          tagged.set(new Uint8Array(buffer), 1);
          state.ws.send(tagged);
        }
      };
      micRecorder.start();
      state.micRecorder = micRecorder;

      // 4. Display recorder (candidate/call audio)
      if (displayStream.getAudioTracks().length > 0) {
        const displayRecorder = new MediaRecorder(displayStream, { mimeType });
        displayRecorder.ondataavailable = async (e) => {
          if (!state.isRecording) return;
          if (e.data.size > 0 && state.ws?.readyState === WebSocket.OPEN) {
            const buffer = await e.data.arrayBuffer();
            if (!state.isRecording) return;
            const tagged = new Uint8Array(buffer.byteLength + 1);
            tagged[0] = 1; // 1 = Candidate
            tagged.set(new Uint8Array(buffer), 1);
            state.ws.send(tagged);
          }
        };
        displayRecorder.start();
        state.displayRecorder = displayRecorder;
        showToast("Recording started — capturing microphone (interviewer) and call audio (candidate)");
      } else {
        showToast("Recording started — capturing microphone (interviewer). NO call audio detected.");
      }

      // Interval to force new WebM headers
      state.recordInterval = setInterval(() => {
        if (!state.isRecording) return;
        if (state.micRecorder?.state === "recording") {
          state.micRecorder.stop();
          state.micRecorder.start();
        }
        if (state.displayRecorder?.state === "recording") {
          state.displayRecorder.stop();
          state.displayRecorder.start();
        }
      }, 5000);

      updateRecordButton();
    } catch (err) {
      showToast(`Audio error: ${err.message || "Failed to access audio"}`);
    }
  }

  function stopRecording() {
    state.isRecording = false;
    state.visualizerActive = false;
    $("#visualizer-container").classList.add("hidden");
    
    if (state.recordInterval) {
      clearInterval(state.recordInterval);
      state.recordInterval = null;
    }

    if (state.micRecorder?.state === "recording") state.micRecorder.stop();
    if (state.displayRecorder?.state === "recording") state.displayRecorder.stop();

    state.displayStream?.getTracks().forEach(t => t.stop());
    state.micStream?.getTracks().forEach(t => t.stop());

    state.displayStream = null;
    state.micStream = null;
    state.micRecorder = null;
    state.displayRecorder = null;
    updateRecordButton();
    showToast("Recording stopped");
  }

  function updateRecordButton() {
    const btn = $("#record-btn");
    if (state.isRecording) {
      btn.className = "btn btn-danger recording-pulse";
      btn.innerHTML = `<span>⏹</span> Stop`;
    } else {
      btn.className = "btn btn-primary";
      btn.innerHTML = `<span>🎙</span> Record`;
    }
  }

  function disconnectAll() {
    stopRecording();
    clearTimeout(state.reconnectTimer);
    state.ws?.close();
    state.ws = null;
    updateConnectionUI("disconnected");
  }

  // ── Render Functions ─────────────────────────────────

  function renderTranscript() {
    const body = $("#transcript-body");
    const count = $("#segment-count");
    count.textContent = `${state.segments.length} segments`;

    if (!state.segments.length) {
      body.innerHTML = `<div class="transcript-empty"><div class="icon">💬</div><p>Transcript will appear here once recording starts</p></div>`;
      return;
    }

    body.innerHTML = state.segments.map(seg => {
      const spk = seg.speaker || "unknown";
      const badge = spk === "interviewer" ? "I" : spk === "candidate" ? "C" : "?";
      return `<div class="segment" data-id="${seg.segment_id}">
        <div class="speaker-badge ${spk}" title="Click to toggle speaker">${badge}</div>
        <div class="segment-content">
          <div class="segment-meta">
            <span class="segment-speaker ${spk}" title="Click to toggle speaker">${spk}</span>
            <span class="segment-time">${formatTime(seg.start_time)}</span>
          </div>
          <p class="segment-text">${highlightKeywords(seg.text, state.topics)}</p>
        </div>
      </div>`;
    }).join("");

    body.querySelectorAll(".segment").forEach(el => {
      const badge = el.querySelector(".speaker-badge");
      const speakerSpan = el.querySelector(".segment-speaker");
      const segId = parseInt(el.dataset.id, 10);
      
      const toggleSpeaker = () => {
        const seg = state.segments.find(s => s.segment_id === segId);
        if (!seg) return;
        const newSpeaker = seg.speaker === "interviewer" ? "candidate" : "interviewer";
        seg.speaker = newSpeaker;
        
        // Send updated speaker back to the server
        sendJSON("assign_speaker", { segment_id: segId, speaker: newSpeaker });
        
        // Instantly recalculate ratios locally for UI responsiveness
        renderTranscript();
        recalculateLocalMetrics();
        renderTalkBar();
      };
      
      if (badge) badge.onclick = toggleSpeaker;
      if (speakerSpan) speakerSpan.onclick = toggleSpeaker;
    });

    body.scrollTop = body.scrollHeight;
  }

  function recalculateLocalMetrics() {
    let intTime = 0;
    let cndTime = 0;
    state.segments.forEach(seg => {
      const dur = seg.end_time - seg.start_time;
      if (seg.speaker === "interviewer") {
        intTime += dur;
      } else if (seg.speaker === "candidate") {
        cndTime += dur;
      }
    });
    const total = intTime + cndTime;
    if (total > 0) {
      state.metrics.interviewer_talk_ratio = intTime / total;
      state.metrics.candidate_talk_ratio = cndTime / total;
    } else {
      state.metrics.interviewer_talk_ratio = 0;
      state.metrics.candidate_talk_ratio = 0;
    }
  }

  function renderTalkBar() {
    const m = state.metrics;
    const hasData = m.interviewer_talk_ratio > 0 || m.candidate_talk_ratio > 0;
    const bar = $("#talk-bar");
    const legend = $("#talk-legend");
    const elapsed = $("#elapsed");

    if (hasData) {
      bar.innerHTML = `
        <div class="seg int-seg" style="width:${formatPct(m.interviewer_talk_ratio)}">${m.interviewer_talk_ratio > 0.15 ? `INT ${formatPct(m.interviewer_talk_ratio)}` : ""}</div>
        <div class="seg cnd-seg" style="width:${formatPct(m.candidate_talk_ratio)}">${m.candidate_talk_ratio > 0.15 ? `CND ${formatPct(m.candidate_talk_ratio)}` : ""}</div>`;
      legend.innerHTML = `<div class="legend-items">
        <div class="legend-item"><div class="legend-dot int-dot"></div>Interviewer ${formatPct(m.interviewer_talk_ratio)}</div>
        <div class="legend-item"><div class="legend-dot cnd-dot"></div>Candidate ${formatPct(m.candidate_talk_ratio)}</div>
      </div>`;
    } else {
      bar.innerHTML = `<div class="waiting">Waiting for speech data...</div>`;
      legend.innerHTML = `<div class="legend-items">
        <div class="legend-item"><div class="legend-dot int-dot"></div>Interviewer</div>
        <div class="legend-item"><div class="legend-dot cnd-dot"></div>Candidate</div>
      </div>`;
    }

    if (m.elapsed_seconds > 0) {
      elapsed.textContent = `${Math.floor(m.elapsed_seconds / 60)}m ${Math.floor(m.elapsed_seconds % 60)}s`;
    } else {
      elapsed.textContent = "";
    }
  }

  function renderCoverage() {
    const covered = state.metrics.covered_topics || [];
    const total = state.topics.length;
    const coveredCount = covered.length;
    const pct = total > 0 ? (coveredCount / total) * 100 : 0;

    $("#cov-count").textContent = `${coveredCount}/${total}`;
    $("#cov-progress").style.width = `${pct}%`;

    const chips = $("#cov-chips");
    if (!total) {
      chips.innerHTML = `<p style="font-size:12px;color:var(--text-muted)">No topics configured.</p>`;
      return;
    }
    chips.innerHTML = state.topics.map(t => {
      const is = covered.includes(t);
      return `<span class="topic-chip ${is ? "covered" : ""}">${is ? "✓ " : ""}${escapeHtml(t)}</span>`;
    }).join("");
  }

  function renderMatchPanel() {
    const hasKey = !!state.answerKey;
    const result = state.compareResult;
    const body = $("#match-body");
    const btn = $("#compare-btn");
    btn.disabled = !hasKey;

    if (!hasKey) {
      body.innerHTML = `<div class="match-placeholder">Upload an answer key to enable semantic comparison</div>`;
    } else if (!result) {
      body.innerHTML = `<div class="match-placeholder">Click "Analyze" to compute semantic match scores</div>`;
    } else {
      const overall = scoreRingSvg(result.overall_score, 90);
      const items = (result.scores || []).map(qs => {
        const color = qs.score >= 0.7 ? "var(--candidate)" : qs.score >= 0.4 ? "var(--warning)" : "var(--danger)";
        return `<div class="score-item" style="flex-direction:column;align-items:stretch;gap:4px;padding:12px">
          <div style="display:flex;align-items:center;gap:12px">
            ${scoreRingSvg(qs.score, 36)}
            <div style="flex:1;min-width:0">
              <div class="q-label" style="font-weight:600">${escapeHtml(qs.question_id)}</div>
              <div class="q-ideal" style="color:var(--text-muted);font-size:11px">Ideal: ${escapeHtml(qs.ideal_snippet)}</div>
            </div>
            <span class="q-score" style="color:${color}">${Math.round(qs.score * 100)}%</span>
          </div>
          ${qs.matched_text ? `<div class="q-matched" style="font-size:11px;color:#a78bfa;background:rgba(99,102,241,0.06);border:1px solid rgba(99,102,241,0.15);border-radius:6px;padding:8px;margin-top:6px;line-height:1.5"><strong>Candidate Said:</strong> "${escapeHtml(qs.matched_text)}"</div>` : ""}
        </div>`;
      }).join("");
      body.innerHTML = `
        <div class="overall-score"><div style="text-align:center">${overall}<p style="font-size:12px;color:var(--text-muted);margin-top:8px">Overall Match</p></div></div>
        <div class="score-list">${items}</div>`;
    }
  }

  function renderSummary() {
    const panel = $("#summary-panel");
    if (state.summary) {
      panel.classList.remove("hidden");
      $("#summary-text").textContent = state.summary;
    } else {
      panel.classList.add("hidden");
    }
  }

  // ── Init ─────────────────────────────────────────────

  document.addEventListener("DOMContentLoaded", () => {
    initSetup();
    initDashboard();
  });

})();
