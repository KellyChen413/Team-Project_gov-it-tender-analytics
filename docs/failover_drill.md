# 手動 Failover 演練紀錄（WBS 6.2｜Issue #40）

- **演練日期**：2026-12-18 18:48（+08:00）
- **執行人員**：Tim（主責）
- **依據文件**：`docs/SD-系統設計文件.md` 第 7.3 節（FR-09、FR-11）與第 12.1 節
- **演練架構**：
  - **主庫（Primary）**：地端 Ubuntu 26.04 ARM64 VM 原生 PostgreSQL 16（`tender_db`）
  - **備援庫（Backup）**：GCP Cloud SQL for PostgreSQL 16（`asia-east1`，經 Cloud SQL Auth Proxy 加密通道 `127.0.0.1:6543`，未開公網白名單）
  - **切換機制**：修改 `.env` 之 `DB_TARGET=primary | backup` 並重啟 FastAPI（`src/api/main.py`）
- **整體結果**：**PASS（四階段全數通過，主備 14 張表筆數與總金額 100% 一致，切換前後 API 回應完全一致）**

---

## 一、演練前主備資料一致性驗證（`ops/verify_counts.py`）

實際以 `ops/verify_counts.py` 比對地端主庫與 GCP Cloud SQL 備援庫：

```text
資料表                                  主庫        備援庫       差異  狀態
------------------------------------------------------------------
core.agency                       1,753      1,753       +0  PASS
core.award                       21,450     21,450       +0  PASS
core.award_flag                   4,475      4,475       +0  PASS
core.award_vendor                21,594     21,594       +0  PASS
core.category                         7          7       +0  PASS
core.flag_type                       12         12       +0  PASS
core.tender_case                 21,448     21,448       +0  PASS
core.vendor                       3,046      3,046       +0  PASS
ops.ingest_run                        4          4       +0  PASS
ops.load_issue_log                  273        273       +0  PASS
staging.raw_award                21,450     21,450       +0  PASS
staging.raw_g0v_notice           29,494     29,494       +0  PASS
staging.raw_gcis_company          3,053      3,053       +0  PASS
staging.raw_pcc_tender           25,036     25,036       +0  PASS
------------------------------------------------------------------
決標金額總計：主庫 125,231,827,674.00 ｜ 備援庫 125,231,827,674.00 [PASS]
預算金額總計：主庫 127,846,882,302.00 ｜ 備援庫 127,846,882,302.00 [PASS]
總體結果：PASS（主備完全一致）
```

---

## 二、四階段手動 Failover 實測紀錄

| 階段 | 時間（+08:00） | `DB_TARGET` | `GET /health` | `GET /tender/vendor?top=3` | 耗時 | 結果 |
|---|---|---|---|---|---:|---|
| ① 正常主庫基線 | 2026-12-18 18:48:11 | `primary` | **200** `{"status":"ok","database":"primary"}` | **200**（前 3 名：中華電信企業客戶分公司、資拓宏宇、關貿網路） | 1,277.8 ms | PASS |
| ② 模擬主庫故障 | 2026-12-18 18:48:11 | `primary`（斷線） | **503** `{"detail":"資料庫無法連線（database=primary）"}` | **503** | 26.5 ms | PASS |
| ③ 手動切換備援庫 | 2026-12-18 18:48:13 | `backup`（GCP） | **200** `{"status":"ok","database":"backup"}` | **200**（回傳 JSON 與階段 ① **完全一致**） | 1,868.8 ms | PASS |
| ④ 主庫修復回切 | 2026-12-18 18:48:14 | `primary` | **200** `{"status":"ok","database":"primary"}` | **200**（回傳 JSON 與階段 ① **完全一致**） | 353.3 ms | PASS |

- **切換前後資料一致性比對**：`phase1_normal_primary["vendor_body"] == phase3_failover_backup["vendor_body"]` → **`True`**（筆數、排序、金額、資本額與前三大機關皆完全相同）。

---

## 三、切換作業規則與標準程序（SOP）

1. **偵測故障**：`GET /health` 回傳 `503` 且 `database=primary` 無法連線。
2. **暫停 ETL**：切換至備援庫期間**暫停所有地端 ETL 寫入**，備援庫僅供 API 唯讀查詢（`tender_api`），避免主備資料分歧。
3. **切換設定並重啟 API**：
   - 確認 Cloud SQL Auth Proxy 已監聽 `127.0.0.1:6543`。
   - 將 `.env` 改為 `DB_TARGET=backup` 並重啟 FastAPI（`uvicorn src.api.main:app`）。
   - 呼叫 `GET /health` 確認回傳 `200 {"status": "ok", "database": "backup"}`。
4. **主庫修復與回切**：
   - 修復地端主庫後，確認資料完整（必要時自 GCS 最新 `.dump` 還原並執行 `ops/verify_counts.py`）。
   - 將 `.env` 改回 `DB_TARGET=primary` 並重啟 API，確認 `GET /health` 回傳 `database="primary"` 後再恢復 ETL。

---

## 四、演練觀察與簡報素材（遇到的困難與解法）

1. **密碼特殊字元與連線字串編碼**：GCP Cloud SQL 強制密碼需含大小寫與符號（例如 `!`），直接寫進 `BACKUP_DB_URL` 時須做 URL 編碼（`!` → `%21`），否則 SQLAlchemy 解析連線字串會失敗。
2. **安全連線不開公網白名單**：透過 Cloud SQL Auth Proxy（`127.0.0.1:6543`）＋ IAM `Cloud SQL Client` 權限控管，無需將 5432 暴露在 `0.0.0.0/0` 公網上，兼顧跨組員協作與資安。
3. **跨區延遲差異**：地端主庫查詢約 `0.35s`，經 Proxy 連 GCP 台灣區（`asia-east1`）約 `1.87s`，符合專題手動備援可接受範圍。
