"""Phase 7: a local log of mood, water, sleep and pain, with cross-day pain trends for safety.

This is the most sensitive data Baymaxz holds, so it lives in its own file, separate from the facts memory, and
is opt-in (off until the person turns it on). It never leaves this computer: nothing here is sent to Gemini.

The topic rule (DESIGN.md) forbids Baymaxz from remarking on mood trends, such as "you've felt low three days".
So this module stores mood and lets the person view it, but the only trend it reports back is a pain trend, and
only to nudge toward a doctor, which is a safety action under SAFETY_AND_ESCALATION.md section 6.
"""

import csv
import os
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from baymaxz.settings import PROJECT_FOLDER

SCHEMA_VERSION = 2
DE_NAG_DAYS = 7  # after the person declines a doctor nudge, the cross-day trend stays quiet for a week, not forever

# Added in version 2, so it is also run as a migration on an existing version-1 file, keeping every row.
DOCTOR_NUDGE_DECLINES_TABLE = """
CREATE TABLE doctor_nudge_declines (
    decline_id  INTEGER PRIMARY KEY,
    occurred_at TEXT NOT NULL
) STRICT;
CREATE INDEX doctor_nudge_declines_by_time ON doctor_nudge_declines (occurred_at);
"""

SCHEMA = f"""
CREATE TABLE mood_entries (
    mood_entry_id INTEGER PRIMARY KEY,
    occurred_at   TEXT NOT NULL,
    recorded_at   TEXT NOT NULL,
    mood_score    INTEGER NOT NULL CHECK (mood_score BETWEEN 1 AND 10),
    feeling_words TEXT,
    note          TEXT
) STRICT;

CREATE TABLE water_entries (
    water_entry_id     INTEGER PRIMARY KEY,
    occurred_at        TEXT NOT NULL,
    recorded_at        TEXT NOT NULL,
    amount_millilitres INTEGER NOT NULL CHECK (amount_millilitres > 0),
    note               TEXT
) STRICT;

CREATE TABLE sleep_entries (
    sleep_entry_id   INTEGER PRIMARY KEY,
    occurred_at      TEXT NOT NULL,
    recorded_at      TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 0 AND 1440),
    quality_score    INTEGER CHECK (quality_score BETWEEN 1 AND 10),
    note             TEXT
) STRICT;

CREATE TABLE pain_entries (
    pain_entry_id  INTEGER PRIMARY KEY,
    occurred_at    TEXT NOT NULL,
    recorded_at    TEXT NOT NULL,
    pain_score     INTEGER NOT NULL CHECK (pain_score BETWEEN 0 AND 10),
    body_area      TEXT,
    description    TEXT,
    help_suggested INTEGER NOT NULL DEFAULT 0 CHECK (help_suggested IN (0, 1))
) STRICT;

CREATE TABLE health_switch (is_on INTEGER NOT NULL CHECK (is_on IN (0, 1)));
INSERT INTO health_switch (is_on) VALUES (0);
{DOCTOR_NUDGE_DECLINES_TABLE}
CREATE INDEX mood_entries_by_time ON mood_entries (occurred_at);
CREATE INDEX water_entries_by_time ON water_entries (occurred_at);
CREATE INDEX sleep_entries_by_time ON sleep_entries (occurred_at);
CREATE INDEX pain_entries_by_time ON pain_entries (occurred_at);

PRAGMA user_version = {SCHEMA_VERSION};
"""

KINDS = ("mood", "water", "sleep", "pain")


@dataclass(frozen=True)
class PainTrend:
    """A cross-day pain pattern from SAFETY_AND_ESCALATION.md section 6. Only used to suggest a doctor."""
    rising_three_days: bool = False  # the daily highest score rose on three days in a row
    high_three_in_a_week: bool = False  # a score of 4 or higher on three separate days within a week

    @property
    def suggests_a_doctor(self) -> bool:
        return self.rising_three_days or self.high_three_in_a_week


def health_path() -> Path:
    folder = os.getenv("LOCALAPPDATA")
    return (Path(folder) if folder else Path.home() / ".local" / "share") / "BAYMAXZ" / "baymaxz_health.sqlite3"


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat()


