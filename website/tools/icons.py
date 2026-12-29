"""Build assets/icons.svg, the one file that holds every icon on the page.

    npm pack @phosphor-icons/core@2.1.1 simple-icons@16.42.0     # then unpack each archive
    python website/tools/icons.py PHOSPHOR_FOLDER SIMPLE_ICONS_FOLDER

Interface icons are Phosphor (MIT). Assistant marks are Simple Icons (CC0) and belong to their owners.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
PHOSPHOR = [
    "arrow-right",
    "binoculars",
    "book-open-text",
    "caret-left",
    "caret-right",
    "chat-circle-text",
    "check-circle",
    "clock-counter-clockwise",
    "cloud-slash",
    "code",
    "coins",
    "cpu",
    "database",
    "eye-slash",
    "file-text",
    "flask",
    "git-diff",
    "git-pull-request",
    "github-logo",
    "globe",
    "hourglass-medium",
    "list",
    "list-checks",
    "lock-key",
    "magnifying-glass",
    "moon",
    "open-ai-logo",
    "pause",
    "play",
    "plugs-connected",
    "question",
    "receipt",
    "repeat",
    "robot",
    "scales",
    "scissors",
    "shield-check",
    "stack",
    "sun",
    "swap",
    "terminal-window",
    "trend-down",
    "user",
    "warning-circle",
    "x",
    "x-circle",
    "arrow-counter-clockwise",
]
MARKS = [
    "claudecode",
    "googlegemini",
    "opencode",
    "cursor",
    "githubcopilot",
    "windsurf",
    "cline",
    "modelcontextprotocol",
]


def symbol(name: str, path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    box = re.search(r'viewBox="([^"]+)"', text)
    if box is None:
        raise SystemExit(f"{path.name} has no viewBox")
    body = re.sub(r"<title>.*?</title>", "", re.sub(r"^.*?<svg[^>]*>|</svg>\s*$", "", text, flags=re.S))
    return f'<symbol id="{name}" viewBox="{box.group(1)}">{body}</symbol>'


def main(phosphor: Path, simple: Path) -> None:
    parts = [symbol(name, phosphor / f"assets/regular/{name}.svg") for name in PHOSPHOR]
    parts += [symbol(name, simple / f"icons/{name}.svg") for name in MARKS]
    note = "<!-- Phosphor Icons, MIT, Copyright (c) 2023 Phosphor Icons. Simple Icons, CC0. See ICONS.txt -->"
    sprite = f'<svg xmlns="http://www.w3.org/2000/svg">{note}\n' + "\n".join(parts) + "\n</svg>\n"
    (SITE / "assets/icons.svg").write_text(sprite, encoding="utf-8")
    print(f"{len(parts)} icons, {len(sprite)} bytes")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
