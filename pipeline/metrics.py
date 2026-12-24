"""Core 8-category fundamental, technical, and 12-pattern volume-price engine."""

from __future__ import annotations

import math
from statistics import mean
from typing import Any, Dict, List, Optional, Tuple

from .schema import CompanyInfo, DailyBar, QuarterlyFinancial


def _safe_div(num: float, den: float) -> Optional[float]:
    if den is None or den == 0 or math.isnan(den):
        return None
    return num / den


def _round(val: Optional[float], digits: int = 2) -> Optional[float]:
    if val is None or math.isnan(val) or math.isinf(val):
        return None
    return round(val, digits)


def _ols_slope(values: List[float]) -> float:
    """Ordinary least squares slope over x = 0, 1, ..., n-1."""
    n = len(values)
    if n < 2:
        return 0.0
    x_mean = (n - 1) / 2.0
    y_mean = sum(values) / n
    num = sum((i - x_mean) * (y - y_mean) for i, y in enumerate(values))
    den = sum((i - x_mean) ** 2 for i in range(n))
    return num / den if den > 0 else 0.0


def _percentile_rank(series: List[float], value: float) -> float:
    """Return percentile rank in [0.0, 1.0] of value within series."""
    if not series:
        return 0.5
    less = sum(1 for x in series if x < value)
    equal = sum(1 for x in series if x == value)
    return (less + 0.5 * equal) / len(series)


def _quantile(series: List[float], q: float) -> float:
    """Return linear-interpolated quantile q in [0, 1]."""
    if not series:
        return 0.0
    s = sorted(series)
    pos = (len(s) - 1) * max(0.0, min(1.0, q))
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _ema(values: List[float], period: int) -> List[float]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1.0 - k))
    return out


def _sma_series(values: List[float], period: int) -> List[Optional[float]]:
    out: List[Optional[float]] = []
    running = 0.0
    for i, v in enumerate(values):
        running += v
        if i >= period:
            running -= values[i - period]
        if i >= period - 1:
            out.append(running / period)
        else:
            out.append(None)
    return out


def compute_macd(closes: List[float], fast: int = 12, slow: int = 26, signal: int = 9) -> Tuple[List[float], List[float], List[float]]:
    """Compute standard MACD(12, 26, 9): DIF, Signal(MACD), OSC(Histogram)."""
    ema_fast = _ema(closes, fast)
    ema_slow = _ema(closes, slow)
    dif = [f - s for f, s in zip(ema_fast, ema_slow)]
    sig = _ema(dif, signal)
    osc = [d - s for d, s in zip(dif, sig)]
    return dif, sig, osc


def _find_swing_extrema(values: List[float], mode: str, window: int = 3) -> List[Tuple[int, float]]:
    """Find local swing highs or lows within values."""
    n = len(values)
    extrema: List[Tuple[int, float]] = []
    for i in range(window, n - window):
        seg = values[i - window : i + window + 1]
        if mode == "high" and values[i] == max(seg):
            extrema.append((i, values[i]))
        elif mode == "low" and values[i] == min(seg):
            extrema.append((i, values[i]))
    # Also consider the last 2 bars as potential active extreme
    if n >= window + 2:
        tail_idx = n - 1
        if mode == "high" and values[tail_idx] >= max(values[n - window - 1 :]):
            if not extrema or tail_idx - extrema[-1][0] >= window:
                extrema.append((tail_idx, values[tail_idx]))
        elif mode == "low" and values[tail_idx] <= min(values[n - window - 1 :]):
            if not extrema or tail_idx - extrema[-1][0] >= window:
                extrema.append((tail_idx, values[tail_idx]))
    return extrema


