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

---

## 3. 1366 / 1080P / 4K 自動顯示切換

本雲端戰情室與本地 DSA Web UI 皆內建螢幕解析度自適應引擎：
- **自動偵測門檻**：
  - 視窗寬度 `≤ 1440px` → **1366 筆電緊湊模式**（3 欄卡片、字體精簡、零橫向溢出）
  - 視窗寬度 `1441px ~ 2200px` → **1080P 桌面標準模式**（4 欄卡片、平衡資訊密度）
  - 視窗寬度 `≥ 2201px` → **4K 寬螢幕戰情牆模式**（5 欄卡片、寬幅容器 `2520px`、字體與圖表同步放大）
- 點擊右上角 **`自動 / 1366 / 1080P / 4K`** 可一鍵鎖定偏好並自動儲存在瀏覽器 `localStorage`。
