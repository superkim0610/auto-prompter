(() => {
  const state = { script: null, idx: 0, running: false };

  const $ = (id) => document.getElementById(id);
  const setView = (name) => { document.body.className = `view-${name}`; };

  // ---------- Rendering ----------
  function applyLine(el, line, isCur) {
    if (!line) {
      el.textContent = "";
      el.className = `line ${isCur ? "line-cur" : (el === $("linePrev") ? "line-prev" : "line-next")} empty`;
      el.style.color = "";
      return;
    }
    const speaker = state.script.speakers[line.speaker] || {};
    const alignMap = { left: "align-left", right: "align-right", center: "align-center" };
    const align = alignMap[speaker.align] || "align-left";
    const baseClass = isCur
      ? "line-cur"
      : (el === $("linePrev") ? "line-prev" : "line-next");
    el.className = `line ${baseClass} ${align}`;
    el.style.color = speaker.color || "#ffffff";
    el.textContent = line.text;
  }

  function renderLines() {
    if (!state.script) return;
    const lines = state.script.lines;
    const idx = state.idx;
    applyLine($("linePrev"), lines[idx - 1] || null, false);
    applyLine($("lineCur"),  lines[idx]     || null, true);
    applyLine($("lineNext"), lines[idx + 1] || null, false);
    $("progress").textContent = `${idx + 1} / ${lines.length}`;
  }

  // ---------- Python → JS push handlers ----------
  window.setLineIndex = (idx) => {
    state.idx = idx;
    renderLines();
  };

  window.setStatus = (s) => {
    const el = $("status");
    el.textContent = s;
    el.className = `status ${s}`;
    state.running = s === "listening";
    $("btnStart").disabled = state.running;
    $("btnStop").disabled  = !state.running;
  };

  window.setError = (msg) => {
    const el = $("status");
    el.textContent = "error";
    el.className = "status error";
    console.error("[auto-prompter]", msg);
  };

  window.setVadState = (active) => {
    const dot = $("vadDot");
    if (!dot) return;
    dot.classList.toggle("active", !!active);
  };

  let _liveTextTimer = null;
  window.setLiveText = (text) => {
    const el = $("liveText");
    if (!el) return;
    el.textContent = text || "";
    el.classList.toggle("has-text", !!text);
    if (_liveTextTimer) clearTimeout(_liveTextTimer);
    if (text) {
      _liveTextTimer = setTimeout(() => {
        el.classList.remove("has-text");
      }, 4500);
    }
  };

  // ---------- Wait for pywebview bridge ----------
  function whenReady(cb) {
    if (window.pywebview && window.pywebview.api) return cb();
    window.addEventListener("pywebviewready", cb, { once: true });
  }

  // ---------- Upload view ----------
  $("fileInput").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    const text = await file.text();
    whenReady(async () => {
      const result = await window.pywebview.api.load_script(text);
      if (!result.ok) {
        $("uploadError").textContent = result.error || "Failed to load script.";
        return;
      }
      state.script = result.script;
      state.idx = result.idx || 0;
      setView("prompter");
      renderLines();
    });
  });

  // ---------- Prompter controls ----------
  $("btnStart").addEventListener("click", () => {
    whenReady(async () => {
      const r = await window.pywebview.api.start();
      if (!r.ok) window.setError(r.error || "start failed");
    });
  });

  $("btnStop").addEventListener("click", () => {
    whenReady(async () => { await window.pywebview.api.stop(); });
  });

  $("btnNext").addEventListener("click", () => {
    whenReady(async () => { await window.pywebview.api.next_line(); });
  });

  $("btnPrev").addEventListener("click", () => {
    whenReady(async () => { await window.pywebview.api.prev_line(); });
  });

  $("btnReset").addEventListener("click", () => {
    whenReady(async () => { await window.pywebview.api.reset(); });
  });

  $("thresholdInput").addEventListener("input", (e) => {
    const v = parseInt(e.target.value, 10);
    $("thresholdValue").textContent = v;
    whenReady(async () => { await window.pywebview.api.set_threshold(v); });
  });

  // ---------- Keyboard shortcuts (safety net) ----------
  document.addEventListener("keydown", (e) => {
    if (document.body.classList.contains("view-upload")) return;
    if (e.target.tagName === "INPUT") return;
    if (e.code === "Space" || e.code === "ArrowRight") {
      e.preventDefault();
      whenReady(async () => { await window.pywebview.api.next_line(); });
    } else if (e.code === "ArrowLeft") {
      e.preventDefault();
      whenReady(async () => { await window.pywebview.api.prev_line(); });
    } else if (e.code === "KeyD") {
      e.preventDefault();
      const el = $("liveText");
      const visible = el.dataset.visible !== "false";
      el.dataset.visible = visible ? "false" : "true";
    }
  });
})();
