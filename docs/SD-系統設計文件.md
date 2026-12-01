# SD 系統設計文件：政府資訊服務採購標案與商機分析系統

| 項目 | 內容 |
|---|---|
| 文件類型 | 系統設計（System Design） |
| 版本 | v0.1 草稿 |
| 日期 | 2026-12-01 |
| 依據 | [SA-系統分析文件.md](SA-系統分析文件.md) |

> SD 圖表類型：System Architecture、API Sequence Diagram、ERD、Software Architecture、Class Diagram。圖表使用 Mermaid。
> 需求編號（FR／NFR／BR）對應 SA 文件。

---

## 0. 技術選型

| 層次 | 技術 | 選擇理由 |
|---|---|---|
| 程式語言 | Python 3.12 | 專題規格指定 Python ETL |
| 資料擷取 | Requests, BeautifulSoup4, Playwright | 動態與靜態網頁皆有 |
| 資料處理 | pandas | 專題建議架構指定 |
| 主資料庫 | PostgreSQL 16（Docker） | 專題建議；支援 UPSERT、`pg_trgm` 全文模糊搜尋 |
| 雲端備援庫 | **GCP Cloud SQL for PostgreSQL 16**【待確認】 | 與主庫同版本，可直接 `pg_restore`；AWS RDS for PostgreSQL 做法相同 |
| 備份檔存放 | GCP Cloud Storage【待確認】 | 保存每次完整備份檔，供還原使用 |
| ORM／Migration | SQLAlchemy 2.x、Alembic | Schema 版本化，三人協作不衝突 |
| API | FastAPI + Pydantic v2 | 內建 Swagger（`/docs`） |
| Dashboard | **Streamlit + Plotly**【待確認】 | 純 Python，容易做篩選連動 |
| 測試 | pytest？ | ETL 轉換規則與 API 皆可單元測試 |
| 版本控制 | Git + GitHub（PR 流程） | 專題要求各人 Commit／PR 紀錄 |
| 協作平台 | pip進度追蹤 | 參考pair.tw的專案管理系統 |
---

## 6. System Architecture（系統架構圖）

從高層次說明系統的模組、資料流、技術選擇，以及與外部系統的互動。

```mermaid
flowchart TB
    subgraph EXT["外部資料來源"]
        direction LR
        PCC["政府電子採購網<br/>招標公告（網頁）"]
        G0V["g0v 標案資料<br/>決標／得標廠商（API）"]
        GCIS["經濟部商工行政資料<br/>公司登記（開放資料 API）"]
    end

    subgraph LOCAL["本地／開發主機（Docker Compose）"]
        direction TB
        subgraph ETL["ETL 模組（Python + pandas）"]
            direction LR
            EA["Extractor A<br/>PCC 爬蟲"]
            EB["Extractor B<br/>g0v API"]
            EC["Extractor C<br/>商工 API"]
            TR["Transformer<br/>清洗／去重／關聯"]
            LD["Loader<br/>UPSERT"]
            EA --> TR
            EB --> TR
            EC --> TR
            TR --> LD
        end

        PG[("主庫 PostgreSQL 16<br/>schema: staging / core / ops")]
        API["FastAPI 服務<br/>/tender/search、/tender/trend、<br/>/tender/vendor、/docs"]
        DASH["Streamlit Dashboard<br/>5+ 張 Plotly 圖表與篩選"]
        OPS["維運腳本<br/>sync / restore / verify"]
    end

    subgraph CLOUD["GCP（雲端備援）"]
        CSQL[("Cloud SQL<br/>PostgreSQL 16 備援庫")]
        GCS[["Cloud Storage<br/>完整備份檔 .dump"]]
    end

    USER(["👤 商機分析者"])

    PCC --> EA
    G0V --> EB
    GCIS --> EC
    LD --> PG

    PG -- "pg_dump -Fc" --> OPS
    OPS -- "上傳備份檔" --> GCS
    OPS -- "pg_restore（經 Cloud SQL Auth Proxy）" --> CSQL

    API -- "正常：主庫連線" --> PG
    API -. "故障時手動切換" .-> CSQL
    DASH -- "HTTP JSON" --> API
    USER --> DASH
    USER -. "Swagger 試打" .-> API
```

**架構重點：**

