"""Phase 4 and 5: spoken replies, and how they stop. Uses stand-ins for the voice service, speakers and microphone, so nothing is sent, played or recorded."""

import io
import time
import unittest

import numpy as np
import soundfile

from baymaxz.voice_output import PAUSE_BEFORE_SECONDS, SPEAKING_FAILED_NOTE, Playback, VoiceOutput, _decode, _play_with_barge_in


def wav_bytes(seconds=0.5, rate=24000):
    buffer = io.BytesIO()
    soundfile.write(buffer, np.full(int(seconds * rate), 0.1, dtype=np.float32), rate, format="WAV")
    return buffer.getvalue()


class Recorder:
    def __init__(self, reply=None, error=None):
        self.calls = []
        self.played = []
        self.reply = reply if reply is not None else wav_bytes()
        self.error = error
        self.outcome = Playback()

    def synthesize(self, text, voice, rate, volume):
        self.calls.append((text, voice, rate, volume))
        if self.error:
            raise self.error
        return self.reply

    def play(self, samples, rate):
        self.played.append((samples, rate))
        return self.outcome


class SpeakingTests(unittest.TestCase):
    def test_sends_the_text_with_the_chosen_voice_speed_and_volume(self):
        recorder = Recorder()
        voice = VoiceOutput("en-GB-SoniaNeural", "-15%", "+5%", synthesize=recorder.synthesize, play=recorder.play)
        self.assertEqual(voice.speak("Take your time."), "")
        self.assertEqual(recorder.calls, [("Take your time.", "en-GB-SoniaNeural", "-15%", "+5%")])

    def test_plays_a_short_pause_then_the_reply(self):
        recorder = Recorder()
        voice = VoiceOutput(synthesize=recorder.synthesize, play=recorder.play)
        voice.speak("Hello.")
        samples, rate = recorder.played[0]
        pause = int(PAUSE_BEFORE_SECONDS * rate)
        self.assertTrue(np.all(samples[:pause] == 0))
        self.assertGreater(len(samples), pause)

    def test_off_means_nothing_is_sent(self):
        recorder = Recorder()
        voice = VoiceOutput(on=False, synthesize=recorder.synthesize, play=recorder.play)
        self.assertEqual(voice.speak("Hello."), "")
        self.assertEqual(recorder.calls, [])
        self.assertEqual(recorder.played, [])

    def test_empty_text_is_not_sent(self):
        recorder = Recorder()
        voice = VoiceOutput(synthesize=recorder.synthesize, play=recorder.play)
        voice.speak("   ")
        self.assertEqual(recorder.calls, [])

    def test_a_failed_voice_service_gives_a_note_and_does_not_raise(self):
        recorder = Recorder(error=OSError("no connection"))
        voice = VoiceOutput(synthesize=recorder.synthesize, play=recorder.play)
        self.assertEqual(voice.speak("Hello."), SPEAKING_FAILED_NOTE)
        self.assertEqual(recorder.played, [])

    def test_an_empty_answer_from_the_service_is_a_failure(self):
        recorder = Recorder(reply=b"")
        voice = VoiceOutput(synthesize=recorder.synthesize, play=recorder.play)
        self.assertEqual(voice.speak("Hello."), SPEAKING_FAILED_NOTE)

    def test_a_bad_speed_or_volume_setting_falls_back_to_the_default(self):
        voice = VoiceOutput(rate="fast", volume="10 percent")
        self.assertEqual((voice.rate, voice.volume), ("-10%", "+0%"))

    def test_decodes_the_audio_it_is_given(self):
        samples, rate = _decode(wav_bytes(seconds=1.0, rate=24000))
        self.assertEqual(rate, 24000)
        self.assertEqual(len(samples), 24000)

    def test_records_an_interruption_and_the_words_said_over_it(self):
        recorder = Recorder()
        recorder.outcome = Playback(interrupted=True, heard=[np.ones(4, dtype=np.float32)])
        voice = VoiceOutput(synthesize=recorder.synthesize, play=recorder.play)
        voice.speak("Hello.")
        self.assertTrue(voice.interrupted)
        self.assertFalse(voice.stopped)
        self.assertEqual(len(voice.heard), 1)

    def test_a_new_reply_clears_the_last_outcome(self):
        recorder = Recorder()
        recorder.outcome = Playback(stopped=True)
        voice = VoiceOutput(synthesize=recorder.synthesize, play=recorder.play)
        voice.speak("First.")
        recorder.outcome = Playback()
        voice.speak("Second.")
        self.assertFalse(voice.stopped)
        self.assertEqual(voice.heard, [])


