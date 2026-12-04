---
name: compress
description: Rewrite a prompt, CLAUDE.md, skill, or other instruction text to use fewer tokens without losing meaning, with a before/after estimate.
disable-model-invocation: true
argument-hint: "<file path, or paste the text>"
---

# Compress

Input: `$ARGUMENTS` is a file path or the text itself. If empty, ask for one. (`${CLAUDE_SKILL_DIR}` below is this skill's folder; if it appears unexpanded, e.g. in Cursor, use the folder containing this SKILL.md. Cursor rules and `AGENTS.md` compress the same way as CLAUDE.md.)

## Procedure

1. Read the input once. Identify its purpose and what it must still make Claude do.
2. Measure: `python3 "${CLAUDE_SKILL_DIR}/scripts/estimate.py" <file>` for files. Interpreter order: `python3`, `python`, `py -3` (on Windows `python3` may be a failing Store stub; use the next). No Python at all: estimate as characters / 4.
3. Rewrite following `../optimize/references/prompt-patterns.md`:
   - Cut filler, hedging, politeness, restated context, defaults Claude already follows, duplicate examples.
   - Prefer imperative bullets over paragraphs. One rule, stated once.
   - Keep verbatim: code blocks, commands, URLs, identifiers, paths, numbers, error strings, hard constraints, and any "why" that is not obvious.
   - Never change meaning. If unsure whether something is load-bearing, keep it and flag it.
4. Output:
   - The compressed text.
   - `Before ~N tokens, after ~M tokens (-X%), estimated.`
   - Up to 3 bullets listing what was removed or merged, and any item kept but questionable.
5. For a file: show the result first. Write to the file only after the user agrees, and keep the original recoverable (git, or save as `<name>.orig`).
6. After writing, record the saving so `/token-optimizer:report` can count it: `python3 "${CLAUDE_SKILL_DIR}/scripts/estimate.py" --compare <name>.orig <name> --log`. Files loaded every session (CLAUDE.md, skills) save that amount each session.

## Do not

- Compress below clarity. A prompt that causes a retry costs more than it saved.
- Remove safety, security, or compliance rules.
- Translate or restyle beyond what shortens it.
