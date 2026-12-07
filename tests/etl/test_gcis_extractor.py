import pytest

from etl.extractors.gcis import GcisCompanyExtractor


@pytest.mark.parametrize("text, expected", [
    ("", "not_found"),
    ("  \r\n", "not_found"),
    ("[]", "not_found"),
    ('[{"Business_Accounting_NO": "20828393"}]', "ok"),
    ("<html>error</html>", "platform_error"),
    ("超出本日最大介接次數", "platform_error"),
])
def test_parse_status(text, expected):
    status, _ = GcisCompanyExtractor()._parse(200, text, "20828393")
    assert status == expected


def test_http_error_with_empty_body_is_failed():
    status, _ = GcisCompanyExtractor()._parse(403, "", "20828393")
    assert status == "failed"
