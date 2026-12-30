"""Baymaxz's small library of reviewed knowledge notes, searched on this computer.

These are short notes written from abstracts and passages that were actually read. They are
not whole books. docs/KNOWLEDGE_ARCHITECTURE.md explains how the library can grow.
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

MOST_NOTES_PER_REPLY = 4


@dataclass(frozen=True)
class KnowledgeNote:
    id: str
    topic: str
    cues: tuple[str, ...]  # words and phrases in a message that make this note relevant
    says: str
    use: str
    evidence: str
    people: tuple[str, ...]
    source: str
    url: str
    limits: str = ""
    book: str = ""


@cache
def all_notes() -> tuple[KnowledgeNote, ...]:
    raw_notes = json.loads((Path(__file__).parent / "notes.json").read_text(encoding="utf-8"))
    return tuple(KnowledgeNote(**{**raw, "cues": tuple(raw["cues"]), "people": tuple(raw["people"])}) for raw in raw_notes)


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", re.sub(r"['\u2019]", "", text.lower()))


def find_notes(latest_message: str, earlier_messages: str = "", limit: int = MOST_NOTES_PER_REPLY) -> list[KnowledgeNote]:
    """Return the most relevant notes. The latest message counts more, and so do longer cues."""
    latest, earlier = _plain(latest_message), _plain(earlier_messages)
    scored = []
    for position, note in enumerate(all_notes()):
        score = 0.0
        for cue in note.cues:
            pattern = rf"\b{re.escape(cue)}\b"
            weight = 1 + 0.5 * cue.count(" ")
            if re.search(pattern, latest):
                score += 2 * weight
            elif re.search(pattern, earlier):
                score += weight
        if score >= 2:
            scored.append((-score, position, note))
    return [note for _, _, note in sorted(scored, key=lambda item: item[:2])[:limit]]


def notes_for_prompt(notes: list[KnowledgeNote]) -> str:
    parts = []
    for note in notes:
        lines = [f"[{note.topic}] {note.says}", f"Can help: {note.use}", f"How sure: {note.evidence}."]
        if note.limits:
            lines.append(f"Careful: {note.limits}")
        if note.book:
            lines.append(f"Related book, which you have not read: {note.book}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def names_in(notes: list[KnowledgeNote]) -> set[str]:
    """Names Baymaxz may credit in this reply."""
    names = {person for note in notes for person in note.people}
    for note in notes:
        names.update(re.findall(r"[A-Z][a-z]+ [A-Z][\w-]+", note.book.split(", by ")[-1]) if note.book else [])
    return names
