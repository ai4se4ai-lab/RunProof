# Coding assistants

RunProof gives an assistant one skill and six read-only local tools. The assistant can then answer "Did my change make this agent cheaper without breaking any cases?" from your recorded traces.

| Host | Guide | What was checked |
|---|---|---|
| Claude Code | [guide](claude-code.md) | Real sessions with a local model |
| OpenAI Codex | [guide](codex.md) | Real sessions with a local model (CLI) |
| Gemini CLI | [guide](gemini-cli.md) | Connected in the host. Session with a model pending |
| OpenCode | [guide](opencode.md) | Real sessions with a local model |
| Cline | [guide](cline.md) | Connected in the host (CLI). No session with a model |
| Cursor | [guide](cursor.md) | Files only, host not run |
| GitHub Copilot in VS Code | [guide](copilot-vscode.md) | Files only, host not run |
| Windsurf (Devin Desktop) | [guide](windsurf.md) | Files only, host not run |

Details: [compatibility](compatibility.md).

RunProof sees the traces of **your application**. It cannot see the assistant's own conversations, token use or bill.

## Any other local MCP client

Claude Desktop, JetBrains AI Assistant and other clients that start stdio servers can use this entry. Neither was tested.

```json
{
  "mcpServers": {
    "runproof": {
      "command": "/absolute/path/to/python",
      "args": ["-I", "-m", "runproof", "mcp", "serve", "--stdio", "--project-root", "/absolute/path/to/project"]
    }
  }
}
```

Use the Python that has RunProof with the `mcp` extra. Clients without skills still get routing hints from the tool descriptions.

## Hosted assistants

ChatGPT, web sessions and cloud agents run elsewhere and **cannot reach a local server**. Do not open a tunnel to your machine. Instead, create a JSON or HTML report, read it, and upload it yourself if your policy allows that:

```bash
runproof compare baseline.jsonl candidate.jsonl --format json --out result.json
```

## No assistant, or none allowed

```bash
runproof agent demo
runproof report --project support
```

## More

- [MCP tools and results](../mcp.md)
- [Add a host](adding-a-host.md)
