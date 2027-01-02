"""Phase 7 follow-up: consent for the health log, and plain-language control of it.

Health logging stays OFF by default and is never started silently. To be a companion rather than a command line,
Baymaxz watches for a physical complaint repeated across days and, at a safe moment, asks ONE warm permission
question. The person may answer in plain words, or turn logging on or off in plain words, with no slash commands.

Two rules shape this module:

- Privacy. The only thing kept while logging is off is a short list of *calendar dates* on which a physical
  complaint was made (at most the last seven). No body parts, no scores, no symptom text, no mood. The dates, the
  consent state and the cooldown date live in their own small file in local app data, never in the health CSVs and
  never in the repository, and are never put in a Gemini prompt.
- Determinism. Whether logging turns on or off is decided here, by pattern matching that is unit-tested, never by
  Gemini's phrasing. When intent is unclear, nothing changes (the project's standing lesson: code guarantees state).
"""

import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from baymaxz.local_safety_check import normalise
from baymaxz.settings import PROJECT_FOLDER

STATES = ("unasked", "granted", "not_now", "never_ask")
COOLDOWN_DAYS = 14  # after "not now", the one-time prompt stays quiet this many days
MAX_DAYS = 7        # the temporary date tracker never holds more than a week
PROMPT_AFTER_DISTINCT_DAYS = 2  # ask only once a complaint has spanned at least this many separate days


# --- the one-time question and the short confirmations, all written locally (never by Gemini) ---

CONSENT_PROMPT = (
    "You've mentioned something physical a few times this week. Would you like me to keep a small, private health "
    "log for you on this computer, so I can notice patterns over a few days? It stays on this machine, is never sent "
    "to Gemini, and you can see or delete it anytime.")
GRANTED_REPLY = (
    "Okay, I've turned on your private health log. It stays on this computer and is never sent to Gemini. "
    "Say /health to see it, or just tell me to stop health logging whenever you like.")
NOT_NOW_REPLY = (
    "That's completely fine — I won't keep a log. If you ever change your mind, just tell me to start health logging.")
NEVER_REPLY = (
    "Understood. I won't bring this up again. You can still start it yourself anytime by telling me to turn on "
    "health logging.")
TURNED_ON_REPLY = (
    "Okay, health logging is on. Pain you mention and the mood you give at a check-in stay on this computer, never "
    "sent to Gemini. Say /health to see it, or tell me to stop health logging to turn it off.")
TURNED_OFF_REPLY = (
    "Okay, I've stopped health logging, so nothing new will be saved. What you've already logged stays on this "
    "computer until you remove it — say \"delete my health data\" or use /health delete if you'd like it gone.")
DELETE_CONFIRM_PROMPT = (
    "Just to be sure: do you want me to permanently erase your whole health log on this computer? "
    "Say \"yes, delete it\" and it's gone for good.")
DELETE_CANCELLED_REPLY = "Okay, I've left your health log as it is. Nothing was deleted."


def health_notes_phrase(health_memories: int) -> str:
    """"N health note(s)", for naming health notes saved in the general memory. Empty when there are none."""
    if health_memories <= 0:
        return ""
    return f"{health_memories} health note{'' if health_memories == 1 else 's'}"


def delete_confirm_prompt(health_memories: int = 0) -> str:
    """The confirmation question for erasing health, naming any health notes in general memory. One question mark."""
    phrase = health_notes_phrase(health_memories)
    if not phrase:
        return DELETE_CONFIRM_PROMPT
    return (f"Just to be sure: do you want me to permanently erase your whole health log on this computer, "
            f"along with {phrase} saved in your general memory? Say \"yes, delete it\" and it's all gone for good.")


def consent_status_line(state: str, logging_on: bool) -> str:
    """One short, factual line for the /health view, so the consent state is visible, not hidden."""
    if logging_on:
        return "Health logging is on. Tell me to stop health logging, or use /health off, to turn it off."
    if state == "granted":
        return "Health logging is off (you had turned it on before). Tell me to start health logging to resume."
    if state == "not_now":
        return "Health logging is off. You asked me not to bring it up for now, so I won't."
    if state == "never_ask":
        return "Health logging is off. You asked me not to bring it up. You can still start it with /health on."
    return "Health logging is off. I'll only offer to start one if something physical comes up across a few days."


