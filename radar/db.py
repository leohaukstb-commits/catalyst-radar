"""SQLite database of Catalyst Radar (data/radar.db)."""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "radar.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id          TEXT PRIMARY KEY,          -- ticker|kind|date[|key]
    ticker      TEXT NOT NULL,
    company     TEXT,
    cik         TEXT,
    kind        TEXT NOT NULL,             -- 'FDA' or 'COURT'
    event_date  TEXT NOT NULL,             -- YYYY-MM-DD
    snippet     TEXT,                      -- text passage from the SEC filing
    source_url  TEXT,
    filed_date  TEXT,
    first_seen  TEXT NOT NULL,
    last_seen   TEXT NOT NULL,
    new_date    TEXT,                      -- set when the date was postponed
    status      TEXT,                      -- open | delayed | decided_yes | decided_no
    drug        TEXT,                      -- FDA: drug name
    indication  TEXT,                      -- FDA: disease
    title       TEXT,                      -- COURT: what the case is about
    details     TEXT                       -- COURT: JSON (kind, court, opponent, favorable, significance, exact)
);
CREATE TABLE IF NOT EXISTS quotes (
    ticker      TEXT NOT NULL,
    day         TEXT NOT NULL,
    price       REAL,
    market_cap  REAL,
    avg_volume  REAL,
    PRIMARY KEY (ticker, day)
);
CREATE TABLE IF NOT EXISTS prices (            -- daily closes for the chart
    ticker      TEXT NOT NULL,
    day         TEXT NOT NULL,
    close       REAL,
    volume      REAL,
    PRIMARY KEY (ticker, day)
);
CREATE TABLE IF NOT EXISTS implied_moves (
    event_id    TEXT NOT NULL,
    day         TEXT NOT NULL,
    expiry      TEXT,
    strike      REAL,
    straddle    REAL,
    price       REAL,
    implied_pct REAL,
    PRIMARY KEY (event_id, day)
);
CREATE TABLE IF NOT EXISTS mood (              -- market positioning per event and day (JSON)
    event_id    TEXT NOT NULL,
    day         TEXT NOT NULL,
    data        TEXT,
    PRIMARY KEY (event_id, day)
);
CREATE TABLE IF NOT EXISTS research (          -- trials, FDA history, CRLs, articles, financials (JSON)
    event_id    TEXT NOT NULL,
    day         TEXT NOT NULL,
    data        TEXT,
    PRIMARY KEY (event_id, day)
);
CREATE TABLE IF NOT EXISTS news (
    link        TEXT PRIMARY KEY,
    ticker      TEXT NOT NULL,
    published   TEXT,
    title       TEXT,
    source      TEXT,
    fetched_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS filings (
    accession   TEXT PRIMARY KEY,
    ticker      TEXT NOT NULL,
    form        TEXT,
    filed       TEXT,
    url         TEXT,
    description TEXT
);
CREATE TABLE IF NOT EXISTS polymarket (        -- read only, no betting
    event_id    TEXT NOT NULL,
    day         TEXT NOT NULL,
    question    TEXT,
    yes_pct     REAL,
    url         TEXT,
    PRIMARY KEY (event_id, day)
);
CREATE TABLE IF NOT EXISTS ai_estimates (      -- never overwritten: the AI's forecast log
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id    TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    model       TEXT,
    price       REAL,                          -- share price when the estimate was made
    p_yes       REAL,                          -- FDA: chance of approval · COURT: chance of a favorable outcome
    move_yes    REAL,
    move_no     REAL,
    confidence  TEXT,
    market_p    REAL,
    edge        REAL,
    direction   TEXT,                          -- long | short | none
    risk        TEXT,                          -- high | medium | low
    expected_value REAL,
    total_loss_leverage REAL,
    estimate    TEXT,                          -- full AI answer (JSON)
    meta        TEXT
);
CREATE TABLE IF NOT EXISTS results (           -- actual outcome of a decision
    event_id    TEXT PRIMARY KEY,
    outcome     INTEGER NOT NULL,              -- 1 = yes / favorable, 0 = no / unfavorable
    decision_date TEXT,
    price_before REAL,
    price_after REAL,
    reaction_pct REAL,
    recorded_at TEXT
);
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started     TEXT NOT NULL,
    finished    TEXT,
    summary     TEXT
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con
