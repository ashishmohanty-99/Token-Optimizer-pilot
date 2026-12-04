---
name: report
description: Show where tokens actually went (from session transcripts) and what this plugin saved, with optional before/after comparison.
disable-model-invocation: true
argument-hint: "[--project TEXT] [--since YYYY-MM-DD] [--split YYYY-MM-DD]"
---

# Token report

1. Run (stdlib Python 3.9+, read-only). Interpreter order: `python3`, `python`, `py -3` (on Windows `python3` may be a failing Store stub; use the next):

```
python3 "${CLAUDE_SKILL_DIR}/scripts/report.py" $ARGUMENTS
```

2. Summarize in at most 6 bullets, ranked by impact:
   - Biggest cost driver. Cache reads dominating with a huge peak context means long history: recommend `/clear` or `/compact` between tasks.
   - Sessions with the highest weighted units and why (peak context, call count).
   - Tool outputs or repeated file reads that entered context, with the specific fix.
   - Recorded savings from the ledger, labeled as estimates, split into one-time (guard blocks) and recurring (compressed files, per session).
   - If `--split` was used: the before/after change, with the caveat that it is not a controlled experiment.

3. Numbers come from exact API usage in transcripts. Savings in the ledger are estimates (about 4 characters per token). "Weighted units" express relative cost, not dollars.

4. Do not edit anything. Offer the next concrete action.
