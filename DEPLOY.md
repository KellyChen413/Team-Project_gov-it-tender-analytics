# 部署與維運指南｜gov-it-tender-analytics（WBS 6.3）

本文件說明如何從零部署本系統之 **地端 PostgreSQL 16 主庫**、**GCP Cloud SQL 16 備援庫（經 Cloud SQL Auth Proxy）**、**FastAPI REST API（含 Swagger）** 與 **Streamlit Dashboard**，以及日常資料同步與手動 Failover 切換作業。

> **安全原則**：所有帳號密碼與連線字串一律透過本機 `.env` 或環境變數管理，**絕不可提交 `.env`、金鑰或原始資料至 GitHub**。

---

## 一、環境與軟體需求

| 元件 | 建議版本 | 說明 |
|---|---|---|
| 作業系統 | Ubuntu 24.04 / 26.04（x64 或 ARM64）或 macOS | 主庫實測於 Ubuntu 26.04 ARM64 VM |
| Python | 3.11+（建議 3.12） | 執行 ETL、FastAPI 與 Streamlit |
| PostgreSQL | **16.x**（主庫、備援庫與 `pg_dump` 同版） | 須啟用 `pg_trgm` 擴充 |
| Google Cloud CLI | 最新版 `gcloud` | 上傳 GCS 備份與 ADC 登入 |
| Cloud SQL Auth Proxy | v2.x（實測 `v2.28.2`） | 安全加密連至 GCP Cloud SQL，不開公網白名單 |

---

## 二、專案取得與 Python 套件安裝

```bash
git clone https://github.com/KellyChen413/Team-Project_gov-it-tender-analytics.git
cd Team-Project_gov-it-tender-analytics

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 複製環境變數範本並依實際環境填入（勿提交 .env）
cp .env.example .env
chmod 600 .env
```

---

## 三、地端 PostgreSQL 16 主庫建置

### 1. 安裝 PostgreSQL 16（Ubuntu 26.04 須使用官方 PGDG 套件庫）
```bash
sudo apt update
sudo apt install -y curl ca-certificates gpg postgresql-common
sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh
sudo apt update
sudo apt install -y postgresql-16 postgresql-client-16 postgresql-contrib-16
sudo systemctl enable --now postgresql
```

### 2. 建立三角色、資料庫、`pg_trgm` 與三層 Schema
依 `docs/SD-系統設計文件.md` 第 8.1.1 節最小權限原則（請將 `CHANGE_ME_*` 換為強密碼）：

```bash
sudo -u postgres psql <<'SQL'
CREATE ROLE tender_owner LOGIN PASSWORD 'CHANGE_ME_OWNER';
CREATE ROLE tender_etl   LOGIN PASSWORD 'CHANGE_ME_ETL';
CREATE ROLE tender_api   LOGIN PASSWORD 'CHANGE_ME_API';
CREATE DATABASE tender_db OWNER tender_owner;
SQL

sudo -u postgres psql -d tender_db <<'SQL'
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;
CREATE SCHEMA staging AUTHORIZATION tender_owner;
CREATE SCHEMA core    AUTHORIZATION tender_owner;
CREATE SCHEMA ops     AUTHORIZATION tender_owner;
SQL
```

### 3. 執行正式 Schema（v2.2）並套用最小權限
```bash
PGPASSWORD='CHANGE_ME_OWNER' psql \
  -h 127.0.0.1 -p 5432 -U tender_owner -d tender_db \
  -v ON_ERROR_STOP=1 -1 \
  -f db/schema.sql
```

```bash
sudo -u postgres psql -d tender_db <<'SQL'
REVOKE ALL ON SCHEMA staging, core, ops FROM PUBLIC;

GRANT USAGE ON SCHEMA staging, core, ops TO tender_etl;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA staging, core, ops TO tender_etl;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA staging, core, ops TO tender_etl;

REVOKE ALL ON SCHEMA staging, ops FROM tender_api;
GRANT USAGE ON SCHEMA core TO tender_api;
GRANT SELECT ON ALL TABLES IN SCHEMA core TO tender_api;

ALTER DEFAULT PRIVILEGES FOR ROLE tender_owner IN SCHEMA staging, core, ops
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO tender_etl;
ALTER DEFAULT PRIVILEGES FOR ROLE tender_owner IN SCHEMA staging, core, ops
    GRANT USAGE, SELECT ON SEQUENCES TO tender_etl;
ALTER DEFAULT PRIVILEGES FOR ROLE tender_owner IN SCHEMA core
    GRANT SELECT ON TABLES TO tender_api;
SQL
```

### 4. 全量資料匯入與入庫後驗證
```bash
# 1) 以最小權限帳號 tender_etl 匯入清洗定版壓縮檔（12 個 CSV）
export ETL_PW='CHANGE_ME_ETL'
./ops/load_clean_csv.sh /path/to/clean_csv_20261210_v2.zip

# 2) 檢查 14 張表筆數與核心金額總計
OWNER_DB_URL='postgresql://tender_owner:CHANGE_ME_OWNER@127.0.0.1:5432/tender_db' \
  python3 ops/verify_counts.py --single

# 3) 執行 WBS 4.6 入庫後完整勾稽（20 項檢核）
python3 -m etl.verify_post_load --db --csv-dir /path/to/clean_csv_20261210_v2 --report post_load_report.md
```

---

## 四、GCP Cloud SQL 16 備援庫與同步設定

