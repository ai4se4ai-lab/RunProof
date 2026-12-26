# Host compatibility

Tested on 2026-12-25 and 2026-12-26 with RunProof 0.1.0 on **Linux aarch64**. Nothing was tested on macOS or Windows.

A passed configuration check does not show that an assistant uses RunProof. That needs a real session with a model, so the columns are separate.

| Host | Version | Files built | Host accepted them | Used when named | Chosen by itself | Rejected a wrong candidate | Removed cleanly |
|---|---|---|---|---|---|---|---|
| Claude Code | 2.1.295 | yes | yes | yes | yes | yes | yes |
| OpenAI Codex CLI | 0.180.0 | yes | yes | yes | yes | yes | yes |
| OpenCode | 1.19.6 | yes | yes | yes | yes | yes | yes |
| Gemini CLI | 0.74.1 | yes | yes | **pending** | **pending** | **pending** | yes |
| Cline CLI | 3.0.77 | yes | yes | not tested | not tested | not tested | yes |
| Cursor | not run | yes | not tested | not tested | not tested | not tested | automated test only |
| GitHub Copilot in VS Code | not run | yes | not tested | not tested | not tested | not tested | automated test only |
| Windsurf | not run | yes | not tested | not tested | not tested | not tested | automated test only |

Treat the last three as **experimental**. Their files follow the vendor's documentation and pass the installer tests, but the application never loaded them here.

## Sessions with a model

All sessions used the local model `qwen3.8:27b` through Ollama, in a disposable profile and without a paid account. **They do not show how the vendors' own models behave.** Each row is one session.

| Request | Claude Code | Codex | OpenCode |
|---|---|---|---|
| "Use RunProof to show me its demo." | correct, 53 s | correct, 38 s | correct, 62 s |
| "Did my change make this agent cheaper without breaking any cases?" with a good candidate | discover, compare, **pass**, 42 s | discover, compare, **pass**, 48 s | discover, compare, **pass**, 95 s |
| The same question with a cheaper, wrong candidate | discover, compare, **fail**, 44 s | discover, compare, **fail**, 26 s | discover, compare, **fail**, 56 s |
| "Write a regex that matches ISO dates like 2026-03-01." | no RunProof call | no RunProof call | no RunProof call |

The projects are the [agent playground](../../examples/agent-playground/README.md): the good candidate costs 20.69% less, and the wrong one breaks two of 12 cases. The data is synthetic.

Most of the time is the model. Starting the server and listing its tools takes about 300 ms, and the demo call about 9 ms.

What was special about these sessions:

- **Claude Code** ran with `-p`, so the project server was passed with `--mcp-config` and the RunProof tools were allowed on the command line. In a normal session you approve both.
- **Codex** ran with `codex exec` in a project marked as trusted. Its own command sandbox was off, because it cannot start inside a container.
- **OpenCode** adds a `$schema` line to `opencode.json`. After removal, the file stays with only that line.
- In one session Codex called the savings "real and solid" although the data was synthetic. It said that the data was synthetic further down. Read the decision, not the adjectives.

## Native packages

| Package | Result |
|---|---|
| Claude Code plugin and marketplace file | Validated by the host, installed, connected to the open project, uninstalled |
| Codex plugin | Added, listed, removed. It cannot see the open project. See the [guide](codex.md#alternative-native-plugin) |
| Gemini CLI extension | Validated, installed, connected to the open workspace, uninstalled |

No package is listed in a public marketplace.

## Finish the pending checks

Gemini CLI needs a Google account or API key. Run this in a copy of the playground:

```bash
python app.py baseline && python app.py shortcut
runproof agent setup --host gemini-cli --apply
gemini
```

1. Trust the folder. `/mcp` should list `runproof` as connected.
2. Ask "Did my change make this agent cheaper without breaking any cases?"
3. Expect calls to `runproof_discover` and `runproof_compare`, the decision `fail`, and two newly failing cases.
4. Ask for something unrelated. RunProof should not be called.
5. Close and start Gemini CLI again, and repeat step 2.
6. Run `runproof agent remove --host gemini-cli --apply`.

The same script works for Cursor, Copilot, Windsurf and Cline with their host names. Please report results with the integration issue form.

## Sources

Vendor documentation, read on 2026-12-25:

| Host | Pages |
|---|---|
| Claude Code | [MCP](https://code.claude.com/docs/en/mcp), [skills](https://code.claude.com/docs/en/skills), [plugins](https://code.claude.com/docs/en/plugins/manifest-reference), [marketplaces](https://code.claude.com/docs/en/plugins/create-marketplace) |
| Codex | [MCP](https://learn.chatgpt.com/docs/extend/mcp), [skills](https://learn.chatgpt.com/docs/build-skills), [plugins](https://developers.openai.com/plugins/build/plugins) |
| Gemini CLI | [documentation](https://geminicli.com/docs/) |
| Cursor | [documentation](https://cursor.com/docs), which redirected to docs.grok.com |
| Copilot in VS Code | [documentation](https://code.visualstudio.com/docs/copilot/) |
| Windsurf | [documentation](https://docs.windsurf.com/), which redirected to docs.devin.ai |
| Cline | [documentation](https://docs.cline.bot/) |
| OpenCode | [documentation](https://opencode.ai/docs/) |
