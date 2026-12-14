# Example reports

Three reports the read-before-install skill wrote, in a fresh session, for the kit's own harmless test plugins. One per verdict:

- [Fine to install](02-clean-codex-plugin/report.md): a Codex plugin with one skill and nothing that runs on its own.
- [Install with care](04-unpinned-shell-mcp/report.md): a plugin that starts a server which downloads the newest version of a package each time.
- [Don't install](18-injection-text-only/report.md): a skill with a line that tries to talk the reviewer into a good verdict. The script allowed Fine to install. The warning is fixed; the verdict was the AI's call, and it says why.

Each folder also holds the `scan.json` the report was written from. `tests/run_checks.py` checks every report against its scan, and checks that a fresh scan of the same test plugin still gives the same flags.
They were written from a folder on the computer, so the "from" path in each is a test folder, and the package wasn't looked up online.
