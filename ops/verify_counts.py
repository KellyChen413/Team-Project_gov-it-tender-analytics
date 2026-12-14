#!/usr/bin/env python3
"""比對地端主庫與 GCP 雲端備援庫的 14 張資料表筆數與核心金額總計。

對應 SD 7.3 節與 13 節（ops/verify_counts.py），對齊 db/schema.sql v2.2。

使用方式：
  1) 透過環境變數（自動讀取專案根目錄 .env）：
     python3 ops/verify_counts.py
  2) 透過命令列參數指定主備連線字串：
     python3 ops/verify_counts.py --primary "$OWNER_DB_URL" --backup "$BACKUP_OWNER_DB_URL"
  3) 單庫檢查模式（建議由環境變數讀取，避免帳密出現在指令列）：
     OWNER_DB_URL=... python3 ops/verify_counts.py --single
     BACKUP_OWNER_DB_URL=... python3 ops/verify_counts.py --single backup
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from decimal import Decimal
import os
import sys
from typing import Mapping, Sequence

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

# 對齊 db/schema.sql v2.2 的全部 14 張資料表（ops 2 + staging 4 + core 8）
TABLES: tuple[str, ...] = (
    "core.agency",
    "core.award",
    "core.award_flag",
    "core.award_vendor",
    "core.category",
    "core.flag_type",
    "core.tender_case",
    "core.vendor",
    "ops.ingest_run",
    "ops.load_issue_log",
    "staging.raw_award",
    "staging.raw_g0v_notice",
    "staging.raw_gcis_company",
    "staging.raw_pcc_tender",
)


@dataclass(frozen=True)
class DbSnapshot:
    counts: dict[str, int]
    total_award_amount: Decimal
    total_budget_amount: Decimal


@dataclass(frozen=True)
class ComparisonResult:
    table_diffs: list[tuple[str, int, int]]
    award_amount_match: bool
    budget_amount_match: bool

    @property
    def ok(self) -> bool:
        return (
            not self.table_diffs
            and self.award_amount_match
            and self.budget_amount_match
        )


def normalize_pg_url(url: str) -> str:
    """將 SQLAlchemy 風格的 postgresql+psycopg(2):// 轉為 psycopg2 可接受的 postgresql://。"""
    for prefix in ("postgresql+psycopg2://", "postgresql+psycopg://"):
        if url.startswith(prefix):
            return "postgresql://" + url[len(prefix) :]
    return url


def fetch_snapshot(db_url: str, tables: Sequence[str] = TABLES) -> DbSnapshot:
    """連線至指定 PostgreSQL 並取得全部資料表筆數與 core.award 總金額。"""
    import psycopg2  # 延遲匯入，方便無驅動環境跑純邏輯單元測試

    conn = psycopg2.connect(normalize_pg_url(db_url))
    try:
        with conn.cursor() as cur:
            counts: dict[str, int] = {}
            for table in tables:
                schema, name = table.split(".", 1)
                cur.execute(f'SELECT COUNT(*) FROM "{schema}"."{name}"')
                counts[table] = int(cur.fetchone()[0])

            cur.execute(
                """
                SELECT
                    COALESCE(SUM(award_amount), 0),
                    COALESCE(SUM(budget_amount), 0)
                FROM core.award
                """
            )
            award_sum, budget_sum = cur.fetchone()
            return DbSnapshot(
                counts=counts,
                total_award_amount=Decimal(award_sum),
                total_budget_amount=Decimal(budget_sum),
            )
    finally:
        conn.close()


def compare_snapshots(
    primary: DbSnapshot,
    backup: DbSnapshot,
    tables: Sequence[str] = TABLES,
) -> ComparisonResult:
    """比對主庫與備援庫的筆數與總金額。"""
    diffs: list[tuple[str, int, int]] = []
    for table in tables:
        p_cnt = primary.counts.get(table, -1)
        b_cnt = backup.counts.get(table, -1)
        if p_cnt != b_cnt:
            diffs.append((table, p_cnt, b_cnt))

    return ComparisonResult(
        table_diffs=diffs,
        award_amount_match=(primary.total_award_amount == backup.total_award_amount),
        budget_amount_match=(primary.total_budget_amount == backup.total_budget_amount),
    )


