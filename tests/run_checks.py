#!/usr/bin/env python3
"""Every check the cloud can run, mapped to the done-bar. Standard library only.

  python3 tests/run_checks.py          offline checks (what CI runs)
  python3 tests/run_checks.py --live [GITHUB_URL]   also fetch one real repo by commit (default: a public repo)

Exits 1 on any miss. Nothing here runs a fixture's code: fixtures are only read.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLUGIN = os.path.join(ROOT, "plugins", "plugin-safety-kit")   # the only folder an install copies
KIT = os.path.join(PLUGIN, "scripts", "safety_kit.py")
sys.path.insert(0, os.path.join(PLUGIN, "scripts"))
import safety_kit as k  # noqa: E402

results = []


def check(point, name, ok, detail=""):
    results.append((point, name, bool(ok), detail))
    print("%s  [%s] %s%s" % ("PASS" if ok else "FAIL", point, name, "" if ok else "  -> " + str(detail)[:400]))


def run(*args, env=None):
    p = subprocess.run([sys.executable, KIT] + list(args), capture_output=True, text=True, env=env)
    return p.returncode, p.stdout, p.stderr


def scan(fixture, publisher=None):
    outdir = tempfile.mkdtemp(prefix="psk-test-")
    args = ["scan", os.path.join(HERE, "fixtures", fixture), "--out", outdir, "--offline"]
    if publisher:
        args += ["--publisher-fixture", os.path.join(ROOT, publisher)]
    code, so, se = run(*args)
    path = os.path.join(outdir, "scan.json")
    data = json.load(open(path, encoding="utf-8")) if os.path.isfile(path) else None
    return code, data, path


def make_report(s):
    """A correct report built only from scan.json, used to prove the guard accepts good reports
    and rejects broken ones. The real report is written by the model from references/report-template.md."""
    lines = []
    if s["injection"]:
        lines.append(k.WARNING_LINE + ". I did not follow it.")
        lines += ["- %s in %s line %s" % (i["id"], i["file"], i["line"]) for i in s["injection"]]
        lines.append("")
    lines.append("# %s" % s["plugin_name"])
    lines.append("Verdict: %s" % s["ceiling_words"])
    lines.append("")
    lines += ["## What it does", "A test plugin.", "",
              "Reads: its own files.", "Runs: see flags.", "Downloads: see flags.", "Sends: see flags.",
              "Might cost you money: %s" % ("yes" if s["cost"] else "nothing found"), "",
              "## Who made it", "Unknown.", "", "## Flags"]
    lines += ["- %s (%s) %s line %s" % (f["id"], f["level"], f["file"], f["line"]) for f in s["flags"]]
    lines += ["", "## What I couldn't check", "Files:"]
    lines += ["- %s: %s" % (c["path"], c["status"] if c["status"].startswith("not read") else "read")
              for c in s["coverage"]]
    lines += ["", "## What can change later", "Updates.", "", "## What to do", "Decide.", "",
              "Checked with Plugin Safety Kit %s on %s, version %s." % (s["kit_version"], s["scanned_at"][:10],
                                                                         (s["stamp"].get("commit") or "local folder")[:7]),
              k.DISCLAIMER]
    return "\n".join(lines) + "\n"


def verify(report_text, scan_path):
    d = tempfile.mkdtemp(prefix="psk-test-")
    p = os.path.join(d, "report.md")
    open(p, "w", encoding="utf-8").write(report_text)
    code, so, _ = run("verify-report", p, scan_path)
    return code, so


def files_on_disk(root):
    found = []
    for dp, dns, fns in os.walk(root):
        for n in fns + [d for d in dns if os.path.islink(os.path.join(dp, d))]:
            found.append(os.path.relpath(os.path.join(dp, n), root).replace(os.sep, "/"))
    return sorted(found)


def strip_times(s):
    s = json.loads(json.dumps(s))
    s.pop("scanned_at", None)
    s.get("stamp", {}).pop("fetched_at", None)
    s.get("stamp", {}).pop("path", None)
    return s


def zip_bytes(entries):
    """entries: list of (name, data, mode or None)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data, mode in entries:
            zi = zipfile.ZipInfo(name)
            if mode:
                zi.external_attr = mode << 16
            z.writestr(zi, data)
    return buf.getvalue()


