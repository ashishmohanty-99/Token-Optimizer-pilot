#!/usr/bin/env python3
"""Set up token-optimizer for any AI coding tool, without a plugin marketplace. Stdlib only.

  python install.py                    detect the tools on this machine and set up each one
  python install.py --host cursor      Cursor: user-level hooks, skills (and the rule, with --project)
  python install.py --host cursor --guards
                                       also check every file read and shell command (slower: one
                                       process start per call; worth it only with large files)
  python install.py --host claude      Claude Code: user-level hooks in settings.json, skills
  python install.py --host agents --project .
                                       any other tool: add the working rules to AGENTS.md
  python install.py --uninstall        remove everything this script added

What each tool gets depends on what it exposes:
  Claude Code, Cursor   hooks (enforced, logged) + rules + skills
  anything else         the rules in AGENTS.md, which most coding agents read (Codex, Copilot,
                        Gemini CLI, Windsurf, Zed, ...). Advice to the model, not enforced.

Prefer the plugin marketplace where the tool has one (see README); do not use both for one tool.
"""
import argparse
import json
import os
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent
PLUGIN = REPO / "plugins" / "token-optimizer"
TAG = "token-optimizer"
BEGIN, END = "<!-- token-optimizer:begin -->", "<!-- token-optimizer:end -->"


def runtime_dir(home):
    return home / ".token-optimizer"


def hook_command(home, extra=""):
    """Absolute interpreter + script, so it needs no PATH lookup and no particular shell."""
    script = runtime_dir(home) / "auto.py"
    cmd = '"%s" "%s"' % (sys.executable, script)
    if os.name == "nt":
        cmd = "& " + cmd  # PowerShell needs the call operator for a quoted program path
    return cmd + (" " + extra if extra else "")


def bash_command(home):
    """For hosts that run hooks through bash even on Windows (Claude Code with Git Bash)."""
    return '"%s" "%s"' % (Path(sys.executable).as_posix(), (runtime_dir(home) / "auto.py").as_posix())


def load_rules():
    sys.path.insert(0, str(PLUGIN / "hooks"))
    import auto
    return auto.RULES


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        shutil.copyfile(path, str(path) + ".bak")
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def ours(entry):
    return TAG in json.dumps(entry)


def copy_runtime(home, out):
    d = runtime_dir(home)
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(PLUGIN / "hooks" / "auto.py", d / "auto.py")
    out.append("runtime: %s" % (d / "auto.py"))


def copy_skills(dest, out):
    for skill in sorted((PLUGIN / "skills").iterdir()):
        if skill.is_dir():
            target = dest / skill.name
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(skill, target)
    out.append("skills: %s" % dest)


def remove_skills(dest):
    for skill in (PLUGIN / "skills").iterdir():
        if (dest / skill.name / "SKILL.md").is_file():
            shutil.rmtree(dest / skill.name)


# ---------------------------------------------------------------- Cursor

def cursor_install(home, project, out, guards=False):
    copy_runtime(home, out)
    cfg_path = home / ".cursor" / "hooks.json"
    cfg = read_json(cfg_path)
    cfg.setdefault("version", 1)
    hooks = cfg.setdefault("hooks", {})
    wanted = {"sessionStart": {}, "beforeSubmitPrompt": {}, "preCompact": {}}
    if guards:
        wanted.update({"preToolUse": {"matcher": "Read"}, "postToolUse": {"matcher": "Shell"}})
    for event in list(hooks):  # drop entries of ours from events an older version registered
        hooks[event] = [h for h in hooks[event] if not ours(h)]
        if not hooks[event]:
            del hooks[event]
    for event, extra in wanted.items():
        kept = [h for h in hooks.get(event, []) if not ours(h)]
        hooks[event] = kept + [dict({"command": hook_command(home), "timeout": 10}, **extra)]
    write_json(cfg_path, cfg)
    out.append("hooks: %s" % cfg_path)
    copy_skills(home / ".cursor" / "skills", out)
    if project:
        rule = Path(project) / ".cursor" / "rules" / "token-frugal.mdc"
        rule.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PLUGIN / "rules" / "token-frugal.mdc", rule)
        out.append("rule: %s" % rule)


def cursor_uninstall(home, project, out):
    cfg_path = home / ".cursor" / "hooks.json"
    cfg = read_json(cfg_path)
    if cfg.get("hooks"):
        cfg["hooks"] = {e: [h for h in hs if not ours(h)] for e, hs in cfg["hooks"].items()}
        cfg["hooks"] = {e: hs for e, hs in cfg["hooks"].items() if hs}
        write_json(cfg_path, cfg)
        out.append("hooks removed: %s" % cfg_path)
    remove_skills(home / ".cursor" / "skills")
    if project:
        rule = Path(project) / ".cursor" / "rules" / "token-frugal.mdc"
        if rule.exists():
            rule.unlink()


