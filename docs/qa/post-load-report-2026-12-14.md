# WBS 4.6 入庫後驗證自動勾稽報告（主資料庫，2026-12-14）

> 對應 Issue #55。由 Tim 在地端主資料庫 VM 上執行 `python etl/verify_post_load.py --csv-dir <清洗檔> --db --report ...` 產出，Kelly 存檔。
> 公開存檔前已遮罩連線字串的帳號與主機位址（腳本自本次起會自動遮罩）。
> 本次驗證對象為**地端主資料庫**；雲端備援庫（Cloud SQL）可設 `DB_TARGET=backup` 以同一指令另行驗證。

- **執行時間**：2026-12-14 10:47:05
- **驗證模式**：`csv+db`
- **清洗檔來源**：`clean_csv_20261210_v2`
- **資料庫目標**：`postgresql+psycopg2://***@***:5432/tender_db`
- **整體判定**：**PASS（全數通過）**

## 檢核明細

| 構面 | 檢查項目 | 結果 | 說明 |
|---|---|---|---|
| CSV 檔案 | 12 檔完整性檢查 | PASS | 全部 12 檔齊全 |
| CSV 檔案 | UTF-8 無 BOM 檢查 | PASS | 全部為 UTF-8 無 BOM |
| 主鍵 | core.agency 主鍵唯一 | PASS | 1,753 筆唯一，重複 0 |
| 完整性 | core.tender_case 主外鍵與招標日期 CHECK | PASS | 共 21,448 筆｜重複=0, 分隔符=0, 機關孤兒=0, 分類無效=0, 日期CHECK=0 |
| 完整性 | core.award 主外鍵與預算 CHECK | PASS | 共 21,450 筆｜重複=0, 標案孤兒=0, 負預算=0 |
| 完整性 | core.award_flag 主外鍵與 detail CHECK | PASS | 共 4,475 筆｜違規=0 |
| 完整性 | core.vendor 統編格式、值域與種子衝突檢查 | PASS | 共 3,045 家｜違規=0, 與種子 00000000 衝突=False |
| 完整性 | core.award_vendor 主外鍵與條件唯一索引 | PASS | 共 21,594 列｜違規=0, 佔位廠商(00000000)=269 |
| 孤兒檢查 | CSV 反向孤兒檢查（無關聯子列之主檔） | PASS | 無決標標案=0, 無標案機關=0, 無得標廠商=0, 無廠商決標=0 |
| 個資安全 | staging.raw_gcis_company 無負責人／地址個資且 JSON 合法 | PASS | 檢查 3,053 筆｜個資殘留=0, 壞JSON=0 |
| 資料品質 | core/ops 空值率 15% 白名單規則 | PASS | 全部符合白名單 |
| 匯入日誌 | CSV ops.load_issue_log 拒絕／錯誤清單檢查 | PASS | 共 273 筆｜severity={'warning': 273}, log_type={'placeholder_vendor': 269, 'ubn_corrected': 4} |
| 種子資料 | category (7)、flag_type (12) 與佔位廠商 00000000 存在 | PASS | category=7, flag_type=12 |
| 筆數勾稽 | DB 各表筆數與清洗 CSV 完全一致 | PASS | 全部 12 表筆數 100% 吻合（含 vendor 種子 +1） |
| 金額勾稽 | DB 與 CSV 決標／預算總金額差異為 0.00 | PASS | 決標金額差=0.00, 預算金額差=0.00 |
| 孤兒檢查 | 資料庫正反向孤兒檢核 | PASS | 全數為 0 |
| 分析檢視表 | core.v_vendor_award_stats 可查詢且排除佔位廠商 | PASS | 統計廠商數=3,045, 含00000000筆數=0 |
| 個資安全 | DB staging.raw_gcis_company 零個資殘留 | PASS | 含負責人或地址筆數=0 |
| 匯入日誌 | ops.ingest_run 匯入狀態皆為 success | PASS | 總匯入次數=4, 非 success 筆數=0 |
| 匯入日誌 | ops.load_issue_log 無 error 或 rejected 拒絕列 | PASS | 分布={'warning:placeholder_vendor': 269, 'warning:ubn_corrected': 4} |

## 關鍵勾稽統計

- **CSV 決標筆數**：21,450
- **CSV 決標總金額**：125,231,827,674.00
- **CSV 預算總金額**：127,846,882,302.00
- **CSV 廠商數（不含種子 00000000）**：3,045
- **DB 決標總金額**：125,231,827,674.00
- **DB 預算總金額**：127,846,882,302.00

## 與入庫前稽核的對照

- `ops.load_issue_log` 273 筆（佔位廠商 269、統編改正 4：打錯 2、歸戶 2），與 `docs/qa/audit-report-2026-12-10.md` 第 2 版複驗結果一致。
- 判定：WBS 4.6 驗證項目（筆數、金額、孤兒、拒絕清單）全數通過，未發現需開 Issue 給入庫負責人的問題。
