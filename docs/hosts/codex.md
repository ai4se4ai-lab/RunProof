# OpenAI Codex

Tested versions and results: [compatibility](compatibility.md).

## Set up

You need Python 3.11 or later. Install RunProof with the `mcp` extra from a checkout, then run setup in the project of the agent you want to measure:

```bash
python -m pip install "/path/to/RunProof[mcp]"
runproof agent setup --host codex            # preview
runproof agent setup --host codex --apply
```

| Written | Content |
|---|---|
| `.codex/config.toml` | the server entry |
| `.agents/skills/runproof/` | the skill |
| `.runproof/agent-receipt-*.json` | what setup changed, for removal |

Other settings and comments in the file stay as they are. Scope: project. Restart OpenAI Codex afterwards.

The entry contains absolute paths for your machine, so do not commit it for others.

## Check

```bash
runproof agent check --host codex
```

This starts the registered server and calls the demo. It cannot see inside the assistant. Run `codex mcp list`. It should list `runproof` as enabled. Codex reads project configuration only in a project you trust.

## First request

> Show me RunProof.

You should see "synthetic", 20 of 20 correct answers, a 22.22% lower estimated cost and 20 fewer lookups. Then ask about your own agent:

> Did my change make this agent cheaper without breaking any cases?

## When RunProof is used

Codex CLI 0.176 and later shows the model only the names of skills by default. Automatic selection then depends on the tool descriptions, so start with an explicit request. To show skill descriptions, set `omit_skill_descriptions = false` under `[features]` in your own Codex configuration.

If it is not chosen, name it: "Use RunProof to compare my agent versions."

## Alternative: native plugin

```bash
codex plugin marketplace add /path/to/RunProof
codex plugin add runproof@srvmind
```

Codex starts plugin servers in its own cache directory and does not tell them which project is open. The plugin therefore offers the skill, the demo and the recipes, but **not your project's traces**. For those, use the setup above, or let Codex run the `runproof` CLI. Remove the plugin with `codex plugin remove runproof@srvmind`.

## Upgrade and remove

After upgrading RunProof or moving its environment, run setup with `--apply` again. To remove it:

```bash
runproof agent remove --host codex --apply
```

Files you edited after setup are kept, and the command says so.

## Limits

Tested with the CLI only. The IDE extension and the desktop app are unverified. Your assistant may send tool results to its model provider. See [privacy](../privacy.md#coding-assistants). More help: [troubleshooting](../troubleshooting.md#coding-assistants).
