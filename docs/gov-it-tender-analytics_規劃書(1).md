# 政府資訊服務採購標案與商機分析系統｜專案規劃書

- **專案名稱**：gov-it-tender-analytics
- **課程**：AI 資料工程一條龍專題
- **團隊**：3 人（學員 A、學員 B、學員 C），兼職投入
- **專案期間**：2026/12/01（啟動）至 2026/12/28（最終交付與發表），共 28 天
- **版本**：v1.0 規劃書（2026/12/01 啟動會議版）

---

## 一、專案目標

建立一套資料工程系統，蒐集三個公開資料來源的政府資訊服務標案與廠商資料，經清洗後寫入 PostgreSQL，透過 REST API 與互動式 Dashboard 呈現標案趨勢與廠商分析，並具備雲端備援與手動切換能力。

**核心交付標準**
- 至少 3 支自建 REST API，附 Swagger 文件。
- PostgreSQL 主庫，案號為主鍵，廠商統編為外鍵。
- 雲端備援 DB，並完成一次手動 Failover 演練。
- 互動式 Dashboard，至少 5 張圖表與篩選器。
- 專題簡報（7 個段落）。

**範圍外（明確捨棄）**
- 所有「AI 選作項目」不納入本期範圍，以確保核心規格準時交付。

---

## 二、系統架構

```
學員 A（資料來源 1：政府電子採購網）
學員 B（資料來源 2：g0v 標案資料）      →  Python ETL / Pandas（清洗、轉換、整合）
學員 C（資料來源 3：經濟部商工行政）    ↘
                                          主要資料庫 PostgreSQL  ⇄(同步)⇄  雲端備援 DB（GCP / AWS）
                                                    ↓                                  ┆
                                          FastAPI（至少 3 支 REST API）  ←(Failover 切換)┘
                                                    ↓
                                          互動式 Dashboard（前端）
```

**設計要點**
- 每位成員負責一個資料來源的蒐集與 loader，清洗規則由共用模組 `etl/clean.py` 統一處理。
- API 只讀取資料庫，不直接連到爬蟲或外部來源。
- Failover 採「更換連線設定檔」方式手動切換，不做即時自動切換，以控制複雜度與費用。

---

## 三、資料來源與蒐集規劃

| 來源 | 負責人 | 內容 | 蒐集範圍 | 蒐集方式 | 主要風險 |
|---|---|---|---|---|---|
| 政府電子採購網 | A | 資訊服務類標案 | 2024–2026 | 爬蟲（限速、快取原始頁面） | 被擋、驗證碼、網站改版 |
| g0v 標案資料 | B | 標案開放資料 | 同上 | 下載、解析、對應欄位 | 欄位格式不一 |
| 經濟部商工行政 | C | 廠商基本資料 | 得標廠商統編對應 | 開放資料 API / 下載 | 統編缺漏、欄位異動 |

**蒐集原則**
1. 只抓公開資料，遵守網站使用條款，設定限速（建議每秒 1 次）並保留 User-Agent。
2. 不得繞過驗證碼或登入限制。若爬蟲受阻，改用手動下載 CSV／Excel 匯入。
3. 原始資料存放於 `data/raw/`，不進版控；每次抓取寫入 `ingest_log`，記錄抓取時間與筆數。
4. 不蒐集自然人個資（負責人、董監事、股東）。

---

## 四、資料庫設計摘要

| 資料表 | 主鍵 | 外鍵 | 用途 |
|---|---|---|---|
| `vendor` | `ubn`（統編，CHAR(8)） | — | 廠商主檔 |
| `tender_case` | `case_no`（案號） | `winner_ubn` → `vendor.ubn` | 標案主表 |
| `ingest_log` | `id` | — | 匯入紀錄與拒絕清單 |

**統一清洗規則**（由 `etl/clean.py` 實作）
- 全形半形：NFKC 正規化，去除前後空白，連續空白壓成一格。
- 民國日期：民國年 + 1911 轉西元，輸出 `YYYY-MM-DD`。
- 金額：去除逗號、`NT$`、「元」，輸出新台幣元（數字）。
- 空值：空字串、`-`、`N/A`、`無` 一律轉 NULL。
- 統編：必須為 8 碼數字字串，保留前導 0，不合規者拒絕入庫。
- 外鍵缺漏：得標統編不在商工資料中時，先建立占位廠商（`company_status = 'UNKNOWN'`）再寫入標案。

**資料表 DDL 與完整欄位定義**：見 `docs/api_contract.md` 與 `db/schema.sql`。

---

## 五、API 規格摘要

| 端點 | 方法 | 功能 | 主要參數 |
|---|---|---|---|
| `/tender/search` | GET | 標案查詢（篩選、分頁、排序） | `keyword`、`agency`、`year_from`、`year_to`、`page`、`page_size`、`sort` |
| `/tender/trend` | GET | 標案趨勢（依月、季、年聚合） | `year_from`、`year_to`、`group_by`、`agency` |
| `/tender/vendor` | GET | 廠商排名（`top`）或單一廠商明細（`ubn`） | `top`、`year_from`、`year_to`、`ubn` |

