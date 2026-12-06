import json
import re

import pandas as pd

SRC = "pcc_winner_A291.csv"
OUT_WINNER = "winner_vendor_ubn_2024-2026.csv"
GCIS_JSON = "gcis_check_2024-2026.json"
OUT_GCIS = "gcis_check_2024-2026.csv"


def clean_name(s):
    # 去掉名稱後面的英文括號，例如 "(International Integrated Systems, Inc.)"
    return re.sub(r"\s*[\(（][^\)）]*[\)）]\s*$", "", str(s)).strip()


# 1. 讀入得標資料；統編要當文字讀，不然開頭的 0 會被吃掉
df = pd.read_csv(SRC, dtype={"date": str, "ubn": str}, encoding="utf-8-sig")

# 2. 只留 2024–2026 年的公告（date 是 YYYYMMDD 字串，可以直接比大小）
df = df[(df["date"] >= "20240101") & (df["date"] <= "20261231")].copy()
df["name"] = df["winner_name_raw"].map(clean_name)

# 3. 空白統編：如果同名廠商在其他公告有統編，就補上（和 fill_check.py 的邏輯相同）
name_to_ubn = (
    df.dropna(subset=["ubn"]).groupby("name")["ubn"].first().to_dict()
)
df["ubn_filled"] = df["ubn"].fillna(df["name"].map(name_to_ubn))

# 4. 去重：同一案號、同一廠商只留一列（決標與更正決標取日期較新的那一列）
df = df.sort_values("date", ascending=False)
df = df.drop_duplicates(subset=["job_number", "name", "ubn_filled"], keep="first")

out = df[["date", "job_number", "notice_type", "title", "name",
          "ubn_filled", "ubn_status", "award_amount", "source_url"]]
out = out.rename(columns={"name": "vendor_name", "ubn_filled": "ubn"})
out.to_csv(OUT_WINNER, index=False, encoding="utf-8-sig")
print("得標列（2024–2026，去重後）:", len(out))
print("統編仍空白:", out["ubn"].isna().sum())

# 5. 把商工 JSON 轉成 CSV
with open(GCIS_JSON, encoding="utf-8") as f:
    data = json.load(f)

rows = []
for ubn, items in data.items():
    if not items:
        rows.append({"ubn": ubn, "查詢結果": "商工查無資料"})
    for item in items:
        row = dict(item)
        row["ubn"] = ubn
        rows.append(row)

pd.DataFrame(rows).to_csv(OUT_GCIS, index=False, encoding="utf-8-sig")
print("商工查詢筆數:", len(rows))
print(f"已輸出 {OUT_WINNER} 與 {OUT_GCIS}")