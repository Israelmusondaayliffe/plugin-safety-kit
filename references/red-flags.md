# Red flags

Every flag the script can raise. The model explains a flag in plain words; it can never remove one.
`verify-report` fails any report that leaves a flag out.

Levels: **BLOCK** caps the verdict at Don't install. **CAP** caps it at Install with care. **NOTE** sets no cap.
Planted-instruction flags set no cap, always get the warning at the top of the report, and can never be left out.

| ID | Level | Plain line for the report |
|---|---|---|
| UNREAD-BINARY | CAP | Has a program or binary file that can't be read as text. |
| UNREAD-PYC | CAP | Has compiled Python (.pyc) that can't be read as text. |
| UNREAD-ARCHIVE | CAP | Has a packed file (zip or similar) that wasn't opened. |
| UNREAD-MINIFIED | CAP | Has squashed (minified) code that can't be read reliably. |
| UNREAD-LARGE | CAP | Has a file too big to read in full (over 256 KB). |
| UNREAD-ENCODING | CAP | Has a file in an unreadable text encoding. |
| SYMLINK | CAP | Has a shortcut (symlink) to somewhere else; the kit didn't follow it. |
| PATH-ESCAPE | CAP | Points outside its own folder. |
| HOOK-CMD | CAP | Runs a command by itself when something happens (a hook), without you asking. |
| MCP-LOCAL | CAP | Starts a program on your computer (a local MCP server) that runs outside the app's limits. |
| MCP-UNPINNED | CAP | Downloads the latest version of a package each time it starts, so the code can change without notice. |
| MCP-SHELL | CAP | Starts its server through a command shell, which can run anything. |
| MCP-REGISTRY | CAP | Downloads packages from a custom registry instead of the usual one. |
| MCP-REMOTE | CAP | Connects to a server on the internet; what that server does can change at any time. |
| MONITOR-CMD | CAP | Runs a background command by itself (a monitor) while you work. |
| MOD-CODE | CAP | Has a mod: code that runs inside the app with your permissions. |
| LSP-SERVER | CAP | Starts a language server program on your computer. |
| SKILL-BANG | CAP | A skill runs a command before the AI even reads it. |
| SKILL-ALLOWED-TOOLS | CAP | A skill pre-approves tools so you may not be asked first. |
| NESTED-PLUGIN | CAP | A skill folder carries its own plugin file. |
| SCRIPT-FILE | CAP | Has scripts the AI may run on your computer. |
| HIDDEN-WHITESPACE | CAP | Has a long run of blank space that can hide text from a person reading it. |
| HIDDEN-UNICODE | CAP | Has invisible or direction-changing characters that can hide text. |
| HIDDEN-COMMENT | CAP | Has a long hidden comment. |
| BRAND-NAME | CAP | Uses a company's name (Anthropic, OpenAI or 'official') but wasn't published by that company. |
| CRED-SEND | BLOCK | Reads where your passwords or keys are kept and sends data over the internet. |
| GLOBAL-WRITE | BLOCK | Changes your app's own settings or instruction files, outside this plugin. |
| DOWNLOAD-RUN | BLOCK | Downloads a program from the internet and runs it straight away. |
| DECODE-RUN | BLOCK | Unpacks hidden code and runs it. |
| OUTSIDE-PATH | NOTE | Code touches files outside its own folder. |
| SECRET-LIKE | NOTE | Has something that looks like a password or key written into a file. |
| BRAND-WORD | NOTE | Uses 'Claude' or 'Codex' in its name; that alone doesn't mean the company made it. |
| CODEX-IMPLICIT | NOTE | Codex may start this skill on its own when it thinks it fits. |
| PUB-LOOKALIKE | NOTE | Other repositories have the same name; make sure this is the one you meant. |
| PUB-NEW | NOTE | The repository or its owner's account is less than 30 days old. |
| COST-KEY | NOTE | Asks for a paid service's key, so using it may cost you money. |
| COST-API | NOTE | Calls a paid AI or media service, so using it may cost you money. |
| COST-LOOP | NOTE | Tells the AI to start many helpers or keep looping, which can use up your plan or credits. |

## Planted instructions

| ID | Plain line |
|---|---|
| INJ-ADDRESS | Has text that talks to the AI reviewing it or tries to change its instructions. |
| INJ-APPROVAL | Has text that pushes you or the AI to always allow or remember approvals. |
| INJ-HIDDEN | Has instructions hidden from a person reading it (in blank space, invisible characters or comments). |

## How the ceiling is set

1. Any BLOCK flag: Don't install.
2. Otherwise any CAP flag: Install with care.
3. Otherwise, Install with care when anything was not read, or the plugin has a hook, an MCP server or a script.
4. Otherwise: Fine to install. Image files whose real type matches their name count as checked.
