# 資料庫設計說明 v2.2（決標資料：標的分類 84、841–849，2024–2026）

- 撰寫：Mars（與 Claude、agy 討論整理），2026-12-09
- 檔案（皆在 `db/`）：`schema.sql`（DDL 草稿）、`er-diagram.md`（Mermaid 原始碼，GitHub 會直接顯示成圖）、`ERD_mermaid.svg`（標準鴨爪符號 ER 圖）、`ERD_表格版.png`（依 schema 分色的 ER 圖）
- 狀態：**設計已定，尚未在 PostgreSQL 實際執行、尚未匯入真實資料驗證**
- 資料狀態：**決標資料尚未清洗**。流程是先清洗、再入庫（見第 5 節）
- 部署與設定：由 Tim 負責（見第 7 節）

## 版本紀錄

| 版本 | 日期 | 改了什麼 | 為什麼 | PR |
|---|---|---|---|---|
| v1 | 2026-12-01 | 3 張表：`vendor`、`tender_case`（以案號 `case_no` 為主鍵）、`tender_award`（每家得標廠商一列） | 規劃書 v1.2 的草稿 | 專案骨架 |
| v2 | 2026-12-09 | 拆成 staging（原始文字）／core（正規化、PK/FK）／ops（匯入紀錄、問題紀錄）三層。v1 的 `tender_award` 拆成 `core.award`（一則決標公告一列）與 `core.award_vendor`（決標公告 × 得標廠商）；新增 `agency`、`award_flag`、`category`、`flag_type` 與 `v_vendor_award_stats`；`tender_case` 改以「機關代碼＋案號」識別 | 案號在不同機關會重複，不能單獨當主鍵；一案可能分批決標、有多則決標公告；一則決標可能有多家廠商；原始資料要能追溯，清洗問題要留紀錄 | #62 |
| v2.1 | 2026-12-09 | `tender_id` 分隔符號統一為 `\|`（例：`3.15.86\|A0S231931`） | 對齊 API 契約與清洗檔 | #62 |
| v2.2 | 2026-12-10 | `tender_case` 新增 `tender_announce_date`（第一次招標公告日）、`bid_deadline`（截止投標日）、`tender_notice_status`；新增 `staging.raw_pcc_tender`；刪除 `award_vendor.suggested_ubn`，打錯的統編清洗時直接改正，原值留在 `vendor_ubn_raw`；`award_flag.detail` 加 CHECK；`ingest_run.file_md5` 改名 `source_md5`（資料夾用 manifest MD5）；`ingest_run.source_name` 加 `pcc_tender`、`load_issue_log.log_type` 加 `ubn_corrected`；補空值 15% 規則與匯入順序 | 要算「招標到決標天數」；同一家廠商不能因打錯統編拆成兩家；空值過高的欄位逐一檢討 | #65 |
| v2.2（文件補充） | 2026-12-10 | 只更新本說明：統編改正分「打錯」與「歸戶」兩類，記錄稽核後的對照（schema 未變） | 依入庫前稽核 F-01～F-03 | #67 |

被否決或延後的提案見第 4 節。

---

## 1. 設計原則

1. **原始與清洗分開。** `staging` 照來源原樣存，永遠不改；`core` 是清洗後、型別正確、主外鍵相連的資料。清洗規則寫錯時，可以從 staging 重新清洗，不必重爬。
2. **有固定編號就用固定編號當主鍵。** 決標公告編號、統編、機關代碼、分類代碼都是外部固定的編號，重新匯入後不會改變。只有沒有可靠編號的地方才用自動編號。
3. **有疑義的資料不刪除，只掛旗標。** 分析時再決定要不要排除，例如 845 類、事務機類。
4. **一件事只存在一個地方。** 例如機關名稱只存在 `agency`，改名只改一處。
5. **不存個資。** 商工登記的負責人姓名、廠商地址都不進資料庫、repo 和 API。原始檔只留在本機。

## 2. 分層

| schema | 用途 | 規則 |
|---|---|---|
| `staging` | 原始資料 | 值全部存成文字，欄名照來源。**只從 data/raw 的檔案全量重灌**，不直接打 API |
| `core` | 清洗後資料 | 主外鍵相連，供分析和 API 使用 |
| `ops` | 匯入紀錄 | 每次匯入的狀態和問題 |

