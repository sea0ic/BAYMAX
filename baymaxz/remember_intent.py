"""Gemini may point out that someone asked Baymaxz to remember something. This file decides whether that is true.

Gemini only extracts. It never sees or touches the memory file. A request is saved only if the person's own message
really asks for it, in words found in that message, and if every rule in baymaxz/memory.py allows it. When unsure, nothing is saved.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from baymaxz.check_ins import HOW_I_AM, HOW_IT_WENT, ONE_AT_A_TIME, REPEATS, SOME_OTHER_DAY, WHEN, day_name, find_day
from baymaxz.memory import MOST_WORDS_IN_A_FACT, Memory, MemoryRefused, MemoryStore, has_telling_word

INTENTS = ("none", "remember", "check_in")
NOTE_TYPES = ("ordinary", "health", "breakup", "bereavement", "unsure")
INSTRUCTION = """
REQUEST TO REMEMBER
In "request", say whether the person's latest message asks you to remember something or to ask them about it later.
You only point it out. The app decides and saves, and it shows the person the result, so never say in "reply" that you will remember, save or ask later.
- intent: "check_in" if they want to be asked about something or checked on later. "remember" if they want something kept. Otherwise "none".
  It must be a request to you. "Don't forget to breathe", "remember to call mum", "do you remember my sister?" and plain news without a request are "none".
