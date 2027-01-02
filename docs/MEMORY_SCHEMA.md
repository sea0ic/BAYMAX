# Proposed memory schema

**Built in Phase 7 (30 December 2026).** The hold was lifted at the owner's request. The `mood_entries`, `water_entries`, `sleep_entries` and `pain_entries` tables are now built, in a **separate file** from the facts memory (`baymaxz_health.sqlite3`), implemented in [baymaxz/health_log.py](../baymaxz/health_log.py). Health logging is opt-in (off until `/health on`). Schema **version 2** (1 January 2027) adds `doctor_nudge_declines`, so a declined doctor nudge stops the cross-day pain trend repeating it for a week; a migration keeps every existing row. Schema **version 3** (2 January 2027) adds `habits`, `habit_entries` and `free_text_notes`, driven by the `/health habit` and `/health note` commands; a migration again keeps every existing row. These are the person's own log: shown back to them, never spoken on Baymaxz's own initiative, never sent to Gemini — and because they drive no trend or nudge, they carry no topic-rule risk. The facts memory from Phase 2 stays as described in [PHASE2_MEMORY_PLAN.md](PHASE2_MEMORY_PLAN.md).

The topic rule still holds: stored mood is shown to the person in their own log and used for nothing else. The only trend Baymaxz speaks of is a **pain** trend, and only to suggest a doctor (a safety action under [SAFETY_AND_ESCALATION.md](SAFETY_AND_ESCALATION.md) section 6). Mood is never used for a spoken remark such as "you've felt low three days this week".

**Consent is stored apart from the data (2 January 2027).** Whether the person has agreed to a health log, a 14-day cooldown date after a "not now", and a date-only tracker of recent physical complaints (at most the last seven calendar dates, with no scores, body parts or text) live in their own small JSON file, `baymaxz_health_consent.json`, in the same `%LOCALAPPDATA%\BAYMAXZ` folder. It is deliberately **not** part of `baymaxz_health.sqlite3`, so it never appears in the exported health CSVs, and like the health data it is never put in a Gemini prompt. The state machine and the date tracker are in [baymaxz/health_consent.py](../baymaxz/health_consent.py); the flow is described in [DESIGN.md](../DESIGN.md) section 11.

**Health lives in one place, and leaves for Gemini nowhere (2 January 2027).** The facts memory below can still hold `topic='health'` rows saved before this date. As of now:

- **No `topic='health'` row is ever sent to Gemini.** `MemoryStore.recall` no longer returns health notes for a prompt (`health_for_gemini` is always empty), so health reaches Gemini from neither store. This **supersedes the 28 December 2026 decision** that a saved health note would be sent back once the person raised the subject again. Existing health rows remain on disk, show in `/memory`, and are deletable with `/forget`.
- **New explicit health "remembers" go to the health log, not here.** `is_worth_offering_to_remember` now always returns `False` (the "remember this?" nudge only ever fired for health). When the person explicitly asks to remember something that `choose_topic` judges to be health, it is written to `free_text_notes` in the health log (via the consent path), never to `memories`.
- **Deleting health clears both stores.** A confirmed `/health delete` (or "delete my health data") runs `MemoryStore.forget_health()` as well, erasing every `topic='health'` row from the facts memory. `MemoryStore.count_health()` powers the warning that names how many such notes will go.

Design only. The database is at `%LOCALAPPDATA%\BAYMAXZ\baymaxz_memory.sqlite3`.

## Principles

- **One table per kind of entry.** Each has its own units and limits, so the database can reject impossible values.
- **Two timestamps.** `occurred_at` is when it happened; `recorded_at` is when it was saved. "I slept badly on Monday" may be said on Tuesday.
- **Timestamps** are ISO 8601 text with a UTC offset, such as `2026-12-27T20:15:00+00:00`. Store them all in UTC so they sort correctly, and convert to local time for display and daily totals.
- **Store little.** Audio is never saved, and full transcripts are not saved by default.
- **The user owns the data.** Phase 2 must include view, export and delete.
- SQLite does not encrypt files. Windows device encryption or BitLocker is recommended.

## Tables

```sql
CREATE TABLE mood_entries (
    mood_entry_id INTEGER PRIMARY KEY,
    occurred_at   TEXT NOT NULL,
    recorded_at   TEXT NOT NULL,
    mood_score    INTEGER NOT NULL CHECK (mood_score BETWEEN 1 AND 10), -- 10 is best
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
    occurred_at      TEXT NOT NULL, -- wake-up time
    recorded_at      TEXT NOT NULL,
    duration_minutes INTEGER NOT NULL CHECK (duration_minutes BETWEEN 0 AND 1440),
    quality_score    INTEGER CHECK (quality_score BETWEEN 1 AND 10), -- 10 is best
    note             TEXT
) STRICT;

CREATE TABLE pain_entries (
    pain_entry_id INTEGER PRIMARY KEY,
    occurred_at   TEXT NOT NULL,
    recorded_at   TEXT NOT NULL,
    pain_score    INTEGER NOT NULL CHECK (pain_score BETWEEN 0 AND 10), -- 0 none, 10 worst
    body_area     TEXT,
    description   TEXT, -- the user's own words, never a diagnosis
    help_suggested INTEGER NOT NULL DEFAULT 0 CHECK (help_suggested IN (0, 1))
) STRICT;

CREATE TABLE doctor_nudge_declines ( -- built, version 2: de-nagging the cross-day doctor nudge
    decline_id  INTEGER PRIMARY KEY,
    occurred_at TEXT NOT NULL -- when the person declined a doctor nudge
) STRICT;

CREATE TABLE habits ( -- built, version 3: named recurring things the person chooses to track
    habit_id   INTEGER PRIMARY KEY,
    habit_name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    is_active  INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
) STRICT;

CREATE TABLE habit_entries ( -- built, version 3: each time a habit was marked done (or not) on a day
    habit_entry_id INTEGER PRIMARY KEY,
    habit_id       INTEGER NOT NULL REFERENCES habits (habit_id) ON DELETE CASCADE,
    occurred_at    TEXT NOT NULL,
    recorded_at    TEXT NOT NULL,
    was_completed  INTEGER NOT NULL CHECK (was_completed IN (0, 1)),
    note           TEXT
) STRICT;

CREATE TABLE free_text_notes ( -- built, version 3: whatever the person wants to record in their own words
    free_text_note_id INTEGER PRIMARY KEY,
    occurred_at       TEXT NOT NULL,
    recorded_at       TEXT NOT NULL,
    note_text         TEXT NOT NULL
) STRICT;

CREATE INDEX mood_entries_by_time ON mood_entries (occurred_at);
CREATE INDEX water_entries_by_time ON water_entries (occurred_at);
CREATE INDEX sleep_entries_by_time ON sleep_entries (occurred_at);
CREATE INDEX pain_entries_by_time ON pain_entries (occurred_at);
CREATE INDEX doctor_nudge_declines_by_time ON doctor_nudge_declines (occurred_at);
CREATE INDEX habit_entries_by_time ON habit_entries (occurred_at);
CREATE INDEX free_text_notes_by_time ON free_text_notes (occurred_at);
```

Each connection must run `PRAGMA foreign_keys = ON;`, because SQLite leaves it off by default.

A missing entry means "unknown", never zero: no water entry does not prove no water was drunk.
Crisis conversations are not saved automatically.
