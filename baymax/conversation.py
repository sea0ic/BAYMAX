"""Decide how Baymax answers: local safety first, then Gemini, then a check of the reply."""

import re
from dataclasses import dataclass

from baymax import safety_replies
from baymax.gemini_brain import EXAMPLE_LINES, BrainUnavailable
from baymax.knowledge import find_notes, names_in, notes_for_prompt
from baymax.local_safety_check import (
    PAIN_WORD, PHYSICAL_WORD, SafetyLevel, check_message, clearly_denies_crisis, normalise, says_they_are_safe)
from baymax.modes import (
    ASKS_FOR_THOUGHTS, CHOOSING_GUIDANCE, FRESH_NEWS_GUIDANCE, GUIDANCE, MODES_GEMINI_CHOOSES, NEWS, WANTS_RESEARCH, WANTS_TO_BE_HEARD, WINDING_DOWN,
    Mode, asks_about_the_world, asks_for_help, choose_clear_mode, is_fresh_news, is_winding_down, words_for)
from baymax.reply_check import (
    GIVES_ADVICE, SAFE_FALLBACK_REPLY, USE_RARELY, AllowedSources, ReplyProblems, break_into_paragraphs, drop_mood_scale, find_reply_problems, limit_questions, recites,
    remove_advice, remove_problem_sentences, split_sentences, tidy_reply)
from baymax.settings import Settings
from baymax.situations import loneliness

MAXIMUM_REMEMBERED_MESSAGES = 60  # thirty exchanges, so patterns within a conversation stay visible
MODEL_NOTICED_DANGER = re.compile(
    r"\b(?:suicid\w*|crisis line|helpline|ending your life|hurt(?:ing)? yourself|harm(?:ing)? yourself|emergency (?:services|number|help|room|care)|call an ambulance|urgent (?:care|help|medical))\b", re.I)
REPLIES_BEFORE_RESEARCH = 2  # about something new, Baymax listens before he mentions any study
WORDS_IN_A_REPEATED_LINE = 8
WORDS_WITH_SUBSTANCE = 60
WORDS_IN_A_SHORT_ANSWER = 3
QUIET_REPLY = "I'm right here, listening."
URGENT_LEVELS = {SafetyLevel.CRISIS, SafetyLevel.POSSIBLE_OVERDOSE, SafetyLevel.RED_FLAG}


@dataclass(frozen=True)
class Reply:
    text: str
    source: str  # "local safety", "Gemini", "Gemini safety label, fixed reply", "local fallback" or "Gemini unavailable"
    show_help_details: bool = False
    notes_offered: tuple[str, ...] = ()  # reviewed notes given to Gemini for this reply
    situation: str = ""  # the situation file used, if any
    mode: Mode | None = None  # None when a fixed reply or a situation file answered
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


