/* NorthStar DRE — Operational Incident Console Client */
let STATE = {
  overview: null,
  selectedIncident: "INC-03",
  selectedDagRun: "RUN-20261226-01",
  recoveryIncident: "INC-01",
};

const fmtUSD = (v) =>
  "$" + Number(v || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

const esc = (s) =>
  String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

async function fetchJSON(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || "Request failed");
  }
  return res.json();
}

const TAB_TITLES = {
  overview: [
    "Operational Incident Overview",
    "Deterministic monitoring, evidence-based root cause, and human-gated recovery for NorthStar Retail Analytics",
  ],
  observability: [
    "Pipeline Observability & Log Stream",
    "Consolidated run metadata, task timings, count mismatch flags, and searchable execution logs",
  ],
  deepdive: [
    "Incident Deep-Dive & AI Root-Cause",
    "Deterministic rule evidence, SQL/Python impact, drift/reconciliation diagnostics, and structured AI analysis",
  ],
  recovery: [
    "Recovery Planner & Human Approval Console",
    "Safe, local, reversible staging simulations with mandatory human sign-off and before/after verification",
  ],
  audit: [
    "Audit Trail, Batch Registry & Raw Integrity",
    "Immutable SHA-256 source verification, idempotent control registry, and approval audit history",
  ],
};

