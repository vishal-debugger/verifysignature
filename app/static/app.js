(() => {
  const uploadView = document.getElementById("uploadView");
  const activeView = document.getElementById("activeView");
  const dropZone = document.getElementById("dropZone");
  const fileInput = document.getElementById("fileInput");
  const chooseBtn = document.getElementById("chooseBtn");
  const addMoreBtn = document.getElementById("addMoreBtn");
  const fileQueueList = document.getElementById("fileQueueList");
  const queueStats = document.getElementById("queueStats");
  const clearAllBtn = document.getElementById("clearAllBtn");
  const downloadAllBtn = document.getElementById("downloadAllBtn");
  const activePanel = document.getElementById("activePanel");

  const MAX_BYTES = 25 * 1024 * 1024;
  // ~10s per step (~51s total for valid documents) with smooth 1s progress updates
  const STEPS = [
    { label: "Reading PDF structure & lock status", ms: 10000 },
    { label: "Checking embedded digital signature", ms: 10000 },
    { label: "Running anti-tamper integrity check", ms: 10000 },
    { label: "Matching India CCA trust hierarchy", ms: 11000 },
    { label: "Preparing validated printable PDF", ms: 10000 },
  ];
  const TOTAL_STEP_MS = STEPS.reduce((acc, s) => acc + s.ms, 0);

  /**
   * @type {Array<{
   *   id: string,
   *   file: File,
   *   password: string | null,
   *   phase: 'running' | 'done' | 'stopped',
   *   activeStep: number,
   *   completedSteps: number,
   *   failedStep: number,
   *   pct: number,
   *   remainingSec: number,
   *   downloading: boolean,
   *   report: any,
   *   timers: number[],
   *   ticker: number | null
   * }>}
   */
  let entries = [];
  let selectedId = null;

  function uid() {
    return `${Date.now()}-${Math.random().toString(36).slice(2, 9)}`;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  function clearEntryTimers(entry) {
    (entry.timers || []).forEach((t) => clearTimeout(t));
    entry.timers = [];
    if (entry.ticker) {
      clearInterval(entry.ticker);
      entry.ticker = null;
    }
  }

  function pillBadge(entry) {
    if (entry.phase === "running") {
      return `<span class="badge badge-neutral">${entry.pct}%</span>`;
    }
    const st = entry.report?.status;
    if (st === "valid") return `<span class="badge badge-valid">✓ Valid</span>`;
    if (st === "valid_expired_cert") return `<span class="badge badge-warn">✓ Expired Cert</span>`;
    if (st === "password_required") return `<span class="badge badge-warn">Locked</span>`;
    if (st === "unsigned") return `<span class="badge badge-neutral">Unsigned</span>`;
    return `<span class="badge badge-bad">Failed</span>`;
  }

  function renderQueue() {
    const hasFiles = entries.length > 0;
    uploadView.classList.toggle("hidden", hasFiles);
    activeView.classList.toggle("hidden", !hasFiles);

    if (!hasFiles) {
      fileQueueList.innerHTML = "";
      fileQueueList.classList.add("hidden");
      downloadAllBtn.classList.add("hidden");
      return;
    }

    const readyCount = entries.filter(
      (e) => e.phase === "done" && e.report?.can_generate_display_copy
    ).length;
    queueStats.textContent =
      entries.length === 1
        ? entries[0].file.name
        : `${entries.length} files · ${readyCount} validated`;
    downloadAllBtn.classList.toggle("hidden", readyCount < 2);
    fileQueueList.classList.toggle("hidden", entries.length < 2);

    fileQueueList.innerHTML = entries
      .map((e) => {
        const isActive = e.id === selectedId;
        return `
          <div class="file-pill ${isActive ? "active" : ""}" data-entry-id="${e.id}" role="button" tabindex="0">
            <span class="file-pill-name" title="${escapeHtml(e.file.name)}">${escapeHtml(e.file.name)}</span>
            <div class="file-pill-meta">
              <span>${formatBytes(e.file.size)}</span>
              ${pillBadge(e)}
              <button type="button" class="pill-remove" data-remove-id="${e.id}" aria-label="Remove file">✕</button>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderStepsList(entry) {
    return `
      <ul class="steps-list">
        ${STEPS.map((s, idx) => {
          let cls = "step-wait";
          let dot = String(idx + 1);
          let stateTxt = "Waiting";

          if (idx < entry.completedSteps) {
            cls = "step-done";
            dot = "✓";
            stateTxt = "Done";
          } else if (idx === entry.failedStep) {
            cls = "step-fail";
            dot = "✕";
            stateTxt = "Action needed";
          } else if (idx === entry.activeStep && entry.phase === "running") {
            cls = "step-active";
            dot = "";
            stateTxt = "Checking…";
          }

          return `
            <li class="step-row ${cls}">
              <div class="step-left">
                <span class="step-dot">${dot}</span>
                <span class="step-label">${escapeHtml(s.label)}</span>
              </div>
              <span class="step-state">${stateTxt}</span>
            </li>
          `;
        }).join("")}
      </ul>
    `;
  }

  function renderActivePanel() {
    const entry = entries.find((e) => e.id === selectedId);
    if (!entry) {
      activePanel.innerHTML = "";
      return;
    }

    const rep = entry.report;
    const isFinished = entry.phase === "done" || entry.phase === "stopped";
    const statusLabel =
      entry.phase === "running"
        ? "Verifying Document…"
        : rep?.status === "valid"
        ? "Verified & Authentic"
        : rep?.status === "valid_expired_cert"
        ? "Intact (Certificate Expired)"
        : rep?.status === "password_required"
        ? "Password Required"
        : rep?.status === "unsigned"
        ? "No Signature Found"
        : "Verification Failed";

    let outcomeHtml = "";

    if (isFinished && rep?.status === "password_required") {
      const hint = rep.password_wrong
        ? "Incorrect password. Please check and try again."
        : "This PDF is password-protected (for e-Aadhaar: first 4 letters of your name in CAPITALS + birth year).";
      outcomeHtml = `
        <form class="pw-box" data-pw-id="${entry.id}">
          <p>${escapeHtml(hint)}</p>
          <div class="pw-row">
            <input type="password" class="pw-input" placeholder="Enter PDF password…" required />
            <button type="submit" class="btn-navy btn-small">Unlock &amp; Verify</button>
          </div>
        </form>
      `;
    } else if (isFinished && rep?.can_generate_display_copy) {
      const sig = (rep.signatures || [])[0] || {};
      const issuedBy = rep.recognized_issuer?.short_name || sig.signer_name || "Verified Authority";
      const trustAnchor = sig.root_name || "India CCA Trust Chain";
      const signedOn = sig.signing_time_ist || sig.signing_time_utc || "Embedded timestamp unavailable";
      const integrityText =
        rep.status === "valid"
          ? `<span class="badge badge-valid">Intact &amp; Authentic</span>`
          : `<span class="badge badge-warn">Intact · Cert Expired</span>`;

      outcomeHtml = `
        <div class="summary-box">
          <div class="summary-row">
            <span class="summary-k">Issued By</span>
            <span class="summary-v">${escapeHtml(issuedBy)}</span>
          </div>
          <div class="summary-row">
            <span class="summary-k">Verified Authority</span>
            <span class="summary-v">${escapeHtml(trustAnchor)}</span>
          </div>
          <div class="summary-row">
            <span class="summary-k">Signed On</span>
            <span class="summary-v">${escapeHtml(signedOn)}</span>
          </div>
          <div class="summary-row">
            <span class="summary-k">Document Status</span>
            <span class="summary-v">${integrityText}</span>
          </div>
        </div>
        <div class="action-stack">
          <button type="button" class="btn-emerald download-single-btn" data-dl-id="${entry.id}" ${entry.downloading ? "disabled" : ""}>
            ${entry.downloading ? "Preparing Validated PDF…" : "Download Validated PDF"}
          </button>
        </div>
      `;
    } else if (isFinished && rep) {
      const alertCls = rep.status === "unsigned" ? "alert-warn" : "alert-bad";
      const extraNote =
        rep.status === "unsigned"
          ? " This PDF does not carry a cryptographic signature. Check our Issuers page if you downloaded a print-to-PDF copy."
          : "";
      outcomeHtml = `
        <div class="${alertCls}">
          ${escapeHtml(rep.message)}${escapeHtml(extraNote)}
        </div>
      `;
    }

    const pctLabel =
      entry.phase === "running" && entry.remainingSec > 0
        ? `${entry.pct}% · ~${entry.remainingSec}s`
        : `${entry.pct}%`;
    const fillClass =
      entry.phase === "done" && rep?.can_generate_display_copy
        ? "is-done"
        : entry.phase === "stopped"
        ? "is-stopped"
        : "";
    const pctClass =
      entry.phase === "done" && rep?.can_generate_display_copy ? "is-done" : "";

    activePanel.innerHTML = `
      <div>
        <div class="progress-header">
          <h3 class="progress-title">${escapeHtml(statusLabel)}</h3>
          <span class="progress-pct ${pctClass}" id="activePctBadge">${pctLabel}</span>
        </div>
        <div class="progress-track">
          <div class="progress-fill ${fillClass}" id="activeProgressBar" style="width: ${entry.pct}%"></div>
        </div>
        ${renderStepsList(entry)}
      </div>
      ${outcomeHtml}
    `;
  }

  function updateRunningProgressInPlace(entry) {
    if (entry.id !== selectedId) {
      renderQueue();
      return;
    }
    const pctBadge = document.getElementById("activePctBadge");
    const bar = document.getElementById("activeProgressBar");
    if (pctBadge) {
      pctBadge.textContent =
        entry.remainingSec > 0 ? `${entry.pct}% · ~${entry.remainingSec}s` : `${entry.pct}%`;
    }
    if (bar) {
      bar.style.width = `${entry.pct}%`;
    }
    const pillBadgeEl = fileQueueList.querySelector(
      `[data-entry-id="${entry.id}"] .badge`
    );
    if (pillBadgeEl) {
      pillBadgeEl.textContent = `${entry.pct}%`;
    }
  }

  function renderAll() {
    renderQueue();
    renderActivePanel();
  }

  function failAtStep(entry, stepIndex, report) {
    clearEntryTimers(entry);
    entry.report = report;
    entry.phase = "stopped";
    entry.completedSteps = stepIndex;
    entry.activeStep = -1;
    entry.failedStep = stepIndex;
    entry.pct = Math.max(15, Math.round((stepIndex / STEPS.length) * 100));
    renderAll();
  }

  async function processEntry(entry) {
    clearEntryTimers(entry);
    const startedAt = Date.now();
    entry.phase = "running";
    entry.activeStep = 0;
    entry.completedSteps = 0;
    entry.failedStep = -1;
    entry.pct = 2;
    entry.remainingSec = Math.ceil(TOTAL_STEP_MS / 1000);
    entry.report = null;
    renderAll();

    // Smooth 1-second ticker updates bar & countdown in place without resetting CSS spinner
    entry.ticker = setInterval(() => {
      if (!entries.some((e) => e.id === entry.id) || entry.phase !== "running") return;
      const elapsed = Date.now() - startedAt;
      entry.pct = Math.min(98, Math.max(2, Math.round((elapsed / TOTAL_STEP_MS) * 98)));
      entry.remainingSec = Math.max(1, Math.ceil((TOTAL_STEP_MS - elapsed) / 1000));
      updateRunningProgressInPlace(entry);
    }, 1000);

    if (entry.file.size > MAX_BYTES) {
      failAtStep(entry, 0, {
        status: "error",
        message: "File exceeds the 25 MB limit.",
        can_generate_display_copy: false,
      });
      return;
    }

    // Fire real backend validation in parallel with guided step-by-step UI
    const fd = new FormData();
    fd.append("file", entry.file);
    if (entry.password) fd.append("password", entry.password);

    const apiPromise = fetch("/api/validate", { method: "POST", body: fd })
      .then(async (resp) => {
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok) {
          return {
            status: "error",
            message: data.detail || "Validation failed.",
            can_generate_display_copy: false,
          };
        }
        return data;
      })
      .catch((err) => ({
        status: "error",
        message: `Network error: ${err?.message || err}`,
        can_generate_display_copy: false,
      }));

    // Short initial pause (~2s) before flagging password-locked / unreadable PDFs
    const minCheckDelay = new Promise((res) => {
      entry.timers.push(setTimeout(res, 2000));
    });

    const [report] = await Promise.all([apiPromise, minCheckDelay]);
    if (!entries.some((e) => e.id === entry.id)) return;

    entry.report = report;

    if (report.status === "password_required" || report.status === "error") {
      failAtStep(entry, 0, report);
      return;
    }

    if (report.status === "unsigned") {
      entry.completedSteps = 1;
      entry.activeStep = 1;
      renderAll();
      entry.timers.push(
        setTimeout(() => {
          if (entries.some((e) => e.id === entry.id)) failAtStep(entry, 1, report);
        }, 2500)
      );
      return;
    }

    if (!report.can_generate_display_copy) {
      const anyTampered = (report.signatures || []).some((s) => !s.intact);
      const stopIdx = anyTampered ? 2 : 3;
      let delay = 2500;
      for (let i = 1; i <= stopIdx; i++) {
        const stepIdx = i;
        entry.timers.push(
          setTimeout(() => {
            if (!entries.some((e) => e.id === entry.id)) return;
            entry.completedSteps = stepIdx;
            entry.activeStep = stepIdx;
            renderAll();
          }, delay)
        );
        delay += 2500;
      }
      entry.timers.push(
        setTimeout(() => {
          if (entries.some((e) => e.id === entry.id)) failAtStep(entry, stopIdx, report);
        }, delay)
      );
      return;
    }

    // Valid document: complete Step 1 at 10s, then each subsequent step at ~10s intervals (~51s total)
    const alreadyElapsed = Date.now() - startedAt;
    let nextAt = Math.max(0, STEPS[0].ms - alreadyElapsed);

    for (let idx = 1; idx < STEPS.length; idx++) {
      const stepIdx = idx;
      entry.timers.push(
        setTimeout(() => {
          if (!entries.some((e) => e.id === entry.id)) return;
          entry.completedSteps = stepIdx;
          entry.activeStep = stepIdx;
          renderAll();
        }, nextAt)
      );
      nextAt += STEPS[idx].ms;
    }

    entry.timers.push(
      setTimeout(() => {
        if (!entries.some((e) => e.id === entry.id)) return;
        clearEntryTimers(entry);
        entry.completedSteps = STEPS.length;
        entry.activeStep = -1;
        entry.pct = 100;
        entry.remainingSec = 0;
        entry.phase = "done";
        renderAll();
      }, nextAt)
    );
  }

  async function downloadValidatedCopy(entry) {
    entry.downloading = true;
    renderAll();

    const fd = new FormData();
    fd.append("file", entry.file);
    if (entry.password) fd.append("password", entry.password);

    try {
      const resp = await fetch("/api/display-copy", { method: "POST", body: fd });
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        alert(errData.detail || "Could not prepare validated PDF.");
        return;
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      const base = entry.file.name.replace(/\.pdf$/i, "");
      a.href = url;
      a.download = `${base}_validated.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } finally {
      entry.downloading = false;
      renderAll();
    }
  }

  function addFiles(fileList) {
    const pdfs = Array.from(fileList || []).filter(
      (f) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf")
    );
    if (!pdfs.length) return;

    const newEntries = pdfs.map((file) => ({
      id: uid(),
      file,
      password: null,
      phase: "running",
      activeStep: 0,
      completedSteps: 0,
      failedStep: -1,
      pct: 2,
      remainingSec: Math.ceil(TOTAL_STEP_MS / 1000),
      downloading: false,
      report: null,
      timers: [],
      ticker: null,
    }));

    entries = [...newEntries, ...entries];
    selectedId = newEntries[0].id;
    renderAll();

    for (const entry of newEntries) {
      processEntry(entry);
    }
  }

  chooseBtn.addEventListener("click", (e) => {
    e.stopPropagation();
    fileInput.click();
  });

  addMoreBtn.addEventListener("click", () => fileInput.click());

  dropZone.addEventListener("click", () => fileInput.click());
  dropZone.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });

  fileInput.addEventListener("change", () => {
    if (fileInput.files?.length) {
      addFiles(fileInput.files);
      fileInput.value = "";
    }
  });

  dropZone.addEventListener("dragover", (e) => {
    e.preventDefault();
    dropZone.classList.add("drag-over");
  });

  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag-over"));

  dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("drag-over");
    addFiles(e.dataTransfer?.files);
  });

  window.addEventListener("paste", (e) => {
    const files = e.clipboardData?.files;
    if (files?.length) addFiles(files);
  });

  fileQueueList.addEventListener("click", (e) => {
    const rm = e.target.closest("[data-remove-id]");
    if (rm) {
      e.stopPropagation();
      const id = rm.dataset.removeId;
      const target = entries.find((x) => x.id === id);
      if (target) clearEntryTimers(target);
      entries = entries.filter((x) => x.id !== id);
      if (selectedId === id) {
        selectedId = entries[0]?.id || null;
      }
      renderAll();
      return;
    }

    const pill = e.target.closest("[data-entry-id]");
    if (pill) {
      selectedId = pill.dataset.entryId;
      renderAll();
    }
  });

  activePanel.addEventListener("submit", (e) => {
    const form = e.target.closest("[data-pw-id]");
    if (!form) return;
    e.preventDefault();
    const entry = entries.find((x) => x.id === form.dataset.pwId);
    const pw = form.querySelector(".pw-input")?.value ?? "";
    if (entry && pw) {
      entry.password = pw;
      processEntry(entry);
    }
  });

  activePanel.addEventListener("click", (e) => {
    const dl = e.target.closest("[data-dl-id]");
    if (dl) {
      const entry = entries.find((x) => x.id === dl.dataset.dlId);
      if (entry) downloadValidatedCopy(entry);
    }
  });

  downloadAllBtn.addEventListener("click", async () => {
    const ready = entries.filter(
      (e) => e.phase === "done" && e.report?.can_generate_display_copy
    );
    for (const entry of ready) {
      await downloadValidatedCopy(entry);
    }
  });

  clearAllBtn.addEventListener("click", () => {
    entries.forEach(clearEntryTimers);
    entries = [];
    selectedId = null;
    renderAll();
  });
})();
