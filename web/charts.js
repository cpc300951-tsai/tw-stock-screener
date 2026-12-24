/* High-DPI Canvas Chart Engine for Daily K-Line + Volume + MACD & 8-Quarter Trend Charts */
(function (global) {
  "use strict";

  function setupCanvas(canvas, cssHeight) {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const parent = canvas.parentElement;
    const cs = parent ? getComputedStyle(parent) : null;
    const padX = cs ? (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0) : 0;
    const width = Math.max(260, Math.floor(((parent && parent.clientWidth) || 620) - padX));
    const height = cssHeight || canvas.clientHeight || 180;
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    canvas.style.width = "100%";
    canvas.style.height = height + "px";
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, width, height };
  }

  function getPalette(themeOverride) {
    if (themeOverride) return themeOverride;
    const isDark = document.documentElement.classList.contains("dark");
    return {
      bg: isDark ? "#0f172a" : "#ffffff",
      grid: isDark ? "rgba(148,163,184,0.16)" : "#e2e8f0",
      text: isDark ? "#94a3b8" : "#64748b",
      ink: isDark ? "#f1f5f9" : "#0f172a",
      twUp: "#d93025",
      twDown: "#188038",
      ma60: "#d97706",
      ma120: "#2563eb",
      vma20: "#ea580c",
      vma60: "#0284c7",
      dif: "#0f4c81",
      sig: "#d97706",
      pass: "#059669",
      warn: "#dc2626",
      accent: "#0f4c81",
      accentSoft: "rgba(15, 76, 129, 0.14)",
    };
  }

  /**
   * Render synchronized 3-pane Daily Chart:
   * Pane 1: K-Line (TW red up / green down) + 60MA + 120MA + VP signal markers
   * Pane 2: Volume + 20MA / 60MA volume
   * Pane 3: MACD(12, 26, 9) DIF / Signal / OSC + zero line
   */
  function renderKlineChart(canvas, tooltipEl, stock, themeOverride) {
    const rows = stock.daily_chart || [];
    if (!rows.length) return;
    const pal = getPalette(themeOverride);
    const { ctx, width, height } = setupCanvas(canvas, 430);

    const padL = 52;
    const padR = 14;
    const padT = 18;
    const plotW = width - padL - padR;

    const p1Top = padT, p1H = 205;
    const p2Top = p1Top + p1H + 18, p2H = 74;
    const p3Top = p2Top + p2H + 18, p3H = 76;

    const n = rows.length;
    const step = plotW / n;
    const barW = Math.max(2, Math.min(8, step * 0.66));
    const xAt = (i) => padL + i * step + step / 2;

    // Ranges
    let pMin = Infinity, pMax = -Infinity;
    let vMax = 1;
    let mMax = 0.05;
    for (const r of rows) {
      if (r[3] < pMin) pMin = r[3];
      if (r[2] > pMax) pMax = r[2];
      if (r[6] != null) { pMin = Math.min(pMin, r[6]); pMax = Math.max(pMax, r[6]); }
      if (r[7] != null) { pMin = Math.min(pMin, r[7]); pMax = Math.max(pMax, r[7]); }
      if (r[5] > vMax) vMax = r[5];
      mMax = Math.max(mMax, Math.abs(r[10] || 0), Math.abs(r[11] || 0), Math.abs(r[12] || 0));
    }
    const pPad = (pMax - pMin) * 0.08 || 1;
    pMin -= pPad;
    pMax += pPad;

    const yPrice = (v) => p1Top + p1H - ((v - pMin) / (pMax - pMin)) * p1H;
    const yVol = (v) => p2Top + p2H - (v / (vMax * 1.12)) * p2H;
    const yMacd = (v) => p3Top + p3H / 2 - (v / (mMax * 1.15)) * (p3H / 2);

    function drawAll(hoverIdx) {
      ctx.fillStyle = pal.bg;
      ctx.fillRect(0, 0, width, height);

      // Grid lines + labels
      ctx.strokeStyle = pal.grid;
      ctx.lineWidth = 1;
      ctx.font = "11px sans-serif";
      ctx.fillStyle = pal.text;
      ctx.textAlign = "right";

      for (let k = 0; k <= 4; k++) {
        const val = pMin + ((pMax - pMin) * k) / 4;
        const y = Math.round(yPrice(val)) + 0.5;
        ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(width - padR, y); ctx.stroke();
        ctx.fillText(val >= 100 ? val.toFixed(0) : val.toFixed(1), padL - 6, y + 3);
      }

      // Pane titles
      ctx.textAlign = "left";
      ctx.fillStyle = pal.text;
      ctx.fillText("日K / 60MA / 120MA", padL + 4, p1Top + 11);
      ctx.fillText("成交量 (張)", padL + 4, p2Top + 10);
      ctx.fillText("MACD (12, 26, 9)", padL + 4, p3Top + 10);

      // Dividers
      ctx.strokeStyle = pal.grid;
      ctx.beginPath();
      ctx.moveTo(padL, p2Top - 4); ctx.lineTo(width - padR, p2Top - 4);
      ctx.moveTo(padL, p3Top - 4); ctx.lineTo(width - padR, p3Top - 4);
      ctx.stroke();

      // MACD Zero line
      const yZero = Math.round(yMacd(0)) + 0.5;
      ctx.strokeStyle = pal.text;
      ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(padL, yZero); ctx.lineTo(width - padR, yZero); ctx.stroke();
      ctx.setLineDash([]);
      ctx.textAlign = "right";
      ctx.fillText("0", padL - 6, yZero + 3);

      // Volume max label
      ctx.fillText(vMax >= 1000 ? (vMax / 1000).toFixed(1) + "k" : String(vMax), padL - 6, p2Top + 11);

      // Draw candles, volume bars, MACD histogram
      for (let i = 0; i < n; i++) {
        const r = rows[i];
        const x = xAt(i);
        const isUp = r[4] >= r[1];
        const color = isUp ? pal.twUp : pal.twDown;

        // Wick
        ctx.strokeStyle = color;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x, yPrice(r[2]));
        ctx.lineTo(x, yPrice(r[3]));
        ctx.stroke();

        // Body
        const yO = yPrice(r[1]);
        const yC = yPrice(r[4]);
        const bodyTop = Math.min(yO, yC);
        const bodyH = Math.max(1.5, Math.abs(yC - yO));
        ctx.fillStyle = color;
        ctx.fillRect(x - barW / 2, bodyTop, barW, bodyH);

        // Volume
        const vy = yVol(r[5]);
        ctx.fillStyle = isUp ? "rgba(217, 48, 37, 0.45)" : "rgba(24, 128, 56, 0.45)";
        ctx.fillRect(x - barW / 2, vy, barW, p2Top + p2H - vy);

        // MACD OSC
        const osc = r[12] || 0;
        const my = yMacd(osc);
        ctx.fillStyle = osc >= 0 ? "rgba(217, 48, 37, 0.58)" : "rgba(24, 128, 56, 0.58)";
        ctx.fillRect(x - barW / 2, Math.min(my, yZero), barW, Math.max(1, Math.abs(my - yZero)));
      }

      // Helper for lines
      function drawLine(colIdx, yFn, strokeColor, lineW) {
        ctx.strokeStyle = strokeColor;
        ctx.lineWidth = lineW || 1.5;
        ctx.beginPath();
        let started = false;
        for (let i = 0; i < n; i++) {
          const val = rows[i][colIdx];
          if (val == null) continue;
          const x = xAt(i), y = yFn(val);
          if (!started) { ctx.moveTo(x, y); started = true; }
          else ctx.lineTo(x, y);
        }
        ctx.stroke();
      }

      drawLine(6, yPrice, pal.ma60, 1.6);
      drawLine(7, yPrice, pal.ma120, 1.6);
      drawLine(8, yVol, pal.vma20, 1.3);
      drawLine(9, yVol, pal.vma60, 1.3);
      drawLine(10, yMacd, pal.dif, 1.5);
      drawLine(11, yMacd, pal.sig, 1.3);

      // Signal markers on K-line
      const markers = (stock.cat8 && stock.cat8.signal_markers) || [];
      for (const mk of markers) {
        const idx = rows.findIndex((r) => r[0] === mk.date);
        if (idx < 0) continue;
        const x = xAt(idx);
        const y = Math.max(p1Top + 18, yPrice(rows[idx][2]) - 10);
        const bg = mk.sentiment === "bullish" ? pal.pass : mk.sentiment === "bearish" ? pal.warn : pal.accent;
        ctx.font = "bold 11px sans-serif";
        const tw = ctx.measureText(mk.label).width + 10;
        const rx = Math.max(padL + 2, Math.min(width - padR - tw - 2, x - tw / 2));
        ctx.fillStyle = bg;
        ctx.beginPath();
        ctx.roundRect(rx, y - 14, tw, 17, 4);
        ctx.fill();
        ctx.fillStyle = "#ffffff";
        ctx.textAlign = "left";
        ctx.fillText(mk.label, rx + 5, y - 2);
      }

      // Date ticks at bottom
      ctx.fillStyle = pal.text;
      ctx.font = "11px sans-serif";
      ctx.textAlign = "center";
      const tickCount = 5;
      for (let t = 0; t < tickCount; t++) {
        const idx = Math.round((t * (n - 1)) / (tickCount - 1));
        ctx.fillText(rows[idx][0].slice(5), xAt(idx), height - 6);
      }

      // Crosshair on hover
      if (hoverIdx != null && hoverIdx >= 0 && hoverIdx < n) {
        const hx = xAt(hoverIdx);
        ctx.strokeStyle = "rgba(15, 76, 129, 0.45)";
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 3]);
        ctx.beginPath();
        ctx.moveTo(hx, p1Top);
        ctx.lineTo(hx, p3Top + p3H);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }

    drawAll(null);

    canvas.onmousemove = (ev) => {
      const rect = canvas.getBoundingClientRect();
      const mx = ev.clientX - rect.left;
      const idx = Math.floor((mx - padL) / step);
      if (idx >= 0 && idx < n) {
        const r = rows[idx];
        drawAll(idx);
        if (tooltipEl) {
          tooltipEl.hidden = false;
          tooltipEl.innerHTML =
            `<strong>${r[0]}</strong>&nbsp; 開 ${r[1]} 高 ${r[2]} 低 ${r[3]} 收 <strong>${r[4]}</strong><br/>` +
            `量 ${r[5].toLocaleString()} 張 ｜ 60MA ${r[6] ?? "-"} ｜ 120MA ${r[7] ?? "-"}<br/>` +
            `DIF ${r[10]} ｜ MACD ${r[11]} ｜ OSC ${r[12]}`;
        }
      }
    };

    canvas.onmouseleave = () => {
      drawAll(null);
      if (tooltipEl) tooltipEl.hidden = true;
    };
  }

  /** Simple 8-quarter single line chart (e.g., AR / Revenue %) */
  function renderLineTrend(canvas, quarters, values, unit, isWarning, themeOverride) {
    const pal = getPalette(themeOverride);
    const { ctx, width, height } = setupCanvas(canvas, 165);
    const padL = 50, padR = 18, padT = 22, padB = 26;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, width, height);

    const minV = Math.min(...values) * 0.88;
    const maxV = Math.max(...values) * 1.12 || 1;
    const inset = 12;
    const xAt = (i) => padL + inset + (i * (plotW - inset * 2)) / Math.max(1, values.length - 1);
    const yAt = (v) => padT + plotH - ((v - minV) / (maxV - minV || 1)) * plotH;

    // Grid
    ctx.strokeStyle = pal.grid;
    ctx.lineWidth = 1;
    ctx.fillStyle = pal.text;
    ctx.font = "11px sans-serif";
    ctx.textAlign = "right";
    for (let k = 0; k <= 3; k++) {
      const v = minV + ((maxV - minV) * k) / 3;
      const y = Math.round(yAt(v)) + 0.5;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(width - padR, y); ctx.stroke();
      ctx.fillText(v.toFixed(1) + unit, padL - 5, y + 3);
    }

    const lineColor = isWarning ? pal.warn : pal.pass;
    // Area fill
    ctx.fillStyle = isWarning ? "rgba(220, 38, 38, 0.10)" : "rgba(5, 150, 105, 0.10)";
    ctx.beginPath();
    values.forEach((v, i) => {
      const x = xAt(i), y = yAt(v);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.lineTo(xAt(values.length - 1), padT + plotH);
    ctx.lineTo(xAt(0), padT + plotH);
    ctx.closePath();
    ctx.fill();

    // Line & points
    ctx.strokeStyle = lineColor;
    ctx.lineWidth = 2;
    ctx.beginPath();
    values.forEach((v, i) => {
      const x = xAt(i), y = yAt(v);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();

    ctx.textAlign = "center";
    values.forEach((v, i) => {
      const x = xAt(i), y = yAt(v);
      ctx.fillStyle = lineColor;
      ctx.beginPath(); ctx.arc(x, y, 3.2, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = pal.ink;
      ctx.fillText(v.toFixed(1), x, y - 7);
      ctx.fillStyle = pal.text;
      ctx.fillText(quarters[i].slice(2), x, height - 7);
    });
  }

  /** Dual-series Inventory (bars) + DIO (line) */
  function renderInvDioChart(canvas, quarters, invM, dio, isWarning, themeOverride) {
    const pal = getPalette(themeOverride);
    const { ctx, width, height } = setupCanvas(canvas, 165);
    const padL = 46, padR = 40, padT = 18, padB = 26;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, width, height);

    const n = quarters.length;
    const step = plotW / n;
    const barW = Math.max(12, step * 0.44);
    const xAt = (i) => padL + i * step + step / 2;

    const invMax = Math.max(...invM, 1) * 1.18;
    const dioMin = Math.min(...dio) * 0.8;
    const dioMax = Math.max(...dio, 1) * 1.15;
    const yInv = (v) => padT + plotH - (v / invMax) * plotH;
    const yDio = (v) => padT + plotH - ((v - dioMin) / (dioMax - dioMin || 1)) * plotH;

    // Grid
    ctx.strokeStyle = pal.grid;
    ctx.lineWidth = 1;
    ctx.font = "11px sans-serif";
    for (let k = 0; k <= 3; k++) {
      const y = Math.round(padT + (plotH * k) / 3) + 0.5;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(width - padR, y); ctx.stroke();
    }

    // Bars (Inventory M)
    ctx.fillStyle = isWarning ? "rgba(220, 38, 38, 0.28)" : "rgba(15, 76, 129, 0.25)";
    for (let i = 0; i < n; i++) {
      const x = xAt(i), y = yInv(invM[i]);
      ctx.fillRect(x - barW / 2, y, barW, padT + plotH - y);
    }

    // Line (DIO days)
    const lineCol = isWarning ? pal.warn : pal.ma60;
    ctx.strokeStyle = lineCol;
    ctx.lineWidth = 2;
    ctx.beginPath();
    dio.forEach((v, i) => {
      const x = xAt(i), y = yDio(v);
      if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
    });
    ctx.stroke();

    ctx.textAlign = "center";
    dio.forEach((v, i) => {
      const x = xAt(i), y = yDio(v);
      ctx.fillStyle = lineCol;
      ctx.beginPath(); ctx.arc(x, y, 3, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = pal.text;
      ctx.fillText(quarters[i].slice(2), x, height - 7);
    });

    // Axis labels
    ctx.fillStyle = pal.text;
    ctx.textAlign = "right";
    ctx.fillText(Math.round(invMax).toLocaleString(), padL - 5, padT + 6);
    ctx.fillText("0", padL - 5, padT + plotH + 3);
    ctx.textAlign = "left";
    ctx.fillStyle = lineCol;
    ctx.fillText(Math.round(dioMax) + "天", width - padR + 4, padT + 6);
    ctx.fillText(Math.round(dioMin) + "天", width - padR + 4, padT + plotH + 3);
  }

  /** 8-Quarter EPS bar chart highlighting YoY pass on last 4 quarters */
  function renderEpsChart(canvas, quarters, epsVals, last4Details, themeOverride) {
    const pal = getPalette(themeOverride);
    const { ctx, width, height } = setupCanvas(canvas, 165);
    const padL = 42, padR = 14, padT = 18, padB = 26;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, width, height);

    const n = quarters.length;
    const step = plotW / n;
    const barW = Math.max(12, step * 0.52);
    const xAt = (i) => padL + i * step + step / 2;

    const minV = Math.min(0, ...epsVals) * 1.15;
    const maxV = Math.max(0.5, ...epsVals) * 1.18;
    const yAt = (v) => padT + plotH - ((v - minV) / (maxV - minV || 1)) * plotH;
    const y0 = yAt(0);

    ctx.strokeStyle = pal.grid;
    ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(padL, y0); ctx.lineTo(width - padR, y0); ctx.stroke();

    ctx.font = "11px sans-serif";
    ctx.textAlign = "center";
    for (let i = 0; i < n; i++) {
      const v = epsVals[i];
      const x = xAt(i), y = yAt(v);
      let col = "rgba(100, 116, 139, 0.35)";
      if (i >= 4) {
        const det = last4Details[i - 4];
        col = det && det.pass ? pal.pass : pal.warn;
      }
      ctx.fillStyle = col;
      ctx.fillRect(x - barW / 2, Math.min(y, y0), barW, Math.max(2, Math.abs(y - y0)));
      ctx.fillStyle = pal.ink;
      ctx.fillText(v.toFixed(1), x, v >= 0 ? y - 5 : y + 12);
      ctx.fillStyle = pal.text;
      ctx.fillText(quarters[i].slice(2), x, height - 7);
    }

    ctx.fillStyle = pal.text;
    ctx.textAlign = "right";
    ctx.fillText(maxV.toFixed(1), padL - 5, padT + 6);
    ctx.fillText("0", padL - 5, y0 + 3);
  }

  /** 8-Quarter DuPont 3-factor multi-line chart */
  function renderDupontChart(canvas, dupont8q, themeOverride) {
    const pal = getPalette(themeOverride);
    const { ctx, width, height } = setupCanvas(canvas, 165);
    const padL = 42, padR = 40, padT = 22, padB = 26;
    const plotW = width - padL - padR;
    const plotH = height - padT - padB;

    ctx.fillStyle = pal.bg;
    ctx.fillRect(0, 0, width, height);

    const n = dupont8q.length;
    const xAt = (i) => padL + (i * plotW) / Math.max(1, n - 1);

    const nms = dupont8q.map((d) => d.net_margin || 0);
    const ats = dupont8q.map((d) => d.asset_turnover || 0);
    const levs = dupont8q.map((d) => d.leverage || 0);

    const nmMin = Math.min(0, ...nms) - 2;
    const nmMax = Math.max(10, ...nms) * 1.15;
    const mulMax = Math.max(2.5, ...ats, ...levs) * 1.15;

    const yNm = (v) => padT + plotH - ((v - nmMin) / (nmMax - nmMin || 1)) * plotH;
    const yMul = (v) => padT + plotH - (v / mulMax) * plotH;

    // Legend
    ctx.font = "11px sans-serif";
    ctx.textAlign = "left";
    ctx.fillStyle = pal.pass; ctx.fillText("● 淨利率%(左)", padL, 12);
    ctx.fillStyle = pal.ma120; ctx.fillText("● 週轉率倍(右)", padL + 88, 12);
    ctx.fillStyle = pal.warn; ctx.fillText("● 槓桿率倍(右)", padL + 178, 12);

    ctx.strokeStyle = pal.grid;
    ctx.lineWidth = 1;
    for (let k = 0; k <= 3; k++) {
      const y = Math.round(padT + (plotH * k) / 3) + 0.5;
      ctx.beginPath(); ctx.moveTo(padL, y); ctx.lineTo(width - padR, y); ctx.stroke();
    }

    function line(arr, yFn, col) {
      ctx.strokeStyle = col;
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      arr.forEach((v, i) => {
        const x = xAt(i), y = yFn(v);
        if (i === 0) ctx.moveTo(x, y); else ctx.lineTo(x, y);
      });
      ctx.stroke();
    }

    line(nms, yNm, pal.pass);
    line(ats, yMul, pal.ma120);
    line(levs, yMul, pal.warn);

    ctx.fillStyle = pal.text;
    ctx.textAlign = "center";
    dupont8q.forEach((d, i) => ctx.fillText(d.quarter.slice(2), xAt(i), height - 7));
    ctx.textAlign = "right";
    ctx.fillText(nmMax.toFixed(0) + "%", padL - 4, padT + 6);
    ctx.fillText(nmMin.toFixed(0) + "%", padL - 4, padT + plotH + 3);
    ctx.textAlign = "left";
    ctx.fillText(mulMax.toFixed(1) + "x", width - padR + 4, padT + 6);
    ctx.fillText("0x", width - padR + 4, padT + plotH + 3);
  }

  global.TWCharts = {
    renderKlineChart,
    renderLineTrend,
    renderInvDioChart,
    renderEpsChart,
    renderDupontChart,
  };
})(window);
