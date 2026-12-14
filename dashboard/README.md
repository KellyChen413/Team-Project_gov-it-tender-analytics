# Dashboard（Streamlit + Plotly）

對應 WBS `5.4`（#38）與 SD 第 11 節，所有資料皆經由 `dashboard/api_client.py` 取得，**不直接連線資料庫**。

## 快速啟動

於專案根目錄執行：

```bash
pip install -r requirements.txt
streamlit run dashboard/app.py
```

- 預設啟動為 **Mock 模式**，讀取 `docs/api/mock/*.json` 並於前端模擬篩選連動，無需啟動後端即可開發與檢視 7 張圖表。
- 待 FastAPI 服務上線後，於左側側邊欄切換為 **真實 FastAPI 服務**（或設定環境變數 `DASHBOARD_DATA_MODE=api` 與 `API_BASE_URL=http://localhost:8000`）即可無痛切換。

## 檔案結構與組員分工（零衝突設計）

| 檔案 | 負責人 | WBS / Issue | 負責內容 |
|---|---|---|---|
| `dashboard/app.py` | Kelly | 5.4.1（#56） | 主程式、左側共用篩選列（年度／機關／類別／關鍵字／狀態）、KPI 摘要與三主題分頁 |
| `dashboard/api_client.py` | Kelly | 5.4.1（#56） | 統一資料層（對齊 `docs/api_contract.md`，支援 Mock／真實 API 雙模式） |
| `dashboard/charts.py` | Kelly | 5.4.1（#56） | 共用色盤、Plotly 樣式 `apply_chart_theme()`、金額／百分比格式化與空資料圖表 |
| `dashboard/charts_vendor.py` | Kelly | 5.4.4（#59） | 圖表 **#4**（得標前 10 大廠商）、**#5**（廠商比較）與單一廠商得標明細表 |
| `dashboard/charts_search.py` | Mars | 5.4.2（#57） | 圖表 **#2**（前 10 大機關）、**#3**（標案類別占比）、**#7**（標案搜尋結果表格） |
| `dashboard/charts_trend.py` | Tim | 5.4.3（#58） | 圖表 **#1**（每月件數與預算趨勢）、**#6**（平均決標率趨勢） |

> Mars 與 Tim 開發 5.4.2 / 5.4.3 時，直接修改各自的 `charts_search.py` 或 `charts_trend.py` 即可，框架已先提供對齊 API 契約的 Mock 出圖雛形，不會互相產生合併衝突。

## 測試方式

```bash
pytest tests/dashboard/test_dashboard_mock.py -v
```
