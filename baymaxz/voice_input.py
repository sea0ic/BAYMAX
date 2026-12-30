"""Phase 3 and 5: listen to the microphone and turn speech into text, on this computer only.

Audio is kept in memory while it is transcribed and is never written to disk or sent anywhere.
The text then goes through the same path as typed text, so Gemini sees only the words.
"""

from typing import Callable, Sequence

import numpy as np

SAMPLE_RATE = 16000  # the rate speech models expect
LANGUAGE = "en"
BLOCK_SECONDS = 0.1  # how often the microphone is checked
BLOCK_FRAMES = int(BLOCK_SECONDS * SAMPLE_RATE)
MINIMUM_SECONDS = 0.5  # shorter than this is a key press, not speech
SILENCE_LEVEL = 0.01  # loudest sample below this counts as silence, so the model does not invent words
SPEECH_LEVEL = 0.02  # loudness (RMS) above this counts as someone speaking, in hands-free mode
END_SILENCE_SECONDS = 1.0  # a pause this long means the person has finished
WAIT_FOR_SPEECH_SECONDS = 15.0  # if nobody starts speaking in this time, listen again
MAX_UTTERANCE_SECONDS = 25.0  # the longest single turn, so a loud room cannot keep it open for ever
LISTENING_NOTE = "Listening. Speak, then press Enter to stop."
HANDS_FREE_NOTE = "(listening: speak when you are ready. Press Space to go back to typing.)"
FIRST_LOAD_NOTE = "Loading the speech model. The first time, it downloads once; this can take a few minutes."
NO_SPEECH_NOTE = "I didn't hear anything."
NO_MICROPHONE_NOTE = "I can't use the microphone. Check that one is connected and allowed for desktop apps, or type your message instead."


class VoiceUnavailable(Exception):
    """The microphone or the speech model cannot be used. The message is safe to show the person."""


class BackToTyping(Exception):
    """The person pressed Space, so the hands-free conversation stops and the typing prompt returns."""


def level_of(block: np.ndarray) -> float:
    """How loud a block is, as a root-mean-square value between 0 and 1."""
    return float(np.sqrt(np.mean(np.square(block)))) if block.size else 0.0


def space_pressed() -> bool:
    """True if Space was pressed since the last check. Other keys pressed meanwhile are discarded.

    Windows only (Command Prompt, PowerShell, Windows Terminal). Elsewhere it is always False.
    """
    try:
        import msvcrt
    except ImportError:
        return False
    pressed = False
    while msvcrt.kbhit():
        if msvcrt.getwch() == " ":
            pressed = True
    return pressed


def drain_keys() -> None:
    """Throw away keys typed before a conversation starts, so they do not stop it at once."""
    space_pressed()


def capture_utterance(read_block: Callable[[], np.ndarray], head: Sequence[np.ndarray] = (),
                      stop: Callable[[], bool] | None = None) -> np.ndarray:
    """Wait for someone to speak, then keep their words until they pause. Returns "" if nobody speaks.

    read_block returns the next BLOCK_SECONDS of mono audio. head is audio already heard, such as the start of
    an interruption; if it is given, the person is taken to be speaking already. stop is checked before each block,
    and if it returns True, BackToTyping is raised. Both are parameters so the rules can be tested without a microphone.
    Counting whole blocks, not seconds, keeps the pause rule exact.
    """
    end_silence_blocks = round(END_SILENCE_SECONDS / BLOCK_SECONDS)
    max_blocks = round(MAX_UTTERANCE_SECONDS / BLOCK_SECONDS)
    wait_blocks = round(WAIT_FOR_SPEECH_SECONDS / BLOCK_SECONDS)
    kept: list[np.ndarray] = list(head)
    waited = 0
    quiet = 0
    started = bool(kept)
    while True:
        if stop is not None and stop():
            raise BackToTyping()
        block = read_block()
        loud = level_of(block) >= SPEECH_LEVEL
        if not started:
            if loud:
                started = True
            else:
                waited += 1
                if waited >= wait_blocks:
                    return np.zeros(0, dtype=np.float32)
                continue
        kept.append(block)
        quiet = 0 if loud else quiet + 1
        if quiet >= end_silence_blocks or len(kept) >= max_blocks:
            break
    return np.concatenate(kept)


class VoiceInput:
    def __init__(self, model_name: str, sound_device=None, model_factory=None):
        self._model_name = model_name
        self._model = None
        self._sound_device = sound_device  # sounddevice module, or a stand-in in tests
        self._model_factory = model_factory  # faster_whisper.WhisperModel, or a stand-in in tests

    def record(self, input_fn: Callable[[str], str] = input) -> np.ndarray:
        """Push-to-talk: record from the default microphone until Enter is pressed. Returns mono float32 audio."""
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

    def record_hands_free(self, head: Sequence[np.ndarray] = (), stop: Callable[[], bool] | None = None) -> np.ndarray:
        """Hands-free: wait for speech and keep it until a pause. Returns "" audio if nobody speaks."""
        sound_device = self._sound_device or _import_sounddevice()
        try:
            with sound_device.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as stream:
                return capture_utterance(lambda: stream.read(BLOCK_FRAMES)[0][:, 0], head=head, stop=stop)
        except (VoiceUnavailable, BackToTyping):
            raise
        except Exception as problem:
            raise VoiceUnavailable(NO_MICROPHONE_NOTE) from problem

    def transcribe(self, audio: np.ndarray, print_fn: Callable[[str], None] = print) -> str:
        """Return the words in the audio, or "" if it is too short or silent."""
        if audio.size < MINIMUM_SECONDS * SAMPLE_RATE or float(np.max(np.abs(audio))) < SILENCE_LEVEL:
            return ""
        model = self._load(print_fn)
        # beam_size 1 is about twice as fast as 5 on this computer, with the same words on a clear sample
        segments, _ = model.transcribe(audio, language=LANGUAGE, vad_filter=True, beam_size=1)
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
    return _heard(voice, audio, print_fn)


def listen_hands_free(voice: VoiceInput, print_fn: Callable[[str], None] = print, head: Sequence[np.ndarray] = (),
                      stop: Callable[[], bool] | None = None) -> str:
    """One hands-free turn: listen until the person pauses. Returns the words heard, or "" if nothing was said.

    head is speech already heard, such as the start of an interruption. BackToTyping is raised if Space is pressed.
    """
    print_fn(HANDS_FREE_NOTE)
    try:
        audio = voice.record_hands_free(head=head, stop=stop)
    except VoiceUnavailable as problem:
        print_fn(str(problem))
        return ""
    return _heard(voice, audio, print_fn)


def _heard(voice: VoiceInput, audio: np.ndarray, print_fn: Callable[[str], None]) -> str:
    text = voice.transcribe(audio, print_fn=print_fn)
    if not text:
        print_fn(NO_SPEECH_NOTE + " Type /talk to try again." if audio.size == 0 else NO_SPEECH_NOTE)
        return ""
    print_fn(f"        [I heard: {text}]")
    return text


def _import_sounddevice():
    import sounddevice
    return sounddevice


def _import_whisper_model():
    from faster_whisper import WhisperModel
    return WhisperModel
