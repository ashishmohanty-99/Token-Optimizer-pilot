# Using the plugin in Cursor (Claude models, including Auto)

Status: the Cursor packaging follows Cursor's plugin and hooks documentation (`.cursor-plugin/` manifest, `skills/`, `rules/`, hooks config). The hook script is tested against Cursor's documented payload format through both sh and PowerShell, but it has **not yet been tested in a live Cursor install**. Step 5 below is how the pilot finds out. Report every deviation.

## What works where

| Capability | Claude Code | Cursor (any model, incl. Auto) |
|---|---|---|
| Skills: optimize, audit, compress, lean | yes | expected; to be confirmed in the pilot |
| `audit` scans CLAUDE.md, skills, MCP, settings | yes | also scans AGENTS.md, `.cursorrules`, `.cursor/rules`, `.cursor/mcp.json`, `.cursor/skills` |
| `report` (exact tokens from transcripts) | yes | **no**: Cursor writes no transcripts |
| Tracking | transcripts + ledger | dashboard usage export + `usage_compare.py` |
| Working rules, always on | injected at session start | rule file `rules/token-frugal.mdc` |
| Long chat | hint to the model past 120k tokens | your prompt is held once per 50k tokens of chat, with a message to start a new chat; send it again to continue |
| Junk reads blocked; identical re-reads blocked once | yes | opt-in (`--guards`) |
| Big unranged read | capped to 400 lines | opt-in: blocked once with guidance |
| Long shell output | trimmed | opt-in: measured, model nudged |
| Activity ledger | yes | yes |

The `audit` and `compress` savings are model-independent: a shorter always-on rule or fewer MCP servers saves tokens whichever Claude model Auto selects.

## Install in Cursor

**Admin (Teams or Enterprise plans), once**
1. Dashboard, Settings, Plugins.
2. Under Team Marketplaces choose **Import**.
3. Paste `https://github.com/ashishmohanty-99/Token-Optimizer-pilot`.
4. Review the parsed plugin (`token-optimizer`), set Team Access to the pilot group, name it, save.

**Each participant**
1. Open the plugin list in Cursor and install `token-optimizer` from the team marketplace. (Or `/add-plugin` in the agent chat, per Cursor's docs.)
2. Open a new agent chat.

**Without the team marketplace (per person, about 2 minutes)**
1. Download the repo ZIP from GitHub and unzip (or `git clone`).
2. Run `python install.py --host cursor --project <your project folder>` from the unzipped folder. It adds the hooks to `~/.cursor/hooks.json` (keeping any you already have), copies the five skills to `~/.cursor/skills/`, and puts the always-on rule in `<project>/.cursor/rules/`.
3. Start a new agent chat. Undo any time with `python install.py --host cursor --uninstall`.

## Verify (5 minutes, each participant)

1. In an agent chat ask: "Run the token audit on this project." Expect the audit report, or a clear statement that Python is missing.
2. Ask: "Compress my AGENTS.md (or a rule file) with the compress skill." Expect a before/after estimate and no file write until you agree.
3. Send any message, then check that `~/.claude/token-optimizer/ledger.jsonl` exists and has a `session` line with `"host": "cursor"`. In a long chat (over about 50k tokens) your next message is held once with a "start a new chat" notice; that is the plugin working. No ledger means the hooks are not running: look at the Hooks tab under Customize, and the Hooks output channel, for errors.
4. Note anything that failed: skill not found, script path not resolved, Python missing, hooks not firing, a read that stayed blocked, skill descriptions all loading (see below).
5. Post the result in the pilot feedback issue.

Known unknowns to report back: whether the plugin's hooks and rule load from a team marketplace install; the exact field names of Cursor's Read tool input (the adapter accepts the common ones and treats any line or range field as a ranged read); whether manual skills (`disable-model-invocation`) stay hidden from the model in Cursor; whether the skill folder variable resolves (the skills fall back to "the folder containing this SKILL.md"); whether Cursor lists all five skill descriptions on every request.

## Tracking in Cursor

Cursor does not write per-call token records we can read, so use the team dashboard's usage export.

1. Admin exports usage (CSV) covering about 4 weeks before and the pilot period.
2. Run:
   ```
   python3 plugins/token-optimizer/skills/report/scripts/usage_compare.py \
     --csv usage.csv --user-col <user column> --date-col <date column> \
     --tokens-col "<input tokens column>" --tokens-col "<output tokens column>" \
     --requests-col "<requests column>" --split <pilot start YYYY-MM-DD> --anonymize
   ```
   Use whatever the export calls its columns; repeat `--tokens-col` to sum several.
3. Read the table: per user and team median change in **tokens per request**.

**Why per request:** with Auto, the model changes per request, and workload varies by week, so total tokens are a poor signal. Tokens per request is steadier, but still observational. Pair it with the static audit (before/after token estimates of always-on rules) and the feedback issue.

## Pilot success criteria for Cursor

- Install works for at least 90% of participants without manual fixes.
- Median tokens per request is lower after the pilot, for at least 60% of users with 3+ active days per window.
- Static audit shows lower always-on tokens for participants who acted on its findings.
- No participant reports lower answer quality.

If the dashboard export lacks per-request or per-token columns, say so in the feedback issue. The audit's static numbers then become the primary evidence, and we ask Cursor's admin tooling what else is available.
