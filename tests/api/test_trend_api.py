"""GET /tender/trend 與 OpenAPI 匯出單元測試（WBS 5.2 / Issue #36）。"""

from __future__ import annotations

from decimal import Decimal
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from src.api.main import create_app
from src.api.repositories.trend_repository import TrendFilter, TrendRepository
from src.common.db import DatabaseUnavailableError, get_db

REPO_ROOT = Path(__file__).resolve().parents[2]


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def mappings(self) -> _FakeResult:
        return self

    def all(self) -> list[dict[str, Any]]:
        return self._rows


class _FakeSession:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self.last_sql: str = ""
        self.last_params: dict[str, Any] = {}

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _FakeResult:
        self.last_sql = str(statement)
        self.last_params = dict(params or {})
        return _FakeResult(self._rows)


def _client_with_rows(rows: list[dict[str, Any]]) -> tuple[TestClient, _FakeSession]:
    app = create_app()
    fake_db = _FakeSession(rows)

    def _override_db():
        yield fake_db

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app), fake_db


def test_trend_period_month_default() -> None:
    rows = [
        {
            "period": "2024-03",
            "tender_count": 412,
            "budget_total": Decimal("1250000000.00"),
            "award_count": 398,
            "award_total": Decimal("1103000000.00"),
            "avg_award_rate": Decimal("0.9124"),
        }
    ]
    client, fake_db = _client_with_rows(rows)

    resp = client.get("/tender/trend", params={"year_from": 2024, "year_to": 2025})
    assert resp.status_code == 200
    assert resp.json() == [
        {
            "period": "2024-03",
            "tender_count": 412,
            "budget_total": 1250000000.0,
            "award_count": 398,
            "award_total": 1103000000.0,
            "avg_award_rate": 0.912,
        }
    ]
    assert "YYYY-MM" in fake_db.last_sql
    assert "a.announce_date BETWEEN" in fake_db.last_sql
    assert "a.award_amount >= 0" in fake_db.last_sql
    assert "over_budget_5x" in fake_db.last_sql


def test_trend_period_quarter_and_year_and_null_rate() -> None:
    rows = [
        {
            "period": "2024-Q1",
            "tender_count": 10,
            "budget_total": None,
            "award_count": 10,
            "award_total": Decimal("5000000.00"),
            "avg_award_rate": None,
        }
    ]
    client, fake_db = _client_with_rows(rows)

    resp = client.get("/tender/trend", params={"granularity": "quarter", "category": "842"})
    assert resp.status_code == 200
    data = resp.json()
    assert data[0]["period"] == "2024-Q1"
    assert data[0]["budget_total"] is None
    assert data[0]["avg_award_rate"] is None
    assert "EXTRACT(QUARTER" in fake_db.last_sql
    assert fake_db.last_params["category"] == "842"

    resp_y = client.get("/tender/trend", params={"granularity": "year", "agency": "3.79.1"})
    assert resp_y.status_code == 200
    assert "'YYYY'" in fake_db.last_sql
    assert fake_db.last_params["agency"] == "3.79.1"


def test_trend_group_by_agency_and_category() -> None:
    rows = [
        {
            "group_name": "範例部數位發展司",
            "group_code": "A.15.2",
            "tender_count": 182,
            "budget_total": Decimal("3650000000.00"),
            "award_count": 176,
            "award_total": Decimal("3320000000.00"),
            "avg_award_rate": Decimal("0.9284"),
        }
    ]
    client, fake_db = _client_with_rows(rows)

    resp = client.get("/tender/trend", params={"group_by": "agency", "top": 50})
    assert resp.status_code == 200
    assert resp.json() == [
        {
            "group": "範例部數位發展司",
            "group_code": "A.15.2",
            "tender_count": 182,
            "budget_total": 3650000000.0,
            "award_count": 176,
            "award_total": 3320000000.0,
            "avg_award_rate": 0.928,
        }
    ]
    assert "JOIN core.agency" in fake_db.last_sql
    assert fake_db.last_params["top"] == 50

    resp_cat = client.get("/tender/trend", params={"group_by": "category", "top": 7})
    assert resp_cat.status_code == 200
    assert "JOIN core.category" in fake_db.last_sql
    assert fake_db.last_params["top"] == 7


def test_trend_validation_errors_400_and_422() -> None:
    client, _ = _client_with_rows([])

    resp_400 = client.get("/tender/trend", params={"year_from": 2026, "year_to": 2024})
    assert resp_400.status_code == 400
    assert "year_from" in resp_400.json()["detail"]

    resp_422_gran = client.get("/tender/trend", params={"granularity": "week"})
    assert resp_422_gran.status_code == 422

    resp_422_group = client.get("/tender/trend", params={"group_by": "vendor"})
    assert resp_422_group.status_code == 422

    resp_422_top = client.get("/tender/trend", params={"top": 0})
    assert resp_422_top.status_code == 422


def test_trend_db_unavailable_returns_503() -> None:
    app = create_app()

    def _broken_db():
        raise DatabaseUnavailableError("主庫與備援庫皆無法連線")

    app.dependency_overrides[get_db] = _broken_db
    client = TestClient(app)

    resp = client.get("/tender/trend")
    assert resp.status_code == 503
    assert "detail" in resp.json()


def test_trend_repository_filter_dates() -> None:
    f = TrendFilter(year_from=2024, year_to=2026)
    assert f.date_from.isoformat() == "2024-01-01"
    assert f.date_to.isoformat() == "2026-12-31"
    repo = TrendRepository(_FakeSession([]))  # type: ignore[arg-type]
    assert repo.fetch_period_trend(f, "month") == []


def test_openapi_json_is_exported_and_in_sync() -> None:
    openapi_path = REPO_ROOT / "docs" / "openapi.json"
    assert openapi_path.is_file(), "docs/openapi.json 尚未匯出"
    exported = json.loads(openapi_path.read_text(encoding="utf-8"))
    live = create_app().openapi()
    assert exported == live
    assert "/tender/trend" in exported["paths"]
    assert "/tender/vendor" in exported["paths"]
    assert "/tender/search" in exported["paths"]
    assert "/health" in exported["paths"]
