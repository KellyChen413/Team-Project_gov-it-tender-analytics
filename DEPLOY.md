# 部署與維運指南｜gov-it-tender-analytics（WBS 6.3）

本文件說明本系統的 **地端 PostgreSQL 16 主庫**、**GCP Cloud SQL 16 備援庫（經 Cloud SQL Auth Proxy）**、**FastAPI REST API（含 Swagger）** 與 **Streamlit Dashboard** 的部署方式，以及資料同步與手動 Failover 切換作業。

> **安全原則**：所有帳號密碼與連線字串一律透過本機 `.env` 或環境變數管理，**絕不可提交 `.env`、金鑰或原始資料至 GitHub**，也不要把含密碼的終端機紀錄貼到 Issue、PR 或聊天室。

---

## 〇、先選路線（只看自己那一條）

| 你要做的事 | 要看的章節 | 會不會寫入雲端 |
|---|---|---|
| **組員**：連雲端備援庫，跑 API 與 Dashboard（**Ubuntu**） | 第一節 → **第二節** | 不會 |
| **組員**：同上（**Windows 11**） | 第一節 → **第三節** | 不會 |
| **主庫維護者（Tim）**：建置主庫、備援庫與同步 | 第一節 → 第四至六節 | **會**（第六節第 4 步會覆蓋雲端） |
| 所有人：Failover 切換、排錯 | 第七、八節 | 視步驟而定 |

> **組員不需要安裝或建置 PostgreSQL，也不要執行第四至六節任何指令**。組員只需要向 Tim 拿兩樣東西：`tender_api` 的連線字串、Cloud SQL 執行個體連線名稱（`<專案ID>:asia-east1:<執行個體ID>`），並請 Tim 用你的 Google 帳號授予 `Cloud SQL 用戶端` 角色。

### 閱讀慣例
- 每段指令前會標示 **【主機／視窗／目錄】**，請在正確的地方執行。
- `<...>` 是**必須替換的值**，不可原樣貼上；每段前會列出要替換什麼、向誰拿。
- 每個新開的終端機視窗，**第一行都先 `cd` 到專案目錄**。
- 一律用 `.venv/bin/python -m ...`（Windows：`.\.venv\Scripts\python.exe -m ...`）執行 Python 工具，不必每個視窗都啟用 venv。**不要用 `apt install uvicorn` / `streamlit`**，系統提示的套件版本不對。

---

## 一、環境與軟體需求

| 元件 | 建議版本 | 誰需要 | 說明 |
|---|---|---|---|
| 作業系統 | Ubuntu 24.04 / 26.04（x64 或 ARM64）、macOS、Windows 11 | 所有人 | 主庫實測於 Ubuntu 26.04 ARM64 VM；組員路線已在 Ubuntu 26.04 x64 啟動 Proxy、API 與 Dashboard，連線備援庫的結果見 Issue #96 |
| Python | 3.11+（建議 3.12；3.14 實測可用） | 所有人 | 執行 ETL、FastAPI 與 Streamlit |
| Google Cloud CLI | 最新版 `gcloud` | 所有人 | ADC 登入；維護者另用於 GCS 備份 |
| Cloud SQL Auth Proxy | v2.x（實測 `v2.28.2`、`v2.28.4`） | 所有人 | 加密連至 Cloud SQL，不開公網白名單 |
| PostgreSQL | **16.x**（主庫、備援庫與 `pg_dump` 同版） | **僅維護者** | 須啟用 `pg_trgm` 擴充 |

---

## 二、組員路線：Ubuntu（連雲端備援庫，跑 API 與 Dashboard）

> 本節**不包含任何寫入雲端的指令**，不需要安裝 PostgreSQL。

### 1. 安裝系統套件
【Ubuntu／任一視窗／任意目錄】
```bash
sudo apt update
sudo apt install -y git curl unzip ca-certificates gnupg python3-venv python3-pip
```
- `python3-venv` 會對應系統預設 Python（例如 3.14），不要另外裝 `python3.12-venv` 這種指定版本的套件。

