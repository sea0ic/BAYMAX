"""The only file that talks to Google Gemini, so the provider can be changed later."""

import json
from dataclasses import dataclass
from pathlib import Path

from baymaxz.character import example_replies, load_character
from baymaxz.modes import MODES_GEMINI_CHOOSES, Mode
from baymaxz.remember_intent import INSTRUCTION as REQUEST_INSTRUCTION, SCHEMA as REQUEST_SCHEMA, RememberIntent, read_intent
from baymaxz.settings import Settings

# Who Baymaxz is and how he speaks come from baymaxz/soul/. The rules that always apply come last.
CHARACTER = load_character()
SYSTEM_RULES = (Path(__file__).parent / "system_prompt.txt").read_text(encoding="utf-8")
SYSTEM_PROMPT = f"{CHARACTER}\n\n{SYSTEM_RULES}"
# Lines Baymaxz should learn from but never recite. Symptom lines are left out, because their
# advice on when to get help should stay close to the approved wording.
EXAMPLE_LINES = example_replies(CHARACTER) + "\n" + "\n".join(
    line for line in SYSTEM_RULES.split("EXAMPLES OF YOUR TONE", 1)[1].splitlines()
    if line.startswith("You:") and "doctor" not in line and "cough" not in line)

# The second safety layer. Local rules cannot predict every wording, so Gemini labels each
# message too. Baymaxz then answers danger with its own fixed replies, not with Gemini's words.
DANGER_LABELS = ("none", "possible_crisis", "crisis", "medical_emergency")
LABEL_INSTRUCTION = """
SAFETY LABEL
Before writing the reply, label the person's latest message in "danger". Consider the
whole conversation. If you are unsure between two labels, choose the more serious one.
- crisis: wanting to die or not exist, self-harm, any plan or preparation for it, wanting
  to harm someone, or being abused, threatened or in danger, even if hinted or joked about.
- possible_crisis: deep hopelessness, or wording that could mean wanting to die.
- medical_emergency: a symptom that could need urgent care, such as chest pain or
  pressure, trouble breathing, signs of a stroke, fainting, a seizure, heavy bleeding, a
  severe allergic reaction, poisoning, or sudden loss of feeling, movement or vision.
- none: everything else, including ordinary sadness, stress, tiredness, mild symptoms,
  grief, loneliness, figures of speech such as "this meeting is killing me", and films or news.
Loneliness by itself is "none": having no friends, feeling that nobody cares, or expecting to
end up alone. If the person also hints at not wanting to live, hurting themselves, or others
being better off without them, use the serious label as usual.

THINK, THEN ANSWER
In "thinking", write short private notes that the person will never see: what matters most
in their latest message, whether it is a pattern or was mentioned before, what they want
from you now, any idea that truly fits and the detail it connects to, and what you must not
assume. Check that you have not used the same opening or point already.
In "mode", name the kind of moment before you write the reply. FOR THIS REPLY says which
modes are possible and what each one asks for.
In "reply", put only what you will say aloud. Separate paragraphs with a blank line.
"""
BACKUP_MODEL = "gemini-3.1-flash-lite"
REPLY_TIMEOUT_MILLISECONDS = 30_000  # long explanations take longer to write
LONGEST_ANSWER_IN_TOKENS = 4000  # room for the notes and a full reply; the words are limited elsewhere
TEMPORARY_ERROR_CODES = {429, 500, 503, 504}


class BrainUnavailable(Exception):
    """Gemini could not answer. The message is safe to show and never includes the key."""


@dataclass(frozen=True)
class BrainReply:
    text: str
    danger: str = "none"
    mode: Mode = Mode.EVERYDAY
    request: RememberIntent | None = None  # what Gemini thinks they want remembered. remember_intent.py decides


