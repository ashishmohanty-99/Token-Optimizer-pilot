---
name: optimize
description: Cut token use and cost in AI coding sessions (Claude Code, Cursor). Use when the user mentions tokens, cost, context limits, slow or long sessions, or when a task is about to load large files, logs, or whole-repo exploration.
---

# Token optimizer (hub)

Goal: same quality, fewer tokens. Never trade correctness for savings. If a saving lowers confidence, say so in one line.

## 1. Diagnose first (one line, no essay)

Name the dominant cost before advising. Pick from:

| Driver | Symptom | Lever |
|---|---|---|
| Persistent context | Big CLAUDE.md / AGENTS.md / always-on rules, many skills/MCP servers, every turn starts heavy | the audit skill, trim, disable unused MCP |
| Session history | Long chat, many unrelated tasks | New chat per task (Claude Code: `/clear`), summarize mid-task (`/compact <focus>`) |
| Tool output | Whole-file reads, long logs, test dumps | Narrow reads, truncate output, delegate to subagent |
| Prompt verbosity | Pasted walls of text, repeated context | the compress skill |
| Output verbosity | Long recaps, full-file rewrites | the lean skill, ask for diffs |
| Model/effort | Heavy model for a simple task | Smaller model or lower effort for routine work |

Details and exact commands: `references/levers.md`. Prompt rewrite patterns: `references/prompt-patterns.md`. Read them only when needed.

## 2. Rules for yourself while working

Where the plugin's hooks run (Claude Code, Cursor) these are already injected or always-on and the read and output ones are enforced, so they apply even when this skill is not loaded. Elsewhere, follow them from here.

- Search before reading: Grep/Glob to locate, then Read with `offset`/`limit`. Do not read whole large files "to understand".
- Never re-read a file already in context unless it changed.
- Independent lookups go in one parallel batch, not sequential turns.
- Bound command output: `| head -n 50`, `| tail -n 30`, `--quiet`, `-q`, `--oneline`, `git --no-pager`. Filter test output to failures.
- Noisy exploration (many files, broad search, log digging) goes to a subagent that returns a short summary, not raw output.
- Edit with minimal diffs. Do not echo whole files back or restate what the user said.
- Skip lockfiles, build output, `node_modules`, minified or generated files unless the task is about them.
- Stop when done. No recap of what you just did beyond the result.
- If the request is ambiguous and exploring would be costly, ask one short question first.

## 3. When the user's prompt is bloated

If a prompt repeats itself, pastes content that exists as a file, or buries the ask: reply with a compressed rewrite plus one line on what was cut and the estimated saving. Keep every constraint, path, number, and example that changes the answer. Full procedure: the compress skill.

## 4. Actions only the user can take

Say these as short instructions, do not just describe them. Claude Code: `/clear`, `/compact <what to keep>`, `/context` (measure), `/cost` or `/usage`, `/model`, `/mcp` (disable unused servers). Other tools such as Cursor: start a new chat for a new task, pick a smaller model for routine work, and turn off unused MCP servers in settings. Do not tell the user to run a slash command you are not sure exists in their tool.

## 5. Output format when advising

Max 5 bullets, ranked by estimated saving, each: action, why, rough size of win. End with the single best next step. Mark estimates as estimates.
