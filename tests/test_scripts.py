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
guard = load(PLUGIN / "hooks" / "auto.py", "auto")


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
        self.assertIsNotNone(guard.check("/app/node_modules/x/index.js"))

    def test_blocks_windows_path(self):
        self.assertIsNotNone(guard.check("C:\\app\\node_modules\\x\\a.js"))

    def test_dist_allowed_by_default_blocked_when_configured(self):
        p = "/app/dist/bundle.js"
        self.assertIsNone(guard.check(p))
        self.assertIsNotNone(guard.check(p, extra_dirs=("dist",)))
        self.assertIsNone(guard.check("/app/src/build/tool.py"))

    def test_blocks_lockfile_and_minified(self):
        self.assertIsNotNone(guard.check("/app/package-lock.json"))
        self.assertIsNotNone(guard.check("/app/site.min.js"))

    def test_allows_normal_source(self):
        self.assertIsNone(guard.check("/app/src/main.py"))

    def test_missing_file_allowed(self):
        self.assertIsNone(guard.check("/does/not/exist.txt"))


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


class HookTests(unittest.TestCase):
    """End-to-end behaviour of hooks/auto.py through handle(), with an isolated ledger."""

    def setUp(self):
        import os
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        saved = {k: os.environ.get(k) for k in ("TOKEN_OPT_HOME", "TOKEN_OPT_MODE", "TOKEN_OPT_DISABLE")}
        os.environ["TOKEN_OPT_HOME"] = str(self.d / "home")
        os.environ.pop("TOKEN_OPT_MODE", None)
        os.environ.pop("TOKEN_OPT_DISABLE", None)

        def restore():
            for k, v in saved.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.addCleanup(restore)

    def ledger(self, with_first_hook=False):
        f = self.d / "home" / "ledger.jsonl"
        rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()] if f.exists() else []
        # the automatic "session is active" marker is tested on its own
        return [r for r in rows if with_first_hook or r["detail"] != "first hook"]

    def read(self, path, sid="s", **inp):
        return guard.handle({"hook_event_name": "PreToolUse", "tool_name": "Read", "session_id": sid,
                             "tool_input": dict(inp, file_path=str(path))})

    def big(self, lines=3000):
        p = self.d / "big.py"
        p.write_text("x = 1  # some line of code\n" * lines, encoding="utf-8")
        return p

    def test_session_start_injects_rules_and_logs(self):
        out = guard.handle({"hook_event_name": "SessionStart", "session_id": "s", "source": "startup"})
        self.assertIn("grep", out["hookSpecificOutput"]["additionalContext"])
        self.assertLess(len(guard.RULES), 900)  # always-on cost stays small
        self.assertEqual(self.ledger()[0]["kind"], "session")

    def test_junk_read_denied(self):
        out = self.read("/app/node_modules/x/index.js")
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.ledger()[0]["kind"], "guard_block")

    def test_large_unranged_read_is_capped_not_blocked(self):
        p = self.big()
        hs = self.read(p)["hookSpecificOutput"]
        self.assertEqual(hs["permissionDecision"], "allow")
        self.assertEqual(hs["updatedInput"], {"file_path": str(p), "limit": guard.DEFAULT_CAP_LINES})
        self.assertIn("first 400 lines", hs["additionalContext"])
        row = self.ledger()[0]
        self.assertEqual(row["kind"], "read_capped")
        self.assertGreater(row["tokens"], 0)
        self.assertLessEqual(row["tokens"], guard.READ_TOOL_MAX_TOKENS)

    def test_ranged_small_and_non_text_reads_untouched(self):
        p = self.big()
        self.assertIsNone(self.read(p, offset=500, limit=100))
        small = self.d / "small.py"
        small.write_text("x\n" * 10, encoding="utf-8")
        self.assertIsNone(self.read(small))
        img = self.d / "shot.png"
        img.write_bytes(b"\n" * 100000)
        self.assertIsNone(self.read(img))
        self.assertEqual(self.ledger(), [])

    def test_duplicate_read_blocked_once_then_allowed(self):
        p = self.big(300)  # under the cap, over the dedupe minimum
        self.assertIsNone(self.read(p))
        out = self.read(p)
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIsNone(self.read(p))  # repeating the call forces it through
        self.assertEqual([r["kind"] for r in self.ledger()], ["dup_read_blocked"])

    def test_changed_file_other_session_and_subagent_can_read_again(self):
        import os
        p = self.big(300)
        self.assertIsNone(self.read(p))
        self.assertIsNone(self.read(p, sid="other"))
        self.assertIsNone(guard.handle({"hook_event_name": "PreToolUse", "tool_name": "Read", "session_id": "s",
                                        "agent_id": "a1", "tool_input": {"file_path": str(p)}}))
        p.write_text("y = 2\n" * 900, encoding="utf-8")
        os.utime(p, ns=(1, 1))
        self.assertIsNone(self.read(p))

    def test_compact_resets_read_memory(self):
        p = self.big(300)
        self.assertIsNone(self.read(p))
        guard.handle({"hook_event_name": "SessionStart", "session_id": "s", "source": "compact"})
        self.assertIsNone(self.read(p))

    def test_long_bash_output_trimmed_short_untouched(self):
        def post(stdout):
            return guard.handle({"hook_event_name": "PostToolUse", "tool_name": "Bash", "session_id": "s",
                                 "tool_input": {"command": "npm test"},
                                 "tool_response": {"stdout": stdout, "stderr": "", "interrupted": False,
                                                   "isImage": False}})
        self.assertIsNone(post("ok\n" * 100))
        text = "FIRST\n" + "noise line\n" * 5000 + "LAST\n"
        new = post(text)["hookSpecificOutput"]["updatedToolOutput"]
        self.assertEqual(sorted(new), ["interrupted", "isImage", "stderr", "stdout"])
        self.assertTrue(new["stdout"].startswith("FIRST\n"))
        self.assertTrue(new["stdout"].endswith("LAST\n"))
        self.assertIn("omitted", new["stdout"])
        self.assertLess(len(new["stdout"]), 9000)
        self.assertEqual(self.ledger()[0]["kind"], "output_trimmed")

    def test_context_nudge_fires_once_per_growth_step(self):
        t = self.d / "t.jsonl"
        t.write_text(json.dumps({"type": "assistant", "message": {"usage": {
            "input_tokens": 10, "cache_read_input_tokens": 150000, "cache_creation_input_tokens": 0}}}) + "\n",
            encoding="utf-8")
        p = {"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "next", "transcript_path": str(t)}
        self.assertIn("/clear", guard.handle(p)["hookSpecificOutput"]["additionalContext"])
        self.assertIsNone(guard.handle(p))
        self.assertIsNone(guard.handle(dict(p, transcript_path=str(self.d / "missing.jsonl"))))

    def test_skill_use_logged(self):
        guard.handle({"hook_event_name": "PreToolUse", "tool_name": "Skill", "session_id": "s",
                      "tool_input": {"skill": "token-optimizer:audit"}})
        guard.handle({"hook_event_name": "UserPromptSubmit", "session_id": "s",
                      "prompt": "/token-optimizer:report --since 2026-12-01"})
        self.assertEqual([(r["kind"], r["detail"]) for r in self.ledger()],
                         [("skill_use", "audit"), ("skill_use", "report")])

    def test_observe_mode_logs_but_changes_nothing(self):
        import os
        os.environ["TOKEN_OPT_MODE"] = "observe"
        self.assertIsNone(guard.handle({"hook_event_name": "SessionStart", "session_id": "s"}))
        self.assertIsNone(self.read("/app/package-lock.json"))
        self.assertIsNone(self.read(self.big()))
        self.assertEqual([r["kind"] for r in self.ledger()], ["session", "guard_block", "read_capped"])

    def test_disabled_does_nothing(self):
        import os
        os.environ["TOKEN_OPT_DISABLE"] = "1"
        self.assertIsNone(guard.handle({"hook_event_name": "SessionStart", "session_id": "s"}))
        self.assertEqual(self.ledger(), [])

    # ---- Cursor: same core, Cursor's own hook format

    def cursor_read(self, path, uid=None, conv="c1", **inp):
        return guard.handle({"hook_event_name": "preToolUse", "cursor_version": "3", "conversation_id": conv,
                             "tool_name": "Read", "tool_use_id": uid, "tool_input": dict(inp, path=str(path))})

    def test_cursor_always_answers_valid_json(self):
        self.assertEqual(self.cursor_read(self.d / "small.py"), {"permission": "allow"})
        self.assertEqual(guard.handle({"hook_event_name": "beforeSubmitPrompt", "cursor_version": "3",
                                       "prompt": "hi"}), {"continue": True})
        self.assertEqual(guard.handle({"hook_event_name": "afterFileEdit", "cursor_version": "3"}), {})
        import os
        os.environ["TOKEN_OPT_DISABLE"] = "1"
        self.assertEqual(self.cursor_read("/app/package-lock.json"), {"permission": "allow"})

    def test_cursor_junk_read_denied(self):
        out = self.cursor_read("/app/node_modules/x/index.js")
        self.assertEqual(out["permission"], "deny")
        self.assertIn("node_modules", out["agent_message"])
        self.assertEqual(self.ledger()[0]["host"], "cursor")

    def test_cursor_big_read_redirected_once_then_forced_through(self):
        p = self.big()
        out = self.cursor_read(p, uid="u1")
        self.assertEqual(out["permission"], "deny")
        self.assertIn("line range", out["agent_message"])
        self.assertEqual(self.cursor_read(p, uid="u2"), {"permission": "allow"})
        rows = self.ledger()
        self.assertEqual([r["kind"] for r in rows], ["read_capped", "read_forced"])
        self.assertEqual(rows[0]["tokens"] + rows[1]["tokens"], 0)
        self.assertEqual(self.cursor_read(p, uid="u3", start_line=1, end_line=50), {"permission": "allow"})

    def test_same_call_from_two_hook_sources_decided_once(self):
        p = self.big(300)
        self.assertEqual(self.cursor_read(p, uid="same"), {"permission": "allow"})
        self.assertEqual(self.cursor_read(p, uid="same"), {"permission": "allow"})
        self.assertEqual(self.cursor_read(p, uid="next")["permission"], "deny")

    def test_cursor_session_start_shell_output_and_compact(self):
        start = {"hook_event_name": "sessionStart", "cursor_version": "3", "session_id": "c1"}
        self.assertIn("grep", guard.handle(start)["additional_context"])
        self.assertEqual(guard.handle(start, ("rules-file",)), {})
        shell = {"hook_event_name": "postToolUse", "cursor_version": "3", "conversation_id": "c1",
                 "tool_name": "Shell", "tool_input": {"command": "npm test"}, "tool_output": "x" * 40000}
        self.assertIn("10000 tokens", guard.handle(shell)["additional_context"])
        guard.handle(shell)
        self.assertEqual(guard.handle(shell), {})  # at most two nudges per chat
        out = guard.handle({"hook_event_name": "preCompact", "cursor_version": "3", "conversation_id": "c1",
                            "context_tokens": 180000})
        self.assertIn("new chat", out["user_message"])
        guard.handle({"hook_event_name": "beforeSubmitPrompt", "cursor_version": "3", "conversation_id": "c1",
                      "prompt": "/audit"})
        kinds = [r["kind"] for r in self.ledger()]
        self.assertEqual(kinds.count("large_output"), 3)
        self.assertIn("skill_use", kinds)

    def prompt(self, transcript, conv="c1"):
        return guard.handle({"hook_event_name": "beforeSubmitPrompt", "cursor_version": "3", "prompt": "next",
                             "conversation_id": conv, "transcript_path": str(transcript)})

    def chat(self, kilotokens, turns=3):
        t = self.d / "chat.jsonl"
        line = json.dumps({"role": "user", "message": {"content": []}}, separators=(",", ":"))
        body = "\n".join([line] * turns)
        t.write_text(body + "\n" + "x" * (kilotokens * 4000 - len(body)), encoding="utf-8")
        return t

    def test_long_cursor_chat_holds_prompt_once_per_step(self):
        self.assertEqual(self.prompt(self.chat(20)), {"continue": True})
        out = self.prompt(self.chat(60, turns=12))
        self.assertFalse(out["continue"])
        self.assertIn("start a new chat", out["user_message"])
        self.assertIn("12 messages", out["user_message"])
        self.assertEqual(self.prompt(self.chat(60)), {"continue": True})   # resend goes through
        self.assertEqual(self.prompt(self.chat(90)), {"continue": True})   # same 50k step
        self.assertFalse(self.prompt(self.chat(110))["continue"])           # next step
        self.assertEqual(self.prompt(self.d / "missing.jsonl", conv="c9"), {"continue": True})
        self.assertEqual([r["kind"] for r in self.ledger()], ["chat_nudge", "chat_nudge"])

    def test_long_chat_warn_and_off_modes(self):
        import os
        self.addCleanup(lambda: os.environ.pop("TOKEN_OPT_CHAT_MODE", None))
        os.environ["TOKEN_OPT_CHAT_MODE"] = "warn"
        out = self.prompt(self.chat(60))
        self.assertTrue(out["continue"])
        self.assertIn("new chat", out["user_message"])
        os.environ["TOKEN_OPT_CHAT_MODE"] = "off"
        self.assertEqual(self.prompt(self.chat(200), conv="c2"), {"continue": True})

    def test_first_hook_marks_session_active_without_session_start(self):
        small = self.d / "small.py"
        small.write_text("x = 1", encoding="utf-8")
        self.assertEqual(self.cursor_read(small, uid="a"), {"permission": "allow"})
        self.assertEqual(self.cursor_read(small, uid="b"), {"permission": "allow"})
        rows = self.ledger(with_first_hook=True)
        self.assertEqual([(r["kind"], r["detail"], r["host"]) for r in rows], [("session", "first hook", "cursor")])
        r = report.build(report_args(self.d / "projects"))
        self.assertEqual(r["activity"]["active_sessions"], 1)
        self.assertNotIn("hooks are not running", report.render(r))

    def test_rule_file_and_cursor_config_match_the_core(self):
        rule = (PLUGIN / "rules" / "token-frugal.mdc").read_text(encoding="utf-8")
        self.assertIn("alwaysApply: true", rule)
        for line in guard.RULES.splitlines():
            self.assertIn(line, rule)
        cfg = json.loads((PLUGIN / "hooks" / "cursor-hooks.json").read_text(encoding="utf-8"))
        self.assertEqual(cfg["version"], 1)
        for hooks in cfg["hooks"].values():
            self.assertTrue(all(h["command"].startswith("./hooks/run.cmd") for h in hooks))
        manifest = json.loads((PLUGIN / ".cursor-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertTrue((PLUGIN / manifest["hooks"]).is_file())
        launcher = (PLUGIN / "hooks" / "run.cmd").read_bytes()
        self.assertTrue(launcher.startswith(b":;"))
        self.assertNotIn(b"\r", launcher)  # CRLF would break the sh half

    def test_report_shows_activity_and_flags_inactive_plugin(self):
        args = report_args(self.d / "projects")
        self.assertIn("hooks are not running", report.render(report.build(args)))
        guard.handle({"hook_event_name": "SessionStart", "session_id": "s"})
        self.read(self.big())
        r = report.build(args)
        self.assertEqual(r["activity"]["active_sessions"], 1)
        self.assertEqual(r["activity"]["interventions"], 1)
        self.assertGreater(r["activity"]["est_saved_tokens"], 0)
        text = report.render(r)
        self.assertIn("Active in 1 sessions", text)
        self.assertNotIn("hooks are not running", text)
        self.assertEqual(report.privacy_summary(r, "x")["activity"]["active_sessions"], 1)

    def test_hooks_json_points_at_the_script(self):
        cfg = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(cfg["hooks"]),
                         ["PostToolUse", "PreToolUse", "SessionStart", "SubagentStart", "UserPromptSubmit"])
        for groups in cfg["hooks"].values():
            for g in groups:
                for h in g["hooks"]:
                    self.assertIn("${CLAUDE_PLUGIN_ROOT}/hooks/auto.py", h["command"])
                    self.assertTrue(h["command"].endswith("|| true"))


class LedgerWriteTests(unittest.TestCase):
    def test_compare_writes_ledger(self):
        import os
        with tempfile.TemporaryDirectory() as d:
            os.environ["TOKEN_OPT_HOME"] = d
            try:
                a, b = Path(d) / "a.md", Path(d) / "b.md"
                a.write_text("x" * 400, encoding="utf-8")
                b.write_text("x" * 100, encoding="utf-8")
                self.assertEqual(estimate.main(["--compare", "--log", str(a), str(b)]), 0)
                rows = [json.loads(x) for x in (Path(d) / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
            finally:
                os.environ.pop("TOKEN_OPT_HOME", None)
        self.assertEqual([r["kind"] for r in rows], ["compress"])
        self.assertEqual(rows[0]["tokens"], 75)


install = load(ROOT / "install.py", "install")


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        self.proj = Path(self.tmp.name) / "proj"
        (self.home / ".cursor").mkdir(parents=True)
        self.proj.mkdir()

    def run_install(self, *args):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()):
            return install.main(["--home", str(self.home)] + list(args))

    def test_cursor_install_is_idempotent_and_keeps_other_hooks(self):
        cfg_path = self.home / ".cursor" / "hooks.json"
        cfg_path.write_text(json.dumps({"version": 1, "hooks": {"preToolUse": [{"command": "./mine.sh"}]}}),
                            encoding="utf-8")
        for _ in range(2):
            self.assertEqual(self.run_install("--host", "cursor", "--project", str(self.proj), "--guards"), 0)
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        pre = cfg["hooks"]["preToolUse"]
        self.assertEqual(len(pre), 2)
        self.assertEqual(pre[0], {"command": "./mine.sh"})
        self.assertEqual(pre[1]["matcher"], "Read")
        self.assertIn("auto.py", pre[1]["command"])
        self.assertTrue((self.home / ".token-optimizer" / "auto.py").is_file())
        self.assertTrue((self.home / ".cursor" / "skills" / "audit" / "SKILL.md").is_file())
        self.assertTrue((self.proj / ".cursor" / "rules" / "token-frugal.mdc").is_file())
        self.assertEqual(self.run_install("--host", "cursor", "--project", str(self.proj), "--uninstall"), 0)
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.assertEqual(cfg["hooks"], {"preToolUse": [{"command": "./mine.sh"}]})
        self.assertFalse((self.home / ".token-optimizer").exists())

    def test_cursor_default_install_has_no_per_call_hooks(self):
        self.assertEqual(self.run_install("--host", "cursor", "--guards"), 0)
        self.assertEqual(self.run_install("--host", "cursor"), 0)  # re-install without guards removes them
        cfg = json.loads((self.home / ".cursor" / "hooks.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(cfg["hooks"]), ["beforeSubmitPrompt", "preCompact", "sessionStart"])

    def test_claude_install_merges_settings(self):
        import os
        old = os.environ.pop("CLAUDE_CONFIG_DIR", None)
        self.addCleanup(lambda: old is not None and os.environ.__setitem__("CLAUDE_CONFIG_DIR", old))
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps({"model": "x"}), encoding="utf-8")
        for _ in range(2):
            self.assertEqual(self.run_install("--host", "claude"), 0)
        cfg = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(cfg["model"], "x")
        self.assertEqual(len(cfg["hooks"]["PreToolUse"]), 1)
        self.assertEqual(cfg["hooks"]["PreToolUse"][0]["matcher"], "Read|Skill")
        self.assertEqual(self.run_install("--host", "claude", "--uninstall"), 0)
        self.assertEqual(json.loads(settings.read_text(encoding="utf-8")), {"model": "x"})

    def test_agents_md_block_added_once_and_removed_cleanly(self):
        agents = self.proj / "AGENTS.md"
        agents.write_text("# My project\n\nUse tabs.\n", encoding="utf-8")
        for _ in range(2):
            self.assertEqual(self.run_install("--host", "agents", "--project", str(self.proj)), 0)
        text = agents.read_text(encoding="utf-8")
        self.assertEqual(text.count(install.BEGIN), 1)
        self.assertIn("Use tabs.", text)
        self.assertIn(guard.RULES, text)
        self.assertEqual(self.run_install("--host", "agents", "--project", str(self.proj), "--uninstall"), 0)
        self.assertEqual(agents.read_text(encoding="utf-8"), "# My project\n\nUse tabs.\n")

    def test_auto_detects_cursor_and_project(self):
        self.assertEqual(install.detect(self.home, str(self.proj)), ["cursor", "agents"])
        self.assertEqual(install.detect(self.home / "nobody", None), [])


if __name__ == "__main__":
    unittest.main()
