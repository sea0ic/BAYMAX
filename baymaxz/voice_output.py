"""Phase 4: speak Baymaxz's replies aloud, in a calm voice.

The text of each spoken reply is sent to Microsoft's voice service (edge-tts). DESIGN.md, section 5, records this
and asks for it to be stated clearly, which PRIVACY_NOTE does. The audio itself is played and not saved.
"""

import asyncio
import io
import re
from typing import Callable

import numpy as np

from baymaxz.settings import DEFAULT_VOICE, DEFAULT_VOICE_RATE as DEFAULT_RATE, DEFAULT_VOICE_VOLUME as DEFAULT_VOLUME

PAUSE_BEFORE_SECONDS = 0.3  # a short silence before speaking, so the first word is not clipped
PRIVACY_NOTE = ("Spoken replies are made by Microsoft's voice service, so the text of each reply is sent there. "
                "Type /speak off to stop.")
SPEAKING_FAILED_NOTE = "I couldn't speak that reply, so please read it above. Check your connection, or type /speak off."
SPEAK_ON_NOTE = "Spoken replies are on."
SPEAK_OFF_NOTE = "Spoken replies are off. Type /speak on to hear me again."
_PERCENT = re.compile(r"^[+-]\d{1,3}%$")

Synthesize = Callable[[str, str, str, str], bytes]
Play = Callable[[np.ndarray, int], None]


class VoiceOutput:
    def __init__(self, voice: str = DEFAULT_VOICE, rate: str = DEFAULT_RATE, volume: str = DEFAULT_VOLUME, on: bool = True,
                 synthesize: Synthesize | None = None, play: Play | None = None):
        self.voice = voice or DEFAULT_VOICE
        self.rate = rate if _PERCENT.match(rate) else DEFAULT_RATE  # a bad setting falls back, it does not crash
        self.volume = volume if _PERCENT.match(volume) else DEFAULT_VOLUME
        self.on = on
        self._synthesize = synthesize or _edge_synthesize
        self._play = play or _play_audio

    def speak(self, text: str) -> str:
        """Say the text aloud. Returns "" on success, or a note for the person if it could not be spoken."""
        if not self.on or not text.strip():
            return ""
        try:
            samples, rate = _decode(self._synthesize(text, self.voice, self.rate, self.volume))
            self._play(np.concatenate([np.zeros(int(PAUSE_BEFORE_SECONDS * rate), dtype=np.float32), samples]), rate)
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


def _play_audio(samples: np.ndarray, rate: int) -> None:
    import sounddevice

    sounddevice.play(samples, rate)
    sounddevice.wait()
