"""Map a DTC to manual chunks. User pins win over automatic matches."""

from __future__ import annotations

import sqlite3

from obd2app.core.db import Database
from obd2app.services.dtc_data import describe
from obd2app.services.manual.index import ManualIndex


def links_for(
    db: Database, index: ManualIndex, manual_id: int, code: str
) -> list[dict[str, object]]:
    pinned = db.query(
        """
        SELECT chunk_id, score, pinned, source, page_start, heading
        FROM dtc_manual_links
        WHERE manual_id=? AND code=? AND pinned=1
        """,
        (manual_id, code),
    )
    if pinned:
        return [_row(row) for row in pinned]
    auto = db.query(
        """
        SELECT chunk_id, score, pinned, source, page_start, heading
        FROM dtc_manual_links
        WHERE manual_id=? AND code=? AND source='auto'
        ORDER BY score DESC LIMIT 3
        """,
        (manual_id, code),
    )
    if auto:
        return [_row(row) for row in auto]
    text = describe(code)
    query = text.title or code
    return index.search(manual_id, query, limit=3)


def pin(db: Database, manual_id: int, code: str, chunk_id: int, pinned: bool) -> None:
    row = db.query_one(
        "SELECT page_start, heading FROM manual_chunks WHERE id=? AND manual_id=?",
        (chunk_id, manual_id),
    )
    if row is None:
        raise ValueError("chunk not in this manual")
    if pinned:
        db.execute(
            "INSERT OR REPLACE INTO dtc_manual_links(code, manual_id, chunk_id, score, pinned, source, page_start, heading) "
            "VALUES (?, ?, ?, 100, 1, 'user', ?, ?)",
            (code, manual_id, chunk_id, row["page_start"], row["heading"]),
        )
    else:
        db.execute(
            "DELETE FROM dtc_manual_links WHERE code=? AND chunk_id=? AND source='user'",
            (code, chunk_id),
        )


def _row(row: sqlite3.Row) -> dict[str, object]:
    return {str(key): row[key] for key in row.keys()}  # noqa: SIM118
