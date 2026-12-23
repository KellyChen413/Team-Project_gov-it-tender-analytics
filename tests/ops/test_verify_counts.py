from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import re
import shutil
import subprocess

from ops.verify_counts import (
    TABLES,
    DbSnapshot,
    build_parser,
    compare_snapshots,
    format_comparison_report,
    normalize_pg_url,
    resolve_urls,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _make_snapshot(
    overrides: dict[str, int] | None = None,
    award_sum: str = "125231827674.00",
    budget_sum: str = "127846882302.00",
) -> DbSnapshot:
    counts = {table: idx * 10 for idx, table in enumerate(TABLES, start=1)}
    if overrides:
        counts.update(overrides)
    return DbSnapshot(
        counts=counts,
        total_award_amount=Decimal(award_sum),
        total_budget_amount=Decimal(budget_sum),
    )


def test_tables_match_schema_sql_v2_2() -> None:
    schema_text = (REPO_ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
    schema_tables = set(
        re.findall(r"CREATE TABLE\s+([a-z0-9_]+\.[a-z0-9_]+)\s*\(", schema_text)
    )
    assert set(TABLES) == schema_tables
    assert len(TABLES) == 14


def test_normalize_pg_url() -> None:
    assert (
        normalize_pg_url("postgresql+psycopg://u:p@127.0.0.1:5432/tender_db")
        == "postgresql://u:p@127.0.0.1:5432/tender_db"
    )
    assert (
        normalize_pg_url("postgresql+psycopg2://u:p@127.0.0.1:6543/tender_db")
        == "postgresql://u:p@127.0.0.1:6543/tender_db"
    )
    assert (
        normalize_pg_url("postgresql://u:p@127.0.0.1:5432/tender_db")
        == "postgresql://u:p@127.0.0.1:5432/tender_db"
    )


def test_compare_snapshots_all_match() -> None:
    primary = _make_snapshot()
    backup = _make_snapshot()
    result = compare_snapshots(primary, backup)
    assert result.ok is True
    assert result.table_diffs == []
    report = format_comparison_report(primary, backup, result)
    assert "PASS（主備完全一致）" in report


def test_compare_snapshots_detects_count_mismatch() -> None:
    primary = _make_snapshot()
    backup = _make_snapshot(overrides={"core.award": 0})
    result = compare_snapshots(primary, backup)
    assert result.ok is False
    assert len(result.table_diffs) == 1
    assert result.table_diffs[0][0] == "core.award"
    report = format_comparison_report(primary, backup, result)
    assert "MISMATCH" in report
    assert "FAIL（發現不一致）" in report


def test_compare_snapshots_detects_amount_mismatch() -> None:
    primary = _make_snapshot()
    backup = _make_snapshot(award_sum="100.00")
    result = compare_snapshots(primary, backup)
    assert result.ok is False
    assert result.award_amount_match is False
    assert result.budget_amount_match is True


def test_env_example_and_sync_script_conventions() -> None:
    env_text = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "DASHBOARD_DATA_MODE=mock" in env_text
    assert "postgresql+psycopg2://" in env_text
    assert "postgresql+psycopg://" not in env_text

    sync_text = (REPO_ROOT / "ops" / "sync_to_cloud.sh").read_text(encoding="utf-8")
    assert "--exit-on-error" in sync_text
    assert "--primary" not in sync_text
    assert "--backup" not in sync_text
    assert "ALLOW_EMPTY_SYNC" in sync_text
    assert "SELECT COUNT(*) FROM core.award;" in sync_text


def test_resolve_urls_single_from_env() -> None:
    parser = build_parser()
    env = {
        "OWNER_DB_URL": "postgresql://u:p@127.0.0.1:5432/tender_db",
        "BACKUP_OWNER_DB_URL": "postgresql://u:p@127.0.0.1:6543/tender_db",
    }
    assert resolve_urls(parser.parse_args(["--single"]), env) == (
        None,
        None,
        env["OWNER_DB_URL"],
    )
    assert resolve_urls(parser.parse_args(["--single", "backup"]), env) == (
        None,
        None,
        env["BACKUP_OWNER_DB_URL"],
    )


def test_ops_shell_scripts_syntax() -> None:
    bash_bin = shutil.which("bash")
    if bash_bin is None:
        try:
            import pytest

            pytest.skip("bash unavailable on this platform")
        except ImportError:
            return

    for script in ("ops/load_clean_csv.sh", "ops/sync_to_cloud.sh"):
        proc = subprocess.run(
            [bash_bin, "-n", script],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"{script} syntax error: {proc.stderr}"
