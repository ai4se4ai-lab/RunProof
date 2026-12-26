"""Read the packaged skill. The files are generated copies of integrations/skills/runproof."""

from __future__ import annotations

from importlib.resources import files

_FILES = (
    "SKILL.md",
    *(
        f"references/{n}.md"
        for n in (
            "ci",
            "instrumentation",
            "quality",
            "repeated-read",
            "retry",
            "unknowns",
            "usage",
        )
    ),
)


def skill_files() -> dict[str, bytes]:
    """Relative path to content for every file of the canonical skill."""
    root = files("runproof").joinpath("_assets", "skill")
    return {name: root.joinpath(*name.split("/")).read_bytes() for name in _FILES}


def recipe_text(topic: str) -> str:
    return skill_files()[f"references/{topic.replace('_', '-')}.md"].decode("utf-8")