### 2. 取得專案並建立虛擬環境
【Ubuntu／視窗 A／家目錄】
```bash
cd ~
git clone https://github.com/KellyChen413/Team-Project_gov-it-tender-analytics.git
cd ~/Team-Project_gov-it-tender-analytics

python3 -m venv .venv                       # 不要加 sudo
.venv/bin/python -m pip install -r requirements.txt
```
- **不要用 `sudo python3 -m venv`**，否則 `.venv` 擁有者會變成 root，之後無法安裝套件。已經發生時補救：
  ```bash
  sudo chown -R "$USER":"$USER" ~/Team-Project_gov-it-tender-analytics/.venv
  ```

### 3. 安裝 Google Cloud CLI 並登入
【Ubuntu／視窗 A／任意目錄】（依 Google 官方 apt 套件庫）
```bash
curl -fsSL https://packages.cloud.google.com/apt/doc/apt-key.gpg \
  | sudo gpg --dearmor -o /usr/share/keyrings/cloud.google.gpg
echo "deb [signed-by=/usr/share/keyrings/cloud.google.gpg] https://packages.cloud.google.com/apt cloud-sdk main" \
  | sudo tee /etc/apt/sources.list.d/google-cloud-sdk.list
sudo apt update
sudo apt install -y google-cloud-cli

gcloud auth application-default login
```
- 請用**已被 Tim 授予 `Cloud SQL 用戶端` 角色的 Google 帳號**登入。
- 透過 SSH 操作、遠端沒有瀏覽器時，可改用 `gcloud auth application-default login --no-launch-browser`，把網址貼到自己電腦的瀏覽器完成登入。

### 4. 下載 Cloud SQL Auth Proxy（放在 `~/bin`，不要放進專案目錄）
【Ubuntu／視窗 A／任意目錄】先用 `uname -m` 判斷架構：`x86_64` 用 amd64，`aarch64` 用 arm64。
```bash
mkdir -p ~/bin

# x86_64（amd64）
curl -fL -o ~/bin/cloud-sql-proxy \
  https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v2.28.4/cloud-sql-proxy.linux.amd64
# aarch64（arm64）改用這行：
# curl -fL -o ~/bin/cloud-sql-proxy \
#   https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v2.28.4/cloud-sql-proxy.linux.arm64

chmod +x ~/bin/cloud-sql-proxy
~/bin/cloud-sql-proxy --version
```
- 放在專案根目錄會被 `git status` 看到、可能被誤提交，請一律放 `~/bin` 並以完整路徑 `~/bin/cloud-sql-proxy` 執行。

### 5. 設定 `.env`
【Ubuntu／視窗 A／`~/Team-Project_gov-it-tender-analytics`】

要替換的值：`<tender_api 連線字串中的密碼>`，**向 Tim 私下索取**。
```bash
cd ~/Team-Project_gov-it-tender-analytics
cp -n .env.example .env      # 已經有 .env 就不會覆蓋
chmod 600 .env
nano .env
```
在 `.env` 中**一定要改這兩行**（範本預設是 `primary`，不改會連不到）：
```dotenv
DB_TARGET=backup
BACKUP_DB_URL=postgresql+psycopg2://tender_api:<密碼>@127.0.0.1:6543/tender_db
```
- 其他 `CHANGE_ME_*`（`OWNER_DB_URL`、`ETL_DB_URL` 等）是維護者用的，組員**不用改、也不要填**。
- 密碼含 `!` 等特殊符號時，寫入 URL 要做 URL 編碼（例如 `!` → `%21`）。

### 6. 依序開三個視窗啟動
Cloud SQL 平時會停機，**先請 Tim 開機**。三個視窗要同時保持執行，依 1 → 2 → 3 的順序啟動。

要替換的值：`<專案ID>:asia-east1:<執行個體ID>`，向 Tim 索取。

**視窗 1：Proxy**【Ubuntu／視窗 1／任意目錄】
```bash
~/bin/cloud-sql-proxy "<專案ID>:asia-east1:<執行個體ID>" --address 127.0.0.1 --port 6543
```
✅ 檢查點：出現 `Listening on 127.0.0.1:6543` 與 `The proxy has started successfully and is ready for new connections!`。此視窗保持開著。

**視窗 2：API**【Ubuntu／視窗 2】
```bash
cd ~/Team-Project_gov-it-tender-analytics
.venv/bin/python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```
✅ 檢查點：另開視窗執行 `curl http://127.0.0.1:8000/health`，回傳 `{"status":"ok","database":"backup"}`。
- 若回傳 `database=primary` 無法連線：`.env` 的 `DB_TARGET` 沒改成 `backup`，改完要重啟 API。

