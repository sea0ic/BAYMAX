"""What Baymaxz remembers between conversations, kept only on this computer.

docs/PHASE2_MEMORY_PLAN.md explains the design. The person can see and delete memories with
baymaxz/memory_commands.py, which also handles "remember this". Replies may use what recall() returns.

The topic rule: Baymaxz never raises health, breakups or bereavement first, and never keeps a
record of a crisis. It is enforced here and in the database, not by asking Gemini to be careful.
"""

import os
import re
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

from baymaxz.local_safety_check import PHYSICAL_WORD, RED_FLAG, SafetyLevel, check_message, normalise
from baymaxz.modes import Mode
from baymaxz.settings import PROJECT_FOLDER

ORDINARY_TOPICS = ("people", "work_or_study", "plans", "preferences", "projects", "other")  # "other" only when the person says a fact is ordinary
# "unsure" is for a fact nobody could place. It is never used in a reply: the person can only see it in their list.
PROTECTED_TOPICS = ("health", "breakup", "bereavement", "unsure")
MOST_FACTS_PER_REPLY = 2
MOST_WORDS_IN_A_FACT = 40
MESSAGES_THAT_COUNT = 3  # the latest one and the two before it. After that, the subject has changed
DAYS_TO_KEEP_A_PAST_PLAN = 30
DAYS_TO_KEEP_A_RECENT_NOTE = 14
DAYS_TO_KEEP_AFTER_A_CHECK_IN = 14
NEVER_USES_MEMORY = (Mode.SAFETY, Mode.FACTUAL)
CRISIS_LEVELS = {SafetyLevel.CRISIS, SafetyLevel.POSSIBLE_OVERDOSE, SafetyLevel.UNCLEAR_CRISIS, SafetyLevel.RED_FLAG}

_TOPIC_LIST = ", ".join(f"'{topic}'" for topic in ORDINARY_TOPICS + PROTECTED_TOPICS)
SCHEMA_VERSION = 2
# Version 2 adds the follow-up lifecycle to check_in_requests. Version 1 files are migrated, never recreated.
CHECK_IN_STATUSES = ("pending", "presented", "completed")
CHECK_IN_PURPOSES = ("check_in", "how_it_went")
_MIGRATE_1_TO_2 = f"""
ALTER TABLE check_in_requests ADD COLUMN status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ({", ".join(repr(s) for s in CHECK_IN_STATUSES)}));
ALTER TABLE check_in_requests ADD COLUMN purpose TEXT NOT NULL DEFAULT 'check_in' CHECK (purpose IN ({", ".join(repr(p) for p in CHECK_IN_PURPOSES)}));
ALTER TABLE check_in_requests ADD COLUMN presented_at TEXT;
ALTER TABLE check_in_requests ADD COLUMN completed_at TEXT;
PRAGMA user_version = 2;
"""
SCHEMA = f"""
CREATE TABLE memories (
    memory_id   INTEGER PRIMARY KEY AUTOINCREMENT,  -- a deleted number is never used again
    fact_text   TEXT NOT NULL,
    their_words TEXT NOT NULL,
    topic       TEXT NOT NULL CHECK (topic IN ({_TOPIC_LIST})),
    cue_words   TEXT NOT NULL,
    event_date  TEXT,
    recorded_at TEXT NOT NULL,
    expires_at  TEXT,
    asked_at    TEXT  -- when Baymaxz asked how a plan went, so he never asks twice
) STRICT;
CREATE TABLE memory_switch (
    only_row INTEGER PRIMARY KEY CHECK (only_row = 1),
    is_on    INTEGER NOT NULL CHECK (is_on IN (0, 1))
) STRICT;
INSERT INTO memory_switch VALUES (1, 0);
CREATE TABLE check_in_requests (
    check_in_request_id INTEGER PRIMARY KEY,
    memory_id           INTEGER REFERENCES memories (memory_id) ON DELETE CASCADE,  -- NULL means "just ask how I am"
    due_at              TEXT NOT NULL,
    recorded_at         TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ({", ".join(repr(s) for s in CHECK_IN_STATUSES)})),
    purpose             TEXT NOT NULL DEFAULT 'check_in' CHECK (purpose IN ({", ".join(repr(p) for p in CHECK_IN_PURPOSES)})),
    presented_at        TEXT,  -- when Baymaxz asked, so it is never asked again
    completed_at        TEXT   -- when the person answered
) STRICT;
PRAGMA user_version = {SCHEMA_VERSION};
"""

# How someone has been lately. It has no telling word of its own, so any new mention brings the note back.
_BAD_DAY = re.compile(r"\b(?:bad|rough|hard|terrible|awful|horrible|tough|worst|stressful|shitty|crappy) (?:\w+ )?(?:days?|week|night|morning|time)\b")
# Wide on purpose. Protecting a harmless fact costs little; raising a painful one costs a lot.
_HEALTH = re.compile(
    PHYSICAL_WORD.pattern + r"|\b(?:health\w*|doctors?|hospitals?|clinic|dentist|surgery|operation|medic\w*|tablets?|pills?|diagnos\w*|illness|ill|disease|disorder|disab\w*|therap\w*|counsell?\w*|psychiatr\w*|"
    r"anxi\w*|depress\w*|panic\w*|stress\w*|burnout|mood|sad|lonely|loneliness|adhd|autis\w*|bipolar|ocd|ptsd|insomnia|sleep\w*|slept|tired|exhausted|unwell|injur\w*|sprain\w*|broken (?:arm|leg|wrist|ankle)|asthma|diabet\w*|cancer|"
    r"epilep\w*|allerg\w*|migraines?|pregnan\w*|blood|weight|diet\w*|(?<!on my )knees?|ankles?|shoulders?|wrists?|hips?|stomach|chest|heart|lungs?|scan|chemo\w*|insulin|inhaler|wheelchair|hearing aids?|psycholog\w*|abortion|hiv|ibs|pcos|lupus|chronic|period|alcohol\w*|sober|addict\w*)\b|" + _BAD_DAY.pattern)
