(() => {
  const heroBand = document.querySelector(".hero-band");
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
  const resultStudio = document.getElementById("resultStudio");
  const pwModalBackdrop = document.getElementById("pwModalBackdrop");
  const pwModalCard = document.getElementById("pwModalCard");
  const pwModalClose = document.getElementById("pwModalClose");
  const pwModalCancel = document.getElementById("pwModalCancel");
  const pwModalFilePill = document.getElementById("pwModalFilePill");
  const pwModalHint = document.getElementById("pwModalHint");
  const pwModalForm = document.getElementById("pwModalForm");
  const pwModalInput = document.getElementById("pwModalInput");
  const pwEyeToggle = document.getElementById("pwEyeToggle");
  let modalEntryId = null;
  let modalCloseTimer = null;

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
   *   printing: boolean,
   *   validatedBlob: Blob | null,
   *   previewPage: number,
   *   previewLoading: boolean,
   *   previewPages: Record<number, string>,
   *   previewError: string | null,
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

    fileQueueList.innerHTML = renderQueuePillsHtml();
  }

  function renderQueuePillsHtml() {
    return entries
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
            if (entry.report?.status === "password_required") {
              cls = "step-wait";
              dot = "🔒";
              stateTxt = "Locked";
            } else {
              cls = "step-fail";
              dot = "✕";
              stateTxt = "Action needed";
            }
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
        ? "Incorrect password. Please double-check and try again."
        : "This PDF is password-protected (e.g. e-Aadhaar: first 4 CAPITALS + birth year).";
      outcomeHtml = `
        <div class="pw-box">
          <p>${escapeHtml(hint)}</p>
          <div class="pw-row">
            <button type="button" class="btn-navy btn-small" data-reopen-pw="${entry.id}" style="width:100%">
              🔒 Enter PDF Password to Unlock
            </button>
          </div>
        </div>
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
          <button type="button" class="btn-ghost btn-small jump-studio-btn" data-jump-studio="1">
            View Full Report &amp; Live Preview ↓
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

  function buildChecksHtml(rep, sig) {
    const isActive = rep.status === "valid";
    const fullCov = !sig.coverage || sig.coverage === "ENTIRE_FILE";
    const checks = [
      {
        cls: sig.intact ? "ok" : "bad",
        icon: sig.intact ? "✓" : "✕",
        title: sig.intact ? "Unchanged since signing" : "Document modified after signing",
        sub: "Cryptographic hash matches the signed PDF bytes.",
      },
      {
        cls: fullCov ? "ok" : "info",
        icon: fullCov ? "✓" : "!",
        title: fullCov ? "Covers the entire document" : `Partial coverage (${sig.coverage})`,
        sub: "Signature protects the complete file content.",
      },
      {
        cls: sig.root_name ? "ok" : "bad",
        icon: sig.root_name ? "✓" : "✕",
        title: `Certificate chain reaches ${sig.root_name || "India CCA root"}`,
        sub: "Verified against official CCA India trust anchors.",
      },
      {
        cls: isActive ? "ok" : "info",
        icon: isActive ? "✓" : "!",
        title: isActive
          ? "Signed with an active certificate"
          : "Valid at signing time (certificate expired since signing)",
        sub: `Validity window: ${sig.cert_valid_from || "–"} to ${sig.cert_valid_to || "–"}`,
      },
      {
        cls: "info",
        icon: "i",
        title: "Offline CCA verification",
        sub: "Live CRL/OCSP revocation is not queried for zero-leak privacy.",
      },
    ];

    return `
      <ul class="studio-checks">
        ${checks
          .map(
            (c) => `
          <li class="studio-check-item">
            <span class="studio-chk-dot ${c.cls}">${c.icon}</span>
            <div>
              <strong>${escapeHtml(c.title)}</strong>
              <div style="font-size:0.78rem;color:var(--muted);margin-top:2px">${escapeHtml(c.sub)}</div>
            </div>
          </li>
        `
          )
          .join("")}
      </ul>
    `;
  }

  function buildTrustChainHtml(sig) {
    const chain = sig.chain || [];
    if (!chain.length) {
      return `<p class="lifetime-note">Certificate chain details unavailable.</p>`;
    }
    return `
      <ol class="vchain-list">
        ${chain
          .map((c, idx) => {
            const isRoot = idx === chain.length - 1;
            return `
              <li class="vchain-item ${isRoot ? "is-root" : ""}">
                <span class="vchain-cn">${escapeHtml(c.common_name)}${isRoot ? " · Root" : ""}</span>
                <span class="vchain-dates">${c.organization ? `${escapeHtml(c.organization)} · ` : ""}${escapeHtml(c.valid_from)} → ${escapeHtml(c.valid_to)}</span>
              </li>
            `;
          })
          .join("")}
      </ol>
    `;
  }

  function buildLifetimeHtml(rep, sig) {
    const fromStr = sig.cert_valid_from;
    const toStr = sig.cert_valid_to;
    const signStr = sig.signing_time_utc;
    let markerPct = 50;
    if (fromStr && toStr && signStr) {
      const start = Date.parse(fromStr);
      const end = Date.parse(toStr);
      const signed = Date.parse(signStr.replace(" UTC", "Z"));
      if (!Number.isNaN(start) && !Number.isNaN(end) && !Number.isNaN(signed) && end > start) {
        markerPct = Math.max(4, Math.min(96, Math.round(((signed - start) / (end - start)) * 100)));
      }
    }
    const isExpired = rep.status === "valid_expired_cert";
    const issuerLink = rep.recognized_issuer?.official_url
      ? `<p class="lifetime-note">Official source: <a class="issuer-link" href="${escapeHtml(rep.recognized_issuer.official_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(rep.recognized_issuer.official_domain)} ↗</a></p>`
      : "";

    return `
      <div class="lifetime-bar-wrap">
        <div style="display:flex;justify-content:space-between;align-items:center;font-size:0.8rem;font-weight:700">
          <span>${isExpired ? "Signed within valid window (now expired)" : "Active Certificate Window"}</span>
          <span style="color:${isExpired ? "var(--amber)" : "var(--emerald)"}">${isExpired ? "Expired" : "Active"}</span>
        </div>
        <div class="lifetime-track ${isExpired ? "is-expired" : ""}">
          <div class="lifetime-fill" style="width:${markerPct}%"></div>
          <span class="lifetime-marker" style="left:${markerPct}%" title="Document signed here"></span>
        </div>
        <div class="lifetime-labels">
          <span>Issued: ${escapeHtml(fromStr || "–")}</span>
          <span>Expires: ${escapeHtml(toStr || "–")}</span>
        </div>
      </div>
      <p class="lifetime-note">
        <strong>Signed on:</strong> ${escapeHtml(sig.signing_time_ist || sig.signing_time_utc || "Timestamp not embedded")}
      </p>
      ${issuerLink}
    `;
  }

  function renderResultStudio() {
    const entry = entries.find((e) => e.id === selectedId);
    const showStudio = Boolean(
      entry && entry.phase === "done" && entry.report?.can_generate_display_copy
    );
    if (heroBand) {
      heroBand.classList.toggle("hidden", showStudio);
    }
    if (!showStudio) {
      resultStudio.classList.add("hidden");
      resultStudio.innerHTML = "";
      return;
    }

    const rep = entry.report;
    const sig = (rep.signatures || [])[0] || {};
    const isActive = rep.status === "valid";
    const issuedBy = rep.recognized_issuer?.short_name || sig.signer_name || "Verified Authority";
    const trustAnchor = sig.root_name || "India CCA Trust Chain";
    const signedOn = sig.signing_time_ist || sig.signing_time_utc || "Not embedded";
    const totalPages = rep.page_count || 1;
    const curPage = entry.previewPage || 0;
    const previewImg = entry.previewPages?.[curPage];

    let previewBody = `<div class="preview-loading">Rendering validated PDF preview…</div>`;
    if (entry.previewError) {
      previewBody = `<div class="preview-loading">${escapeHtml(entry.previewError)}</div>`;
    } else if (previewImg) {
      previewBody = `<img data-clarity-mask="true" src="${previewImg}" alt="Validated PDF page ${curPage + 1} preview" />`;
    }

    const batchBarHtml =
      entries.length > 1
        ? `<div class="studio-queue">${renderQueuePillsHtml()}</div>`
        : "";

    resultStudio.classList.remove("hidden");
    resultStudio.innerHTML = `
      <div class="studio-card">
        <div class="studio-bar">
          <div class="studio-bar-left">
            <img src="/static/images/favicon.svg?v=20261224b" width="38" height="38" alt="" />
            <div>
              <h2>${isActive ? "Signature Verified &amp; Authentic" : "Valid at Signing Time (Cert Expired)"}</h2>
              <p class="studio-bar-sub">${escapeHtml(issuedBy)} · Signed by ${escapeHtml(sig.signer_name || "Authorized Signer")}</p>
            </div>
          </div>
          <div class="studio-bar-actions">
            <span class="${isActive ? "studio-pill-ok" : "studio-pill-warn"}">${escapeHtml(trustAnchor)}</span>
            <button type="button" class="btn-hero-ghost" data-studio-add="1">+ Add PDF</button>
            <button type="button" class="btn-hero-ghost" data-studio-reset="1">Verify Another PDF</button>
          </div>
        </div>
        ${batchBarHtml}

        <div class="studio-grid">
          <div class="studio-left">
            ${buildChecksHtml(rep, sig)}

            <div class="studio-actions">
              <button type="button" class="btn-emerald" data-dl-id="${entry.id}" ${entry.downloading ? "disabled" : ""}>
                ${entry.downloading ? "Preparing PDF…" : "⬇ Download Validated PDF"}
              </button>
              <button type="button" class="btn-print" data-print-id="${entry.id}" ${entry.printing ? "disabled" : ""}>
                ${entry.printing ? "Opening Print…" : "🖨 Print Copy"}
              </button>
            </div>

            <div class="studio-meta">
              <div class="summary-row">
                <span class="summary-k">Document</span>
                <span class="summary-v">${escapeHtml(entry.file.name)} (${totalPages} pg)</span>
              </div>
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
            </div>
          </div>

          <div class="preview-frame">
            <div class="preview-toolbar">
              <span class="preview-title">Live Validated Copy Preview</span>
              <div class="preview-pager">
                <button type="button" class="pager-btn" data-prev-page="${entry.id}" ${curPage <= 0 || entry.previewLoading ? "disabled" : ""}>‹ Prev</button>
                <span>Page ${curPage + 1} of ${totalPages}</span>
                <button type="button" class="pager-btn" data-next-page="${entry.id}" ${curPage >= totalPages - 1 || entry.previewLoading ? "disabled" : ""}>Next ›</button>
              </div>
            </div>
            <div class="preview-canvas-wrap">
              ${previewBody}
            </div>
          </div>
        </div>

        <div class="studio-trust-row">
          <div class="studio-subcard">
            <h3>Who Vouches for Whom (Trust Chain)</h3>
            ${buildTrustChainHtml(sig)}
          </div>
          <div class="studio-subcard">
            <h3>Certificate Lifetime</h3>
            ${buildLifetimeHtml(rep, sig)}
          </div>
        </div>
      </div>
    `;
  }

  function openPasswordModal(entry) {
    if (!pwModalBackdrop || !entry) return;
    if (modalCloseTimer) {
      clearTimeout(modalCloseTimer);
      modalCloseTimer = null;
    }
    modalEntryId = entry.id;
    pwModalFilePill.textContent = `${entry.file.name} · ${formatBytes(entry.file.size)}`;

    if (entry.report?.password_wrong) {
      pwModalHint.classList.add("is-error");
      pwModalHint.textContent =
        "Incorrect password. Please check and try again (e-Aadhaar: first 4 CAPITALS + birth year, e.g. RAVI1995).";
    } else {
      pwModalHint.classList.remove("is-error");
      pwModalHint.innerHTML =
        "For e-Aadhaar, enter the first 4 letters of your name in CAPITALS + birth year (e.g. <code>RAVI1995</code>).";
    }

    pwModalInput.value = "";
    pwModalInput.type = "password";
    pwModalBackdrop.classList.remove("is-closing", "hidden");

    if (entry.report?.password_wrong && pwModalCard) {
      pwModalCard.classList.remove("is-shake");
      void pwModalCard.offsetWidth;
      pwModalCard.classList.add("is-shake");
    }

    setTimeout(() => {
      pwModalInput?.focus();
    }, 60);
  }

  function closePasswordModal(immediate = false) {
    if (!pwModalBackdrop || pwModalBackdrop.classList.contains("hidden")) return;
    modalEntryId = null;
    if (modalCloseTimer) {
      clearTimeout(modalCloseTimer);
      modalCloseTimer = null;
    }
    if (immediate) {
      pwModalBackdrop.classList.add("hidden");
      pwModalBackdrop.classList.remove("is-closing");
      pwModalCard?.classList.remove("is-shake");
      return;
    }
    pwModalBackdrop.classList.add("is-closing");
    modalCloseTimer = setTimeout(() => {
      pwModalBackdrop.classList.add("hidden");
      pwModalBackdrop.classList.remove("is-closing");
      pwModalCard?.classList.remove("is-shake");
      modalCloseTimer = null;
    }, 230);
  }

  function renderAll() {
    renderQueue();
    renderActivePanel();
    renderResultStudio();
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
    entry.validatedBlob = null;
    entry.printing = false;
    entry.previewPage = 0;
    entry.previewLoading = false;
    entry.previewPages = {};
    entry.previewError = null;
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

    if (report.status === "password_required") {
      failAtStep(entry, 0, report);
      if (entry.id === selectedId) {
        openPasswordModal(entry);
      }
      return;
    }

    if (report.status === "error") {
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
        loadPreview(entry, 0);
        if (entry.id === selectedId) {
          window.scrollTo({ top: 0, behavior: "smooth" });
        }
      }, nextAt)
    );
  }

  async function fetchValidatedBlob(entry) {
    if (entry.validatedBlob) return entry.validatedBlob;
    const fd = new FormData();
    fd.append("file", entry.file);
    if (entry.password) fd.append("password", entry.password);
    const resp = await fetch("/api/display-copy", { method: "POST", body: fd });
    if (!resp.ok) {
      const errData = await resp.json().catch(() => ({}));
      throw new Error(errData.detail || "Could not prepare validated PDF.");
    }
    const blob = await resp.blob();
    entry.validatedBlob = blob;
    return blob;
  }

  async function loadPreview(entry, pageIdx) {
    if (entry.previewPages[pageIdx]) {
      entry.previewPage = pageIdx;
      renderResultStudio();
      return;
    }
    entry.previewPage = pageIdx;
    entry.previewLoading = true;
    entry.previewError = null;
    renderResultStudio();

    try {
      const fd = new FormData();
      fd.append("file", entry.file);
      if (entry.password) fd.append("password", entry.password);
      fd.append("page", String(pageIdx));
      const resp = await fetch("/api/preview", { method: "POST", body: fd });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        entry.previewError = data.detail || "Preview unavailable.";
      } else {
        entry.previewPages[data.page] = data.image_data_url;
        entry.previewPage = data.page;
      }
    } catch (err) {
      entry.previewError = `Preview error: ${err?.message || err}`;
    } finally {
      entry.previewLoading = false;
      renderResultStudio();
    }
  }

  async function downloadValidatedCopy(entry) {
    entry.downloading = true;
    renderAll();

    try {
      const blob = await fetchValidatedBlob(entry);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      const base = entry.file.name.replace(/\.pdf$/i, "");
      a.href = url;
      a.download = `${base}_validated.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      alert(err?.message || "Could not prepare validated PDF.");
    } finally {
      entry.downloading = false;
      renderAll();
    }
  }

  async function printValidatedCopy(entry) {
    entry.printing = true;
    renderResultStudio();

    try {
      const blob = await fetchValidatedBlob(entry);
      const url = URL.createObjectURL(blob);
      const iframe = document.createElement("iframe");
      iframe.style.position = "fixed";
      iframe.style.width = "0";
      iframe.style.height = "0";
      iframe.style.border = "0";
      iframe.src = url;
      document.body.appendChild(iframe);
      iframe.onload = () => {
        try {
          iframe.contentWindow?.focus();
          iframe.contentWindow?.print();
        } catch {
          window.open(url, "_blank", "noopener");
        }
        setTimeout(() => {
          iframe.remove();
          URL.revokeObjectURL(url);
        }, 60000);
      };
    } catch (err) {
      alert(err?.message || "Could not prepare print copy.");
    } finally {
      entry.printing = false;
      renderResultStudio();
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
      printing: false,
      validatedBlob: null,
      previewPage: 0,
      previewLoading: false,
      previewPages: {},
      previewError: null,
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
    const reopenPw = e.target.closest("[data-reopen-pw]");
    if (reopenPw) {
      const entry = entries.find((x) => x.id === reopenPw.dataset.reopenPw);
      if (entry) openPasswordModal(entry);
      return;
    }
    const dl = e.target.closest("[data-dl-id]");
    if (dl) {
      const entry = entries.find((x) => x.id === dl.dataset.dlId);
      if (entry) downloadValidatedCopy(entry);
      return;
    }
    if (e.target.closest("[data-jump-studio]")) {
      resultStudio.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  });

  if (pwModalForm) {
    pwModalForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const entry = entries.find((x) => x.id === modalEntryId);
      const pw = pwModalInput?.value ?? "";
      if (entry && pw) {
        closePasswordModal(false);
        entry.password = pw;
        processEntry(entry);
      }
    });
  }

  if (pwEyeToggle && pwModalInput) {
    pwEyeToggle.addEventListener("click", () => {
      const showing = pwModalInput.type === "text";
      pwModalInput.type = showing ? "password" : "text";
      pwEyeToggle.setAttribute("aria-label", showing ? "Show password" : "Hide password");
      pwModalInput.focus();
    });
  }

  if (pwModalClose) {
    pwModalClose.addEventListener("click", () => closePasswordModal(false));
  }
  if (pwModalCancel) {
    pwModalCancel.addEventListener("click", () => closePasswordModal(false));
  }
  if (pwModalBackdrop) {
    pwModalBackdrop.addEventListener("click", (e) => {
      if (e.target === pwModalBackdrop) closePasswordModal(false);
    });
  }
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closePasswordModal(false);
  });

  resultStudio.addEventListener("click", (e) => {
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
      const chosen = entries.find((x) => x.id === selectedId);
      if (chosen && chosen.phase === "done" && chosen.report?.can_generate_display_copy && !chosen.previewPages?.[chosen.previewPage || 0]) {
        loadPreview(chosen, chosen.previewPage || 0);
      }
      return;
    }
    if (e.target.closest("[data-studio-add]")) {
      fileInput.click();
      return;
    }
    const dl = e.target.closest("[data-dl-id]");
    if (dl) {
      const entry = entries.find((x) => x.id === dl.dataset.dlId);
      if (entry) downloadValidatedCopy(entry);
      return;
    }
    const pr = e.target.closest("[data-print-id]");
    if (pr) {
      const entry = entries.find((x) => x.id === pr.dataset.printId);
      if (entry) printValidatedCopy(entry);
      return;
    }
    const prevBtn = e.target.closest("[data-prev-page]");
    if (prevBtn) {
      const entry = entries.find((x) => x.id === prevBtn.dataset.prevPage);
      if (entry && entry.previewPage > 0) loadPreview(entry, entry.previewPage - 1);
      return;
    }
    const nextBtn = e.target.closest("[data-next-page]");
    if (nextBtn) {
      const entry = entries.find((x) => x.id === nextBtn.dataset.nextPage);
      const total = entry?.report?.page_count || 1;
      if (entry && entry.previewPage < total - 1) loadPreview(entry, entry.previewPage + 1);
      return;
    }
    if (e.target.closest("[data-studio-reset]")) {
      entries.forEach(clearEntryTimers);
      entries = [];
      selectedId = null;
      renderAll();
      window.scrollTo({ top: 0, behavior: "smooth" });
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
    closePasswordModal(true);
    entries.forEach(clearEntryTimers);
    entries = [];
    selectedId = null;
    renderAll();
  });
})();
