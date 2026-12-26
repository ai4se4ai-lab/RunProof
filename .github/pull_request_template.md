## What changes for users

## How it was checked

- [ ] `python -m pytest -n auto` passes
- [ ] `ruff check .`, `ruff format --check .` and `mypy` pass
- [ ] New behavior has a test, and a new or changed rule has a boundary and a false-positive test
- [ ] `python -m devtools.build_bundles --check` passes
- [ ] Documentation and `CHANGELOG.md` are updated
- [ ] No real traces, prompts, credentials or local paths are included
- [ ] No new runtime dependency, network access or stored field, or the reason is explained above
