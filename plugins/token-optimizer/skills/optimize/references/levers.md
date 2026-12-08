# Token levers, ranked by typical impact

Numbers are directional. Measure with `/context` before and after.

## 1. Persistent context (paid every session, and re-sent every turn)

Prompt caching makes repeated prefixes cheaper, but they still occupy the window and cost on every cache miss or session start.

- **CLAUDE.md**: keep under ~200 lines. Only what Claude cannot infer from the code. Move rarely-needed detail into files loaded on demand (skills, or `@`-imports only for things always needed). Delete anything Claude already does correctly without being told.
- **MCP servers**: each connected server adds tool definitions to context. Disable servers not needed for the current task (`/mcp`). Prefer project-scoped `.mcp.json` over user-wide servers.
- **Skills**: a skill's `description` is always in context; its body loads only when invoked. Keep descriptions to one or two sentences. Add `disable-model-invocation: true` to skills that are only run manually; their description then costs nothing.
- **Agents and commands**: same rule, descriptions are loaded.
- **Plugins**: each installed plugin adds skills/agents/MCP. Uninstall unused ones.

## 2. Session history

- `/clear` when switching tasks. The most common waste is carrying an unrelated 80k-token history into a new task.
- `/compact <what to preserve>` at natural breakpoints rather than waiting for auto-compact.
- Start fresh sessions for fresh goals; resume only when the history is actually needed.
- Use `/rewind` or edit the earlier prompt instead of piling corrections on a wrong path.

## 3. Tool output

- Grep/Glob first, Read with `offset` and `limit` second.
- Large logs: `tail -n 50`, `grep -n ERROR | head`, never `cat`.
- Test runs: quiet mode, show failures only.
- Git: `git --no-pager log --oneline -n 15`, `git diff --stat` before `git diff`.
- Delegate wide exploration to a subagent so only the summary enters the main context.
- Deny reads of junk paths in settings (`permissions.deny`: `Read(./node_modules/**)`, `Read(./dist/**)`, lockfiles, `*.min.js`) on top of the plugin's automatic Read guard.

## 4. Prompt size

- Reference files by path, do not paste them.
- State the goal, constraints, and output format. Drop pleasantries and repeated context.
- One task per prompt when tasks are independent.
- Put stable context first and the changing ask last (helps caching).

## 5. Output size

Output tokens cost several times more than input tokens.

- Ask for diffs or changed functions, not whole files.
- Ask for a format and length ("3 bullets", "yes/no then one reason").
- Use `/token-optimizer:lean` for a terse-response mode.
- Reasoning/thinking tokens bill as output: use lower effort for routine edits, higher only for hard problems.

## 6. Model choice

Use the smallest model that does the job well: small for renames, formatting, simple edits, lookups; larger for architecture, subtle debugging, multi-file refactors. Subagents can run on a cheaper model than the main session.

## Quick manual audit (no scripts needed)

1. `/context`: what are the top consumers?
2. `wc -l CLAUDE.md`, over 200 lines? trim.
3. `/mcp`: any server unused this week? disable.
4. Any skill description over ~2 sentences? shorten.
5. Habit check: `/clear` between tasks? Output piped through `head`/`tail`?
