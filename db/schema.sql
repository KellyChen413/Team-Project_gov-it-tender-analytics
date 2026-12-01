-- gov-it-tender-analytics 資料表（規劃書 v1.2 草稿）
-- 招標與決標以案號 case_no 關聯

CREATE TABLE vendor (
    ubn          CHAR(8) PRIMARY KEY,
    name         VARCHAR(200) NOT NULL,
    source_name  VARCHAR(20) NOT NULL,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT chk_vendor_ubn CHECK (ubn ~ '^[0-9]{8}$')
);

-- 無法對應統編時使用的佔位廠商，避免外鍵缺漏
INSERT INTO vendor (ubn, name, source_name) VALUES ('00000000', 'UNKNOWN', 'placeholder');

CREATE TABLE tender_case (
    case_no        VARCHAR(64) PRIMARY KEY,
    title          VARCHAR(500) NOT NULL,
    agency_name    VARCHAR(200) NOT NULL,
    category       VARCHAR(50) NOT NULL,
    notice_date    DATE NOT NULL,
    deadline_date  DATE,
    budget_amount  NUMERIC(18,2),
    source_name    VARCHAR(20) NOT NULL,
    source_url     TEXT,
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE tender_award (
    id            BIGSERIAL PRIMARY KEY,
    case_no       VARCHAR(64) NOT NULL REFERENCES tender_case(case_no),
    award_date    DATE,
    award_amount  NUMERIC(18,2),
    winner_ubn    CHAR(8) REFERENCES vendor(ubn),
    source_name   VARCHAR(20) NOT NULL,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_award UNIQUE (case_no, winner_ubn),
    CONSTRAINT chk_award_ubn CHECK (winner_ubn IS NULL OR winner_ubn ~ '^[0-9]{8}$')
);
