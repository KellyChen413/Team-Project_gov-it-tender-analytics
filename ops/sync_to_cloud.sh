#!/usr/bin/env bash
# 地端 PostgreSQL 16 主庫 -> GCS 備份 -> GCP Cloud SQL 16 備援庫 完整同步腳本
# 對應 SD 7.3 節（FR-09）與 8.1.1 節（前置角色檢查）
#
# 必要環境變數（請於 .env 或 shell 中設定，切勿寫進版控）：
#   OWNER_DB_URL         地端主庫 tender_owner 連線字串（例如 postgresql://tender_owner:CHANGE_ME@127.0.0.1:5432/tender_db）
#   BACKUP_OWNER_DB_URL  GCP 備援庫 tender_owner 連線字串（經 Cloud SQL Auth Proxy，例如 postgresql://tender_owner:CHANGE_ME@127.0.0.1:6543/tender_db）
#   GCS_BACKUP_BUCKET    GCS 備份桶路徑（例如 gs://tender-backup-<PROJECT_ID>/backups）
#
# 選用環境變數：
#   SKIP_GCS_UPLOAD=true   略過上傳 GCS（僅做本機 dump + 雲端 restore 測試）
#   SKIP_VERIFY=true       略過結尾的 ops/verify_counts.py 比對
#   KEEP_LOCAL_DUMP=true   保留 /tmp 下產出的 .dump 檔（預設結束自動清理）

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

normalize_pg_url() {
  local url="$1"
  url="${url/postgresql+psycopg2:\/\//postgresql:\/\/}"
  url="${url/postgresql+psycopg:\/\//postgresql:\/\/}"
  printf '%s' "$url"
}

for cmd in pg_dump pg_restore psql; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "錯誤：找不到指令 $cmd，請安裝 postgresql-client-16。" >&2
    exit 1
  fi
done

if [[ -z "${OWNER_DB_URL:-}" || -z "${BACKUP_OWNER_DB_URL:-}" ]]; then
  echo "錯誤：請先設定環境變數 OWNER_DB_URL 與 BACKUP_OWNER_DB_URL。" >&2
  echo "參考範本：.env.example" >&2
  exit 1
fi

PRIMARY_URL="$(normalize_pg_url "$OWNER_DB_URL")"
BACKUP_URL="$(normalize_pg_url "$BACKUP_OWNER_DB_URL")"

SKIP_GCS_UPLOAD="${SKIP_GCS_UPLOAD:-false}"
if [[ "$SKIP_GCS_UPLOAD" != "true" ]]; then
  if [[ -z "${GCS_BACKUP_BUCKET:-}" ]]; then
    echo "錯誤：請設定 GCS_BACKUP_BUCKET（例如 gs://tender-backup-<PROJECT_ID>/backups），或設 SKIP_GCS_UPLOAD=true。" >&2
    exit 1
  fi
  if ! command -v gcloud >/dev/null 2>&1; then
    echo "錯誤：找不到 gcloud CLI，無法上傳 GCS。" >&2
    exit 1
  fi
fi

DUMP_FILE="/tmp/tender_$(date +%Y%m%d_%H%M%S).dump"
cleanup() {
  if [[ "${KEEP_LOCAL_DUMP:-false}" != "true" && -f "$DUMP_FILE" ]]; then
    rm -f "$DUMP_FILE"
  fi
}
trap cleanup EXIT

echo ">>> [1/5] 前置檢查：確認地端主庫非空，且雲端備援庫已建立同名角色（tender_owner / tender_etl / tender_api）與 pg_trgm..."
if [[ "${ALLOW_EMPTY_SYNC:-false}" != "true" ]]; then
  PRIMARY_AWARD_CNT="$(psql "$PRIMARY_URL" -v ON_ERROR_STOP=1 -q -t -A -c "SELECT COUNT(*) FROM core.award;")"
  if [[ -z "$PRIMARY_AWARD_CNT" || "$PRIMARY_AWARD_CNT" -le 0 ]]; then
    echo "錯誤：地端主庫 core.award 筆數為 ${PRIMARY_AWARD_CNT:-0}，已中止同步以避免覆蓋清空雲端備援庫！" >&2
    echo "若確定要同步空庫，請明確設定 ALLOW_EMPTY_SYNC=true 後再執行。" >&2
    exit 1
  fi
  echo "    地端主庫檢查通過（core.award 共 ${PRIMARY_AWARD_CNT} 筆）。"
fi
MISSING_ROLES="$(psql "$BACKUP_URL" -v ON_ERROR_STOP=1 -q -t -A <<'SQL'
WITH required(rolname) AS (
    VALUES ('tender_owner'), ('tender_etl'), ('tender_api')
)
SELECT r.rolname
FROM required r
LEFT JOIN pg_roles p ON p.rolname = r.rolname
WHERE p.rolname IS NULL;
SQL
)"

if [[ -n "$MISSING_ROLES" ]]; then
  echo "錯誤：雲端備援庫缺少必要角色（pg_dump 不含角色定義，請先於雲端建立）：" >&2
  echo "$MISSING_ROLES" >&2
  exit 1
fi

HAS_TRGM="$(psql "$BACKUP_URL" -v ON_ERROR_STOP=1 -q -t -A -c "SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm';")"
if [[ "$HAS_TRGM" != "1" ]]; then
  echo "錯誤：雲端備援庫尚未安裝 pg_trgm 擴充，請先以 postgres 執行：CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA public;" >&2
  exit 1
fi
echo "    前置檢查通過（三個角色與 pg_trgm 皆已就緒）。"

echo ">>> [2/5] 從地端主庫匯出 staging / core / ops -> $DUMP_FILE ..."
pg_dump "$PRIMARY_URL" \
  -Fc -n staging -n core -n ops \
  -f "$DUMP_FILE"
ls -lh "$DUMP_FILE"

if [[ "$SKIP_GCS_UPLOAD" != "true" ]]; then
  GCS_DEST="${GCS_BACKUP_BUCKET%/}/$(basename "$DUMP_FILE")"
  echo ">>> [3/5] 上傳備份檔至 GCS：$GCS_DEST ..."
  gcloud storage cp "$DUMP_FILE" "$GCS_DEST"
else
  echo ">>> [3/5] 略過上傳 GCS（SKIP_GCS_UPLOAD=true）。"
fi

echo ">>> [4/5] 經 Cloud SQL Auth Proxy 覆蓋還原至雲端備援庫..."
pg_restore \
  --dbname="$BACKUP_URL" \
  --clean --if-exists --exit-on-error \
  "$DUMP_FILE"

if [[ "${SKIP_VERIFY:-false}" != "true" ]]; then
  echo ">>> [5/5] 執行主庫與備援庫 14 表筆數與金額比對（ops/verify_counts.py，透過環境變數傳遞連線）..."
  OWNER_DB_URL="$PRIMARY_URL" BACKUP_OWNER_DB_URL="$BACKUP_URL" \
    python3 "$SCRIPT_DIR/verify_counts.py"
else
  echo ">>> [5/5] 略過筆數比對（SKIP_VERIFY=true）。"
fi

echo "=== 同步完成！ ==="