**視窗 3：Dashboard**【Ubuntu／視窗 3】
```bash
cd ~/Team-Project_gov-it-tender-analytics
DASHBOARD_DATA_MODE=api API_BASE_URL=http://127.0.0.1:8000 \
  .venv/bin/python -m streamlit run dashboard/app.py --server.address 127.0.0.1
```
✅ 檢查點：瀏覽器開 `http://127.0.0.1:8501`，側邊欄資料來源為 API，畫面顯示真實資料（非 Mock）。
- Dashboard **不會讀取 `.env`**，資料模式要在啟動的那一行設定，或啟動後在側邊欄切換。

### 7. 從另一台電腦用 SSH 連線時看畫面
API 與 Dashboard 只綁定遠端主機的 `127.0.0.1`（API 沒有登入驗證，**不要改成 `0.0.0.0`**）。在**自己的電腦**開 SSH 通道：

【自己的電腦／新視窗】要替換的值：`<帳號>`、`<主機>` 為你登入 Ubuntu 的帳號與位址。
```bash
ssh -L 8501:127.0.0.1:8501 -L 8000:127.0.0.1:8000 <帳號>@<主機>
```
連上後在自己電腦的瀏覽器開 `http://127.0.0.1:8501`（Dashboard）與 `http://127.0.0.1:8000/docs`（Swagger）。

---

## 三、組員路線：Windows 11（連雲端備援庫，跑 API 與 Dashboard）

> 本節**不包含任何寫入雲端的指令**，不需要安裝 PostgreSQL。以下都在 **PowerShell** 執行。

### 1. 安裝 Git 與 Python（只需一次）
【Windows／PowerShell／任意目錄】
```powershell
winget install Git.Git
winget install Python.Python.3.12
```
- **裝完後關閉並重開 PowerShell**，`git` 與 `py` 指令才會生效。用 `py -0` 確認清單中有 3.12。

### 2. 取得專案並建立虛擬環境
【Windows／PowerShell／家目錄】
```powershell
cd ~
git clone https://github.com/KellyChen413/Team-Project_gov-it-tender-analytics.git
cd ~\Team-Project_gov-it-tender-analytics

py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }   # 已經有 .env 就不覆蓋
```
- 一律直接呼叫 `.\.venv\Scripts\python.exe`，不需要 `Activate.ps1`，也就不會被執行原則擋下。若仍想啟用 venv，`Set-ExecutionPolicy -Scope Process RemoteSigned` **每個新視窗都要重做一次**。

### 3. 安裝 Google Cloud CLI 與 Cloud SQL Auth Proxy（只需一次）
【Windows／PowerShell／任意目錄】
```powershell
winget install Google.CloudSDK     # 裝完重開 PowerShell
gcloud auth application-default login
New-Item -ItemType Directory -Force "$HOME\bin" | Out-Null
curl.exe -fL -o "$HOME\bin\cloud-sql-proxy.exe" https://storage.googleapis.com/cloud-sql-connectors/cloud-sql-proxy/v2.28.4/cloud-sql-proxy.x64.exe
```
- 請用**已被 Tim 授予 `Cloud SQL 用戶端` 角色的 Google 帳號**登入。
- `gcloud` 被執行原則擋住（`gcloud.ps1 cannot be loaded`）時，改打 `gcloud.cmd auth application-default login`。

### 4. 設定 `.env`
要替換的值：`<密碼>`，**向 Tim 私下索取**（不可提交或貼在 Issue、PR）。第 3 步重開 PowerShell 後會回到家目錄，先切回專案目錄再開檔：

【Windows／PowerShell／`~\Team-Project_gov-it-tender-analytics`】
```powershell
cd ~\Team-Project_gov-it-tender-analytics
notepad .env
```
一定要改這兩行：
```dotenv
DB_TARGET=backup
BACKUP_DB_URL=postgresql+psycopg2://tender_api:<密碼>@127.0.0.1:6543/tender_db
```
其他 `CHANGE_ME_*` 是維護者用的，組員不用改。

### 5. 依序開三個 PowerShell 視窗
Cloud SQL 平時會停機，**先請 Tim 開機**。要替換的值：`<專案ID>:asia-east1:<執行個體ID>`，向 Tim 索取。

