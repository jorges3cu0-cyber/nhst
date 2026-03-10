async function apiJson(path, options = {}) {
    const opts = {
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      ...options,
    };
  
    const res = await fetch(path, opts);
    let body = null;
    try {
      body = await res.json();
    } catch (_) {
      // Non-JSON response is fine for some endpoints; caller can handle
    }
    return { res, body };
  }
  
  function setStatus(el, msg, ok = true) {
    if (!el) return;
    el.textContent = msg || "";
    el.className = "status " + (ok ? "ok" : "err");
  }
  
  function setGlobalStatus(msg, ok = true) {
    setStatus(document.getElementById("globalStatus"), msg, ok);
  }
  
  function byId(id) {
    return document.getElementById(id);
  }
  
  function lockTier(tierEl, locked) {
    if (!tierEl) return;
    tierEl.classList.toggle("locked", locked);
  
    const inputs = tierEl.querySelectorAll("input, textarea, button");
    inputs.forEach((n) => {
      // Keep Tier 0 usable always
      const tier = parseInt(tierEl.getAttribute("data-tier"), 10);
      if (tier === 0) return;
      n.disabled = locked;
    });
  }
  
  async function refreshState() {
    const { res, body } = await apiJson("/api/state", { method: "GET" });
    if (!res.ok || !body || !body.ok) {
      setGlobalStatus("Failed to load state.", false);
      return;
    }

    byId("unlockedTier").textContent = "All";
    byId("currentRole").textContent = body.role || "user";
    byId("displayName").textContent = body.display_name && body.display_name.trim()
      ? body.display_name
      : "(empty)";

    // All tiers are browseable for this assessment.
    for (let t = 1; t <= 4; t++) {
      const el = byId(`tier${t}`);
      lockTier(el, false);
    }

    setGlobalStatus("State refreshed.", true);
  }
  
  async function submitTier(tier) {
    const statusEl = byId(`tier${tier}Status`);
  
    // Tier 1 has no proof box requirement; it checks server-side state.
    let proof = "";
    const proofEl = byId(`tier${tier}Proof`);
    if (proofEl && !proofEl.disabled) {
      proof = (proofEl.value || "").trim();
    } else if (proofEl) {
      proof = (proofEl.value || "").trim();
    }
  
    const payload = tier === 1 ? {} : { proof };
  
    const { res, body } = await apiJson(`/api/tier/${tier}/submit`, {
      method: "POST",
      body: JSON.stringify(payload),
    });
  
    if (!res.ok || !body || !body.ok) {
      const msg = (body && body.error) ? body.error : "Submit failed";
      setStatus(statusEl, msg, false);
      return;
    }
  
    setStatus(statusEl, `Tier ${tier} complete. Unlocked tier: ${body.unlocked_tier}`, true);
    await refreshState();
  }
  
  async function saveWriteup(tier) {
    const statusEl = byId(`tier${tier}Status`);
    const ta = byId(`tier${tier}Writeup`);
    const text = (ta?.value || "").trim();
  
    if (!text) {
      setStatus(statusEl, "Write-up is empty.", false);
      return;
    }
  
    const { res, body } = await apiJson("/api/writeup", {
      method: "POST",
      body: JSON.stringify({ tier, text }),
    });
  
    if (!res.ok || !body || !body.ok) {
      const msg = (body && body.error) ? body.error : "Failed to save write-up";
      setStatus(statusEl, msg, false);
      return;
    }
  
    setStatus(statusEl, "Write-up saved.", true);
  }

  async function loginTier3() {
    const statusEl = byId("tier3LoginStatus");
    const outputEl = byId("tier3LoginResult");
    const username = (byId("tier3Username")?.value || "").trim();
    const password = (byId("tier3Password")?.value || "").trim();
    setStatus(statusEl, "Logging in...", true);
    if (outputEl) outputEl.textContent = "";

    const { res, body } = await apiJson("/api/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });

    if (!res.ok || !body || !body.ok) {
      const msg = (body && body.error) ? body.error : "Login failed";
      setStatus(statusEl, msg, false);
      return;
    }

    setStatus(statusEl, "Login successful. Flag shown below.", true);
    if (outputEl) outputEl.textContent = `role: ${body.role}\nflag: ${body.flag}`;
  }

  async function resetChallenge() {
    const { res, body } = await apiJson("/api/reset", { method: "POST", body: "{}" });
    if (!res.ok || !body || !body.ok) {
      setGlobalStatus("Reset failed.", false);
      return;
    }
  
    // Clear UI inputs (optional convenience)
    for (let t = 0; t <= 4; t++) {
      const proof = byId(`tier${t}Proof`);
      if (proof) proof.value = "";
      const w = byId(`tier${t}Writeup`);
      if (w) w.value = "";
      setStatus(byId(`tier${t}Status`), "", true);
    }
  
    setGlobalStatus("Reset complete.", true);
    await refreshState();
  }

  async function pingTier0() {
    const statusEl = byId("tier0PingStatus");
    setStatus(statusEl, "Calling /api/ping...", true);
    const { res } = await apiJson("/api/ping", { method: "GET" });
    if (!res.ok) {
      setStatus(statusEl, "Ping failed.", false);
      return;
    }
    setStatus(statusEl, "Ping OK. Check response headers for X-CTF-T0.", true);
  }

  async function updateRole() {
    const statusEl = byId("tier1RoleStatus");
    const role = (byId("tier1Role")?.value || "").trim();
    if (!role) {
      setStatus(statusEl, "Role is empty.", false);
      return;
    }
    setStatus(statusEl, "Updating role...", true);
    const { res, body } = await apiJson("/api/profile/update", {
      method: "POST",
      body: JSON.stringify({ role }),
    });
    if (!res.ok || !body || !body.ok) {
      const msg = (body && body.error) ? body.error : "Update failed";
      setStatus(statusEl, msg, false);
      return;
    }
    setStatus(statusEl, "Role updated.", true);
    await refreshState();
  }

  async function fetchReport() {
    const statusEl = byId("tier2ReportStatus");
    const outputEl = byId("tier2ReportBody");
    const reportId = (byId("tier2ReportId")?.value || "").trim();
    if (!reportId) {
      setStatus(statusEl, "Report ID is empty.", false);
      return;
    }
    setStatus(statusEl, "Fetching report...", true);
    if (outputEl) outputEl.textContent = "";
    const { res, body } = await apiJson(`/api/report?report_id=${encodeURIComponent(reportId)}`, { method: "GET" });
    if (!res.ok || !body || !body.ok) {
      const msg = (body && body.error) ? body.error : "Fetch failed";
      setStatus(statusEl, msg, false);
      return;
    }
    setStatus(statusEl, "Report loaded.", true);
    if (outputEl) outputEl.textContent = JSON.stringify(body.report, null, 2);
  }

  async function searchEmployees() {
    const statusEl = byId("tier3SearchStatus");
    const outputEl = byId("tier3SearchResults");
    const q = (byId("tier3Search")?.value || "").trim();
    setStatus(statusEl, "Searching...", true);
    if (outputEl) outputEl.textContent = "";
    const { res, body } = await apiJson(`/api/employee_search?q=${encodeURIComponent(q)}`, { method: "GET" });
    if (!res.ok || !body || !body.ok) {
      const msg = (body && body.error) ? body.error : "Search failed";
      setStatus(statusEl, msg, false);
      return;
    }
    setStatus(statusEl, `Found ${body.results.length} result(s).`, true);
    if (outputEl) outputEl.textContent = JSON.stringify(body.results, null, 2);
  }

  async function saveDisplayName() {
    const statusEl = byId("tier4DisplayStatus");
    const displayName = (byId("tier4DisplayName")?.value || "").trim();
    setStatus(statusEl, "Saving...", true);
    const { res, body } = await apiJson("/api/settings/display_name", {
      method: "POST",
      body: JSON.stringify({ display_name: displayName }),
    });
    if (!res.ok || !body || !body.ok) {
      const msg = (body && body.error) ? body.error : "Save failed";
      setStatus(statusEl, msg, false);
      return;
    }
    setStatus(statusEl, "Display name saved.", true);
    await refreshState();
  }

  async function runExport() {
    const statusEl = byId("tier4ExportStatus");
    const outputEl = byId("tier4ExportBody");
    setStatus(statusEl, "Running export...", true);
    if (outputEl) outputEl.textContent = "";
    const res = await fetch("/api/admin/export", { credentials: "same-origin" });
    if (!res.ok) {
      setStatus(statusEl, "Export failed.", false);
      return;
    }
    const text = await res.text();
    setStatus(statusEl, "Export complete.", true);
    if (outputEl) outputEl.textContent = text;
  }

  async function saveXssNote() {
    const statusEl = byId("xssSaveStatus");
    const note = (byId("xssNote")?.value || "").trim();
    if (!note) {
      setStatus(statusEl, "Note is empty.", false);
      return;
    }
    setStatus(statusEl, "Saving note...", true);
    const { res, body } = await apiJson("/api/xss/submit", {
      method: "POST",
      body: JSON.stringify({ note }),
    });
    if (!res.ok || !body || !body.ok) {
      const msg = (body && body.error) ? body.error : "Save failed";
      setStatus(statusEl, msg, false);
      return;
    }
    setStatus(statusEl, "Saved. Reloading preview...", true);
    window.location.reload();
  }

  function wireButtons() {
    // Tier submit buttons
    document.querySelectorAll("button[data-submit-tier]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const tier = Number(btn.getAttribute("data-submit-tier"));
        setStatus(byId(`tier${tier}Status`), "Submitting...", true);
        await submitTier(tier);
      });
    });
  
    // Write-up save buttons
    document.querySelectorAll("button[data-save-writeup]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const tier = Number(btn.getAttribute("data-save-writeup"));
        setStatus(byId(`tier${tier}Status`), "Saving write-up...", true);
        await saveWriteup(tier);
      });
    });
  
    byId("btnRefresh")?.addEventListener("click", refreshState);
    byId("btnReset")?.addEventListener("click", resetChallenge);
    byId("tier0Ping")?.addEventListener("click", pingTier0);
    byId("tier1RoleSave")?.addEventListener("click", updateRole);
    byId("tier2FetchReport")?.addEventListener("click", fetchReport);
    byId("tier3SearchBtn")?.addEventListener("click", searchEmployees);
    byId("tier3LoginBtn")?.addEventListener("click", loginTier3);
    byId("tier4DisplaySave")?.addEventListener("click", saveDisplayName);
    byId("tier4ExportBtn")?.addEventListener("click", runExport);
    byId("xssSave")?.addEventListener("click", saveXssNote);
  }
  
  (async function init() {
    wireButtons();
    // IMPORTANT: do NOT auto-fetch /api/ping here.
    // Candidates must discover the Tier 0 header token via their own tooling.
    await refreshState();
  })();
  