function switchTab(tabId) {
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabId));
  document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabId}`));
  const [title, sub] = TAB_TITLES[tabId] || TAB_TITLES.overview;
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;

  if (tabId === "observability") loadObservability();
  if (tabId === "deepdive") loadDeepDive(STATE.selectedIncident);
  if (tabId === "recovery") loadRecoveryConsole();
  if (tabId === "audit") loadAudit();
}

async function loadOverview() {
  const data = await fetchJSON("/api/overview");
  STATE.overview = data;

  // Sidebar status
  document.getElementById("nav-incident-count").textContent = data.kpis.total_incidents;
  const aiToggle = document.getElementById("ai-toggle");
  aiToggle.checked = data.ai_enabled;
  document.getElementById("ai-status-hint").textContent = data.ai_enabled
    ? "Mode: Fallback / Demo Ready"
    : "Mode: AI Disabled (Deterministic)";
  document.getElementById("ai-degraded-banner").classList.toggle("hidden", data.ai_enabled);

  const intact = data.raw_integrity.all_intact;
  document.getElementById("integrity-dot").classList.toggle("bad", !intact);
  document.getElementById("integrity-title").textContent = intact ? "Raw Files Intact" : "Integrity Alert";
  document.getElementById("integrity-sub").textContent = `${data.raw_integrity.checked_files} files SHA-256 verified`;

  // KPI strip
  const k = data.kpis;
  document.getElementById("overview-kpis").innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Pipeline Runs</div>
      <div class="kpi-value">${k.total_runs}</div>
      <div class="kpi-meta">${k.healthy_runs} healthy · ${k.failed_runs} failed · ${k.warning_runs} warn</div>
    </div>
    <div class="kpi-card critical">
      <div class="kpi-label">Active Incidents</div>
      <div class="kpi-value">${k.total_incidents}</div>
      <div class="kpi-meta">${k.critical_incidents} CRITICAL · ${k.high_incidents} HIGH</div>
    </div>
    <div class="kpi-card warn">
      <div class="kpi-label">Affected Records</div>
      <div class="kpi-value">${k.affected_records.toLocaleString()}</div>
      <div class="kpi-meta">Across orders, payments & DQ checks</div>
    </div>
    <div class="kpi-card accent">
      <div class="kpi-label">Revenue Exposure</div>
      <div class="kpi-value">${fmtUSD(k.total_financial_exposure_usd)}</div>
      <div class="kpi-meta">Deterministic Python/SQL total</div>
    </div>
    <div class="kpi-card success">
      <div class="kpi-label">Recovery Score (A8)</div>
      <div class="kpi-value">${k.effectiveness_score_pct}%</div>
      <div class="kpi-meta">${k.resolved_count} resolved · ${k.partially_resolved_count} partial · ${k.open_count} open</div>
    </div>
  `;

  // Incident queue table
  const tbody = document.querySelector("#incident-queue-table tbody");
  tbody.innerHTML = data.incidents
    .map(
      (inc) => `
      <tr>
        <td><strong>#${inc.priority_rank}</strong></td>
        <td>
          <div style="font-weight:700;color:#fff">${esc(inc.incident_id)}</div>
          <div style="font-size:11px;color:var(--text-muted)">${esc(inc.category)}</div>
        </td>
        <td><span class="badge badge-INFO">${esc(inc.affected_stage)}</span></td>
        <td><span class="badge badge-${esc(inc.severity)}">${esc(inc.severity)}</span></td>
        <td><strong>${inc.impact.affected_records}</strong></td>
        <td style="font-variant-numeric:tabular-nums">${fmtUSD(inc.impact.estimated_financial_exposure_usd)}</td>
        <td>
          <div class="score-wrap">
            <div class="score-bar"><div class="score-fill" style="width:${Math.min(100, inc.priority_score)}%"></div></div>
            <strong>${inc.priority_score.toFixed(1)}</strong>
          </div>
        </td>
        <td>
          <button class="btn btn-secondary btn-sm" onclick="inspectIncident('${inc.incident_id}')">Investigate</button>
        </td>
      </tr>`
    )
    .join("");

  // Exposure chart
  const maxExp = Math.max(...data.incidents.map((i) => i.impact.estimated_financial_exposure_usd), 1);
  const sevColors = {
    CRITICAL: "linear-gradient(90deg, #dc2626, #f87171)",
    HIGH: "linear-gradient(90deg, #ea580c, #fb923c)",
    MEDIUM: "linear-gradient(90deg, #d97706, #fbbf24)",
    LOW: "linear-gradient(90deg, #059669, #34d399)",
  };
  document.getElementById("exposure-chart").innerHTML = data.incidents
    .map((inc) => {
      const pct = Math.max(6, Math.round((inc.impact.estimated_financial_exposure_usd / maxExp) * 100));
      return `
        <div class="bar-row">
          <div class="bar-label">${esc(inc.incident_id)}</div>
          <div class="bar-track">
            <div class="bar-val" style="width:${pct}%;background:${sevColors[inc.severity] || sevColors.LOW}"></div>
          </div>
          <div class="bar-num">${fmtUSD(inc.impact.estimated_financial_exposure_usd)} <span style="color:var(--text-dim);font-weight:500">(${inc.impact.affected_records})</span></div>
        </div>`;
    })
    .join("");

  document.getElementById("severity-legend").innerHTML = Object.entries(data.severity_conditions)
    .map(([sev, desc]) => `<div><span class="badge badge-${sev}">${sev}</span> <span style="margin-left:4px">${esc(desc.slice(0, 56))}…</span></div>`)
    .join("");

  // DAG selector
  const dagSelect = document.getElementById("dag-run-select");
  dagSelect.innerHTML = data.dag.run_impacts
    .map((r) => `<option value="${esc(r.run_id)}" ${r.run_id === STATE.selectedDagRun ? "selected" : ""}>${esc(r.run_id)} — ${esc(r.pipeline_name)} (${esc(r.overall_state)})</option>`)
    .join("");
  renderDag(STATE.selectedDagRun);
}

function renderDag(runId) {
  if (!STATE.overview) return;
  const dag = STATE.overview.dag;
  const impact = dag.run_impacts.find((r) => r.run_id === runId) || dag.run_impacts[1];
  const container = document.getElementById("dag-visualizer");
  container.innerHTML = dag.stages
    .map((s, idx) => {
      const st = impact.stage_statuses[s.id] || "NOT_APPLICABLE";
      const isRestart = impact.restart_point === s.id;
      const arrow = idx < dag.stages.length - 1 ? `<div class="dag-arrow">→</div>` : "";
      return `
        <div class="dag-node state-${esc(st)}">
          <div class="dag-stage-id">${esc(s.id)}</div>
          <div class="dag-stage-label">${esc(s.label)}</div>
          <span class="badge badge-${esc(st)}">${esc(st)}</span>
          ${isRestart ? `<div style="margin-top:6px;font-size:10.5px;color:#fde68a;font-weight:700">⟲ RESTART POINT</div>` : ""}
        </div>${arrow}`;
    })
    .join("");

  document.getElementById("dag-summary").innerHTML =
    impact.restart_point === "none"
      ? `<strong>Run ${esc(impact.run_id)} (${esc(impact.pipeline_name)})</strong> completed cleanly with zero blocked downstream stages.`
      : `<strong>Run ${esc(impact.run_id)} (${esc(impact.pipeline_name)}):</strong> Restart strictly from <strong>${esc(impact.restart_point)}</strong>. Blocked downstream stages that must NOT run until fixed: <strong>${esc(impact.blocked_downstream.join(", ") || "none")}</strong>.`;
}

