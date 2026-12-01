# 待決策項目：SD 與 repo 規劃書

| 項目 | 內容 |
|---|---|
| 日期 | 2026-12-01 |
| 比對對象 | [SA-系統分析文件.md](SA-系統分析文件.md)、[SD-系統設計文件.md](SD-系統設計文件.md) 與 repo `Team-Project_gov-it-tender-analytics`（`main` @ `eaafb63`）的規劃書、`docs/team-division.md`、`docs/planning-and-git-rules.md`、`db/schema.sql`、`.env.example`、`requirements.txt` |
| 期限 | 規劃書規定 **Schema 與 API 契約於 12/02 晚間凍結**。標示 ⏰ 的項目需在凍結前決定 |

---

## 一、已決定的項目（SA/SD 已更新，repo 需同步）

以下是 Mars 已經選定的做法。SA/SD 已照此更新；其中與 repo 不同的部分，需要開 PR 修改 repo 並經三人同意。

| # | 項目 | 決定 | repo 需要修改的地方 |
|---|---|---|---|
| 1-1 ⏰ | 標案識別鍵 | `機關代碼 + 案號` | `db/schema.sql` 的 `tender_case` 主鍵只有 `case_no`；`tender_award` 的外鍵也只用 `case_no`。規劃書「案號為主鍵」的描述要改 |
| 1-2 ⏰ | 紀錄表 | `ingest_log`（SD 取代原本的 `etl_run`／`etl_reject`） | 名稱一致，但 `db/schema.sql` 還沒有 `ingest_log` 的 DDL，需補上。SD 的欄位設計見第 8 節 ERD |
| 1-3 | 查無統編的廠商 | 一律關聯到佔位廠商 `00000000 UNKNOWN`，原始廠商名稱另存 | 與 `schema.sql` 一致。但規劃書第四節寫的是「依缺漏統編各建佔位廠商並標記 `company_status='UNKNOWN'`」，repo 內部要統一 |
| 1-4 ⏰ | 機關 | 新增 `agency` 資料表 | `schema.sql` 只有 `agency_name` 文字欄位，需新增資料表 |
| 1-5 | 金額型別 | `NUMERIC(18,2)` | 與 repo 一致，SA/SD 已改 |
| 1-6 ⏰ | 資料庫結構 | 一個 database 分 `staging`／`core`／`ops` 三個 schema，搭配 `tender_owner`／`tender_etl`／`tender_api` 三個帳號 | `schema.sql` 沒有分 schema 也沒有帳號設定。另見 B-6：原始資料要放資料庫還是檔案 |
| 2-1 ⏰ | 搜尋參數 | `keyword`、`agency`、`year_from`、`year_to` | 與 repo 一致 |
| 2-2 ⏰ | 趨勢參數 | `granularity` 指月／季／年，`group_by` 指機關／類別 | 規劃書的 `group_by` 指月／季／年，契約要改 |
| 2-3 ⏰ | 廠商 API | `top` 排行＋`ubn` 單一廠商明細＋`tax_ids` 1–5 家比較 | 規劃書沒有 `tax_ids` 比較模式，契約要加 |
| 2-4 ⏰ | 錯誤格式 | FastAPI 預設格式 | 規劃書與 `planning-and-git-rules.md` 規定 `{"error": {code, message, field}}`，兩份都要改 |
| 2-5 ⏰ | 其他端點 | 新增 `/tender/{id}` 標案詳情 | 規劃書沒有，契約要加 |
| 3 | 協作模式 | 每人負責一條完整切片，每週輪值 PM | 與 `team-division.md` 一致，SA 4、6.3 節已改 |

---

## 二、⏰ 凍結前待決策（DB 與 API 契約）

### B-1 對不到招標的決標要怎麼處理？

上一輪沒有選定這一項。

