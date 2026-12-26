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
| `data.js` | `tools/capture.py` | Every decision in the gate lab, and one session with the real MCP server |
| `tools/capture.json` | `tools/capture.py` | Terminal output used in the animations |
| `assets/*.gif` and their `.png` stills, `assets/social.png` | `tools/media.py` | Animations of that output, shortened and with edited timing |
| `assets/report.png` | by hand | Screenshot of the HTML report for the demo's shortcut |

The assistant's answer in `assistant.gif` is shortened from the OpenCode session in the main README. The parcel animation uses values from `examples/agent-playground/cases.json`.

After a change to RunProof's output:

```bash
python website/tools/capture.py --report report.html   # project environment with the mcp extra
python website/tools/media.py                          # needs Pillow, fontTools and brotli
python -m pytest tests/integration/test_website.py
```

Then open `report.html`, take a new screenshot if it changed, and delete the file.

Measured results come from [VALIDATION_REPORT.md](../VALIDATION_REPORT.md), and assistant facts from the [host guides](../docs/hosts/README.md). Change them there first. Published studies are linked next to each claim.

## Test in a browser

`tests/integration/test_website_browser.py` uses every feature in Chromium with Playwright: all 27 gate decisions, each assistant and tool, copy buttons, animations, calculator, themes, keyboard use, four screen sizes and an accessibility check. It starts its own server.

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

## Fonts

Geist and Geist Mono, under the [SIL Open Font License](assets/fonts/LICENSE.txt).