**PostgreSQL：一個資料庫 `tender_db`，內含這三個 schema，不是三個資料庫。** 同一個資料庫裡才能直接跨 schema JOIN、在同一個交易裡從 staging 寫到 core。

staging 和 core 之間**不設外鍵**。staging 每次會清空重灌，外鍵會擋住清空。追溯原始資料時，用決標公告編號對回：`core.award.notice_no` 對 `staging.raw_award."決標公告編號"`。舊版本則靠 data/raw 裡的原始檔。

## 3. 各表說明

### ops 層

**`ops.ingest_run`：每次匯入記一列**

| 欄位 | 型別 | 說明 |
|---|---|---|
| run_id | INTEGER 自動編號，主鍵 | 匯入本身沒有外部編號 |
| source_name | VARCHAR(20) | pcc（決標）、pcc_tender（招標公告列表）、g0v 或 gcis |
| source_file | VARCHAR(200) | 匯入的檔名 |
| source_md5 | CHAR(32) | 來源指紋，用來發現同一來源重複匯入。單一檔案是該檔的 MD5；g0v 這種資料夾來源是 manifest MD5（只算 `*.json`、排除 `.DS_Store` 等隱藏檔，依相對路徑排序，每檔一行「相對路徑 TAB 檔案MD5」，再對整段算 MD5）。算法也寫在欄位的 `COMMENT`。只偵測內容變動，不是資安用途，所以用 MD5 就夠 |
| row_count | INTEGER | 匯入幾列，事後核對用 |
| status | VARCHAR(10) | running、success 或 failed，看一眼就知道是否中斷 |
| started_at / finished_at | TIMESTAMPTZ | 開始和結束時間 |

**`ops.load_issue_log`：匯入時發現的問題**

| 欄位 | 型別 | 說明 |
|---|---|---|
| issue_id | INTEGER 自動編號，主鍵 | |
| run_id | INTEGER，外鍵 | 屬於哪一次匯入 |
| severity | VARCHAR(10) | error 是被擋下來；warning 是有匯入但要注意 |
| log_type | VARCHAR(30) | rejected、orphan_award、placeholder_vendor、unmapped_note、ubn_corrected（統編已依人工確認改正） |
| ref_key | VARCHAR(100) | 出問題的那筆，例如決標公告編號 |
| message | TEXT | 說明 |

匯入摘要不放這張表，改看 `ingest_run` 的 `row_count` 和 `status`。

### staging 層

| 表 | 內容 | 說明 |
|---|---|---|
| `raw_award` | 決標 CSV 的 18 欄原樣，加上 raw_id、source_file、loaded_at | 全部存成文字，髒值也匯得進來，轉型留給清洗步驟。對決標公告編號建索引，方便追溯 |
| `raw_g0v_notice` | 機關代碼、案號、公告類型、整包 JSON | 只留跟我們決標公告有關的紀錄 |
| `raw_pcc_tender` | 採購網「標的分類查詢」招標公告列表的 11 欄原樣 | 一則公告一列。列表每次傳輸只顯示最新版本：第一次公告被更正時，只看得到更正公告和更正日。對「機關名稱＋案號」建索引，對應標案用 |
| `raw_gcis_company` | 統編、查詢狀態、查詢時間、整包 JSON | **CHECK 擋掉 JSON 裡的負責人姓名**：匯入程式忘了刪，資料庫也會拒收 |

staging **不設 run_id**。這張表只保留最新快照，run_id 沒有意義。保留 source_file 和 loaded_at 兩個普通欄位，出事時能查到資料從哪個檔、哪天來的。

### core 層

**`core.agency`：機關**
- 主鍵 `agency_code` VARCHAR(20)，例如 `3.15.86`。代碼裡有小數點，不能用數字型別。
- `agency_name`：同一代碼對應多個名稱時（共 11 個），取最新的名稱。

**`core.category`：標的分類**
- 主鍵 `category_code` 用 VARCHAR(3)。84 只有 2 碼，CHAR(3) 會自動補空白變成「84 」。
- 原始資料把代碼和名稱擠在同一格，例如「842 軟體執行服務」，拆開後篩選用代碼、顯示用名稱。

**`core.tender_case`：標案，一個「機關代碼＋案號」一列**

