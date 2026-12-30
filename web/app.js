(() => {
  "use strict";

  const DATA = window.DASHBOARD_DATA;
  const ROWS = DATA.rows;
  const ORDERS = DATA.orders;
  const DEFAULTS = { ...DATA.config };
  const STATUS_ORDER = ["Hot", "Warm", "Cold"];
  const STATUS_COLORS = { Hot: "#d92d20", Warm: "#f59e0b", Cold: "#2563eb" };
  const STORAGE_KEY = "insurance-lead-dashboard-config-v1";
  const FOLLOWUP_STORAGE_KEY = "insurance-lead-followups-v1";
  const FOLLOWUP_OPTIONS = [
    { value: "new", label: "Not followed up" },
    { value: "contacted", label: "Contacted" },
    { value: "followed_up", label: "Followed up" },
    { value: "not_interested", label: "Not interested" },
    { value: "closed", label: "Closed" },
  ];
  const FOLLOWUP_LABELS = Object.fromEntries(FOLLOWUP_OPTIONS.map((option) => [option.value, option.label]));
  const FOLLOWUP_RANK = { new: 0, contacted: 1, followed_up: 2, not_interested: 3, closed: 4 };
  const PRESETS = {
    conservative: { warm_min: 500000, hot_min: 1500000 },
    balanced: { warm_min: 500000, hot_min: 1000000 },
    aggressive: { warm_min: 300000, hot_min: 750000 },
  };
  const REVIEW_FLAGS = new Set([
    "missing_name",
    "invalid_phone",
    "missing_product",
    "missing_budget",
    "health_unknown",
    "outlier_budget",
  ]);

  const SAVED_CONFIG = loadSavedConfig();
  const state = {
    config: SAVED_CONFIG,
    capOutliers: SAVED_CONFIG.cap_outliers !== false,
    filters: {
      search: "",
      dateFrom: "",
      dateTo: "",
      status: "All",
      product: "All",
      coverage: "All",
      smoker: "All",
      history: "All",
      quality: "All",
      followup: "All",
    },
    sort: { key: "status", dir: "asc" },
    page: 1,
    pageSize: 25,
    filtered: [],
    charts: {},
    followups: loadLocalFollowups(),
    selectedKey: null,
    contextKey: null,
    view: "leads",
    recommendations: { generated_at: null, count: 0, items: [] },
  };
  let suppressClickUntil = 0;
  let whatsappPoll = null;

  const $ = (id) => document.getElementById(id);
  const escapeHtml = (value) =>
    String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[char]));

  const normalizeName = (value) => String(value || "").toLowerCase().replace(/[^a-z0-9 ]/g, "").trim();

  const fmtRp = (value) => {
    if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
    return "Rp " + Math.round(Number(value)).toLocaleString("id-ID");
  };
  const fmtNum = (value) => Number(value || 0).toLocaleString("id-ID");
  const fmtPct = (value) => `${Number(value || 0).toFixed(1)}%`;
  const fmtDate = (value) => value || "—";
  const safeArray = (value) => (Array.isArray(value) ? value : []);

  function loadSavedConfig() {
    const base = { ...DEFAULTS };
    try {
      const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
      if (saved && typeof saved === "object") {
        for (const key of Object.keys(base)) {
          if (saved[key] !== undefined) base[key] = saved[key];
        }
        if (saved.cap_outliers !== undefined) base.cap_outliers = saved.cap_outliers;
      }
    } catch (error) {
      console.warn("Could not load saved configuration", error);
    }
    return base;
  }

  function saveConfig() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...state.config, cap_outliers: state.capOutliers }));
    } catch (error) {
      console.warn("Could not save configuration", error);
    }
  }

  function loadLocalFollowups() {
    try {
      const saved = JSON.parse(localStorage.getItem(FOLLOWUP_STORAGE_KEY) || "{}");
      return saved && typeof saved === "object" ? saved : {};
    } catch (error) {
      return {};
    }
  }

  function saveLocalFollowups() {
    try {
      localStorage.setItem(FOLLOWUP_STORAGE_KEY, JSON.stringify(state.followups));
    } catch (error) {
      console.warn("Could not save follow-ups locally", error);
    }
  }

  function followupFor(row) {
    const entry = state.followups[row.key] || {};
    return {
      status: FOLLOWUP_LABELS[entry.status] ? entry.status : "new",
      note: typeof entry.note === "string" ? entry.note : "",
      updated_at: entry.updated_at || null,
    };
  }

  function followupLabel(status) {
    return FOLLOWUP_LABELS[status] || FOLLOWUP_LABELS.new;
  }

  function followupMetaText(followup) {
    if (!followup.updated_at) return "No follow-up activity yet.";
    const date = new Date(followup.updated_at);
    return Number.isNaN(date.getTime()) ? "Saved." : `Last updated ${date.toLocaleString("id-ID")}`;
  }

  function refreshFollowupView() {
    state.filtered = getFilteredRows();
    renderKpis(state.filtered);
    renderTable(state.filtered);
    if (state.selectedKey) refreshDrawerFollowup();
  }

  function setFollowup(key, status, note) {
    if (!key) return;
    const normalizedNote = String(note || "");
    if (status === "new" && !normalizedNote) {
      delete state.followups[key];
    } else {
      state.followups[key] = {
        status,
        note: normalizedNote,
        updated_at: new Date().toISOString(),
      };
    }
    saveLocalFollowups();
    refreshFollowupView();
    persistFollowup(key, status, normalizedNote);
  }

  async function persistFollowup(key, status, note) {
    if (location.protocol === "file:") return;
    try {
      const response = await fetch("/api/followups", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id: key, status, note }),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      if (payload && payload.followup) {
        if (status === "new" && !note) {
          delete state.followups[key];
        } else {
          state.followups[key] = { ...state.followups[key], ...payload.followup };
        }
        saveLocalFollowups();
        refreshFollowupView();
      }
    } catch (error) {
      showToast("Saved locally. Server sync failed.");
    }
  }

  async function loadFollowupsFromServer() {
    if (location.protocol === "file:") return;
    try {
      const response = await fetch("/api/followups", { cache: "no-store" });
      if (!response.ok) return;
      const server = await response.json();
      if (!server || typeof server !== "object") return;
      const merged = { ...server };
      for (const [key, value] of Object.entries(state.followups)) {
        if (!merged[key] || String(value.updated_at || "") > String(merged[key].updated_at || "")) {
          merged[key] = value;
        }
      }
      state.followups = merged;
      saveLocalFollowups();
      refreshFollowupView();
    } catch (error) {
      console.warn("Could not load server follow-ups", error);
    }
  }

  function refreshDrawerFollowup() {
    if (!state.selectedKey) return;
    const row = state.filtered.find((item) => item.key === state.selectedKey) ||
      enrich(ROWS.find((item) => item.key === state.selectedKey) || {});
    if (!row.key) return;
    const followup = followupFor(row);
    const statusEl = $("drawerFollowupStatus");
    const noteEl = $("drawerFollowupNote");
    const metaEl = $("drawerFollowupMeta");
    if (statusEl) statusEl.value = followup.status;
    if (noteEl) noteEl.value = followup.note;
    if (metaEl) metaEl.textContent = followupMetaText(followup);
  }

  function budgetFor(row, mode) {
    if (mode === "low") return row.budget_low_total ?? row.budget_total;
    if (mode === "high") return row.budget_high_total ?? row.budget_total;
    return row.budget_total;
  }

  function riskFor(row, scope) {
    if (scope === "primary") {
      return {
        known: Boolean(row.primary_health_known),
        smoker: row.primary_smoker === "smoker",
        history: row.primary_history === "has_history",
      };
    }
    return {
      known: Boolean(row.health_known),
      smoker: Boolean(row.smoker_any),
      history: Boolean(row.history_any),
    };
  }

  function scoreRow(row) {
    const config = state.config;
    const budget = budgetFor(row, config.budget_mode);
    const missing = [];
    if (!row.name) missing.push("name");
    if (!row.phone_valid) missing.push("valid phone");
    if (!row.product_raw) missing.push("insurance type");
    if (budget === null || budget === undefined) missing.push("budget");
    if (missing.length) {
      return { status: "Cold", reason: "Incomplete: missing " + missing.join(", ") };
    }

    const risk = riskFor(row, config.risk_scope);
    const healthy = risk.known && !risk.smoker && !risk.history;
    const hotMin = Number(config.hot_min);
    const warmMin = Number(config.warm_min);
    const requiresHealthy = Boolean(config.hot_requires_healthy);

    if (budget >= hotMin && (healthy || !requiresHealthy)) {
      return {
        status: "Hot",
        reason: requiresHealthy ? "High budget; healthy; non-smoker; valid phone" : "High budget; valid phone",
      };
    }
    if (budget >= warmMin) {
      if (budget >= hotMin && (risk.smoker || risk.history)) {
        return { status: "Warm", reason: "High budget but smoker/medical history" };
      }
      if (!risk.known) {
        return { status: "Warm", reason: "Budget qualifies; health data needs verification" };
      }
      return { status: "Warm", reason: "Medium budget" };
    }
    return { status: "Cold", reason: risk.known ? "Low budget" : "Low budget; health data unknown" };
  }

  function enrich(row) {
    const scored = scoreRow(row);
    const budget = budgetFor(row, state.config.budget_mode);
    const cap = Number(state.config.outlier_cap) || 20000000;
    const followup = followupFor(row);
    return {
      ...row,
      _status: scored.status,
      _reason: scored.reason,
      _budget: budget,
      _potential: budget === null || budget === undefined ? 0 : budget,
      _potentialCapped: budget === null || budget === undefined ? 0 : Math.min(budget, cap),
      _risk: riskFor(row, state.config.risk_scope),
      _followup: followup.status,
      _followedUp: followup.status !== "new",
      _followupNote: followup.note,
    };
  }

  function dedupeRows(rows) {
    if (!state.config.dedupe_phone) return rows;
    const best = new Map();
    const withoutPhone = [];
    for (const row of rows) {
      if (!row.phone) {
        withoutPhone.push(row);
        continue;
      }
      const key = `${row.phone}|${normalizeName(row.name)}`;
      const current = best.get(key);
      if (!current || String(row.timestamp) > String(current.timestamp)) {
        best.set(key, row);
      }
    }
    return [...best.values(), ...withoutPhone];
  }

  function needsReview(row) {
    return safeArray(row.flags).some((flag) => REVIEW_FLAGS.has(flag));
  }

  function getScoredRows() {
    return dedupeRows(ROWS).map(enrich);
  }

  function getFilteredRows() {
    const filters = state.filters;
    const search = filters.search.trim().toLowerCase();
    const rows = getScoredRows().filter((row) => {
      if (search) {
        const haystack = `${row.name || ""} ${row.phone || ""} ${row.phone_raw || ""}`.toLowerCase();
        if (!haystack.includes(search)) return false;
      }
      if (filters.dateFrom && row.response_date && row.response_date < filters.dateFrom) return false;
      if (filters.dateTo && row.response_date && row.response_date > filters.dateTo) return false;
      if (filters.status !== "All" && row._status !== filters.status) return false;
      if (filters.product !== "All" && row.product !== filters.product) return false;
      if (filters.coverage !== "All" && row.coverage !== filters.coverage) return false;
      if (filters.smoker !== "All") {
        if (filters.smoker === "Smoker" && !row._risk.smoker) return false;
        if (filters.smoker === "Non-smoker" && (!row._risk.known || row._risk.smoker)) return false;
        if (filters.smoker === "Unknown" && row._risk.known) return false;
      }
      if (filters.history !== "All") {
        if (filters.history === "Has history" && !row._risk.history) return false;
        if (filters.history === "Healthy" && (!row._risk.known || row._risk.history)) return false;
        if (filters.history === "Unknown" && row._risk.known) return false;
      }
      if (filters.quality === "Needs review" && !needsReview(row)) return false;
      if (filters.quality === "Clean" && needsReview(row)) return false;
      if (filters.followup !== "All" && row._followup !== filters.followup) return false;
      return true;
    });

    return rows.sort((a, b) => compareRows(a, b));
  }

  function compareRows(a, b) {
    const { key, dir } = state.sort;
    const direction = dir === "asc" ? 1 : -1;
    if (key === "status") {
      const rank = { Hot: 0, Warm: 1, Cold: 2 };
      const statusDiff = (rank[a._status] ?? 9) - (rank[b._status] ?? 9);
      if (statusDiff !== 0) return statusDiff * direction;
      return (b._budget ?? -1) - (a._budget ?? -1);
    }
    if (key === "followup") {
      const followupDiff = (FOLLOWUP_RANK[a._followup] ?? 9) - (FOLLOWUP_RANK[b._followup] ?? 9);
      if (followupDiff !== 0) return followupDiff * direction;
      return (b._budget ?? -1) - (a._budget ?? -1);
    }
    if (key === "budget") {
      const av = a._budget;
      const bv = b._budget;
      const aMissing = av === null || av === undefined;
      const bMissing = bv === null || bv === undefined;
      if (aMissing && bMissing) return 0;
      if (aMissing) return 1;
      if (bMissing) return -1;
      return (av - bv) * direction;
    }
    if (key === "age") {
      const av = a.age;
      const bv = b.age;
      const aMissing = av === null || av === undefined;
      const bMissing = bv === null || bv === undefined;
      if (aMissing && bMissing) return 0;
      if (aMissing) return 1;
      if (bMissing) return -1;
      return (av - bv) * direction;
    }
    if (key === "response_date") {
      const av = String(a.response_date || "");
      const bv = String(b.response_date || "");
      if (!av && !bv) return 0;
      if (!av) return 1;
      if (!bv) return -1;
      return av.localeCompare(bv) * direction;
    }
    const av = String(a[key] ?? "").trim().toLowerCase();
    const bv = String(b[key] ?? "").trim().toLowerCase();
    if (!av && !bv) return 0;
    if (!av) return 1;
    if (!bv) return -1;
    return av.localeCompare(bv) * direction;
  }

  function median(values) {
    const list = values.filter((value) => value !== null && value !== undefined).sort((a, b) => a - b);
    if (!list.length) return 0;
    const middle = Math.floor(list.length / 2);
    return list.length % 2 ? list[middle] : (list[middle - 1] + list[middle]) / 2;
  }

  function computeKpis(rows) {
    const total = rows.length;
    const counts = { Hot: 0, Warm: 0, Cold: 0 };
    for (const row of rows) counts[row._status] = (counts[row._status] || 0) + 1;
    const potentialRaw = rows.reduce((sum, row) => sum + row._potential, 0);
    const potentialCapped = rows.reduce((sum, row) => sum + row._potentialCapped, 0);
    const hotRows = rows.filter((row) => row._status === "Hot");
    const hotPotentialRaw = hotRows.reduce((sum, row) => sum + row._potential, 0);
    const hotPotentialCapped = hotRows.reduce((sum, row) => sum + row._potentialCapped, 0);
    const uniquePhones = new Set(rows.map((row) => row.phone).filter(Boolean)).size;
    const review = rows.filter(needsReview).length;
    const followedUp = rows.filter((row) => row._followedUp).length;
    const remaining = total - followedUp;
    return {
      total,
      counts,
      followedUp,
      remaining,
      followupPct: total ? (followedUp / total) * 100 : 0,
      pct: Object.fromEntries(STATUS_ORDER.map((status) => [status, total ? (counts[status] / total) * 100 : 0])),
      potentialRaw,
      potentialCapped,
      hotPotentialRaw,
      hotPotentialCapped,
      hotAverage: hotRows.length ? hotPotentialRaw / hotRows.length : 0,
      hotMedian: median(hotRows.map((row) => row._budget)),
      uniquePhones,
      review,
    };
  }

  function kpiCard(className, label, value, sub) {
    return `
      <article class="kpi ${className}">
        <div class="kpi-label">${escapeHtml(label)}</div>
        <div class="kpi-value">${escapeHtml(value)}</div>
        <div class="kpi-sub">${sub}</div>
      </article>`;
  }

  function renderKpis(rows) {
    const kpis = computeKpis(rows);
    const potentialValue = state.capOutliers ? kpis.potentialCapped : kpis.potentialRaw;
    const potentialSub = state.capOutliers
      ? `Capped at ${fmtRp(state.config.outlier_cap)} · Raw ${fmtRp(kpis.potentialRaw)}`
      : `Raw total · Capped view ${fmtRp(kpis.potentialCapped)}`;
    const hotPipeline = state.capOutliers ? kpis.hotPotentialCapped : kpis.hotPotentialRaw;
    const dedupeNote = state.config.dedupe_phone ? "unique prospects" : "all responses";
    $("kpiGrid").innerHTML = [
      kpiCard(
        "accent",
        "Total responses",
        fmtNum(kpis.total),
        `${fmtNum(kpis.uniquePhones)} unique phone numbers · ${dedupeNote} · ${fmtNum(kpis.review)} need review`
      ),
      kpiCard(
        "hot",
        "Hot leads",
        fmtNum(kpis.counts.Hot),
        `${fmtPct(kpis.pct.Hot)} of total<br>Median ${fmtRp(kpis.hotMedian)} · Avg ${fmtRp(kpis.hotAverage)}`
      ),
      kpiCard(
        "warm",
        "Warm leads",
        fmtNum(kpis.counts.Warm),
        `${fmtPct(kpis.pct.Warm)} of total · median ${fmtRp(median(rows.filter((row) => row._status === "Warm").map((row) => row._budget)))}`
      ),
      kpiCard(
        "cold",
        "Cold leads",
        fmtNum(kpis.counts.Cold),
        `${fmtPct(kpis.pct.Cold)} of total · median ${fmtRp(median(rows.filter((row) => row._status === "Cold").map((row) => row._budget)))}`
      ),
      kpiCard(
        "followup",
        "Followed up",
        fmtNum(kpis.followedUp),
        `${fmtPct(kpis.followupPct)} of filtered · ${fmtNum(kpis.remaining)} remaining`
      ),
      kpiCard(
        "accent",
        "Monthly premium potential",
        fmtRp(potentialValue),
        `${potentialSub}<br>Hot pipeline ${fmtRp(hotPipeline)}`
      ),
    ].join("");
    $("statusNote").textContent = `Hot ≥ ${fmtRp(state.config.hot_min)} · Warm ≥ ${fmtRp(state.config.warm_min)}`;
    $("thresholdHint").textContent = `Cold below ${fmtRp(state.config.warm_min)} · Warm ${fmtRp(state.config.warm_min)}–${fmtRp(Number(state.config.hot_min) - 1)} · Hot from ${fmtRp(state.config.hot_min)}`;
  }

  function buildStacked(labels, counts) {
    return {
      labels,
      datasets: STATUS_ORDER.map((status) => ({
        label: status,
        data: labels.map((label) => counts[status][label] || 0),
        backgroundColor: STATUS_COLORS[status],
        borderRadius: 3,
        borderSkipped: false,
      })),
    };
  }

  function countBy(rows, key, labels) {
    const counts = Object.fromEntries(STATUS_ORDER.map((status) => [status, Object.fromEntries(labels.map((label) => [label, 0]))]));
    for (const row of rows) {
      const label = row[key];
      if (!(label in counts[row._status])) continue;
      counts[row._status][label] += 1;
    }
    return counts;
  }

  function sortedCategories(rows, key, preferredOrder) {
    const totals = new Map();
    for (const row of rows) totals.set(row[key], (totals.get(row[key]) || 0) + 1);
    return [...preferredOrder]
      .filter((label) => totals.get(label))
      .sort((a, b) => {
        if (a === "Unknown" && b !== "Unknown") return 1;
        if (b === "Unknown" && a !== "Unknown") return -1;
        return (totals.get(b) || 0) - (totals.get(a) || 0);
      });
  }

  function destroyCharts() {
    for (const chart of Object.values(state.charts)) {
      if (chart) chart.destroy();
    }
    state.charts = {};
  }

  function chartBaseOptions() {
    return {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: {
          position: "bottom",
          labels: { boxWidth: 9, boxHeight: 9, usePointStyle: true, pointStyle: "circle", font: { size: 11 } },
        },
        tooltip: {
          backgroundColor: "#172033",
          padding: 10,
          cornerRadius: 8,
          titleFont: { size: 12 },
          bodyFont: { size: 11 },
        },
      },
    };
  }

  function renderCharts(rows) {
    if (typeof Chart === "undefined") {
      console.warn("Chart.js is not available");
      return;
    }
    destroyCharts();
    Chart.defaults.font.family = '"Segoe UI", Inter, -apple-system, Arial, sans-serif';
    Chart.defaults.color = "#667085";

    const counts = { Hot: 0, Warm: 0, Cold: 0 };
    for (const row of rows) counts[row._status] += 1;
    state.charts.status = new Chart($("statusChart"), {
      type: "doughnut",
      data: {
        labels: STATUS_ORDER,
        datasets: [{
          data: STATUS_ORDER.map((status) => counts[status]),
          backgroundColor: STATUS_ORDER.map((status) => STATUS_COLORS[status]),
          borderWidth: 0,
          hoverOffset: 6,
        }],
      },
      options: {
        ...chartBaseOptions(),
        cutout: "64%",
        plugins: {
          ...chartBaseOptions().plugins,
          tooltip: {
            ...chartBaseOptions().plugins.tooltip,
            callbacks: {
              label: (context) => {
                const total = context.dataset.data.reduce((sum, value) => sum + value, 0);
                const pct = total ? ((context.raw / total) * 100).toFixed(1) : "0.0";
                return `${context.label}: ${fmtNum(context.raw)} (${pct}%)`;
              },
            },
          },
        },
      },
    });

    const months = [...new Set(rows.map((row) => row.response_date?.slice(0, 7)).filter(Boolean))].sort();
    const monthCounts = Object.fromEntries(STATUS_ORDER.map((status) => [status, Object.fromEntries(months.map((month) => [month, 0]))]));
    for (const row of rows) {
      const month = row.response_date?.slice(0, 7);
      if (month && monthCounts[row._status][month] !== undefined) monthCounts[row._status][month] += 1;
    }
    state.charts.trend = new Chart($("trendChart"), {
      type: "line",
      data: {
        labels: months,
        datasets: STATUS_ORDER.map((status) => ({
          label: status,
          data: months.map((month) => monthCounts[status][month]),
          borderColor: STATUS_COLORS[status],
          backgroundColor: STATUS_COLORS[status],
          tension: 0.3,
          borderWidth: 2,
          pointRadius: 2,
          pointHoverRadius: 4,
          fill: false,
        })),
      },
      options: {
        ...chartBaseOptions(),
        scales: {
          x: { grid: { display: false }, ticks: { maxRotation: 0, autoSkip: true, maxTicksLimit: 12, font: { size: 10 } } },
          y: { beginAtZero: true, grid: { color: "#eef0f3" }, ticks: { precision: 0, font: { size: 10 } } },
        },
      },
    });

    const occupationLabels = sortedCategories(rows, "occupation", ORDERS.occupation);
    state.charts.occupation = new Chart($("occupationChart"), {
      type: "bar",
      data: buildStacked(occupationLabels, countBy(rows, "occupation", occupationLabels)),
      options: {
        ...chartBaseOptions(),
        indexAxis: "y",
        scales: {
          x: { stacked: true, beginAtZero: true, grid: { color: "#eef0f3" }, ticks: { precision: 0, font: { size: 10 } } },
          y: { stacked: true, grid: { display: false }, ticks: { font: { size: 10 } } },
        },
      },
    });

    const ageLabels = ORDERS.age.filter((label) => rows.some((row) => row.age_bucket === label));
    state.charts.age = new Chart($("ageChart"), {
      type: "bar",
      data: buildStacked(ageLabels, countBy(rows, "age_bucket", ageLabels)),
      options: {
        ...chartBaseOptions(),
        scales: {
          x: { stacked: true, grid: { display: false }, ticks: { font: { size: 10 } } },
          y: { stacked: true, beginAtZero: true, grid: { color: "#eef0f3" }, ticks: { precision: 0, font: { size: 10 } } },
        },
      },
    });

    const productLabels = sortedCategories(rows, "product", ORDERS.product);
    state.charts.product = new Chart($("productChart"), {
      type: "bar",
      data: buildStacked(productLabels, countBy(rows, "product", productLabels)),
      options: {
        ...chartBaseOptions(),
        indexAxis: "y",
        scales: {
          x: { stacked: true, beginAtZero: true, grid: { color: "#eef0f3" }, ticks: { precision: 0, font: { size: 10 } } },
          y: { stacked: true, grid: { display: false }, ticks: { font: { size: 10 } } },
        },
      },
    });

    const coverageLabels = sortedCategories(rows, "coverage", ORDERS.coverage);
    state.charts.coverage = new Chart($("coverageChart"), {
      type: "bar",
      data: buildStacked(coverageLabels, countBy(rows, "coverage", coverageLabels)),
      options: {
        ...chartBaseOptions(),
        indexAxis: "y",
        scales: {
          x: { stacked: true, beginAtZero: true, grid: { color: "#eef0f3" }, ticks: { precision: 0, font: { size: 10 } } },
          y: { stacked: true, grid: { display: false }, ticks: { font: { size: 10 } } },
        },
      },
    });
  }

  function flagLabel(flag) {
    const labels = {
      missing_name: "No name",
      invalid_phone: "Invalid phone",
      missing_product: "No product",
      missing_budget: "No budget",
      outlier_budget: "Outlier",
      health_unknown: "Health ?",
      multi_person: "Family",
      member_only_applicant: "Member only",
      duplicate_phone: "Shared phone",
      range_budget: "Range",
    };
    return labels[flag] || flag;
  }

  function flagClass(flag) {
    if (["missing_name", "invalid_phone", "missing_product", "missing_budget"].includes(flag)) return "bad";
    if (["outlier_budget", "health_unknown", "duplicate_phone"].includes(flag)) return "warn";
    return "";
  }

  function flagsHtml(row, limit = 3) {
    const flags = safeArray(row.flags);
    if (!flags.length) return '<span class="cell-muted">—</span>';
    const visible = flags.slice(0, limit);
    const extra = flags.length > limit ? `<span class="flag">+${flags.length - limit}</span>` : "";
    return `<div class="flag-list">${visible.map((flag) => `<span class="flag ${flagClass(flag)}">${escapeHtml(flagLabel(flag))}</span>`).join("")}${extra}</div>`;
  }

  function riskSummary(row) {
    const risk = row._risk;
    const smoker = risk.smoker ? "Yes" : risk.known ? "No" : "?";
    const history = risk.history ? "Yes" : risk.known ? "No" : "?";
    return `S: ${smoker} · H: ${history}`;
  }

  function phoneHref(row) {
    if (!row.phone_valid || !row.phone) return "";
    if (row.phone_type === "landline") return `tel:${row.phone}`;
    if (row.phone_type === "international") return `https://wa.me/${row.phone}`;
    return `https://wa.me/62${row.phone.replace(/^0/, "")}`;
  }

  function renderTable(rows) {
    const sortedRows = [...rows].sort(compareRows);
    state.filtered = sortedRows;
    const pageCount = Math.max(1, Math.ceil(sortedRows.length / state.pageSize));
    state.page = Math.min(Math.max(1, state.page), pageCount);
    const start = (state.page - 1) * state.pageSize;
    const pageRows = sortedRows.slice(start, start + state.pageSize);
    const tbody = $("prospectTable").querySelector("tbody");

    if (!pageRows.length) {
      tbody.innerHTML = `<tr><td colspan="12"><div class="empty">No records match the current filters.</div></td></tr>`;
    } else {
      tbody.innerHTML = pageRows.map((row) => {
        const link = phoneHref(row);
        const phoneCell = link
          ? `<a href="${escapeHtml(link)}" target="_blank" rel="noopener">${escapeHtml(row.phone)}</a>`
          : `<span class="cell-muted">${escapeHtml(row.phone_raw || "—")}</span>`;
        return `
          <tr data-id="${escapeHtml(row.id)}" data-key="${escapeHtml(row.key)}" class="${row._followedUp ? "followed-up" : ""}">
            <td>${escapeHtml(fmtDate(row.response_date))}</td>
            <td><span class="cell-name" title="${escapeHtml(row.name)}">${escapeHtml(row.name || "—")}</span></td>
            <td class="cell-phone">${phoneCell}</td>
            <td>${escapeHtml(row.product)}</td>
            <td>${escapeHtml(row.coverage)}</td>
            <td class="align-right">${escapeHtml(fmtRp(row._budget))}</td>
            <td><span class="status-pill status-${escapeHtml(row._status)}">${escapeHtml(row._status)}</span></td>
            <td class="align-right">${row.age === null || row.age === undefined ? "—" : Math.round(row.age)}</td>
            <td>${escapeHtml(row.occupation)}</td>
            <td>
              <select class="followup-select status-${escapeHtml(row._followup)}" data-followup-key="${escapeHtml(row.key)}">
                ${FOLLOWUP_OPTIONS.map((option) => `<option value="${option.value}"${option.value === row._followup ? " selected" : ""}>${escapeHtml(option.label)}</option>`).join("")}
              </select>
            </td>
            <td><div class="cell-muted">${escapeHtml(riskSummary(row))}</div>${flagsHtml(row, 2)}</td>
            <td>
              <div class="row-actions">
                <button class="row-action" type="button" data-detail="${escapeHtml(row.id)}">Detail</button>
                <button class="row-action menu-action" type="button" data-row-menu="${escapeHtml(row.key)}" title="Follow-up actions" aria-label="Follow-up actions">Actions</button>
              </div>
            </td>
          </tr>`;
      }).join("");
    }

    $("tableCount").textContent = fmtNum(sortedRows.length);
    const filterText = activeFilterText();
    $("tableSub").textContent = `Click a column header to sort · Right-click or tap Actions for follow-up · ${sortedRows.length ? `${fmtNum(start + 1)}–${fmtNum(Math.min(start + state.pageSize, sortedRows.length))}` : "0"} of ${fmtNum(sortedRows.length)} matching records · ${state.config.dedupe_phone ? "unique prospects" : "all responses"}${filterText ? ` · ${filterText}` : ""}`;
    $("pageInfo").textContent = `Page ${state.page} of ${pageCount}`;
    $("prevPage").disabled = state.page <= 1;
    $("nextPage").disabled = state.page >= pageCount;

    document.querySelectorAll("th[data-sort]").forEach((th) => {
      const existing = th.querySelector(".sort-ind");
      if (existing) existing.remove();
      if (th.dataset.sort === state.sort.key) {
        const span = document.createElement("span");
        span.className = "sort-ind";
        span.textContent = state.sort.dir === "asc" ? "▲" : "▼";
        th.appendChild(span);
        th.setAttribute("aria-sort", state.sort.dir === "asc" ? "ascending" : "descending");
      } else {
        th.removeAttribute("aria-sort");
      }
    });
  }

  function activeFilterText() {
    const parts = [];
    if (state.filters.search) parts.push(`search "${state.filters.search}"`);
    if (state.filters.status !== "All") parts.push(state.filters.status);
    if (state.filters.product !== "All") parts.push(state.filters.product);
    if (state.filters.coverage !== "All") parts.push(state.filters.coverage);
    if (state.filters.smoker !== "All") parts.push(state.filters.smoker);
    if (state.filters.history !== "All") parts.push(state.filters.history);
    if (state.filters.quality !== "All") parts.push(state.filters.quality);
    if (state.filters.followup !== "All") parts.push(`follow-up: ${followupLabel(state.filters.followup)}`);
    if (state.filters.dateFrom) parts.push(`from ${state.filters.dateFrom}`);
    if (state.filters.dateTo) parts.push(`to ${state.filters.dateTo}`);
    return parts.join(" · ");
  }

  function render() {
    state.filtered = getFilteredRows();
    renderKpis(state.filtered);
    renderCharts(state.filtered);
    renderTable(state.filtered);
  }

  function openDrawer(id) {
    const row = state.filtered.find((item) => item.id === id) || enrich(ROWS.find((item) => item.id === id) || {});
    if (!row.id) return;
    closeConversation();
    state.selectedKey = row.key;
    const risk = row._risk;
    const link = phoneHref(row);
    const flags = safeArray(row.flags);
    const persons = safeArray(row.persons);
    const followup = followupFor(row);
    $("drawerName").textContent = row.name || "Unnamed prospect";
    $("drawerBody").innerHTML = `
      <div class="detail-grid">
        <div class="detail-box"><div class="k">Lead status</div><div class="v"><span class="status-pill status-${escapeHtml(row._status)}">${escapeHtml(row._status)}</span></div></div>
        <div class="detail-box"><div class="k">Premium budget</div><div class="v">${escapeHtml(fmtRp(row._budget))}</div></div>
        <div class="detail-box"><div class="k">Response date</div><div class="v">${escapeHtml(fmtDate(row.response_date))}</div></div>
        <div class="detail-box"><div class="k">Phone / WA</div><div class="v">${escapeHtml(row.phone || row.phone_raw || "—")}</div></div>
        <div class="detail-box"><div class="k">Insurance type</div><div class="v">${escapeHtml(row.product)}</div></div>
        <div class="detail-box"><div class="k">Coverage</div><div class="v">${escapeHtml(row.coverage)}</div></div>
        <div class="detail-box"><div class="k">Age</div><div class="v">${row.age === null || row.age === undefined ? "—" : `${Math.round(row.age)} (${escapeHtml(row.age_bucket)})`}</div></div>
        <div class="detail-box"><div class="k">Occupation</div><div class="v">${escapeHtml(row.occupation)}</div></div>
      </div>

      <div class="detail-section">
        <h4>Follow-up</h4>
        <div class="followup-form">
          <select id="drawerFollowupStatus" class="input select">
            ${FOLLOWUP_OPTIONS.map((option) => `<option value="${option.value}"${option.value === followup.status ? " selected" : ""}>${escapeHtml(option.label)}</option>`).join("")}
          </select>
          <textarea id="drawerFollowupNote" class="input" placeholder="Follow-up notes, next action, or outcome...">${escapeHtml(followup.note)}</textarea>
          <button id="drawerFollowupSave" class="primary-btn" type="button">Save follow-up</button>
          <p class="followup-meta" id="drawerFollowupMeta">${escapeHtml(followupMetaText(followup))}</p>
        </div>
      </div>

      <div class="detail-section">
        <h4>Why this score</h4>
        <p>${escapeHtml(row._reason)}</p>
        <p class="hint">Risk scope: ${escapeHtml(state.config.risk_scope)} · Smoker: ${risk.smoker ? "Yes" : risk.known ? "No" : "Unknown"} · Medical history: ${risk.history ? "Yes" : risk.known ? "No" : "Unknown"}</p>
      </div>

      <div class="detail-section">
        <h4>Data quality flags</h4>
        ${flags.length ? `<div class="flag-list">${flags.map((flag) => `<span class="flag ${flagClass(flag)}">${escapeHtml(flagLabel(flag))}</span>`).join("")}</div>` : '<p class="cell-muted">No flags.</p>'}
      </div>

      <div class="detail-section">
        <h4>Raw budget values</h4>
        <div class="raw-budget">${safeArray(row.budget_raw).length ? safeArray(row.budget_raw).map((value) => `<code>${escapeHtml(value)}</code>`).join("") : '<span class="cell-muted">No budget text recorded.</span>'}</div>
      </div>

      <div class="detail-section">
        <h4>Insured persons (${persons.length})</h4>
        <table class="person-table">
          <thead><tr><th>Name</th><th>Age</th><th>Smoker</th><th>History</th><th>Budget</th><th>Job</th></tr></thead>
          <tbody>
            ${persons.length ? persons.map((person) => `
              <tr>
                <td>${escapeHtml(person.name || "—")}</td>
                <td>${person.age === null || person.age === undefined ? "—" : Math.round(person.age)}</td>
                <td>${person.smoking === "smoker" ? "Yes" : person.smoking === "non_smoker" ? "No" : "Unknown"}</td>
                <td>${person.history === "has_history" ? "Yes" : person.history === "healthy" ? "No" : "Unknown"}</td>
                <td>${escapeHtml(fmtRp(person.budget))}</td>
                <td>${escapeHtml(person.job || "—")}</td>
              </tr>`).join("") : '<tr><td colspan="6" class="cell-muted">No person rows recorded.</td></tr>'}
          </tbody>
        </table>
      </div>

      <div class="detail-section">
        <h4>Source</h4>
        <p class="cell-muted">${escapeHtml(row.source_sheet)} · row ${escapeHtml(row.source_row)} · timestamp ${escapeHtml(row.timestamp)}</p>
        ${link ? `<a class="wa-btn" href="${escapeHtml(link)}" target="_blank" rel="noopener">${row.phone_type === "landline" ? "Call number" : "Open WhatsApp"}</a>` : ""}
      </div>`;

    $("drawerFollowupSave").addEventListener("click", () => {
      const status = $("drawerFollowupStatus").value;
      const note = $("drawerFollowupNote").value;
      setFollowup(row.key, status, note);
      showToast("Follow-up saved");
    });

    $("detailDrawer").classList.add("open");
    $("detailDrawer").setAttribute("aria-hidden", "false");
    $("drawerBackdrop").classList.add("open");
  }

  function closeDrawer() {
    state.selectedKey = null;
    $("detailDrawer").classList.remove("open");
    $("detailDrawer").setAttribute("aria-hidden", "true");
    $("drawerBackdrop").classList.remove("open");
  }

  function showView(view) {
    state.view = view;
    document.querySelectorAll(".view-tab").forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.view === view);
    });
    $("leadsView").classList.toggle("hidden", view !== "leads");
    $("followupView").classList.toggle("hidden", view !== "followup");
    if (view === "followup") {
      loadRecommendations();
    } else {
      requestAnimationFrame(() => {
        Object.values(state.charts).forEach((chart) => chart && chart.resize());
      });
    }
  }

  function recKpi(label, value) {
    return `<article class="rec-kpi"><div class="rec-kpi-label">${escapeHtml(label)}</div><div class="rec-kpi-value">${escapeHtml(String(value))}</div></article>`;
  }

  async function loadRecommendations() {
    if (location.protocol === "file:") {
      state.recommendations = { generated_at: null, count: 0, items: [] };
      renderRecommendations("Open the dashboard through the server to load recommendations.");
      return;
    }
    try {
      const response = await fetch("/api/recommendations", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      state.recommendations = await response.json();
      renderRecommendations();
    } catch (error) {
      state.recommendations = { generated_at: null, count: 0, items: [] };
      renderRecommendations("Could not load recommendations.");
    }
  }

  function recommendationCard(item) {
    const key = escapeHtml(item.prospect_key || "");
    const status = escapeHtml(item.status || "Cold");
    const priority = Number(item.priority || 0);
    const waiting = item.days_waiting === null || item.days_waiting === undefined ? "—" : `${item.days_waiting} hari`;
    const last = item.last_message ? escapeHtml(String(item.last_message).slice(0, 160)) : "Belum ada pesan tersimpan.";
    return `
      <article class="rec-card" data-rec-item="${key}">
        <div class="rec-card-head">
          <div>
            <div class="rec-name">${escapeHtml(item.name || "Unnamed prospect")}</div>
            <div class="rec-meta">
              <span class="status-pill status-${status}">${status}</span>
              · ${escapeHtml(item.phone || "")} · ${escapeHtml(item.product || "Other")}
              · menunggu ${escapeHtml(waiting)}
            </div>
          </div>
          <div class="rec-priority" title="Priority">${priority}</div>
        </div>
        <div class="rec-reason">${escapeHtml(item.reason || "")}</div>
        <div class="rec-last">Pesan terakhir: ${last}</div>
        <textarea class="input rec-message" data-rec-message="${key}" rows="3">${escapeHtml(item.message || "")}</textarea>
        <div class="rec-card-actions">
          <button class="row-action" type="button" data-rec-action="copy" data-rec-key="${key}">Copy message</button>
          <button class="row-action" type="button" data-rec-action="messages" data-rec-key="${key}">Messages</button>
          <button class="row-action" type="button" data-rec-action="followup" data-rec-key="${key}">Mark followed up</button>
        </div>
      </article>`;
  }

  function renderRecommendations(note) {
    const items = Array.isArray(state.recommendations.items) ? state.recommendations.items : [];
    const generated = state.recommendations.generated_at
      ? new Date(state.recommendations.generated_at).toLocaleString("id-ID")
      : null;
    $("recMeta").textContent = note || (generated ? `Generated ${generated} · ${items.length} recommendations` : "Belum ada rekomendasi.");
    const awaiting = items.filter((item) => item.awaiting_reply).length;
    const hot = items.filter((item) => item.status === "Hot").length;
    const average = items.length
      ? Math.round(items.reduce((sum, item) => sum + Number(item.priority || 0), 0) / items.length)
      : 0;
    $("recKpiGrid").innerHTML = [
      recKpi("Recommendations", items.length),
      recKpi("Awaiting reply", awaiting),
      recKpi("Hot leads", hot),
      recKpi("Avg priority", average),
    ].join("");
    $("recCopyAllBtn").disabled = !items.length;
    $("recList").innerHTML = items.length
      ? items.map(recommendationCard).join("")
      : `<div class="card"><div class="empty">Belum ada rekomendasi. Jalankan <code>python generate_recommendations.py</code> atau tunggu daily timer.</div></div>`;
  }

  function findRecommendation(key) {
    return (state.recommendations.items || []).find((item) => item.prospect_key === key);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      showToast("Copied");
      return true;
    } catch (error) {
      const area = document.createElement("textarea");
      area.value = text;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand("copy");
      area.remove();
      showToast(ok ? "Copied" : "Copy failed");
      return ok;
    }
  }

  function markRecommendationFollowed(item) {
    if (!item || !item.prospect_key) return;
    setFollowup(item.prospect_key, "followed_up", "Marked from recommendation");
    state.recommendations.items = (state.recommendations.items || []).filter(
      (candidate) => candidate.prospect_key !== item.prospect_key
    );
    state.recommendations.count = state.recommendations.items.length;
    renderRecommendations();
    showToast("Marked as followed up");
  }

  async function openConversation(phone, name) {
    closeDrawer();
    $("conversationName").textContent = name || phone || "Conversation";
    $("conversationBody").innerHTML = `<div class="chat-empty">Memuat percakapan...</div>`;
    $("conversationDrawer").classList.add("open");
    $("conversationDrawer").setAttribute("aria-hidden", "false");
    $("drawerBackdrop").classList.add("open");
    if (location.protocol === "file:" || !phone) {
      $("conversationBody").innerHTML = `<div class="chat-empty">Percakapan hanya tersedia melalui server.</div>`;
      return;
    }
    try {
      const response = await fetch(`/api/conversations/${encodeURIComponent(phone)}?limit=200`, { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const payload = await response.json();
      const messages = Array.isArray(payload.messages) ? payload.messages : [];
      $("conversationBody").innerHTML = messages.length
        ? `<div class="chat-list">${messages.map((message) => `
            <div class="chat-row ${message.direction === "outbound" ? "outbound" : "inbound"}">
              <div>
                <div class="chat-bubble">${escapeHtml(message.body || "[media]")}</div>
                <div class="chat-time">${escapeHtml(message.created_at ? new Date(message.created_at).toLocaleString("id-ID") : "")}</div>
              </div>
            </div>`).join("")}</div>`
        : `<div class="chat-empty">Belum ada pesan tersimpan untuk nomor ini.</div>`;
    } catch (error) {
      $("conversationBody").innerHTML = `<div class="chat-empty">Gagal memuat percakapan.</div>`;
    }
  }

  function closeConversation() {
    $("conversationDrawer").classList.remove("open");
    $("conversationDrawer").setAttribute("aria-hidden", "true");
    $("drawerBackdrop").classList.remove("open");
  }

  function googleEmailHtml(email) {
    if (!email) return "";
    return `<div class="google-email"><code>${escapeHtml(email)}</code><button class="row-action" type="button" data-google-copy="${escapeHtml(email)}">Copy</button></div>`;
  }

  function renderGoogleStatus(status) {
    const parts = [];
    if (status.configured) {
      parts.push(`Connected to <strong>${escapeHtml(status.sheet_id || "")}</strong> · worksheet <strong>${escapeHtml(status.worksheet || "")}</strong>`);
    } else {
      parts.push("Not connected yet.");
    }
    parts.push(status.credentials_present ? "Server service-account key found." : "Server service-account key is missing. Contact the administrator.");
    if (status.service_account_email) {
      parts.push(`Share the Google Sheet as Viewer with:<br>${googleEmailHtml(status.service_account_email)}`);
    }
    if (status.last_build) {
      const generated = status.last_build.generated_at ? new Date(status.last_build.generated_at).toLocaleString("id-ID") : "unknown";
      parts.push(`Last build: ${escapeHtml(generated)} · ${escapeHtml(String(status.last_build.total_responses ?? "—"))} responses`);
    }
    $("googleStatus").innerHTML = parts.join("<br><br>");
    if (status.configured && !$("googleSheetUrl").value) {
      $("googleSheetUrl").value = `https://docs.google.com/spreadsheets/d/${status.sheet_id}/edit`;
    }
  }

  async function loadGoogleStatus() {
    if (location.protocol === "file:") {
      $("googleStatus").textContent = "Open the dashboard through the server to connect Google Sheets.";
      return;
    }
    try {
      const response = await fetch("/api/google/status", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      renderGoogleStatus(await response.json());
    } catch (error) {
      $("googleStatus").textContent = "Could not load Google connection status.";
    }
  }

  function stopWhatsAppPolling() {
    if (whatsappPoll) {
      clearInterval(whatsappPoll);
      whatsappPoll = null;
    }
  }

  function startWhatsAppPolling() {
    if (whatsappPoll) return;
    whatsappPoll = setInterval(() => loadWhatsAppStatus(), 3000);
  }

  function setConnTab(tab) {
    document.querySelectorAll(".conn-tab").forEach((button) => {
      button.classList.toggle("active", button.dataset.connTab === tab);
    });
    $("connGoogle").classList.toggle("hidden", tab !== "google");
    $("connWhatsapp").classList.toggle("hidden", tab !== "whatsapp");
    $("connInferhub").classList.toggle("hidden", tab !== "inferhub");
    stopWhatsAppPolling();
    if (tab === "google") {
      loadGoogleStatus();
    } else if (tab === "whatsapp") {
      loadWhatsAppStatus();
      startWhatsAppPolling();
    } else if (tab === "inferhub") {
      loadInferHubStatus();
    }
  }

  function openGoogleModal() {
    $("googleModal").classList.add("open");
    $("googleModal").setAttribute("aria-hidden", "false");
    setConnTab("google");
  }

  function closeGoogleModal() {
    stopWhatsAppPolling();
    $("googleModal").classList.remove("open");
    $("googleModal").setAttribute("aria-hidden", "true");
  }

  function renderWhatsAppStatus(status) {
    if (!status.running) {
      $("waStatus").innerHTML = `WPPConnect is not reachable.<br><span class="cell-muted">${escapeHtml(status.error || "Start the WPPConnect service.")}</span>`;
      $("waQrWrap").classList.add("hidden");
      return;
    }
    if (status.connected) {
      $("waStatus").innerHTML = `Connected · session <strong>${escapeHtml(status.session || "")}</strong>`;
      $("waQrWrap").classList.add("hidden");
      stopWhatsAppPolling();
      return;
    }
    $("waStatus").innerHTML = status.qrcode
      ? "Waiting for QR scan. Open WhatsApp → Linked devices → Link a device."
      : `State: <strong>${escapeHtml(status.state || "CLOSED")}</strong>. Click Start / Show QR.`;
    if (status.qrcode) {
      $("waQr").src = status.qrcode;
      $("waQrWrap").classList.remove("hidden");
    } else {
      $("waQrWrap").classList.add("hidden");
    }
  }

  async function loadWhatsAppStatus() {
    if (location.protocol === "file:") {
      $("waStatus").textContent = "Open the dashboard through the server to connect WhatsApp.";
      return;
    }
    try {
      const response = await fetch("/api/whatsapp/status", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      renderWhatsAppStatus(await response.json());
    } catch (error) {
      $("waStatus").textContent = "Could not load WhatsApp status.";
    }
  }

  async function whatsAppAction(path, message) {
    $("waMessage").textContent = message;
    try {
      const response = await fetch(path, { method: "POST" });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
      $("waMessage").textContent = "";
      renderWhatsAppStatus(payload);
      if (!payload.connected) startWhatsAppPolling();
    } catch (error) {
      $("waMessage").textContent = error.message;
    }
  }

  function renderInferHubStatus(status) {
    const lines = [];
    if (status.configured) {
      lines.push(`Configured · <strong>${escapeHtml(status.masked_key || "")}</strong> · ${escapeHtml(status.model || "")}`);
    } else {
      lines.push("Not configured. Add an InferHub API key.");
    }
    lines.push(`Base URL: ${escapeHtml(status.base_url || "")}`);
    lines.push(`Key source: ${escapeHtml(status.key_source || "none")}`);
    $("ihStatus").innerHTML = lines.join("<br>");
    if (status.base_url) $("ihBase").value = status.base_url;
    if (status.model) $("ihModel").value = status.model;
  }

  async function loadInferHubStatus() {
    if (location.protocol === "file:") {
      $("ihStatus").textContent = "Open the dashboard through the server to connect InferHub.";
      return;
    }
    try {
      const response = await fetch("/api/inferhub/status", { cache: "no-store" });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      renderInferHubStatus(await response.json());
    } catch (error) {
      $("ihStatus").textContent = "Could not load InferHub status.";
    }
  }

  async function saveInferHub() {
    $("ihSave").disabled = true;
    $("ihMessage").textContent = "Testing connection...";
    try {
      const response = await fetch("/api/inferhub/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          api_key: $("ihKey").value,
          base_url: $("ihBase").value,
          model: $("ihModel").value,
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
      $("ihKey").value = "";
      $("ihMessage").textContent = "Saved. LLM drafting is active.";
      renderInferHubStatus(payload);
    } catch (error) {
      $("ihMessage").textContent = error.message;
    } finally {
      $("ihSave").disabled = false;
    }
  }

  async function checkGoogleSheet() {
    const url = $("googleSheetUrl").value.trim();
    if (!url) {
      showToast("Paste the Google Sheet URL first.");
      return;
    }
    $("googleMessage").textContent = "Checking access...";
    try {
      const response = await fetch("/api/google/worksheets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
      const select = $("googleWorksheet");
      select.innerHTML = (payload.worksheets || []).map(
        (name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`
      ).join("");
      $("googleWorksheetsWrap").classList.remove("hidden");
      $("googleConnect").disabled = !(payload.worksheets || []).length;
      $("googleMessage").textContent = "Access OK. Choose a worksheet and connect.";
      await loadGoogleStatus();
    } catch (error) {
      $("googleWorksheetsWrap").classList.add("hidden");
      $("googleConnect").disabled = true;
      $("googleMessage").textContent = error.message;
      await loadGoogleStatus();
    }
  }

  async function connectGoogleSheet() {
    const url = $("googleSheetUrl").value.trim();
    const worksheet = $("googleWorksheet").value;
    if (!url || !worksheet) {
      showToast("Check access and choose a worksheet first.");
      return;
    }
    $("googleConnect").disabled = true;
    $("googleMessage").textContent = "Connecting...";
    try {
      const response = await fetch("/api/google/connect", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, worksheet }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.error || `HTTP ${response.status}`);
      $("googleMessage").textContent = "Connected. The dashboard will update on the next Google sync.";
      await loadGoogleStatus();
    } catch (error) {
      $("googleMessage").textContent = error.message;
      $("googleConnect").disabled = false;
    }
  }

  function csvEscape(value) {
    let text = value === null || value === undefined ? "" : String(value);
    if (/^[=+\-@]/.test(text.trim())) text = "'" + text;
    return `"${text.replace(/"/g, '""')}"`;
  }

  function exportCsv() {
    const rows = state.filtered;
    const headers = [
      "response_date", "name", "phone", "insurance_type", "coverage", "premium_budget",
      "lead_status", "score_reason", "age", "occupation", "smoker", "medical_history",
      "followup_status", "followup_note", "followup_updated_at",
      "insured_persons", "flags", "source_sheet", "source_row",
    ];
    const lines = [headers.map(csvEscape).join(",")];
    for (const row of rows) {
      const followup = followupFor(row);
      lines.push([
        row.response_date,
        row.name,
        row.phone,
        row.product,
        row.coverage,
        row._budget,
        row._status,
        row._reason,
        row.age,
        row.occupation,
        row._risk.smoker ? "Yes" : row._risk.known ? "No" : "Unknown",
        row._risk.history ? "Yes" : row._risk.known ? "No" : "Unknown",
        followupLabel(followup.status),
        followup.note,
        followup.updated_at,
        row.persons_count,
        safeArray(row.flags).join("; "),
        row.source_sheet,
        row.source_row,
      ].map(csvEscape).join(","));
    }
    const blob = new Blob(["\uFEFF" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `leads_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
    showToast(`Exported ${rows.length} rows`);
  }

  let toastTimer = null;
  function showToast(message) {
    const toast = $("toast");
    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.remove("show"), 2600);
  }

  function populateSelect(id, values, allLabel) {
    const select = $(id);
    select.innerHTML = `<option value="All">${escapeHtml(allLabel)}</option>` +
      values.map((value) => `<option value="${escapeHtml(value)}">${escapeHtml(value)}</option>`).join("");
  }

  function populateFilters() {
    const products = [...new Set(ROWS.map((row) => row.product))];
    const coverages = [...new Set(ROWS.map((row) => row.coverage))];
    populateSelect("productFilter", ORDERS.product.filter((value) => products.includes(value)), "All insurance types");
    populateSelect("coverageFilter", ORDERS.coverage.filter((value) => coverages.includes(value)), "All coverage types");
  }

  function syncConfigInputs() {
    const config = state.config;
    $("warmMin").value = config.warm_min;
    $("warmMinRange").value = Math.min(Math.max(Number(config.warm_min), 100000), 5000000);
    $("hotMin").value = config.hot_min;
    $("hotMinRange").value = Math.min(Math.max(Number(config.hot_min), 200000), 10000000);
    $("hotRequiresHealthy").checked = Boolean(config.hot_requires_healthy);
    $("dedupePhone").checked = Boolean(config.dedupe_phone);
    $("capOutliers").checked = state.capOutliers;
    $("riskScope").value = config.risk_scope;
    $("budgetMode").value = config.budget_mode;
  }

  function validateAndApplyConfig() {
    let warm = Math.round(Number($("warmMin").value));
    let hot = Math.round(Number($("hotMin").value));
    if (!Number.isFinite(warm) || !Number.isFinite(hot) || warm <= 0 || hot <= 0 || hot <= warm) {
      $("warmMin").classList.add("invalid");
      $("hotMin").classList.add("invalid");
      showToast("Hot minimum must be greater than Warm minimum.");
      return false;
    }
    $("warmMin").classList.remove("invalid");
    $("hotMin").classList.remove("invalid");
    state.config.warm_min = warm;
    state.config.hot_min = hot;
    state.config.hot_requires_healthy = $("hotRequiresHealthy").checked;
    state.config.dedupe_phone = $("dedupePhone").checked;
    state.config.risk_scope = $("riskScope").value;
    state.config.budget_mode = $("budgetMode").value;
    state.capOutliers = $("capOutliers").checked;
    $("warmMinRange").value = Math.min(warm, 5000000);
    $("hotMinRange").value = Math.min(hot, 10000000);
    saveConfig();
    state.page = 1;
    render();
    return true;
  }

  let renderTimer = null;
  function scheduleRender() {
    clearTimeout(renderTimer);
    renderTimer = setTimeout(render, 40);
  }

  function applyPreset(name) {
    const preset = PRESETS[name];
    if (!preset) return;
    $("warmMin").value = preset.warm_min;
    $("hotMin").value = preset.hot_min;
    if (validateAndApplyConfig()) showToast(`Applied ${name} thresholds`);
  }

  function showRowMenuAt(x, y, key) {
    const menu = $("rowMenu");
    state.contextKey = key;
    menu.classList.add("open");
    menu.setAttribute("aria-hidden", "false");
    const width = menu.offsetWidth || 200;
    const height = menu.offsetHeight || 230;
    menu.style.left = `${Math.max(8, Math.min(x, window.innerWidth - width - 8))}px`;
    menu.style.top = `${Math.max(8, Math.min(y, window.innerHeight - height - 8))}px`;
  }

  function showRowMenu(event, key) {
    showRowMenuAt(event.clientX, event.clientY, key);
  }

  function hideRowMenu() {
    const menu = $("rowMenu");
    menu.classList.remove("open");
    menu.setAttribute("aria-hidden", "true");
    state.contextKey = null;
  }

  function handleRowMenuAction(action) {
    const key = state.contextKey;
    if (!key) return;
    const row = state.filtered.find((item) => item.key === key) || ROWS.find((item) => item.key === key);
    if (action === "detail") {
      hideRowMenu();
      if (row) openDrawer(row.id);
      return;
    }
    const note = row ? followupFor(row).note : "";
    setFollowup(key, action, note);
    hideRowMenu();
  }

  function bindEvents() {
    document.querySelectorAll(".view-tab").forEach((tab) => {
      tab.addEventListener("click", () => showView(tab.dataset.view));
    });

    $("googleSheetBtn").addEventListener("click", openGoogleModal);
    $("googleClose").addEventListener("click", closeGoogleModal);
    $("googleModal").addEventListener("click", (event) => {
      if (event.target.id === "googleModal") closeGoogleModal();
    });
    $("googleCheck").addEventListener("click", checkGoogleSheet);
    $("googleConnect").addEventListener("click", connectGoogleSheet);
    document.querySelectorAll(".conn-tab").forEach((tab) => {
      tab.addEventListener("click", () => setConnTab(tab.dataset.connTab));
    });
    $("waStart").addEventListener("click", () => whatsAppAction("/api/whatsapp/start", "Starting WhatsApp..."));
    $("waClose").addEventListener("click", () => whatsAppAction("/api/whatsapp/close", "Disconnecting..."));
    $("waLogout").addEventListener("click", () => whatsAppAction("/api/whatsapp/logout", "Logging out..."));
    $("ihSave").addEventListener("click", saveInferHub);
    $("googleStatus").addEventListener("click", (event) => {
      const button = event.target.closest("[data-google-copy]");
      if (!button) return;
      copyText(button.dataset.googleCopy || "");
    });

    $("recRefreshBtn").addEventListener("click", loadRecommendations);
    $("recCopyAllBtn").addEventListener("click", () => {
      const items = state.recommendations.items || [];
      const areas = [...document.querySelectorAll("[data-rec-message]")];
      const text = items.map((item, index) => {
        const area = areas.find((node) => node.dataset.recMessage === item.prospect_key);
        return `${index + 1}. ${item.name} (${item.phone})\n${area ? area.value : item.message || ""}`;
      }).join("\n\n");
      copyText(text);
    });
    $("recList").addEventListener("click", (event) => {
      const button = event.target.closest("[data-rec-action]");
      if (!button) return;
      const item = findRecommendation(button.dataset.recKey);
      if (!item) return;
      const action = button.dataset.recAction;
      if (action === "copy") {
        const area = [...document.querySelectorAll("[data-rec-message]")].find(
          (node) => node.dataset.recMessage === item.prospect_key
        );
        copyText(area ? area.value : item.message || "");
      } else if (action === "messages") {
        openConversation(item.phone, item.name);
      } else if (action === "followup") {
        markRecommendationFollowed(item);
      }
    });

    $("menuBtn").addEventListener("click", () => $("sidebar").classList.toggle("open"));

    $("searchInput").addEventListener("input", (event) => {
      state.filters.search = event.target.value;
      state.page = 1;
      scheduleRender();
    });

    for (const [id, key] of [["dateFrom", "dateFrom"], ["dateTo", "dateTo"]]) {
      $(id).addEventListener("change", (event) => {
        state.filters[key] = event.target.value;
        state.page = 1;
        render();
      });
    }

    $("statusFilter").addEventListener("click", (event) => {
      const button = event.target.closest("[data-status]");
      if (!button) return;
      state.filters.status = button.dataset.status;
      document.querySelectorAll("#statusFilter .chip").forEach((chip) => chip.classList.toggle("active", chip === button));
      state.page = 1;
      render();
    });

    for (const [id, key] of [["productFilter", "product"], ["coverageFilter", "coverage"], ["smokerFilter", "smoker"], ["historyFilter", "history"], ["qualityFilter", "quality"], ["followupFilter", "followup"]]) {
      $(id).addEventListener("change", (event) => {
        state.filters[key] = event.target.value;
        state.page = 1;
        render();
      });
    }

    $("warmMin").addEventListener("change", validateAndApplyConfig);
    $("hotMin").addEventListener("change", validateAndApplyConfig);
    $("warmMinRange").addEventListener("input", (event) => {
      $("warmMin").value = event.target.value;
      if (Number(event.target.value) >= Number($("hotMin").value)) {
        $("hotMin").value = Number(event.target.value) + 50000;
        $("hotMinRange").value = Math.min(Number(event.target.value) + 50000, 10000000);
      }
      validateAndApplyConfig();
    });
    $("hotMinRange").addEventListener("input", (event) => {
      $("hotMin").value = event.target.value;
      if (Number(event.target.value) <= Number($("warmMin").value)) {
        $("warmMin").value = Math.max(100000, Number(event.target.value) - 50000);
        $("warmMinRange").value = Math.max(100000, Number(event.target.value) - 50000);
      }
      validateAndApplyConfig();
    });

    $("hotRequiresHealthy").addEventListener("change", validateAndApplyConfig);
    $("dedupePhone").addEventListener("change", validateAndApplyConfig);
    $("capOutliers").addEventListener("change", () => {
      state.capOutliers = $("capOutliers").checked;
      saveConfig();
      render();
    });
    $("riskScope").addEventListener("change", validateAndApplyConfig);
    $("budgetMode").addEventListener("change", validateAndApplyConfig);

    document.querySelectorAll("[data-preset]").forEach((button) => {
      button.addEventListener("click", () => applyPreset(button.dataset.preset));
    });

    $("resetConfig").addEventListener("click", () => {
      state.config = { ...DEFAULTS };
      state.capOutliers = DEFAULTS.cap_outliers !== false;
      syncConfigInputs();
      saveConfig();
      state.page = 1;
      render();
      showToast("Reset to recommended thresholds");
    });

    document.querySelectorAll("th[data-sort]").forEach((th) => {
      th.addEventListener("click", () => {
        const key = th.dataset.sort;
        if (state.sort.key === key) {
          state.sort.dir = state.sort.dir === "asc" ? "desc" : "asc";
        } else {
          state.sort = { key, dir: key === "status" || key === "budget" || key === "age" || key === "followup" ? "asc" : "desc" };
        }
        renderTable(state.filtered);
      });
    });

    $("pageSize").addEventListener("change", (event) => {
      state.pageSize = Number(event.target.value);
      state.page = 1;
      renderTable(state.filtered);
    });
    $("prevPage").addEventListener("click", () => {
      state.page -= 1;
      renderTable(state.filtered);
    });
    $("nextPage").addEventListener("click", () => {
      state.page += 1;
      renderTable(state.filtered);
    });

    const tbody = $("prospectTable").querySelector("tbody");
    tbody.addEventListener("click", (event) => {
      if (Date.now() < suppressClickUntil) {
        event.preventDefault();
        event.stopPropagation();
        return;
      }
      if (event.target.closest("a")) return;
      const menuButton = event.target.closest("[data-row-menu]");
      if (menuButton) {
        event.stopPropagation();
        const rect = menuButton.getBoundingClientRect();
        showRowMenuAt(rect.left, rect.bottom + 4, menuButton.dataset.rowMenu);
        return;
      }
      const detailButton = event.target.closest("[data-detail]");
      if (detailButton) {
        openDrawer(detailButton.dataset.detail);
        return;
      }
      if (event.target.closest("select")) return;
      const row = event.target.closest("tr[data-id]");
      if (row) openDrawer(row.dataset.id);
    });

    tbody.addEventListener("change", (event) => {
      const select = event.target.closest("[data-followup-key]");
      if (!select) return;
      const key = select.dataset.followupKey;
      const row = state.filtered.find((item) => item.key === key) || ROWS.find((item) => item.key === key);
      const note = row ? followupFor(row).note : "";
      setFollowup(key, select.value, note);
    });

    tbody.addEventListener("contextmenu", (event) => {
      const row = event.target.closest("tr[data-key]");
      if (!row) return;
      event.preventDefault();
      event.stopPropagation();
      showRowMenu(event, row.dataset.key);
    });

    let touchTimer = null;
    let touchStart = null;
    let touchMoved = false;
    tbody.addEventListener("touchstart", (event) => {
      const row = event.target.closest("tr[data-key]");
      if (!row || event.target.closest("select,button,a")) return;
      const touch = event.touches[0];
      touchStart = { x: touch.clientX, y: touch.clientY, key: row.dataset.key };
      touchMoved = false;
      clearTimeout(touchTimer);
      touchTimer = setTimeout(() => {
        if (!touchMoved && touchStart) {
          showRowMenuAt(touchStart.x, touchStart.y, touchStart.key);
          suppressClickUntil = Date.now() + 800;
        }
      }, 550);
    }, { passive: true });
    tbody.addEventListener("touchmove", (event) => {
      if (!touchStart) return;
      const touch = event.touches[0];
      if (Math.abs(touch.clientX - touchStart.x) > 10 || Math.abs(touch.clientY - touchStart.y) > 10) {
        touchMoved = true;
        clearTimeout(touchTimer);
      }
    }, { passive: true });
    tbody.addEventListener("touchend", () => {
      clearTimeout(touchTimer);
      touchStart = null;
    }, { passive: true });
    tbody.addEventListener("touchcancel", () => {
      clearTimeout(touchTimer);
      touchStart = null;
    }, { passive: true });

    $("rowMenu").addEventListener("click", (event) => {
      const button = event.target.closest("[data-action]");
      if (!button) return;
      handleRowMenuAction(button.dataset.action);
    });

    document.addEventListener("click", (event) => {
      if (event.button !== 0) return;
      if (!event.target.closest("#rowMenu")) hideRowMenu();
    });

    $("refreshBtn").addEventListener("click", () => location.reload());
    $("exportBtn").addEventListener("click", exportCsv);
    $("drawerClose").addEventListener("click", closeDrawer);
    $("conversationClose").addEventListener("click", closeConversation);
    $("drawerBackdrop").addEventListener("click", () => {
      closeDrawer();
      closeConversation();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        hideRowMenu();
        closeDrawer();
        closeConversation();
        closeGoogleModal();
      }
    });
  }

  function init() {
    $("generatedAt").textContent = `Generated ${DATA.generated_at} · ${DATA.source_file} · ${fmtNum(ROWS.length)} responses loaded`;
    populateFilters();
    syncConfigInputs();
    bindEvents();
    render();
    loadFollowupsFromServer();
  }

  init();
})();