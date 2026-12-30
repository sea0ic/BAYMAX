"""Understand "ask me about my knee on Friday" and "check in with me tomorrow", on this computer.

Baymaxz cannot start a conversation, so a check-in appears in his greeting the next time he is opened on or after that day.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

from baymaxz.memory import find_date

WHICH_DAY = "Which day? For example: check in with me on Friday. Or: ask me about my interview tomorrow."
ONE_AT_A_TIME = "I can only check in once each time you ask, so please name one day. For example: check in with me on Friday."
ALREADY_PAST = "That day has already passed, so I didn't save a check-in."

_WEEKDAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "ten": 10}
_DAY = "|".join(_WEEKDAYS)
_MONTH = "january|february|march|april|may|june|july|august|september|october|november|december"
WHEN = (
    rf"(?:next time(?: (?:we|i) (?:talk|speak|chat|meet|open you|start you|see you))?|next week|next (?:{_DAY})|in (?:\d{{1,3}}|{'|'.join(_NUMBERS)}) (?:days?|weeks?)|"
    rf"(?:(?:on|this) )?(?:{_DAY})(?: (?:morning|afternoon|evening|night))?|tomorrow(?: (?:morning|afternoon|evening|night))?|today|tonight|"
    rf"(?:on )?\d{{4}}-\d{{2}}-\d{{2}}|(?:on )?(?:the )?\d{{1,2}}(?:st|nd|rd|th)?(?: of)? (?:{_MONTH})(?: \d{{4}})?|(?:on )?(?:{_MONTH}) \d{{1,2}}(?:st|nd|rd|th)?(?:,? \d{{4}})?)")
_WHEN_AT_THE_END = re.compile(rf"(?:^|\s){WHEN}$", re.I)
_WHEN_AT_THE_START = re.compile(rf"^{WHEN}(?=\s|$)", re.I)
_POLITE = r"^(?:(?:hey|hi|ok|okay|and|so|baymaxz|please|can you|could you|will you|would you|yes|yeah|i want you to|i need you to|i'd like you to|i would like you to),? )*"
# "Remember about my interview" is someone hoping to be asked about it. Without a day, that means the next time.
_WANTS_TO_BE_ASKED = re.compile(
    _POLITE + r"(?:(?:remember|don't forget|dont forget) to (?P<verb>ask me|check (?:back )?(?:in )?(?:with|on) me)|(?:remember|don't forget|dont forget|remind me) (?=about ))\s*(?P<rest>.*)$", re.I | re.S)
_REQUEST = re.compile(_POLITE + r"(?P<verb>check (?:back )?(?:in )?(?:with|on) me|ask me)\b[,:]?\s*(?P<rest>.*)$", re.I | re.S)
SOME_OTHER_DAY = re.compile(r"\b(?:later|soon|sometime|someday|after|when|before|once|until)\b", re.I)  # a day was meant, but not one we can read
# "Ask me how it went" asks about an event that has happened, so it is asked the day after the event.
HOW_IT_WENT = re.compile(r"\bhow\b[^.!?]{0,30}?\b(?:went|goes)\b|\bhow (?:did|does) (?:it|that|everything) go\b", re.I)
REPEATS = re.compile(r"\b(?:every|each|daily|weekly|regularly|always)\b", re.I)
HOW_I_AM = re.compile(r"^(?:(?:about|on|to see|and ask|and see) )?how (?:i am|i'm|im|i feel|i'm feeling|im feeling|i am feeling|i'm doing|im doing|i am doing|things are|things are going|it's going|its going)(?: doing| feeling)?$", re.I)
_ABOUT = re.compile(r"^(?:about|regarding) (?P<subject>.+)$", re.I | re.S)
_HOW_IT_WENT = re.compile(r"^(?:(?:and ask|to ask|to see|and see) )?how (?P<subject>(?:my|our|the) .+?) (?:is|are|was|were|went|goes|go|feels?|felt|is going|are going|is doing|are doing)$", re.I | re.S)


@dataclass(frozen=True)
class CheckInRequest:
    """What the person asked for. "problem" is an answer to show instead of saving anything."""
    day: date | None = None
    subject: str = ""  # their own words, or nothing for "just ask how I am"
    problem: str = ""


def read_check_in_request(message: str, today: date) -> CheckInRequest | None:
    """Return None if the message is ordinary talk, such as "ask me anything"."""
    message = " ".join(message.replace("\u2019", "'").split())
    hopes_to_be_asked = _WANTS_TO_BE_ASKED.match(message)
    found = hopes_to_be_asked or _REQUEST.match(message)
    if not found:
        return None
    checks_in = bool(hopes_to_be_asked) or not found["verb"].lower().startswith("ask")
    rest = _tidy(found["rest"])
    when = _WHEN_AT_THE_END.search(rest) or _WHEN_AT_THE_START.search(rest)
    rest = _tidy(rest[:when.start()] + " " + rest[when.end():]) if when else rest
    how_i_am, about = bool(HOW_I_AM.match(rest)), _ABOUT.match(rest) or _HOW_IT_WENT.match(rest)
    if REPEATS.search(rest):
        return CheckInRequest(problem=ONE_AT_A_TIME) if checks_in or about or how_i_am else None
    if not when and hopes_to_be_asked and (about or how_i_am) and not SOME_OTHER_DAY.search(rest):
        return CheckInRequest(today, about["subject"].strip() if about and not how_i_am else "")
    if not when:
        return CheckInRequest(problem=WHICH_DAY) if checks_in else None
    # "Ask me tomorrow" puts off a question, and "ask me about my day today" is meant for now.
    if not (how_i_am or about) and (rest or not checks_in):
        return CheckInRequest(problem=WHICH_DAY) if checks_in else None
    day = find_day(when.group(0).strip().lower(), today)
    if not checks_in and day == today and not when.group(0).strip().lower().startswith("next time"):
        return None
    if day is None:
        return CheckInRequest(problem=WHICH_DAY)
    if day < today:
        return CheckInRequest(problem=ALREADY_PAST)
    return CheckInRequest(day, "" if how_i_am or not about else about["subject"].strip())


def _tidy(text: str) -> str:
    text = " ".join(text.split()).strip(" .,!?:;")
    return re.sub(r",? (?:please|thanks|thank you)$|^please ", "", text, flags=re.I).strip(" .,!?:;")


def find_day(when: str, today: date) -> date | None:
    if when.startswith("next time"):
        return today
    if when == "next week":
        return today + timedelta(days=7)
    if found := re.fullmatch(r"in (\w+) (day|week)s?", when):
        count = int(found[1]) if found[1].isdigit() else _NUMBERS[found[1]]
        return today + timedelta(days=count * (7 if found[2] == "week" else 1))
    if found := re.fullmatch(rf"next ({_DAY})", when):
        return today + timedelta(days=7 - today.weekday() + _WEEKDAYS.index(found[1]))
    if found := re.search(rf"\b({_DAY})\b", when):
        when = f"on {found[1]}"
    return find_date(when, today)


def day_name(day: date) -> str:
    return f"{day:%A} {day.isoformat()}"
