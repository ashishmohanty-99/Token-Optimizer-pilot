# Contributing

1. Keep always-loaded text minimal. Any new auto-invoked skill needs a one-sentence description and a reason it cannot be manual (`disable-model-invocation: true`).
2. Put long reference material in `references/` files, loaded on demand.
3. Scripts: Python stdlib only, read-only by default, work on Linux/macOS/Windows.
4. Every behavior change needs a test in `tests/`.
5. Before opening a PR:

```
python scripts/validate.py
python -m unittest discover -s tests -v
```

6. Claims about savings must come from a measurement (`/context` before and after), not intuition. Include the numbers in the PR.
7. Bump the version in both `.claude-plugin/marketplace.json` and `plugins/token-optimizer/.claude-plugin/plugin.json` (CI checks they match) and add a CHANGELOG entry.