**視窗 1：Proxy**
```powershell
& "$HOME\bin\cloud-sql-proxy.exe" "<專案ID>:asia-east1:<執行個體ID>" --address 127.0.0.1 --port 6543
```
✅ 檢查點：出現 `Listening on 127.0.0.1:6543`。

**視窗 2：API**
```powershell
cd ~\Team-Project_gov-it-tender-analytics
.\.venv\Scripts\python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```
✅ 檢查點：瀏覽器開 `http://127.0.0.1:8000/health`，回傳 `"database":"backup"`。

**視窗 3：Dashboard**
```powershell
cd ~\Team-Project_gov-it-tender-analytics
$env:DASHBOARD_DATA_MODE = "api"
$env:API_BASE_URL = "http://127.0.0.1:8000"
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py --server.address 127.0.0.1
```
✅ 檢查點：`http://127.0.0.1:8501` 顯示真實資料（非 Mock）。

### 6. Windows 常見問題

| 症狀 | 原因與解法 |
|---|---|
| Proxy 出現 `bind: ... forbidden by its access permissions` | 6543 被 Windows 保留（Hyper-V 動態保留，範圍可能在重開機後改變）。用 `netsh int ipv4 show excludedportrange protocol=tcp` 查詢，改用不在範圍內的埠（例如 `--port 6600`），並同步修改 `.env` 的 `BACKUP_DB_URL` |
| Dashboard 連到別的專案，或 API 回傳 404 | 8000 埠被其他程式佔用。用 `Get-NetTCPConnection -State Listen -LocalPort 8000` 查詢；改用其他埠時，`API_BASE_URL` 要一起改 |
| Dashboard 仍顯示 Mock 資料 | 視窗 3 沒有設定 `$env:DASHBOARD_DATA_MODE`，或在設定前就已啟動；也可以直接在側邊欄切換 |
| `/health` 回傳 `503` | Cloud SQL 未開機、Proxy 未啟動、`.env` 的 `DB_TARGET` 不是 `backup`，或 `.env` 的埠與 Proxy 不同。改完 `.env` 要重啟 API |
| `py` / `git` 找不到 | 安裝後沒有重開 PowerShell |

---

## 四、【僅限主庫維護者】專案取得與 Python 套件安裝

> 組員請跳過第四至六節。

【主庫主機（Ubuntu／macOS）／視窗 A／家目錄】
```bash
sudo apt install -y git curl unzip python3-venv python3-pip   # Ubuntu
cd ~
git clone https://github.com/KellyChen413/Team-Project_gov-it-tender-analytics.git
cd ~/Team-Project_gov-it-tender-analytics

python3 -m venv .venv                       # 不要加 sudo
.venv/bin/python -m pip install -r requirements.txt

cp -n .env.example .env                     # 依實際環境填入（勿提交 .env）
chmod 600 .env
```
- Google Cloud CLI 與 Cloud SQL Auth Proxy 的安裝方式同第二節第 3、4 步。

### 密碼輸入原則（避免留在 shell 歷史紀錄）
以下範例**不在指令中寫明碼**：`psql` 一律加 `-W` 互動輸入，或使用 `~/.pgpass`（權限 `chmod 600 ~/.pgpass`）。需要以環境變數傳密碼時，用 `read -rs` 讀入：
```bash
read -rs -p "密碼: " ETL_PW; echo; export ETL_PW
```

---

## 五、【僅限主庫維護者】地端 PostgreSQL 16 主庫建置

> 本節操作的都是**本機主庫 `127.0.0.1:5432`**，不是雲端。

### 1. 安裝 PostgreSQL 16（Ubuntu 26.04 須使用官方 PGDG 套件庫）
【主庫主機／視窗 A／任意目錄】
```bash
sudo apt update
sudo apt install -y curl ca-certificates gpg postgresql-common
sudo /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh
sudo apt update
sudo apt install -y postgresql-16 postgresql-client-16 postgresql-contrib-16
sudo systemctl enable --now postgresql
```

### 2. 建立三角色、資料庫、`pg_trgm` 與三層 Schema（目標：本機 5432）
依 `docs/SD-系統設計文件.md` 第 8.1.1 節最小權限原則。