### 1. GCP 資源準備
1. 建立 **Cloud SQL for PostgreSQL 16** 實例（建議 `asia-east1`、`Enterprise`、`db-f1-micro`、10GB HDD；**不新增 `0.0.0.0/0` 授權網路**）。
2. 於實例建立資料庫 `tender_db`，並建立同區域之 **Cloud Storage（GCS）** 備份桶（如 `gs://tender-backup-<PROJECT_ID>`）。
3. 於 GCP **IAM** 授予協作組員 **`Cloud SQL 用戶端`（`roles/cloudsql.client`）** 角色。

### 2. 啟動 Cloud SQL Auth Proxy（綁定本機 `127.0.0.1:6543`）
```bash
# 首次使用登入 GCP ADC
gcloud auth application-default login

# 啟動 Proxy（另開視窗常駐）
cloud-sql-proxy "<PROJECT_ID>:asia-east1:<INSTANCE_ID>" --address 127.0.0.1 --port 6543
```

### 3. 初始化雲端同名角色與 `pg_trgm`（`pg_dump` 不含角色，必先建立）
```bash
PGPASSWORD='CHANGE_ME_CLOUD_POSTGRES' psql -h 127.0.0.1 -p 6543 -U postgres -d tender_db <<'SQL'
CREATE ROLE tender_owner LOGIN PASSWORD 'CHANGE_ME_OWNER';
CREATE ROLE tender_etl   LOGIN PASSWORD 'CHANGE_ME_ETL';
CREATE ROLE tender_api   LOGIN PASSWORD 'CHANGE_ME_API';
GRANT tender_owner TO postgres;
ALTER DATABASE tender_db OWNER TO tender_owner;
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;
SQL
```

### 4. 執行地端 → GCS → GCP 完整同步與主備比對
```bash
# 注意：若密碼含 ! 等特殊符號，寫入 URL 時須 URL 編碼（例如 ! -> %21）
export OWNER_DB_URL='postgresql://tender_owner:CHANGE_ME_OWNER@127.0.0.1:5432/tender_db'
export BACKUP_OWNER_DB_URL='postgresql://tender_owner:CHANGE_ME_GCP_OWNER@127.0.0.1:6543/tender_db'
export GCS_BACKUP_BUCKET='gs://tender-backup-<PROJECT_ID>/backups'

./ops/sync_to_cloud.sh
```
腳本會依序執行：雲端角色與 `pg_trgm` 前置檢查 → `pg_dump -Fc` → 上傳 GCS → `pg_restore --clean --if-exists --exit-on-error` → 自動呼叫 `ops/verify_counts.py` 比對 14 張表與決標／預算總金額（全部 `+0` 差異才回傳成功）。

---

## 五、啟動 FastAPI 與 Streamlit Dashboard

### 1. 啟動 FastAPI（預設 port `8000`）
```bash
uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```
- **健康檢查**：`GET http://127.0.0.1:8000/health`（回傳 `{"status": "ok", "database": "primary"}`）
- **互動式 Swagger 文件**：`http://127.0.0.1:8000/docs`
- **重新匯出靜態 OpenAPI 規格**：
  ```bash
  python3 -c "import json; from pathlib import Path; from src.api.main import create_app; Path('docs/openapi.json').write_text(json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')"
  ```

### 2. 啟動 Streamlit Dashboard（預設 port `8501`）
- 在 `.env` 設定 `DASHBOARD_DATA_MODE=api`（接真實 API）或 `DASHBOARD_DATA_MODE=mock`（離線 Mock 展示），以及 `API_BASE_URL=http://localhost:8000`。
```bash
streamlit run dashboard/app.py
```

---

## 六、手動 Failover 切換與回復 SOP

完整演練實測紀錄見 [`docs/failover_drill.md`](docs/failover_drill.md)。

1. **偵測主庫故障**：`GET /health` 回傳 `503`（`database=primary` 無法連線）。
2. **暫停地端 ETL**：避免切換至備援庫期間產生主備資料分歧。
3. **切換至 GCP 備援庫**：
   - 確認 `cloud-sql-proxy` 監聽於 `127.0.0.1:6543`。
   - 修改 `.env` 為 `DB_TARGET=backup` 並重啟 FastAPI。
   - 驗證 `GET /health` 回傳 `200 {"status": "ok", "database": "backup"}`。
4. **主庫修復後回切**：
   - 修復地端主庫並確認資料完整（必要時自 GCS 最新 `.dump` 還原並執行 `ops/verify_counts.py`）。
   - 將 `.env` 改回 `DB_TARGET=primary` 並重啟 FastAPI，確認 `/health` 回復 `primary` 後再恢復 ETL。

---

## 七、常見排錯速查

| 症狀 | 常見原因與解法 |
|---|---|
| `permission denied for database tender_db` | 雲端 `tender_db` 擁有者尚未移交給 `tender_owner`，請以 `postgres` 執行 `ALTER DATABASE tender_db OWNER TO tender_owner;` |
| `permission denied to create extension "pg_trgm"` | `pg_trgm` 須由 `postgres` 預先安裝，再由 `tender_owner` 執行 `db/schema.sql` |
| 密碼含 `!` 登入失敗 | Shell 設定變數請用單引號 `'...'`；寫入 SQLAlchemy / PostgreSQL URL 時請將 `!` 編碼為 `%21` |
| `Connection refused`（`127.0.0.1:6543`） | 確認 GCP Cloud SQL 實例為啟動狀態且 `cloud-sql-proxy` 仍在執行中 |
