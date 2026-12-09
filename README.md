# token-optimizer

Cuts unnecessary token use in AI coding agents. One host-neutral core with thin adapters: it works automatically in Claude Code and Cursor, and gives every other agent the same working rules through `AGENTS.md`. It also audits context bloat, compresses prompts and memory files, and reports what it saved.

Design rule: the plugin must not be a source of bloat itself. Its always-on cost is about 110 tokens of working rules per session plus one skill description (roughly 60 tokens). The other skills are manual and cost nothing until you run them.

## What happens automatically

No setup and no commands. The same decisions run everywhere (`hooks/auto.py`); each tool gets the strongest form of each one that it allows a hook to take:

| Saving | Claude Code | Cursor | Any other agent |
|---|---|---|---|
| Six working rules (search before reading, read ranges, bound output, batch lookups, targeted edits, no recap) | injected at session and subagent start | always-on rule file | `AGENTS.md` block |
| Long chat (history re-sent on every step) | model suggests `/clear` or `/compact` past 120k tokens | your prompt is held once per 50k tokens of chat with a "start a new chat" message; send again to continue | rule only |
| Lockfiles, `node_modules`, `.git`, minified files, source maps | read blocked | read blocked (opt-in) | rule only |
| Unranged read of a file over 48 KB | cut to the first 400 lines, model told how to get the rest | blocked once with guidance (opt-in) | rule only |
| Identical re-read of an unchanged file | blocked once | blocked once (opt-in) | rule only |
| Shell output over about 3k tokens | trimmed to head and tail | measured, model told to bound similar commands (opt-in) | rule only |
| Activity log for `report` | yes | yes | no |

"Blocked once" means repeating the same call goes through, so the agent is never stuck.

**Why the Cursor guards are opt-in.** Measured on three weeks of real Cursor chats (27 chats, 1,084 file reads), the read and shell guards would have saved about 1% of new content, while each hook call costs a process start (about 4 seconds on the test machine). In the same data one 152-message chat accounted for roughly 70% of all history re-sent. So in Cursor the default hooks act on chat length only, once per message you send; add the guards with `install.py --host cursor --guards` if your project has very large files. The differences are limits of each tool's hook interface, not of this plugin: Cursor hooks cannot rewrite a read or replace shell output, and a tool with no hooks can only be given rules, which are advice to the model and not enforced.

Every hook action is logged locally and shown by the report skill under "What the plugin did". Needs Python 3.9+ (and, for Claude Code on Windows, Git Bash); without it the hooks do nothing and the session is unaffected. Each hooked tool call starts Python once, which adds a fraction of a second (more on machines with slow process startup).

Switches (environment variables): `TOKEN_OPT_DISABLE=1` off, `TOKEN_OPT_MODE=observe` log only, `TOKEN_OPT_CAP_BYTES`, `TOKEN_OPT_CAP_LINES`, `TOKEN_OPT_BASH_MAX`, `TOKEN_OPT_CTX_NUDGE` thresholds, `TOKEN_OPT_CHAT_NUDGE` (Cursor chat size per warning, default 50000) and `TOKEN_OPT_CHAT_MODE=block|warn|off`, `TOKEN_GUARD_BLOCK_DIRS="dist,build"` extra blocked folders.

## Skills

| Skill | Trigger | What it does |
|---|---|---|
| `optimize` | Automatic, when tokens, cost, context size, or large reads come up | Diagnoses the dominant cost and tells you which `/clear` / `/compact` / `/mcp` action helps |
| `/token-optimizer:audit` | Manual | Scans CLAUDE.md, skills, agents, MCP servers, settings, large files; ranks fixes by estimated savings |
| `/token-optimizer:compress <file or text>` | Manual | Rewrites a prompt, CLAUDE.md, or skill shorter with a before/after estimate; asks before overwriting |
| `/token-optimizer:lean` | Manual | Terse-response mode for the session (output tokens cost more than input) |
| `/token-optimizer:report` | Manual | Measured token usage from transcripts, biggest cost drivers, what the plugin did and saved, before/after comparison. See [docs/TRACKING.md](docs/TRACKING.md) |

Optional extra in `plugins/token-optimizer/extras/`: a Claude Code settings snippet with hard deny rules.

## Install

```
/plugin marketplace add ashishmohanty-99/Token-Optimizer-pilot
/plugin install token-optimizer@token-optimizer-marketplace
```

### Any tool, without a marketplace

