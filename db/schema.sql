-- =====================================================================
-- 政府資訊類決標資料庫 schema（草稿 v2.1，2026-12-09）
-- PostgreSQL：一個資料庫 tender_db，內含三個 schema
-- staging = 原始資料：只從 data/raw 的檔案「全量重灌」，值全部文字
-- core    = 清洗後資料：型別正確、主外鍵相連
-- ops     = 匯入紀錄
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS ops;

-- =====================================================================
-- ops：匯入紀錄
-- =====================================================================

-- 每次匯入一列
CREATE TABLE ops.ingest_run (
    run_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_name   VARCHAR(20)  NOT NULL,          -- pcc / pcc_tender / g0v / gcis
    source_file   VARCHAR(200),                   -- 匯入的檔名
    source_md5    CHAR(32),                       -- 來源指紋，發現同一來源重複匯入（算法見下方 COMMENT）
    row_count     INTEGER,                        -- 匯入幾列
    status        VARCHAR(10)  NOT NULL DEFAULT 'running',
    started_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    finished_at   TIMESTAMPTZ,
    CONSTRAINT ck_run_source CHECK (source_name IN ('pcc', 'pcc_tender', 'g0v', 'gcis')),
    CONSTRAINT ck_run_status CHECK (status IN ('running', 'success', 'failed'))
);
COMMENT ON COLUMN ops.ingest_run.source_md5 IS
    '來源是單一檔案：該檔的 MD5。來源是資料夾（g0v）：manifest MD5，'
    '只納入 *.json、排除隱藏檔，依相對路徑排序，每檔一行「相對路徑<TAB>檔案MD5<LF>」，'
    '再對整段文字（UTF-8）算 MD5。只用來偵測內容變動，不是資安用途。';

-- 匯入時發現的問題：error = 被擋下；warning = 有匯入但要注意
CREATE TABLE ops.load_issue_log (
    issue_id      INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id        INTEGER      NOT NULL REFERENCES ops.ingest_run (run_id),
    severity      VARCHAR(10)  NOT NULL,
    log_type      VARCHAR(30)  NOT NULL,
    ref_key       VARCHAR(100),                   -- 出問題的那筆，例如決標公告編號
    message       TEXT,
    created_at    TIMESTAMPTZ  NOT NULL DEFAULT now(),
    CONSTRAINT ck_issue_severity CHECK (severity IN ('error', 'warning')),
    CONSTRAINT ck_issue_type CHECK (log_type IN
        ('rejected', 'orphan_award', 'placeholder_vendor', 'unmapped_note',
         'ubn_corrected'))
);

-- =====================================================================
-- staging：原始資料（每次清空後從檔案全量重灌，不直接打 API）
-- =====================================================================

-- 決標資料 CSV，欄名照來源
CREATE TABLE staging.raw_award (
    raw_id            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_file       VARCHAR(200) NOT NULL,
    loaded_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    "決標公告編號"     TEXT,
    "機關名稱"         TEXT,
    "標案案號"         TEXT,
    "標案名稱"         TEXT,
    "標的分類"         TEXT,
    "招標方式"         TEXT,
    "公告日期"         TEXT,
    "決標金額"         TEXT,
    "得標廠商名稱"     TEXT,
    "得標廠商統編"     TEXT,
    "是否更正"         TEXT,
    "決標日期"         TEXT,
    "決標方式"         TEXT,
    "機關代碼"         TEXT,
    "預算金額"         TEXT,
    "投標廠商數"       TEXT,
    "原始公告網址"     TEXT,
    "資料備註"         TEXT
);
-- 追溯用：core.award.notice_no 對這裡的決標公告編號
CREATE INDEX ix_raw_award_notice ON staging.raw_award ("決標公告編號");

-- g0v 公告原始 JSON
CREATE TABLE staging.raw_g0v_notice (
    raw_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_file   VARCHAR(200) NOT NULL,
    loaded_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    unit_id       TEXT,                           -- 機關代碼
    job_number    TEXT,                           -- 案號
    notice_type   TEXT,                           -- 招標 / 決標 / 更正…
    payload       JSONB NOT NULL
);