function inspectIncident(incidentId) {
  STATE.selectedIncident = incidentId;
  STATE.recoveryIncident = incidentId;
  switchTab("deepdive");
}

async function loadObservability() {
  const obs = await fetchJSON("/api/observability");
  const tbody = document.querySelector("#runs-table tbody");
  tbody.innerHTML = obs.runs
    .map((r) => {
      const color = r.load_ratio_pct >= 100 && !r.has_mismatch ? "#10b981" : r.load_ratio_pct === 0 ? "#ef4444" : "#f59e0b";
      const flags = r.count_mismatches.length
        ? r.count_mismatches.map((m) => `<div style="font-size:11px;color:#fca5a5">• ${esc(m)}</div>`).join("")
        : `<span class="badge badge-PASS">CONSISTENT</span>`;
      return `
        <tr>
          <td><strong>${esc(r.run_id)}</strong></td>
          <td>${esc(r.pipeline_name)}</td>
          <td><span class="badge badge-${esc(r.status)}">${esc(r.status)}</span></td>
          <td>${r.duration_seconds}s</td>
          <td>
            <div>${r.source_count} → <strong>${r.loaded_count}</strong> (${r.load_ratio_pct}%)</div>
            <div class="ratio-bar"><div class="ratio-fill" style="width:${Math.min(100, r.load_ratio_pct)}%;background:${color}"></div></div>
          </td>
          <td>${r.rejected_count}</td>
          <td>${r.failure_stage !== "none" ? `<span class="badge badge-ERROR">${esc(r.failure_stage)}</span>` : "—"}</td>
          <td>${flags}</td>
        </tr>`;
    })
    .join("");

  const runSel = document.getElementById("log-run-filter");
  if (runSel.options.length <= 1) {
    obs.runs.forEach((r) => {
      const o = document.createElement("option");
      o.value = r.run_id;
      o.textContent = r.run_id;
      runSel.appendChild(o);
    });
  }
  loadLogs();
}

async function loadLogs() {
  const run = document.getElementById("log-run-filter").value;
  const sev = document.getElementById("log-sev-filter").value;
  const search = document.getElementById("log-search").value;
  const q = new URLSearchParams({ run_id: run, severity: sev, search });
  const data = await fetchJSON(`/api/logs?${q.toString()}`);
  document.getElementById("log-stream").innerHTML = data.logs.length
    ? data.logs
        .map(
          (l) => `
          <div class="log-line">
            <span class="log-ts">${esc(l.timestamp)}</span>
            <span class="log-run">${esc(l.run_id)}</span>
            <span class="badge badge-${esc(l.severity)}">${esc(l.severity)}</span>
            <span class="log-code">${esc(l.error_code)}</span>
            <span>[${esc(l.stage)}] ${esc(l.message)}</span>
          </div>`
        )
        .join("")
    : `<div style="color:var(--text-muted);padding:16px">No logs match the current filter.</div>`;
}

