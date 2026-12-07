"""得標廠商 x 商工公司登記比對（WBS 3.2、3.4）。

用法（在 repo 根目錄執行；資料檔放 data/raw/、data/processed/ 或 repo 以外，不進版控）：

    python -m etl.extractors.gcis_vendor_match \\
        --awards it_awards_complete_2024_2026.csv \\
        --raw data/raw/gcis_match_raw.jsonl \\
        --out data/processed/gcis_vendor_match.csv

--raw 保存每個統編的 API 回應（不含代表人姓名）。中斷後用同一個檔案再執行即可續跑。
公司名稱與公司狀態是查詢當天的值，API 不提供歷史名稱。
"""

import argparse
import collections
import csv
import json
import os
import re
import time

from etl.extractors.gcis import GcisCompanyExtractor
from etl.transformers.classify_vendors import classify
from etl.transformers.clean_awards import checksum, match_name
from etl.transformers.cleaning import clean_capital, clean_text, roc_to_iso

DROP_FIELDS = {"Responsible_Name"}  # 比對用不到，不落地
ACTIVE_STATUS = ("核准設立", "核准登記", "核准認許")
QUOTA_MESSAGES = ("超出本日最大介接次數", "非授權介接")
PROBE_TAX_ID = "20828393"  # 已知查得到的統編，用來分辨「查無」和「被擋」
INTERVAL = 2.0
RETRY_WAIT = 600
COLUMNS = [
    "統編", "決標資料廠商名稱", "名稱其他寫法", "名稱類型", "得標次數", "統編檢查碼", "查詢狀態",
    "商工公司名稱", "名稱比對", "公司狀態", "資本額", "公司地址", "設立日期", "查詢時間", "驗證結果",
]


def collect_vendors(awards):
    """決標資料 -> {8 碼統編: Counter(名稱寫法)}。多家得標以全形分號拆開。"""
    names = collections.defaultdict(collections.Counter)
    for row in awards:
        pairs = zip(row["得標廠商名稱"].split("；"), row["得標廠商統編"].split("；"))
        for name, tax_id in pairs:
            if re.fullmatch(r"\d{8}", tax_id.strip()):
                names[tax_id.strip()][name.strip()] += 1
    return names


def load_raw(path):
    done = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                record = json.loads(line)
                done[record["id"]] = record
    return done


def query(tax_ids, raw_path, extractor, done, sleep=time.sleep):
    """逐筆查詢尚未查到的統編，每查一筆就寫入 raw_path。遇到限制或連續失敗就停止。"""
    queue = [t for t in tax_ids if done.get(t, {}).get("status") not in ("ok", "not_found")]
    print("統編", len(tax_ids), "待查", len(queue), flush=True)
    waits = empties = count = 0
    with open(raw_path, "a", encoding="utf-8") as f:
        while queue:
            rec = next(iter(extractor.extract([queue[0]])))
            if rec.status in ("failed", "platform_error"):
                reason = extractor.ingest_log[-1]["reason"][:150] if extractor.ingest_log else ""
                print("查詢失敗", reason, flush=True)
                if any(m in reason for m in QUOTA_MESSAGES):
                    print("平台限制，停止", flush=True)
                    break
                waits += 1
                if waits > 3:
                    print("連續等待 3 次仍失敗，停止，稍後再執行續跑", flush=True)
                    break
                sleep(RETRY_WAIT)
                continue
            empties = empties + 1 if rec.status == "not_found" else 0
            if empties and empties % 25 == 0:
                probe = next(iter(extractor.extract([PROBE_TAX_ID])))
                if probe.status != "ok":
                    print("已知公司也查不到，疑似被擋，停止", flush=True)
                    break
            waits = 0
            queue.pop(0)
            count += 1
            items = [{k: v for k, v in item.items() if k not in DROP_FIELDS}
                     for item in rec.payload["items"]]
            record = {"id": rec.record_key, "status": rec.status, "items": items,
                      "at": time.strftime("%Y-%m-%d %H:%M:%S")}
            done[record["id"]] = record
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()
            if count % 100 == 0:
                print("已查", count, flush=True)
            sleep(INTERVAL)
    return done


def judge(tax_id, variants, record):
    """依查詢結果判定一家廠商，回傳一列（順序同 COLUMNS）。"""
    name = variants.most_common(1)[0][0]
    kind = "分公司" if "分公司" in name else classify(name)
    status = record["status"] if record else "pending"
    item = record["items"][0] if record and record["items"] else {}
    official = clean_text(item.get("Company_Name")) or ""
    company_status = item.get("Company_Status_Desc", "")
    match = ""
    if official:
        same = any(match_name(v) == match_name(official) for v in variants)
        match = "一致" if same else "不一致"

    if status not in ("ok", "not_found"):
        verdict = "尚未查到（需續跑）"
    elif status == "not_found":
        verdict = "待人工核對（公司名但查無）" if kind == "公司" else "商工公司登記查無（非公司型態）"
    elif match == "不一致" and "分公司" in name and any(
            match_name(v).startswith(match_name(official)) for v in variants):
        match, verdict = "分公司對總公司名稱", "通過（分公司，商工登記為總公司名稱）"
    elif match == "不一致":
        verdict = "待人工核對（名稱不一致，可能改名）"
    elif company_status not in ACTIVE_STATUS:
        verdict = "通過，但公司狀態非核准設立"
    else:
        verdict = "通過"

    return [
        tax_id, name, "；".join(v for v in variants if v != name), kind, sum(variants.values()),
        "通過" if checksum(tax_id) else "不通過",
        {"ok": "查到", "not_found": "查無", "failed": "失敗",
         "platform_error": "平台錯誤", "pending": "未查"}[status],
        official, match, company_status, clean_capital(item.get("Capital_Stock_Amount")),
        clean_text(item.get("Company_Location")), roc_to_iso(item.get("Company_Setup_Date")),
        record["at"] if record else "", verdict,
    ]


def main(argv=None):
    parser = argparse.ArgumentParser(description="得標廠商 x 商工公司登記比對")
    parser.add_argument("--awards", required=True)
    parser.add_argument("--raw", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)

    with open(args.awards, encoding="utf-8-sig", newline="") as f:
        names = collect_vendors(csv.DictReader(f))
    for path in (args.raw, args.out):
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    done = query(sorted(names), args.raw, GcisCompanyExtractor(), load_raw(args.raw))

    rows = [judge(t, c, done.get(t)) for t, c in names.items()]
    rows.sort(key=lambda r: (-r[4], r[0]))
    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    print("寫出", args.out, len(rows))
    print(collections.Counter(r[-1] for r in rows).most_common())


if __name__ == "__main__":
    main()