class FakeMicrophone:
    def __init__(self, levels):
        self.levels = list(levels)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self, frames):
        time.sleep(0.01)  # real hardware paces reads, so the listener keeps up with the speaker
        level = self.levels.pop(0) if self.levels else 0.0
        return np.full((frames, 1), level, dtype=np.float32), False


class FakeSpeaker:
    def __init__(self):
        self.written = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def write(self, samples):
        time.sleep(0.01)
        self.written += len(samples)


class FakeDevice:
    def __init__(self, levels):
        self.microphone = FakeMicrophone(levels)
        self.speaker = FakeSpeaker()

    def InputStream(self, **kwargs):
        return self.microphone

    def OutputStream(self, **kwargs):
        return self.speaker


class BrokenDevice:
    def InputStream(self, **kwargs):
        raise OSError("no microphone")

    def OutputStream(self, **kwargs):
        return FakeSpeaker()


class BargeInTests(unittest.TestCase):
    """Phase 5: the person's voice stops a reply in /conversation."""

    def test_a_voice_that_stays_loud_stops_the_reply_and_keeps_the_words(self):
        device = FakeDevice([0.2] * 100)
        samples = np.zeros(int(10 * 24000), dtype=np.float32)
        result = _play_with_barge_in(samples, 24000, sound_device=device)
        self.assertTrue(result.interrupted)
        self.assertGreater(len(result.heard), 0)
        self.assertLess(device.speaker.written, len(samples))

    def test_quiet_room_lets_the_reply_finish(self):
        device = FakeDevice([0.0] * 100)
        samples = np.zeros(int(2 * 24000), dtype=np.float32)
        result = _play_with_barge_in(samples, 24000, sound_device=device)
        self.assertFalse(result.interrupted)
        self.assertEqual(device.speaker.written, len(samples))

    def test_a_short_noise_does_not_stop_the_reply(self):
        device = FakeDevice([0.0] * 10 + [0.2] * 2 + [0.0] * 100)
        samples = np.zeros(int(2 * 24000), dtype=np.float32)
        self.assertFalse(_play_with_barge_in(samples, 24000, sound_device=device).interrupted)

    def test_a_microphone_problem_plays_the_reply_to_the_end(self):
        samples = np.zeros(int(1 * 24000), dtype=np.float32)
        self.assertFalse(_play_with_barge_in(samples, 24000, sound_device=BrokenDevice()).interrupted)

    def test_voice_interruption_can_be_turned_off(self):
        device = FakeDevice([0.2] * 100)
        samples = np.zeros(int(2 * 24000), dtype=np.float32)
        result = _play_with_barge_in(samples, 24000, sound_device=device, voice_allowed=False)
        self.assertFalse(result.interrupted)
        self.assertEqual(device.speaker.written, len(samples))


class SpaceStopTests(unittest.TestCase):
    """Space stops a reply in /conversation, and the stop is reported so the conversation returns to typing."""

    def test_space_stops_the_reply_and_is_reported(self):
        device = FakeDevice([0.0] * 100)
        samples = np.zeros(int(10 * 24000), dtype=np.float32)
        presses = iter([False, False])
        result = _play_with_barge_in(samples, 24000, sound_device=device, voice_allowed=False,
                                     stop=lambda: next(presses, True))
        self.assertTrue(result.stopped)
        self.assertFalse(result.interrupted)
        self.assertLess(device.speaker.written, len(samples))

    def test_space_stops_a_reply_even_when_the_microphone_is_unavailable(self):
        samples = np.zeros(int(10 * 24000), dtype=np.float32)
        result = _play_with_barge_in(samples, 24000, sound_device=BrokenDevice(), stop=lambda: True)
        self.assertTrue(result.stopped)

    def test_the_voice_output_records_a_stop(self):
        recorder = Recorder()
        recorder.outcome = Playback(stopped=True)
        voice = VoiceOutput(synthesize=recorder.synthesize, play=recorder.play)
        voice.speak("Hello.")
        self.assertTrue(voice.stopped)


if __name__ == "__main__":
    unittest.main()
