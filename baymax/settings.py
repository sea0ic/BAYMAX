"""Load personal settings from the local .env file. Values are never printed or logged."""

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_FOLDER = Path(__file__).resolve().parent.parent
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str = field(default="", repr=False)
    gemini_model: str = DEFAULT_GEMINI_MODEL
    emergency_number: str = ""
    crisis_line: str = ""

    @property
    def emergency_contact(self) -> str:
        return self.emergency_number or "your local emergency number"

    @property
    def crisis_contact(self) -> str:
        return self.crisis_line or "a crisis line, listed by country at findahelpline.com"

    @property
    def missing_help_settings(self) -> list[str]:
        named_values = {
            "BAYMAX_EMERGENCY_NUMBER": self.emergency_number,
            "BAYMAX_CRISIS_LINE": self.crisis_line,
        }
        return [name for name, value in named_values.items() if not value]

    @property
    def help_settings_look_swapped(self) -> bool:
        """Emergency numbers are short. A long one here, beside a short crisis line, is probably a mix-up."""
        def digits(value: str) -> int:
            return sum(character.isdigit() for character in value)
        return digits(self.emergency_number) > 6 and 0 < digits(self.crisis_line) <= 3


def load_settings() -> Settings:
    load_dotenv(PROJECT_FOLDER / ".env")

    def read(name: str) -> str:
        return os.getenv(name, "").strip()

    return Settings(
        gemini_api_key=read("BAYMAX_GEMINI_API_KEY"),
        gemini_model=read("BAYMAX_GEMINI_MODEL") or DEFAULT_GEMINI_MODEL,
        emergency_number=read("BAYMAX_EMERGENCY_NUMBER"),
        crisis_line=read("BAYMAX_CRISIS_LINE"),
    )