【主庫主機／視窗 A／`~/Team-Project_gov-it-tender-analytics`】先建角色（不帶密碼），再用 `\password` 互動設定強密碼，避免密碼出現在 shell 歷史：
```bash
sudo -u postgres psql -p 5432 -c "CREATE ROLE tender_owner LOGIN;"
sudo -u postgres psql -p 5432 -c "CREATE ROLE tender_etl LOGIN;"
sudo -u postgres psql -p 5432 -c "CREATE ROLE tender_api LOGIN;"
sudo -u postgres psql -p 5432 -c "CREATE DATABASE tender_db OWNER tender_owner;"

# 逐一互動設定密碼（會提示輸入兩次）
sudo -u postgres psql -p 5432 -c "\password tender_owner"
sudo -u postgres psql -p 5432 -c "\password tender_etl"
sudo -u postgres psql -p 5432 -c "\password tender_api"

sudo -u postgres psql -p 5432 -d tender_db -v ON_ERROR_STOP=1 \
  -c "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;" \
  -c "CREATE SCHEMA staging AUTHORIZATION tender_owner;" \
  -c "CREATE SCHEMA core    AUTHORIZATION tender_owner;" \
  -c "CREATE SCHEMA ops     AUTHORIZATION tender_owner;"
```

### 3. 執行正式 Schema（v2.2）並套用最小權限（目標：本機 5432）
```bash
psql -h 127.0.0.1 -p 5432 -U tender_owner -d tender_db -W \
  -v ON_ERROR_STOP=1 -1 \
  -f db/schema.sql
```

權限 SQL 請先存成**本機暫存檔**再以 `psql -f` 執行（避免多行貼上重複或貼錯視窗）。將下列內容存為 `/tmp/grants_local.sql`：
```sql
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
```
```bash
sudo -u postgres psql -p 5432 -d tender_db -v ON_ERROR_STOP=1 -f /tmp/grants_local.sql
```

### 4. 全量資料匯入與入庫後驗證（目標：本機 5432）
要替換的值：`<清洗定版壓縮檔路徑>`（例如 `~/data/clean_csv_20261210_v2.zip`）、`<解壓後的 CSV 目錄>`，由資料負責人提供；密碼為第 2 步設定的值。
```bash
cd ~/Team-Project_gov-it-tender-analytics

# 1) 以最小權限帳號 tender_etl 匯入清洗定版壓縮檔（12 個 CSV）
read -rs -p "tender_etl 密碼: " ETL_PW; echo; export ETL_PW
./ops/load_clean_csv.sh <清洗定版壓縮檔路徑>

# 2) 檢查 14 張表筆數與核心金額總計（OWNER_DB_URL 請事先寫在 .env 或以 read -rs 組出，不要直接打在指令列）
.venv/bin/python ops/verify_counts.py --single

# 3) 執行 WBS 4.6 入庫後完整勾稽（20 項檢核）
#    load_clean_csv.sh 結束時會刪除自己解壓的暫存目錄，所以要先手動解壓一份
unzip <清洗定版壓縮檔路徑> -d ~/data/clean_csv
#    <解壓後的 CSV 目錄> 是「直接包含 core/、staging/、ops/」的那一層
.venv/bin/python -m etl.verify_post_load --db --csv-dir <解壓後的 CSV 目錄> --report post_load_report.md
```
✅ 檢查點：`verify_counts.py` 列出 14 張表且核心表筆數大於 0；勾稽報告 20 項全數通過。

---

## 六、【僅限主庫維護者】GCP Cloud SQL 16 備援庫與同步設定

> ⚠️ 本節會**寫入雲端備援庫**。組員請勿執行。

### 1. GCP 資源準備（GCP Console）
1. 建立 **Cloud SQL for PostgreSQL 16** 實例（建議 `asia-east1`、`Enterprise`、`db-f1-micro`、10GB HDD；**不新增 `0.0.0.0/0` 授權網路**）。
2. 於實例建立資料庫 `tender_db`，並建立同區域之 **Cloud Storage（GCS）** 備份桶（如 `gs://tender-backup-<專案ID>`）。
3. 於 GCP **IAM** 授予每位協作組員的 Google 帳號 **`Cloud SQL 用戶端`（`roles/cloudsql.client`）** 角色。
4. 私下提供組員：`tender_api` 連線字串與執行個體連線名稱。

