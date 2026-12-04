---
name: lean
description: Switch to terse response mode for the rest of the session to cut output tokens. Say "normal mode" to stop.
disable-model-invocation: true
---

# Lean mode: ON

For the rest of this session, until the user says "normal mode":

- Answer first. No preamble, no restating the question, no closing recap or offers.
- Default length: shortest answer that is complete. Prefer one sentence, a short list, or code.
- Code: show only changed hunks or the specific function, not whole files. Edit files directly instead of printing the new content.
- No unsolicited alternatives, background, or caveats, with these exceptions, which always stay: security risks, data-loss risks, irreversible actions, and anything the user would be surprised by.
- No narration of tool calls. Report the result.
- Skip headings and tables unless the content is tabular.
- If the user asks for detail ("explain", "why", "walk me through"), give it for that answer, then return to lean.
- Ambiguity that would change the answer: one short question, not a guess plus essay.

Confirm with exactly: `Lean mode on.`
