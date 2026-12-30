"""Phase 3: push-to-talk and transcription. Uses stand-ins for the microphone and the speech model, so no audio is recorded."""

import unittest

import numpy as np

from baymaxz.voice_input import (
    FIRST_LOAD_NOTE, LISTENING_NOTE, NO_MICROPHONE_NOTE, NO_SPEECH_NOTE, SAMPLE_RATE, VoiceInput, VoiceUnavailable, listen)


class FakeStream:
    """Stands in for sounddevice.InputStream: delivers the scripted blocks while the 'key press' is waited for."""

    def __init__(self, blocks, callback):
        self._blocks = blocks
        self._callback = callback

    def __enter__(self):
        for block in self._blocks:
            self._callback(block.reshape(-1, 1), len(block), None, None)
        return self

    def __exit__(self, *exc):
        return False


class FakeSoundDevice:
    def __init__(self, blocks=(), fail=False):
        self.blocks = list(blocks)
        self.fail = fail

    def InputStream(self, samplerate, channels, dtype, callback):
        assert samplerate == SAMPLE_RATE and channels == 1 and dtype == "float32"
        if self.fail:
            raise OSError("no input device")
        return FakeStream(self.blocks, callback)


class FakeSegment:
    def __init__(self, text):
        self.text = text


class FakeWhisper:
    def __init__(self, words):
        self.words = words
        self.calls = []

    def transcribe(self, audio, language, vad_filter, beam_size):
        self.calls.append((len(audio), language, vad_filter, beam_size))
        return iter([FakeSegment(" " + self.words[0]), FakeSegment(self.words[1])]), None


def loud(seconds):
    return np.full(int(seconds * SAMPLE_RATE), 0.2, dtype=np.float32)


class RecordingTests(unittest.TestCase):
    def test_keeps_what_the_microphone_delivers_until_enter(self):
        blocks = [loud(0.25), loud(0.25)]
        voice = VoiceInput("small", sound_device=FakeSoundDevice(blocks))
        audio = voice.record(input_fn=lambda prompt: "")
        self.assertEqual(audio.shape, (SAMPLE_RATE // 2,))
        self.assertEqual(audio.dtype, np.float32)

    def test_no_audio_gives_an_empty_recording(self):
        voice = VoiceInput("small", sound_device=FakeSoundDevice([]))
        self.assertEqual(voice.record(input_fn=lambda prompt: "").size, 0)

    def test_missing_microphone_is_reported_in_plain_words(self):
        voice = VoiceInput("small", sound_device=FakeSoundDevice(fail=True))
        with self.assertRaises(VoiceUnavailable) as caught:
            voice.record(input_fn=lambda prompt: "")
        self.assertEqual(str(caught.exception), NO_MICROPHONE_NOTE)


class TranscribeTests(unittest.TestCase):
    def test_joins_the_segments_and_uses_the_settings_the_plan_needs(self):
        whisper = FakeWhisper(["I", "feel tired"])
        seen = {}

        def factory(name, device, compute_type):
            seen.update(name=name, device=device, compute_type=compute_type)
            return whisper

        voice = VoiceInput("small", model_factory=factory)
        notes = []
        text = voice.transcribe(loud(1.0), print_fn=notes.append)
        self.assertEqual(text, "I feel tired")
        self.assertEqual(seen, {"name": "small", "device": "cpu", "compute_type": "int8"})
        self.assertEqual(whisper.calls, [(SAMPLE_RATE, "en", True, 5)])
        self.assertEqual(notes, [FIRST_LOAD_NOTE])

    def test_model_loads_once(self):
        loads = []

        def factory(name, device, compute_type):
            loads.append(name)
            return FakeWhisper(["hello", "there"])

        voice = VoiceInput("small", model_factory=factory)
        voice.transcribe(loud(1.0), print_fn=lambda note: None)
        voice.transcribe(loud(1.0), print_fn=lambda note: None)
        self.assertEqual(loads, ["small"])

    def test_too_short_is_not_transcribed(self):
        def factory(name, device, compute_type):
            raise AssertionError("the model should not load for a key press")

        voice = VoiceInput("small", model_factory=factory)
        self.assertEqual(voice.transcribe(loud(0.2), print_fn=lambda note: None), "")

    def test_silence_is_not_transcribed(self):
        def factory(name, device, compute_type):
            raise AssertionError("the model should not load for silence")

        voice = VoiceInput("small", model_factory=factory)
        self.assertEqual(voice.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), print_fn=lambda note: None), "")


class ListenTests(unittest.TestCase):
    class ScriptedVoice:
        def __init__(self, audio, text):
            self.audio = audio
            self.text = text

        def record(self, input_fn):
            return self.audio

        def transcribe(self, audio, print_fn):
            return self.text

    def test_returns_the_words_and_shows_what_was_heard(self):
        notes = []
        text = listen(self.ScriptedVoice(loud(1.0), "I slept badly"), input_fn=lambda prompt: "", print_fn=notes.append)
        self.assertEqual(text, "I slept badly")
        self.assertEqual(notes, [LISTENING_NOTE, "        [I heard: I slept badly]"])

    def test_nothing_heard_says_so_and_returns_nothing(self):
        notes = []
        text = listen(self.ScriptedVoice(np.zeros(0, dtype=np.float32), ""), input_fn=lambda prompt: "", print_fn=notes.append)
        self.assertEqual(text, "")
        self.assertEqual(notes[-1], NO_SPEECH_NOTE)

    def test_microphone_problem_is_shown_not_raised(self):
        voice = VoiceInput("small", sound_device=FakeSoundDevice(fail=True))
        notes = []
        self.assertEqual(listen(voice, input_fn=lambda prompt: "", print_fn=notes.append), "")
        self.assertEqual(notes[-1], NO_MICROPHONE_NOTE)


if __name__ == "__main__":
    unittest.main()