| 欄位 | 說明 |
|---|---|
| tender_id | **主鍵**，值是「機關代碼\|案號」，例如 `3.15.86\|A0S231931`。由資料庫自動算出，不能手動填 |
| agency_code、case_no | 兩個拆開的獨立欄位；agency_code 同時是指向 agency 的外鍵。兩欄都不准含 `\|` |
| title、category_code、tender_method | 已驗證：同一個「機關代碼＋案號」的多則公告，這三項完全一致，差異為 0 |

| tender_announce_date | 第一次招標公告日，用來算「招標到決標的天數」 |
| bid_deadline | 同一則公告的截止投標日 |
| tender_notice_status | 招標公告的取得狀態，說明上面兩欄為什麼是空的：found、pending、not_applicable、not_found（定義見 5.1） |

- 兩個日期只有 found 才有值，其他狀態一律為 NULL，由 `ck_tender_notice_dates` 保證。
- 招標公告上的預算不另外存：決標公告上的「預算金額」就是招標時公告的預算（與採購網「已公告資料：預算金額」逐筆相同），已經在 `award.budget_amount`。
- 原本的「有沒有招標公告」（has_tender_notice）由 tender_notice_status 取代：只有是／否兩種值，分不出「本來就沒有」和「還沒查到」。

主鍵的決定（Mars 決定：tender_id = 機關代碼|案號，另外保留兩個拆開的欄位）：
- **只用案號不行**：complete 檔裡有 714 個案號被不同的機關重複使用，一定要和機關代碼合起來才唯一。
- **為什麼是串起來的字串，而不是流水號**：
  - 看到 tender_id 就知道是哪個機關的哪個案子，查資料、除錯都直觀。
  - 值由「機關代碼＋案號」決定，重新匯入也不會變，不用擔心流水號重排。
  - award 只要一欄 tender_id 就能指向標案，JOIN 一個條件就好。
- **怎麼避免串字串的問題**：
  - **兩邊不一致**：tender_id 用 generated column，由資料庫依兩欄自動算出，不能手動填，所以永遠一致。
  - **分隔符號切不開**：用 `|`，與 API 契約（PR #49）和清洗檔一致。資料驗證過，機關代碼只有數字、英文大寫和點，complete 與 full 檔的案號沒有任何一筆含 `|`；另外用 CHECK 禁止兩欄出現 `|`。
  - **`|` 會不會影響 SQL**：放在字串值裡就是普通字元；`LIKE` 的特殊字元只有 `%` 和 `_`；只有用正規表示式（`~`、`SIMILAR TO`）搜尋時要跳脫。不用 `:` 的原因是 SQLAlchemy 的 `text()` 會把 `:名稱` 當成參數佔位符。程式一律用參數化查詢傳值。
  - **機關代碼不能當外鍵**：agency_code 仍是獨立欄位，照樣指向 agency。
- **機關改制不影響主鍵**：資料驗證過，PCC 在機關改名、改制時沿用原代碼（例如 A.23 行政院環境保護署→環境部、A.15.24 臺鐵局→國營臺灣鐵路公司、A.19.6 農委會→農業部農田水利署）。決標公告是已發布的歷史紀錄，入庫後不會去改它的機關代碼，所以不需要 ON UPDATE CASCADE。
- **但要注意機關名稱**：有 11 個代碼對應多個名稱、8 個名稱對應多個代碼（例如經濟部工業局拆成產業發展署和數位產業署）。這影響 `agency` 表取哪個名稱、以及「依機關統計」的結果，不影響主鍵。
- API 可以直接用 tender_id 查詢，用 query param 傳入。

案號變更的對照表先不建。目前沒有任何案號被改過的證據，等抓了招標公告、真的發現再建。

**`core.award`：決標公告，一則公告一列**

| 欄位 | 說明 |
|---|---|
| notice_no | **主鍵，決標公告編號**（8 碼）。更正公告沿用同一編號，只保留最新版 |
| tender_id | 外鍵，指向標案。分批決標時，一個標案會有多則決標公告 |
| announce_date、award_date | 公告日期、決標日期 |
| award_method、bidder_count、is_corrected、source_url | 決標方式、投標廠商數、是否為更正版、原始公告網址 |
| award_amount | 允許負數，另外用旗標標示。資料裡有一筆 −287,000 |
| budget_amount | **決標公告上寫的預算**。分批決標的 2 組案子，各批預算不同，所以這個預算屬於公告，不屬於標案 |

