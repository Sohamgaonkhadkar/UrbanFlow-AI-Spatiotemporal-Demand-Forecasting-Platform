"""Local releases and replay share one transactional SQLite ledger."""
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from operations.contract import BASELINE, canonical

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    contract TEXT NOT NULL,
    scope TEXT NOT NULL,
    clock TEXT
);
CREATE TABLE IF NOT EXISTS releases (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    active TEXT NOT NULL,
    previous TEXT
);
CREATE TABLE IF NOT EXISTS candidates (
    model_id TEXT PRIMARY KEY,
    checksum TEXT NOT NULL,
    package TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    model_id TEXT NOT NULL,
    action TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    checksum TEXT NOT NULL,
    provenance TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS bins (
    event_time TEXT PRIMARY KEY,
    available_at TEXT NOT NULL,
    counts TEXT NOT NULL,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id)
);
CREATE TABLE IF NOT EXISTS forecasts (
    forecast_id TEXT PRIMARY KEY,
    origin TEXT NOT NULL,
    horizon INTEGER NOT NULL,
    issued_at TEXT NOT NULL,
    body TEXT NOT NULL
);
"""


@contextmanager
def connection(path, *, write=False):
    db = sqlite3.connect(path, timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        with db:
            yield db
    finally:
        db.close()


def initialize(path, contract, scope):
    if scope not in {"historical", "fixture"}:
        raise ValueError("Unknown ledger scope.")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path, timeout=30) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)
    with connection(path, write=True) as db:
        db.execute("INSERT OR IGNORE INTO meta(id,contract,scope) VALUES(1,?,?)",
                   (canonical(contract), scope))
        db.execute("INSERT OR IGNORE INTO releases(id,active) VALUES(1,?)", (BASELINE,))
        verify(db, contract, scope)


def verify(db, contract, scope=None):
    record = db.execute("SELECT * FROM meta").fetchone()
    if record is None or record["contract"] != canonical(contract):
        raise ValueError("Ledger belongs to a different serving contract.")
    if scope is not None and record["scope"] != scope:
        raise ValueError("Ledger belongs to a different release scope.")
    return record
