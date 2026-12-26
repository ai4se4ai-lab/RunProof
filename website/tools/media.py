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

BG, BAR, LINE = "#0f1620", "#17202c", "#2a3646"
TEXT, MUTED = "#dbe3ee", "#93a1b4"
PASS, FAIL, ACCENT = "#56d391", "#ff8178", "#9db2ff"


def font(name: str, size: int, weight: int = 400) -> ImageFont.FreeTypeFont:
    ttf = TTFont(OUT / f"fonts/{name}.woff2")
    ttf.flavor = None
    raw = io.BytesIO()
    ttf.save(raw)
    raw.seek(0)
    face = ImageFont.truetype(raw, size)
    face.set_variation_by_axes([weight])
    return face


MONO, MONO_B = font("geist-mono", 19), font("geist-mono", 19, 650)
SANS, SANS_B = font("geist", 21), font("geist", 21, 600)
SMALL, BIG = font("geist", 17), font("geist", 34, 600)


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


def wrap(draw: ImageDraw.ImageDraw, text: str, face: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=face) > width and current:
            lines.append(current)
            current = word
        else:
            current = trial
    return [*lines, current]


def assistant() -> None:
    reel = Reel((960, 610), "Recorded tool results and answer, shortened. Synthetic data")
    question = "Did my change make this agent cheaper without breaking any cases?"
    calls = [
        ("runproof_discover", "Found 2 datasets and one matching pair that shares 12 cases."),
        ("runproof_compare", "decision: fail. 2 previously correct cases now fail, out of 12."),
    ]
    answer = [
        ("No. The change is cheaper but fails the gate:", FAIL, SANS_B),
        ("2 previously correct cases now break.", FAIL, SANS_B),
        ("Cost: USD 0.000696 to 0.000552 (20.69% less)", TEXT, SANS),
        ("Correct answers: 12 to 10 of 12 matched cases", TEXT, SANS),
        ("Next: don't merge. Review the 2 newly failing cases.", TEXT, SANS),
    ]

    def paint(typed: int, tools: float, lines: int) -> Image.Image:
        image, draw = reel.canvas()
        draw.rounded_rectangle((200, 68, 936, 128), 10, fill="#24314a")
        draw.text((224, 85), question[:typed], font=SANS, fill=TEXT)
        y = 156
        for index, (name, result) in enumerate(calls):
            if tools <= index:
                break
            done = tools >= index + 1
            draw.rounded_rectangle((24, y, 936, y + 82), 10, outline=LINE, width=2)
            draw.text((46, y + 13), name, font=MONO_B, fill=ACCENT)
            draw.text((46, y + 44), result if done else "running...", font=SMALL, fill=TEXT if done else MUTED)
            y += 98
        for text, fill, face in answer[:lines]:
            draw.text((24, y + 12), text, font=face, fill=fill)
            y += 36
        return image

    for end in range(2, len(question) + 3, 3):
        reel.add(paint(end, 0, 0), 60)
    reel.times[-1] = 700
    for tools in (0.5, 1, 1.5, 2):
        reel.add(paint(99, tools, 0), 600 if tools % 1 else 1400)
    for lines in range(1, 6):
        reel.add(paint(99, 2, lines), 450)
    reel.times[-1] = 5000
    reel.save("assistant")


