#!/usr/bin/env python3
"""Optional PreToolUse hook for the Read tool: block token-wasting reads.

Blocks (exit code 2, message to stderr, which Claude sees):
  - paths inside node_modules, .git, dist, build, .next, __pycache__
  - lockfiles, minified files, source maps
  - files larger than TOKEN_GUARD_MAX_BYTES (default 200000) read without offset/limit

Disable temporarily: set TOKEN_GUARD_DISABLE=1. Never blocks on its own errors.
"""
import json
import os
import sys

BLOCK_DIRS = ("node_modules", ".git", "dist", "build", ".next", "__pycache__")
BLOCK_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Cargo.lock", "composer.lock", "Gemfile.lock",
}
BLOCK_SUFFIXES = (".min.js", ".min.css", ".map")
DEFAULT_MAX_BYTES = 200000


def check(tool_input, max_bytes=DEFAULT_MAX_BYTES):
    """Return a block reason string, or None to allow."""
    path = tool_input.get("file_path") or ""
    if not path:
        return None
    norm = path.replace("\\", "/")
    parts = norm.split("/")
    name = parts[-1]
    for d in BLOCK_DIRS:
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


def main():
    if os.environ.get("TOKEN_GUARD_DISABLE") == "1":
        return 0
    try:
        payload = json.load(sys.stdin)
        tool_input = payload.get("tool_input") or {}
        max_bytes = int(os.environ.get("TOKEN_GUARD_MAX_BYTES", DEFAULT_MAX_BYTES))
        reason = check(tool_input, max_bytes)
    except Exception:
        return 0
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
