# 個人開發紀錄（Mars — dev_log_mars）

- **專案**：政府資訊服務採購標案與商機分析系統（小組一條龍專題）
- **負責人**：Mars（`marslinof24`）
- **負責範圍**：政府電子採購網 84 類爬蟲與 g0v 合併、三源統一清洗（WBS 4.1）、資料庫 Schema 與 ERD 設計（v1 → v2.2）、WBS 5.1 `GET /tender/search`、WBS 5.4.2 Dashboard 圖表 #2 #3 #7、初期 SA/SD 與待決策清單
- **更新日期**：2026-12-22
- **資料範圍**：決標公告日期 2024-01-02 至 2026-12-03（共 21,448 件標案、21,450 則決標公告）
- **資料定版日期**：2026-12-10（`clean_csv_20261210_v2`）
- **主要已合併 PR**：#7、#62、#65、#67、#79、#85

---

## 開發時間軸（日期表）

| 日期 | 階段 | 完成事項 | 產出／對應 PR |
|---|---|---|---|
| 2026-12-01 | 規格與初始設計 | 建立初期 SA、SD 與待決策項目文件；規劃書 v1.2 資料庫 3 表草稿（v1） | `docs/SA-系統分析文件.md`、`docs/SD-系統設計文件.md`、`docs/待決策項目-SD與規劃書.md`（commit `5a5671b`） |
| 2026-12-02 | 規格修訂 | 更新 SA 系統分析文件，審查並合併週會與分工文件 | PR #7、#8（commit `d35f353`） |
| 2026-12-05 | 資料擷取（採購網＋g0v） | 探測採購網確認 headless 被 WAF 擋下；改用有視窗 Playwright 完成 84 類決標列表爬蟲（500 筆上限遞迴切日期），並探測 g0v API 建立交接紀錄 | `src/crawler/pcc_probe.py`、`src/crawler/pcc_category_awards.py`、`memory/HANDOVER-2026-12-05-1652.md` |
| 2026-12-07 | 資料合併 | 完成採購網 84 類決標列表與 g0v 每日清單合併程式，產出完整決標 CSV（補齊得標廠商、統編、決標日期與方式） | `src/crawler/merge_awards.py` |
| 2026-12-09 | DB 設計 v2 → v2.1 | 重構為 `staging` / `core` / `ops` 三層 Schema（拆表、主外鍵、種子表、視圖）；`tender_id` 分隔符號統一為 `\|` 對齊 API 契約 | `db/schema.sql`、`db/DB設計說明.md`、ERD（PR #62） |
| 2026-12-10 | 招標補抓、三源清洗與 DB v2.2 | 補抓採購網 84 類招標公告列表；完成 WBS 4.1 三源統一清洗與 staging 程式（個資移除、12 檔 CSV）；更新 DB v2.2（招標 3 欄、來源 MD5 指紋、空值 15% 白名單）；依 Kelly 稽核 F-01～F-03 修正統編（打錯／歸戶）重產 v2 定版 | `src/crawler/pcc_category_tenders.py`、`etl/clean.py`、`etl/staging.py`、`tests/etl/`、PR #65、PR #67 |
| 2026-12-11 | 入庫前複驗通過 | 審查並合併 Kelly 的 v2 複驗稽核通過報告（0 Error / 0 Warning） | PR #68 |
| 2026-12-14 | 入庫後勾稽通過 | Tim 完成地端主資料庫匯入與自動勾稽驗證，12 張表筆數與金額差異 `0.00` 全數通過 | `docs/qa/post-load-report-2026-12-14.md` |
| 2026-12-15 | DB 文件收尾 | 補齊 `DB設計說明.md` 版本紀錄（v1 → v2.2），版本號全面對齊 v2.2 | PR #79 |
| 2026-12-20 | API、Dashboard 與備援庫實測 | 完成 WBS 5.1 `GET /tender/search`、WBS 5.4.2 圖表 #2 #3 #7；連 Cloud SQL 備援庫實測（NFR-01 通過，最慢 1.1s）並回報 9 項跨組議題；依審查修正佔位廠商說明與「決標率（%）」數值排序，PR 合併 | PR #85（Closes #35、#57） |

