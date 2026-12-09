#!/usr/bin/env python3
"""Token usage report from Claude Code session transcripts. Read-only, stdlib only.

Reads ~/.claude/projects/*/*.jsonl (exact API usage per call) and the savings
ledger written by this plugin. Reports where tokens went and what was saved.

Weighted cost units express relative spend without hardcoding prices:
  fresh input x1, cache read x0.1, cache write 5m x1.25, 1h x2, output x5
(output includes thinking). Override with --weights.

Usage:
  report.py [--project TEXT] [--since YYYY-MM-DD] [--split YYYY-MM-DD] [--top N] [--json]
"""
import argparse
import collections
import json
import os
import sys
from pathlib import Path

DEFAULT_WEIGHTS = {"fresh": 1.0, "read": 0.1, "write5m": 1.25, "write1h": 2.0, "output": 5.0}
CHARS_PER_TOKEN = 4
TOOL_VERSION = "0.5.0"
# ledger kinds written by hooks/auto.py and estimate.py
SAVING_KINDS = ("guard_block", "read_capped", "read_forced", "dup_read_blocked", "output_trimmed", "compress")
ACTION_KINDS = ("guard_block", "read_capped", "dup_read_blocked", "output_trimmed", "large_output", "context_nudge", "chat_nudge")
KIND_LABELS = {
    "session": "sessions with the working rules injected",
    "subagent": "subagents given the working rules",
    "guard_block": "junk reads blocked (lockfiles, node_modules, minified)",
    "read_capped": "large reads capped or redirected to a line range",
    "read_forced": "large reads the model then insisted on (saving undone)",
    "large_output": "long command outputs flagged to the model (host cannot trim)",
    "dup_read_blocked": "re-reads of unchanged files stopped",
    "output_trimmed": "long command outputs trimmed",
    "context_nudge": "large-context hints (/clear, /compact)",
    "chat_nudge": "long-chat warnings (start a new chat)",
    "skill_use": "plugin skills run",
    "compress": "files compressed (saved again every session)",
}


def claude_dir():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or (Path.home() / ".claude"))


def ledger_path():
    base = os.environ.get("TOKEN_OPT_HOME")
    return (Path(base) if base else claude_dir() / "token-optimizer") / "ledger.jsonl"


def num(x):
    return x if isinstance(x, (int, float)) else 0


def weighted(call, w):
    return (call["fresh"] * w["fresh"] + call["read"] * w["read"] + call["write5m"] * w["write5m"]
            + call["write1h"] * w["write1h"] + call["output"] * w["output"])


def parse_usage(u):
    created = num(u.get("cache_creation_input_tokens"))
    cc = u.get("cache_creation") or {}
    w5, w1 = cc.get("ephemeral_5m_input_tokens"), cc.get("ephemeral_1h_input_tokens")
    if w5 is None and w1 is None:
        w5, w1 = created, 0
    details = u.get("output_tokens_details") or {}
    return {
        "fresh": num(u.get("input_tokens")), "read": num(u.get("cache_read_input_tokens")),
        "write5m": num(w5), "write1h": num(w1), "output": num(u.get("output_tokens")),
        "thinking": num(details.get("thinking_tokens")),
    }


def block_chars(content):
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(len(b.get("text", "")) if isinstance(b, dict) else len(str(b)) for b in content)
    return 0


def transcript_files(projects_dir, project):
    files = list(projects_dir.glob("*/*.jsonl")) + list(projects_dir.glob("*/*/subagents/*.jsonl"))
    if project:
        files = [f for f in files if project.lower() in str(f).lower()]
    return sorted(files)