-- 商工登記查詢結果（來源是 data/raw 的 jsonl 檔）
-- SD 決定不存負責人：匯入時拿掉 Responsible_Name，這裡再擋一次
CREATE TABLE staging.raw_gcis_company (
    raw_id        INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_file   VARCHAR(200) NOT NULL,
    loaded_at     TIMESTAMPTZ  NOT NULL DEFAULT now(),
    ubn           TEXT NOT NULL,
    query_status  TEXT,                           -- ok / not_found / platform_error
    queried_at    TIMESTAMPTZ,
    payload       JSONB,
    CONSTRAINT ck_gcis_no_responsible CHECK (payload IS NULL
        OR NOT jsonb_path_exists(payload, '$.**.Responsible_Name'))
);

-- 採購網「標的分類查詢」的招標公告列表：一則公告（一次傳輸的最新版本）一列，欄名照來源
-- 列表上每次傳輸只顯示最新版本；第一次公告被更正時，這裡只看得到更正公告與更正日
CREATE TABLE staging.raw_pcc_tender (
    raw_id            INTEGER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_file       VARCHAR(200) NOT NULL,
    loaded_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),
    "分類"             TEXT,
    "機關名稱"         TEXT,
    "標案案號"         TEXT,
    "是否更正"         TEXT,
    "標案名稱"         TEXT,
    "傳輸次數"         TEXT,
    "招標方式"         TEXT,
    "公告日期"         TEXT,
    "截止投標"         TEXT,
    "預算金額"         TEXT,
    "招標公告編號"     TEXT
);
CREATE INDEX ix_raw_pcc_tender_case ON staging.raw_pcc_tender ("機關名稱", "標案案號");

-- =====================================================================
-- core：清洗後資料
-- =====================================================================

-- 機關
CREATE TABLE core.agency (
    agency_code   VARCHAR(20)  PRIMARY KEY,       -- 例如 3.15.86，有小數點不能用數字型別
    agency_name   VARCHAR(100) NOT NULL           -- 同代碼多個名稱時取最新
);

-- 標的分類
CREATE TABLE core.category (
    category_code VARCHAR(3)   PRIMARY KEY,       -- 84 只有 2 碼，不用 CHAR(3) 以免補空白
    category_name VARCHAR(50)  NOT NULL
);

-- 標案：一個「機關代碼＋案號」一列（Mars 2026-12-09 決定）
-- tender_id = 機關代碼 + '|' + 案號，例如 3.15.86|A0S231931（與 API 契約 PR #49 一致）
--   由資料庫自動算出（generated column），不能手動填，所以永遠和兩欄一致
--   機關代碼只有數字、英文大寫和點，案號不准含 '|'，所以 '|' 一定切得開
-- 案號單獨會撞號（714 個案號跨機關重複），所以一定要和機關代碼合起來
CREATE TABLE core.tender_case (
    tender_id      VARCHAR(80)  GENERATED ALWAYS AS (agency_code || '|' || case_no) STORED PRIMARY KEY,
    agency_code    VARCHAR(20)  NOT NULL REFERENCES core.agency (agency_code),
    case_no        VARCHAR(50)  NOT NULL,
    title          VARCHAR(300) NOT NULL,
    category_code  VARCHAR(3)   NOT NULL REFERENCES core.category (category_code),
    tender_method  VARCHAR(50),                   -- 招標方式
    -- 第一次招標公告：傳輸次數最小的那一則，排除更正公告（規則見設計說明）
    tender_announce_date DATE,                    -- 第一次招標公告日；只有 found 才有值
    bid_deadline   DATE,                          -- 同一則公告的截止投標日；只有 found 才有值
    tender_notice_status VARCHAR(20) NOT NULL,    -- found / pending / not_applicable / not_found
    -- 招標公告的預算、公告日還沒抓，不放空欄；之後另建一對多的招標公告表（見設計說明 5.1）
    CONSTRAINT ck_tender_no_separator CHECK (position('|' in agency_code) = 0
                                         AND position('|' in case_no) = 0),
    -- found：取得第一次招標公告；pending：第一次公告已被更正，原公告日待查明細頁；
    -- not_applicable：限制性招標（未經公開評選或公開徵求），本來就沒有招標公告；
    -- not_found：應該有招標公告但沒查到
    CONSTRAINT ck_tender_notice_status CHECK (tender_notice_status IN
        ('found', 'pending', 'not_applicable', 'not_found')),
    -- 日期只有 found 才有值，其他狀態一律為 NULL，空值的原因由狀態說明
    CONSTRAINT ck_tender_notice_dates CHECK (
        (tender_notice_status = 'found')
            = (tender_announce_date IS NOT NULL AND bid_deadline IS NOT NULL)
        AND (tender_notice_status = 'found'
             OR (tender_announce_date IS NULL AND bid_deadline IS NULL))),
    CONSTRAINT ck_tender_deadline_order CHECK (bid_deadline IS NULL
        OR tender_announce_date IS NULL OR bid_deadline >= tender_announce_date)
);

