# 台股上市 8 大項選股健檢清單（TWSE Stock Screener）

全台灣上市公司（TWSE）8 大項基本面、杜邦分析、資產負債表防雷、短期償債、近四季 EPS YoY 成長、PER/PBR 估值、日線技術面與 **12 種量價關係** 全市場篩選網站。

## 核心架構
- **零外部 Python 依賴**：資料爬蟲與計算引擎僅使用 Python 3.12 標準函式庫（`urllib.request`、`sqlite3`、`json`）。
- **免費公開資料源**：
  - 每日收盤行情與 PER/PBR：TWSE 證交所 OpenAPI（`STOCK_DAY_ALL`、`BWIBBU_ALL`、`t187ap03_L`）。
  - 季度三大報表（含投資活動收取之股利、合約負債、應付帳款、一年內到期長期負債）：FinMind 免費 API 增量同步至 SQLite（`data/market.db`）。
- **純前端靜態託管**：所有指標於盤後排程預先計算並輸出至 `web/data/screener_snapshot.json`，開啟網頁即可毫秒級篩選、排序、匯出 CSV，並透過 `localStorage` 保存自選股與常用條件。

## 快速執行

```bash
# 1. 執行單元測試（驗證 8 大項公式與 12 種量價關係）
python3 -m unittest discover -s tests -v

# 2. 產出離線驗證快照（60 檔跨產業代表性上市公司）
python3 -m pipeline.run_sync --mode demo

# 3. 正式環境：抓取真實 TWSE + FinMind 公開資料並輸出快照
# （可選設 FINMIND_TOKEN 環境變數以提高免費額度）
python3 -m pipeline.run_sync --mode live

# 4. 本機啟動網頁預覽
python3 -m http.server 8080 --directory web
```

## 每日自動更新上線（GitHub Pages 零成本方案）
將此目錄推送至 GitHub Repository 後，開啟 **Settings → Pages → Build and deployment → GitHub Actions**，`.github/workflows/daily-sync.yml` 將於每週一至週五台灣時間 `16:30` 自動執行盤後同步並發布最新線上網站。