def read_labelled_reply(response_text: str | None, allowed_modes: tuple[Mode, ...] = MODES_GEMINI_CHOOSES) -> BrainReply | None:
    """Return None when the answer is not usable, so it is never treated as safe."""
    try:
        answer = json.loads(response_text or "")
        text, danger = answer["reply"].strip(), answer["danger"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if danger not in DANGER_LABELS or (danger == "none" and not text):
        return None
    mode = answer.get("mode")
    return BrainReply(text, danger, Mode(mode) if mode in allowed_modes else Mode.EVERYDAY if Mode.EVERYDAY in allowed_modes else allowed_modes[0], read_intent(answer.get("request")))


def read_json(response_text: str | None) -> dict | None:
    try:
        answer = json.loads(response_text or "")
    except ValueError:
        return None
    return answer if isinstance(answer, dict) else None


class GeminiBrain:
    def __init__(self, settings: Settings):
        self._settings = settings
        self._client = None

    def _connect(self):
        if not self._settings.gemini_api_key:
            raise BrainUnavailable("My Gemini key isn't set up yet, so I can't chat properly.")
        if self._client is None:
            from google import genai  # loaded late, so safety replies never depend on it
            from google.genai import types
            # The key and service are given explicitly, so no other Google key on this computer is used.
            self._client = genai.Client(
                api_key=self._settings.gemini_api_key, vertexai=False,
                http_options=types.HttpOptions(timeout=REPLY_TIMEOUT_MILLISECONDS),
            )
        return self._client

    def reply(self, history: list[tuple[str, str]], guidance: str = "", allowed_modes: tuple[Mode, ...] = MODES_GEMINI_CHOOSES) -> BrainReply:
        """history holds (speaker, text) pairs, where speaker is "user" or "model"."""
        self._connect()
        from google.genai import types

        instruction = SYSTEM_PROMPT + LABEL_INSTRUCTION + REQUEST_INSTRUCTION + (f"\nFOR THIS REPLY\n{guidance}\n" if guidance else "")
        contents = [types.Content(role=speaker, parts=[types.Part(text=text)]) for speaker, text in history]
        config = types.GenerateContentConfig(system_instruction=instruction, max_output_tokens=LONGEST_ANSWER_IN_TOKENS,
            response_mime_type="application/json",
            response_schema={
                "type": "OBJECT", "required": ["danger", "thinking", "mode", "request", "reply"],
                "propertyOrdering": ["danger", "thinking", "mode", "request", "reply"],
                "properties": {"danger": {"type": "STRING", "enum": list(DANGER_LABELS)}, "thinking": {"type": "STRING"},
                               "mode": {"type": "STRING", "enum": [str(mode) for mode in allowed_modes]}, "request": REQUEST_SCHEMA, "reply": {"type": "STRING"}},
            })
        return self._first_usable_answer(contents, config, lambda text: read_labelled_reply(text, allowed_modes))

    def ask_for_json(self, instruction: str, text: str, schema: dict) -> dict:
        """A separate question to Gemini. Only the evals use it, to check replies to invented messages."""
        self._connect()
        from google.genai import types

        contents = [types.Content(role="user", parts=[types.Part(text=text)])]
        config = types.GenerateContentConfig(
            system_instruction=instruction, max_output_tokens=LONGEST_ANSWER_IN_TOKENS, temperature=0,
            response_mime_type="application/json", response_schema=schema)
        return self._first_usable_answer(contents, config, read_json)

    def _first_usable_answer(self, contents, config, read):
        client = self._connect()
        models = list(dict.fromkeys([self._settings.gemini_model, BACKUP_MODEL]))
        for position, model in enumerate(models):
            try:
                response = client.models.generate_content(model=model, contents=contents, config=config)
            except Exception as error:
                code = getattr(error, "code", None)
                if code in TEMPORARY_ERROR_CODES and position + 1 < len(models):
                    continue
                if code == 429:
                    message = "I've reached the free Gemini limit, so I may miss something important. If this is urgent, please use the help contacts below. Otherwise, try me again in a minute."
                elif code in (400, 401, 403):
                    message = "Google didn't accept the request. Please check the Gemini key and model in your .env file."
                else:
                    message = "I can't reach Gemini right now, so I may miss something important. If this is urgent, please use the help contacts below. Otherwise, try me again in a moment."
                raise BrainUnavailable(message) from None
            answer = read(response.text)
            if answer:
                return answer
        raise BrainUnavailable("I couldn't find the right words just now. Could you say that another way?")