| 重點 | 說明 |
|---|---|
| 三個 Extractor 互相獨立 | 依切片負責制，Mars、Tim、Kelly 各負責一個 Extractor，可平行開發、同時執行（NFR-04）。商工 Extractor 以「邊收邊查」方式消化 g0v 陸續產出的統編 |
| 資料庫分三個 schema | `staging` 放原始資料、`core` 放清洗後的資料、`ops` 放 ETL 紀錄 |
| Dashboard 不直接連資料庫 | 一律透過 API 取資料，切換資料庫時 Dashboard 不需要改 |
| API 連線目標由設定決定 | 以環境變數 `DB_TARGET=primary｜backup` 選擇主庫或備援庫，切換時只需改設定並重啟 |
| 備援是「完整同步」 | 以 `pg_dump`／`pg_restore` 做完整同步，符合專題「至少一次完整同步」的要求 |

---

## 7. API Sequence Diagram（API 序列圖）

### 7.1 API 規格總覽

> 專題說明中的 `/tender/search1` 推測為筆誤，本設計使用 `/tender/search`。【待確認】

| 方法 | 路徑 | 用途 | 對應需求 |
|---|---|---|---|
| GET | `/tender/search` | 標案搜尋（關鍵字＋篩選＋分頁） | FR-01 |
| GET | `/tender/{tender_id}` | 標案詳情（含決標與得標廠商） | FR-02 |
| GET | `/tender/trend` | 採購趨勢（時間序列或依機關／類別分組） | FR-03 |
| GET | `/tender/vendor` | 得標廠商比較或排行 | FR-04 |
| GET | `/health` | 健康檢查，回報目前連線的是主庫或備援庫【待決策：是否保留】 | FR-11 |

> 錯誤回應採 FastAPI 預設格式（`{"detail": ...}`）。
>
> FastAPI 依宣告順序比對路由，`/tender/search`、`/tender/trend`、`/tender/vendor` 必須宣告在 `/tender/{tender_id}` **之前**，否則 `trend` 會被當成 `tender_id` 而回傳 422。

#### `GET /tender/search`

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `keyword` | string | 否 | 標案名稱關鍵字（`pg_trgm` 模糊比對） |
| `agency` | string | 否 | 機關代碼【待決策：代碼或名稱】 |
| `category` | string | 否 | 標案類別（系統開發／維護／資訊服務…） |
| `year_from`、`year_to` | int | 否 | 公告年度區間，西元年（預設 2024 至今年） |
| `budget_min`、`budget_max` | int | 否 | 預算區間（元） |
| `status` | enum | 否 | `open`（招標中）、`awarded`（已決標）、`failed`（流標／廢標） |
| `sort` | enum | 否 | `announce_date`（預設）、`budget_amount`、`bid_deadline` |
| `order` | enum | 否 | `desc`（預設）、`asc` |
| `page`、`page_size` | int | 否 | 預設 1／20，`page_size` 上限 100 |

