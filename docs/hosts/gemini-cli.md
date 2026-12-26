# Gemini CLI

Tested versions and results: [compatibility](compatibility.md).

## Set up

You need Python 3.11 or later. Install RunProof with the `mcp` extra from a checkout, then run setup in the project of the agent you want to measure:

```bash
python -m pip install "/path/to/RunProof[mcp]"
runproof agent setup --host gemini-cli            # preview
runproof agent setup --host gemini-cli --apply
```

| Written | Content |
|---|---|
| `.gemini/settings.json` | the server entry |
| `.gemini/skills/runproof/` | the skill |
| `.runproof/agent-receipt-*.json` | what setup changed, for removal |

Other settings and comments in the file stay as they are. Scope: project or user. Restart Gemini CLI afterwards.

The entry contains absolute paths for your machine, so do not commit it for others.

## Check

```bash
runproof agent check --host gemini-cli
```

This starts the registered server and calls the demo. It cannot see inside the assistant. Run `gemini mcp list` and `gemini skills list`. The server should be connected and the skill enabled.

## First request

> Show me RunProof.

You should see "synthetic", 20 of 20 correct answers, a 22.22% lower estimated cost and 20 fewer lookups. Then ask about your own agent:

> Did my change make this agent cheaper without breaking any cases?

## When RunProof is used

Gemini CLI shows the skill description to the model and asks you before it activates the skill. Project servers connect only in trusted folders.

If it is not chosen, name it: "Use RunProof to compare my agent versions."

## Alternative: native extension

```bash
gemini extensions install /path/to/RunProof/integrations/bundles/gemini-cli
```

Gemini CLI asks you to trust the source folder and to accept the extension. RunProof must be on its `PATH`. The extension reads the `.runproof` directory of the open workspace. Remove it with `gemini extensions uninstall runproof`.

## Upgrade and remove

After upgrading RunProof or moving its environment, run setup with `--apply` again. To remove it:

```bash
runproof agent remove --host gemini-cli --apply
```

Files you edited after setup are kept, and the command says so.

## Limits

If the project also has `.agents/skills/runproof` (from the Codex setup), Gemini CLI prints a skill conflict and uses that copy. Both are identical. Your assistant may send tool results to its model provider. See [privacy](../privacy.md#coding-assistants). More help: [troubleshooting](../troubleshooting.md#coding-assistants).