---

## 一、程式與文件清單

### 1.1 已合併進 `main` 的文件與程式

| 檔案 | 用途 | 對應 PR / 狀態 |
|---|---|---|
| `docs/SA-系統分析文件.md` | 系統分析初版（FR/NFR） | 已合併 |
| `docs/SD-系統設計文件.md` | 系統設計初版 | 已合併 |
| `docs/待決策項目-SD與規劃書.md` | 規劃與設計階段待決策項目整理 | 已合併 |
| `db/schema.sql` | PostgreSQL 三層 Schema（`staging` / `core` / `ops`）、16 項具名 CHECK 與種子資料（v2.2） | PR #62 / #65 / #67 |
| `db/DB設計說明.md` | 資料表設計原則、分層、ETL 規則、空值 15% 白名單與版本紀錄（v1 → v2.2） | PR #65 / #67 / #79 |
| `db/er-diagram.md`、`db/ERD_mermaid.svg`、`db/ERD_表格版.png` | 資料庫 ERD（v2.2） | PR #65 |
| `src/api/routers/search.py` | WBS 5.1 `GET /tender/search` 路由 | PR #85 |
| `src/api/services/search_service.py` | 搜尋商業邏輯、佔位廠商正規化（`00000000` / `UNKNOWN`） | PR #85 |
| `src/api/repositories/search_repository.py` | 參數綁定查詢、排序白名單、一次查出廠商避免 N+1 | PR #85 |
| `src/api/schemas/search.py` | Pydantic 回應 Schema（對齊契約第 2 節） | PR #85 |
| `docs/openapi.json` | 同步匯出之 OpenAPI 規格 | PR #85 |
| `dashboard/charts_search.py` | WBS 5.4.2 圖表 #2 #3 #7（含數值排序之「決標率（%）」欄） | PR #85 |
| `tests/api/test_search_api.py`、`tests/dashboard/test_charts_search.py` | API 與圖表單元測試 | PR #85 |

### 1.2 本機保留（尚未進 Git）的爬蟲與清洗程式

| 檔案 | 用途 | 狀態 |
|---|---|---|
| `src/crawler/pcc_probe.py` | 採購網連線探測（驗證 headless 被 WAF 擋下） | 本機保留 |
| `src/crawler/pcc_category_awards.py` | 採購網「標的分類查詢」84、841～845、849 決標列表爬蟲（500 筆上限二分遞迴切日期） | 本機保留 |
| `src/crawler/pcc_category_tenders.py` | 採購網 84 類招標公告列表爬蟲（補齊招標公告日與截止投標日） | 本機保留 |
| `src/crawler/merge_awards.py` | 合併採購網 84 類決標列表與 g0v 每日清單（以公告編號對應、更正取最新有效值） | 本機保留 |
| `etl/clean.py` | WBS 4.1 三源統一清洗，產出 `staging` / `core` / `ops` 共 12 個 CSV | 本機保留 |
| `etl/staging.py` | 產出 `staging` 三張原始表 CSV（移除負責人姓名與公司地址個資） | 本機保留 |
| `tests/etl/test_clean.py`、`tests/etl/test_staging.py` | 清洗與 staging 單元測試 | 本機保留 |
| `memory/HANDOVER-2026-12-05-1652.md` | 初期爬蟲探測與決策交接紀錄 | 本機保留 |

---

## 二、階段一：資料擷取（採購網 84 類＋g0v 合併）

