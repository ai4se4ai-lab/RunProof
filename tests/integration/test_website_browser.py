"""Use every feature of the website in a real browser.

Needs `pip install playwright axe-playwright-python` and a Chromium: either `playwright install chromium`
or the path of an installed one in RUNPROOF_CHROMIUM. Without them, these tests are skipped.
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import re
import threading

import pytest

from ..conftest import ROOT

SITE = ROOT / "website"
if not SITE.is_dir():
    pytest.skip("no website in this copy", allow_module_level=True)
api = pytest.importorskip("playwright.sync_api")
expect = api.expect

TEXT = (SITE / "data.js").read_text(encoding="utf-8")
DATA = json.loads(TEXT[TEXT.index("{") : TEXT.rindex("}") + 1])
SIZES = {"phone": (390, 844), "small": (320, 640), "tablet": (1024, 768), "desktop": (1440, 900)}
HOSTS = ["claude-code", "codex", "gemini-cli", "opencode", "cursor", "copilot-vscode", "windsurf", "cline"]
VERDICTS = {"pass": "PASS", "fail": "FAIL", "insufficient_evidence": "NOT ENOUGH EVIDENCE"}


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/favicon.ico":  # Chromium asks for this by itself when an image fills the tab
            self.send_response(204)
            self.end_headers()
        else:
            super().do_GET()


@pytest.fixture(scope="module")
def address():
    handler = functools.partial(Quiet, directory=str(SITE))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}/"
        server.shutdown()


@pytest.fixture(scope="module")
def browser():
    with api.sync_playwright() as playwright:
        try:
            found = playwright.chromium.launch(executable_path=os.environ.get("RUNPROOF_CHROMIUM"))
        except api.Error as problem:
            pytest.skip(f"no Chromium: {problem.message.splitlines()[0]}")
        yield found
        found.close()


@pytest.fixture
def visit(browser, address):
    """Open the page with the given options. Any script error or failed request fails the test."""
    problems, contexts = [], []

    def go(size="desktop", script=None, clipboard=True, **options):
        width, height = SIZES[size]
        context = browser.new_context(viewport={"width": width, "height": height}, **options)
        contexts.append(context)
        if clipboard:
            context.grant_permissions(["clipboard-read", "clipboard-write"])
        if script:
            context.add_init_script(script)
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("console", lambda m: problems.append(m.text) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: problems.append(str(e)))
        page.on("response", lambda r: problems.append(f"{r.status} {r.url}") if r.status >= 400 else None)
        page.on("request", lambda r: problems.append(r.url) if not r.url.startswith(address) else None)
        page.goto(address)
        return page

    yield go
    for context in contexts:
        context.close()
    assert not problems


def clipboard(page):
    return page.evaluate("navigator.clipboard.readText()")


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("size", SIZES)
def test_layout_images_and_accessibility(visit, size, scheme):
    axe = pytest.importorskip("axe_playwright_python.sync_playwright").Axe()
    page = visit(size, color_scheme=scheme, reduced_motion="reduce")
    page.evaluate("document.querySelectorAll('img').forEach(i => { i.loading = 'eager' })")
    page.wait_for_function("[...document.images].every(i => i.complete)")
    assert page.evaluate("[...document.images].filter(i => !i.naturalWidth).map(i => i.src)") == []
    page.evaluate("document.fonts.ready.then(() => true)")
    for font in ("Instrument Sans", "JetBrains Mono", "Newsreader"):
        assert page.evaluate("name => document.fonts.check(`16px '${name}'`)", font), font
    for tool in range(6):  # content changes with each tab, so check the width for each
        page.locator("#tool-list button").nth(tool).click()
        page.locator("#host-tabs button").nth(tool).click()
        page.locator("#use-list button").nth(tool % 5).click()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    found = axe.run(page).response["violations"]
    assert [(v["id"], [n["target"] for n in v["nodes"]]) for v in found] == []


@pytest.mark.parametrize("size", ["phone", "desktop"])
def test_every_page_link_shows_its_section(visit, size):
    page = visit(size, reduced_motion="reduce")
    links = page.locator('a[href^="#"]:not(.skip):visible')
    assert links.count() >= 4

    def follow(link):
        target = link.get_attribute("href")
        link.click()
        assert page.evaluate("location.hash") == target
        if target != "#main":
            header = page.locator(".nav").bounding_box()
            heading = page.locator(f"{target} h2").first
            expect(heading).to_be_in_viewport()
            assert heading.bounding_box()["y"] >= header["y"] + header["height"], target

    for index in range(links.count()):
        follow(links.nth(index))
    if size == "phone":
        for index in range(page.locator("#menu a").count()):
            page.click("#menu-button")
            follow(page.locator("#menu a").nth(index))
            expect(page.locator("#menu")).to_be_hidden()


def test_skip_link_is_the_first_stop(visit):
    page = visit()
    page.keyboard.press("Tab")
    expect(page.locator(".skip")).to_be_focused()
    expect(page.locator(".skip")).to_be_in_viewport()
    page.keyboard.press("Enter")
    assert page.evaluate("location.hash") == "#main"


def test_theme_follows_the_system_and_remembers_a_choice(visit):
    page = visit(color_scheme="dark")
    button, background = page.locator("#theme"), "getComputedStyle(document.body).backgroundColor"
    dark = page.evaluate(background)
    expect(button).to_have_accessible_name("Use light theme")
    page.emulate_media(color_scheme="light")
    expect(button).to_have_accessible_name("Use dark theme")
    assert page.evaluate(background) != dark
    button.click()
    expect(button).to_have_accessible_name("Use light theme")  # the change is animated
    assert page.evaluate(background) == dark
    page.reload()
    expect(button).to_have_accessible_name("Use light theme")
    assert page.evaluate(background) == dark


def test_page_works_when_storage_is_blocked(visit):
    page = visit(script="Object.defineProperty(window, 'localStorage', { get() { throw new Error('blocked') } })")
    page.locator("#theme").click()
    expect(page.locator("#theme")).to_have_accessible_name("Use light theme")
    expect(page.locator("#verdict")).to_have_text("FAIL")


def test_every_change_shows_its_recorded_result(visit):
    page = visit()
    assert set(DATA["scenarios"]) == {"read", "model", "prompt", "history", "partial"}
    for key, real in DATA["scenarios"].items():
        page.click(f"[data-use={key}]")
        assert page.locator("#use-list [aria-pressed=true]").count() == 1
        detail = page.locator("#use-detail")
        expect(detail.locator(".stamp")).to_have_text(VERDICTS[real["decision"]])
        assert detail.locator(".cells i").count() == 12
        assert detail.locator(".cells .no").count() == len(real["failing"])
        assert detail.locator(".cells .gone").count() == len(real["missing"])
        for case in (*real["failing"], *real["missing"]):
            expect(detail.locator(".count")).to_contain_text(case)
        expect(detail.locator(".nums")).to_contain_text(f"{real['metrics']['input_tokens'][1]:,}")


@pytest.mark.parametrize(("name", "steps"), [("trial", 6), ("cache", 6), ("suite", 6), ("session", 10)])
def test_players_step_through_and_play(visit, name, steps):
    page = visit(reduced_motion="reduce")
    player = page.locator(f"#{name}")
    button = {text: player.get_by_role("button", name=text, exact=True) for text in ("Play", "Pause", "Back", "Next")}
    player.scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    expect(player.locator(".count")).to_have_text(f"{steps} of {steps}")  # nothing starts by itself
    assert player.locator(".later").count() == 0
    expect(button["Next"]).to_be_disabled()
    for step in range(steps - 1, 0, -1):
        button["Back"].click()
        expect(player.locator(".count")).to_have_text(f"{step} of {steps}")
        expect(player.locator(f"[data-at='{step + 1}']").first).to_be_hidden()
    expect(button["Back"]).to_be_disabled()
    button["Play"].click()
    expect(player.locator(".count")).to_have_text(f"2 of {steps}")
    button["Pause"].click()
    expect(button["Play"]).to_be_visible()


def test_players_start_in_view(visit):
    page = visit()
    page.locator("#cache").scroll_into_view_if_needed()
    expect(page.locator("#cache").get_by_role("button", name="Pause")).to_be_visible()


def test_gate_lab_shows_every_recorded_decision(visit):
    page = visit()
    assert len(DATA["outcomes"]) == 27
    for key, outcome in DATA["outcomes"].items():
        version, limit, cost = key.split("|")
        page.check(f"input[value={version}]")
        page.select_option("#limit", limit)
        page.select_option("#cost", cost)
        assert page.text_content("#verdict") == VERDICTS[outcome["decision"]], key
        assert page.text_content("#verdict-text").endswith(f"Exit code {outcome['exit']}."), key
        assert page.locator("#gates li").all_text_contents() == [
            {"pass": "Pass", "fail": "Fail"}.get(g["status"], "Unknown") + g["reason"] for g in outcome["gates"]
        ]
        wrong, gone = {"candidate": (0, 0), "shortcut": (2, 0), "incomplete": (0, 1)}[version]
        cells = page.locator("#new-cells i")
        assert (cells.count(), page.locator("#new-cells .no").count()) == (20, wrong)
        assert page.locator("#new-cells .gone").count() == gone
        command = page.text_content("#lab-command")
        assert f"--max-new-failures {limit}" in command
        assert ("--min-cost-reduction" in command) == (cost != "none")
        assert ("shortcut.jsonl" in command) == (version == "shortcut")


def test_gate_lab_works_with_the_keyboard(visit):
    page = visit()
    page.focus("input[value=shortcut]")
    page.keyboard.press("ArrowUp")
    expect(page.locator("#verdict")).to_have_text("PASS")
    page.focus("#cost")
    page.keyboard.press("End")
    expect(page.locator("#verdict")).to_have_text("FAIL")


@pytest.mark.parametrize("size", ["phone", "desktop"])
def test_every_assistant_tab(visit, size):
    page = visit(size)
    tabs, panel = page.locator("#host-tabs [role=tab]"), page.locator("#host-panel")
    assert tabs.count() == len(HOSTS) + 2
    for index in range(tabs.count()):
        tab = tabs.nth(index)
        tab.click()
        expect(tab).to_have_attribute("aria-selected", "true")
        assert page.locator("#host-tabs [aria-selected=true]").count() == 1
        expect(panel.locator("h3")).to_have_text(tab.text_content())
        assert panel.get_attribute("aria-labelledby") == tab.get_attribute("id")
        guide = panel.locator(".host-link a").get_attribute("href").split("/blob/main/")[1]
        assert (ROOT / guide).is_file()
        setup = page.text_content("#host-setup")
        if index < len(HOSTS):
            host = HOSTS[index]
            assert setup.count(f"--host {host}") == 3 and "--apply" in setup
            assert ("--scope user" in setup) == (host == "cline")
            assert panel.locator(".host-grid h4").count() == 4
            # The files named on the page are the ones named in the host's guide.
            text = (ROOT / f"docs/hosts/{host}.md").read_text(encoding="utf-8")
            written = panel.locator(".host-grid p").first.text_content().split(", plus")[0]
            assert all(f"`{name}`" in text for name in written.split(" and ")), written
    page.click("#tab-other")
    assert json.loads(page.text_content("#host-setup"))["mcpServers"]["runproof"]["args"][-2] == "--project-root"
    page.click("#tab-hosted")
    assert "--format json" in page.text_content("#host-setup")


def test_assistant_tabs_with_the_keyboard(visit):
    page = visit()
    page.focus("#tab-claude-code")
    for key, name in (
        ("ArrowDown", "codex"), ("ArrowRight", "gemini-cli"), ("ArrowUp", "codex"), ("ArrowLeft", "claude-code"),
        ("ArrowUp", "hosted"), ("ArrowDown", "claude-code"), ("End", "hosted"), ("Home", "claude-code"),
    ):  # fmt: skip
        page.keyboard.press(key)
        expect(page.locator(f"#tab-{name}")).to_be_focused()
        expect(page.locator(f"#tab-{name}")).to_have_attribute("aria-selected", "true")
    page.keyboard.press("Tab")
    expect(page.locator("#host-panel")).to_be_focused()


def test_every_tool_shows_its_recorded_reply(visit):
    page = visit()
    for entry in DATA["mcp"]:
        button = page.locator(f"#tool-list [data-tool={entry['tool']}]")
        button.click()
        expect(button).to_have_attribute("aria-pressed", "true")
        assert page.locator("#tool-list [aria-pressed=true]").count() == 1
        expect(page.locator("#tool-detail .reply p").first).to_have_text(entry["result"]["summary"])
        page.click("#tool-detail summary")
        shown = page.locator("#tool-detail details pre")
        expect(shown).to_be_visible()
        assert json.loads(shown.text_content()) == {"arguments": entry["arguments"], "result": entry["result"]}
    assert len(DATA["mcp"]) == page.locator("#tool-list button").count() == 6


def test_every_copy_button(visit):
    page = visit()

    def check(buttons):
        for index in range(buttons.count()):
            button = buttons.nth(index)
            source = button.get_attribute("data-copy")
            page.evaluate("navigator.clipboard.writeText('')")
            button.click()
            expect(button).to_have_text("Copied")
            expect(page.locator("#status")).to_have_text("Copied")
            assert clipboard(page) == page.text_content(f"#{source}") != ""

    check(page.locator(".copy"))
    first = page.locator(".copy").first
    expect(first).to_have_text("Copy")  # the label returns
    for tab in ("codex", "hosted"):
        page.click(f"#tab-{tab}")
        check(page.locator("#host-panel .copy"))
    for index in range(page.locator(".prompt").count()):
        prompt = page.locator(".prompt").nth(index)
        prompt.click()
        expect(prompt).to_contain_text("Copied")
        assert clipboard(page) == prompt.get_attribute("data-text")


def test_copy_says_so_when_the_browser_blocks_it(visit):
    """This is what happens over plain HTTP from another machine."""
    page = visit(clipboard=False, script="Object.defineProperty(navigator, 'clipboard', { value: undefined })")
    button = page.locator(".copy").first
    button.click()
    expect(button).to_have_text("Select and copy")
    expect(button).to_have_text("Copy")


def test_animations_play_pause_and_stop_out_of_view(visit):
    page = visit()
    figures = page.locator(".motion")
    assert figures.count() == 2
    for index in range(2):
        figure = figures.nth(index)
        image, button = figure.locator("img"), figure.locator(".motion-toggle")
        figure.scroll_into_view_if_needed()
        expect(image).to_have_attribute("src", re.compile(r"\.gif$"))
        expect(button).to_have_text("Pause")
        button.click()
        expect(image).to_have_attribute("src", re.compile(r"\.png$"))
        expect(button).to_have_accessible_name("Play animation")
        page.locator("footer").scroll_into_view_if_needed()
        figure.scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        expect(image).to_have_attribute("src", re.compile(r"\.png$"))  # a pause is respected after scrolling
        button.click()
        expect(image).to_have_attribute("src", re.compile(r"\.gif$"))
        page.locator("footer").scroll_into_view_if_needed()
        expect(image).to_have_attribute("src", re.compile(r"\.png$"))


def test_reduced_motion_never_starts_by_itself(visit):
    page = visit(reduced_motion="reduce")
    for figure in page.locator(".motion").all():
        figure.scroll_into_view_if_needed()
        page.wait_for_timeout(150)
        expect(figure.locator("img")).to_have_attribute("src", re.compile(r"\.png$"))
        figure.locator(".motion-toggle").click()
        expect(figure.locator("img")).to_have_attribute("src", re.compile(r"\.gif$"))


@pytest.mark.parametrize(
    ("values", "label", "money", "wrong"),
    [
        ({}, "You would save", "USD 270.00", "10,000"),
        ({"new": "0.02"}, "You would pay an extra", "USD 800.00", "10,000"),
        ({"bad": "0"}, "You would save", "USD 270.00", "0"),
        ({"runs": "0"}, "You would save", "USD 0.00", "0"),
        ({"runs": "2000000", "cases": "3", "bad": "1"}, "You would save", "USD 5,400.00", "666,667"),
        ({"runs": ""}, "You would save", "-", "-"),
        ({"old": "-1"}, "You would save", "-", "-"),
        ({"cases": "0"}, "You would save", "-", "-"),
        ({"bad": "21"}, "You would save", "-", "-"),
    ],
)
def test_calculator(visit, values, label, money, wrong):
    page = visit()
    for name, value in values.items():
        page.fill(f"#k-{name}", value)
    expect(page.locator("#o-label")).to_have_text(label)
    expect(page.locator("#o-save")).to_have_text(money)
    expect(page.locator("#o-bad")).to_have_text(wrong)
    expect(page.locator("#o-note")).to_contain_text("Fill in every field" if money == "-" else "assumes")
    page.press("#k-runs", "Enter")
    assert "?" not in page.url  # Enter must not submit the form and reload the page


def test_questions_open_and_the_report_opens(visit):
    page = visit()
    for item in page.locator(".faq details").all():
        expect(item.locator("p")).to_be_hidden()
        item.locator("summary").press("Enter")
        expect(item.locator("p")).to_be_visible()
    page.click(".shot:visible")
    page.wait_for_url("**/assets/report.png")


def test_page_is_readable_without_javascript(visit):
    page = visit(java_script_enabled=False, clipboard=False)
    for target in (
        "#why",
        "#uses",
        "#cache .bad.card",
        "#gate",
        "#suite .stamp.fail",
        "#session .good .msg",
        "#start",
        "#host-setup",
        "#tools",
        "#benefits",
    ):
        expect(page.locator(target)).to_be_visible()
    for name in ("setup", "discover", "compare"):
        assert name in page.text_content("#assistants") + page.text_content("#tools")
