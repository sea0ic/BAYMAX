"""Phase 6: Baymaxz reaches out on his own at a morning and an evening time you choose.

A check-in asks a few gentle questions and is answered in the ordinary conversation. Nothing it asks is stored as a
health record: the answers are only what you say in the chat, as before. Check-ins happen only while the program is
open. Quiet hours and snoozing are yours to set.
"""

import re
import threading
from datetime import datetime, time, timedelta
from typing import Callable

DEFAULT_MORNING = time(8, 30)
DEFAULT_EVENING = time(20, 30)
DEFAULT_QUIET = (time(22, 0), time(7, 0))
WINDOW = timedelta(hours=3)  # a check-in that is this late for its time is skipped, so a restart at night does not greet you with "good morning"
DEFAULT_SNOOZE_MINUTES = 30
MORNING_PROMPT = ("Good morning. How are you feeling this morning, on a scale of 1 to 10? "
                  "And have you had some water yet?")
EVENING_PROMPT = ("Good evening. How has today been, on a scale of 1 to 10? "
                  "Is anything hurting, and if so, how much on a scale of 1 to 10?")
PROMPTS = {"morning": MORNING_PROMPT, "evening": EVENING_PROMPT}
_CLOCK = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def parse_clock(text: str, default: time) -> time:
    """"08:30" becomes a time. Anything else gives the default, so a typo in .env does not stop the program."""
    match = _CLOCK.match(text.strip())
    return time(int(match.group(1)), int(match.group(2))) if match else default


def parse_quiet_hours(text: str) -> tuple[time, time]:
    """"22:00-07:00" becomes a start and an end. Anything else gives the default."""
    parts = text.split("-")
    if len(parts) != 2:
        return DEFAULT_QUIET
    return parse_clock(parts[0], DEFAULT_QUIET[0]), parse_clock(parts[1], DEFAULT_QUIET[1])


def in_quiet_hours(now: time, start: time, end: time) -> bool:
    """True between start and end. The period may cross midnight, as 22:00 to 07:00 does. Equal times mean no quiet hours."""
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end


class Routines:
    def __init__(self, deliver: Callable[[str, str], None], morning: time = DEFAULT_MORNING, evening: time = DEFAULT_EVENING,
                 quiet: tuple[time, time] = DEFAULT_QUIET, enabled: bool = True):
        self.enabled = enabled
        self.morning = morning
        self.evening = evening
        self.quiet_start, self.quiet_end = quiet
        self._deliver = deliver  # called with (kind, prompt) from the scheduler's thread
        self._asked: set[tuple[object, str]] = set()  # (date, kind) already asked, so each happens once a day
        self._snoozed_until: datetime | None = None
        self._last_asked: tuple[object, str] | None = None
        self._lock = threading.Lock()
        self._scheduler = None

    def due(self, now: datetime) -> str | None:
        """The check-in that is due now, if any. Pure: it changes nothing."""
        if not self.enabled or (self._snoozed_until and now < self._snoozed_until):
            return None
        if in_quiet_hours(now.time(), self.quiet_start, self.quiet_end):
            return None
        for kind, at in (("morning", self.morning), ("evening", self.evening)):
            scheduled = datetime.combine(now.date(), at, tzinfo=now.tzinfo)
            if (now.date(), kind) not in self._asked and scheduled <= now < scheduled + WINDOW:
                return kind
        return None

    def tick(self, now: datetime) -> str | None:
        """Ask the due check-in, if there is one. Called once a minute by the scheduler, and by tests."""
        with self._lock:
            kind = self.due(now)
            if kind is None:
                return None
            self._asked.add((now.date(), kind))
            self._last_asked = (now.date(), kind)
        self._deliver(kind, PROMPTS[kind])
        return kind

    def snooze(self, now: datetime, minutes: int = DEFAULT_SNOOZE_MINUTES) -> bool:
        """Not now: the check-in just asked comes back after this many minutes, if its window has not passed. False if none was just asked."""
        with self._lock:
            if self._last_asked is None:
                return False
            self._asked.discard(self._last_asked)
            self._last_asked = None
            self._snoozed_until = now + timedelta(minutes=minutes)
            return True

    def start(self) -> None:
        if not self.enabled or self._scheduler is not None:
            return
        from apscheduler.schedulers.background import BackgroundScheduler

        self._scheduler = BackgroundScheduler()
        self._scheduler.add_job(lambda: self.tick(datetime.now().astimezone()), "interval", minutes=1, id="check_ins")
        self._scheduler.start()

    def stop(self) -> None:
        if self._scheduler is not None:
            self._scheduler.shutdown(wait=False)
            self._scheduler = None
