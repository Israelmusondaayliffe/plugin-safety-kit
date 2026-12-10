# Host facts

Where each app keeps its plugins, and the commands to remove them. Apps change fast: check the dates.
If a "Docs read" date below is more than 60 days old, add one line to the report or shelf stamp saying the kit's facts about that app may be out of date.

Two kinds of date: **docs read** means the fact comes from the app maker's own page on that day.
**Checked on a real machine** means someone opened the files and ran the command. Until that column says a date,
treat the path as the docs' word, and if a file isn't where this page says, report "not found", never "not installed".

## Claude Code

Docs read 2026-12-10: [Plugin security and trust](https://code.claude.com/docs/en/plugins/security).
Checked on a real machine: not yet (Mac sitting).

| What | Where |
|---|---|
| Marketplaces you added | `~/.claude/plugins/known_marketplaces.json` |
| Installed plugins | `~/.claude/plugins/installed_plugins.json` |
| Installed plugin files | `~/.claude/plugins/cache/<marketplace>/<plugin>/<version>/` (docs) |
| Turned on or off | `enabledPlugins` in `~/.claude/settings.json`, `.claude/settings.json`, `.claude/settings.local.json` |
| Your own hooks and allow rules | `hooks` and `permissions.allow` in the same settings files |
| MCP servers you added | `~/.claude.json` (user and per-project) and `.mcp.json` in a project |
| Loose skills, agents, commands | `~/.claude/skills/`, `.claude/skills/`, `~/.claude/agents/`, `~/.claude/commands/` |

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
- See what a folder holds without starting anything: `claude --plugin-dir <folder> plugin details <name>`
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
Checked on a real machine: not yet (Mac sitting).

| What | Where |
|---|---|
| Settings | `~/.codex/config.toml` (project overrides in `.codex/config.toml`) |
| Installed plugins | `[plugins."<plugin>@<marketplace>"]` with `enabled` |
| Plugin's own MCP servers | `[plugins."<plugin>@<marketplace>".mcp_servers.<server>]` |
| Marketplaces | `[marketplaces.<name>]` with `source_type` (git or local), `source`, `ref` |
| MCP servers you added | `[mcp_servers.<id>]` with `command`/`args` or `url` |
| Hooks | `hooks.json`, or an inline `[hooks]` table in config.toml; on when `features.hooks` is on |
| Installed plugin files | `~/.codex/plugins/cache/` (from our research; not on the docs pages read) |
| Remembered approvals | `~/.codex/rules/default.rules` (from our research; not on the docs pages read) |
| Loose skills | `~/.agents/skills/` (docs; also `.agents/skills/` in a project and `/etc/codex/skills`); `~/.codex/skills/` (older; from our research) |
| Plugin layout | `.codex-plugin/plugin.json`, or a portable `plugin.json` and `mcp.json` at the top; hooks in `hooks/hooks.json` or named under `extensions.com.openai.hooks` |
| Marketplace file | `.agents/plugins/marketplace.json` in a repository or `~/.agents/plugins/`; `.claude-plugin/marketplace.json` also works |

A skill starts on its own unless its `agents/openai.yaml` says `allow_implicit_invocation: false` (docs: the default is true).
Installing or turning on a plugin doesn't trust its hooks: Codex asks you to review and trust them (docs).

Labels: OpenAI shows an "OpenAI Verified" badge in its plugin browser. Files don't show it, so the kit writes
"label not visible from files". There is no community label.

Commands (docs): open `codex`, then `/plugins`. Space turns a plugin on or off; "Uninstall plugin" removes it where offered.
A typed uninstall command was not in the docs read: confirm on the Mac before giving one.
Typed commands used on a Mac on 2026-12-09 for the image-prep plugin (a real run, not this kit's own check yet):
`codex plugin marketplace add <owner/repo>`, `codex plugin add <plugin>@<marketplace>`, `codex plugin list`.