### 2.1 方案演進
1. **探測採購網（`pcc_probe.py`）**：Playwright 無頭模式（headless）與 `curl` 皆回傳 HTTP 500「The URL you requested has been blocked」。遵守合法蒐集原則，不繞過防火牆、不做偽裝。
2. **評估 g0v pcc-api（`pcc-api.openfun.app`）**：API 公開可用，但每分鐘限流 60 次（密集請求會回 HTTP 429），且每日清單不含標的分類代碼；若逐案查詳情篩出 84 類，三年資料需耗時十幾個小時。
3. **最終定案（雙源互補）**：
   - **採購網「標的分類查詢」（有視窗瀏覽器）**：使用一般有視窗 Playwright 正常瀏覽、每次查詢間隔數秒，直接指定 84、841～845、849 七個分類（846～848 在選單中不存在）抓出決標列表（`pcc_category_awards.py`）與招標列表（`pcc_category_tenders.py`）。
   - **突破 500 筆截斷上限**：採購網單次查詢最多回傳 500 筆；程式先以一季為單位查詢，若剛好回傳 500 筆就遞迴對半切開日期區間，直到每段皆少於 500 筆；並支援斷點續跑（已存在的檔案跳過）。
   - **與 g0v 合併（`merge_awards.py`）**：以採購網列表為原資料基準，透過公告編號（如 `70524454` 對應 g0v `BDM-1-70524454`）從 g0v 補上得標廠商名稱、統編、決標日期與決標方式；同一公告有多筆更正時依日期排序取最新有效值。

---

## 三、階段二：資料庫設計與三源統一清洗（v1 → v2.2）

### 3.1 資料庫架構（`db/schema.sql` v2.2）
- **三層分層**：
  - `staging`（4 張表）：`raw_award`、`raw_g0v_notice`、`raw_gcis_company`、`raw_pcc_tender`，保留來源原樣供追溯。
  - `core`（6 張主表＋參考表）：`agency`、`tender_case`、`award`、`award_flag`、`vendor`、`award_vendor`，以及種子表 `category`（7 筆）、`flag_type`（12 筆）與佔位廠商 `00000000`。
  - `ops`（2 張表）：`ingest_run`（含 32 碼 MD5 來源指紋）、`load_issue_log`。
- **品質與安全防線**：
  - 16 項具名 DDL CHECK 約束（稽核報告檢查其中 14 項；如 `ck_tender_no_separator`、`ck_tender_notice_dates`、`ck_award_budget`、`ck_vendor_ubn`、`ck_gcis_no_responsible`）。
  - 個資移除：`staging.py` 在輸出 `raw_gcis_company.csv` 前強制移除 `Responsible_Name` 與 `Company_Location`。
  - 異常保留不竄改：例如決標率 1000.3%（`3.11.94|1140610`）經核對為公告原文，保留原值並於 `award_flag` 標記 `over_budget_5x`。

### 3.2 稽核與入庫勾稽結果（`clean_csv_20261210_v2`）
依據 `docs/qa/audit-report-2026-12-10.md`（Kelly 稽核）與 `docs/qa/post-load-report-2026-12-14.md`（Tim 主資料庫實測）：

| 項目 | 實測結果 |
|---|---|
| `core.agency` | 1,753 筆（0 重複、0 孤兒） |
| `core.tender_case` | 21,448 件（含 2 件分批決標案） |
| `core.award` | 21,450 則決標公告 |
| `core.award_flag` | 4,475 筆旗標 |
| `core.vendor` | 3,045 家（不含種子 `00000000`） |
| `core.award_vendor` | 21,594 列（含佔位廠商 `00000000` 共 269 筆） |
| 決標總金額（CSV vs DB） | `125,231,827,674.00` 元（差異 `0.00`） |
| 預算總金額（CSV vs DB） | `127,846,882,302.00` 元（差異 `0.00`） |
| 個資殘留與 DDL CHECK | `Responsible_Name` = 0、`Company_Location` = 0、14 項 CHECK 0 違規 |
| 招標到決標天數 | 0 負值、中位數 31 天 |

