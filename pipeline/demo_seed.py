"""Deterministic generator for 60 representative TWSE listed companies.

Produces realistic 8-quarter financial statements and 260-day OHLCV time series
spanning all major Taiwan industries, holding companies, financial stocks, and
all 12 volume-price relationship patterns so the calculation engine and UI can
be fully verified even in offline/sandboxed environments.
"""

from __future__ import annotations

import math
import random
import sqlite3
from datetime import date, timedelta
from typing import Dict, List, Tuple

from .fetcher import upsert_company, upsert_daily_bar, upsert_quarterly
from .schema import CompanyInfo, DailyBar, QuarterlyFinancial

QUARTERS = [
    "2024Q4", "2025Q1", "2025Q2", "2025Q3",
    "2025Q4", "2026Q1", "2026Q2", "2026Q3",
]

# (stock_id, name, ind_code, ind_name, is_fin, is_hold, base_price, base_vol_lots, fin_profile, tech_profile)
TWSE_UNIVERSE: List[Tuple[str, str, str, str, bool, bool, float, int, str, str]] = [
    # --- High-quality moat & AI/Semi leaders ---
    ("2330", "台積電", "24", "半導體業", False, False, 1085.0, 32000, "moat_champion", "gentle_bull"),
    ("2454", "聯發科", "24", "半導體業", False, False, 1340.0, 6800, "moat_champion", "true_breakout"),
    ("2308", "台達電", "28", "電子零組件業", False, False, 412.0, 7400, "moat_champion", "gentle_bull"),
    ("2345", "智邦", "27", "通信網路業", False, False, 658.0, 4200, "moat_champion", "gentle_bull"),
    ("2059", "川湖", "28", "電子零組件業", False, False, 1480.0, 1200, "moat_champion", "true_breakout"),
    ("3034", "聯詠", "24", "半導體業", False, False, 525.0, 3900, "value_moat", "true_breakout"),
    ("2379", "瑞昱", "24", "半導體業", False, False, 518.0, 2900, "value_moat", "gentle_bull"),
    ("2395", "研華", "25", "電腦及週邊設備業", False, False, 348.0, 1650, "value_moat", "flat_vol_up"),
    ("3008", "大立光", "26", "光電業", False, False, 2520.0, 580, "value_moat", "shrink_vol_flat"),
    ("6669", "緯穎", "25", "電腦及週邊設備業", False, False, 2180.0, 1400, "high_turnover", "climax_top"),

    # --- Holding companies (testing Adjusted FCF + Investing Dividends!) ---
    ("3711", "日月光投控", "24", "半導體業", False, True, 162.5, 16500, "holding_champion", "gentle_bull"),
    ("3702", "大聯大", "29", "電子通路業", False, True, 76.8, 7200, "holding_turnover", "true_breakout"),
    ("3706", "神達", "25", "電腦及週邊設備業", False, True, 68.4, 24000, "holding_champion", "top_divergence"),
    ("3714", "富采", "26", "光電業", False, True, 44.2, 4800, "weak_turnaround", "bottom_divergence"),

    # --- High-turnover / Good-debt champions ---
    ("2317", "鴻海", "31", "其他電子業", False, False, 198.5, 58000, "high_turnover_good_debt", "gentle_bull"),
    ("2382", "廣達", "25", "電腦及週邊設備業", False, False, 292.0, 21000, "high_turnover_good_debt", "vol_up_price_flat"),
    ("3231", "緯創", "25", "電腦及週邊設備業", False, False, 114.5, 34000, "high_turnover", "false_breakout"),
    ("2357", "華碩", "25", "電腦及週邊設備業", False, False, 612.0, 3100, "high_turnover_good_debt", "true_breakout"),
    ("2376", "技嘉", "25", "電腦及週邊設備業", False, False, 278.0, 6500, "high_turnover", "shrink_vol_up"),
    ("2377", "微星", "25", "電腦及週邊設備業", False, False, 179.0, 4200, "value_moat", "gentle_bull"),
    ("2301", "光寶科", "25", "電腦及週邊設備業", False, False, 104.5, 9800, "value_moat", "true_breakout"),
    ("2356", "英業達", "25", "電腦及週邊設備業", False, False, 49.6, 18500, "high_turnover", "flat_vol_down"),
    ("4938", "和碩", "25", "電腦及週邊設備業", False, False, 96.4, 7100, "high_turnover_good_debt", "shrink_vol_flat"),
    ("2353", "宏碁", "25", "電腦及週邊設備業", False, False, 41.2, 19200, "ar_warning", "flat_vol_down"),

    # --- Components / PCB / Thermal / Heavy Electric ---
    ("2383", "台光電", "28", "電子零組件業", False, False, 535.0, 3600, "moat_champion", "gentle_bull"),
    ("3017", "奇鋐", "25", "電腦及週邊設備業", False, False, 645.0, 5200, "moat_champion", "high_vol_drop"),
    ("3037", "欣興", "28", "電子零組件業", False, False, 152.0, 14200, "inv_warning", "low_vol_drop"),
    ("2327", "國巨", "28", "電子零組件業", False, False, 548.0, 2600, "value_moat", "true_breakout"),
    ("1519", "華城", "05", "電機機械", False, False, 588.0, 3800, "moat_champion", "climax_top"),
    ("1513", "中興電", "05", "電機機械", False, False, 166.5, 8400, "high_turnover_good_debt", "gentle_bull"),
    ("1504", "東元", "05", "電機機械", False, False, 53.8, 9200, "value_moat", "flat_vol_up"),
    ("2303", "聯電", "24", "半導體業", False, False, 46.5, 48000, "value_moat", "floor_vol_price"),

    # --- Telecom / Consumer / Retail (Low inventory & strong FCF) ---
    ("2412", "中華電", "27", "通信網路業", False, False, 124.5, 6200, "low_inv_cashcow", "flat_vol_up"),
    ("3045", "台灣大", "27", "通信網路業", False, False, 113.0, 4400, "low_inv_cashcow", "shrink_vol_flat"),
    ("4904", "遠傳", "27", "通信網路業", False, False, 89.6, 5100, "low_inv_cashcow", "gentle_bull"),
    ("2912", "統一超", "18", "貿易百貨", False, False, 276.0, 1450, "high_turnover_good_debt", "flat_vol_up"),
    ("1216", "統一", "02", "食品工業", False, False, 82.4, 8900, "value_moat", "gentle_bull"),
    ("8454", "富邦媒", "36", "數位雲端", False, False, 392.0, 480, "low_inv_cashcow", "shrink_vol_down"),

    # --- Shipping & Cyclicals ---
    ("2603", "長榮", "15", "航運業", False, False, 218.5, 29000, "value_moat", "gentle_bull"),
    ("2609", "陽明", "15", "航運業", False, False, 74.2, 36000, "value_moat", "vol_up_price_flat"),
    ("2615", "萬海", "15", "航運業", False, False, 86.5, 19500, "high_leverage", "top_divergence"),
    ("2207", "和泰車", "12", "汽車工業", False, False, 632.0, 420, "high_leverage", "shrink_vol_up"),
    ("1476", "儒鴻", "04", "紡織纖維", False, False, 528.0, 780, "moat_champion", "true_breakout"),
    ("1477", "聚陽", "04", "紡織纖維", False, False, 356.0, 1150, "value_moat", "gentle_bull"),
    ("9910", "豐泰", "37", "運動休閒", False, False, 142.0, 960, "inv_warning", "shrink_vol_down"),
    ("9921", "巨大", "37", "運動休閒", False, False, 158.0, 1300, "inv_warning", "bottom_divergence"),
    ("9914", "美利達", "37", "運動休閒", False, False, 169.0, 1100, "ar_warning", "false_breakout"),
    ("1101", "台泥", "01", "水泥工業", False, False, 32.4, 15800, "high_leverage", "floor_vol_price"),
    ("2002", "中鋼", "10", "鋼鐵工業", False, False, 20.6, 28000, "weak_turnaround", "floor_vol_price"),
    ("1301", "台塑", "03", "塑膠工業", False, False, 42.8, 17400, "weak_turnaround", "shrink_vol_down"),
    ("1303", "南亞", "03", "塑膠工業", False, False, 36.2, 16200, "ar_warning", "low_vol_drop"),
    ("1402", "遠東新", "04", "紡織纖維", False, False, 33.9, 8600, "high_leverage", "shrink_vol_flat"),

    # --- Memory / Panel (Inventory & Cash Flow warning archetypes) ---
    ("2408", "南亞科", "24", "半導體業", False, False, 38.5, 22000, "fcf_watered_warning", "flat_vol_down"),
    ("2344", "華邦電", "24", "半導體業", False, False, 18.2, 31000, "inv_warning", "low_vol_drop"),
    ("2409", "友達", "26", "光電業", False, False, 15.8, 42000, "weak_turnaround", "bottom_divergence"),
    ("3481", "群創", "26", "光電業", False, False, 14.9, 51000, "fcf_watered_warning", "false_breakout"),

    # --- Financial & Insurance sector (Auto N/A tagged!) ---
    ("2881", "富邦金", "17", "金融保險業", True, True, 91.8, 22000, "financial_strong", "gentle_bull"),
    ("2882", "國泰金", "17", "金融保險業", True, True, 68.4, 24500, "financial_strong", "true_breakout"),
    ("2891", "中信金", "17", "金融保險業", True, True, 38.9, 39000, "financial_strong", "gentle_bull"),
    ("2884", "玉山金", "17", "金融保險業", True, True, 28.4, 21000, "financial_steady", "flat_vol_up"),

    # --- Engineering / EPC (Real 2026-12-23 public figures anchored from FinLab/WantGoo/Goodinfo/iStock) ---
    ("9933", "中鼎", "20", "其他", False, False, 59.0, 4971, "ctci_real_2026", "ctci_real_2026"),
]