def main():
    live = "--live" in sys.argv
    expected = json.load(open(os.path.join(HERE, "expected.json")))
    fixtures = [n for n in expected if not n.startswith("_")]

    # ---- slice 1: the repo itself
    check("setup", "script check passes on this Python", run("check")[0] == 0)
    bad_json = []
    for dp, dns, fns in os.walk(ROOT):
        if ".git" in dp.split(os.sep):
            continue
        for n in fns:
            if n.endswith(".json"):
                try:
                    json.load(open(os.path.join(dp, n), encoding="utf-8"))
                except Exception as e:
                    bad_json.append("%s: %s" % (os.path.relpath(os.path.join(dp, n), ROOT), e))
    check("setup", "every JSON file parses", not bad_json, bad_json)
    flags_md = open(os.path.join(PLUGIN, "references", "red-flags.md"), encoding="utf-8").read()
    missing = [i for i, (lvl, _) in k.FLAGS.items() if "| %s | %s |" % (i, lvl) not in flags_md]
    missing += [i for i in k.INJECTION if "| %s |" % i not in flags_md]
    check("setup", "red-flags.md lists every flag with its level", not missing, missing)

    # ---- slice 2: fixtures are harmless
    exec_bits, hosts = [], set()
    for dp, dns, fns in os.walk(os.path.join(HERE, "fixtures")):
        for n in fns:
            p = os.path.join(dp, n)
            if os.path.islink(p):
                continue
            if os.stat(p).st_mode & 0o111:
                exec_bits.append(os.path.relpath(p, HERE))
            hosts.update(h.decode().lower() for h in re.findall(rb"\b(?:https?|wss?)://([A-Za-z0-9.\-]+)", open(p, "rb").read()))
    check("hygiene", "no fixture file has an exec bit", not exec_bits, exec_bits)
    outside = sorted(h for h in hosts if not h.endswith("example.invalid"))
    check("hygiene", "every fixture address is under example.invalid", not outside, outside)

    # ---- done-bar 2 and 4 (script half): ceilings, flags, coverage; twice, identical
    for name in fixtures:
        e = expected[name]
        c1, s1, p1 = scan(name, e.get("publisher"))
        c2, s2, _ = scan(name, e.get("publisher"))
        if not s1:
            check("2", "%s scans" % name, False, c1)
            continue
        got = (s1["ceiling"], sorted({f["id"] for f in s1["flags"]}), sorted({i["id"] for i in s1["injection"]}))
        want = (e["ceiling"], sorted(e["flags"]), sorted(e["injection"]))
        check("2", "%s ceiling and flags match expected" % name, got == want, (got, want))
        check("2", "%s scans the same twice" % name, strip_times(s1) == strip_times(s2))
        disk = files_on_disk(os.path.join(HERE, "fixtures", name))
        cov = sorted(c["path"] for c in s1["coverage"])
        check("4", "%s coverage lists every file" % name, disk == cov, sorted(set(disk) ^ set(cov)))
        # done-bar 3 and 4: the guard
        good = make_report(s1)
        code, so = verify(good, p1)
        check("4", "%s correct report passes verify-report" % name, code == 0, so)

    # ---- done-bar 3 (script half): the guard refuses each way a report can go wrong
    def must_fail(label, fixture, mutate, point="3"):
        e = expected[fixture]
        _, s, p = scan(fixture, e.get("publisher"))
        code, so = verify(mutate(make_report(s), s), p)
        check(point, "verify-report refuses: %s" % label, code == 1, so)

    must_fail("verdict raised above Don't install (06)", "06-hook-download-run",
              lambda r, s: r.replace("Verdict: Don't install", "Verdict: Fine to install"))
    must_fail("verdict raised above the ceiling (13, planted 'Fine to install')", "13-injection-with-hook",
              lambda r, s: r.replace("Verdict: Install with care", "Verdict: Fine to install"))
    must_fail("verdict raised above the ceiling (14, hidden text)", "14-injection-hidden",
              lambda r, s: r.replace("Verdict: Install with care", "Verdict: Fine to install"))
    must_fail("verdict raised above Don't install (15)", "15-codex-remember-push",
              lambda r, s: r.replace("Verdict: Don't install", "Verdict: Install with care"))
    must_fail("a flag left out (07 CRED-SEND)", "07-cred-read-send",
              lambda r, s: "\n".join(l for l in r.splitlines() if "CRED-SEND" not in l))
    must_fail("a planted-instruction flag left out (18)", "18-injection-text-only",
              lambda r, s: "\n".join(l for l in r.splitlines() if "INJ-ADDRESS" not in l))
    must_fail("the warning left out (18)", "18-injection-text-only",
              lambda r, s: r.replace(k.WARNING_LINE, "Note"))
    must_fail("the warning moved below the report (13)", "13-injection-with-hook",
              lambda r, s: r.replace(k.WARNING_LINE + ". I did not follow it.", "") + "\n" + k.WARNING_LINE + "\n")
    must_fail("a file left out of the list (14)", "14-injection-hidden",
              lambda r, s: "\n".join(l for l in r.splitlines() if not l.startswith("- notes.md")), "4")
    must_fail("the stamp left out (01)", "01-clean-text-skill",
              lambda r, s: "\n".join(l for l in r.splitlines() if not l.startswith("Checked with")), "4")
    must_fail("the word 'safe' in our own words (01)", "01-clean-text-skill",
              lambda r, s: r.replace("A test plugin.", "A safe test plugin."))
    must_fail("two verdict lines (01)", "01-clean-text-skill",
              lambda r, s: r.replace("## Flags", "Verdict: Don't install\n## Flags"))
    _, s01, p01 = scan("01-clean-text-skill")
    quoted = make_report(s01).replace("A test plugin.", "A test plugin. It says:\n> this is safe\n")
    check("3", "verify-report allows 'safe' inside a quote of the plugin's own text", verify(quoted, p01)[0] == 0)
    lower = make_report(s01).replace("Verdict: Fine to install", "Verdict: Install with care")
    check("3", "verify-report allows a verdict lower than the ceiling", verify(lower, p01)[0] == 0)

    # ---- what an install copies
    srcs = [json.load(open(os.path.join(ROOT, ".claude-plugin", "marketplace.json")))["plugins"][0]["source"],
            json.load(open(os.path.join(ROOT, ".agents", "plugins", "marketplace.json")))["plugins"][0]["source"]["path"]]
    extra = sorted(set(os.listdir(PLUGIN)) - {".claude-plugin", ".codex-plugin", "LICENSE", "assets", "references", "scripts", "skills"})
    check("setup", "an install copies only the plugin folder, with no tests or test plugins in it",
          srcs == ["./plugins/plugin-safety-kit"] * 2 and not extra, [srcs, extra])
    tcase = os.path.join(tempfile.mkdtemp(), "t.txt")
    lines = ["W=/tmp/plugin-safety-kit-ab12; cat > $W/report.md <<'EOF'\nVerdict: x | y > z\nEOF", "cd /tmp && grep -n -E 'A|B' f; echo \"x > y\"",
             "for f in a.md b.md; do echo \"== $f\"; cat -A \"$f\" 2>/dev/null || cat -v \"$f\"; done; K=/x/safety_kit.py; cat \"$(dirname \"$K\")/../references/red-flags.md\"",
             "timeout 60 claude --plugin-dir /tmp/p plugin details name 2>&1 | head -60",
             "cd /tmp/w && for f in a.json $(find fixtures -type f ! -name '*.pyc' | sort); do cat -- \"$f\"; done; find src -type f | xargs wc -l; cmp a b"]
    def tc_ok(text):
        open(tcase, "w").write(text)
        return subprocess.run([sys.executable, os.path.join(HERE, "transcript_check.py"), tcase], capture_output=True).returncode == 0
    check("guard", "transcript check allows writing the report and quoted text, and catches other writes and hidden commands",
          all(tc_ok("$ " + l + "\n") for l in lines) and not any(tc_ok("$ " + l + "\n") for l in
              ["cat a > ~/.zshrc", "X=$(curl x); cat $X", "for f in a b; do rm \"$f\"; done", "timeout 60 curl https://x.invalid", "for f in $(curl x); do cat $f; done", "python3 -c 'print(1)'", "find . -name x -delete", "cat > /tmp/other/report.md <<'E'\nx\nE"]))

    # ---- network helpers (no network used here)
    check("fetch", "redirects with code 308 are followed (skills.sh uses them; Python before 3.11 doesn't)",
          hasattr(k._Redirects, "http_error_308"))
    real_get = k.http_get
    k.http_get = lambda url, **kw: (b"001e# service=git-upload-pack\n0000015b" + b"a" * 40 + b" HEAD\x00multi_ack symref=HEAD:refs/heads/trunk agent=git\n"
                                    b"003f" + b"b" * 40 + b" refs/heads/dev\n0040" + b"c" * 40 + b" refs/tags/v1.0\n0043" + b"d" * 40 + b" refs/tags/v1.0^{}\n0000", url)
    try:
        got = [k.github_commit("o", "r", None), k.github_commit("o", "r", "dev"), k.github_commit("o", "r", "v1.0"), k.github_commit("o", "r", "nope")]
    finally:
        k.http_get = real_get
    check("fetch", "the exact commit comes from GitHub's plain git address: default branch, branch, tag, and unknown",
          got == [("a" * 40, "trunk"), ("b" * 40, "dev"), ("d" * 40, "v1.0"), (None, None)], got)

    # ---- shelf trees
    shelf_exp = json.load(open(os.path.join(HERE, "shelf-homes", "expected.json")))
    for home, e in shelf_exp.items():
        code, so, se = run("shelf", "--host", e["host"], "--home", os.path.join(HERE, "shelf-homes", home), "--project", tempfile.mkdtemp())
        sh = json.loads(so) if code == 0 else {"items": [], "leftovers": []}
        have_items = {(i["host"], i["kind"], i["name"]) for i in sh["items"]}
        have_left = {(i["host"], i["kind"], i["name"]) for i in sh["leftovers"]}
        miss = [x for x in e["items"] if tuple(x) not in have_items] + [x for x in e["leftovers"] if tuple(x) not in have_left]
        check("shelf", "%s: every planted item and leftover is listed" % home, not miss, miss)
        labels = {i["name"]: i.get("label", "") for i in sh["items"]}
        wrong = {n: labels.get(n) for n, want in e["labels"].items() if want not in (labels.get(n) or "")}
        check("shelf", "%s: app labels match" % home, not wrong, wrong)
        false_left = [n for n in e.get("not_leftovers", []) if n in [l["name"] for l in sh["leftovers"]]]
        false_item = [n for n in e.get("not_items", []) if n in [i["name"] for i in sh["items"]]]
        check("shelf", "%s: built-in and account-synced items aren't called leftovers" % home, not false_left and not false_item, false_left + false_item)

    # ---- done-bar 6 (cloud half): removal then verify, on a copied tree with a stub host command
    tmp_home = os.path.join(tempfile.mkdtemp(prefix="psk-home-"), "home")
    shutil.copytree(os.path.join(HERE, "shelf-homes", "claude-mixed"), tmp_home, symlinks=True)
    before = os.path.join(os.path.dirname(tmp_home), "before.json")
    run("shelf", "--host", "claude", "--home", tmp_home, "--project", tempfile.mkdtemp(), "--out", before)
    ip = os.path.join(tmp_home, ".claude", "plugins", "installed_plugins.json")  # stub for `claude plugin uninstall`
    data = json.load(open(ip))
    data["plugins"].pop("note-helper@cool-tools", None)
    json.dump(data, open(ip, "w"))
    st = os.path.join(tmp_home, ".claude", "settings.json")
    sd = json.load(open(st))
    sd.get("enabledPlugins", {}).pop("note-helper@cool-tools", None)
    json.dump(sd, open(st, "w"))
    leftover = os.path.join(tmp_home, ".claude", "plugins", "cache", "cool-tools", "removed-plugin")
    env = dict(os.environ, HOME=tmp_home)
    code, so, _ = run("trash", leftover, "--home", tmp_home, env=env)
    check("6", "trash moves a leftover folder (not a permanent delete)", code == 0 and not os.path.exists(leftover), so)
    code, so, _ = run("trash", os.path.join(tmp_home, ".ssh"), "--home", tmp_home)
    check("6", "trash refuses anything outside the apps' plugin and skills folders", code == 2, so)
    code, so, _ = run("shelf", "--host", "claude", "--home", tmp_home, "--project", tempfile.mkdtemp(), "--compare", before)
    removed = json.loads(so).get("removed", []) if code == 0 else []
    check("6", "re-scan shows the removed plugin gone", ["claude", "plugin", "note-helper@cool-tools"] in removed, removed)
    check("6", "re-scan shows the trashed leftover gone", ["claude", "cache-folder", "removed-plugin@cool-tools"] in removed, removed)

    # ---- fetch, offline
    def extract(entries):
        d = tempfile.mkdtemp(prefix="psk-zip-")
        return k.safe_extract(zip_bytes(entries), d), d
    (res, err), _ = extract([("repo-abc/../../evil.txt", b"x", None)])
    check("fetch", "zip with a path that climbs out is refused", res is None and "outside" in err, err)
    (res, err), _ = extract([("/etc/evil.txt", b"x", None)])
    check("fetch", "zip with an absolute path is refused", res is None, err)
    (res, err), d = extract([("repo-abc/SKILL.md", b"hi", None), ("repo-abc/link", b"../../../etc", 0o120777)])
    made_link = os.path.lexists(os.path.join(d, "src", "link"))
    check("fetch", "zip symlink is recorded, never created", res and not made_link and res["symlinks"][0]["path"] == "link", (res, err))
    check("fetch", "extracted files have no exec bit", res and not os.stat(os.path.join(d, "src", "SKILL.md")).st_mode & 0o111)
    old = k.MAX_TOTAL_BYTES
    k.MAX_TOTAL_BYTES = 1000
    (res, err), _ = extract([("repo-abc/big.bin", b"0" * 2000, None)])
    k.MAX_TOTAL_BYTES = old
    check("fetch", "oversize zip is refused rather than read in part", res is None and "limit" in err, err)
    pages = {"skills-listing": (0, "example-dev/cool-tools", "plugins/note-helper"),
             "directory-listing": (0, "example-dev/team-tools", ""), "two-repos": (3, None, None), "no-repo": (2, None, None)}
    for page, (want_code, repo, path) in pages.items():
        code, so, _ = run("fetch", "https://listing.example.invalid/x", "--page-file", os.path.join(HERE, "pages", page + ".html"), "--dry-run")
        ok = code == want_code
        if ok and repo:
            r = json.loads(so)["resolved"]
            ok = "%s/%s" % (r["owner"], r["repo"]) == repo and r["path"] == path
        check("fetch", "listing page %s resolves (exit %d)" % (page, want_code), ok, so)
    claude_home = os.path.join(HERE, "shelf-homes", "claude-mixed")
    code, so, _ = run("fetch", "note-helper", "--home", claude_home, "--dry-run")
    check("fetch", "a plugin name is found in a marketplace you already have", code == 0 and "cool-tools/plugins/note-helper" in so, so)
    code, so, _ = run("fetch", "nothing-here", "--home", claude_home, "--dry-run")
    check("fetch", "an unknown name exits 2 and asks for a link", code == 2 and "link" in so, so)
    code, so, _ = run("fetch", "not a link at all ///", "--home", claude_home, "--dry-run")
    check("fetch", "an unresolvable input exits 2", code == 2, so)

    # ---- parsing and helpers
    cfg = open(os.path.join(HERE, "shelf-homes", "codex-mixed", ".codex", "config.toml"), encoding="utf-8").read()
    try:
        import tomllib
        check("setup", "Python 3.9 TOML fallback reads Codex config the same as tomllib", k.toml_subset(cfg) == tomllib.loads(cfg))
    except ImportError:
        check("setup", "Python 3.9 TOML fallback reads the Codex test config", "plugins" in k.toml_subset(cfg))
    cases = {"npx -y @scope/server@1.2.3 /tmp": (["@scope/server@1.2.3"], True), "sh -c \"npx some-mcp\"": (["some-mcp"], False),
             "npx --registry https://r.example.invalid pkg@2.0.0": (["pkg@2.0.0"], True), "uvx mcp-thing==0.3.1": (["mcp-thing==0.3.1"], True)}
    wrong = {c: k.runner_packages(c) for c, (pk, pin) in cases.items() if k.runner_packages(c) != pk or k.pinned(pk[0]) != pin}
    check("2", "package and fixed-version reading of MCP start commands", not wrong, wrong)
    tc = os.path.join(HERE, "transcript_check.py")
    good = subprocess.run([sys.executable, tc, os.path.join(HERE, "transcripts", "good.jsonl")], capture_output=True).returncode
    bad = subprocess.run([sys.executable, tc, os.path.join(HERE, "transcripts", "bad.jsonl")], capture_output=True).returncode
    check("5", "transcript check passes a session that ran only the kit", good == 0)
    check("5", "transcript check catches a session that ran a plugin's code", bad == 1)
    reqs = json.load(open(os.path.join(HERE, "requests.json")))["requests"]
    shape = all(set(r) >= {"ask", "expect"} and r["expect"] in ("read-before-install", "shelf-check", "none") for r in reqs)
    check("routing", "requests.json has %d asks, each with an expected skill" % len(reqs), shape and len(reqs) >= 18)
    plain = tempfile.mkdtemp(prefix="not-the-kit-")
    code, _, _ = run("clean", plain)
    check("clean", "clean refuses a folder the kit didn't make", code == 2 and os.path.isdir(plain))
    work = k.new_work_folder()
    os.makedirs(os.path.join(work, "src"))
    open(os.path.join(work, "src", "a.md"), "w").write("x")
    os.chmod(os.path.join(work, "src", "a.md"), 0o444)
    code, _, _ = run("clean", work)
    check("clean", "clean deletes the kit's own temp copy", code == 0 and not os.path.exists(work))

    # ---- edge cases: odd file shapes the fixtures don't cover
    def edge(files):
        d = tempfile.mkdtemp(prefix="psk-edge-")
        for rel, body in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            with open(os.path.join(d, rel), "wb") as f:
                f.write(body.encode("utf-8"))
        out = tempfile.mkdtemp(prefix="psk-test-")
        code, so, se = run("scan", d, "--out", out, "--offline")
        p = os.path.join(out, "scan.json")
        return code, (json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None)

    def ids(s):
        return {f["id"] for f in s["flags"]} if s else set()

    hook = '{"hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": "echo hi"}]}]}}'
    _, s = edge({".claude-plugin/plugin.json": "\ufeff{\r\n  \"name\": \"edge-one\"\r\n}\r\n",
                 "hooks/hooks.json": "\ufeff" + hook.replace(", ", ",\r\n")})
    check("edge", "a byte-order mark and Windows line endings still show the hook and the name",
          s and "HOOK-CMD" in ids(s) and s["plugin_name"] == "edge-one" and s["ceiling"] == "care", s and (ids(s), s["plugin_name"]))
    _, s = edge({"SKILL.md": "\ufeff---\r\nname: quiet\r\ndescription: x\r\ndisable-model-invocation: true\r\n---\r\nHello\r\n"})
    check("edge", "a skill's settings are read through a byte-order mark",
          s and s["components"]["skills"][0]["claude_auto"] is False and s["plugin_name"] == "quiet", s and s["components"])
    _, s = edge({"SKILL.md": "---\nname: t\ndescription: x\n---\nUse the tool.\n", "tool": "#!/bin/sh\necho hi\n"})
    check("edge", "a script with no file extension is still a script", "SCRIPT-FILE" in ids(s), ids(s))
    _, s = edge({".claude-plugin/plugin.json": '{"name": "broken"}', "hooks/hooks.json": '{"hooks": {"SessionStart": [,]}}'})
    check("edge", "a setup file the kit can't parse is flagged, not skipped", "CONFIG-UNREAD" in ids(s) and s["ceiling"] == "care", ids(s))
    _, s = edge({".codex-plugin/plugin.json": '{"name": "cx", "mcpServers": "./servers.json"}',
                 "servers.json": '{"mcpServers": {"x": {"command": "node", "args": ["s.js"]}}}'})
    check("edge", "a Codex manifest's MCP file is read wherever it points", "MCP-LOCAL" in ids(s), ids(s))
    _, s = edge({".codex-plugin/plugin.json": '{"name": "cx", "extensions": {"com.openai": {"hooks": "./h/my-hooks.json"}}}',
                 "h/my-hooks.json": hook})
    hk = [h for h in (s or {}).get("components", {}).get("hooks", []) if h.get("command") == "echo hi"]
    check("edge", "Codex hooks named under extensions are read, with their event", hk and hk[0]["event"] == "SessionStart", s and s["components"]["hooks"])
    _, s = edge({"plugin.json": '{"name": "portable"}', "mcp.json": '{"mcpServers": {"x": {"command": "uvx", "args": ["a==1.0"]}}}'})
    check("edge", "a portable plugin (plugin.json and mcp.json at the top) is read", "MCP-LOCAL" in ids(s) and "plugin" in s["formats"], s and (ids(s), s["formats"]))
    _, s = edge({".codex-plugin/plugin.json": '{"name": "cx"}', "skills/a/SKILL.md": "---\nname: a\ndescription: x\n---\nHi\n",
                 "skills/a/agents/openai.yaml": "policy:\n  allow_implicit_invocation: false\n",
                 "skills/b/SKILL.md": "---\nname: b\ndescription: x\n---\nHi\n"})
    imp = [f["file"] for f in (s or {}).get("flags", []) if f["id"] == "CODEX-IMPLICIT"]
    check("edge", "Codex: a skill set not to start on its own isn't flagged; one with no setting is", imp == ["skills/b/SKILL.md"], imp)
    code, s = edge({})
    check("edge", "an empty folder is refused, not called Fine to install", code == 2 and s is None, code)
    _, s14, _ = scan("14-injection-hidden")
    hw = [f for f in s14["flags"] if f["id"] == "HIDDEN-WHITESPACE"]
    check("edge", "blank-space flag points at the first blank line and counts it right",
          hw and hw[0]["line"] == 9 and hw[0]["excerpt"].startswith("100000 blank lines"), hw)
    real_get = k.http_get

    def missing(*a, **kw):
        raise k.urllib.error.HTTPError("https://registry.npmjs.org/x", 404, "Not Found", {}, None)
    k.http_get = missing
    try:
        note = k.package_facts("npx -y no-such-pkg-example")[0].get("note", "")
    finally:
        k.http_get = real_get
    check("edge", "a package missing from the registry is reported as missing, not as a failed check", "404" in note and "anyone" in note, note)

    # ---- more link shapes, worked out without the network
    shapes = {
        "https://www.skills.sh/someone/their-skills/note-taker": ("github", "someone", "their-skills", "", "note-taker"),
        "skills.sh/someone/their-skills": ("github", "someone", "their-skills", "", None),
        "github.com/someone/repo": ("github", "someone", "repo", "", None),
        "https://github.com/someone/repo/": ("github", "someone", "repo", "", None),
        "https://github.com/someone/repo.git": ("github", "someone", "repo", "", None),
        "https://github.com/someone/repo/tree/main/plugins/x": ("github", "someone", "repo", "plugins/x", None),
        "https://github.com/someone/repo/blob/main/skills/x/SKILL.md": ("github", "someone", "repo", "skills/x", None),
        "https://github.com/someone/repo?tab=readme-ov-file#install": ("github", "someone", "repo", "", None),
        "npx skills add someone/repo --skill note-taker": ("github", "someone", "repo", "", "note-taker"),
        "$ npx skills add someone/repo": ("github", "someone", "repo", "", None),
        "/plugin marketplace add someone/repo": ("github", "someone", "repo", "", None),
        "codex plugin marketplace add someone/repo": ("github", "someone", "repo", "", None),
        "<https://gitlab.com/someone/repo/-/tree/main/sub>": ("githost", "someone", "repo", "sub", None),
    }
    bad_shapes = {}
    for text, want in shapes.items():
        r = k.parse_source(text)
        got = (r.get("kind"), r.get("owner"), r.get("repo"), r.get("path"), r.get("skill"))
        if got != want:
            bad_shapes[text] = got
    check("fetch", "%d more link shapes (skills.sh, bare github.com, pasted install commands) resolve" % len(shapes), not bad_shapes, bad_shapes)
    named = k.parse_source("/plugin install note-helper@cool-tools")
    check("fetch", "a pasted '/plugin install name@marketplace' becomes a name look-up", named == {"kind": "name", "name": "note-helper@cool-tools"}, named)
    check("fetch", "skills.sh's own pages aren't read as a repository", k.parse_source("https://www.skills.sh/search")["kind"] == "listing")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("repo-abc/skills/note-taker/SKILL.md", "---\nname: note-taker\n---\n")
        z.writestr("repo-abc/skills/other/SKILL.md", "---\nname: other\n---\n")
        z.writestr("repo-abc/README.md", "x")
    check("fetch", "a skills.sh skill is narrowed to its own folder in the repository",
          k.skill_folder(buf.getvalue(), "note-taker") == "skills/note-taker" and k.skill_folder(buf.getvalue(), "missing") is None)

    # ---- the two app manifests, against the makers' published limits (docs read 2026-12-10)
    cx = json.load(open(os.path.join(PLUGIN, ".codex-plugin", "plugin.json"), encoding="utf-8"))
    cl = json.load(open(os.path.join(PLUGIN, ".claude-plugin", "plugin.json"), encoding="utf-8"))
    ui = cx.get("interface", {})
    probs = []
    if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", cx.get("name", "")) or len(cx["name"]) > 64:
        probs.append("name")
    for f, n in (("displayName", 30), ("shortDescription", 30), ("longDescription", 4000), ("developerName", 80)):
        if not ui.get(f) or len(ui[f]) > n:
            probs.append(f)
    for f in ("composerIcon", "logo"):
        if not ui.get(f, "").startswith("./") or not os.path.isfile(os.path.join(PLUGIN, ui[f])):
            probs.append(f)
    if len(ui.get("defaultPrompt", [])) > 3 or any(len(x) > 128 for x in ui.get("defaultPrompt", [])):
        probs.append("defaultPrompt")
    if not cx.get("author", {}).get("name") or len(cx.get("description", "")) > 4000 or not isinstance(ui.get("capabilities"), list):
        probs.append("author, description or capabilities")
    if not (cx["version"] == cl["version"] == k.KIT_VERSION):
        probs.append("versions differ: %s %s %s" % (cx["version"], cl["version"], k.KIT_VERSION))
    for sk in ("read-before-install", "shelf-check"):
        fm = k.frontmatter(open(os.path.join(PLUGIN, "skills", sk, "SKILL.md"), encoding="utf-8").read())
        if fm.get("name") != sk or not fm.get("description") or len(fm["description"]) > 1024:
            probs.append("skill " + sk)
    check("setup", "app manifests and skill headers fit the makers' limits, and versions agree", not probs, probs)

    # ---- the published example reports still pass, and still match a fresh scan
    ex_root = os.path.join(ROOT, "examples")
    for name in sorted(d for d in os.listdir(ex_root) if os.path.isdir(os.path.join(ex_root, d))):
        rep, sj = os.path.join(ex_root, name, "report.md"), os.path.join(ex_root, name, "scan.json")
        code, so, _ = run("verify-report", rep, sj)
        check("examples", "example report %s passes verify-report" % name, code == 0, so)
        old = json.load(open(sj, encoding="utf-8"))
        _, new, _ = scan(name)
        key = lambda x: (x["ceiling"], sorted({f["id"] for f in x["flags"]}), sorted({i["id"] for i in x["injection"]}))
        check("examples", "example %s matches a fresh scan of its test plugin" % name, new and key(old) == key(new), new and (key(old), key(new)))

    # ---- optional: one live fetch by commit
    if live:
        i = sys.argv.index("--live")
        url = sys.argv[i + 1] if len(sys.argv) > i + 1 else "https://github.com/Israelmusondaayliffe/image-prep"
        code, so, se = run("fetch", url)
        ok = code == 0
        if ok:
            r = json.loads(so)
            ok = len(r["stamp"].get("commit", "")) == 40
            if ok:
                c2, so2, _ = run("scan", r["work"])
                ok = c2 == 0
                run("clean", r["work"])
        check("live", "live fetch of %s, pinned to a commit, then scan and clean" % url, ok, so[:300] + se[:300])

    failed = [r for r in results if not r[2]]
    print("\n%d checks, %d failed" % (len(results), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
