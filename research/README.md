# Research and findings

What we learned while building Baymaxz: how we approached problems, what we changed, what worked and what did not.
The other documents say how Baymaxz works **now**. This folder says **how we got there**.

| File | What it holds |
|---|---|
| [APPROACH.md](APPROACH.md) | How we work, and the story of each improvement in order |
| [FINDINGS.md](FINDINGS.md) | Lessons, each with its evidence and how sure we are |
| [MEMORY_FLOW.md](MEMORY_FLOW.md) | How Baymaxz's memory is divided, and the path a message takes |
| [OUTSIDE_IDEAS.md](OUTSIDE_IDEAS.md) | Ideas from articles, and whether they fit Baymaxz |
| [EVAL_HISTORY.md](EVAL_HISTORY.md) | Results of each recorded eval run, and what is still failing |

## Keeping it up to date

Update it when a problem is understood, a fix is tested, a decision changes or an eval run teaches something.

- **Add to the story, do not rewrite it.** If a finding turns out to be wrong, say so beside it and give the date.
- **Give the evidence:** a commit, a reply or a test. Mark anything that is only our judgement.
- **Record failures too.** What did not work is often the most useful part.
- **Link, do not copy.** Rules belong in `DESIGN.md` and `docs/`.
- **Invented messages only.** The repository is public, so never add real conversations, health details, contacts or keys.

Started on 28 December 2026, from the git history, the design documents and the eval logs.
