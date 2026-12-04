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
        self.assertIsNotNone(guard.check({"file_path": "C:\\app\\dist\\bundle.js"}))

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


if __name__ == "__main__":
    unittest.main()
