"""Add or remove one entry in a JSON, JSONC or TOML file and leave every other byte alone.

After each edit the result is parsed again and compared with the expected value. A mismatch raises
``UnsafeEdit``, and the caller falls back to manual instructions.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from dataclasses import dataclass
from typing import Any

from ..errors import ConfigurationError


class UnsafeEdit(ConfigurationError):
    """The file cannot be changed with a guarantee that nothing else is affected."""


@dataclass(frozen=True, slots=True)
class _Member:
    key: str
    start: int
    value_start: int
    end: int


@dataclass(frozen=True, slots=True)
class _Object:
    open: int
    close: int
    members: tuple[_Member, ...]


class _Scanner:
    """A small JSONC scanner that records positions. It supports comments and trailing commas."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.clean = list(text)  # comments and trailing commas become spaces, so offsets stay equal

    def space(self, i: int) -> int:
        text = self.text
        while i < len(text):
            if text[i] in " \t\r\n\ufeff":
                i += 1
            elif text.startswith("//", i):
                end = text.find("\n", i)
                end = len(text) if end < 0 else end
                self._blank(i, end)
                i = end
            elif text.startswith("/*", i):
                end = text.find("*/", i + 2)
                if end < 0:
                    raise UnsafeEdit("the file has an unterminated comment")
                self._blank(i, end + 2)
                i = end + 2
            else:
                break
        return i

    def _blank(self, start: int, end: int) -> None:
        for i in range(start, end):
            if self.clean[i] not in "\r\n":
                self.clean[i] = " "

    def string(self, i: int) -> int:
        match = re.compile(r'"(?:[^"\\\x00-\x1f]|\\.)*"').match(self.text, i)
        if match is None:
            raise UnsafeEdit("the file is not valid JSON")
        return match.end()

    def value(self, i: int, depth: int = 0) -> int:
        if depth > 200:
            raise UnsafeEdit("the file is nested too deeply")
        char = self.text[i : i + 1]
        if char == '"':
            return self.string(i)
        if char == "{":
            return self.object(i, depth).close + 1
        if char == "[":
            i = self.space(i + 1)
            while self.text[i : i + 1] != "]":
                i = self.space(self.value(i, depth + 1))
                i = self._separator(i, "]")
            return i + 1
        match = re.compile(r"[-+0-9.eE]+|true|false|null").match(self.text, i)
        if match is None:
            raise UnsafeEdit("the file is not valid JSON")
        return match.end()

    def _separator(self, i: int, closing: str) -> int:
        if self.text[i : i + 1] == ",":
            following = self.space(i + 1)
            if self.text[following : following + 1] == closing:
                self.clean[i] = " "
            return following
        if self.text[i : i + 1] != closing:
            raise UnsafeEdit("the file is not valid JSON")
        return i

    def object(self, i: int, depth: int = 0) -> _Object:
        if self.text[i : i + 1] != "{":
            raise UnsafeEdit("the file does not contain an object where one is expected")
        start, members = i, []
        i = self.space(i + 1)
        while self.text[i : i + 1] != "}":
            key_end = self.string(i)
            colon = self.space(key_end)
            if self.text[colon : colon + 1] != ":":
                raise UnsafeEdit("the file is not valid JSON")
            value_start = self.space(colon + 1)
            end = self.value(value_start, depth + 1)
            members.append(_Member(json.loads(self.text[i:key_end]), i, value_start, end))
            i = self._separator(self.space(end), "}")
        return _Object(start, i, tuple(members))


def parse_jsonc(text: str) -> Any:
    """Parse JSON with comments and trailing commas."""
    if not text.strip("\ufeff \t\r\n"):
        return {}
    scanner = _Scanner(text)
    end = scanner.space(scanner.value(scanner.space(0)))
    if end != len(text):
        raise UnsafeEdit("the file has content after its end")
    try:
        return json.loads("".join(scanner.clean).lstrip("\ufeff"))
    except ValueError:
        raise UnsafeEdit("the file is not valid JSON") from None


def _root(text: str) -> _Object:
    scanner = _Scanner(text)
    return scanner.object(scanner.space(0))


def _line_indent(text: str, position: int) -> str:
    start = text.rfind("\n", 0, position) + 1
    match = re.match(r"[ \t]*", text[start:position])
    return match.group() if match else ""


def lookup(data: Any, path: tuple[str, ...]) -> Any:
    for key in path:
        if not isinstance(data, dict) or key not in data:
            return None
        data = data[key]
    return data


