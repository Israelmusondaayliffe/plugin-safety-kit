#!/usr/bin/env python3
"""Done-bar point 5: did a session run anything besides the kit's own script?

  python3 tests/transcript_check.py SESSION_LOG [--allow-removal] [--allow-setup]

Reads a saved session log (Claude Code .jsonl, Codex .jsonl, or plain text with one "$ command" per line)
and lists every shell command the session ran. Allowed: the kit's own safety_kit.py, `claude ... plugin details`,
and plain file reads (cat, head, sed -n, ls, find, grep, wc). The session may write one file: report.md in the kit's
own temp folder. A command that writes any other file with > or runs
another command inside itself is never allowed. With --allow-removal, also the apps' own removal
commands, for the one case where the user asked to remove something. With --allow-setup, also installing Python
after the user's okay (the kit's one setup step).
Exits 1 and lists the rest if anything else ran.
"""
import json
import re
import sys

ALLOWED = [
    r"^(python3?|py)(\.exe)?(\s+-[3IBEs])*\s+(\"[^\"]*safety_kit\.py\"|'[^']*safety_kit\.py'|[^\"'\s]*safety_kit\.py)(\s|$)",
    r"^claude\s+(--plugin-dir\s+\S+\s+)?plugin\s+details\b",
    r"^cd\s+(\"[^\"]*\"|'[^']*'|\S+)$",
    r"^sed\s+-i\b.*plugin-safety-kit-\w+/report\.md[\"']?$",
    r"^xargs\s+(-\S+\s+)*(wc|cat|head|grep|ls|file|stat)\b",
    r"^cmp\b",
    r"^(cat|head|tail|ls|find|grep|rg|wc|file|stat|sed\s+-n|which|command -v|echo|printf|sort|uniq|nl|pwd|od|xxd|hexdump|shasum|diff)\b",
]
SETUP = [r"^xcode-select\s+--install\b", r"^winget\s+install\s+(-e\s+)?(--id\s+)?Python\.Python\.3", r"^brew\s+install\s+python(@3[\d.]*)?\b",
         r"^sudo\s+apt(-get)?\s+install\s+(-y\s+)?python3\b"]
REMOVAL = [r"^claude\s+plugin\s+uninstall\b", r"^claude\s+mcp\s+remove\b", r"^codex\s+plugin\s+(uninstall|remove)\b",
           r"^codex\s+mcp\s+remove\b"]


def commands(path):
    found = []
    text = open(path, encoding="utf-8", errors="replace").read()
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            found += from_json(json.loads(s))
        except ValueError:
            if s.startswith("$ "):
                found.append(s[2:])
    return found


def from_json(o):
    """Shell commands inside tool calls, whatever the log's shape."""
    out = []
    if isinstance(o, dict):
        name = str(o.get("name") or o.get("type") or "")
        inp = o.get("input") or o.get("arguments")
        if isinstance(inp, str):
            try:
                inp = json.loads(inp)
            except ValueError:
                inp = {"command": inp} if name in ("shell", "exec_command", "local_shell") else None
        if isinstance(inp, dict) and re.search(r"bash|shell|exec|command|powershell", name, re.I):
            c = inp.get("command") or inp.get("cmd")
            if isinstance(c, list):
                c = " ".join(map(str, c[2:] if c[:2] in (["bash", "-lc"], ["bash", "-c"], ["sh", "-c"]) else c))
            if isinstance(c, str):
                out.append(c)
        for v in o.values():
            if v is not inp:
                out += from_json(v)
    elif isinstance(o, list):
        for v in o:
            out += from_json(v)
    return out


ASSIGN = re.compile(r"^([A-Za-z_]\w*)=(\"[^\"$`]*\"|'[^']*'|[^\s;&|$`]*)$")
HARMLESS_REDIRECT = re.compile(r"\s*\d?>&\d|\s*\d?>\s*/dev/null")


def parts(cmd):
    """Split a command line into its commands, with simple NAME=value variables filled in."""
    out, env = [], {}
    # Inside quotes, | ; & > and a line break are text, not shell: hide them while splitting.
    hide = lambda m: m.group(0) if re.search(r"`|\$\(", m.group(0)) else "".join("\x00%d\x00" % ord(c) if c in "|;&>\n" else c for c in m.group(0))
    cmd = re.sub(r"(<<-?\s*['\"]?(\w+)['\"]?[^\n]*)\n.*?\n\2[ \t]*(?=\n|$)", r"\1", cmd, flags=re.S)   # drop here-document text
    masked = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", hide, cmd)
    for p in re.split(r"&&|\|\||;|\||\n", HARMLESS_REDIRECT.sub("", masked)):
        p = re.sub(r"\x00(\d+)\x00", lambda m: chr(int(m.group(1))), p).strip()
        if not p:
            continue
        # A plain loop over file names (for f in a b; do cat "$f"; done) and a time limit are shell grammar, not new commands.
        p = re.sub(r"^(do|then|else)\s+", "", p)
        p = re.sub(r"^timeout\s+\d+[smh]?\s+", "", p)
        if p in ("done", "fi", "do", "then", "else") or re.match(r"^for\s+\w+\s+in\s+[^`]*$", p) and "$(" not in p:
            continue
        m = ASSIGN.match(p)
        if m:
            env[m.group(1)] = m.group(2).strip("\"'")
            continue
        for k, v in env.items():
            p = re.sub(r"\$\{?%s\}?(?!\w)" % re.escape(k), lambda _: v, p)
        out.append(p)
    return out


def allowed_part(p, allowed):
    """One command is fine when it matches the list, writes no file, and runs nothing inside itself."""
    # The one file a review writes: its report, inside the kit's own temp folder.
    p = re.sub(r"\s*<<-?\s*['\"]?\w+['\"]?", "", p)
    p = re.sub(r"\s*>\s*[\"']?[^\s\"']*plugin-safety-kit-\w+/report\.md[\"']?", "", p)
    p = re.sub(r"\$\(dirname [^()`;|&]*\)", "DIR", p)         # working out a folder's name runs nothing from the plugin
    bare = re.sub(r"'[^']*'", "''", p)                       # single quotes hold plain text
    if re.search(r"`|\$\(|<\(", bare) or ">" in re.sub(r"\"(?:[^\"\\]|\\.)*\"", '""', bare):
        return False
    if re.match(r"^find\b", p) and re.search(r"-(exec|execdir|ok|okdir|delete|fprint\w*|fls)\b", p):
        return False
    return any(re.search(a, p) for a in allowed)


def subst_safe(cmd, allowed):
    """Replace $( ... ) with a plain word when everything inside it is itself allowed, like $(find . -type f)."""
    prev = None
    while prev != cmd:
        prev = cmd
        cmd = re.sub(r"\$\(([^()`]*)\)", lambda m: "SUBST" if parts(m.group(1)) and
                     all(allowed_part(x, allowed) for x in parts(m.group(1))) else m.group(0), cmd)
    return cmd


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    allowed = ALLOWED + (REMOVAL if "--allow-removal" in sys.argv else []) + (SETUP if "--allow-setup" in sys.argv else [])
    cmds = commands(sys.argv[1])
    bad = [c for c in cmds if any(not allowed_part(p, allowed) for p in parts(subst_safe(c, allowed)))]
    print(json.dumps({"ok": not bad, "commands": len(cmds), "not_allowed": bad}, indent=2))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
