# API 契約｜gov-it-tender-analytics v1.0

- **版本**：v0.9 草案（2026/12/09，Kelly 起草）
- **依據**：`docs/SD-系統設計文件.md` 第 7.1 節、`db/schema.sql`（main 上為草稿版）
- **狀態**：待三人核准。Mars、Tim、Kelly 都在 PR 上按 Approve 後即為 v1.0 凍結版。
- **凍結後的變更**：開 PR 修改本文件，需三人同意（規劃書「契約凍結」）。

本文件規定三支 API 的參數與回應格式。前端（Dashboard）與後端（API）都依本文件開發；後端完成前，前端使用 `docs/api/mock/` 的 Mock JSON。

---

## 1. 共通規則

| 項目 | 規則 |
|---|---|
| 基本路徑 | `http://<host>:8000`，所有 API 皆為 `GET` |
| 編碼 | UTF-8，回應 `Content-Type: application/json` |
| 日期 | `YYYY-MM-DD`（西元），時間為 ISO 8601 含時區，例如 `2024-03-27T17:00:00+08:00` |
| 金額 | 新台幣元，數字（不含逗號與單位）。無資料時為 `null` |
| 決標率 `award_rate` | `award_amount / budget_amount`，取小數 3 位。預算為 `null` 或 `0` 時為 `null`；計算平均決標率 `avg_award_rate` 時排除負值決標與帶 `over_budget_5x` 旗標之極端異常案 |
| 統編 | API 一律稱為 `tax_id`，8 碼數字字串，保留前導 0。對應資料庫欄位 `vendor.ubn`、`tender_award.winner_ubn` |
| 年度篩選 | `year_from`、`year_to` 為西元年，預設 2024 至今年 |
| 空值 | 欄位一律存在，沒有值時回傳 `null`，不省略欄位 |
| 佔位廠商 | 統編查不到商工資料的得標者關聯到 `00000000`（`UNKNOWN`），**不列入廠商排行** |

### 錯誤格式

採 FastAPI 預設格式：`{"detail": "錯誤說明"}`

| 狀態碼 | 情況 |
|---|---|
| 400 | 參數組合不合理：`year_from > year_to`、`tax_ids` 超過 5 個、`tax_id` 與 `tax_ids` 同時給 |
| 404 | 標案或統編不存在 |
| 422 | 參數型別錯誤（FastAPI 自動處理） |
| 503 | 資料庫無法連線（主庫與備援庫都失敗） |

---

## 2. `GET /tender/search`：標案搜尋（負責：Mars）

### 參數

| 參數 | 型別 | 必填 | 說明 |
|---|---|---|---|
| `keyword` | string | 否 | 標案名稱關鍵字（模糊比對） |
| `agency` | string | 否 | 機關代碼 |
| `category` | string | 否 | 標的分類代碼，例如 `843` |
| `year_from`、`year_to` | int | 否 | 公告年度區間 |
| `budget_min`、`budget_max` | int | 否 | 預算區間（元） |
| `status` | enum | 否 | `open`（招標中）、`awarded`（已決標）、`failed`（流標／廢標） |
| `sort` | enum | 否 | `announce_date`（預設）、`budget_amount`、`award_amount` |
| `order` | enum | 否 | `desc`（預設）、`asc` |
| `page`、`page_size` | int | 否 | 預設 1／20，`page_size` 上限 100 |

### 回應

```json
{
  "items": [
    {
      "tender_id": "3.79.1|113-IT-025",
      "agency_code": "3.79.1",
      "agency_name": "範例市政府資訊局",
      "case_no": "113-IT-025",
      "title": "113年度資訊系統維護案",
      "category": "843",
      "category_name": "軟體執行服務",
      "budget_amount": 4800000,
      "announce_date": "2024-03-12",
      "status": "awarded",
      "award_date": "2024-04-02",
      "award_amount": 4350000,
      "award_rate": 0.906,
      "vendors": [{ "tax_id": "12345678", "name": "範例資訊股份有限公司" }]
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 20
}
```

- `tender_id` 為鍵值表的「機關代碼＋案號」，中間以 `|` 分隔（見第 6 節待決事項 1）。
- 共同投標時 `vendors` 有多家。
- Mock：`docs/api/mock/search.json`

---

## 3. `GET /tender/trend`：採購趨勢（負責：Tim）

### 參數

| 參數 | 型別 | 說明 |
|---|---|---|
| `granularity` | enum | `month`（預設）、`quarter`、`year` |
| `group_by` | enum | `none`（預設，回傳時間序列）、`agency`、`category`（回傳分組排行） |
| `year_from`、`year_to`、`agency`、`category` | — | 篩選條件，同 `/tender/search` |
| `top` | int | `group_by` 不為 `none` 時取前 N 名，依 `award_total` 排序，預設 10 |

### 回應

時間序列（`group_by=none`）：每筆有 `period`。`month` 為 `2024-03`、`quarter` 為 `2024-Q1`、`year` 為 `2024`。

```json
[
  {
    "period": "2024-03",
    "tender_count": 412,
    "budget_total": 1250000000,
    "award_count": 398,
    "award_total": 1103000000,
    "avg_award_rate": 0.912
  }
]
```

