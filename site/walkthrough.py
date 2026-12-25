"""Takes the screenshots on the website's page how-it-works/ from the real program, clicking through a case as a CA does.

The one program starts on a new, empty data folder with the screens built in web/out, and a case runs on the test
pack's made-up tradebooks (testpack/out/seeded). Each screen is taken at 1280 by 800 with twice the pixels, a ring is
drawn around what the step presses, and the screen is kept in site/public/how-it-works at 1600 pixels wide, as WebP.
A screen is cut short above any words the public site does not show: the data folder's path on the first screen, and
the names in check.py's NAMES_KEPT_OFF, such as the brokers whose files the workflows read. The page's width and height
for each screen are written as the screen comes out, since a screen cut short changes height.

The words on the page are written by hand, so each step also names words its screen must show. When a screen no
longer shows them, nothing is written and the script says which: change the page's words, then these.

Run it from the repository, with the screens built, the test pack written, and the service, Playwright and Pillow
installed:

    (cd web && npm ci && ARTH_EXPORT=1 npm run build)
    python3 testpack/make_pack.py --out testpack/out
    python3 -m venv /tmp/walk
    /tmp/walk/bin/pip install -e engine -e service playwright pillow
    /tmp/walk/bin/playwright install chromium
    /tmp/walk/bin/python site/walkthrough.py

Then check the site with python3 site/check.py.
"""

import io
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parent
ROOT = SITE.parent
OUT = SITE / "public" / "how-it-works"
SCREENS = ROOT / "web" / "out"
SAMPLES = ROOT / "testpack" / "out" / "seeded"
FILES = ("tradebook-EQ-2025-26.csv", "tradebook-FO-2025-26.csv")

sys.path.insert(0, str(SITE))
from check import NAMES_KEPT_OFF  # noqa: E402  the names the public site does not use, from the site's own check

WIDTH, HEIGHT, DENSITY = 1280, 800, 2  # the screen in CSS pixels, taken with twice the pixels
KEPT = 1600  # pixels wide, for a screen the full width of the window
RING, GLOW = (10, 110, 116, 255), (25, 224, 204, 140)  # ArthTrace's teal, dark enough to show on a white screen

# The words each screen must show, as the page's words for that step depend on them.
WORDS = {
    "01-firm": ["Set up ArthTrace for your firm", "Save and start a case"],
    "02-workflow": ["ITR-3 for a trader with equity and F&O activity"],
    "03-case": ["Never a client's name or PAN", "Synthetic test data", "Real client files", "Create case"],
    "04-consent": ["A run is refused without it", "Record consent"],
    "05-files": ["Added to the case."],
    "06-run": ["Run reconciliation"],
    "07-figures": ["₹4,77,541.75", "Awaiting CA confirmation", "Evidence"],
    "08-evidence": ["45 closed quantities"],
    "09-trade": ["563 sold", "290.2 bought", "₹24,552.00", "row 2", "row 8", "Source line"],
    "10-source": ["as the tradebook has it", "row 2"],
    "11-exception": ["11, 12", "Accept", "Reject", "Note", "Your decision makes a new run; this one stays as it is."],
    "12-evidence-pack": ["Download evidence pack", "the source files themselves are not in it"],
}

FIND = """(words) => {
  const pattern = new RegExp(words.map((w) => w.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&')).join('|'), 'i');
  const found = [];
  const walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walk.nextNode(); node; node = walk.nextNode()) {
    if (!pattern.test(node.textContent) || getComputedStyle(node.parentElement).visibility === 'hidden') continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    for (const r of range.getClientRects()) {
      if (r.width && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth) {
        found.push({top: r.top, bottom: r.bottom, words: node.textContent.trim().slice(0, 60)});
      }
    }
  }
  return found;
}"""


