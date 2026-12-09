# Token Optimizer: team guide (2-week pilot)

## What it is

A small add-on for Claude Code and Cursor that helps you use fewer AI tokens without losing quality. It works automatically from the moment you install it, in Claude Code and in Cursor: it gives the agent lean working rules, blocks or shortens wasteful file reads, deals with very long command output, and tells you when a chat has grown large enough to start a new one. Other AI coding tools get the same working rules through an `AGENTS.md` file. It can also show what is wasting tokens, shorten bloated rules and prompts, and make answers shorter. Everything runs on your own computer. Nothing is uploaded.

## What you need

- Claude Code or Cursor, with a Claude model (your team plan, or your own Anthropic API key)
- Python 3.9 or newer (needed for the automatic part and the scan; without it you only get the tips)
- Windows: Git for Windows (Claude Code uses its Git Bash to run the plugin's hooks)

## Install

**Claude Code** (type these in the Claude Code message box, one at a time):

```
/plugin marketplace add ashishmohanty-99/Token-Optimizer-pilot
/plugin install token-optimizer@token-optimizer-marketplace
```

Start a new session. Check it works by typing `/token-optimizer:audit`.

Already installed before version 0.5? Type `/plugin marketplace update token-optimizer-marketplace`, then `/plugin update token-optimizer@token-optimizer-marketplace`, and start a new session. The older version did nothing on its own.

After a day of normal work, type `/token-optimizer:report`. It should say "Active in N sessions". If it says the hooks are not running, tell the pilot lead.

**Cursor, from the team marketplace:** your Cursor admin imports `https://github.com/ashishmohanty-99/Token-Optimizer-pilot` under Dashboard, Settings, Plugins, Team Marketplaces, Import. Then install `token-optimizer` from the plugin list. (This admin route is the one step not yet confirmed; if it does not work, use the manual way below.)

**Cursor, or any other tool, with the installer (works for one person, about 2 minutes):**
1. On GitHub open the repository, click Code, Download ZIP, and unzip it.
2. Open a terminal in the unzipped folder and run `python install.py --project <path to your project>`. It finds Cursor and Claude Code on your machine and sets up each one, and adds the working rules to `AGENTS.md` in your project for any other AI tool.
3. Close the tool completely and reopen it.

To remove it later: `python install.py --project <path to your project> --uninstall`.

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
- In Cursor, when a chat grows long your message is held once with a notice to start a new chat. Start one for a new task, or send the message again to carry on. Long chats are the biggest token cost we measured.
- You may see the agent told that a read was blocked or shortened by token-optimizer. That is the plugin working; the agent then reads just the part it needs.
- To switch the automatic part off, set the environment variable `TOKEN_OPT_DISABLE=1`.
- If something breaks or an answer gets worse, say so in the feedback issue straight away. That is useful pilot data.
- To remove it: Claude Code: `/plugin uninstall token-optimizer@token-optimizer-marketplace`. Installer users: run it again with `--uninstall`.

## Who to ask

Pilot lead: Ashish Mohanty. Channel: Token Optimization. Bugs: https://github.com/ashishmohanty-99/Token-Optimizer-pilot/issues
