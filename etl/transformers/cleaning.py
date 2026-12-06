"""GCIS 來源的清洗與驗證（Transform），對應 SD §9.2 cleaning.py。

輸入：GcisCompanyExtractor 產生的 RawRecord 清單
輸出：ValidationResult（valid、rejected），以及 summarize() 產生的執行摘要
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation

import pandas as pd

# SD §8 的 VENDOR 含 representative 欄位，依文件保留為 True。
# 團隊個資規範要求移除代表人，需組員決定後再改為 False。
KEEP_REPRESENTATIVE = True

NULL_TOKENS = {"", "-", "N/A", "無"}
TAX_ID_PATTERN = re.compile(r"^\d{8}$")
VENDOR_COLUMNS = [
    "tax_id", "company_name", "company_status", "capital_amount",
    "representative", "address", "setup_date", "fetched_at",
]


@dataclass
class ValidationResult:
    valid: pd.DataFrame
    rejected: pd.DataFrame


def clean_text(value):
    """NFKC 正規化、去除前後空白、連續空白壓成一格；空值類字串轉為 None。"""
    if value is None:
        return None
    s = unicodedata.normalize("NFKC", str(value)).strip()
    s = re.sub(r"\s+", " ", s)
    return None if s in NULL_TOKENS else s


def clean_tax_id(value):
    """統編補 0 到 8 碼；不合格回傳 (None, 原因)。"""
    s = clean_text(value)
    if s is None:
        return None, "統編為空"
    s = s.zfill(8)
    if not TAX_ID_PATTERN.match(s):
        return None, f"統編格式錯誤：{value}"
    return s, None


def clean_capital(value):
    """資本額去除逗號、NT$、元，轉為 Decimal；負數或無法轉換回傳 None。"""
    s = clean_text(value)
    if s is None:
        return None
    s = re.sub(r"NT\$|元|,", "", s).strip()
    try:
        amount = Decimal(s)
    except InvalidOperation:
        return None
    return amount if amount >= 0 else None


def roc_to_iso(value):
    """民國年 YYYMMDD（7 碼）轉西元 YYYY-MM-DD；不合法回傳 None。"""
    s = clean_text(value)
    if s is None or not re.fullmatch(r"\d{7}", s):
        return None
    year = int(s[:3]) + 1911
    month, day = int(s[3:5]), int(s[5:7])
    try:
        return datetime(year, month, day).strftime("%Y-%m-%d")
    except ValueError:
        return None


def transform(records) -> ValidationResult:
    """把 RawRecord 清單清洗成 valid 與 rejected 兩份 DataFrame。

    只處理 status 為 ok 的紀錄；not_found 與 failed 由 summarize() 統計。
    同一統編保留 fetched_at 最新的一筆（SD：vendor 以 tax_id 為主鍵）。
    """
    rows, rejected = [], []

    for rec in records:
        if rec.status != "ok":
            continue
        items = rec.payload.get("items") or []
        if not items:
            continue

        item = items[0]
        tax_id, err = clean_tax_id(item.get("Business_Accounting_NO", rec.record_key))
        if err:
            rejected.append({"record_key": rec.record_key, "reason": err})
            continue

        row = {
            "tax_id": tax_id,
            "company_name": clean_text(item.get("Company_Name")),
            "company_status": clean_text(item.get("Company_Status_Desc")),
            "capital_amount": clean_capital(item.get("Capital_Stock_Amount")),
            "address": clean_text(item.get("Company_Location")),
            "setup_date": roc_to_iso(item.get("Company_Setup_Date")),
            "fetched_at": rec.fetched_at,
        }
        if KEEP_REPRESENTATIVE:
            row["representative"] = clean_text(item.get("Responsible_Name"))
        rows.append(row)

    columns = VENDOR_COLUMNS if KEEP_REPRESENTATIVE else [
        c for c in VENDOR_COLUMNS if c != "representative"
    ]
    valid = pd.DataFrame(rows, columns=columns)
    if not valid.empty:
        valid = (
            valid.sort_values("fetched_at")
            .drop_duplicates(subset="tax_id", keep="last")
            .reset_index(drop=True)
        )

    rejected_df = pd.DataFrame(rejected, columns=["record_key", "reason"])
    return ValidationResult(valid=valid, rejected=rejected_df)


def summarize(records, result: ValidationResult, run_id: str) -> dict:
    """產生 ops.ingest_log 的 run_summary 紀錄（SD §8 INGEST_LOG）。"""
    not_found = [r.record_key for r in records if r.status == "not_found"]
    failed = [r.record_key for r in records if r.status in ("failed", "platform_error")]
    rows_fetched = len(records)
    rows_loaded = len(result.valid)
    rows_rejected = len(result.rejected)

    if rows_fetched and rows_loaded == 0:
        status = "failed"
    elif failed or rows_rejected:
        status = "partial"
    else:
        status = "success"

    return {
        "run_id": run_id,
        "source": "gcis",
        "log_type": "run_summary",
        "status": status,
        "rows_fetched": rows_fetched,
        "rows_loaded": rows_loaded,
        "rows_rejected": rows_rejected,
        "not_found": not_found,
        "failed": failed,
    }