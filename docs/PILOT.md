# Pilot and rollout guide

## Goal

Find out, with measured numbers, whether the plugin reduces token use without hurting work quality, before offering it to the whole organization.

## Roles

- **Pilot lead**: runs the pilot, collects summaries, makes the go/no-go call.
- **Participants**: 5 to 8 people who use Claude Code daily, on mixed OS (include at least one Windows and one macOS/Linux user).

## Timeline

| When | What |
|---|---|
| Day 0 | Lead confirms install works on one clean machine. Participants install (below) and note the date. |
| Days 1 to 14 | Work as usual: the plugin optimizes automatically. Run `/token-optimizer:audit` once and act on the top 2 findings. Use `/token-optimizer:lean` when you want short answers. On day 2, run `/token-optimizer:report` and confirm it says "Active in N sessions". |
| Day 14 | Everyone exports a summary (below) and fills the feedback issue. |
| Day 15 | Lead aggregates and decides. |

> Using Cursor (any Claude model, including Auto)? Follow [CURSOR.md](CURSOR.md) for install, verification, and tracking. The Claude Code steps below apply to people running Claude Code, including inside Cursor.

## Install (participants)

```
/plugin marketplace add ashishmohanty-99/Token-Optimizer-pilot
/plugin install token-optimizer@token-optimizer-marketplace
```

Requirements: Claude Code, Git (on Windows: Git for Windows, for Git Bash), Python 3.9+. Without Python the automatic hooks silently do nothing and only the manual skills remain, so treat Python as required for the pilot.

Already installed 0.4? Run `/plugin marketplace update token-optimizer-marketplace`, then `/plugin update token-optimizer@token-optimizer-marketplace`, and start a new session. 0.4 had no automatic part; 0.5 does.

Not on Claude Code, or no marketplace access? `python install.py --project <project>` from a clone of the repo sets up Cursor, Claude Code, or `AGENTS.md` rules for any other agent.

Install problems go in a feedback issue. Do not work around them silently; install failures are pilot data.

## Baseline

No setup needed. Claude Code already stores your past usage, so the report compares sessions before and after your install date.

## Export at day 14 (participants)

Use your install date as `YYYY-MM-DD`, and `--since` roughly 4 weeks earlier so the "before" window has enough sessions:

```
python3 "<plugin dir>/skills/report/scripts/report.py" --summary-json --label YOURNAME --since 2026-11-01 --split 2026-12-08 > YOURNAME.json
```

(Simplest: run `/token-optimizer:report --summary-json --label YOURNAME --since ... --split ...` and save the output.)

The summary contains numbers only. It has no file paths, commands, project names, or conversation content. Open the JSON and check before sending. Nothing is uploaded automatically; the plugin never sends data anywhere.

## Aggregate (lead)

```
python3 skills/report/scripts/aggregate.py pilot/*.json
```

Produces a per-person table and the team median change in weighted units per session. The "Plugin-active sessions" column shows who was really running the plugin; exclude people with 0 from the before/after verdict.

## Go / no-go criteria (suggested, adjust before the pilot starts)

Go to organization rollout when all hold:

1. Install succeeded for at least 90% of participants without manual fixes.
2. At least 60% of participants with enough data (3+ sessions per window) show lower units per session.
3. Median change in units per session is at least 10% lower. Treat this as an observation: task mix differs between windows.
4. No participant reports worse answer quality or blocked work attributable to the plugin (guard hook blocks, lean mode).
5. Fewer than 2 unresolved bugs of severity "blocks work".

If criteria 2 or 3 fail but 1, 4, 5 hold: extend the pilot 2 weeks and focus on habits (`/clear` between tasks, MCP trimming), which drive most of the effect.

## Rollback

`/plugin uninstall token-optimizer@token-optimizer-marketplace`. To pause without uninstalling, set `TOKEN_OPT_DISABLE=1` (or `TOKEN_OPT_MODE=observe` to log only). If the 0.4 guard hook was added to project settings by hand, remove that hook block. Nothing else persists except the ledger at `~/.claude/token-optimizer/`, which can be deleted.

## Organization rollout (after a successful pilot)

1. Tag the release you piloted (for example `v0.3.0`) and record the results in the repository.
2. Move or fork the repo to the organization if it should be owned there. Keep `main` protected with required CI and review.
3. Add the marketplace and the enabled plugin to each team repository's `.claude/settings.json` (block in the README), or have an administrator distribute it through managed settings.
4. Announce with the message below; name an owner and a channel for support.
5. Quarterly: re-run the aggregate, review the top cost drivers, update the skills.

## Announcement template

> We are rolling out the token-optimizer plugin for Claude Code. It cuts token waste automatically while you work (no commands needed) and shows where your tokens go: `/token-optimizer:audit` (one-time health check), `/token-optimizer:report` (your usage), `/token-optimizer:lean` (short answers). Install: `/plugin marketplace add ashishmohanty-99/Token-Optimizer-pilot` then `/plugin install token-optimizer@token-optimizer-marketplace`. Everything runs locally; nothing is uploaded. The biggest single saving is free: use `/clear` when you switch tasks. Questions and bugs: <channel / issue link>.
