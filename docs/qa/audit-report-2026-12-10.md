# 政府資訊服務採購標案資料庫 — 入庫前資料稽核報告

| 項目 | 內容 |
|---|---|
| **稽核日期** | 2026-12-10 |
| **稽核負責人** | Kelly（WBS 4.6 入庫驗證主責，對應 Issue #55） |
| **受檢資料批次** | v1：`clean_csv_20261210` → **v2：`clean_csv_20261210_v2`（定版）**（共 12 個 CSV 檔，本機驗證、未進版控） |
| **對照 Schema** | [`db/schema.sql`](../../db/schema.sql)（v2.2，PR #65）、[`db/DB設計說明.md`](../../db/DB設計說明.md)（v2.2，含 PR #67 統編改正規則更新） |
| **對照基準** | 2026-12-09 清洗基準檔（21,450 筆決標／21,594 筆案件×廠商／3,048 家廠商）與 30 筆人工核對定案 |
| **整體稽核結論** | **v2 複驗通過（PASS，0 Error / 0 Warning）** — v1 檢出之 F-01～F-03 已於 `clean_csv_20261210_v2` 全數修正並複驗通過，可正式匯入 PostgreSQL 17。 |

---

## 關鍵結論摘要

1. **技術面全數通過（可直接無錯匯入 PostgreSQL 17）**：12 檔列數與表頭、主外鍵與反向孤兒、全部 14 項 CHECK 條件、JSON 合法性、個資移除（`Responsible_Name` / `Company_Location` 均為 0 筆）、空值 15% 白名單、金額總計（差異 `0.00`）與新增招標公告 3 欄皆 **100% 通過**。
2. **待修正差異（1 項，共 3 家廠商）**：`etl/clean.py` 的 `UBN_CORRECTIONS` 套用了 12/07 舊版程式自動建議清單，造成**全華圖書（`40383129 → 04383129`）漏改**、**軍備局第401廠（`23916565 → 20386565`，3 筆）尚未確認卻已被改動**，另**氣象應用推廣基金會（`77740514 → 92007212`，2 筆）**需確認是否採歸戶口徑。

---

## 一、稽核總覽（8 大構面）

| 構面 | 結果 | 摘要 |
|---|---|---|
| 1. 檔案完整性、編碼與表頭 | PASS | 12/12 檔存在、皆為 UTF-8 無 BOM、欄名與列數 100% 吻合 README 與 `schema.sql` v2.2 |
| 2. 主鍵、NOT NULL、長度與型別 | PASS | 全表 0 重複主鍵、0 NOT NULL 缺漏、0 型別／長度溢位；`vendor.csv` 未與種子 `00000000` 衝突 |
| 3. 外鍵與反向孤兒檢核 | PASS | 全數外鍵參照 0 孤兒；反向孤兒數均為 0；`uq_award_vendor_ubn` 0 重複 |
| 4. DDL CHECK 條件全量模擬 | PASS | 全部 14 項 CHECK 條件 0 違規 |
| 5. 個資安全與 JSON 合法性 | PASS | `raw_gcis_company` 與 `raw_g0v_notice` JSON 0 錯誤；`Responsible_Name` = 0、`Company_Location` = 0 |
| 6. 空值率 15% 規則稽核 | PASS | `core` / `ops` 超過 15% 之 3 個欄位全數在設計說明白名單內，無漏網欄位 |
| 7. 招標公告三新欄專項驗證 | PASS | `not_applicable` 100% 對應限制性招標；招標到決標天數 0 負值、0 極端值（中位數 31 天） |
| 8. 基準檔勾稽與人工核對覆核 | 待確認 | 公告數、金額總計（差異 `0.00`）、旗標全數吻合；**統編修正清單與 12/09 人工核對有 3 處差異** |

---

## 二、檔案、列數與表頭核對明細