def _trading_dates(n: int = 260, end_date: date = date(2026, 12, 23)) -> List[str]:
    days: List[str] = []
    cur = end_date
    while len(days) < n:
        if cur.weekday() < 5:
            days.append(cur.isoformat())
        cur -= timedelta(days=1)
    days.reverse()
    return days


def _generate_financials(
    stock_id: str,
    profile: str,
    is_financial: bool,
    is_holding: bool,
    rng: random.Random,
) -> List[QuarterlyFinancial]:
    """Generate 8 realistic quarters tailored to each financial archetype."""
    scale = rng.uniform(1.2, 6.5)  # scale factor for revenue size (in 10M TWD -> thousand TWD)
    base_rev = 12_000_000.0 * scale  # thousand TWD

    out: List[QuarterlyFinancial] = []
    for idx, q in enumerate(QUARTERS):
        # Seasonal wave (Q1 soft, Q3/Q4 peak)
        season = [1.06, 0.92, 0.98, 1.04][idx % 4]
        yr_growth = 1.0 if idx < 4 else 1.16

        if profile in ("moat_champion", "value_moat"):
            rev = base_rev * season * (1.0 + 0.03 * idx) * (1.0 if idx < 4 else 1.08)
            margin = rng.uniform(0.20, 0.34) if profile == "moat_champion" else rng.uniform(0.15, 0.22)
            cogs = rev * (1.0 - margin - 0.14)
            ni = rev * margin
            ocf = ni * rng.uniform(1.22, 1.48)
            capex = ocf * rng.uniform(0.18, 0.32)
            icf = -capex * rng.uniform(1.05, 1.25)
            fcf_fin = -ocf * rng.uniform(0.28, 0.45)
            div_inv = 0.0
            total_assets = rev * 4.2
            equity = total_assets * rng.uniform(0.62, 0.74)
            total_liab = total_assets - equity
            contract_liab = total_liab * 0.22
            ap = total_liab * 0.26
            st_borrow = total_liab * 0.06
            st_notes = 0.0
            curr_lt = total_liab * 0.04
            curr_liab = total_liab * 0.58
            cash = curr_liab * rng.uniform(0.95, 1.45)
            ar = rev * rng.uniform(0.32, 0.38) * (1.0 - 0.008 * idx)
            inv = cogs * rng.uniform(0.45, 0.58) * (1.0 - 0.005 * idx)
            curr_assets = cash + ar + inv + curr_liab * 0.20
            eps = (1.6 + 0.12 * idx) * season * (1.0 if idx < 4 else 1.15) * rng.uniform(0.97, 1.03)

        elif profile in ("holding_champion", "holding_turnover"):
            rev = base_rev * season * (1.0 + 0.025 * idx) * (1.0 if idx < 4 else 1.07)
            margin = 0.14 if profile == "holding_champion" else 0.045
            cogs = rev * (1.0 - margin - 0.08)
            ni = rev * margin
            # Operating CF alone is ~1.08x NI, capex is moderate, PLUS substantial investing dividends from subsidiaries!
            ocf = ni * rng.uniform(1.06, 1.20)
            capex = ocf * rng.uniform(0.52, 0.65)
            div_inv = ni * rng.uniform(0.32, 0.48)  # makes Adjusted FCF/NI comfortably > 75%
            icf = -(capex - div_inv * 0.4) - rev * 0.015
            fcf_fin = -ni * rng.uniform(0.35, 0.55)
            total_assets = rev * (3.6 if profile == "holding_champion" else 2.1)
            equity = total_assets * rng.uniform(0.54, 0.64)
            total_liab = total_assets - equity
            contract_liab = total_liab * 0.18
            ap = total_liab * 0.34
            st_borrow = total_liab * 0.09
            st_notes = total_liab * 0.03
            curr_lt = total_liab * 0.05
            curr_liab = total_liab * 0.56
            cash = curr_liab * 0.65
            ar = rev * rng.uniform(0.36, 0.40)
            inv = cogs * 0.40
            curr_assets = cash + ar + inv + curr_liab * 0.25
            eps = (1.35 + 0.09 * idx) * season * (1.0 if idx < 4 else 1.12)

        elif profile in ("high_turnover", "high_turnover_good_debt"):
            rev = base_rev * 1.9 * season * (1.0 + 0.03 * idx) * (1.0 if idx < 4 else 1.08)
            margin = rng.uniform(0.045, 0.075)
            cogs = rev * (1.0 - margin - 0.04)
            ni = rev * margin
            ocf = ni * rng.uniform(1.18, 1.45)
            capex = ocf * rng.uniform(0.22, 0.35)
            icf = -capex * 1.15
            fcf_fin = -ocf * 0.30
            div_inv = 0.0
            total_assets = rev * 2.5  # high asset turnover ~1.6x
            # Total debt ratio looks high (~62%), BUT huge accounts payable + contract liabilities ("good debt") bring adj debt ratio < 30%!
            equity = total_assets * (0.44 if profile == "high_turnover_good_debt" else 0.46)
            total_liab = total_assets - equity
            contract_liab = total_liab * (0.24 if profile == "high_turnover_good_debt" else 0.10)
            ap = total_liab * (0.42 if profile == "high_turnover_good_debt" else 0.30)
            st_borrow = total_liab * 0.08
            st_notes = 0.0
            curr_lt = total_liab * 0.04
            curr_liab = total_liab * 0.76
            cash = curr_liab * 0.52
            ar = rev * 0.34
            inv = cogs * 0.36
            curr_assets = cash + ar + inv + curr_liab * 0.18
            eps = (1.8 + 0.11 * idx) * season * (1.0 if idx < 4 else 1.14)

        elif profile == "low_inv_cashcow":
            rev = base_rev * season * (1.0 + 0.015 * idx) * (1.0 if idx < 4 else 1.04)
            margin = rng.uniform(0.16, 0.21)
            cogs = rev * 0.62
            ni = rev * margin
            ocf = ni * rng.uniform(1.40, 1.75)
            capex = ocf * 0.34
            icf = -capex * 1.05
            fcf_fin = -ocf * 0.50
            div_inv = 0.0
            total_assets = rev * 4.8
            equity = total_assets * 0.72
            total_liab = total_assets - equity
            contract_liab = total_liab * 0.28
            ap = total_liab * 0.20
            st_borrow = 0.0
            st_notes = 0.0
            curr_lt = 0.0
            curr_liab = total_liab * 0.52
            cash = curr_liab * 1.10
            ar = rev * 0.22
            inv = total_assets * 0.004  # < 1% low-inventory service/telecom
            curr_assets = cash + ar + inv + curr_liab * 0.22
            eps = (1.15 + 0.04 * idx) * season * (1.0 if idx < 4 else 1.06)

        elif profile == "high_leverage":
            rev = base_rev * season * (1.0 + 0.01 * idx)
            margin = 0.065
            cogs = rev * 0.82
            ni = rev * margin
            ocf = ni * rng.uniform(0.90, 1.15)
            capex = ocf * 0.55
            icf = -capex * 1.2
            fcf_fin = +ni * 0.45  # still borrowing (financing CF > 0)
            div_inv = 0.0
            total_assets = rev * 4.5
            equity = total_assets * 0.30  # leverage ~3.3x!
            total_liab = total_assets - equity
            contract_liab = total_liab * 0.05
            ap = total_liab * 0.12
            st_borrow = total_liab * 0.24
            st_notes = total_liab * 0.06
            curr_lt = total_liab * 0.10
            curr_liab = total_liab * 0.58
            cash = curr_liab * 0.28
            ar = rev * 0.34
            inv = cogs * 0.48
            curr_assets = cash + ar + inv + curr_liab * 0.10
            eps = (0.95 + 0.02 * idx) * season

        elif profile == "ar_warning":
            rev = base_rev * season * (1.0 + 0.01 * idx)
            margin = 0.09
            cogs = rev * 0.78
            ni = rev * margin
            ocf = ni * rng.uniform(0.65, 0.88)  # cash stuck in AR!
            capex = ocf * 0.42
            icf = -capex * 1.1
            fcf_fin = -ni * 0.20
            div_inv = 0.0
            total_assets = rev * 4.0
            equity = total_assets * 0.56
            total_liab = total_assets - equity
            contract_liab = total_liab * 0.08
            ap = total_liab * 0.22
            st_borrow = total_liab * 0.14
            st_notes = 0.0
            curr_lt = total_liab * 0.06
            curr_liab = total_liab * 0.55
            cash = curr_liab * 0.45
            # AR / Revenue steadily climbing across 8 quarters!
            ar = rev * (0.30 + 0.045 * idx)
            inv = cogs * 0.45
            curr_assets = cash + ar + inv + curr_liab * 0.15
            eps = (0.85 - 0.03 * idx) * season

        elif profile == "inv_warning":
            rev = base_rev * season * (1.0 - 0.01 * idx)
            margin = 0.08
            cogs = rev * 0.79
            ni = rev * margin
            ocf = ni * rng.uniform(0.75, 0.95)
            capex = ocf * 0.45
            icf = -capex * 1.15
            fcf_fin = +ni * 0.15
            div_inv = 0.0
            total_assets = rev * 4.3
            equity = total_assets * 0.55
            total_liab = total_assets - equity
            contract_liab = total_liab * 0.07
            ap = total_liab * 0.20
            st_borrow = total_liab * 0.16
            st_notes = 0.0
            curr_lt = total_liab * 0.08
            curr_liab = total_liab * 0.54
            cash = curr_liab * 0.48
            ar = rev * 0.34
            # Both Inventory total AND DIO rising steadily over 8 quarters!
            inv = cogs * (0.42 + 0.075 * idx)
            curr_assets = cash + ar + inv + curr_liab * 0.14
            eps = max(0.15, (1.10 - 0.07 * idx) * season)

        elif profile == "fcf_watered_warning":
            rev = base_rev * season * (1.0 + 0.01 * idx)
            margin = 0.075
            cogs = rev * 0.80
            ni = rev * margin
            ocf = ni * 0.85
            capex = ocf * 0.72  # FCF / NI ~ 24% (< 50% watered-down alert!)
            icf = -capex * 1.2
            fcf_fin = +ni * 0.40
            div_inv = 0.0
            total_assets = rev * 5.0
            equity = total_assets * 0.52
            total_liab = total_assets - equity
            contract_liab = total_liab * 0.06
            ap = total_liab * 0.18
            st_borrow = total_liab * 0.22
            st_notes = 0.0
            curr_lt = total_liab * 0.12
            curr_liab = total_liab * 0.52
            cash = curr_liab * 0.30
            ar = rev * 0.35
            inv = cogs * 0.55
            curr_assets = cash + ar + inv + curr_liab * 0.08
            eps = (0.45 - 0.02 * idx) * season

        elif profile in ("financial_strong", "financial_steady"):
            rev = base_rev * 1.4 * season * (1.0 + 0.02 * idx) * (1.0 if idx < 4 else 1.09)
            margin = 0.28 if profile == "financial_strong" else 0.22
            cogs = rev * 0.35
            ni = rev * margin
            ocf = ni * 0.7
            capex = ni * 0.08
            icf = -ni * 1.5
            fcf_fin = +ni * 0.9
            div_inv = ni * 0.25 if is_holding else 0.0
            total_assets = rev * 38.0  # banks/insurers naturally have high leverage
            equity = total_assets * 0.09
            total_liab = total_assets - equity
            contract_liab = 0.0
            ap = 0.0
            st_borrow = total_liab * 0.15
            st_notes = 0.0
            curr_lt = 0.0
            curr_liab = total_liab * 0.50
            cash = curr_liab * 0.22
            ar = rev * 0.5
            inv = 0.0
            curr_assets = curr_liab * 0.90
            eps = (1.1 + 0.07 * idx) * season * (1.0 if idx < 4 else 1.12)

        elif profile == "ctci_real_2026":
            # Real 2026 public figures for 9933 中鼎 (in thousand TWD):
            # EPS (WantGoo): 24Q4..26Q3 = [0.62, -1.52, 0.32, 0.85, 2.14, 1.00, 1.70, 2.17] (TTM=7.01 / adj~6.92)
            # Cash Flow (iStock, 億 -> 千元): OCF, ICF, FinCF, Capex, NI
            eps_seq = [0.62, -1.52, 0.32, 0.85, 2.14, 1.00, 1.70, 2.17]
            ocf_seq = [523_000, 3_141_000, -5_124_000, 1_422_000, 10_274_000, 12_412_000, 1_077_000, 1_850_000]
            icf_seq = [210_000, 2_863_000, 2_618_000, -1_515_000, 1_758_000, 698_000, -3_549_000, -1_200_000]
            fcf_seq = [-2_096_000, 783_000, 307_000, -1_472_000, 16_000, -6_876_000, 912_000, -950_000]
            cap_seq = [112_000, 29_000, 2_058_000, 76_000, 109_000, 166_000, 259_000, 180_000]
            ni_seq = [493_000, -1_217_000, 254_000, 759_000, 1_896_000, 892_000, 1_566_000, 2_085_000]
            rev_seq = [28_500_000, 23_100_000, 24_180_000, 21_100_000, 23_449_000, 17_100_000, 20_520_000, 21_854_000]
            rev = float(rev_seq[idx])
            ni = float(ni_seq[idx])
            cogs = rev * 0.866  # 26Q3 gross margin 13.41%
            ocf = float(ocf_seq[idx])
            icf = float(icf_seq[idx])
            fcf_fin = float(fcf_seq[idx])
            capex = float(cap_seq[idx])
            div_inv = 0.0
            total_assets = 96_500_000.0
            equity = 26_190_000.0  # ~9.62億股 * 淨值27.23 = 261.9億
            total_liab = total_assets - equity  # ~72.9% EPC high contract liabilities
            contract_liab = total_liab * 0.38  # EPC engineering advance billings / 合約負債
            ap = total_liab * 0.28  # 應付帳款
            st_borrow = total_liab * 0.07
            st_notes = total_liab * 0.02
            curr_lt = total_liab * 0.04
            curr_liab = total_liab * 0.78
            curr_assets = curr_liab * 1.0931  # WantGoo 26Q2 current ratio = 109.31%
            cash = curr_liab * 0.42
            ar = rev * 0.36
            inv = total_assets * 0.004  # EPC low inventory (WantGoo quick ratio 109.19% vs current 109.31%)
            eps = eps_seq[idx]

        else:  # weak_turnaround
            rev = base_rev * season * (1.0 - 0.015 * idx)
            margin = -0.02 if idx in (2, 4) else 0.03
            cogs = rev * 0.90
            ni = rev * margin
            ocf = rev * 0.04
            capex = rev * 0.05
            icf = -capex
            fcf_fin = +rev * 0.02
            div_inv = 0.0
            total_assets = rev * 4.6
            equity = total_assets * 0.48
            total_liab = total_assets - equity
            contract_liab = total_liab * 0.05
            ap = total_liab * 0.16
            st_borrow = total_liab * 0.24
            st_notes = 0.0
            curr_lt = total_liab * 0.10
            curr_liab = total_liab * 0.50
            cash = curr_liab * 0.34
            ar = rev * 0.38
            inv = cogs * 0.62
            curr_assets = cash + ar + inv + curr_liab * 0.10
            eps = -0.25 if idx in (2, 4) else 0.22 * season

        out.append(
            QuarterlyFinancial(
                stock_id=stock_id,
                quarter=q,
                revenue=round(rev, 1),
                cogs=round(cogs, 1),
                net_income=round(ni, 1),
                eps=round(eps, 2),
                operating_cf=round(ocf, 1),
                investing_cf=round(icf, 1),
                financing_cf=round(fcf_fin, 1),
                capex=round(capex, 1),
                dividends_received_investing=round(div_inv, 1),
                cash_and_equivalents=round(cash, 1),
                accounts_receivable=round(ar, 1),
                inventory=round(inv, 1),
                current_assets=round(curr_assets, 1),
                total_assets=round(total_assets, 1),
                contract_liabilities=round(contract_liab, 1),
                accounts_payable=round(ap, 1),
                short_term_borrowings=round(st_borrow, 1),
                short_term_notes_payable=round(st_notes, 1),
                current_portion_long_term_debt=round(curr_lt, 1),
                current_liabilities=round(curr_liab, 1),
                total_liabilities=round(total_liab, 1),
                total_equity=round(equity, 1),
            )
        )
    return out


