# 專題簡報草稿 v1（Tim 負責段落｜WBS 0.6）

- **對應 Issue**：#52（草稿 12/21、定稿 12/25、彩排 12/27）
- **負責成員**：Tim
- **負責段落**（依 `docs/team-division.md` 第六節）：
  - 段落 4：資料源介紹與蒐集規劃（g0v 標案資料）
  - 段落 5：系統架構圖與雲端備援設計（與 Mars 的 DB 設計搭配）
  - 段落 6：Dashboard 與 API 功能說明（`GET /tender/trend`、Swagger、圖表 #1 #6）
  - 段落 7：遇到的困難與解決方法（Tim 實作經驗）

---

## 段落 4｜資料源介紹與蒐集規劃（g0v 開放標案資料）

### 投影片重點
- **資料來源**：g0v 政府採購開放資料（`pcc.g0v.ronny.tw`／開放資料集），補齊採購網以外的標案公告 JSON 紀錄。
- **授權合規優先（WBS 2.0a）**：
  - 入庫前先完成授權條款確認（政府資料開放授權條款 / CC-BY 來源標示），確認可合法用於專題分析與展示後才進行匯入。
- **蒐集與入庫成果（WBS 2.1）**：
  - 涵蓋 2024–2026 年資訊服務類（84、841–849）標案相關 JSON，共整理 **1,593 個檔案、29,494 筆** 原始公告，以 `JSONB` 完整留存於 `staging.raw_g0v_notice`，並以資料夾 manifest MD5 記錄於 `ops.ingest_run` 供追蹤與重現。

### 口說提示（約 1 分鐘）
> 我們在資料蒐集階段採取三源互補，我負責的是第二來源 **g0v 標案開放資料**。在入庫前先完成授權確認，再將 1,593 個 JSON 檔、共 29,494 筆原始公告保留在 `staging` 層，確保後續清洗與追溯都有完整依據。

---

## 段落 5｜系統架構圖與雲端備援（含主庫建置與 Failover）

### 系統架構圖（Mermaid，可直接轉圖放投影片）

```mermaid
flowchart LR
    subgraph SRC["三源公開資料"]
        S1["政府電子採購網<br/>（Mars）"]
        S2["g0v 開放標案<br/>（Tim）"]
        S3["經濟部商工行政<br/>（Kelly）"]
    end

    subgraph ETL["統一清洗與入庫"]
        C["etl/clean.py<br/>12 檔定版 CSV"]
        L["ops/load_clean_csv.sh<br/>（tender_etl 最小權限）"]
    end

    subgraph DB["主備資料庫（PostgreSQL 16）"]
        PG[("地端主庫<br/>Ubuntu ARM64 VM<br/>staging / core / ops")]
        GCS[("GCP Cloud Storage<br/>.dump 歷史備份")]
        CSQL[("GCP Cloud SQL 16<br/>經 Auth Proxy 6543")]
    end

    subgraph APP["API 與儀表板"]
        API["FastAPI REST API<br/>/search · /trend · /vendor · /health<br/>Swagger /docs"]
        UI["Streamlit Dashboard<br/>7 張互動圖表＋共用篩選器"]
    end

    S1 & S2 & S3 --> C --> L --> PG
    PG -- "pg_dump / sync_to_cloud.sh" --> GCS --> CSQL
    PG -- "DB_TARGET=primary（tender_api 唯讀）" --> API
    CSQL -. "手動 Failover：DB_TARGET=backup" .-> API
    API --> UI
```

### 投影片重點
- **主庫建置（WBS 4.5）**：地端 Ubuntu 26.04 ARM64 VM 原生安裝 **PostgreSQL 16**，單一資料庫 `tender_db` 切分 `staging`（4 表）／`core`（8 表 + 1 View）／`ops`（2 表），共 **153,095 筆**資料，4.6 入庫後驗證 **20/20 全數 PASS**。
- **最小權限三角色**：`tender_owner`（建表／同步）、`tender_etl`（三層讀寫）、`tender_api`（**僅能 `SELECT core`**，隔離 `staging` 與 `ops`）。
- **雲端備援與安全連線（WBS 6.1）**：GCP Cloud SQL for PostgreSQL 16（台灣 `asia-east1`）搭配 **Cloud SQL Auth Proxy** 與 IAM `Cloud SQL Client` 權限控管，**不開 `0.0.0.0/0` 公網白名單**；`ops/verify_counts.py` 實測主備 **14/14 張表 `+0` 差異**。
- **手動 Failover 實彈演練（WBS 6.2）**：
  - ① 正常主庫 `/health` → `200 (primary)`
  - ② 模擬主庫斷線 `/health` → `503`
  - ③ 切換 `.env` `DB_TARGET=backup` 並重啟 API → `/health` `200 (backup)`，實測 `/tender/vendor?top=3` 回傳 JSON 與主庫 **100% 一致**
  - ④ 主庫修復回切 → `/health` `200 (primary)`