# --- deterministic matchers. All work on normalise()d text (lowercased, apostrophes dropped, common fixes) ---

# A leading courtesy, stripped so the command patterns can anchor at the real start of the request.
_POLITE_LEAD = re.compile(
    r"^(?:(?:hey|hi|ok|okay|so|and|well|baymaxz|please|can you|could you|would you|will you|"
    r"i want you to|i need you to|id like you to|i would like you to),?\s+)+")
# Signals that the message is a question or a musing, not a command. If present, change nothing.
_HEDGE = re.compile(
    r"\b(?:should i|shall i|can i|could i|do i|did i|would it|is it|is health|are you|maybe|might|perhaps|"
    r"i wonder|wondering|thinking about|thinking of|not sure|i guess|i suppose|if i)\b")

_ON = re.compile(
    r"^(?:please )?(?:start|turn on|switch on|begin|enable)\b[\w ]*\bhealth (?:logging|log|tracking)\b"
    r"|^(?:please )?(?:start|begin) tracking (?:my )?(?:health|pain|symptoms?)\b"
    r"|^(?:please )?track(?:ing)? my (?:health|pain|symptoms?)\b"
    r"|^(?:please )?log my health\b")
_OFF = re.compile(
    r"^(?:please )?(?:stop|turn off|switch off|pause|disable)\b[\w ]*\bhealth (?:logging|log|tracking)\b"
    r"|^(?:please )?(?:stop|pause) tracking (?:my )?(?:health|pain|symptoms?)\b")
_NEVER = re.compile(
    r"^(?:please )?(?:never ask|stop asking|dont ask)\b[\w ]*\bhealth (?:logging|log|tracking)\b"
    r"|^(?:please )?(?:never ask|stop asking|dont ask) me about (?:the )?health (?:logging|log)\b")
_DELETE = re.compile(
    r"^(?:please )?(?:delete|erase|wipe|clear|remove) (?:my |the |all (?:my |of my )?)?health "
    r"(?:data|log|logs|records?|entries|entry|history)\b")


def control_intent(message: str) -> str | None:
    """An explicit, plain-language command to control logging: "on", "off", "never", "delete", or None.

    These work at any time, with or without a pending prompt. Anything musing or interrogative returns None, so a
    stray "should I log this?" never flips a switch."""
    text = _POLITE_LEAD.sub("", normalise(message))
    if not text or _HEDGE.search(text):
        return None
    if _NEVER.search(text):  # checked before OFF, because "stop asking ... health logging" also contains "stop"
        return "never"
    if _DELETE.search(text):
        return "delete"
    if _OFF.search(text):
        return "off"
    if _ON.search(text):
        return "on"
    return None


_YES = re.compile(
    r"^(?:yes|yeah|yep|yup|sure|ok|okay|alright|fine|please|please do|do it|go ahead|go for it|sounds good|"
    r"yes please|lets do it|that would be (?:good|nice|great|helpful)|id like that|i would like that)\b")
_NO = re.compile(
    r"^(?:no|nope|nah|not now|no thanks|no thank you|not right now|not today|not yet|maybe later|later|"
    r"id rather not|rather not|dont)\b")
_NEVER_ANSWER = re.compile(r"\b(?:never ask|dont ask(?: me)?(?: again| about (?:this|that|it))?|stop asking)\b")


def consent_answer(message: str) -> str:
    """Classify the reply to a pending consent question: "yes", "no", "never", or "other" (a topic change)."""
    text = normalise(message)
    if _NEVER_ANSWER.search(text):
        return "never"
    if _YES.match(text):
        return "yes"
    if _NO.match(text):
        return "no"
    return "other"


_CONFIRMS_DELETE = re.compile(
    r"^(?:yes|yeah|yep|yup|yes delete|yes please|delete it|delete them|erase it|wipe it|do it|go ahead|confirm|"
    r"im sure|i am sure)\b")
_CANCELS = re.compile(r"\b(?:no|dont|do not|cancel|stop|nevermind|never mind|changed my mind|keep it)\b")


def confirms_delete(message: str) -> bool:
    """True only on a clear confirmation of deletion, so nothing is erased on an unclear reply."""
    text = normalise(message)
    return bool(_CONFIRMS_DELETE.match(text)) and not _CANCELS.search(text)