```json
{
  "items": [
    {
      "tender_id": 10231,
      "agency_code": "3.79.1",
      "agency_name": "某市政府資訊局",
      "case_no": "113-IT-025",
      "title": "113年度資訊系統維護案",
      "category": "維護",
      "budget_amount": 4800000,
      "announce_date": "2024-03-12",
      "bid_deadline": "2024-03-27T17:00:00+08:00",
      "status": "awarded",
      "award_amount": 4350000,
      "award_rate": 0.906,
      "vendors": [{ "tax_id": "12345678", "name": "某資訊股份有限公司" }]
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

#### `GET /tender/trend`

| 參數 | 型別 | 說明 |
|---|---|---|
| `granularity` | enum | `month`（預設）、`quarter`、`year` |
| `group_by` | enum | `none`（預設，回傳時間序列）、`agency`、`category`（回傳分組排行） |
| `year_from`、`year_to`、`agency`、`category` | — | 篩選條件 |
| `top` | int | `group_by` 不為 `none` 時取前 N 名，預設 10 |

回應：`[{ "period" 或 "group", "tender_count", "budget_total", "award_count", "award_total", "avg_award_rate" }]`

#### `GET /tender/vendor`

| 參數 | 型別 | 說明 |
|---|---|---|
| `ubn` | string | 單一統編；有給時為「明細模式」 |
| `tax_ids` | string | 以逗號分隔的統編，1–5 個；有給時為「比較模式」 |
| `top` | int | `ubn`、`tax_ids` 都沒給時為「排行模式」，回傳得標總額前 N 名，預設 10 |
| `year_from`、`year_to`、`agency` | — | 篩選條件 |

三種模式擇一：`ubn` 與 `tax_ids` 同時給時回傳 400。佔位廠商 `00000000` 不列入排行。

- 排行模式、比較模式回應：`[{ "tax_id", "name", "capital_amount", "award_count", "award_total", "avg_award_rate", "top_agencies": [{ "agency_name", "award_count", "award_total" }] }]`
- 明細模式回應：與上述單筆相同，另加 `"awards": [{ "tender_id", "case_no", "title", "agency_name", "award_date", "award_amount" }]`；統編不存在時回傳 404

#### 錯誤格式

| 狀態碼 | 情況 |
|---|---|
| 400 | 參數組合不合理（例如 `year_from > year_to`、`tax_ids` 超過 5 個、`ubn` 與 `tax_ids` 同時給） |
| 404 | `tender_id` 或 `ubn` 不存在 |
| 422 | 參數型別錯誤（FastAPI 自動處理） |
| 503 | 資料庫無法連線 |

### 7.2 序列圖：搜尋標案並查看得標廠商

```mermaid
sequenceDiagram
    autonumber
    actor U as 商機分析者
    participant D as Streamlit Dashboard
    participant A as FastAPI Router
    participant S as TenderService
    participant R as TenderRepository
    participant DB as PostgreSQL（目前 DB_TARGET）

    U->>D: 輸入關鍵字「資安」，選擇 2025 年
    D->>A: GET /tender/search?keyword=資安&year_from=2025&year_to=2025
    A->>A: Pydantic 驗證參數
    alt 參數不合法
        A-->>D: 422 錯誤欄位說明
    else 參數合法
        A->>S: search(criteria)
        S->>R: find_tenders(criteria, page)
        R->>DB: SELECT tender LEFT JOIN award ... WHERE title % '資安' ... LIMIT 20
        DB-->>R: rows + total
        R-->>S: list[TenderRow], total
        S->>S: 計算決標率、組合廠商清單
        S-->>A: SearchResult
        A-->>D: 200 { items, total, page }
    end
    D-->>U: 顯示標案列表

    U->>D: 勾選 3 家得標廠商進行比較
    D->>A: GET /tender/vendor?tax_ids=11111111,22222222,33333333
    A->>S: compare_vendors(tax_ids)
    S->>R: aggregate_by_vendor(tax_ids)
    R->>DB: SELECT ... FROM award_vendor JOIN award JOIN vendor GROUP BY tax_id
    DB-->>R: 統計結果
    R-->>S: list[VendorStats]
    S-->>A: list[VendorStats]
    A-->>D: 200 [ ... ]
    D-->>U: 顯示廠商比較圖
```

### 7.3 序列圖：雲端同步、還原驗證與主庫故障手動切換

```mermaid
sequenceDiagram
    autonumber
    actor O as 系統維運者
    participant SH as 維運腳本
    participant P as 主庫 PostgreSQL
    participant G as Cloud Storage
    participant C as Cloud SQL 備援庫
    participant A as FastAPI

    Note over O,C: ① 完整同步（FR-09）
    O->>SH: ./ops/sync_to_cloud.sh
    SH->>P: pg_dump -Fc tender_db
    P-->>SH: tender_YYYYMMDD.dump
    SH->>G: 上傳備份檔
    SH->>C: pg_restore --clean --if-exists（經 Auth Proxy）
    SH->>P: 各資料表 COUNT(*)
    SH->>C: 各資料表 COUNT(*)
    SH-->>O: 筆數比對報告（全部一致才算成功）

    Note over O,C: ② 還原演練（FR-10）
    O->>SH: ./ops/restore_drill.sh tender_YYYYMMDD.dump
    SH->>G: 下載備份檔
    SH->>P: 建立 tender_restore_test 並 pg_restore
    SH-->>O: 與 tender_db 筆數比對結果

    Note over O,A: ③ 主庫故障手動切換（FR-11）
    O->>P: docker stop postgres（模擬故障）
    O->>A: GET /health
    A-->>O: 503 { db_ok: false, db_target: "primary" }
    O->>A: 修改 .env：DB_TARGET=backup，重新啟動 API
    A->>C: 建立連線
    O->>A: GET /health
    A-->>O: 200 { db_ok: true, db_target: "backup" }
    O->>A: GET /tender/search（抽查結果與故障前一致）