def start(data):
    """The one program on this computer, as a CA firm starts it, and the address it opened at."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = data.parent / (data.name + ".log")
    program = Path(sys.executable).parent / "arthtrace"
    with open(log, "w") as out:
        proc = subprocess.Popen([str(program), "--data", str(data), "--screens", str(SCREENS), "--port", str(port),
                                 "--no-browser"], stdout=out, stderr=subprocess.STDOUT)
    for _ in range(120):
        found = re.search(r"http://127\.0\.0\.1:\d+/", log.read_text())
        if found:
            return proc, found.group(0)
        if proc.poll() is not None:
            break
        time.sleep(0.25)
    proc.terminate()
    raise SystemExit("walkthrough: the program did not start:\n" + log.read_text())


def stop(proc):
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


class Walk:
    """The browser on the program, and each screen as it is taken, kept in memory until every screen is right."""

    def __init__(self, page, hidden):
        self.page, self.hidden, self.screens, self.missing = page, hidden, [], []

    def take(self, name, ring, cut_above=None):
        page = self.page
        for dismiss in page.get_by_role("button", name="Dismiss", exact=True).all():
            try:
                dismiss.click(timeout=2000)
            except Exception:  # a note can close by itself as it is pressed
                pass
        page.mouse.move(WIDTH - 1, 51)
        page.wait_for_timeout(700)
        text = page.locator("body").inner_text()
        self.missing += [f"{name}: {words}" for words in WORDS[name] if words not in text]
        bottom = page.viewport_size["height"]
        if cut_above is not None:
            bottom = min([bottom] + [int(box["y"]) - 4 for box in (part.bounding_box() for part in cut_above.all()) if box])
        for hit in page.evaluate(FIND, NAMES_KEPT_OFF + self.hidden):
            bottom = min(bottom, int(hit["top"]) - 8)
        if bottom < 300:
            raise SystemExit(f"walkthrough: {name} shows words the site does not use too high to cut them off")
        box = ring.first.bounding_box()
        if box is None:
            raise SystemExit(f"walkthrough: {name} has nothing to ring")
        self.screens.append((name, page.screenshot(), bottom, box))

    def keep(self):
        """Each screen cut, ringed and written, once every screen shows its words."""
        if self.missing:
            raise SystemExit("walkthrough: nothing written, as these screens no longer show what the page says:\n  "
                             + "\n  ".join(self.missing))
        OUT.mkdir(parents=True, exist_ok=True)
        sizes = {}
        for name, png, bottom, box in self.screens:
            image = Image.open(io.BytesIO(png)).convert("RGB").crop((0, 0, WIDTH * DENSITY, bottom * DENSITY))
            left, top = box["x"] - 6, box["y"] - 6  # a ring that runs past the cut runs off the picture, as the screen does
            right, low = box["x"] + box["width"] + 6, box["y"] + box["height"] + 6
            draw = ImageDraw.Draw(image, "RGBA")
            d = DENSITY
            draw.rounded_rectangle(((left - 3) * d, (top - 3) * d, (right + 3) * d, (low + 3) * d), radius=11 * d,
                                   outline=GLOW, width=3 * d)
            draw.rounded_rectangle((left * d, top * d, right * d, low * d), radius=8 * d, outline=RING, width=3 * d)
            size = (KEPT, round(image.height * KEPT / image.width))
            image.resize(size, Image.LANCZOS).save(OUT / f"{name}.webp", "WEBP", quality=82, method=6)
            print(f"{name}.webp  {size[0]} by {size[1]}")
            sizes[name] = size
        declare(sizes)


def declare(sizes):
    """The page's width and height for each screen, as the screen now is, so the browser keeps its room before it
    loads and draws it undistorted: a screen cut short above words the site does not use changes height."""
    page = OUT / "index.html"
    text = page.read_text(encoding="utf-8")
    for name, (width, height) in sizes.items():
        tag = re.compile(rf'(src="/how-it-works/{re.escape(name)}\.webp" width=")\d+(" height=")\d+(")')
        text, found = tag.subn(rf"\g<1>{width}\g<2>{height}\g<3>", text)
        if found != 1:
            raise SystemExit(f"walkthrough: how-it-works/index.html shows {name}.webp {found} times, not once")
    page.write_text(text, encoding="utf-8")


def walk(base, hidden):
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=DENSITY,
                                      reduced_motion="reduce", color_scheme="light")
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)[:200]))
        w = Walk(page, hidden)
        button = lambda name: page.get_by_role("button", name=name, exact=True)  # noqa: E731

        page.goto(base)
        page.locator("#first-firm-ref").fill("FIRM-SHARMA")
        w.take("01-firm", button("Save and start a case"), cut_above=page.locator(".data-folder"))
        button("Save and start a case").click()

        page.locator("#workflow-itr3_fno").click()
        reads = page.locator('[role="radiogroup"][aria-label="Workflow"] dt').filter(has_text="Reads")
        w.take("02-workflow", page.locator("#workflow-itr3_fno"), cut_above=reads)  # the cards' titles, not what they read
        if button("Continue").count():
            button("Continue").first.click()

        page.locator("#case-ref").fill("CLIENT-0042")
        page.select_option("#tax-year", "2025-26")
        w.take("03-case", page.locator("#case-ref"))
        button("Create case").click()

        page.locator("#consent-synthetic").check()
        w.take("04-consent", button("Record consent"))
        button("Record consent").click()
        button("Continue").first.click()

        page.locator("#documents").set_input_files([str(SAMPLES / f) for f in FILES])
        page.get_by_text("Added to the case.").nth(len(FILES) - 1).wait_for(timeout=30000)
        hits = page.evaluate(FIND, NAMES_KEPT_OFF)  # the step names the workflow's broker above the files: past it,
        if hits:  # with the window made shorter when the page is too short to scroll that far
            past = max(hit["bottom"] for hit in hits) + 2
            room = page.evaluate("document.documentElement.scrollHeight") - past
            page.set_viewport_size({"width": WIDTH, "height": max(480, min(HEIGHT, int(room)))})
            page.evaluate("y => window.scrollTo(0, y)", past)
        w.take("05-files", page.locator('ul.files[aria-label="Uploads"]'))
        page.set_viewport_size({"width": WIDTH, "height": HEIGHT})
        button("Continue").first.click()

        button("Run reconciliation").wait_for(timeout=15000)
        w.take("06-run", button("Run reconciliation"))
        button("Run reconciliation").click()
        page.wait_for_url("**/runs/**", timeout=120000)
        page.locator('table[aria-label="Figures"] tr.pick').first.wait_for(timeout=30000)

        evidence = page.locator('table[aria-label="Figures"] tr.pick td.actions button')
        w.take("07-figures", evidence)
        evidence.first.click()
        page.locator(".drawer tr.pick").first.wait_for(timeout=15000)
        w.take("08-evidence", page.locator(".drawer tr.pick"))
        page.locator(".drawer tr.pick").first.click()
        source = page.locator(".drawer").get_by_role("button", name="Source line", exact=True)
        source.first.wait_for(timeout=15000)
        print("the record:", " | ".join(page.locator(".drawer").first.inner_text().split("\n")[:24]))
        w.take("09-trade", source)
        source.first.click()
        page.locator(".drawer .source").first.wait_for(timeout=15000)
        print("its source line:", " | ".join(page.locator(".drawer .source").first.inner_text().split("\n")[:30]))
        w.take("10-source", page.locator(".drawer .source"))
        for _ in range(3):
            if page.locator(".drawer").count():
                page.keyboard.press("Escape")
                page.wait_for_timeout(400)

        exceptions = page.locator('table[aria-label="Exceptions"] tbody tr')
        exceptions.first.scroll_into_view_if_needed()
        exceptions.first.click()
        decision = page.locator('.drawer [role="radiogroup"][aria-label="Decision"]')
        decision.wait_for(timeout=15000)
        decision.scroll_into_view_if_needed()
        print("the exception:", " | ".join(page.locator(".drawer").first.inner_text().split("\n")[:30]))
        w.take("11-exception", decision)
        page.keyboard.press("Escape")
        page.wait_for_timeout(400)

        pack = button("Download evidence pack")
        pack.evaluate("button => button.scrollIntoView({block: 'center'})")
        w.take("12-evidence-pack", pack)
        browser.close()
    if errors:
        raise SystemExit("walkthrough: the screens raised errors:\n  " + "\n  ".join(errors))
    w.keep()


def main():
    missing = [str(p) for p in [SCREENS / "index.html"] + [SAMPLES / f for f in FILES] if not p.is_file()]
    if missing:
        raise SystemExit("walkthrough: build the screens and write the test pack first; missing " + ", ".join(missing))
    place = Path(tempfile.mkdtemp(prefix="arthtrace-walk-"))
    data = place / "data"
    proc, base = start(data)
    try:
        walk(base, [place.name])
    finally:
        stop(proc)
        shutil.rmtree(place, ignore_errors=True)


if __name__ == "__main__":
    main()
