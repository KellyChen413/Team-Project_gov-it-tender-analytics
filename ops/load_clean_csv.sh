#!/usr/bin/env bash
# 將清洗後資料包（zip 或解壓後的資料夾）匯入 PostgreSQL 16（tender_db，對應 db/schema.sql v2.2）
# 依 db/DB設計說明.md 第 5 節：
#   1) ops.ingest_run / ops.load_issue_log 使用獨立連線，避免主交易 ROLLBACK 時問題紀錄遺失
#   2) staging (4 表) 與 core (6 表，依外鍵順序) 在單一交易內匯入，保留種子資料（category / flag_type / vendor 00000000）
#   3) 預設使用 tender_etl 最小權限帳號執行，帳密一律透過環境變數傳入，不寫入程式碼
#
# 用法：
#   export ETL_PW='你的ETL密碼'
#   ./ops/load_clean_csv.sh /path/to/clean_csv_20261210_v2.zip
#
# 或使用連線字串（相容 postgresql:// 與 postgresql+psycopg://）：
#   export ETL_DB_URL='postgresql://tender_etl:CHANGE_ME@127.0.0.1:5432/tender_db'
#   ./ops/load_clean_csv.sh /path/to/clean_csv_20261210_v2/

set -euo pipefail

INPUT_PATH="${1:-}"
DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-5432}"
DB_NAME="${DB_NAME:-tender_db}"
DB_USER="${DB_USER:-tender_etl}"

if [[ -z "$INPUT_PATH" ]]; then
  echo "用法：$0 <clean_csv.zip 或解壓後的資料夾路徑>" >&2
  exit 1
fi

if [[ ! -e "$INPUT_PATH" ]]; then
  echo "錯誤：找不到路徑 $INPUT_PATH" >&2
  exit 1
fi

normalize_pg_url() {
  local url="$1"
  url="${url/postgresql+psycopg2:\/\//postgresql:\/\/}"
  url="${url/postgresql+psycopg:\/\//postgresql:\/\/}"
  printf '%s' "$url"
}

if [[ -n "${ETL_DB_URL:-}" ]]; then
  CLEAN_URL="$(normalize_pg_url "$ETL_DB_URL")"
  PSQL_BASE=(psql "$CLEAN_URL" -v ON_ERROR_STOP=1)
else
  if [[ -z "${ETL_PW:-}" ]]; then
    echo "錯誤：請先設定 ETL_DB_URL 或 ETL_PW（建議用單引號包住密碼）。" >&2
    exit 1
  fi
  export PGPASSWORD="$ETL_PW"
  PSQL_BASE=(psql -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1)
fi

WORK_DIR="$(mktemp -d /tmp/clean_csv_load.XXXXXX)"
trap 'rm -rf "$WORK_DIR"' EXIT

if [[ -f "$INPUT_PATH" ]]; then
  if ! command -v unzip >/dev/null 2>&1; then
    echo "錯誤：尚未安裝 unzip，請先執行：sudo apt update && sudo apt install -y unzip" >&2
    exit 1
  fi
  echo ">>> [1/5] 解壓縮 $INPUT_PATH ..."
  unzip -q "$INPUT_PATH" -d "$WORK_DIR"
  CORE_DIR="$(find "$WORK_DIR" -maxdepth 2 -type d -name "core" | head -n 1)"
  if [[ -z "$CORE_DIR" ]]; then
    echo "錯誤：壓縮檔結構不符預期（找不到 core 目錄）" >&2
    exit 1
  fi
  DATA_DIR="$(dirname "$CORE_DIR")"
elif [[ -d "$INPUT_PATH" ]]; then
  DATA_DIR="$(cd "$INPUT_PATH" && pwd)"
else
  echo "錯誤：不支援的輸入型態 $INPUT_PATH" >&2
  exit 1
fi

for req in \
  "core/agency.csv" "core/tender_case.csv" "core/award.csv" \
  "core/award_flag.csv" "core/vendor.csv" "core/award_vendor.csv" \
  "staging/raw_award.csv" "staging/raw_g0v_notice.csv" \
  "staging/raw_gcis_company.csv" "staging/raw_pcc_tender.csv" \
  "ops/ingest_run.csv" "ops/load_issue_log.csv"
