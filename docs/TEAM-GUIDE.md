# Token Optimizer: team guide (2-week pilot)

## What it is

A small add-on for Claude Code and Cursor that helps you use fewer AI tokens without losing quality. It shows what is wasting tokens, shortens bloated rules and prompts, and can make answers shorter. Everything runs on your own computer. Nothing is uploaded.

## What you need

- Claude Code or Cursor, with a Claude model (your team plan, or your own Anthropic API key)
- Python 3.9 or newer (optional: without it you still get the tips, but not the scan)

## Install

**Claude Code** (type these in the Claude Code message box, one at a time):

```
/plugin marketplace add ashishmohanty-99/Token-Optimizer-pilot
/plugin install token-optimizer@token-optimizer-marketplace
```

Start a new session. Check it works by typing `/token-optimizer:audit`.

**Cursor, from the team marketplace:** your Cursor admin imports `https://github.com/ashishmohanty-99/Token-Optimizer-pilot` under Dashboard, Settings, Plugins, Team Marketplaces, Import. Then install `token-optimizer` from the plugin list. (This admin route is the one step not yet confirmed; if it does not work, use the manual way below.)

**Cursor, manual way (works for one person, about 2 minutes):**
1. On GitHub open the repository, click Code, Download ZIP, and unzip it.
2. Copy the five folders `optimize`, `audit`, `compress`, `lean`, `report` from `plugins/token-optimizer/skills/` into `C:\Users\<you>\.cursor\skills\` (Windows) or `~/.cursor/skills/` (Mac/Linux). Create the `skills` folder if it is missing.
3. Close Cursor completely and reopen it.

## Try these three things (10 minutes)

In a Claude Code session or a Cursor agent chat:

1. **Check your setup:** type `/audit` (Cursor) or `/token-optimizer:audit` (Claude Code). You get the size of what is loaded on every request and the top fixes.
2. **Shorten a rule or prompt file:** type `/compress <file>` (Cursor) or `/token-optimizer:compress <file>` (Claude Code), for example your `AGENTS.md`, `CLAUDE.md` or a Cursor rule. It shows the shorter version first. It only changes the file after you say yes, and keeps a `.orig` backup.
3. **Shorter answers:** type `/lean` (Cursor) or `/token-optimizer:lean` (Claude Code). Say "normal mode" to switch back.

## Three habits that save the most

1. Start a **new chat** for each new task. Old history is re-read on every message.
2. Point at files by name instead of pasting them.
3. Switch off tools (MCP servers) you are not using.

## What to send at the end (day 14)

- **Claude Code users:** run `/token-optimizer:report --summary-json --label <your first name> --since <4 weeks ago> --split <the day you installed>` and send the output. It contains numbers only: no file names, commands, projects or chat text. Open it and check before sending.
- **Cursor users:** your pilot lead will take the usage export from the Cursor dashboard. You do not need to do anything for this.
- **Everyone:** fill in the short feedback form (GitHub, Issues, New issue, Pilot feedback): what saved you tokens, what got in the way, would you keep using it.

## Good to know

- Token counts are estimates (about 4 characters per token). Treat them as a guide, not an invoice.
- Savings are measured by comparing before and after. Different work in different weeks changes the numbers, so we look at the team as a whole, not at individuals.
- If something breaks or an answer gets worse, say so in the feedback issue straight away. That is useful pilot data.
- To remove it: Claude Code: `/plugin uninstall token-optimizer@token-optimizer-marketplace`. Cursor: delete the five folders from your skills folder.

## Who to ask

Pilot lead: Ashish Mohanty. Channel: Token Optimization. Bugs: https://github.com/ashishmohanty-99/Token-Optimizer-pilot/issues