async function loadDeepDive(incidentId) {
  STATE.selectedIncident = incidentId;
  const allInc = STATE.overview ? STATE.overview.incidents : (await fetchJSON("/api/incidents")).incidents;
  document.getElementById("deepdive-selector").innerHTML = allInc
    .map(
      (i) => `
      <button class="inc-pill ${i.incident_id === incidentId ? "active" : ""}" onclick="loadDeepDive('${i.incident_id}')">
        <span>${esc(i.incident_id)}</span>
        <span class="badge badge-${esc(i.severity)}">${esc(i.severity)}</span>
      </button>`
    )
    .join("");

  const detail = await fetchJSON(`/api/incidents/${incidentId}`);
  const inc = detail.incident;
  const ai = detail.ai_diagnosis;
  const imp = inc.impact;

  let extraPanel = "";
  if (incidentId === "INC-03" && imp.reconciliation) {
    const r = imp.reconciliation;
    extraPanel = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Deterministic Order-to-Payment Reconciliation</h2>
            <p class="card-sub">Cross-verified in Python & SQLite against 500 paid orders</p>
          </div>
          <span class="badge badge-CRITICAL">Net Variance: ${fmtUSD(r.net_ledger_variance_usd)}</span>
        </div>
        <div class="metric-strip">
          <div class="metric-box"><div class="m-label">Expected Order Total</div><div class="m-val">${fmtUSD(r.expected_order_total_usd)}</div></div>
          <div class="metric-box"><div class="m-label">Raw Successful Payments</div><div class="m-val">${fmtUSD(r.raw_successful_payment_total_usd)}</div></div>
          <div class="metric-box"><div class="m-label">Missing Payments</div><div class="m-val" style="color:#f87171">${r.missing_payment_count} (${fmtUSD(r.missing_payment_usd)})</div></div>
          <div class="metric-box"><div class="m-label">Amount Mismatches</div><div class="m-val" style="color:#fbbf24">${r.amount_mismatch_count} (${fmtUSD(r.amount_mismatch_usd)})</div></div>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Exception Category</th><th>Row Count</th><th>Financial Impact</th><th>Action</th></tr></thead>
            <tbody>
              <tr><td>Missing Payment References</td><td>${r.missing_payment_count}</td><td>${fmtUSD(r.missing_payment_usd)}</td><td>Escalate to payment processor settlement API</td></tr>
              <tr><td>Amount Mismatched Payments</td><td>${r.amount_mismatch_count}</td><td>${fmtUSD(r.amount_mismatch_usd)}</td><td>Inspect coupon/discount rounding</td></tr>
              <tr><td>Failed / Pending Payments</td><td>${r.non_success_payment_count}</td><td>${fmtUSD(r.non_success_payment_usd)}</td><td>Exclude from settled revenue</td></tr>
              <tr><td>Duplicate Payment Rows</td><td>${r.duplicate_payment_row_count} (${r.duplicate_payment_id_count} dup IDs)</td><td>${fmtUSD(r.duplicate_overcount_usd)}</td><td>Quarantine webhook replays</td></tr>
              <tr><td>Orphan Payments (No Order)</td><td>${r.orphan_payment_count}</td><td>${fmtUSD(r.orphan_payment_usd)}</td><td>Quarantine for Finance lookup</td></tr>
            </tbody>
          </table>
        </div>
      </div>`;
  } else if (incidentId === "INC-04" && imp.schema_drift) {
    const d = imp.schema_drift;
    extraPanel = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Schema Contract Drift Report (A7)</h2>
            <p class="card-sub">Contract ${esc(d.contract_name)} v${esc(d.contract_version)} vs ${esc(d.incoming_file)}</p>
          </div>
          <span class="badge badge-HIGH">${d.total_differences} Differences</span>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Change Type</th><th>Expected Column / Type</th><th>Incoming Column / Type</th><th>Detail</th></tr></thead>
            <tbody>
              ${d.renamed.map((x) => `<tr><td><span class="badge badge-HIGH">RENAMED</span></td><td>${esc(x.expected_column)} (${esc(x.expected_type)})</td><td>${esc(x.incoming_column)} (${esc(x.incoming_type)})</td><td>Similarity ${(x.similarity * 100).toFixed(0)}%</td></tr>`).join("")}
              ${d.removed.map((x) => `<tr><td><span class="badge badge-CRITICAL">REMOVED</span></td><td>${esc(x.column)} (${esc(x.expected_type)})</td><td>—</td><td>Nullable: ${x.nullable}</td></tr>`).join("")}
              ${d.added.map((x) => `<tr><td><span class="badge badge-INFO">ADDED</span></td><td>—</td><td>${esc(x.column)} (${esc(x.incoming_type)})</td><td>Route to metadata</td></tr>`).join("")}
              ${d.type_changed.map((x) => `<tr><td><span class="badge badge-WARN">TYPE_CHANGED</span></td><td>${esc(x.column)} (${esc(x.expected_type)})</td><td>${esc(x.column)} (${esc(x.incoming_type)})</td><td>Samples: ${esc(x.sample_values.join(", "))}</td></tr>`).join("")}
            </tbody>
          </table>
        </div>
        <div class="callout" style="margin-top:12px;margin-bottom:0"><strong>Compatibility Strategy:</strong> ${esc(d.compatibility_strategy)}</div>
      </div>`;
  } else if (incidentId === "INC-05" && imp.watermark) {
    const w = imp.watermark;
    extraPanel = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Watermark & Late-Arriving Records (A3)</h2>
            <p class="card-sub">Last successful watermark: ${esc(w.last_successful_watermark)}</p>
          </div>
          <span class="badge badge-WARN">${w.late_count} Late Records (${w.late_pct}%)</span>
        </div>
        <div class="metric-strip">
          <div class="metric-box"><div class="m-label">Total Batch Rows</div><div class="m-val">${w.total_records}</div></div>
          <div class="metric-box"><div class="m-label">On-Time Rows</div><div class="m-val" style="color:#34d399">${w.ontime_count}</div></div>
          <div class="metric-box"><div class="m-label">Late-Arriving Rows</div><div class="m-val" style="color:#fbbf24">${w.late_count}</div></div>
          <div class="metric-box"><div class="m-label">Revenue at Risk</div><div class="m-val">${fmtUSD(w.revenue_at_risk_usd)}</div></div>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>Order ID</th><th>Product</th><th>Event Timestamp</th><th>Hours Late</th><th>Amount</th><th>Source</th></tr></thead>
            <tbody>
              ${w.sample_late_records.slice(0, 6).map((r) => `<tr><td>${esc(r.order_id)}</td><td>${esc(r.product_id)}</td><td>${esc(r.order_date)}</td><td>${r.hours_late}h</td><td>${fmtUSD(r.revenue_at_risk)}</td><td>${esc(r.source_system)}</td></tr>`).join("")}
            </tbody>
          </table>
        </div>
      </div>`;
  } else if (incidentId === "INC-06" && imp.dq_breakdown) {
    const q = imp.dq_breakdown;
    extraPanel = `
      <div class="card">
        <div class="card-header">
          <div>
            <h2>Data-Quality Threshold Breach Breakdown</h2>
            <p class="card-sub">Batch completed technically — quarantine recommended over full accept or drop</p>
          </div>
          <span class="badge badge-HIGH">${q.failure_rate_pct}% vs ${q.threshold_pct}% limit</span>
        </div>
        <div class="metric-strip">
          <div class="metric-box"><div class="m-label">Valid Clean Rows</div><div class="m-val" style="color:#34d399">${q.valid_count}</div></div>
          <div class="metric-box"><div class="m-label">Invalid Dates</div><div class="m-val" style="color:#f87171">${q.invalid_dates_count}</div></div>
          <div class="metric-box"><div class="m-label">Missing / Unknown FKs</div><div class="m-val" style="color:#fbbf24">${q.invalid_fk_count}</div></div>
          <div class="metric-box"><div class="m-label">Negative Quantities</div><div class="m-val" style="color:#fb923c">${q.negative_quantity_count}</div></div>
        </div>
      </div>`;
  }

  document.getElementById("deepdive-content").innerHTML = `
    <div class="card">
      <div class="card-header">
        <div>
          <h2>${esc(inc.incident_id)}: ${esc(inc.title)}</h2>
          <p class="card-sub">${esc(inc.ranking_rationale)}</p>
        </div>
        <div style="display:flex;gap:7px">
          <span class="badge badge-${esc(inc.severity)}">${esc(inc.severity)}</span>
          <span class="badge badge-purple">${esc(inc.rule_id)}</span>
          <button class="btn btn-primary btn-sm" onclick="goRecover('${inc.incident_id}')">Open Recovery Plan →</button>
        </div>
      </div>
      <div class="metric-strip">
        <div class="metric-box"><div class="m-label">Missing Orders / Refs</div><div class="m-val">${imp.missing_orders}</div></div>
        <div class="metric-box"><div class="m-label">Duplicate Records</div><div class="m-val">${imp.duplicate_orders}</div></div>
        <div class="metric-box"><div class="m-label">Affected Products</div><div class="m-val">${imp.affected_products}</div></div>
        <div class="metric-box"><div class="m-label">Financial Exposure</div><div class="m-val" style="color:#38bdf8">${fmtUSD(imp.estimated_financial_exposure_usd)}</div></div>
      </div>
      <div class="code-block">RULE TRIGGERED: ${esc(inc.rule_expression)}\nEVALUATED: ${esc(inc.triggered_condition)}\nSEVERITY REASON: ${esc(inc.severity_reason)}</div>
      <div style="margin-top:10px;font-size:12px;color:var(--text-muted)"><strong>Dashboard Metrics at Risk:</strong></div>
      <div class="tag-row">${imp.dashboard_metrics_at_risk.map((m) => `<span class="tag">${esc(m)}</span>`).join("")}</div>
    </div>

    ${extraPanel}

    <div class="ai-panel">
      <div class="card-header">
        <div>
          <h2>AI Root-Cause Assistant (Mission C & A4 Structured Contract)</h2>
          <p class="card-sub">Context-scoped diagnosis · AI NEVER executes SQL/shell or invents numeric values</p>
        </div>
        <div style="display:flex;gap:7px;flex-wrap:wrap">
          <span class="badge badge-purple">${esc(ai.mode)}</span>
          <span class="badge badge-PASS">Contract Validated ✓</span>
          <span class="badge badge-INFO">Confidence: ${esc(ai.confidence)}</span>
        </div>
      </div>
      ${ai.raw_warning ? `<div class="callout" style="margin-bottom:10px">${esc(ai.raw_warning)}</div>` : ""}
      <div class="grid-2" style="margin-bottom:0">
        <div>
          <p><strong>Summary:</strong> ${esc(ai.summary)}</p>
          <p style="margin-top:8px"><strong>Likely Cause:</strong> ${esc(ai.likely_cause)}</p>
          <p style="margin-top:10px"><strong>Hypotheses (Explicitly Labelled):</strong></p>
          <ul class="ai-list">${ai.hypotheses.map((h) => `<li>${esc(h)}</li>`).join("")}</ul>
          <p style="margin-top:10px"><strong>Risks:</strong></p>
          <ul class="ai-list">${ai.risks.map((r) => `<li>${esc(r)}</li>`).join("")}</ul>
        </div>
        <div>
          <p><strong>Evidence References:</strong></p>
          <ul class="ai-list">${ai.evidence_refs.map((e) => `<li>${esc(e)}</li>`).join("")}</ul>
          <p style="margin-top:10px"><strong>Recommended Actions (Advisory Only):</strong></p>
          <ul class="ai-list">${ai.recommended_actions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>
          <p style="margin-top:10px"><strong>Next Diagnostic Checks:</strong></p>
          <ul class="ai-list">${ai.next_diagnostic_checks.map((c) => `<li>${esc(c)}</li>`).join("")}</ul>
        </div>
      </div>
    </div>
  `;
}

function goRecover(incidentId) {
  STATE.recoveryIncident = incidentId;
  switchTab("recovery");
}

async function loadRecoveryConsole() {
  const sc = await fetchJSON("/api/scorecard");
  document.getElementById("scorecard-grid").innerHTML = sc.scorecard
    .map((c) => {
      const cls = c.effectiveness_status === "RESOLVED" ? "resolved" : c.effectiveness_status === "PARTIALLY_RESOLVED" ? "partial" : "";
      return `
        <div class="sc-card ${cls}">
          <div class="sc-top">
            <strong>${esc(c.incident_id)}</strong>
            <span class="badge badge-${esc(c.effectiveness_status)}">${esc(c.effectiveness_status)}</span>
          </div>
          <div class="sc-title">${esc(c.title)}</div>
          <div class="sc-checks">
            ${c.verification_checks.map((v) => `<div><span class="badge badge-${esc(v.result)}">${esc(v.result)}</span> ${esc(v.check)}</div>`).join("")}
          </div>
          ${c.output_path ? `<div style="margin-top:7px;font-size:10.5px;color:#7dd3fc">Output: ${esc(c.output_path)}</div>` : ""}
        </div>`;
    })
    .join("");

  const sel = document.getElementById("recovery-incident-select");
  sel.innerHTML = sc.scorecard
    .map((c) => `<option value="${esc(c.incident_id)}" ${c.incident_id === STATE.recoveryIncident ? "selected" : ""}>${esc(c.incident_id)} — ${esc(c.effectiveness_status)}</option>`)
    .join("");
  renderRecoveryPlan(STATE.recoveryIncident);
}

async function renderRecoveryPlan(incidentId) {
  STATE.recoveryIncident = incidentId;
  const detail = await fetchJSON(`/api/incidents/${incidentId}`);
  document.getElementById("recovery-plan-list").innerHTML = detail.recovery_plan
    .map(
      (step) => `
      <div class="plan-step ${step.classification === "REJECTED_UNSAFE" ? "rejected" : ""}">
        <div class="plan-head">
          <div class="plan-title">Step ${step.step}: ${esc(step.title)}</div>
          <span class="badge badge-${esc(step.classification)}">${esc(step.classification)}</span>
        </div>
        <div style="font-size:12px;color:#dbeafe">${esc(step.purpose)}</div>
        <div class="plan-meta">
          <div><strong>Precondition:</strong> ${esc(step.precondition)}</div>
          <div><strong>Expected:</strong> ${esc(step.expected_result)}</div>
          <div><strong>Risk:</strong> ${esc(step.risk)}</div>
          <div><strong>Rollback:</strong> ${esc(step.rollback)}</div>
        </div>
      </div>`
    )
    .join("");
}

async function loadAudit() {
  const data = await fetchJSON("/api/audit");
  document.querySelector("#batches-table tbody").innerHTML = data.processed_batches
    .map(
      (b) => `
      <tr>
        <td><strong>${esc(b.batch_id)}</strong></td>
        <td>${esc(b.pipeline_name)}</td>
        <td>${b.record_count}</td>
        <td><code>${esc(b.checksum)}</code></td>
        <td><span class="badge badge-PASS">${esc(b.status)}</span></td>
        <td>${esc(b.processed_at)}</td>
      </tr>`
    )
    .join("");

  document.querySelector("#integrity-table tbody").innerHTML = data.raw_integrity.files
    .map(
      (f) => `
      <tr>
        <td><code>${esc(f.file)}</code></td>
        <td><code>${esc(f.sha256_prefix || "—")}</code></td>
        <td><span class="badge badge-${esc(f.status === "INTACT" ? "INTACT" : "FAILED")}">${esc(f.status)}</span></td>
      </tr>`
    )
    .join("");

  const auditTbody = document.querySelector("#audit-table tbody");
  auditTbody.innerHTML = data.audit_trail.length
    ? data.audit_trail
        .map(
          (a) => `
          <tr>
            <td>#${a.audit_id}</td>
            <td>${esc(a.timestamp)}</td>
            <td><strong>${esc(a.incident_id)}</strong></td>
            <td>${esc(a.action_name)}</td>
            <td><span class="badge badge-${esc(a.decision)}">${esc(a.decision)}</span></td>
            <td>${esc(a.approver_name)}<div style="font-size:10.5px;color:var(--text-dim)">${esc(a.approver_role)}</div></td>
            <td>${esc(a.reason)}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="7" style="color:var(--text-muted);text-align:center;padding:16px">No approvals or rejections recorded yet. Run a recovery simulation or reject an unsafe action from Recovery & Approval.</td></tr>`;
}

// Event Wiring
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".nav-item").forEach((btn) =>
    btn.addEventListener("click", () => switchTab(btn.dataset.tab))
  );

  document.getElementById("btn-refresh").addEventListener("click", async () => {
    await loadOverview();
    const active = document.querySelector(".nav-item.active").dataset.tab;
    if (active === "observability") loadObservability();
    if (active === "deepdive") loadDeepDive(STATE.selectedIncident);
    if (active === "recovery") loadRecoveryConsole();
    if (active === "audit") loadAudit();
  });

  document.getElementById("btn-reset").addEventListener("click", async () => {
    await fetchJSON("/api/reset-simulations", { method: "POST" });
    document.getElementById("simulation-result").classList.add("hidden");
    document.getElementById("idempotent-result").classList.add("hidden");
    await loadOverview();
    if (document.querySelector(".nav-item.active").dataset.tab === "recovery") loadRecoveryConsole();
  });

  document.getElementById("ai-toggle").addEventListener("change", async (e) => {
    await fetchJSON("/api/ai/toggle", {
      method: "POST",
      body: JSON.stringify({ enabled: e.target.checked }),
    });
    await loadOverview();
    if (document.querySelector(".nav-item.active").dataset.tab === "deepdive") {
      loadDeepDive(STATE.selectedIncident);
    }
  });

  document.getElementById("dag-run-select").addEventListener("change", (e) => {
    STATE.selectedDagRun = e.target.value;
    renderDag(e.target.value);
  });

  document.getElementById("log-run-filter").addEventListener("change", loadLogs);
  document.getElementById("log-sev-filter").addEventListener("change", loadLogs);
  document.getElementById("log-search").addEventListener("input", loadLogs);

  document.getElementById("recovery-incident-select").addEventListener("change", (e) => {
    renderRecoveryPlan(e.target.value);
  });

  document.getElementById("btn-idempotent-demo").addEventListener("click", async () => {
    const res = await fetchJSON("/api/idempotent-replay-demo", { method: "POST" });
    const box = document.getElementById("idempotent-result");
    box.classList.remove("hidden");
    box.innerHTML = `<strong>A1 Idempotent Batch Replay Verified:</strong><br/>
      1st run: <code>${esc(res.first_run.action)}</code> — before=${res.first_run.before_row_count}, after=${res.first_run.after_row_count}, duplicates_added=${res.first_run.duplicates_added}.<br/>
      2nd replay: <code>${esc(res.second_run.action)}</code> — before=${res.second_run.before_row_count}, after=${res.second_run.after_row_count}, duplicates_added=${res.second_run.duplicates_added}.`;
  });

  document.getElementById("approval-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const resBox = document.getElementById("simulation-result");
    const approved = document.getElementById("approval-checkbox").checked;
    try {
      const result = await fetchJSON(`/api/incidents/${STATE.recoveryIncident}/recover`, {
        method: "POST",
        body: JSON.stringify({
          approver_name: document.getElementById("approver-name").value,
          approver_role: document.getElementById("approver-role").value,
          approval_note: document.getElementById("approval-note").value,
          human_approved: approved,
        }),
      });
      resBox.classList.remove("hidden");
      resBox.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center">
          <strong>Simulation Executed: ${esc(result.incident_id)}</strong>
          <span class="badge badge-${esc(result.effectiveness_status)}">${esc(result.effectiveness_status)}</span>
        </div>
        <div style="font-size:11px;color:var(--text-muted);margin-top:3px">
          Audit #${result.audit_id} · Approved by ${esc(result.approved_by)} · Saved to <code>${esc(result.output_path)}</code>
        </div>
        <div class="ba-grid">
          <div class="ba-box"><h4>Before Recovery</h4><pre style="font-size:10.5px;color:#fca5a5">${esc(JSON.stringify(result.before_metrics, null, 2))}</pre></div>
          <div class="ba-box"><h4>After Recovery</h4><pre style="font-size:10.5px;color:#6ee7b7">${esc(JSON.stringify(result.after_metrics, null, 2))}</pre></div>
        </div>`;
      await loadOverview();
      await loadRecoveryConsole();
    } catch (err) {
      resBox.classList.remove("hidden");
      resBox.innerHTML = `<span class="badge badge-CRITICAL">BLOCKED</span> <span style="margin-left:6px;color:#fca5a5">${esc(err.message)}</span>`;
    }
  });

  document.getElementById("btn-reject-unsafe").addEventListener("click", async () => {
    const res = await fetchJSON(`/api/incidents/${STATE.recoveryIncident}/reject`, {
      method: "POST",
      body: JSON.stringify({
        action_id: `${STATE.recoveryIncident}-REJ-UNSAFE`,
        action_name: "AI-Proposed Destructive / Direct Ledger Override",
        approver_name: document.getElementById("approver-name").value || "Javeed Basha",
        approver_role: document.getElementById("approver-role").value,
        reason: "Rejected per governance policy: destructive or unverified automated mutation prohibited.",
      }),
    });
    const resBox = document.getElementById("simulation-result");
    resBox.classList.remove("hidden");
    resBox.innerHTML = `<span class="badge badge-REJECTED">REJECTED & LOGGED</span> Audit #${res.audit_id}: Unsafe proposal explicitly blocked for ${esc(res.incident_id)}.`;
  });

  loadOverview();
});