### 2. 啟動 Cloud SQL Auth Proxy（綁定本機 `127.0.0.1:6543`）
【主庫主機／視窗 1（常駐）／任意目錄】
```bash
gcloud auth login                          # 首次使用：供同步腳本的 gcloud storage cp 上傳備份
gcloud auth application-default login      # 首次使用：供 Cloud SQL Auth Proxy 連線
~/bin/cloud-sql-proxy "<專案ID>:asia-east1:<執行個體ID>" --address 127.0.0.1 --port 6543
```

### 3. 初始化雲端同名角色與 `pg_trgm`（目標：**雲端 6543**；`pg_dump` 不含角色，必先建立）
> 注意埠號是 **6543**（雲端），與第五節的 5432（本機）不同，請勿貼錯。

將下列內容存為 `/tmp/init_cloud_roles.sql`：
```sql
CREATE ROLE tender_owner LOGIN;
CREATE ROLE tender_etl   LOGIN;
CREATE ROLE tender_api   LOGIN;
GRANT tender_owner TO postgres;
ALTER DATABASE tender_db OWNER TO tender_owner;
CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;
```
【主庫主機／視窗 2／`~/Team-Project_gov-it-tender-analytics`】
```bash
psql -h 127.0.0.1 -p 6543 -U postgres -d tender_db -W -v ON_ERROR_STOP=1 -f /tmp/init_cloud_roles.sql

# 逐一互動設定雲端角色密碼
psql -h 127.0.0.1 -p 6543 -U postgres -d tender_db -W -c "\password tender_owner"
psql -h 127.0.0.1 -p 6543 -U postgres -d tender_db -W -c "\password tender_etl"
psql -h 127.0.0.1 -p 6543 -U postgres -d tender_db -W -c "\password tender_api"
```
- `postgres` 的密碼是建立 Cloud SQL 實例時設定的管理密碼。

### 4. 執行地端 → GCS → GCP 完整同步與主備比對

> ⚠️ **覆蓋警告**：`ops/sync_to_cloud.sh` 會以 `pg_restore --clean` **用本機主庫內容整個覆蓋雲端備援庫**。腳本會在 `core.award` 為 0 筆時中止（PR #98），但**查不出「有資料但匯入不完整」**，這種情況仍會覆蓋雲端。不要設定 `ALLOW_EMPTY_SYNC=true` 略過檢查。
>
> 執行前務必：
> 1. 確認已完成第五節第 4 步，且本機核心表筆數大於 0（`.venv/bin/python ops/verify_counts.py --single`）。
> 2. 確認 GCS 上有可回復的最新 `.dump`。
> 3. 確認目前在專案目錄 `~/Team-Project_gov-it-tender-analytics`。

【主庫主機／視窗 2／`~/Team-Project_gov-it-tender-analytics`】要替換的值：`.env` 或環境中的 `OWNER_DB_URL`、`BACKUP_OWNER_DB_URL`、`GCS_BACKUP_BUCKET`（`<專案ID>`）。
```bash
cd ~/Team-Project_gov-it-tender-analytics
# 連線字串建議寫在 .env（chmod 600）後載入，避免密碼留在 shell 歷史
set -a; . ./.env; set +a
# 腳本結尾會呼叫 python3 比對筆數，讓它使用 .venv 內的套件
PATH="$PWD/.venv/bin:$PATH" ./ops/sync_to_cloud.sh
```
腳本會依序執行：本機空庫、雲端角色與 `pg_trgm` 前置檢查 → `pg_dump -Fc` → 上傳 GCS → `pg_restore --clean --if-exists --exit-on-error` → 自動呼叫 `ops/verify_counts.py` 比對 14 張表與決標／預算總金額（全部 `+0` 差異才回傳成功）。

✅ 檢查點：比對結果全部 `+0`，且核心表筆數**大於 0**（兩邊都是 0 也會顯示 `+0`，請自行確認）。

### 5. 重新匯出靜態 OpenAPI 規格（維護用，非啟動必要步驟）
> 會改寫 `docs/openapi.json`，只在 API 規格變更、準備提交時執行。

```bash
cd ~/Team-Project_gov-it-tender-analytics
.venv/bin/python -c "import json; from pathlib import Path; from src.api.main import create_app; Path('docs/openapi.json').write_text(json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')"
```

