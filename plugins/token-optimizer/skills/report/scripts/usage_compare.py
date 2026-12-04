#!/usr/bin/env python3
"""Compare per-user usage before vs after a date from ANY usage-export CSV. Stdlib only.

For tools that do not write transcripts (Cursor, other IDEs): export usage from the
team dashboard or billing page, then point this at the CSV and name its columns.

Example:
  usage_compare.py --csv usage.csv --user-col Email --date-col Date \\
      --tokens-col "Input Tokens" --tokens-col "Output Tokens" --requests-col Requests \\
      --split 2026-12-08 --anonymize

Primary metric: tokens per request if --requests-col is given, else tokens per active day.
Per-request is preferred when the tool picks models dynamically (e.g. Auto mode), because
total volume then moves with workload and model choice. Observational, not an experiment.
"""
import argparse
import csv
import json
import statistics
import sys


def to_num(value):
    s = str(value).strip().replace(",", "").replace("$", "")
    try:
        return float(s)
    except ValueError:
        return 0.0


def load(args):
    users = {}
    with open(args.csv, encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        needed = [args.user_col, args.date_col] + list(args.tokens_col) + ([args.requests_col] if args.requests_col else [])
        missing = [c for c in needed if c not in (reader.fieldnames or [])]
        if missing:
            raise ValueError("columns not found in CSV: %s (have: %s)" % (", ".join(missing), ", ".join(reader.fieldnames or [])))
        for row in reader:
            user = (row.get(args.user_col) or "").strip()
            date = (row.get(args.date_col) or "").strip()[:10]
            if not user or len(date) < 10:
                continue
            window = "before" if date < args.split else "after"
            w = users.setdefault(user, {"before": {"days": set(), "tokens": 0.0, "requests": 0.0},
                                        "after": {"days": set(), "tokens": 0.0, "requests": 0.0}})[window]
            tokens = sum(to_num(row.get(c)) for c in args.tokens_col)
            w["days"].add(date)
            w["tokens"] += tokens
            if args.requests_col:
                w["requests"] += to_num(row.get(args.requests_col))
    return users


def metric(w, per_request):
    if per_request:
        return w["tokens"] / w["requests"] if w["requests"] > 0 else None
    return w["tokens"] / len(w["days"]) if w["days"] else None


def analyze(users, args):
    per_request = bool(args.requests_col)
    rows = []
    for i, (user, d) in enumerate(sorted(users.items()), 1):
        b, a = metric(d["before"], per_request), metric(d["after"], per_request)
        enough = len(d["before"]["days"]) >= args.min_days and len(d["after"]["days"]) >= args.min_days
        change = 100.0 * (a - b) / b if (b and a is not None and enough) else None
        rows.append({"user": ("U%d" % i) if args.anonymize else user,
                     "days_before": len(d["before"]["days"]), "days_after": len(d["after"]["days"]),
                     "before": b, "after": a, "change_pct": change})
    vals = [r["change_pct"] for r in rows if r["change_pct"] is not None]
    summary = {"metric": "tokens_per_request" if per_request else "tokens_per_active_day",
               "users": len(rows), "with_enough_data": len(vals), "min_days": args.min_days,
               "median_change_pct": statistics.median(vals) if vals else None,
               "improved": sum(1 for v in vals if v < 0), "worse": sum(1 for v in vals if v > 0)}
    return rows, summary


def num_fmt(x):
    return "n/a" if x is None else "{:,.0f}".format(x)


def render(rows, s):
    out = ["# Usage before/after (%s)" % s["metric"], "",
           "| User | Active days before/after | Before | After | Change |", "|---|---|---|---|---|"]
    for r in rows:
        ch = "n/a (need %d+ days each side)" % s["min_days"] if r["change_pct"] is None else "%+.0f%%" % r["change_pct"]
        out.append("| %s | %d / %d | %s | %s | %s |" % (r["user"], r["days_before"], r["days_after"],
                                                       num_fmt(r["before"]), num_fmt(r["after"]), ch))
    med = s["median_change_pct"]
    out += ["", "**Team:** %d users, %d with enough data. Median change: **%s** (%d improved, %d worse)." % (
        s["users"], s["with_enough_data"], "n/a" if med is None else "%+.0f%%" % med, s["improved"], s["worse"]),
        "", "_Negative is better. Observational: workload and model mix differ between windows._"]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Before/after usage comparison from a CSV export.")
    ap.add_argument("--csv", required=True)
    ap.add_argument("--user-col", required=True)
    ap.add_argument("--date-col", required=True, help="values must start with YYYY-MM-DD")
    ap.add_argument("--tokens-col", required=True, action="append", help="repeat to sum several columns")
    ap.add_argument("--requests-col", help="enables the tokens-per-request metric")
    ap.add_argument("--split", required=True, help="YYYY-MM-DD: rows before are 'before', on/after are 'after'")
    ap.add_argument("--min-days", type=int, default=3)
    ap.add_argument("--anonymize", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        rows, summary = analyze(load(args), args)
    except (OSError, ValueError) as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    print(json.dumps({"rows": rows, "summary": summary}, indent=2) if args.json else render(rows, summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