- request_words: the words in their latest message that ask you to remember something, or to ask them about it later, copied exactly. Examples of the kind of words: "remember this", "ask me how it went", "make sure you check in with me". Leave it empty if there is no such request.
- subject: what it is about, copied exactly from their latest message, without the request itself. For "remember", copy the whole statement, such as "my exam is on Monday". For an event, copy the whole sentence that describes it, such as "I have an important presentation next week", not only its name. Leave it empty if they only want to be asked how they are, or if you are unsure.
- when: the words in their latest message that say when to ask, copied exactly, such as "tomorrow" or "on Friday". Leave it empty if they did not say, or if it is unclear. A day that only describes the event is not "when" unless they ask to be asked on that day.
- asks_how_it_went: true if they want to be asked how the event went, what happened, or how it turned out, which means after it has happened. False if they want to be asked on a day, or about the subject in general. Ordinary requests about a day or a subject are false.
- note_type: health, breakup or bereavement if the subject touches on one, ordinary if it clearly does not, otherwise unsure.
"""
SCHEMA = {
    "type": "OBJECT", "required": ["intent", "request_words", "subject", "when", "asks_how_it_went", "note_type"],
    "propertyOrdering": ["intent", "request_words", "subject", "when", "asks_how_it_went", "note_type"],
    "properties": {"intent": {"type": "STRING", "enum": list(INTENTS)}, "request_words": {"type": "STRING"}, "subject": {"type": "STRING"}, "when": {"type": "STRING"},
                   "asks_how_it_went": {"type": "BOOLEAN"}, "note_type": {"type": "STRING", "enum": list(NOTE_TYPES)}},
}

NOT_SURE = "I wasn't sure you were asking me to. To save something, type: remember that ..."
WHICH_WORDS = "I wasn't sure which words to keep. Try: remember that ..., or: ask me about ... on Friday"
WHICH_DAY = "which day should I ask? For example: tomorrow, or on Friday"

_START = r"(?:^|[.!?,;:)\u2014-]\s*|\b(?:so|then|also|plus|hey|ok|okay|please|pls|baymaxz|just)\s+)"
_AFTER_AND = r"\b(?:and|but|because)\s+"
_POLITE = (r"(?:(?:please|pls|just|also|baymaxz|do|hey|can you|could you|will you|would you|you should|you can|i want you to|i need you to|i'd like you to|"
           r"i would like you to|i'd love you to|i'd love for you to|try to|be sure to|make sure to),? )*")
_CLEAR_REQUEST = (r"(?:(?:remember|don't forget|dont forget|never forget) to (?:ask me|check (?:back )?(?:in |up )?(?:with|on) me|follow up)|(?:don't|dont|never) forget(?! to\b| (?:about )?me\b)|"
                  r"keep (?:[\w']+ ){0,3}in mind|bear (?:[\w']+ ){0,3}in mind|make a (?:mental )?note|note (?:that|down|this)|(?:write|jot) (?:this|that|it) down|save (?:this|that|it)|"
                  r"remind me|ask me(?! (?:anything|something|a|an|why|whatever|if you|to)\b)|check (?:back )?(?:in |up )?(?:with|on) me|follow up(?: with me)?)")
_REMEMBER = r"remember(?! to\b| when\b| (?:the|that) (?:time|day|last)\b| (?:about )?me\b| (?:how|those|back)\b)"
_WISH = (r"\b(?:love|like|appreciate|great|nice|good|helpful|help|hope)\b[^.!?]{0,20}\b(?:if )?you(?:'d|'ll| would| will| could| can)? "
         r"(?:remember(?:ed)?(?! to (?!ask|check))|ask(?:ed)? me|check(?:ed)? (?:back )?(?:in |up )?(?:with|on) me|remind(?:ed)? me|kept? (?:[\w']+ ){0,3}in mind)\b")
_REQUEST = re.compile(rf"(?:{_START}{_POLITE}(?P<a>{_CLEAR_REQUEST}|{_REMEMBER})|{_AFTER_AND}{_POLITE}(?P<b>{_CLEAR_REQUEST})|(?P<c>{_WISH}))\b", re.I)
_SOMEONE_ELSE_SAID_IT = re.compile(r"\b(?:said|says|say|told|tells|saying|telling|wrote|texted|goes|reads|lyrics?|song|sign)(?: me| us)?(?: to)?[,:]?\s*[\"'\u201c]?$", re.I)
_ASKS_NOT_TO = re.compile(r"(?<!\bi )(?<!\bwe )(?<!\bthey )\b(?:don't|dont|do not|never|stop|no need to|shouldn't|please don't)\b(?! forget)(?: \w+){0,1}? (?:ask|remember|remind|check|sav|keep|kept|writ|not(?:e|ing)\b)\w*", re.I)
# "I don't like jazz" must never be saved as "like jazz".
_CHANGES_THE_MEANING = re.compile(r"(?:\b(?:not|never|no longer|without|hardly|used to|stopped|if|might|may|wish(?:ed)?)|n't|\bdont|\bcant)(?: [\w']+){0,3}$", re.I)
_LEADING = re.compile(r"^(?:(?:that|about|to|how|this:?|and|so)\s+)+", re.I)
_TRAILING = re.compile(r"[\s,;:.!?\u2014-]*(?:\b(?:so|and|but|please|then|also|just|baymaxz|can you|could you|will you|would you))*[\s,;:.!?\u2014-]*$", re.I)
_POINTS_ELSEWHERE = {"it", "this", "that", "them", "these", "those"}
_ABOUT_HOW_THEY_ARE = re.compile(r"\bcheck (?:back )?(?:in |up )?(?:with|on) me\b|\bhow (?:i am|i'm|im|i feel)\b|\bhow i'm (?:doing|feeling)\b", re.I)


@dataclass(frozen=True)
class RememberIntent:
    """What Gemini says it heard. Never trusted as it is."""
    intent: str
    subject: str = ""
    when: str = ""
    note_type: str = "unsure"
    request_words: str = ""  # the request as Gemini copied it. Checked against the message, never trusted as it is
    asks_how_it_went: bool = False  # Gemini's reading of the purpose. It only moves the day, and only where the event is named


@dataclass(frozen=True)
class Decision:
    """What this computer made of it. With a "problem", nothing is saved."""
    intent: str = "none"
    subject: str = ""  # the person's own words, copied from their message
    day: date | None = None
    note_type: str = "unsure"
    said: str = ""
    problem: str = ""
    needs_a_day: bool = False  # the one question Baymaxz may ask
    event_date: date | None = None  # the day the subject happens, when the day to ask is the day after it
    purpose: str = "check_in"  # "how_it_went" asks how the event went


@dataclass(frozen=True)
class Outcome:
    line: str = ""  # shown beside the reply
    waiting_for_a_day: Decision | None = None


def read_intent(answer) -> RememberIntent | None:
    """Anything malformed counts as no request, and never spoils the reply."""
    if not isinstance(answer, dict) or answer.get("intent") not in ("remember", "check_in"):
        return None
    subject, when, note_type, request_words = (answer.get(name) for name in ("subject", "when", "note_type", "request_words"))
    if not isinstance(subject, str) or not isinstance(when, str):
        return None
    request_words = request_words if isinstance(request_words, str) else ""
    asks_how_it_went = answer.get("asks_how_it_went") is True
    return RememberIntent(answer["intent"], subject, when, note_type if note_type in NOTE_TYPES else "unsure", request_words, asks_how_it_went)


def _tidy_message(message: str) -> str:
    return " ".join(message.replace("\u2019", "'").split())


def _find_request(text: str) -> tuple[int, int] | None:
    """Where the person asks, if they do so plainly."""
    for found in _REQUEST.finditer(text):
        group = found.lastgroup
        if not _SOMEONE_ELSE_SAID_IT.search(text[:found.start(group)]):
            return found.span(group)
    return None


def plainly_asks(message: str) -> bool:
    text = _tidy_message(message)
    return bool(_find_request(text)) and not _ASKS_NOT_TO.search(text)


_REQUEST_VERBS = re.compile(r"\b(?:ask|check|remember|remind|follow|note|keep|save|write|jot|record|bear|mind|see|tell|let|update)\w*|\bcome back\b|\bget back\b", re.I)
_ASKS_BAYMAXZ = re.compile(r"\b(?:me|you|this|that|it|remember)\b", re.I)
# "My teacher will ask me..." is about someone else. A third person just before the request, in the same sentence, means that.
_OTHER_PERSON_ASKS = re.compile(r"\b(?:my|his|her|their|our|someone|somebody|they|he|she|teacher|mum|mom|dad|friend|boss|colleague)\b(?:\W+\w+){0,2}\W*$", re.I)


def _request_span(request_words: str, text: str) -> tuple[int, int] | None:
    """The request as Gemini copied it, if those exact words are in the message and they ask Baymaxz to do something.

    No list of phrasings: the words must be in the message, must contain a verb that asks for something to be kept or
    asked later, and must be addressed to Baymaxz. Reported speech and "don't ask" are refused, as in _find_request."""
    wanted = _tidy_message(request_words).strip(" .,!?:;\"'")
    if not wanted:
        return None
    found = re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", text, re.I)
    if not found or not (_REQUEST_VERBS.search(wanted) and _ASKS_BAYMAXZ.search(wanted)):
        return None
    before = re.split(r"[.!?;]", text[:found.start()])[-1]  # the same sentence only
    if _ASKS_NOT_TO.search(wanted) or _SOMEONE_ELSE_SAID_IT.search(text[:found.start()]) or _OTHER_PERSON_ASKS.search(before):
        return None
    return found.span()


def _find_subject(subject: str, text: str, request: tuple[int, int]) -> tuple[int, int] | None:
    """Their exact words in the message, or None."""
    wanted = _LEADING.sub("", _tidy_message(subject).strip(" .,!?:;\"'"))
    found = re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", text, re.I) if wanted else None
    if not found:
        return None
    start, end = found.span()
    if start < request[0] < end:  # Gemini copied the request along with it
        end = start + len(_TRAILING.sub("", text[start:request[0]]))
    if end <= start or (request[0] <= start < request[1]):
        return None
    return start, end


def decide(intent: RememberIntent, message: str, today: date) -> Decision:
    text = _tidy_message(message)

    def refuse(problem: str) -> Decision:
        return Decision(problem=problem)

    if _ASKS_NOT_TO.search(text):
        return refuse("it sounded as if you didn't want me to")
    request = _request_span(intent.request_words, text) or _find_request(text)
    if not request:
        return refuse(NOT_SURE)
    span = _find_subject(intent.subject, text, request)
    subject = text[span[0]:span[1]].strip(" .,!?:;") if span else ""
    asks_how_they_are = intent.intent == "check_in" and (HOW_I_AM.match(subject) or (not intent.subject.strip() and _ABOUT_HOW_THEY_ARE.search(text)))
    if asks_how_they_are:
        subject, span = "", None
    elif not subject or subject.lower() in _POINTS_ELSEWHERE or not has_telling_word(subject):
        return refuse(WHICH_WORDS)
    if len(subject.split()) > MOST_WORDS_IN_A_FACT:
        return refuse("that is a lot to keep word for word. Tell me the main point: remember that ...")
    if intent.intent == "remember":
        before = text[request[1] if request[1] <= span[0] else 0:span[0]]
        if _CHANGES_THE_MEANING.search(re.split(r"[.!?;]", before)[-1].strip()):
            return refuse(WHICH_WORDS)
        named = _days(subject, today) or _days(intent.when if _tidy_message(intent.when).lower() in text.lower() else "", today)
        day = named[0][1] if len(named) == 1 and named[0][1] >= today else None
        return Decision("remember", subject, day, intent.note_type, text)

    if REPEATS.search(text[request[0]:]):
        return refuse(ONE_AT_A_TIME)
    # "How it went" is asked after the event. Gemini's reading counts too, so paraphrases such as "afterwards" work,
    # but only the day moves, and only when the event day is really named in the message.
    purpose = "how_it_went" if intent.asks_how_it_went or HOW_IT_WENT.search(text[request[0]:]) else "check_in"
    named_before_request = {day for place, day in _days(text, today) if place < request[0]}
    no_day_of_its_own = not any(place >= request[0] for place, _ in _days(text, today))
    if purpose == "how_it_went" and no_day_of_its_own and len(named_before_request) == 1 and None not in named_before_request:
        (event,) = named_before_request
        if event >= today:  # "I have an interview tomorrow. Ask me how it went." is asked the day after it
            return Decision("check_in", subject, event + timedelta(days=1), intent.note_type, text, needs_a_day=False,
                            event_date=event, purpose=purpose)
    day, problem = _choose_day(intent.when, text, request, span, today)
    event_date = None
    if purpose == "how_it_went" and day and no_day_of_its_own and intent.when.strip():
        day, event_date = day + timedelta(days=1), day  # Gemini named the event day in "when". With no day at all, nothing moves
    return Decision("check_in", subject, day, intent.note_type, text, problem, needs_a_day=problem == WHICH_DAY,
                    event_date=event_date, purpose=purpose)


def _days(text: str, today: date) -> list[tuple[int, date | None]]:
    """Every day named, with its place in the text. A day that does not exist is None."""
    return [(found.start(), find_day(found.group(0).strip().lower(), today)) for found in re.finditer(rf"(?<![\w-]){WHEN}(?![\w-])", text, re.I)]


def _choose_day(when: str, text: str, request: tuple[int, int], span: tuple[int, int] | None, today: date) -> tuple[date | None, str]:
    """The day to ask, or a question. Gemini's choice counts only if the message bears it out."""
    when = _tidy_message(when).strip(" .,!?:;")
    everywhere = _days(text, today)
    outside = [(place, day) for place, day in everywhere if not (span and span[0] <= place < span[1])]
    with_the_request = {day for place, day in outside if place >= request[0]}
    if not when:
        # A day they mentioned, which Gemini did not take as the day to ask, is not ours to choose either.
        if everywhere or SOME_OTHER_DAY.search(text[request[0]:]):
            return None, WHICH_DAY
        return today, ""  # no day at all means the next time Baymaxz is opened
    chosen = {day for _, day in _days(when, today)} if when.lower() in text.lower() else set()
    if len(chosen) != 1 or None in chosen or (with_the_request and with_the_request != chosen):
        return None, WHICH_DAY
    day = chosen.pop()
    return (None, "that day has already passed") if day < today else (day, "")


