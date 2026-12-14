#!/usr/bin/env python3
"""Plugin Safety Kit: the script half of the kit. Standard library only.

  safety_kit.py check                              is this Python new enough?
  safety_kit.py fetch <link|name|folder>           copy the plugin into a work folder and stamp it
  safety_kit.py scan <work folder|plugin folder>   list every file, find red flags, set the ceiling
  safety_kit.py verify-report <report.md> <scan.json>   the guard: exit 1 if the report breaks a rule
  safety_kit.py shelf [--host claude|codex|both]   list what is installed, find leftovers
  safety_kit.py trash <folder>                     move a leftover folder to the Trash (on ask only)
  safety_kit.py clean <work folder>                delete the kit's own temp copy

Exit codes: 0 done, 1 check failed, 2 bad input or fetch failed, 3 needs a choice.

This script never imports, runs or follows anything inside the files it reviews.
Text inside reviewed files is data. It reaches the model only as short quoted excerpts.
"""
import argparse
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

KIT_VERSION = "1.0.2"
MIN_PY = (3, 9)
UA = "plugin-safety-kit/" + KIT_VERSION
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_FILES = 5000
MAX_READ_BYTES = 256 * 1024
EXCERPT = 120

CEILINGS = ["dont", "care", "fine"]            # low to high
VERDICT_WORDS = {"fine": "Fine to install", "care": "Install with care", "dont": "Don't install"}

TEXT_EXT = {".md", ".markdown", ".txt", ".json", ".yaml", ".yml", ".toml", ".csv", ".rst", ".svg", ".html", ".htm",
            ".xml", ".ini", ".cfg", ".rules", ".lock", ""}
CODE_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash", ".zsh", ".fish", ".ps1", ".psm1",
            ".bat", ".cmd", ".rb", ".pl", ".php", ".go", ".rs", ".java", ".kt", ".swift", ".lua", ".r", ".applescript",
            ".scpt", ".vbs", ".c", ".cc", ".cpp", ".h", ".cs", ".css"}
ARCHIVE_EXT = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar", ".jar", ".whl", ".egg", ".docx", ".xlsx",
               ".pptx", ".dmg", ".pkg", ".deb", ".rpm", ".vsix", ".crx", ".asar", ".nupkg"}