_PARTNER = r"(?:girlfriend|boyfriend|partner|wife|husband|fiancee?|spouse)"
_OWN_BREAKUP = re.compile(
    r"\bmy exs?\b|\bmy ex[- ]|\b(?:we|i) (?:\w+ )?(?:broke up(?! (?:the|a|an|my|some)\b)|called it quits|split up(?! (?:the|a|an|my|some)\b)|separated|divorced|got divorced|ended (?:it|things))\b|\bmy (?:breakup|break up|divorce|separation)\b|\b(?:dumped|left|cheated on) me\b(?! (?:a|an|the|this|that|some|his|her|their|my|with|alone|in|at)\b)|\bmy marriage (?:ended|is over)\b|\bim (?:getting )?divorced\b|"
    rf"\bmy {_PARTNER}\b.*\b(?:broke up|ended it|ended things|left|dumped)\b")
_BREAKUP = re.compile(
    _OWN_BREAKUP.pattern + r"|\b(?:ex|exes|broke up|break ?up|breaking up|split up|divorc\w*|dumped|ended it|ended things|cheat(?:ed|ing)|heartbr\w*|used to date|former partner|no longer together|not together|called it quits|called off|taking a break|marriage|engagement|single)\b|\bex[- ]" + _PARTNER)
_RELATIVE = (r"(?:mother|father|mum|mom|dad|parents?|grandmother|grandfather|grandma|grandpa|gran|granny|nan|nana|sister|brother|son|daughter|baby|aunt|uncle|cousin|friend|dog|cat|pet|" + _PARTNER + ")")
_BEREAVEMENT = re.compile(
    rf"\b(?:died|dead|death|passed away|passed on|funeral|bereave\w*|grie[fv]\w*|mourn\w*|miscarr\w*|stillb\w*|widow\w*|in memory of|put down|my late|buried|cremat\w*|no longer with us|(?:is|are) gone|lost the baby)\b|\b(?:lost|losing|miss|missing) (?:my|our) (?:\w+ )?{_RELATIVE}\b")
_MISSING_SOMEONE = re.compile(r"\bmiss(?:ing)?\b")
_TOPIC_PATTERNS = {"breakup": _BREAKUP, "bereavement": _BEREAVEMENT, "health": _HEALTH}

# Being ordinary has to be recognised. Word lists can never name every illness or loss.
_ORDINARY = {
    "work_or_study": re.compile(r"\b(?:job|work\w*|office|boss|colleagues?|interview|exams?|school|college|university|course|classes|stud(?:y|ying)|homework|thesis|deadline|meeting)\b"),
    "projects": re.compile(r"\bi(?:m| am) (?:building|writing|making|learning|knitting|designing|restoring)\b|\bmy (?:\w+ )?(?:project|novel|blog|garden|channel)\b"),
    "preferences": re.compile(r"\bi (?:really |dont )?(?:like|love|enjoy|prefer|hate)\b|\bmy favou?rite\b"),
    "plans": re.compile(r"\b(?:trip|holiday|vacation|flight|concert|party|festival)\b"),
    "people": re.compile(rf"\b{_RELATIVE}\b.*\b(?:called|named|plays?|paints?|sings?|bakes?|cooks?|birthday)\b"),
}

# The safety check looks at what someone is saying now. This also covers a crisis told as a fact.
_ABOUT_A_CRISIS = re.compile(r"\bsuicid\w*|\bself[- ]?harm\w*|\boverdos\w*|\babus\w*|\b(?:cut|hurt|hurting|cutting|harm\w*|kill\w*) (?:myself|himself|herself|themself|themselves)\b|\bown life\b|\bend(?:ed|ing)? (?:my|his|her|their) life\b|\bjump\w* off\b|\brap(?:ed|e|ist)\b|\b(?:hits?|beats?) me\b|\bcrisis\b|\bwant(?:ed)? to die\b")
_DECLINES = re.compile(r"\bnot now\b|\bnot today\b|\b(?:dont|not) (?:really )?(?:want to|feel like|ready to) (?:talk|discuss|think|get into)\w*\b|\b(?:drop it|change the subject|leave it|stop asking)\b")
_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_PRIVATE_DETAIL = re.compile(
    r"\b(?:passwords?|passcodes?|passphrase|pin (?:code|number|is)|account (?:number|no)|card number|cvv|passport|aadhaar|social security|iban|api key|licen[cs]e number|phone number|home address|my address|postcode|zip code)\b|"
    r"\S+@\S+\.\w+|\b\d(?:[ ()-]*\d){6,}\b|\b\d+[a-z]? (?:\w+ ){1,3}(?:street|st|road|rd|avenue|ave|lane|drive|close|nagar|colony|apartments?)\b", re.I)
_SCORE = re.compile(r"\b\d+ ?(?:/|out of) ?(?:10|ten)\b", re.I)

