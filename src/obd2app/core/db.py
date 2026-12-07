"""SQLite connection, numbered migrations, and a single writer connection."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from obd2app.core.clock import Clock, SystemClock, epoch_ms

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


class DatabaseError(Exception):
    pass


def fts5_available(conn: sqlite3.Connection) -> bool:
    rows = conn.execute("PRAGMA compile_options").fetchall()
    return any("FTS5" in str(row[0]) for row in rows)


class Database:
    def __init__(self, path: Path, clock: Clock | None = None) -> None:
        self.path = path
        self.clock: Clock = clock or SystemClock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.fts5 = False
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self.fts5 = fts5_available(self._conn)
        self.migrate()

    def migrate(self) -> None:
        files = sorted(MIGRATIONS.glob("*.sql"))
        with self._lock:
            exists = self._conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
            ).fetchone()
            applied: set[int] = set()
            if exists:
                applied = {
                    int(row[0])
                    for row in self._conn.execute("SELECT version FROM schema_migrations")
                }
            for path in files:
                version = int(path.name.split("_", 1)[0])
                if version in applied:
                    continue
                if path.name.startswith("0002_fts") and not self.fts5:
                    continue
                script = path.read_text(encoding="utf-8")
                try:
                    self._conn.executescript(script)
                except sqlite3.OperationalError as exc:
                    raise DatabaseError(f"migration {path.name} failed: {exc}") from exc
                self._conn.execute(
                    "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (version, epoch_ms(self.clock)),
                )
                self._conn.commit()

    def execute(self, sql: str, params: tuple[object, ...] = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._conn.execute(sql, params)
            self._conn.commit()
            return cur

    def query(self, sql: str, params: tuple[object, ...] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, params))

    def query_one(self, sql: str, params: tuple[object, ...] = ()) -> sqlite3.Row | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def close(self) -> None:
        with self._lock:
            self._conn.close()
