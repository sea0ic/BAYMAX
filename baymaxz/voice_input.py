"""Phase 3: listen to the microphone and turn speech into text, on this computer only.

Audio is kept in memory while it is transcribed and is never written to disk or sent anywhere.
The text then goes through the same path as typed text, so Gemini sees only the words.
"""

from typing import Callable

import numpy as np

SAMPLE_RATE = 16000  # the rate speech models expect
LANGUAGE = "en"
MINIMUM_SECONDS = 0.5  # shorter than this is a key press, not speech
SILENCE_LEVEL = 0.01  # loudest sample below this counts as silence, so the model does not invent words
LISTENING_NOTE = "Listening. Speak, then press Enter to stop."
FIRST_LOAD_NOTE = "Loading the speech model. The first time, it downloads once; this can take a few minutes."
NO_SPEECH_NOTE = "I didn't hear anything. Type /talk to try again."
NO_MICROPHONE_NOTE = "I can't use the microphone. Check that one is connected and allowed for desktop apps, or type your message instead."


class VoiceUnavailable(Exception):
    """The microphone or the speech model cannot be used. The message is safe to show the person."""


class VoiceInput:
    def __init__(self, model_name: str, sound_device=None, model_factory=None):
        self._model_name = model_name
        self._model = None
        self._sound_device = sound_device  # sounddevice module, or a stand-in in tests
        self._model_factory = model_factory  # faster_whisper.WhisperModel, or a stand-in in tests

    def record(self, input_fn: Callable[[str], str] = input) -> np.ndarray:
        """Record from the default microphone until Enter is pressed. Returns mono float32 audio."""
        sound_device = self._sound_device or _import_sounddevice()
        chunks: list[np.ndarray] = []

        def keep(indata, frames, time, status):
            chunks.append(indata.copy())

        try:
            with sound_device.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=keep):
                input_fn("")  # recording continues in the background until Enter is pressed
        except Exception as problem:  # PortAudio errors: no device, or access is blocked
            raise VoiceUnavailable(NO_MICROPHONE_NOTE) from problem
        if not chunks:
            return np.zeros(0, dtype=np.float32)
        return np.concatenate(chunks)[:, 0]

    def transcribe(self, audio: np.ndarray, print_fn: Callable[[str], None] = print) -> str:
        """Return the words in the audio, or "" if it is too short or silent."""
        if audio.size < MINIMUM_SECONDS * SAMPLE_RATE or float(np.max(np.abs(audio))) < SILENCE_LEVEL:
            return ""
        model = self._load(print_fn)
        segments, _ = model.transcribe(audio, language=LANGUAGE, vad_filter=True, beam_size=5)
        return " ".join(segment.text.strip() for segment in segments).strip()

    def _load(self, print_fn: Callable[[str], None]):
        if self._model is None:
            print_fn(FIRST_LOAD_NOTE)
            factory = self._model_factory or _import_whisper_model()
            self._model = factory(self._model_name, device="cpu", compute_type="int8")
        return self._model


def listen(voice: VoiceInput, input_fn: Callable[[str], str] = input, print_fn: Callable[[str], None] = print) -> str:
    """One push-to-talk turn. Returns the words heard, or "" after saying why nothing was heard."""
    print_fn(LISTENING_NOTE)
    try:
        audio = voice.record(input_fn=input_fn)
    except VoiceUnavailable as problem:
        print_fn(str(problem))
        return ""
    text = voice.transcribe(audio, print_fn=print_fn)
    if not text:
        print_fn(NO_SPEECH_NOTE)
        return ""
    print_fn(f"        [I heard: {text}]")
    return text


def _import_sounddevice():
    import sounddevice
    return sounddevice


def _import_whisper_model():
    from faster_whisper import WhisperModel
    return WhisperModel