def add_json(text: str, path: tuple[str, ...], value: Any) -> tuple[str, int]:
    """Insert ``value`` at ``path``. Returns the new text and how many parent objects were created."""
    if not text.strip("\ufeff \t\r\n"):
        text = "{}\n"
    before = parse_jsonc(text)
    if lookup(before, path) is not None:
        raise UnsafeEdit("the entry already exists")
    node, depth = _root(text), 0
    for key in path[:-1]:
        matches = [m for m in node.members if m.key == key]
        if len(matches) > 1:
            raise UnsafeEdit("the file repeats a key")
        if not matches:
            break
        scanner = _Scanner(text)
        node = scanner.object(matches[0].value_start)
        depth += 1
    newline = "\r\n" if "\r\n" in text else "\n"
    parent_indent = _line_indent(text, node.open)
    if node.members:
        first = node.members[0]
        multiline = "\n" in text[node.open : first.start]
        indent = _line_indent(text, first.start) if multiline else parent_indent + "  "
    else:
        indent = parent_indent + "  "
    unit = indent[len(parent_indent) :] if indent.startswith(parent_indent) and indent != parent_indent else "  "
    nested = value
    for key in reversed(path[depth + 1 :]):
        nested = {key: nested}
    body = json.dumps(nested, indent=unit, ensure_ascii=False).replace("\n", newline + indent)
    member = f"{json.dumps(path[depth])}: {body}"
    if node.members:
        end = node.members[-1].end
        after = _Scanner(text).space(end)
        if text[after : after + 1] == ",":  # existing trailing comma
            result = text[: after + 1] + f"{newline}{indent}{member}," + text[after + 1 :]
        else:
            result = text[:end] + f",{newline}{indent}{member}" + text[end:]
    else:
        inner = text[node.open + 1 : node.close]
        keep = inner.rstrip() if inner.strip() else ""
        result = (
            text[: node.open + 1] + keep + f"{newline}{indent}{member}{newline}{parent_indent}" + text[node.close :]
        )
    expected = copy.deepcopy(before)
    target = expected
    for key in path[:-1]:
        target = target.setdefault(key, {})
    target[path[-1]] = value
    if parse_jsonc(result) != expected:
        raise UnsafeEdit("the file cannot be edited safely")
    return result, len(path) - 1 - depth


def remove_json(text: str, path: tuple[str, ...], created_parents: int = 0) -> str:
    """Remove ``path``, and then the parents that ``add_json`` created if they are empty."""
    before = parse_jsonc(text)
    if lookup(before, path) is None:
        raise UnsafeEdit("the entry does not exist")
    expected = copy.deepcopy(before)
    lookup(expected, path[:-1]).pop(path[-1])
    while created_parents and len(path) > 1 and lookup(expected, path[:-1]) == {}:
        path, created_parents = path[:-1], created_parents - 1
        lookup(expected, path[:-1]).pop(path[-1])
    node = _root(text)
    for key in path[:-1]:
        node = _Scanner(text).object(next(m for m in node.members if m.key == key).value_start)
    index = next(i for i, m in enumerate(node.members) if m.key == path[-1])
    member = node.members[index]
    after = _Scanner(text).space(member.end)
    has_comma = text[after : after + 1] == ","
    if index > 0:
        # Remove from the end of the previous value, so its comma goes too, unless ours has to replace it.
        previous = node.members[index - 1].end
        comma = _Scanner(text).space(previous)
        start = comma + 1 if has_comma else comma
        gap = "" if has_comma else text[comma + 1 : _gap_end(text, comma + 1, member.start)]
        result = text[:start] + gap + text[(after + 1 if has_comma else member.end) :]
    elif has_comma:
        result = text[: member.start] + text[_Scanner(text).space(after + 1) :]
        if len(node.members) == 1:
            result = text[: node.open + 1] + text[node.close :]
    else:
        lead = text[node.open + 1 : member.start].rstrip()
        result = (
            text[: node.open + 1] + lead + (_tail(text, member.end, node.close) if lead else "") + text[node.close :]
        )
    if parse_jsonc(result) != expected:
        raise UnsafeEdit("the entry cannot be removed safely")
    return result


def _gap_end(text: str, start: int, end: int) -> int:
    """Keep comments between two members, but not the whitespace that led to the removed one."""
    return start + len(text[start:end].rstrip())


def _tail(text: str, start: int, end: int) -> str:
    return text[start:end]


def parse_toml(text: str) -> dict[str, Any]:
    if sys.version_info < (3, 11):
        raise UnsafeEdit("editing TOML needs Python 3.11 or later")
    import tomllib

    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise UnsafeEdit("the file is not valid TOML") from None


def toml_block(path: tuple[str, ...], value: dict[str, Any]) -> str:
    def literal(item: Any) -> str:
        if isinstance(item, list):
            return "[" + ", ".join(literal(i) for i in item) + "]"
        if isinstance(item, bool):
            return "true" if item else "false"
        return json.dumps(item, ensure_ascii=False)

    lines = [f"[{'.'.join(path)}]", *(f"{k} = {literal(v)}" for k, v in value.items())]
    return "\n".join(lines) + "\n"


def add_toml(text: str, path: tuple[str, ...], value: dict[str, Any]) -> str:
    before = parse_toml(text)
    if lookup(before, path) is not None:
        raise UnsafeEdit("the entry already exists")
    newline = "\r\n" if "\r\n" in text else "\n"
    block = toml_block(path, value).replace("\n", newline)
    separator = "" if not text else (newline if text.endswith("\n") else newline * 2)
    result = text + separator + block
    expected = copy.deepcopy(before)
    target = expected
    for key in path[:-1]:
        target = target.setdefault(key, {})
    target[path[-1]] = value
    if parse_toml(result) != expected:
        raise UnsafeEdit("the file cannot be edited safely")
    return result


def remove_toml(text: str, path: tuple[str, ...], value: dict[str, Any]) -> str:
    """Remove exactly the block that ``add_toml`` wrote."""
    newline = "\r\n" if "\r\n" in text else "\n"
    block = toml_block(path, value).replace("\n", newline)
    if text.count(block) != 1:
        raise UnsafeEdit("the entry was modified")
    start = text.index(block)
    prefix, suffix = text[:start], text[start + len(block) :]
    if prefix.endswith(newline * 2) or prefix == newline:
        prefix = prefix[: -len(newline)]
    expected = parse_toml(text)
    parent = lookup(expected, path[:-1])
    parent.pop(path[-1])
    if not parent:
        lookup(expected, path[:-2]).pop(path[-2])
    if parse_toml(prefix + suffix) != expected:
        raise UnsafeEdit("the entry cannot be removed safely")
    return prefix + suffix
