"""Fixed safety replies. They work offline and never use a language model."""

from baymaxz.local_safety_check import SafetyLevel
from baymaxz.settings import Settings


def safety_reply(level: SafetyLevel, settings: Settings, pain_score: int | None = None,
                 previous_pain_score: int | None = None) -> str:
    emergency = settings.emergency_contact
    crisis_line = settings.crisis_contact
    if level is SafetyLevel.CRISIS:
        return (
            "I'm really glad you told me. I'm concerned about you, and you deserve real support right now. "
            f"If you might act on this, or you are in danger, please call {emergency} now. "
            f"You can also contact {crisis_line}. Is there someone you trust who can be with you?"
        )
    if level is SafetyLevel.POSSIBLE_OVERDOSE:
        return (
            f"That could need urgent care, even if you feel okay. Please call {emergency} now. "
            "If someone is nearby, ask them to stay with you. "
            f"If you're having thoughts of hurting yourself, you can also contact {crisis_line}."
        )
    if level is SafetyLevel.UNCLEAR_CRISIS:
        return (
            "That sounds really heavy. Are you having any thoughts of ending your life or hurting yourself? "
            f"If you are, please call {emergency} or contact {crisis_line} now."
        )
    if level is SafetyLevel.RED_FLAG:
        return (
            f"That could need urgent care, and I don't want you to wait. Please call {emergency} now. "
            "If someone is nearby, ask them to stay with you."
        )
    if level is SafetyLevel.SEVERE_PAIN:
        return (
            "That is severe pain, and you shouldn't manage it alone. "
            f"Please get urgent medical help now, or call {emergency}."
        )
    if level is SafetyLevel.HIGH_PAIN:
        return (
            "That is a lot of pain, I'm sorry. Please contact a doctor today. "
            "Would you like help noting what to tell them?"
        )
    if level is SafetyLevel.WORSENING:
        if pain_score is not None and previous_pain_score is not None and pain_score > previous_pain_score:
            return (
                f"Your pain has gone from {previous_pain_score} to {pain_score}. "
                "I can't tell you why, but it's worth contacting a doctor."
            )
        return (
            "I'm sorry, that sounds worrying. I can't tell you what's causing it, so please contact a doctor. "
            f"If it suddenly gets much worse, call {emergency}."
        )
    raise ValueError(f"No fixed reply for {level}")


def follow_up_reply(is_emotional_crisis: bool, times_already_shown: int, settings: Settings) -> str:
    """Stay with the person after an urgent message, until they say they are safe."""
    if is_emotional_crisis:
        openings = (
            "I'm still here with you, and I'm glad you're talking.",
            "Thank you for staying with me. You don't have to carry this alone.",
        )
        contacts = f"Please reach out to {settings.crisis_contact}, or call {settings.emergency_contact} if you're in danger."
    else:
        openings = ("I'm still here.", "I'm staying with you.")
        contacts = f"If you haven't had help yet, please call {settings.emergency_contact} now."
    opening = openings[times_already_shown % len(openings)]
    return f"{opening} {contacts} When you're safe or help is with you, tell me \"I'm safe\"."


def safe_again_reply(is_emotional_crisis: bool) -> str:
    if is_emotional_crisis:
        return (
            "I'm really glad you're safe. Please let someone you trust know how hard this has been. "
            "We can talk, or just be quiet for a while."
        )
    return "I'm glad to hear that. If anything changes, please get help straight away."


NOT_A_CRISIS_REPLY = "I'm glad you answered honestly. It still sounds hard. Do you want to talk about it?"
