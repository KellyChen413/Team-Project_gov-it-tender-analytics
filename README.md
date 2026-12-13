# Project_gov-it-tender-analytics

政府資訊服務採購標案與商機分析系統（一條龍專題）。

## 專案進度
- **進度儀表板（甘特圖、SPI、個人進度）**：https://kellychen413.github.io/Team-Project_gov-it-tender-analytics/
- 資料來源為 GitHub Projects「[gov-it 進度](https://github.com/users/KellyChen413/projects/9)」，由 `.github/workflows/sync-project-dashboard.yml` 定時同步；要更新進度，請直接改 Project 卡片的欄位。

## 資料來源
- 政府電子採購網：招標公告、預算、截止日
- g0v 標案資料：歷史決標、得標廠商、決標金額（使用前需確認授權）
- 經濟部商工行政：得標廠商登記資料與統一編號

範圍：2024–2026 年資訊服務類採購，排除工程與財物。

## 核心功能
- 資訊標案搜尋
- 採購趨勢分析
- 得標廠商比較

## 目錄結構
```
db/         資料表 DDL（schema.sql）
src/
  crawler/  政府電子採購網爬蟲
  etl/      清洗與入庫（案號關聯、民國年轉換、統編格式檢查）
  api/      FastAPI 服務
  ai/       選作項目（分類、異常偵測、推薦）
  common/   共用設定與工具
dashboard/  互動式儀表板
tests/      測試
docs/api/   Swagger 匯出檔
data/       本機資料（raw/processed 不進版控）
```

## GitHub 協作規則

### main 保護規則
- `main` 不能直接推送，所有變更都要透過 Pull Request 合併。
- 不能強制推送（force push）、不能刪除 `main`。
- 每個 PR 至少需要 1 位組員審查通過（Approve）才能合併。
- PR 有新的 commit 推上來時，先前的審查會失效，需要重新審查。
- 審查留言必須全部標示為已解決（Resolve），才能合併。

### 日常流程
1. 從最新的 `main` 開分支：
   ```bash
   git switch main
   git pull origin main
   git switch -c feat/<負責人>-<主題>
   ```
2. 完成後提交並推送分支：
   ```bash
   git add <檔案>
   git commit -m "feat(etl): 新增民國年轉換"
   git push -u origin feat/<負責人>-<主題>
   ```
3. 到 GitHub 開 Pull Request，Base 選 `main`，依 PR 範本填寫。
4. 請一位組員審查，處理完所有留言後合併。
5. 合併後刪除功能分支。

### 規範
- 分支命名：`feat/`、`fix/`、`chore/`、`docs/` 開頭，例如 `feat/kelly-crawler`。
- Commit 訊息採 Conventional Commits，類型包含 `feat`、`fix`、`chore`、`docs`、`refactor`、`test`。
- 一個 PR 只做一件事。
- 不提交 `.env`、帳密、金鑰、`data/raw/`、`data/processed/`、xlsx、pdf（已寫入 `.gitignore`），設定請參考 `.env.example`。
- 卡關時開 GitHub Issue，標籤用 `crawler`、`etl`、`api`、`dashboard`、`blocked`。
- 誤提交敏感資訊時，立即通知組員並更換金鑰。

## 環境
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```
