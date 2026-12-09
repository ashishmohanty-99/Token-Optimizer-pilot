# Changelog

## 0.5.0

Fixes the pilot finding that the plugin only reported waste and never acted on it.

- Host-neutral: `hooks/auto.py` is one core with Claude Code and Cursor adapters (host detected from the hook payload). Cursor plugin now ships hooks (`hooks/cursor-hooks.json`, cross-shell `run.cmd`) and an always-on rule (`rules/`). `install.py` sets up Cursor, Claude Code, or an `AGENTS.md` rules block for any other agent.
- Cursor defaults reworked from measurement (27 real chats: guards about 1% of new content, one long chat about 70% of re-sent history): the default Cursor hooks now act on chat length only (prompt held once per 50k tokens of chat with a "start a new chat" notice; `TOKEN_OPT_CHAT_MODE`, `TOKEN_OPT_CHAT_NUDGE`). Read and shell guards are opt-in there (`install.py --guards`). Rules now say to use targeted edits instead of rewriting whole files.
- Automatic hooks, active on install (`hooks/hooks.json`, `hooks/auto.py`): working rules injected at session and subagent start; junk reads blocked; large unranged reads capped to the first 400 lines; identical re-reads of unchanged files stopped; long Bash output trimmed to head and tail; `/clear` / `/compact` hint when context passes 120k tokens.
- Every automatic action and every plugin skill run is logged. `report` shows "What the plugin did" and says so when the hooks are not running; `--summary-json` and `aggregate.py` carry plugin-active sessions and interventions per participant.
- Switches: `TOKEN_OPT_DISABLE=1`, `TOKEN_OPT_MODE=observe`, threshold variables.
- Moved `extras/cursor-token-frugal.mdc` to `rules/token-frugal.mdc` (now always applied).
- Removed `extras/guard_read.py` (manual install, 200 KB threshold above the Read tool's own limit). `TOKEN_GUARD_MAX_BYTES` is replaced by `TOKEN_OPT_CAP_BYTES`.

## 0.4.0

- Cursor support: `.cursor-plugin/` manifests, docs/CURSOR.md, opt-in agent-requested rule.
- `audit` scans AGENTS.md, .cursorrules, .cursor/rules (alwaysApply vs scoped), .cursor/mcp.json, .cursor/skills.
- `usage_compare.py`: before/after per-user usage from any usage-export CSV (tokens per request for Auto mode).
- Skills no longer depend on a Claude-only path variable.

## 0.3.0

- Pilot kit: docs/PILOT.md, `report --summary-json` (numbers only), `aggregate.py` team table, feedback issue template.
- Guard hook is conservative by default (no dist/build); extend with TOKEN_GUARD_BLOCK_DIRS.
- Skills try python3, python, py -3 in order.

## 0.2.0

- New `/token-optimizer:report`: exact usage from session transcripts, tool-output and re-read analysis, before/after split.
- Savings ledger: guard hook and `estimate.py --compare --log` record estimated savings.
- docs/TRACKING.md.

## 0.1.0

- Skills: `optimize` (auto), `audit`, `compress`, `lean` (manual).
- Scripts: `audit.py`, `estimate.py`.
- Extras: optional `Read` guard hook and settings snippet.
- CI on Linux, macOS, Windows.