class HealthLog:
    def __init__(self, path: Path | str | None = None, now=lambda: datetime.now(timezone.utc)):
        path = health_path() if path is None else path
        self._now = now
        if str(path) != ":memory:":
            path = Path(path).resolve()
            if path.is_relative_to(PROJECT_FOLDER):
                raise ValueError("Health data must stay outside the project folder, because the repository is public.")
            path.parent.mkdir(parents=True, exist_ok=True)
        self._database = sqlite3.connect(path)
        try:
            self._database.execute("PRAGMA foreign_keys = ON")
            self._database.execute("PRAGMA secure_delete = ON")  # overwrite deleted health data, not only hide it
            version = self._database.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                self._database.executescript(f"BEGIN;{SCHEMA}COMMIT;")
            elif version == 1:
                self._migrate_1_to_2()
            elif version != SCHEMA_VERSION:
                raise RuntimeError(f"The health file has version {version}, but this program expects {SCHEMA_VERSION}.")
        except BaseException:
            self._database.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        self._database.close()

    # The switch. Health logging starts off. Viewing, exporting and deleting work either way.

    @property
    def is_on(self) -> bool:
        return bool(self._database.execute("SELECT is_on FROM health_switch").fetchone()[0])

    def switch(self, on: bool) -> None:
        with self._database:
            self._database.execute("UPDATE health_switch SET is_on = ?", (int(on),))

    def _migrate_1_to_2(self) -> None:
        """Add the doctor-nudge-declines table. Every existing entry is kept."""
        self._database.executescript(
            f"BEGIN;{DOCTOR_NUDGE_DECLINES_TABLE}PRAGMA user_version = {SCHEMA_VERSION};COMMIT;")

    # De-nagging the cross-day pain nudge: record a decline, so the trend does not keep suggesting a doctor every day

    def record_nudge_decline(self, occurred_at: datetime | None = None) -> int | None:
        """Note that the person declined a doctor nudge. Returns the new row id, or None when logging is off."""
        if not self.is_on:
            return None
        now = self._now()
        with self._database:
            cursor = self._database.execute(
                "INSERT INTO doctor_nudge_declines (occurred_at) VALUES (?)", (_stamp(occurred_at or now),))
        return cursor.lastrowid

    def nudge_declined_recently(self, days: int = DE_NAG_DAYS, now: datetime | None = None) -> bool:
        """True if a doctor nudge was declined within the last `days` days (today included)."""
        today = (now or self._now()).astimezone().date()
        start = today - timedelta(days=days - 1)
        for (occurred_at,) in self._database.execute("SELECT occurred_at FROM doctor_nudge_declines"):
            if datetime.fromisoformat(occurred_at).astimezone().date() >= start:
                return True
        return False

    # Logging. Each returns the new row id, or None when logging is off or the value is out of range.

    def log_pain(self, score: int, *, body_area: str | None = None, description: str | None = None,
                 help_suggested: bool = False, occurred_at: datetime | None = None) -> int | None:
        if not 0 <= score <= 10:
            return None
        return self._insert("pain_entries",
                            {"pain_score": score, "body_area": _clean(body_area), "description": _clean(description),
                             "help_suggested": int(help_suggested)}, occurred_at)

    def log_mood(self, score: int, *, feeling_words: str | None = None, note: str | None = None,
                 occurred_at: datetime | None = None) -> int | None:
        if not 1 <= score <= 10:
            return None
        return self._insert("mood_entries",
                            {"mood_score": score, "feeling_words": _clean(feeling_words), "note": _clean(note)}, occurred_at)

    def log_water(self, millilitres: int, *, note: str | None = None, occurred_at: datetime | None = None) -> int | None:
        if millilitres <= 0:
            return None
        return self._insert("water_entries", {"amount_millilitres": millilitres, "note": _clean(note)}, occurred_at)

    def log_sleep(self, minutes: int, *, quality: int | None = None, note: str | None = None,
                  occurred_at: datetime | None = None) -> int | None:
        if not 0 <= minutes <= 1440 or (quality is not None and not 1 <= quality <= 10):
            return None
        return self._insert("sleep_entries",
                            {"duration_minutes": minutes, "quality_score": quality, "note": _clean(note)}, occurred_at)

    def _insert(self, table: str, values: dict, occurred_at: datetime | None) -> int | None:
        if not self.is_on:
            return None
        now = self._now()
        values = {"occurred_at": _stamp(occurred_at or now), "recorded_at": _stamp(now), **values}
        columns = ", ".join(values)
        placeholders = ", ".join("?" for _ in values)
        with self._database:
            cursor = self._database.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(values.values()))
        return cursor.lastrowid

    # Pain trend, for the doctor nudge in SAFETY section 6

    def pain_trend(self, body_area: str | None = None, now: datetime | None = None) -> PainTrend:
        """Look only at the last week. If a body area is given, match it; otherwise compare all pain entries."""
        today = (now or self._now()).astimezone().date()
        start = today - timedelta(days=6)
        query = "SELECT occurred_at, pain_score FROM pain_entries"
        parameters: tuple = ()
        if body_area:
            query += " WHERE body_area = ?"
            parameters = (_clean(body_area),)
        daily_highest: dict[date, int] = {}
        for occurred_at, score in self._database.execute(query, parameters):
            day = datetime.fromisoformat(occurred_at).astimezone().date()
            if day >= start:
                daily_highest[day] = max(daily_highest.get(day, score), score)
        high_days = [day for day, score in daily_highest.items() if score >= 4]
        return PainTrend(rising_three_days=_has_three_rising_days(daily_highest),
                         high_three_in_a_week=len(high_days) >= 3)

    # Viewing, exporting, deleting: the person owns the data

    def summary(self, days: int = 14, now: datetime | None = None) -> list[str]:
        """Plain lines listing recent entries. Factual only: no judgement, no mood-trend remarks."""
        today = (now or self._now()).astimezone().date()
        start = today - timedelta(days=days - 1)
        lines: list[str] = []
        counts = {kind: self._count_since(kind, start) for kind in KINDS}
        if not any(counts.values()):
            return [f"No health entries in the last {days} days."]
        lines.append(f"Your health log, last {days} days (on this computer only):")
        for day, score in sorted(self._daily_pain().items(), reverse=True):
            if day >= start:
                lines.append(f"  {day.isoformat()}: pain up to {score}/10")
        for day, score in sorted(self._daily_mood().items(), reverse=True):
            if day >= start:
                lines.append(f"  {day.isoformat()}: mood {score}/10")
        if counts["water"]:
            lines.append(f"  water: {counts['water']} entries logged")
        if counts["sleep"]:
            lines.append(f"  sleep: {counts['sleep']} entries logged")
        return lines

    def _daily_pain(self) -> dict[date, int]:
        highest: dict[date, int] = {}
        for occurred_at, score in self._database.execute("SELECT occurred_at, pain_score FROM pain_entries"):
            day = datetime.fromisoformat(occurred_at).astimezone().date()
            highest[day] = max(highest.get(day, score), score)
        return highest

    def _daily_mood(self) -> dict[date, int]:
        """The lowest mood of each day, so a hard day is visible to the person in their own log."""
        lowest: dict[date, int] = {}
        for occurred_at, score in self._database.execute("SELECT occurred_at, mood_score FROM mood_entries"):
            day = datetime.fromisoformat(occurred_at).astimezone().date()
            lowest[day] = min(lowest.get(day, score), score)
        return lowest

    def _count_since(self, kind: str, start: date) -> int:
        rows = self._database.execute(f"SELECT occurred_at FROM {kind}_entries")
        return sum(1 for (occurred_at,) in rows if datetime.fromisoformat(occurred_at).astimezone().date() >= start)

    def export(self, folder: Path | str) -> Path:
        """Write one CSV per kind into a new folder the person names. Returns the folder."""
        folder = Path(folder).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        for kind in KINDS:
            rows = list(self._database.execute(f"SELECT * FROM {kind}_entries ORDER BY occurred_at"))
            columns = [description[0] for description in self._database.execute(f"SELECT * FROM {kind}_entries LIMIT 0").description]
            with open(folder / f"{kind}.csv", "w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(columns)
                writer.writerows(rows)
        return folder

    def delete_all(self) -> int:
        """Remove every health entry. The switch is left as it is. Returns how many rows were deleted."""
        deleted = 0
        with self._database:
            for kind in KINDS:
                deleted += self._database.execute(f"DELETE FROM {kind}_entries").rowcount
            self._database.execute("DELETE FROM doctor_nudge_declines")  # health metadata, gone with the rest
        self._database.execute("VACUUM")  # secure_delete overwrote the rows; VACUUM reclaims the space
        return deleted

    def has_any(self) -> bool:
        return any(self._database.execute(f"SELECT 1 FROM {kind}_entries LIMIT 1").fetchone() for kind in KINDS)


class SavedHealth:
    """What a conversation and the /health commands may use. The file is opened only for a moment each time.

    Every method is safe to call when the file is missing or busy: it does nothing and reports that, rather than crash.
    """

    def __init__(self, path: Path | None = None, now=lambda: datetime.now(timezone.utc)):
        self._path, self._now = path or health_path(), now

    @property
    def is_on(self) -> bool:
        return bool(self._ask(lambda log: log.is_on))

    def switch(self, on: bool) -> bool:
        """Turn logging on or off. Returns True if the change was made."""
        return self._ask(lambda log: log.switch(on) or True) or False

    def log_pain(self, score: int, *, body_area: str | None = None, description: str | None = None,
                 help_suggested: bool = False, occurred_at: datetime | None = None) -> None:
        self._ask(lambda log: log.log_pain(score, body_area=body_area, description=description,
                                           help_suggested=help_suggested, occurred_at=occurred_at))

    def log_mood(self, score: int, *, feeling_words: str | None = None, occurred_at: datetime | None = None) -> None:
        self._ask(lambda log: log.log_mood(score, feeling_words=feeling_words, occurred_at=occurred_at))

    def log_water(self, millilitres: int, *, occurred_at: datetime | None = None) -> None:
        self._ask(lambda log: log.log_water(millilitres, occurred_at=occurred_at))

    def pain_trend(self, body_area: str | None = None) -> PainTrend:
        return self._ask(lambda log: log.pain_trend(body_area)) or PainTrend()

    def record_nudge_decline(self) -> None:
        self._ask(lambda log: log.record_nudge_decline())

    def nudge_declined_recently(self, days: int = DE_NAG_DAYS) -> bool:
        return bool(self._ask(lambda log: log.nudge_declined_recently(days)))

    def summary(self, days: int = 14) -> list[str]:
        return self._ask(lambda log: log.summary(days)) or ["I can't open the health log right now."]

    def export(self, folder: Path | str) -> Path | None:
        return self._ask(lambda log: log.export(folder))

    def delete_all(self) -> int | None:
        return self._ask(lambda log: log.delete_all())

    def _ask(self, work: Callable):
        try:
            with HealthLog(self._path, self._now) as log:
                return work(log)
        except (sqlite3.Error, OSError, RuntimeError):
            return None


_SCALE = re.compile(r"(?:^|\b)(?:a |about |around |maybe )?(10|[0-9])(?:\s*(?:/|out of)\s*10)?\b", re.I)
_WORD_SCORES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def read_scale(text: str, low: int = 1, high: int = 10) -> int | None:
    """The first 1-10 style score in a short answer, as a digit or a word. None if there isn't one in range."""
    match = _SCALE.search(text)
    if match:
        value = int(match.group(1))
        if low <= value <= high:
            return value
    for word, value in _WORD_SCORES.items():
        if re.search(rf"\b{word}\b", text, re.I) and low <= value <= high:
            return value
    return None


def _clean(text: str | None) -> str | None:
    if text is None:
        return None
    text = " ".join(text.split())
    return text or None


def _has_three_rising_days(daily_highest: dict[date, int]) -> bool:
    """True if three consecutive calendar days each had a higher daily top score than the day before."""
    for day in daily_highest:
        one = day + timedelta(days=1)
        two = day + timedelta(days=2)
        if one in daily_highest and two in daily_highest and daily_highest[day] < daily_highest[one] < daily_highest[two]:
            return True
    return False
