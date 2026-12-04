#!/usr/bin/env python3
"""Estimate token counts for files or stdin. Stdlib only.

Estimate = ceil(characters / 4). Real tokenizers differ (code and non-English
text usually tokenize heavier), so treat results as approximate.

Usage:
  estimate.py FILE [FILE ...]
  estimate.py -            (read stdin)
  estimate.py --json FILE
"""
import argparse
import datetime
import json
import os
import sys

CHARS_PER_TOKEN = 4


def estimate_tokens(text):
    """Approximate token count: ceil(len / 4). Empty string -> 0."""
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def log_saving(kind, tokens, detail):
    """Append a recurring saving (tokens saved on every load) to the ledger. Never raises."""
    try:
        base = os.environ.get("TOKEN_OPT_HOME") or os.path.join(
            os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"), "token-optimizer")
        os.makedirs(base, exist_ok=True)
        entry = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(), "kind": kind,
                 "tokens": int(tokens), "recurring": True, "detail": detail[-120:]}
        with open(os.path.join(base, "ledger.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except Exception:
        pass


def read_source(name):
    if name == "-":
        return sys.stdin.read()
    with open(name, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def main(argv=None):
    ap = argparse.ArgumentParser(description="Estimate tokens for files or stdin.")
    ap.add_argument("sources", nargs="+", help="file paths, or - for stdin")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--compare", action="store_true",
                    help="two sources: ORIGINAL then NEW; print tokens saved")
    ap.add_argument("--log", action="store_true",
                    help="with --compare: record the saving in the ledger (recurring per load)")
    args = ap.parse_args(argv)

    if args.compare:
        if len(args.sources) != 2:
            print("error: --compare needs exactly two sources", file=sys.stderr)
            return 2
        try:
            before = estimate_tokens(read_source(args.sources[0]))
            after = estimate_tokens(read_source(args.sources[1]))
        except OSError as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 1
        saved = before - after
        pct = (100.0 * saved / before) if before else 0.0
        print("before ~%d, after ~%d tokens, saved ~%d (%.0f%%), estimate" % (before, after, saved, pct))
        if args.log and saved > 0:
            log_saving("compress", saved, args.sources[1])
        return 0

    rows = []
    for name in args.sources:
        try:
            text = read_source(name)
        except OSError as exc:
            print("error: %s: %s" % (name, exc), file=sys.stderr)
            return 1
        rows.append(
            {
                "source": name,
                "chars": len(text),
                "words": len(text.split()),
                "lines": text.count("\n") + (1 if text and not text.endswith("\n") else 0),
                "est_tokens": estimate_tokens(text),
            }
        )

    total = sum(r["est_tokens"] for r in rows)
    if args.json:
        print(json.dumps({"files": rows, "total_est_tokens": total}, indent=2))
    else:
        print("%-48s %8s %7s %6s %10s" % ("source", "chars", "words", "lines", "~tokens"))
        for r in rows:
            print(
                "%-48s %8d %7d %6d %10d"
                % (r["source"][-48:], r["chars"], r["words"], r["lines"], r["est_tokens"])
            )
        if len(rows) > 1:
            print("%-48s %8s %7s %6s %10d" % ("TOTAL", "", "", "", total))
        print("(estimate: ~4 chars per token)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
