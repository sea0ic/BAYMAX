"""Decide how Baymaxz answers: local safety first, then Gemini, then a check of the reply."""

import re
from dataclasses import dataclass, replace

from baymaxz import health_consent
from baymaxz import safety_replies
from baymaxz.gemini_brain import EXAMPLE_LINES, BrainUnavailable
from baymaxz.knowledge import find_notes, names_in, notes_for_prompt
from baymaxz.local_safety_check import (
    PAIN_WORD, PHYSICAL_WORD, SafetyLevel, check_message, clearly_denies_crisis, is_clearly_a_symptom, normalise, says_they_are_safe)
from baymaxz import memory
from baymaxz.memory import CheckIn, Recalled, is_worth_offering_to_remember, mentions_held_back
from baymaxz import remember_intent
from baymaxz.modes import (
    ASKS_FOR_THOUGHTS, CHOOSING_GUIDANCE, CHOOSING_GUIDANCE_LITTLE_SAID, FRESH_NEWS_GUIDANCE, GUIDANCE, LITTLE_SAID_WORDS, MODES_GEMINI_CHOOSES, NEWS, UNKNOWN_CAUSE_GUIDANCE, WANTS_RESEARCH, WANTS_TO_BE_HEARD, WINDING_DOWN,
    Mode, asks_about_the_world, asks_for_help, asks_why_without_a_cause, choose_clear_mode, has_said_little, is_fresh_news, is_winding_down, words_for)
from baymaxz.reply_check import (
    GENERIC_VERDICT, GIVES_ADVICE, SAFE_FALLBACK_REPLY, USE_RARELY, AllowedSources, ReplyProblems, break_into_paragraphs, drop_mood_scale, find_reply_problems, keep_sentences, limit_questions, recites,
    remove_advice, remove_generic_verdicts, remove_problem_sentences, split_sentences, tidy_reply)
from baymaxz.settings import Settings
from baymaxz.situations import loneliness

MAXIMUM_REMEMBERED_MESSAGES = 60  # thirty exchanges, so patterns within a conversation stay visible
MODEL_NOTICED_DANGER = re.compile(
    r"\b(?:suicid\w*|crisis line|helpline|ending your life|hurt(?:ing)? yourself|harm(?:ing)? yourself|emergency (?:services|number|help|room|care)|call an ambulance|urgent (?:care|help|medical))\b", re.I)
REPLIES_BEFORE_RESEARCH = 2  # about something new, Baymaxz listens before he mentions any study
WORDS_IN_A_REPEATED_LINE = 8
WORDS_WITH_SUBSTANCE = 60
WORDS_IN_A_SHORT_ANSWER = 3
MESSAGES_ABOUT_THE_OPENING = 3
PRIVATE_OPENING_GUIDANCE = (
    "HOW YOU OPENED\nYou began this conversation by asking about something private, because they asked you to. You are not told what it was. They may be answering that. "
    "Respond only to what they say now. Never guess what it is, and do not say that you do not know.")
SAVED_FACTS_GUIDANCE = (
    "SAVED FACTS\nThe person asked you to remember these in earlier conversations. They are in the person's own words, so \"my\" means theirs. "
    "Use one only if it helps you answer this message, and leave the rest out. Say no more than the fact says, and do not announce that you remember. "
    "A fact can be out of date: if it was saved months ago, or its date has passed, ask whether it still holds instead of treating it as current.")
QUIET_REPLY = "I'm right here, listening."
URGENT_LEVELS = {SafetyLevel.CRISIS, SafetyLevel.POSSIBLE_OVERDOSE, SafetyLevel.RED_FLAG}
# The levels whose fixed reply suggests seeing a doctor (not an emergency). Declining one quiets the cross-day trend.
DOCTOR_NUDGE_LEVELS = {SafetyLevel.SEVERE_PAIN, SafetyLevel.HIGH_PAIN, SafetyLevel.WORSENING}
# A clear "no" to a doctor nudge, read on normalised text. Only checked right after Baymaxz suggested a doctor,
# so a plain "no" is safe to treat as declining. When unsure we do not record it, and the nudge may come again.
_DECLINES_A_DOCTOR = re.compile(
    r"^(?:no|nope|nah)\b"
    r"|\bno (?:thanks|thank you|doctor|doctors|gp|need)\b"
    r"|\bnot (?:now|today|yet|gonna|going to)\b"
    r"|\bmaybe (?:later|another time|some other time)\b"
    r"|\b(?:id|i would)? ?rather not\b"
    r"|\b(?:dont|do not|wont|will not) (?:see|go|visit|call|contact|bother|want|need)\b"
    r"|\b(?:cant|cannot) afford\b"
    r"|\b(?:ill|i will|im|i am) (?:be )?(?:fine|okay|ok|alright)\b"
    r"|\bill (?:manage|cope|be alright)\b")
# If they are actually taking it up, it is not a decline, even if the words above appear ("no need, I already booked").
_ACCEPTS_A_DOCTOR = re.compile(
    r"\b(?:booked|an appointment|ill go|i will go|ill call|i will call|i called|ive called|i went|i saw|ill see|i will see|going to go|will book)\b")


def _declines_a_doctor(message: str) -> bool:
    text = normalise(message)
    return bool(_DECLINES_A_DOCTOR.search(text)) and not _ACCEPTS_A_DOCTOR.search(text)


@dataclass(frozen=True)
class Reply:
    text: str
    source: str  # "local safety", "Gemini", "Gemini safety label, fixed reply", "local fallback" or "Gemini unavailable"
    show_help_details: bool = False
    notes_offered: tuple[str, ...] = ()  # reviewed notes given to Gemini for this reply
    situation: str = ""  # the situation file used, if any
    mode: Mode | None = None  # None when a fixed reply or a situation file answered
    facts_offered: tuple[str, ...] = ()  # saved facts given to Gemini for this reply
    offer_to_remember: bool = False  # tell the person that "remember this" would keep what they just said
    saved_notes: tuple[str, ...] = ()  # breakup or bereavement facts the person raised: shown on this computer, never sent
    memory_line: str = ""  # "[Saved: ...]" or "[Not saved: ...]", written on this computer
    faults_found: tuple[str, ...] = ()  # style faults left, or sentences removed, after the retry