分組排行（`group_by=agency` 或 `category`）：把 `period` 換成 `group`（機關名稱或分類代碼），另加 `group_code`。

- Mock：`docs/api/mock/trend_month.json`、`docs/api/mock/trend_agency.json`

---

## 4. `GET /tender/vendor`：得標廠商（負責：Kelly）

三種模式擇一：

| 模式 | 參數 | 回應 |
|---|---|---|
| 排行 | 不給 `tax_id`、`tax_ids`；`top`（預設 10） | 得標總額前 N 名（陣列） |
| 比較 | `tax_ids`：逗號分隔，1–5 個 | 指定廠商（陣列，順序同參數） |
| 明細 | `tax_id`：單一統編 | 單一廠商（物件），另含 `awards` |

共用篩選：`year_from`、`year_to`、`agency`、`category`（選填，標的分類代碼，供 Dashboard 連動）。`tax_id` 與 `tax_ids` 同時給回傳 400；明細模式統編不存在回傳 404。

- 比較模式：查不到的統編直接略過，不回錯誤；全部查不到時回傳空陣列。
- 統計口徑：`award_count`、`award_total`、`avg_award_rate`、`top_agencies` 只計「單獨得標」，排除共同得標與佔位統編 `00000000`（同 `core.v_vendor_award_stats`）。
- `top_agencies` 依機關代碼分組（不同機關同名不合併）。

### 回應（排行、比較模式，每筆）

```json
{
  "tax_id": "12345678",
  "name": "範例資訊股份有限公司",
  "company_status": "核准設立",
  "capital_amount": 50000000,
  "award_count": 23,
  "award_total": 186500000,
  "avg_award_rate": 0.934,
  "top_agencies": [
    { "agency_name": "範例市政府資訊局", "award_count": 6, "award_total": 42000000 }
  ]
}
```

- `top_agencies` 最多 3 筆，依 `award_total` 排序。
- 非公司型態（財團法人、協會等）商工查無，`company_status`、`capital_amount` 為 `null`。

### 回應（明細模式）

同上單筆，另加：

```json
"awards": [
  {
    "tender_id": "3.79.1|113-IT-025",
    "case_no": "113-IT-025",
    "title": "113年度資訊系統維護案",
    "agency_name": "範例市政府資訊局",
    "award_date": "2024-04-02",
    "award_amount": 4350000,
    "n_winners": 1,
    "is_joint": false
  }
]
```

- `awards` 列出區間內所有得標案件，**包含共同得標**；`is_joint` 為 `true` 表示共同得標，`n_winners` 是該案得標廠商家數。
- 共同得標的 `award_amount` 是整案決標總額（不分攤），所以 `awards` 筆數和金額加總可能大於上方摘要的 `award_count`、`award_total`。Dashboard 顯示明細時請標示「共同得標」。

- Mock：`docs/api/mock/vendor_top.json`、`docs/api/mock/vendor_detail.json`

---

## 5. 其他路由

| 路由 | 說明 | 狀態 |
|---|---|---|
| `GET /tender/{tender_id}` | 標案詳情，回應同 `/tender/search` 的單筆 `items` | 選作，M3 前有餘力再做 |
| `GET /health` | `{"status": "ok", "database": "primary"}`，`database` 為 `primary` 或 `backup`，供 Failover 演練確認 | 建議保留 |
| `GET /docs` | FastAPI 自動產生的 Swagger | 必要 |

`/tender/search`、`/tender/trend`、`/tender/vendor` 必須宣告在 `/tender/{tender_id}` 之前，否則 `trend` 會被當成 `tender_id`。

---

## 6. 待決事項（核准前請在 PR 上回覆）

| # | 問題 | 草案作法 | 請誰確認 |
|---|---|---|---|
| 1 | 標案識別碼：main 上的 `schema.sql` 以 `case_no` 為主鍵，但不同機關的案號可能重複 | `tender_id` 用鍵值表的「機關代碼＋案號」 | Mars |
| 2 | `schema.sql`（草稿）沒有 `agency_code`、`status`、`category_name`、`capital_amount`、`company_status` 欄位 | 契約保留這些欄位，請在 schema 補上或說明怎麼算 | Mars |
| 3 | 統編命名：SD 混用 `tax_id`、`ubn` | API 一律用 `tax_id`；資料庫維持 `ubn` | 全員 |
| 4 | `category`：SD 寫「系統開發／維護」等文字，實際資料是標的分類代碼（841–849） | 用代碼，另回傳 `category_name` | 全員 |
| 5 | 845 維修類、事務機類等疑義資料要不要出現在 API | 依清洗旗標的會議決議；未決議前照常回傳 | 全員 |
| 6 | 目前只有決標資料，`status=open`、`failed` 可能沒有資料 | 參數保留，查無時回傳空陣列 | Mars |

---

## 7. 版本紀錄

| 版本 | 日期 | 內容 |
|---|---|---|
| v0.9 | 2026/12/09 | 依 SD 7.1 節起草，附 Mock JSON |
| v0.10 | 2026/12/14 | 第 4 節：補 `category` 篩選、比較模式略過查無統編、單獨得標統計口徑；明細 `awards` 加 `n_winners`、`is_joint` |
