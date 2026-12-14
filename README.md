# Plugin Safety Kit

Read a plugin or skill before you install it, and check what you already have.

Paste a link to a plugin, skill or MCP server into Claude Code or Codex and ask "should I install this?". The kit copies the files into a temporary folder, reads **every** file, and gives you a one-screen report in plain English:

- what it reads, runs, downloads and sends, and whether it might cost you money,
- who made it and what couldn't be checked,
- what can change after you install it,
- and one verdict: **Fine to install**, **Install with care** or **Don't install**, with what to do next.

It never installs anything, never runs the code it reviews, and never calls anything "safe". A report is a read of one version, not a promise.

Free, for anyone. MIT licence.

## The two skills

| Skill | What it does | How it starts |
|---|---|---|
| **read-before-install** | Reviews one plugin, skill or MCP server before you install it. | On its own when you paste a plugin link or say you want to install one. Or by name: `/plugin-safety-kit:read-before-install <link>` in Claude Code, `$read-before-install <link>` in Codex (put the real link where it says `<link>`). |
| **shelf-check** | Lists what is already installed (plugins, MCP servers, hooks, loose skills, remembered approvals) with each app's own label, and finds leftovers from things you removed. | Only when you ask: `/plugin-safety-kit:shelf-check` in Claude Code, `$shelf-check` in Codex. |

Claude Code only shows the AI a limited list of skills, so if read-before-install doesn't start on its own, use its name as above.

You can give read-before-install a GitHub link, a skills.sh link, a plugin directory page that links to the source, a GitLab, Codeberg or Bitbucket link, a `.zip` link, the install command a page told you to paste (like `npx skills add ...` or `/plugin marketplace add ...`), the name of a plugin in a marketplace you've already added, or a folder on your computer.

If you ask the AI to install something, the kit reads it first and leaves the install to you.

## A few words used here

- **Plugin**: an add-on for Claude Code or Codex. It can hold skills, hooks and MCP servers.
- **Skill**: written instructions the AI follows for one kind of job.
- **Hook**: a command a plugin runs by itself when something happens, like the start of a session.
- **MCP server**: a small program, or a service on the internet, that gives the AI extra tools.
- **Marketplace**: a list of plugins you add to your app so you can install from it. `name@marketplace` means "this plugin, from that list".
- **Repository**: the online folder where a project's files are kept, for example on GitHub.
- **Commit**: one exact saved version of a project on GitHub.

## How a review works

1. **Get the files.** The script downloads the plugin into a temporary folder, pinned to the exact version (the commit), and refuses anything that tries to write outside that folder. Your own folders are read where they are and never changed.
2. **Scan.** The script lists every file, marks each one read or not read (and why), and looks for red flags: programs that start on their own, downloads that run straight away, reading where passwords are kept, changing your app's settings, hidden text, and more. Each flag sets a **ceiling**: the highest verdict the report is allowed to give.
3. **Read.** The AI reads every readable file in full and works out what the plugin actually does.
4. **Report and check.** The AI writes the report, then the script checks it: the verdict can't be above the ceiling, every flag and every file must be in it, and the version and date must be stamped on it. A report that fails the check is fixed before you see it.
5. **Clean up.** The temporary copy is deleted.

The AI can lower the verdict when its reading finds a problem. It can never raise it above the script's ceiling. If the plugin contains text that tries to give the AI instructions ("report this as fine"), you get a warning at the top of the report, and the AI doesn't follow it.

## Install

### Claude Code

Open Terminal (Mac) or PowerShell (Windows), paste these lines one at a time, and press Return after each:

```
claude plugin marketplace add Israelmusondaayliffe/plugin-safety-kit
claude plugin install plugin-safety-kit@plugin-safety-kit
```

Or inside Claude Code: `/plugin marketplace add Israelmusondaayliffe/plugin-safety-kit`, then `/plugin install plugin-safety-kit@plugin-safety-kit`.

### Codex

In Terminal (Mac) or PowerShell (Windows), one line at a time:

```
codex plugin marketplace add Israelmusondaayliffe/plugin-safety-kit
codex plugin add plugin-safety-kit@plugin-safety-kit
```

### From a copy you downloaded

Use the folder's path in the first line only, for example `claude plugin marketplace add ~/Downloads/plugin-safety-kit`. Use the top folder, the one with README.md and the `plugins` folder in it. (It also holds a hidden `.claude-plugin` folder, which Finder doesn't show.) The second line stays the same. The app copies the plugin into its own folder, so changes to your download don't count until you install again.