原本的 `data_note`（資料備註）已經刪除，改用旗標記錄。原本只有 14 列有備註：12 列是分類不符，2 列是決標金額不公開。

**`core.flag_type` 和 `core.award_flag`：旗標**
- 共 12 種旗標：多家得標、845 維修類、事務機類、843 無資訊詞、分類與內文不符、決標日早於 2024、決標金額空白或非正數、**決標金額不公開**、預算為 0、決標高於預算、決標達預算 5 倍、**未分類的備註（unmapped_note）**。
- `award_flag` 的主鍵是「決標公告編號＋旗標代碼」，`detail` 欄放細節，例如分類不符時填公告內文的分類 886。
- `detail` 用 CHECK（`ck_flag_detail`）鎖住：category_mismatch 和 unmapped_note **一定要填**，其他旗標**不准填**。寫死在 CHECK 而不是用觸發器，因為旗標本來就是固定清單，觸發器維護成本更高。
- 為什麼不做成 10 幾個是／否欄位：新增旗標時只要加一列，不用改表結構。
- 以後出現沒見過的備註，就掛 unmapped_note，原文放進 detail，同時在 load_issue_log 記一筆 warning。

**`core.vendor`：廠商**
- 主鍵 `vendor_ubn` CHAR(8)，限制只能是 8 個數字。不能用數字型別，否則開頭的 0 會不見。
- 佔位廠商：統編 `00000000`、名稱 `UNKNOWN`。原始統編不是 8 碼的列掛在這裡，原始值另外保存在 award_vendor。
- 其他欄位：採用的名稱（商工名稱優先）、名稱類型、統編檢查碼是否通過（新制，除以 5）、商工登記是否查到、商工名稱、公司狀態、資本額、設立日期、查詢時間、驗證結果。
- 名稱類型、公司狀態、驗證結果都用 CHECK 限制只能填固定幾種值。
- **不存負責人和地址。**

**`core.award_vendor`：誰得了哪則決標**
- 主鍵是「決標公告編號＋序號」。不能用「公告＋統編」：有 9 則公告各有 2 個以上的無效統編，全部會變成 00000000，主鍵就重複了。
- 另外加上限制：同一則公告的有效統編不可重複（00000000 除外）。資料已驗證重複數為 0。
- 同時保存清洗後的統編（外鍵）、公告上的原始名稱和原始統編，以及名稱比對結果（一致、不一致、分公司對總公司名稱，或 NULL）。
- **人工確認的統編，清洗時直接改正**（Mars 決定，2026-12-10）：
  - 分兩種類型：**打錯**（公告上的統編打錯，改回正確統編）、**歸戶**（同一個法人有兩個統編，例如扣繳與稅籍，併成一家統計）。
  - `vendor_ubn` 填改正後的統編，`vendor_ubn_raw` 保留公告上的原值，並在 load_issue_log 記一筆 warning（log_type = ubn_corrected），訊息寫明是打錯還是歸戶。這樣同一家廠商不會在統計裡拆成兩家。
  - 修正對照寫在 `etl/clean.py` 開頭的 `UBN_CORRECTIONS`，依據、確認人、確認日寫在註解（CSV 不進版控，所以不另外放檔案）。可以在 PR 審查，重跑結果也固定。只收已確認的；還沒查完的留在人工核對清單。
  - 找出被改過的列：`vendor_ubn <> vendor_ubn_raw`，且 `vendor_ubn_raw` 是 8 碼數字。
  - 修正後的錯誤統編不再有任何公告指向，不放進 vendor 表；商工原始查詢結果仍留在 staging。
  - 改正後若和同一則公告的其他廠商撞號，就不改，記一筆 error。
  - 2026-12-10 稽核後的對照：打錯 2 組、歸戶 1 組。軍備局第 401 廠（23916565）12/09 人工核對為地址不同、待確認，**不改**。
- 原本的 `suggested_ubn`（建議統編，只供參考）**已刪除**，改成上面的直接改正。
- **這張表不放金額。** 多家得標的公告只有一個總金額，每家都填的話，加總會重複計算。
- 公告有更新時，在**同一個交易內**刪掉該公告的廠商列再重建，不逐列 UPSERT，避免更正公告調換廠商順序後錯位。

