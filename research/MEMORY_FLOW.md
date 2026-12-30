# How Baymaxz's memory works

Written on 28 December 2026. The full plan is in [PHASE2_MEMORY_PLAN.md](../docs/PHASE2_MEMORY_PLAN.md).

**Built so far:** everything below.

## The parts

Memory is divided twice: by **how long it lasts**, then by **how sensitive it is**.

```text
                         BAYMAXZ'S MEMORY
                                |
              +-----------------+------------------+
              |                                    |
     1. THIS CONVERSATION                  2. SAVED MEMORY
     last 60 messages at most              short facts, only when you ask
     gone when you close Baymaxz            a file on this computer
                                                   |
                                    +--------------+--------------+
                                    |                             |
                                ORDINARY                      PROTECTED
                                people, work or study,        health, breakup,
                                plans, preferences,           bereavement, unsure
                                projects
                                    |                             |
                                used when your message        used only after you
                                matches the fact, or once     raise it again
                                after a plan's date               |
                                    |                     +-------+--------+
                                may go to Gemini          |                |
                                (two facts at most)     HEALTH          BREAKUP,
                                                        may go to       BEREAVEMENT
                                                        Gemini          shown only on
                                                                        this computer
```

- A crisis is never saved.
- "Unsure" facts are never used in a reply. You can see them with `/memory`.

## The path of a message

"Remember this" is handled like a command, so saving never involves Gemini.

```text
your message
   -> /memory or "remember this"? --- yes ---> answered here, never sent to Gemini
   -> SAFETY CHECK ---------------- danger -> fixed safety reply, memory is not touched
   -> FIND matching facts, on this computer
   -> TOPIC RULE: hold back protected facts you have not raised
   -> GEMINI writes the reply, with at most two ordinary facts
   -> REPLY CHECK: nothing invented, and nothing that was held back
   -> Baymaxz's answer
```

A command that contains danger skips the first step and goes straight to the safety check.

## What leaves the computer

| What | Where it goes |
|---|---|
| The memory file | Stays here |
| Breakup and bereavement facts | Stay here |
| A saved health note, after you raise it again | To Gemini, with the message (owner's decision) |
| Up to two matching ordinary facts | To Gemini, with the message (owner's decision) |
| What you type in the chat | To Gemini, unless the safety check or a command handles it |

## An example over two days

1. Monday: "My leg is hurting." Baymaxz replies, and offers once to remember it.
2. You type `remember this`. It is kept for 14 days.
3. Tuesday: "My leg still hurts." The note goes along, marked "saved yesterday", so Baymaxz can ask how it compares.
4. If you say nothing about your leg, he does not bring it up.

## Which method this is

**Long-term conversational memory, with a small RAG step.** They are not alternatives: one is what is remembered, the other is how it reaches the reply.

| Term | Meaning | In Baymaxz |
|---|---|---|
| Conversational memory | Facts about the person, kept between conversations | The saved memory file |
| RAG (retrieval-augmented generation) | Find relevant text first, then give it to the model to write with | Matching facts go to Gemini with the message. The reviewed knowledge notes already work this way |

Facts are found by matching words, not by meaning. That is enough for a few dozen facts, and it is private and easy to check. Its weakness is unusual wording: "my sibling" does not find a fact about "my sister". Search by meaning with a small local model can be added later.

## The foundations

1. Safety comes first.
2. The person decides what is saved.
3. Painful subjects are the person's to raise.
4. Rules live in code: Gemini cannot mention a fact it was never given.
5. When in doubt, protect.
6. Deleted means gone, from the file and from later replies.

These come from the owner's decisions and from judgement, not from a published memory framework.

## Compared with SOUL.md

`SOUL.md` describes three levels: immediate, recent and long-term. "This conversation" is the immediate level. There is no separate recent level; dated plans play that part, because Baymaxz may ask about them once and they expire after 30 days.
