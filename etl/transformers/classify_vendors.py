import csv
from collections import Counter

INPUT = "vendor_sample.csv"
OUTPUT = "vendor_classified.csv"

COMPANY_KEYWORDS = ["股份有限公司", "有限公司"]
ORG_KEYWORDS = ["財團法人", "基金會", "協會", "學校", "大學", "醫院", "公會"]
SHOP_KEYWORDS = ["商行", "商店", "工作室", "商號", "企業社", "工作坊"]


def classify(name: str) -> str:
    if any(k in name for k in COMPANY_KEYWORDS):
        return "公司"
    if any(k in name for k in ORG_KEYWORDS):
        return "法人或機構"
    if any(k in name for k in SHOP_KEYWORDS):
        return "商號"
    if 2 <= len(name) <= 4:
        return "可能為個人"
    return "其他待確認"


def categorize(row: dict) -> str:
    if row["status"] == "matched":
        return "已查到統編"
    if row["status"] == "ambiguous":
        return "同名多統編"
    return classify(row["vendor_name_raw"])


def main():
    with open(INPUT, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    counts = Counter()
    for r in rows:
        r["category"] = categorize(r)
        counts[r["category"]] += 1

    with open(OUTPUT, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    for k, v in counts.most_common():
        print(k, v)

    print("公司類但查不到（需人工檢查）：")
    for r in rows:
        if r["category"] == "公司":
            print(" ", r["vendor_name_raw"])


if __name__ == "__main__":
    main()