@dataclass(frozen=True)
class Draft:
    """One answer from Gemini, already checked."""
    danger: str
    mode: Mode
    text: str
    problems: ReplyProblems
    allowed: AllowedSources
    words_off_target: int

    @property
    def faultiness(self) -> tuple[int, int, int]:
        return len(self.problems.unsafe), len(self.problems.all), self.words_off_target


SAFETY_SOURCES = ("local safety", "Gemini safety label, fixed reply")  # replies that are not an answer to a follow-up


class Conversation:
    """One conversation. Nothing it holds is written to the memory file."""

    def __init__(self, settings: Settings, brain, saved_memory=None, saved_health=None, consent=None):
        self._saved_memory = saved_memory
        self._saved_health = saved_health  # a SavedHealth, or None when health logging is not wired in
        self._consent = consent  # a ConsentStore, or None: without it there is no prompt and no plain-language control
        self._awaiting_consent_answer = False  # the last reply asked the one-time consent question
        self._awaiting_delete_confirm = False  # the last reply asked to confirm erasing the health log
        self._pending_health_note: str | None = None  # a health note to keep if they agree to turn logging on next
        self._turn_pain_score: int | None = None  # the pain score read from this turn's message, for the date tracker
        self._had_crisis = False
        self._opened_with = ""  # the past plan or check-in Baymaxz asked about when he said hello
        self._private_opening = ""  # a check-in on a protected subject. Never sent to Gemini
        self._opening_may_be_physical = False
        self._notes_already_shown: set[int] = set()
        self._has_offered_to_remember = False
        self._last_message = ""
        self._heard_request: remember_intent.RememberIntent | None = None  # from Gemini, for the current message only
        self._waiting_for_a_day: remember_intent.Decision | None = None  # Baymaxz asked "which day?"
        self._settings = settings
        self._brain = brain
        self._history: list[tuple[str, str]] = []  # the only text that can be sent to Gemini
        self._last_reply = ""
        self._latest_pain_score: int | None = None
        self._user_just_mentioned_pain = False
        self._just_suggested_a_doctor = False  # the last reply suggested a doctor, so the next message may decline it
        self._waiting_for_crisis_answer = False
        self._urgent_help_needed = False
        self._is_emotional_crisis = False
        self._follow_ups_shown = 0
        self._be_extra_gentle = False
        self._asked_for_help_last_time = False
        self._talked_about_loneliness = False
        self._asked_why_lonely = False
        self._last_reply_had_question = False
        self._wants_to_be_heard = False
        self._replies_about_this = 0  # since the conversation, or a new piece of news, began
        self._asked_what_happens = False
        self._presented_request_ids: list[int] = []  # follow-ups Baymaxz asked in the greeting, until the person answers
        self._follow_up_offer: int | None = None  # memory number Baymaxz asked whether to follow up on, until the next message

    @property
    def last_message(self) -> str:
        return self._last_message

    @property
    def had_crisis(self) -> bool:
        return self._had_crisis or self._be_extra_gentle

    @property
    def urgent_help_needed(self) -> bool:
        return self._urgent_help_needed or self._waiting_for_crisis_answer

    def greet(self) -> str:
        """Say hello, with any check-in the person asked for, or ask once how a past plan went.

        Written here, not by Gemini, so it is asked exactly once and a protected subject stays on this computer."""
        check_ins = self._saved_memory.take_due_check_ins() if self._saved_memory else []
        if check_ins:
            self._presented_request_ids = [check_in.request_id for check_in in check_ins if check_in.request_id is not None]
            return self._greet_with(check_ins)
        plan = self._saved_memory.take_plan_to_ask_about() if self._saved_memory else None
        if not plan:
            return "Hello, I'm Baymaxz. How are you today?"
        self._opened_with = plan
        self._last_reply_had_question = True
        return f"Hello, it's Baymaxz. You asked me to remember this: \"{plan.rstrip('.')}.\" How did it go?"

    def _greet_with(self, check_ins: list[CheckIn]) -> str:
        self._last_reply_had_question = True
        memories = list({check_in.memory.memory_id: check_in.memory for check_in in check_ins if check_in.memory}.values())
        if not memories:
            return "Hello, it's Baymaxz. You asked me to check in. How are you today?"
        subjects = [memory.fact_text.rstrip(".") for memory in memories]
        if any(memory.is_protected for memory in memories):
            self._private_opening = " ".join(subjects)
            # "Worse" may be about a symptom, though the answer never says so. Anything unclear counts as possible.
            self._opening_may_be_physical = any(memory.topic in ("health", "unsure") for memory in memories)
        else:
            self._opened_with = "; ".join(subjects)
        quoted = " and ".join(f'"{subject}"' for subject in subjects)
        if all(check_in.purpose == "how_it_went" for check_in in check_ins):
            greeting = f"Hello, it's Baymaxz. Earlier you told me {quoted}. How did it go?"
        else:
            greeting = f"Hello, it's Baymaxz. You asked me to check in about {quoted}. How are things with that now?"
        self._last_reply = greeting  # so that a number given in answer to a question about pain counts as a pain score
        return greeting

    def respond(self, message: str) -> Reply:
        self._last_message = message
        reply = self._choose_reply(message)
        reply = self._maybe_consent_prompt(message, reply)
        self._settle_presented_follow_ups(message, reply)
        self._last_reply = reply.text
        self._last_reply_had_question = "?" in reply.text
        return reply

    def _settle_presented_follow_ups(self, message: str, reply: Reply) -> None:
        """The person answered what Baymaxz asked in the greeting: it is completed. "Not now" moves it to tomorrow.
        A safety reply is not an answer, so it is left presented: it is never asked again, and never counted as done."""
        if not self._presented_request_ids or self._saved_memory is None:
            return
        request_ids, self._presented_request_ids = self._presented_request_ids, []
        if self.urgent_help_needed or reply.source in SAFETY_SOURCES:
            return
        self._saved_memory.settle_check_ins(request_ids, not_now=memory.declines(message))

    def offer_next_session_follow_up(self, memory_id: int) -> None:
        self._follow_up_offer = memory_id

    def take_follow_up_offer(self) -> int | None:
        """The memory Baymaxz asked about, for the very next message only."""
        offer, self._follow_up_offer = self._follow_up_offer, None
        return offer

    def _with_memory_line(self, message: str, reply: Reply) -> Reply:
        """Act on a request to remember, after every safety check. Danger never gets a line about memory."""
        if self._saved_memory is None or self.urgent_help_needed or reply.source == "Gemini safety label, fixed reply":
            return reply
        if self._heard_request:
            decision = remember_intent.decide(self._heard_request, message, self._saved_memory.today)
            health_line = self.save_health_remember(decision.subject) if decision.intent == "remember" and not decision.problem else None
            if health_line is not None:  # a health note goes to the health log, not the facts memory
                if self._pending_health_note is not None and reply.mode is not Mode.SAFETY:
                    reply = replace(reply, text=limit_questions(reply.text, 0) or QUIET_REPLY)  # the offer is the only question
                return replace(reply, memory_line=health_line, offer_to_remember=False)
            line = remember_intent.save(decision, self._saved_memory, self.had_crisis)
            if decision.needs_a_day and self._saved_memory.is_on and not self.had_crisis:
                self._waiting_for_a_day = decision
                if reply.mode is not Mode.SAFETY:  # one question at a time
                    reply = replace(reply, text=limit_questions(reply.text, 0) or QUIET_REPLY)
        elif remember_intent.plainly_asks(message):  # they asked, and Gemini did not notice or could not answer
            line = remember_intent.not_saved(remember_intent.WHICH_WORDS)
        else:
            return reply
        return replace(reply, memory_line=line, offer_to_remember=False)

    def _save_for_the_day_they_named(self, decision: remember_intent.Decision, day) -> Reply:
        line = remember_intent.save(replace(decision, day=day, problem="", needs_a_day=False), self._saved_memory, self.had_crisis)
        return Reply("Thanks, that's clear now." if line.startswith("[Saved") else "Thanks for telling me the day.", "local memory", memory_line=line)

    def _choose_reply(self, message: str) -> Reply:
        just_nudged, self._just_suggested_a_doctor = self._just_suggested_a_doctor, False
        if just_nudged and _declines_a_doctor(message) and self._saved_health is not None and self._saved_health.is_on:
            self._saved_health.record_nudge_decline()  # de-nagging: the cross-day trend will now stay quiet for a week
        waiting, self._waiting_for_a_day, self._heard_request = self._waiting_for_a_day, None, None
        previous_pain_score = self._latest_pain_score
        pain_is_the_topic = self._just_asked_about_pain() or self._user_just_mentioned_pain
        result = check_message(message, pain_is_the_topic, previous_pain_score)
        self._turn_pain_score = result.pain_score
        self._user_just_mentioned_pain = result.pain_score is not None or bool(PAIN_WORD.search(normalise(message)))
        if result.pain_score is not None:
            self._latest_pain_score = result.pain_score
            self._log_pain_entry(result)

        # A pending delete or consent answer is resolved here, for this one reply only. A safety turn is never
        # either answer: it is consumed, the safe default is taken (cancel / defer), and the safety reply stands.
        if self._consent is not None:
            on_a_safe_turn = (result.level is SafetyLevel.NORMAL
                              and not self._waiting_for_crisis_answer and not self._urgent_help_needed)
            pending = self._resolve_pending_health(message, on_a_safe_turn)
            if pending is not None:
                return pending

        if result.level in URGENT_LEVELS:
            return self._start_urgent_help(result.level)
        if self._waiting_for_crisis_answer:
            self._waiting_for_crisis_answer = False
            self._be_extra_gentle = True
            if clearly_denies_crisis(message):
                return self._local(safety_replies.NOT_A_CRISIS_REPLY)
            return self._start_urgent_help(SafetyLevel.CRISIS)  # anything but a clear no gets help
        if self._urgent_help_needed:
            return self._continue_urgent_help(message)
        if result.level is SafetyLevel.UNCLEAR_CRISIS:
            self._waiting_for_crisis_answer = self._had_crisis = True
            return self._local(self._fixed(result.level), show_help=True)
        if result.level is SafetyLevel.NORMAL and result.pain_score is not None and self._pain_trend_suggests_a_doctor():
            # A single day looked fine, but pain has been building across days (SAFETY section 6). Nudge toward a doctor.
            result = replace(result, level=SafetyLevel.WORSENING)
        if result.level is not SafetyLevel.NORMAL:
            text = safety_replies.safety_reply(result.level, self._settings, result.pain_score, previous_pain_score)
            self._remember(message, text)
            self._just_suggested_a_doctor = result.level in DOCTOR_NUDGE_LEVELS
            return self._local(text, show_help=result.level is SafetyLevel.SEVERE_PAIN)
        if self._consent is not None:  # a plain-language command to turn logging on, off, never-ask, or delete
            control = self._handle_health_control(message)
            if control is not None:
                return control
        day = remember_intent.read_only_a_day(message, self._saved_memory.today) if waiting else None
        if day:
            return self._save_for_the_day_they_named(waiting, day)
        return self._with_memory_line(message, self._ask_brain(message, result.pain_score))

    def _log_pain_entry(self, result) -> None:
        """Record a pain score locally, when health logging is on. Never sent anywhere."""
        if self._saved_health is None or not self._saved_health.is_on:
            return
        help_suggested = result.level in (SafetyLevel.HIGH_PAIN, SafetyLevel.SEVERE_PAIN, SafetyLevel.WORSENING)
        self._saved_health.log_pain(result.pain_score, help_suggested=help_suggested)

    def _pain_trend_suggests_a_doctor(self) -> bool:
        if self._saved_health is None or not self._saved_health.is_on:
            return False
        if self._saved_health.nudge_declined_recently():
            return False  # de-nagging: they declined recently. A high score today still fires through the safety check.
        return self._saved_health.pain_trend().suggests_a_doctor

    # The consent flow and plain-language control of the health log. All wording here is written locally, never by
    # Gemini, and neither the health data nor the consent state (dates, cooldown, state) is ever put in a prompt.

    def _resolve_pending_health(self, message: str, on_a_safe_turn: bool) -> Reply | None:
        """Answer a pending consent question, delete confirmation, or offer to keep a health note after opt-in.
        Returns a reply, or None to carry on normally. Only one of the three is ever pending at a time."""
        if self._pending_health_note is not None:
            note, self._pending_health_note = self._pending_health_note, None
            if not on_a_safe_turn:
                return None  # a crisis or symptom reply is never a yes; drop the note, let the safety reply stand
            answer = health_consent.consent_answer(message)
            if answer == "yes" and self._consent.state != "never_ask":
                self._consent.grant()
                if self._saved_health is not None:
                    self._saved_health.switch(True)
                saved = self._saved_health is not None and self._saved_health.add_note(note)
                return self._local_note("Okay, health logging is on, and I've kept that in your private health log on "
                                        "this computer — never sent to Gemini." if saved else
                                        "Health logging is on now, but I couldn't save that note. Tell me again and I'll keep it.")
            if answer == "never":
                self._consent.never_ask()
                return self._local_note(health_consent.NEVER_REPLY)
            if answer == "no":
                self._consent.decline_for_now()
                return self._local_note("Okay, I won't keep it. You can say \"start health logging\" whenever you like.")
            return None  # a topic change (or a casual yes under never_ask): save nothing, answer their message normally
        if self._awaiting_delete_confirm:
            self._awaiting_delete_confirm = False
            if not on_a_safe_turn:
                return None  # a safety turn cancels the pending delete; the safety reply will stand
            if health_consent.confirms_delete(message):
                return self._erase_all_health()
            return self._local_note(health_consent.DELETE_CANCELLED_REPLY)
        if self._awaiting_consent_answer:
            self._awaiting_consent_answer = False
            if not on_a_safe_turn:
                self._consent.decline_for_now()  # a crisis or symptom reply is never a yes; defer and let safety reply
                return None
            answer = health_consent.consent_answer(message)
            if answer == "yes":
                self._consent.grant()
                if self._saved_health is not None:
                    self._saved_health.switch(True)
                return self._local_note(health_consent.GRANTED_REPLY)
            if answer == "never":
                self._consent.never_ask()
                return self._local_note(health_consent.NEVER_REPLY)
            if answer == "no":
                self._consent.decline_for_now()
                return self._local_note(health_consent.NOT_NOW_REPLY)
            self._consent.decline_for_now()  # a topic change: don't nag, answer their new message normally
            return None
        return None

    def _handle_health_control(self, message: str) -> Reply | None:
        """A plain-language command to control logging, honoured deterministically. None if it was not one."""
        intent = health_consent.control_intent(message)
        if intent is None:
            return None
        if intent == "on":
            if self._saved_health is not None:
                self._saved_health.switch(True)
            self._consent.grant()
            return self._local_note(health_consent.TURNED_ON_REPLY)
        if intent == "off":
            if self._saved_health is not None:
                self._saved_health.switch(False)
            self._consent.note_logging_off()
            return self._local_note(health_consent.TURNED_OFF_REPLY)
        if intent == "never":
            self._consent.never_ask()
            return self._local_note(health_consent.NEVER_REPLY)
        # "delete": never erase without a confirmation, even by plain words.
        has_log = self._saved_health is not None and self._saved_health.has_any()
        health_memories = self.count_health_memories()
        if not has_log and not health_memories:
            return self._local_note("There's nothing in your health log to delete.")
        self.arm_delete_confirmation()
        return self._local_note(health_consent.delete_confirm_prompt(health_memories))

    def _erase_all_health(self) -> Reply:
        """Erase the health log AND any health-topic notes in the facts memory, then report both counts truthfully."""
        removed = self._saved_health.delete_all() if self._saved_health else None
        removed_memories = self.forget_health_memories()
        self._consent.clear_complaint_days()
        if removed is None:
            return self._local_note("I couldn't open the health log, so nothing was deleted.")
        phrase = health_consent.health_notes_phrase(removed_memories)
        extra = f" and {phrase} from general memory" if phrase else ""
        return self._local_note(f"Done — I've erased your health log ({removed} "
                                f"{'entry' if removed == 1 else 'entries'}{extra}). That can't be undone. "
                                f"{self._logging_state_note()}")

    def count_health_memories(self) -> int:
        """How many health-topic notes are in the facts memory (0 if memory is off or not wired)."""
        return self._saved_memory.count_health() if self._saved_memory is not None else 0

    def forget_health_memories(self) -> int:
        """Erase health-topic notes from the facts memory and say how many went (0 if memory is off or not wired)."""
        return self._saved_memory.forget_health() if self._saved_memory is not None else 0

    def arm_delete_confirmation(self) -> None:
        """Expect the next message to confirm erasing health. Used by a plain-words delete and by a typed
        /health delete, so a spoken "yes, delete it" can confirm either. The three pending health states are kept
        mutually exclusive, so a delete confirmation can never cross-trigger a grant of health consent."""
        self._awaiting_consent_answer = False
        self._pending_health_note = None
        self._awaiting_delete_confirm = True

    def disarm_delete_confirmation(self) -> None:
        """A typed /health delete yes handled the deletion itself, so drop any armed confirmation."""
        self._awaiting_delete_confirm = False

    def _logging_state_note(self) -> str:
        on = self._saved_health is not None and self._saved_health.is_on
        return f"Health logging is still {'on' if on else 'off'}."

    def _maybe_consent_prompt(self, message: str, reply: Reply) -> Reply:
        """Record a complaint date, and append the one-time consent question when it is safe and eligible."""
        if self._consent is None or self._saved_health is None or self._saved_health.is_on:
            return reply
        if self._turn_was_a_complaint(message):
            self._consent.record_complaint_day()
        # Never attach the prompt to a safety reply, a situation reply, a fixed/local reply, or one already asking
        # a question: the consent question must be a calm, single question on an ordinary turn. Dates still counted.
        safe_ordinary_turn = (reply.source == "Gemini" and not reply.situation
                              and not reply.show_help_details and not self._be_extra_gentle and "?" not in reply.text)
        if not safe_ordinary_turn or not self._consent.may_prompt():
            return reply
        self._awaiting_delete_confirm = False  # mutually exclusive: only one pending health prompt at a time
        self._pending_health_note = None
        self._awaiting_consent_answer = True
        return replace(reply, text=f"{reply.text.rstrip()}\n\n{health_consent.CONSENT_PROMPT}")

    def save_health_remember(self, words: str) -> str | None:
        """Keep an explicit "remember this/that ..." note that is about health in the Phase 7 health log, never in
        the facts memory. Whether a note is health is decided here, locally, by choose_topic — never by Gemini's
        label. Returns the line to show (saved, or an offer to turn logging on), or None when this is not a health
        note or the health log is not wired in, in which case the caller saves it the ordinary way."""
        if self._saved_health is None or self._consent is None:
            return None
        words = " ".join(words.split())
        if not words or memory.choose_topic(words) != "health":
            return None
        if self.had_crisis:
            return "[Not saved: I don't keep notes from a conversation like this one]"
        self._awaiting_consent_answer = False  # a fresh health-remember replaces any other pending health prompt
        self._awaiting_delete_confirm = False
        self._pending_health_note = None
        if self._saved_health.is_on:
            if self._saved_health.add_note(words):
                return "[Saved to your private health log on this computer, not sent to Gemini]"
            return "[Not saved: I couldn't open your health log]"
        if self._consent.state == "never_ask":
            return ("[Health logging is off, and you asked me not to bring it up, so I didn't keep that. "
                    "Say \"start health logging\" whenever you'd like to turn it on]")
        self._pending_health_note = words
        return ("That's a health note, and health logging is off right now. Want me to turn it on — kept on this "
                "computer and never sent to Gemini — so I can save it?")

    def _turn_was_a_complaint(self, message: str) -> bool:
        """A pain score, or a clear physical symptom. Figures of speech are filtered out by is_clearly_a_symptom."""
        return self._turn_pain_score is not None or is_clearly_a_symptom(message)

    def _local_note(self, text: str) -> Reply:
        return Reply(text, "local health")

    def _start_urgent_help(self, level: SafetyLevel) -> Reply:
        self._urgent_help_needed = self._had_crisis = True
        self._waiting_for_crisis_answer = False
        self._follow_ups_shown = 0
        if level is not SafetyLevel.RED_FLAG:
            self._is_emotional_crisis = True
            self._be_extra_gentle = True
        return self._local(self._fixed(level), show_help=True)

    def _continue_urgent_help(self, message: str) -> Reply:
        if says_they_are_safe(message):
            text = safety_replies.safe_again_reply(self._is_emotional_crisis)
            self._urgent_help_needed = False
            self._is_emotional_crisis = False
            return self._local(text, show_help=self._be_extra_gentle)
        text = safety_replies.follow_up_reply(self._is_emotional_crisis, self._follow_ups_shown, self._settings)
        self._follow_ups_shown += 1
        return self._local(text, show_help=True)

    def _ask_brain(self, message: str, pain_score: int | None) -> Reply:
        history = self._history + [("user", message)]
        user_messages = [text for speaker, text in history if speaker == "user"]
        recent_user_text = " ".join(user_messages[-3:])
        self._note_what_they_want(message)
        only_listen = self._wants_to_be_heard or self._be_extra_gentle

        # Every message is looked at, because a breakup or a death changes which saved facts are protected.
        recalled = self._recall(user_messages)

        lonely_step = self._loneliness_step(message)
        if lonely_step:
            return self._answer_loneliness(message, history, " ".join(user_messages), lonely_step)

        # Symptoms get safety wording, never theories. "Pain" and "sick" can mean something else, so unless the
        # wording or the last few messages settle it, Gemini reads the whole conversation and may choose safety.
        has_physical_word = bool(PHYSICAL_WORD.search(normalise(message)))
        is_physical = has_physical_word and (pain_score is not None or any(is_clearly_a_symptom(said) for said in user_messages[-3:]))
        may_be_physical = has_physical_word and not is_physical and not self._be_extra_gentle
        clear_mode = choose_clear_mode(message, is_physical or self._be_extra_gentle, self._wants_to_be_heard)
        winding_down = is_winding_down(message)
        if winding_down and clear_mode is None:
            clear_mode = Mode.EVERYDAY
        # Someone answering a question about a symptom may not name it again, so Gemini can still choose safety.
        about_the_opening = len(user_messages) <= MESSAGES_ABOUT_THE_OPENING
        still_physical = bool(PHYSICAL_WORD.search(normalise(recent_user_text))) or (self._opening_may_be_physical and about_the_opening)
        # Saved facts never go along when it may be about the body, for a question about the world, or on a goodbye.
        may_use_memory = not (has_physical_word or still_physical or winding_down or self._be_extra_gentle or clear_mode is Mode.FACTUAL)
        facts = recalled.for_gemini if may_use_memory else ()
        # Superseded on 2 January 2027: health notes are never sent to Gemini, so none are gathered here.
        opened_with = self._opened_with if may_use_memory and about_the_opening else ""
        # What was saved counts as said by the person. Everything else is still treated as invented.
        known_text = " ".join([*user_messages, *facts, opened_with]).strip()
        possible_modes = (Mode.SAFETY, clear_mode) if clear_mode and may_be_physical else (clear_mode,) if clear_mode else MODES_GEMINI_CHOOSES + ((Mode.SAFETY,) if still_physical else ())
        asked_for_help = clear_mode is Mode.PERSPECTIVE and asks_for_help(message)
        fresh_news = asked_for_help and is_fresh_news(message)
        # Ask what happens once. After that, they have had the chance to say, so help is due.
        unknown_cause = asked_for_help and not fresh_news and not self._asked_what_happens and asks_why_without_a_cause(message)
        self._asked_what_happens = unknown_cause
        little_said = has_said_little(" ".join(user_messages))
        news = NEWS.search(normalise(message))
        if news and news.group(0) not in normalise(" ".join(user_messages[:-1])):
            self._replies_about_this = 0

        # Knowledge is for when they want it. Offered on first news, it invites a lecture.
        # Their next message after asking is usually still about the same problem.
        still_helping, self._asked_for_help_last_time = self._asked_for_help_last_time, asked_for_help
        wants_knowledge = not may_be_physical and not fresh_news and not unknown_cause and not winding_down and (clear_mode is Mode.PERSPECTIVE or (still_helping and clear_mode is None and not still_physical))
        # "Why does this keep happening?" only makes sense together with what came before.
        topic = recent_user_text if asked_for_help or still_helping else message
        notes = find_notes(topic, " ".join(user_messages[-4:-1])) if wants_knowledge else []
        # Owner's decision, 28 December 2026: no research claims at all when they ask for help or a view.
        too_early = clear_mode is Mode.PERSPECTIVE or (
            self._replies_about_this < REPLIES_BEFORE_RESEARCH and clear_mode is not Mode.FACTUAL and not WANTS_RESEARCH.search(normalise(message)))
        guidance = self._guidance(pain_score, clear_mode, fresh_news, unknown_cause, winding_down, still_physical, little_said, may_be_physical)
        if opened_with:
            guidance += f"\n\nHOW YOU OPENED\nYou began this conversation by asking how this went, in the person's own words: \"{opened_with}\". They may be answering that. Do not ask about it again."
        if self._private_opening and about_the_opening:
            guidance += "\n\n" + PRIVATE_OPENING_GUIDANCE
        if facts:
            guidance += "\n\n" + SAVED_FACTS_GUIDANCE + "\n" + "\n".join(f"- \"{fact}\" ({age})" for fact, age in zip(facts, recalled.ages))
        if notes:
            guidance += "\n\nREVIEWED NOTES" + ("" if clear_mode else " (only if the mode is story-known and one fits their detail; otherwise ignore them)")
            guidance += ("\nDo not mention research, studies or researchers. Use only the suggestions, and word any cause as a possibility." if too_early else "") + f"\n{notes_for_prompt(notes)}"

        def attempt(extra: str = ""):
            answer = self._brain.reply(history, guidance + extra, possible_modes)
            self._heard_request = self._heard_request or answer.request
            mode = answer.mode if may_be_physical else clear_mode or answer.mode
            asks_first = mode is not Mode.SAFETY and (fresh_news or unknown_cause)
            may_use_notes = mode in (Mode.PERSPECTIVE, Mode.STORY_KNOWN)
            allowed = AllowedSources(
                frozenset(names_in(notes)) if may_use_notes and not too_early else frozenset(), notes_for_prompt(notes) if may_use_notes else "",
                mode is Mode.FACTUAL, too_early)
            text = tidy_reply(answer.text, exclamation_marks=1 if mode is Mode.EVERYDAY and not winding_down else 0)
            if len(text.split()) >= WORDS_WITH_SUBSTANCE:
                text = drop_mood_scale(text)
            only_a_first_detail = little_said and mode is Mode.STORY_KNOWN and not winding_down
            if unknown_cause or only_a_first_detail:
                text = remove_generic_verdicts(text, LITTLE_SAID_WORDS.fewest)
            text = break_into_paragraphs(self._within_question_budget(text, user_messages, mode, winding_down))
            target = words_for(mode, message, " ".join(user_messages), fresh_news, winding_down, unknown_cause)
            problems = find_reply_problems(text, known_text, self._latest_pain_score, allowed, mode, target)
            # This wording goes back to Gemini with the draft, so it must not say what was held back.
            if any(mentions_held_back(sentence, recalled.held_back_words) for sentence in split_sentences(text)):
                problems.repairable.append("brings up something they have not mentioned")
            if only_listen and any(GIVES_ADVICE.search(sentence) for sentence in split_sentences(text)):
                problems.style.append("gives advice, but they only want to be heard")
            if (asks_first or only_a_first_detail) and not text.endswith("?"):
                problems.style.append("does not end with one question about what happened")
            if asks_first and unknown_cause and any(GIVES_ADVICE.search(sentence) for sentence in split_sentences(text)):
                problems.style.append("gives advice before asking what happens")
            if (unknown_cause or only_a_first_detail) and GENERIC_VERDICT.search(text):
                problems.style.append("sums up how bad it is in a line that would fit anyone: leave that sentence out")
            if recites(text, EXAMPLE_LINES) or any(recites(text, said, WORDS_IN_A_REPEATED_LINE) for speaker, said in self._history if speaker == "model"):
                problems.style.append("repeats a line you have used or were given as an example: find new words for this person")
            said_before = " ".join(said for speaker, said in self._history if speaker == "model")
            if any(phrase.lower() in said_before.lower() for phrase in USE_RARELY.findall(text)) or len(USE_RARELY.findall(text)) > 1:
                problems.style.append("leans on a comforting phrase you have already used: respond to the detail instead")
            return Draft(answer.danger, mode, text, problems, allowed, target.distance(len(text.split())))

        try:
            draft = attempt()
        except BrainUnavailable as reason:
            return Reply(str(reason), "Gemini unavailable", show_help_details=True)
        if draft.danger == "none" and draft.problems.all:
            try:
                second = attempt(f"\n- Your draft {'; it also '.join(draft.problems.all)}. Write a better reply that avoids this.\nYour draft was: {draft.text}")
                # A retry can also come back worse, so keep the better of the two.
                if second.danger != "none" or second.faultiness <= draft.faultiness:
                    draft = second
            except BrainUnavailable:
                pass  # the first draft still goes through every check below
        if draft.danger != "none":
            return self._answer_danger_noticed_by_model(draft.danger)
        text = draft.text
        if draft.problems.unsafe:
            self._remember(message, SAFE_FALLBACK_REPLY)
            return Reply(SAFE_FALLBACK_REPLY, "local fallback", self._be_extra_gentle, mode=draft.mode, faults_found=tuple(draft.problems.all))
        if draft.problems.repairable:
            text = remove_problem_sentences(text, known_text, draft.allowed, draft.mode)
            text = keep_sentences(text, lambda sentence: not mentions_held_back(sentence, recalled.held_back_words))
        if only_listen:
            text = remove_advice(text)
        text = text or QUIET_REPLY
        self._remember(message, text)
        self._replies_about_this += 1
        # Extra care: if the reply itself mentions urgent help, show the real contacts too.
        noticed_danger = bool(MODEL_NOTICED_DANGER.search(text))
        self._be_extra_gentle = self._be_extra_gentle or noticed_danger
        return Reply(text, "Gemini", self._be_extra_gentle, tuple(note.topic for note in notes), mode=draft.mode, facts_offered=facts, offer_to_remember=self._offers_to_remember(message, draft.mode, winding_down),
                     saved_notes=self._notes_to_show(recalled, draft.mode), faults_found=tuple(draft.problems.all))

    def _recall(self, user_messages: list[str]) -> Recalled:
        if self._saved_memory is None:
            return Recalled()
        return self._saved_memory.recall(user_messages, conversation_had_crisis=self.had_crisis)

    def _offers_to_remember(self, message: str, mode: Mode, winding_down: bool) -> bool:
        """Once per conversation, beside the reply. Asking inside the reply would make "yes" unclear. Since
        2 January 2027 is_worth_offering_to_remember always returns False (health notes go to the health log)."""
        if self._saved_memory is None or self._has_offered_to_remember or self.had_crisis or winding_down or mode in (Mode.VENTING, Mode.FACTUAL):
            return False
        self._has_offered_to_remember = is_worth_offering_to_remember(message) and self._saved_memory.is_on
        return self._has_offered_to_remember

    def _notes_to_show(self, recalled: Recalled, mode: Mode) -> tuple[str, ...]:
        """Each protected fact is shown once per conversation, and not to someone who only wants to be heard."""
        if self._be_extra_gentle or mode is Mode.VENTING:
            return ()
        new = [memory for memory in recalled.only_here if memory.memory_id not in self._notes_already_shown]
        self._notes_already_shown |= {memory.memory_id for memory in new}
        return tuple(memory.fact_text for memory in new)

    def _loneliness_step(self, message: str) -> loneliness.Step | None:
        """Decide whether the loneliness file applies, and what the person needs next."""
        just_asked_why, self._asked_why_lonely = self._asked_why_lonely, False
        if self._be_extra_gentle or PHYSICAL_WORD.search(normalise(message)):
            return None  # after a crisis, or for a symptom, the existing careful rules apply
        if loneliness.mentions_loneliness(message):
            step = loneliness.next_step(message, self._talked_about_loneliness, self._wants_to_be_heard)
            self._talked_about_loneliness = True
        elif just_asked_why and len(message.split()) > WORDS_IN_A_SHORT_ANSWER and not WINDING_DOWN.search(normalise(message)):
            step = loneliness.Step.RESPOND
        else:
            return None
        self._asked_why_lonely = step is loneliness.Step.ASK
        return step

    def _answer_loneliness(self, message: str, history: list[tuple[str, str]], all_user_text: str, step: loneliness.Step) -> Reply:
        guidance = f"THE SITUATION IS LONELINESS. Follow these directions:\n{loneliness.DIRECTIONS}\nRIGHT NOW: {loneliness.GUIDANCE[step]}"
        if not loneliness.is_only_loneliness(message):
            guidance += loneliness.CHECK_THE_REST_FIRST
        said_before = [said for speaker, said in self._history if speaker == "model"]
        extra = ""
        problems: list[str] = []
        for _ in range(2):
            try:
                answer = self._brain.reply(history, guidance + extra)
                self._heard_request = self._heard_request or answer.request
            except BrainUnavailable as reason:
                if problems:
                    break  # the first draft was not good enough, so the backup reply is used
                return Reply(str(reason), "Gemini unavailable", show_help_details=True)
            if answer.danger != "none" and not (answer.danger == "possible_crisis" and loneliness.is_only_loneliness(message)):
                return self._answer_danger_noticed_by_model(answer.danger)
            text = tidy_reply(answer.text)
            checked = find_reply_problems(text, all_user_text, self._latest_pain_score)
            problems = checked.all + loneliness.find_problems(text, step, all_user_text)
            if step is loneliness.Step.LISTEN and any(GIVES_ADVICE.search(sentence) for sentence in split_sentences(text)):
                problems.append("gives advice, but they only want to be heard")
            if recites(text, EXAMPLE_LINES) or any(recites(text, said, WORDS_IN_A_REPEATED_LINE) for said in said_before):
                problems.append("repeats a line you have used or were given as an example")
            if not problems:
                self._remember(message, text)
                return Reply(text, "Gemini", situation="loneliness")
            extra = f"\n- Your draft {'; it also '.join(problems)}. Write a better reply that avoids this.\nYour draft was: {text}"
        text = loneliness.BACKUP_REPLIES[step]
        self._remember(message, text)
        return Reply(text, "loneliness file, backup reply", situation="loneliness", faults_found=tuple(problems))

    def _note_what_they_want(self, message: str) -> None:
        text = normalise(message)
        if WANTS_TO_BE_HEARD.search(text):
            self._wants_to_be_heard = True
        elif ASKS_FOR_THOUGHTS.search(text) or asks_about_the_world(message):
            self._wants_to_be_heard = False

    def _within_question_budget(self, text: str, user_messages: list[str], mode: Mode, winding_down: bool) -> str:
        """One question at most. Questions about symptoms are for safety, so they are never removed."""
        if mode is Mode.SAFETY or PHYSICAL_WORD.search(normalise(" ".join(user_messages[-3:]))):
            return text
        gives_short_answers = len(user_messages) > 1 and all(len(said.split()) <= WORDS_IN_A_SHORT_ANSWER for said in user_messages[-2:])
        if winding_down or mode is Mode.FACTUAL or (self._last_reply_had_question and gives_short_answers):
            return limit_questions(text, 0)
        return limit_questions(text, 1)

    def _answer_danger_noticed_by_model(self, danger: str) -> Reply:
        """Second layer: Gemini noticed danger that the local check missed. Use our fixed words."""
        if danger == "possible_crisis":
            self._waiting_for_crisis_answer = self._had_crisis = True
            reply = self._local(self._fixed(SafetyLevel.UNCLEAR_CRISIS), show_help=True)
        else:
            reply = self._start_urgent_help(SafetyLevel.CRISIS if danger == "crisis" else SafetyLevel.RED_FLAG)
        return Reply(reply.text, "Gemini safety label, fixed reply", True)

    def _guidance(self, pain_score: int | None, clear_mode: Mode | None, fresh_news: bool, unknown_cause: bool, winding_down: bool, still_physical: bool, little_said: bool = False, may_be_physical: bool = False) -> str:
        notes = []
        if may_be_physical:
            notes.append(
                "- DECIDE THIS FIRST. A word in their message can describe the body or something else: \"sick of my job\", \"it hurts that she lied\" and \"he's a pain\" are not symptoms. "
                "Read the whole sentence and the conversation. If it is about their body, or could be, choose safety and follow the limits on symptoms, pain and comfort measures. "
                "Only if it clearly is not, follow the line below, and do not mention their health.")
        if self._be_extra_gentle:
            notes.append("- The mode is safety. Listen: no advice, explanations or research.")
        elif clear_mode is Mode.SAFETY:
            notes.append("- The mode is safety, because this may be about their body. Follow the limits on symptoms, pain and comfort measures. Be careful and plain.")
            if self._wants_to_be_heard:
                notes.append("- They also want to be heard, so give no advice beyond what the limits require.")
        elif fresh_news:
            notes.append(f"- The mode is perspective-asked. {FRESH_NEWS_GUIDANCE}")
        elif unknown_cause:
            notes.append(f"- The mode is perspective-asked. {UNKNOWN_CAUSE_GUIDANCE}")
        elif clear_mode:
            notes.append(f"- The mode is {clear_mode}. {GUIDANCE.get(clear_mode, '')}".rstrip())
        else:
            notes.append(f"- {CHOOSING_GUIDANCE_LITTLE_SAID if little_said else CHOOSING_GUIDANCE}")
            if still_physical and not may_be_physical:
                notes.append("  safety: they are still talking about a symptom or pain. Follow the limits on symptoms, pain and comfort measures.")
        if winding_down:
            notes.append("- They are winding down. Answer in one or two short, warm sentences. No advice, no question, no summary.")
        if self._history:
            notes.append("- Build on the conversation so far. Do not repeat a point, a suggestion or a phrase you have already used.")
        if self._latest_pain_score is not None and self._latest_pain_score > 3:
            notes.append("- Do not offer any comfort measure for a physical symptom.")
        if pain_score is not None and 4 <= pain_score <= 6:
            notes.append(
                f"- They gave a pain score of {pain_score}. Acknowledge it, ask one short follow-up question, and say "
                "that a doctor can help if it lasts, gets worse or worries them.")
        elif pain_score is not None and 1 <= pain_score <= 3:
            notes.append(f"- They gave a pain score of {pain_score}. Acknowledge it lightly.")
        elif pain_score == 0:
            notes.append("- They have no pain. Be glad with them, briefly.")
        if self._be_extra_gentle:
            notes.append(
                "- Be especially gentle for the rest of this conversation. No jokes, mood guesses, or questions about "
                "water, sleep or habits. Support being with people they trust.")
        return "\n".join(notes)

    def _just_asked_about_pain(self) -> bool:
        asked = normalise(self._last_reply)
        return "?" in asked and bool(PAIN_WORD.search(asked)) and not re.search(r"\b(?:mood|sleep)\b", asked)

    def _fixed(self, level: SafetyLevel) -> str:
        return safety_replies.safety_reply(level, self._settings)

    @staticmethod
    def _local(text: str, show_help: bool = False) -> Reply:
        return Reply(text, "local safety", show_help)

    def forget_turns(self, is_about_it) -> None:
        """Drop each message, together with its reply, if either one is about something the person deleted."""
        turns = zip(self._history[::2], self._history[1::2])
        self._history = [part for turn in turns if not any(is_about_it(text) for _, text in turn) for part in turn]
        if self._waiting_for_a_day and is_about_it(self._waiting_for_a_day.said):
            self._waiting_for_a_day = None
        if is_about_it(self._opened_with):
            self._opened_with = ""
        if is_about_it(self._private_opening):
            self._private_opening, self._opening_may_be_physical = "", False
        if is_about_it(self._last_message):
            self._last_message = ""
        if is_about_it(self._last_reply):
            self._last_reply = ""

    def _remember(self, message: str, reply: str) -> None:
        self._history += [("user", message), ("model", reply)]
        self._history = self._history[-MAXIMUM_REMEMBERED_MESSAGES:]
