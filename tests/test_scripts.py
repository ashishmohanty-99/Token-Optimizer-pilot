import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "token-optimizer"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


audit = load(PLUGIN / "skills" / "audit" / "scripts" / "audit.py", "audit")
estimate = load(PLUGIN / "skills" / "compress" / "scripts" / "estimate.py", "estimate")
guard = load(PLUGIN / "extras" / "guard_read.py", "guard_read")


class EstimateTests(unittest.TestCase):
    def test_empty_is_zero(self):
        self.assertEqual(estimate.estimate_tokens(""), 0)

    def test_ceiling_division(self):
        self.assertEqual(estimate.estimate_tokens("abcd"), 1)
        self.assertEqual(estimate.estimate_tokens("abcde"), 2)


class FrontmatterTests(unittest.TestCase):
    def test_simple(self):
        fm, body = audit.parse_frontmatter("---\nname: x\ndescription: hello world\n---\nbody")
        self.assertEqual(fm["name"], "x")
        self.assertEqual(fm["description"], "hello world")
        self.assertEqual(body, "body")

    def test_folded_block(self):
        fm, _ = audit.parse_frontmatter("---\nname: x\ndescription: >\n  line one\n  line two\n---\nb")
        self.assertEqual(fm["description"], "line one line two")

    def test_no_frontmatter(self):
        fm, body = audit.parse_frontmatter("just text")
        self.assertEqual(fm, {})
        self.assertEqual(body, "just text")


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.cwd = base / "proj"
        self.home = base / "home"
        self.cwd.mkdir()
        self.home.mkdir()

    def test_empty_project_has_no_findings(self):
        rep = audit.run(self.cwd, self.home, False)
        self.assertEqual(rep.findings, [])

    def test_big_claude_md_flagged_high(self):
        (self.cwd / "CLAUDE.md").write_text("rule line\n" * 3000, encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        mem = [f for f in rep.findings if f["area"] == "memory"]
        self.assertEqual(len(mem), 1)
        self.assertEqual(mem[0]["severity"], "high")

    def test_manual_skill_description_costs_nothing(self):
        d = self.cwd / ".claude" / "skills" / "s"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(
            "---\nname: s\ndescription: " + "x" * 800 + "\ndisable-model-invocation: true\n---\nbody",
            encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        self.assertEqual(rep.totals["skill_descriptions"], 0)
        self.assertEqual([f for f in rep.findings if f["area"] == "skill"], [])

    def test_long_auto_skill_description_flagged(self):
        d = self.cwd / ".claude" / "skills" / "s"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("---\nname: s\ndescription: " + "x" * 800 + "\n---\nbody", encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        self.assertEqual(len([f for f in rep.findings if f["area"] == "skill"]), 1)
        self.assertGreater(rep.totals["skill_descriptions"], 150)

    def test_many_mcp_servers_flagged(self):
        servers = {"s%d" % i: {"command": "x"} for i in range(5)}
        (self.cwd / ".mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        self.assertEqual(len([f for f in rep.findings if f["area"] == "mcp"]), 1)

    def test_noise_dir_without_deny_flagged_then_cleared(self):
        (self.cwd / "node_modules").mkdir()
        rep = audit.run(self.cwd, self.home, False)
        self.assertEqual(len([f for f in rep.findings if f["area"] == "settings"]), 1)
        (self.cwd / ".claude").mkdir()
        (self.cwd / ".claude" / "settings.json").write_text(
            json.dumps({"permissions": {"deny": ["Read(./node_modules/**)"]}}), encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        self.assertEqual([f for f in rep.findings if f["area"] == "settings"], [])

    def test_large_file_flagged(self):
        (self.cwd / "big.txt").write_text("a" * 150000, encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        self.assertEqual(len([f for f in rep.findings if f["area"] == "large-file"]), 1)

    def test_markdown_render_runs(self):
        (self.cwd / "CLAUDE.md").write_text("x\n" * 400, encoding="utf-8")
        text = audit.render_markdown(audit.run(self.cwd, self.home, False))
        self.assertIn("# Token audit", text)


class GuardTests(unittest.TestCase):
    def test_blocks_node_modules(self):
        self.assertIsNotNone(guard.check({"file_path": "/app/node_modules/x/index.js"}))

    def test_blocks_windows_path(self):
        self.assertIsNotNone(guard.check({"file_path": "C:\\app\\node_modules\\x\\a.js"}))

    def test_dist_allowed_by_default_blocked_when_configured(self):
        p = {"file_path": "/app/dist/bundle.js"}
        self.assertIsNone(guard.check(p))
        self.assertIsNotNone(guard.check(p, extra_dirs=("dist",)))
        self.assertIsNone(guard.check({"file_path": "/app/src/build/tool.py"}))

    def test_blocks_lockfile_and_minified(self):
        self.assertIsNotNone(guard.check({"file_path": "/app/package-lock.json"}))
        self.assertIsNotNone(guard.check({"file_path": "/app/site.min.js"}))

    def test_allows_normal_source(self):
        self.assertIsNone(guard.check({"file_path": "/app/src/main.py"}))

    def test_large_file_needs_range(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "big.log"
            p.write_text("a" * 1000, encoding="utf-8")
            self.assertIsNotNone(guard.check({"file_path": str(p)}, max_bytes=500))
            self.assertIsNone(guard.check({"file_path": str(p), "limit": 50}, max_bytes=500))

    def test_missing_file_allowed(self):
        self.assertIsNone(guard.check({"file_path": "/does/not/exist.txt"}))


report = load(PLUGIN / "skills" / "report" / "scripts" / "report.py", "report")


def write_transcript(path, lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(x) for x in lines) + "\n", encoding="utf-8")


def assistant(mid, ts, out, read=0, sid="s1", blocks=None):
    return {"type": "assistant", "sessionId": sid, "timestamp": ts, "cwd": "/p",
            "message": {"id": mid, "model": "m", "content": blocks or [],
                        "usage": {"input_tokens": 10, "cache_read_input_tokens": read,
                                  "cache_creation_input_tokens": 100, "output_tokens": out}}}


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.proj = Path(self.tmp.name) / "projects"
        self.ledger_dir = Path(self.tmp.name) / "opt"
        import os
        self._old = os.environ.get("TOKEN_OPT_HOME")
        os.environ["TOKEN_OPT_HOME"] = str(self.ledger_dir)
        self.addCleanup(lambda: os.environ.pop("TOKEN_OPT_HOME", None) if self._old is None
                        else os.environ.__setitem__("TOKEN_OPT_HOME", self._old))

    def run_report(self, *extra):
        args = report_args(self.proj, *extra)
        return report.build(args)

    def test_dedupes_streamed_messages_and_totals(self):
        tool = [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/a.py"}}]
        write_transcript(self.proj / "p" / "s1.jsonl", [
            assistant("m1", "2026-12-01T00:00:00Z", 5, blocks=tool),
            assistant("m1", "2026-12-01T00:00:01Z", 50, blocks=tool),
            {"type": "user", "sessionId": "s1", "timestamp": "2026-12-01T00:00:02Z",
             "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "x" * 4000}]}},
            assistant("m2", "2026-12-01T00:00:03Z", 20, read=1000, blocks=[
                {"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "/a.py"}}]),
        ])
        r = self.run_report()
        self.assertEqual(r["totals"]["calls"], 2)
        self.assertEqual(r["totals"]["output"], 70)
        self.assertEqual(r["totals"]["read"], 1000)
        self.assertEqual(r["tools"][0][0], "Read")
        self.assertEqual(r["tools"][0][2], 1000)
        self.assertEqual(r["repeated_reads"][0][1], 2)

    def test_split_and_ledger(self):
        write_transcript(self.proj / "p" / "a.jsonl", [assistant("m1", "2026-11-01T00:00:00Z", 10, sid="a")])
        write_transcript(self.proj / "p" / "b.jsonl", [assistant("m2", "2026-12-02T00:00:00Z", 10, sid="b")])
        self.ledger_dir.mkdir()
        (self.ledger_dir / "ledger.jsonl").write_text(
            json.dumps({"ts": "2026-12-02T00:00:00Z", "kind": "guard_block", "tokens": 500}) + "\n", encoding="utf-8")
        r = self.run_report("--split", "2026-12-01")
        self.assertEqual(r["split"]["before"]["sessions"], 1)
        self.assertEqual(r["split"]["after"]["sessions"], 1)
        self.assertEqual(r["ledger"]["guard_block"]["est_tokens"], 500)
        self.assertIn("# Token usage report", report.render(r))

    def test_empty_dir_ok(self):
        r = self.run_report()
        self.assertEqual(r["totals"].get("calls", 0), 0)
        report.render(r)


def report_args(projects_dir, *extra):
    import argparse
    ns = argparse.Namespace(projects_dir=str(projects_dir), project=None, since=None, split=None,
                            weights=None, top=8, json=False)
    for i, tok in enumerate(extra):
        if tok == "--split":
            ns.split = extra[i + 1]
    return ns


aggregate = load(PLUGIN / "skills" / "report" / "scripts" / "aggregate.py", "aggregate")


class SummaryAndAggregateTests(unittest.TestCase):
    def make_summary(self, tmp, name, before, after):
        proj = Path(tmp) / name / "projects"
        lines = []
        for i in range(4):
            lines.append(assistant("b%d" % i, "2026-11-0%dT00:00:00Z" % (i + 1), before, sid="b%d" % i))
            lines.append(assistant("a%d" % i, "2026-12-0%dT00:00:00Z" % (i + 1), after, sid="a%d" % i))
        write_transcript(proj / "p" / "x.jsonl", lines)
        args = report_args(proj, "--split", "2026-12-01")
        args.summary_json = True
        r = report.build(args)
        s = report.privacy_summary(r, name)
        out = Path(tmp) / (name + ".json")
        out.write_text(json.dumps(s), encoding="utf-8")
        return s, out

    def test_summary_has_no_paths_and_aggregates(self):
        with tempfile.TemporaryDirectory() as tmp:
            s1, f1 = self.make_summary(tmp, "alice", 1000, 500)
            s2, f2 = self.make_summary(tmp, "bob", 1000, 800)
            self.assertNotIn("/p", json.dumps(s1).replace("/projects", ""))
            self.assertNotIn("cwd", json.dumps(s1))
            rows = [aggregate.row(aggregate.load(str(f)), n) for f, n in ((f1, "alice"), (f2, "bob"))]
            summ = aggregate.summarize(rows)
            self.assertEqual(summ["with_enough_data"], 2)
            self.assertEqual(summ["improved"], 2)
            self.assertLess(summ["median_units_per_session_change_pct"], 0)
            self.assertIn("# Pilot results", aggregate.render(rows, summ))

    def test_rejects_non_summary(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{}", encoding="utf-8")
            self.assertEqual(aggregate.main([str(bad)]), 1)


usage_compare = load(PLUGIN / "skills" / "report" / "scripts" / "usage_compare.py", "usage_compare")


class CursorAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.cwd, self.home = base / "p", base / "h"
        (self.cwd / ".cursor" / "rules").mkdir(parents=True)
        self.home.mkdir()

    def test_always_apply_rules_counted_and_flagged(self):
        r = self.cwd / ".cursor" / "rules"
        (r / "big.mdc").write_text("---\nalwaysApply: true\n---\n" + "x" * 8000, encoding="utf-8")
        (r / "scoped.mdc").write_text("---\ndescription: use for tests\nglobs: **/*.py\n---\n" + "y" * 8000, encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        flagged = [f for f in rep.findings if f["area"] == "cursor-rule"]
        self.assertEqual([f["severity"] for f in flagged], ["medium"])  # one 2,000-token always rule
        self.assertLess(rep.totals["memory"], 2100)  # scoped rule counts only its short description
        self.assertGreater(rep.totals["memory"], 1999)
        (r / "second.mdc").write_text("---\nalwaysApply: true\n---\n" + "z" * 6000, encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        self.assertTrue(any(f["severity"] == "high" for f in rep.findings if f["area"] == "cursor-rule"))

    def test_agents_md_and_cursor_mcp_seen(self):
        (self.cwd / "AGENTS.md").write_text("rule\n" * 3000, encoding="utf-8")
        servers = {"s%d" % i: {"command": "x"} for i in range(5)}
        (self.cwd / ".cursor" / "mcp.json").write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
        rep = audit.run(self.cwd, self.home, False)
        areas = {f["area"] for f in rep.findings}
        self.assertIn("memory", areas)
        self.assertIn("mcp", areas)


class UsageCompareTests(unittest.TestCase):
    def make_csv(self, tmp):
        p = Path(tmp) / "u.csv"
        rows = ["Email,Date,In,Out,Reqs"]
        for d in range(1, 5):
            rows.append("a@x.com,2026-11-0%d,\"1,000\",1000,10" % d)
            rows.append("a@x.com,2026-12-0%d,500,500,10" % d)
            rows.append("b@x.com,2026-11-0%d,100,100,1" % d)
        p.write_text("\n".join(rows), encoding="utf-8")
        return p

    def args(self, csv_path, requests=True, split="2026-12-01"):
        import argparse
        return argparse.Namespace(csv=str(csv_path), user_col="Email", date_col="Date", tokens_col=["In", "Out"],
                                  requests_col="Reqs" if requests else None, split=split, min_days=3,
                                  anonymize=True, json=False)

    def test_per_request_change_and_insufficient_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.args(self.make_csv(tmp))
            rows, s = usage_compare.analyze(usage_compare.load(a), a)
        by = {r["user"]: r for r in rows}
        self.assertAlmostEqual(by["U1"]["change_pct"], -50.0)
        self.assertIsNone(by["U2"]["change_pct"])
        self.assertEqual(s["with_enough_data"], 1)
        self.assertEqual(s["metric"], "tokens_per_request")
        self.assertNotIn("a@x.com", usage_compare.render(rows, s))

    def test_missing_column_reports_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.args(self.make_csv(tmp))
            a.user_col = "Nope"
            with self.assertRaises(ValueError):
                usage_compare.load(a)


class LedgerWriteTests(unittest.TestCase):
    def test_guard_and_compare_write_ledger(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            os.environ["TOKEN_OPT_HOME"] = d
            try:
                big = Path(d) / "big.txt"
                big.write_text("a" * 4000, encoding="utf-8")
                guard.log_saving({"file_path": str(big)}, "sess")
                a, b = Path(d) / "a.md", Path(d) / "b.md"
                a.write_text("x" * 400, encoding="utf-8")
                b.write_text("x" * 100, encoding="utf-8")
                self.assertEqual(estimate.main(["--compare", "--log", str(a), str(b)]), 0)
                rows = [json.loads(x) for x in (Path(d) / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
            finally:
                os.environ.pop("TOKEN_OPT_HOME", None)
        self.assertEqual([r["kind"] for r in rows], ["guard_block", "compress"])
        self.assertEqual(rows[0]["tokens"], 1000)
        self.assertEqual(rows[1]["tokens"], 75)


if __name__ == "__main__":
    unittest.main()