### 6. 維護者啟動 API 與 Dashboard（連本機主庫）
與第二節第 6 步相同，只是 `.env` 維持 `DB_TARGET=primary`，且不需要 Proxy 視窗：
- **API**：`.venv/bin/python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000`（只綁 `127.0.0.1`，不要改成 `0.0.0.0`；開發時可加 `--reload`，展示時不要加）
- **健康檢查**：`GET http://127.0.0.1:8000/health` 回傳 `{"status": "ok", "database": "primary"}`
- **Swagger**：`http://127.0.0.1:8000/docs`
- **Dashboard**：`DASHBOARD_DATA_MODE=api API_BASE_URL=http://127.0.0.1:8000 .venv/bin/python -m streamlit run dashboard/app.py --server.address 127.0.0.1`

---

## 七、手動 Failover 切換與回復 SOP

完整演練實測紀錄見 [`docs/failover_drill.md`](docs/failover_drill.md)。

1. **偵測主庫故障**：`GET /health` 回傳 `503`（`database=primary` 無法連線）。
2. **暫停地端 ETL**：避免切換至備援庫期間產生主備資料分歧。
3. **切換至 GCP 備援庫**：
   - 確認 `cloud-sql-proxy` 監聽於 `127.0.0.1:6543`。
   - 修改 `.env` 為 `DB_TARGET=backup` 並重啟 FastAPI。
   - 驗證 `GET /health` 回傳 `200 {"status": "ok", "database": "backup"}`。
4. **主庫修復後回切**（維護者）：
   - 修復地端主庫並確認資料完整（必要時自 GCS 最新 `.dump` 還原並執行 `ops/verify_counts.py`）。
   - 將 `.env` 改回 `DB_TARGET=primary` 並重啟 FastAPI，確認 `/health` 回復 `primary` 後再恢復 ETL。

---

## 八、常見排錯速查

| 症狀 | 常見原因與解法 |
|---|---|
| `python3 -m venv` 失敗（`ensurepip is not available`） | 未安裝 `python3-venv`：`sudo apt install -y python3-venv python3-pip` |
| `pip install` 出現 `Permission denied`（`.venv`） | `.venv` 曾用 `sudo` 建立：`sudo chown -R "$USER":"$USER" .venv` |
| `cloud-sql-proxy: command not found` | 改用完整路徑 `~/bin/cloud-sql-proxy`（Windows：`& "$HOME\bin\cloud-sql-proxy.exe"`） |
| `./ops/...: No such file or directory`、`No module named 'src'` | 新視窗從家目錄開始，先 `cd ~/Team-Project_gov-it-tender-analytics` |
| `uvicorn` / `streamlit: command not found` | 新視窗沒啟用 venv；改用 `.venv/bin/python -m uvicorn ...`、`.venv/bin/python -m streamlit ...`。**不要 `apt install`** |
| `/health` 回傳 `資料庫無法連線（database=primary）` | 組員的 `.env` 仍是 `DB_TARGET=primary`；改成 `backup` 並填 `BACKUP_DB_URL` 後重啟 API |
| SSH 連線時瀏覽器看不到畫面 | 服務只綁遠端 `127.0.0.1`；在自己電腦用 `ssh -L 8501:127.0.0.1:8501 -L 8000:127.0.0.1:8000 <帳號>@<主機>` |
| 貼上 `<專案ID>`、`CHANGE_ME_*` 後登入失敗 | 角括號與 `CHANGE_ME_*` 是佔位符，必須替換成實際值；組員只需要 `tender_api` 連線字串 |
| `permission denied for database tender_db` | 雲端 `tender_db` 擁有者尚未移交給 `tender_owner`，請以 `postgres` 執行 `ALTER DATABASE tender_db OWNER TO tender_owner;` |
| `permission denied to create extension "pg_trgm"` | `pg_trgm` 須由 `postgres` 預先安裝，再由 `tender_owner` 執行 `db/schema.sql` |
| 密碼含 `!` 登入失敗 | Shell 設定變數請用單引號 `'...'`；寫入 SQLAlchemy / PostgreSQL URL 時請將 `!` 編碼為 `%21` |
| `Connection refused`（`127.0.0.1:6543`） | 確認 GCP Cloud SQL 實例為啟動狀態且 `cloud-sql-proxy` 仍在執行中 |