# ---------------------------------------------------------------- Claude Code

CLAUDE_EVENTS = {"SessionStart": None, "SubagentStart": None, "UserPromptSubmit": None,
                 "PreToolUse": "Read|Skill", "PostToolUse": "Bash"}


def claude_dir(home):
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or (home / ".claude"))


def claude_install(home, project, out):
    copy_runtime(home, out)
    cfg_path = claude_dir(home) / "settings.json"
    cfg = read_json(cfg_path)
    hooks = cfg.setdefault("hooks", {})
    for event, matcher in CLAUDE_EVENTS.items():
        group = {"hooks": [{"type": "command", "shell": "bash", "timeout": 10, "command": bash_command(home)}]}
        if matcher:
            group["matcher"] = matcher
        hooks[event] = [g for g in hooks.get(event, []) if not ours(g)] + [group]
    write_json(cfg_path, cfg)
    out.append("hooks: %s" % cfg_path)
    copy_skills(claude_dir(home) / "skills", out)


def claude_uninstall(home, project, out):
    cfg_path = claude_dir(home) / "settings.json"
    cfg = read_json(cfg_path)
    if cfg.get("hooks"):
        cfg["hooks"] = {e: [g for g in gs if not ours(g)] for e, gs in cfg["hooks"].items()}
        cfg["hooks"] = {e: gs for e, gs in cfg["hooks"].items() if gs}
        if not cfg["hooks"]:
            del cfg["hooks"]
        write_json(cfg_path, cfg)
        out.append("hooks removed: %s" % cfg_path)
    remove_skills(claude_dir(home) / "skills")


# ---------------------------------------------------------------- any tool: AGENTS.md

def strip_block(text):
    if BEGIN in text and END in text:
        a, b = text.index(BEGIN), text.index(END) + len(END)
        return (text[:a].rstrip() + "\n" + text[b:].lstrip("\n")).strip("\n")
    return text.strip("\n")


def agents_install(home, project, out):
    if not project:
        out.append("agents: skipped, needs --project <dir> (AGENTS.md lives in a project)")
        return
    path = Path(project) / "AGENTS.md"
    old = path.read_text(encoding="utf-8") if path.exists() else ""
    body = strip_block(old)
    block = "%s\n%s\n%s" % (BEGIN, load_rules(), END)
    path.write_text((body + "\n\n" if body else "") + block + "\n", encoding="utf-8")
    out.append("rules: %s" % path)


def agents_uninstall(home, project, out):
    if project and (Path(project) / "AGENTS.md").exists():
        path = Path(project) / "AGENTS.md"
        body = strip_block(path.read_text(encoding="utf-8"))
        if body:
            path.write_text(body + "\n", encoding="utf-8")
        else:
            path.unlink()
        out.append("rules removed: %s" % path)


HOSTS = {"cursor": (cursor_install, cursor_uninstall), "claude": (claude_install, claude_uninstall),
         "agents": (agents_install, agents_uninstall)}


def detect(home, project):
    found = []
    if (home / ".cursor").is_dir():
        found.append("cursor")
    plugin_cache = claude_dir(home) / "plugins" / "cache" / "token-optimizer-marketplace"
    if claude_dir(home).is_dir() and not plugin_cache.is_dir():
        found.append("claude")  # with the plugin installed, its own hooks already run
    if project:
        found.append("agents")
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install token-optimizer for any AI coding tool.")
    ap.add_argument("--host", choices=["auto"] + sorted(HOSTS), default="auto")
    ap.add_argument("--project", help="project directory, for the Cursor rule file and AGENTS.md")
    ap.add_argument("--home", default=str(Path.home()), help=argparse.SUPPRESS)
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--guards", action="store_true",
                    help="Cursor: also hook every file read and shell command")
    args = ap.parse_args(argv)
    home = Path(args.home)
    hosts = detect(home, args.project) if args.host == "auto" else [args.host]
    if args.uninstall and args.host == "auto":
        hosts = sorted(HOSTS)
    if not hosts:
        print("No supported tool found. Use --host agents --project <dir> to add the rules to AGENTS.md.")
        return 1
    out = []
    for h in hosts:
        if h == "cursor" and not args.uninstall:
            cursor_install(home, args.project, out, guards=args.guards)
        else:
            HOSTS[h][1 if args.uninstall else 0](home, args.project, out)
    if args.uninstall and runtime_dir(home).is_dir():
        shutil.rmtree(runtime_dir(home))
    print("%s: %s" % ("Removed" if args.uninstall else "Installed", ", ".join(hosts)))
    for line in out:
        print("  " + line)
    if not args.uninstall:
        print("Start a new session or chat for it to take effect.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