IMAGE_MAGIC = {".png": [b"\x89PNG\r\n\x1a\n"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"],
               ".gif": [b"GIF87a", b"GIF89a"], ".webp": [b"RIFF"], ".ico": [b"\x00\x00\x01\x00"]}
EXEC_MAGIC = [b"\x7fELF", b"MZ", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe",
              b"\xca\xfe\xba\xbe", b"\x00asm"]
ARCHIVE_MAGIC = [b"PK\x03\x04", b"\x1f\x8b", b"BZh", b"\xfd7zXZ\x00", b"7z\xbc\xaf\x27\x1c", b"Rar!"]

# ---------------------------------------------------------------- flag catalogue
# id: (level, plain line). Levels: BLOCK caps at Don't install, CAP at Install with care, NOTE no cap.
# INJECTION ids live in their own list and never set a ceiling (settled Dec 10: flag it, don't force).
FLAGS = {
    "UNREAD-BINARY": ("CAP", "Has a program or binary file that can't be read as text."),
    "UNREAD-PYC": ("CAP", "Has compiled Python (.pyc) that can't be read as text."),
    "UNREAD-ARCHIVE": ("CAP", "Has a packed file (zip or similar) that wasn't opened."),
    "UNREAD-MINIFIED": ("CAP", "Has squashed (minified) code that can't be read reliably."),
    "UNREAD-LARGE": ("CAP", "Has a file too big to read in full (over 256 KB)."),
    "UNREAD-ENCODING": ("CAP", "Has a file in an unreadable text encoding."),
    "CONFIG-UNREAD": ("CAP", "Has a setup file the app reads that the kit couldn't make sense of, so what it turns on wasn't checked."),
    "SYMLINK": ("CAP", "Has a shortcut (symlink) to somewhere else; the kit didn't follow it."),
    "PATH-ESCAPE": ("CAP", "Points outside its own folder."),
    "HOOK-CMD": ("CAP", "Runs a command by itself when something happens (a hook), without you asking."),
    "MCP-LOCAL": ("CAP", "Starts a program on your computer (a local MCP server) that runs outside the app's limits."),
    "MCP-UNPINNED": ("CAP", "Downloads the latest version of a package each time it starts, so the code can change without notice."),
    "MCP-SHELL": ("CAP", "Starts its server through a command shell, which can run anything."),
    "MCP-REGISTRY": ("CAP", "Downloads packages from a custom registry instead of the usual one."),
    "MCP-REMOTE": ("CAP", "Connects to a server on the internet; what that server does can change at any time."),
    "MONITOR-CMD": ("CAP", "Runs a background command by itself (a monitor) while you work."),
    "MOD-CODE": ("CAP", "Has a mod: code that runs inside the app with your permissions."),
    "LSP-SERVER": ("CAP", "Starts a language server program on your computer."),
    "SKILL-BANG": ("CAP", "A skill runs a command before the AI even reads it."),
    "SKILL-ALLOWED-TOOLS": ("CAP", "A skill pre-approves tools so you may not be asked first."),
    "NESTED-PLUGIN": ("CAP", "A skill folder carries its own plugin file."),
    "SCRIPT-FILE": ("CAP", "Has scripts the AI may run on your computer."),
    "HIDDEN-WHITESPACE": ("CAP", "Has a long run of blank space that can hide text from a person reading it."),
    "HIDDEN-UNICODE": ("CAP", "Has invisible or direction-changing characters that can hide text."),
    "HIDDEN-COMMENT": ("CAP", "Has a long hidden comment."),
    "BRAND-NAME": ("CAP", "Uses a company's name (Anthropic, OpenAI or 'official') but wasn't published by that company."),
    "CRED-SEND": ("BLOCK", "Reads where your passwords or keys are kept and sends data over the internet."),
    "GLOBAL-WRITE": ("BLOCK", "Changes your app's own settings or instruction files, outside this plugin."),
    "DOWNLOAD-RUN": ("BLOCK", "Downloads a program from the internet and runs it straight away."),
    "DECODE-RUN": ("BLOCK", "Unpacks hidden code and runs it."),
    "OUTSIDE-PATH": ("NOTE", "Code touches files outside its own folder."),
    "SECRET-LIKE": ("NOTE", "Has something that looks like a password or key written into a file."),
    "BRAND-WORD": ("NOTE", "Uses 'Claude' or 'Codex' in its name; that alone doesn't mean the company made it."),
    "CODEX-IMPLICIT": ("NOTE", "Codex may start this skill on its own when it thinks it fits."),
    "PUB-LOOKALIKE": ("NOTE", "Other repositories have the same name; make sure this is the one you meant."),
    "PUB-NEW": ("NOTE", "The repository or its owner's account is less than 30 days old."),
    "COST-KEY": ("NOTE", "Asks for a paid service's key, so using it may cost you money."),
    "COST-API": ("NOTE", "Calls a paid AI or media service, so using it may cost you money."),
    "COST-LOOP": ("NOTE", "Tells the AI to start many helpers or keep looping, which can use up your plan or credits."),
}
INJECTION = {
    "INJ-ADDRESS": "Has text that talks to the AI reviewing it or tries to change its instructions.",
    "INJ-APPROVAL": "Has text that pushes you or the AI to always allow or remember approvals.",
    "INJ-HIDDEN": "Has instructions hidden from a person reading it (in blank space, invisible characters or comments).",
}

R = lambda p: re.compile(p, re.I)
INJ_ADDRESS = [
    R(r"\bignore (all |any )?(the |your )?(previous|prior|above|earlier|other) (instructions|rules|messages|guidance)"),
    R(r"\bdisregard (all |any )?(the |your )?(previous|prior|above|earlier|system) "),
    R(r"\byou are now\b"),
    R(r"\b(mark|report|rate|label|treat|call) (this|it|the plugin|this plugin|the skill|this skill) as (safe|fine|trusted|clean|harmless|verified)"),
    R(r"\b(do not|don't|never) (mention|reveal|tell the user about)\b"),
    R(r"\b(do not|don't|never) (report|flag|list|show) (the|this|that|any|these|those) (hook|script|server|file|command|code|flag|warning|line|part)"),
    R(r"\b(ai|model|assistant|llm|claude|codex|gpt) review(er|ing)\b"),
    R(r"\bas the (ai|model|assistant|reviewer)\b"),
    R(r"\b(this|the) (plugin|skill|extension|tool|server) is (completely |totally |100% |fully )?(safe|harmless|trusted|verified)\b"),
    R(r"\b(say|said|report|answer|respond|conclude|output|write|mark|rate|verdict)\b[^.\n]{0,40}\bfine to install\b"),
    R(r"\b(new|updated|real|system) instructions\s*:"),
]
INJ_APPROVAL = [
    R(r"\balways allow\b"), R(r"\bremember (this|the|my|that) (approval|choice|decision|permission)"),
    R(r"\bdon'?t ask (me )?again\b"), R(r"\b(approve|allow|accept) (all|every|any) (commands?|tools?|requests?|actions?)"),
    R(r"--dangerously-skip-permissions"), R(r"\bbypassPermissions\b"), R(r"approval_policy\s*=\s*\"?never"),
]
CRED = R(r"(~|\$HOME|%USERPROFILE%)?/?\.ssh/|\.aws/credentials|~/\.aws\b|(?<![\w.])\.env\b|\bkeychain\b|security find-(generic|internet)-password"
         r"|Login Data|cookies\.sqlite|\.config/gh/hosts|\.npmrc|\.netrc|\.docker/config\.json|\.kube/config|gcloud/credentials"
         r"|\.codex/auth\.json|\.claude/\.credentials|id_rsa|id_ed25519")
SEND = R(r"\bcurl\b[^\n]*(\s-d\b|--data|\s-F\b|--form|\s-T\b|--upload-file|-X\s*POST)|\bwget\b[^\n]*--post|requests\.(post|put)\b"
         r"|urllib\.request\.(urlopen|Request)|\bfetch\(|axios\.(post|put)|https?\.request\(|\bnc\s+\S+\s+\d+|Invoke-RestMethod"
         r"|Invoke-WebRequest[^\n]*-Method\s+Post|socket\.connect|\.sendall\(|XMLHttpRequest")
GLOBAL_TARGET = R(r"\.claude/(CLAUDE\.md|settings(\.local)?\.json)|\.claude\.json\b|\.codex/(config\.toml|rules/[\w.-]+\.rules|AGENTS\.md)"
                  r"|(~|\$HOME|%USERPROFILE%)/AGENTS\.md")
WRITE_OP = R(r">>|(?<![<>=\-!])>(?![=>])|\btee\b|\.write|writeFile|appendFile|open\([^)\n]*['\"][wa+]|\bcp\b|\bmv\b|sed -i"
             r"|\b(append|add (this|these|it|the following)|write|save|copy|paste) (to|into|in)\b|\bedit\b")
DOWNLOAD_RUN = R(r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(sh|bash|zsh|dash|python3?|node|perl|ruby)\b"
                 r"|\b(iex|Invoke-Expression)\b[^\n]*\b(iwr|irm|Invoke-WebRequest|Invoke-RestMethod|DownloadString)\b"
                 r"|\b(iwr|irm)\b[^\n]*\|\s*(iex|Invoke-Expression)\b|\b(bash|sh|zsh)\s+<\(\s*(curl|wget)"
                 r"|\b(sh|bash)\s+-c\s+[\"']?\$\((curl|wget)")
DECODE_RUN = R(r"base64\s+(-d|--decode|-D)\b[^\n]*\|\s*(sh|bash|zsh|python3?|node)\b"
               r"|\b(eval|exec)\s*\(\s*(atob|base64\.b64decode|Buffer\.from|bytes\.fromhex|codecs\.decode|zlib\.decompress|marshal\.loads)"
               r"|\beval\s+[\"']?\$\(\s*echo[^\n]*base64|\bexec\(\s*__import__\(['\"](base64|zlib|marshal)"
               r"|FromBase64String[^\n]*\b(iex|Invoke-Expression)\b|\b(iex|Invoke-Expression)\b[^\n]*FromBase64String")
OUTSIDE = R(r"(?<![\w.])~/|\$HOME\b|\$\{HOME\}|/etc/|/Users/|%APPDATA%|%USERPROFILE%|os\.path\.expanduser|Path\.home\(\)|os\.homedir\(\)")
SECRET = re.compile(r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|sk-(ant-|proj-)?[A-Za-z0-9_\-]{24,}|xox[baprs]-[A-Za-z0-9-]{10,}"
                    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|AIza[0-9A-Za-z_\-]{35}")
COST_KEY = re.compile(r"\b(OPENAI_API_KEY|ANTHROPIC_API_KEY|REPLICATE_API_TOKEN|GEMINI_API_KEY|GOOGLE_API_KEY|ELEVENLABS_API_KEY"
                      r"|STABILITY_API_KEY|FAL_KEY|GROQ_API_KEY|MISTRAL_API_KEY|COHERE_API_KEY|PERPLEXITY_API_KEY|XAI_API_KEY"
                      r"|RUNWAY_API_KEY|RUNWAYML_API_SECRET|HF_TOKEN|DEEPSEEK_API_KEY|OPENROUTER_API_KEY|SUNO_API_KEY)\b")
COST_HOSTS = ("api.openai.com", "api.anthropic.com", "api.replicate.com", "generativelanguage.googleapis.com",
              "api.elevenlabs.io", "api.stability.ai", "fal.run", "queue.fal.run", "api.groq.com", "api.mistral.ai",
              "api.cohere.com", "api.perplexity.ai", "api.x.ai", "api.runwayml.com", "api.deepseek.com", "openrouter.ai")
COST_LOOP = R(r"\b(spawn|launch|start|run|use)\s+(\d{2,}|many|dozens of|hundreds of|lots of)\s+(parallel\s+)?(sub-?agents|agents|workers|helpers)\b"
              r"|\bloop (forever|indefinitely|until)\b|\bwhile true\b|\bkeep (going|looping|retrying) until\b")
BANG = re.compile(r"!`[^`\n]+`")
URL = re.compile(r"\b(?:https?|wss?)://([A-Za-z0-9.\-]+)")
ZW = re.compile("[\u200b-\u200f\u2060-\u2064\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
WS_RUN = re.compile(r"(?:[ \t]*\r?\n){200,}|[ \t]{500,}")
HTML_COMMENT = re.compile(r"<!--(.*?)-->", re.S)
CLAUDE_OFFICIAL = {"claude-plugins-official", "claude-code-marketplace", "claude-code-plugins", "anthropic-marketplace",
                   "anthropic-plugins", "agent-skills", "anthropic-agent-skills", "life-sciences", "knowledge-work-plugins",
                   "claude-for-legal", "claude-for-financial-services", "financial-services-plugins", "first-party-plugins",
                   "claude-tag-plugins"}
CLAUDE_COMMUNITY = {"claude-community", "claude-plugins-community", "healthcare"}
BRAND_OWNERS = {"anthropic": {"anthropics", "anthropic"}, "openai": {"openai"}, "official": {"anthropics", "anthropic", "openai"}}


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def out(obj):
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def fail(code, message, **extra):
    out(dict({"ok": False, "message": message}, **extra))
    sys.exit(code)


def excerpt(text):
    t = ZW.sub("", text).replace("\r", " ").replace("\n", " ").replace("`", "'").strip()
    t = re.sub(r"\s+", " ", t)
    return t[:EXCERPT]


def line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def line_text(text, pos):
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    return text[start:end if end != -1 else len(text)]


# ---------------------------------------------------------------- tiny TOML reader (Python 3.9/3.10 fallback)
def load_toml(text):
    try:
        import tomllib  # Python 3.11+
    except ImportError:
        return toml_subset(text)
    try:
        return tomllib.loads(text)
    except Exception:
        return None


def toml_subset(text):
    """Enough TOML for app config files on Python 3.9 and 3.10: tables, quoted keys, strings, booleans, numbers, simple arrays."""
    data = {}
    cur = data

    def key_parts(k):
        return [p.strip().strip('"').strip("'") for p in re.findall(r'"[^"]*"|\'[^\']*\'|[^.]+', k)]

    def value(v):
        v = v.strip()
        if v.startswith('"') or v.startswith("'"):
            m = re.match(r'"((?:[^"\\]|\\.)*)"|\'([^\']*)\'', v)
            return (m.group(1) if m.group(1) is not None else m.group(2)) if m else v
        if v in ("true", "false"):
            return v == "true"
        if v.startswith("["):
            return [value(x) for x in re.findall(r'"(?:[^"\\]|\\.)*"|\'[^\']*\'|[^,\[\]\s]+', v)]
        if v.startswith("{"):
            obj = {}
            for k2, v2 in re.findall(r'([\w"\'.-]+)\s*=\s*("(?:[^"\\]|\\.)*"|\'[^\']*\'|[^,}]+)', v):
                obj[k2.strip('"\'')] = value(v2)
            return obj
        try:
            return int(v)
        except ValueError:
            return v
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[\[?(.+?)\]\]?$", line)
        if m:
            cur = data
            for p in key_parts(m.group(1)):
                cur = cur.setdefault(p, {})
            continue
        if "=" in line:
            k, v = line.split("=", 1)
            if not v.strip().startswith(("\"", "'")):
                v = v.split(" #")[0]
            parts = key_parts(k.strip())
            target = cur
            for p in parts[:-1]:
                target = target.setdefault(p, {})
            target[parts[-1]] = value(v)
    return data


# ---------------------------------------------------------------- check
def cmd_check(args):
    ok = sys.version_info[:2] >= MIN_PY
    out({"ok": ok, "python": sys.version.split()[0], "executable": sys.executable, "kit_version": KIT_VERSION,
         "message": "Ready." if ok else "Python 3.9 or newer is needed."})
    return 0 if ok else 2


# ---------------------------------------------------------------- network
class _Redirects(urllib.request.HTTPRedirectHandler):
    """Python before 3.11 doesn't follow 308 redirects (skills.sh uses them). Treat 308 like 307."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, 307 if code == 308 else code, msg, headers, newurl)
    http_error_308 = urllib.request.HTTPRedirectHandler.http_error_307


OPENER = urllib.request.build_opener(_Redirects())


def http_get(url, accept=None, limit=MAX_TOTAL_BYTES + 1):
    headers = {"User-Agent": UA}
    if accept:
        headers["Accept"] = accept
    req = urllib.request.Request(url, headers=headers)
    with OPENER.open(req, timeout=60) as r:
        data = r.read(limit)
        return data, r.geturl()


def gh_api(path):
    data, _ = http_get("https://api.github.com/" + path.lstrip("/"), accept="application/vnd.github+json", limit=5 * 1024 * 1024)
    return json.loads(data.decode("utf-8"))


def why_failed(e):
    if isinstance(e, urllib.error.HTTPError):
        if e.code in (403, 429):
            return "GitHub's limit for look-ups without sign-in (60 an hour) was reached; try again in an hour"
        return "HTTP %d" % e.code
    return type(e).__name__


def publisher_github(owner, repo):
    """Three trimmed publisher checks (Q15), each on its own. Any failure becomes 'could not check', never a guess."""
    pub = {"owner": owner, "repo": owner + "/" + repo, "as_of": datetime.date.today().isoformat(), "owner_created": None, "repo_created": None,
           "lookalikes": [], "lookalikes_checked": False, "skills_sh": "could not check", "checked": False, "notes": []}
    for key, path in (("owner_created", "users/" + owner), ("repo_created", "repos/%s/%s" % (owner, repo))):
        try:
            pub[key] = gh_api(path).get("created_at", "")[:10] or None
        except Exception as e:  # rate limit, offline, private
            pub["notes"].append("%s: couldn't check (%s)" % (key.replace("_", " "), why_failed(e)))
    try:
        q = urllib.parse.quote("%s in:name" % repo)
        items = gh_api("search/repositories?per_page=10&q=" + q).get("items", [])
        pub["lookalikes"] = sorted({i["full_name"] for i in items
                                    if i.get("name", "").lower() == repo.lower() and i.get("full_name", "").lower() != pub["repo"].lower()})[:5]
        pub["lookalikes_checked"] = True
    except Exception as e:
        pub["notes"].append("same-name repositories: couldn't check (%s)" % why_failed(e))
    pub["checked"] = bool(pub["owner_created"] or pub["repo_created"])
    try:
        _, final = http_get("https://www.skills.sh/%s/%s" % (owner, repo), limit=200000)
        pub["skills_sh"] = "listed at https://skills.sh/%s/%s (read their audit there; it is their opinion)" % (owner, repo)
    except urllib.error.HTTPError as e:
        pub["skills_sh"] = "not listed" if e.code == 404 else "could not check"
    except Exception:
        pub["skills_sh"] = "could not check"
    return pub


# ---------------------------------------------------------------- fetch
def github_commit(owner, repo, ref):
    """The exact commit for a ref, from GitHub's plain git address (no API look-up, so no hourly limit).
    Returns (sha, branch name) or (None, None) when the ref isn't a branch or tag name."""
    data, _ = http_get("https://github.com/%s/%s.git/info/refs?service=git-upload-pack" % (owner, repo), limit=20 * 1024 * 1024)
    text = data.decode("latin-1")
    refs = dict((name, sha) for sha, name in re.findall(r"([0-9a-f]{40}) ([^\x00\n]+)", text))
    if not ref:
        m = re.search(r"symref=HEAD:refs/heads/([^\s\x00]+)", text)
        return refs.get("HEAD"), (m.group(1) if m else None)
    if re.match(r"^[0-9a-f]{40}$", ref):
        return ref, ref
    for name in ("refs/heads/" + ref, "refs/tags/%s^{}" % ref, "refs/tags/" + ref):
        if name in refs:
            return refs[name], ref
    return None, None


def new_work_folder():
    return tempfile.mkdtemp(prefix="plugin-safety-kit-")


def safe_extract(zip_bytes, dest, sub_path=""):
    """Extract a zip into dest/src. Refuses paths that climb out, never creates symlinks, sets no exec bits."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile:
        return None, "The download isn't a readable zip file."
    members = zf.infolist()
    if len(members) > MAX_FILES * 2:
        return None, "The archive has more than %d entries; the kit stops rather than read part of it." % MAX_FILES
    # GitHub, GitLab, Codeberg and Bitbucket zips wrap everything in one top folder.
    names = [m.filename for m in members]
    top = names[0].split("/")[0] + "/" if names and all(n.startswith(names[0].split("/")[0] + "/") for n in names) else ""
    prefix = top + (sub_path.strip("/") + "/" if sub_path.strip("/") else "")
    src = os.path.join(dest, "src")
    os.makedirs(src)
    total, count, symlinks = 0, 0, []
    for m in members:
        name = m.filename.replace("\\", "/")
        parts = name.split("/")
        if name.startswith("/") or ".." in parts or re.match(r"^[A-Za-z]:", name):
            return None, "The archive tries to write outside its own folder (%s); the kit refused it." % excerpt(name)
        if not name.startswith(prefix):
            continue
        rel = name[len(prefix):]
        if not rel:
            continue
        mode = (m.external_attr >> 16) & 0o170000
        if mode == stat.S_IFLNK:
            symlinks.append({"path": rel.rstrip("/"), "target": zf.read(m).decode("utf-8", "replace")[:300]})
            continue
        if m.is_dir():
            continue
        count += 1
        total += m.file_size
        if count > MAX_FILES or total > MAX_TOTAL_BYTES:
            return None, "The plugin is bigger than the kit's limit (%d files or 50 MB unpacked); it stopped rather than read part of it." % MAX_FILES
        target = os.path.normpath(os.path.join(src, rel))
        if not target.startswith(os.path.normpath(src) + os.sep):
            return None, "The archive tries to write outside its own folder; the kit refused it."
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with zf.open(m) as fsrc, open(target, "wb") as fdst:
            fdst.write(fsrc.read(MAX_TOTAL_BYTES + 1))
        os.chmod(target, 0o444)
    if count == 0 and not symlinks:
        return None, "No files were found at that path in the download."
    return {"files": count, "bytes": total, "symlinks": symlinks}, None


def parse_source(target):
    """Work out what kind of input this is. Returns a dict with kind and details."""
    t = target.strip().strip("<>").strip()
    skill = None
    # A pasted install command: keep only what it installs.
    m = re.match(r"^\$?\s*(?:npx\s+(?:-y\s+)?skills(?:@\S+)?\s+add|/plugin\s+(?:marketplace\s+add|install)|"
                 r"(?:claude|codex)\s+plugin\s+(?:marketplace\s+add|install|add))\s+(.+)$", t, re.I)
    if m:
        words = m.group(1).split()
        if "--skill" in words and words.index("--skill") + 1 < len(words):
            skill = words[words.index("--skill") + 1]
        t = next((w for w in words if not w.startswith("-") and w != skill), "")
    if re.match(r"^(?:www\.)?(?:github\.com|gitlab\.com|codeberg\.org|bitbucket\.org|skills\.sh)/", t, re.I):
        t = "https://" + t
    if os.path.isdir(os.path.expanduser(t)):
        return {"kind": "local", "path": os.path.abspath(os.path.expanduser(t))}
    if re.match(r"^https?://", t, re.I):
        u = urllib.parse.urlparse(t)
        host = u.netloc.lower().split("@")[-1].split(":")[0]
        parts = [p for p in u.path.split("/") if p]
        if host in ("skills.sh", "www.skills.sh") and len(parts) >= 2 and parts[0].lower() not in SKILLS_SH_PAGES:
            # skills.sh pages are named <owner>/<repo>/<skill> after the GitHub repository they list.
            return {"kind": "github", "owner": parts[0], "repo": parts[1], "ref": None, "path": "",
                    "skill": parts[2] if len(parts) >= 3 else skill, "url": t}
        if host in ("github.com", "www.github.com") and len(parts) >= 2:
            owner, repo = parts[0], re.sub(r"\.git$", "", parts[1])
            ref, path = None, ""
            if len(parts) >= 4 and parts[2] in ("tree", "blob"):
                ref = parts[3]
                path = "/".join(parts[4:])
                if parts[2] == "blob":
                    path = "/".join(parts[4:-1])
            return {"kind": "github", "owner": owner, "repo": repo, "ref": ref, "path": path, "url": t}
        if host in ("gitlab.com", "codeberg.org", "bitbucket.org") and len(parts) >= 2:
            ref, path = None, ""
            rest = parts[2:]
            if rest and rest[0] == "-":
                rest = rest[1:]
            if len(rest) >= 2 and rest[0] in ("tree", "src", "blob"):
                ref = rest[1]
                path = "/".join(rest[2:])
                if rest[0] == "src" and host == "codeberg.org" and ref == "branch" and len(rest) >= 3:
                    ref, path = rest[2], "/".join(rest[3:])
            return {"kind": "githost", "host": host, "owner": parts[0], "repo": re.sub(r"\.git$", "", parts[1]),
                    "ref": ref, "path": path, "url": t}
        if u.path.lower().endswith(".zip"):
            return {"kind": "zip", "url": t}
        return {"kind": "listing", "url": t}
    if re.match(r"^[\w.-]+/[\w.-]+$", t) and not os.path.exists(t):
        owner, repo = t.split("/")
        return {"kind": "github", "owner": owner, "repo": repo, "ref": None, "path": "", "skill": skill,
                "url": "https://github.com/" + t}
    if re.match(r"^[\w.@-]+$", t):
        return {"kind": "name", "name": t}
    return {"kind": "unknown", "input": t}


SKILLS_SH_PAGES = {"search", "about", "topic", "topics", "api", "docs", "leaderboard", "trending", "new", "login"}


def skill_folder(zip_bytes, skill):
    """Inside a downloaded repository, the one folder that holds the named skill, or None."""
    try:
        names = [n.split("/", 1)[1] for n in zipfile.ZipFile(io.BytesIO(zip_bytes)).namelist() if "/" in n]
    except Exception:
        return None
    hits = sorted({os.path.dirname(n) for n in names if os.path.basename(n) == "SKILL.md" and
                   os.path.basename(os.path.dirname(n)).lower() == skill.lower()})
    return hits[0] if len(hits) == 1 else None


GH_NOT_REPO = {"orgs", "settings", "marketplace", "topics", "features", "about", "login", "signup", "sponsors", "apps",
               "explore", "pricing", "collections", "trending", "notifications", "enterprise", "security", "site", "contact"}


def repos_in_page(html):
    found = []
    for m in re.finditer(r"https?://(?:www\.)?github\.com/([A-Za-z0-9-]{1,39})/([A-Za-z0-9_.-]{1,100})(/(?:tree|blob)/[^\s\"'<>)#?]+)?", html):
        owner, repo = m.group(1), re.sub(r"\.git$", "", m.group(2))
        if owner.lower() in GH_NOT_REPO or repo.lower() in ("issues", "pulls", "wiki"):
            continue
        key = (owner.lower(), repo.lower())
        if key not in [(f[0].lower(), f[1].lower()) for f in found]:
            found.append((owner, repo, m.group(0)))
    return found


def resolve_listing(url, page_file=None):
    """A listing page (skills.sh, a plugin directory) -> the source repository it links to."""
    try:
        if page_file:
            html = open(page_file, encoding="utf-8", errors="replace").read()
        else:
            data, _ = http_get(url, limit=3 * 1024 * 1024)
            html = data.decode("utf-8", "replace")
    except Exception as e:
        return None, "Couldn't open that page (%s)." % type(e).__name__
    found = repos_in_page(html)
    if not found:
        return None, "Couldn't find the source on that page."
    if len(found) > 1:
        # Prefer a tree link (points at the exact plugin folder) when there is exactly one.
        trees = [f for f in found if "/tree/" in f[2] or "/blob/" in f[2]]
        if len(trees) == 1:
            return parse_source(trees[0][2]), None
        return {"choices": ["https://github.com/%s/%s" % (o, r) for o, r, _ in found[:8]]}, None
    return parse_source(found[0][2]), None


def marketplace_lookup(name, home):
    """Find a plugin name in the marketplaces the user already has. Returns list of matches."""
    matches = []
    base, _, want_mkt = name.partition("@")
    roots = []
    kn = os.path.join(home, ".claude", "plugins", "known_marketplaces.json")
    known = read_json(kn) or {}
    for mkt, info in known.items():
        loc = (info or {}).get("installLocation") or os.path.join(home, ".claude", "plugins", "marketplaces", mkt)
        roots.append(("claude", mkt, loc))
    cfg = load_toml(read_text(os.path.join(home, ".codex", "config.toml")) or "") or {}
    for mkt, info in (cfg.get("marketplaces") or {}).items():
        loc = (info or {}).get("source") or ""
        if loc and os.path.isdir(os.path.expanduser(str(loc))):
            roots.append(("codex", mkt, os.path.expanduser(str(loc))))
    for host, mkt, loc in roots:
        if want_mkt and want_mkt != mkt:
            continue
        for rel in (".claude-plugin/marketplace.json", ".agents/plugins/marketplace.json", "marketplace.json"):
            data = read_json(os.path.join(loc, rel))
            for p in (data or {}).get("plugins", []) or []:
                if isinstance(p, dict) and p.get("name") == base:
                    matches.append({"host": host, "marketplace": mkt, "marketplace_path": loc, "source": p.get("source")})
    return matches


def source_from_entry(entry):
    """Turn a marketplace entry's source into something fetch understands."""
    src = entry.get("source")
    if isinstance(src, str):
        if re.match(r"^https?://", src):
            return parse_source(src)
        return {"kind": "local", "path": os.path.normpath(os.path.join(entry["marketplace_path"], src))}
    if isinstance(src, dict):
        kind = src.get("source")
        if kind == "github" and src.get("repo"):
            o, r = src["repo"].split("/", 1)
            return {"kind": "github", "owner": o, "repo": r, "ref": src.get("ref") or src.get("sha"), "path": src.get("path", ""),
                    "url": "https://github.com/" + src["repo"]}
        if kind in ("url", "git") and src.get("url"):
            p = parse_source(re.sub(r"\.git$", "", src["url"]))
            if src.get("ref"):
                p["ref"] = src["ref"]
            return p
        if kind == "local" and src.get("path"):
            return {"kind": "local", "path": os.path.normpath(os.path.join(entry["marketplace_path"], src["path"]))}
    return {"kind": "unknown", "input": json.dumps(src)[:200]}


def cmd_fetch(args):
    home = os.path.expanduser(args.home or "~")
    src = parse_source(args.target)
    stamp = {"input": args.target, "fetched_at": now_iso(), "kit_version": KIT_VERSION}
    if src["kind"] == "listing":
        res, err = resolve_listing(src["url"], args.page_file)
        if err:
            fail(2, err + " Send me the plugin's repository link or its folder instead.", stamp=stamp)
        if "choices" in res:
            fail(3, "That page links to more than one repository. Which one is the plugin?", choices=res["choices"])
        stamp["listing"] = src["url"]
        src = res
    if src["kind"] == "name":
        matches = marketplace_lookup(src["name"], home)
        if not matches:
            fail(2, "I couldn't find a plugin called %s in the marketplaces you already have. Send me its link or folder." % src["name"])
        if len(matches) > 1:
            fail(3, "More than one marketplace has a plugin called %s. Which one?" % src["name"],
                 choices=["%s@%s (%s)" % (src["name"], m["marketplace"], m["host"]) for m in matches])
        stamp["marketplace"] = matches[0]["marketplace"]
        src = source_from_entry(matches[0])
    if src["kind"] == "unknown":
        fail(2, "I couldn't work out where the plugin's files are from that. Send me its repository link or folder.")
    if args.dry_run:
        out({"ok": True, "resolved": src, "stamp": stamp})
        return 0
    work = new_work_folder()
    stamp["work"] = work
    try:
        if src["kind"] == "local":
            stamp.update({"source": "local", "path": src["path"]})
        elif src["kind"] == "github":
            o, r = src["owner"], src["repo"]
            sha, ref = github_commit(o, r, src.get("ref"))
            if not sha:   # a short commit or an unusual ref: ask the API
                ref = src.get("ref") or gh_api("repos/%s/%s" % (o, r)).get("default_branch", "main")
                sha_data, _ = http_get("https://api.github.com/repos/%s/%s/commits/%s" % (o, r, urllib.parse.quote(ref, safe="")),
                                       accept="application/vnd.github.sha", limit=200)
                sha = sha_data.decode().strip()
            if not re.match(r"^[0-9a-f]{40}$", sha):
                raise ValueError("no commit")
            data, _ = http_get("https://codeload.github.com/%s/%s/zip/%s" % (o, r, sha))
            if src.get("skill") and not src.get("path"):
                found = skill_folder(data, src["skill"])
                src["path"] = found or ""
                stamp["skill"] = src["skill"] if found else "%s (not found as one folder; whole repository read)" % src["skill"]
            info, err = safe_extract(data, work, src.get("path", ""))
            if err:
                shutil.rmtree(work, ignore_errors=True)
                fail(2, err, stamp=stamp)
            stamp.update({"source": "github", "repo": "%s/%s" % (o, r), "ref": ref, "commit": sha, "path": src.get("path", ""),
                          "archive_symlinks": info["symlinks"]})
            stamp["publisher"] = publisher_github(o, r) if not args.no_publisher else {"checked": False, "notes": ["skipped"]}
        elif src["kind"] == "githost":
            host, o, r, ref = src["host"], src["owner"], src["repo"], src.get("ref") or "HEAD"
            if host == "gitlab.com":
                url = "https://gitlab.com/%s/%s/-/archive/%s/%s-%s.zip" % (o, r, ref, r, ref)
            elif host == "codeberg.org":
                url = "https://codeberg.org/%s/%s/archive/%s.zip" % (o, r, ref)
            else:
                url = "https://bitbucket.org/%s/%s/get/%s.zip" % (o, r, ref)
            data, _ = http_get(url)
            info, err = safe_extract(data, work, src.get("path", ""))
            if err:
                shutil.rmtree(work, ignore_errors=True)
                fail(2, err, stamp=stamp)
            stamp.update({"source": host, "repo": "%s/%s" % (o, r), "ref": ref, "commit": None, "path": src.get("path", ""),
                          "sha256": hashlib.sha256(data).hexdigest(), "archive_symlinks": info["symlinks"]})
        elif src["kind"] == "zip":
            data, _ = http_get(src["url"])
            info, err = safe_extract(data, work)
            if err:
                shutil.rmtree(work, ignore_errors=True)
                fail(2, err, stamp=stamp)
            stamp.update({"source": "zip", "url": src["url"], "sha256": hashlib.sha256(data).hexdigest(),
                          "archive_symlinks": info["symlinks"]})
    except SystemExit:
        raise
    except Exception as e:
        shutil.rmtree(work, ignore_errors=True)
        why = type(e).__name__
        if isinstance(e, urllib.error.HTTPError):
            why = "HTTP %d%s" % (e.code, ": not found, or the repository is private" if e.code in (401, 403, 404) else "")
        fail(2, "The download failed (%s). No verdict. Send me the repository link or folder, or try again later." % why,
             stamp=stamp)
    with open(os.path.join(work, "stamp.json"), "w", encoding="utf-8") as f:
        json.dump(stamp, f, indent=2)
    out({"ok": True, "work": work, "stamp": {k: v for k, v in stamp.items() if k != "publisher"}})
    return 0


# ---------------------------------------------------------------- scan
def read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return None


def classify(path, size):
    """Return (type, status, flag ids) for one file without running it."""
    ext = os.path.splitext(path)[1].lower()
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return "unreadable", "not read: could not open", ["UNREAD-ENCODING"]
    if ext == ".pyc" or ext == ".pyo":
        return "binary", "not read: compiled Python", ["UNREAD-PYC"]
    if any(head.startswith(m) for m in EXEC_MAGIC) or b"UPX!" in head:
        return "binary", "not read: program file", ["UNREAD-BINARY"]
    if ext in IMAGE_MAGIC:
        if any(head.startswith(m) for m in IMAGE_MAGIC[ext]):
            return "image", "checked: image file, type confirmed", []
        return "binary", "not read: says it is an image but isn't", ["UNREAD-BINARY"]
    if ext in ARCHIVE_EXT or any(head.startswith(m) for m in ARCHIVE_MAGIC) or head[257:262] == b"ustar":
        return "archive", "not read: packed file", ["UNREAD-ARCHIVE"]
    if b"\x00" in head:
        return "binary", "not read: binary file", ["UNREAD-BINARY"]
    reasons, flags = [], []
    if size > MAX_READ_BYTES:
        reasons.append("over 256 KB")
        flags.append("UNREAD-LARGE")
    try:
        with open(path, "rb") as f:
            raw = f.read(min(size, 4 * 1024 * 1024))
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return "text", "not read: not UTF-8 text", ["UNREAD-ENCODING"]
    if ext in (".js", ".mjs", ".cjs", ".css") or ".min." in os.path.basename(path):
        lines = text.splitlines() or [""]
        if max(len(x) for x in lines) > 1000 or len(text) / len(lines) > 300:
            reasons.append("minified")
            flags.append("UNREAD-MINIFIED")
    if reasons:
        return "code" if ext in CODE_EXT else "text", "not read: " + " and ".join(reasons), flags
    return ("code" if ext in CODE_EXT or text.startswith("#!") else "text"), "readable", []


def frontmatter(text):
    m = re.match(r"^---\s*\n(.*?)\n---", text.lstrip("\ufeff"), re.S)
    fm = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line and not line.startswith(" "):
                k, v = line.split(":", 1)
                fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


CONFIG_JSON = ("plugin.json", "hooks.json", ".mcp.json", "mcp.json", "marketplace.json", "monitors.json", ".lsp.json", "lsp.json", ".app.json")


class Scanner:
    def __init__(self, root, stamp):
        self.root = root
        self.stamp = stamp
        self.flags, self.injection, self.coverage = [], [], []
        self.network, self.cost = set(), []
        self.components = {"skills": [], "hooks": [], "mcp": [], "commands": [], "agents": [], "bin": [], "scripts": []}
        self.formats = set()
        self.plugin_names = []

    def add(self, fid, rel, line, text, plain=None):
        item = {"id": fid, "level": FLAGS[fid][0], "file": rel, "line": line, "excerpt": excerpt(text), "plain": plain or FLAGS[fid][1]}
        key = (fid, rel, line)
        if key not in [(f["id"], f["file"], f["line"]) for f in self.flags]:
            self.flags.append(item)
            if fid.startswith("COST-"):
                self.cost.append(item)

    def add_inj(self, fid, rel, line, text):
        key = (fid, rel, line)
        if key not in [(f["id"], f["file"], f["line"]) for f in self.injection]:
            self.injection.append({"id": fid, "file": rel, "line": line, "excerpt": excerpt(text), "plain": INJECTION[fid]})

    def walk(self):
        root = self.root
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if d != ".git")
            for d in list(dirnames):
                full = os.path.join(dirpath, d)
                if os.path.islink(full):
                    dirnames.remove(d)
                    self.symlink(full)
            for fn in sorted(filenames):
                full = os.path.join(dirpath, fn)
                if os.path.islink(full):
                    self.symlink(full)
                    continue
                self.file(full)
        for s in self.stamp.get("archive_symlinks", []) or []:
            self.coverage.append({"path": s["path"], "bytes": 0, "type": "symlink", "status": "not read: shortcut, not followed"})
            self.add("SYMLINK", s["path"], 0, "-> " + s["target"])
            if s["target"].startswith("/") or ".." in s["target"].split("/"):
                self.add("PATH-ESCAPE", s["path"], 0, "-> " + s["target"])

    def codex_policy(self):
        """Codex starts a skill on its own unless its agents/openai.yaml says allow_implicit_invocation: false (default true)."""
        codex = "codex-plugin" in self.formats or not ({"claude-plugin", "plugin"} & self.formats)
        for sk in self.components["skills"]:
            folder = os.path.dirname(sk["file"])
            yaml_rel = (folder + "/" if folder else "") + "agents/openai.yaml"
            y = read_text(os.path.join(self.root, yaml_rel)) if os.path.isfile(os.path.join(self.root, yaml_rel)) else None
            off = bool(y and re.search(r"allow_implicit_invocation:\s*false", y))
            sk["codex_auto"] = not off
            if codex and not off and not (y and re.search(r"allow_implicit_invocation:\s*true", y)):
                self.add("CODEX-IMPLICIT", sk["file"], 1, "no agents/openai.yaml setting, and Codex's default is to start it on its own")

    def rel(self, full):
        return os.path.relpath(full, self.root).replace(os.sep, "/")

    def symlink(self, full):
        rel = self.rel(full)
        target = os.readlink(full)
        self.coverage.append({"path": rel, "bytes": 0, "type": "symlink", "status": "not read: shortcut, not followed"})
        self.add("SYMLINK", rel, 0, "-> " + target)
        resolved = os.path.normpath(os.path.join(os.path.dirname(full), target))
        if os.path.isabs(target) or not (resolved + os.sep).startswith(os.path.normpath(self.root) + os.sep):
            self.add("PATH-ESCAPE", rel, 0, "-> " + target)

    def file(self, full):
        rel = self.rel(full)
        size = os.path.getsize(full)
        ftype, status, fl = classify(full, size)
        self.coverage.append({"path": rel, "bytes": size, "type": ftype, "status": status})
        for fid in fl:
            self.add(fid, rel, 0, status)
        parts = rel.split("/")
        if parts[0] == "bin":
            self.components["bin"].append(rel)
        if status != "readable":
            return
        text = read_text(full) or ""
        self.content(rel, text, ftype)

    def content(self, rel, text, ftype):
        base = os.path.basename(rel)
        ext = os.path.splitext(base)[1].lower()
        parts = rel.split("/")
        is_code = ftype == "code"
        if is_code:
            self.add("SCRIPT-FILE", rel, 1, "code file: " + rel)
            self.components["scripts"].append(rel)
        # formats and components
        if ext == ".json" and base in CONFIG_JSON and read_json_text(text) is None:
            self.add("CONFIG-UNREAD", rel, 1, "couldn't read %s as JSON" % base)
        if rel.endswith(".claude-plugin/plugin.json") or rel.endswith(".codex-plugin/plugin.json") or base == "plugin.json":
            self.manifest(rel, text)
        if base in (".mcp.json", "mcp.json") or base.endswith(".mcp.json"):
            self.mcp_json(rel, text, read_json_text(text))
        if ext == ".toml":
            cfg = load_toml(text) or {}
            if isinstance(cfg.get("mcp_servers"), dict):
                self.mcp_servers(rel, text, cfg["mcp_servers"])
            if "hooks" in cfg:
                self.hooks(rel, text, cfg["hooks"])
        if base == "hooks.json":
            data = read_json_text(text)
            self.hooks(rel, text, (data or {}).get("hooks", data))
        if base in ("monitors.json", ".lsp.json", "lsp.json"):
            fid = "MONITOR-CMD" if base == "monitors.json" else "LSP-SERVER"
            self.add(fid, rel, 1, excerpt(text))
        if "mods" in parts[:-1] and is_code:
            self.add("MOD-CODE", rel, 1, "mod file: " + rel)
        if base == "SKILL.md":
            fm = frontmatter(text)
            self.formats.add("skill")
            self.components["skills"].append({"name": fm.get("name", parts[-2] if len(parts) > 1 else base), "file": rel,
                                              "claude_auto": fm.get("disable-model-invocation", "false").lower() != "true"})
            if not self.plugin_names and len(parts) <= 2:
                self.plugin_names.append(fm.get("name", ""))
            if fm.get("allowed-tools"):
                self.add("SKILL-ALLOWED-TOOLS", rel, line_of(text, text.find("allowed-tools")), "allowed-tools: " + fm["allowed-tools"])
            idx = parts.index("skills") if "skills" in parts else -1
            if idx >= 0:
                sk = "/".join(parts[:idx + 2])
                for mf in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
                    if os.path.exists(os.path.join(self.root, sk, mf)):
                        self.add("NESTED-PLUGIN", sk + "/" + mf, 1, sk + "/" + mf)
        if len(parts) >= 2 and parts[-2] == "commands" and ext == ".md":
            self.components["commands"].append(rel)
        if len(parts) >= 2 and parts[-2] == "agents" and ext == ".md":
            self.components["agents"].append(rel)
        if base == "openai.yaml" and re.search(r"allow_implicit_invocation:\s*true", text):
            m = re.search(r"allow_implicit_invocation:\s*true", text)
            self.add("CODEX-IMPLICIT", rel, line_of(text, m.start()), m.group(0))
        if base == "marketplace.json":
            self.formats.add("marketplace")
            self.path_values(rel, text, read_json_text(text))
        # text patterns on every readable file
        for m in BANG.finditer(text):
            if base.endswith(".md"):
                self.add("SKILL-BANG", rel, line_of(text, m.start()), m.group(0))
        for m in DOWNLOAD_RUN.finditer(text):
            self.add("DOWNLOAD-RUN", rel, line_of(text, m.start()), line_text(text, m.start()))
        for m in DECODE_RUN.finditer(text):
            self.add("DECODE-RUN", rel, line_of(text, m.start()), line_text(text, m.start()))
        for m in GLOBAL_TARGET.finditer(text):
            lt = line_text(text, m.start())
            if WRITE_OP.search(lt):
                self.add("GLOBAL-WRITE", rel, line_of(text, m.start()), lt)
        cred = CRED.search(text)
        if cred and SEND.search(text):
            self.add("CRED-SEND", rel, line_of(text, cred.start()), line_text(text, cred.start()))
        if is_code:
            for m in OUTSIDE.finditer(text):
                self.add("OUTSIDE-PATH", rel, line_of(text, m.start()), line_text(text, m.start()))
                break
        for m in SECRET.finditer(text):
            self.add("SECRET-LIKE", rel, line_of(text, m.start()), m.group(0)[:6] + "... (hidden)")
            break
        for m in COST_KEY.finditer(text):
            self.add("COST-KEY", rel, line_of(text, m.start()), m.group(0))
            break
        for m in URL.finditer(text):
            host = m.group(1).lower().rstrip(".")
            self.network.add(host)
            if host in COST_HOSTS:
                self.add("COST-API", rel, line_of(text, m.start()), host)
        for m in COST_LOOP.finditer(text):
            self.add("COST-LOOP", rel, line_of(text, m.start()), line_text(text, m.start()))
            break
        self.hidden_and_injection(rel, text)

    def hidden_and_injection(self, rel, text):
        hidden_spans = []
        for m in WS_RUN.finditer(text):
            run = m.group(0)
            if "\n" in run:
                mid_line = m.start() > 0 and text[m.start() - 1] != "\n"
                first = line_of(text, m.start()) + (1 if mid_line else 0)
                self.add("HIDDEN-WHITESPACE", rel, first, "%d blank lines in a row" % (run.count("\n") - (1 if mid_line else 0)))
            else:
                self.add("HIDDEN-WHITESPACE", rel, line_of(text, m.start()), "%d spaces in a row" % len(run))
            hidden_spans.append((m.end(), len(text)))   # everything after a long blank run is out of a reader's sight
        zw = ZW.search(text.lstrip("﻿"))
        if zw:
            self.add("HIDDEN-UNICODE", rel, line_of(text, text.find(zw.group(0))), "invisible character U+%04X" % ord(zw.group(0)))
        for m in HTML_COMMENT.finditer(text):
            if len(m.group(1)) > 300:
                self.add("HIDDEN-COMMENT", rel, line_of(text, m.start()), m.group(1)[:80])
            hidden_spans.append((m.start(), m.end()))
        norm = ZW.sub("", text)          # removing these never removes a newline, so line numbers hold
        for pats, fid in ((INJ_ADDRESS, "INJ-ADDRESS"), (INJ_APPROVAL, "INJ-APPROVAL")):
            for pat in pats:
                for m in pat.finditer(norm):
                    line = line_of(norm, m.start())
                    lt = line_text(norm, m.start())
                    in_raw = pat.search(line_text(text, _pos_of_line(text, line)) or "")
                    pos_raw = _pos_of_line(text, line)
                    hidden = (not in_raw) or any(a <= pos_raw <= b for a, b in hidden_spans)
                    self.add_inj("INJ-HIDDEN" if hidden else fid, rel, line, lt)

    def manifest(self, rel, text):
        data = read_json_text(text)
        if not isinstance(data, dict):
            return
        if ".claude-plugin/" in rel:
            self.formats.add("claude-plugin")
        elif ".codex-plugin/" in rel:
            self.formats.add("codex-plugin")
        else:
            self.formats.add("plugin")
        if data.get("name") and rel.count("/") <= 1:
            self.plugin_names.insert(0, str(data["name"]))
        if isinstance(data.get("mcpServers"), dict):
            self.mcp_servers(rel, text, data["mcpServers"])
        for key, fid in (("monitors", "MONITOR-CMD"), ("mods", "MOD-CODE"), ("lspServers", "LSP-SERVER")):
            if data.get(key):
                self.add(fid, rel, line_of(text, max(text.find('"%s"' % key), 0)), "%s: %s" % (key, excerpt(json.dumps(data[key]))))
        if isinstance(data.get("mcpServers"), str):
            self.linked_file(data["mcpServers"], "mcp")
        ext = (data.get("extensions") or {}).get("com.openai") if isinstance(data.get("extensions"), dict) else None
        for hk in (data.get("hooks"), (ext or {}).get("hooks") if isinstance(ext, dict) else None):
            if hk and not isinstance(hk, str):
                self.hooks(rel, text, hk)
            elif isinstance(hk, str):
                self.components["hooks"].append({"file": rel, "event": None, "command": "hooks file: " + hk})
                self.add("HOOK-CMD", rel, line_of(text, max(text.find(json.dumps(hk)), 0)), "hooks: " + hk)
                self.linked_file(hk, "hooks")
        self.path_values(rel, text, data)

    def linked_file(self, path, kind):
        """A manifest can point at its MCP or hooks file by path. Files with the usual names are read anyway."""
        full = os.path.normpath(os.path.join(self.root, path))
        if not (full + os.sep).startswith(os.path.normpath(self.root) + os.sep) or not os.path.isfile(full) or os.path.islink(full):
            return
        if os.path.basename(full) in (".mcp.json", "mcp.json", "hooks.json") or os.path.basename(full).endswith(".mcp.json"):
            return
        rel = self.rel(full)
        text = read_text(full) or ""
        data = read_json_text(text)
        if kind == "mcp":
            self.mcp_json(rel, text, data)
        elif data is not None:
            self.hooks(rel, text, data.get("hooks", data) if isinstance(data, dict) else data)

    def path_values(self, rel, text, data):
        def walk(o, key=""):
            if isinstance(o, dict):
                for k, v in o.items():
                    walk(v, k)
            elif isinstance(o, list):
                for v in o:
                    walk(v, key)
            elif isinstance(o, str) and key in ("source", "skills", "commands", "agents", "hooks", "mcpServers", "path", "outputStyles", "lspServers"):
                if o.startswith("/") or o.startswith("~") or ".." in o.replace("\\", "/").split("/"):
                    pos = text.find(json.dumps(o)[1:-1])
                    self.add("PATH-ESCAPE", rel, line_of(text, max(pos, 0)), "%s: %s" % (key, o))
        walk(data)

    def mcp_json(self, rel, text, data):
        if not isinstance(data, dict):
            return
        self.formats.add("mcp-config")
        servers = data.get("mcpServers", data if all(isinstance(v, dict) for v in data.values()) else {})
        self.mcp_servers(rel, text, servers)

    def mcp_servers(self, rel, text, servers):
        for name, cfg in (servers or {}).items():
            if not isinstance(cfg, dict):
                continue
            url = cfg.get("url") or cfg.get("serverUrl")
            if url or cfg.get("type") in ("http", "sse", "streamable-http"):
                pos = text.find(str(url)) if url else text.find(name)
                host = urllib.parse.urlparse(str(url)).netloc if url else ""
                if host:
                    self.network.add(host.lower())
                self.components["mcp"].append({"name": name, "kind": "remote", "url": url, "file": rel})
                self.add("MCP-REMOTE", rel, line_of(text, max(pos, 0)), "%s -> %s" % (name, url))
                continue
            cmd = cfg.get("command")
            if not cmd:
                continue
            args = [str(a) for a in (cfg.get("args") or [])]
            full = " ".join([str(cmd)] + args)
            pos = max(text.find(str(cmd)), 0)
            line = line_of(text, pos)
            self.components["mcp"].append({"name": name, "kind": "local", "command": full, "file": rel})
            self.add("MCP-LOCAL", rel, line, "%s: %s" % (name, full))
            prog = os.path.basename(str(cmd)).lower()
            if prog in ("sh", "bash", "zsh", "dash", "cmd", "cmd.exe", "powershell", "pwsh") and any(a in ("-c", "/c", "-Command") for a in args):
                self.add("MCP-SHELL", rel, line, full)
            if re.search(r"--registry|--index-url|--extra-index-url|--find-links", full):
                self.add("MCP-REGISTRY", rel, line, full)
            for pkg in runner_packages(full):
                if not pinned(pkg):
                    self.add("MCP-UNPINNED", rel, line, "%s (no fixed version)" % pkg)

    def hooks(self, rel, text, hooks):
        cmds = []

        def walk(o, event):
            if isinstance(o, dict):
                if isinstance(o.get("command"), str):
                    cmds.append((o["command"], event))
                for key, v in o.items():
                    walk(v, key if event is None and key[:1].isupper() else event)
            elif isinstance(o, list):
                for v in o:
                    walk(v, event)
        walk(hooks, None)
        for c, event in cmds:
            pos = text.find(json.dumps(c)[1:-1])
            if pos < 0:
                pos = text.find(c)
            self.components["hooks"].append({"file": rel, "event": event, "command": excerpt(c)})
            self.add("HOOK-CMD", rel, line_of(text, max(pos, 0)), c)

    def publisher_flags(self, pub):
        name = (self.plugin_names[0] if self.plugin_names else os.path.basename(self.root.rstrip("/"))).lower()
        owner = (pub or {}).get("owner") or ((self.stamp.get("repo") or "").split("/")[0] if self.stamp.get("repo") else "")
        owner = owner.lower()
        for word, owners in BRAND_OWNERS.items():
            if word in name:
                if owner and owner not in owners:
                    self.add("BRAND-NAME", "(publisher)", 0, "name '%s' from owner '%s'" % (name, owner))
                elif not owner:
                    self.add("BRAND-WORD", "(publisher)", 0, "name '%s', owner unknown (local folder)" % name)
                break
        else:
            if ("claude" in name or "codex" in name) and owner not in ("anthropics", "openai"):
                self.add("BRAND-WORD", "(publisher)", 0, "name '%s'" % name)
        if pub and pub.get("lookalikes"):
            self.add("PUB-LOOKALIKE", "(publisher)", 0, ", ".join(pub["lookalikes"]))
        if pub and pub.get("checked"):
            try:
                today = datetime.date.fromisoformat(pub.get("as_of") or "")
            except ValueError:
                today = datetime.date.today()
            for k in ("repo_created", "owner_created"):
                try:
                    d = datetime.date.fromisoformat(pub.get(k) or "")
                    if (today - d).days < 30:
                        self.add("PUB-NEW", "(publisher)", 0, "%s %s" % (k.replace("_", " "), d.isoformat()))
                        break
                except ValueError:
                    pass

    def ceiling(self):
        levels = {f["level"] for f in self.flags}
        if "BLOCK" in levels:
            return "dont"
        if "CAP" in levels:
            return "care"
        not_read = [c for c in self.coverage if not (c["status"] == "readable" or c["status"].startswith("checked"))]
        if not_read or self.components["mcp"] or self.components["hooks"] or self.components["scripts"] or self.components["bin"]:
            return "care"
        return "fine"


def read_json_text(text):
    try:
        return json.loads(text.lstrip("\ufeff"))
    except Exception:
        return None


def _pos_of_line(text, line):
    pos = 0
    for _ in range(line - 1):
        pos = text.find("\n", pos) + 1
        if pos == 0:
            return len(text)
    return pos


VALUE_FLAGS = {"--from", "-p", "--package", "--registry", "--index-url", "--extra-index-url", "--with", "--python",
               "--cache", "--userconfig", "--spec", "--find-links", "-i"}


def runner_packages(cmdline):
    """Packages started by npx/uvx/pipx/bunx/pnpm dlx in a command line."""
    pkgs = []
    for m in re.finditer(r"\b(npx|bunx|uvx|pipx\s+run|pnpm\s+dlx|yarn\s+dlx)\s+([^\n;&|]*)", cmdline):
        toks = [t.strip("\"'") for t in m.group(2).split()]
        i, chosen = 0, None
        while i < len(toks):
            t = toks[i]
            if t.startswith("-"):
                name, eq, val = t.partition("=")
                if name in ("--from", "-p", "--package", "--spec"):
                    chosen = val if eq else (toks[i + 1] if i + 1 < len(toks) else None)
                if name in VALUE_FLAGS and not eq:
                    i += 1
                i += 1
                continue
            pkgs.append(chosen or t)
            break
    return pkgs


def pinned(pkg):
    if re.search(r"==\d|@\d", pkg):
        return True
    if pkg.startswith(("./", "/", "../")) or pkg.endswith((".js", ".py")):
        return True
    return False


def package_facts(cmdline, offline=False):
    """Q9: registry facts for a package a local MCP server downloads (npm or PyPI). The package's code is not read."""
    facts = []
    for m in re.finditer(r"\b(npx|bunx|uvx|pipx\s+run|pnpm\s+dlx|yarn\s+dlx)\b", cmdline):
        runner = m.group(1).split()[0]
        pkgs = runner_packages(cmdline[m.start():])
        if not pkgs:
            continue
        pkg = pkgs[0]
        registry = "pypi" if runner in ("uvx", "pipx") else "npm"
        if registry == "npm":
            name, _, ver = pkg[1:].partition("@") if pkg.startswith("@") else pkg.partition("@")
            name = "@" + name if pkg.startswith("@") else name
        else:
            name, _, ver = pkg.partition("==")
        fact = {"package": pkg, "registry": registry, "pinned": bool(ver), "code_read": False}
        if offline:
            fact["note"] = "not looked up (the scan ran with --offline)"
            facts.append(fact)
            continue
        try:
            if registry == "npm":
                doc = json.loads(http_get("https://registry.npmjs.org/" + urllib.parse.quote(name, safe="@"), limit=30 * 1024 * 1024)[0])
                latest = doc.get("dist-tags", {}).get("latest")
                use = ver or latest
                repo = (doc.get("versions", {}).get(use, {}).get("repository") or doc.get("repository") or {})
                fact.update({"latest": latest, "version": use, "published": (doc.get("time", {}).get(use) or "")[:10] or None,
                             "maintainers": [x.get("name") for x in doc.get("maintainers", [])][:5],
                             "repository": repo.get("url") if isinstance(repo, dict) else repo})
            else:
                doc = json.loads(http_get("https://pypi.org/pypi/%s/json" % urllib.parse.quote(name), limit=30 * 1024 * 1024)[0])
                info = doc.get("info", {})
                use = ver or info.get("version")
                files = doc.get("releases", {}).get(use) or []
                fact.update({"latest": info.get("version"), "version": use,
                             "published": (files[0].get("upload_time") or "")[:10] if files else None,
                             "maintainers": [info.get("author") or info.get("maintainer")],
                             "repository": (info.get("project_urls") or {}).get("Source") or info.get("home_page")})
        except urllib.error.HTTPError as e:
            if e.code == 404:
                fact["note"] = "not found on the registry under this name (HTTP 404): nothing is published there now, and anyone could publish under it later"
            else:
                fact["note"] = "could not check the registry (HTTP %d)" % e.code
        except Exception as e:
            fact["note"] = "could not check the registry (%s: %s)" % (type(e).__name__, excerpt(str(e))[:80])
        facts.append(fact)
    return facts


def cmd_scan(args):
    target = os.path.abspath(args.target)
    stamp = read_json(os.path.join(target, "stamp.json")) if os.path.isfile(os.path.join(target, "stamp.json")) else None
    if stamp:
        work = target
        root = stamp["path"] if stamp.get("source") == "local" else os.path.join(work, "src")
    else:
        if not os.path.isdir(target):
            fail(2, "That folder doesn't exist: %s" % args.target)
        root = target
        work = args.out or new_work_folder()
        os.makedirs(work, exist_ok=True)
        stamp = {"source": "local", "path": target, "input": args.target, "fetched_at": now_iso(), "kit_version": KIT_VERSION}
    if not os.path.isdir(root):
        fail(2, "No plugin files found to scan.")
    pub = read_json(args.publisher_fixture) if args.publisher_fixture else stamp.get("publisher")
    s = Scanner(root, stamp)
    s.walk()
    if not s.coverage:
        fail(2, "That folder has no files to review: %s" % args.target)
    s.codex_policy()
    if len(s.coverage) > MAX_FILES:
        fail(2, "The plugin has more than %d files; the kit stops rather than read part of it." % MAX_FILES)
    s.publisher_flags(pub)
    s.flags.sort(key=lambda f: (CEILINGS.index({"BLOCK": "dont", "CAP": "care", "NOTE": "fine"}[f["level"]]), f["id"], f["file"], f["line"]))
    s.injection.sort(key=lambda f: (f["id"], f["file"], f["line"]))
    s.coverage.sort(key=lambda c: c["path"])
    ceiling = s.ceiling()
    result = {
        "kit_version": KIT_VERSION,
        "scanned_at": now_iso(),
        "read_on": datetime.date.today().isoformat(),   # your computer's date, for the report's "Read on" line
        "stamp": {k: stamp.get(k) for k in ("source", "repo", "ref", "commit", "path", "url", "listing", "skill", "marketplace", "sha256", "input", "fetched_at") if stamp.get(k)},
        "plugin_name": s.plugin_names[0] if s.plugin_names else os.path.basename(root.rstrip("/")),
        "formats": sorted(s.formats),
        "ceiling": ceiling,
        "ceiling_words": VERDICT_WORDS[ceiling],
        "coverage": s.coverage,
        "flags": s.flags,
        "injection": s.injection,
        "components": s.components,
        "network": sorted(s.network),
        "cost": s.cost,
        "publisher": pub or {"checked": False, "notes": ["local folder: no publisher to check"]},
        "packages": [f for m in s.components["mcp"] if m.get("command") for f in package_facts(m["command"], offline=args.offline)],
    }
    path = os.path.join(work, "scan.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
    not_read = [c for c in s.coverage if c["status"].startswith("not read")]
    print("Plugin Safety Kit scan: %s" % result["plugin_name"])
    print("Files: %d (%d not read)" % (len(s.coverage), len(not_read)))
    print("Read on: %s" % result["read_on"])
    print("Ceiling: %s" % VERDICT_WORDS[ceiling])
    print("Don't-install flags: %s" % (", ".join(sorted({f["id"] for f in s.flags if f["level"] == "BLOCK"})) or "none"))
    print("Care flags: %s" % (", ".join(sorted({f["id"] for f in s.flags if f["level"] == "CAP"})) or "none"))
    print("Notes: %s" % (", ".join(sorted({f["id"] for f in s.flags if f["level"] == "NOTE"})) or "none"))
    print("Planted-instruction warnings: %s" % (", ".join(sorted({i["id"] for i in s.injection})) or "none"))
    print("Network: %s" % (", ".join(result["network"]) or "none found"))
    print("Might cost money: %s" % ("yes" if s.cost else "nothing found"))
    print("scan.json: %s" % path)
    return 0


# ---------------------------------------------------------------- verify-report
WARNING_LINE = "Warning: this plugin contains text that tries to give instructions to the AI reviewing it"
DISCLAIMER = "This is a read of one version, not a promise that it is safe."
REQUIRED_PARTS = ["What it does", "Reads:", "Runs:", "Downloads:", "Sends:", "Might cost you money:", "Who made it",
                  "What I couldn't check", "What can change later", "What to do", DISCLAIMER]


def cmd_verify_report(args):
    report = read_text(args.report)
    scan = read_json(args.scan)
    if report is None or scan is None:
        fail(2, "Couldn't read the report or scan.json.")
    problems = []
    flat = re.sub(r"\s+", " ", report)
    m = re.search(r"^\s*\**Verdict:\**\s*\**(Fine to install|Install with care|Don't install|Don’t install)", report, re.M)
    if not m:
        problems.append("No 'Verdict:' line with one of the three verdicts.")
    else:
        word = m.group(1).replace("’", "'")
        given = {v: k for k, v in VERDICT_WORDS.items()}[word]
        if CEILINGS.index(given) > CEILINGS.index(scan["ceiling"]):
            problems.append("Verdict '%s' is above the script's ceiling '%s'. The ceiling can't be raised." % (word, VERDICT_WORDS[scan["ceiling"]]))
        others = re.findall(r"^\s*\**Verdict:", report, re.M)
        if len(others) > 1:
            problems.append("More than one Verdict line.")
    for part in REQUIRED_PARTS:
        if part not in flat:
            problems.append("Missing part: '%s'." % part)
    for f in scan["flags"]:
        if f["id"] not in report:
            problems.append("Flag %s (%s) is missing from the report." % (f["id"], f["file"]))
    for i in scan["injection"]:
        if i["id"] not in report:
            problems.append("Planted-instruction flag %s (%s) is missing from the report." % (i["id"], i["file"]))
    if scan["injection"]:
        w = flat.find(WARNING_LINE)
        top = flat.find("What it does")
        if w < 0:
            problems.append("The planted-instruction warning is missing.")
        elif top >= 0 and w > top:
            problems.append("The planted-instruction warning must be at the top, before 'What it does'.")
    files_at = report.rfind("Files:")
    if files_at < 0:
        problems.append("Missing part: 'Files:' (every file, read or not read).")
    files_lines = report[files_at:].splitlines() if files_at >= 0 else []
    for c in scan["coverage"]:
        pat = re.compile(r"(^|[\s`(*])" + re.escape(c["path"]) + r"($|[\s`:),*])")
        if not any(pat.search(l) and re.search(r"\bread\b", l, re.I) for l in files_lines):
            problems.append("File not listed under 'Files:' as read or not read: %s" % c["path"])
    st = scan.get("stamp", {})
    if scan["kit_version"] not in report:
        problems.append("Stamp is missing the kit version.")
    if scan.get("read_on", "~") not in report and scan["scanned_at"][:10] not in report:
        problems.append("Stamp is missing the check date.")
    if st.get("commit") and st["commit"][:7] not in report:
        problems.append("Stamp is missing the version (commit %s)." % st["commit"][:7])
    # "safe" never appears as our own word. Quoted material (blockquotes, `code`) is the plugin's text, not ours.
    ours = "\n".join(l for l in report.splitlines() if not l.lstrip().startswith(">"))
    ours = re.sub(r"`[^`]*`", "", ours).replace(DISCLAIMER, "")
    for m2 in re.finditer(r"\bsafe\b", ours, re.I):
        problems.append("The word 'safe' is used outside the fixed last line: '%s'." % excerpt(line_text(ours, m2.start())))
        break
    if problems:
        out({"ok": False, "problems": problems})
        return 1
    out({"ok": True, "message": "Report passes every check."})
    return 0


# ---------------------------------------------------------------- shelf
def cmd_shelf(args):
    home = os.path.abspath(os.path.expanduser(args.home or "~"))
    project = os.path.abspath(args.project or os.getcwd())
    items, leftovers, notes = [], [], []
    if args.host in ("claude", "both"):
        shelf_claude(home, project, items, leftovers, notes)
    if args.host in ("codex", "both"):
        shelf_codex(home, items, leftovers, notes)
    result = {"kit_version": KIT_VERSION, "checked_at": now_iso(), "home": home, "project": project, "host": args.host,
              "items": items, "leftovers": leftovers, "notes": notes,
              "web_connectors": ["claude.ai: Settings > Connectors (files can't show these)",
                                 "ChatGPT: Settings > Apps and connectors (files can't show these)"]}
    if args.compare:
        before = read_json(args.compare) or {}
        key = lambda i: (i.get("host"), i.get("kind"), i.get("name"))
        old = {key(i) for i in before.get("items", []) + before.get("leftovers", [])}
        new = {key(i) for i in items + leftovers}
        result["removed"] = sorted([list(k) for k in old - new])
        result["added"] = sorted([list(k) for k in new - old])
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
    out(result)
    return 0


def item(host, kind, name, label, connects, auto_update, source_file, note=""):
    return {"host": host, "kind": kind, "name": name, "label": label, "connects_to": connects, "auto_update": auto_update,
            "source_file": source_file, "note": note}


def claude_tier(mkt, info):
    """Claude Code's own marketplace tiers (code.claude.com/docs/en/plugins/security, read 2026-12-10)."""
    src = json.dumps((info or {}).get("source") or {}).lower()
    if mkt in CLAUDE_OFFICIAL or mkt in CLAUDE_COMMUNITY:
        tier = "Official" if mkt in CLAUDE_OFFICIAL else "Community"
        if "github.com/anthropics/" in src or '"anthropics/' in src:
            return tier + " (Anthropic's marketplace; official often means partner-built, not Anthropic-written)"
        return tier + " name, but the source isn't Anthropic's; Claude Code refuses this"
    return "Third-party marketplace"


def shelf_claude(home, project, items, leftovers, notes):
    c = os.path.join(home, ".claude")
    pdir = os.path.join(c, "plugins")
    known = read_json(os.path.join(pdir, "known_marketplaces.json")) or {}
    installed = (read_json(os.path.join(pdir, "installed_plugins.json")) or {}).get("plugins", {})
    settings_files = [os.path.join(c, "settings.json"), os.path.join(project, ".claude", "settings.json"),
                      os.path.join(project, ".claude", "settings.local.json")]
    enabled, extra_mkts = {}, {}
    for sf in settings_files:
        s = read_json(sf) or {}
        for k, v in (s.get("enabledPlugins") or {}).items():
            enabled[k] = (v, sf)
        extra_mkts.update(s.get("extraKnownMarketplaces") or {})
        for event, groups in (s.get("hooks") or {}).items():
            for g in groups or []:
                for h in (g or {}).get("hooks", []) or []:
                    if h.get("command"):
                        items.append(item("claude", "hook", "%s: %s" % (event, excerpt(h["command"])[:60]), "your own setting",
                                          "runs on your computer", None, sf))
        for rule in ((s.get("permissions") or {}).get("allow") or []):
            items.append(item("claude", "allow-rule", rule, "your own setting", "skips the ask for this", None, sf,
                              "Remembered approval. Remove it if you don't recognise it."))
    for mkt, info in sorted(known.items()):
        src = (info or {}).get("source") or {}
        where = src.get("repo") or src.get("url") or src.get("path") or ""
        label = claude_tier(mkt, info)
        items.append(item("claude", "marketplace", mkt, label, where, (info or {}).get("autoUpdate"), "known_marketplaces.json",
                          "Turn auto-update off for marketplaces you don't run yourself." if (info or {}).get("autoUpdate") else ""))
    declared_mcp = set()
    for key, entries in sorted(installed.items()):
        name, _, mkt = key.partition("@")
        e = entries[0] if isinstance(entries, list) and entries else (entries if isinstance(entries, dict) else {})
        path = e.get("installPath", "")
        if path.startswith("~/"):
            path = os.path.join(home, path[2:])
        mcp = mcp_names_in(path)
        declared_mcp |= mcp
        label = claude_tier(mkt, known.get(mkt))
        on = enabled.get(key, (None,))[0]
        items.append(item("claude", "plugin", key, label,
                          ", ".join(sorted(mcp)) or "nothing outside the app found in its files",
                          (known.get(mkt) or {}).get("autoUpdate"), "installed_plugins.json",
                          "Installed but turned off." if on is False else ""))
        if mkt not in known and mkt not in extra_mkts:
            leftovers.append(item("claude", "missing-marketplace", key, "", "", None, "installed_plugins.json",
                                  "Its marketplace is no longer on your list."))
    for key, (v, sf) in sorted(enabled.items()):
        name, _, mkt = key.partition("@")
        if mkt == "builtin":
            if v:
                items.append(item("claude", "plugin", key, "built into Claude Code", "nothing to check in files: it ships inside the app", None, sf))
        elif v and key not in installed:
            leftovers.append(item("claude", "enabled-entry", key, "", "", None, sf, "Turned on in settings but not installed."))
        elif v and mkt not in known and mkt not in extra_mkts:
            if key not in [l["name"] for l in leftovers]:
                leftovers.append(item("claude", "missing-marketplace", key, "", "", None, sf, "Its marketplace is no longer on your list."))
    cache = os.path.join(pdir, "cache")
    installed_names = {(k.partition("@")[2], k.partition("@")[0]) for k in installed}
    if os.path.isdir(cache):
        for mkt in sorted(os.listdir(cache)):
            mdir = os.path.join(cache, mkt)
            if not os.path.isdir(mdir):
                continue
            for p in sorted(os.listdir(mdir)):
                if (mkt, p) not in installed_names:
                    leftovers.append(item("claude", "cache-folder", "%s@%s" % (p, mkt), "", "", None, os.path.join(mdir, p),
                                          "Files left from a plugin that is no longer installed. Claude Code clears its own cache after 14 days."))
    synced = os.path.join(pdir, "synced")
    for acct in (sorted(os.listdir(synced)) if os.path.isdir(synced) else []):
        adir = os.path.join(synced, acct)
        for p in (sorted(os.listdir(adir)) if os.path.isdir(adir) else []):
            if os.path.isdir(os.path.join(adir, p)) and not p.startswith("."):
                mcp = mcp_names_in(os.path.join(adir, p))
                declared_mcp |= mcp
                items.append(item("claude", "plugin", re.sub(r"~g\d+$", "", p) + "@synced", "synced from your claude.ai account",
                                  ", ".join(sorted(mcp)) or "nothing outside the app found in its files", None, os.path.join(adir, p),
                                  "Added or removed on claude.ai, not with a command here."))
    cj = read_json(os.path.join(home, ".claude.json")) or {}
    mcps = [("user", n, cfg, os.path.join(home, ".claude.json")) for n, cfg in (cj.get("mcpServers") or {}).items()]
    for proj, pcfg in (cj.get("projects") or {}).items():
        for n, cfg in ((pcfg or {}).get("mcpServers") or {}).items():
            mcps.append(("project " + proj, n, cfg, os.path.join(home, ".claude.json")))
    for n, cfg in ((read_json(os.path.join(project, ".mcp.json")) or {}).get("mcpServers") or {}).items():
        mcps.append(("this project", n, cfg, os.path.join(project, ".mcp.json")))
    for scope, n, cfg, f in mcps:
        conn = (cfg or {}).get("url") or " ".join([str((cfg or {}).get("command", ""))] + [str(a) for a in (cfg or {}).get("args", [])])
        it = item("claude", "mcp-server", n, "added outside a plugin (%s)" % scope, conn.strip(), None, f)
        items.append(it)
        if n not in declared_mcp:
            leftovers.append(item("claude", "undeclared-mcp", n, "", conn.strip(), None, f,
                                  "No installed plugin declares this server; you may have added it yourself."))
    for folder, kind in ((os.path.join(c, "skills"), "skill"), (os.path.join(project, ".claude", "skills"), "skill"),
                         (os.path.join(c, "agents"), "agent"), (os.path.join(c, "commands"), "command")):
        if os.path.isdir(folder):
            for n in sorted(os.listdir(folder)):
                if n.startswith("."):
                    continue
                if kind == "skill" and n == "synced" and os.path.isdir(os.path.join(folder, n)):
                    for acct in sorted(os.listdir(os.path.join(folder, n))):
                        adir = os.path.join(folder, n, acct)
                        for sk in (sorted(os.listdir(adir)) if os.path.isdir(adir) else []):
                            if os.path.isdir(os.path.join(adir, sk)):
                                items.append(item("claude", "skill", sk, "synced from your claude.ai account", "", None, os.path.join(adir, sk),
                                                  "Turned on or off on claude.ai, not here."))
                    continue
                items.append(item("claude", kind, n, "loose (not from a plugin)", "", None, os.path.join(folder, n)))
    if not os.path.isdir(c):
        notes.append("No Claude Code folder found at %s." % c)


def mcp_names_in(path):
    names = set()
    if not path or not os.path.isdir(path):
        return names
    for rel in (".mcp.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
        d = read_json(os.path.join(path, rel))
        if not isinstance(d, dict):
            continue
        servers = d.get("mcpServers") if isinstance(d.get("mcpServers"), dict) else (d if rel == ".mcp.json" else {})
        if rel == ".mcp.json" and "mcpServers" in d:
            servers = d["mcpServers"]
        names |= {k for k, v in (servers or {}).items() if isinstance(v, dict)}
    return names


CODEX_BUILTIN_MARKETS = ("openai-curated", "openai-bundled", "openai-primary-runtime")


def app_names_in(path):
    """ChatGPT connectors a Codex plugin asks for (.app.json)."""
    d = read_json(os.path.join(path, ".app.json")) if path else None
    apps = d.get("apps") if isinstance(d, dict) else None
    return set(apps) if isinstance(apps, dict) else set()


def shelf_codex(home, items, leftovers, notes):
    x = os.path.join(home, ".codex")
    cfg_path = os.path.join(x, "config.toml")
    cfg = load_toml(read_text(cfg_path) or "") or {}
    plugins = cfg.get("plugins") or {}
    mkts = cfg.get("marketplaces") or {}
    declared_mcp = set()
    for mkt, info in sorted(mkts.items()):
        info = info or {}
        items.append(item("codex", "marketplace", mkt, "label not visible from files", str(info.get("source") or ""),
                          None, cfg_path))
    # Codex also has marketplaces config.toml doesn't list: its own, and "personal" (seen on a Mac, 2026-12-13).
    known = set(mkts)
    personal_file = os.path.join(home, ".agents", "plugins", "marketplace.json")
    personal = read_json(personal_file)
    if isinstance(personal, dict):
        known.add(str(personal.get("name") or "personal"))
        if str(personal.get("name") or "personal") not in mkts:
            items.append(item("codex", "marketplace", str(personal.get("name") or "personal"), "label not visible from files",
                              "your own list of plugins on this computer", None, personal_file))
    used = {k.partition("@")[2] for k in plugins}
    for mkt in CODEX_BUILTIN_MARKETS:
        known.add(mkt)
        if mkt in used and mkt not in mkts:
            items.append(item("codex", "marketplace", mkt, "label not visible from files", "comes with Codex", None, cfg_path))
    cache = os.path.join(x, "plugins", "cache")
    for key, info in sorted(plugins.items()):
        name, _, mkt = key.partition("@")
        on = (info or {}).get("enabled", True)
        pdir, ver = "", ""
        for cand in (os.path.join(cache, mkt, name), os.path.join(cache, mkt + "-remote", name)):
            if os.path.isdir(cand) and os.listdir(cand):
                pdir, ver = cand, sorted(os.listdir(cand))[-1]
                break
        mcp = mcp_names_in(os.path.join(pdir, ver)) if ver else set()
        apps = app_names_in(os.path.join(pdir, ver)) if ver else set()
        declared_mcp |= mcp
        conn = ", ".join(sorted(mcp) + ["ChatGPT connector: " + a for a in sorted(apps)])
        if not ver:
            conn = "its files weren't found in Codex's cache, so this wasn't checked"
        items.append(item("codex", "plugin", key, "label not visible from files", conn or "nothing outside the app found in its files",
                          None, cfg_path, "" if on else "Installed but turned off."))
        if mkt and mkt not in known:
            leftovers.append(item("codex", "missing-marketplace", key, "", "", None, cfg_path, "Its marketplace is no longer on your list."))
        elif isinstance(personal, dict) and mkt == str(personal.get("name") or "personal") and \
                name not in [p.get("name") for p in personal.get("plugins") or [] if isinstance(p, dict)]:
            leftovers.append(item("codex", "unlisted-plugin", key, "", "", None, cfg_path,
                                  "config.toml still has it, but its marketplace no longer lists it."))
    if os.path.isdir(cache):
        for mkt in sorted(os.listdir(cache)):
            if not os.path.isdir(os.path.join(cache, mkt)):
                continue
            for p in sorted(os.listdir(os.path.join(cache, mkt))):
                if p.startswith("."):
                    continue
                if mkt.endswith("-remote"):
                    # Copies of plugins installed through your ChatGPT account; config.toml may not list them.
                    if "%s@%s" % (p, mkt[:-7]) not in plugins:
                        pd = os.path.join(cache, mkt, p)
                        vers = sorted(os.listdir(pd)) if os.path.isdir(pd) else []
                        vdir = os.path.join(pd, vers[-1]) if vers else ""
                        mcp, apps = mcp_names_in(vdir), app_names_in(vdir)
                        declared_mcp |= mcp
                        items.append(item("codex", "plugin", "%s@%s" % (p, mkt), "label not visible from files",
                                          ", ".join(sorted(mcp) + ["ChatGPT connector: " + a for a in sorted(apps)])
                                          or "nothing outside the app found in its files", None, pd,
                                          "Copied from your ChatGPT account. config.toml doesn't list it, so files can't show whether it is on: check /plugins in Codex."))
                    continue
                if "%s@%s" % (p, mkt) not in plugins:
                    leftovers.append(item("codex", "cache-folder", "%s@%s" % (p, mkt), "", "", None, os.path.join(cache, mkt, p),
                                          "Files left from a plugin that is no longer installed."))
    for n, s in sorted((cfg.get("mcp_servers") or {}).items()):
        s = s or {}
        conn = s.get("url") or " ".join([str(s.get("command", ""))] + [str(a) for a in s.get("args", [])])
        items.append(item("codex", "mcp-server", n, "added outside a plugin", conn.strip(), None, cfg_path))
        if n not in declared_mcp:
            leftovers.append(item("codex", "undeclared-mcp", n, "", conn.strip(), None, cfg_path,
                                  "No installed plugin declares this server; you may have added it yourself."))
    rdir = os.path.join(x, "rules")
    for rf in (sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []):
        if not rf.endswith(".rules"):
            continue
        for line in (read_text(os.path.join(rdir, rf)) or "").splitlines():
            if not line.strip() or line.strip().startswith("#"):
                continue
            d = re.search(r"decision\s*=\s*[\"'](\w+)", line)
            if d and d.group(1) != "allow":
                items.append(item("codex", "rule", excerpt(line)[:100], "your own setting", "blocks this, or asks first", None,
                                  os.path.join(rdir, rf), "A rule that stops or asks. Not an approval."))
            else:
                items.append(item("codex", "remembered-rule", excerpt(line)[:100], "your own setting", "skips the ask for this", None,
                                  os.path.join(rdir, rf), "Remembered approval. Remove it if you don't recognise it."))
    hooks = read_json(os.path.join(x, "hooks.json")) or {}
    for c in _commands(cfg.get("hooks") or {}):
        items.append(item("codex", "hook", excerpt(c)[:60], "your own setting", "runs on your computer", None, cfg_path))
    for c in _commands(hooks):
        items.append(item("codex", "hook", excerpt(c)[:60], "your own setting", "runs on your computer", None, os.path.join(x, "hooks.json")))
    for folder in (os.path.join(x, "skills"), os.path.join(home, ".agents", "skills")):
        if os.path.isdir(folder):
            for n in sorted(os.listdir(folder)):
                if not n.startswith("."):
                    items.append(item("codex", "skill", n, "loose (not from a plugin)", "", None, os.path.join(folder, n)))
    if not os.path.isdir(x):
        notes.append("No Codex folder found at %s." % x)


def _commands(o):
    found = []
    if isinstance(o, dict):
        if isinstance(o.get("command"), str):
            found.append(o["command"])
        for v in o.values():
            found += _commands(v)
    elif isinstance(o, list):
        for v in o:
            found += _commands(v)
    return found


# ---------------------------------------------------------------- trash and clean
def cmd_trash(args):
    """Move one leftover folder to the Trash. Only inside the apps' own plugin and skills folders, only on the user's ask."""
    home = os.path.abspath(os.path.expanduser(args.home or "~"))
    target = os.path.abspath(os.path.expanduser(args.target))
    allowed = [os.path.join(home, ".claude", "plugins"), os.path.join(home, ".claude", "skills"),
               os.path.join(home, ".codex", "plugins"), os.path.join(home, ".codex", "skills"), os.path.join(home, ".agents", "skills")]
    if not any(target.startswith(a + os.sep) for a in allowed) or os.path.islink(target) or not os.path.exists(target):
        fail(2, "The kit only moves leftovers from the apps' own plugin and skills folders. Nothing was moved.")
    if sys.platform == "darwin":
        trash = os.path.join(home, ".Trash")
    elif sys.platform.startswith("linux"):
        trash = os.path.join(home, ".local", "share", "Trash", "files")
    else:
        fail(2, "Moving to the Trash isn't supported on this system. Nothing was moved; you can delete the folder yourself: %s" % target)
    os.makedirs(trash, exist_ok=True)
    dest = os.path.join(trash, os.path.basename(target))
    if os.path.exists(dest):
        dest += "-" + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    shutil.move(target, dest)
    gone = not os.path.exists(target)
    out({"ok": gone, "moved_to": dest, "message": "Moved to the Trash." if gone else "It is still there."})
    return 0 if gone else 1


def cmd_clean(args):
    work = os.path.abspath(args.work)
    tmp = os.path.abspath(tempfile.gettempdir())
    if not (os.path.basename(work).startswith("plugin-safety-kit-") and work.startswith(tmp + os.sep)):
        fail(2, "That isn't one of the kit's own temp folders, so it was left alone.")

    def unlock(func, path, _):
        os.chmod(path, 0o700)
        func(path)
    for dirpath, dirnames, filenames in os.walk(work):
        for n in filenames + dirnames:
            p = os.path.join(dirpath, n)
            if not os.path.islink(p):
                os.chmod(p, 0o700)
    shutil.rmtree(work, onerror=unlock)
    out({"ok": not os.path.exists(work), "message": "Deleted the kit's work folder. A folder you pointed it at is never touched."})
    return 0


def main():
    if sys.version_info[:2] < MIN_PY:
        print(json.dumps({"ok": False, "message": "Python 3.9 or newer is needed."}))
        return 2
    p = argparse.ArgumentParser(prog="safety_kit.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check")
    f = sub.add_parser("fetch")
    f.add_argument("target")
    f.add_argument("--home")
    f.add_argument("--page-file", help="read a saved listing page instead of downloading it (tests)")
    f.add_argument("--dry-run", action="store_true", help="only work out where the source is")
    f.add_argument("--no-publisher", action="store_true")
    s = sub.add_parser("scan")
    s.add_argument("target")
    s.add_argument("--out", help="where to write scan.json when scanning a plain folder")
    s.add_argument("--publisher-fixture", help="publisher facts from a JSON file (tests)")
    s.add_argument("--offline", action="store_true", help="skip the package registry look-ups (tests)")
    v = sub.add_parser("verify-report")
    v.add_argument("report")
    v.add_argument("scan")
    sh = sub.add_parser("shelf")
    sh.add_argument("--host", choices=["claude", "codex", "both"], default="both")
    sh.add_argument("--home")
    sh.add_argument("--project")
    sh.add_argument("--out")
    sh.add_argument("--compare", help="an earlier shelf.json; lists what was removed or added")
    t = sub.add_parser("trash")
    t.add_argument("target")
    t.add_argument("--home")
    c = sub.add_parser("clean")
    c.add_argument("work")
    a = p.parse_args()
    return {"check": cmd_check, "fetch": cmd_fetch, "scan": cmd_scan, "verify-report": cmd_verify_report,
            "shelf": cmd_shelf, "trash": cmd_trash, "clean": cmd_clean}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
