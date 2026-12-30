"""Phase 4: spoken replies. Uses stand-ins for the voice service and the speakers, so nothing is sent or played."""

import io
import unittest

import numpy as np
import soundfile

from baymaxz.voice_output import PAUSE_BEFORE_SECONDS, SPEAKING_FAILED_NOTE, VoiceOutput, _decode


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

    def synthesize(self, text, voice, rate, volume):
        self.calls.append((text, voice, rate, volume))
        if self.error:
            raise self.error
        return self.reply

    def play(self, samples, rate):
        self.played.append((samples, rate))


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


if __name__ == "__main__":
    unittest.main()
