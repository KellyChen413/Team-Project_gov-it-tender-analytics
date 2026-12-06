import json
import time

import requests

API = "https://data.gcis.nat.gov.tw/od/data/api/5F64D864-61CB-4D0D-8AD9-492047CC1EA6"
UBNS = ["28859051", "50870967", "22446744"]

results = {}

for ubn in UBNS:
    url = f"{API}?$format=json&$filter=Business_Accounting_NO%20eq%20{ubn}"
    resp = requests.get(url, timeout=10)
    resp.raise_for_status()
    rows = resp.json() if resp.text.strip() else []
    results[ubn] = rows
    print(f"== {ubn} 查到 {len(rows)} 筆")
    for r in rows:
        print("  名稱:", r.get("Company_Name"))
        print("  狀態:", r.get("Company_Status_Desc"))
    time.sleep(1)

with open("gcis_check_2024-2026.json", "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)

print("已儲存到 gcis_check_2024-2026.json")