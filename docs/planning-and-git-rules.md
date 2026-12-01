# 專案規劃與 Git 規則（規劃書 v1.2 摘要）

## 一、規劃摘要

### 範圍與來源
- 主題：政府資訊服務採購標案與商機分析系統。
- 年度：2024–2026 年資訊服務類採購，排除工程與財物。
- 來源：政府電子採購網（招標公告、預算、截止日）、g0v 標案資料（決標、得標廠商，使用前需確認授權）、經濟部商工行政（廠商登記與統編）。
- 核心功能：資訊標案搜尋、採購趨勢分析、得標廠商比較。

### 資料庫
- `tender_case`：以案號 `case_no` 為主鍵。
- `tender_award`：以 `case_no` 關聯招標，`winner_ubn` 外鍵指向 `vendor`，`(case_no, winner_ubn)` 唯一。
- `vendor`：以統一編號 `ubn` 為主鍵，無法對應時使用 UNKNOWN 佔位廠商。
- 拆表原因：老師要求招標與決標以案號關聯。

### 清洗規則
- 文字做 NFKC 正規化；民國年加 1911 轉西元年；金額轉數值；統編為 8 位數字。

### API
- 統一錯誤格式：`{"error": {"code", "message", "field"}}`。
- `/tender/search1`、`/tender/trend`、`/tender/vendor` 為老師的舉例，實際路徑可調整。
- 前端先以 Mock JSON 開發。

### 架構
- 來源 → Python ETL（pandas）→ PostgreSQL；雲端備援資料庫手動切換，`pg_dump` 為 B 計畫。
- FastAPI 提供至少三支 REST API；Dashboard 為 6 張圖表加 1 個篩選器。

### AI 選作（不影響主線）
- AI-1 分類（TF-IDF + KMeans）、AI-2 異常偵測（IQR）、AI-3 推薦（TF-IDF 餘弦相似度）。
- 只在 12/21 前主線完成時才做；LLM 與文件摘要待老師確認。

### 時程
- 12/01–12/28，分為 W1（12/01–12/07）、W2（12/08–12/14）、W3（12/15–12/21）、W4（12/22–12/28）。

### 主要風險
- R1 組員被其他專案卡住（16，高）；R2 爬蟲被擋（12）；R3 Failover 失敗（12）；R4 清洗拖累入庫（9）；R5 g0v 授權不允許（8）；R6 案號對不上（9）；R7 AI 排擠核心（9）。

## 二、Git 規則

### 分支
- `main` 受保護，只接受 PR 合併，不直接推送。
- 功能分支：`feat/<負責人>-<主題>`；其他：`fix/`、`chore/`、`docs/`。

### Commit
- 採 Conventional Commits：`類型(範圍): 說明`，例如 `feat(etl): 新增民國年轉換`。
- 類型：`feat`、`fix`、`chore`、`docs`、`refactor`、`test`。

### Pull Request
- 每個 PR 只做一件事，使用 PR 範本。
- 至少一位組員審查通過才能合併；審查者依 CODEOWNERS 指定。

### 同步
- 開始工作前先從 `main` 拉最新版本再建立分支。
- 合併後刪除功能分支；超過兩天未合併的分支要拆小。

### 安全
- 不提交 `.env`、帳密、金鑰或連線字串；範本寫在 `.env.example`。
- 不提交 `data/raw/`、`data/processed/`、xlsx、pdf。
- 誤提交敏感資訊時，立即通知組員並更換金鑰。

### 分工與審查
- `db/` 的變更由資料表主責人與其他組員共同審查。
- `src/etl/` 的清洗規則需至少兩人同意才能修改。

### Issue 與看板
- 卡關一律開 GitHub Issue，標籤：`crawler`、`etl`、`api`、`dashboard`、`blocked`。
- GitHub Projects 欄位：Todo、In Progress、Review、Done。
- 每週日晚上 15 分鐘對齊，只檢查本週 WBS 是否如期完成。

## 三、甘特圖（里程碑層級）

![WBS 甘特圖](assets/wbs-gantt.svg)

依規劃書 v1.1 的里程碑與 v1.2 的變動項目繪製。完整 WBS（`docs/pm/wbs.md`）尚未建立，建立後需依其內容更新此圖。

## 四、風險矩陣

![風險矩陣](assets/risk-matrix.svg)

分數為可能性 × 影響度：15 分以上為高（立即執行 Plan B）、8–14 分為中（每週追蹤）、7 分以下為低。應變策略與決策時點以規劃書為準。
