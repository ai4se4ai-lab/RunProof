# RunProof website

A static page: plain HTML, CSS and JavaScript. It has no build step, no dependencies, no analytics and no external requests.

## Preview

From the repository root:

```bash
python3 -m http.server 4321 --bind 127.0.0.1 --directory website
```

Open <http://127.0.0.1:4321/>. Press Ctrl+C to stop.

### Open it from another machine

`127.0.0.1` accepts connections only from the machine that runs the server.

**SSH tunnel (private, copy buttons work).** Start the server as above. Then run this on your own machine and open <http://127.0.0.1:4321/> there:

```bash
ssh -L 4321:127.0.0.1:4321 USER@SERVER
```

**Local network.** Anyone on the network can open the page while it runs. Find the server's address with `hostname -I`, then use it in place of `SERVER_ADDRESS`:

```bash
python3 -m http.server 4321 --bind SERVER_ADDRESS --directory website
```

Open `http://SERVER_ADDRESS:4321/`. Browsers block one-click copying on plain HTTP addresses, so the copy buttons show "Select and copy".

| Problem | One step |
|---|---|
| The page does not load | A firewall may block the port. With `ufw`: `sudo ufw allow from YOUR_NETWORK to any port 4321 proto tcp`, for example `192.168.1.0/24` |
| "Address already in use" | See what uses it with `ss -ltnp \| grep 4321`, or choose another port |

## What the page shows is recorded, not typed

| File | Made by | Content |
|---|---|---|
| `data.js` | `tools/capture.py` | Every decision in the gate lab, the five everyday changes, and replies from the real MCP server |
| The five changes in `data.js` | `tools/scenarios.py`, run by `capture.py` | Scripted agents. RunProof's decisions, counts and findings are real |
| `tools/capture.json` | `tools/capture.py` | Terminal output used in the animations |
| `assets/*.gif` and their `.png` stills, `assets/social.png` | `tools/media.py` | Animations of that output, shortened and with edited timing |
| `assets/report.png`, `assets/report-dark.png` | by hand | Screenshots of the HTML report for the demo's shortcut, 750 by 845 at double resolution |
| `assets/icons.svg` | `tools/icons.py` | Every icon, in one file |

Some text is written by hand, and the page says so: the code diffs and lessons in the five changes, the conversation around the recorded decisions in the session diagram, and the wording of the question and answers in the hero diagram. The hero diagram shows `case-011` of the built-in demo, and a test checks it against the demo. The test case diagram shows the output of `examples/test_suite/improve_suite.py`, and its chart shows `devtools/suite_lab/round2.json`. A test checks both. The parcel story uses values from `examples/agent-playground/cases.json`.

After a change to RunProof's output:

```bash
python website/tools/capture.py --report report.html   # project environment with the mcp extra
python website/tools/media.py                          # needs Pillow, fontTools and brotli
python -m pytest tests/integration/test_website.py
```

Then open `report.html`, take new light and dark screenshots if it changed, and delete the file.

Measured results come from [VALIDATION_REPORT.md](../VALIDATION_REPORT.md), and assistant facts from the [host guides](../docs/hosts/README.md). Change them there first. Published studies are linked next to each claim.

## Test in a browser

`tests/integration/test_website_browser.py` uses every feature in Chromium with Playwright: all 27 gate decisions, the five changes, step-by-step diagrams, each assistant and tool, copy buttons, animations, calculator, themes, keyboard use, four screen sizes and an accessibility check. It starts its own server.

```bash
python -m pip install playwright axe-playwright-python
playwright install chromium     # or set RUNPROOF_CHROMIUM to the path of an installed one
python -m pytest -n 4 tests/integration/test_website_browser.py
```

Without Playwright or Chromium the tests are skipped, also in CI. A skip is not a pass.

## Deploy

`.github/workflows/website.yml` publishes to GitHub Pages. It runs only when someone starts it.

1. In the repository settings, set **Pages > Source** to **GitHub Actions**.
2. Start **Website** from the Actions tab on `main`.

The address will be `https://ai4se4ai-lab.github.io/RunProof/`. If you use another one, change `og:image` in `index.html`.

## Design

Colors and fonts follow [majidbabaei.com](https://majidbabaei.com), in light and dark. They are variables at the top of `styles.css`: teal means right, rose means broken, ochre means unknown, and orange is the brand color. Text next to each color says the same thing.

- **Fonts:** Newsreader, Instrument Sans and JetBrains Mono, under the [SIL Open Font License](assets/fonts/LICENSE.txt).
- **Icons:** Phosphor Icons and, for the assistants, Simple Icons. See [the licenses](assets/ICONS.txt).
- **Motion:** diagrams and animations play once in view. With reduced motion, nothing starts by itself.