def load(files, since):
    """Return (calls, tool_results, reads). Calls are deduped by message id."""
    calls = {}
    tool_names = {}
    results = []
    reads = collections.Counter()
    for f in files:
        try:
            fh = open(f, encoding="utf-8", errors="replace")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(o, dict):
                    continue
                msg = o.get("message") if isinstance(o.get("message"), dict) else {}
                ts = o.get("timestamp") or ""
                if since and ts[:10] < since:
                    continue
                sid = o.get("sessionId") or f.stem
                if o.get("type") == "assistant":
                    for b in msg.get("content") or []:
                        if isinstance(b, dict) and b.get("type") == "tool_use":
                            inp = b.get("input") or {}
                            hint = inp.get("file_path") or inp.get("command") or inp.get("pattern") or ""
                            first_time = b.get("id") not in tool_names
                            tool_names[b.get("id")] = (b.get("name"), " ".join(str(hint).split())[:70], sid)
                            if first_time and b.get("name") == "Read" and inp.get("file_path"):
                                reads[(sid, inp["file_path"])] += 1
                    usage = msg.get("usage")
                    if isinstance(usage, dict) and msg.get("id"):
                        c = parse_usage(usage)
                        c.update(session=sid, ts=ts, cwd=o.get("cwd") or "", model=msg.get("model") or "")
                        old = calls.get(msg["id"])
                        if old is None or c["output"] >= old["output"]:
                            calls[msg["id"]] = c
                elif o.get("type") == "user":
                    content = msg.get("content")
                    if isinstance(content, list):
                        for b in content:
                            if isinstance(b, dict) and b.get("type") == "tool_result":
                                name, hint, s = tool_names.get(b.get("tool_use_id"), ("?", "", sid))
                                results.append((block_chars(b.get("content")) // CHARS_PER_TOKEN, name, hint, s))
    return list(calls.values()), results, reads


def load_ledger(since):
    out = []
    try:
        with open(ledger_path(), encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if isinstance(e, dict) and not (since and (e.get("ts") or "")[:10] < since):
                    out.append(e)
    except OSError:
        pass
    return out


def summarize(calls, w):
    t = collections.Counter()
    for c in calls:
        for k in ("fresh", "read", "write5m", "write1h", "output", "thinking"):
            t[k] += c[k]
        t["calls"] += 1
        t["weighted"] += weighted(c, w)
    total_in = t["fresh"] + t["read"] + t["write5m"] + t["write1h"]
    t["cache_hit"] = (t["read"] / total_in) if total_in else 0.0
    return t


def by_session(calls, w):
    s = {}
    for c in calls:
        d = s.setdefault(c["session"], {"session": c["session"], "start": c["ts"], "calls": 0,
                                        "peak_ctx": 0, "weighted": 0.0, "output": 0, "cwd": c["cwd"]})
        d["calls"] += 1
        d["start"] = min(d["start"], c["ts"]) if c["ts"] else d["start"]
        d["peak_ctx"] = max(d["peak_ctx"], c["fresh"] + c["read"] + c["write5m"] + c["write1h"])
        d["weighted"] += weighted(c, w)
        d["output"] += c["output"]
    return list(s.values())


def window_stats(sessions):
    n = len(sessions)
    if not n:
        return None
    calls = sum(s["calls"] for s in sessions)
    return {"sessions": n, "avg_weighted_per_session": sum(s["weighted"] for s in sessions) / n,
            "avg_weighted_per_call": sum(s["weighted"] for s in sessions) / max(calls, 1),
            "avg_peak_ctx": sum(s["peak_ctx"] for s in sessions) / n}


def build(args):
    w = dict(DEFAULT_WEIGHTS)
    if args.weights:
        w.update({k: float(v) for k, v in json.loads(args.weights).items()})
    files = transcript_files(Path(args.projects_dir), args.project)
    calls, results, reads = load(files, args.since)
    sessions = by_session(calls, w)
    tools = collections.defaultdict(lambda: [0, 0])
    for tok, name, _, _ in results:
        tools[name][0] += 1
        tools[name][1] += tok
    daily = collections.defaultdict(float)
    for c in calls:
        daily[c["ts"][:10]] += weighted(c, w)
    ledger = load_ledger(args.since)
    saved = collections.defaultdict(lambda: [0, 0])
    for e in ledger:
        row = saved[e.get("kind", "?")]
        row[0] += 1
        row[1] += int(num(e.get("tokens")))
    report = {
        "files": len(files), "totals": dict(summarize(calls, w)), "weights": w,
        "top_sessions": sorted(sessions, key=lambda s: -s["weighted"])[:args.top],
        "daily": dict(sorted(daily.items())[-14:]),
        "tools": sorted(([n, c, t] for n, (c, t) in tools.items()), key=lambda r: -r[2])[:args.top],
        "largest_results": sorted(results, reverse=True)[:args.top],
        "repeated_reads": [[p, n, s] for (s, p), n in reads.most_common(args.top) if n > 1],
        "ledger": {k: {"events": v[0], "est_tokens": v[1]} for k, v in saved.items()},
        "activity": {
            "active_sessions": len({e.get("session") for e in ledger
                                    if e.get("kind") == "session" or e.get("kind") in ACTION_KINDS}),
            "interventions": sum(saved[k][0] for k in ACTION_KINDS if k in saved),
            "skill_uses": saved["skill_use"][0] if "skill_use" in saved else 0,
            "est_saved_tokens": sum(saved[k][1] for k in SAVING_KINDS if k in saved),
            "hosts": sorted({str(e.get("host")) for e in ledger if e.get("host")}),
        },
        "overall": window_stats(sessions),
    }
    if args.split:
        before = [s for s in sessions if s["start"][:10] < args.split]
        after = [s for s in sessions if s["start"][:10] >= args.split]
        report["split"] = {"date": args.split, "before": window_stats(before), "after": window_stats(after)}
    return report


def privacy_summary(r, label):
    """Numbers only: no paths, commands, file names, or project names. Safe to share with a pilot lead."""
    t = r["totals"]
    calls = max(t.get("calls", 0), 1)
    return {
        "schema": 1, "label": label or "", "tool_version": TOOL_VERSION,
        "calls": t.get("calls", 0), "cache_hit": round(t.get("cache_hit", 0), 4),
        "output_per_call": round(t.get("output", 0) / calls, 1),
        "weighted_total": round(t.get("weighted", 0), 1),
        "overall": r.get("overall"), "split": r.get("split"),
        "ledger": r.get("ledger", {}), "activity": r.get("activity", {}),
    }


def fmt(n):
    return "{:,.0f}".format(n)


def render(r):
    t = r["totals"]
    out = ["# Token usage report", "",
           "Transcripts scanned: %d | API calls: %s" % (r["files"], fmt(t.get("calls", 0))), "",
           "| Metric | Tokens |", "|---|---|",
           "| Fresh input | %s |" % fmt(t.get("fresh", 0)),
           "| Cache writes | %s |" % fmt(t.get("write5m", 0) + t.get("write1h", 0)),
           "| Cache reads | %s |" % fmt(t.get("read", 0)),
           "| Output (incl. thinking) | %s |" % fmt(t.get("output", 0)),
           "| of which thinking | %s |" % fmt(t.get("thinking", 0)),
           "| Cache hit rate | %.0f%% |" % (100 * t.get("cache_hit", 0)),
           "| Weighted cost units | %s |" % fmt(t.get("weighted", 0)), ""]
    if r["top_sessions"]:
        out += ["## Most expensive sessions", "", "| Session | Start | Calls | Peak context | Weighted units |", "|---|---|---|---|---|"]
        for s in r["top_sessions"]:
            out.append("| %s | %s | %d | %s | %s |" % (s["session"][:8], s["start"][:10], s["calls"],
                                                      fmt(s["peak_ctx"]), fmt(s["weighted"])))
        out.append("")
    if r["tools"]:
        out += ["## Tool output entering context (est. tokens)", "", "| Tool | Calls | Est. tokens |", "|---|---|---|"]
        out += ["| %s | %d | %s |" % (n, c, fmt(tok)) for n, c, tok in r["tools"]] + [""]
    if r["largest_results"]:
        out += ["## Largest single tool results", ""]
        out += ["- ~%s tokens: %s `%s` (session %s)" % (fmt(tok), n, h, s[:8]) for tok, n, h, s in r["largest_results"]] + [""]
    if r["repeated_reads"]:
        out += ["## Files read more than once in a session", ""]
        out += ["- %dx `%s` (session %s)" % (n, p, s[:8]) for p, n, s in r["repeated_reads"]] + [""]
    act = r.get("activity") or {}
    out += ["## What the plugin did (automatic hooks and skills; token figures are estimates)", ""]
    if r["ledger"]:
        out.append("Active in %d sessions%s, %d automatic interventions, about %s tokens kept out of context." % (
            act.get("active_sessions", 0), " (%s)" % ", ".join(act["hosts"]) if act.get("hosts") else "",
            act.get("interventions", 0), fmt(act.get("est_saved_tokens", 0))))
        out.append("")
        for k, v in sorted(r["ledger"].items(), key=lambda kv: -kv[1]["est_tokens"]):
            saved = ", ~%s tokens" % fmt(v["est_tokens"]) if v["est_tokens"] and k != "large_output" else ""
            out.append("- %s: %d%s" % (KIND_LABELS.get(k, k), v["events"], saved))
    if not act.get("active_sessions"):
        out += ["- No automatic activity recorded in this period: the hooks are not running. Check that the "
                "plugin is version 0.5.0 or later (update it, or run install.py, then start a new session), "
                "that Python 3.9+ is installed, and that TOKEN_OPT_DISABLE is not set."]
    if "split" in r:
        sp = r["split"]
        out += ["", "## Before / after %s (not a controlled experiment)" % sp["date"], "",
                "| Window | Sessions | Avg units/session | Avg units/call | Avg peak context |", "|---|---|---|---|---|"]
        for label in ("before", "after"):
            s = sp[label]
            out.append("| %s | %s |" % (label, " | ".join([str(s["sessions"]), fmt(s["avg_weighted_per_session"]),
                                                             fmt(s["avg_weighted_per_call"]), fmt(s["avg_peak_ctx"])])
                                         if s else "0 | - | - | -"))
    out += ["", "_Weights: fresh x%(fresh)s, read x%(read)s, write5m x%(write5m)s, write1h x%(write1h)s, output x%(output)s._" % r["weights"]]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Token usage report from Claude Code transcripts.")
    ap.add_argument("--projects-dir", default=str(claude_dir() / "projects"))
    ap.add_argument("--project", help="only transcript paths containing this text")
    ap.add_argument("--since", help="only records on/after YYYY-MM-DD")
    ap.add_argument("--split", help="compare sessions before vs after YYYY-MM-DD")
    ap.add_argument("--weights", help='JSON overrides, e.g. {"output": 4}')
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--summary-json", action="store_true",
                    help="print a numbers-only summary (no paths/commands) for sharing with a pilot lead")
    ap.add_argument("--label", help="name for --summary-json, e.g. a first name or alias")
    args = ap.parse_args(argv)
    r = build(args)
    if args.summary_json:
        print(json.dumps(privacy_summary(r, args.label), indent=2))
    else:
        print(json.dumps(r, indent=2, default=str) if args.json else render(r))
    return 0


if __name__ == "__main__":
    sys.exit(main())