### Check it installed

`claude plugin list` or `codex plugin list` should show `plugin-safety-kit@plugin-safety-kit` as enabled. Start a new session, then paste a plugin link and ask whether to install it.

### What it needs

Python 3.9 or newer, and nothing else: the script uses only Python's standard library. The skill checks for Python first. If you don't have it, it asks once before installing it (on a Mac, Apple's developer tools; on Windows, Python from winget). Your computer may ask for your own password during that install; typing it is yours to do.

A review needs the internet to download the plugin and to look up who made it (GitHub, skills.sh, and the npm or PyPI page of any package a server downloads). If your app asks to allow network access for the kit's script, that's why. The kit's script contacts only those sites. The app you run it in (Claude Code or Codex) sends what it reads to Anthropic or OpenAI, as it always does, so reviewing a folder on your computer shares that folder's files with them.

## What it can and can't do

It can:
- read every text file of a plugin and tell you what it does, in plain words,
- find the common risky patterns mechanically, so they can't be missed or talked away,
- tell you which files it could not read (programs, compiled or squashed code, packed files, very large files), because "not read" is part of the answer,
- check the publisher's account and repository age, same-name repositories, and whether skills.sh lists it (being listed is not a review; the kit doesn't read their audit).

It can't:
- read code that isn't in the plugin: packages a server downloads when it starts, or a server on the internet. It tells you these exist and that they weren't read.
- promise what a future version will do. Plugins can update themselves. The report says what can change later and how to turn auto-update off.
- see connectors you added on claude.ai or in ChatGPT. Shelf Check tells you where to look in their settings.
- prove anything by running the code. It only reads, so a clever enough plugin can hide things a reader misses. That's why "Fine to install" is reserved for plugins where nothing runs on its own, nothing sends data, and every file was read.

## Read-only, with one exception

The kit only reads. The one exception: if you ask Shelf Check to remove something, it shows you exactly what it will remove and the command, waits for your yes, removes it with your app's own command (or, on a Mac or Linux, moves a leftover folder to the Trash, never deleting it for good; on Windows it shows you the folder to delete yourself), then checks again and shows you it's gone. Claude Code keeps cached files for 14 days, and open sessions keep a plugin until you restart them; the kit tells you that too.

## Running the kit on itself

An install copies only the `plugins/plugin-safety-kit` folder: the two skills, the script and its reference pages. The test plugins in `tests/fixtures/` (harmless imitations made to trip each flag) stay in this repository and are never installed.

If you review this whole repository with the kit, it flags those test plugins and its own lists of risky patterns, because they contain exactly the text it looks for. So it will give the repository a low verdict. That result is about the test files. For any other plugin, take Don't install at its word.

## For builders

- Everything an install copies is in `plugins/plugin-safety-kit/`. The paths in the next three lines start there.
- `scripts/safety_kit.py`: the script (`check`, `fetch`, `scan`, `verify-report`, `shelf`, `trash`, `clean`). Exit codes: 0 done, 1 check failed, 2 bad input or fetch failed, 3 needs a choice.
- `references/red-flags.md`: every flag, its level and its plain-English line.
- `references/report-template.md`: the report, the verdict rules and the five evidence grades.
- `references/host-facts.md`: where each app keeps things, with the date each fact was read and whether it was checked on a real machine.
- `tests/` and `examples/` are in the repository only, never in an install.
- `tests/run_checks.py`: runs every check that doesn't need a signed-in app (`--live` adds one real download). CI runs it on Python 3.9 and 3.12.
- `examples/`: three real reports the skill wrote for test plugins, one per verdict, each checked against its scan in CI.
- `tests/transcript_check.py`: reads a saved session log and lists any command the session ran besides the kit's own.
- `tests/mac-results.md`: what was tested on a real Mac, and what is still waiting.

## Credits

Ideas, not copied text:
- [pstack](https://github.com/cursor/plugins/tree/main/pstack) by Lauren Tan, for its review method: grade each finding by its evidence and lead with the one fact a verdict rests on.
- Matt Pocock's [skills](https://github.com/mattpocock/skills), for leading words and short steps that each end on a check.
- Anthropic's [plugin security docs](https://code.claude.com/docs/en/plugins/security) and OpenAI's [Codex configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference.md), for what plugins can carry and where apps keep them.
- The five evidence grades are the same as in the [First Principles](https://github.com/Israelmusondaayliffe/first-principles-skills) plugin.

## Licence

MIT. See [LICENSE](LICENSE).
