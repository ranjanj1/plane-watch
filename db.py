"""SQLite: every sighting logged, plus alert de-duplication and a route cache."""
import sqlite3
from datetime import datetime, timedelta

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS sightings (
    id           INTEGER PRIMARY KEY,
    seen_at      TEXT NOT NULL,
    hex          TEXT NOT NULL,
    callsign     TEXT,
    registration TEXT,
    type_code    TEXT,
    description  TEXT,
    airline      TEXT,
    route        TEXT,
    alt_ft       INTEGER,
    gs_kt        REAL,
    track_deg    REAL,
    lat          REAL,
    lon          REAL,
    dist_nm      REAL,
    bearing_deg  REAL,
    elevation_deg REAL
);
CREATE INDEX IF NOT EXISTS idx_sightings_hex  ON sightings(hex);
CREATE INDEX IF NOT EXISTS idx_sightings_time ON sightings(seen_at);

CREATE TABLE IF NOT EXISTS alerts (
    hex        TEXT NOT NULL,
    alerted_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_alerts_hex ON alerts(hex);

CREATE TABLE IF NOT EXISTS route_cache (
    callsign   TEXT PRIMARY KEY,
    route      TEXT,
    fetched_at TEXT NOT NULL
);
"""


# Any entry point may be the first to touch the database, so the schema is
# applied lazily on the first connection rather than relying on a caller
# remembering to run init().
_schema_ready = False


def connect():
    global _schema_ready
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    if not _schema_ready:
        conn.executescript(SCHEMA)
        conn.commit()
        _schema_ready = True
    return conn


def init():
    connect().close()


def log_sighting(plane):
    with connect() as conn:
        conn.execute(
            """INSERT INTO sightings (seen_at, hex, callsign, registration, type_code,
                   description, airline, route, alt_ft, gs_kt, track_deg, lat, lon,
                   dist_nm, bearing_deg, elevation_deg)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (datetime.now().isoformat(timespec="seconds"), plane["hex"],
             plane.get("callsign"), plane.get("registration"), plane.get("type_code"),
             plane.get("description"), plane.get("airline"), plane.get("route"),
             plane.get("alt_ft"), plane.get("gs_kt"), plane.get("track_deg"),
             plane.get("lat"), plane.get("lon"), plane.get("dist_nm"),
             plane.get("bearing_deg"), plane.get("elevation_deg")),
        )


def recently_alerted(hex_code, cooldown_min):
    """True if we already pushed about this airframe inside the cooldown window."""
    cutoff = (datetime.now() - timedelta(minutes=cooldown_min)).isoformat(timespec="seconds")
    with connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM alerts WHERE hex = ? AND alerted_at > ? LIMIT 1",
            (hex_code, cutoff)).fetchone()
    return row is not None


def mark_alerted(hex_code):
    with connect() as conn:
        conn.execute("INSERT INTO alerts (hex, alerted_at) VALUES (?, ?)",
                     (hex_code, datetime.now().isoformat(timespec="seconds")))


def cached_route(callsign, max_age_hours=12):
    cutoff = (datetime.now() - timedelta(hours=max_age_hours)).isoformat(timespec="seconds")
    # The cache is an optimisation, not a dependency. On a read-only or ephemeral
    # filesystem a failure here should read as a miss, not take the request down.
    try:
        with connect() as conn:
            row = conn.execute(
                "SELECT route FROM route_cache WHERE callsign = ? AND fetched_at > ?",
                (callsign, cutoff)).fetchone()
    except sqlite3.Error:
        return None
    return row["route"] if row else None


def cache_route(callsign, route):
    try:
        _cache_route(callsign, route)
    except sqlite3.Error:
        pass          # losing a cache write costs one extra lookup, nothing more


def _cache_route(callsign, route):
    with connect() as conn:
        conn.execute(
            """INSERT INTO route_cache (callsign, route, fetched_at) VALUES (?,?,?)
               ON CONFLICT(callsign) DO UPDATE SET route=excluded.route,
                                                   fetched_at=excluded.fetched_at""",
            (callsign, route, datetime.now().isoformat(timespec="seconds")))