def evaluate_volume_price_patterns(bars: List[DailyBar]) -> Dict[str, Any]:
    """Evaluate all 12 volume-price relationship patterns on daily bars (240-day reference)."""
    n = len(bars)
    if n < 130:
        return {
            "tags": [],
            "bullish_pass": False,
            "price_pctile_240": None,
            "vol_pctile_240": None,
            "price_7d_ret": None,
            "vol_change_ratio": None,
            "signal_markers": [],
        }

    closes = [b.close for b in bars]
    vols = [float(b.volume) for b in bars]
    dates = [b.date for b in bars]

    ref_window = min(240, n)
    closes_240 = closes[-ref_window:]
    vols_240 = vols[-ref_window:]

    price_pctile = _percentile_rank(closes_240, closes[-1])
    vol_5d = mean(vols[-5:])
    vol_prev_20d = mean(vols[-25:-5]) if n >= 25 else mean(vols[-20:])
    vol_pctile = _percentile_rank(vols_240, vol_5d)

    is_high_zone = price_pctile >= 0.85
    is_low_zone = price_pctile <= 0.15

    vol_change = (vol_5d - vol_prev_20d) / vol_prev_20d if vol_prev_20d > 0 else 0.0
    price_7d_ret = (closes[-1] - closes[-8]) / closes[-8] if closes[-8] > 0 else 0.0

    if vol_change > 0.15:
        vol_state = "up"
    elif vol_change < -0.15:
        vol_state = "down"
    else:
        vol_state = "flat"

    if price_7d_ret > 0.02:
        price_state = "up"
    elif price_7d_ret < -0.02:
        price_state = "down"
    else:
        price_state = "flat"

    tags: List[Dict[str, Any]] = []
    signal_markers: List[Dict[str, Any]] = []

    def add_tag(code: str, label: str, sentiment: str, priority: int, desc: str) -> None:
        tags.append(
            {
                "code": code,
                "label": label,
                "sentiment": sentiment,  # bullish | bearish | caution | neutral
                "priority": priority,
                "desc": desc,
            }
        )

    # --- Patterns 1 ~ 8 (Base state over recent 5~10 day swing) ---
    if vol_state == "up" and price_state == "up":
        if vol_change <= 1.25 and price_7d_ret <= 0.14:
            add_tag("1", "1. 量增(緩)+價漲(緩)", "bullish", 10, "溫和買盤進駐，價量配合健康")
        else:
            add_tag("1", "1. 量增+價漲(急)", "bullish", 10, "放量急漲，買盤強勁但須留意短線乖離")
    elif vol_state == "up" and price_state == "flat":
        add_tag("2", "2. 量增+價平", "bearish", 8, "股價頂部警報：放量滯漲，有人偷賣出貨")
    elif vol_state == "up" and price_state == "down":
        if is_high_zone:
            add_tag("3-1", "3-1. 量增+價跌(高位)", "bearish", 6, "高位爆量下跌：主力出貨警報")
        elif is_low_zone:
            add_tag("3-2", "3-2. 量增+價跌(低位)", "neutral", 11, "低位放量下殺：最後一批恐慌盤賣出，但不一定是最低點")
        else:
            add_tag("3-1", "3-1. 量增+價跌(高/中位)", "bearish", 8, "放量下跌：賣壓沉重需避開")
    elif vol_state == "flat" and price_state == "up":
        if is_high_zone:
            add_tag("4", "4. 量平+價漲(高位注意)", "caution", 12, "已漲一段但無量續漲，留意上攻動能不足")
        else:
            add_tag("4", "4. 量平+價漲", "neutral", 12, "上漲趨勢中休息路段，需持續觀察後續量能")
    elif vol_state == "flat" and price_state == "down":
        add_tag("5", "5. 量平+價跌(陰跌)", "bearish", 7, "陰跌格局：下跌趨勢未完，不可接飛刀")
    elif vol_state == "down" and price_state == "up":
        add_tag("6", "6. 量縮+價漲", "bearish", 7, "不健康上漲：買盤不足，高位隨時可能反轉")
    elif vol_state == "down" and price_state == "flat":
        add_tag("7", "7. 量縮+價平", "neutral", 13, "多空觀望，等待明確方向與量能表態再決定")
    elif vol_state == "down" and price_state == "down":
        add_tag("8", "8. 量縮+價跌", "caution", 11, "下跌未止但可能接近賣無可賣，須待放量突破確認底部")

    # --- Pattern 9: 天量 + 天價 (genuine climax volume spike at 240-day high) ---
    vol_q95 = _quantile(vols_240, 0.95)
    if price_pctile >= 0.94 and max(vols[-5:]) >= vol_q95 and max(vols[-5:]) >= vol_prev_20d * 2.0:
        add_tag("9", "9. 天量+天價", "bearish", 2, "近一年極高價量區爆出天量（≥20日均量2倍），典型見頂警報訊號")
        signal_markers.append({"date": dates[-1], "label": "天量天價", "sentiment": "bearish"})

    # --- Pattern 10: 地量 + 地價 ---
    vol_q12 = _quantile(vols_240, 0.12)
    if price_pctile <= 0.12 and vol_5d <= vol_q12:
        add_tag("10", "10. 地量+地價", "neutral", 4, "賣無可賣之底部必要條件，須搭配第 12 項放量突破確認")
        signal_markers.append({"date": dates[-1], "label": "地量地價", "sentiment": "neutral"})

    # --- Pattern 11: 量價背離 (頂背離 / 底背離) ---
    lookback_div = min(65, n)
    c_div = closes[-lookback_div:]
    v_div = vols[-lookback_div:]
    d_div = dates[-lookback_div:]

    def local_vol_avg(idx: int) -> float:
        lo = max(0, idx - 2)
        hi = min(len(v_div), idx + 3)
        return mean(v_div[lo:hi])

    highs = _find_swing_extrema(c_div, "high", window=3)
    if len(highs) >= 2:
        # Compare latest high near end with an earlier distinct high
        h2_idx, h2_val = highs[-1]
        if h2_idx >= lookback_div - 14:
            for h1_idx, h1_val in reversed(highs[:-1]):
                if h2_idx - h1_idx >= 8:
                    v1 = local_vol_avg(h1_idx)
                    v2 = local_vol_avg(h2_idx)
                    if h2_val > h1_val * 1.015 and v1 > 0 and v2 < v1 * 0.80:
                        add_tag("11-1", "11-1. 量價頂背離", "bearish", 3, "股價創波段新高但量能遞減，動能不足易反轉")
                        signal_markers.append({"date": d_div[h2_idx], "label": "頂背離", "sentiment": "bearish"})
                    break

    lows = _find_swing_extrema(c_div, "low", window=3)
    if len(lows) >= 2:
        l2_idx, l2_val = lows[-1]
        if l2_idx >= lookback_div - 14:
            for l1_idx, l1_val in reversed(lows[:-1]):
                if l2_idx - l1_idx >= 8:
                    v1 = local_vol_avg(l1_idx)
                    v2 = local_vol_avg(l2_idx)
                    if l2_val < l1_val * 0.985 and v1 > 0 and v2 < v1 * 0.80:
                        add_tag("11-2", "11-2. 量價底背離", "bullish", 4, "股價創新低但成交量遞減，空方力竭可能接近底部")
                        signal_markers.append({"date": d_div[l2_idx], "label": "底背離", "sentiment": "bullish"})
                    break

    # --- Pattern 12: 放量突破長期壓制均線 (60MA 季線 / 120MA 半年線) + 真/假突破 ---
    ma60 = _sma_series(closes, 60)
    ma120 = _sma_series(closes, 120)
    vma20 = _sma_series(vols, 20)

    breakout_found = False
    for ma_name, ma_series in (("60MA季線", ma60), ("120MA半年線", ma120)):
        if breakout_found:
            break
        # Check breakout occurring 3~10 trading days ago (so pullback can be verified)
        start_b = max(125, n - 11)
        end_b = n - 3
        for b in range(end_b, start_b - 1, -1):
            ma_b = ma_series[b]
            ma_prev = ma_series[b - 1]
            v_ref = vma20[b - 1]
            if ma_b is None or ma_prev is None or v_ref is None or v_ref <= 0:
                continue
            # Suppressed below MA before breakout (at least 7 of prior 10 days below MA)
            prior_below = sum(
                1 for t in range(b - 10, b) if ma_series[t] is not None and closes[t] <= ma_series[t] * 1.005
            )
            is_cross_up = closes[b - 1] <= ma_prev * 1.005 and closes[b] > ma_b
            is_volume_surge = vols[b] >= v_ref * 1.5
            if prior_below >= 7 and is_cross_up and is_volume_surge:
                post_closes = closes[b + 1 :]
                post_mas = [ma_series[t] for t in range(b + 1, n)]
                post_vols = vols[b + 1 :]
                held_support = all(
                    c >= m * 0.992 for c, m in zip(post_closes, post_mas) if m is not None
                )
                vol_shrunk = mean(post_vols) < vols[b] * 0.85
                if held_support and vol_shrunk and closes[-1] > (ma_series[-1] or 0):
                    add_tag(
                        "12-1",
                        f"12-1. 放量真突破({ma_name})",
                        "bullish",
                        1,
                        f"{dates[b]} 放量突破{ma_name}，後續縮量回踩守穩支撐",
                    )
                    signal_markers.append({"date": dates[b], "label": f"真突破({ma_name[:4]})", "sentiment": "bullish"})
                    breakout_found = True
                    break
                elif closes[-1] < (ma_series[-1] or float("inf")):
                    add_tag(
                        "12-2",
                        f"12-2. 放量假突破({ma_name})",
                        "bearish",
                        1,
                        f"{dates[b]} 放量突破{ma_name}後跌回均線下方，誘多警報",
                    )
                    signal_markers.append({"date": dates[b], "label": f"假突破({ma_name[:4]})", "sentiment": "bearish"})
                    breakout_found = True
                    break

    # Sort tags by priority (turnaround/breakout signals 9~12 surfaced first)
    tags.sort(key=lambda t: t["priority"])

    codes = {t["code"] for t in tags}
    bearish_codes = {"2", "3-1", "5", "6", "9", "11-1", "12-2"}
    bullish_codes = {"1", "12-1", "11-2"}
    bullish_pass = bool(codes & bullish_codes) and not bool(codes & bearish_codes)

    return {
        "tags": tags,
        "bullish_pass": bullish_pass,
        "price_pctile_240": _round(price_pctile * 100, 1),
        "vol_pctile_240": _round(vol_pctile * 100, 1),
        "price_7d_ret": _round(price_7d_ret * 100, 2),
        "vol_change_ratio": _round(vol_change * 100, 1),
        "signal_markers": signal_markers,
    }


