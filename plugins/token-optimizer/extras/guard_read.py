#!/usr/bin/env python3
"""Optional PreToolUse hook for the Read tool: block token-wasting reads.

Blocks (exit code 2, message to stderr, which Claude sees):
  - paths inside node_modules, .git, __pycache__ (add more via TOKEN_GUARD_BLOCK_DIRS="dist,build")
  - lockfiles, minified files, source maps
  - files larger than TOKEN_GUARD_MAX_BYTES (default 200000) read without offset/limit

Disable temporarily: set TOKEN_GUARD_DISABLE=1. Never blocks on its own errors.
"""
import datetime
import json
import os
import sys

# Default list is deliberately conservative: only directories that are never hand-written source.
# Add more with TOKEN_GUARD_BLOCK_DIRS="dist,build,.next" (comma separated).
BLOCK_DIRS = ("node_modules", ".git", "__pycache__")
BLOCK_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Cargo.lock", "composer.lock", "Gemfile.lock",
}
BLOCK_SUFFIXES = (".min.js", ".min.css", ".map")
DEFAULT_MAX_BYTES = 200000


def check(tool_input, max_bytes=DEFAULT_MAX_BYTES, extra_dirs=()):
    """Return a block reason string, or None to allow."""
    path = tool_input.get("file_path") or ""
    if not path:
        return None
    norm = path.replace("\\", "/")
    parts = norm.split("/")
    name = parts[-1]
    for d in tuple(BLOCK_DIRS) + tuple(extra_dirs):
        if d in parts[:-1]:
            return "Blocked read inside '%s/'. Use Grep for specific symbols, or ask the user." % d
    if name in BLOCK_NAMES or name.endswith(BLOCK_SUFFIXES):
        return "Blocked read of generated/lock file '%s'. Grep for the entry you need." % name
    has_range = tool_input.get("offset") is not None or tool_input.get("limit") is not None
    if not has_range:
        try:
            size = os.path.getsize(path)
        except OSError:
            return None
        if size > max_bytes:
            return ("File is %d KB. Re-read with offset and limit, or Grep for what you need." % (size // 1024))
    return None


def ledger_file():
    base = os.environ.get("TOKEN_OPT_HOME")
    if not base:
        base = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"),
                            "token-optimizer")
    return os.path.join(base, "ledger.jsonl")


def log_saving(tool_input, session_id, tokens=None):
    """Append an estimated saving (gross tokens not read) to the ledger. Never raises."""
    try:
        path = tool_input.get("file_path") or ""
        if tokens is None:
            tokens = os.path.getsize(path) // 4 if os.path.isfile(path) else 0
        entry = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(), "kind": "guard_block",
                 "tokens": int(tokens), "recurring": False, "session": session_id, "detail": path[-120:]}
        lf = ledger_file()
        os.makedirs(os.path.dirname(lf), exist_ok=True)
        with open(lf, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except Exception:
        pass


def main():
    if os.environ.get("TOKEN_GUARD_DISABLE") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        tool_input = payload.get("tool_input") or {}
        max_bytes = int(os.environ.get("TOKEN_GUARD_MAX_BYTES", DEFAULT_MAX_BYTES))
        extra = tuple(d.strip() for d in os.environ.get("TOKEN_GUARD_BLOCK_DIRS", "").split(",") if d.strip())
        reason = check(tool_input, max_bytes, extra)
        if reason:
            log_saving(tool_input, payload.get("session_id"))
    except Exception:
        return 0
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