def cache() -> None:
    """The playground's shortcut, step by step. Values are from examples/agent-playground/cases.json."""
    reel = Reel((960, 560), "The shortcut in examples/agent-playground/app.py")
    rows = {"north": 84, "south": 276}
    ask = {"north": ("quote-03", "customer north"), "south": ("quote-06", "customer south")}

    def card(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], lines: list[tuple], edge: str = LINE) -> None:
        draw.rounded_rectangle(box, 10, fill=BAR, outline=edge, width=2)
        y = box[1] + 16
        for text, face, fill in lines:
            draw.text((box[0] + 20, y), text, font=face, fill=fill)
            y += 32

    def arrow(draw: ImageDraw.ImageDraw, start: tuple, end: tuple, progress: float, fill: str) -> None:
        draw.line((*start, *end), fill=LINE, width=3)
        x, y = (start[i] + (end[i] - start[i]) * progress for i in (0, 1))
        draw.line((*start, x, y), fill=fill, width=3)
        draw.ellipse((x - 7, y - 7, x + 7, y + 7), fill=fill)

    def paint(step: int, progress: float, caption: str) -> Image.Image:
        image, draw = reel.canvas()
        for number, who in enumerate(("north", "south")):
            first = number * 3
            if step < first:
                continue
            top = rows[who]
            title, customer = ask[who]
            card(
                draw,
                (24, top, 268, top + 136),
                [(title, SANS_B, TEXT), (customer, SANS, TEXT), ("parcel 103", MONO, ACCENT)],
            )
            middle = (356, 278) if who == "south" else (356, 216)
            source = (270, top + 68)
            if step >= first + 1:
                arrow(draw, source, middle, progress if step == first + 1 else 1, ACCENT)
            if step >= first + 2:
                tone = PASS if who == "north" else FAIL
                start = (606, middle[1])
                arrow(draw, start, (690, top + 68), progress if step == first + 2 else 1, tone)
                if step > first + 2 or progress >= 1:
                    verdict = "correct" if who == "north" else "wrong, expected 25 EUR"
                    card(
                        draw,
                        (692, top, 936, top + 136),
                        [
                            ("Answer", SMALL, MUTED),
                            ("11 EUR", BIG, tone),
                            ("", SMALL, tone),
                        ],
                        tone,
                    )
                    draw.text((712, top + 96), verdict, font=SMALL, fill=tone)
        stored = step >= 2 or (step == 1 and progress >= 1)
        entry = ("103: 1 kg, zone 3", MONO, TEXT) if stored else ("empty", MONO, MUTED)
        card(
            draw,
            (358, 180, 604, 314),
            [("Shared cache", SANS_B, TEXT), ("key: parcel only", SMALL, MUTED), entry],
            ACCENT,
        )
        draw.line((24, 446, 936, 446), fill=LINE)
        for index, line in enumerate(wrap(draw, caption, SANS, 900)):
            draw.text((24, 466 + index * 32), line, font=SANS, fill=TEXT)
        return image

    script = [
        (0, "North asks for a price for its parcel 103."),
        (1, "The cache is empty, so the agent looks the parcel up and keeps it: 1 kg, zone 3."),
        (2, "5 + 2 x 1 x 3 = 11 EUR. Correct."),
        (3, "South has a different parcel, also numbered 103: 5 kg, zone 2."),
        (4, "The key leaves out the customer, so the cache returns north's parcel. No lookup, lower cost."),
        (5, "No error, 20.69% cheaper, and wrong. Only a check on the same case shows it."),
    ]
    for step, caption in script:
        moving = step % 3 != 0
        for tick in range(1, 9 if moving else 2):
            reel.add(paint(step, tick / 8 if moving else 1, caption), 70)
        reel.times[-1] = 2300
    reel.times[-1] = 5000
    reel.save("cache")


def social() -> None:
    image = Image.new("RGB", (1200, 630), "#f3f6f8")
    draw = ImageDraw.Draw(image)
    draw.text((72, 60), "RunProof", font=font("geist", 40, 650), fill="#121a24")
    title = font("geist", 82, 650)
    draw.text((72, 172), "Your agent got cheaper.", font=title, fill="#121a24")
    draw.text((72, 268), "Is it still right?", font=title, fill="#2447d8")
    body = font("geist", 32)
    draw.text((72, 400), "Compare two versions on the same cases, offline.", font=body, fill="#45525f")
    for index in range(20):
        x, wrong = 72 + index * 53, index in (10, 11)
        draw.rounded_rectangle((x, 500, x + 41, 541), 8, fill="#c5342b" if wrong else "#16794a")
    draw.text(
        (72, 562),
        "Demo shortcut: 22.22% cheaper, 2 of 20 answers now wrong. Synthetic data.",
        font=font("geist", 24),
        fill="#45525f",
    )
    image.save(OUT / "social.png", optimize=True)


if __name__ == "__main__":
    gate()
    setup()
    assistant()
    cache()
    social()