**共同規則**
- 時間格式 `YYYY-MM-DD`，金額為數字（新台幣元）。
- 分頁預設 `page=1`、`page_size=20`，上限 100。
- 錯誤格式統一為 `{"error": {"code", "message", "field"}}`。
- 正式文件由 `/docs`（Swagger）提供，並匯出 `docs/openapi.json` 交付。

**契約凍結**：2026/12/02 晚間凍結。之後變更需開 PR 修改 `docs/api_contract.md`，並經三人同意。

---

## 六、分工與當責（RAM）

| 角色 | 負責人 | 主要交付物 | 當責範圍 |
|---|---|---|---|
| 架構與資料庫 | A | 資料來源 1 爬蟲、`db/schema.sql`、清洗模組、ER 圖、`/tender/search` | 資料庫與資料品質 |
| 後端與雲端 | B | 資料來源 2 loader、雲端備援、架構圖、`/tender/trend`、Swagger、部署文件 | API 與雲端切換 |
| 前端與 PM | C | 資料來源 3 loader、Dashboard、`/tender/vendor`、簡報、Excel 進度表、甘特圖 | 前端展示、進度與簡報 |

**共同責任**：契約凍結、每週驗收、問題追蹤、整合測試。

---

## 七、工作時程與里程碑

| 里程碑 | 日期 | 內容 |
|---|---|---|
| M0 | 12/01–12/02 | 啟動會議、Schema 與 API 契約凍結、Mock JSON 產出 |
| M1 | 12/07 | 三源資料抓取完成，W1 驗收，SPI 第一次計算 |
| M2 | 12/14 | 資料清洗入庫、雲端庫可連線、Dashboard 以 Mock 出圖、簡報草稿第一版 |
| M3 | 12/21 | 三支 API 接真實資料、Dashboard 串接、Failover 演練完成、甘特圖完成 |
| M4 | 12/24 | Code Freeze（22:00 後僅接受修 bug 的 PR） |
| M5 | 12/28 | 最終交付與發表，打 tag `v1.0` |

**週別主題**
- **W1（12/01–12/07）**：定案規格，三源資料抓取。
- **W2（12/08–12/14）**：資料清洗入庫，雲端環境建置，前端以 Mock 開發。
- **W3（12/15–12/21）**：API 串接真實 DB，Dashboard 接真實 API，雲端切換演練。
- **W4（12/22–12/28）**：整合除錯，部署文件，簡報定稿與彩排。

完整 WBS（含日期、前置工作、所需資源與每週 commit 要求）見 `docs/pm/wbs.md`。

---

## 八、風險管理

| 編號 | 風險 | 可能性 | 影響 | 等級 | 應變策略 | Plan B | 決策時點 | 負責人 |
|---|---|---|---|---|---|---|---|---|
| R1 | 組員被其他專案卡住，API 或 Dashboard 延遲 | 4 | 4 | 16（紅） | 減輕、規避 | 契約凍結與 Mock 先行；每項任務設主責與備援；砍除「應有」功能；每週三、日站立會議 | 12/17、12/21 | C |
| R2 | 政府採購網爬蟲被擋 | 4 | 3 | 12（黃） | 規避、接受 | 降速與快取；縮至 2025–2026；改用手動匯入，g0v 為主要來源；不繞過驗證碼 | 12/07 | A |
| R3 | Failover 失敗或雲端資源耗時、產生費用 | 3 | 4 | 12（黃） | 轉移、減輕 | 定期 `pg_dump` 備份與還原演練；更換連線設定檔切換；使用免費方案並設預算警示 | 12/18 | B |
| R4 | 三源資料格式不一，清洗拖累入庫 | 3 | 3 | 9（黃） | 接受、規避 | 先入庫可解析的 80%，其餘進 `ingest_log`；Demo 用子集；報告標明涵蓋率 | 12/12 | A |

**等級判定**：15 分以上為紅燈，需立即啟動 Plan B；8–14 分為黃燈，每週追蹤；7 分以下為綠燈。

---

## 九、追蹤與溝通機制

- **進度指標**：於 12/07、12/14、12/21 計算 SPI = EV / PV，PV 以 WBS 應完成天數計，EV 以已完成工作之計畫天數計。
- **問題追蹤**：`docs/pm/issues.xlsx`，每日更新；欄位包含編號、種類、日期、問題描述、處理過程、提出者、指派給、狀態（open／processing／closed）。第 7 點簡報素材來源。
- **會議節奏**：每週三、週日各 15 分鐘線上站立會議；12/07、12/14、12/21 為正式驗收會議。
- **人時紀錄**：每週每人記錄實際投入人時，供後續計算 CPI 與負載分析。

---

## 十、Repo 規則與資料夾

**Repo**：`gov-it-tender-analytics`（private，若老師要求公開再改）