def _generate_daily_bars(
    stock_id: str,
    dates: List[str],
    target_price: float,
    base_vol_lots: int,
    tech_profile: str,
    eps_ttm: float,
    bvps: float,
    rng: random.Random,
) -> List[DailyBar]:
    """Generate 260 daily OHLCV bars tailored so metrics.py naturally detects the intended technical & VP regime."""
    n = len(dates)
    closes = [100.0] * n
    vols = [float(base_vol_lots * 1000)] * n

    if tech_profile == "gentle_bull":
        # Steady 6-month gentle uptrend + gentle volume climb (20MA > 60MA > 120MA, +60% over 6m)
        for i in range(n):
            t = i / (n - 1)
            wave = 0.025 * math.sin(i / 11.0)
            closes[i] = 74.0 + 26.0 * t + wave * 40.0 + rng.uniform(-0.4, 0.4)
            # Gentle steady volume ramp over last 140 days
            vol_mult = 0.72 + 0.58 * max(0.0, (i - 100) / 160.0)
            if i >= n - 8:
                closes[i] = closes[n - 9] * (1.0 + 0.0085 * (i - (n - 9)))
                vol_mult *= 1.32
            vols[i] = base_vol_lots * 1000 * vol_mult * rng.uniform(0.90, 1.12)

    elif tech_profile == "true_breakout":
        # Suppressed below 60MA for weeks, then 6 days ago breaks out on 2.1x volume & pulls back on shrinking volume holding support
        for i in range(n):
            if i < n - 80:
                closes[i] = 104.0 - 0.08 * i + 2.0 * math.sin(i / 9.0)
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.75, 1.05)
            elif i < n - 7:
                # Consolidating below 60MA
                closes[i] = 89.0 + 1.2 * math.sin(i / 6.0) + rng.uniform(-0.3, 0.3)
                vols[i] = base_vol_lots * 1000 * (0.82 + 0.28 * ((i - (n - 80)) / 80.0)) * rng.uniform(0.88, 1.08)
            elif i == n - 7:
                # Breakout bar!
                closes[i] = 97.5
                vols[i] = base_vol_lots * 1000 * 2.35
            else:
                # Shrinking volume pullback holding comfortably above 60MA (~92)
                step = i - (n - 7)
                closes[i] = 97.5 - 0.4 * min(step, 3) + 0.55 * max(0, step - 3)
                vols[i] = base_vol_lots * 1000 * (1.15 - 0.05 * step)

    elif tech_profile == "false_breakout":
        # Suppressed below 60MA, breaks out 6 days ago on 2.0x volume, then falls back below 60MA!
        for i in range(n):
            if i < n - 80:
                closes[i] = 108.0 - 0.09 * i + 1.8 * math.sin(i / 8.0)
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.8, 1.1)
            elif i < n - 7:
                closes[i] = 90.0 + 1.0 * math.sin(i / 6.0) + rng.uniform(-0.3, 0.3)
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.85, 1.05)
            elif i == n - 7:
                closes[i] = 97.2
                vols[i] = base_vol_lots * 1000 * 2.15
            else:
                step = i - (n - 7)
                closes[i] = 97.0 - 1.45 * step
                vols[i] = base_vol_lots * 1000 * (1.25 - 0.04 * step)

    elif tech_profile == "vol_up_price_flat":
        # Pattern 2: Volume surges recently while price stalls flat near highs
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 72.0 + 28.0 * min(1.0, t * 1.1) + 1.2 * math.sin(i / 10.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.85, 1.10)
            if i >= n - 10:
                closes[i] = 100.0 + rng.uniform(-0.4, 0.4)
                vols[i] = base_vol_lots * 1000 * rng.uniform(1.55, 1.95)

    elif tech_profile == "high_vol_drop":
        # Pattern 3-1: Near 240-day high zone, then heavy volume drop
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 62.0 + 46.0 * min(1.0, t * 1.06) + 1.0 * math.sin(i / 8.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.85, 1.15)
            if i >= n - 8:
                step = i - (n - 8)
                closes[i] = 107.0 - 0.9 * step
                vols[i] = base_vol_lots * 1000 * rng.uniform(1.65, 2.10)

    elif tech_profile == "low_vol_drop":
        # Pattern 3-2: Near 240-day low zone, heavy volume capitulation sell-off
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 132.0 - 38.0 * t + 1.5 * math.sin(i / 10.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.80, 1.10)
            if i >= n - 8:
                step = i - (n - 8)
                closes[i] = 94.0 - 1.1 * step
                vols[i] = base_vol_lots * 1000 * rng.uniform(1.60, 2.05)

    elif tech_profile == "flat_vol_up":
        # Pattern 4: Flat volume + rising price
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 82.0 + 18.0 * t + 1.0 * math.sin(i / 12.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.92, 1.08)
            if i >= n - 8:
                step = i - (n - 8)
                closes[i] = 95.5 + 0.72 * step
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.95, 1.05)

    elif tech_profile == "flat_vol_down":
        # Pattern 5: Flat volume + steady bleeding downtrend (陰跌)
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 122.0 - 24.0 * t + 1.0 * math.sin(i / 12.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.92, 1.08)
            if i >= n - 8:
                step = i - (n - 8)
                closes[i] = 102.0 - 0.75 * step
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.94, 1.06)

    elif tech_profile == "shrink_vol_up":
        # Pattern 6: Shrinking volume + rising price (weak rally)
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 78.0 + 20.0 * t + 1.5 * math.sin(i / 10.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(1.05, 1.25)
            if i >= n - 8:
                step = i - (n - 8)
                closes[i] = 94.0 + 0.80 * step
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.55, 0.70)

    elif tech_profile == "shrink_vol_flat":
        # Pattern 7: Shrinking volume + flat sideways consolidation
        for i in range(n):
            closes[i] = 98.0 + 6.0 * math.sin(i / 18.0) + rng.uniform(-0.5, 0.5)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.95, 1.20)
            if i >= n - 9:
                closes[i] = 100.0 + rng.uniform(-0.35, 0.35)
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.52, 0.68)

    elif tech_profile == "shrink_vol_down":
        # Pattern 8: Shrinking volume + drifting down
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 126.0 - 22.0 * t + 1.5 * math.sin(i / 11.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.95, 1.20)
            if i >= n - 8:
                step = i - (n - 8)
                closes[i] = 104.0 - 0.72 * step
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.52, 0.68)

    elif tech_profile == "climax_top":
        # Pattern 9: 天量 + 天價 (240-day climax high price & extreme volume)
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 62.0 + 38.0 * t + 1.5 * math.sin(i / 9.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.80, 1.15)
            if i >= n - 5:
                step = i - (n - 5)
                closes[i] = 103.0 + 2.2 * step
                vols[i] = base_vol_lots * 1000 * (2.6 + 0.35 * step)

    elif tech_profile == "floor_vol_price":
        # Pattern 10 (+8): 地量 + 地價 (240-day floor price & tiny dried-up volume)
        for i in range(n):
            t = i / (n - 1)
            closes[i] = 134.0 - 36.0 * t + 1.5 * math.sin(i / 12.0)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.90, 1.35)
            if i >= n - 9:
                step = i - (n - 9)
                closes[i] = 97.5 - 0.45 * step
                vols[i] = base_vol_lots * 1000 * rng.uniform(0.32, 0.45)

    elif tech_profile == "top_divergence":
        # Pattern 11-1: Two swing highs in last 60 days; 2nd high higher price, noticeably lower volume
        for i in range(n):
            closes[i] = 80.0 + 18.0 * (i / n)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.85, 1.10)
            # First swing peak around n - 30
            if n - 38 <= i <= n - 22:
                dist = abs(i - (n - 30))
                closes[i] = 104.0 - 0.9 * dist
                vols[i] = base_vol_lots * 1000 * (2.15 - 0.08 * dist)
            # Pullback trough around n - 17
            elif n - 21 <= i <= n - 12:
                dist = abs(i - (n - 17))
                closes[i] = 95.0 + 0.6 * dist
                vols[i] = base_vol_lots * 1000 * 0.95
            # Second higher peak near n - 5 on much lower volume!
            elif i >= n - 11:
                dist = abs(i - (n - 5))
                closes[i] = 109.5 - 0.7 * dist
                vols[i] = base_vol_lots * 1000 * (1.05 - 0.03 * dist)

    elif tech_profile == "bottom_divergence":
        # Pattern 11-2: Two swing lows in last 60 days; 2nd low lower price, noticeably lower volume
        for i in range(n):
            closes[i] = 122.0 - 20.0 * (i / n)
            vols[i] = base_vol_lots * 1000 * rng.uniform(0.90, 1.15)
            # First deep washout low around n - 30 on high panic volume
            if n - 38 <= i <= n - 22:
                dist = abs(i - (n - 30))
                closes[i] = 96.0 + 0.9 * dist
                vols[i] = base_vol_lots * 1000 * (2.25 - 0.09 * dist)
            # Weak bounce around n - 17
            elif n - 21 <= i <= n - 12:
                dist = abs(i - (n - 17))
                closes[i] = 104.0 - 0.6 * dist
                vols[i] = base_vol_lots * 1000 * 1.0
            # Second lower low near n - 4 on dried-up volume!
            elif i >= n - 11:
                dist = abs(i - (n - 4))
                closes[i] = 91.5 + 0.55 * dist
                vols[i] = base_vol_lots * 1000 * (0.95 - 0.04 * dist)

    elif tech_profile == "ctci_real_2026":
        # Real 2026 9933 中鼎 trajectory: 29.25 low (Mar 2026) -> 40.35 (Sep) -> 64.20 high (early Dec) -> 59.00 (12/23)
        for i in range(n):
            if i < 60:
                closes[i] = 35.0 - 5.75 * (i / 60.0) + rng.uniform(-0.4, 0.4)
                vols[i] = 5500 * 1000 * rng.uniform(0.8, 1.2)
            elif i < 195:
                t = (i - 60) / 135.0
                closes[i] = 29.25 + 11.10 * t + 1.2 * math.sin(i / 10.0)
                vols[i] = 7200 * 1000 * (0.85 + 0.45 * t) * rng.uniform(0.85, 1.15)
            elif i < n - 14:
                t = (i - 195) / float(n - 14 - 195)
                closes[i] = 40.35 + 23.85 * t + rng.uniform(-0.5, 0.5)
                vols[i] = 14800 * 1000 * rng.uniform(0.85, 1.25)
            else:
                # Pullback from 64.20 high to 49.75 then rebound to 59.00 on lighter volume (~4,971 lots)
                seq = [62.5, 60.2, 57.5, 54.0, 51.2, 49.75, 51.8, 53.5, 55.4, 57.2, 59.7, 58.8, 58.8, 59.0]
                k = i - (n - 14)
                closes[i] = seq[min(k, len(seq) - 1)]
                vols[i] = (4971 if k == len(seq) - 1 else 6200) * 1000 * rng.uniform(0.92, 1.08)

    # Rescale closes so the final close matches target_price accurately
    scale = target_price / closes[-1]
    bars: List[DailyBar] = []
    for i, d in enumerate(dates):
        c = closes[i] * scale
        prev_c = closes[i - 1] * scale if i > 0 else c
        op = prev_c * rng.uniform(0.992, 1.008)
        hi = max(op, c) * rng.uniform(1.003, 1.018)
        lo = min(op, c) * rng.uniform(0.982, 0.997)
        vol_shares = max(1000, int(round(vols[i] / 1000.0) * 1000))
        per = round(c / eps_ttm, 2) if (i == n - 1 and eps_ttm > 0.1) else None
        pbr = round(c / bvps, 2) if (i == n - 1 and bvps > 0.1) else None
        bars.append(
            DailyBar(
                stock_id=stock_id,
                date=d,
                open=round(op, 2),
                high=round(hi, 2),
                low=round(lo, 2),
                close=round(c, 2),
                volume=vol_shares,
                per=per,
                pbr=pbr,
            )
        )
    return bars