```

**切換期間的規則：**

1. 切換到備援庫後**暫停 ETL**，備援庫只供讀取，避免主備資料分歧。
2. 主庫修復後，先確認主庫資料完整（必要時以最新備份檔還原），再把 `DB_TARGET` 改回 `primary`。
3. `pg_dump` 的版本必須大於或等於資料庫版本，所以主庫、備援庫、維運主機都統一使用 PostgreSQL 16。
4. 每次演練都要記錄時間點與結果，作為簡報中「碰到困難以及如何解決」的素材。

---

## 8. ERD（實體關係圖）

```mermaid
erDiagram
    AGENCY ||--o{ TENDER : "招標"
    TENDER ||--o| AWARD : "決標"
    AWARD ||--|{ AWARD_VENDOR : "得標廠商（含共同投標）"
    VENDOR ||--o{ AWARD_VENDOR : "得標"

    AGENCY {
        varchar agency_code PK "機關代碼"
        text agency_name "機關名稱"
        timestamptz updated_at
    }

    TENDER {
        bigint tender_id PK
        varchar agency_code FK "機關代碼"
        varchar case_no "標案案號，與 agency_code 組成 UK"
        text title "標案名稱"
        varchar category "系統開發、維護、資訊服務等"
        varchar category_code "電子採購網標的分類代碼"
        varchar tender_method "招標方式"
        numeric budget_amount "預算金額（元），NUMERIC(18,2)"
        date announce_date "公告日期"
        timestamptz bid_deadline "截止投標"
        varchar status "open、awarded、failed"
        text source_url "原始公告網址"
        timestamptz updated_at
    }

    AWARD {
        bigint award_id PK
        bigint tender_id FK "可為空：對不到招標的孤兒決標"
        varchar agency_code "原始機關代碼，供後續補關聯"
        varchar case_no "原始案號，供後續補關聯"
        date award_date "決標日期"
        numeric award_amount "決標金額（元），NUMERIC(18,2)"
        int bidder_count "投標廠商數"
        boolean is_linked "是否成功關聯招標"
        text source_url
        timestamptz updated_at
    }

    AWARD_VENDOR {
        bigint award_vendor_id PK
        bigint award_id FK
        char vendor_tax_id FK "統一編號；查無時為佔位廠商 00000000"
        text vendor_name_raw "決標資料上的原始廠商名稱"
        numeric vendor_amount "個別得標金額，可為空"
    }

    VENDOR {
        char tax_id PK "統一編號（8 碼）；00000000 為佔位廠商 UNKNOWN"
        text company_name "公司名稱"
        varchar company_status "核准設立、解散等"
        numeric capital_amount "資本額（元）"
        text representative "代表人"
        text address "公司地址"
        date setup_date "設立日期"
        timestamptz updated_at
    }

    INGEST_LOG {
        bigint id PK
        uuid run_id "同一次執行的批次編號"
        varchar source "pcc、g0v、gcis"
        varchar log_type "run_summary、rejected、orphan_award、placeholder_vendor"
        varchar status "success、partial、failed（run_summary 使用）"
        int rows_fetched "run_summary 使用"
        int rows_loaded "run_summary 使用"
        int rows_rejected "run_summary 使用"
        varchar record_key "例：機關代碼+案號、統編"
        text reason "拒絕或標記原因"
        jsonb raw_payload "原始資料，方便除錯"
        timestamptz created_at
    }
```

### 8.1 Schema 規劃

| Schema | 資料表 | 用途 |
|---|---|---|
| `staging` | `raw_pcc_tender`、`raw_g0v_award`、`raw_gcis_company` | 保存每次擷取的原始資料（`run_id`、`fetched_at`、`payload jsonb`）。歷次公告紀錄保留在這裡（BR-05） |
| `core` | `agency`、`tender`、`award`、`award_vendor`、`vendor` | 清洗後的分析資料，API 只讀這個 schema |
| `ops` | `ingest_log` | 匯入紀錄：每次執行的摘要，以及拒絕資料、孤兒決標、佔位廠商的明細（FR-08） |

**一個 database、三個 schema：** 三個 schema 都在同一個 database `tender_db` 裡，不是三個 database。schema 的作用類似資料夾，用來分類資料表，查詢時以 `schema.資料表` 指定，例如 `core.tender`。

```text
PostgreSQL 伺服器
└── database：tender_db          ← 連線字串指定到這一層
    ├── schema：staging
    ├── schema：core
    └── schema：ops
```

選擇 schema 而不是拆成多個 database，原因如下：

| 考量 | 三個 schema（採用） | 三個 database |
|---|---|---|
| 連線 | 一條連線即可存取全部 | 每個 database 各需一條連線 |
| 跨區查詢 | ETL 可直接從 `staging` 讀、寫入 `core`，也能直接 JOIN | PostgreSQL 不能直接跨 database 查詢，需加裝 `dblink` 或 FDW |
| 雲端備援 | 一次 `pg_dump tender_db` 備份全部 | 需分三次備份、三次還原 |
| 權限控管 | 以 schema 為單位授權即可 | 做得到，但設定較繁瑣 |

### 8.1.1 資料庫帳號與權限

依最小權限原則建立三個帳號（PostgreSQL 的 role），讓 API 即使有 bug 也無法修改資料：

| 帳號 | 使用者 | `staging` | `core` | `ops` |
|---|---|---|---|---|
| `tender_owner` | Alembic migration、維運腳本 | 擁有者（可建表、改結構） | 擁有者 | 擁有者 |
| `tender_etl` | ETL 程式 | 讀寫 | 讀寫 | 讀寫 |
| `tender_api` | FastAPI | 無權限 | **只能讀取（SELECT）** | 無權限 |

```sql
-- 由 tender_owner 執行（密碼由環境變數或密碼管理工具提供，不寫進程式碼）
CREATE ROLE tender_etl LOGIN;
CREATE ROLE tender_api LOGIN;

-- ETL：三個 schema 都可讀寫
GRANT USAGE ON SCHEMA staging, core, ops TO tender_etl;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA staging, core, ops TO tender_etl;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA staging, core, ops TO tender_etl;

-- API：只能讀 core
GRANT USAGE ON SCHEMA core TO tender_api;
GRANT SELECT ON ALL TABLES IN SCHEMA core TO tender_api;

-- 之後 migration 新增的資料表自動套用相同權限
ALTER DEFAULT PRIVILEGES FOR ROLE tender_owner IN SCHEMA staging, core, ops
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO tender_etl;
ALTER DEFAULT PRIVILEGES FOR ROLE tender_owner IN SCHEMA staging, core, ops
    GRANT USAGE, SELECT ON SEQUENCES TO tender_etl;
ALTER DEFAULT PRIVILEGES FOR ROLE tender_owner IN SCHEMA core
    GRANT SELECT ON TABLES TO tender_api;
```

**注意事項：**

- `GRANT ... ON ALL TABLES` 只對**當下已存在**的資料表有效，所以要搭配 `ALTER DEFAULT PRIVILEGES`，否則之後新增的資料表 API 會讀不到。
- 帳號（role）屬於整個 PostgreSQL 伺服器，**不包含在 `pg_dump tender_db` 的備份檔裡**；但 GRANT 權限設定會包含在內。所以雲端備援庫必須**先建立同名的三個帳號**，再執行 `pg_restore`，否則權限設定會還原失敗。這一步寫進 `ops/sync_to_cloud.sh` 的前置檢查。
- 切換到備援庫時，API 仍使用 `tender_api` 帳號連線，權限與主庫相同。

### 8.2 關鍵約束與索引

| 資料表 | 約束／索引 | 目的 |
|---|---|---|
| `tender` | `UNIQUE (agency_code, case_no)` | 落實 BR-03，並作為 UPSERT 的衝突鍵 |
| `tender` | `INDEX (announce_date)`、`INDEX (budget_amount)` | 日期區間與預算排序 |
| `tender` | `GIN (title gin_trgm_ops)` | 中文關鍵字模糊搜尋（需啟用 `pg_trgm`） |
| `award` | `UNIQUE (agency_code, case_no, award_date)` | 決標去重；同案多次決標（分批）時仍可區分 |
| `award` | `INDEX (tender_id)`、`INDEX (award_date)` | 關聯查詢與趨勢統計 |
| `award_vendor` | `INDEX (vendor_tax_id)` | 廠商比較 |
| 金額欄位 | `NUMERIC(18,2)`、`CHECK (amount >= 0)` | BR-07 |
| `vendor` | 建表時預先寫入 `('00000000', 'UNKNOWN')` | 佔位廠商，讓查無統編的得標紀錄仍符合外鍵（BR-04） |
| `ingest_log` | `INDEX (run_id)`、`INDEX (log_type, created_at)` | 查詢單次執行結果與各類明細 |

> **關聯策略：** 決標先以 `(agency_code, case_no)` 對 `tender`，成功則填 `tender_id` 並設 `is_linked = true`；失敗時 `tender_id` 留空，原始鍵保留在 `award` 上，日後招標資料補進來時可以重跑關聯（BR-06）。

---

## 9. Software Architecture（軟體架構）

針對本系統內部展開分層與套件。

```mermaid
flowchart TB
    subgraph PRES["Presentation Layer 展示層"]
        direction LR
        ST["dashboard/<br/>Streamlit pages"]
        CH["dashboard/charts.py<br/>Plotly 圖表元件"]
        AC["dashboard/api_client.py<br/>呼叫 REST API"]
        ST --> CH
        ST --> AC
    end

    subgraph APIL["API Layer 介面層（FastAPI）"]
        direction LR
        RT["api/routers/<br/>tender.py、health.py"]
        SC["api/schemas/<br/>Pydantic 請求／回應模型"]
        RT --> SC
    end

    subgraph SVC["Service Layer 服務層"]
        direction LR
        TS["TenderService"]
        TDS["TrendService"]
        VS["VendorService"]
    end

    subgraph REPO["Repository Layer 資料存取層"]
        direction LR
        TRP["TenderRepository"]
        ARP["AwardRepository"]
        VRP["VendorRepository"]
    end

    subgraph ETLP["ETL Package（獨立執行：python -m etl run --source pcc）"]
        direction LR
        EX["etl/extractors/<br/>pcc.py、g0v.py、gcis.py"]
        TF["etl/transformers/<br/>cleaning.py、linking.py"]
        LO["etl/loaders/<br/>postgres_loader.py"]
        PL["etl/pipeline.py"]
        PL --> EX
        PL --> TF
        PL --> LO
    end

    subgraph INFRA["Infrastructure Layer 基礎設施層"]
        direction LR
        CFG["common/config.py<br/>pydantic-settings、DB_TARGET"]
        DBM["common/db.py<br/>Engine／Session 工廠"]
        MOD["common/models.py<br/>SQLAlchemy ORM 模型"]
        MIG["migrations/<br/>Alembic"]
        LOG["common/logging.py"]
    end

    subgraph OPSL["Ops 維運"]
        OPS1["ops/sync_to_cloud.sh"]
        OPS2["ops/restore_drill.sh"]
        OPS3["ops/verify_counts.py"]
    end

    AC -- HTTP --> RT
    RT --> TS
    RT --> TDS
    RT --> VS
    TS --> TRP
    TDS --> TRP
    TDS --> ARP
    VS --> VRP
    VS --> ARP
    TRP --> DBM
    ARP --> DBM
    VRP --> DBM
    LO --> DBM
    DBM --> CFG
    TRP --> MOD
    LO --> MOD
    OPS3 --> CFG
```

### 9.1 各層職責

| 層次 | 職責 | 不應該做的事 |
|---|---|---|
| Presentation | 篩選元件、圖表呈現、呼叫 API | 直接連資料庫、寫商業邏輯 |
| API | 路由、參數驗證、HTTP 狀態碼、Swagger 文件 | 寫 SQL |
| Service | 商業邏輯：決標率計算、廠商統計、參數合理性檢查 | 處理 HTTP 細節 |
| Repository | SQL 查詢與 ORM 操作 | 商業判斷 |
| ETL | 擷取、清洗、關聯、匯入；與 API 共用 `common/` 的模型與連線 | 被 API 呼叫（ETL 是獨立程序） |
| Infrastructure | 設定、連線、ORM 模型、Migration、Log | — |

### 9.2 專案目錄結構

```text
projectzero/
├── AGENTS.md
├── README.md
├── docker-compose.yml          # postgres、api、dashboard
├── .env.example                # DB_TARGET 與各帳號的連線字串（不含真實密碼）
├── common/
│   ├── config.py
│   ├── db.py
│   ├── models.py
│   └── logging.py
├── migrations/                 # Alembic
├── etl/
│   ├── __main__.py             # CLI：python -m etl run --source pcc|g0v|gcis|all
│   ├── pipeline.py
│   ├── extractors/
│   │   ├── base.py
│   │   ├── pcc.py              # 政府電子採購網
│   │   ├── g0v.py              # g0v 決標資料
│   │   └── gcis.py             # 經濟部商工資料
│   ├── transformers/
│   │   ├── cleaning.py
│   │   ├── it_service_filter.py
│   │   └── linking.py
│   └── loaders/
│       └── postgres_loader.py
├── api/
│   ├── main.py
│   ├── routers/
│   │   ├── tender.py
│   │   └── health.py
│   ├── schemas/
│   ├── services/
│   └── repositories/
├── dashboard/
│   ├── app.py
│   ├── charts.py
│   └── api_client.py
├── ops/
│   ├── sync_to_cloud.sh
│   ├── restore_drill.sh
│   └── verify_counts.py
├── tests/
│   ├── etl/
│   └── api/
└── docs/
    ├── SA-系統分析文件.md
    ├── SD-系統設計文件.md
    └── agents/
```

---

## 10. Class Diagram（類別圖）

### 10.1 ETL 模組

```mermaid
classDiagram
    class Extractor {
        <<abstract>>
        +source: str
        +extract(since: date, until: date) Iterator~RawRecord~
        #fetch(url: str) Response
        #retry_policy: RetryPolicy
    }
    class PccTenderExtractor {
        +extract(since, until) Iterator~RawRecord~
        -parse_list_page(html) list
        -parse_detail_page(html) dict
    }
    class G0vAwardExtractor {
        +extract(since, until) Iterator~RawRecord~
        -query_api(params) dict
    }
    class GcisCompanyExtractor {
        +extract_by_tax_ids(tax_ids: list~str~) Iterator~RawRecord~
    }
    class RawRecord {
        +source: str
        +record_key: str
        +payload: dict
        +fetched_at: datetime
    }
    class Transformer {
        +clean(df: DataFrame) DataFrame
        +filter_it_service(df: DataFrame) DataFrame
        +deduplicate(df: DataFrame, keys: list) DataFrame
        +validate(df: DataFrame) ValidationResult
    }
    class Linker {
        +link_award_to_tender(awards, tenders) DataFrame
        +collect_vendor_tax_ids(awards) list~str~
    }
    class ValidationResult {
        +valid: DataFrame
        +rejected: DataFrame
    }
    class PostgresLoader {
        +upsert(table: str, df: DataFrame, conflict_keys: list) int
        +save_raw(records: list~RawRecord~) int
    }
    class IngestLogger {
        +start_run(source: str) UUID
        +log(run_id: UUID, log_type: str, record_key: str, reason: str, payload: dict) void
        +finish_run(run_id: UUID, stats: RunStats, status: str) void
    }
    class Pipeline {
        +run(source: str, since: date, until: date) RunStats
    }

    Extractor <|-- PccTenderExtractor
    Extractor <|-- G0vAwardExtractor
    Extractor <|-- GcisCompanyExtractor
    Extractor ..> RawRecord : 產生
    Transformer ..> ValidationResult : 回傳
    Pipeline o-- Extractor
    Pipeline o-- Transformer
    Pipeline o-- Linker
    Pipeline o-- PostgresLoader
    Pipeline o-- IngestLogger
```

> 新增資料來源時，只需新增一個 `Extractor` 子類別並註冊到 `Pipeline`，其他模組不用改（NFR-04）。

### 10.2 API 與資料模型

```mermaid
classDiagram
    class Tender {
        +tender_id: int
        +agency_code: str
        +case_no: str
        +title: str
        +category: str
        +budget_amount: Decimal
        +announce_date: date
        +bid_deadline: datetime
        +status: TenderStatus
        +award: Award
    }
    class Award {
        +award_id: int
        +tender_id: int
        +award_date: date
        +award_amount: Decimal
        +is_linked: bool
        +vendors: list~AwardVendor~
        +award_rate(budget: Decimal) float
    }
    class AwardVendor {
        +award_vendor_id: int
        +vendor_tax_id: str
        +vendor_name_raw: str
    }
    class Vendor {
        +tax_id: str
        +company_name: str
        +capital_amount: Decimal
        +is_placeholder() bool
    }
    class Agency {
        +agency_code: str
        +agency_name: str
    }
    class SearchCriteria {
        +keyword: str
        +agency: str
        +year_from: int
        +year_to: int
        +budget_min: Decimal
        +budget_max: Decimal
        +status: TenderStatus
        +sort: str
        +page: int
        +page_size: int
    }
    class TenderService {
        +search(criteria: SearchCriteria) SearchResult
        +get_detail(tender_id: int) Tender
    }
    class TrendService {
        +get_trend(granularity, group_by, filters) list~TrendPoint~
    }
    class VendorService {
        +compare(tax_ids: list~str~, filters) list~VendorStats~
        +top(n: int, filters) list~VendorStats~
        +detail(ubn: str, filters) VendorDetail
    }
    class TenderRepository {
        +find(criteria: SearchCriteria) tuple
        +get(tender_id: int) Tender
        +aggregate_by_period(granularity, filters) list
    }
    class VendorRepository {
        +aggregate_by_vendor(tax_ids, filters) list
    }
    class SessionFactory {
        +db_target: str
        +get_session() Session
    }

    Agency "1" --> "0..*" Tender : 招標
    Tender "1" --> "0..1" Award : 決標
    Award "1" --> "1..*" AwardVendor : 得標
    AwardVendor "0..*" --> "0..1" Vendor : 統編對應
    TenderService --> TenderRepository
    TrendService --> TenderRepository
    VendorService --> VendorRepository
    TenderService ..> SearchCriteria
    TenderRepository --> SessionFactory
    VendorRepository --> SessionFactory
```

---

## 11. Dashboard 設計

Dashboard 只透過 API 取資料。左側為共用篩選列，右側為圖表區，篩選變更時所有圖表連動（FR-05）。

**共用篩選：** 日期區間、機關、標案類別、關鍵字

| # | 圖表 | 類型 | 資料來源 API |
|---|---|---|---|
| 1 | 每月標案件數與預算總額趨勢 | 長條＋折線雙軸 | `/tender/trend?granularity=month` |
| 2 | 採購金額前 10 大機關 | 橫向長條 | `/tender/trend?group_by=agency&top=10` |
| 3 | 標案類別占比 | 圓環圖 | `/tender/trend?group_by=category` |
| 4 | 得標金額前 10 大廠商 | 橫向長條 | `/tender/vendor?top=10` |
| 5 | 廠商比較（件數、金額、平均決標率） | 分組長條 | `/tender/vendor?tax_ids=...` |
| 6 | 平均決標率趨勢 | 折線 | `/tender/trend?granularity=quarter` |
| 7 | 標案搜尋結果 | 可排序表格 | `/tender/search` |

---

## 12. 部署與設定

### 12.1 環境變數（`.env.example`）

```dotenv
DB_TARGET=primary                 # primary | backup，手動切換時修改此值

# API 使用 tender_api 帳號（只能讀 core）
PRIMARY_DB_URL=postgresql+psycopg://tender_api:CHANGE_ME@localhost:5432/tender_db
BACKUP_DB_URL=postgresql+psycopg://tender_api:CHANGE_ME@127.0.0.1:6543/tender_db   # 經 Cloud SQL Auth Proxy

# ETL 使用 tender_etl 帳號（三個 schema 皆可讀寫）；切換到備援庫期間暫停 ETL
ETL_DB_URL=postgresql+psycopg://tender_etl:CHANGE_ME@localhost:5432/tender_db

# Alembic migration 與維運腳本使用 tender_owner 帳號
OWNER_DB_URL=postgresql+psycopg://tender_owner:CHANGE_ME@localhost:5432/tender_db

API_BASE_URL=http://localhost:8000
```

> API、ETL、migration 各用不同帳號連到同一個 `tender_db`，權限分工見第 8.1.1 節。

> 真實的 `.env` 必須加入 `.gitignore`，不得提交（NFR-05）。Cloud SQL 只允許經 Auth Proxy 連線，不開放公開 IP 存取。

### 12.2 執行方式

```bash
docker compose up -d postgres
```

```bash
alembic upgrade head
```

```bash
python -m etl run --source all --since 2024-01-01
```

```bash
uvicorn api.main:app --reload
```

```bash
streamlit run dashboard/app.py
```

---

## 13. 測試策略

| 層次 | 測試內容 | 工具 |
|---|---|---|
| ETL 單元測試 | 民國年轉換、金額解析、資訊服務篩選、去重、案號關聯（含跨機關同案號） | pytest + 固定的樣本 HTML／JSON |
| ETL 整合測試 | 同一批資料跑兩次，筆數不增加（可重複執行） | pytest + 測試用 PostgreSQL |
| API 測試 | 各端點參數驗證、分頁、錯誤碼、路由順序 | pytest + FastAPI TestClient |
| 備援驗證 | 同步後筆數一致、還原後筆數一致、切換後 API 正常 | `ops/verify_counts.py` + 演練紀錄 |

---

## 14. 待確認事項

| 編號 | 項目 | 目前假設 |
|---|---|---|
| D-01 | 雲端平台 | GCP Cloud SQL + Cloud Storage |
| D-02 | Dashboard 工具 | Streamlit + Plotly |
| D-03 | `/tender/search1` 是否為筆誤 | 使用 `/tender/search` |
| D-04 | 資訊服務類別代碼 | 由負責擷取政府電子採購網的成員確認，搭配關鍵字輔助 |
| D-05 | g0v 資料授權 | 開工前確認並記錄 |
| D-06 | 同步頻率 | 專題只要求至少一次完整同步；建議每次 ETL 完成後手動執行一次 |

> 與 repo 規劃書之間的衝突與其他待決策項目，見 [待決策項目-SD與規劃書.md](待決策項目-SD與規劃書.md)。
