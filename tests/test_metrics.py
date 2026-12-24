"""Comprehensive unit tests for the 8-category TWSE stock metrics engine."""

import json
import unittest
from pathlib import Path

from pipeline.demo_seed import seed_demo_database
from pipeline.metrics import compute_macd, compute_stock_metrics
from pipeline.run_sync import build_snapshot
from pipeline.schema import CompanyInfo, DailyBar, QuarterlyFinancial, init_db


def _make_q(quarter: str, **overrides) -> QuarterlyFinancial:
    base = dict(
        stock_id="9999",
        quarter=quarter,
        revenue=10000.0,
        cogs=6500.0,
        net_income=1800.0,
        eps=2.0,
        operating_cf=2200.0,
        investing_cf=-600.0,
        financing_cf=-500.0,
        capex=500.0,
        dividends_received_investing=0.0,
        cash_and_equivalents=4000.0,
        accounts_receivable=2500.0,
        inventory=2000.0,
        current_assets=9000.0,
        total_assets=40000.0,
        contract_liabilities=2000.0,
        accounts_payable=3000.0,
        short_term_borrowings=1500.0,
        short_term_notes_payable=500.0,
        current_portion_long_term_debt=500.0,
        current_liabilities=7000.0,
        total_liabilities=16000.0,
        total_equity=24000.0,
    )
    base.update(overrides)
    return QuarterlyFinancial(**base)


def _make_bars(n: int = 240, start_price: float = 100.0, step: float = 0.1, vol: int = 1_000_000):
    bars = []
    for i in range(n):
        c = start_price + step * i
        bars.append(
            DailyBar(
                stock_id="9999",
                date=f"2026-{(i // 22) % 12 + 1:02d}-{(i % 22) + 1:02d}",
                open=c * 0.995,
                high=c * 1.01,
                low=c * 0.99,
                close=c,
                volume=vol,
                per=14.0 if i == n - 1 else None,
                pbr=1.5 if i == n - 1 else None,
            )
        )
    return bars


