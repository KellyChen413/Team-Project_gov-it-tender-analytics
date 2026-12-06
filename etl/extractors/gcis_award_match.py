import csv
import json
import logging
import sys
import xml.etree.ElementTree as ET

from etl.extractors.gcis_name_lookup import match_winner, norm

logging.basicConfig(
    filename="errors.log", level=logging.INFO, encoding="utf-8",
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("gcis_award_match")

FIELDS = [
    "vendor_name_raw", "ubn", "status", "company_name", "company_status",
    "company_status_desc", "responsible_name", "capital_amount",
    "company_location", "company_setup_date", "register_organization_desc",
    "candidates", "case_nos",
]


def load_bidder_pairs(xml_path):
    root = ET.parse(xml_path).getroot()
    pairs = []
    for tender in root.iter("TENDER"):
        case_no = (tender.findtext("TENDER_CASE_NO") or "").strip()
        for el in tender.iter("BIDDER_SUPP_NAME"):
            name = norm(el.text)
            if name:
                pairs.append((case_no, name))
    return pairs


def main(xml_path, out_csv="gcis_company.csv", out_raw="gcis_raw.jsonl"):
    pairs = load_bidder_pairs(xml_path)
    names = {}
    for case_no, name in pairs:
        names.setdefault(name, set()).add(case_no)

    rows = []
    with open(out_raw, "w", encoding="utf-8") as raw:
        for i, (name, cases) in enumerate(names.items(), 1):
            result = match_winner(name)
            for m in result["matches"]:
                raw.write(json.dumps(m, ensure_ascii=False) + "\n")
            first = result["matches"][0] if result["matches"] else {}
            rows.append({
                "vendor_name_raw": name,
                "ubn": result["ubn"],
                "status": result["status"],
                "company_name": first.get("Company_Name", ""),
                "company_status": first.get("Company_Status", ""),
                "company_status_desc": first.get("Company_Status_Desc", ""),
                "responsible_name": first.get("Responsible_Name", ""),
                "capital_amount": first.get("Capital_Stock_Amount", ""),
                "company_location": first.get("Company_Location", ""),
                "company_setup_date": first.get("Company_Setup_Date", ""),
                "register_organization_desc": first.get("Register_Organization_Desc", ""),
                "candidates": len(result["matches"]),
                "case_nos": ";".join(sorted(cases)),
            })
            if result["status"] in ("not_found", "ambiguous"):
                log.info("%s | %s | candidates=%s", result["status"], name,
                         [m["Business_Accounting_NO"] for m in result["matches"]])
            print(i, len(names), name, result["status"], result["ubn"], flush=True)

    with open(out_csv, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

    counts = {}
    for r in rows:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    print("廠商筆數:", len(pairs), "不重複名稱:", len(rows), counts)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "award_20261002.xml")