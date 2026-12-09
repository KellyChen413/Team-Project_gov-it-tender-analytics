# 一條龍專題分工（規劃書 v1.3，2026/12/09 更新）

> 依規劃書修改版的對應：政府電子採購網 Mars、g0v 標案資料 Tim、經濟部商工行政 Kelly。
> v1.3（12/09）起：改為「依功能分的一條龍」，每人負責一個分析主題，從資料、API、圖表到簡報段落；清洗由 Mars、資料庫平台由 Tim 作為共用基礎；入庫後驗證由 Kelly 負責；PM 固定由 Kelly 擔任。與規劃書不一致時，以規劃書第六節為準。

## 一、切片分工（v1.3）

| 成員 | 資料來源 | 清洗／資料庫 | API | Dashboard | 其他 |
|---|---|---|---|---|---|
| Mars（標案搜尋） | 政府電子採購網（爬蟲，限速與快取） | schema、ERD、鍵值表、DB 拆表、統一清洗（含 3.8 非公司型態標註） | `/tender/search` | 圖表 #2 前 10 大機關、#3 類別占比、#7 搜尋表格 | — |
| Tim（採購趨勢） | g0v 標案介接 | 主要資料庫建置與入庫（含 `vendor` 寫入、入庫前驗證、`ingest_log`） | `/tender/trend`、Swagger | 圖表 #1 月度趨勢、#6 決標率趨勢 | 雲端備援、Failover 演練、部署文件 |
| Kelly（廠商分析） | 經濟部商工行政 | 入庫後驗證（自動勾稽腳本） | `/tender/vendor` | 框架與共用篩選列、圖表 #4 前 10 大廠商、#5 廠商比較 | PM（固定）、簡報統整 |

剩餘工作量（12/09 起，工作天數 ×（1－進度））：Kelly 約 33 天（PM 約 18、技術約 15）、Mars 約 33 天、Tim 約 40 天；全員共同工作約 22 天另列。Dashboard 篩選連動測試併入 0.4 整合測試，三人一起做。

## 二、共同工作（RAM）

| 工作 | 主責 | 審查 | 說明 |
|---|---|---|---|
| `db/schema.sql` 與 ER 圖 | Mars | Tim、Kelly | 完成版待開 PR（#33） |
| `etl/clean.py` 統一清洗 | Mars | Tim、Kelly | v1.3 起統一處理，以 Kelly 第一階段清洗為基礎 |
| 入庫與入庫前驗證 | Tim | Mars | `ingest_log` 記錄拒絕清單 |
| 入庫後驗證 | Kelly | Tim | 不改入庫程式，有問題開 Issue 給 Tim |
| 雲端備援與同步 | Tim | Mars | 包含連線設定範例，不含密碼 |
| Failover 演練 | Tim | Kelly | 12/21 前完成，紀錄於 `docs/failover_drill.md` |
| 系統架構圖 | Tim | Kelly | `docs/architecture.png` |
| Swagger 匯出與部署文件 | Tim | Mars | 12/21、12/28 完成 |
| Dashboard 框架 | Kelly | Mars、Tim | 各人圖表放在 `dashboard/`，Kelly 提供框架與篩選列；連動測試於 0.4 三人一起做 |
| API 契約 `docs/api_contract.md` | 全員 | 全員 | PR #49，三人核准後凍結，變更需三人同意 |

## 三、v1.2 變動項目

| 編號 | 任務 | 期間 | 負責人 | 備註 |
|---|---|---|---|---|
| 2.0a | g0v 授權確認 | 12/01–12/03 | Tim | 未確認前不得入庫，結果寫入 `docs/data_license.md` |
| 1.2a | DB 拆表（`tender_case`／`tender_award`），更新契約與 Mock | 12/01–12/02 | Mars | 必須在凍結前完成 |
| 3.3a | 孤兒檢查與 `ingest_log` 記錄 | 12/10–12/12 | Tim（v1.3 由 Mars 移交） | 併入 4.5 入庫 |
| AI-3 | 語意商機推薦（TF-IDF 版） | 12/15–12/19 | Kelly | 選作，12/21 前未完成則不納入交付 |

## 四、路徑與審查

| 路徑 | 主責 | 審查 |
|---|---|---|
| `etl/gov_crawler/` | Mars | Tim |
| `etl/g0v_loader/` | Tim | Kelly |
| `etl/moea_loader/` | Kelly | Mars |
| `etl/clean.py` | Tim | Mars、Kelly |
| `db/` | Mars | Tim、Kelly |
| `api/routers/search.py` | Mars | Tim |
| `api/routers/trend.py` | Tim | Kelly |
| `api/routers/vendor.py` | Kelly | Mars |
| `infra/` | Tim | Kelly |
| `frontend/charts/<負責人>/` | 各人 | 其他兩人 |
| `docs/api_contract.md` | 全員 | 全員 |

注意：上表路徑是 v1.1 的設計，與目前骨架的 `src/crawler/`、`src/etl/`、`src/api/`、`dashboard/` 不一致，需要統一後再更新 CODEOWNERS。

## 五、專案經理（v1.3）

PM 固定由 Kelly 擔任（取消每週輪值），負責 WBS、週會紀錄、風險表、每週 SPI 與甘特圖更新。甘特圖以 Excel 為唯一來源。

## 六、簡報段落分工

| 段落 | 內容 | 負責人 | 草稿 | 定稿 |
|---|---|---|---|---|
| 1 | 主題介紹 | Kelly | 12/14 | 12/25 |
| 2 | 任務分工 | Kelly | 12/14 | 12/25 |
| 3 | 工作時程（甘特圖） | Kelly | 12/21 | 12/25 |
| 4 | 資料源介紹與蒐集規劃 | 各人講自己的來源 | 12/14 | 12/25 |
| 5 | 資料庫設計與系統架構圖 | Mars（DB）、Tim（架構） | 12/21 | 12/25 |
| 6 | Dashboard 與 API 功能說明 | 各人講自己的圖表與 API | 12/21 | 12/25 |
| 7 | 遇到的困難與解決方法 | 全員 | 12/25 | 12/26 |

## 七、里程碑

| 里程碑 | 日期 | 內容 |
|---|---|---|
| M0 | 12/01–12/02 | 啟動會議、Schema 與 API 契約凍結、Mock JSON 產出 |
| M1 | 12/07 | 三源資料抓取完成，W1 驗收，第一次 SPI |
| M2 | 12/14 | 資料清洗入庫、雲端庫可連線、簡報草稿第一版 |
| M3 | 12/21 | Dashboard 框架以 Mock 出圖（12/16）、三支 API 接真實資料、Dashboard 串接、Failover 演練、甘特圖完成 |
| M4 | 12/24 | Code Freeze（22:00 後僅接受修 bug 的 PR） |
| M5 | 12/28 | 最終交付與發表，打 tag `v1.0` |
