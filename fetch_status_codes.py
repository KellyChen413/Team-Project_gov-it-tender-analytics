import io

import pandas as pd
import requests

URL = "https://data.gcis.nat.gov.tw/od/cmpStatusCodeData?type=ods"

resp = requests.get(URL, timeout=20)
resp.raise_for_status()
df = pd.read_excel(io.BytesIO(resp.content), engine="odf")
print(df.to_string())
df.to_csv("gcis_company_status_codes.csv", index=False, encoding="utf-8-sig")