**資料夾結構**
```
gov-it-tender-analytics/
├── README.md
├── .gitignore
├── .env.example
├── pyproject.toml
├── etl/
│   ├── clean.py               # 共用清洗（A）
│   ├── gov_crawler/           # 資料來源 1（A）
│   ├── g0v_loader/            # 資料來源 2（B）
│   └── moea_loader/           # 資料來源 3（C）
├── db/
│   ├── schema.sql             # （A）
│   └── migrations/
├── api/                       # FastAPI（B）
│   ├── main.py
│   ├── routers/               # search.py、trend.py、vendor.py
│   └── tests/
├── frontend/                  # Dashboard（C）
├── infra/                     # 雲端備援設定範例（B，不含密碼）
├── mock/                      # Mock JSON（C）
├── data/
│   ├── raw/                   # 不進版控
│   └── sample/                # 小型樣本（< 1 MB）
├── docs/
│   ├── api_contract.md
│   ├── cleaning_rules.md
│   ├── architecture.png
│   ├── er_diagram.png
│   ├── openapi.json
│   ├── failover_drill.md
│   ├── DEPLOY.md
│   └── pm/                    # wbs.md、issues.xlsx、risks.md、gantt.xlsx、weekly_log.md
├── slides/                    # （C）
├── tests/
└── .github/                   # PR 模板、Issue 模板、CODEOWNERS
```

**分支規則**
- `main` 受保護，禁止直接 push，合併需 1 人 review。
- 功能分支命名：`類型/成員-簡述`，例如 `feat/a-gov-crawler`、`feat/b-api-search`。
- 里程碑以 GitHub Milestones 對應 M1 至 M5，最終交付打 tag `v1.0`。

**Commit 與 PR 規則**
- Commit 採 Conventional Commits：`feat`、`fix`、`docs`、`refactor`、`test`、`chore`。
- PR 內容需包含：WBS 編號、變更說明、測試方式；前端改動附截圖；契約或 DB 結構變更須在標題註明並經三人同意。
- 每人每週至少 2 個 commit、1 個已合併的 PR，並於 `docs/pm/weekly_log.md` 記錄。

**CODEOWNERS 摘要**
- `etl/gov_crawler/`、`db/`：A 負責，B 審查。
- `etl/g0v_loader/`、`api/`、`infra/`：B 負責，A 審查。
- `etl/moea_loader/`、`frontend/`、`slides/`、`docs/pm/`：C 負責，其他人審查。
- `docs/api_contract.md`：全員同意。

**安全與資料規則**
- `.env` 與金鑰不進版控，`.env.example` 只放變數名稱。
- `data/raw/` 不進版控；單檔超過 10 MB 的原始檔不進版控。
- 推送前以 `git diff --staged` 檢查是否誤加密碼或個資。

---

## 十一、交付物與簡報

**交付物**
1. GitHub Repo（`gov-it-tender-analytics`）
2. API 文件（Swagger，`/docs` 與 `docs/openapi.json`）
3. DB Schema 設計圖（`docs/er_diagram.png`）
4. Dashboard 展示
5. 專題簡報

**簡報七段與負責人**

| 段落 | 內容 | 負責人 | 草稿 | 定稿 |
|---|---|---|---|---|
| 1 | 主題介紹 | C | 12/14 | 12/25 |
| 2 | 任務分工 | C | 12/14 | 12/25 |
| 3 | 工作時程（甘特圖） | C | 12/21 | 12/25 |
| 4 | 資料源介紹與蒐集規劃 | A、B、C 各寫自己的來源 | 12/14 | 12/25 |
| 5 | 資料庫設計與系統架構圖 | A（DB）、B（架構圖） | 12/21 | 12/25 |
| 6 | Dashboard 與 API 功能說明 | C（Dashboard）、B（API） | 12/21 | 12/25 |
| 7 | 遇到的困難與解決方法 | 全員（依問題追蹤表） | 12/25 | 12/26 |

**彩排**：12/27 全真演練，計時並檢查每段是否在時間內完成。

---

## 十二、建立倉庫的設定清單

1. 確認 repo 名稱為 `gov-it-tender-analytics`，並設為 private。
2. 在 Settings → Branches 設定 `main` 保護規則：需要 PR，至少 1 人 review。
3. 加入三位組員為 Collaborators。
4. 第一個 commit 放入 `README.md`、`.gitignore`、`.env.example`、`.github/` 的 PR 模板與 CODEOWNERS。
5. 依 WBS 每一列建立 Issue，標題格式為 `[WBS 2.1] 政府採購網爬蟲`，並指派負責人。
6. 建立 Milestones：M1（12/07）、M2（12/14）、M3（12/21）、M4（12/24）、M5（12/28）。

---

## 十三、待確認事項

1. **HackMD 原始說明**：未能讀取，本規劃依摘要撰寫，請對照原文確認表名、欄位與 API 路徑。
2. **Repo 可見性**：是否需要公開，請依老師要求決定。
3. **雲端服務**：GCP 或 AWS 的免費方案，需確認可用性與是否需要信用卡。
4. **C 的負荷**：C 同時負責商工介接、Dashboard、`/tender/vendor`、簡報與 PM 文件，若 W3 進度落後，優先將 `/tender/vendor` 移交 A。
5. **資料來源 3 的開放資料格式**：需在 12/03 前確認可取得的欄位。