| 檔案 | 實測列數 | README 宣告 | 編碼 / BOM | 表頭對齊 `schema.sql` | 結果 |
|---|---:|---:|---|---|---|
| `core/agency.csv` | 1,753 | 1,753 | UTF-8（無 BOM） | 完全一致 | PASS |
| `core/tender_case.csv` | 21,448 | 21,448 | UTF-8（無 BOM） | 完全一致 | PASS |
| `core/award.csv` | 21,450 | 21,450 | UTF-8（無 BOM） | 完全一致 | PASS |
| `core/award_flag.csv` | 4,475 | 4,475 | UTF-8（無 BOM） | 完全一致 | PASS |
| `core/vendor.csv` | 3,045 | 3,045 | UTF-8（無 BOM） | 完全一致（不含種子 `00000000`） | PASS |
| `core/award_vendor.csv` | 21,594 | 21,594 | UTF-8（無 BOM） | 完全一致 | PASS |
| `ops/ingest_run.csv` | 4 | 4 | UTF-8（無 BOM） | 完全一致 | PASS |
| `ops/load_issue_log.csv` | 275 | 275 | UTF-8（無 BOM） | 含 `source_name` 供匯入對應 `run_id` | PASS |
| `staging/raw_award.csv` | 21,450 | 21,450 | UTF-8（無 BOM） | 完全一致 | PASS |
| `staging/raw_g0v_notice.csv` | 29,494 | 29,494 | UTF-8（無 BOM） | 完全一致 | PASS |
| `staging/raw_gcis_company.csv` | 3,053 | 3,053 | UTF-8（無 BOM） | 完全一致 | PASS |
| `staging/raw_pcc_tender.csv` | 25,036 | 25,036 | UTF-8（無 BOM） | 完全一致 | PASS |

- `ops/ingest_run.csv` 來源指紋（32 碼 MD5 全數合法）：
  - `pcc`：`it_awards_complete_2024_2026.csv`（21,450 筆）
  - `g0v`：`data/raw/g0v（1593 個檔案）`（29,494 筆）
  - `pcc_tender`：`data/raw/pcc/tender（136 個檔案）`（25,036 筆）
  - `gcis`：`gcis_match_raw.jsonl`（3,053 筆）

---

## 三、完整性、CHECK 條件與個資安全檢核

### 1. 主外鍵與關聯完整性
- **主鍵唯一性**：6 張 `core` 表主鍵重複筆數皆為 **0**。
- **標案與決標對應**：21,450 則決標對應 21,448 件標案，差額 2 筆精確對應 2 件分批決標案（`3.79.27|11331090N05`、`A.21.100.40|41111`，各 2 則決標）。
- **外鍵孤兒**：`tender_case → agency/category`、`award → tender_case`、`award_flag → award/flag_type`、`award_vendor → award/vendor` 全為 **0 筆孤兒**。
- **反向孤兒**：無決標之標案 `0`、無標案之機關 `0`、無得標紀錄之廠商 `0`、無得標廠商之決標 `0`。
- **條件唯一索引 `uq_award_vendor_ubn`**：同一決標公告之有效統編（排除 `00000000`）重複數為 **0**。

### 2. DDL CHECK 條件模擬結果
全部 14 項 CHECK 皆為 **0 違規**：
- `ck_tender_no_separator`（無 `|`）、`ck_tender_notice_status`、`ck_tender_notice_dates`、`ck_tender_deadline_order`
- `ck_award_budget`（無負數預算）
- `ck_flag_detail`（僅 `category_mismatch` 12 筆有 `detail`、`unmapped_note` 0 筆，其餘 4,463 筆全為 NULL）
- `ck_vendor_ubn`（全數符合 `^[0-9]{8}$`）、`ck_vendor_name_type`、`ck_vendor_gcis_status`、`ck_vendor_verify`
- `ck_av_name_match`、`ck_run_source`、`ck_issue_severity`、`ck_issue_type`、`ck_gcis_no_responsible`

### 3. 個資安全與 JSON 合法性
- `staging/raw_gcis_company.csv`（3,053 筆）：JSON 解析錯誤 **0 筆**；`Responsible_Name` 出現 **0 筆**；`Company_Location` 出現 **0 筆**。
- `staging/raw_g0v_notice.csv`（29,494 筆）：空白 payload **0 筆**；JSON 解析錯誤 **0 筆**。

### 4. 空值率 15% 規則稽核（`core` 與 `ops`）
| 資料表與欄位 | 空值數 / 總數 | 空值率 | 狀態 |
|---|---:|---:|---|
| `core.award_flag.detail` | 4,463 / 4,475 | 99.73% | 白名單（由 `ck_flag_detail` 保證） |
| `core.tender_case.tender_announce_date` | 10,810 / 21,448 | 50.40% | 白名單（由 `ck_tender_notice_dates` 保證） |
| `core.tender_case.bid_deadline` | 10,810 / 21,448 | 50.40% | 白名單（由 `ck_tender_notice_dates` 保證） |
| `core.award_vendor.name_match` | 2,312 / 21,594 | 10.71% | ≤ 15%（商工未查到之非公司／佔位） |
| `core.vendor.gcis_company_name` 等 4 欄 | 299 / 3,045 | 9.82% | ≤ 15%（非公司型態商工查無） |
| `core.award.award_amount` | 2 / 21,450 | 0.01% | ≤ 15%（對應 `amount_undisclosed` 2 筆） |
| `core.award.budget_amount` | 1 / 21,450 | 0.00% | ≤ 15% |

