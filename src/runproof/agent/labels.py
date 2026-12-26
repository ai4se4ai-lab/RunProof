"""Decide which labels may reach an assistant. The default hides anything that is not clearly code-like."""

from __future__ import annotations

import re

# Words that say how two versions relate, with an optional short version suffix.
_VARIANT = re.compile(
    r"(baseline|candidate|control|before|after|main|old|new|current|previous|release|retry|shortcut|a|b|v)"
    r"([-_.]?v?\d{1,4}){0,3}\Z"
)
_OPERATION = re.compile(r"[A-Za-z_(][A-Za-z0-9_.:/()-]{0,63}\Z")
_SECRET = re.compile(
    r"(sk|pk|rk|ghp|gho|ghs|github_pat|glpat|xox[abpr]|akia|asia|aiza|eyj)[-_a-z0-9]{8,}"
    r"|secret|passw|token|api[-_]?key|credential|canary|[0-9a-f]{24,}|[a-z0-9]{40,}",
    re.IGNORECASE,
)


class Labels:
    """Replace unsafe labels with stable, numbered placeholders for the length of a session."""

    def __init__(self, expose: bool = False) -> None:
        self.expose = expose
        self._names: dict[tuple[str, str], str] = {}

    def _placeholder(self, kind: str, text: str) -> str:
        used = sum(1 for k, _ in self._names if k == kind)
        return self._names.setdefault((kind, text), f"{kind}-{used + 1}")

    def _show(self, kind: str, text: str, pattern: re.Pattern[str]) -> str:
        allowed = pattern.match(text) and (kind == "variant" or not _SECRET.search(text))
        if allowed or (self.expose and _OPERATION.match(text) and not _SECRET.search(text)):
            return text
        return self._placeholder(kind, text)

    def variant(self, text: str | None) -> str:
        return "unlabeled" if text is None else self._show("variant", text, _VARIANT)

    def operation(self, text: str) -> str:
        return self._show("operation", text, _OPERATION)

    def model(self, text: str) -> str:
        return self._show("model", text, _OPERATION)

    def project(self, text: str) -> str:
        return self._show("project", text, re.compile(r"support-demo\Z"))

    def scrub(self, text: str, operations: set[str], models: set[str]) -> str:
        """Replace unsafe names inside a generated sentence, longest first."""
        for name in sorted(operations | models, key=len, reverse=True):
            shown = self.operation(name) if name in operations else self.model(name)
            if shown != name:
                text = text.replace(name, shown)
        return text
