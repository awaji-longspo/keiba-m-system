from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
import duckdb

JST = timezone(timedelta(hours=9))


@dataclass
class RetryPolicy:
    max_attempts: int = 3
    base_delay_sec: float = 30.0
    max_delay_sec: float = 120.0


def find_missing_5m_races(
    db_path: Path,
    race_date: str,
    target_race_ids: list[str] | None = None,
) -> list[dict]:
    """predictions 基準で odds_snapshots_5m が未記録/5m欠損のレースを返す。"""
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            """
            WITH pred_races AS (
                SELECT
                    CAST(race_id AS VARCHAR) AS race_id,
                    COUNT(*) AS pred_horses
                FROM predictions
                WHERE CAST(race_date AS VARCHAR) = ?
                GROUP BY 1
            ),
            odds_races AS (
                SELECT
                    CAST(race_id AS VARCHAR) AS race_id,
                    COUNT(*) AS snap_rows,
                    SUM(CASE WHEN stage IN ('5m', '5m_retry') AND win_odds > 0 THEN 1 ELSE 0 END) AS valid_5m_rows
                FROM odds_snapshots_5m
                GROUP BY 1
            )
            SELECT
                p.race_id,
                p.pred_horses,
                COALESCE(o.snap_rows, 0) AS snap_rows,
                COALESCE(o.valid_5m_rows, 0) AS valid_5m_rows
            FROM pred_races p
            LEFT JOIN odds_races o ON p.race_id = o.race_id
            WHERE COALESCE(o.valid_5m_rows, 0) = 0
            ORDER BY p.race_id
            """,
            [race_date],
        ).fetchall()
    finally:
        con.close()

    allowed = set(target_race_ids) if target_race_ids else None
    missing = []
    for race_id, pred_horses, snap_rows, valid_5m_rows in rows:
        if allowed is not None and race_id not in allowed:
            continue
        missing.append(
            {
                "race_id": race_id,
                "pred_horses": int(pred_horses),
                "snap_rows": int(snap_rows),
                "valid_5m_rows": int(valid_5m_rows),
                "reason": "ZERO_SNAP" if snap_rows == 0 else "MISSING_5M_STAGE",
            }
        )
    return missing


def capture_5m_with_guard(
    db_path: Path,
    race_date: str,
    race_ids: list[str],
    fetch_and_save_fn: Callable[[list[str], str], int],
    policy: RetryPolicy = RetryPolicy(),
    notify_fn: Callable[[str], None] | None = None,
) -> dict:
    """5m取得 -> 欠損検知 -> バックオフ再試行 -> 救済ステージ記録までを実行する。"""
    started_at = datetime.now(JST).isoformat(timespec="seconds")
    pending_ids = list(dict.fromkeys(race_ids))
    attempts_used = 0
    saved_total = 0

    for attempt in range(1, policy.max_attempts + 1):
        if not pending_ids:
            break
        attempts_used = attempt
        stage = "5m" if attempt == 1 else "5m_retry"
        try:
            saved_total += int(fetch_and_save_fn(pending_ids, stage) or 0)
        except Exception as exc:
            msg = f"[odds_5m_guard] attempt={attempt} error={exc} races={len(pending_ids)}"
            if notify_fn and attempt == policy.max_attempts:
                notify_fn(msg)

        missing = find_missing_5m_races(db_path, race_date, pending_ids)
        pending_ids = [m["race_id"] for m in missing]
        if not pending_ids:
            break

        if attempt < policy.max_attempts:
            delay = min(policy.max_delay_sec, policy.base_delay_sec * (2 ** (attempt - 1)))
            time.sleep(delay)

    final_missing = find_missing_5m_races(db_path, race_date, race_ids)
    if final_missing and notify_fn:
        sample = ", ".join(f"{m['race_id']}({m['reason']})" for m in final_missing[:6])
        notify_fn(f"[odds_5m_guard] {race_date} 未取得 {len(final_missing)}R: {sample}")

    return {
        "started_at": started_at,
        "race_date": race_date,
        "attempts_used": attempts_used,
        "saved_total": saved_total,
        "remaining_missing_races": final_missing,
    }


if __name__ == "__main__":
    import json
    db = Path(r"C:\Users\awaji\keiba-m-system\backend\data\keiba.duckdb")
    missing = find_missing_5m_races(db, "2026-12-27")
    print(json.dumps({"count": len(missing), "races": missing}, ensure_ascii=False, indent=2))