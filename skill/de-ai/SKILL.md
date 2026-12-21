---
name: de-ai
description: "Check and edit Chinese or English writing when the user asks to humanize a draft, remove generic AI phrasing or 去 AI 味. Marathon can run the optional text checks directly."
---

# Edit for the intended reader

Check the user's purpose, audience, medium, preferred language and any examples they provided. Preserve the author's voice. Never assume that a particular tone or punctuation style is normal for a team. Use the user’s instructions if they differ from the examples in [patterns](patterns.md).

## Scope

- **Check**. For feedback, identify specific problems, quote brief examples and explain the possible misunderstanding. Leave the file unchanged.
- **Rewrite**. When asked, revise the supplied text while preserving facts, spelling of names, numbers, citations and links. Return a draft. Sending messages, publishing and changing unrelated files require their own authorization.

## Review

1. Start with the reader's task. Is the main point easy to find? Would the intended reader know what to do next?
2. Optionally run `python scripts/ai_tells.py <file-or-folder> --examples 5` from this skill. Add `--spoken` for narration. Treat matches as suggestions. Check facts and context before changing any phrase.
3. Read relevant sections of [patterns](patterns.md). For a paper use `--genre <baseline.json>` only with a suitable comparison set in that language and field. For short replies see [chat review](references/chat-eval.md).
4. Keep effective passages as written. Focus on ambiguous claims, unnecessary repetition and a mismatch between the wording and the audience.
5. For files, keep the original and compare it with the draft using `python scripts/fact_diff.py <original> <rewrite>`. Review each difference and restore any accidental change. Inspect the finished passage in context and explain meaningful changes if asked.

The script measures selected language patterns. It cannot establish who wrote the text or decide whether the work is ready for its audience.