> 未出現任何超過 15% 且不在設計說明白名單內的異常欄位。

---

## 四、新增招標公告 3 欄專項驗證（`core.tender_case`）

針對 PR #65 新增之 `tender_announce_date`、`bid_deadline`、`tender_notice_status` 進行跨表深度驗證：

### 1. 狀態分類 × 招標方式檢核
| `tender_notice_status` | 標案數 | 招標方式分布 | 合理性判定 |
|---|---:|---|---|
| `found` | 10,638 | 經公開評選／徵求之限制性招標 5,109、公開取得報價單／企劃書 4,199、公開招標 1,329、選擇性招標 1 | PASS：皆為應有招標公告之方式，日期雙欄皆有值 |
| `not_applicable` | 9,482 | **100% 限制性招標（未經公開評選或公開徵求）** | PASS：完全精確，無誤分類至公開招標 |
| `pending` | 1,322 | 公開評選／徵求 876、公開取得 304、公開招標 142 | PASS：第一次公告經更正，日期皆為 NULL |
| `not_found` | 6 | 公開評選／徵求 4、公開取得 2 | PASS：皆為民國 108–112 年早年老案（早於 2023 列表起點） |

### 2. 日期區間與「招標到決標天數」檢核（`found` 對應 10,639 則決標）
- **招標公告日區間**：`2023-02-24` ～ `2026-11-23`
- **截止投標日區間**：`2023-03-09` ～ `2026-11-30`
- **當日截止（`bid_deadline == tender_announce_date`）**：**0 筆**（嚴格滿足 招標日 < 截止日）
- **招標到決標天數（`award_date - tender_announce_date`）**：
  - 負值（決標早於招標）：**0 筆**
  - 極端值（> 365 天）：**0 筆**
  - 分布統計：最短 **4 天** ｜ 中位數 **31 天** ｜ P95 **71 天** ｜ 最長 **343 天**

---

## 五、金額、旗標與 12/09 基準檔交叉勾稽

| 勾稽指標 | `clean_csv_20261210` | Kelly 12/09 基準檔 | 差異 | 結果 |
|---|---:|---:|---:|---|
| 決標公告筆數（`notice_no` 集合） | 21,450 | 21,450 | 0 | PASS |
| `staging.raw_award` vs `core.award` 公告對照 | 21,450 | 21,450 | 0 | PASS |
| 決標金額總計（元） | 125,231,827,674.00 | 125,231,827,674.00 | **0.00** | PASS |
| 預算金額總計（元） | 127,846,882,302.00 | 127,846,882,302.00 | **0.00** | PASS |
| `award_vendor` 總列數 | 21,594 | 21,594 | 0 | PASS |
| 決標日 > 公告日異常 | 0 | — | 0 | PASS |
| 佔位廠商 `00000000` vs `placeholder_vendor` log | 269 | 269（log） | 0 | PASS |

**旗標實算 vs `core/award_flag.csv` 100% 吻合**：
`cat_845_repair`（2,344）、`cat_843_no_it_word`（1,031）、`award_before_2024`（950）、`multi_winner`（64）、`office_machine`（57）、`category_mismatch`（12）、`budget_zero`（10）、`amount_invalid`（3，含 1 筆負值 `70482369` `-287,000` 與 2 筆為 0）、`amount_undisclosed`（2，金額 NULL）、`over_budget`（1）、`over_budget_5x`（1）、`unmapped_note`（0）。

---

## 六、發現差異與待修正項目（Findings）

`core/vendor.csv`（3,045 家）比 12/09 基準檔（3,048 家）少 3 家（`03735302`、`23916565`、`77740514`），顯示 `etl/clean.py` 的 `UBN_CORRECTIONS` 套用了 12/07 舊版程式自動建議清單，尚未同步 12/09 人工核對最終結論：

