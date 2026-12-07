import json
from collections import Counter

from etl.extractors import gcis_vendor_match as m
from etl.extractors.base import RawRecord


def record(name="", status="核准設立", state="ok"):
    items = [{"Company_Name": name, "Company_Status_Desc": status}] if name else []
    return {"status": state, "items": items, "at": ""}


def verdict(name, rec):
    return m.judge("00000000", Counter([name]), rec)[-1]


def test_collect_splits_vendors_and_skips_non_8_digit():
    rows = [{"得標廠商名稱": "甲有限公司；乙", "得標廠商統編": "00000000；A1234*****"}]
    assert list(m.collect_vendors(rows)) == ["00000000"]


def test_verdicts():
    assert verdict("甲有限公司", record("甲有限公司")) == "通過"
    assert verdict("甲有限公司", record("乙有限公司")).startswith("待人工核對（名稱不一致")
    assert verdict("甲有限公司", record("甲有限公司", "解散")) == "通過，但公司狀態非核准設立"
    assert verdict("甲有限公司", record(state="not_found")) == "待人工核對（公司名但查無）"
    assert verdict("測試大學", record(state="not_found")).startswith("商工公司登記查無")
    assert verdict("甲股份有限公司台中分公司", record("甲股份有限公司")).startswith("通過（分公司")
    assert verdict("甲有限公司", None) == "尚未查到（需續跑）"


class FakeExtractor:
    def __init__(self, status, reason=""):
        self.status, self.calls = status, []
        self.ingest_log = [{"reason": reason}] if reason else []

    def extract(self, keys):
        self.calls += keys
        items = [{"Company_Name": "甲", "Responsible_Name": "某人"}] if self.status == "ok" else []
        yield RawRecord(source="gcis", record_key=keys[0], payload={"items": items}, status=self.status)


def test_query_drops_representative_and_resumes(tmp_path):
    raw = tmp_path / "raw.jsonl"
    m.query(["00000000"], raw, FakeExtractor("ok"), {}, sleep=lambda s: None)
    saved = json.loads(raw.read_text(encoding="utf-8"))
    assert saved["items"] == [{"Company_Name": "甲"}]

    again = FakeExtractor("ok")
    m.query(["00000000"], raw, again, m.load_raw(raw), sleep=lambda s: None)
    assert again.calls == []


def test_query_stops_on_quota(tmp_path):
    ex = FakeExtractor("platform_error", "平臺錯誤：超出本日最大介接次數")
    done = m.query(["00000000", "11111111"], tmp_path / "r.jsonl", ex, {}, sleep=lambda s: None)
    assert done == {} and ex.calls == ["00000000"]
