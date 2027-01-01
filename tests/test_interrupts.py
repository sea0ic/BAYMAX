"""Space returns to typing from /conversation; an interruption goes back to listening; daily check-ins are off unless turned on.
Offline: nothing is recorded, played or sent."""

import io
import os
import unittest
from contextlib import redirect_stdout
from unittest import mock

import numpy as np

from baymaxz import __main__ as entry
from baymaxz.settings import load_settings
from baymaxz.voice_input import BackToTyping


class StubConversation:
    urgent_help_needed = False

    def greet(self):
        return "Hello."


class StubVoiceOut:
    def __init__(self):
        self.on = False
        self.interrupted = False
        self.stopped = False
        self.heard = []
        self.stop = None

    def speak(self, text):
        return ""


class StubRoutines:
    enabled = False
    morning = None
    evening = None

    def start(self):
        pass

    def stop(self):
        pass


class StubMemoryCommands:
    def status(self):
        return "Memory is off."

    def answer(self, message):
        return None


class StubHealth:
    is_on = False


def make_session():
    session = object.__new__(entry.Session)
    session.help_details = "[Help]"
    session.show_source = False
    session.at_typing_prompt = False
    session.awaiting_morning_mood = False
    session.conversation = StubConversation()
    session.memory_commands = StubMemoryCommands()
    session.voice = object()
    session.voice_out = StubVoiceOut()
    session.routines = StubRoutines()
    session.health = StubHealth()
    return session


def quiet():
    return redirect_stdout(io.StringIO())


class SpaceTests(unittest.TestCase):
    def test_space_while_listening_returns_to_typing(self):
        session = make_session()
        with mock.patch.object(entry, "listen_hands_free", side_effect=BackToTyping), quiet():
            self.assertTrue(session.conversation_mode())  # True: keep the program running, at the typing prompt

    def test_space_while_he_is_speaking_returns_to_typing(self):
        session = make_session()

        def answer(message):
            session.voice_out.stopped = True  # Space stopped the reply
            return True

        with mock.patch.object(entry, "listen_hands_free", return_value="I feel flat"), \
                mock.patch.object(entry.Session, "handle", side_effect=answer), quiet():
            self.assertTrue(session.conversation_mode())

    def test_goodbye_in_conversation_still_ends_the_program(self):
        session = make_session()
        with mock.patch.object(entry, "listen_hands_free", return_value="goodbye"), quiet():
            self.assertFalse(session.conversation_mode())

    def test_space_is_cleared_from_the_stop_check_when_conversation_ends(self):
        session = make_session()
        with mock.patch.object(entry, "listen_hands_free", side_effect=BackToTyping), quiet():
            session.conversation_mode()
        self.assertIsNone(session.voice_out.stop)


class InterruptionTests(unittest.TestCase):
    def test_interrupting_him_goes_straight_back_to_listening_with_the_words_kept(self):
        session = make_session()
        kept = [np.full(1600, 0.2, dtype=np.float32)]
        heard_calls = []

        def listen(voice, head=(), stop=None):
            heard_calls.append(list(head))
            if len(heard_calls) == 1:
                return "tell me about my day"
            raise BackToTyping  # the second listen is where the person presses Space

        def answer(message):
            session.voice_out.interrupted = True  # they spoke over the reply
            session.voice_out.heard = kept
            return True

        with mock.patch.object(entry, "listen_hands_free", side_effect=listen), \
                mock.patch.object(entry.Session, "handle", side_effect=answer), quiet() as out:
            self.assertTrue(session.conversation_mode())
        self.assertEqual(len(heard_calls), 2)  # it listened again instead of leaving
        self.assertEqual(heard_calls[0], [])
        self.assertEqual(len(heard_calls[1]), 1)  # the words said over him are carried into that listen
        self.assertIn(entry.INTERRUPTED_NOTE, out.getvalue())

    def test_an_ordinary_finished_reply_listens_again_with_nothing_carried(self):
        session = make_session()
        heard_calls = []

        def listen(voice, head=(), stop=None):
            heard_calls.append(list(head))
            if len(heard_calls) == 1:
                return "hello"
            raise BackToTyping

        with mock.patch.object(entry, "listen_hands_free", side_effect=listen), \
                mock.patch.object(entry.Session, "handle", return_value=True), quiet():
            session.conversation_mode()
        self.assertEqual(heard_calls, [[], []])


class RunGuardTests(unittest.TestCase):
    """Ctrl+C outside /conversation stops only the step it is in; the program keeps running."""

    def test_ctrl_c_during_push_to_talk_does_not_exit_the_program(self):
        session = make_session()
        with mock.patch.object(entry, "listen", side_effect=KeyboardInterrupt), \
                mock.patch("builtins.input", side_effect=["/talk", "/quit"]), quiet() as out:
            entry.run(session, settings=mock.Mock(missing_help_settings=[], emergency_number_looks_personal=False))
        self.assertIn(entry.STOPPED_NOTE, out.getvalue())

    def test_ctrl_c_at_the_typing_prompt_still_quits_cleanly(self):
        session = make_session()
        with mock.patch("builtins.input", side_effect=KeyboardInterrupt), quiet():
            entry.run(session, settings=mock.Mock(missing_help_settings=[], emergency_number_looks_personal=False))


class DailyDefaultTests(unittest.TestCase):
    def test_daily_check_ins_are_off_by_default(self):
        with mock.patch.dict(os.environ, {"BAYMAXZ_DAILY_ON": ""}):
            self.assertFalse(load_settings().daily_check_ins)

    def test_daily_on_setting_turns_them_on(self):
        with mock.patch.dict(os.environ, {"BAYMAXZ_DAILY_ON": "on"}):
            self.assertTrue(load_settings().daily_check_ins)


if __name__ == "__main__":
    unittest.main()
