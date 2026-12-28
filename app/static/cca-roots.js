(() => {
  const rootsBody = document.getElementById("rootsTableBody");
  const caGrid = document.getElementById("caBreakdownGrid");
  const rootsCountMetric = document.getElementById("rootsCountMetric");
  const interCountMetric = document.getElementById("interCountMetric");

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function formatFingerprint(hex) {
    return String(hex || "").replace(/(.{4})/g, "$1 ").trim();
  }

  async function loadRoots() {
    try {
      const resp = await fetch("/api/roots");
      if (!resp.ok) throw new Error("Failed to load roots");
      const data = await resp.json();
      const roots = data.roots || [];
      const cas = data.intermediate_cas || [];

      rootsCountMetric.textContent = String(roots.length);
      interCountMetric.textContent = String(data.intermediates_count || 0);

      rootsBody.innerHTML = roots
        .map((r) => {
          const badge = r.is_active_2022
            ? `<span class="badge badge-valid">Active 2022–2042</span>`
            : `<span class="badge badge-neutral">Legacy Historical</span>`;
          const fp = escapeHtml(formatFingerprint(r.sha256));
          return `
            <tr>
              <td>
                <strong>${escapeHtml(r.common_name)}</strong>
                <div style="font-size:0.78rem;color:var(--muted);margin-top:2px">${escapeHtml(r.organization)}</div>
              </td>
              <td>${badge}</td>
              <td><code>${escapeHtml(r.valid_from)}</code> → <code>${escapeHtml(r.valid_to)}</code></td>
              <td>
                <div style="display:flex;align-items:flex-start;gap:8px;flex-wrap:wrap">
                  <code style="font-size:0.74rem;word-break:break-all;line-height:1.45">${fp}</code>
                  <button type="button" class="pager-btn" data-copy-fp="${escapeHtml(r.sha256)}">Copy</button>
                </div>
              </td>
            </tr>
          `;
        })
        .join("");

      if (cas.length) {
        caGrid.innerHTML = cas
          .map(
            (ca) => `
              <div class="pw-cheat-item" style="display:flex;justify-content:space-between;align-items:center;gap:10px">
                <strong style="margin:0;font-size:0.84rem">${escapeHtml(ca.name)}</strong>
                <span class="badge badge-neutral" style="flex-shrink:0">${ca.count} cert${ca.count === 1 ? "" : "s"}</span>
              </div>
            `
          )
          .join("");
      } else {
        caGrid.innerHTML = `<div class="pw-cheat-item">Intermediate CA summary unavailable.</div>`;
      }
    } catch {
      rootsBody.innerHTML = `<tr><td colspan="4" style="color:var(--red);padding:18px">Unable to load live CCA trust store right now.</td></tr>`;
    }
  }

  rootsBody.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-copy-fp]");
    if (!btn) return;
    const raw = btn.dataset.copyFp || "";
    try {
      await navigator.clipboard.writeText(raw);
      btn.textContent = "Copied!";
      setTimeout(() => {
        btn.textContent = "Copy";
      }, 1500);
    } catch {
      btn.textContent = "Failed";
    }
  });

  loadRoots();
})();