do
  if [[ ! -f "$DATA_DIR/$req" ]]; then
    echo "錯誤：缺少必要檔案 $DATA_DIR/$req" >&2
    exit 1
  fi
done

echo "    資料目錄：$DATA_DIR"
cd "$DATA_DIR"

echo ">>> [2/5] 建立 ops.ingest_run（獨立連線，status='running'）..."
RUN_MAP_CSV="$WORK_DIR/run_map.csv"
"${PSQL_BASE[@]}" -q -t -A -F',' <<'SQL' | grep -E '^[0-9]+,' > "$RUN_MAP_CSV"
CREATE TEMP TABLE tmp_ingest_run (
    source_name VARCHAR(20),
    source_file VARCHAR(200),
    source_md5  CHAR(32),
    row_count   INTEGER
);
\copy tmp_ingest_run (source_name, source_file, source_md5, row_count) FROM 'ops/ingest_run.csv' WITH (FORMAT csv, HEADER true)

INSERT INTO ops.ingest_run (source_name, source_file, source_md5, row_count, status, started_at)
SELECT source_name, source_file, source_md5, row_count, 'running', now()
FROM tmp_ingest_run
RETURNING run_id, source_name;
SQL

if [[ ! -s "$RUN_MAP_CSV" ]]; then
  echo "錯誤：未能取得 ops.ingest_run 的 run_id" >&2
  exit 1
fi

echo "    已建立 ingest_run："
cat "$RUN_MAP_CSV"
RUN_IDS="$(cut -d',' -f1 "$RUN_MAP_CSV" | paste -sd',' -)"

echo ">>> [3/5] 單一交易匯入 staging (4 表) 與 core (6 表)..."
if "${PSQL_BASE[@]}" -1 <<'SQL'
-- 清空可重灌表（保留 core.category、core.flag_type 與佔位廠商 00000000）
DELETE FROM staging.raw_award;
DELETE FROM staging.raw_g0v_notice;
DELETE FROM staging.raw_gcis_company;
DELETE FROM staging.raw_pcc_tender;

DELETE FROM core.award_vendor;
DELETE FROM core.award_flag;
DELETE FROM core.award;
DELETE FROM core.tender_case;
DELETE FROM core.agency;
DELETE FROM core.vendor WHERE vendor_ubn <> '00000000';

-- staging（4 表）
\copy staging.raw_award (source_file, "決標公告編號", "機關名稱", "標案案號", "標案名稱", "標的分類", "招標方式", "公告日期", "決標金額", "得標廠商名稱", "得標廠商統編", "是否更正", "決標日期", "決標方式", "機關代碼", "預算金額", "投標廠商數", "原始公告網址", "資料備註") FROM 'staging/raw_award.csv' WITH (FORMAT csv, HEADER true)
\copy staging.raw_g0v_notice (source_file, unit_id, job_number, notice_type, payload) FROM 'staging/raw_g0v_notice.csv' WITH (FORMAT csv, HEADER true)
\copy staging.raw_gcis_company (source_file, ubn, query_status, queried_at, payload) FROM 'staging/raw_gcis_company.csv' WITH (FORMAT csv, HEADER true)
\copy staging.raw_pcc_tender (source_file, "分類", "機關名稱", "標案案號", "是否更正", "標案名稱", "傳輸次數", "招標方式", "公告日期", "截止投標", "預算金額", "招標公告編號") FROM 'staging/raw_pcc_tender.csv' WITH (FORMAT csv, HEADER true)