_SAME_PERSON = {"mum": "mother", "mom": "mother", "dad": "father", "grandma": "grandmother", "gran": "grandmother", "granny": "grandmother", "nan": "grandmother", "nana": "grandmother", "grandpa": "grandfather"}
_COMMON_WORDS = frozenset((
    "a about after again all also always am an and any are as at be because been before being but by can cant come could did do does doing dont down each even ever every feel feels felt few first for from "
    "get gets getting go goes going gone good got great had happen happened has have having he her here hers him his how i id if ill im in into is isnt it its ive just keep kind know last later least less let like "
    "likes liked little lot made make makes many maybe me mean more most much my myself need needs never new next no not now of off okay old on one only or other our out over own please put really remember right "
    "said same saw say see she should so some someone something soon still such take tell than thank thanks that thats the their them then there these they thing things think this those time to today together told "
    "tomorrow tonight too up us use used very want wants was way we week weeks well went were what when where which who why will with work would year years yes yesterday yet you your month months day days "
    "january february march april may june july august september october november december monday tuesday wednesday thursday friday saturday sunday morning afternoon evening night favourite favorite called named name"
).split())
# These say what kind of topic it is, not which fact, so "my head hurts" must not open "knee pain".
_TOO_GENERAL = re.compile(r"^(?:pain\w*|hurt\w*|ache\w*|sore\w*|doctors?|hospitals?|sick|ill|illness|health\w*|bad|injur\w*|symptoms?|died|dead|death|passed|away|funeral|lost|miss|missing|broke|breakup|ended|left|ex)$")


class MemoryRefused(ValueError):
    """The fact was not saved. The message is safe to show."""


@dataclass(frozen=True)
class Memory:
    memory_id: int
    fact_text: str
    their_words: str
    topic: str
    event_date: str | None
    recorded_at: str
    expires_at: str | None

    @property
    def is_protected(self) -> bool:
        return self.topic not in ORDINARY_TOPICS


@dataclass(frozen=True)
class Recalled:
    """What one reply may use."""
    for_gemini: tuple[str, ...] = ()  # fact text only, never the person's original words
    ages: tuple[str, ...] = ()  # how old each of those facts is, in the same order
    health_for_gemini: tuple[str, ...] = ()  # always empty since 2 January 2027: health notes are never sent to Gemini (this reverses the 28 December 2026 decision)
    health_ages: tuple[str, ...] = ()
    held_back_words: frozenset[str] = field(default=frozenset(), compare=False, repr=False)  # for checking the reply here. Never show or send these
    only_here: tuple[Memory, ...] = ()  # breakup and bereavement facts the person raised: show them on this computer, never send them


@dataclass(frozen=True)
class CheckIn:
    """A check-in the person asked for. Without a memory it means "just ask how I am"."""
    memory: Memory | None
    due_at: str = field(default="", compare=False)
    request_id: int | None = field(default=None, compare=False)  # which row, so its status can change
    purpose: str = field(default="check_in", compare=False)  # "how_it_went" asks how the event went


def memory_path() -> Path:
    folder = os.getenv("LOCALAPPDATA")
    return (Path(folder) if folder else Path.home() / ".local" / "share") / "BAYMAXZ" / "baymaxz_memory.sqlite3"


def _words(text: str) -> set[str]:
    words = (re.sub(r"(?<=[a-z]{3})(?<!s)s$", "", word) for word in re.findall(r"[a-z0-9]+", normalise(text)))
    return {_SAME_PERSON.get(word, word) for word in words}


def _telling_words(text: str) -> set[str]:
    return {word for word in _words(text) if word not in _COMMON_STEMS and not (word.isdigit() or len(word) < 2)}


_COMMON_STEMS = _words(" ".join(_COMMON_WORDS)) | _COMMON_WORDS


def _cues(text: str) -> set[str]:
    return _telling_words(text) | ({"badday"} if _BAD_DAY.search(normalise(text)) else set())


def has_telling_word(text: str) -> bool:
    return bool(_telling_words(text))


def _core(text: str) -> list[str]:
    return [word for word in normalise(text).split() if word not in ("a", "an", "the", "my")]


def _names(text: str) -> set[str]:
    """Words written with a capital. A few ordinary ones slip in, which only protects more."""
    return {word for name in re.findall(r"\b[A-Z][a-z]+", text) for word in _telling_words(name)}


def choose_topic(text: str, suggested: str | None = None) -> str:
    """If either the words or the suggestion point to a protected topic, it is protected."""
    if suggested is not None and suggested not in ORDINARY_TOPICS + PROTECTED_TOPICS:
        raise MemoryRefused("That is not a topic I can save.")
    if suggested in PROTECTED_TOPICS:
        return suggested
    plain = normalise(text)
    protected = next((topic for topic, pattern in _TOPIC_PATTERNS.items() if pattern.search(plain)), None)
    return protected or suggested or next((topic for topic, pattern in _ORDINARY.items() if pattern.search(plain)), "unsure")


def is_about_a_crisis(text: str) -> bool:
    plain = normalise(text)
    return check_message(text).level in CRISIS_LEVELS or bool(_ABOUT_A_CRISIS.search(plain)) or bool(RED_FLAG.search(plain))


