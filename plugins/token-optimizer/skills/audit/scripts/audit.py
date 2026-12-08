#!/usr/bin/env python3
"""Token audit: find what bloats Claude Code context. Read-only, stdlib only.

Token counts are estimates (ceil(chars / 4)). MCP tool definitions are counted
as servers only; measure their real size with /context.

Usage:
  audit.py [--cwd DIR] [--home DIR] [--plugins] [--json]
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

CHARS_PER_TOKEN = 4
SEV_ORDER = {"high": 0, "medium": 1, "low": 2}

NOISE_DIRS = ("node_modules", "dist", "build", ".next", "coverage", "target", ".venv", "venv", "__pycache__")
WALK_SKIP = set(NOISE_DIRS) | {".git"}
BINARY_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz", ".tar", ".7z",
    ".exe", ".dll", ".so", ".dylib", ".bin", ".woff", ".woff2", ".ttf", ".mp4", ".mov", ".mp3",
    ".wasm", ".class", ".jar", ".pyc", ".sqlite", ".db",
}
LARGE_FILE_BYTES = 100000
MAX_WALK_FILES = 20000
LONG_DESC_CHARS = 500
MEMORY_LINE_LIMIT = 200
MEMORY_TOKEN_WARN = 2500
MEMORY_TOKEN_HIGH = 5000


def est(text):
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


def read(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def load_json(path):
    try:
        data = json.loads(read(path))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def parse_frontmatter(text):
    """Return (dict, body). Handles simple key: value and folded/literal blocks."""
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", text, re.S)
    if not m:
        return {}, text
    lines = m.group(1).splitlines()
    fm = {}
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip() or line[0] in " \t" or ":" not in line:
            continue
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if val in (">", "|", ">-", "|-", ">+", "|+"):
            block = []
            while i < len(lines) and (not lines[i].strip() or lines[i][0] in " \t"):
                block.append(lines[i].strip())
                i += 1
            val = " ".join(b for b in block if b)
        fm[key] = val.strip("'\"")
    return fm, m.group(2)


class Report:
    def __init__(self):
        self.findings = []
        self.totals = {"memory": 0, "skill_descriptions": 0, "agent_descriptions": 0}
        self.facts = []

    def add(self, severity, area, path, tokens, issue, fix):
        self.findings.append(
            {"severity": severity, "area": area, "path": str(path), "est_tokens": tokens,
             "issue": issue, "fix": fix}
        )


def scan_memory(cwd, home, rep):
    candidates = [
        cwd / "CLAUDE.md",
        cwd / "CLAUDE.local.md",
        cwd / ".claude" / "CLAUDE.md",
        home / ".claude" / "CLAUDE.md",
        cwd / "AGENTS.md",
        cwd / ".cursorrules",
    ]
    seen = set()
    for path in candidates:
        if not path.is_file():
            continue
        real = path.resolve()
        if real in seen:
            continue
        seen.add(real)
        text = read(path)
        lines = text.count("\n") + 1
        own = est(text)
        imported = 0
        for m in re.finditer(r"^\s*@(\S+)", text, re.M):
            ref = Path(os.path.expanduser(m.group(1)))
            if not ref.is_absolute():
                ref = path.parent / ref
            if ref.is_file():
                imported += est(read(ref))
        total = own + imported
        rep.totals["memory"] += total
        rep.facts.append("%s: %d lines, ~%d tokens%s" % (
            path, lines, total, " (incl. @imports ~%d)" % imported if imported else ""))
        if lines > MEMORY_LINE_LIMIT or total > MEMORY_TOKEN_WARN:
            sev = "high" if total > MEMORY_TOKEN_HIGH else "medium"
            rep.add(sev, "memory", path, total,
                    "Loaded every session: %d lines, ~%d tokens." % (lines, total),
                    "Trim to under ~200 lines. Remove what Claude infers from code; move rarely-needed "
                    "detail to an on-demand skill. Try /token-optimizer:compress.")


def scan_cursor_rules(cwd, rep):
    """Cursor project rules: alwaysApply rules cost full size on every request; others cost their description."""
    d = cwd / ".cursor" / "rules"
    if not d.is_dir():
        return
    always_total = 0
    for p in sorted(list(d.glob("*.mdc")) + list(d.glob("*.md"))):
        fm, body = parse_frontmatter(read(p))
        if fm.get("alwaysApply", "").lower() == "true":
            tokens = est(body)
            always_total += tokens
            rep.totals["memory"] += tokens
            if tokens > 1500:
                rep.add("medium", "cursor-rule", p, tokens,
                        "alwaysApply rule is ~%d tokens, sent with every request." % tokens,
                        "Shorten it, or switch to a glob-scoped or agent-requested rule so it loads only when relevant.")
        else:
            rep.totals["memory"] += est(fm.get("description", ""))
    if always_total > 3000:
        rep.add("high", "cursor-rule", d, always_total,
                "alwaysApply rules total ~%d tokens on every request." % always_total,
                "Keep always-on rules under ~1,500 tokens combined; scope the rest by glob or description.")


def scan_skills(base, label, rep, recursive=False):
    if not base.is_dir():
        return
    found = base.rglob("SKILL.md") if recursive else base.glob("*/SKILL.md")
    seen = set()
    for skill_md in sorted(found):
        real = skill_md.resolve()
        if real in seen:
            continue
        seen.add(real)
        text = read(skill_md)
        fm, body = parse_frontmatter(text)
        name = fm.get("name") or skill_md.parent.name
        desc = fm.get("description", "")
        when = fm.get("when_to_use", "")
        manual = fm.get("disable-model-invocation", "").lower() == "true"
        desc_tokens = 0 if manual else est(name + " " + desc + " " + when)
        rep.totals["skill_descriptions"] += desc_tokens
        if len(desc) + len(when) > LONG_DESC_CHARS and not manual:
            rep.add("medium", "skill", skill_md, desc_tokens,
                    "%s skill '%s' has a %d-char description, loaded every turn." % (
                        label, name, len(desc) + len(when)),
                    "Shorten to 1-2 sentences, or set disable-model-invocation: true if it is manual-only.")
        body_tokens = est(body)
        if body_tokens > 5000:
            rep.add("low", "skill", skill_md, body_tokens,
                    "%s skill '%s' body is ~%d tokens, loaded each time it runs." % (label, name, body_tokens),
                    "Move reference material into separate files read on demand.")


def scan_agents(base, rep):
    if not base.is_dir():
        return
    for path in sorted(base.glob("*.md")):
        fm, _ = parse_frontmatter(read(path))
        desc = fm.get("description", "")
        tokens = est(fm.get("name", path.stem) + " " + desc)
        rep.totals["agent_descriptions"] += tokens
        if len(desc) > LONG_DESC_CHARS:
            rep.add("low", "agent", path, tokens,
                    "Agent description is %d chars, loaded every turn." % len(desc),
                    "Shorten to what the agent is for and when to use it.")


def same_path(a, b):
    return os.path.normcase(os.path.normpath(str(a))) == os.path.normcase(os.path.normpath(str(b)))


def scan_mcp(cwd, home, rep):
    servers = []
    for k in (load_json(cwd / ".mcp.json").get("mcpServers") or {}):
        servers.append("project:%s" % k)
    for label, cfg in (("cursor-project", cwd / ".cursor" / "mcp.json"), ("cursor-user", home / ".cursor" / "mcp.json")):
        for k in (load_json(cfg).get("mcpServers") or {}):
            servers.append("%s:%s" % (label, k))
    user = load_json(home / ".claude.json")
    for k in (user.get("mcpServers") or {}):
        servers.append("user:%s" % k)
    for proj_path, cfg in (user.get("projects") or {}).items():
        if isinstance(cfg, dict) and same_path(proj_path, cwd):
            for k in (cfg.get("mcpServers") or {}):
                servers.append("local:%s" % k)
    if not servers:
        return
    rep.facts.append("MCP servers configured: %d (%s)" % (len(servers), ", ".join(sorted(servers))))
    if len(servers) >= 4:
        sev = "high" if len(servers) >= 8 else "medium"
        rep.add(sev, "mcp", "(.mcp.json / ~/.claude.json)", 0,
                "%d MCP servers configured; each adds tool definitions to context." % len(servers),
                "Run /context to see their real cost. Disable unused servers with /mcp; "
                "scope task-specific ones to the project.")


def scan_settings(cwd, home, rep):
    files = [cwd / ".claude" / "settings.json", cwd / ".claude" / "settings.local.json",
             home / ".claude" / "settings.json"]
    deny = []
    for f in files:
        perms = load_json(f).get("permissions")
        if isinstance(perms, dict):
            deny.extend(x for x in (perms.get("deny") or []) if isinstance(x, str))
    read_deny = [x for x in deny if x.startswith("Read")]
    present = [d for d in NOISE_DIRS if (cwd / d).is_dir()]
    lockfiles = [n for n in ("package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Cargo.lock")
                 if (cwd / n).is_file()]
    uncovered = [n for n in present + lockfiles if not any(n in x for x in read_deny)]
    if uncovered:
        rep.add("medium", "settings", cwd / ".claude" / "settings.json", 0,
                "Noise paths present with no Read deny rule: %s. Explicit reads of these are not blocked."
                % ", ".join(uncovered),
                'Add to permissions.deny, e.g. "Read(./node_modules/**)", "Read(./dist/**)", '
                '"Read(./package-lock.json)". The plugin Read guard already blocks node_modules and lockfiles.')


def scan_large_files(cwd, rep):
    big = []
    count = 0
    for root, dirs, files in os.walk(str(cwd)):
        dirs[:] = [d for d in dirs if d not in WALK_SKIP]
        for name in files:
            count += 1
            if count > MAX_WALK_FILES:
                break
            p = Path(root) / name
            if p.suffix.lower() in BINARY_EXT:
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            if size >= LARGE_FILE_BYTES:
                big.append((size, p))
        if count > MAX_WALK_FILES:
            break
    big.sort(reverse=True)
    for size, p in big[:8]:
        rep.add("low", "large-file", p, size // CHARS_PER_TOKEN,
                "~%d KB text file; a full read costs ~%d tokens." % (size // 1024, size // CHARS_PER_TOKEN),
                "Read with offset/limit or Grep. Add a Read deny rule if it is generated.")


def run(cwd, home, plugins):
    rep = Report()
    scan_memory(cwd, home, rep)
    scan_skills(cwd / ".claude" / "skills", "project", rep)
    scan_skills(home / ".claude" / "skills", "user", rep)
    scan_skills(cwd / ".cursor" / "skills", "cursor-project", rep)
    scan_skills(home / ".cursor" / "skills", "cursor-user", rep)
    scan_cursor_rules(cwd, rep)
    if plugins:
        scan_skills(home / ".claude" / "plugins", "plugin", rep, recursive=True)
    scan_agents(cwd / ".claude" / "agents", rep)
    scan_agents(home / ".claude" / "agents", rep)
    scan_mcp(cwd, home, rep)
    scan_settings(cwd, home, rep)
    scan_large_files(cwd, rep)
    rep.findings.sort(key=lambda f: (SEV_ORDER[f["severity"]], -f["est_tokens"]))
    return rep


def render_markdown(rep):
    t = rep.totals
    always = t["memory"] + t["skill_descriptions"] + t["agent_descriptions"]
    out = ["# Token audit", "",
           "Always-loaded context (estimate, excl. MCP tool definitions): **~%d tokens**" % always,
           "- memory files: ~%d" % t["memory"],
           "- skill descriptions: ~%d" % t["skill_descriptions"],
           "- agent descriptions: ~%d" % t["agent_descriptions"], ""]
    if rep.facts:
        out += ["## Found"] + ["- " + f for f in rep.facts] + [""]
    if not rep.findings:
        out.append("No findings. Nothing obviously bloated.")
    else:
        out += ["## Findings (ranked)", "", "| # | Sev | Area | ~Tokens | Issue | Fix |", "|---|---|---|---|---|---|"]
        for i, f in enumerate(rep.findings, 1):
            out.append("| %d | %s | %s | %s | %s (`%s`) | %s |" % (
                i, f["severity"], f["area"], f["est_tokens"] or "n/a",
                f["issue"].replace("|", "/"), f["path"], f["fix"].replace("|", "/")))
    out += ["", "_Estimates use ~4 chars per token. Confirm real usage with /context._"]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Audit Claude Code context bloat.")
    ap.add_argument("--cwd", default=os.getcwd(), help="project directory (default: current)")
    ap.add_argument("--home", default=str(Path.home()), help="home directory (default: ~)")
    ap.add_argument("--plugins", action="store_true", help="also scan installed plugin skills")
    ap.add_argument("--json", action="store_true", help="JSON output")
    args = ap.parse_args(argv)

    cwd = Path(args.cwd).resolve()
    home = Path(args.home).resolve()
    if not cwd.is_dir():
        print("error: --cwd is not a directory: %s" % cwd, file=sys.stderr)
        return 2
    rep = run(cwd, home, args.plugins)
    if args.json:
        print(json.dumps({"totals": rep.totals, "facts": rep.facts, "findings": rep.findings}, indent=2))
    else:
        print(render_markdown(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