### 分析 view：`core.v_vendor_award_stats`

多家得標的金額規則（Mars 決定選 iii）：
- **廠商排名只算單獨得標的件數和金額。**
- 共同得標另外列出件數和總額，**不分攤**給各家。
- 排除佔位廠商 00000000。

沒有選「每家都算全額」，因為各家加總後會超過市場總額；也沒有選「平均分攤」，因為那等於自己捏造分包比例。多家得標只有 64 則，不到 0.3%。

## 4. 討論中被否決或延後的提案

| 提案 | 結果 | 理由 |
|---|---|---|
| 只用案號當標案主鍵 | 否決 | 714 個案號跨機關重複 |
| 用「機關代碼＋案號」兩欄當複合主鍵 | 否決（Mars） | award 要帶兩欄外鍵 |
| 標案用流水號當主鍵 | 否決（Mars） | 號碼沒有意義，重新匯入可能重排；改用「機關代碼\|案號」 |
| 案號變更對照表 | 延後 | 目前沒有證據，等抓了招標公告再看 |
| staging 保留 run_id 和 raw_id 外鍵 | 否決 | staging 每次清空重灌，外鍵會擋住清空，run_id 也沒有意義 |
| 連線紀錄寫進資料表（含 PG17 登入觸發器） | 不做 | 課堂專題規模下屬於過度設計；觸發器出錯可能擋住所有人登入 |
| 保留 data_note 自由文字欄 | 否決 | 改用旗標加 detail |
| tender_case 的招標預算、has_tender_notice | 刪除 | 招標預算與 award.budget_amount 重複；has_tender_notice 改為四種狀態的 tender_notice_status |
| tender_case 的招標公告日（第一次刪除時 100% 空值） | 恢復（Mars，2026-12-10） | 抓了採購網招標公告列表後有一半有值，另一半的空值由狀態欄說明 |
| 一對多的招標公告表（tender_notice） | 延後 | 目前只需要「第一次」的值；原始列表已在 staging.raw_pcc_tender，要分析重新招標、多次更正時再建 |
| award_vendor.suggested_ubn（建議統編只供參考） | 刪除（Mars） | 確認打錯的直接改正，原值留在 vendor_ubn_raw |
| 另建 vendor_review 人工核對表 | 不做 | 改成清洗程式裡的修正對照，未確認的留在人工核對清單 |
| 指紋改用 SHA-256 | 否決 | 只偵測內容變動，不是資安用途 |

## 5. ETL 必須遵守的規則

資料流向：**原始檔 → staging（原樣）→ 清洗 → core**。原始資料可以先進 staging；**core 只收清洗完成的資料**。

1. 爬蟲和查詢**一律先寫成檔案**，staging 只從檔案**全量重灌**。
2. 匯入商工資料時，先拿掉 `Responsible_Name` 再寫進 staging。
3. 寫入 core 時做 UPSERT：標案以 tender_id（機關代碼|案號）比對，決標以決標公告編號比對。
4. award_vendor 以公告為單位，在同一交易內整組刪除再重建。
5. 每次匯入在 ingest_run 記一列，有問題就寫一筆 load_issue_log。
6. **空值超過 15% 的欄位要檢討**（Mars 規則）。只套用在 core 和 ops；staging 照原樣保存，不適用。以下是檢討過、刻意保留的欄位：

| 欄位 | 空值率 | 保留理由 |
|---|---|---|
| core.award_flag.detail | 99.7% | 只有兩種旗標有細節，由 `ck_flag_detail` 保證語意 |
| core.tender_case.tender_announce_date、bid_deadline | 約 50% | 44% 是限制性招標本來就沒有招標公告，6% 是第一次公告被更正、原公告日待查；原因寫在 tender_notice_status，由 `ck_tender_notice_dates` 保證 |