class TestMetricsEngine(unittest.TestCase):
    def test_holding_company_fcf_includes_investing_dividends(self):
        comp = CompanyInfo("3711", "日月光投控", "24", "半導體業", False, True)
        qs = [
            _make_q(
                f"202{4 + i // 4}Q{i % 4 + 1}",
                net_income=1000.0,
                operating_cf=1100.0,
                capex=750.0,  # standard FCF = 350 (35% < 50% fail)
                dividends_received_investing=400.0,  # adjusted FCF = 750 (75% >= 50% pass!)
                eps=1.0 + 0.1 * i,
            )
            for i in range(8)
        ]
        res = compute_stock_metrics(comp, qs, _make_bars())
        self.assertAlmostEqual(res["cat1"]["adj_fcf_ttm_m"], (750.0 * 4) / 1000.0, places=2)
        self.assertAlmostEqual(res["cat1"]["fcf_to_ni_pct"], 75.0, places=1)
        self.assertTrue(res["cat1"]["fcf_to_ni_pass"])

    def test_dupont_identity_and_good_debt_and_short_term_debt(self):
        comp = CompanyInfo("2317", "測試製造", "31", "其他電子業", False, False)
        qs = [_make_q(f"202{4 + i // 4}Q{i % 4 + 1}", eps=1.0 + 0.1 * i) for i in range(8)]
        res = compute_stock_metrics(comp, qs, _make_bars())

        # DuPont identity: ROE == NetMargin * AssetTurnover * EquityMultiplier
        c2 = res["cat2"]
        reconstructed_roe = (c2["net_margin_pct"] / 100.0) * c2["asset_turnover"] * c2["leverage"] * 100.0
        self.assertAlmostEqual(c2["roe_pct"], reconstructed_roe, delta=0.15)

        # Good debt deduction: total liab = 16000 / 40000 = 40%, good debt = 2000 + 3000 = 5000 -> adj = 11000 / 40000 = 27.5%
        self.assertAlmostEqual(res["cat3"]["total_debt_ratio_pct"], 40.0, places=1)
        self.assertAlmostEqual(res["cat3"]["adj_debt_ratio_pct"], 27.5, places=1)

        # Short-term interest-bearing debt coverage: (4000 + 2500) / (1500 + 500 + 500) = 260%
        self.assertAlmostEqual(res["cat4"]["short_debt_coverage_pct"], 260.0, places=1)
        self.assertTrue(res["cat4"]["short_debt_pass"])
        # Current ratio: 9000 / 7000 = 128.6% > 105%
        self.assertAlmostEqual(res["cat4"]["current_ratio_pct"], 128.6, places=1)
        self.assertTrue(res["cat4"]["current_ratio_pass"])

    def test_financial_sector_marks_cat1_cat3_cat4_na(self):
        comp = CompanyInfo("2881", "富邦金", "17", "金融保險業", True, True)
        qs = [_make_q(f"202{4 + i // 4}Q{i % 4 + 1}", eps=1.0 + 0.1 * i) for i in range(8)]
        res = compute_stock_metrics(comp, qs, _make_bars())
        self.assertTrue(res["is_financial"])
        self.assertIsNone(res["cat1"]["pass"])
        self.assertIsNone(res["cat3"]["pass"])
        self.assertIsNone(res["cat4"]["pass"])
        self.assertEqual(res["max_score"], 5)

    def test_eps_4q_yoy_growth_rule(self):
        comp = CompanyInfo("2330", "測試成長", "24", "半導體業", False, False)
        # Seasonal EPS: YoY strictly growing each quarter, even though Q1 < Q4!
        eps_seq = [2.0, 1.5, 1.8, 2.2, 2.3, 1.7, 2.0, 2.5]
        qs = [_make_q(f"202{4 + i // 4}Q{i % 4 + 1}", eps=eps_seq[i]) for i in range(8)]
        res = compute_stock_metrics(comp, qs, _make_bars())
        self.assertTrue(res["cat5"]["pass"])

        # Break one quarter's YoY -> must fail
        eps_seq_fail = [2.0, 1.5, 1.8, 2.2, 2.3, 1.4, 2.0, 2.5]
        qs_fail = [_make_q(f"202{4 + i // 4}Q{i % 4 + 1}", eps=eps_seq_fail[i]) for i in range(8)]
        res_fail = compute_stock_metrics(comp, qs_fail, _make_bars())
        self.assertFalse(res_fail["cat5"]["pass"])

    def test_demo_snapshot_covers_all_12_volume_price_patterns(self):
        conn = init_db(Path(":memory:"))
        seed_demo_database(conn)
        snap = build_snapshot(conn, "unit-test")
        counts = snap["meta"]["vp_pattern_counts"]
        expected_codes = {"1", "2", "3-1", "3-2", "4", "5", "6", "7", "8", "9", "10", "11-1", "11-2", "12-1", "12-2"}
        missing = expected_codes - set(counts.keys())
        self.assertEqual(missing, set(), f"Missing VP pattern codes in demo seed: {missing} (got {counts})")
        self.assertEqual(snap["meta"]["total_stocks"], 61)

    def test_macd_above_zero(self):
        closes = [100.0 + i * 0.5 for i in range(100)]
        dif, sig, osc = compute_macd(closes)
        self.assertGreater(dif[-1], 0)
        self.assertGreater(sig[-1], 0)

    def test_quote_only_company_gracefully_included(self):
        comp = CompanyInfo("1102", "亞泥", "01", "水泥工業", False, False)
        bar = DailyBar("1102", "2026-12-23", 42.0, 42.8, 41.9, 42.5, 3_500_000, per=12.4, pbr=0.88)
        res = compute_stock_metrics(comp, [], [bar])
        self.assertEqual(res["sync_status"], "quote_only")
        self.assertEqual(res["close"], 42.5)
        self.assertEqual(res["cat6"]["per"], 12.4)
        self.assertTrue(res["cat6"]["pass"])
        self.assertIsNone(res["cat1"]["pass"])
        self.assertIsNone(res["cat7"]["pass"])
        self.assertEqual(res["score"], 1)
        self.assertEqual(res["max_score"], 1)


if __name__ == "__main__":
    unittest.main()