### 口說提示（約 2 分鐘）
> 系統採用地端 PostgreSQL 16 作為主庫，搭配 GCP Cloud SQL 16 作為雲端備援。為了兼顧資安與團隊協作，我們不開放公網白名單，而是透過 Cloud SQL Auth Proxy 與 IAM 授權連線，並在資料庫層落實三角色最小權限。我們也實際完成了四階段手動 Failover 演練，確認主庫故障時可快速切到雲端備援，且 API 回傳結果與主庫完全一致。

---

## 段落 6｜API 與 Dashboard 功能說明（採購趨勢切片）

### 1. `GET /tender/trend` 與 Swagger（WBS 5.2）
- **時間序列模式（`group_by=none`）**：支援 `month`（月）、`quarter`（季）、`year`（年）三種粒度，回傳標案件數、預算總額、決標公告數、決標總額與平均決標率。
- **分組排行模式（`group_by=agency | category`）**：依決標總額回傳前 N 大採購機關或標的分類（84 / 841–849），支援 `year_from`、`year_to`、`agency`、`category` 連動篩選。
- **Swagger 互動文件（`/docs` 與 `docs/openapi.json`）**：自動整合 `/health`、`/tender/search`、`/tender/trend`、`/tender/vendor` 完整規格，方便現場 Demo 直接「Try it out」實測。

### 2. Dashboard 圖表 #1 與 #6（WBS 5.4.3）
- **圖表 #1｜每月標案件數與預算／決標總額趨勢（長條＋折線雙軸）**：
  - 針對 2024–2026 真實 36 個月資料優化 X 軸防重疊、統一 X 軸 hover 顯示完整指標，並自動標註決標金額最高峰月份。
- **圖表 #6｜平均決標率趨勢（折線＋區間平均參考線）**：
  - 支援季／月／年動態切換；多點（36 個月）自動隱藏行內標籤避免重疊，並加上「區間平均決標率」參考虛線，快速辨識異常波動。

### 口說提示（約 1.5 分鐘）
> 我負責的切片是「採購趨勢」。後端 `GET /tender/trend` 支援月、季、年時間序列與機關／分類排行，並透過 FastAPI 自動產出 Swagger 文件；前端則對應圖表 #1（月度標案件數與金額雙軸趨勢）與圖表 #6（平均決標率與區間平均線），可以一眼掌握 2024 到 2026 年的採購季節性與決標率變化。

---

## 段落 7｜遇到的困難與解決方法（Tim 部分素材）

| 遇到的困難 | 解決方法 |
|---|---|
| **Ubuntu 26.04 ARM64 預設套件不是 PG 16**，與 GCP Cloud SQL 16 版本不符導致 `pg_dump` 風險 | 改用官方 **PGDG 套件庫（`apt.postgresql.org`）** 明確安裝 `postgresql-16`，統一地端與雲端為 PG 16 |
| **`pg_dump` 不含資料庫角色**，首次還原到 Cloud SQL 時發生 `permission denied` 與 `pg_trgm` 權限問題 | 在 `ops/sync_to_cloud.sh` 加入前置檢查，先於雲端由 `postgres` 建立同名三角色、移交 `tender_db` 擁有權並預裝 `pg_trgm` |
| **GCP 強密碼含 `!` 特殊符號**，在 Shell 雙引號觸發歷史展開、在 URL 連線字串解析失敗 | Shell 一律以單引號管理並透過環境變數傳遞（不寫進指令列）；連線字串中以 `%21` URL 編碼，並寫入 `DEPLOY.md` 排錯表 |
| **API 跨切片統計口徑不一致**：`/tender/trend` 最初用 `COALESCE(award_date, announce_date)`，比 `/tender/vendor` 少約 950 筆 | 經 PR #80 審查對齊，全面統一以 `a.announce_date` 為年度基準並排除負值減價（`award_amount >= 0`），確保同畫面切換分頁數字一致 |
