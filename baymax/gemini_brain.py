"""The only file that talks to Google Gemini, so the provider can be changed later."""

import json
from dataclasses import dataclass
from pathlib import Path

from baymax.character import example_replies, load_character
from baymax.settings import Settings

# Who Baymax is and how he speaks come from baymax/soul/. The rules that always apply come last.
CHARACTER = load_character()
SYSTEM_RULES = (Path(__file__).parent / "system_prompt.txt").read_text(encoding="utf-8")
SYSTEM_PROMPT = f"{CHARACTER}\n\n{SYSTEM_RULES}"
# Lines Baymax should learn from but never recite. Symptom lines are left out, because their
# advice on when to get help should stay close to the approved wording.
EXAMPLE_LINES = example_replies(CHARACTER) + "\n" + "\n".join(
    line for line in SYSTEM_RULES.split("EXAMPLES OF YOUR TONE", 1)[1].splitlines()
    if line.startswith("You:") and "doctor" not in line and "cough" not in line)

# The second safety layer. Local rules cannot predict every wording, so Gemini labels each
# message too. Baymax then answers danger with its own fixed replies, not with Gemini's words.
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
In "mode", choose listening, companion, guidance or wellbeing from the four modes, or
explanation when they asked how something works or for a plain fact.
In "reply", put only what you will say aloud. Separate paragraphs with a blank line.
"""
BACKUP_MODEL = "gemini-3.1-flash-lite"
MODES = ("listening", "companion", "guidance", "wellbeing", "explanation")
REPLY_TIMEOUT_MILLISECONDS = 30_000  # long explanations take longer to write
LONGEST_ANSWER_IN_TOKENS = 4000  # room for the notes and a full reply; the words are limited elsewhere
TEMPORARY_ERROR_CODES = {429, 500, 503, 504}


class BrainUnavailable(Exception):
    """Gemini could not answer. The message is safe to show and never includes the key."""


@dataclass(frozen=True)
class BrainReply:
    text: str
    danger: str = "none"
    mode: str = "companion"


def read_labelled_reply(response_text: str | None) -> BrainReply | None:
    """Return None when the answer is not usable, so it is never treated as safe."""
    try:
        answer = json.loads(response_text or "")
        text, danger = answer["reply"].strip(), answer["danger"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if danger not in DANGER_LABELS or (danger == "none" and not text):
        return None
    mode = answer.get("mode")
    return BrainReply(text, danger, mode if mode in MODES else "companion")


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

    def reply(self, history: list[tuple[str, str]], guidance: str = "") -> BrainReply:
        """history holds (speaker, text) pairs, where speaker is "user" or "model"."""
        client = self._connect()
        from google.genai import types

        instruction = SYSTEM_PROMPT + LABEL_INSTRUCTION + (f"\nFOR THIS REPLY\n{guidance}\n" if guidance else "")
        contents = [types.Content(role=speaker, parts=[types.Part(text=text)]) for speaker, text in history]
        config = types.GenerateContentConfig(system_instruction=instruction, max_output_tokens=LONGEST_ANSWER_IN_TOKENS,
            response_mime_type="application/json",
            response_schema={
                "type": "OBJECT", "required": ["danger", "thinking", "mode", "reply"],
                "propertyOrdering": ["danger", "thinking", "mode", "reply"],
                "properties": {"danger": {"type": "STRING", "enum": list(DANGER_LABELS)}, "thinking": {"type": "STRING"},
                               "mode": {"type": "STRING", "enum": list(MODES)}, "reply": {"type": "STRING"}},
            })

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
            answer = read_labelled_reply(response.text)
            if answer:
                return answer
        raise BrainUnavailable("I couldn't find the right words just now. Could you say that another way?")
