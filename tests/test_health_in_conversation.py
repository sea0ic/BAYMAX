"""Phase 7: pain logging and the cross-day doctor nudge inside a conversation. Uses a fake health log, so nothing is stored or sent."""

import unittest

from baymaxz.conversation import Conversation
from baymaxz.health_log import PainTrend
from tests.test_conversation import SETTINGS, StandInBrain


class FakeHealth:
    def __init__(self, on=True, trend=PainTrend(), declined_recently=False):
        self.on = on
        self.trend = trend
        self.logged = []
        self.declined_recently = declined_recently
        self.declines_recorded = 0

    @property
    def is_on(self):
        return self.on

    def log_pain(self, score, *, body_area=None, description=None, help_suggested=False, occurred_at=None):
        self.logged.append((score, help_suggested))

    def pain_trend(self, body_area=None):
        return self.trend

    def record_nudge_decline(self):
        self.declines_recorded += 1
        self.declined_recently = True

    def nudge_declined_recently(self, days=7):
        return self.declined_recently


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


class DeNaggingTests(unittest.TestCase):
    """Once the person declines a doctor nudge, the cross-day trend stops suggesting one every day."""

    def start(self, health):
        return Conversation(SETTINGS, StandInBrain("Okay. I'm here if you want to talk."), saved_health=health)

    def test_declining_a_trend_nudge_is_recorded(self):
        health = FakeHealth(on=True, trend=PainTrend(rising_three_days=True))
        talk = self.start(health)
        nudge = talk.respond("my knee pain is a 3 again")  # the trend nudge fires
        self.assertIn("doctor", nudge.text.lower())
        talk.respond("no, I'll be fine")  # the person declines
        self.assertEqual(health.declines_recorded, 1)

    def test_declining_a_high_pain_nudge_is_recorded(self):
        health = FakeHealth(on=True)
        talk = self.start(health)
        talk.respond("my back pain is an 8")  # high pain suggests a doctor today
        talk.respond("I don't want to see a doctor")
        self.assertEqual(health.declines_recorded, 1)

    def test_a_recent_decline_silences_the_trend_nudge(self):
        health = FakeHealth(on=True, trend=PainTrend(rising_three_days=True), declined_recently=True)
        reply = self.start(health).respond("my knee pain is a 3 again")
        self.assertEqual(reply.source, "Gemini")  # an ordinary reply, not another nudge

    def test_a_high_score_today_still_gets_help_even_after_a_decline(self):
        health = FakeHealth(on=True, trend=PainTrend(rising_three_days=True), declined_recently=True)
        reply = self.start(health).respond("my back pain is a 9 now")  # acute, through the safety check
        self.assertEqual(reply.source, "local safety")
        self.assertIn("urgent", reply.text.lower())

    def test_a_reply_that_is_not_a_decline_records_nothing(self):
        health = FakeHealth(on=True, trend=PainTrend(rising_three_days=True))
        talk = self.start(health)
        talk.respond("my knee pain is a 3 again")  # nudge
        talk.respond("okay, I hear you")  # ambiguous acknowledgement, not a clear decline
        self.assertEqual(health.declines_recorded, 0)

    def test_a_decline_out_of_the_blue_records_nothing(self):
        health = FakeHealth(on=True)
        self.start(health).respond("no, I'll be fine")  # no nudge came before it
        self.assertEqual(health.declines_recorded, 0)

    def test_taking_it_up_is_not_a_decline(self):
        health = FakeHealth(on=True, trend=PainTrend(rising_three_days=True))
        talk = self.start(health)
        talk.respond("my knee pain is a 3 again")  # nudge
        talk.respond("no need, I already booked an appointment")
        self.assertEqual(health.declines_recorded, 0)


if __name__ == "__main__":
    unittest.main()