- **v1 → v2 統編稽核修正（F-01～F-03）**：
  - F-01 全華圖書（`40383129 → 04383129`）：補上改正（類型：打錯）。
  - F-02 軍備局第 401 廠：撤回改正，維持原統編（地址不同待確認）。
  - F-03 氣象應用推廣基金會（`77740514 → 92007212`）：保留合併，於 `load_issue_log` 註明為「歸戶」（同法人扣繳／稅籍雙統編）。
  - 定版 v2 複驗 **0 Error / 0 Warning**，主資料庫 12 張表筆數與金額 100% 吻合。

---

## 四、階段三：API 與 Dashboard 實作（PR #85）

- **WBS 5.1 `GET /tender/search`**：
  - 依 `docs/api_contract.md` 第 2 節實作四層架構（router / service / repository / schema），所有條件採參數綁定、排序走白名單、LIKE 萬用字元跳脫。
  - 佔位廠商統一回傳 `tax_id="00000000"`、`name="UNKNOWN"`，並同步更新 `docs/openapi.json`。
- **WBS 5.4.2 圖表 #2 #3 #7（`dashboard/charts_search.py`）**：
  - 僅修改 `charts_search.py`，不動 `app.py` 避免與組員衝突。
  - 依審查回饋將圖表 #7 決標率欄改為數值型別「決標率（%）」，確保點擊欄位標題時依數值大小排序（`9.5` 排在 `10.0` 前面）。
- **Cloud SQL 備援庫實測與跨組回報**：
  - 以唯讀連線實測三支 API 與 Dashboard：NFR-01 通過（搜尋最慢 1.1 秒），API 數據與直查資料庫逐筆一致。
  - 實測過程中主動發現並回報 9 項跨組議題（Streamlit 1.68 分頁 CSS 失效、`test_dashboard_mock.py` 相對路徑失敗、`use_container_width` 淘汰警告、`/tender/trend` 未排除 `over_budget_5x`、鎖定 Streamlit 版本等），促成後續 PR #88、#89 修正。

---

## 五、遇到的主要困難與解法（可作簡報段落 7 素材）

1. **採購網 WAF 擋無頭瀏覽器 + g0v API 限流且無標的分類**
   - 解法：改用一般有視窗瀏覽器查詢採購網「標的分類查詢」取得 84 類清單，再以公告編號與 g0v 合併補齊得標廠商與決標日期；兼顧合法性與效率。
2. **採購網單次查詢 500 筆上限會靜默截斷**
   - 解法：實作日期區間二分遞迴切割（滿 500 筆就對半切）＋斷點續跑，確保查詢結果不會被 500 筆上限截斷。
   - 限制：另有 4,411 則決標公告缺明細（得標廠商、決標日期等），未納入分析，約占全部決標公告的 17%（見 `db/DB設計說明.md`）。
3. **跨來源資料品質與統編異常（打錯、歸戶、佔位廠商、1000.3% 決標率）**
   - 解法：建立 `award_flag` 旗標表與 `ops.load_issue_log` 追蹤表；異常公告保留原值不竄改，統編修正區分「打錯」與「歸戶」並留存 `vendor_ubn_raw` 原值；透過入庫前稽核與入庫後自動勾稽驗證 0 誤差。
4. **跨成員開發環境版本差異（Streamlit 1.51 vs 1.68）**
   - 解法：實測暴露分頁元件變更與 `AppTest` 路徑差異，推動設定套件最低版本（`streamlit>=1.51`），並改用新舊相容選擇器與絕對路徑。

---

## 六、設計決策與方案選擇總表（是什麼／為什麼／如何做）

### 6.1 資料擷取與來源選擇

