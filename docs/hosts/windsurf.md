# Windsurf (Devin Desktop)

Tested versions and results: [compatibility](compatibility.md).

## Set up

You need Python 3.11 or later. Install RunProof with the `mcp` extra from a checkout, then run setup in the project of the agent you want to measure:

```bash
python -m pip install "/path/to/RunProof[mcp]"
runproof agent setup --host windsurf            # preview
runproof agent setup --host windsurf --apply
```

| Written | Content |
|---|---|
| `.devin/mcp_config.json` | the server entry |
| `.devin/skills/runproof/` | the skill |
| `.runproof/agent-receipt-*.json` | what setup changed, for removal |

Other settings and comments in the file stay as they are. Scope: project or user. Restart Windsurf afterwards.

The entry contains absolute paths for your machine, so do not commit it for others.

## Check

```bash
runproof agent check --host windsurf
```

This starts the registered server and calls the demo. It cannot see inside the assistant. Open Customize, refresh the MCP list and check for `runproof`.

## First request

> Show me RunProof.

You should see "synthetic", 20 of 20 correct answers, a 22.22% lower estimated cost and 20 fewer lookups. Then ask about your own agent:

> Did my change make this agent cheaper without breaking any cases?

## When RunProof is used

The documentation describes skills that the agent can load by description. The agent asks before it calls an MCP tool.

If it is not chosen, name it: "Use RunProof to compare my agent versions."

## Upgrade and remove

After upgrading RunProof or moving its environment, run setup with `--apply` again. To remove it:

```bash
runproof agent remove --host windsurf --apply
```

Files you edited after setup are kept, and the command says so.

## Limits

Unverified: the application was not run. Windsurf's documentation now redirects to Devin Desktop, and older versions use other paths. If your version ignores `.devin`, copy the template from [windsurf.json](../../integrations/hosts/windsurf.json). Your assistant may send tool results to its model provider. See [privacy](../privacy.md#coding-assistants). More help: [troubleshooting](../troubleshooting.md#coding-assistants).
