# Tracking every save

Three sources of truth, from most to least reliable.

## 1. Exact usage (measured)

Claude Code writes every API call's real token usage to `~/.claude/projects/**/*.jsonl`. `/token-optimizer:report` aggregates it:

- fresh input, cache writes, cache reads, output, thinking
- cache hit rate, peak context per session, weighted cost units (relative spend, no prices hardcoded)
- tool output entering context, largest single results, files re-read within a session

This is how you prove a change worked: compare sessions before and after with `--split YYYY-MM-DD`. It is an observation, not a controlled experiment; compare similar work.

## 2. Ledger (estimated, automatic)

`~/.claude/token-optimizer/ledger.jsonl`, appended by this plugin:

| Event | Written by | Counted as |
|---|---|---|
| Blocked read of a lockfile, `node_modules`, huge unranged file | guard hook | one-time, gross tokens not read (file size / 4) |
| Compressed memory file or skill | `estimate.py --compare --log` | recurring: saved on every session that loads it |

Gross numbers ignore the cost of the alternative (e.g. a Grep after a blocked read), so treat them as upper bounds.

## 3. Habit levers (visible in section 1, not logged)

| Lever | Where it shows up in the report |
|---|---|
| `/clear` between tasks | lower peak context, fewer cache reads per call |
| Disabling MCP servers, trimming CLAUDE.md | lower cache writes at session start |
| Narrow reads, bounded output | smaller entries under "tool output" and "largest results" |
| Lean mode | lower output tokens per call |
| Lower effort / smaller model | lower thinking and output share |

## Weekly routine

1. `/token-optimizer:report --since <last Monday>`
2. Act on the top two findings only.
3. Repeat next week with `--split <date you changed something>`.