| 決策項目 | 是什麼（Decision / Selection） | 為什麼（Why & 排除的方案） | 如何做（How） |
|---|---|---|---|
| 1. 採購網 WAF 擋 headless | 遵守合法蒐集原則，改用**一般有視窗 Playwright** 查詢，不做任何偽裝 | 排除繞過 WAF、偽裝指紋或盜用 `pcc-viewer` token：繞過防火牆有刑法 358 條風險且違反規劃書規定；有視窗正常瀏覽合法且穩定 | `pcc_probe.py` 驗證後，在 `pcc_category_awards.py` / `pcc_category_tenders.py` 採 `headless=False` 開一般視窗，每次查詢間隔數秒 |
| 2. 決標清單主來源 | **採購網 84 類列表為主＋g0v 補齊得標廠商與決標日期** | 排除全靠 g0v 每日清單：g0v 每分鐘限流 60 次且無標的分類，三年逐案查詳情需十多小時；採購網可直接依分類查 | 先用採購網抓 84 類列表作原資料基準，再用 `merge_awards.py` 依公告編號（如 `70524454` ↔ `BDM-1-70524454`）補齊 g0v 欄位 |
| 3. 資訊服務類篩選方式 | 採用**標的分類代碼（84、841～845、849）** | 排除標題關鍵字篩選：關鍵字誤判嚴重（消防系統、保全、馬達維護、路燈、圍籬皆被誤抓）；另 846～848 在選單中不存在 | 在爬蟲中對應採購網下拉選單內部代碼（如 `842` 對應 `50003065`），將 7 個分類分開查詢 |
| 4. 採購網 500 筆截斷上限 | **以一季為單位查詢，滿 500 筆遞迴對半切日期**＋斷點續跑 | 排除固定按月／按日查：採購網單次最多回 500 筆會靜默截斷；遞迴二分可避免截斷，並減少請求數 | 結果達 500 筆時將起迄日期對半切開遞迴重查；每段存獨立 JSON，已存在檔案直接跳過 |
| 5. 公告類型與更正處理 | 僅保留 **`決標公告` 與 `更正決標公告`**，更正取最新有效值 | 排除保留所有種類公告：符合決標分析需求，且避免同一公告多次更正產生重複列 | `merge_awards.py` 將同一公告編號的所有 g0v 版本依日期排序，各欄位取「日期最新且有值」的版本 |
| 6. 招標公告 `pending`（1,322 案） | **維持現狀不補抓明細頁**，招標到決標天數僅分析 `found`（10,638 案） | 排除逐案開明細頁或混用 g0v 補 17 案：g0v 日期不連續不能當「第一次公告」來源，僅補 17 案效益過低 | `tender_case.tender_notice_status` 標為 `pending`，招標與截止日期留 NULL，由 `ck_tender_notice_dates` 保證語意 |

### 6.2 資料庫架構與 Schema 設計（v1 → v2.2）

