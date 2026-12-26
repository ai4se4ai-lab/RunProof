# Security

## Report a problem

Use **Report a vulnerability** on the repository's Security tab. Do not open a public issue. If that button is missing, open an issue that says only that you have a security report, without details.

Include the version, the steps and an invented example. Never send real traces or credentials.

## Supported versions

Only the latest release receives fixes. No release has been published yet.

## What RunProof promises

- The package opens no network connection.
- Traces contain no arguments, results, prompts, messages, exception text or raw operation keys.
- Trace files are readable by the owner only on Linux and macOS, and writes do not follow symbolic links.
- Reports escape recorded labels, contain no scripts and load nothing.
- The MCP server is read-only and limited to directories approved at startup.
- The installer changes one entry in one host file, and only with `--apply`.

A way to break one of these is a vulnerability.

## Outside this scope

- Another process running as your user can read your traces.
- A coding assistant may send tool results to its provider. See [privacy](docs/privacy.md#coding-assistants).
- Labels are stored as you write them.
