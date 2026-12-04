# claude-token-optimizer

A Claude Code plugin that cuts unnecessary token use: it audits context bloat, compresses prompts and memory files, and keeps Claude's tool use and responses lean.

Design rule: the plugin must not be a source of bloat itself. Only one skill is auto-loaded (roughly 60 tokens of description). The rest are manual and cost nothing until you run them.

## What you get

| Skill | Trigger | What it does |
|---|---|---|
| `optimize` | Automatic, when tokens, cost, context size, or large reads come up | Diagnoses the dominant cost, applies token-frugal working rules (narrow reads, bounded output, subagents for noisy work), tells you which `/clear` / `/compact` / `/mcp` action helps |
| `/token-optimizer:audit` | Manual | Scans CLAUDE.md, skills, agents, MCP servers, settings, large files; ranks fixes by estimated savings |
| `/token-optimizer:compress <file or text>` | Manual | Rewrites a prompt, CLAUDE.md, or skill shorter with a before/after estimate; asks before overwriting |
| `/token-optimizer:lean` | Manual | Terse-response mode for the session (output tokens cost more than input) |
| `/token-optimizer:report` | Manual | Measured token usage from transcripts, biggest cost drivers, recorded savings, before/after comparison. See [docs/TRACKING.md](docs/TRACKING.md) |

Optional extras in `plugins/token-optimizer/extras/`: a `Read` guard hook that blocks lockfiles, `node_modules`, minified files, and huge unranged reads, plus a settings snippet with matching deny rules.

## Install

```
/plugin marketplace add ashishmohanty-99/Token-Optimizer-pilot
/plugin install token-optimizer@token-optimizer-marketplace
```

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

The repo also carries `.cursor-plugin/` manifests. Import `https://github.com/ashishmohanty-99/Token-Optimizer-pilot` as a team marketplace (admin) or copy the skill folders into `.cursor/skills/`. See [docs/CURSOR.md](docs/CURSOR.md). Not yet confirmed in a live Cursor install; the pilot does that.

### Piloting with a team

See [docs/PILOT.md](docs/PILOT.md): timeline, privacy-safe summary export, team aggregation, go/no-go criteria, rollback, and the organization rollout steps.

### Optional guard hook

1. Copy `plugins/token-optimizer/extras/guard_read.py` to `.claude/hooks/`.
2. Merge `extras/settings-snippet.json` into `.claude/settings.json` (use `python` instead of `python3` on Windows if needed).
3. Override when needed: `TOKEN_GUARD_DISABLE=1`, or raise `TOKEN_GUARD_MAX_BYTES`. By default it blocks only `node_modules`, `.git`, `__pycache__`, lockfiles, minified files, source maps, and huge unranged reads. Add more with `TOKEN_GUARD_BLOCK_DIRS="dist,build"`.
## Honest limits

- Token counts are estimates (about 4 characters per token). Confirm with `/context`.
- A plugin cannot change what Claude Code sends or what the model bills. It changes what ends up in context and how Claude behaves. The biggest wins come from habits: `/clear` between tasks, disabling unused MCP servers, a short CLAUDE.md.
- `lean` mode lowers output length; it will not help if input context is the problem. Run `audit` first.
- The scripts are covered by unit tests that run in CI (`.github/workflows/ci.yml`) on Linux, macOS, and Windows.

## Repo layout

```
.claude-plugin/marketplace.json        marketplace catalog
plugins/token-optimizer/
  .claude-plugin/plugin.json
  skills/{optimize,audit,compress,lean}/
  extras/                              optional hook + settings snippet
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
