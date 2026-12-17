"""Make the database match config/source_switches.json. Idempotent, non-destructive.

- Rows of disabled sources are MOVED from alerts / alert_scores into
  alerts_archive / alert_scores_archive.
- Rows in the archive whose source is no longer disabled are MOVED BACK.
Training/labeling tables do not reference these sources' alerts (checked), so
the move cannot orphan anything; foreign keys are checked anyway.
"""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import db
from src.source_switches import disabled_sources


def _ensure_archive(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS alerts_archive AS SELECT * FROM alerts WHERE 0")
    conn.execute("CREATE TABLE IF NOT EXISTS alert_scores_archive AS SELECT * FROM alert_scores WHERE 0")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_alerts_archive_id ON alerts_archive(id)")
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_alert_scores_archive_id ON alert_scores_archive(alert_id)")


def main() -> None:
    off = disabled_sources()
    conn = db.connect()
    conn.execute("PRAGMA foreign_keys = OFF")  # move rows between tables; re-checked below
    _ensure_archive(conn)

    # 1) park disabled sources
    for src in off:
        ids = "SELECT id FROM alerts WHERE source_id = ?"
        n = conn.execute(f"SELECT COUNT(*) FROM alerts WHERE source_id = ?", (src,)).fetchone()[0]
        if n:
            conn.execute(f"INSERT OR REPLACE INTO alert_scores_archive SELECT * FROM alert_scores WHERE alert_id IN ({ids})", (src,))
            conn.execute(f"INSERT OR REPLACE INTO alerts_archive SELECT * FROM alerts WHERE source_id = ?", (src,))
            conn.execute(f"DELETE FROM alert_scores WHERE alert_id IN ({ids})", (src,))
            conn.execute("DELETE FROM alerts WHERE source_id = ?", (src,))
        print(f"[disable] {src}: moved {n} rows to archive")

    # 2) restore sources that are no longer disabled
    ph = ",".join("?" for _ in off) or "''"
    rows = conn.execute(
        f"SELECT source_id, COUNT(*) FROM alerts_archive WHERE source_id NOT IN ({ph}) GROUP BY source_id", off
    ).fetchall()
    for src, n in rows:
        ids = "SELECT id FROM alerts_archive WHERE source_id = ?"
        conn.execute(f"INSERT OR REPLACE INTO alerts SELECT * FROM alerts_archive WHERE source_id = ?", (src,))
        conn.execute(f"INSERT OR REPLACE INTO alert_scores SELECT * FROM alert_scores_archive WHERE alert_id IN ({ids})", (src,))
        conn.execute(f"DELETE FROM alert_scores_archive WHERE alert_id IN ({ids})", (src,))
        conn.execute("DELETE FROM alerts_archive WHERE source_id = ?", (src,))
        print(f"[restore] {src}: moved {n} rows back to live tables")

    conn.commit()
    bad = conn.execute("PRAGMA foreign_key_check").fetchall()
    if bad:
        print(f"WARNING: {len(bad)} foreign-key problems after move", file=sys.stderr)
    conn.close()
    print(f"Switches applied. Disabled: {off or 'none'}")


if __name__ == "__main__":
    main()