-- core（依外鍵順序：agency -> tender_case -> award -> award_flag -> vendor -> award_vendor）
\copy core.agency (agency_code, agency_name) FROM 'core/agency.csv' WITH (FORMAT csv, HEADER true)
\copy core.tender_case (agency_code, case_no, title, category_code, tender_method, tender_announce_date, bid_deadline, tender_notice_status) FROM 'core/tender_case.csv' WITH (FORMAT csv, HEADER true)
\copy core.award (notice_no, tender_id, announce_date, award_date, award_method, award_amount, budget_amount, bidder_count, is_corrected, source_url) FROM 'core/award.csv' WITH (FORMAT csv, HEADER true)
\copy core.award_flag (notice_no, flag_code, detail) FROM 'core/award_flag.csv' WITH (FORMAT csv, HEADER true)
\copy core.vendor (vendor_ubn, vendor_name, name_type, checksum_ok, gcis_found, gcis_company_name, gcis_status, capital_amount, setup_date, gcis_checked_at, verify_result) FROM 'core/vendor.csv' WITH (FORMAT csv, HEADER true)
\copy core.award_vendor (notice_no, seq, vendor_ubn, vendor_name_raw, vendor_ubn_raw, name_match) FROM 'core/award_vendor.csv' WITH (FORMAT csv, HEADER true)
SQL
then
  echo ">>> [4/5] 主交易成功！先獨立更新 ops.ingest_run 為 success..."
  "${PSQL_BASE[@]}" -c "UPDATE ops.ingest_run SET status = 'success', finished_at = now() WHERE run_id IN (${RUN_IDS});"

  echo ">>> [4b/5] 獨立交易寫入 ops.load_issue_log..."
  if ! "${PSQL_BASE[@]}" -1 <<SQL
CREATE TEMP TABLE tmp_run_map (
    run_id      INTEGER,
    source_name VARCHAR(20)
);
\copy tmp_run_map (run_id, source_name) FROM '${RUN_MAP_CSV}' WITH (FORMAT csv)

CREATE TEMP TABLE tmp_issue_log (
    source_name VARCHAR(20),
    severity    VARCHAR(10),
    log_type    VARCHAR(30),
    ref_key     VARCHAR(100),
    message     TEXT
);
\copy tmp_issue_log (source_name, severity, log_type, ref_key, message) FROM 'ops/load_issue_log.csv' WITH (FORMAT csv, HEADER true)

INSERT INTO ops.load_issue_log (run_id, severity, log_type, ref_key, message)
SELECT m.run_id, l.severity, l.log_type, l.ref_key, l.message
FROM tmp_issue_log l
JOIN tmp_run_map m ON m.source_name = l.source_name;
SQL
  then
    echo "警告：staging 與 core 已成功入庫（ops.ingest_run 已標記為 success），但 ops.load_issue_log 寫入失敗，請檢查 ops/load_issue_log.csv 後補寫。" >&2
  fi
else
  echo "!!! 主交易失敗，已自動 ROLLBACK；更新 ops.ingest_run 為 failed ..." >&2
  "${PSQL_BASE[@]}" -c "UPDATE ops.ingest_run SET status = 'failed', finished_at = now() WHERE run_id IN (${RUN_IDS});"
  exit 1
fi

echo ">>> [5/5] 驗證 14 張資料表筆數與總金額..."
"${PSQL_BASE[@]}" <<'SQL'
SELECT 'ops.ingest_run'           AS table_name, COUNT(*) AS row_count FROM ops.ingest_run
UNION ALL SELECT 'ops.load_issue_log',        COUNT(*) FROM ops.load_issue_log
UNION ALL SELECT 'staging.raw_award',         COUNT(*) FROM staging.raw_award
UNION ALL SELECT 'staging.raw_g0v_notice',    COUNT(*) FROM staging.raw_g0v_notice
UNION ALL SELECT 'staging.raw_gcis_company',  COUNT(*) FROM staging.raw_gcis_company
UNION ALL SELECT 'staging.raw_pcc_tender',    COUNT(*) FROM staging.raw_pcc_tender
UNION ALL SELECT 'core.agency',               COUNT(*) FROM core.agency
UNION ALL SELECT 'core.category',             COUNT(*) FROM core.category
UNION ALL SELECT 'core.tender_case',          COUNT(*) FROM core.tender_case
UNION ALL SELECT 'core.award',                COUNT(*) FROM core.award
UNION ALL SELECT 'core.flag_type',            COUNT(*) FROM core.flag_type
UNION ALL SELECT 'core.award_flag',           COUNT(*) FROM core.award_flag
UNION ALL SELECT 'core.vendor',               COUNT(*) FROM core.vendor
UNION ALL SELECT 'core.award_vendor',         COUNT(*) FROM core.award_vendor
ORDER BY table_name;

SELECT
    COUNT(*)           AS award_cnt,
    SUM(award_amount)  AS total_award_amount,
    SUM(budget_amount) AS total_budget_amount
FROM core.award;
SQL

echo "=== 匯入完成！ ==="