| 做法 | 說明 |
|---|---|
| (a) SA/SD 目前的設計 | 決標照樣寫入，`tender_id` 留空並標 `is_linked = false`，同時記一筆 `ingest_log`；日後招標資料補進來時可重跑關聯 |
| (b) repo 目前的設計 | `tender_award` 對 `tender_case` 的外鍵為 `NOT NULL`，對不到就不入庫，只記在 `ingest_log` |

**建議 (a)。** 規劃書把「R6 案號對不上」列為風險。如果採 (b)，這些決標會直接從趨勢圖與廠商統計裡消失，而且是悄悄消失。

### B-2 佔位廠商遇到共同投標時的唯一鍵

repo 的 `UNIQUE (case_no, winner_ubn)` 有一個情況會出錯：同一案有兩家得標廠商都查無統編時，兩筆都會變成 `00000000`，違反唯一鍵而寫不進去。SD 的 `award_vendor` 目前沒有設唯一鍵，也還沒處理這個情況。

**建議：** 唯一鍵改為 `(award_id, vendor_tax_id, vendor_name_raw)`，用原始廠商名稱區分不同的未知廠商。

### B-3 統編欄位命名：`tax_id` 還是 `ubn`

repo 一律用 `ubn`（`vendor.ubn`、`winner_ubn`）。SD 的資料表用 `tax_id`，API 則同時有 `ubn`（明細）與 `tax_ids`（比較），命名不一致。

**建議：** 全面統一為 `ubn`。比較模式的參數改名為 `ubns`。

### B-4 `agency` 參數傳機關代碼還是機關名稱？

既然有 `agency` 資料表，用代碼篩選最精確；但前端下拉選單顯示的是名稱。

**建議：** API 收機關代碼。前端從 `agency` 資料表取得「代碼－名稱」對照來顯示選單。

### B-5 是否保留 `/health`？

SD 的手動切換流程用 `/health` 確認 API 目前連到主庫還是備援庫；上一輪只提到新增 `/tender/{id}`，沒有提到 `/health`。

**建議：** 保留。它是 Failover 演練的驗證依據，而且不算在「至少 3 支 API」的計數內。

### B-6 原始資料放資料庫 `staging` 還是 `data/raw/` 檔案？

- 規劃書：原始資料存 `data/raw/`、來源專屬清洗結果存 `data/processed/<來源>/`，都是檔案，不進版控。
- SD：原始資料存在資料庫的 `staging` schema。

已經決定要分 `staging`／`core`／`ops`，但兩邊的資料流還沒統一。

**建議：** 兩者並存。`data/raw/` 保存原始檔案（HTML、CSV），方便重跑；`staging` 保存解析後的原始紀錄，方便用 SQL 檢查與關聯。`data/processed/` 改由 `staging` 取代。

---

## 三、repo 內部分工不一致（第 4 項，先不更動）

規劃書第六節的 RAM 與 `docs/team-division.md` 寫法不同，需要組員開會確認：

| 工作 | 規劃書 RAM | `team-division.md` |
|---|---|---|
| 共用清洗模組 `clean.py` | A（Mars） | Tim |
| Swagger | B（Tim） | Mars |
| Dashboard | C（Kelly）負責全部 | 每人各做 2 張圖 |
| 簡報段落 2（任務分工） | C | Tim |
| 簡報段落 3（甘特圖） | C | Mars |
| 簡報段落 6 | C（Dashboard）、B（API） | 各人講自己的切片 |

---

## 四、其他衝突（第 5–13 項，先不更動）