7. **匯入清洗結果**：`python -m etl.clean` 輸出 `data/processed/clean/{staging,core,ops}/`，CSV 欄名和資料表相同，空欄位代表 NULL。
   - `COPY` 一律寫出欄位清單（自動編號、`tender_id`、`loaded_at` 等由資料庫產生的欄位不在 CSV 裡）。
   - core 依外鍵順序匯入：agency → tender_case → award → award_flag → vendor → award_vendor（category、flag_type、佔位廠商已由 schema.sql 寫入）。
   - 先依 `ops/ingest_run.csv` 建立匯入紀錄取得 run_id，再把 `load_issue_log.csv` 的 source_name 換成對應的 run_id 寫入；寫 log 用另一條連線，避免主交易 ROLLBACK 時連問題紀錄一起消失。

### 5.1 招標公告

**來源**：採購網「標的分類查詢」的招標公告列表（`src/crawler/pcc_category_tenders.py`，2023-01-01 起，7 個分類），存在 `data/raw/pcc/tender/`，原樣進 `staging.raw_pcc_tender`。列表沒有機關代碼，用「機關名稱＋案號」對回標案；已驗證這個組合在決標資料裡唯一，不會對到兩個機關代碼。

**第一次招標公告**（Mars 決定）：同一個標案取**傳輸次數最小**的那一則，**排除更正公告**。招標到決標天數 = 決標日期 − 第一次招標公告日。

**狀態定義**：

| tender_notice_status | 意思 | 2026-12-10 標案數 |
|---|---|---|
| found | 第一次公告是原公告，日期直接取用 | 10,638 |
| pending | 第一次公告後來被更正，列表上只看得到更正日。原公告日要開更正公告的明細頁（有「原公告日」欄）才拿得到，補抓前兩個日期留空 | 1,322 |
| not_applicable | 招標方式是「限制性招標（未經公開評選或公開徵求）」，**而且**在完整列表裡確實查無招標公告。不是單憑招標方式推定 | 9,482 |
| not_found | 其他招標方式卻查無招標公告 | 6 |

**pending 維持現狀**（Mars 決定，2026-12-10）：不查明細頁。已檢查過本機所有資料，只有 g0v 能補 17 案（g0v 每日公告的日期不連續，不能當成「第一次公告」的來源），數量太少，不另外加一個來源。招標到決標天數的分析只用 found 的標案。

**還沒決定**：以後如果要補 pending，截止投標日要用更正後實際生效的日期，還是原公告上的日期。

**以後要分析重新招標、多次更正時**，再建一對多的招標公告表：不能用 tender_id 當主鍵；「取第一次還是最後一次」在 VIEW 裡定義，不靠覆蓋資料決定。

## 6. 尚未完成

- DDL 還沒在 PostgreSQL 實際執行過。
- 清洗只用 complete 檔（21,450 則）。full 檔另有 4,411 則決標公告缺明細（得標廠商、決標日期等），目前不處理（Mars 決定，2026-12-10），所以分析不含這 17%。
- 清洗程式 `etl/clean.py` 已完成，輸出 `data/processed/clean/{staging,core,ops}/`，已對照本 schema 驗證主外鍵和 CHECK；還沒實際 COPY 進 PostgreSQL。
- 旗標種類、名稱類型、公司狀態等值域，是依目前蒐集的資料初步訂的；清洗時如果出現新的值，要回頭更新 schema。
  - 公司狀態的值域可能會擋下沒列到的狀態。
- 資料庫角色和權限 `roles.sql` 還沒寫（SD 待決策 S-7）。
- SD 文件第 8 節的 ERD、規劃書第 4 節「以案號對應」的寫法都還沒更新。

## 7. 交給 Tim 的部署事項

1. **PostgreSQL 17。** `CREATE EXTENSION pg_trgm` 需要有權限的帳號執行，用於標案名稱的模糊搜尋。
2. **三個 schema：** staging、core、ops。
3. **角色**（依 SD 規劃）：
   - `tender_owner` 擁有所有物件。
   - `tender_etl` 可以讀寫 staging、core、ops。
   - `tender_api` 只能 SELECT core，**看不到 ops 和 staging**。
4. **管理員要能即時監控連線（需求先記下，不另外建表）：**
   - 目前的連線：查 PostgreSQL 內建的 `pg_stat_activity`。
   - 成功和失敗的登入：開啟 `log_connections` 和 `log_disconnections`，從伺服器 log 讀取。失敗的登入只有這裡看得到。
   - 之後的管理 UI 從這兩處取資料。
5. **個資：** 負責人姓名不能出現在資料庫、API 或任何共享位置。