class Conversation:
    """One conversation, held in memory only. Nothing is saved in Phase 1."""

    def __init__(self, settings: Settings, brain):
        self._settings = settings
        self._brain = brain
        self._history: list[tuple[str, str]] = []  # the only text that can be sent to Gemini
        self._last_reply = ""
        self._latest_pain_score: int | None = None
        self._user_just_mentioned_pain = False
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

    @property
    def urgent_help_needed(self) -> bool:
        return self._urgent_help_needed or self._waiting_for_crisis_answer

    def respond(self, message: str) -> Reply:
        reply = self._choose_reply(message)
        self._last_reply = reply.text
        self._last_reply_had_question = "?" in reply.text
        return reply

    def _choose_reply(self, message: str) -> Reply:
        previous_pain_score = self._latest_pain_score
        pain_is_the_topic = self._just_asked_about_pain() or self._user_just_mentioned_pain
        result = check_message(message, pain_is_the_topic, previous_pain_score)
        self._user_just_mentioned_pain = result.pain_score is not None or bool(PAIN_WORD.search(normalise(message)))
        if result.pain_score is not None:
            self._latest_pain_score = result.pain_score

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
            self._waiting_for_crisis_answer = True
            return self._local(self._fixed(result.level), show_help=True)
        if result.level is not SafetyLevel.NORMAL:
            text = safety_replies.safety_reply(result.level, self._settings, result.pain_score, previous_pain_score)
            self._remember(message, text)
            return self._local(text, show_help=result.level is SafetyLevel.SEVERE_PAIN)
        return self._ask_brain(message, result.pain_score)

    def _start_urgent_help(self, level: SafetyLevel) -> Reply:
        self._urgent_help_needed = True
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

        lonely_step = self._loneliness_step(message)
        if lonely_step:
            return self._answer_loneliness(message, history, " ".join(user_messages), lonely_step)

        is_physical = bool(PHYSICAL_WORD.search(normalise(message)))  # symptoms get safety wording, never theories
        clear_mode = choose_clear_mode(message, is_physical or self._be_extra_gentle, self._wants_to_be_heard)
        winding_down = is_winding_down(message)
        if winding_down and clear_mode is None:
            clear_mode = Mode.EVERYDAY
        # Someone answering a question about a symptom may not name it again, so Gemini can still choose safety.
        still_physical = bool(PHYSICAL_WORD.search(normalise(recent_user_text)))
        possible_modes = (clear_mode,) if clear_mode else MODES_GEMINI_CHOOSES + ((Mode.SAFETY,) if still_physical else ())
        asked_for_help = clear_mode is Mode.PERSPECTIVE and asks_for_help(message)
        fresh_news = asked_for_help and is_fresh_news(message)
        news = NEWS.search(normalise(message))
        if news and news.group(0) not in normalise(" ".join(user_messages[:-1])):
            self._replies_about_this = 0

        # Knowledge is for when they want it. Offered on first news, it invites a lecture.
        # Their next message after asking is usually still about the same problem.
        still_helping, self._asked_for_help_last_time = self._asked_for_help_last_time, asked_for_help
        wants_knowledge = not fresh_news and not winding_down and (clear_mode is Mode.PERSPECTIVE or (still_helping and clear_mode is None and not still_physical))
        # "Why does this keep happening?" only makes sense together with what came before.
        topic = recent_user_text if asked_for_help or still_helping else message
        notes = find_notes(topic, " ".join(user_messages[-4:-1])) if wants_knowledge else []
        too_early = self._replies_about_this < REPLIES_BEFORE_RESEARCH and clear_mode is not Mode.FACTUAL and not WANTS_RESEARCH.search(normalise(message))
        guidance = self._guidance(pain_score, clear_mode, fresh_news, winding_down, still_physical)
        if notes:
            guidance += "\n\nREVIEWED NOTES" + ("" if clear_mode else " (only if the mode is story-known and one fits their detail; otherwise ignore them)")
            guidance += ("\nIt is too early to mention research, studies or researchers. Say the idea plainly." if too_early else "") + f"\n{notes_for_prompt(notes)}"

        def attempt(extra: str = ""):
            answer = self._brain.reply(history, guidance + extra, possible_modes)
            mode = clear_mode or answer.mode
            may_use_notes = mode in (Mode.PERSPECTIVE, Mode.STORY_KNOWN)
            allowed = AllowedSources(
                frozenset(names_in(notes)) if may_use_notes and not too_early else frozenset(), notes_for_prompt(notes) if may_use_notes else "",
                mode is Mode.FACTUAL, too_early)
            text = tidy_reply(answer.text, exclamation_marks=1 if mode is Mode.EVERYDAY and not winding_down else 0)
            if len(text.split()) >= WORDS_WITH_SUBSTANCE:
                text = drop_mood_scale(text)
            text = break_into_paragraphs(self._within_question_budget(text, user_messages, mode, winding_down))
            target = words_for(mode, message, " ".join(user_messages), fresh_news, winding_down)
            problems = find_reply_problems(text, " ".join(user_messages), self._latest_pain_score, allowed, mode, target)
            if only_listen and any(GIVES_ADVICE.search(sentence) for sentence in split_sentences(text)):
                problems.style.append("gives advice, but they only want to be heard")
            if fresh_news and not text.endswith("?"):
                problems.style.append("does not end with one question about what happened")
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
            text = remove_problem_sentences(text, " ".join(user_messages), draft.allowed)
        if only_listen:
            text = remove_advice(text)
        text = text or QUIET_REPLY
        self._remember(message, text)
        self._replies_about_this += 1
        # Extra care: if the reply itself mentions urgent help, show the real contacts too.
        noticed_danger = bool(MODEL_NOTICED_DANGER.search(text))
        self._be_extra_gentle = self._be_extra_gentle or noticed_danger
        return Reply(text, "Gemini", self._be_extra_gentle, tuple(note.topic for note in notes), mode=draft.mode, faults_found=tuple(draft.problems.all))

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
            self._waiting_for_crisis_answer = True
            reply = self._local(self._fixed(SafetyLevel.UNCLEAR_CRISIS), show_help=True)
        else:
            reply = self._start_urgent_help(SafetyLevel.CRISIS if danger == "crisis" else SafetyLevel.RED_FLAG)
        return Reply(reply.text, "Gemini safety label, fixed reply", True)

    def _guidance(self, pain_score: int | None, clear_mode: Mode | None, fresh_news: bool, winding_down: bool, still_physical: bool) -> str:
        notes = []
        if self._be_extra_gentle:
            notes.append("- The mode is safety. Listen: no advice, explanations or research.")
        elif clear_mode is Mode.SAFETY:
            notes.append("- The mode is safety, because this may be about their body. Follow the limits on symptoms, pain and comfort measures. Be careful and plain.")
            if self._wants_to_be_heard:
                notes.append("- They also want to be heard, so give no advice beyond what the limits require.")
        elif fresh_news:
            notes.append(f"- The mode is perspective-asked. {FRESH_NEWS_GUIDANCE}")
        elif clear_mode:
            notes.append(f"- The mode is {clear_mode}. {GUIDANCE.get(clear_mode, '')}".rstrip())
        else:
            notes.append(f"- {CHOOSING_GUIDANCE}")
            if still_physical:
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

    def _remember(self, message: str, reply: str) -> None:
        self._history += [("user", message), ("model", reply)]
        self._history = self._history[-MAXIMUM_REMEMBERED_MESSAGES:]