| # | 項目 | SA/SD | repo | 建議 |
|---|---|---|---|---|
| 5 | 目錄結構 | `common/`、`etl/extractors/`、`api/`、`dashboard/`、`ops/` | 規劃書：`etl/gov_crawler/`、`api/`、`frontend/`、`infra/`、`mock/`；實際骨架：`src/crawler/`、`src/etl/`、`src/api/`、`dashboard/` | 三方統一成一套，再更新 CODEOWNERS |
| 6 | 個資 | `vendor.representative`（代表人）欄位 | 規劃書：不蒐集自然人個資（負責人、董監事、股東） | 刪除 SD 的 `representative` 欄位 |
| 7 | AI 選作 | FR 已移除，但 0.2 節與心智圖仍列 | 規劃書：全部不納入；`planning-and-git-rules.md`：12/21 前主線完成才做；`team-division.md`：AI-3 指派 Kelly | 先統一 repo 的說法，SA 再跟進 |
| 8 | 雲端同步 | `pg_dump`／`pg_restore` 為主方案；環境變數 `DB_TARGET`、`PRIMARY_DB_URL` | 「`pg_dump` 為 B 計畫」，主方案未寫明；環境變數 `DB_ACTIVE`、`DB_PRIMARY_URL` | 確認主方案；環境變數名稱統一採 repo 的 |
| 9 | Dashboard | Streamlit + Plotly，7 個視圖 | `frontend/` + Mock JSON，6 張圖 + 1 篩選器；`requirements.txt` 沒有 streamlit | 先決定前端技術，再對齊圖表清單 |
| 10 | 資訊服務類判定 | 分類代碼為主、關鍵字為輔 | 勞務類內以關鍵字判定 | 由 Mars 抓資料時確認可用的分類欄位後決定 |
| 11 | 問題追蹤 | GitHub Issues | 規劃書：`docs/pm/issues.xlsx` 每日更新；README：GitHub Issues，標籤 `crawler`／`etl`／`api`／`dashboard`／`blocked` | 統一一處為主 |
| 12 | Agent 設定 | `Mars/AGENTS.md`、`Mars/docs/agents/` 使用預設 triage 標籤 | repo 內沒有；`ai-collaboration.md` 要求在 `AGENTS.md` 寫入協作規則 | 移入 repo，標籤改用 repo 的五個標籤 |
| 13 | 相依套件 | 連線字串用 `psycopg`（第 3 版）；用到 alembic、pytest、playwright | `requirements.txt` 用 `psycopg2-binary`，沒有 alembic、pytest、playwright | 決定 DB 驅動後補齊 `requirements.txt` |

---

## 五、SD 內部待決策（上一輪檢查提出、尚未回覆）

| # | 項目 | 現況 | 建議 |
|---|---|---|---|
| S-1 | 匯出 Dashboard | SA User Flow 寫「匯出 html、.pdf 或 .xlsx」，但沒有對應的 FR、UC 與 SD 設計 | 列為 FR-13，只做 .xlsx／.csv 匯出篩選後資料 |
| S-2 | 協作平台 | SD 技術選型寫「pip 進度追蹤，參考 pair.tw」，意思不明 | 釐清後與第 11 項一併決定 |
| S-3 | 測試工具 | SD 技術選型寫「pytest？」 | 定為 pytest |
| S-4 ⏰ | 一個標案幾筆決標 | ERD 寫 0..1，但 `UNIQUE (agency_code, case_no, award_date)` 允許分批決標 | 改為 0..多筆，決標率以加總計算 |
| S-5 ⏰ | 篩選連動 | Dashboard 共用篩選含關鍵字與類別，但 `/tender/trend` 沒有 `keyword`，`/tender/vendor` 沒有 `keyword`、`category` | 兩支 API 都補上 |
| S-6 | 「邊收邊查」實作 | SD 沒有寫商工擷取如何取得 g0v 陸續產出的統編 | 商工擷取定期讀 `staging` 中尚未查詢的統編，直到 g0v 擷取結束 |
| S-7 | 帳號建立權限 | SD 8.1.1 節寫由 `tender_owner` 執行 `CREATE ROLE`，但一般帳號沒有 `CREATEROLE` 權限 | 改由管理員帳號執行（直接修正） |
| S-8 | 雲端連線限制 | NFR-05 寫「限制來源 IP」，SD 寫「只經 Auth Proxy、不開放公開 IP」 | 統一為「僅允許經 Cloud SQL Auth Proxy 連線」（直接修正） |
| S-9 | 文件格式 | SA 第 5 節的「ETL 資料Pipeline」標題層級錯誤，應為 5.1 | 直接修正 |
