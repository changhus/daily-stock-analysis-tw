# 台股 DSA 雲端戰情室 × 雙引擎超精選 Top 35 — GitHub Actions 設定指南

本流程讓您**完全不必開啟本地電腦或本地 Strata**，由 GitHub Actions 在每個台股交易日自動抓取 `tw_stock_radar` 最新全市場精選名單、執行 DSA 深度分析（**Groq 雲端主力 + Gemini 備援**），並自動計算**雙引擎超精選 Top 35** 發佈到 **GitHub Pages**。

---

## 1. 自動排程時間（台北時間 UTC+8）

| 場次 | 台北時間 | UTC Cron | 內容說明 |
| :--- | :--- | :--- | :--- |
| **盤中即時版** | 週一～週五 `11:30` | `30 3 * * 1-5` | 抓取盤中最新報價與 Radar 名單，更新自選戰情室與 Top 35 |
| **盤後完整版** | 週一～週五 `16:45` | `45 8 * * 1-5` | 抓取當日完整收盤＋三大法人＋重訊，產出完整盤後戰情室 |
| **手動觸發** | 隨時 | `workflow_dispatch` | 可選擇是否開啟 AI、Radar 比對檔數、是否推播、自訂 Radar 網址 |

> 靜態報表開啟後，在台北交易時段（09:00–13:36）會自動透過 **CNYES CORS API** 每 45 秒同步即時股價，也可隨時點右上角「**即時報價刷新**」。

---

## 2. GitHub Repository 設定步驟（只需設定一次）

前往您的 GitHub 專案：`https://github.com/changhus/daily-stock-analysis-tw`

### 步驟 A：開啟 GitHub Pages
1. 進入 **Settings → Pages**
2. **Build and deployment → Source** 選擇 **GitHub Actions**
3. 發佈完成後網址將為：`https://changhus.github.io/daily-stock-analysis-tw/`

### 步驟 B：填入 Secrets（Settings → Secrets and variables → Actions → Secrets）

| Secret 名稱 | 必填 | 說明 |
| :--- | :---: | :--- |
| `GROQ_API_KEY` | 建議 | Groq 雲端主力金鑰（免費層級即高速，主力 `llama-3.3-70b-versatile`） |
| `GROQ_API_KEY_2` | 選填 | Groq 備援金鑰：第一組缺失、401/403 或 429 時自動改用此組重試一次；兩組都失敗才走 Gemini 備援流程（日誌只寫「key 1／key 2」，不印 key 值） |
| `GEMINI_API_KEY` | 建議 | Gemini 備援金鑰（Groq 限流或額度滿時自動無縫接手 `gemini-2.5-flash`） |
| `DISCORD_WEBHOOK_URL` | 選填 | Discord 推播 Webhook（附前 5 名共識股與 Pages 連結） |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | 選填 | Telegram 推播設定 |

> 若暫時未填任何 AI 金鑰，流程仍會自動降級為「**純量化極速模式**」，正常產出完整的戰情室與雙引擎 Top 35，不會中斷發佈。

### 步驟 C：填入 Variables（Settings → Secrets and variables → Actions → Variables）

| Variable 名稱 | 必填 | 預設值 / 範例 |
| :--- | :---: | :--- |
| `STOCK_LIST` | 建議 | 例如：`2330.TW,2317.TW,2454.TW,2308.TW,2382.TW,0050.TW`（未填時使用內建 10 檔台股權值預設清單） |
| `RADAR_PAGES_URL` | 選填 | 預設自動讀取 `https://changhus.github.io/tw-stock-radar/`（零改動 `tw_stock_radar`） |
| `CLOUD_PRIMARY_MODEL` | 選填 | 覆蓋主力模型（預設 `groq/llama-3.3-70b-versatile`） |
| `TAIFEX_PCR_PANIC_MA5` / `TAIFEX_PCR_CAPITULATION_DAY` | 選填 | 低位區 TAIFEX PCR 門檻（預設 `1.10` / `1.22`，暫定值，待校準；切勿套用 CBOE 的 0.9 / 1.0 / 1.2；`TAIFEX_PCR_OI_CONFIRM` 已移除，OI PCR 僅供顯示參考） |
| `LOW_ZONE_VIX_CAPITULATION` / `LOW_ZONE_VIX_ELEVATED` | 選填 | 低位區 VIX 門檻（預設 `30` / `20`） |

> **持股隱私**：`DSA_ENABLE_LOCAL_HOLDINGS`、`RADAR_LOCAL_ROOT`、`DSA_HOLDINGS_PATH` 是**本機專用**環境變數，**不要**填入 GitHub Actions Secrets/Variables。雲端流程永遠不讀取 `holdings.yaml`，也不會把持股寫入產出的 HTML/JSON。

