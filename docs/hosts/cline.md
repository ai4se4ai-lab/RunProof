# Cline

Tested versions and results: [compatibility](compatibility.md).

## Set up

You need Python 3.11 or later. Install RunProof with the `mcp` extra from a checkout, then run setup in the project of the agent you want to measure:

```bash
python -m pip install "/path/to/RunProof[mcp]"
runproof agent setup --host cline --scope user            # preview
runproof agent setup --host cline --scope user --apply
```

| Written | Content |
|---|---|
| `~/.cline/data/settings/cline_mcp_settings.json` | the server entry |
| `~/.cline/skills/runproof/` | the skill |
| `~/.runproof/agent-receipt-*.json` | what setup changed, for removal |

Other settings and comments in the file stay as they are. Scope: user only. Restart Cline afterwards.

The entry contains absolute paths for your machine, so do not commit it for others.

## Check

```bash
runproof agent check --host cline --scope user
```

This starts the registered server and calls the demo. It cannot see inside the assistant. Run `cline config mcp`. It should list `runproof`. Cline ignores servers and skills in a folder it does not trust, so accept its trust question first (for scripts, set `CLINE_TRUST_WORKSPACE=1`).

## First request

> Show me RunProof.

You should see "synthetic", 20 of 20 correct answers, a 22.22% lower estimated cost and 20 fewer lookups. Then ask about your own agent:

> Did my change make this agent cheaper without breaking any cases?

## When RunProof is used

Cline can load a skill by its description. It asks before a tool call unless you turned on automatic approval. RunProof never sets that.

If it is not chosen, name it: "Use RunProof to compare my agent versions."

## Upgrade and remove

After upgrading RunProof or moving its environment, run setup with `--apply` again. To remove it:

```bash
runproof agent remove --host cline --scope user --apply
```

Files you edited after setup are kept, and the command says so.

## Limits

Cline has no project scope, so the server stays bound to the project where you ran setup. The IDE extension keeps its own settings file: add the snippet from [cline.json](../../integrations/hosts/cline.json) there by hand. Your assistant may send tool results to its model provider. See [privacy](../privacy.md#coding-assistants). More help: [troubleshooting](../troubleshooting.md#coding-assistants).
