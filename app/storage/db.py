"""SQLite (WAL mode) storage for CCTV detection events and analytics."""
from __future__ import annotations

import json
import sqlite3
import threading
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class EventDatabase:
    """Thread-safe SQLite event store using WAL mode for concurrent reads/writes."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.Lock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._write_lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS detection_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    camera_id TEXT NOT NULL,
                    observed_at TEXT NOT NULL,
                    detection_mode TEXT NOT NULL,
                    person_count INTEGER NOT NULL DEFAULT 0,
                    total_objects INTEGER NOT NULL DEFAULT 0,
                    object_counts_json TEXT NOT NULL DEFAULT '{}',
                    zone_count INTEGER,
                    count_in INTEGER NOT NULL DEFAULT 0,
                    count_out INTEGER NOT NULL DEFAULT 0,
                    active_tracks INTEGER NOT NULL DEFAULT 0,
                    occupancy_rate REAL,
                    fps REAL NOT NULL DEFAULT 0.0,
                    inference_ms REAL NOT NULL DEFAULT 0.0,
                    stream_ok INTEGER NOT NULL DEFAULT 1,
                    model_name TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_events_camera_time
                    ON detection_events(camera_id, observed_at DESC);
                CREATE INDEX IF NOT EXISTS idx_events_time
                    ON detection_events(observed_at DESC);
                """
            )
            conn.commit()

    def insert_event(
        self,
        *,
        camera_id: str,
        detection_mode: str,
        person_count: int = 0,
        total_objects: int = 0,
        object_counts: dict[str, int] | None = None,
        zone_count: int | None = None,
        count_in: int = 0,
        count_out: int = 0,
        active_tracks: int = 0,
        occupancy_rate: float | None = None,
        fps: float = 0.0,
        inference_ms: float = 0.0,
        stream_ok: bool = True,
        model_name: str | None = None,
        observed_at: str | None = None,
    ) -> int:
        ts = observed_at or utc_now()
        counts_json = json.dumps(object_counts or {}, ensure_ascii=False)
        with self._write_lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO detection_events (
                    camera_id, observed_at, detection_mode, person_count,
                    total_objects, object_counts_json, zone_count,
                    count_in, count_out, active_tracks, occupancy_rate,
                    fps, inference_ms, stream_ok, model_name
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    camera_id,
                    ts,
                    detection_mode,
                    int(person_count),
                    int(total_objects),
                    counts_json,
                    zone_count,
                    int(count_in),
                    int(count_out),
                    int(active_tracks),
                    occupancy_rate,
                    round(float(fps), 2),
                    round(float(inference_ms), 2),
                    1 if stream_ok else 0,
                    model_name,
                ),
            )
            conn.commit()
            return int(cur.lastrowid or 0)

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        raw_counts = item.pop("object_counts_json", "{}")
        try:
            item["object_counts"] = json.loads(raw_counts) if raw_counts else {}
        except json.JSONDecodeError:
            item["object_counts"] = {}
        item["stream_ok"] = bool(item.get("stream_ok", 1))
        return item

    def latest_by_camera(self) -> dict[str, dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT e.*
                FROM detection_events e
                INNER JOIN (
                    SELECT camera_id, MAX(id) AS max_id
                    FROM detection_events
                    GROUP BY camera_id
                ) latest ON e.id = latest.max_id
                """
            ).fetchall()
        return {row["camera_id"]: self._row_to_dict(row) for row in rows}

    def query_events(
        self,
        *,
        camera_id: str | None = None,
        start: str | None = None,
        end: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if camera_id:
            clauses.append("camera_id = ?")
            params.append(camera_id)
        if start:
            clauses.append("observed_at >= ?")
            params.append(start)
        if end:
            clauses.append("observed_at <= ?")
            params.append(end)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        safe_limit = max(1, min(int(limit), 1000))
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM detection_events {where} ORDER BY id DESC LIMIT ?",
                (*params, safe_limit),
            ).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def analytics_summary(
        self,
        *,
        camera_id: str | None = None,
        hours: int = 24,
    ) -> dict[str, Any]:
        since = (datetime.now(timezone.utc) - timedelta(hours=max(1, hours))).isoformat()
        clauses = ["observed_at >= ?"]
        params: list[Any] = [since]
        if camera_id:
            clauses.append("camera_id = ?")
            params.append(camera_id)
        where = " AND ".join(clauses)

        with self._connect() as conn:
            per_camera_rows = conn.execute(
                f"""
                SELECT
                    camera_id,
                    COUNT(*) AS samples,
                    ROUND(AVG(person_count), 1) AS avg_person,
                    MAX(person_count) AS max_person,
                    ROUND(AVG(total_objects), 1) AS avg_objects,
                    MAX(count_in) AS max_in,
                    MAX(count_out) AS max_out,
                    ROUND(AVG(inference_ms), 1) AS avg_inference_ms
                FROM detection_events
                WHERE {where}
                GROUP BY camera_id
                ORDER BY avg_person DESC
                """,
                params,
            ).fetchall()

            series_rows = conn.execute(
                f"""
                SELECT
                    substr(observed_at, 1, 13) || ':00Z' AS bucket,
                    ROUND(AVG(person_count), 1) AS avg_person,
                    MAX(person_count) AS max_person,
                    ROUND(AVG(total_objects), 1) AS avg_objects,
                    COUNT(*) AS samples
                FROM detection_events
                WHERE {where}
                GROUP BY substr(observed_at, 1, 13)
                ORDER BY bucket ASC
                """,
                params,
            ).fetchall()

            class_rows = conn.execute(
                f"SELECT object_counts_json FROM detection_events WHERE {where} ORDER BY id DESC LIMIT 2000",
                params,
            ).fetchall()

        class_totals: Counter[str] = Counter()
        for row in class_rows:
            try:
                counts = json.loads(row["object_counts_json"] or "{}")
                for k, v in counts.items():
                    if isinstance(v, (int, float)):
                        class_totals[str(k)] += int(v)
            except json.JSONDecodeError:
                continue

        return {
            "hours": hours,
            "since": since,
            "per_camera": [dict(r) for r in per_camera_rows],
            "hourly_series": [dict(r) for r in series_rows],
            "object_class_totals": dict(class_totals.most_common(12)),
        }

    def prune_old_events(self, retention_days: int = 30) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, retention_days))).isoformat()
        with self._write_lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM detection_events WHERE observed_at < ?", (cutoff,))
            conn.commit()
            return int(cur.rowcount or 0)