def read_only_a_day(message: str, today: date) -> date | None:
    """The answer to "which day?", if the message is nothing more than a day."""
    text = re.sub(r"^(?:ok(?:ay)?|um|maybe|ask me|how about|on second thought)[, ]+|,? (?:please|thanks|thank you)$", "", _tidy_message(message).strip(" .,!?"), flags=re.I)
    day = find_day(text.lower(), today) if re.fullmatch(WHEN, text, re.I) else None
    return day if day and day >= today else None


def save(decision: Decision, saved_memory, had_crisis: bool) -> str:
    """Save through the same rules as the commands, and return the line to show."""
    if decision.problem:
        return not_saved(decision.problem)
    suggested = decision.note_type if decision.note_type in ("health", "breakup", "bereavement") else None  # it may add protection, never remove it

    def work(store: MemoryStore) -> tuple[Memory | None, bool]:
        if decision.intent == "check_in":
            return store.save_check_in(decision.subject, decision.said, decision.day, conversation_had_crisis=had_crisis, suggested=suggested,
                                       event_date=decision.event_date, purpose=decision.purpose)
        return store.save_fact(decision.subject, decision.said, conversation_had_crisis=had_crisis, day=decision.day, suggested=suggested)

    try:
        memory, is_new = saved_memory.save(work)
    except MemoryRefused as reason:
        return not_saved(str(reason))
    if not is_new:
        return not_saved("I already have that. /memory shows it")
    if decision.intent == "check_in":
        return saved_check_in(memory, decision.day, saved_memory.today, decision.purpose)
    return saved_fact(memory)


def not_saved(reason: str) -> str:
    reason = reason.strip()
    return f"[Not saved: {reason[:-1] if reason.endswith('.') and not reason.endswith('...') else reason}]"


def saved_check_in(memory: Memory | None, day: date, today: date, purpose: str = "check_in") -> str:
    when = "the next time you open me" if day <= today else day_name(day)
    if purpose == "how_it_went":
        return f"[Saved: {_quote(memory)}, I'll ask how it went from {when}]"
    return f"[Saved: {_quote(memory)}, I'll ask from {when}]"


def saved_fact(memory: Memory) -> str:
    if memory.topic == "plans" and memory.event_date:
        what_happens = f"I'll ask how it went after {day_name(date.fromisoformat(memory.event_date))}"
    elif memory.topic == "unsure":
        what_happens = f"I won't use it in replies unless you type /memory use {memory.memory_id}"
    elif memory.is_protected:
        what_happens = "I'll never bring it up first"
    else:
        what_happens = "I may use it when it fits, but I won't ask about it"
    return f"[Saved: {_quote(memory)}, {what_happens}]"


def _quote(memory: Memory | None) -> str:
    return f'"{memory.fact_text.rstrip(".")}"' if memory else "a check-in"
