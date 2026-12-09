# Mock JSON

依 `docs/api_contract.md` 產生的假資料，供 Dashboard 在 API 完成前開發使用。機關、廠商、統編都是虛構的。

| 檔案 | 對應 |
|---|---|
| `search.json` | `GET /tender/search` |
| `trend_month.json` | `GET /tender/trend?granularity=month` |
| `trend_agency.json` | `GET /tender/trend?group_by=agency` |
| `vendor_top.json` | `GET /tender/vendor?top=10`（排行模式，比較模式格式相同） |
| `vendor_detail.json` | `GET /tender/vendor?tax_id=12345678`（明細模式） |
