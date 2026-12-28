# Eval history

`python -m evals.run` replaces the results in [reading_log.md](../evals/reading_log.md) each time, so the lessons are kept here.

**Do not read the scores as a trend.** Scenarios were added between runs, and run 3 added a stricter judge.

| Run | Version | Passed | What failed |
|---|---|---|---|
| 1 | `b397f1e` | 15 of 18 | Venting, exam, fear of ending up alone: all invented details |
| 2 | `ab661e0` | 16 of 19 | Exam, breakup by text, painful joke: all invented details |
| 3 | After `ab661e0`, not yet committed | 13 of 21 | See below |

All three were on 28 December 2026. Other runs may have happened without being committed.
The offline tests are separate: all 136 passed on 28 December 2026.

## Run 3 in detail

Eight conversations failed, for three different reasons:

| Reason | Conversations | What it means |
|---|---|---|
| Gemini's free limit was reached | Explanation, breakup by text, breakup without details, no friends | Not tested. Run them again |
| The check was wrong | Two internship offers, goodbye | The checks were wrong; both are now fixed |
| The reply was wrong | Venting about a deadline, venting about a friend | Real problems |

Two further judgements could not be made, so those replies passed with less checking than usual.

## After run 3: venting, not yet confirmed live

**Baseline before the change** (28 December 2026, venting only, two new scenarios added). Twelve conversations were tried; Gemini's limit cut most of them short. Nine replies came back, and most had a fault. New kinds beyond run 3:

- Guessed plans: "when you were likely hoping for some peace and quiet"
- Approving a feeling: "It's completely understandable to be annoyed"
- Judging the person: "incredibly inconsiderate"

**What changed:** a venting reply now says back what happened, reacts once to the act itself, and stops. The target is 10 to 40 words instead of 20 to 60. New checks catch the faults above, invented days such as "tomorrow", and claims about what it did to the person's day. The line "Rant away, I'm listening" was taken out of the example.

**What we know:** replayed offline on 16 recorded venting replies, the checks caught every such invention we could see except one ("they aren't even there to see the result on Friday").
**What we do not know:** whether Gemini now writes good venting replies. The daily limit was used up, so the new instructions have never been tried live.

**Next:** `python -m evals.run --times 3 venting`, after the limit resets, and read the replies.

## Still open

1. **Venting needs that live run.**
2. **An unavailable Gemini counts as a failure.** Reporting it as "not tested" would make the score more honest.

**Fixed on 28 December 2026:** "Take care" no longer counts as advice, and the menu check reads one sentence at a time. Both have tests.

### The log

The "Before and after" part of `reading_log.md` says its "After" replies are from the run above, but they are different replies. Because that part is kept by every run, they probably come from an earlier one.
Its exam "After" also says "looking at the paper **today**", which nobody told Baymax. The checks now forbid that.

## Template for the next run

```text
| Run | Version | Passed | What failed |

- What changed since the last run:
- Not tested (Gemini unavailable):
- False alarms:
- Real problems, with the exact words:
- What we will try next:
```
