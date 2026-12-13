"""Minimal watch state for a single bot process."""

import fcntl
import json
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from forecast import HOUR

WATCH_LENGTH = 12 * HOUR
CHECK_INTERVAL = 30 * 60
APPROACHING = 3 * HOUR
MATERIAL_CHANGE = HOUR
MAX_BASELINE_AGE = 90 * 60


@dataclass
class Watch:
    chat: int
    lat: float
    lon: float
    expires: int
    observed: int | None = None
    periods: list | None = None
    alerted: int | None = None
    alert_start: int | None = None
    language: str = "en"

    def update(self, periods, now):
        """Advance the baseline and return whether this change merits an alert."""
        approaching = bool(periods) and periods[0][0] < now + APPROACHING
        fresh = self.observed is not None and 0 <= now - self.observed <= MAX_BASELINE_AGE
        outside_cooldown = self.alerted is None or now - self.alerted >= HOUR
        alert = False
        if approaching and fresh and outside_cooldown:
            start, end = periods[0]
            # An ongoing hour is still the same forecast hour on the next poll.
            remaining = [(old_start, old_end) for old_start, old_end in self.periods
                         if old_end > now]
            overlaps = [(old_start, old_end) for old_start, old_end in remaining
                        if old_start < end and start < old_end]
            if overlaps:
                alert = start <= min(old_start for old_start, _ in overlaps) - MATERIAL_CHANGE
            else:
                alert = not remaining or start <= remaining[0][0] - MATERIAL_CHANGE
        self.observed = now
        # Keep enough prior coverage to compare the next near-term window,
        # even if one or two polls fail.
        self.periods = [pair for pair in periods if pair[0] < now + APPROACHING + MAX_BASELINE_AGE]
        alert = alert and periods[0][0] != self.alert_start
        if alert:
            self.alerted = now
            self.alert_start = periods[0][0]
        return alert


class WatchStore:
    def __init__(self, path):
        self.lock_fd = None
        if path != ":memory:":
            path = Path(path)
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if path.parent.stat().st_mode & 0o077 or path.is_symlink():
                raise ValueError("Use a private directory and a regular database file")
            fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            try:
                if not path.is_file() or os.fstat(fd).st_mode & 0o077:
                    raise ValueError("Use a private database file")
                # The Telegram polling loop serializes a stop with alert sends.
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BaseException:
                os.close(fd)
                raise
            self.lock_fd = fd
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA secure_delete = ON")
        self.db.execute("PRAGMA journal_mode = MEMORY")
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS watches (
                chat INTEGER PRIMARY KEY, lat REAL NOT NULL, lon REAL NOT NULL,
                expires INTEGER NOT NULL, observed INTEGER, periods TEXT, alerted INTEGER,
                alert_start INTEGER, language TEXT NOT NULL DEFAULT 'en'
            )
        """)
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(watches)")}
        if "language" not in columns:
            self.db.execute("ALTER TABLE watches ADD COLUMN language TEXT NOT NULL DEFAULT 'en'")

    def get(self, chat, now):
        row = self.db.execute("""
            SELECT chat, lat, lon, expires, observed, periods, alerted, alert_start, language
            FROM watches WHERE chat = ?
        """, (chat,)).fetchone()
        if row is None:
            return None
        chat, lat, lon, expires, observed, periods, alerted, alert_start, language = row
        try:
            valid = (-90 <= lat <= 90 and -180 <= lon <= 180
                     and lat == round(lat, 2) and lon == round(lon, 2)
                     and language in ("en", "ru")
                     and type(expires) is int and now < expires <= now + WATCH_LENGTH
                     and ((alerted is None and alert_start is None)
                          or (type(alerted) is int and alerted <= now and type(alert_start) is int))
                     and (observed is None or type(observed) is int and observed <= now))
            baseline = None if periods is None else json.loads(periods)
            if observed is None:
                valid = valid and baseline is None
            else:
                valid = valid and isinstance(baseline, list) and all(
                    isinstance(pair, list) and len(pair) == 2
                    and all(type(t) is int for t in pair) and pair[0] < pair[1]
                    for pair in baseline
                )
        except (ValueError, TypeError):
            valid = False
        if not valid:
            self.remove(chat)
            return None
        return Watch(chat, lat, lon, expires, observed, baseline, alerted, alert_start, language)

    def save(self, watch):
        periods = None if watch.periods is None else json.dumps(watch.periods, separators=(",", ":"))
        with self.db:
            self.db.execute("""
                INSERT INTO watches (
                    chat, lat, lon, expires, observed, periods, alerted, alert_start, language
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(chat) DO UPDATE SET
                    lat = excluded.lat, lon = excluded.lon, expires = excluded.expires,
                    observed = excluded.observed, periods = excluded.periods,
                    alerted = excluded.alerted, alert_start = excluded.alert_start,
                    language = excluded.language
            """, (watch.chat, watch.lat, watch.lon, watch.expires,
                   watch.observed, periods, watch.alerted, watch.alert_start, watch.language))

    def remove(self, chat):
        with self.db:
            self.db.execute("DELETE FROM watches WHERE chat = ?", (chat,))

    def purge(self, now):
        with self.db:
            self.db.execute("DELETE FROM watches WHERE expires <= ?", (now,))

    def active_ids(self, now):
        self.purge(now)
        return [row[0] for row in self.db.execute("SELECT chat FROM watches")]

    def close(self):
        self.db.close()
        if self.lock_fd is not None:
            os.close(self.lock_fd)
