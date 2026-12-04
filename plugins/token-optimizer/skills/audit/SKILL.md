---
name: audit
description: Audit this project and user setup for context bloat (CLAUDE.md, skills, agents, MCP servers, settings, large files) and rank fixes by estimated token savings.
disable-model-invocation: true
argument-hint: "[--plugins] [--json]"
---

# Token audit

1. Run the scanner (stdlib Python 3.9+, read-only). Use the first interpreter that works, in this order: `python3`, `python`, `py -3`. On Windows `python3` is often a Store stub that fails; just move to the next one, do not install anything without asking.

```
python3 "${CLAUDE_SKILL_DIR}/scripts/audit.py" --cwd . $ARGUMENTS
```

`${CLAUDE_SKILL_DIR}` is this skill's folder and `$ARGUMENTS` the user's flags. If they appear unexpanded (for example in Cursor), use the folder that contains this SKILL.md and any flags the user gave. The scanner understands Claude Code (CLAUDE.md, `.claude/`) and Cursor (AGENTS.md, `.cursor/rules`, `.cursor/mcp.json`, `.cursor/skills`) setups.

2. If Python is unavailable, do the manual checklist at the end of `../optimize/references/levers.md` instead, using the tool's own context view (Claude Code `/context`, `/mcp`) and `wc -l`.

3. Report, in this order and nothing more:
   - Always-loaded token estimate (memory + skill/agent descriptions) and the largest contributors.
   - Top 5 fixes ranked by estimated saving. Each: file, action, rough saving.
   - Habits worth changing, only if the evidence supports it.

4. Token counts are estimates (about 4 characters per token). Say so once. Suggest confirming real numbers in the tool's own context or usage view (Claude Code: `/context`), including MCP tool definitions, which the scanner can count but not size.

5. Do not edit anything during the audit. Offer to apply specific fixes, then wait. For rewriting memory files, rules, or skills, point to the compress skill (shown as `/token-optimizer:compress` in Claude Code, `/compress` in Cursor).
