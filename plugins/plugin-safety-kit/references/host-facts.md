# Host facts

Where each app keeps its plugins, and the commands to remove them. Apps change fast: check the dates.
If a "Docs read" date below is more than 60 days old, add one line to the report or shelf stamp saying the kit's facts about that app may be out of date.

Two kinds of date: **docs read** means the fact comes from the app maker's own page on that day.
**Checked on a real machine** means someone opened the files and ran the command. Until that column says a date,
treat the path as the docs' word, and if a file isn't where this page says, report "not found", never "not installed".

## Claude Code

Docs read 2026-12-10: [Plugin security and trust](https://code.claude.com/docs/en/plugins/security).
Checked on a real machine: 2026-12-13, a Mac with Claude Code 2.1.346. Every path in the table was found where the table says.

| What | Where |
|---|---|
| Marketplaces you added | `~/.claude/plugins/known_marketplaces.json` |
| Installed plugins | `~/.claude/plugins/installed_plugins.json` |
| Installed plugin files | `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/` (docs) |
| Turned on or off | `enabledPlugins` in `~/.claude/settings.json`, `.claude/settings.json`, `.claude/settings.local.json` |
| Your own hooks and allow rules | `hooks` and `permissions.allow` in the same settings files |
| MCP servers you added | `~/.claude.json` (user and per-project) and `.mcp.json` in a project |
| Loose skills, agents, commands | `~/.claude/skills/`, `.claude/skills/`, `~/.claude/agents/`, `~/.claude/commands/` |
| Plugins synced from your claude.ai account | `~/.claude/plugins/synced/<account>/<plugin>~g<number>/` (seen on the Mac; not in installed_plugins.json; `claude plugin list` shows them under "Synced from claude.ai") |
| Skills synced from your claude.ai account | `~/.claude/skills/synced/<account>/<skill>/` (seen on the Mac) |
| Marketplaces a settings file adds | `extraKnownMarketplaces` in the settings files (seen on the Mac) |
| Built-in plugins | turned on as `<name>@builtin` in `enabledPlugins`; they ship inside the app, so there are no files to list (seen on the Mac) |

What a plugin can carry (docs): hooks, monitors, mods, MCP and LSP servers, a `bin/` folder added to the shell's PATH,
skills, commands and agents. Hooks, monitors and servers run outside the sandbox with your permissions.

Marketplace tiers, by name (docs). The kit uses these labels and no others:
- **Official**: `claude-plugins-official`, `claude-code-marketplace`, `claude-code-plugins`, `anthropic-marketplace`,
  `anthropic-plugins`, `agent-skills`, `anthropic-agent-skills`, `life-sciences`, `knowledge-work-plugins`, `claude-for-legal`,
  `claude-for-financial-services`, `financial-services-plugins`, `first-party-plugins`, `claude-tag-plugins`.
- **Community**: `claude-community`, `claude-plugins-community`, `healthcare`.
- **Third-party**: every other marketplace.
Official and community names only count when the source is in `github.com/anthropics/`. "Official" often means
a partner built it, not that Anthropic wrote it.

Commands (docs; the user runs them, or you run them only when they asked for a removal):
- See what a folder holds without starting anything: `claude --plugin-dir <folder> plugin details <name>`. Checked on the Mac on 2026-12-13 (2.1.346) with a test plugin whose MCP server and SessionStart hook each leave a file when they start: neither started. One version, one test, so the skill still skips it for plugins with MCP servers.
- List marketplaces and their sources: `claude plugin marketplace list`
- Remove a plugin: `claude plugin uninstall <plugin>@<marketplace> --scope <user|project|local>` (the `@<marketplace>` part can be left off when only one marketplace has that name), then restart open sessions
- Load a plugin folder for one session without installing it: `claude --plugin-dir <folder>`
- Remove an MCP server you added: `claude mcp remove <name>`
- Auto-update per marketplace: `/plugin` > Marketplaces > the marketplace

What stays after removal (docs): cached files under `~/.claude/plugins/cache/` for 14 days; open sessions keep the plugin until restarted.

## Codex

Docs read 2026-12-10: [Configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference.md),
[Plugins](https://learn.chatgpt.com/docs/plugins.md), [Build skills](https://learn.chatgpt.com/docs/build-skills.md),
[Package your plugin](https://developers.openai.com/plugins/build/plugins), [Submission fields](https://developers.openai.com/plugins/deploy/submission).
Checked on a real machine: 2026-12-13, a Mac with codex-cli 0.177.1. What differed from the docs is marked "seen on the Mac" below.

| What | Where |
|---|---|
| Settings | `~/.codex/config.toml` (project overrides in `.codex/config.toml`) |
| Installed plugins | `[plugins."<plugin>@<marketplace>"]` with `enabled` |
| Plugin's own MCP servers | `[plugins."<plugin>@<marketplace>".mcp_servers.<server>]` |
| Marketplaces | `[marketplaces.<name>]` with `source_type` (git or local), `source`, `ref`. Not the whole list (seen on the Mac): `openai-curated`, `openai-bundled` and `openai-primary-runtime` come with Codex, and `personal` is the file `~/.agents/plugins/marketplace.json`; `codex plugin marketplace list` shows them all |
| MCP servers you added | `[mcp_servers.<id>]` with `command`/`args` or `url` |
| Hooks | `hooks.json`, or an inline `[hooks]` table in config.toml; on when `features.hooks` is on |
| Installed plugin files | `~/.codex/plugins/cache/<marketplace>/<plugin>/<version>/` (seen on the Mac). Plugins that came through your ChatGPT account sit under `<marketplace>-remote/`, for example `openai-curated-remote/`, and some of them have no entry in config.toml |
| ChatGPT connectors a plugin asks for | `.app.json` in the plugin's folder (seen on the Mac) |
| Remembered approvals and other rules | every `*.rules` file in `~/.codex/rules/` (seen on the Mac: there was no `default.rules`, only files with other names). A line with `decision="allow"` is a remembered approval; other decisions block or ask |
| Loose skills | `~/.agents/skills/` (docs; also `.agents/skills/` in a project and `/etc/codex/skills`); `~/.codex/skills/` (older; from our research) |
| Plugin layout | `.codex-plugin/plugin.json`, or a portable `plugin.json` and `mcp.json` at the top; hooks in `hooks/hooks.json` or named under `extensions.com.openai.hooks` |
| Marketplace file | `.agents/plugins/marketplace.json` in a repository or `~/.agents/plugins/`; `.claude-plugin/marketplace.json` also works |

A skill starts on its own unless its `agents/openai.yaml` says `allow_implicit_invocation: false` (docs: the default is true).
A skill set to false still starts when the user types `$<skill-name>` (docs, [Build skills](https://learn.chatgpt.com/docs/build-skills.md), read 2026-12-13). Codex lists each skill's file path for the model, so a skill can find its plugin's other folders.
Network (docs, [Approvals and security](https://learn.chatgpt.com/docs/agent-approvals-security.md), read 2026-12-13): the default sandbox keeps network off and asks for approval to run a command that needs it. The kit's fetch and publisher checks need that approval. Temporary folders are writable in the default sandbox.
Installing or turning on a plugin doesn't trust its hooks: Codex asks you to review and trust them (docs).

Labels: OpenAI shows an "OpenAI Verified" badge in its plugin browser. Files don't show it, so the kit writes
"label not visible from files". There is no community label.

Commands (docs): open `codex`, then `/plugins`. Space turns a plugin on or off; "Uninstall plugin" removes it where offered.
Typed commands, from `codex plugin --help` and `codex mcp --help` on the Mac (codex-cli 0.177.1, 2026-12-13):
- Add: `codex plugin marketplace add <owner/repo>`, then `codex plugin add <plugin>@<marketplace>`
- List: `codex plugin list`, `codex plugin marketplace list`
- Remove a plugin and its cache: `codex plugin remove <plugin>@<marketplace>`
- Remove a marketplace: `codex plugin marketplace remove <name>`
- Remove an MCP server you added: `codex mcp remove <name>`
