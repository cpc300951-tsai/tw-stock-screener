/* TWSE 8-Category Stock Screener Interactive Application */
(function () {
  "use strict";

  const WATCHLIST_KEY = "tw_screener_watchlist_v1";
  const PRESETS_KEY = "tw_screener_presets_v1";

  const VP_CATALOG = [
    { code: "12-1", label: "12-1 放量真突破", sentiment: "bullish" },
    { code: "1", label: "1 量增(緩)+價漲(緩)", sentiment: "bullish" },
    { code: "11-2", label: "11-2 量價底背離", sentiment: "bullish" },
    { code: "4", label: "4 量平+價漲", sentiment: "neutral" },
    { code: "3-2", label: "3-2 量增+價跌(低位)", sentiment: "neutral" },
    { code: "7", label: "7 量縮+價平", sentiment: "neutral" },
    { code: "8", label: "8 量縮+價跌", sentiment: "caution" },
    { code: "10", label: "10 地量+地價", sentiment: "neutral" },
    { code: "2", label: "2 量增+價平(頂部警報)", sentiment: "bearish" },
    { code: "3-1", label: "3-1 量增+價跌(高位)", sentiment: "bearish" },
    { code: "5", label: "5 量平+價跌(陰跌)", sentiment: "bearish" },
    { code: "6", label: "6 量縮+價漲(不健康)", sentiment: "bearish" },
    { code: "9", label: "9 天量+天價(見頂)", sentiment: "bearish" },
    { code: "11-1", label: "11-1 量價頂背離", sentiment: "bearish" },
    { code: "12-2", label: "12-2 放量假突破", sentiment: "bearish" },
  ];

  function safeStorageGet(key, fallback) {
    try {
      const raw = window.localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch (_) {
      return fallback;
    }
  }

  function safeStorageSet(key, value) {
    try {
      window.localStorage.setItem(key, JSON.stringify(value));
    } catch (_) {
      // Ignore storage restrictions in sandboxed environments
    }
  }

  const state = {
    meta: null,
    stocks: [],
    watchlist: new Set(safeStorageGet(WATCHLIST_KEY, [])),
    presets: safeStorageGet(PRESETS_KEY, []),
    activeTab: "overview",
    sortKey: "score_ratio",
    sortDir: "desc",
    selectedStockId: null,
    drawerTab: "checklist",
    filters: {
      search: "",
      industry: "",
      watchlistOnly: false,
      excludeFinancial: false,
      strictMode: false,
      cats: new Set(),
      vpCodes: new Set(),
      maxPer: null,
      maxPbr: null,
      minRoe: null,
      maxLeverage: null,
      maxAdjDebt: null,
      minScore: null,
    },
  };

  const $ = (id) => document.getElementById(id);
  const chartCache = new Map();

  async function ensureChartData(stock) {
    if (!stock) return { daily_chart: [], trend_8q: null };
    if ((stock.daily_chart && stock.daily_chart.length) || stock.trend_8q) {
      return { daily_chart: stock.daily_chart || [], trend_8q: stock.trend_8q || null };
    }
    if (chartCache.has(stock.stock_id)) {
      const cached = chartCache.get(stock.stock_id);
      stock.daily_chart = cached.daily_chart;
      stock.trend_8q = cached.trend_8q;
      return cached;
    }
    if (stock.has_chart === false) {
      return { daily_chart: [], trend_8q: null };
    }
    try {
      const resp = await fetch(`./data/charts/${encodeURIComponent(stock.stock_id)}.json`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const normalized = {
        daily_chart: Array.isArray(data.daily_chart) ? data.daily_chart : [],
        trend_8q: data.trend_8q || null,
      };
      chartCache.set(stock.stock_id, normalized);
      stock.daily_chart = normalized.daily_chart;
      stock.trend_8q = normalized.trend_8q;
      return normalized;
    } catch (_) {
      return { daily_chart: [], trend_8q: null };
    }
  }

  function fmtNum(v, digits = 2, suffix = "") {
    if (v === null || v === undefined || Number.isNaN(v)) return "—";
    return Number(v).toFixed(digits) + suffix;
  }

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function saveWatchlist() {
    safeStorageSet(WATCHLIST_KEY, [...state.watchlist]);
    $("watchlistCount").textContent = String(state.watchlist.size);
  }

  function savePresets() {
    safeStorageSet(PRESETS_KEY, state.presets);
    renderSavedPresets();
  }

  function badgeHtml(pass, okText = "達標", failText = "警示", naText = "N/A") {
    if (pass === null || pass === undefined) {
      return `<span class="dot-badge na">${naText}</span>`;
    }
    return pass
      ? `<span class="dot-badge pass">✓ ${okText}</span>`
      : `<span class="dot-badge warn">! ${failText}</span>`;
  }

  function vpTagsHtml(tags, maxShow = 3) {
    if (!tags || !tags.length) return `<span class="val-muted">—</span>`;
    return `<div class="vp-tag-list">${tags
      .slice(0, maxShow)
      .map(
        (t) =>
          `<span class="vp-badge ${t.sentiment}" title="${escapeHtml(t.desc)}">${escapeHtml(t.label)}</span>`
      )
      .join("")}</div>`;
  }

  function getFilteredStocks() {
    const f = state.filters;
    const q = f.search.trim().toLowerCase();

    return state.stocks.filter((s) => {
      if (f.watchlistOnly && !state.watchlist.has(s.stock_id)) return false;
      if (f.excludeFinancial && s.is_financial) return false;
      if (f.industry && s.industry_name !== f.industry) return false;

      if (q) {
        const hay = `${s.stock_id} ${s.name} ${s.industry_name}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }

      for (const catKey of f.cats) {
        if (s.cat_pass[catKey] !== true) return false;
      }

      if (f.vpCodes.size > 0) {
        const stockCodes = new Set((s.cat8.tags || []).map((t) => t.code));
        let hit = false;
        for (const c of f.vpCodes) {
          if (stockCodes.has(c)) {
            hit = true;
            break;
          }
        }
        if (!hit) return false;
      }

      if (f.maxPer !== null && (s.cat6.per === null || s.cat6.per <= 0 || s.cat6.per > f.maxPer)) return false;
      if (f.maxPbr !== null && (s.cat6.pbr === null || s.cat6.pbr <= 0 || s.cat6.pbr > f.maxPbr)) return false;
      if (f.minRoe !== null && (s.cat2.roe_pct === null || s.cat2.roe_pct < f.minRoe)) return false;
      if (f.maxLeverage !== null && (s.cat2.leverage === null || s.cat2.leverage > f.maxLeverage)) return false;
      if (f.maxAdjDebt !== null && !s.is_financial && (s.cat3.adj_debt_ratio_pct === null || s.cat3.adj_debt_ratio_pct > f.maxAdjDebt)) return false;
      if (f.minScore !== null && s.score < f.minScore) return false;

      return true;
    });
  }

  function getSortValue(s, key) {
    switch (key) {
      case "stock_id": return s.stock_id;
      case "close": return s.close ?? -Infinity;
      case "change_pct": return s.change_pct ?? -Infinity;
      case "score_ratio": {
        const st = s.sync_status || "full";
        const rank = st === "full" ? 3 : st === "partial" ? 2 : st === "quote_only" ? 1 : 0;
        const ratio = s.max_score > 0 ? s.score / s.max_score : -1;
        return rank * 10 + ratio + s.score * 0.001;
      }
      case "ocf_to_ni": return s.is_financial ? -999 : (s.cat1.ocf_to_ni ?? -999);
      case "fcf_to_ni_pct": return s.is_financial ? -999 : (s.cat1.fcf_to_ni_pct ?? -999);
      case "adj_fcf": return s.is_financial ? -999999 : (s.cat1.adj_fcf_ttm_m ?? -999999);
      case "ar_rev": return s.is_financial ? 999 : (s.cat1.ar_rev_latest_pct ?? 999);
      case "roe_pct": return s.cat2.roe_pct ?? -999;
      case "net_margin_pct": return s.cat2.net_margin_pct ?? -999;
      case "asset_turnover": return s.cat2.asset_turnover ?? -999;
      case "leverage": return s.cat2.leverage ?? 999;
      case "total_debt": return s.is_financial ? 999 : (s.cat3.total_debt_ratio_pct ?? 999);
      case "adj_debt": return s.is_financial ? 999 : (s.cat3.adj_debt_ratio_pct ?? 999);
      case "dio": return s.is_financial ? 9999 : (s.cat3.dio ?? 9999);
      case "current_ratio": return s.is_financial ? -999 : (s.cat4.current_ratio_pct ?? -999);
      case "short_debt_cov": return s.is_financial ? -999 : (s.cat4.no_short_debt ? 99999 : (s.cat4.short_debt_coverage_pct ?? -999));
      case "eps_ttm": return s.cat5.eps_ttm ?? -999;
      case "latest_yoy": return s.cat5.latest_q_yoy_pct ?? -999;
      case "per": return s.cat6.per && s.cat6.per > 0 ? s.cat6.per : 9999;
      case "pbr": return s.cat6.pbr && s.cat6.pbr > 0 ? s.cat6.pbr : 9999;
      case "vol_6m": return s.cat7.vol_6m_growth_pct ?? -999;
      case "dif": return s.cat7.dif ?? -999;
      case "price_pctile": return s.cat8.price_pctile_240 ?? -1;
      default: return s.score;
    }
  }

  function sortStocks(list) {
    const dir = state.sortDir === "asc" ? 1 : -1;
    return [...list].sort((a, b) => {
      const va = getSortValue(a, state.sortKey);
      const vb = getSortValue(b, state.sortKey);
      if (typeof va === "string") return va.localeCompare(vb) * dir;
      if (va === vb) return a.stock_id.localeCompare(b.stock_id);
      return (va > vb ? 1 : -1) * dir;
    });
  }

  function getColumnsForTab(tab) {
    const fixed = [
      { key: "_star", label: "★", sticky: 0, sortable: false },
      { key: "stock_id", label: "股號 / 公司", sticky: 1, sortable: true },
      { key: "close", label: "收盤 / 漲跌", sticky: 2, num: true, sortable: true },
      { key: "score_ratio", label: "達標數", sticky: 3, num: true, sortable: true },
    ];

    const colMap = {
      overview: [
        { key: "ocf_to_ni", label: "1.現金流", sortable: true },
        { key: "roe_pct", label: "2.杜邦ROE", num: true, sortable: true },
        { key: "adj_debt", label: "3.負債/存貨", sortable: true },
        { key: "current_ratio", label: "4.短期償債", sortable: true },
        { key: "eps_ttm", label: "5.EPS連4季", sortable: true },
        { key: "per", label: "6.PER / PBR", num: true, sortable: true },
        { key: "dif", label: "7.量增/MACD", sortable: true },
        { key: "price_pctile", label: "8.量價關係(多標籤)", sortable: true },
      ],
      cashflow: [
        { key: "ocf_to_ni", label: "營現/淨利 (>1)", num: true, sortable: true },
        { key: "fcf_to_ni_pct", label: "自現/淨利 (≥50%)", num: true, sortable: true },
        { key: "adj_fcf", label: "調整後FCF(百萬)", num: true, sortable: true },
        { key: "_div_inv", label: "投資股利加回(百萬)", num: true, sortable: false },
        { key: "_cf_struct", label: "營+/投-/籌-", sortable: false },
        { key: "ar_rev", label: "應收/營收 (8季趨勢)", num: true, sortable: true },
      ],
      dupont: [
        { key: "roe_pct", label: "ROE (TTM)", num: true, sortable: true },
        { key: "net_margin_pct", label: "稅後淨利率", num: true, sortable: true },
        { key: "asset_turnover", label: "總資產週轉率", num: true, sortable: true },
        { key: "leverage", label: "權益乘數(槓桿)", num: true, sortable: true },
        { key: "_driver", label: "ROE 驅動類型", sortable: false },
      ],
      balance: [
        { key: "total_debt", label: "總負債比", num: true, sortable: true },
        { key: "adj_debt", label: "扣除好負債比", num: true, sortable: true },
        { key: "_good_debt", label: "合約+應付佔比", num: true, sortable: false },
        { key: "dio", label: "存貨天數(DIO) & 趨勢", num: true, sortable: true },
        { key: "current_ratio", label: "流動比率 (>105%)", num: true, sortable: true },
        { key: "short_debt_cov", label: "短期有息還債比 (>100%)", num: true, sortable: true },
      ],
      eps_val: [
        { key: "eps_ttm", label: "近四季 EPS 合計", num: true, sortable: true },
        { key: "latest_yoy", label: "最新單季 YoY", num: true, sortable: true },
        { key: "_eps_4q", label: "近 4 季正且 YoY>0", sortable: false },
        { key: "per", label: "本益比 PER", num: true, sortable: true },
        { key: "pbr", label: "股價淨值比 PBR", num: true, sortable: true },
      ],
      tech_vp: [
        { key: "vol_6m", label: "近半年量能變化", num: true, sortable: true },
        { key: "_vol_ma", label: "20>60>120 均量", sortable: false },
        { key: "dif", label: "MACD DIF / Signal", num: true, sortable: true },
        { key: "price_pctile", label: "近一年價位分位", num: true, sortable: true },
        { key: "_vp_tags", label: "12 種量價關係標籤", sortable: false },
      ],
      wide: [
        { key: "ocf_to_ni", label: "營現/淨利", num: true, sortable: true },
        { key: "fcf_to_ni_pct", label: "自現/淨利%", num: true, sortable: true },
        { key: "_cf_struct", label: "三現金流", sortable: false },
        { key: "ar_rev", label: "應收/營收", num: true, sortable: true },
        { key: "roe_pct", label: "ROE%", num: true, sortable: true },
        { key: "net_margin_pct", label: "淨利率%", num: true, sortable: true },
        { key: "asset_turnover", label: "週轉率", num: true, sortable: true },
        { key: "leverage", label: "槓桿率", num: true, sortable: true },
        { key: "total_debt", label: "總負債%", num: true, sortable: true },
        { key: "adj_debt", label: "調整負債%", num: true, sortable: true },
        { key: "dio", label: "存貨DIO", num: true, sortable: true },
        { key: "current_ratio", label: "流動比%", num: true, sortable: true },
        { key: "short_debt_cov", label: "短債還債%", num: true, sortable: true },
        { key: "eps_ttm", label: "EPS(TTM)", num: true, sortable: true },
        { key: "_eps_4q", label: "4季YoY", sortable: false },
        { key: "per", label: "PER", num: true, sortable: true },
        { key: "pbr", label: "PBR", num: true, sortable: true },
        { key: "vol_6m", label: "半年量增%", num: true, sortable: true },
        { key: "dif", label: "MACD", num: true, sortable: true },
        { key: "_vp_tags", label: "12種量價關係", sortable: false },
      ],
    };

    return [...fixed, ...(colMap[tab] || colMap.overview)];
  }

  function renderCell(s, colKey, tab) {
    const isFin = s.is_financial;
    const isWide = tab === "wide";
    const hasFin = s.has_fin !== false;
    const hasTech = s.has_tech !== false;
    const syncStatus = s.sync_status || "full";
    const pendingBadge = `<span class="dot-badge na">待同步</span>`;
    const pendingDash = `<span class="val-muted">—</span>`;

    switch (colKey) {
      case "_star": {
        const starred = state.watchlist.has(s.stock_id);
        return `<button type="button" class="star-btn ${starred ? "starred" : ""}" data-star="${s.stock_id}" title="加入或取消自選股">★</button>`;
      }
      case "stock_id": {
        let syncTag = "";
        if (syncStatus === "quote_only" || syncStatus === "listed_only") {
          syncTag = `<span class="mini-tag sync" title="已完成證交所報價與估值，季報與日K正由每日排程自動回補">待補財報</span>`;
        } else if (syncStatus === "partial") {
          syncTag = `<span class="mini-tag sync" title="部分指標尚在排程回補中">${hasFin ? "待補日K" : "待補財報"}</span>`;
        }
        return `
          <div class="stock-cell">
            <div class="stock-top">
              <span class="stock-id">${s.stock_id}</span>
              <span class="stock-name">${escapeHtml(s.name)}</span>
            </div>
            <div class="stock-sub">
              <span>${escapeHtml(s.industry_name)}</span>
              ${s.is_holding ? `<span class="mini-tag hold">控股</span>` : ""}
              ${isFin ? `<span class="mini-tag fin">金融不適用</span>` : ""}
              ${syncTag}
            </div>
          </div>`;
      }
      case "close": {
        if (s.close === null || s.close === undefined) {
          return `
            <div class="price-cell">
              <span class="price-main val-muted">—</span>
              <span class="price-chg tw-flat">—</span>
            </div>`;
        }
        const chg = s.change_pct ?? 0;
        const cls = chg > 0 ? "tw-up" : chg < 0 ? "tw-down" : "tw-flat";
        const sign = chg > 0 ? "+" : "";
        return `
          <div class="price-cell">
            <span class="price-main">${fmtNum(s.close, 2)}</span>
            <span class="price-chg ${cls}">${sign}${fmtNum(s.change_pct, 2, "%")}</span>
          </div>`;
      }
      case "score_ratio": {
        if (!s.max_score) {
          return `<span class="dot-badge na" title="尚待每日排程回補財報與日K">待同步</span>`;
        }
        if (syncStatus !== "full") {
          return `<span class="dot-badge na" title="目前已完成 ${s.max_score} 項指標評估（達標 ${s.score}/${s.max_score}），其餘隨每日排程自動補齊">${s.score}/${s.max_score} 部分</span>`;
        }
        const ratio = s.score / Math.max(1, s.max_score);
        const tier = ratio >= 0.85 ? "high" : ratio >= 0.55 ? "mid" : "low";
        return `<span class="score-pill ${tier}" title="適用項目中達標 ${s.score}/${s.max_score} 項">${s.score}/${s.max_score}</span>`;
      }
      case "ocf_to_ni":
        if (isFin) return `<span class="dot-badge na">N/A</span>`;
        if (!hasFin) return tab === "overview" ? pendingBadge : pendingDash;
        if (tab === "overview") {
          return `${badgeHtml(s.cat1.pass, `${s.cat1.sub_pass}/4`, `${s.cat1.sub_pass}/4`)} <span class="val-muted" style="margin-left:3px;">${fmtNum(s.cat1.ocf_to_ni, 2)}x</span>`;
        }
        return `<span class="${s.cat1.ocf_to_ni_pass ? "val-pass" : "val-warn"}">${fmtNum(s.cat1.ocf_to_ni, 2, "x")}</span>`;
      case "fcf_to_ni_pct":
        if (isFin) return `<span class="val-muted">N/A</span>`;
        if (!hasFin) return pendingDash;
        return `<span class="${s.cat1.fcf_to_ni_pass ? "val-pass" : "val-warn"}">${fmtNum(s.cat1.fcf_to_ni_pct, 1, "%")}</span>`;
      case "adj_fcf":
        if (isFin) return `<span class="val-muted">N/A</span>`;
        if (!hasFin || s.cat1.adj_fcf_ttm_m === null) return pendingDash;
        return `<span class="${s.cat1.adj_fcf_ttm_m > 0 ? "val-pass" : "val-warn"}">${Number(s.cat1.adj_fcf_ttm_m).toLocaleString()}</span>`;
      case "_div_inv":
        if (isFin) return `<span class="val-muted">N/A</span>`;
        if (!hasFin || s.cat1.div_inv_ttm_m === null) return pendingDash;
        return s.cat1.div_inv_ttm_m > 0
          ? `<span class="val-pass">+${Number(s.cat1.div_inv_ttm_m).toLocaleString()}</span>`
          : `<span class="val-muted">0</span>`;
      case "_cf_struct":
        if (isFin) return `<span class="dot-badge na">N/A</span>`;
        if (!hasFin) return pendingBadge;
        return badgeHtml(s.cat1.cf_structure_pass, "營+投-籌-", "結構待查");
      case "ar_rev":
        if (isFin) return `<span class="val-muted">N/A</span>`;
        if (!hasFin) return pendingDash;
        return `<span class="${s.cat1.ar_trend_warning ? "val-warn" : "val-pass"}">${fmtNum(s.cat1.ar_rev_latest_pct, 1, "%")} ${s.cat1.ar_trend_warning ? "↑警" : "穩"}</span>`;
      case "roe_pct":
        if (!hasFin) return tab === "overview" ? pendingBadge : pendingDash;
        if (tab === "overview") {
          return `<span class="${s.cat2.pass ? "val-pass" : "val-caution"}">${fmtNum(s.cat2.roe_pct, 1, "%")}</span> <span class="val-muted" style="font-size:11px;">(${fmtNum(s.cat2.leverage, 1)}x)</span>`;
        }
        return `<span class="${s.cat2.roe_pct >= 10 ? "val-pass" : "val-muted"}">${fmtNum(s.cat2.roe_pct, 2, "%")}</span>`;
      case "net_margin_pct":
        if (!hasFin) return pendingDash;
        return `${fmtNum(s.cat2.net_margin_pct, 1, "%")}`;
      case "asset_turnover":
        if (!hasFin) return pendingDash;
        return `${fmtNum(s.cat2.asset_turnover, 2, "x")}`;
      case "leverage":
        if (!hasFin) return pendingDash;
        return `<span class="${!isFin && s.cat2.leverage >= 2.5 ? "val-warn" : ""}">${fmtNum(s.cat2.leverage, 2, "x")}</span>`;
      case "_driver":
        if (!hasFin) return pendingBadge;
        return `<span class="dot-badge ${!isFin && s.cat2.leverage >= 2.5 ? "warn" : "pass"}">${escapeHtml(s.cat2.driver)}</span>`;
      case "total_debt":
        if (isFin) return `<span class="val-muted">N/A</span>`;
        if (!hasFin) return pendingDash;
        return `${fmtNum(s.cat3.total_debt_ratio_pct, 1, "%")}`;
      case "adj_debt":
        if (isFin) return `<span class="dot-badge na">N/A</span>`;
        if (!hasFin) return tab === "overview" ? pendingBadge : pendingDash;
        if (tab === "overview") {
          return `${badgeHtml(s.cat3.pass, "無雷", s.cat3.inv_warning ? "存貨警" : "負債高")} <span class="val-muted" style="margin-left:3px;">${fmtNum(s.cat3.adj_debt_ratio_pct, 0, "%")}</span>`;
        }
        return `<span class="${s.cat3.debt_pass ? "val-pass" : "val-warn"}">${fmtNum(s.cat3.adj_debt_ratio_pct, 1, "%")}</span>`;
      case "_good_debt":
        if (isFin) return `<span class="val-muted">N/A</span>`;
        if (!hasFin) return pendingDash;
        return `<span class="val-pass">${fmtNum(s.cat3.good_debt_ratio_pct, 1, "%")}</span>`;
      case "dio":
        if (isFin) return `<span class="val-muted">N/A</span>`;
        if (!hasFin) return pendingDash;
        if (s.cat3.low_inv_industry) return `<span class="val-muted">低存貨業</span>`;
        return `<span class="${s.cat3.inv_warning ? "val-warn" : ""}">${fmtNum(s.cat3.dio, 0, "天")} ${s.cat3.inv_warning ? "↑警" : ""}</span>`;
      case "current_ratio":
        if (isFin) return `<span class="dot-badge na">N/A</span>`;
        if (!hasFin) return tab === "overview" ? pendingBadge : pendingDash;
        if (tab === "overview") {
          return badgeHtml(s.cat4.pass, `流${fmtNum(s.cat4.current_ratio_pct, 0)}%`, `流${fmtNum(s.cat4.current_ratio_pct, 0)}%`);
        }
        return `<span class="${s.cat4.current_ratio_pass ? "val-pass" : "val-warn"}">${fmtNum(s.cat4.current_ratio_pct, 1, "%")}</span>`;
      case "short_debt_cov":
        if (isFin) return `<span class="val-muted">N/A</span>`;
        if (!hasFin) return pendingDash;
        if (s.cat4.no_short_debt) return `<span class="val-pass">無短債</span>`;
        return `<span class="${s.cat4.short_debt_pass ? "val-pass" : "val-warn"}">${fmtNum(s.cat4.short_debt_coverage_pct, 0, "%")}</span>`;
      case "eps_ttm":
        if (!hasFin) return tab === "overview" ? pendingBadge : pendingDash;
        if (tab === "overview") {
          return `${badgeHtml(s.cat5.pass, "連4季↑", "未連增")} <span class="val-muted" style="margin-left:3px;">${fmtNum(s.cat5.eps_ttm, 1)}</span>`;
        }
        return `<span class="${s.cat5.eps_ttm > 0 ? "val-pass" : "val-warn"}">${fmtNum(s.cat5.eps_ttm, 2)}</span>`;
      case "latest_yoy": {
        if (!hasFin) return pendingDash;
        const y = s.cat5.latest_q_yoy_pct;
        if (y === null || y === undefined) return "—";
        return `<span class="${y > 0 ? "val-pass" : "val-warn"}">${y > 0 ? "+" : ""}${fmtNum(y, 1, "%")}</span>`;
      }
      case "_eps_4q":
        if (!hasFin) return pendingBadge;
        return badgeHtml(s.cat5.pass, "連4季YoY+", "未達標");
      case "per":
        if (tab === "overview") {
          return `<span class="${s.cat6.pass ? "val-pass" : ""}">${fmtNum(s.cat6.per, 1)}</span> <span class="val-muted">/ ${fmtNum(s.cat6.pbr, 2)}</span>`;
        }
        return `<span class="${s.cat6.per && s.cat6.per <= 18 ? "val-pass" : ""}">${fmtNum(s.cat6.per, 2)}</span>`;
      case "pbr":
        return `<span class="${s.cat6.pbr && s.cat6.pbr <= 2 ? "val-pass" : ""}">${fmtNum(s.cat6.pbr, 2)}</span>`;
      case "vol_6m":
        if (!hasTech) return pendingDash;
        return `<span class="${s.cat7.vol_uptrend_pass ? "val-pass" : "val-muted"}">${s.cat7.vol_6m_growth_pct > 0 ? "+" : ""}${fmtNum(s.cat7.vol_6m_growth_pct, 1, "%")}</span>`;
      case "_vol_ma":
        if (!hasTech) return pendingBadge;
        return badgeHtml(s.cat7.vol_uptrend_pass, "緩步放大", "未達標");
      case "dif":
        if (!hasTech) return (tab === "overview" || isWide) ? pendingBadge : pendingDash;
        if (tab === "overview") {
          return badgeHtml(s.cat7.pass, "量增+多", s.cat7.macd_above_zero_pass ? "MACD上" : "未達標");
        }
        if (isWide) {
          return badgeHtml(s.cat7.macd_above_zero_pass, "零軸上", "零軸下");
        }
        return `<span class="${s.cat7.macd_above_zero_pass ? "val-pass" : "val-warn"}">${fmtNum(s.cat7.dif, 2)} / ${fmtNum(s.cat7.signal, 2)}</span>`;
      case "price_pctile":
        if (!hasTech) return tab === "overview" ? pendingBadge : pendingDash;
        if (tab === "overview") {
          return vpTagsHtml(s.cat8.tags, 2);
        }
        return `${fmtNum(s.cat8.price_pctile_240, 0, "%")}`;
      case "_vp_tags":
        if (!hasTech) return pendingBadge;
        return vpTagsHtml(s.cat8.tags, 3);
      default:
        return "—";
    }
  }

  function buildExtLinksHtml(stockId) {
    const id = encodeURIComponent(stockId);
    return (
      `<a class="ext-link-pill" href="https://finlab.finance/stocks/${id}" target="_blank" rel="noopener">FinLab ↗</a>` +
      `<a class="ext-link-pill" href="https://goodinfo.tw/tw/StockDetail.asp?STOCK_ID=${id}" target="_blank" rel="noopener">Goodinfo ↗</a>` +
      `<a class="ext-link-pill" href="https://www.wantgoo.com/stock/${id}/financial-statements/cash-flow" target="_blank" rel="noopener">玩股網 ↗</a>` +
      `<a class="ext-link-pill" href="https://www.twse.com.tw/zh/trading/historical/stock-day.html" target="_blank" rel="noopener">證交所 ↗</a>`
    );
  }

  function renderTable() {
    const filtered = sortStocks(getFilteredStocks());
    const cols = getColumnsForTab(state.activeTab);

    // Inline stats (average only over stocks that have valid metrics)
    const fullSyncedCount = filtered.filter((s) => (s.sync_status || "full") === "full").length;
    const fullScoreCount = filtered.filter((s) => (s.sync_status || "full") === "full" && s.max_score > 0 && s.score === s.max_score).length;
    const finCount = filtered.filter((s) => s.is_financial).length;
    const validRoes = filtered.filter((s) => s.cat2.roe_pct !== null && s.cat2.roe_pct !== undefined);
    const avgRoe = validRoes.length
      ? validRoes.reduce((acc, s) => acc + s.cat2.roe_pct, 0) / validRoes.length
      : null;
    const validPers = filtered.filter((s) => s.cat6.per && s.cat6.per > 0 && s.cat6.per < 150);
    const avgPer = validPers.length
      ? validPers.reduce((acc, s) => acc + s.cat6.per, 0) / validPers.length
      : 0;

    $("statsInline").innerHTML =
      `<span>符合 <strong>${filtered.length}</strong> / ${state.stocks.length} 家</span>` +
      `<span>完整8項 <strong>${fullSyncedCount}</strong> 家</span>` +
      `<span>滿分達標 <strong>${fullScoreCount}</strong> 家</span>` +
      `<span>平均 ROE <strong>${avgRoe !== null ? avgRoe.toFixed(1) + "%" : "—"}</strong></span>` +
      `<span>平均 PER <strong>${avgPer ? avgPer.toFixed(1) : "—"}</strong></span>` +
      (finCount ? `<span>含金融業 <strong>${finCount}</strong> 家</span>` : "");

    // Header
    $("tableHead").innerHTML = `<tr>${cols
      .map((c) => {
        const stickyCls = c.sticky !== undefined ? `sticky-col-${c.sticky}` : "";
        const numCls = c.num ? "num" : "";
        const sortCls = c.sortable ? "sortable" : "";
        const isSorted = state.sortKey === c.key;
        const ind = isSorted ? (state.sortDir === "asc" ? "▲" : "▼") : c.sortable ? "⇅" : "";
        return `<th class="${stickyCls} ${numCls} ${sortCls} ${isSorted ? "sorted" : ""}" data-sort="${c.sortable ? c.key : ""}">${escapeHtml(c.label)}${ind ? `<span class="sort-ind">${ind}</span>` : ""}</th>`;
      })
      .join("")}</tr>`;

    if (!filtered.length) {
      $("tableBody").innerHTML = "";
      $("emptyState").hidden = false;
      const q = state.filters.search.trim();
      const m = q.match(/\d{4}/);
      if (m) {
        $("emptyStateTitle").textContent = `查無符合條件之股號「${m[0]}」（可能非上市公司或被上方條件過濾）。也可直接前往線上來源查看：`;
        $("emptyExtLinks").innerHTML = buildExtLinksHtml(m[0]);
        $("emptyExtLinks").hidden = false;
      } else {
        $("emptyStateTitle").textContent = "目前沒有符合所有篩選條件的上市公司。";
        $("emptyExtLinks").hidden = true;
      }
      return;
    }
    $("emptyState").hidden = true;

    $("tableBody").innerHTML = filtered
      .map((s) => {
        const selected = s.stock_id === state.selectedStockId ? "selected-row" : "";
        return `<tr class="${selected}" data-stock="${s.stock_id}">${cols
          .map((c) => {
            const stickyCls = c.sticky !== undefined ? `sticky-col-${c.sticky}` : "";
            const numCls = c.num ? "num" : "";
            return `<td class="${stickyCls} ${numCls}">${renderCell(s, c.key, state.activeTab)}</td>`;
          })
          .join("")}</tr>`;
      })
      .join("");
  }

  function renderVpFilterPills() {
    const counts = (state.meta && state.meta.vp_pattern_counts) || {};
    $("vpFilterPills").innerHTML = VP_CATALOG.map((item) => {
      const cnt = counts[item.code] || 0;
      const active = state.filters.vpCodes.has(item.code) ? "active" : "";
      return `<button type="button" class="vp-pill-btn ${active}" data-vp="${item.code}" data-sentiment="${item.sentiment}">${escapeHtml(item.label)} <span class="vp-cnt">(${cnt})</span></button>`;
    }).join("");
  }

  function renderSavedPresets() {
    const bar = $("savedPresetsBar");
    if (!state.presets.length) {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    $("savedPresetsList").innerHTML = state.presets
      .map(
        (p, idx) =>
          `<span class="preset-chip" data-apply-preset="${idx}">${escapeHtml(p.name)}<span class="del-preset" data-del-preset="${idx}" title="刪除">×</span></span>`
      )
      .join("");
  }

  /* ==================== Detail Drawer ==================== */
  function openDrawer(stockId) {
    const s = state.stocks.find((x) => x.stock_id === stockId);
    if (!s) return;
    state.selectedStockId = stockId;

    $("drawerCode").textContent = s.stock_id;
    $("drawerName").textContent = s.name;
    $("drawerIndustry").textContent = s.industry_name;
    $("drawerHolding").hidden = !s.is_holding;
    $("drawerFinBadge").hidden = !s.is_financial;
    $("drawerPrice").textContent = fmtNum(s.close, 2);

    const chgEl = $("drawerChange");
    if (s.change === null || s.change === undefined) {
      chgEl.textContent = "—";
      chgEl.className = "drawer-change tw-flat";
    } else {
      const chgSign = s.change > 0 ? "+" : "";
      chgEl.textContent = `${chgSign}${fmtNum(s.change, 2)} (${chgSign}${fmtNum(s.change_pct, 2)}%)`;
      chgEl.className = "drawer-change " + (s.change > 0 ? "tw-up" : s.change < 0 ? "tw-down" : "tw-flat");
    }

    const syncStatus = s.sync_status || "full";
    if (!s.max_score) {
      $("drawerScore").textContent = "財報／日K排程同步中";
    } else if (syncStatus !== "full") {
      $("drawerScore").textContent = `部分評估 ${s.score} / ${s.max_score} 項（其餘同步中）`;
    } else {
      $("drawerScore").textContent = `體檢達標 ${s.score} / ${s.max_score} 項`;
    }

    $("drawerExtLinks").innerHTML = buildExtLinksHtml(s.stock_id);
    updateDrawerStar();

    renderDrawerChecklist(s);
    $("drawerBackdrop").hidden = false;
    $("detailDrawer").hidden = false;

    // Update row selection highlight
    renderTable();
    switchDrawerTab(state.drawerTab, s);
  }

  function updateDrawerStar() {
    const starred = state.watchlist.has(state.selectedStockId);
    const btn = $("drawerStarBtn");
    btn.classList.toggle("active", starred);
    btn.textContent = starred ? "★ 已收藏" : "☆ 加入自選";
  }

  function closeDrawer() {
    $("drawerBackdrop").hidden = true;
    $("detailDrawer").hidden = true;
    state.selectedStockId = null;
    renderTable();
  }

  async function switchDrawerTab(dtab, stockObj) {
    state.drawerTab = dtab;
    const s = stockObj || state.stocks.find((x) => x.stock_id === state.selectedStockId);
    document.querySelectorAll(".drawer-tab").forEach((el) => {
      el.classList.toggle("active", el.dataset.dtab === dtab);
    });
    $("drawerPanelChecklist").hidden = dtab !== "checklist";
    $("drawerPanelKline").hidden = dtab !== "kline";
    $("drawerPanelTrends").hidden = dtab !== "trends";

    if (!s) return;
    if (dtab === "kline" || dtab === "trends") {
      await ensureChartData(s);
      if (state.selectedStockId !== s.stock_id || state.drawerTab !== dtab) return;
      if (dtab === "kline") {
        requestAnimationFrame(() => renderDrawerKline(s));
      } else {
        requestAnimationFrame(() => renderDrawerTrends(s));
      }
    }
  }

  function renderDrawerChecklist(s) {
    const finNote = `<p class="check-note">金融保險業（金控／銀行／壽險）之現金流與資產負債結構與一般產業不同，此大項標示為不適用（N/A），不納入扣分。</p>`;
    const pendingFinNote = `<p class="check-note">此公司之近 8 季財報尚待每日盤後排程自動回補，目前先顯示證交所收盤報價與 PER／PBR 估值；您也可先點上方連結前往 FinLab、Goodinfo 或玩股網即時查閱。</p>`;
    const pendingTechNote = `<p class="check-note">此公司之近一年日 K 歷史尚待每日盤後排程自動回補，完成後將自動計算 20/60/120 日均量、MACD 與 12 種量價訊號。</p>`;
    const hasFin = s.has_fin !== false;
    const hasTech = s.has_tech !== false;
    const c1 = s.cat1, c2 = s.cat2, c3 = s.cat3, c4 = s.cat4, c5 = s.cat5, c6 = s.cat6, c7 = s.cat7, c8 = s.cat8;

    $("drawerPanelChecklist").innerHTML = `
      <div class="check-grid">
        <div class="check-card">
          <div class="check-card-head">
            <span class="check-card-title">一、現金流量表體質（近四季 TTM＋近 8 季應收趨勢）</span>
            ${s.is_financial ? `<span class="dot-badge na">N/A</span>` : !hasFin ? `<span class="dot-badge na">待同步</span>` : badgeHtml(c1.pass, `達標 (${c1.sub_pass}/4)`, `待檢視 (${c1.sub_pass}/4)`)}
          </div>
          ${s.is_financial ? finNote : !hasFin ? pendingFinNote : `
          <div class="check-kv-grid">
            <div class="kv-item"><span class="kv-label">營業現金流 / 淨利 (>1)</span><span class="kv-val ${c1.ocf_to_ni_pass ? "val-pass" : "val-warn"}">${fmtNum(c1.ocf_to_ni, 2, " 倍")}</span></div>
            <div class="kv-item"><span class="kv-label">調整後自現 / 淨利 (≥50%)</span><span class="kv-val ${c1.fcf_to_ni_pass ? "val-pass" : "val-warn"}">${fmtNum(c1.fcf_to_ni_pct, 1, "%")}</span></div>
            <div class="kv-item"><span class="kv-label">調整後自由現金流 (TTM)</span><span class="kv-val">${Number(c1.adj_fcf_ttm_m).toLocaleString()} 百萬</span></div>
            <div class="kv-item"><span class="kv-label">投資活動股利加回</span><span class="kv-val ${c1.div_inv_ttm_m > 0 ? "val-pass" : ""}">${Number(c1.div_inv_ttm_m).toLocaleString()} 百萬</span></div>
            <div class="kv-item"><span class="kv-label">三大現金流 (營/投/籌)</span><span class="kv-val ${c1.cf_structure_pass ? "val-pass" : "val-warn"}">${c1.ocf_ttm_m > 0 ? "+" : "-"} / ${c1.icf_ttm_m > 0 ? "+" : "-"} / ${c1.fcf_fin_ttm_m > 0 ? "+" : "-"}</span></div>
            <div class="kv-item"><span class="kv-label">應收帳款 / 營收 (8季)</span><span class="kv-val ${c1.ar_trend_warning ? "val-warn" : "val-pass"}">${fmtNum(c1.ar_rev_latest_pct, 1, "%")}（${c1.ar_trend_warning ? "上升警示" : "趨勢穩定"}）</span></div>
          </div>
          <p class="check-note">調整後 FCF = 營業現金流 (${Number(c1.ocf_ttm_m).toLocaleString()}) − 資本支出 (${Number(c1.capex_ttm_m).toLocaleString()}) + 投資活動收取之股利 (${Number(c1.div_inv_ttm_m).toLocaleString()}) 百萬元。</p>`}
        </div>

        <div class="check-card">
          <div class="check-card-head">
            <span class="check-card-title">二、杜邦分析 ROE（近四季 TTM）</span>
            ${!hasFin ? `<span class="dot-badge na">待同步</span>` : badgeHtml(c2.pass, escapeHtml(c2.driver), escapeHtml(c2.driver))}
          </div>
          ${!hasFin ? pendingFinNote : `
          <div class="check-kv-grid">
            <div class="kv-item"><span class="kv-label">ROE 淨資產回報率</span><span class="kv-val">${fmtNum(c2.roe_pct, 2, "%")}</span></div>
            <div class="kv-item"><span class="kv-label">稅後淨利率（護城河）</span><span class="kv-val">${fmtNum(c2.net_margin_pct, 2, "%")}</span></div>
            <div class="kv-item"><span class="kv-label">總資產週轉率（效率）</span><span class="kv-val">${fmtNum(c2.asset_turnover, 2, " 倍")}</span></div>
            <div class="kv-item"><span class="kv-label">權益乘數（槓桿率）</span><span class="kv-val ${!s.is_financial && c2.leverage >= 2.5 ? "val-warn" : "val-pass"}">${fmtNum(c2.leverage, 2, " 倍")}</span></div>
          </div>`}
        </div>

        <div class="check-card">
          <div class="check-card-head">
            <span class="check-card-title">三、資產負債表防雷（好負債與存貨 8 季趨勢）</span>
            ${s.is_financial ? `<span class="dot-badge na">N/A</span>` : !hasFin ? `<span class="dot-badge na">待同步</span>` : badgeHtml(c3.pass, "無異常警示", "需留意風險")}
          </div>
          ${s.is_financial ? finNote : !hasFin ? pendingFinNote : `
          <div class="check-kv-grid">
            <div class="kv-item"><span class="kv-label">總負債 / 資產比</span><span class="kv-val">${fmtNum(c3.total_debt_ratio_pct, 1, "%")}</span></div>
            <div class="kv-item"><span class="kv-label">扣除好負債調整比</span><span class="kv-val ${c3.debt_pass ? "val-pass" : "val-warn"}">${fmtNum(c3.adj_debt_ratio_pct, 1, "%")}</span></div>
            <div class="kv-item"><span class="kv-label">合約負債＋應付帳款</span><span class="kv-val val-pass">${fmtNum(c3.good_debt_ratio_pct, 1, "%")} (${(c3.contract_liab_m + c3.accounts_payable_m).toLocaleString()} 百萬)</span></div>
            <div class="kv-item"><span class="kv-label">存貨週轉天數 DIO</span><span class="kv-val ${c3.inv_warning ? "val-warn" : ""}">${c3.low_inv_industry ? "低存貨產業" : fmtNum(c3.dio, 1, " 天")} ${c3.inv_warning ? "(雙升警示)" : ""}</span></div>
          </div>
          <p class="check-note">好負債明細：合約負債 ${Number(c3.contract_liab_m).toLocaleString()} 百萬 ＋ 應付帳款 ${Number(c3.accounts_payable_m).toLocaleString()} 百萬（免付利息）。</p>`}
        </div>

        <div class="check-card">
          <div class="check-card-head">
            <span class="check-card-title">四、短期償債安全門檻</span>
            ${s.is_financial ? `<span class="dot-badge na">N/A</span>` : !hasFin ? `<span class="dot-badge na">待同步</span>` : badgeHtml(c4.pass, "短期無虞", "償債偏緊")}
          </div>
          ${s.is_financial ? finNote : !hasFin ? pendingFinNote : `
          <div class="check-kv-grid">
            <div class="kv-item"><span class="kv-label">流動比率 (>105%)</span><span class="kv-val ${c4.current_ratio_pass ? "val-pass" : "val-warn"}">${fmtNum(c4.current_ratio_pct, 1, "%")}</span></div>
            <div class="kv-item"><span class="kv-label">有息短債還債比 (>100%)</span><span class="kv-val ${c4.short_debt_pass ? "val-pass" : "val-warn"}">${c4.no_short_debt ? "無短期有息負債 (通過)" : fmtNum(c4.short_debt_coverage_pct, 1, "%")}</span></div>
            <div class="kv-item"><span class="kv-label">現金＋應收帳款</span><span class="kv-val">${Number(c4.liquid_cash_ar_m).toLocaleString()} 百萬</span></div>
            <div class="kv-item"><span class="kv-label">一年內有息短期債務</span><span class="kv-val">${Number(c4.short_debt_m).toLocaleString()} 百萬</span></div>
          </div>`}
        </div>

        <div class="check-card">
          <div class="check-card-head">
            <span class="check-card-title">五、近四季 EPS 為正且連續 YoY 成長</span>
            ${!hasFin ? `<span class="dot-badge na">待同步</span>` : badgeHtml(c5.pass, "連 4 季正成長", "未連續正成長")}
          </div>
          ${!hasFin ? pendingFinNote : `
          <div class="check-kv-grid">
            ${c5.quarters
              .map(
                (q) =>
                  `<div class="kv-item"><span class="kv-label">${q.quarter} (去年同期 ${q.prev_year_eps})</span><span class="kv-val ${q.pass ? "val-pass" : "val-warn"}">${q.eps} 元 (${q.yoy_pct > 0 ? "+" : ""}${q.yoy_pct ?? "—"}%)</span></div>`
              )
              .join("")}
          </div>`}
        </div>

        <div class="check-card">
          <div class="check-card-head">
            <span class="check-card-title">六、估值（本益比 PER / 股價淨值比 PBR）</span>
            ${badgeHtml(c6.pass, "估值具吸引力", "估值偏高/無獲利", "無估值資料")}
          </div>
          <div class="check-kv-grid">
            <div class="kv-item"><span class="kv-label">本益比 PER</span><span class="kv-val">${fmtNum(c6.per, 2, " 倍")}</span></div>
            <div class="kv-item"><span class="kv-label">股價淨值比 PBR</span><span class="kv-val">${fmtNum(c6.pbr, 2, " 倍")}</span></div>
          </div>
        </div>

        <div class="check-card">
          <div class="check-card-head">
            <span class="check-card-title">七、技術分析（日線均量緩升＋MACD 雙線零軸上）</span>
            ${!hasTech ? `<span class="dot-badge na">待同步</span>` : badgeHtml(c7.pass, "雙項達標", "未全達標")}
          </div>
          ${!hasTech ? pendingTechNote : `
          <div class="check-kv-grid">
            <div class="kv-item"><span class="kv-label">20 / 60 / 120 日均量(張)</span><span class="kv-val ${c7.vol_uptrend_pass ? "val-pass" : "val-muted"}">${c7.vol_ma20_lots} / ${c7.vol_ma60_lots} / ${c7.vol_ma120_lots}</span></div>
            <div class="kv-item"><span class="kv-label">近半年均量變化</span><span class="kv-val ${c7.vol_uptrend_pass ? "val-pass" : ""}">${c7.vol_6m_growth_pct > 0 ? "+" : ""}${fmtNum(c7.vol_6m_growth_pct, 1, "%")}</span></div>
            <div class="kv-item"><span class="kv-label">MACD DIF / Signal</span><span class="kv-val ${c7.macd_above_zero_pass ? "val-pass" : "val-warn"}">${fmtNum(c7.dif, 3)} / ${fmtNum(c7.signal, 3)}</span></div>
            <div class="kv-item"><span class="kv-label">MACD 雙線零軸上方</span><span class="kv-val ${c7.macd_above_zero_pass ? "val-pass" : "val-warn"}">${c7.macd_above_zero_pass ? "是（多頭格局）" : "否"}</span></div>
          </div>`}
        </div>

        <div class="check-card">
          <div class="check-card-head">
            <span class="check-card-title">八、12 種量價關係偵測（近一年區間參照）</span>
            ${!hasTech ? `<span class="dot-badge na">待同步</span>` : badgeHtml(c8.bullish_pass, "偏多健康", "觀望／警示")}
          </div>
          ${!hasTech ? pendingTechNote : `
          ${vpTagsHtml(c8.tags, 6)}
          <div class="check-note">
            ${(c8.tags || []).map((t) => `<div><strong>${escapeHtml(t.label)}</strong>：${escapeHtml(t.desc)}</div>`).join("")}
            <div style="margin-top:4px;color:var(--ink-muted);">近 7 日漲跌 ${c8.price_7d_ret > 0 ? "+" : ""}${c8.price_7d_ret}% ｜ 近 5 日量能變動 ${c8.vol_change_ratio > 0 ? "+" : ""}${c8.vol_change_ratio}% ｜ 近一年價位分位 ${c8.price_pctile_240}%</div>
          </div>`}
        </div>
      </div>`;
  }

  function renderDrawerKline(s) {
    const hasBars = Array.isArray(s.daily_chart) && s.daily_chart.length >= 2;
    const wrap = $("klineCanvas").parentElement;
    if (!hasBars) {
      $("klineLegend").innerHTML = "";
      $("klineCanvas").hidden = true;
      $("klineTooltip").hidden = true;
      $("drawerVpNotes").innerHTML =
        `<div class="chart-empty-notice">` +
        `<strong>${escapeHtml(s.stock_id)} ${escapeHtml(s.name)}</strong> 的近一年歷史日 K 與 MACD 尚待每日排程自動回補。<br/>` +
        `您可先點擊上方 <strong>FinLab / Goodinfo / 玩股網</strong> 連結直接查看即時 K 線圖。` +
        `</div>`;
      if (wrap) wrap.style.minHeight = "0";
      return;
    }

    $("klineCanvas").hidden = false;
    if (wrap) wrap.style.minHeight = "";
    $("klineLegend").innerHTML =
      `<span class="legend-item"><span class="legend-swatch" style="background:#d93025"></span>紅K漲 / 綠K跌</span>` +
      `<span class="legend-item"><span class="legend-swatch" style="background:#d97706"></span>60MA 季線</span>` +
      `<span class="legend-item"><span class="legend-swatch" style="background:#2563eb"></span>120MA 半年線</span>` +
      `<span class="legend-item"><span class="legend-swatch" style="background:#ea580c"></span>20日均量</span>` +
      `<span class="legend-item"><span class="legend-swatch" style="background:#0f4c81"></span>MACD DIF / Signal</span>`;

    window.TWCharts.renderKlineChart($("klineCanvas"), $("klineTooltip"), s);

    $("drawerVpNotes").innerHTML =
      `<div style="font-weight:700;font-size:12.5px;">目前命中之量價訊號：</div>` +
      vpTagsHtml(s.cat8.tags, 6) +
      (s.cat8.tags || [])
        .map((t) => `<div style="font-size:12px;color:var(--ink-secondary);">• <strong>${escapeHtml(t.label)}</strong>：${escapeHtml(t.desc)}</div>`)
        .join("");
  }

  function renderDrawerTrends(s) {
    const t8 = s.trend_8q;
    const panel = $("drawerPanelTrends");
    const grid = panel.querySelector(".mini-charts-grid");
    let notice = panel.querySelector(".chart-empty-notice");

    if (!t8 || !Array.isArray(t8.quarters) || !t8.quarters.length) {
      if (grid) grid.hidden = true;
      if (!notice) {
        notice = document.createElement("div");
        notice.className = "chart-empty-notice";
        panel.appendChild(notice);
      }
      notice.hidden = false;
      notice.innerHTML =
        `<strong>${escapeHtml(s.stock_id)} ${escapeHtml(s.name)}</strong> 的近 8 季財報趨勢圖尚待每日排程自動回補。<br/>` +
        `您可先點擊上方 <strong>FinLab / Goodinfo / 玩股網</strong> 連結查閱歷史季報。`;
      return;
    }

    if (notice) notice.hidden = true;
    if (grid) grid.hidden = false;

    $("trendArBadge").innerHTML = s.is_financial
      ? `<span class="dot-badge na">金融業 N/A</span>`
      : badgeHtml(!s.cat1.ar_trend_warning, "趨勢平穩", "應收上升警示");
    $("trendInvBadge").innerHTML = s.is_financial
      ? `<span class="dot-badge na">金融業 N/A</span>`
      : s.cat3.low_inv_industry
      ? `<span class="dot-badge na">低存貨產業</span>`
      : badgeHtml(!s.cat3.inv_warning, "存貨受控", "存貨與天數雙升警示");
    $("trendEpsBadge").innerHTML = badgeHtml(s.cat5.pass, "近4季皆正且YoY+", "未連續YoY成長");
    $("trendDupontBadge").innerHTML = `<span class="dot-badge ${!s.is_financial && s.cat2.leverage >= 2.5 ? "warn" : "pass"}">${escapeHtml(s.cat2.driver)}</span>`;

    window.TWCharts.renderLineTrend($("chartArRev"), t8.quarters, t8.ar_rev_pct, "%", s.cat1.ar_trend_warning);
    window.TWCharts.renderInvDioChart($("chartInvDio"), t8.quarters, t8.inventory_m, t8.dio, s.cat3.inv_warning);
    window.TWCharts.renderEpsChart($("chartEps"), t8.quarters, t8.eps, s.cat5.quarters);
    window.TWCharts.renderDupontChart($("chartDupont"), t8.dupont);
  }

  /* ==================== CSV Export ==================== */
  function exportCsv() {
    const rows = sortStocks(getFilteredStocks());
    const headers = [
      "股號", "公司名", "產業別", "同步狀態", "金融業", "控股", "收盤價", "漲跌幅%", "達標數", "滿分數",
      "營現/淨利", "調整後FCF(百萬)", "投資股利(百萬)", "自現/淨利%", "三現金流健全", "應收/營收%", "應收警示",
      "ROE%", "淨利率%", "週轉率", "槓桿率", "總負債比%", "扣除好負債比%", "存貨DIO", "存貨警示",
      "流動比率%", "短期有息還債比%", "近四季EPS", "連4季YoY成長", "PER", "PBR",
      "半年量增%", "MACD零軸上", "12種量價標籤",
    ];
    const lines = [headers.join(",")];
    const statusLabel = { full: "完整8項", partial: "部分同步", quote_only: "僅報價估值", listed_only: "基本資料" };
    for (const s of rows) {
      const hasFin = s.has_fin !== false;
      const hasTech = s.has_tech !== false;
      const vpStr = (s.cat8.tags || []).map((t) => t.label).join(" | ");
      const vals = [
        s.stock_id, s.name, s.industry_name, statusLabel[s.sync_status || "full"] || "完整8項",
        s.is_financial ? "是" : "否", s.is_holding ? "是" : "否",
        s.close ?? "", s.change_pct ?? "", s.score, s.max_score,
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat1.ocf_to_ni ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat1.adj_fcf_ttm_m ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat1.div_inv_ttm_m ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat1.fcf_to_ni_pct ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat1.cf_structure_pass ? "是" : "否"),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat1.ar_rev_latest_pct ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat1.ar_trend_warning ? "警示" : "正常"),
        hasFin ? (s.cat2.roe_pct ?? "") : "",
        hasFin ? (s.cat2.net_margin_pct ?? "") : "",
        hasFin ? (s.cat2.asset_turnover ?? "") : "",
        hasFin ? (s.cat2.leverage ?? "") : "",
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat3.total_debt_ratio_pct ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat3.adj_debt_ratio_pct ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat3.dio ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat3.inv_warning ? "警示" : "正常"),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat4.current_ratio_pct ?? ""),
        s.is_financial ? "N/A" : !hasFin ? "" : (s.cat4.no_short_debt ? "無短債" : (s.cat4.short_debt_coverage_pct ?? "")),
        hasFin ? (s.cat5.eps_ttm ?? "") : "",
        hasFin ? (s.cat5.pass ? "是" : "否") : "",
        s.cat6.per ?? "", s.cat6.pbr ?? "",
        hasTech ? (s.cat7.vol_6m_growth_pct ?? "") : "",
        hasTech ? (s.cat7.macd_above_zero_pass ? "是" : "否") : "",
        vpStr,
      ];
      lines.push(vals.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(","));
    }
    const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `twse_screener_${(state.meta && state.meta.trade_date) || "export"}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  /* ==================== Event Wiring ==================== */
  function syncFilterControlsUI() {
    $("searchInput").value = state.filters.search;
    $("industrySelect").value = state.filters.industry;
    $("chkExcludeFinancial").checked = state.filters.excludeFinancial;
    $("btnWatchlistOnly").classList.toggle("active", state.filters.watchlistOnly);
    $("btnStrictPreset").classList.toggle("active", state.filters.strictMode);

    $("maxPer").value = state.filters.maxPer ?? "";
    $("maxPbr").value = state.filters.maxPbr ?? "";
    $("minRoe").value = state.filters.minRoe ?? "";
    $("maxLeverage").value = state.filters.maxLeverage ?? "";
    $("maxAdjDebt").value = state.filters.maxAdjDebt ?? "";
    $("minScore").value = state.filters.minScore ?? "";

    document.querySelectorAll(".cat-chip").forEach((el) => {
      el.classList.toggle("active", state.filters.cats.has(el.dataset.cat));
    });
    renderVpFilterPills();
  }

  function resetAllFilters() {
    state.filters = {
      search: "",
      industry: "",
      watchlistOnly: false,
      excludeFinancial: false,
      strictMode: false,
      cats: new Set(),
      vpCodes: new Set(),
      maxPer: null,
      maxPbr: null,
      minRoe: null,
      maxLeverage: null,
      maxAdjDebt: null,
      minScore: null,
    };
    syncFilterControlsUI();
    renderTable();
  }

  function bindEvents() {
    let industryPendingSearch = false;

    function executeExplicitSearch() {
      let val = $("searchInput").value.trim();
      const indVal = $("industrySelect").value;
      state.filters.industry = indVal;
      state.filters.search = val;

      // If user changed industry while stale search text conflicts (0 matches with both, >0 with industry alone), clear stale search text
      if (industryPendingSearch && indVal && val) {
        if (getFilteredStocks().length === 0 && state.stocks.some((s) => s.industry_name === indVal)) {
          val = "";
          state.filters.search = "";
          $("searchInput").value = "";
        }
      }

      // If user explicitly searches a 4-digit stock ID or industry that exists in dataset but is hidden by other active filters, clear those conflicting filters automatically
      if (getFilteredStocks().length === 0) {
        if (/^\d{4}$/.test(val) && state.stocks.some((s) => s.stock_id === val)) {
          state.filters.industry = "";
          state.filters.watchlistOnly = false;
          state.filters.excludeFinancial = false;
          state.filters.strictMode = false;
          state.filters.cats.clear();
          state.filters.vpCodes.clear();
          state.filters.maxPer = null;
          state.filters.maxPbr = null;
          state.filters.minRoe = null;
          state.filters.maxLeverage = null;
          state.filters.maxAdjDebt = null;
          state.filters.minScore = null;
          syncFilterControlsUI();
        } else if (indVal && state.stocks.some((s) => s.industry_name === indVal)) {
          state.filters.watchlistOnly = false;
          state.filters.excludeFinancial = false;
          state.filters.strictMode = false;
          state.filters.cats.clear();
          state.filters.vpCodes.clear();
          state.filters.maxPer = null;
          state.filters.maxPbr = null;
          state.filters.minRoe = null;
          state.filters.maxLeverage = null;
          state.filters.maxAdjDebt = null;
          state.filters.minScore = null;
          syncFilterControlsUI();
        }
      }

      industryPendingSearch = false;
      $("btnSearchStock").classList.remove("btn-pending");
      renderTable();
      const matches = getFilteredStocks();
      if (matches.length === 1 && /^\d{4}$/.test(val)) {
        openDrawer(matches[0].stock_id);
      } else if (state.selectedStockId) {
        closeDrawer();
      }
    }

    $("searchInput").addEventListener("input", (e) => {
      industryPendingSearch = false;
      state.filters.search = e.target.value;
      renderTable();
    });

    $("searchInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        executeExplicitSearch();
      }
    });

    $("btnSearchStock").addEventListener("click", executeExplicitSearch);

    $("industrySelect").addEventListener("change", () => {
      industryPendingSearch = true;
      $("btnSearchStock").classList.add("btn-pending");
    });

    $("industrySelect").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        executeExplicitSearch();
      }
    });

    $("chkExcludeFinancial").addEventListener("change", (e) => {
      state.filters.excludeFinancial = e.target.checked;
      renderTable();
    });

    $("btnWatchlistOnly").addEventListener("click", () => {
      state.filters.watchlistOnly = !state.filters.watchlistOnly;
      $("btnWatchlistOnly").classList.toggle("active", state.filters.watchlistOnly);
      renderTable();
    });

    $("btnStrictPreset").addEventListener("click", () => {
      state.filters.strictMode = !state.filters.strictMode;
      if (state.filters.strictMode) {
        state.filters.excludeFinancial = true;
        state.filters.cats = new Set(["cat1", "cat2", "cat3", "cat4", "cat5", "cat7"]);
        state.filters.maxPer = 18;
        state.filters.maxPbr = 2.0;
        state.filters.maxLeverage = 2.5;
      } else {
        resetAllFilters();
        return;
      }
      syncFilterControlsUI();
      renderTable();
    });

    $("btnToggleAdvanced").addEventListener("click", () => {
      const panel = $("advancedPanel");
      panel.hidden = !panel.hidden;
      $("advArrow").textContent = panel.hidden ? "▾" : "▴";
    });

    $("btnResetFilters").addEventListener("click", resetAllFilters);
    $("btnEmptyReset").addEventListener("click", resetAllFilters);

    $("catToggleGroup").addEventListener("click", (e) => {
      const btn = e.target.closest(".cat-chip");
      if (!btn) return;
      const key = btn.dataset.cat;
      if (state.filters.cats.has(key)) state.filters.cats.delete(key);
      else state.filters.cats.add(key);
      state.filters.strictMode = false;
      syncFilterControlsUI();
      renderTable();
    });

    $("vpFilterPills").addEventListener("click", (e) => {
      const btn = e.target.closest(".vp-pill-btn");
      if (!btn) return;
      const code = btn.dataset.vp;
      if (state.filters.vpCodes.has(code)) state.filters.vpCodes.delete(code);
      else state.filters.vpCodes.add(code);
      renderVpFilterPills();
      renderTable();
    });

    $("btnClearVp").addEventListener("click", () => {
      state.filters.vpCodes.clear();
      renderVpFilterPills();
      renderTable();
    });

    const numBindings = [
      ["maxPer", "maxPer"],
      ["maxPbr", "maxPbr"],
      ["minRoe", "minRoe"],
      ["maxLeverage", "maxLeverage"],
      ["maxAdjDebt", "maxAdjDebt"],
      ["minScore", "minScore"],
    ];
    for (const [elId, prop] of numBindings) {
      $(elId).addEventListener("input", (e) => {
        const raw = e.target.value.trim();
        state.filters[prop] = raw === "" ? null : Number(raw);
        state.filters.strictMode = false;
        $("btnStrictPreset").classList.remove("active");
        renderTable();
      });
    }

    $("btnSavePreset").addEventListener("click", () => {
      const name = prompt("請輸入此篩選組合名稱（存於本機瀏覽器）：", `自訂策略 ${state.presets.length + 1}`);
      if (!name || !name.trim()) return;
      state.presets.push({
        name: name.trim(),
        excludeFinancial: state.filters.excludeFinancial,
        cats: [...state.filters.cats],
        vpCodes: [...state.filters.vpCodes],
        maxPer: state.filters.maxPer,
        maxPbr: state.filters.maxPbr,
        minRoe: state.filters.minRoe,
        maxLeverage: state.filters.maxLeverage,
        maxAdjDebt: state.filters.maxAdjDebt,
        minScore: state.filters.minScore,
      });
      savePresets();
      $("advancedPanel").hidden = false;
      $("advArrow").textContent = "▴";
    });

    $("savedPresetsList").addEventListener("click", (e) => {
      const del = e.target.closest("[data-del-preset]");
      if (del) {
        state.presets.splice(Number(del.dataset.delPreset), 1);
        savePresets();
        return;
      }
      const chip = e.target.closest("[data-apply-preset]");
      if (!chip) return;
      const p = state.presets[Number(chip.dataset.applyPreset)];
      if (!p) return;
      state.filters.excludeFinancial = Boolean(p.excludeFinancial);
      state.filters.cats = new Set(p.cats || []);
      state.filters.vpCodes = new Set(p.vpCodes || []);
      state.filters.maxPer = p.maxPer ?? null;
      state.filters.maxPbr = p.maxPbr ?? null;
      state.filters.minRoe = p.minRoe ?? null;
      state.filters.maxLeverage = p.maxLeverage ?? null;
      state.filters.maxAdjDebt = p.maxAdjDebt ?? null;
      state.filters.minScore = p.minScore ?? null;
      state.filters.strictMode = false;
      syncFilterControlsUI();
      renderTable();
    });

    // Column group tabs & wide toggle
    $("groupTabs").addEventListener("click", (e) => {
      const btn = e.target.closest(".tab-btn");
      if (!btn) return;
      state.activeTab = btn.dataset.tab;
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === state.activeTab));
      $("btnToggleWide").classList.toggle("active", state.activeTab === "wide");
      renderTable();
    });

    $("btnToggleWide").addEventListener("click", () => {
      state.activeTab = state.activeTab === "wide" ? "overview" : "wide";
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.toggle("active", b.dataset.tab === state.activeTab));
      $("btnToggleWide").classList.toggle("active", state.activeTab === "wide");
      renderTable();
    });

    $("btnExportCsv").addEventListener("click", exportCsv);

    // Table sorting
    $("tableHead").addEventListener("click", (e) => {
      const th = e.target.closest("th[data-sort]");
      if (!th || !th.dataset.sort) return;
      const key = th.dataset.sort;
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "desc" ? "asc" : "desc";
      } else {
        state.sortKey = key;
        state.sortDir = ["per", "pbr", "leverage", "total_debt", "adj_debt", "dio", "ar_rev", "stock_id"].includes(key)
          ? "asc"
          : "desc";
      }
      renderTable();
    });

    // Table row click & watchlist star click
    $("tableBody").addEventListener("click", (e) => {
      const starBtn = e.target.closest("[data-star]");
      if (starBtn) {
        e.stopPropagation();
        const sid = starBtn.dataset.star;
        if (state.watchlist.has(sid)) state.watchlist.delete(sid);
        else state.watchlist.add(sid);
        saveWatchlist();
        if (state.selectedStockId === sid) updateDrawerStar();
        renderTable();
        return;
      }
      const tr = e.target.closest("tr[data-stock]");
      if (tr) openDrawer(tr.dataset.stock);
    });

    // Drawer events
    $("drawerBackdrop").addEventListener("click", closeDrawer);
    $("drawerCloseBtn").addEventListener("click", closeDrawer);
    $("drawerStarBtn").addEventListener("click", () => {
      if (!state.selectedStockId) return;
      if (state.watchlist.has(state.selectedStockId)) state.watchlist.delete(state.selectedStockId);
      else state.watchlist.add(state.selectedStockId);
      saveWatchlist();
      updateDrawerStar();
      renderTable();
    });

    $("drawerTabs").addEventListener("click", (e) => {
      const btn = e.target.closest(".drawer-tab");
      if (!btn) return;
      switchDrawerTab(btn.dataset.dtab);
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !$("detailDrawer").hidden) closeDrawer();
    });

    window.addEventListener("resize", () => {
      if (!$("detailDrawer").hidden && state.selectedStockId) {
        const s = state.stocks.find((x) => x.stock_id === state.selectedStockId);
        if (s && state.drawerTab === "kline") renderDrawerKline(s);
        if (s && state.drawerTab === "trends") renderDrawerTrends(s);
      }
    });
  }

  async function init() {
    bindEvents();
    saveWatchlist();
    renderSavedPresets();

    let payload = window.__PRELOADED_SNAPSHOT__ || null;
    if (!payload) {
      const resp = await fetch("./data/screener_snapshot.json");
      payload = await resp.json();
    }

    state.meta = payload.meta;
    state.stocks = payload.stocks || [];

    const fullCnt = state.meta.full_synced_stocks ?? state.stocks.filter((s) => (s.sync_status || "full") === "full").length;
    const syncNote =
      fullCnt < state.meta.total_stocks
        ? `（已完整分析 8 大項 ${fullCnt} 檔，其餘隨每日排程自動補齊）`
        : "";
    $("metaSubtitle").textContent =
      `資料基準日：${state.meta.trade_date} ｜ 共 ${state.meta.total_stocks} 檔上市公司${syncNote} ｜ ${state.meta.data_source}`;

    const indSel = $("industrySelect");
    for (const ind of state.meta.industries || []) {
      const opt = document.createElement("option");
      opt.value = ind;
      opt.textContent = ind;
      indSel.appendChild(opt);
    }

    renderVpFilterPills();
    renderTable();
  }

  init().catch((err) => {
    console.error(err);
    $("metaSubtitle").textContent = "載入資料失敗：" + err.message;
  });
})();
