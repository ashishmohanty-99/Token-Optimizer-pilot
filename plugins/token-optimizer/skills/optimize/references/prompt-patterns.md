# Prompt compression patterns

## Keep vs cut

Keep: goal, hard constraints, file paths, identifiers, numbers, error messages (the key line), acceptance criteria, one disambiguating example, non-obvious "why".
Cut: greetings, hedging ("I was wondering if maybe"), restated context, meta-instructions Claude follows by default ("be accurate", "think carefully"), apologies, duplicate examples, pasted content that exists as a file.

## Structure

```
Goal: <one sentence>
Context: <paths or facts not discoverable from the code>
Constraints: <bullets>
Output: <format and length>
```

## Before / after

Before:
> Hi! I hope you're well. So I've been working on this project and I have a problem with the login page, it seems like sometimes it doesn't work properly and users complain. I think it might be something to do with the session handling but I'm not 100% sure. Could you please take a look at the code and see if you can figure out what's going on and fix it if possible? Thanks so much!

After:
> Intermittent login failures reported. Suspect session handling (src/auth/session.ts). Find the cause and fix it; show the diff only.

Before (pasting a file):
> Here is my config: <400 lines>. Why is the port wrong?

After:
> Why is the port wrong? See config/server.yaml.

## Log and error pasting

Paste the failing line plus about 5 lines of context and the command that produced it. Not the full log.

## Memory files and skills

- Imperative bullets over paragraphs.
- One rule once. Delete rules that restate defaults.
- Replace long examples with a path to a real example file.
- Move rarely used sections into a separate file loaded on demand.
- Never compress code blocks, commands, URLs, or identifiers.
