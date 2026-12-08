#!/usr/bin/env python3
"""Combine pilot participants' `report.py --summary-json` files into a team table. Stdlib only.

Usage:
  aggregate.py alice.json bob.json ...
  aggregate.py --json pilot/*.json

Each participant should have exported with the SAME --split date (their install date or the
pilot start date) so 'before' and 'after' windows are comparable. This is observational data,
not a controlled experiment.
"""
import argparse
import json
import statistics
import sys


def load(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or data.get("schema") != 1:
        raise ValueError("%s: not a report summary (schema 1)" % path)
    return data


def change(before, after):
    """Percent change of after vs before, or None."""
    if before and after is not None and before > 0:
        return 100.0 * (after - before) / before
    return None


def row(d, name):
    sp = d.get("split") or {}
    b, a = sp.get("before"), sp.get("after")
    ledger = d.get("ledger") or {}
    act = d.get("activity") or {}
    return {
        "who": d.get("label") or name,
        "before_sessions": b["sessions"] if b else 0,
        "after_sessions": a["sessions"] if a else 0,
        "units_per_session_change_pct": change(b and b["avg_weighted_per_session"], a and a["avg_weighted_per_session"]),
        "peak_ctx_change_pct": change(b and b["avg_peak_ctx"], a and a["avg_peak_ctx"]),
        "cache_hit": d.get("cache_hit"),
        "output_per_call": d.get("output_per_call"),
        "active_sessions": act.get("active_sessions", 0),
        "interventions": act.get("interventions", 0),
        "ledger_tokens": int(act["est_saved_tokens"]) if "est_saved_tokens" in act
        else sum(int(v.get("est_tokens", 0)) for v in ledger.values()),
    }


def pct(x):
    return "n/a" if x is None else "%+.0f%%" % x


def summarize(rows):
    vals = [r["units_per_session_change_pct"] for r in rows if r["units_per_session_change_pct"] is not None
            and r["before_sessions"] >= 3 and r["after_sessions"] >= 3]
    return {
        "participants": len(rows), "with_enough_data": len(vals),
        "median_units_per_session_change_pct": statistics.median(vals) if vals else None,
        "improved": sum(1 for v in vals if v < 0), "worse": sum(1 for v in vals if v > 0),
        "ledger_tokens_total": sum(r["ledger_tokens"] for r in rows),
        "plugin_active": sum(1 for r in rows if r["active_sessions"]),
        "interventions_total": sum(r["interventions"] for r in rows),
    }


def render(rows, s):
    out = ["# Pilot results", "",
           "| Who | Sessions before/after | Units per session | Peak context | Cache hit | Plugin-active sessions | Interventions | Est. tokens saved |",
           "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append("| %s | %d / %d | %s | %s | %s | %d | %d | %d |" % (
            r["who"], r["before_sessions"], r["after_sessions"], pct(r["units_per_session_change_pct"]),
            pct(r["peak_ctx_change_pct"]),
            "n/a" if r["cache_hit"] is None else "%.0f%%" % (100 * r["cache_hit"]),
            r["active_sessions"], r["interventions"], r["ledger_tokens"]))
    med = s["median_units_per_session_change_pct"]
    out += ["", "**Team:** %d participants, %d with enough data (3+ sessions in each window)." % (
        s["participants"], s["with_enough_data"]),
        "Median change in weighted units per session: **%s** (%d improved, %d worse)." % (pct(med), s["improved"], s["worse"]),
        "Automatic hooks ran for %d of %d participants: %d interventions, ~%d tokens kept out of context (estimate)." % (
            s["plugin_active"], s["participants"], s["interventions_total"], s["ledger_tokens_total"]),
        "A participant with 0 plugin-active sessions was not actually using the plugin (old version, no Python, or disabled).", "",
        "_Negative is better. Observational, not a controlled experiment: task mix differs between windows._"]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Aggregate pilot report summaries.")
    ap.add_argument("files", nargs="+")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    rows = []
    for f in args.files:
        try:
            rows.append(row(load(f), f.replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]))
        except (OSError, ValueError) as exc:
            print("error: %s" % exc, file=sys.stderr)
            return 1
    s = summarize(rows)
    print(json.dumps({"rows": rows, "summary": s}, indent=2) if args.json else render(rows, s))
    return 0


if __name__ == "__main__":
    sys.exit(main())
