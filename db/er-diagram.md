# ER 圖（草稿 v2.1，2026-12-09）

PostgreSQL：一個資料庫 `tender_db`，內含 staging / core / ops 三個 schema。

staging 與 core 之間不設外鍵：staging 每次清空重灌，追溯用自然鍵
（core.award.notice_no ↔ staging.raw_award."決標公告編號"）。

```mermaid
erDiagram
    %% ---------- ops ----------
    INGEST_RUN ||--o{ LOAD_ISSUE_LOG : "記錄問題"
    INGEST_RUN {
        int run_id PK
        varchar source_name "pcc/g0v/gcis"
        varchar source_file
        char file_md5
        int row_count
        varchar status "running/success/failed"
        timestamptz started_at
        timestamptz finished_at
    }
    LOAD_ISSUE_LOG {
        int issue_id PK
        int run_id FK
        varchar severity "error/warning"
        varchar log_type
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
    RAW_GCIS_COMPANY {
        int raw_id PK
        text ubn
        text query_status
        jsonb payload "不含負責人"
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
        varchar tender_id PK "agency_code:case_no，自動算出"
        varchar agency_code FK
        varchar case_no
        varchar title
        varchar category_code FK
        varchar tender_method
        numeric budget_amount "招標公告預算"
        date tender_announce_date
        boolean has_tender_notice "NULL=還沒查"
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
        text detail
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
        char vendor_ubn FK
        varchar vendor_name_raw
        varchar vendor_ubn_raw
        char suggested_ubn
        varchar name_match
    }
```

分析 view：`core.v_vendor_award_stats`：單獨得標才算排名，共同得標另列，排除 00000000。
