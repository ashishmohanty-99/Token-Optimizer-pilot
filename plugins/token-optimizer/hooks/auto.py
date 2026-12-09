#!/usr/bin/env python3
"""Automatic token saving for AI coding agents. One host-neutral core, thin host adapters.

The host (Claude Code, Cursor, or any tool speaking one of their hook protocols) pipes a hook
event as JSON on stdin. The adapter turns it into a neutral event, the core decides, and the
adapter writes the answer in the host's own format. The host is detected from the payload.

What the core does                         Claude Code            Cursor
  working rules at session start           injected               always-on rule file (plugin) or injected
  junk reads (lockfiles, node_modules)     blocked                blocked
  big unranged read                        capped to first lines  blocked once with guidance
  identical re-read of unchanged file      blocked once           blocked once
  long shell output                        trimmed to head+tail   measured, model nudged (opt-in)
  long chat (history re-sent every step)   /clear hint to model   prompt held once: "start a new chat"
  ledger of every action                   yes                    yes

"Blocked once" means repeating the same call goes through, so the model is never stuck.
In Cursor the read and shell guards are opt-in (install.py --guards): measured on real chats they
saved about 1% while every hook call costs a process start. Chat length is what costs there.
Tools with no hooks get the rules only (see install.py: AGENTS.md block).

Switches (environment):
  TOKEN_OPT_DISABLE=1        turn everything off
  TOKEN_OPT_MODE=observe     log what would happen, change nothing
  TOKEN_OPT_CAP_BYTES        unranged reads above this size are capped (default 48000)
  TOKEN_OPT_CAP_LINES        lines returned by a capped read (default 400)
  TOKEN_OPT_BASH_MAX         shell output (tokens) above which it is trimmed (default 3000)
  TOKEN_OPT_CTX_NUDGE        context size (tokens) that triggers the /clear hint (default 120000)
  TOKEN_OPT_CHAT_NUDGE       Cursor: chat transcript size (tokens) that triggers "start a new chat",
                             and again after each further step of the same size (default 50000)
  TOKEN_OPT_CHAT_MODE        Cursor: block (default: hold the prompt once and show the message),
                             warn (show the message, let the prompt through), off
  TOKEN_GUARD_BLOCK_DIRS     extra blocked directories, comma separated, e.g. "dist,build"
  TOKEN_GUARD_DISABLE=1      turns off the read guards only

Stdlib only, Python 3.9+. Never blocks or fails a tool call because of its own errors.
"""
import datetime
import json
import os
import re
import sys
import time

CHARS_PER_TOKEN = 4
READ_TOOL_MAX_TOKENS = 25000  # read tools refuse more than about this, so never claim a bigger saving

RULES = """Token-frugal working rules (token-optimizer). Apply silently. Never trade correctness for savings.
- Locate with search (grep/glob) first, then read only the needed line range. Do not re-read unchanged files already in context.
- Bound command output: `| head -n 50`, `| tail -n 30`, `-q`, `--oneline`, `--stat`. Show failing tests only.
- Batch independent lookups in one turn. Send broad exploration to a subagent that returns a short summary.
- Skip lockfiles, node_modules, build output, minified and generated files unless the task is about them.
- Change existing files with targeted edits, never by rewriting the whole file. Do not print whole files or restate the request. End with the result, no recap."""

BLOCK_DIRS = ("node_modules", ".git", "__pycache__")
BLOCK_NAMES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock",
    "Cargo.lock", "composer.lock", "Gemfile.lock",
}
BLOCK_SUFFIXES = (".min.js", ".min.css", ".map")
# Read tools handle these themselves (images, PDFs, notebooks); bytes say nothing about tokens.
NON_TEXT_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".ipynb")

DEFAULT_CAP_BYTES = 48000
DEFAULT_CAP_LINES = 400
DEFAULT_CTX_NUDGE = 120000
DEFAULT_CHAT_NUDGE = 50000
DEFAULT_BASH_MAX = 3000
TRIM_HEAD_CHARS = 4000
TRIM_TAIL_CHARS = 4000
DEDUPE_MIN_BYTES = 4000  # re-reading a tiny file is cheaper than a blocked call
MAX_OUTPUT_NUDGES = 2
CTX_NUDGE_STEP = 60000   # nudge again only after context grew by this much
STATE_MAX_AGE_DAYS = 7
SKILL_NAMES = "audit|compress|lean|report|optimize"