| 編號 | 優先級 | 廠商與公告編號 | 現況（`clean_csv_20261210`） | 12/09 人工核對結論 | 建議修正動作 |
|---|---|---|---|---|---|
| **F-01** | 高（漏改） | **全華圖書股份有限公司**<br>公告 `70612740` | `40383129` **未被改正**；`core.vendor` 同時存在 `40383129` 與 `04383129`，同公司被拆成兩家 | 確認打錯統編（前兩碼 `40` 誤植為 `04`，且名稱缺「限」字），應改為 `04383129` | **於 `UBN_CORRECTIONS` 新增 `'40383129': '04383129'`**，並補記 `ubn_corrected` log |
| **F-02** | 高（誤改） | **國防部軍備局生產製造中心第401廠**<br>公告 `70645207`、`71025197`、`71273647`（共 3 筆） | `23916565` 已被改為 `20386565` 並記 `ubn_corrected` | 2024–2026 三年一致使用，非單次誤植；且兩組公告地址不同（臺中振興路 vs 左營信箱），**歸戶待確認、先不改原統編** | **自 `UBN_CORRECTIONS` 移除 `'23916565'`**，恢復原統編 `23916565` |
| **F-03** | 中（確認口徑） | **財團法人氣象應用推廣基金會**<br>公告 `70616040`、`70662578`（共 2 筆） | `77740514` 已被改為 `92007212` 並記 `ubn_corrected` | 兩組地址電話相同，屬同法人「扣繳統編」與「營業稅籍統編」（非打錯字）；分析歸戶可用 `92007212` | 兩者擇一：(1) 保留合併，於 log message 註明為「同法人扣繳統編歸戶」；或 (2) 僅收誤植統編，暫不更動原統編 |

*(註：國立臺灣師範大學 `03735302 → 03735202`（公告 `70561044`）處理完全正確；社團法人台灣社會改造協會 `82538751` 正確保留原統編。)*

---

## 七、v2 複驗紀錄（`clean_csv_20261210_v2`，2026-12-10）

Mars 依 PR #67（`db/DB設計說明.md` 區分「打錯」與「歸戶」）重新產出 `clean_csv_20261210_v2` 後，已針對全部 12 檔重跑全量自動化驗證，結果為 **PASS（0 Error、0 Warning）**：

### 1. F-01～F-03 修正確認
| 編號 | 廠商與公告編號 | v2 複驗結果 | 確認細節 |
|---|---|---|---|
| **F-01** | 全華圖書股份有限公司（公告 `70612740`） | PASS（已修正） | `award_vendor.vendor_ubn` 改為 `04383129`、`vendor_ubn_raw` 保留 `40383129`、`name_match` 重算為 `不一致`；`vendor.csv` 已移除 `40383129`，`04383129` 正確合併為 2 筆。 |
| **F-02** | 國防部軍備局第401廠（3 筆） | PASS（已撤回） | `23916565` 恢復原統編並回到 `vendor.csv`（3 筆）；`20386565` 回復 13 筆。 |
| **F-03** | 財團法人氣象應用推廣基金會（2 筆：`70616040`、`70662578`） | PASS（已標明） | `77740514 → 92007212`，`load_issue_log` 明確註記「歸戶：同法人扣繳／稅籍雙統編，歸戶併計」。 |
| **`ops/load_issue_log.csv`** | 異動筆數核對 | PASS | 總計 **273 筆**（`placeholder_vendor` 269 ＋ `ubn_corrected` 4：打錯 2 筆、歸戶 2 筆）。 |

### 2. 全量回歸檢核（v2）
- 12 檔列數與 v2 `README.md` 完全一致（UTF-8 無 BOM、表頭全過）；`core/vendor.csv` 維持 3,045 筆（移出 `40383129`、補回 `23916565`，不含種子 `00000000`）。
- 主外鍵與反向孤兒全為 **0**、14 項 CHECK 皆 **0 違規**、空值 15% 規則全過。
- 個資移除確認：`Responsible_Name` = **0**、`Company_Location` = **0**、JSON 解析錯誤 = **0**。
- 決標總額 `125,231,827,674.00`、預算總額 `127,846,882,302.00`（與 12/09 基準檔差異 `0.00`）。

---

## 八、後續追蹤與簽核檢核表

- **Mars（清洗定版）**：已完成 F-01～F-03 修正並產出 `clean_csv_20261210_v2`；另 `db/schema.sql` 第 2 行頂部註解仍標示 `草稿 v2.1`，下次改檔可順手更新為 `v2.2`。
- **Tim（PostgreSQL 17 匯入）**：**請直接採用 `clean_csv_20261210_v2` 作為正式入庫版**（並刪除第 1 版 `clean_csv_20261210`）。
- **Kelly（WBS 4.6 入庫後驗證）**：待 Tim 完成正式入庫後，將於資料庫端執行最終筆數、金額與主外鍵勾稽複驗。

- [x] `clean_csv_20261210` 入庫前全量資料稽核完成（Kelly，2026-12-10）
- [x] Mars 完成 F-01～F-03 修正並產出 `clean_csv_20261210_v2`（PR #67 已審查通過）
- [x] `clean_csv_20261210_v2` 全量複驗通過，0 Error / 0 Warning（Kelly，2026-12-10）
- [ ] Tim 以 v2 完成 PostgreSQL 17 正式匯入並回報 Issue #54
- [ ] Kelly 於正式入庫後完成資料庫端 4.6 勾稽複驗
