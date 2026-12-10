# ER 圖（草稿 v2.2，2026-12-10）

PostgreSQL：一個資料庫 `tender_db`，內含 staging / core / ops 三個 schema。

staging 與 core 之間不設外鍵：staging 每次清空重灌，追溯用自然鍵
（core.award.notice_no ↔ staging.raw_award."決標公告編號"）。

```mermaid
erDiagram
    %% ---------- ops ----------
    INGEST_RUN ||--o{ LOAD_ISSUE_LOG : "記錄問題"
    INGEST_RUN {
        int run_id PK
        varchar source_name "pcc/pcc_tender/g0v/gcis"
        varchar source_file
        char source_md5 "檔案或資料夾指紋"
        int row_count
        varchar status "running/success/failed"
        timestamptz started_at
        timestamptz finished_at
    }
    LOAD_ISSUE_LOG {
        int issue_id PK
        int run_id FK
        varchar severity "error/warning"
        varchar log_type "含 ubn_corrected"
        varchar ref_key
        text message
    }

    %% ---------- staging（無外鍵） ----------
    RAW_AWARD {
        int raw_id PK
        varchar source_file
        text 決標公告編號 "18 欄原樣，全部 TEXT"
    }
    RAW_G0V_NOTICE {
        int raw_id PK
        text unit_id
        text job_number
        jsonb payload
    }
    RAW_PCC_TENDER {
        int raw_id PK
        text 機關名稱
        text 標案案號
        text 招標公告編號 "11 欄原樣，全部 TEXT"
    }
    RAW_GCIS_COMPANY {
        int raw_id PK
        text ubn
        text query_status
        jsonb payload "不含負責人、地址"
    }

    %% ---------- core ----------
    AGENCY ||--o{ TENDER_CASE : "機關"
    CATEGORY ||--o{ TENDER_CASE : "標的分類"
    TENDER_CASE ||--|{ AWARD : "一案可多則決標"
    AWARD ||--|{ AWARD_VENDOR : "多家得標拆列"
    VENDOR ||--o{ AWARD_VENDOR : "統編"
    AWARD ||--o{ AWARD_FLAG : "旗標"
    FLAG_TYPE ||--o{ AWARD_FLAG : "旗標種類"

    AGENCY {
        varchar agency_code PK
        varchar agency_name
    }
    CATEGORY {
        varchar category_code PK
        varchar category_name
    }
    TENDER_CASE {
        varchar tender_id PK "agency_code|case_no，自動算出"
        varchar agency_code FK
        varchar case_no
        varchar title
        varchar category_code FK
        varchar tender_method
        date tender_announce_date "第一次招標公告日"
        date bid_deadline "截止投標"
        varchar tender_notice_status "found/pending/not_applicable/not_found"
    }
    AWARD {
        varchar notice_no PK "決標公告編號"
        varchar tender_id FK "例 3.15.86|A0S231931"
        date announce_date
        date award_date
        varchar award_method
        numeric award_amount
        numeric budget_amount "決標公告上的預算"
        smallint bidder_count
        boolean is_corrected
        text source_url
    }
    FLAG_TYPE {
        varchar flag_code PK
        varchar description
    }
    AWARD_FLAG {
        varchar notice_no PK, FK
        varchar flag_code PK, FK
        text detail "僅 2 種旗標必填"
    }
    VENDOR {
        char vendor_ubn PK "00000000=佔位"
        varchar vendor_name
        varchar name_type
        boolean checksum_ok
        boolean gcis_found
        varchar gcis_company_name
        varchar gcis_status
        numeric capital_amount
        date setup_date
        timestamptz gcis_checked_at
        varchar verify_result
    }
    AWARD_VENDOR {
        varchar notice_no PK, FK
        smallint seq PK
        char vendor_ubn FK "已改正打錯的統編"
        varchar vendor_name_raw
        varchar vendor_ubn_raw "公告原值"
        varchar name_match
    }
```

分析 view：`core.v_vendor_award_stats`：單獨得標才算排名，共同得標另列，排除 00000000。
