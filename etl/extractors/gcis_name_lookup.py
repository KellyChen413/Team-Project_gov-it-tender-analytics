import re
import time
import unicodedata

import requests

KEYWORD_API = "https://data.gcis.nat.gov.tw/od/data/api/6BBA2268-1367-4B42-9CCA-BC17499EBE8C"
REQUEST_INTERVAL = 1.0  # 與 gcis.py 一致
TIMEOUT = 10

FALLBACK_STATUSES = ["02", "04", "05", "07", "11", "12", "18", "26", "32"]
NO_UBN_MARK = "（無統編）"
PLACEHOLDER_UBN = "00000000"


def norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").strip()


def strip_english(name: str) -> str:
    """移除名稱結尾的英文譯名，例如「凌群電腦股份有限公司 (SYSCOM ...)」。"""
    return re.sub(r"\s*[\(（][^\)）]*[\)）]\s*$", "", name).strip()


def query_by_status(name: str, status: str) -> list[dict]:
    params = {
        "$format": "json",
        "$filter": f"Company_Name like {name} and Company_Status eq {status}",
        "$skip": 0,
        "$top": 50,
    }
    time.sleep(REQUEST_INTERVAL)
    resp = requests.get(KEYWORD_API, params=params, timeout=TIMEOUT)
    resp.raise_for_status()
    if not resp.text.strip():
        return []  # 查無資料時 GCIS 回傳空內容
    return resp.json()


def find_company(name: str) -> list[dict]:
    """先查核准設立(01)，查不到再依序查解散、撤銷相關代碼。"""
    target = norm(name)
    found = {}
    for status in ["01"] + FALLBACK_STATUSES:
        for r in query_by_status(name, status):
            if norm(r.get("Company_Name")) == target:
                found.setdefault(r["Business_Accounting_NO"], r)
        if found:
            break
    return list(found.values())


def match_winner(name: str) -> dict:
    """依 C-1 到 C-4 比對得標廠商，回傳統編與比對狀態。"""
    name = strip_english(norm(name))
    if not name:
        return {"ubn": PLACEHOLDER_UBN, "matches": [], "status": "empty_name"}
    candidates = find_company(name)
    matches = [r for r in candidates if NO_UBN_MARK not in (r.get("Company_Name") or "")]
    if not matches:
        return {"ubn": PLACEHOLDER_UBN, "matches": [], "status": "not_found"}
    ubns = {r["Business_Accounting_NO"] for r in matches}
    if len(ubns) == 1:
        return {"ubn": matches[0]["Business_Accounting_NO"], "matches": matches, "status": "matched"}
    return {"ubn": PLACEHOLDER_UBN, "matches": matches, "status": "ambiguous"}