| 決策項目 | 是什麼（Decision / Selection） | 為什麼（Why & 排除的方案） | 如何做（How） |
|---|---|---|---|
| 7. 資料庫三層分層 | 單一資料庫 `tender_db` 內拆 **`staging` / `core` / `ops` 三個 schema** | 排除單表（v1）或三個獨立資料庫：原始與清洗分離才能重跑清洗不重爬；同庫才能跨 schema JOIN 與單一交易寫入 | `db/schema.sql` 建立三個 schema：`staging` 存原始文字、`core` 存正規化主外鍵表、`ops` 存匯入與問題紀錄 |
| 8. `staging` 與 `core` 關聯 | **不設外鍵**，以決標公告編號追溯 | 排除在 `staging` 設 `run_id` / `raw_id` 外鍵：`staging` 每次全量清空重灌，外鍵會擋住清空 | 追溯時以 `core.award.notice_no` 對應 `staging.raw_award."決標公告編號"` |
| 9. `tender_case` 主鍵 | 採用固定外部編號組合 **`機關代碼\|案號`（`tender_id`）** | 排除只用 `case_no`（714 個跨機關重複）、兩欄複合主鍵（外鍵過繁）、流水號（重匯會重排） | `schema.sql` 以 `agency_code \|\| '\|' \|\| case_no` 組成，並加 `ck_tender_no_separator` 禁止原值含 `\|`，對齊 API 契約 |
| 10. 一案多批與多家得標拆表 | v1 `tender_award` 拆為 **`core.award`（一公告一列）＋`core.award_vendor`（公告×廠商）** | 排除單表存所有廠商：一案可能分批決標、一公告可能共同投標，單表會導致金額重複加總 | `core.award` 以 `notice_no` 為主鍵；`core.award_vendor` 以 `(notice_no, seq)` 為主鍵並加條件唯一索引 `uq_award_vendor_ubn` |
| 11. 共同投標金額統計口徑 | **不重複加總各家金額，也不捏造平均分攤** | 排除每家算全額（會超市場總額）與平均分攤（虛構分包比例）；多家得標僅 64 則（<0.3%） | 在 `core.v_vendor_award_stats` 與 API 實作中依契約口徑計算，確保市場總額與 DB 勾稽一致 |
| 12. 招標公告欄位與狀態 | 恢復 `tender_announce_date`、`bid_deadline`，並以四態 **`tender_notice_status`** 說明 | 排除刪除欄位、布林 `has_tender_notice`、另建一對多 `tender_notice` 表（延後）：四態可精確區分限制性招標與更正待查 | 設四種值 `found` / `pending` / `not_applicable` / `not_found`，並以 `ck_tender_notice_status`、`ck_tender_notice_dates`、`ck_tender_deadline_order` 強制驗證 |
| 13. 來源指紋演算法 | 採用 **32 碼 MD5**（資料夾來源用 manifest MD5） | 排除 SHA-256：僅偵測檔案變動與重複匯入，非資安雜湊用途，MD5 已足夠 | 單檔直接算 MD5；資料夾來源只取 `*.json`（排除 `.DS_Store`），依相對路徑排序組 `路徑\tMD5` 後整段算 MD5，寫入 `ops.ingest_run.source_md5` |
| 14. 資料庫連線稽核 | **不做**（取消連線紀錄表與 PG17 登入觸發器） | 排除建立登入觸發器：課堂專題屬過度設計，且觸發器異常可能鎖死所有人登入 | 僅保留 `ops.ingest_run` 與 `ops.load_issue_log` 追蹤資料匯入狀態 |

### 6.3 資料清洗、品質與個資處理

| 決策項目 | 是什麼（Decision / Selection） | 為什麼（Why & 排除的方案） | 如何做（How） |
|---|---|---|---|
| 15. 個資移除防線 | 匯出前強制移除 **`Responsible_Name` 與 `Company_Location`** | 排除留到 `core` 再移除：個資不得進入資料庫、repo 或 API | `etl/staging.py` 在寫出 `raw_gcis_company.csv` 前刪除兩欄，並由 DDL `ck_gcis_no_responsible` 與入庫前後稽核雙重驗證（0 殘留） |
| 16. 異常資料保留原則 | **不刪除、不竄改，掛 `core.award_flag` 旗標**（12 種旗標） | 排除直接刪除異常列或保留自由文字 `data_note`：保留公告原文可追溯性，分析時再依旗標決定是否排除 | `etl/clean.py` 依規則寫入 `award_flag.csv`（共 4,475 筆），並由 `ck_flag_detail` 限制僅特定兩種旗標填寫 `detail` |
| 17. 統編錯誤修正機制 | **清洗時直接改正**，原值留 `vendor_ubn_raw`，日誌區分「打錯」與「歸戶」 | 排除 `suggested_ubn` 僅供參考或另建 `vendor_review` 表：避免同一家廠商被拆成兩家，同時保留原始證據 | 在 `etl/clean.py` 維護 `UBN_CORRECTIONS` 對照表（標註類型：打錯／歸戶），改正後將原值存入 `vendor_ubn_raw` 並寫入 `ops.load_issue_log`（`ubn_corrected`） |
| 18. 稽核 F-01～F-03 裁決 | **F-01 補改（打錯）、F-02 撤回維持原統編、F-03 保留合併（歸戶）** | 排除直接沿用 12/07 自動建議清單：嚴格對齊 12/09 人工核對結論，避免未確認項目被誤改 | 更新 `etl/clean.py` 重產 `clean_csv_20261210_v2`，交由 Kelly 複驗達成 0 Error / 0 Warning |
| 19. 空值率 15% 白名單規則 | **`core` / `ops` 超過 15% 空值欄位逐一檢討並入白名單** | 排除不設門檻放任空值：及早抓出清洗漏抓或欄位定義不清的問題 | 將合理解釋的 3 個欄位（`award_flag.detail`、招標日期兩欄）列於 `DB設計說明.md` 白名單，並納入自動稽核腳本檢查 |
| 20. 匯入日誌寫入交易 | **使用獨立連線寫入 `ops.load_issue_log`** | 排除與主匯入共用同一交易：避免主交易 ROLLBACK 時連錯誤紀錄一起被捲回 | 設計說明第 5 節明訂 `load_issue_log` 走獨立連線寫入，確保失敗原因可完整保留 |

