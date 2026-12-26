# Claude Code

Tested versions and results: [compatibility](compatibility.md).

## Set up

You need Python 3.11 or later. Install RunProof with the `mcp` extra from a checkout, then run setup in the project of the agent you want to measure:

```bash
python -m pip install "/path/to/RunProof[mcp]"
runproof agent setup --host claude-code            # preview
runproof agent setup --host claude-code --apply
```

| Written | Content |
|---|---|
| `.mcp.json` | the server entry |
| `.claude/skills/runproof/` | the skill |
| `.runproof/agent-receipt-*.json` | what setup changed, for removal |

Other settings and comments in the file stay as they are. Scope: project. Restart Claude Code afterwards.

The entry contains absolute paths for your machine, so do not commit it for others.

## Check

```bash
runproof agent check --host claude-code
```

This starts the registered server and calls the demo. It cannot see inside the assistant. In a session, `/mcp` should list `runproof` as connected.

## First request

> Show me RunProof.

You should see "synthetic", 20 of 20 correct answers, a 22.22% lower estimated cost and 20 fewer lookups. Then ask about your own agent:

> Did my change make this agent cheaper without breaking any cases?

## When RunProof is used

Claude Code shows the skill description to the model, so it can choose RunProof by itself. You approve the project server once, and each tool unless you allowed it.

If it is not chosen, name it: "Use RunProof to compare my agent versions."

## Alternative: native plugin

Use this **or** the setup above, not both. RunProof must be on the `PATH` that Claude Code sees.

```bash
claude plugin marketplace add /path/to/RunProof
claude plugin install runproof@srvmind
```

Remove it with `claude plugin uninstall runproof@srvmind`. The plugin works in every project and reads the `.runproof` directory of the one that is open.

## Upgrade and remove

After upgrading RunProof or moving its environment, run setup with `--apply` again. To remove it:

```bash
runproof agent remove --host claude-code --apply
```

Files you edited after setup are kept, and the command says so.

## Limits

There is no user scope in `setup`. Use the plugin if you want RunProof in all projects. Your assistant may send tool results to its model provider. See [privacy](../privacy.md#coding-assistants). More help: [troubleshooting](../troubleshooting.md#coding-assistants).
