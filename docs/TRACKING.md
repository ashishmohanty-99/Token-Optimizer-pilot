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

The automatic hooks (`hooks/auto.py`) write to it on their own, in every session, from every tool they run in (each line carries a `host`: `claude` or `cursor`):

| Event (`kind`) | Meaning | Counted as |
|---|---|---|
| `session`, `subagent` | working rules injected at start | activity: proves the plugin is running |
| `guard_block` | read of a lockfile, `node_modules`, minified file blocked | one-time saving, file size / 4, at most 25k (the Read tool's own limit) |
| `read_capped` | unranged read of a file over 48 KB cut to the first 400 lines | one-time saving: the part not read |
| `dup_read_blocked` | identical re-read of an unchanged file stopped | one-time saving: the read avoided |
| `read_forced` | the agent repeated a redirected big read to get the whole file | negative: undoes that read's claimed saving |
| `output_trimmed` | Bash output over ~3k tokens cut to head and tail | one-time saving: the part removed |
| `large_output` | long shell output in a tool whose hooks cannot trim it (Cursor) | observation only, not a saving |
| `context_nudge` | model told to suggest `/clear` or `/compact` (context over 120k) | activity; the effect shows in section 1 |
| `chat_nudge` | Cursor: prompt held with a "start a new chat" notice (every 50k tokens of chat) | activity; the effect shows in tokens per request |
| `skill_use` | a plugin skill was run | activity |
| `compress` | file compressed (`estimate.py --compare --log`) | recurring: saved on every session that loads it |

`/token-optimizer:report` shows these under "What the plugin did". Zero `session` events means the hooks are not running on that machine.

Gross numbers ignore the cost of the alternative (a Grep after a blocked read, a follow-up ranged read) and every later turn that would have re-sent the content, so they are rough. The rules cost about 110 tokens per session.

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