### 6.4 API 與 Dashboard 實作（PR #85 與表決）

| 決策項目 | 是什麼（Decision / Selection） | 為什麼（Why & 排除的方案） | 如何做（How） |
|---|---|---|---|
| 21. 佔位廠商 API 回傳 | 依契約第 1 節統一回傳 **`tax_id="00000000"`、`name="UNKNOWN"`** | 排除回傳 `null` 或公告原始名稱：與契約、`/tender/vendor` 及 Swagger 文件完全一致 | `search_service.py` 轉換佔位廠商、`schemas/search.py` 同步說明、移除未用的 `vendor_name_raw`、重匯 `docs/openapi.json` |
| 22. 圖表 #7 決標率排序 | 在 `charts_search.py` 改為數值欄 **`決標率（%）`**（如 `93.4`） | 排除維持字串 `format_pct()`（會讓 `9.5%` 排在 `10.0%` 後）或改 `app.py` 加 `NumberColumn`（會與 Kelly 的 PR 衝突） | 新增 `_rate_pct_or_none()` 輸出百分比浮點數並改欄名為 `決標率（%）`，補寫 `test_search_table_award_rate_sorts_numerically` 驗證 |
| 23. 第 9 點表決（1000.3% 顯示） | Mars 投 **A（照實顯示，不加註記）** | 排除 B（加 `＊` 註記）與 C（顯示 `—` 隱藏原值）：契約僅要求「平均」決標率排除異常案，單筆照實顯示最符合保留原值原則 | 於 Issue #4 正式投票表決；**表決結果：B 案以 2:1 定案**（表格下方加說明），已於 PR #89 實作 |

### 6.5 程式風格與協作規則

| 決策項目 | 是什麼（Decision / Selection） | 為什麼（Why & 排除的方案） | 如何做（How） |
|---|---|---|---|
| 24. 個人爬蟲／ETL 程式風格 | **不用 lambda、不用三元運算式、設定集中頂端、詳盡中文註解** | 排除精簡單行寫法：確保本人對每一行程式碼完全讀懂並能獨立維護與口頭說明 | 在 `src/crawler/*.py` 與 `etl/*.py` 全數以明確 `if/else`、具名函式與頂端常數區塊撰寫 |
| 25. 跨組檔案修改邊界 | **只改自己負責檔案**，發現他組問題先實測舉證並回報 Issue #4 | 排除直接跨改他人檔案（如 `app.py`、`trend_repository.py`）：避免 merge 衝突並維持清楚責任歸屬 | 用 Cloud SQL 備援庫唯讀實測後，將 9 項發現附行號與截圖回報 Issue #4，由各負責人於 PR #88、#89 接手修正 |