-- 決標公告：一則一列（分批決標時一個標案有多則）
CREATE TABLE core.award (
    notice_no      VARCHAR(20)  PRIMARY KEY,      -- 決標公告編號，更正沿用同編號
    tender_id      VARCHAR(80)  NOT NULL          -- 例如 3.15.86|A0S231931
                   REFERENCES core.tender_case (tender_id),
    announce_date  DATE         NOT NULL,         -- 決標公告日期
    award_date     DATE,                          -- 決標日期
    award_method   VARCHAR(30),                   -- 決標方式
    award_amount   NUMERIC(18,2),                 -- 允許負值，用旗標標示
    budget_amount  NUMERIC(18,2),                 -- 決標公告上的預算（分批決標各批不同）
    bidder_count   SMALLINT,
    is_corrected   BOOLEAN      NOT NULL DEFAULT FALSE,
    source_url     TEXT,
    CONSTRAINT ck_award_budget CHECK (budget_amount IS NULL OR budget_amount >= 0)
);

-- 旗標種類
CREATE TABLE core.flag_type (
    flag_code      VARCHAR(30)  PRIMARY KEY,
    description    VARCHAR(100) NOT NULL
);

-- 決標公告的旗標：有疑義不刪除，只掛旗標；detail 放細節（取代原本的資料備註）
CREATE TABLE core.award_flag (
    notice_no      VARCHAR(20)  NOT NULL REFERENCES core.award (notice_no) ON DELETE CASCADE,
    flag_code      VARCHAR(30)  NOT NULL REFERENCES core.flag_type (flag_code),
    detail         TEXT,                          -- 例如分類不符時放公告內文分類 886
    PRIMARY KEY (notice_no, flag_code),
    -- 只有這兩種旗標有細節，而且一定要有；其他旗標不准填
    CONSTRAINT ck_flag_detail CHECK (
        (flag_code IN ('category_mismatch', 'unmapped_note')) = (detail IS NOT NULL))
);

-- 廠商：統編為主鍵；無效統編掛在佔位廠商 00000000
-- 不存負責人、地址
CREATE TABLE core.vendor (
    vendor_ubn        CHAR(8)      PRIMARY KEY,   -- 不能用數字型別，開頭 0 會消失
    vendor_name       VARCHAR(150) NOT NULL,      -- 採用名稱（商工名稱優先）
    name_type         VARCHAR(20),
    checksum_ok       BOOLEAN,                    -- 統編檢查碼（新制，除以 5）
    gcis_found        BOOLEAN,                    -- 商工登記是否查到
    gcis_company_name VARCHAR(150),
    gcis_status       VARCHAR(20),
    capital_amount    NUMERIC(18,0),
    setup_date        DATE,
    gcis_checked_at   TIMESTAMPTZ,                -- 商工資料只代表這一天
    verify_result     VARCHAR(50),
    CONSTRAINT ck_vendor_ubn CHECK (vendor_ubn ~ '^[0-9]{8}$'),
    CONSTRAINT ck_vendor_name_type CHECK (name_type IS NULL OR name_type IN
        ('公司', '分公司', '商號', '法人或機構', '可能為個人', '其他待確認')),
    CONSTRAINT ck_vendor_gcis_status CHECK (gcis_status IS NULL OR gcis_status IN
        ('核准設立', '核准登記', '解散', '合併解散', '廢止', '撤銷', '停業')),
    CONSTRAINT ck_vendor_verify CHECK (verify_result IS NULL OR verify_result IN
        ('通過',
         '通過（分公司，商工登記為總公司名稱）',
         '通過，但公司狀態非核准設立',
         '商工公司登記查無（非公司型態）',
         '待人工核對（名稱不一致，可能改名）',
         '待人工核對（公司名但查無）',
         '非8碼統編，未查詢',
         '佔位：原始統編非 8 碼或空白'))
);

