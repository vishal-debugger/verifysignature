(() => {
  const grid = document.getElementById("issuersGrid");
  const searchInput = document.getElementById("issuerSearch");
  const filterTabs = Array.from(document.querySelectorAll(".filter-tab"));
  const issuerCountMetric = document.getElementById("issuerCountMetric");
  const checkedCountPill = document.getElementById("checkedCountPill");
  const checkedCountMetric = document.getElementById("checkedCountMetric");

  let allIssuers = [];
  let activeCategory = "all";

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function render() {
    const query = (searchInput.value || "").trim().toLowerCase();

    const filtered = allIssuers.filter((item) => {
      if (activeCategory !== "all" && item.category !== activeCategory) {
        return false;
      }
      if (!query) return true;
      const haystack = [
        item.name,
        item.short_name,
        item.code,
        item.category_label,
        item.official_domain,
        item.source_note,
        item.quirk_note || "",
        ...(item.documents || []),
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    });

    if (!filtered.length) {
      grid.innerHTML = `<div class="empty-state">No matching issuers found for “${escapeHtml(searchInput.value)}”. Try searching for <code>e-Aadhaar</code>, <code>GST</code>, <code>Tamil Nadu</code>, or <code>DigiLocker</code>.</div>`;
      return;
    }

    grid.innerHTML = filtered
      .map((item) => {
        const docsHtml = (item.documents || [])
          .map((d) => `<span class="doc-chip">${escapeHtml(d)}</span>`)
          .join("");

        const statusBadge = item.cca_compliant
          ? `<span class="badge badge-valid">CCA Trusted</span>`
          : `<span class="badge badge-warn">Non-CCA / Note</span>`;

        const statsHtml =
          item.checked_count > 0
            ? `<span class="issuer-stat">${item.checked_count.toLocaleString()} checked · ${item.pass_rate_pct}% passed</span>`
            : "";

        const pwHtml = item.password_hint
          ? `<div class="issuer-note"><strong>Password tip:</strong> ${escapeHtml(item.password_hint)}</div>`
          : "";

        const quirkHtml = item.quirk_note
          ? `<div class="issuer-warning">${escapeHtml(item.quirk_note)}</div>`
          : "";

        return `
          <article class="issuer-card ${item.cca_compliant ? "" : "issuer-card-warn"}">
            <div class="issuer-head">
              <div class="issuer-code">${escapeHtml(item.code)}</div>
              <div class="issuer-head-meta">
                <span class="issuer-cat">${escapeHtml(item.category_label)}</span>
                ${statusBadge}
              </div>
            </div>
            <h3>${escapeHtml(item.name)}</h3>
            <div class="doc-chips">${docsHtml}</div>
            <p class="issuer-source">${escapeHtml(item.source_note)}</p>
            ${pwHtml}
            ${quirkHtml}
            <div class="issuer-foot">
              <a href="${escapeHtml(item.official_url)}" target="_blank" rel="noopener noreferrer" class="issuer-link">
                Official website ↗ (${escapeHtml(item.official_domain)})
              </a>
              ${statsHtml}
            </div>
          </article>
        `;
      })
      .join("");
  }

  filterTabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      activeCategory = btn.dataset.category || "all";
      filterTabs.forEach((t) => t.classList.toggle("active", t === btn));
      render();
    });
  });

  searchInput.addEventListener("input", render);

  async function loadIssuers() {
    try {
      const resp = await fetch("/api/issuers");
      const data = await resp.json();
      allIssuers = data.issuers || [];
      issuerCountMetric.textContent = String(allIssuers.length);
      if ((data.total_checked || 0) > 0) {
        checkedCountMetric.textContent = data.total_checked.toLocaleString();
        checkedCountPill.classList.remove("hidden");
      }
      render();
    } catch {
      grid.innerHTML = `<div class="empty-state">Unable to load issuers directory right now.</div>`;
    }
  }

  loadIssuers();
})();