```
git clone https://github.com/ashishmohanty-99/Token-Optimizer-pilot
python Token-Optimizer-pilot/install.py --project <your project folder>
```

The installer detects what is on the machine and sets up each tool: Cursor (user-level hooks in `~/.cursor/hooks.json`, skills, project rule file), Claude Code when the plugin is not installed (hooks in `~/.claude/settings.json`, skills), and an `AGENTS.md` rules block in the project for everything else (Codex, Copilot, Gemini CLI, Windsurf, Zed and other agents that read `AGENTS.md`). Pick one with `--host cursor|claude|agents`; undo with `--uninstall`. It is safe to re-run and keeps your existing hooks and `AGENTS.md` content. Use the marketplace or the installer for a given tool, not both.

### Roll out to a team

Commit this to the team repo's `.claude/settings.json`; members are prompted to install on trust:

```json
{
  "extraKnownMarketplaces": {
    "token-optimizer-marketplace": {
      "source": { "source": "github", "repo": "ashishmohanty-99/Token-Optimizer-pilot" }
    }
  },
  "enabledPlugins": { "token-optimizer@token-optimizer-marketplace": true }
}
```

### Local development

```
claude --plugin-dir ./plugins/token-optimizer
```

## Usage

```
/token-optimizer:audit
/token-optimizer:audit --plugins        # also scan installed plugin skills
/token-optimizer:compress CLAUDE.md
/token-optimizer:lean
/token-optimizer:report --since 2026-12-01
```

Or just talk: "this session is getting expensive", "why is my context so big". The `optimize` skill picks it up.

The scripts need Python 3.9+ (stdlib only). Without Python, `audit` falls back to a manual checklist and everything else still works.

### Cursor

The repo also carries `.cursor-plugin/` manifests with Cursor-format hooks and an always-on rule. Import `https://github.com/ashishmohanty-99/Token-Optimizer-pilot` as a team marketplace (admin), or run `install.py` per person. See [docs/CURSOR.md](docs/CURSOR.md). Built from Cursor's hook documentation and tested against its payload format, but not yet confirmed in a live Cursor install; the pilot does that.

### Piloting with a team

See [docs/PILOT.md](docs/PILOT.md): timeline, privacy-safe summary export, team aggregation, go/no-go criteria, rollback, and the organization rollout steps.

### Upgrading from 0.4

```
/plugin marketplace update token-optimizer-marketplace
/plugin update token-optimizer@token-optimizer-marketplace
```

Start a new session. If you installed the old optional guard by hand (`.claude/hooks/guard_read.py` plus a hook block in `.claude/settings.json`), remove both: the plugin now does this itself.

## Honest limits

- Token counts are estimates (about 4 characters per token). Confirm with `/context`.
- A plugin cannot change what the model bills per token. It changes what ends up in context and how Claude behaves. The automatic hooks cover reads, command output and working style; they do not clear history or disable MCP servers for you. The biggest wins still come from habits: `/clear` between tasks, disabling unused MCP servers, a short CLAUDE.md.
- Savings in the ledger are estimates. Enforcement needs a tool with hooks (Claude Code, Cursor); other agents get the rules only.
- The report skill's exact usage numbers come from Claude Code transcripts. In other tools it shows the plugin's activity log only; use `usage_compare.py` with the tool's usage export for before/after.
- `lean` mode lowers output length; it will not help if input context is the problem. Run `audit` first.
- The scripts are covered by unit tests that run in CI (`.github/workflows/ci.yml`) on Linux, macOS, and Windows.

## Repo layout

```
.claude-plugin/marketplace.json        marketplace catalog
plugins/token-optimizer/
  .claude-plugin/plugin.json
  .cursor-plugin/plugin.json
  hooks/auto.py                        host-neutral core + Claude Code and Cursor adapters
  hooks/hooks.json                     Claude Code hook registration
  hooks/cursor-hooks.json, run.cmd     Cursor hook registration and cross-shell launcher
  rules/token-frugal.mdc               always-on rule for Cursor
  skills/{optimize,audit,compress,lean,report}/
  extras/                              optional deny rules
install.py                             installer for any tool (Cursor, Claude Code, AGENTS.md)
scripts/validate.py                    structure checks
tests/                                 unit tests
```

## Roadmap

- Real tokenizer option (`--exact` via the token-counting API) for precise numbers.
- `audit --history`: analyze past session transcripts for the most expensive habits.
- Before/after benchmark fixtures to publish measured savings.
- Statusline snippet showing context usage.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). MIT licensed.