def person_raised(topic: str, cue_words: set[str], message: str) -> bool:
    """True if this message is about the protected topic and about this particular fact."""
    plain = normalise(message)
    if topic == "breakup" and _OWN_BREAKUP.search(plain):
        return True
    if topic == "health" and "badday" in cue_words and _BAD_DAY.search(plain):
        return True
    pattern = _TOPIC_PATTERNS.get(topic)
    specific = {word for word in cue_words if not _TOO_GENERAL.search(word)}
    return bool(pattern and pattern.search(plain)) and bool(specific & _words(message))


class MemoryStore:
    def __init__(self, path: Path | str | None = None, now=lambda: datetime.now(timezone.utc)):
        path = memory_path() if path is None else path
        self._now = now
        if str(path) != ":memory:":
            path = Path(path).resolve()
            if path.is_relative_to(PROJECT_FOLDER):
                raise ValueError("Memories must stay outside the project folder, because the repository is public.")
            path.parent.mkdir(parents=True, exist_ok=True)
        self._database = sqlite3.connect(path)
        try:
            self._database.execute("PRAGMA foreign_keys = ON")
            self._database.execute("PRAGMA secure_delete = ON")  # overwrite deleted text instead of only hiding it
            version = self._database.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                self._database.executescript(f"BEGIN;{SCHEMA}COMMIT;")
            elif version == 1:  # keeps every memory and check-in; the new columns take their defaults
                self._database.executescript(f"BEGIN;{_MIGRATE_1_TO_2}COMMIT;")
            elif version != SCHEMA_VERSION:
                raise RuntimeError(f"The memory file has version {version}, but this program expects {SCHEMA_VERSION}.")
            self._delete_expired()
        except BaseException:
            self._database.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        self._database.close()

    # The switch. Memory starts off. Seeing, correcting and deleting work either way

    @property
    def is_on(self) -> bool:
        return bool(self._database.execute("SELECT is_on FROM memory_switch").fetchone()[0])

    def switch(self, on: bool) -> None:
        with self._database:
            self._database.execute("UPDATE memory_switch SET is_on = ?", (int(on),))

    # Saving

    def save(self, fact_text: str, their_words: str, message: str, *, asked_to_remember: bool, conversation_had_crisis: bool,
             topic: str | None = None, event_date: date | None = None, recent: bool = False) -> Memory:
        """Save one fact the person asked Baymaxz to remember. "message" is what they really typed.

        "recent" is for how someone is right now: a health note is then deleted after two weeks."""
        fact_text, their_words = fact_text.strip(), their_words.strip()
        if not self.is_on:
            raise MemoryRefused("Memory is off, so I can't save that.")
        if not asked_to_remember:
            raise MemoryRefused("I only save something when you ask me to.")
        self._refuse_what_is_never_kept(fact_text, their_words, message, conversation_had_crisis)
        is_a_plan = topic == "plans"  # a doctor's appointment is health, but it still ends
        topic = choose_topic(f"{fact_text}\n{their_words}\n{message}", topic)
        cues = _cues(f"{fact_text} {their_words}")
        now = self._now()
        expires = None
        if is_a_plan and event_date:
            expires = datetime(event_date.year, event_date.month, event_date.day, tzinfo=timezone.utc) + timedelta(days=DAYS_TO_KEEP_A_PAST_PLAN)
        elif recent and topic == "health":
            expires = now + timedelta(days=DAYS_TO_KEEP_A_RECENT_NOTE)
        with self._database:
            cursor = self._database.execute(
                "INSERT INTO memories (fact_text, their_words, topic, cue_words, event_date, recorded_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (fact_text, their_words, topic, " ".join(sorted(cues)), event_date.isoformat() if event_date else None, _stamp(now), _stamp(expires) if expires else None))
        self._protect_people_in(message)
        return self.get(cursor.lastrowid)

    def save_fact(self, words: str, said: str, *, conversation_had_crisis: bool, day: date | None = None, recent: bool = False, suggested: str | None = None) -> tuple[Memory, bool]:
        """Save their words once. Returns the memory, and whether it is new. "said" is the whole message."""
        self._refuse_if_not_allowed(words, said, conversation_had_crisis)
        if same := self._same_words(words):
            same = self._protect(same, words, said, suggested)
            if recent and same.expires_at:  # they feel this way again, so it counts from now
                with self._database:
                    self._database.execute("UPDATE memories SET recorded_at = ?, expires_at = MAX(expires_at, ?) WHERE memory_id = ?",
                                           (_stamp(self._now()), _stamp(self._now() + timedelta(days=DAYS_TO_KEEP_A_RECENT_NOTE)), same.memory_id))
            return self.get(same.memory_id), False
        # A date makes an ordinary fact a plan. Anything protected or unclear keeps its own topic.
        topic = suggested or ("plans" if day and choose_topic(words) in ("plans", "work_or_study") else None)
        return self.save(words, words, said, asked_to_remember=True, conversation_had_crisis=conversation_had_crisis, topic=topic, event_date=day, recent=recent), True

    def save_check_in(self, subject: str, said: str, day: date, *, conversation_had_crisis: bool, suggested: str | None = None,
                      event_date: date | None = None, purpose: str = "check_in") -> tuple[Memory | None, bool]:
        """Save one "ask me about it". Without a subject only the day is kept, which is all that is allowed after a crisis.

        "event_date" is the day of the event the subject is about, if the person gave one. It makes the subject a plan, which
        expires 30 days after that day. "day" is when to ask."""
        if not self.is_on and not subject:
            raise MemoryRefused("Memory is off, so I can't check in. Type /memory on first, then ask me again.")
        due_at = datetime.combine(day, time()).astimezone()
        memory, known = None, None
        if subject:
            if self.is_on and conversation_had_crisis:
                raise MemoryRefused("I don't keep the subject after a conversation like this one. I can ask how you are instead: check in with me tomorrow")
            self._refuse_if_not_allowed(subject, said, conversation_had_crisis)
            known = self._same_words(subject) or self.only_fact_about(subject)
            if known:
                memory = self._protect(known, subject, said, suggested)
            else:
                memory = self.save(subject, subject, said, asked_to_remember=True, conversation_had_crisis=False,
                                   topic=suggested or ("plans" if event_date else None), event_date=event_date)
        if self.has_open_check_in(memory.memory_id if memory else None, due_at, purpose):
            return memory, False
        # A note saved only for this check-in lasts two weeks after it. A plan keeps its own, longer, expiry.
        self.request_check_in(due_at, memory.memory_id if memory else None, only_for_this=bool(memory and not known and not event_date), purpose=purpose)
        return self.get(memory.memory_id) if memory else None, True

    def _refuse_if_not_allowed(self, words: str, said: str, conversation_had_crisis: bool) -> None:
        if not self.is_on:
            raise MemoryRefused("Memory is off, so I didn't save that. Type /memory on first, then ask me again.")
        self._refuse_what_is_never_kept(words, words, said, conversation_had_crisis)

    def _same_words(self, words: str) -> Memory | None:
        """The same thing said again, ignoring only small words that cannot change the meaning."""
        return next((memory for memory in self.all() if _core(memory.fact_text) == _core(words)), None)

    def _protect(self, memory: Memory, words: str, said: str, suggested: str | None) -> Memory:
        topic = choose_topic(f"{words}\n{said}", suggested)
        if not memory.is_protected and topic in ("health", "breakup", "bereavement"):
            with self._database:
                self._database.execute("UPDATE memories SET topic = ? WHERE memory_id = ?", (topic, memory.memory_id))
        return self.get(memory.memory_id)

    def correct(self, memory_id: int, new_text: str) -> Memory | None:
        """Replace a fact with what the person typed. The old wording is overwritten, not kept."""
        old, new_text = self.get(memory_id), new_text.strip()
        if old is None:
            return None
        self._refuse_what_is_never_kept(new_text, new_text, new_text, False)
        topic = choose_topic(new_text)
        if old.topic != "unsure" and (old.is_protected or topic == "unsure"):
            topic = old.topic  # a correction never takes protection away
        with self._database:
            # The date may be what was wrong, so Baymaxz no longer asks about it. It still expires as before.
            self._database.execute("UPDATE memories SET fact_text = ?, their_words = ?, topic = ?, cue_words = ?, event_date = NULL, recorded_at = ? WHERE memory_id = ?",
                                   (new_text, new_text, topic, " ".join(sorted(_cues(new_text))), _stamp(self._now()), memory_id))
        self._protect_people_in(new_text)
        return self.get(memory_id)

    def mark_as_ordinary(self, memory_id: int) -> Memory | None:
        """The person says a fact nobody could place is fine to use. Facts known to be protected stay protected."""
        with self._database:
            changed = self._database.execute("UPDATE memories SET topic = 'other' WHERE memory_id = ? AND topic = 'unsure'", (memory_id,)).rowcount
        return self.get(memory_id) if changed else None

    def keep(self, memory_id: int) -> Memory | None:
        with self._database:
            self._database.execute("UPDATE memories SET expires_at = NULL WHERE memory_id = ?", (memory_id,))
        return self.get(memory_id)

    @staticmethod
    def _refuse_what_is_never_kept(fact_text: str, their_words: str, message: str, conversation_had_crisis: bool) -> None:
        if conversation_had_crisis or is_about_a_crisis(message) or is_about_a_crisis(f"{fact_text}. {their_words}"):
            raise MemoryRefused("I don't keep a record of that kind of conversation.")
        if not fact_text or not their_words or " ".join(their_words.lower().split()) not in " ".join(message.lower().split()):
            raise MemoryRefused("I can only save something you said yourself.")
        if _telling_words(fact_text) - _words(message) or set(re.findall(r"\d+", fact_text)) - set(re.findall(r"\d+", message)):
            raise MemoryRefused("I can only save something you said yourself.")
        if _PRIVATE_DETAIL.search(_ISO_DATE.sub(" ", f"{fact_text}\n{their_words}")):
            raise MemoryRefused("I don't save contact details, addresses, passwords or account numbers.")
        if _SCORE.search(f"{fact_text}\n{their_words}"):
            raise MemoryRefused("I don't keep scores.")

    # Reading

    def all(self) -> list[Memory]:
        """Everything saved, for showing to the person on this computer. Never use it to write a reply."""
        self._delete_expired()
        return [memory for memory, _ in self._rows()]

    def get(self, memory_id: int) -> Memory | None:
        return next((memory for memory in self.all() if memory.memory_id == memory_id), None)

    def matching(self, text: str) -> list[Memory]:
        """For "forget what I said about...". Shown to the person only, so protected facts are included."""
        self._delete_expired()
        words = _telling_words(text)
        return [memory for memory, cues in self._rows() if words & cues]

    def recall(self, user_messages: list[str], *, conversation_had_crisis: bool, mode: Mode | None = None) -> Recalled:
        """The only way to get facts for a reply. Pass the person's own messages, never Baymaxz's replies."""
        if not self.is_on or not user_messages or conversation_had_crisis or mode in NEVER_USES_MEMORY:
            return Recalled()
        if any(is_about_a_crisis(message) for message in user_messages) or check_message(user_messages[-1]).level is not SafetyLevel.NORMAL:
            return Recalled()
        self._delete_expired()
        for message in user_messages:
            self._protect_people_in(message)
        declined = any(_DECLINES.search(normalise(message)) for message in user_messages)
        recent = user_messages[-MESSAGES_THAT_COUNT:]
        ordinary, protected, held_back = [], [], set()
        for memory, cues in self._rows():
            if memory.is_protected:
                if not declined and any(person_raised(memory.topic, cues, message) for message in recent):
                    protected.append((-_strength(cues, recent), -memory.memory_id, memory))
                elif memory.topic != "unsure":
                    held_back |= {word for word in cues if not _TOO_GENERAL.search(word)}
            elif _strength(cues, recent):
                ordinary.append((-_strength(cues, recent), -memory.memory_id, memory))
        best_ordinary, best_protected = ([item[2] for item in sorted(found, key=lambda item: item[:2])[:MOST_FACTS_PER_REPLY]] for found in (ordinary, protected))
        already_known = _words(" ".join(user_messages + [memory.fact_text for memory in best_ordinary]))
        # Superseded on 2 January 2027: health notes are NEVER handed to Gemini (health_for_gemini stays empty). They
        # still shape held_back above, so Baymaxz won't volunteer a saved health detail, and still show in /memory.
        return Recalled(tuple(memory.fact_text for memory in best_ordinary), tuple(self._age(memory) for memory in best_ordinary),
                        (), (),
                        frozenset(held_back - already_known), tuple(memory for memory in best_protected if memory.topic != "health"))

    def take_plan_to_ask_about(self, *, conversation_had_crisis: bool) -> str | None:
        """One ordinary plan whose day has passed, for "how did it go?". Each plan is handed over only once, ever."""
        if not self.is_on or conversation_had_crisis:
            return None
        self._delete_expired()
        today = self._now().astimezone().date().isoformat()
        row = self._database.execute("SELECT memory_id, fact_text FROM memories WHERE topic = 'plans' AND event_date < ? AND asked_at IS NULL ORDER BY event_date DESC LIMIT 1", (today,)).fetchone()
        if row is None:
            return None
        with self._database:
            self._database.execute("UPDATE memories SET asked_at = ? WHERE memory_id = ?", (_stamp(self._now()), row[0]))
        return row[1]

    # Check-ins the person asked for
    #
    # Lifecycle of a row in check_in_requests:
    #   pending    -> saved, not yet due or not yet asked
    #   presented  -> Baymaxz has asked it (in the greeting). Never asked again, even after a restart
    #   completed  -> the person answered it. Kept as a record; it no longer counts as open
    # "Not now" sends a presented row back to pending for tomorrow, so the person decides when to revisit.

    def request_check_in(self, due_at: datetime, memory_id: int | None = None, only_for_this: bool = False, purpose: str = "check_in") -> int:
        """Only for "ask me about it on Friday". After a crisis, leave memory_id out, so no reason is kept.

        "only_for_this" is for a note saved just for the check-in: it goes two weeks after that day.
        Returns the new row's number."""
        if due_at.tzinfo is None:
            raise ValueError("due_at needs a time zone")
        if purpose not in CHECK_IN_PURPOSES:
            raise ValueError(f"Unknown purpose: {purpose}")
        if not self.is_on:
            raise MemoryRefused("Memory is off, so I can't save a check-in.")
        needed_until = _stamp(due_at + timedelta(days=DAYS_TO_KEEP_AFTER_A_CHECK_IN))
        with self._database:
            if memory_id is not None and only_for_this:
                self._database.execute("UPDATE memories SET expires_at = ? WHERE memory_id = ?", (needed_until, memory_id))
            elif memory_id is not None:  # a note that expires must last until its check-in
                self._database.execute("UPDATE memories SET expires_at = MAX(expires_at, ?) WHERE memory_id = ? AND expires_at IS NOT NULL", (needed_until, memory_id))
            cursor = self._database.execute(
                "INSERT INTO check_in_requests (memory_id, due_at, recorded_at, purpose) VALUES (?, ?, ?, ?)",
                (memory_id, _stamp(due_at), _stamp(self._now()), purpose))
        return cursor.lastrowid

    def has_open_check_in(self, memory_id: int | None, due_at: datetime, purpose: str = "check_in") -> bool:
        """Duplicate prevention: the same subject, on the same day, for the same reason, is not open twice."""
        return self._database.execute(
            "SELECT 1 FROM check_in_requests WHERE status != 'completed' AND memory_id IS ? AND due_at = ? AND purpose = ?",
            (memory_id, _stamp(due_at), purpose)).fetchone() is not None

    def take_due_check_ins(self) -> list[CheckIn]:
        """Hand over each due pending request once. It becomes presented, so a restart does not ask it again."""
        if not self.is_on:
            return []
        self._delete_expired()
        by_id = {memory.memory_id: memory for memory, _ in self._rows()}
        now = _stamp(self._now())
        with self._database:
            due = self._database.execute(
                "SELECT check_in_request_id, memory_id, purpose FROM check_in_requests WHERE status = 'pending' AND due_at <= ? ORDER BY due_at, check_in_request_id", (now,)).fetchall()
            self._database.executemany("UPDATE check_in_requests SET status = 'presented', presented_at = ? WHERE check_in_request_id = ?",
                                       [(now, request_id) for request_id, _, _ in due])
            # Asked about now, so "how did it go?" for a plan must not follow another day.
            self._database.executemany("UPDATE memories SET asked_at = ? WHERE memory_id = ?", [(now, memory_id) for _, memory_id, _ in due if memory_id])
        return [CheckIn(by_id.get(memory_id), request_id=request_id, purpose=purpose) for request_id, memory_id, purpose in due]

    def settle_check_ins(self, request_ids: list[int], *, not_now: bool) -> int:
        """After Baymaxz asked: the person answered (completed), or said not now (back to pending for tomorrow)."""
        if not request_ids:
            return 0
        marks = ",".join("?" * len(request_ids))
        with self._database:
            if not_now:
                tomorrow = datetime.combine(self._now().astimezone().date() + timedelta(days=1), time()).astimezone()
                return self._database.execute(
                    f"UPDATE check_in_requests SET status = 'pending', due_at = ?, presented_at = NULL WHERE status = 'presented' AND check_in_request_id IN ({marks})",
                    (_stamp(tomorrow), *request_ids)).rowcount
            return self._database.execute(
                f"UPDATE check_in_requests SET status = 'completed', completed_at = ? WHERE status = 'presented' AND check_in_request_id IN ({marks})",
                (_stamp(self._now()), *request_ids)).rowcount

    def waiting_check_ins(self) -> list[CheckIn]:
        """Pending requests only, for showing to the person. Nothing is handed over."""
        self._delete_expired()
        by_id = {memory.memory_id: memory for memory, _ in self._rows()}
        rows = self._database.execute("SELECT check_in_request_id, memory_id, due_at, purpose FROM check_in_requests WHERE status = 'pending' ORDER BY due_at, check_in_request_id")
        return [CheckIn(by_id.get(memory_id), due_at, request_id, purpose) for request_id, memory_id, due_at, purpose in rows]

    def cancel_check_ins(self) -> int:
        with self._database:
            return self._database.execute("DELETE FROM check_in_requests").rowcount

    def only_fact_about(self, subject: str) -> Memory | None:
        """The one saved fact that covers every telling word of the subject, or None if that is not certain."""
        words = _telling_words(subject)
        found = [memory for memory, cues in self._rows() if words and words <= cues]
        return found[0] if len(found) == 1 else None

    # Deleting

    def forget(self, memory_id: int) -> bool:
        with self._database:
            return self._database.execute("DELETE FROM memories WHERE memory_id = ?", (memory_id,)).rowcount > 0

    def forget_everything(self) -> int:
        with self._database:
            self._database.execute("DELETE FROM check_in_requests")
            return self._database.execute("DELETE FROM memories").rowcount

    def count_health(self) -> int:
        """How many health-topic notes are saved, for the health-delete warning. These never go to Gemini."""
        self._delete_expired()
        return self._database.execute("SELECT COUNT(*) FROM memories WHERE topic = 'health'").fetchone()[0]

    def forget_health(self) -> int:
        """Erase every health-topic note, so /health delete clears health wherever it lives. Other topics are untouched."""
        with self._database:
            return self._database.execute("DELETE FROM memories WHERE topic = 'health'").rowcount

    # Inside

    def _rows(self) -> list[tuple[Memory, set[str]]]:
        rows = self._database.execute("SELECT memory_id, fact_text, their_words, topic, event_date, recorded_at, expires_at, cue_words FROM memories ORDER BY memory_id")
        return [(Memory(*row[:-1]), set(row[-1].split())) for row in rows]

    def _age(self, memory: Memory) -> str:
        today = self._now().astimezone().date()
        age = f"saved {_how_long_ago((today - datetime.fromisoformat(memory.recorded_at).astimezone().date()).days)}"
        if memory.event_date:
            days = (today - date.fromisoformat(memory.event_date)).days
            age += f"; its date, {memory.event_date}, {'was ' + _how_long_ago(days) if days > 0 else 'is today' if days == 0 else 'is still to come'}"
        return age

    def _delete_expired(self) -> None:
        with self._database:
            self._database.execute("DELETE FROM memories WHERE expires_at <= ?", (_stamp(self._now()),))

    def _protect_people_in(self, message: str) -> None:
        """After a breakup or a death, even "Maya likes jazz" is about someone who is gone."""
        plain = normalise(message)
        if _OWN_BREAKUP.search(plain):
            topic, people = "breakup", _words(message) | set(re.findall(r"\w+", _PARTNER))
        elif _BEREAVEMENT.search(_MISSING_SOMEONE.sub(" ", plain)):  # you can miss someone who is only far away
            topic, people = "bereavement", _words(message)
        else:
            return
        relations = set(re.findall(r"[a-z]+", _RELATIVE))
        ordinary = [memory for memory, _ in self._rows() if not memory.is_protected]

        def about(memory: Memory, words: set[str]) -> bool:
            return bool(((_words(memory.fact_text) & relations) | _names(memory.fact_text)) & words)

        found = [memory for memory in ordinary if about(memory, people)]
        # "Maya is my girlfriend" links the name to facts that mention only the name.
        linked = {name for memory in found for name in _names(memory.fact_text)}
        found += [memory for memory in ordinary if memory not in found and _names(memory.fact_text) & linked]
        with self._database:
            self._database.executemany("UPDATE memories SET topic = ? WHERE memory_id = ?", [(topic, memory.memory_id) for memory in found])


class SavedMemory:
    """What a conversation may use. The file is opened only for a moment, so commands always take effect at once."""

    def __init__(self, path: Path | None = None, now=lambda: datetime.now(timezone.utc)):
        self._path, self._now = path or memory_path(), now

    def recall(self, user_messages: list[str], *, conversation_had_crisis: bool) -> Recalled:
        return self._ask(lambda store: store.recall(user_messages, conversation_had_crisis=conversation_had_crisis)) or Recalled()

    def save(self, work):
        """Do one piece of saving with the store. Raises MemoryRefused, with a reason to show, if nothing was saved."""
        if not self._path.exists():
            raise MemoryRefused("Memory is off, so I didn't save that. Type /memory on first, then ask me again.")
        try:
            with MemoryStore(self._path, self._now) as store:
                return work(store)
        except (sqlite3.Error, OSError, RuntimeError):
            raise MemoryRefused("I can't open the memory file. If another Baymaxz window is open, close it and try again.") from None

    @property
    def today(self) -> date:
        return self._now().astimezone().date()

    def take_plan_to_ask_about(self) -> str | None:
        return self._ask(lambda store: store.take_plan_to_ask_about(conversation_had_crisis=False))

    def take_due_check_ins(self) -> list[CheckIn]:
        return self._ask(lambda store: store.take_due_check_ins()) or []

    def settle_check_ins(self, request_ids: list[int], *, not_now: bool) -> None:
        self._ask(lambda store: store.settle_check_ins(request_ids, not_now=not_now))

    @property
    def is_on(self) -> bool:
        return bool(self._ask(lambda store: store.is_on))

    def count_health(self) -> int:
        """How many health-topic notes are in the facts memory (0 if memory is off or unreadable)."""
        return self._ask(lambda store: store.count_health()) or 0

    def forget_health(self) -> int:
        """Erase health-topic notes from the facts memory and say how many went (0 if memory is off or unreadable)."""
        return self._ask(lambda store: store.forget_health()) or 0

    def _ask(self, question):
        try:
            if self._path.exists():
                with MemoryStore(self._path, self._now) as store:
                    return question(store)
        except (sqlite3.Error, OSError, RuntimeError):
            pass  # without memory, Baymaxz still works. /memory tells the person that something is wrong
        return None


def declines(message: str) -> bool:
    """"Not now", "drop it" and similar: the person does not want to talk about it at this moment."""
    return bool(_DECLINES.search(normalise(message)))


def is_worth_offering_to_remember(message: str) -> bool:
    """Superseded on 2 January 2027. This offer only ever fired on health-topic messages, to keep "how you are" as
    a 14-day note in the facts memory. Health notes now live solely in the Phase 7 health log (saved through the
    consent path), and no health text is ever sent to Gemini, so Baymaxz no longer nudges "remember this" here."""
    return False


_MONTHS = {name: number for number, name in enumerate("january february march april may june july august september october november december".split(), 1)}
_WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()


def find_date(text: str, today: date) -> date | None:
    """The day of a plan, if the person gave one plainly. A day and month without a year means the next one."""
    plain = normalise(text)
    try:
        if found := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", plain):
            return date(*map(int, found.groups()))
        months = "|".join(_MONTHS)
        if found := re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? ({months})\b(?: (\d{{4}})\b)?|(?<!\bi )(?<!\bwe )(?<!you )(?<!they )\b({months}) (\d{{1,2}})(?:st|nd|rd|th)?\b(?:,? (\d{{4}})\b)?", plain):
            day, month, year = int(found[1] or found[5]), _MONTHS[found[2] or found[4]], found[3] or found[6]
            when = date(int(year) if year else today.year, month, day)
            return when if year or when >= today else when.replace(year=today.year + 1)
    except ValueError:  # such as 31 February
        return None
    if re.search(r"\btomorrow\b", plain):
        return today + timedelta(days=1)
    if re.search(r"\b(?:today|tonight)\b", plain):
        return today
    if found := re.search(rf"\b(?:on|this) ({'|'.join(_WEEKDAYS)})\b", plain):
        return today + timedelta(days=(_WEEKDAYS.index(found[1]) - today.weekday()) % 7 or 7)
    return None


def mentions_held_back(sentence: str, held_back_words: frozenset[str]) -> bool:
    return bool(held_back_words & _words(sentence))


def _how_long_ago(days: int) -> str:
    if days <= 0:
        return "today"
    if days == 1:
        return "yesterday"
    for size, unit in ((365, "year"), (30, "month"), (7, "week")):
        if days >= 2 * size or (days >= size and size > 7):
            count = days // size
            return f"{count} {unit}{'' if count == 1 else 's'} ago"
    return f"{days} days ago"


def mentions_fact(memory: Memory, text: str) -> bool:
    """Used when forgetting: any telling word is enough, because leaving a trace is worse than losing some context."""
    return bool(_telling_words(f"{memory.fact_text} {memory.their_words}") & _words(text)) or memory.their_words.lower() in text.lower()


def _strength(cues: set[str], messages: list[str]) -> int:
    """How many cue words match. The latest message counts double."""
    return sum(len(cues & _words(message)) * (2 if message is messages[-1] else 1) for message in messages)


def _stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")
