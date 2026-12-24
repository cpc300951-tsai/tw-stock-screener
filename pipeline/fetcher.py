"""Zero-dependency production data fetcher for TWSE OpenAPI & FinMind free tier."""

from __future__ import annotations

import json
import os
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from .schema import CompanyInfo, DailyBar, QuarterlyFinancial, is_financial_industry

TWSE_COMPANY_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
TWSE_DAILY_URL = "https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL"
TWSE_VALUATION_URL = "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"
FINMIND_API_URL = "https://api.finmindtrade.com/api/v4/data"

TWSE_INDUSTRY_MAP = {
    "01": "水泥工業",
    "02": "食品工業",
    "03": "塑膠工業",
    "04": "紡織纖維",
    "05": "電機機械",
    "06": "電器電纜",
    "08": "玻璃陶瓷",
    "09": "造紙工業",
    "10": "鋼鐵工業",
    "11": "橡膠工業",
    "12": "汽車工業",
    "14": "建材營造",
    "15": "航運業",
    "16": "觀光餐旅",
    "17": "金融保險業",
    "18": "貿易百貨",
    "19": "綜合",
    "20": "其他",
    "21": "化學工業",
    "22": "生技醫療業",
    "23": "油電燃氣業",
    "24": "半導體業",
    "25": "電腦及週邊設備業",
    "26": "光電業",
    "27": "通信網路業",
    "28": "電子零組件業",
    "29": "電子通路業",
    "30": "資訊服務業",
    "31": "其他電子業",
    "32": "文化創意業",
    "33": "農業科技業",
    "34": "電子商務",
    "35": "綠能環保",
    "36": "數位雲端",
    "37": "運動休閒",
    "38": "居家生活",
}


def _http_get_json(url: str, timeout: int = 12) -> Any:
    import ssl
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
            "Accept": "application/json",
        },
    )
    ctx = ssl.create_default_context()
    # TWSE servers occasionally require relaxed legacy TLS verification on OpenSSL 3
    if "twse.com.tw" in url:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _parse_float(raw: Any, default: Optional[float] = None) -> Optional[float]:
    if raw is None:
        return default
    s = str(raw).replace(",", "").strip()
    if s in ("", "-", "--", "N/A", "null"):
        return default
    try:
        return float(s)
    except ValueError:
        return default


def _parse_roc_date(raw: str) -> str:
    """Convert ROC date string like '1151223' or '115/12/23' to ISO 'YYYY-MM-DD'."""
    s = str(raw or "").strip().replace("/", "").replace("-", "")
    if len(s) == 7 and s.isdigit():
        year = int(s[:3]) + 1911
        return f"{year:04d}-{s[3:5]}-{s[5:7]}"
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return date.today().isoformat()


def fetch_twse_companies() -> List[CompanyInfo]:
    """Fetch all TWSE listed companies from TWSE OpenAPI."""
    rows = _http_get_json(TWSE_COMPANY_URL)
    out: List[CompanyInfo] = []
    for row in rows:
        stock_id = str(row.get("公司代號", "")).strip()
        name = str(row.get("公司簡稱", row.get("公司名稱", ""))).strip()
        if not stock_id or not stock_id.isdigit() or len(stock_id) != 4:
            continue
        ind_code = str(row.get("產業別", "")).strip().zfill(2)
        ind_name = TWSE_INDUSTRY_MAP.get(ind_code, f"產業{ind_code}")
        is_fin = is_financial_industry(ind_code, ind_name)
        is_hold = ("投控" in name) or ("控股" in name) or ("投資控股" in str(row.get("公司名稱", "")))
        out.append(
            CompanyInfo(
                stock_id=stock_id,
                name=name,
                industry_code=ind_code,
                industry_name=ind_name,
                is_financial=is_fin,
                is_holding=is_hold,
            )
        )
    return out


def fetch_twse_daily_snapshot() -> List[DailyBar]:
    """Fetch today's OHLCV + PER/PBR for all TWSE listed stocks in two batch calls."""
    daily_rows = _http_get_json(TWSE_DAILY_URL)
    val_rows = _http_get_json(TWSE_VALUATION_URL)
    val_map: Dict[str, Dict[str, Optional[float]]] = {}
    for v in val_rows:
        sid = str(v.get("Code", "")).strip()
        if sid:
            val_map[sid] = {
                "per": _parse_float(v.get("PEratio")),
                "pbr": _parse_float(v.get("PBratio")),
            }

    bars: List[DailyBar] = []
    for r in daily_rows:
        sid = str(r.get("Code", "")).strip()
        if not sid.isdigit() or len(sid) != 4:
            continue
        close = _parse_float(r.get("ClosingPrice"))
        if close is None or close <= 0:
            continue
        op = _parse_float(r.get("OpeningPrice"), close) or close
        hi = _parse_float(r.get("HighestPrice"), close) or close
        lo = _parse_float(r.get("LowestPrice"), close) or close
        vol = int(_parse_float(r.get("TradeVolume"), 0) or 0)
        d = _parse_roc_date(str(r.get("Date", "")))
        vinfo = val_map.get(sid, {})
        bars.append(
            DailyBar(
                stock_id=sid,
                date=d,
                open=op,
                high=hi,
                low=lo,
                close=close,
                volume=vol,
                per=vinfo.get("per"),
                pbr=vinfo.get("pbr"),
            )
        )
    return bars


