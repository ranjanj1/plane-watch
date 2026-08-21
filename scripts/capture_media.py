"""Capture the README screenshots and demo clip from the running app.

Dev-only helper. Needs the web UI running and two extras that are deliberately
not in requirements.txt:

    ./.venv/bin/pip install playwright
    ./.venv/bin/playwright install chromium
    ./.venv/bin/python webapp.py          # in another shell
    ./.venv/bin/python scripts/capture_media.py

Writes PNGs and a webm into docs/. Turning the webm into docs/demo.gif is left
to ffmpeg; see the command printed at the end.
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
URL = "http://127.0.0.1:5055"

VIEWPORT = {"width": 1400, "height": 880}
RECORD_SECONDS = 40


def wait_for_planes(page, timeout_ms=45000):
    """Block until the sidebar actually has aircraft in it."""
    page.wait_for_selector(".plane-row", timeout=timeout_ms)
    # Let the dark basemap tiles finish so the shot isn't half grey.
    page.wait_for_timeout(4000)


def main():
    DOCS.mkdir(exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        context = browser.new_context(
            viewport=VIEWPORT,
            device_scale_factor=2,
            record_video_dir=str(DOCS / "_video"),
            record_video_size=VIEWPORT,
        )
        page = context.new_page()
        page.goto(URL)
        wait_for_planes(page)

        # 1. The main view: map, cone, list.
        page.screenshot(path=str(DOCS / "screenshot-map.png"))
        print("wrote docs/screenshot-map.png")

        # 2. Detail card for whichever aircraft is nearest.
        page.click(".plane-row")
        page.wait_for_selector("#detail:not([hidden])", timeout=10000)
        page.wait_for_timeout(1200)
        page.screenshot(path=str(DOCS / "screenshot-detail.png"))
        print("wrote docs/screenshot-detail.png")

        # 3. "Visible only" filtered view.
        page.click("#detailClose")
        page.click("#visBtn")
        page.wait_for_timeout(1500)
        page.screenshot(path=str(DOCS / "screenshot-visible-only.png"))
        print("wrote docs/screenshot-visible-only.png")

        # 4. Let the recording run on the unfiltered live map so aircraft visibly move.
        page.click("#visBtn")
        print(f"recording {RECORD_SECONDS}s of live traffic ...")
        page.wait_for_timeout(RECORD_SECONDS * 1000)

        video = page.video
        context.close()   # the webm is only finalised on context close
        # The path has to be read before sync_playwright() tears the loop down.
        src = Path(video.path())
        browser.close()

    dest = DOCS / "demo.webm"
    src.replace(dest)
    print(f"wrote {dest.relative_to(ROOT)}")
    print("\nNow make the GIF:\n"
          f"  ffmpeg -i {dest.relative_to(ROOT)} -vf "
          '"fps=6,scale=900:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse" '
          "-loop 0 docs/demo.gif")


if __name__ == "__main__":
    sys.exit(main())
