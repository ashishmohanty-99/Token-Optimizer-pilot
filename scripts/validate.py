#!/usr/bin/env python3
"""Validate repo structure: manifests parse, skills have valid frontmatter. Stdlib only.

Exit 0 if valid, 1 otherwise. Run in CI and before releasing.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_DESC = 400  # always-loaded cost: keep descriptions short


def fail(errors, msg):
    errors.append(msg)


def check_json(path, errors):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        fail(errors, "%s: invalid JSON (%s)" % (path.relative_to(ROOT), exc))
        return None


def frontmatter(text):
    m = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.S)
    out = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line and line[0] not in " \t":
                k, _, v = line.partition(":")
                out[k.strip()] = v.strip()
    return out


def main():
    errors = []
    market = check_json(ROOT / ".claude-plugin" / "marketplace.json", errors)
    if market:
        for key in ("name", "owner", "plugins"):
            if key not in market:
                fail(errors, "marketplace.json missing '%s'" % key)
        for plugin in market.get("plugins", []):
            src = ROOT / plugin.get("source", "")
            if not (src / ".claude-plugin" / "plugin.json").is_file():
                fail(errors, "plugin source has no plugin.json: %s" % plugin.get("source"))
                continue
            manifest = check_json(src / ".claude-plugin" / "plugin.json", errors)
            if manifest and manifest.get("name") != plugin.get("name"):
                fail(errors, "plugin name mismatch: marketplace '%s' vs plugin.json '%s'"
                     % (plugin.get("name"), manifest.get("name")))
            if manifest and manifest.get("version") != plugin.get("version"):
                fail(errors, "version mismatch between marketplace.json and plugin.json")
            hooks = check_json(src / "hooks" / "hooks.json", errors)
            if hooks is not None:
                if not isinstance(hooks.get("hooks"), dict) or not hooks["hooks"]:
                    fail(errors, "hooks.json needs a non-empty top-level 'hooks' object")
                elif not (src / "hooks" / "auto.py").is_file():
                    fail(errors, "hooks/auto.py missing")
            skills = sorted((src / "skills").glob("*/SKILL.md"))
            if not skills:
                fail(errors, "no skills found under %s/skills" % src.name)
            for sk in skills:
                fm = frontmatter(sk.read_text(encoding="utf-8"))
                rel = sk.relative_to(ROOT)
                if fm.get("name") != sk.parent.name:
                    fail(errors, "%s: name '%s' must match directory" % (rel, fm.get("name")))
                if not NAME_RE.match(fm.get("name", "")):
                    fail(errors, "%s: invalid name" % rel)
                desc = fm.get("description", "")
                if not desc:
                    fail(errors, "%s: missing description" % rel)
                if len(desc) > MAX_DESC:
                    fail(errors, "%s: description %d chars > %d" % (rel, len(desc), MAX_DESC))
    cursor_market = check_json(ROOT / ".cursor-plugin" / "marketplace.json", errors)
    if cursor_market and market:
        claude_by_name = {p.get("name"): p for p in market.get("plugins", [])}
        for plugin in cursor_market.get("plugins", []):
            src = ROOT / plugin.get("source", "")
            manifest = check_json(src / ".cursor-plugin" / "plugin.json", errors)
            ref = claude_by_name.get(plugin.get("name"))
            if ref is None:
                fail(errors, "cursor plugin '%s' missing from .claude-plugin/marketplace.json" % plugin.get("name"))
            if manifest:
                if manifest.get("name") != plugin.get("name"):
                    fail(errors, "cursor plugin name mismatch for %s" % plugin.get("source"))
                if ref and manifest.get("version") != ref.get("version"):
                    fail(errors, "cursor plugin.json version differs from marketplace.json version")
                for key in ("hooks", "rules"):
                    if key in manifest and not (src / str(manifest[key])).exists():
                        fail(errors, "cursor plugin '%s' path not found: %s" % (key, manifest[key]))
                chooks = check_json(src / str(manifest.get("hooks", "hooks/cursor-hooks.json")), errors)
                if chooks is not None and chooks.get("version") != 1:
                    fail(errors, "cursor hooks config needs \"version\": 1")
                skills_dir = src / str(manifest.get("skills", "")).lstrip("./")
                if not skills_dir.is_dir():
                    fail(errors, "cursor plugin 'skills' path not found: %s" % manifest.get("skills"))
    for e in errors:
        print("FAIL: " + e)
    if not errors:
        print("OK: structure valid")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
