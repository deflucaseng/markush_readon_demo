"""SQLite-backed patent store.

Cache unit is the patent, not (patent, compound) — matching is pure RDKit
and near-instant once a patent is ingested (todo.md, "Architecture
decisions"). One row per patent; ingest writes it once, everything else
reads.

Nothing in Phase 1 ever calls put() for real — /patents/{id}/ingest is a
stub (Phase 2/3 aren't built) — but the schema and read path are real and
ready for those phases to land without a storage-layer rewrite.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, TypedDict

DB_PATH = Path(__file__).parent / "data" / "patents.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS patents (
    id TEXT PRIMARY KEY,
    title TEXT,
    claims_json TEXT NOT NULL,
    formulas_json TEXT NOT NULL,
    confidence REAL,
    ingested_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


class PatentRecord(TypedDict):
    patent_id: str
    title: str | None
    claims: list[dict[str, Any]]
    formulas: list[dict[str, Any]]
    confidence: float | None


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def get(patent_id: str) -> PatentRecord | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT id, title, claims_json, formulas_json, confidence FROM patents WHERE id = ?",
            (patent_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "patent_id": row[0],
        "title": row[1],
        "claims": json.loads(row[2]),
        "formulas": json.loads(row[3]),
        "confidence": row[4],
    }


def put(
    patent_id: str,
    *,
    title: str | None,
    claims: list[dict[str, Any]],
    formulas: list[dict[str, Any]],
    confidence: float | None,
) -> None:
    """Not called anywhere yet — Phase 2 (retrieval) and Phase 3 (MG2) are
    what will eventually produce claims/formulas to write here."""
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO patents (id, title, claims_json, formulas_json, confidence)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                title = excluded.title,
                claims_json = excluded.claims_json,
                formulas_json = excluded.formulas_json,
                confidence = excluded.confidence,
                ingested_at = datetime('now')
            """,
            (patent_id, title, json.dumps(claims), json.dumps(formulas), confidence),
        )
