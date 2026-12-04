# Changelog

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
