# 一條龍專題分工（規劃書 v1.1 RAM ＋ v1.2 變動）

> 依規劃書修改版的對應：政府電子採購網 Mars、g0v 標案資料 Tim、經濟部商工行政 Kelly。

## 一、切片分工

每人負責一條完整切片，從資料來源一路做到入庫、API 與圖表。

| 切片 | 資料來源 | 寫入 DB | API | Dashboard | 相對難度 |
|---|---|---|---|---|---|
| Mars | 政府電子採購網（爬蟲，限速與快取） | `tender_case` 寫入 | `/tender/search` | 圖表 2 張（標案數量、金額分布） | 較高（爬蟲與分頁） |
| Tim | g0v 標案介接 | `tender_case` 寫入（與 Mars 共用） | `/tender/trend` | 圖表 2 張（月度趨勢、季度比較） | 中（資料聚合） |
| Kelly | 經濟部商工行政 | `vendor` 寫入與統編對應 | `/tender/vendor` | 圖表 2 張 ＋ 篩選器 | 中（資料對應與排名） |

## 二、共同工作（RAM）

| 工作 | 主責 | 審查 | 說明 |
|---|---|---|---|
| `db/schema.sql` 與 ER 圖 | Mars | Tim、Kelly | 三人共同審查，12/02 凍結 |
| `src/etl/clean.py` 清洗模組 | Tim | Mars、Kelly | 每人負責自己的來源，共用此模組 |
| 雲端備援與同步 | Tim | Mars | 包含連線設定範例，不含密碼 |
| Failover 演練 | Kelly | Tim | 12/21 前完成，紀錄於 `docs/failover_drill.md` |
| 系統架構圖 | Tim | Kelly | `docs/architecture.png` |
| Swagger 匯出與部署文件 | Mars（Swagger）、Kelly（`DEPLOY.md`） | 互相審查 | 12/21、12/24 完成 |
| API 契約 `docs/api_contract.md` | 全員 | 全員 | 12/02 凍結，變更需三人同意 |

## 三、v1.2 變動項目

| 編號 | 任務 | 期間 | 負責人 | 備註 |
|---|---|---|---|---|
| 2.0a | g0v 授權確認 | 12/01–12/03 | Tim | 未確認前不得入庫，結果寫入 `docs/data_license.md` |
| 1.2a | DB 拆表（`tender_case`／`tender_award`），更新契約與 Mock | 12/01–12/02 | Mars | 必須在凍結前完成 |
| 3.3a | 孤兒檢查與 `ingest_log` 記錄 | 12/10–12/12 | Mars | 與 3.3 同步進行 |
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

## 五、PM 每週輪值

| 週別 | PM 負責人 | 主要工作 |
|---|---|---|
| W1（12/01–12/07） | Kelly | 啟動會議紀錄、WBS 與 Issues 建立、12/07 SPI 計算 |
| W2（12/08–12/14） | Tim | 週會紀錄、風險表更新、12/14 SPI 計算 |
| W3（12/15–12/21） | Mars | 甘特圖製作、12/21 SPI 計算 |
| W4（12/22–12/28） | Kelly | 簡報整合、彩排流程、結案紀錄 |

## 六、簡報段落分工

| 段落 | 內容 | 負責人 | 草稿 | 定稿 |
|---|---|---|---|---|
| 1 | 主題介紹 | Kelly | 12/14 | 12/25 |
| 2 | 任務分工 | Tim | 12/14 | 12/25 |
| 3 | 工作時程（甘特圖） | Mars | 12/21 | 12/25 |
| 4 | 資料源介紹與蒐集規劃 | 各人講自己的來源 | 12/14 | 12/25 |
| 5 | 資料庫設計與系統架構圖 | Mars（DB）、Tim（架構） | 12/21 | 12/25 |
| 6 | Dashboard 與 API 功能說明 | 各人講自己的切片 | 12/21 | 12/25 |
| 7 | 遇到的困難與解決方法 | 全員 | 12/25 | 12/26 |

## 七、里程碑

| 里程碑 | 日期 | 內容 |
|---|---|---|
| M0 | 12/01–12/02 | 啟動會議、Schema 與 API 契約凍結、Mock JSON 產出 |
| M1 | 12/07 | 三源資料抓取完成，W1 驗收，第一次 SPI |
| M2 | 12/14 | 資料清洗入庫、雲端庫可連線、Dashboard 以 Mock 出圖、簡報草稿第一版 |
| M3 | 12/21 | 三支 API 接真實資料、Dashboard 串接、Failover 演練、甘特圖完成 |
| M4 | 12/24 | Code Freeze（22:00 後僅接受修 bug 的 PR） |
| M5 | 12/28 | 最終交付與發表，打 tag `v1.0` |
