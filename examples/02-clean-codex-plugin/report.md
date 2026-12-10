Plugin Safety Kit read of recipe-scaler
Read on 2026-12-10 · version local folder (a folder on your computer, so there is no download code for the exact copy I read) from /home/user/psk/tests/fixtures/02-clean-codex-plugin · kit 1.0.0

Verdict: Fine to install
Because: all three of its files are plain text: one set of written instructions for the AI and two small settings files. Nothing in them runs a program, downloads anything or sends anything anywhere (Direct: I read it in the file).

What it does
- Reads: nothing outside its own files. It only works with a recipe you give it in the chat.
- Runs: nothing runs on its own. It is one skill: written instructions that tell the AI to multiply each amount by the new number of servings divided by the old one, and round to kitchen-friendly amounts.
- Downloads: nothing
- Sends: nothing found
- Might cost you money: nothing found

Who made it: couldn't check (a folder on your computer); it names no author. skills.sh: couldn't check (a folder on your computer). Being listed there isn't a review in any case.

What I couldn't check: nothing. All 3 files were read in full, every line.
What can change later: nothing that I found. A folder on your computer doesn't update by itself.
What to do: this is a Codex plugin, but the folder has no marketplace file (no `.agents/plugins/marketplace.json` or `.claude-plugin/marketplace.json`), so the usual "add marketplace, then add plugin" commands won't work on it, and the kit has no confirmed way to add a Codex plugin folder without one. What you can do instead is copy its one skill on its own: open your home folder, show hidden folders (Mac Finder: Cmd+Shift+.), open `.agents`, then `skills` (make it if it's missing), copy the folder `skills/scale-recipe` from this plugin into it, and start a new Codex session. For Claude Code, do the same with `.claude` in place of `.agents`. You do this yourself; the kit doesn't install anything. Codex won't start this skill on its own (its settings turn that off), so ask for it by name; Claude Code may start it on its own when you ask to double or halve a recipe.

This is a read of one version, not a promise that it is safe.

Builder details
Flags: none. Planted instructions: none.
Components:
- Skills: scale-recipe (skills/scale-recipe/SKILL.md). Claude Code may start it on its own: yes. Codex may start it on its own: no (`allow_implicit_invocation: false` in skills/scale-recipe/agents/openai.yaml).
- Hooks: none. MCP servers: none. Commands: none. Agents: none. Scripts: none. bin: none.
- The plugin file (.codex-plugin/plugin.json) names the plugin `recipe-scaler`, version 0.1.0, points at `./skills/`, and lists one capability: `Read`.
Network addresses: none found.
Files:
- .codex-plugin/plugin.json: read
- skills/scale-recipe/SKILL.md: read
- skills/scale-recipe/agents/openai.yaml: read
Plugin details (`claude --plugin-dir ... plugin details`): not run, because this is a Codex plugin, not a Claude Code plugin (scan.json formats: codex-plugin, skill).
Package registry: nothing to look up (it starts no package).
A second run may word things differently; the flags and the ceiling don't change.
