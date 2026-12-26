# GitHub Copilot in VS Code

Tested versions and results: [compatibility](compatibility.md).

## Set up

You need Python 3.11 or later. Install RunProof with the `mcp` extra from a checkout, then run setup in the project of the agent you want to measure:

```bash
python -m pip install "/path/to/RunProof[mcp]"
runproof agent setup --host copilot-vscode            # preview
runproof agent setup --host copilot-vscode --apply
```

| Written | Content |
|---|---|
| `.mcp.json` | the server entry |
| `.github/skills/runproof/` | the skill |
| `.runproof/agent-receipt-*.json` | what setup changed, for removal |

Other settings and comments in the file stay as they are. Scope: project or user. Restart GitHub Copilot in VS Code afterwards.

The entry contains absolute paths for your machine, so do not commit it for others.

## Check

```bash
runproof agent check --host copilot-vscode
```

This starts the registered server and calls the demo. It cannot see inside the assistant. Open **Chat: Open Customizations** and check that `runproof` appears under MCP Servers.

## First request

> Show me RunProof.

You should see "synthetic", 20 of 20 correct answers, a 22.22% lower estimated cost and 20 fewer lookups. Then ask about your own agent:

> Did my change make this agent cheaper without breaking any cases?

## When RunProof is used

Copilot can load a skill by its description in a trusted workspace. VS Code asks before it runs a tool.

If it is not chosen, name it: "Use RunProof to compare my agent versions."

## Upgrade and remove

After upgrading RunProof or moving its environment, run setup with `--apply` again. To remove it:

```bash
runproof agent remove --host copilot-vscode --apply
```

Files you edited after setup are kept, and the command says so.

## Limits

Unverified: VS Code was not run. The entry is for the Copilot harness. `.vscode/mcp.json` belongs to the older Local harness, which is scheduled for removal, and is not written. GitHub-hosted coding agents run on another machine and cannot reach this server. Your assistant may send tool results to its model provider. See [privacy](../privacy.md#coding-assistants). More help: [troubleshooting](../troubleshooting.md#coding-assistants).
