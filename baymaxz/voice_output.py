"""Phase 4 and 5: speak Baymaxz's replies aloud, in a calm voice. In /conversation you can stop him by speaking, or by pressing Space.

The text of each spoken reply is sent to Microsoft's voice service (edge-tts). DESIGN.md, section 5, records this
and asks for it to be stated clearly, which PRIVACY_NOTE does. The audio itself is played and not saved.
"""

import asyncio
import io
import re
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

import numpy as np

from baymaxz.settings import DEFAULT_VOICE, DEFAULT_VOICE_RATE as DEFAULT_RATE, DEFAULT_VOICE_VOLUME as DEFAULT_VOLUME
from baymaxz.voice_input import BLOCK_SECONDS, SAMPLE_RATE, level_of

PAUSE_BEFORE_SECONDS = 0.3  # a short silence before speaking, so the first word is not clipped
CHUNK_SECONDS = 0.1  # playback is written in pieces this long, so it can be stopped quickly
BARGE_IN_LEVEL = 0.08  # the person's voice must be at least this loud (RMS) to interrupt; use headphones, or speakers can trigger it
BARGE_IN_SECONDS = 0.4  # ...and stay this loud, so a cough or a knock does not interrupt
BARGE_IN_GRACE_SECONDS = 0.8  # ignore the first moments of a reply, while the speakers settle
RECENT_SECONDS = 1.5  # speech from this long before an interruption is kept, so its start is not lost
PRIVACY_NOTE = ("Spoken replies are made by Microsoft's voice service, so the text of each reply is sent there. "
                "Type /speak off to stop.")
SPEAKING_FAILED_NOTE = "I couldn't speak that reply, so please read it above. Check your connection, or type /speak off."
SPEAK_ON_NOTE = "Spoken replies are on."
SPEAK_OFF_NOTE = "Spoken replies are off. Type /speak on to hear me again."
_PERCENT = re.compile(r"^[+-]\d{1,3}%$")

Synthesize = Callable[[str, str, str, str], bytes]


@dataclass
class Playback:
    """How one reply ended."""
    interrupted: bool = False  # the person started speaking, so the reply stopped
    stopped: bool = False  # Space was pressed, so the reply stopped and typing returns
    heard: list = field(default_factory=list)  # the person's voice from just before the interruption


class VoiceOutput:
    def __init__(self, voice: str = DEFAULT_VOICE, rate: str = DEFAULT_RATE, volume: str = DEFAULT_VOLUME, on: bool = True,
                 barge_in: bool = True, synthesize: Synthesize | None = None, play: Callable[[np.ndarray, int], Playback] | None = None):
        self.voice = voice or DEFAULT_VOICE
        self.rate = rate if _PERCENT.match(rate) else DEFAULT_RATE  # a bad setting falls back, it does not crash
        self.volume = volume if _PERCENT.match(volume) else DEFAULT_VOLUME
        self.on = on
        self.barge_in = barge_in  # True: the person's voice can interrupt. Only used in /conversation
        self.stop: Callable[[], bool] | None = None  # set only during /conversation: returns True when Space was pressed
        self.interrupted = False  # the last reply was stopped by the person's voice
        self.stopped = False  # the last reply was stopped by Space
        self.heard: list = []  # the person's voice from just before the interruption, for the next listen
        self._speaking = threading.Lock()  # one reply at a time, even when a check-in is spoken from another thread
        self._synthesize = synthesize or _edge_synthesize
        self._play = play or (lambda samples, rate: _play_with_barge_in(samples, rate, voice_allowed=self.barge_in, stop=self.stop))

    def speak(self, text: str) -> str:
        """Say the text aloud. Returns "" on success, or a note for the person if it could not be spoken."""
        self.interrupted = self.stopped = False
        self.heard = []
        if not self.on or not text.strip():
            return ""
        with self._speaking:
            try:
                samples, rate = _decode(self._synthesize(text, self.voice, self.rate, self.volume))
                padded = np.concatenate([np.zeros(int(PAUSE_BEFORE_SECONDS * rate), dtype=np.float32), samples])
                result = self._play(padded, rate)
                self.interrupted, self.stopped, self.heard = result.interrupted, result.stopped, result.heard
            except Exception:  # network, voice or audio-device problems: the text is already on screen
                return SPEAKING_FAILED_NOTE
        return ""


def _edge_synthesize(text: str, voice: str, rate: str, volume: str) -> bytes:
    import edge_tts

    async def collect() -> bytes:
        audio = bytearray()
        communicate = edge_tts.Communicate(text, voice, rate=rate, volume=volume)
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
        return bytes(audio)

    return asyncio.run(collect())


def _decode(mp3: bytes) -> tuple[np.ndarray, int]:
    import soundfile

    if not mp3:
        raise ValueError("the voice service sent no audio")
    samples, rate = soundfile.read(io.BytesIO(mp3), dtype="float32")
    return samples, rate


def _play_with_barge_in(samples: np.ndarray, rate: int, sound_device=None, voice_allowed: bool = True,
                        stop: Callable[[], bool] | None = None) -> Playback:
    """Play the reply in small pieces. Stops if the person speaks (when voice_allowed) or if stop() returns True.

    If the microphone cannot be opened, the person's voice cannot interrupt, but Space still can.
    """
    import sounddevice

    device = sound_device or sounddevice
    finished = threading.Event()
    interrupted = threading.Event()
    heard: list = []

    def listen_for_the_person() -> None:
        try:
            block = int(BLOCK_SECONDS * SAMPLE_RATE)
            recent: deque = deque(maxlen=int(RECENT_SECONDS / BLOCK_SECONDS))
            with device.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as microphone:
                elapsed = 0.0
                loud_for = 0.0
                while not finished.is_set():
                    chunk = microphone.read(block)[0][:, 0]
                    recent.append(chunk)
                    elapsed += BLOCK_SECONDS
                    if elapsed < BARGE_IN_GRACE_SECONDS:
                        continue
                    loud_for = loud_for + BLOCK_SECONDS if level_of(chunk) >= BARGE_IN_LEVEL else 0.0
                    if loud_for >= BARGE_IN_SECONDS:
                        heard.extend(recent)
                        interrupted.set()
                        return
        except Exception:
            return

    watcher = None
    if voice_allowed:
        watcher = threading.Thread(target=listen_for_the_person, daemon=True)
        watcher.start()
    stopped = False
    try:
        piece = int(CHUNK_SECONDS * rate)
        with device.OutputStream(samplerate=rate, channels=1, dtype="float32") as speaker:
            for start in range(0, len(samples), piece):
                if interrupted.is_set():
                    break
                if stop is not None and stop():
                    stopped = True
                    break
                speaker.write(samples[start:start + piece].reshape(-1, 1))
    finally:
        finished.set()
        if watcher is not None:
            watcher.join(timeout=1.0)
    return Playback(interrupted=interrupted.is_set(), stopped=stopped, heard=list(heard))