# --- the consent state, dates and cooldown: their own small file, outside the repo and out of the health CSVs ---

def consent_path() -> Path:
    folder = os.getenv("LOCALAPPDATA")
    base = Path(folder) if folder else Path.home() / ".local" / "share"
    return base / "BAYMAXZ" / "baymaxz_health_consent.json"


def _parse(day: str) -> date | None:
    try:
        return date.fromisoformat(day)
    except (TypeError, ValueError):
        return None


class ConsentStore:
    """Holds the consent state, the cooldown date and the date-only complaint tracker. Safe when the file is absent.

    Every change is written immediately. Reads and writes swallow file errors rather than crash the conversation.
    """

    def __init__(self, path: Path | str | None = None, now=lambda: datetime.now(timezone.utc)):
        self._path = consent_path() if path is None else Path(path)
        if str(self._path) != ":memory:" and self._path.resolve().is_relative_to(PROJECT_FOLDER):
            raise ValueError("Consent data must stay outside the project folder, because the repository is public.")
        self._now = now
        self._data = self._load()

    def _today(self) -> date:
        return self._now().astimezone().date()

    def _load(self) -> dict:
        try:
            with open(self._path, encoding="utf-8") as handle:
                raw = json.load(handle)
            if not isinstance(raw, dict):
                raise ValueError
        except (OSError, ValueError):
            raw = {}
        state = raw.get("state")
        days = raw.get("symptom_days", [])
        return {
            "state": state if state in STATES else "unasked",
            "not_now_until": raw.get("not_now_until") if isinstance(raw.get("not_now_until"), str) else None,
            "symptom_days": [day for day in days if isinstance(day, str) and _parse(day)][-MAX_DAYS:],
        }

    def _save(self) -> None:
        if str(self._path) == ":memory:":
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".json.tmp")
            with open(temporary, "w", encoding="utf-8") as handle:
                json.dump(self._data, handle)
            os.replace(temporary, self._path)
        except OSError:
            pass  # a companion that cannot write its consent file should still be able to talk

    @property
    def state(self) -> str:
        return self._data["state"]

    def record_complaint_day(self) -> None:
        """Note that a physical complaint was made today. Date only. Same-day repeats count once; old dates drop off."""
        if self._data["state"] in ("granted", "never_ask"):
            return  # nothing to detect: logging is consented, or the person asked us not to ask
        cutoff = self._today() - timedelta(days=MAX_DAYS - 1)
        days = {day for day in self._data["symptom_days"] if (parsed := _parse(day)) and parsed >= cutoff}
        days.add(self._today().isoformat())
        self._data["symptom_days"] = sorted(days)[-MAX_DAYS:]
        self._save()

    def distinct_recent_days(self) -> int:
        cutoff = self._today() - timedelta(days=MAX_DAYS - 1)
        return len({day for day in self._data["symptom_days"] if (parsed := _parse(day)) and parsed >= cutoff})

    def may_prompt(self) -> bool:
        """True only when a prompt is allowed by the state AND a complaint has spanned enough separate days."""
        state = self._data["state"]
        if state == "unasked":
            eligible = True
        elif state == "not_now":
            until = _parse(self._data.get("not_now_until") or "")
            eligible = until is not None and self._today() >= until
        else:
            eligible = False
        return eligible and self.distinct_recent_days() >= PROMPT_AFTER_DISTINCT_DAYS

    def grant(self) -> None:
        self._set("granted", clear_until=True)

    def never_ask(self) -> None:
        self._set("never_ask", clear_until=True)

    def decline_for_now(self) -> None:
        until = (self._today() + timedelta(days=COOLDOWN_DAYS)).isoformat()
        self._data.update(state="not_now", not_now_until=until, symptom_days=[])
        self._save()

    def note_logging_off(self) -> None:
        """Logging was turned off explicitly. Clear the tracker; keep 'granted' so we never nag someone who opted in."""
        if self._data["state"] == "granted":
            self._data["symptom_days"] = []
            self._save()
        else:
            self.decline_for_now()

    def clear_complaint_days(self) -> None:
        if self._data["symptom_days"]:
            self._data["symptom_days"] = []
            self._save()

    def _set(self, state: str, clear_until: bool) -> None:
        self._data.update(state=state, symptom_days=[])
        if clear_until:
            self._data["not_now_until"] = None
        self._save()
