"""從 pcc-api 抓機關的決標公告，抽出得標廠商統編。

用法：
    python -m etl.moea_loader.pcc_winner --unit A.29.1 --out pcc_winner_A291.csv

注意：
- pcc-api 是社群專案，引用資料時需註明來源（政府採購網，經 openfun/pcc-api）。
- 正式入庫前，依 SD 須完成 g0v 授權確認（分工 2.0a）。
"""
import argparse
import csv
import re
import time

import requests

BASE = "https://pcc-api.openfun.app/api"
HEADERS = {"User-Agent": "course-crawler/1.0 (capstone-gov-it-tender)"}
TIMEOUT = 15
REQUEST_INTERVAL = 1.0  # 對社群服務放慢速度
PAGE_LIMIT = 100

BIDDER_NAME_RE = re.compile(r"^投標廠商:投標廠商(\d+):廠商名稱$")
BIDDER_ID_FMT = "投標廠商:投標廠商{}:廠商代碼"

FIELDS = ["date", "unit_id", "job_number", "notice_type", "title",
          "winner_name_raw", "ubn", "ubn_status", "award_amount", "source_url"]


def is_valid_ubn(ubn):
    """統編必須是 8 碼數字。"""
    return bool(re.fullmatch(r"\d{8}", ubn or ""))


def fetch_unit_records(unit_id):
    """逐頁抓取機關的所有公告紀錄，回傳 (紀錄列表, API 說明的總筆數)。"""
    records = []
    total = None
    page = 1
    while True:
        resp = requests.get(
            f"{BASE}/listbyunit",
            params={"unit_id": unit_id, "page": page, "limit": PAGE_LIMIT},
            headers=HEADERS,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        total = data.get("total", total)
        records.extend(data.get("records", []))
        if page >= data.get("total_page", 1):
            break
        page += 1
        time.sleep(REQUEST_INTERVAL)
    return records, total


def extract_winners(record):
    """從一筆公告紀錄取出得標廠商名稱與統編。"""
    brief = record.get("brief", {})
    companies = brief.get("companies", {})
    id_key = companies.get("id_key", {})
    results = []
    for name, paths in companies.get("name_key", {}).items():
        if not any("得標廠商" in p for p in paths):
            continue
        # 用投標序號把得標名稱對回投標廠商的統編
        idx = None
        for p in paths:
            m = BIDDER_NAME_RE.match(p)
            if m:
                idx = m.group(1)
        ubn = ""
        if idx:
            target = BIDDER_ID_FMT.format(idx)
            for uid, id_paths in id_key.items():
                if target in id_paths:
                    ubn = uid

        ubn_status = "正常"
        if ubn == "":
            ubn_status = "無統編（待人工核對）"
        elif not is_valid_ubn(ubn):
            ubn_status = f"位數錯誤({len(ubn)}碼)"
            ubn = ""  # 不採用錯誤的統編，留待人工核對

        results.append({
            "date": record.get("date"),
            "unit_id": record.get("unit_id"),
            "job_number": record.get("job_number"),
            "notice_type": brief.get("type", ""),
            "title": brief.get("title", ""),
            "winner_name_raw": name,
            "ubn": ubn,
            "ubn_status": ubn_status,
            "award_amount": record.get("award_amount"),
            "source_url": record.get("source_url", ""),
        })
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--unit", required=True, help="機關代碼，例如 A.29.1")
    parser.add_argument("--out", default="pcc_winner.csv")
    args = parser.parse_args()

    records, total = fetch_unit_records(args.unit)
    # 檢查：抓到的筆數要跟 API 說的總數一樣，否則代表分頁參數可能有問題
    assert total is None or len(records) == total, (
        f"抓到 {len(records)} 筆，但 API 說共 {total} 筆，請檢查分頁參數"
    )

    rows = []
    for record in records:
        rows.extend(extract_winners(record))

    rows.sort(key=lambda r: (r["date"] or 0, r["job_number"] or ""), reverse=True)
    with open(args.out, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    status_count = {}
    for r in rows:
        status_count[r["ubn_status"]] = status_count.get(r["ubn_status"], 0) + 1

    print(f"公告紀錄: {len(records)}  得標列: {len(rows)}  輸出: {args.out}")
    for status, n in status_count.items():
        print(f"  {status}: {n}")


if __name__ == "__main__":
    main()
    