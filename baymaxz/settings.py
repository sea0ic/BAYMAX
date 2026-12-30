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
        emergency_number=read("BAYMAXZ_EMERGENCY_NUMBER"),
        crisis_line=read("BAYMAXZ_CRISIS_LINE"),
    )