def _finmind_query(dataset: str, data_id: str, start_date: str, token: Optional[str] = None) -> List[Dict[str, Any]]:
    params = {
        "dataset": dataset,
        "data_id": data_id,
        "start_date": start_date,
    }
    if token:
        params["token"] = token
    url = f"{FINMIND_API_URL}?{urllib.parse.urlencode(params)}"
    payload = _http_get_json(url, timeout=30)
    if payload.get("status") != 200:
        raise RuntimeError(f"FinMind error for {dataset}/{data_id}: {payload.get('msg')}")
    return payload.get("data", [])


def _date_to_quarter(d_str: str) -> str:
    y, m, _ = d_str.split("-")
    q = (int(m) - 1) // 3 + 1
    return f"{y}Q{q}"


def _pick_first(bucket: Dict[str, float], keys: List[str], default: float = 0.0) -> float:
    for k in keys:
        if k in bucket:
            return bucket[k]
    return default


def _fetch_yahoo_daily_bars(stock_id: str) -> List[DailyBar]:
    """Fallback 15-month daily OHLCV backfill via Yahoo Finance public chart API (.TW)."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{stock_id}.TW?range=15mo&interval=1d"
    payload = _http_get_json(url, timeout=20)
    results = (payload.get("chart") or {}).get("result") or []
    if not results:
        return []
    r0 = results[0]
    ts_list = r0.get("timestamp") or []
    quote = ((r0.get("indicators") or {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    vols = quote.get("volume") or []

    out: List[DailyBar] = []
    for ts, o, h, l, c, v in zip(ts_list, opens, highs, lows, closes, vols):
        if c is None or c <= 0:
            continue
        d_str = date.fromtimestamp(ts).isoformat()
        out.append(
            DailyBar(
                stock_id=stock_id,
                date=d_str,
                open=round(float(o if o is not None else c), 2),
                high=round(float(h if h is not None else c), 2),
                low=round(float(l if l is not None else c), 2),
                close=round(float(c), 2),
                volume=int(v or 0),
            )
        )
    return out


def backfill_daily_history(
    conn: sqlite3.Connection,
    stock_ids: List[str],
    max_count: int = 60,
    lookback_days: int = 400,
    sleep_sec: float = 0.2,
    budget_sec: int = 90,
) -> int:
    """Backfill ~260 daily OHLCV bars (Yahoo .TW first to preserve FinMind free quota)."""
    token = os.environ.get("FINMIND_TOKEN")
    start_date = (date.today() - timedelta(days=lookback_days)).isoformat()
    synced = 0
    attempted = 0
    consec_err = 0
    t0 = time.monotonic()

    for sid in stock_ids:
        if synced >= max_count or attempted >= max_count:
            break
        if time.monotonic() - t0 > budget_sec:
            print(f"[info] Daily backfill hit {budget_sec}s time budget after {synced} stocks.", flush=True)
            break
        if consec_err >= 5:
            print(f"[warn] Daily backfill circuit breaker tripped after {consec_err} consecutive errors.", flush=True)
            break

        cur = conn.execute("SELECT COUNT(*) FROM daily_bars WHERE stock_id = ?", (sid,))
        if cur.fetchone()[0] >= 130:
            continue

        attempted += 1
        bars: List[DailyBar] = []
        try:
            bars = _fetch_yahoo_daily_bars(sid)
        except (urllib.error.URLError, RuntimeError, ValueError, TimeoutError):
            try:
                rows = _finmind_query("TaiwanStockPrice", sid, start_date, token)
                for r in rows:
                    c = _parse_float(r.get("close"))
                    if c is None or c <= 0:
                        continue
                    bars.append(
                        DailyBar(
                            stock_id=sid,
                            date=str(r["date"]),
                            open=_parse_float(r.get("open"), c) or c,
                            high=_parse_float(r.get("max"), c) or c,
                            low=_parse_float(r.get("min"), c) or c,
                            close=c,
                            volume=int(_parse_float(r.get("Trading_Volume"), 0) or 0),
                        )
                    )
            except (urllib.error.URLError, RuntimeError, ValueError, TimeoutError) as exc:
                consec_err += 1
                print(f"[warn] Daily history backfill skipped for {sid}: {exc}", flush=True)
                time.sleep(0.5)
                continue

        if bars:
            for b in bars:
                upsert_daily_bar(conn, b)
            conn.commit()
            synced += 1
            consec_err = 0
        else:
            consec_err += 1
        time.sleep(sleep_sec)

    return synced


def sync_finmind_quarterly(
    conn: sqlite3.Connection,
    stock_ids: List[str],
    max_count: int = 60,
    lookback_years: int = 3,
    sleep_sec: float = 0.25,
    budget_sec: int = 120,
) -> int:
    """Incrementally fetch quarterly IFRS statements from FinMind free tier into SQLite."""
    token = os.environ.get("FINMIND_TOKEN")
    start_date = (date.today() - timedelta(days=lookback_years * 365)).isoformat()
    synced = 0
    attempted = 0
    consec_err = 0
    t0 = time.monotonic()

    for sid in stock_ids:
        if synced >= max_count or attempted >= max_count:
            break
        if time.monotonic() - t0 > budget_sec:
            print(f"[info] Quarterly sync hit {budget_sec}s time budget after {synced} stocks.", flush=True)
            break
        if consec_err >= 5:
            print(f"[warn] Quarterly sync circuit breaker tripped after {consec_err} consecutive errors.", flush=True)
            break
        # Skip if already has >= 8 recent quarters unless forced
        cur = conn.execute("SELECT COUNT(*) FROM quarterly_financials WHERE stock_id = ?", (sid,))
        if cur.fetchone()[0] >= 8 and os.environ.get("FORCE_QUARTERLY_SYNC") != "1":
            continue

        attempted += 1
        try:
            inc_rows = _finmind_query("TaiwanStockFinancialStatements", sid, start_date, token)
            bs_rows = _finmind_query("TaiwanStockBalanceSheet", sid, start_date, token)
            cf_rows = _finmind_query("TaiwanStockCashFlowsStatement", sid, start_date, token)
        except (urllib.error.URLError, RuntimeError, TimeoutError) as exc:
            consec_err += 1
            print(f"[warn] FinMind quarterly sync skipped for {sid}: {exc}", flush=True)
            time.sleep(0.6)
            continue
        consec_err = 0

        by_q: Dict[str, Dict[str, float]] = {}
        for rows in (inc_rows, bs_rows, cf_rows):
            for r in rows:
                q = _date_to_quarter(str(r["date"]))
                bucket = by_q.setdefault(q, {})
                val = _parse_float(r.get("value"), 0.0) or 0.0
                # Convert TWD -> thousand TWD for consistency (except EPS)
                t = str(r.get("type", ""))
                bucket[t] = val if t == "EPS" else val / 1000.0

        for q, b in sorted(by_q.items()):
            revenue = _pick_first(b, ["Revenue", "OperatingRevenue"])
            if revenue <= 0:
                continue
            cogs = abs(_pick_first(b, ["CostOfGoodsSold", "OperatingCosts"]))
            net_income = _pick_first(b, ["IncomeAfterTaxes", "EquityAttributableToOwnersOfParent", "ProfitLoss"])
            eps = _pick_first(b, ["EPS"])
            ocf = _pick_first(b, ["CashFlowsFromOperatingActivities"])
            icf = _pick_first(b, ["CashProvidedByInvestingActivities", "CashFlowsFromInvestingActivities"])
            fcf_fin = _pick_first(b, ["CashFlowsProvidedFromFinancingActivities", "CashFlowsFromFinancingActivities"])
            capex = abs(_pick_first(b, ["PropertyAndPlantAndEquipment", "AcquisitionOfPropertyPlantAndEquipment"]))
            # Investing-activity dividends received (avoid double counting operating dividends)
            div_inv = max(0.0, _pick_first(b, ["DividendsReceivedInvesting", "ReceiveInterestAndDividendsInvesting"]))

            cash = _pick_first(b, ["CashAndCashEquivalents"])
            ar = _pick_first(b, ["AccountsReceivableNet", "AccountsAndNotesReceivableNet", "NotesAndAccountsReceivableNet"])
            inv = _pick_first(b, ["Inventories", "Inventory"])
            ca = _pick_first(b, ["CurrentAssets"])
            ta = _pick_first(b, ["TotalAssets"])
            contract_liab = _pick_first(b, ["ContractLiabilitiesCurrent", "CurrentContractLiabilities"]) + _pick_first(
                b, ["ContractLiabilitiesNonCurrent", "NonCurrentContractLiabilities"]
            )
            ap = _pick_first(b, ["AccountsPayable", "NotesAndAccountsPayable"])
            st_borrow = _pick_first(b, ["ShortTermBorrowings", "ShorttermBorrowings"])
            st_notes = _pick_first(b, ["ShortTermNotesAndBillsPayable"])
            curr_lt_debt = _pick_first(b, ["LongTermLiabilitiesCurrentPortion", "BondsPayableCurrent"])
            cl = _pick_first(b, ["CurrentLiabilities"])
            tl = _pick_first(b, ["TotalLiabilities"])
            eq = _pick_first(b, ["Equity", "TotalEquity", "EquityAttributableToOwnersOfParent"])

            if ta <= 0 or eq <= 0 or cl <= 0:
                continue

            qf = QuarterlyFinancial(
                stock_id=sid,
                quarter=q,
                revenue=revenue,
                cogs=cogs,
                net_income=net_income,
                eps=eps,
                operating_cf=ocf,
                investing_cf=icf,
                financing_cf=fcf_fin,
                capex=capex,
                dividends_received_investing=div_inv,
                cash_and_equivalents=cash,
                accounts_receivable=ar,
                inventory=inv,
                current_assets=ca,
                total_assets=ta,
                contract_liabilities=contract_liab,
                accounts_payable=ap,
                short_term_borrowings=st_borrow,
                short_term_notes_payable=st_notes,
                current_portion_long_term_debt=curr_lt_debt,
                current_liabilities=cl,
                total_liabilities=tl,
                total_equity=eq,
            )
            upsert_quarterly(conn, qf)
        conn.commit()
        synced += 1
        time.sleep(sleep_sec)

    return synced


def upsert_company(conn: sqlite3.Connection, c: CompanyInfo) -> None:
    conn.execute(
        """
        INSERT INTO companies (stock_id, name, industry_code, industry_name, is_financial, is_holding, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(stock_id) DO UPDATE SET
            name=excluded.name,
            industry_code=excluded.industry_code,
            industry_name=excluded.industry_name,
            is_financial=excluded.is_financial,
            is_holding=excluded.is_holding,
            updated_at=CURRENT_TIMESTAMP
        """,
        (c.stock_id, c.name, c.industry_code, c.industry_name, int(c.is_financial), int(c.is_holding)),
    )


def upsert_quarterly(conn: sqlite3.Connection, q: QuarterlyFinancial) -> None:
    conn.execute(
        """
        INSERT INTO quarterly_financials (
            stock_id, quarter, revenue, cogs, net_income, eps,
            operating_cf, investing_cf, financing_cf, capex, dividends_received_investing,
            cash_and_equivalents, accounts_receivable, inventory, current_assets, total_assets,
            contract_liabilities, accounts_payable, short_term_borrowings,
            short_term_notes_payable, current_portion_long_term_debt,
            current_liabilities, total_liabilities, total_equity
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(stock_id, quarter) DO UPDATE SET
            revenue=excluded.revenue, cogs=excluded.cogs, net_income=excluded.net_income, eps=excluded.eps,
            operating_cf=excluded.operating_cf, investing_cf=excluded.investing_cf,
            financing_cf=excluded.financing_cf, capex=excluded.capex,
            dividends_received_investing=excluded.dividends_received_investing,
            cash_and_equivalents=excluded.cash_and_equivalents,
            accounts_receivable=excluded.accounts_receivable, inventory=excluded.inventory,
            current_assets=excluded.current_assets, total_assets=excluded.total_assets,
            contract_liabilities=excluded.contract_liabilities, accounts_payable=excluded.accounts_payable,
            short_term_borrowings=excluded.short_term_borrowings,
            short_term_notes_payable=excluded.short_term_notes_payable,
            current_portion_long_term_debt=excluded.current_portion_long_term_debt,
            current_liabilities=excluded.current_liabilities,
            total_liabilities=excluded.total_liabilities, total_equity=excluded.total_equity
        """,
        (
            q.stock_id, q.quarter, q.revenue, q.cogs, q.net_income, q.eps,
            q.operating_cf, q.investing_cf, q.financing_cf, q.capex, q.dividends_received_investing,
            q.cash_and_equivalents, q.accounts_receivable, q.inventory, q.current_assets, q.total_assets,
            q.contract_liabilities, q.accounts_payable, q.short_term_borrowings,
            q.short_term_notes_payable, q.current_portion_long_term_debt,
            q.current_liabilities, q.total_liabilities, q.total_equity,
        ),
    )


def upsert_daily_bar(conn: sqlite3.Connection, b: DailyBar) -> None:
    conn.execute(
        """
        INSERT INTO daily_bars (stock_id, date, open, high, low, close, volume, per, pbr)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(stock_id, date) DO UPDATE SET
            open=excluded.open, high=excluded.high, low=excluded.low, close=excluded.close,
            volume=excluded.volume, per=COALESCE(excluded.per, daily_bars.per),
            pbr=COALESCE(excluded.pbr, daily_bars.pbr)
        """,
        (b.stock_id, b.date, b.open, b.high, b.low, b.close, b.volume, b.per, b.pbr),
    )