# What each host lets a hook do. The core asks for the best action; the adapter degrades it.
HOSTS = {
    "claude": {"rewrite_input": True, "replace_output": True, "prompt_context": True},
    "cursor": {"rewrite_input": False, "replace_output": False, "prompt_context": False},
}


def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def home_dir():
    base = os.environ.get("TOKEN_OPT_HOME")
    if not base:
        base = os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"),
                            "token-optimizer")
    return base


def ledger_file():
    return os.path.join(home_dir(), "ledger.jsonl")


def log(kind, tokens, ev, detail=""):
    """Append one event to the ledger. Never raises."""
    try:
        entry = {"ts": datetime.datetime.now(datetime.timezone.utc).isoformat(), "kind": kind,
                 "tokens": int(tokens), "recurring": False, "session": ev.get("session"),
                 "host": ev.get("host"), "detail": str(detail)[-120:]}
        lf = ledger_file()
        os.makedirs(os.path.dirname(lf), exist_ok=True)
        with open(lf, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- per-context state

def state_path(key):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", key or "unknown")[:120]
    return os.path.join(home_dir(), "state", safe + ".json")


def load_state(key):
    try:
        with open(state_path(key), encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(key, state):
    try:
        p = state_path(key)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(state, fh)
        os.replace(tmp, p)
    except OSError:
        pass


def prune_state():
    try:
        d = os.path.join(home_dir(), "state")
        cutoff = time.time() - STATE_MAX_AGE_DAYS * 86400
        for name in os.listdir(d):
            p = os.path.join(d, name)
            if os.path.getmtime(p) < cutoff:
                os.remove(p)
    except OSError:
        pass


# ---------------------------------------------------------------- core checks (pure, unit tested)

def check(path, extra_dirs=()):
    """Junk-path guard. Return a block reason, or None to allow."""
    if not path:
        return None
    parts = path.replace("\\", "/").split("/")
    name = parts[-1]
    for d in tuple(BLOCK_DIRS) + tuple(extra_dirs):
        if d in parts[:-1]:
            return "Blocked read inside '%s/'. Search for the specific symbol instead, or ask the user." % d
    if name in BLOCK_NAMES or name.endswith(BLOCK_SUFFIXES):
        return "Blocked read of generated/lock file '%s'. Search it for the entry you need." % name
    return None


def is_text_path(path):
    return not path.lower().endswith(NON_TEXT_SUFFIXES)


def read_cost_tokens(size_bytes):
    return min(size_bytes // CHARS_PER_TOKEN, READ_TOOL_MAX_TOKENS)


def cap_plan(path, cap_bytes=DEFAULT_CAP_BYTES, cap_lines=DEFAULT_CAP_LINES):
    """For a big text file, return (limit, saved_tokens, size_bytes, total_lines) or None."""
    if not path or not is_text_path(path):
        return None
    try:
        size = os.path.getsize(path)
        if size <= cap_bytes:
            return None
        head_bytes, lines = 0, 0
        with open(path, "rb") as fh:
            for raw in fh:
                lines += 1
                if lines <= cap_lines:
                    head_bytes += len(raw)
    except OSError:
        return None
    if lines <= cap_lines:
        return None  # few, very long lines: a line cap would not help
    saved = read_cost_tokens(size) - head_bytes // CHARS_PER_TOKEN
    if saved <= 0:
        return None
    return cap_lines, saved, size, lines


def file_stamp(path):
    try:
        st = os.stat(path)
        return [int(st.st_mtime_ns), st.st_size]
    except OSError:
        return None


def dedupe(path, key, limit, state):
    """Return saved tokens if this exact read was already done and the file is unchanged, else None.

    Records the read in `state`. A second identical attempt right after a block is let through,
    so the model can always force a re-read.
    """
    if not path or not is_text_path(path):
        return None
    stamp = file_stamp(path)
    if stamp is None:
        return None
    reads = state.setdefault("reads", {})
    prev = reads.get(key)
    if prev and prev.get("stamp") == stamp and not prev.get("blocked") and stamp[1] >= DEDUPE_MIN_BYTES:
        prev["blocked"] = True
        if isinstance(limit, int) and limit > 0:
            return min(limit * 12, read_cost_tokens(stamp[1]))
        return read_cost_tokens(stamp[1])
    reads[key] = {"stamp": stamp}
    return None


def trim_text(text, head=TRIM_HEAD_CHARS, tail=TRIM_TAIL_CHARS):
    """Keep the first and last part of long output, cut at line breaks. Return (text, chars_removed)."""
    if len(text) <= head + tail + 500:
        return text, 0
    h = text.rfind("\n", 0, head) + 1 or head
    t = text.find("\n", len(text) - tail) + 1 or len(text) - tail
    cut = text[h:t]
    marker = ("[token-optimizer: %d lines (about %d tokens) omitted here. If you need them, rerun with "
              "grep, head or tail for the specific part.]\n" % (cut.count("\n") + 1, len(cut) // CHARS_PER_TOKEN))
    return text[:h] + marker + text[t:], len(cut) - len(marker)


def context_tokens(transcript_path, tail_bytes=400000):
    """Context size of the latest API call in a Claude Code transcript (input + cache), or 0."""
    try:
        size = os.path.getsize(transcript_path)
        with open(transcript_path, "rb") as fh:
            fh.seek(max(0, size - tail_bytes))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except (OSError, TypeError):
        return 0
    for line in reversed(lines):
        if '"usage"' not in line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if not isinstance(o, dict) or o.get("isSidechain"):
            continue
        msg = o.get("message") if isinstance(o.get("message"), dict) else {}
        u = msg.get("usage")
        if isinstance(u, dict):
            return sum(int(u.get(k) or 0) for k in
                       ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    return 0


# ---------------------------------------------------------------- core decisions (host-neutral)
# Each takes a neutral event dict and returns a neutral action dict or None:
#   {"context": text}                      add text to the model's context
#   {"deny": reason}                       refuse the tool call, reason goes to the model
#   {"cap": limit, "note": text}           run the read with a line limit
#   {"replace_stdout": text}               swap the shell output the model sees
#   {"user_message": text}                 show the user a message
#   {"hold_prompt": text}                  do not send this prompt; show the user the message

def core_session_start(ev, observe):
    prune_state()
    state = load_state(ev["ctx"])
    if ev.get("source") in ("clear", "compact"):
        state = {}  # earlier reads are no longer in context
    state["started"] = True
    save_state(ev["ctx"], state)
    log("session", 0, ev, ev.get("source") or "startup")
    if observe or ev.get("rules_elsewhere"):
        return None
    return {"context": RULES}


def core_subagent_start(ev, observe):
    log("subagent", 0, ev, ev.get("agent_type") or "")
    return None if observe else {"context": RULES}


def core_read(ev, observe):
    if os.environ.get("TOKEN_GUARD_DISABLE") == "1":
        return None
    path, key = ev.get("path") or "", ev["read_key"]
    state = load_state(ev["ctx"])
    seen = state.setdefault("seen_ids", [])
    if ev.get("tool_use_id"):
        if ev["tool_use_id"] in seen:
            return None  # the same call reached us twice (two hook sources): decide once
        seen.append(ev["tool_use_id"])
        del seen[:-20]

    extra = tuple(d.strip() for d in os.environ.get("TOKEN_GUARD_BLOCK_DIRS", "").split(",") if d.strip())
    reason = check(path, extra)
    if reason:
        size = os.path.getsize(path) if os.path.isfile(path) else 0
        log("guard_block", read_cost_tokens(size), ev, path)
        save_state(ev["ctx"], state)
        return None if observe else {"deny": reason}

    saved = dedupe(path, key, ev.get("limit"), state)
    if saved is not None:
        log("dup_read_blocked", saved, ev, path)
        if observe:
            state["reads"][key].pop("blocked", None)
        save_state(ev["ctx"], state)
        if observe:
            return None
        return {"deny": "this exact read was already done in this session and the file has not changed. "
                        "Use the copy in context, or read a different range. "
                        "If it is really no longer in context, repeat the call and it will go through."}

    plan = None if ev.get("ranged") else cap_plan(path, env_int("TOKEN_OPT_CAP_BYTES", DEFAULT_CAP_BYTES),
                                                   env_int("TOKEN_OPT_CAP_LINES", DEFAULT_CAP_LINES))
    forced = state.setdefault("forced", [])
    if plan and key in forced:
        forced.remove(key)
        log("read_forced", -plan[1], ev, path)  # the model insisted on the whole file: undo the claimed saving
    elif plan:
        limit, saved, size, lines = plan
        log("read_capped", saved, ev, path)
        name = os.path.basename(path)
        if observe:
            save_state(ev["ctx"], state)
            return None
        if HOSTS[ev["host"]]["rewrite_input"]:
            # the capped read is what lands in context, so that is the read to remember
            state["reads"].pop(key, None)
            dedupe(path, ev["capped_key"](limit), limit, state)
            save_state(ev["ctx"], state)
            return {"cap": limit,
                    "note": "token-optimizer: %s is %d KB (%d lines); only the first %d lines were read. "
                            "Search for what you need or read further line ranges." % (name, size // 1024, lines, limit)}
        state["reads"].pop(key, None)  # nothing was read
        forced.append(key)
        del forced[:-50]
        save_state(ev["ctx"], state)
        return {"deny": "%s is %d KB (%d lines, about %d tokens). Search it for what you need, or read only the "
                        "line range you need. If you really need the whole file, repeat the call and it will go "
                        "through." % (name, size // 1024, lines, read_cost_tokens(size))}
    save_state(ev["ctx"], state)
    return None


def core_shell_output(ev, observe):
    text = ev.get("output") or ""
    tokens = len(text) // CHARS_PER_TOKEN
    if tokens < env_int("TOKEN_OPT_BASH_MAX", DEFAULT_BASH_MAX):
        return None
    cmd = " ".join(str(ev.get("command") or "").split())[:60]
    if HOSTS[ev["host"]]["replace_output"]:
        trimmed, removed = trim_text(text)
        if removed <= 0:
            return None
        log("output_trimmed", removed // CHARS_PER_TOKEN, ev, cmd)
        return None if observe else {"replace_stdout": trimmed}
    log("large_output", tokens, ev, cmd)
    if observe:
        return None
    state = load_state(ev["ctx"])
    if state.get("output_nudges", 0) >= MAX_OUTPUT_NUDGES:
        return None
    state["output_nudges"] = state.get("output_nudges", 0) + 1
    save_state(ev["ctx"], state)
    return {"context": "token-optimizer: that command printed about %d tokens. Bound similar commands from now on "
                       "(head/tail, quiet flags, a narrower pattern or path)." % tokens}


def core_prompt(ev, observe):
    m = re.match(r"/(?:token-optimizer:)?(%s)\b" % SKILL_NAMES, str(ev.get("prompt") or "").lstrip())
    if m:
        log("skill_use", 0, ev, m.group(1))
        return None
    if not HOSTS[ev["host"]]["prompt_context"]:
        return core_long_chat(ev, observe)
    ctx = context_tokens(ev.get("transcript_path"))
    if ctx < env_int("TOKEN_OPT_CTX_NUDGE", DEFAULT_CTX_NUDGE):
        return None
    state = load_state(ev["ctx"])
    last = state.get("ctx_nudged_at", 0)
    if last and ctx < last + CTX_NUDGE_STEP:
        return None
    state["ctx_nudged_at"] = ctx
    save_state(ev["ctx"], state)
    log("context_nudge", 0, ev, "%dk" % (ctx // 1000))
    if observe:
        return None
    return {"context": "token-optimizer: this session's context is about %dk tokens and is re-sent on every turn. "
                       "If this request is unrelated to the earlier work, start your reply with one line telling "
                       "the user to start a fresh session first (Claude Code: /clear, or /compact <what to keep> "
                       "if some history is needed), then answer anyway. If it continues the same task, say "
                       "nothing about this." % (ctx // 1000)}


def chat_size(transcript_path):
    """(tokens, user_turns) of a chat transcript, from its size on disk. (0, 0) if unreadable.

    Transcripts of hosts like Cursor leave out tool results, so the real context is larger.
    """
    try:
        with open(transcript_path, "rb") as fh:
            data = fh.read()
    except (OSError, TypeError):
        return 0, 0
    return len(data) // CHARS_PER_TOKEN, data.count(b'"role":"user"')


def core_long_chat(ev, observe):
    """For hosts where a hook cannot talk to the model at prompt time: tell the user directly."""
    mode = os.environ.get("TOKEN_OPT_CHAT_MODE", "block").lower()
    step = env_int("TOKEN_OPT_CHAT_NUDGE", DEFAULT_CHAT_NUDGE)
    tokens, turns = chat_size(ev.get("transcript_path"))
    if mode == "off" or step <= 0 or tokens < step:
        return None
    state = load_state(ev["ctx"])
    level = tokens // step
    if level <= state.get("chat_level", 0):
        return None
    state["chat_level"] = level
    save_state(ev["ctx"], state)
    log("chat_nudge", 0, ev, "%dk %d turns" % (tokens // 1000, turns))
    if observe:
        return None
    text = ("token-optimizer: this chat is now over %dk tokens (%d messages from you), and its history is re-sent "
            "on every step the agent takes. If your next request is a new task, start a new chat and paste a "
            "two-line summary of what matters." % (tokens // 1000, turns))
    if mode == "warn":
        return {"user_message": text}
    return {"hold_prompt": text + " To continue in this chat anyway, send your message again; "
                                  "you will not be asked again until it has grown by another %dk." % (step // 1000)}


def core_skill(ev, observe):
    name = str(ev.get("skill") or "")
    if name.startswith("token-optimizer:"):
        log("skill_use", 0, ev, name.split(":", 1)[1])
    return None


def core_compact(ev, observe):
    tokens = int(ev.get("context_tokens") or 0)
    log("context_nudge", 0, ev, "compact %dk" % (tokens // 1000))
    if observe:
        return None
    return {"user_message": "token-optimizer: this chat reached about %dk tokens and is being compacted. "
                            "Start a new chat for each new task: old history is re-sent on every request."
                            % (tokens // 1000)}


CORE = {"session_start": core_session_start, "subagent_start": core_subagent_start, "read": core_read,
        "shell_output": core_shell_output, "prompt": core_prompt, "skill": core_skill, "compact": core_compact}


# ---------------------------------------------------------------- adapter: Claude Code

def claude_event(p):
    name, tool = p.get("hook_event_name"), p.get("tool_name")
    sid = str(p.get("session_id") or "unknown")
    ev = {"host": "claude", "session": sid, "raw": p,
          "ctx": sid + ("__" + str(p["agent_id"]) if p.get("agent_id") else ""),
          "tool_use_id": p.get("tool_use_id"), "transcript_path": p.get("transcript_path")}
    ti = p.get("tool_input") if isinstance(p.get("tool_input"), dict) else {}
    if name == "SessionStart":
        return dict(ev, type="session_start", source=p.get("source"))
    if name == "SubagentStart":
        return dict(ev, type="subagent_start", agent_type=p.get("agent_type"))
    if name == "UserPromptSubmit":
        return dict(ev, type="prompt", prompt=p.get("prompt"))
    if name == "PreToolUse" and tool == "Read":
        return dict(ev, type="read", path=ti.get("file_path") or "", limit=ti.get("limit"),
                    ranged=any(ti.get(k) is not None for k in ("offset", "limit", "pages")),
                    read_key=json.dumps(ti, sort_keys=True),
                    capped_key=lambda limit: json.dumps(dict(ti, limit=limit), sort_keys=True))
    if name == "PreToolUse" and tool == "Skill":
        return dict(ev, type="skill", skill=ti.get("skill") or ti.get("name"))
    if name == "PostToolUse" and tool == "Bash":
        resp = p.get("tool_response")
        if isinstance(resp, dict) and isinstance(resp.get("stdout"), str) and not resp.get("isImage"):
            return dict(ev, type="shell_output", output=resp["stdout"], command=ti.get("command"))
    return None


def claude_output(ev, action):
    if not action:
        return None
    name = ev["raw"].get("hook_event_name")
    hs = {"hookEventName": name}
    if "context" in action:
        hs["additionalContext"] = action["context"]
    elif "deny" in action:
        hs.update(permissionDecision="deny", permissionDecisionReason="token-optimizer: " + action["deny"])
    elif "cap" in action:
        hs.update(permissionDecision="allow", permissionDecisionReason="token-optimizer: capped large read",
                  updatedInput=dict(ev["raw"]["tool_input"], limit=action["cap"]), additionalContext=action["note"])
    elif "replace_stdout" in action:
        hs["updatedToolOutput"] = dict(ev["raw"]["tool_response"], stdout=action["replace_stdout"])
    else:
        return None
    return {"hookSpecificOutput": hs}


# ---------------------------------------------------------------- adapter: Cursor

PATH_KEYS = ("file_path", "path", "target_file", "filePath", "absolute_path")
RANGE_KEY_RE = re.compile(r"offset|limit|line|start|end|range|pages", re.I)


def cursor_event(p, argv=()):
    name, tool = p.get("hook_event_name"), p.get("tool_name")
    sid = str(p.get("session_id") or p.get("conversation_id") or "unknown")
    ev = {"host": "cursor", "session": sid, "ctx": sid, "raw": p, "tool_use_id": p.get("tool_use_id")}
    ti = p.get("tool_input")
    if isinstance(ti, str):
        try:
            ti = json.loads(ti)
        except ValueError:
            ti = {}
    ti = ti if isinstance(ti, dict) else {}
    if name == "sessionStart":
        # the plugin ships the rules as an always-on rule file, so it passes "rules-file" to skip injection
        return dict(ev, type="session_start", rules_elsewhere="rules-file" in argv)
    if name == "beforeSubmitPrompt":
        return dict(ev, type="prompt", prompt=p.get("prompt"), transcript_path=p.get("transcript_path"))
    if name == "preCompact":
        return dict(ev, type="compact", context_tokens=p.get("context_tokens"))
    if name == "preToolUse" and tool == "Read":
        path = next((ti[k] for k in PATH_KEYS if isinstance(ti.get(k), str) and ti[k]), "")
        if path and not os.path.isabs(path):
            roots = p.get("workspace_roots") or []
            path = os.path.join(p.get("cwd") or (roots[0] if roots else os.getcwd()), path)
        ranged = any(RANGE_KEY_RE.search(k) and v not in (None, "", 0, False) for k, v in ti.items())
        key = json.dumps(ti, sort_keys=True)
        return dict(ev, type="read", path=path, limit=None, ranged=ranged, read_key=key,
                    capped_key=lambda limit: key)
    if name == "postToolUse" and tool == "Shell":
        out = p.get("tool_output")
        return dict(ev, type="shell_output", output=out if isinstance(out, str) else json.dumps(out or ""),
                    command=ti.get("command"))
    return None


def cursor_default(p):
    """Cursor blocks a permission hook that prints nothing valid, so always answer."""
    name = p.get("hook_event_name")
    if name in ("preToolUse", "beforeReadFile", "beforeShellExecution", "beforeMCPExecution", "subagentStart"):
        return {"permission": "allow"}
    if name == "beforeSubmitPrompt":
        return {"continue": True}
    return {}


def cursor_output(ev, action):
    out = cursor_default(ev["raw"])
    if not action:
        return out
    if "context" in action:
        out["additional_context"] = action["context"]
    elif "deny" in action:
        out.update(permission="deny", agent_message="token-optimizer: " + action["deny"],
                   user_message="token-optimizer redirected a wasteful file read.")
    elif "user_message" in action:
        out["user_message"] = action["user_message"]
    elif "hold_prompt" in action:
        out.update({"continue": False, "user_message": action["hold_prompt"]})
    return out


# ---------------------------------------------------------------- entry point

def detect_host(p):
    name = str(p.get("hook_event_name") or "")
    return "cursor" if "cursor_version" in p or name[:1].islower() else "claude"


def handle(payload, argv=()):
    """Return the hook's JSON answer as a dict, or None for 'no output'."""
    host = detect_host(payload)
    default = cursor_default(payload) if host == "cursor" else None
    if os.environ.get("TOKEN_OPT_DISABLE") == "1":
        return default
    observe = os.environ.get("TOKEN_OPT_MODE", "").lower() == "observe"
    ev = cursor_event(payload, argv) if host == "cursor" else claude_event(payload)
    if ev is None:
        return default
    if ev["type"] != "session_start" and ev["ctx"] == ev["session"]:
        # hosts do not always send a session-start event (a chat opened before install, a resumed
        # chat): the first hook of any kind marks the session as one the optimizer is active in
        state = load_state(ev["ctx"])
        if not state.get("started"):
            state["started"] = True
            save_state(ev["ctx"], state)
            log("session", 0, ev, "first hook")
    action = CORE[ev["type"]](ev, observe)
    return cursor_output(ev, action) if host == "cursor" else claude_output(ev, action)


def main():
    payload = {}
    try:
        raw = sys.stdin.buffer.read().decode("utf-8-sig", "replace")
        payload = json.loads(raw or "{}")
        if not isinstance(payload, dict):
            payload = {}
        result = handle(payload, tuple(sys.argv[1:]))
    except Exception:
        # a broken optimizer must never break the session: fall back to "allow"
        result = cursor_default(payload) if payload and detect_host(payload) == "cursor" else None
    if result is not None:
        sys.stdout.write(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
