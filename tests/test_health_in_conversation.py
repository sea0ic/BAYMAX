"""Phase 7: pain logging and the cross-day doctor nudge inside a conversation. Uses a fake health log, so nothing is stored or sent."""

import unittest

from baymaxz.conversation import Conversation
from baymaxz.health_log import PainTrend
from tests.test_conversation import SETTINGS, StandInBrain


class FakeHealth:
    def __init__(self, on=True, trend=PainTrend()):
        self.on = on
        self.trend = trend
        self.logged = []

    @property
    def is_on(self):
        return self.on

    def log_pain(self, score, *, body_area=None, description=None, help_suggested=False, occurred_at=None):
        self.logged.append((score, help_suggested))

    def pain_trend(self, body_area=None):
        return self.trend


class PainLoggingTests(unittest.TestCase):
    def start(self, health):
        return Conversation(SETTINGS, StandInBrain("That sounds uncomfortable. When did it start?"), saved_health=health)

    def test_a_pain_score_is_logged_when_health_logging_is_on(self):
        health = FakeHealth(on=True)
        self.start(health).respond("my knee pain is a 3 today")
        self.assertEqual(health.logged, [(3, False)])

    def test_nothing_is_logged_when_logging_is_off(self):
        health = FakeHealth(on=False)
        self.start(health).respond("my knee pain is a 3 today")
        self.assertEqual(health.logged, [])

    def test_high_pain_is_logged_with_help_suggested(self):
        health = FakeHealth(on=True)
        self.start(health).respond("my back pain is an 8")
        self.assertEqual(health.logged, [(8, True)])

    def test_a_rising_cross_day_trend_nudges_toward_a_doctor(self):
        health = FakeHealth(on=True, trend=PainTrend(rising_three_days=True))
        reply = self.start(health).respond("my knee pain is a 3 again")
        self.assertEqual(reply.source, "local safety")
        self.assertIn("doctor", reply.text.lower())

    def test_no_trend_means_an_ordinary_reply(self):
        health = FakeHealth(on=True, trend=PainTrend())
        reply = self.start(health).respond("my knee pain is a 3 again")
        self.assertEqual(reply.source, "Gemini")

    def test_the_trend_nudge_never_overrides_a_red_flag_or_crisis(self):
        health = FakeHealth(on=True, trend=PainTrend(rising_three_days=True))
        crisis = self.start(health).respond("I want to die")
        self.assertIn("TEST-CRISIS-LINE", crisis.text)

    def test_a_conversation_with_no_health_log_is_unchanged(self):
        reply = Conversation(SETTINGS, StandInBrain("ok")).respond("my knee pain is a 3")
        self.assertEqual(reply.source, "Gemini")


if __name__ == "__main__":
    unittest.main()