---

## 3. 低位區 / 三刀流 / 一鍵買賣（2026-12-08 新增）

每次雲端執行會額外產出三組資訊，顯示在戰情室頁面與 `cloud_cockpit_latest.json`：

| 功能 | 內容 | 資料來源 |
| :--- | :--- | :--- |
| **低位區** | TAIFEX 台指選 PCR（5 日均、單日；OI PCR 僅供顯示參考）與 VIX 的恐慌區／投降日狀態 | TAIFEX 官方 PCR 表（`https://www.taifex.com.tw/cht/3/pcRatio`）＋ `^VIX`（經 `cross_asset_context_service`） |
| **三刀流 60m** | 每檔的張飛 20MA（藍）／關羽 60MA（綠）／劉備 240MA（橘）陣型：多頭排列／空頭排列／糾結觀望／資料不足 | Yahoo 60 分 K（`range=3mo`，另存，不混入日線 SQLite） |
| **一鍵選 / 一鍵賣** | 買進清單（三層全過）與賣出清單（任一觸發） | 見下方規則 |

**低位區門檻（暫定、待校準）**：以 radar 側 709 個交易日（2024-01-02..2026-12-07）FinMind TXO 成交量比百分位法定出，與 tw-stock-radar 同一組數值——恐慌區 = PCR 5 日均 ≥ 1.10（p90）；投降日 = 單日 PCR ≥ 1.22（p95）且 VIX ≥ 30；OI PCR 僅供顯示參考，不作確認條件（radar 校準未給 OI 門檻）。**⚠️ 尚未驗證、不得單獨作為買進依據**：radar 的前瞻檢驗顯示本訊號尚未驗證為台股底部指標——三次重挫日（2024-08-05 單日 PCR 0.69、2025-04-07 0.91、2026-07-29 1.00）皆未達投降門檻，重挫當日反而是 Call 成交量大於 Put，與 CBOE「高 PCR＝恐慌＝底部」邏輯相反；5 日均 ≥ 1.10 僅有溫和的 20 日前瞻優勢、無 5 日優勢。校準方法、分布與前瞻檢驗詳見 `src/services/low_zone_service.py` 與 radar 的 `docs/LOW_ZONE_CALIBRATION.md`。

**三刀流台股適配**：台股 09:00–13:30 一天約 4 根完整 60 分 K 加一根 30 分鐘尾巴，所以 240MA ≈ 53–60 個交易日 ≈ 季線。20／60／240 的數字與顏色保持不變，頁面以 tooltip 註明天數對應。Yahoo 60m 回溯約 60 天，240 根可能取不滿；樣本不足時該檔顯示「資料不足」，絕不編數字。

**一鍵選（三層都要過）**：市場層出現投降日或恐慌區；個股層三刀流收復小橘（240MA）或多頭排列、日線站上 MA20／MA60、評分 ≥ 60、成交額 ≥ 5,000 萬（未知時不阻擋）；風險層停損價明確且風報比 ≥ 1.5。**一鍵賣（任一觸發）**：60 分 K 跌破小綠（關羽 60MA）、日線跌破 MA20／MA60、評分 < 40 或風控 BLOCK 或處置股、停損／停利觸發、VIX ≥ 30 且持股虧損擴大（僅本機持股開啟時）。

**共用自選股**：雲端執行會從 radar bridge 匯出（遠端 Pages 或本機 `exports/`）讀取 `radar_watchlist`，併入標的宇宙（與 `STOCK_LIST` + Radar Top N 並列）。注意：radar 那邊尚未把自選股加入 bridge 匯出時，此路徑為空，需由 tw-stock-radar 側補上（見 `src/services/radar_compare_service.py` 的 `extract_shared_watchlist`）。

---

## 4. 1366 / 1080P / 4K 自動顯示切換

本雲端戰情室與本地 DSA Web UI 皆內建螢幕解析度自適應引擎：
- **自動偵測門檻**：
  - 視窗寬度 `≤ 1440px` → **1366 筆電緊湊模式**（3 欄卡片、字體精簡、零橫向溢出）
  - 視窗寬度 `1441px ~ 2200px` → **1080P 桌面標準模式**（4 欄卡片、平衡資訊密度）
  - 視窗寬度 `≥ 2201px` → **4K 寬螢幕戰情牆模式**（5 欄卡片、寬幅容器 `2520px`、字體與圖表同步放大）
- 點擊右上角 **`自動 / 1366 / 1080P / 4K`** 可一鍵鎖定偏好並自動儲存在瀏覽器 `localStorage`。