-- 決標公告 × 得標廠商：多家得標拆列
-- 公告有更新時，在同一個交易內整組刪除重建，不逐列 UPSERT
-- 不放金額：多家得標只有總金額
CREATE TABLE core.award_vendor (
    notice_no        VARCHAR(20)  NOT NULL REFERENCES core.award (notice_no) ON DELETE CASCADE,
    seq              SMALLINT     NOT NULL,       -- 當次在公告中的順序
    vendor_ubn       CHAR(8)      NOT NULL REFERENCES core.vendor (vendor_ubn),
                                                  -- 清洗後的統編；人工確認打錯的已改成正確值
    vendor_name_raw  VARCHAR(150) NOT NULL,       -- 公告上的原始名稱
    vendor_ubn_raw   VARCHAR(150),                -- 公告上的原始統編（非 8 碼、打錯的都照存）
    name_match       VARCHAR(20),                 -- NULL = 商工未查到
    PRIMARY KEY (notice_no, seq),
    CONSTRAINT ck_av_name_match CHECK (name_match IS NULL OR name_match IN
        ('一致', '不一致', '分公司對總公司名稱'))
);
-- 同一公告的有效統編不可重複（佔位 00000000 可以重複）
CREATE UNIQUE INDEX uq_award_vendor_ubn ON core.award_vendor (notice_no, vendor_ubn)
    WHERE vendor_ubn <> '00000000';

-- =====================================================================
-- 索引
-- =====================================================================
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX ix_tender_title_trgm ON core.tender_case USING gin (title gin_trgm_ops);
CREATE INDEX ix_tender_category   ON core.tender_case (category_code);
CREATE INDEX ix_award_tender      ON core.award (tender_id);
CREATE INDEX ix_award_date        ON core.award (award_date);
CREATE INDEX ix_award_flag_code   ON core.award_flag (flag_code);
CREATE INDEX ix_award_vendor_ubn  ON core.award_vendor (vendor_ubn);

-- =====================================================================
-- 分析用 view：廠商得標統計
-- 規則（Mars 2026-12-09 決定 iii）：
--   單獨得標的金額才算進廠商排名；共同得標另外列件數與總額，不分攤
--   排除佔位廠商 00000000
-- =====================================================================
CREATE VIEW core.v_vendor_award_stats AS
WITH winner_count AS (
    SELECT notice_no, COUNT(*) AS n_winners
    FROM core.award_vendor
    GROUP BY notice_no
)
SELECT
    v.vendor_ubn,
    v.vendor_name,
    COUNT(*) FILTER (WHERE wc.n_winners = 1)                  AS solo_award_count,
    SUM(a.award_amount) FILTER (WHERE wc.n_winners = 1)       AS solo_award_amount,
    COUNT(*) FILTER (WHERE wc.n_winners > 1)                  AS joint_award_count,
    SUM(a.award_amount) FILTER (WHERE wc.n_winners > 1)       AS joint_award_total_amount
FROM core.award_vendor av
JOIN core.vendor v      ON v.vendor_ubn = av.vendor_ubn
JOIN core.award a       ON a.notice_no = av.notice_no
JOIN winner_count wc    ON wc.notice_no = av.notice_no
WHERE av.vendor_ubn <> '00000000'
GROUP BY v.vendor_ubn, v.vendor_name;

-- =====================================================================
-- 固定資料
-- =====================================================================
INSERT INTO core.vendor (vendor_ubn, vendor_name, verify_result)
VALUES ('00000000', 'UNKNOWN', '佔位：原始統編非 8 碼或空白');

INSERT INTO core.category (category_code, category_name) VALUES
    ('84',  '電腦及相關服務'),
    ('841', '與電腦硬體安裝有關之顧問服務'),
    ('842', '軟體執行服務'),
    ('843', '資料處理服務'),
    ('844', '資料庫服務'),
    ('845', '辦公室機器及設備(包括電腦)之維修服務'),
    ('849', '其他電腦服務');

INSERT INTO core.flag_type (flag_code, description) VALUES
    ('multi_winner',        '多家得標'),
    ('cat_845_repair',      '845 維修類'),
    ('office_machine',      '事務機類'),
    ('cat_843_no_it_word',  '843 無資訊詞'),
    ('category_mismatch',   '分類與內文不符'),
    ('award_before_2024',   '決標日早於 2024'),
    ('amount_invalid',      '決標金額空白或非正數'),
    ('amount_undisclosed',  '決標金額不公開'),
    ('budget_zero',         '預算為 0'),
    ('over_budget',         '決標高於預算'),
    ('over_budget_5x',      '決標達預算 5 倍'),
    ('unmapped_note',       '未分類的資料備註，原文放 detail');
