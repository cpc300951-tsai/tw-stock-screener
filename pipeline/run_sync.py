"""CLI entrypoint to sync TWSE data (live or demo) and export screener_snapshot.json."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List

from .demo_seed import seed_demo_database
from .fetcher import (
    backfill_daily_history,
    fetch_twse_companies,
    fetch_twse_daily_snapshot,
    sync_finmind_quarterly,
    upsert_company,
    upsert_daily_bar,
)
from .metrics import compute_stock_metrics
from .schema import CompanyInfo, DailyBar, QuarterlyFinancial, init_db

TST = timezone(timedelta(hours=8))


def load_companies(conn: sqlite3.Connection) -> List[CompanyInfo]:
    rows = conn.execute("SELECT * FROM companies ORDER BY stock_id").fetchall()
    return [
        CompanyInfo(
            stock_id=r["stock_id"],
            name=r["name"],
            industry_code=r["industry_code"],
            industry_name=r["industry_name"],
            is_financial=bool(r["is_financial"]),
            is_holding=bool(r["is_holding"]),
        )
        for r in rows
    ]


def load_financials(conn: sqlite3.Connection, stock_id: str) -> List[QuarterlyFinancial]:
    rows = conn.execute(
        "SELECT * FROM quarterly_financials WHERE stock_id = ? ORDER BY quarter ASC",
        (stock_id,),
    ).fetchall()
    return [
        QuarterlyFinancial(
            stock_id=r["stock_id"],
            quarter=r["quarter"],
            revenue=r["revenue"],
            cogs=r["cogs"],
            net_income=r["net_income"],
            eps=r["eps"],
            operating_cf=r["operating_cf"],
            investing_cf=r["investing_cf"],
            financing_cf=r["financing_cf"],
            capex=r["capex"],
            dividends_received_investing=r["dividends_received_investing"],
            cash_and_equivalents=r["cash_and_equivalents"],
            accounts_receivable=r["accounts_receivable"],
            inventory=r["inventory"],
            current_assets=r["current_assets"],
            total_assets=r["total_assets"],
            contract_liabilities=r["contract_liabilities"],
            accounts_payable=r["accounts_payable"],
            short_term_borrowings=r["short_term_borrowings"],
            short_term_notes_payable=r["short_term_notes_payable"],
            current_portion_long_term_debt=r["current_portion_long_term_debt"],
            current_liabilities=r["current_liabilities"],
            total_liabilities=r["total_liabilities"],
            total_equity=r["total_equity"],
        )
        for r in rows
    ]


def load_daily_bars(conn: sqlite3.Connection, stock_id: str, limit: int = 260) -> List[DailyBar]:
    rows = conn.execute(
        """
        SELECT * FROM (
            SELECT * FROM daily_bars WHERE stock_id = ? ORDER BY date DESC LIMIT ?
        ) ORDER BY date ASC
        """,
        (stock_id, limit),
    ).fetchall()
    return [
        DailyBar(
            stock_id=r["stock_id"],
            date=r["date"],
            open=r["open"],
            high=r["high"],
            low=r["low"],
            close=r["close"],
            volume=r["volume"],
            per=r["per"],
            pbr=r["pbr"],
        )
        for r in rows
    ]


def build_snapshot(conn: sqlite3.Connection, data_source_label: str) -> Dict[str, Any]:
    companies = load_companies(conn)
    stocks: List[Dict[str, Any]] = []
    full_count = 0
    partial_count = 0
    quote_only_count = 0

    for c in companies:
        qs = load_financials(conn, c.stock_id)
        bars = load_daily_bars(conn, c.stock_id, limit=260)
        item = compute_stock_metrics(c, qs, bars)
        if item["sync_status"] == "full":
            full_count += 1
        elif item["sync_status"] == "partial":
            partial_count += 1
        else:
            quote_only_count += 1
        stocks.append(item)

    # Default sort: full 8-category synced stocks first, then highest score ratio, score, ROE, then stock_id
    status_rank = {"full": 3, "partial": 2, "quote_only": 1, "listed_only": 0}
    stocks.sort(
        key=lambda s: (
            status_rank.get(s["sync_status"], 0),
            s["score"] / max(1, s["max_score"]) if s["max_score"] > 0 else -1.0,
            s["score"],
            s["cat2"]["roe_pct"] if s["cat2"]["roe_pct"] is not None else -999.0,
            -int(s["stock_id"]) if s["stock_id"].isdigit() else 0,
        ),
        reverse=True,
    )

    industries = sorted({s["industry_name"] for s in stocks if s["industry_name"]})
    vp_counts: Dict[str, int] = {}
    for s in stocks:
        for t in s["cat8"]["tags"]:
            vp_counts[t["code"]] = vp_counts.get(t["code"], 0) + 1

    trade_date = max((s["trade_date"] for s in stocks if s["trade_date"]), default="")
    return {
        "meta": {
            "generated_at": datetime.now(TST).strftime("%Y-%m-%d %H:%M TST"),
            "trade_date": trade_date,
            "data_source": data_source_label,
            "total_stocks": len(stocks),
            "full_synced_stocks": full_count,
            "partial_synced_stocks": partial_count,
            "quote_only_stocks": quote_only_count,
            "industries": industries,
            "vp_pattern_counts": vp_counts,
        },
        "stocks": stocks,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="TWSE 8-Category Stock Screener Data Sync")
    parser.add_argument("--mode", choices=["live", "demo"], default="demo", help="Data source mode")
    parser.add_argument("--db", default="data/market.db", help="Path to SQLite database")
    parser.add_argument("--out", default="web/data/screener_snapshot.json", help="Output JSON snapshot path")
    parser.add_argument("--max-finmind", type=int, default=75, help="Max unsynced companies to backfill quarterly financials per run")
    parser.add_argument("--max-daily", type=int, default=160, help="Max unsynced companies to backfill 1-year daily OHLCV per run")
    parser.add_argument("--stocks", default="", help="Optional comma-separated stock IDs to prioritize/sync (e.g. 9933,2330)")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    db_path = (root / args.db) if not Path(args.db).is_absolute() else Path(args.db)
    out_path = (root / args.out) if not Path(args.out).is_absolute() else Path(args.out)

    conn = init_db(db_path)

    if args.mode == "demo":
        count = seed_demo_database(conn)
        label = "離線驗證快照（61 檔台股上市代表股・全 8 大項指標與 12 量價實算引擎）"
        print(f"[demo] Seeded {count} TWSE listed companies into {db_path}")
    else:
        companies = fetch_twse_companies()
        for c in companies:
            upsert_company(conn, c)
        bars = fetch_twse_daily_snapshot()
        for b in bars:
            upsert_daily_bar(conn, b)
        conn.commit()
        print(f"[live] Synced {len(companies)} companies and {len(bars)} daily quotes from TWSE OpenAPI", flush=True)

        all_ids = [c.stock_id for c in companies]
        if args.stocks.strip():
            priority = [s.strip() for s in args.stocks.split(",") if s.strip()]
            target_ids = priority + [sid for sid in all_ids if sid not in set(priority)]
        else:
            target_ids = all_ids

        synced_d = backfill_daily_history(conn, target_ids, max_count=args.max_daily)
        print(f"[live] Backfilled 1-year daily history for {synced_d} companies", flush=True)

        synced_q = sync_finmind_quarterly(conn, target_ids, max_count=args.max_finmind)
        print(f"[live] Incrementally synced quarterly financials for {synced_q} companies from FinMind", flush=True)
        label = "TWSE 全上市公司公開資訊 + FinMind 季報（每日盤後自動同步）"

    snapshot = build_snapshot(conn, label)
    if args.mode == "live" and snapshot["meta"]["total_stocks"] == 0 and out_path.exists():
        print("[warn] Live sync produced 0 stocks; preserving existing snapshot to avoid blank site.")
        return

    out_path.parent.mkdir(parents=True, exist_ok=True)
    charts_dir = out_path.parent / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    for old_chart in charts_dir.glob("*.json"):
        old_chart.unlink()

    # Split per-stock chart arrays into lazy-loaded charts/{stock_id}.json to keep main 1,000-stock snapshot fast (<500 KB)
    slim_stocks: List[Dict[str, Any]] = []
    chart_files = 0
    for s in snapshot["stocks"]:
        has_chart_data = bool(s.get("daily_chart") or s.get("trend_8q"))
        if has_chart_data:
            chart_payload = {
                "daily_chart": s.get("daily_chart") or [],
                "trend_8q": s.get("trend_8q"),
            }
            (charts_dir / f"{s['stock_id']}.json").write_text(
                json.dumps(chart_payload, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )
            chart_files += 1
        slim = {k: v for k, v in s.items() if k not in ("daily_chart", "trend_8q")}
        slim["has_chart"] = has_chart_data
        slim_stocks.append(slim)

    slim_snapshot = {"meta": snapshot["meta"], "stocks": slim_stocks}
    json_text = json.dumps(slim_snapshot, ensure_ascii=False, separators=(",", ":"))
    out_path.write_text(json_text, encoding="utf-8")
    js_path = out_path.with_suffix(".js")
    js_path.write_text(f"window.__PRELOADED_SNAPSHOT__ = {json_text};\n", encoding="utf-8")
    print(
        f"[done] Wrote {snapshot['meta']['total_stocks']} total TWSE stocks "
        f"(full={snapshot['meta']['full_synced_stocks']}, partial={snapshot['meta']['partial_synced_stocks']}, "
        f"quote_only={snapshot['meta']['quote_only_stocks']}) to {out_path} ({out_path.stat().st_size / 1024:.1f} KB) + {chart_files} chart files",
        flush=True,
    )
    print(f"[stats] Volume-Price pattern coverage: {snapshot['meta']['vp_pattern_counts']}", flush=True)


if __name__ == "__main__":
    main()