def seed_demo_database(conn: sqlite3.Connection) -> int:
    """Populate SQLite with 61 realistic Taiwan listed companies and full history."""
    dates = _trading_dates(260)
    rng = random.Random(20261223)

    for (sid, name, ind_code, ind_name, is_fin, is_hold, price, vol_lots, fin_prof, tech_prof) in TWSE_UNIVERSE:
        company = CompanyInfo(
            stock_id=sid,
            name=name,
            industry_code=ind_code,
            industry_name=ind_name,
            is_financial=is_fin,
            is_holding=is_hold,
        )
        upsert_company(conn, company)

        qs = _generate_financials(sid, fin_prof, is_fin, is_hold, rng)
        for q in qs:
            upsert_quarterly(conn, q)

        eps_ttm = sum(q.eps for q in qs[-4:])
        if fin_prof == "ctci_real_2026":
            # Keep exact WantGoo quarterly EPS & real 2026-12-23 PBR=2.16 (BVPS=27.23)
            bvps = 27.23
            bars = _generate_daily_bars(sid, dates, price, vol_lots, tech_prof, 6.71, bvps, rng)
            bars[-1].per = 8.79
            bars[-1].pbr = 2.16
            for b in bars:
                upsert_daily_bar(conn, b)
            continue

        # Anchor realistic PER / PBR ranges per archetype
        if fin_prof in ("value_moat", "holding_champion", "holding_turnover", "high_turnover_good_debt", "financial_strong"):
            target_per = rng.uniform(10.5, 16.5)
            target_pbr = rng.uniform(1.05, 1.85)
        elif fin_prof == "moat_champion":
            target_per = rng.uniform(14.0, 26.0)
            target_pbr = rng.uniform(1.65, 4.20)
        else:
            target_per = rng.uniform(16.0, 32.0)
            target_pbr = rng.uniform(0.85, 2.40)

        # Keep EPS TTM consistent with target_per for realistic PER display
        eff_eps = (price / target_per) if eps_ttm > 0 else -1.0
        if eps_ttm > 0:
            eps_ratio = eff_eps / eps_ttm
            # Scale quarterly eps proportionally so YoY growth sign is preserved while PER matches reality
            for q in qs:
                q.eps = round(q.eps * eps_ratio, 2)
                upsert_quarterly(conn, q)
            eps_ttm = sum(q.eps for q in qs[-4:])

        bvps = price / target_pbr
        bars = _generate_daily_bars(sid, dates, price, vol_lots, tech_prof, eps_ttm, bvps, rng)
        for b in bars:
            upsert_daily_bar(conn, b)

    conn.commit()
    return len(TWSE_UNIVERSE)
