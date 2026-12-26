# Releasing

Nothing has been published yet. These steps are for the maintainer.

## Decide first

- [ ] **Distribution name.** `runproof` on PyPI belongs to an unrelated project. When checked on 2026-12-25, `srvmind-runproof` and `runproof-sdk` were free. Set `name` in `pyproject.toml`, and update the MCP marker, bundles and install commands. The import name can stay `runproof`, but it clashes if both packages are installed.
- [ ] **Trademark.** No search was done for "RunProof".
- [ ] **Legal owner.** `NOTICE` and `pyproject.toml` name SRVMIND. Confirm the entity and its right to license this code under Apache-2.0.
- [ ] **Repository visibility.** Review the tracked files and the history. `docs/idea/` contains the internal product brief.
- [ ] **Contacts.** Enable private vulnerability reporting on GitHub, which `SECURITY.md` relies on.

## Build and check

```bash
python -m pip install -e ".[dev]"
python -m devtools.release
```

The script builds the wheel, the source archive and the host bundles, checks metadata and file lists, installs the wheel in an empty environment, runs the demo there, and writes `dist/SHA256SUMS`. Release what it tested. Do not rebuild afterwards.

Then:

1. Run the full test suite and `python -m devtools.llm_lab test --mode deterministic`.
2. Run the live lab on local hardware and update [the results](local-llm-testing.md).
3. Update `CHANGELOG.md` and `_version.py`, and run `python -m devtools.build_bundles`.
4. Repeat the [host checks](hosts/compatibility.md) for each host you want to advertise.

## Publish

GitHub release and PyPI upload are separate decisions.

**GitHub:** tag the commit, create a draft release, attach the files in `dist`, download them again and compare the checksums.

**PyPI:** the workflow [publish.yml](../.github/workflows/publish.yml) is disabled until the repository variable `PUBLISH_ENABLED` is `true`. Configure a trusted publisher and a protected environment named `pypi` first. Upload to TestPyPI before PyPI.

Afterwards, install the published artifact in a clean environment and run `runproof demo` before announcing it.

## Install from a verified release

This works only after a release exists:

```bash
sha256sum --check SHA256SUMS
python -m pip install "./runproof-0.1.0-py3-none-any.whl[mcp]"
```

## Versions

`_version.py` holds the versions of the package, trace schema, tool schema, skill and host profiles. The build fails if the skill or bundles disagree with it.
