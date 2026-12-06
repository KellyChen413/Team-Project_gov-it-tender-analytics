from decimal import Decimal

from etl.extractors.base import RawRecord
from etl.transformers import cleaning as c


def make_rec(record_key="20828393", fetched_at="2026-12-05T00:00:00+00:00", **item):
    return RawRecord(
        source="gcis",
        record_key=record_key,
        payload={"items": [item]} if item else {"items": []},
        fetched_at=fetched_at,
        status="ok" if item else "not_found",
    )


def test_tax_id_zfill():
    assert c.clean_tax_id("123") == ("00000123", None)


def test_tax_id_invalid():
    tax_id, err = c.clean_tax_id("ABC12345")
    assert tax_id is None
    assert err is not None


def test_roc_date():
    assert c.roc_to_iso("1130101") == "2024-01-01"
    assert c.roc_to_iso("0680718") == "1979-07-18"


def test_roc_date_invalid():
    assert c.roc_to_iso("1130230") is None   # 2 月沒有 30 日


def test_null_tokens_and_spaces():
    assert c.clean_text("N/A") is None
    assert c.clean_text("  無 ") is None
    assert c.clean_text(" 臺北   市 ") == "臺北 市"


def test_capital_amount():
    assert c.clean_capital("NT$1,000,000元") == Decimal("1000000")
    assert c.clean_capital("-5") is None


def test_representative_mapped_per_sd():
    rec = make_rec(
        Business_Accounting_NO="20828393",
        Company_Name="測試股份有限公司",
        Company_Status_Desc="核准設立",
        Capital_Stock_Amount=400000000,
        Company_Location="臺北市",
        Company_Setup_Date="1130101",
        Responsible_Name="王小明",
    )
    result = c.transform([rec])
    assert result.valid.iloc[0]["setup_date"] == "2024-01-01"
    assert result.valid.iloc[0]["representative"] == "王小明"


def test_representative_removed_when_flag_off(monkeypatch):
    monkeypatch.setattr(c, "KEEP_REPRESENTATIVE", False)
    rec = make_rec(Business_Accounting_NO="20828393", Company_Name="測試公司", Responsible_Name="王小明")
    result = c.transform([rec])
    assert "representative" not in result.valid.columns


def test_dedupe_keeps_latest():
    old = make_rec(fetched_at="2026-12-01T00:00:00+00:00", Business_Accounting_NO="20828393", Company_Name="舊名")
    new = make_rec(fetched_at="2026-12-05T00:00:00+00:00", Business_Accounting_NO="20828393", Company_Name="新名")
    result = c.transform([old, new])
    assert len(result.valid) == 1
    assert result.valid.iloc[0]["company_name"] == "新名"


def test_summary_counts_not_found_and_failed():
    records = [
        RawRecord(source="gcis", record_key="11111111", payload={"items": []}, status="not_found"),
        RawRecord(source="gcis", record_key="22222222", payload={"items": []}, status="failed"),
    ]
    result = c.transform(records)
    summary = c.summarize(records, result, "run1")
    assert summary["not_found"] == ["11111111"]
    assert summary["failed"] == ["22222222"]
    assert summary["status"] == "failed"