"""Index a user-supplied PDF into SQLite FTS5. Runs off the OBD thread."""

from __future__ import annotations

import hashlib
import shutil
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path

from obd2app.core.clock import Clock, epoch_ms
from obd2app.core.db import Database
from obd2app.services.manual.chunk import chunk_pages, is_index_text, repair_heading
from obd2app.services.manual.extract import (
    OCR_INSTRUCTION,
    extract_pages,
    needs_ocr,
    text_page_count,
)
from obd2app.services.manual.search import sanitize_fts


class ManualIndex:
    def __init__(self, db: Database, clock: Clock, manuals_dir: Path) -> None:
        self.db = db
        self.clock = clock
        self.dir = manuals_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def add_file(self, vehicle_id: int, source: Path, title: str | None = None) -> int:
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        existing = self.db.query_one(
            "SELECT id, status FROM manuals WHERE vehicle_id=? AND sha256=?",
            (vehicle_id, digest),
        )
        if existing and str(existing["status"]) == "ready":
            return int(existing["id"])
        dest = self.dir / f"{digest}.pdf"
        if not dest.exists():
            shutil.copyfile(source, dest)
        if existing:
            manual_id = int(existing["id"])
            self.db.execute(
                "UPDATE manuals SET status='indexing', file_path=?, title=?, error=NULL, pages_done=0 WHERE id=?",
                (str(dest), title, manual_id),
            )
        else:
            cur = self.db.execute(
                "INSERT INTO manuals(vehicle_id, title, file_path, sha256, status, pages_done) "
                "VALUES (?, ?, ?, ?, 'indexing', 0)",
                (vehicle_id, title or source.stem, str(dest), digest),
            )
            manual_id = int(cur.lastrowid or 0)
        thread = threading.Thread(target=self._index, args=(manual_id, dest), daemon=True)
        thread.start()
        return manual_id

    def index_blocking(self, manual_id: int, path: Path) -> None:
        self._index(manual_id, path)

    def _index(self, manual_id: int, path: Path) -> None:
        with self._lock:
            try:
                pages = extract_pages(path)
            except Exception as exc:
                self.db.execute(
                    "UPDATE manuals SET status='error', error=? WHERE id=?",
                    (str(exc), manual_id),
                )
                return
            text_pages = text_page_count(pages)
            if needs_ocr(pages):
                self.db.execute(
                    "UPDATE manuals SET status='needs_ocr', page_count=?, text_pages=?, error=? WHERE id=?",
                    (len(pages), text_pages, OCR_INSTRUCTION, manual_id),
                )
                return
            # Preserve user pins across a re-index by page+heading.
            pins = self.db.query(
                "SELECT code, page_start, heading FROM dtc_manual_links WHERE manual_id=? AND pinned=1",
                (manual_id,),
            )
            self.db.execute("DELETE FROM manual_pages WHERE manual_id=?", (manual_id,))
            self.db.execute("DELETE FROM manual_chunks WHERE manual_id=?", (manual_id,))
            for page_no, text in pages:
                self.db.execute(
                    "INSERT INTO manual_pages(manual_id, page_no, text) VALUES (?, ?, ?)",
                    (manual_id, page_no, text),
                )
                if page_no % 25 == 0:
                    self.db.execute(
                        "UPDATE manuals SET pages_done=?, page_count=? WHERE id=?",
                        (page_no, len(pages), manual_id),
                    )
            chunks = chunk_pages(pages)
            for chunk in chunks:
                self.db.execute(
                    "INSERT INTO manual_chunks(manual_id, page_start, page_end, heading, text, has_torque, dtc_codes) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        manual_id,
                        chunk.page_start,
                        chunk.page_end,
                        chunk.heading,
                        chunk.text,
                        1 if chunk.has_torque else 0,
                        chunk.dtc_codes,
                    ),
                )
            self._remap_pins(manual_id, pins)
            self._autolink(manual_id)
            self.db.execute(
                "UPDATE manuals SET status='ready', page_count=?, text_pages=?, pages_done=?, indexed_at=?, error=NULL "
                "WHERE id=?",
                (len(pages), text_pages, len(pages), epoch_ms(self.clock), manual_id),
            )

    def _remap_pins(self, manual_id: int, pins: Sequence[sqlite3.Row]) -> None:
        for row in pins:
            code = str(row["code"])
            page = row["page_start"]
            heading = row["heading"]
            found = self.db.query_one(
                "SELECT id FROM manual_chunks WHERE manual_id=? AND page_start=? AND heading=? ORDER BY id LIMIT 1",
                (manual_id, page, heading),
            )
            if found:
                self.db.execute(
                    "INSERT OR REPLACE INTO dtc_manual_links(code, manual_id, chunk_id, score, pinned, source, page_start, heading) "
                    "VALUES (?, ?, ?, 100, 1, 'user', ?, ?)",
                    (code, manual_id, int(found["id"]), page, heading),
                )

    def _autolink(self, manual_id: int) -> None:
        rows = self.db.query(
            "SELECT id, page_start, heading, dtc_codes FROM manual_chunks WHERE manual_id=? AND dtc_codes IS NOT NULL AND dtc_codes != ''",
            (manual_id,),
        )
        for row in rows:
            codes = str(row["dtc_codes"]).split()
            for code in codes:
                self.db.execute(
                    "INSERT OR REPLACE INTO dtc_manual_links(code, manual_id, chunk_id, score, pinned, source, page_start, heading) "
                    "VALUES (?, ?, ?, 10, 0, 'auto', ?, ?)",
                    (code, manual_id, int(row["id"]), row["page_start"], row["heading"]),
                )

    def status(self, manual_id: int) -> dict[str, object] | None:
        row = self.db.query_one("SELECT * FROM manuals WHERE id=?", (manual_id,))
        if row is None:
            return None
        return {str(key): row[key] for key in row.keys()}  # noqa: SIM118

    def search(
        self, manual_id: int, query: str, *, limit: int = 10, torque_only: bool = False
    ) -> list[dict[str, object]]:
        if not self.db.fts5:
            return []
        and_q, or_q = sanitize_fts(query)
        if not and_q:
            return []
        rows = self._prefer_body(self._run_search(manual_id, and_q, limit * 4, torque_only), limit)
        if not rows:
            rows = self._prefer_body(
                self._run_search(manual_id, or_q, limit * 4, torque_only), limit
            )
        return rows

    def _prefer_body(self, rows: list[dict[str, object]], limit: int) -> list[dict[str, object]]:
        """Drop table-of-contents chunks so a real section outranks the index."""
        body: list[dict[str, object]] = []
        index_rows: list[dict[str, object]] = []
        for row in rows:
            text = str(row.pop("text", "") or "")
            row["heading"] = repair_heading(str(row.get("heading") or ""), text)
            if is_index_text(text):
                index_rows.append(row)
            else:
                body.append(row)
        chosen = body or index_rows
        return chosen[:limit]

    def _run_search(
        self, manual_id: int, match: str, limit: int, torque_only: bool
    ) -> list[dict[str, object]]:
        torque_sql = "AND c.has_torque=1" if torque_only else ""
        try:
            rows = self.db.query(
                f"""
                SELECT c.id AS chunk_id, c.page_start, c.page_end, c.heading, c.text, c.has_torque,
                       snippet(manual_fts, 1, '<b>', '</b>', ' … ', 16) AS snippet_html,
                       bm25(manual_fts, 4.0, 1.0, 10.0) AS score
                FROM manual_fts
                JOIN manual_chunks c ON c.id = manual_fts.rowid
                WHERE manual_fts MATCH ? AND c.manual_id=? {torque_sql}
                ORDER BY score
                LIMIT ?
                """,
                (match, manual_id, limit),
            )
        except Exception:
            return []
        return [
            {
                "chunk_id": int(row["chunk_id"]),
                "page_start": int(row["page_start"]),
                "page_end": int(row["page_end"]),
                "heading": row["heading"],
                "text": row["text"],
                "snippet_html": row["snippet_html"],
                "score": float(row["score"]),
                "has_torque": bool(row["has_torque"]),
            }
            for row in rows
        ]
