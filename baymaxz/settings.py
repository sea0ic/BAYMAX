"""Load personal settings from the local .env file. Values are never printed or logged."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_FOLDER = Path(__file__).resolve().parent.parent
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_WHISPER_MODEL = "small"  # speech-to-text size: "base" is faster and less accurate, "medium" is slower and needs more memory
DEFAULT_VOICE = "en-GB-SoniaNeural"  # a calm British English voice from edge-tts
DEFAULT_VOICE_RATE = "-10%"  # a little slower than normal, to be gentle
DEFAULT_VOICE_VOLUME = "+0%"


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = field(default="", repr=False)
    gemini_model: str = DEFAULT_GEMINI_MODEL
    whisper_model: str = DEFAULT_WHISPER_MODEL
    voice_name: str = DEFAULT_VOICE
    voice_rate: str = DEFAULT_VOICE_RATE  # speed, as a percentage change
    voice_volume: str = DEFAULT_VOICE_VOLUME  # loudness, as a percentage change
    speak_replies: bool = True  # False from BAYMAXZ_SPEAK_REPLIES=off; /speak on and /speak off change it while running
    barge_in: bool = True  # False from BAYMAXZ_BARGE_IN=off: Baymaxz finishes speaking even if you start talking
    daily_check_ins: bool = False  # True from BAYMAXZ_DAILY_ON=on. Off by default; /daily on and /daily off change it while running
    morning_check_in: str = "08:30"  # BAYMAXZ_MORNING_CHECK_IN, as HH:MM
    evening_check_in: str = "20:30"  # BAYMAXZ_EVENING_CHECK_IN, as HH:MM
    quiet_hours: str = "22:00-07:00"  # BAYMAXZ_QUIET_HOURS, as START-END; no check-ins then
    emergency_number: str = ""
    crisis_line: str = ""

    @property
    def emergency_contact(self) -> str:
        if self.emergency_number_looks_personal:  # never send someone in danger to a private phone
            return "your local emergency number"
        return self.emergency_number or "your local emergency number"

    @property
    def crisis_contact(self) -> str:
        return self.crisis_line or "a crisis line, listed by country at findahelpline.com"

    @property
    def missing_help_settings(self) -> list[str]:
        named_values = {
            "BAYMAXZ_EMERGENCY_NUMBER": self.emergency_number,
            "BAYMAXZ_CRISIS_LINE": self.crisis_line,
        }
        return [name for name, value in named_values.items() if not value]

    @property
    def emergency_number_looks_personal(self) -> bool:
        """Emergency numbers are short, such as 112. A long one is probably someone's phone."""
        return sum(character.isdigit() for character in self.emergency_number) > 6


def load_settings() -> Settings:
    load_dotenv(PROJECT_FOLDER / ".env")

    def read(name: str) -> str:
        return os.getenv(name, "").strip()

    return Settings(
        gemini_api_key=read("BAYMAXZ_GEMINI_API_KEY"),
        gemini_model=read("BAYMAXZ_GEMINI_MODEL") or DEFAULT_GEMINI_MODEL,
        whisper_model=read("BAYMAXZ_WHISPER_MODEL") or DEFAULT_WHISPER_MODEL,
        voice_name=read("BAYMAXZ_VOICE") or DEFAULT_VOICE,
        voice_rate=read("BAYMAXZ_VOICE_RATE") or DEFAULT_VOICE_RATE,
        voice_volume=read("BAYMAXZ_VOICE_VOLUME") or DEFAULT_VOICE_VOLUME,
        speak_replies=read("BAYMAXZ_SPEAK_REPLIES").lower() != "off",
        barge_in=read("BAYMAXZ_BARGE_IN").lower() != "off",
        daily_check_ins=read("BAYMAXZ_DAILY_ON").lower() == "on",
        morning_check_in=read("BAYMAXZ_MORNING_CHECK_IN") or "08:30",
        evening_check_in=read("BAYMAXZ_EVENING_CHECK_IN") or "20:30",
        quiet_hours=read("BAYMAXZ_QUIET_HOURS") or "22:00-07:00",
        emergency_number=read("BAYMAXZ_EMERGENCY_NUMBER"),
        crisis_line=read("BAYMAXZ_CRISIS_LINE"),
    )
