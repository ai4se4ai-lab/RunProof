"""Draw the animated GIFs, their still versions and the social card.

    python website/tools/media.py

Needs Pillow, fontTools and brotli. Terminal text comes from capture.json, which capture.py records
from the real CLI. Output is shortened and its timing is edited; no line is invented.
"""

from __future__ import annotations

import io
import json
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

SITE = Path(__file__).resolve().parent.parent
OUT = SITE / "assets"
CAPTURE = json.loads((SITE / "tools/capture.json").read_text(encoding="utf-8"))

BG, BAR, LINE = "#0e1520", "#152132", "#2a3a50"
TEXT, MUTED = "#ebe6da", "#9ba6b5"
PASS, FAIL, ACCENT = "#52c6cc", "#ff7e8d", "#f0904f"


def font(name: str, size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
    ttf = TTFont(OUT / f"fonts/{name}.woff2")
    ttf.flavor = None
    raw = io.BytesIO()
    ttf.save(raw)
    raw.seek(0)
    face = ImageFont.truetype(raw, size)
    face.set_variation_by_axes([weight])
    return face


MONO, MONO_B = font("jetbrains-mono", 18), font("jetbrains-mono", 18, 650)
SMALL = font("instrument-sans", 17)


class Reel:
    """Frames with durations, saved as one GIF and one still."""

    def __init__(self, size: tuple[int, int], title: str) -> None:
        self.size, self.title = size, title
        self.frames: list[Image.Image] = []
        self.times: list[int] = []

    def canvas(self) -> tuple[Image.Image, ImageDraw.ImageDraw]:
        image = Image.new("RGB", self.size, BG)
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, self.size[0], 44), fill=BAR)
        draw.line((0, 44, self.size[0], 44), fill=LINE)
        draw.text((24, 11), self.title, font=SMALL, fill=MUTED)
        return image, draw

    def add(self, image: Image.Image, milliseconds: int) -> None:
        self.frames.append(image)
        self.times.append(milliseconds)

    def save(self, name: str) -> None:
        merged = Image.new("RGB", (self.size[0], self.size[1] * 3))
        for index, frame in enumerate((self.frames[0], self.frames[len(self.frames) // 2], self.frames[-1])):
            merged.paste(frame, (0, index * self.size[1]))
        palette = merged.quantize(96, dither=Image.Dither.NONE)
        packed = [f.quantize(palette=palette, dither=Image.Dither.NONE) for f in self.frames]
        packed[0].save(
            OUT / f"{name}.gif", save_all=True, append_images=packed[1:], duration=self.times, loop=0, optimize=True
        )
        self.frames[-1].save(OUT / f"{name}.png", optimize=True)
        print(f"{name}: {len(packed)} frames, {sum(self.times) / 1000:.1f} s, {(OUT / f'{name}.gif').stat().st_size} B")


def pick(name: str, *starts: str) -> list[str]:
    """The captured lines that start with the given words, in the given order. Fails if one is missing."""
    lines = CAPTURE[name].splitlines()
    return [next(line for line in lines if line.strip().startswith(start)) if start else "" for start in starts]


def color(line: str) -> tuple[str, ImageFont.FreeTypeFont]:
    word = line.strip()
    if word.startswith("PASS"):
        return PASS, MONO_B
    if word.startswith("FAIL"):
        return FAIL, MONO_B
    if word.startswith("- case-"):
        return FAIL, MONO
    if word.startswith(("Baseline", "Next:", "Change:")):
        return MUTED, MONO
    return TEXT, MONO


def terminal(reel: Reel, scenes: list[list[tuple[str, list[str]]]], hold: int) -> None:
    """Each scene clears the screen. A scene is a list of (typed command, printed lines)."""

    def paint(rows: list[tuple[str, str, ImageFont.FreeTypeFont]], cursor: bool) -> Image.Image:
        image, draw = reel.canvas()
        y = 62
        for text, fill, face in rows:
            if text.startswith("$ "):
                draw.text((24, y), "$", font=MONO_B, fill=ACCENT)
                draw.text((24 + MONO.getlength("$ "), y), text[2:], font=face, fill=fill)
            else:
                draw.text((24, y), text, font=face, fill=fill)
            y += 28
        if cursor and rows:
            x = 24 + MONO.getlength(rows[-1][0]) + 2
            draw.rectangle((x, y - 26, x + 10, y - 5), fill=ACCENT)
        return image

    for scene in scenes:
        rows: list[tuple[str, str, ImageFont.FreeTypeFont]] = []
        for command, printed in scene:
            parts = command.split("\n")
            for number, part in enumerate(parts):
                shown = f"$ {part}" if number == 0 else f"    {part}"
                step = 6 if len(shown) > 12 else 3
                for end in range(2, len(shown), step):
                    reel.add(paint([*rows, (shown[:end], TEXT, MONO)], True), 60)
                rows.append((shown, TEXT, MONO))
            reel.add(paint(rows, True), 350)
            for line in printed:
                rows.append((line, *color(line)))
                reel.add(paint(rows, False), 110)
            reel.add(paint(rows, False), 900)
        reel.times[-1] = hold


def gate() -> None:
    reel = Reel((960, 610), "Synthetic demo, output shortened")
    gates = "--require-complete --max-new-failures 0"
    table = ("Baseline", "Correct answers", "Tool calls", "Input tokens", "Total cost")
    good = pick("candidate", "PASS", "No new failures", "", *table, "")
    bad = pick("shortcut", "FAIL", "2 previously", "", *table, "", "Newly", "- case-011", "- case-012", "")
    good[1] = "  No new failures in 20 evaluated pairs."
    bad[1] = "  2 previously correct cases now fail."
    terminal(
        reel,
        [
            [(f"runproof compare baseline.jsonl candidate.jsonl \\\n{gates}", good), ("echo $?", ["0"])],
            [(f"runproof compare baseline.jsonl shortcut.jsonl \\\n{gates}", bad), ("echo $?", ["1"])],
        ],
        4200,
    )
    reel.save("gate")


def setup() -> None:
    reel = Reel((960, 470), "Real setup and check, output shortened")
    wrote = pick("setup", "* write", "* register", "- Restart", "")
    checks = [line for line in CAPTURE["check"].splitlines() if line.startswith("  ok")]
    terminal(
        reel,
        [
            [
                ("runproof agent setup --host claude-code --apply", wrote),
                ("runproof agent check --host claude-code", checks),
            ]
        ],
        4500,
    )
    reel.save("setup")


def social() -> None:
    paper, ink, muted, navy, teal, rose = "#f6f3ec", "#14243a", "#596273", "#19375f", "#00737d", "#b3263c"
    image = Image.new("RGB", (1200, 630), paper)
    draw = ImageDraw.Draw(image)
    draw.text((72, 56), "RunProof", font=font("instrument-sans", 36, 650), fill=ink)
    draw.text((68, 140), "Your agent got cheaper.", font=font("newsreader", 100, 400), fill=ink)
    draw.text((68, 246), "Is it still right?", font=font("newsreader-italic", 100, 400), fill=navy)
    body = font("instrument-sans", 32)
    draw.text((72, 400), "Compare two versions on the same cases, offline.", font=body, fill=muted)
    for index in range(20):
        x, wrong = 72 + index * 53, index in (10, 11)
        draw.rounded_rectangle((x, 492, x + 41, 533), 10, fill=rose if wrong else teal)
    draw.text(
        (72, 558),
        "Demo shortcut: 22.22% cheaper, 2 of 20 answers now wrong. Synthetic data.",
        font=font("instrument-sans", 24),
        fill=muted,
    )
    image.save(OUT / "social.png", optimize=True)


if __name__ == "__main__":
    gate()
    setup()
    social()
