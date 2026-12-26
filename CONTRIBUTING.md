# Contributing

Bug reports, documentation fixes, rules and host integrations are welcome. For a larger change, open an issue first.

## Set up

```bash
git clone https://github.com/ai4se4ai-lab/RunProof.git
cd RunProof
python -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -n auto
```

Use Python 3.11 or later for development, so that the MCP and lab tests run. The base package must keep working on 3.10.

## Before you open a pull request

```bash
ruff check . && ruff format --check . && mypy
python -m pytest -n auto --cov
python -m devtools.build_bundles --check
python -m devtools.llm_lab test --mode deterministic
```

Branch coverage must stay at 90% or more. The tests block network access.

## Rules of this project

- The core uses only the standard library and never opens a network connection.
- Do not store anything about content. A new stored field needs a reason and a row in [privacy.md](docs/privacy.md).
- Unknown is never shown as zero, and missing evidence is never a pass.
- A performance or quality claim in the documentation needs a command that reproduces it.
- Fixtures are invented. Never commit real traces.

## Common changes

- **A diagnostic rule:** follow [Add a rule](docs/diagnostics.md#add-a-rule).
- **A coding assistant:** follow [Add a host](docs/hosts/adding-a-host.md).
- **The assistant skill:** edit `integrations/skills/runproof`, then run `python -m devtools.build_bundles`. Never edit the generated copies.

## License

Contributions are accepted under the [Apache License 2.0](LICENSE). By opening a pull request you confirm that you have the right to submit the code.
