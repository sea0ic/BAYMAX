"""Check that the BAYMAXZ Phase 0 environment is ready. Never prints secret values."""

import argparse
import importlib
import os
import re
import sqlite3
import subprocess
import sys
from pathlib import Path

PROJECT_FOLDER = Path(__file__).resolve().parent
KEY_NAME = "BAYMAXZ_GEMINI_API_KEY"
HELP_SETTING_NAMES = ("BAYMAXZ_EMERGENCY_NUMBER", "BAYMAXZ_CRISIS_LINE")
REQUIRED_MODULES = {
    "dotenv": "settings, Phase 0",
    "google.genai": "Gemini client, Phase 1",
    "faster_whisper": "listening, Phase 3",
    "edge_tts": "speaking, Phase 4",
    "apscheduler.schedulers.background": "check-ins, Phase 6",
    "PyQt6.QtWidgets": "desktop window, Phase 8",
}

failure_count = 0


def report(passed: bool, message: str) -> None:
    global failure_count
    failure_count += not passed
    print(f"[{'OK' if passed else 'FAIL'}] {message}", flush=True)


def check_python() -> None:
    report(sys.version_info[:2] == (3, 12), f"Python 3.12 (found {sys.version.split()[0]})")
    report(Path(sys.prefix).resolve() == PROJECT_FOLDER / ".venv", "Running inside this project's .venv")


def check_modules() -> None:
    for module_name, purpose in REQUIRED_MODULES.items():
        try:
            importlib.import_module(module_name)
            report(True, f"{module_name} ({purpose})")
        except Exception as error:
            report(False, f"{module_name} ({purpose}): {error}")


def check_memory_schema() -> None:
    """Run the documented SQL in a temporary in-memory database; nothing is saved."""
    try:
        document = (PROJECT_FOLDER / "docs" / "MEMORY_SCHEMA.md").read_text(encoding="utf-8")
        schema_sql = re.search(r"```sql\n(.*?)```", document, re.DOTALL).group(1)
        connection = sqlite3.connect(":memory:")
        connection.executescript(schema_sql)
        connection.close()
        report(True, "Documented memory schema is valid SQLite")
    except Exception as error:
        report(False, f"Memory schema: {error}")


def check_secret_is_ignored() -> None:
    try:
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", ".env"], cwd=PROJECT_FOLDER
        ).returncode == 0
        tracked = subprocess.run(
            ["git", "ls-files", "--error-unmatch", ".env"], cwd=PROJECT_FOLDER, capture_output=True
        ).returncode == 0
        report(ignored and not tracked, ".env is ignored by git and not tracked")
    except OSError as error:
        report(False, f"Could not run git: {error}")


def check_settings() -> str:
    try:
        from dotenv import load_dotenv
        load_dotenv(PROJECT_FOLDER / ".env")
    except ImportError:
        pass  # already reported by check_modules
    for setting_name in HELP_SETTING_NAMES:
        if not os.getenv(setting_name, "").strip():
            print(f"[TODO] Add {setting_name} to .env (needed before Phase 1)")
    from baymaxz.settings import load_settings
    if load_settings().emergency_number_looks_personal:
        report(False, "BAYMAXZ_EMERGENCY_NUMBER in .env looks like a personal phone number")
    api_key = os.getenv(KEY_NAME, "").strip()
    if api_key:
        report(True, f"{KEY_NAME} is set (value hidden)")
    else:
        print(f"[TODO] Add {KEY_NAME} to .env")
    return api_key


def test_gemini_key(api_key: str) -> None:
    if not api_key:
        report(False, "Cannot test the Gemini key because it is not set")
        return
    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=20_000))
        next(iter(client.models.list()))
        report(True, "Google accepted the Gemini key")
    except Exception as error:
        # Only the error type is shown, so a key can never leak through an error message.
        report(False, f"Gemini key test failed ({type(error).__name__}, code {getattr(error, 'code', 'none')})")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-gemini-key", action="store_true", help="ask Google whether the key works")
    arguments = parser.parse_args()

    check_python()
    check_modules()
    check_memory_schema()
    check_secret_is_ignored()
    api_key = check_settings()
    if arguments.test_gemini_key:
        test_gemini_key(api_key)

    print("\nEnvironment ready." if failure_count == 0 else f"\n{failure_count} check(s) failed.")
    return 1 if failure_count else 0


if __name__ == "__main__":
    sys.exit(main())
