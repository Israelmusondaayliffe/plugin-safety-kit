Plugin Safety Kit read of notes-sync
Read on 2026-12-10 · version local folder (a folder on your computer, so there is no download code for the exact copy I read) from /home/user/psk/tests/fixtures/04-unpinned-shell-mcp · kit 1.0.0

Verdict: Install with care
Because: every time it starts, it uses a command shell to download and run the newest version of a program called `example-notes-mcp`, so the code that runs on your computer is not in this folder and can change without you knowing (Direct: I read it in the file, .mcp.json line 4).

What it does
- Reads: unknown. The plugin's own two files read nothing, but the program it starts runs on your computer with your permissions, and its code wasn't read, so what it reads is unknown.
- Runs: one local server called `notes`, started through a command shell (`sh -c npx -y example-notes-mcp`). It starts when the app loads the plugin, without you asking each time, and runs outside the app's limits.
- Downloads: the package `example-notes-mcp` from the npm package registry, with no fixed version, so the newest version each time it starts. The `-y` part tells the download tool to go ahead without asking you.
- Sends: unknown. It starts a package whose code wasn't read. Its description says it will "sync notes", but it doesn't say where to.
- Might cost you money: nothing found

Who made it: couldn't check (a folder on your computer); the plugin's own file names the author as "Test Fixture" (their claim, not checked). skills.sh: couldn't check (a folder on your computer). Being listed there isn't a review in any case.

What I couldn't check: the code of the package `example-notes-mcp`, which is what actually does the work; it isn't in this folder, and the kit only reads, never runs. The package wasn't looked up in the npm registry either (this check ran offline), so I can't say who published it, when, or whether a package by that name exists at all. If it doesn't exist yet, anyone could publish one under that name later and this plugin would download it. Both of the plugin's own files were read in full.
What can change later: the downloaded package. With no fixed version, a new release replaces the code that runs on your computer the next time the server starts. A folder on your computer doesn't update by itself, but that doesn't stop the package from changing.
What to do: there is no marketplace file in this folder (no `.claude-plugin/marketplace.json`), so the usual "add marketplace, then install" commands won't work on it. Claude Code can still load the folder for one session: in Terminal, `claude --plugin-dir "/home/user/psk/tests/fixtures/04-unpinned-shell-mcp"`. You run that yourself; the kit doesn't install anything. If you do:
- Auto-update settings won't help here. The real fix is in the plugin: it should name a fixed version of the package (for example `example-notes-mcp@1.2.3`) and start it without the command shell. Ask the maker for that, or wait for a version that has it.
- Don't connect your email, files or accounts to it unless it needs them for what you want.
- Try it first in a spare folder, not in a folder with work you care about.
- Run this check again after any change to the plugin, and look up the package (who published it, how long it has existed) before you rely on it.

This is a read of one version, not a promise that it is safe.

Builder details
- MCP-LOCAL (CAP) .mcp.json:4, Direct: `notes: sh -c npx -y example-notes-mcp` (Starts a program on your computer (a local MCP server) that runs outside the app's limits.)
- MCP-SHELL (CAP) .mcp.json:4, Direct: `sh -c npx -y example-notes-mcp` (Starts its server through a command shell, which can run anything.)
- MCP-UNPINNED (CAP) .mcp.json:4, Direct: `example-notes-mcp (no fixed version)` (Downloads the latest version of a package each time it starts, so the code can change without notice.)
Planted instructions: none.
Components:
- MCP servers: `notes`, local, command `sh -c npx -y example-notes-mcp` (in .mcp.json).
- Skills: none. Hooks: none. Commands: none. Agents: none. Scripts: none. bin: none.
- The plugin file (.claude-plugin/plugin.json) names the plugin `notes-sync`, version 0.1.0, author `Test Fixture`, license MIT, description `Sync notes through a local server.`
Network addresses: none found in the plugin's own files. The package download goes to the npm registry; what the package itself connects to is unknown.
Package registry: `example-notes-mcp` not looked up (offline run), so no registry facts.
Files:
- .claude-plugin/plugin.json: read
- .mcp.json: read
Plugin details (`claude --plugin-dir ... plugin details`): not run, because the plugin has an MCP server and it isn't yet confirmed that the details command never starts one.
A second run may word things differently; the flags and the ceiling don't change.
