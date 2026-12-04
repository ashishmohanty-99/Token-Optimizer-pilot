# Using the plugin in Cursor (Claude models, including Auto)

Status: the Cursor packaging follows the layout of Cursor's own plugin repository (`.cursor-plugin/` manifests, `skills/` folders with `SKILL.md`). It has **not yet been tested in a live Cursor install**. Step 5 below is how the pilot finds out. Report every deviation.

## What works where

| Capability | Claude Code | Cursor (any model, incl. Auto) |
|---|---|---|
| Skills: optimize, audit, compress, lean | yes | expected; to be confirmed in the pilot |
| `audit` scans CLAUDE.md, skills, MCP, settings | yes | also scans AGENTS.md, `.cursorrules`, `.cursor/rules`, `.cursor/mcp.json`, `.cursor/skills` |
| `report` (exact tokens from transcripts) | yes | **no**: Cursor writes no transcripts |
| Tracking | transcripts + ledger | dashboard usage export + `usage_compare.py` |
| Read guard hook | optional | not provided |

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

**Fallback if the team marketplace is unavailable (manual, works per person)**
1. Download the repo ZIP from GitHub and unzip.
2. Copy the folders `plugins/token-optimizer/skills/optimize`, `audit`, `compress`, `lean`, `report` into `~/.cursor/skills/` (all projects) or `<project>/.cursor/skills/` (one project).
3. Optional always-available habits: copy `plugins/token-optimizer/extras/cursor-token-frugal.mdc` to `<project>/.cursor/rules/`. It is agent-requested, so it costs only its one-line description until used.

## Verify (5 minutes, each participant)

1. In an agent chat ask: "Run the token audit on this project." Expect the audit report, or a clear statement that Python is missing.
2. Ask: "Compress my AGENTS.md (or a rule file) with the compress skill." Expect a before/after estimate and no file write until you agree.
3. Note anything that failed: skill not found, script path not resolved, Python missing, skill descriptions all loading (see below).
4. Post the result in the pilot feedback issue.

Known unknowns to report back: whether manual skills (`disable-model-invocation`) stay hidden from the model in Cursor; whether the skill folder variable resolves (the skills fall back to "the folder containing this SKILL.md"); whether Cursor lists all five skill descriptions on every request.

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
