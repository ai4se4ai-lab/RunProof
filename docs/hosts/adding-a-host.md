# Add a host

A new host needs one profile, one guide and one test run. Pricing, analysis, comparison and the server do not change.

1. **Read the host's official documentation** for its MCP configuration file, its skill directory, its scopes and its approval rules. Note the URL and the date.
2. **Add a `HostProfile`** in [profiles.py](../../src/runproof/hosts/profiles.py): the file, the path of the entry inside it, the shape of the entry, the skill directory for each scope, and one sentence each on restart and approval. Set a scope to `None` if the host does not support it. Configuration must be JSON, JSON with comments, or TOML.
3. **Run `python -m devtools.build_bundles`.** It writes the template to `integrations/hosts`.
4. **Run `python -m pytest tests/agent/test_installer.py`.** Every profile is tested automatically for preview, apply, repeat, removal and preserved settings, in temporary directories.
5. **Try it with the real host** in a disposable home directory. Never use a developer's own profile.
6. **Write `docs/hosts/<id>.md`**, and add a row to [compatibility.md](compatibility.md) that states only what you saw.

Native packages are optional. Generate them in [build_bundles.py](../../devtools/build_bundles.py) from the one canonical skill, and validate them with the host's own command. Watch the server's working directory: some hosts start plugin servers outside the project, and the server then cannot know which project is open.

Do not change a user's instructions, approval settings, trust settings or hooks to make a host use RunProof.