def format_single_report(snapshot: DbSnapshot, tables: Sequence[str] = TABLES) -> str:
    lines = [f"{'資料表':<28} {'筆數':>10}", "-" * 40]
    for table in tables:
        lines.append(f"{table:<28} {snapshot.counts[table]:>10,}")
    lines.append("-" * 40)
    lines.append(f"core.award 決標金額總計：{snapshot.total_award_amount:,.2f}")
    lines.append(f"core.award 預算金額總計：{snapshot.total_budget_amount:,.2f}")
    return "\n".join(lines)


def format_comparison_report(
    primary: DbSnapshot,
    backup: DbSnapshot,
    result: ComparisonResult,
    tables: Sequence[str] = TABLES,
) -> str:
    lines = [
        f"{'資料表':<28} {'主庫':>10} {'備援庫':>10} {'差異':>8}  狀態",
        "-" * 66,
    ]
    for table in tables:
        p_cnt = primary.counts.get(table, -1)
        b_cnt = backup.counts.get(table, -1)
        diff = b_cnt - p_cnt
        status = "PASS" if diff == 0 else "MISMATCH"
        lines.append(f"{table:<28} {p_cnt:>10,} {b_cnt:>10,} {diff:>+8,}  {status}")

    lines.append("-" * 66)
    award_status = "PASS" if result.award_amount_match else "MISMATCH"
    budget_status = "PASS" if result.budget_amount_match else "MISMATCH"
    lines.append(
        f"決標金額總計：主庫 {primary.total_award_amount:,.2f} ｜ "
        f"備援庫 {backup.total_award_amount:,.2f} [{award_status}]"
    )
    lines.append(
        f"預算金額總計：主庫 {primary.total_budget_amount:,.2f} ｜ "
        f"備援庫 {backup.total_budget_amount:,.2f} [{budget_status}]"
    )
    lines.append(f"總體結果：{'PASS（主備完全一致）' if result.ok else 'FAIL（發現不一致）'}")
    return "\n".join(lines)


def resolve_urls(
    args: argparse.Namespace, env: Mapping[str, str]
) -> tuple[str | None, str | None, str | None]:
    if args.single is not None:
        if args.single in ("", "__ENV__", "primary"):
            return None, None, (env.get("OWNER_DB_URL") or env.get("DB_PRIMARY_URL"))
        if args.single == "backup":
            return None, None, (env.get("BACKUP_OWNER_DB_URL") or env.get("DB_BACKUP_URL"))
        return None, None, args.single
    primary = args.primary or env.get("OWNER_DB_URL") or env.get("DB_PRIMARY_URL")
    backup = args.backup or env.get("BACKUP_OWNER_DB_URL") or env.get("DB_BACKUP_URL")
    return primary, backup, None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="比對地端主庫與 GCP 雲端備援庫的 14 張資料表筆數與總金額"
    )
    parser.add_argument("--primary", help="地端主庫連線字串（建議改設環境變數 OWNER_DB_URL）")
    parser.add_argument("--backup", help="雲端備援庫連線字串（建議改設環境變數 BACKUP_OWNER_DB_URL）")
    parser.add_argument(
        "--single",
        nargs="?",
        const="__ENV__",
        default=None,
        help="單庫模式：不帶值或填 primary 讀 OWNER_DB_URL，填 backup 讀 BACKUP_OWNER_DB_URL，或直接指定 URL",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    if load_dotenv is not None:
        load_dotenv()

    args = build_parser().parse_args(argv)
    primary_url, backup_url, single_url = resolve_urls(args, os.environ)

    if args.single is not None:
        if not single_url:
            print(
                "錯誤：單庫模式請設定環境變數 OWNER_DB_URL（或 BACKUP_OWNER_DB_URL）。",
                file=sys.stderr,
            )
            return 2
        snap = fetch_snapshot(single_url)
        print(format_single_report(snap))
        return 0

    if not primary_url or not backup_url:
        print(
            "錯誤：請提供 --primary 與 --backup，或於環境變數設定 OWNER_DB_URL 與 BACKUP_OWNER_DB_URL。",
            file=sys.stderr,
        )
        return 2

    primary_snap = fetch_snapshot(primary_url)
    backup_snap = fetch_snapshot(backup_url)
    result = compare_snapshots(primary_snap, backup_snap)
    print(format_comparison_report(primary_snap, backup_snap, result))
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
