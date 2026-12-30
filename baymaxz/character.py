"""Load who Baymaxz is (SOUL.md) and how he speaks (VOICE.md), so editing those files changes him."""

import re
from pathlib import Path

SOUL_FOLDER = Path(__file__).parent / "soul"


def without_owner_notes(document: str) -> str:
    """Leave out what is meant for the owner: the status lines, open questions and links to other files."""
    text = re.sub(r"^- \*\*(?:Status|Owner|Last reviewed):\*\*.*\n", "", document, flags=re.M)
    text = re.sub(r"^\*\*Open questions\*\*\n.*?^---\n", "", text, flags=re.M | re.S)
    # Gemini cannot open the linked safety document. system_prompt.txt gives it the limits in full.
    text = re.sub(r"^## Non-negotiables\n.*?(?=^## |\Z)", "", text, flags=re.M | re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def load_character() -> str:
    return "\n\n".join(
        without_owner_notes((SOUL_FOLDER / name).read_text(encoding="utf-8")) for name in ("SOUL.md", "VOICE.md"))


def example_replies(character: str) -> str:
    """Baymaxz's lines in the example conversations. He should learn from them, never recite them."""
    return "\n".join(re.findall(r"^> \*\*Baymaxz:\*\* (.*)$", character, flags=re.M))