def compute_stock_metrics(
    company: CompanyInfo,
    financials: List[QuarterlyFinancial],
    bars: List[DailyBar],
) -> Dict[str, Any]:
    """Compute all 8 categories of metrics for a TWSE listed company.

    Gracefully supports quote-only or partial-history companies so all ~1,000
    TWSE listed stocks are always included while full 8Q/260D history syncs.
    """
    qs = sorted(financials, key=lambda q: q.quarter)
    bs = sorted(bars, key=lambda b: b.date)

    has_fin = len(qs) >= 8
    has_tech = len(bs) >= 130
    has_quote = len(bs) >= 1

    if has_fin and has_tech:
        sync_status = "full"
    elif has_fin or has_tech:
        sync_status = "partial"
    elif has_quote:
        sync_status = "quote_only"
    else:
        sync_status = "listed_only"

    # Latest market quote
    if has_quote:
        latest_bar = bs[-1]
        trade_date = latest_bar.date
        close_val = latest_bar.close
        volume_lots = int(latest_bar.volume // 1000)
        if len(bs) >= 2:
            prev_close = bs[-2].close
            change = latest_bar.close - prev_close
            change_pct = (change / prev_close * 100.0) if prev_close > 0 else 0.0
        else:
            change = latest_bar.close - latest_bar.open
            change_pct = (change / latest_bar.open * 100.0) if latest_bar.open > 0 else 0.0
    else:
        latest_bar = None
        trade_date = ""
        close_val = None
        volume_lots = 0
        change = None
        change_pct = None

    # ============================================================
    # Categories 1 ~ 5: Fundamentals (when >= 8 quarters available)
    # ============================================================
    eps_ttm: Optional[float] = None
    if has_fin:
        last8 = qs[-8:]
        last4 = qs[-4:]
        q_last = qs[-1]
        latest_quarter = q_last.quarter

        # Category 1: Cash Flow Statement Quality
        ocf_ttm = sum(q.operating_cf for q in last4)
        icf_ttm = sum(q.investing_cf for q in last4)
        fcf_fin_ttm = sum(q.financing_cf for q in last4)
        capex_ttm = sum(abs(q.capex) for q in last4)
        div_inv_ttm = sum(q.dividends_received_investing for q in last4)
        net_income_ttm = sum(q.net_income for q in last4)
        rev_ttm = sum(q.revenue for q in last4)
        cogs_ttm = sum(q.cogs for q in last4)

        adj_fcf_ttm = ocf_ttm - capex_ttm + div_inv_ttm
        ocf_to_ni = _safe_div(ocf_ttm, net_income_ttm) if net_income_ttm > 0 else None
        fcf_to_ni = _safe_div(adj_fcf_ttm, net_income_ttm) if net_income_ttm > 0 else None

        ar_rev_series = [(_safe_div(q.accounts_receivable, q.revenue) or 0.0) for q in last8]
        ar_slope = _ols_slope(ar_rev_series)
        ar_first4 = mean(ar_rev_series[:4])
        ar_last4 = mean(ar_rev_series[4:])
        ar_consec_up = ar_rev_series[-1] > ar_rev_series[-2] > ar_rev_series[-3] > ar_rev_series[-4]
        ar_trend_warning = (ar_slope > 0.008 and ar_last4 > ar_first4 * 1.06) or ar_consec_up

        cf_structure_pass = ocf_ttm > 0 and icf_ttm < 0 and fcf_fin_ttm < 0
        ocf_to_ni_pass = (ocf_to_ni is not None) and (ocf_to_ni > 1.0)
        fcf_to_ni_pass = (fcf_to_ni is not None) and (fcf_to_ni >= 0.50)
        ar_trend_pass = not ar_trend_warning

        cat1_pass = None if company.is_financial else (ocf_to_ni_pass and ar_trend_pass and cf_structure_pass and fcf_to_ni_pass)
        cat1_sub_pass = (
            None
            if company.is_financial
            else sum([ocf_to_ni_pass, ar_trend_pass, cf_structure_pass, fcf_to_ni_pass])
        )
        cat1_obj = {
            "pass": cat1_pass,
            "sub_pass": cat1_sub_pass,
            "ocf_ttm_m": _round(ocf_ttm / 1000.0, 1),
            "icf_ttm_m": _round(icf_ttm / 1000.0, 1),
            "fcf_fin_ttm_m": _round(fcf_fin_ttm / 1000.0, 1),
            "capex_ttm_m": _round(capex_ttm / 1000.0, 1),
            "div_inv_ttm_m": _round(div_inv_ttm / 1000.0, 1),
            "adj_fcf_ttm_m": _round(adj_fcf_ttm / 1000.0, 1),
            "net_income_ttm_m": _round(net_income_ttm / 1000.0, 1),
            "ocf_to_ni": _round(ocf_to_ni, 2),
            "ocf_to_ni_pass": ocf_to_ni_pass,
            "fcf_to_ni_pct": _round(fcf_to_ni * 100, 1) if fcf_to_ni is not None else None,
            "fcf_to_ni_pass": fcf_to_ni_pass,
            "cf_structure_pass": cf_structure_pass,
            "ar_rev_latest_pct": _round(ar_rev_series[-1] * 100, 1),
            "ar_trend_warning": ar_trend_warning,
            "ar_trend_pass": ar_trend_pass,
        }

        # Category 2: DuPont ROE Analysis (TTM)
        avg_assets = mean([q.total_assets for q in last4])
        avg_equity = mean([q.total_equity for q in last4])

        net_margin = _safe_div(net_income_ttm, rev_ttm) or 0.0
        asset_turnover = _safe_div(rev_ttm, avg_assets) or 0.0
        equity_multiplier = _safe_div(avg_assets, avg_equity) or 0.0
        roe = net_margin * asset_turnover * equity_multiplier

        if company.is_financial:
            dupont_driver = "金融業高槓桿特性"
        elif equity_multiplier >= 2.5:
            dupont_driver = "槓桿驅動(留意利息風險)"
        elif net_margin >= 0.15:
            dupont_driver = "高淨利護城河型"
        elif asset_turnover >= 1.0:
            dupont_driver = "高週轉薄利多銷型"
        else:
            dupont_driver = "均衡型"

        cat2_pass = (roe >= 0.10 and equity_multiplier < 2.5) if not company.is_financial else (roe >= 0.08)
        cat2_obj = {
            "pass": cat2_pass,
            "roe_pct": _round(roe * 100, 2),
            "net_margin_pct": _round(net_margin * 100, 2),
            "asset_turnover": _round(asset_turnover, 2),
            "leverage": _round(equity_multiplier, 2),
            "driver": dupont_driver,
        }

        dupont_8q = []
        for q in last8:
            q_nm = (_safe_div(q.net_income, q.revenue) or 0.0) * 100
            q_at = (_safe_div(q.revenue * 4, q.total_assets) or 0.0)
            q_em = (_safe_div(q.total_assets, q.total_equity) or 0.0)
            q_roe = (q_nm / 100.0) * q_at * q_em * 100
            dupont_8q.append(
                {
                    "quarter": q.quarter,
                    "roe": _round(q_roe, 2),
                    "net_margin": _round(q_nm, 2),
                    "asset_turnover": _round(q_at, 2),
                    "leverage": _round(q_em, 2),
                }
            )

        # Category 3: Balance Sheet Defense
        total_debt_ratio = (_safe_div(q_last.total_liabilities, q_last.total_assets) or 0.0) * 100.0
        good_debt = q_last.contract_liabilities + q_last.accounts_payable
        adj_debt_ratio = (
            max(0.0, q_last.total_liabilities - good_debt) / q_last.total_assets * 100.0
            if q_last.total_assets > 0
            else 0.0
        )
        good_debt_ratio = (_safe_div(good_debt, q_last.total_assets) or 0.0) * 100.0

        inv_series = [q.inventory for q in last8]
        dio_series = [((q.inventory / (q.cogs * 4.0)) * 365.0) if q.cogs > 0 else 0.0 for q in last8]
        avg_inv_4q = mean([q.inventory for q in last4])
        dio_ttm = ((avg_inv_4q / cogs_ttm) * 365.0) if cogs_ttm > 0 else 0.0

        low_inv_industry = (q_last.inventory / q_last.total_assets < 0.01) if q_last.total_assets > 0 else True
        if low_inv_industry or company.is_financial:
            inv_warning = False
        else:
            inv_mean = mean(inv_series) or 1.0
            dio_mean = mean(dio_series) or 1.0
            inv_slope_rel = _ols_slope(inv_series) / inv_mean
            dio_slope_rel = _ols_slope(dio_series) / dio_mean
            inv_rising = inv_slope_rel > 0.025 and mean(inv_series[4:]) > mean(inv_series[:4]) * 1.10
            dio_rising = dio_slope_rel > 0.02 and mean(dio_series[4:]) > mean(dio_series[:4]) * 1.08
            inv_warning = inv_rising and dio_rising

        debt_pass = adj_debt_ratio < 50.0
        inv_pass = not inv_warning
        cat3_pass = None if company.is_financial else (debt_pass and inv_pass)
        cat3_obj = {
            "pass": cat3_pass,
            "total_debt_ratio_pct": _round(total_debt_ratio, 1),
            "adj_debt_ratio_pct": _round(adj_debt_ratio, 1),
            "good_debt_ratio_pct": _round(good_debt_ratio, 1),
            "contract_liab_m": _round(q_last.contract_liabilities / 1000.0, 1),
            "accounts_payable_m": _round(q_last.accounts_payable / 1000.0, 1),
            "debt_pass": debt_pass,
            "inventory_m": _round(q_last.inventory / 1000.0, 1),
            "dio": _round(dio_ttm, 1),
            "low_inv_industry": low_inv_industry,
            "inv_warning": inv_warning,
            "inv_pass": inv_pass,
        }

        # Category 4: Short-Term Solvency
        current_ratio = (_safe_div(q_last.current_assets, q_last.current_liabilities) or 0.0) * 100.0
        current_ratio_pass = current_ratio > 105.0

        short_term_debt = (
            q_last.short_term_borrowings
            + q_last.short_term_notes_payable
            + q_last.current_portion_long_term_debt
        )
        liquid_cash_ar = q_last.cash_and_equivalents + q_last.accounts_receivable
        if short_term_debt <= 0:
            short_debt_coverage = None
            short_debt_pass = True
            no_short_debt = True
        else:
            short_debt_coverage = (liquid_cash_ar / short_term_debt) * 100.0
            short_debt_pass = short_debt_coverage > 100.0
            no_short_debt = False

        cat4_pass = None if company.is_financial else (current_ratio_pass and short_debt_pass)
        cat4_obj = {
            "pass": cat4_pass,
            "current_ratio_pct": _round(current_ratio, 1),
            "current_ratio_pass": current_ratio_pass,
            "short_debt_coverage_pct": _round(short_debt_coverage, 1),
            "no_short_debt": no_short_debt,
            "short_debt_m": _round(short_term_debt / 1000.0, 1),
            "liquid_cash_ar_m": _round(liquid_cash_ar / 1000.0, 1),
            "short_debt_pass": short_debt_pass,
        }

        # Category 5: Recent 4Q EPS Positive & Consecutive YoY Growth
        eps_4q_details = []
        all_eps_pos = True
        all_eps_yoy_pos = True
        for idx in range(4, 8):
            cur_q = last8[idx]
            prev_q = last8[idx - 4]
            is_pos = cur_q.eps > 0
            is_yoy_up = cur_q.eps > prev_q.eps
            yoy_pct = ((cur_q.eps - prev_q.eps) / abs(prev_q.eps) * 100.0) if prev_q.eps != 0 else None
            all_eps_pos = all_eps_pos and is_pos
            all_eps_yoy_pos = all_eps_yoy_pos and is_yoy_up
            eps_4q_details.append(
                {
                    "quarter": cur_q.quarter,
                    "eps": _round(cur_q.eps, 2),
                    "prev_year_eps": _round(prev_q.eps, 2),
                    "yoy_pct": _round(yoy_pct, 1),
                    "pass": is_pos and is_yoy_up,
                }
            )
        eps_ttm = sum(q.eps for q in last4)
        cat5_pass = all_eps_pos and all_eps_yoy_pos
        cat5_obj = {
            "pass": cat5_pass,
            "eps_ttm": _round(eps_ttm, 2),
            "latest_q_eps": _round(q_last.eps, 2),
            "latest_q_yoy_pct": eps_4q_details[-1]["yoy_pct"],
            "quarters": eps_4q_details,
        }

        trend_8q: Optional[Dict[str, Any]] = {
            "quarters": [q.quarter for q in last8],
            "ar_rev_pct": [_round(v * 100, 1) for v in ar_rev_series],
            "inventory_m": [_round(v / 1000.0, 1) for v in inv_series],
            "dio": [_round(v, 1) for v in dio_series],
            "eps": [_round(q.eps, 2) for q in last8],
            "dupont": dupont_8q,
        }
    else:
        latest_quarter = qs[-1].quarter if qs else ""
        cat1_pass = cat2_pass = cat3_pass = cat4_pass = cat5_pass = None
        cat1_obj = {
            "pass": None, "sub_pass": None, "ocf_ttm_m": None, "icf_ttm_m": None,
            "fcf_fin_ttm_m": None, "capex_ttm_m": None, "div_inv_ttm_m": None,
            "adj_fcf_ttm_m": None, "net_income_ttm_m": None, "ocf_to_ni": None,
            "ocf_to_ni_pass": None, "fcf_to_ni_pct": None, "fcf_to_ni_pass": None,
            "cf_structure_pass": None, "ar_rev_latest_pct": None,
            "ar_trend_warning": None, "ar_trend_pass": None,
        }
        cat2_obj = {
            "pass": None, "roe_pct": None, "net_margin_pct": None,
            "asset_turnover": None, "leverage": None, "driver": "財報待同步",
        }
        cat3_obj = {
            "pass": None, "total_debt_ratio_pct": None, "adj_debt_ratio_pct": None,
            "good_debt_ratio_pct": None, "contract_liab_m": None, "accounts_payable_m": None,
            "debt_pass": None, "inventory_m": None, "dio": None,
            "low_inv_industry": None, "inv_warning": None, "inv_pass": None,
        }
        cat4_obj = {
            "pass": None, "current_ratio_pct": None, "current_ratio_pass": None,
            "short_debt_coverage_pct": None, "no_short_debt": False, "short_debt_m": None,
            "liquid_cash_ar_m": None, "short_debt_pass": None,
        }
        cat5_obj = {
            "pass": None, "eps_ttm": None, "latest_q_eps": None,
            "latest_q_yoy_pct": None, "quarters": [],
        }
        trend_8q = None

    # ============================================================
    # Category 6: Valuation (PER / PBR — available from TWSE BWIBBU_ALL!)
    # ============================================================
    per = latest_bar.per if latest_bar else None
    if per is None and latest_bar and eps_ttm is not None and eps_ttm > 0:
        per = latest_bar.close / eps_ttm
    pbr = latest_bar.pbr if latest_bar else None
    if per is not None or pbr is not None:
        cat6_pass: Optional[bool] = (per is not None and 0 < per <= 18.0) and (pbr is not None and 0 < pbr <= 2.0)
    else:
        cat6_pass = None

    # ============================================================
    # Categories 7 & 8: Technical & 12 Volume-Price Patterns (>= 130D)
    # ============================================================
    if has_tech:
        closes = [b.close for b in bs]
        vols = [float(b.volume) for b in bs]

        vol_ma20 = mean(vols[-20:])
        vol_ma60 = mean(vols[-60:])
        vol_ma120 = mean(vols[-120:])
        vol_ma20_6m_ago = mean(vols[-140:-120]) if len(vols) >= 140 else mean(vols[-120:-100])
        vol_6m_growth = ((vol_ma20 - vol_ma20_6m_ago) / vol_ma20_6m_ago) if vol_ma20_6m_ago > 0 else 0.0
        max_day_spike = (max(vols[-20:]) / vol_ma20) if vol_ma20 > 0 else 0.0
        vol_uptrend_pass = (
            (vol_ma20 > vol_ma60 > vol_ma120)
            and (0.20 <= vol_6m_growth <= 2.00)
            and (max_day_spike < 4.5)
        )

        dif_series, sig_series, osc_series = compute_macd(closes, 12, 26, 9)
        dif_latest = dif_series[-1]
        sig_latest = sig_series[-1]
        osc_latest = osc_series[-1]
        macd_above_zero_pass = dif_latest > 0 and sig_latest > 0
        cat7_pass: Optional[bool] = vol_uptrend_pass and macd_above_zero_pass
        cat7_obj = {
            "pass": cat7_pass,
            "vol_ma20_lots": _round(vol_ma20 / 1000.0, 1),
            "vol_ma60_lots": _round(vol_ma60 / 1000.0, 1),
            "vol_ma120_lots": _round(vol_ma120 / 1000.0, 1),
            "vol_6m_growth_pct": _round(vol_6m_growth * 100, 1),
            "vol_uptrend_pass": vol_uptrend_pass,
            "dif": _round(dif_latest, 3),
            "signal": _round(sig_latest, 3),
            "osc": _round(osc_latest, 3),
            "macd_above_zero_pass": macd_above_zero_pass,
        }

        vp = evaluate_volume_price_patterns(bs)
        cat8_pass: Optional[bool] = vp["bullish_pass"]

        ma60_all = _sma_series(closes, 60)
        ma120_all = _sma_series(closes, 120)
        vma20_all = _sma_series(vols, 20)
        vma60_all = _sma_series(vols, 60)
        chart_slice = 120
        daily_chart = []
        start_c = len(bs) - chart_slice
        for i in range(start_c, len(bs)):
            b = bs[i]
            daily_chart.append(
                [
                    b.date,
                    _round(b.open, 2),
                    _round(b.high, 2),
                    _round(b.low, 2),
                    _round(b.close, 2),
                    int(b.volume // 1000),
                    _round(ma60_all[i], 2),
                    _round(ma120_all[i], 2),
                    _round((vma20_all[i] or 0) / 1000.0, 1) if vma20_all[i] is not None else None,
                    _round((vma60_all[i] or 0) / 1000.0, 1) if vma60_all[i] is not None else None,
                    _round(dif_series[i], 3),
                    _round(sig_series[i], 3),
                    _round(osc_series[i], 3),
                ]
            )
    else:
        cat7_pass = None
        cat8_pass = None
        cat7_obj = {
            "pass": None, "vol_ma20_lots": None, "vol_ma60_lots": None,
            "vol_ma120_lots": None, "vol_6m_growth_pct": None, "vol_uptrend_pass": None,
            "dif": None, "signal": None, "osc": None, "macd_above_zero_pass": None,
        }
        vp = {
            "tags": [],
            "bullish_pass": None,
            "price_pctile_240": None,
            "vol_pctile_240": None,
            "price_7d_ret": None,
            "vol_change_ratio": None,
            "signal_markers": [],
        }
        daily_chart = []

    # ============================================================
    # Composite Pass Score (out of evaluated applicable categories)
    # ============================================================
    cat_flags = {
        "cat1": cat1_pass,
        "cat2": cat2_pass,
        "cat3": cat3_pass,
        "cat4": cat4_pass,
        "cat5": cat5_pass,
        "cat6": cat6_pass,
        "cat7": cat7_pass,
        "cat8": cat8_pass,
    }
    applicable = [v for v in cat_flags.values() if v is not None]
    score = sum(1 for v in applicable if v is True)
    max_score = len(applicable)

    return {
        "stock_id": company.stock_id,
        "name": company.name,
        "industry_code": company.industry_code,
        "industry_name": company.industry_name,
        "is_financial": company.is_financial,
        "is_holding": company.is_holding,
        "sync_status": sync_status,
        "has_fin": has_fin,
        "has_tech": has_tech,
        "latest_quarter": latest_quarter,
        "trade_date": trade_date,
        "close": _round(close_val, 2),
        "change": _round(change, 2),
        "change_pct": _round(change_pct, 2),
        "volume_lots": volume_lots,
        "score": score,
        "max_score": max_score,
        "cat_pass": cat_flags,
        "cat1": cat1_obj,
        "cat2": cat2_obj,
        "cat3": cat3_obj,
        "cat4": cat4_obj,
        "cat5": cat5_obj,
        "cat6": {
            "pass": cat6_pass,
            "per": _round(per, 2),
            "pbr": _round(pbr, 2),
        },
        "cat7": cat7_obj,
        "cat8": vp,
        "trend_8q": trend_8q,
        "daily_chart": daily_chart,
    }
