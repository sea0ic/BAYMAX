# Findings

How sure we are:

- **Measured:** a recorded test or count shows it. Most are small samples.
- **Observed:** seen in real replies, but not counted.
- **Judgement:** a reasoned choice, not yet tested.

## Writing for the model

| # | Finding | Evidence | Sure? |
|---|---|---|---|
| 1 | **Shallow replies came from our rules, not the model.** Check your own limits before blaming the model | Version 5 rejected replies over 80 words (`473b8cb`) | Observed |
| 2 | **A length target can cause invention.** Asked for 60 words about one sentence, Gemini fills the space with details nobody gave | Exam scenario; led to the 20 to 60 word target | Observed |
| 3 | **One length rule cannot fit every moment.** Too short was shallow, too long was an essay | Versions 5, 6 and 7 in [DESIGN.md](../DESIGN.md), section 2 | Observed |
| 4 | **Examples teach tone better than rules, but they get copied.** Keep them away from the test scenarios | Section 2 of the design. "Rant away, I'm listening" from `VOICE.md` appears in the latest log | Observed |
| 5 | **Give knowledge only when it fits the message.** Names kept in the prompt get recited | "As Epictetus reminds us" (`82c55a0`, fixed in `473b8cb`) | Observed |
| 6 | **Knowledge can become a false claim about the person.** A note about rereading turned into "you reread your notes" | Exam replies in both committed eval runs | Observed |

## Controlling behaviour

| # | Finding | Evidence | Sure? |
|---|---|---|---|
| 7 | **Two safety layers are needed.** Patterns are private and work offline but miss most wording. The model catches more but can be unavailable or wrong | 1 of 20 against 19 of 20. The label also missed one phrase in a repeat test, which then became a local pattern | Measured, small sample |
| 8 | **Promises belong in code; judgement can go to the model.** "I don't want advice" must not depend on a model. Telling a joke from bad news can | [RESPONSE_MODES.md](../docs/RESPONSE_MODES.md) | Judgement |
| 9 | **Banning phrases one by one never finishes.** Gemini finds new wording for the same guess. Changing what it is asked to do helps more | Exam: patterns alone still failed in run 2. It passed in run 3, after the mode and length also changed | Observed, one run |
| 10 | **Asking is better than guessing.** When nobody knows the cause, one open question is more honest than a likely reason | Owner's decision, 28 December 2026 | Judgement |
| 11 | **Withholding is safer than instructing.** What the model never receives, it cannot repeat | Basis of `baymaxz/memory.py`: protected facts never appear in what may be sent | Judgement, tested offline |
| 18 | **When a mistake would hurt, make the safe outcome the default.** Recognise what is harmless instead of listing everything harmful | 24 of 27 new painful phrases slipped past the word lists; none did after the default was turned around | Measured, invented phrases |
| 19 | **Use words for danger and context for meaning.** Word checks work offline and are predictable, but take "paint" for "pain". Context understands more, but needs Gemini and can be wrong | "I painted 8 rooms" got the strong pain reply | Measured offline; Gemini's part not tested yet |

## Testing

| # | Finding | Evidence | Sure? |
|---|---|---|---|
| 12 | **One pass proves little.** The same message gets a different reply each time | "A deadline moved by text" passed in run 2 and failed in run 3, though run 3 was also judged more strictly | Observed |
| 13 | **Automatic checks raise false alarms.** Two of the eight failures in run 3 were the checks' fault | [EVAL_HISTORY.md](EVAL_HISTORY.md) | Measured |
| 14 | **Checks also miss things.** "Springtime must carry that memory for you" passed, but nobody said it | Grandmother scenario, run 3 | Observed |
| 15 | **The free limit can look like bad quality.** Four of the eight failures in run 3 were Gemini being unavailable | Run 3 | Measured |
| 16 | **Scores from different runs cannot be compared directly** when scenarios and checks have changed | 18, 19 and 21 conversations, and a stricter judge added in run 3 | Measured |
| 17 | **The free limit is 500 requests a day for each model, not only a per-minute limit.** The chat model and the judge have separate limits, but the judge's model is also the chat's backup. Once the first runs out, both do | Google's error message, 28 December 2026 | Measured |

## Limits of what we know

- Every eval message is invented, and one person judges the replies. Real use may show different problems.
- A model judging a model can be wrong in both directions.
- The evidence behind the companion rules is mostly about people supporting people, not software. See [TRUSTED_SOURCES.md](../docs/TRUSTED_SOURCES.md).
- No clinician has reviewed the safety thresholds.
