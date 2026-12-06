from etl.extractors import gcis_name_lookup as g


def test_matched(monkeypatch):
    rows = [{"Business_Accounting_NO": "00000841", "Company_Name": "德陞起重股份有限公司", "Company_Status_Desc": "解散"}]
    monkeypatch.setattr(g, "find_company", lambda name: rows)
    result = g.match_winner("德陞起重股份有限公司")
    assert result["status"] == "matched"
    assert result["ubn"] == "00000841"


def test_ambiguous_uses_placeholder(monkeypatch):
    rows = [
        {"Business_Accounting_NO": "11111111", "Company_Name": "測試股份有限公司", "Company_Status_Desc": "核准設立"},
        {"Business_Accounting_NO": "22222222", "Company_Name": "測試股份有限公司", "Company_Status_Desc": "解散"},
    ]
    monkeypatch.setattr(g, "find_company", lambda name: rows)
    result = g.match_winner("測試股份有限公司")
    assert result["status"] == "ambiguous"
    assert result["ubn"] == g.PLACEHOLDER_UBN
    assert len(result["matches"]) == 2


def test_no_ubn_mark_excluded(monkeypatch):
    rows = [{"Business_Accounting_NO": "00000005", "Company_Name": "北凰貿易股份有限公司（無統編）", "Company_Status_Desc": "解散"}]
    monkeypatch.setattr(g, "find_company", lambda name: rows)
    result = g.match_winner("北凰貿易股份有限公司")
    assert result["status"] == "not_found"
    assert result["ubn"] == g.PLACEHOLDER_UBN


def test_not_found(monkeypatch):
    monkeypatch.setattr(g, "find_company", lambda name: [])
    assert g.match_winner("不存在股份有限公司")["status"] == "not_found"


def test_empty_name(monkeypatch):
    monkeypatch.setattr(g, "find_company", lambda name: [])
    assert g.match_winner("   ")["status"] == "empty_name"


def test_strip_english_suffix():
    assert g.strip_english("凌群電腦股份有限公司 (SYSCOM COMPUTER ENGINEERING COMPANY)") == "凌群電腦股份有限公司"



 