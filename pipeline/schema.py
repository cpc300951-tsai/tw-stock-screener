"""SQLite schema and typed data models for TWSE stock screener."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

FINANCIAL_INDUSTRY_CODES = {"17"}  # TWSE 金融保險業
FINANCIAL_KEYWORDS = ("金融", "保險", "金控", "銀行", "證券", "票券")


def is_financial_industry(industry_code: str, industry_name: str) -> bool:
    """Return True if the TWSE company belongs to the financial/insurance sector."""
    if str(industry_code).strip() in FINANCIAL_INDUSTRY_CODES:
        return True
    name = str(industry_name or "")
    return any(kw in name for kw in FINANCIAL_KEYWORDS)


@dataclass
class CompanyInfo:
    stock_id: str
    name: str
    industry_code: str
    industry_name: str
    is_financial: bool
    is_holding: bool = False


@dataclass
class QuarterlyFinancial:
    stock_id: str
    quarter: str  # e.g. "2026Q3"
    # Income Statement (in thousand TWD, except eps in TWD)
    revenue: float
    cogs: float
    net_income: float
    eps: float
    # Cash Flow Statement (in thousand TWD)
    operating_cf: float
    investing_cf: float
    financing_cf: float
    capex: float  # positive magnitude of capital expenditures
    dividends_received_investing: float  # 投資活動收取之股利 (holding companies / equity investments)
    # Balance Sheet (in thousand TWD)
    cash_and_equivalents: float
    accounts_receivable: float
    inventory: float
    current_assets: float
    total_assets: float
    contract_liabilities: float  # 合約負債 (好負債)
    accounts_payable: float  # 應付帳款 (好負債)
    short_term_borrowings: float  # 短期借款
    short_term_notes_payable: float  # 應付短期票券
    current_portion_long_term_debt: float  # 一年內到期長期負債
    current_liabilities: float
    total_liabilities: float
    total_equity: float


@dataclass
class DailyBar:
    stock_id: str
    date: str  # YYYY-MM-DD
    open: float
    high: float
    low: float
    close: float
    volume: int  # shares (股數)
    per: Optional[float] = None
    pbr: Optional[float] = None


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS companies (
    stock_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    industry_code TEXT NOT NULL DEFAULT '',
    industry_name TEXT NOT NULL DEFAULT '',
    is_financial INTEGER NOT NULL DEFAULT 0,
    is_holding INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS quarterly_financials (
    stock_id TEXT NOT NULL,
    quarter TEXT NOT NULL,
    revenue REAL NOT NULL,
    cogs REAL NOT NULL,
    net_income REAL NOT NULL,
    eps REAL NOT NULL,
    operating_cf REAL NOT NULL,
    investing_cf REAL NOT NULL,
    financing_cf REAL NOT NULL,
    capex REAL NOT NULL,
    dividends_received_investing REAL NOT NULL DEFAULT 0,
    cash_and_equivalents REAL NOT NULL,
    accounts_receivable REAL NOT NULL,
    inventory REAL NOT NULL,
    current_assets REAL NOT NULL,
    total_assets REAL NOT NULL,
    contract_liabilities REAL NOT NULL DEFAULT 0,
    accounts_payable REAL NOT NULL DEFAULT 0,
    short_term_borrowings REAL NOT NULL DEFAULT 0,
    short_term_notes_payable REAL NOT NULL DEFAULT 0,
    current_portion_long_term_debt REAL NOT NULL DEFAULT 0,
    current_liabilities REAL NOT NULL,
    total_liabilities REAL NOT NULL,
    total_equity REAL NOT NULL,
    PRIMARY KEY (stock_id, quarter)
);

CREATE TABLE IF NOT EXISTS daily_bars (
    stock_id TEXT NOT NULL,
    date TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume INTEGER NOT NULL,
    per REAL,
    pbr REAL,
    PRIMARY KEY (stock_id, date)
);

CREATE INDEX IF NOT EXISTS idx_daily_bars_stock_date ON daily_bars(stock_id, date);
CREATE INDEX IF NOT EXISTS idx_financials_stock_q ON quarterly_financials(stock_id, quarter);
"""


def init_db(db_path: Path) -> sqlite3.Connection:
    """Initialize SQLite database with required tables."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA_SQL)
    conn.commit()
    return conn
