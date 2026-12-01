# Project_gov-it-tender-analytics

政府資訊服務採購標案與商機分析系統（一條龍專題）。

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

## 開發規則
- `main` 受保護，所有變更透過 feature 分支與 Pull Request 合併。
- 分支命名：`feat/<負責人>-<主題>`，例如 `feat/kelly-crawler`。
- Commit 訊息採 Conventional Commits，例如 `feat(etl): 新增民國年轉換`。
- 不提交 `.env`、原始資料與金鑰，設定請參考 `.env.example`。

## 環境
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```
