"""Opt-in isolated integration test with the local Brass document."""
import os
import tempfile
import unittest
from pathlib import Path
from PIL import Image, ImageChops
from playwright.sync_api import sync_playwright
from paint_export import BRASS, PSDImage, export


def workspace(browser):
    page = browser.new_page(viewport={"width": 1500, "height": 900})
    page.set_default_timeout(5000)
    page.goto(Path(__file__).with_name("paint.html").resolve().as_uri())
    page.set_input_files("#base", BRASS.with_name("After.png"))
    page.locator('#paint[width="3959"]').wait_for()
    return page


def download(page, button, path):
    with page.expect_download() as event:
        page.click("#" + button)
    event.value.save_as(path)


@unittest.skipUnless(os.getenv("ATLAS_BRASS_TEST"), "requires local Brass-05 PSD")
class PaintTest(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
            tmp = Path(folder)
            browser = pw.chromium.launch(headless=True, timeout=8000)
            page = workspace(browser)
            page.fill("#protected","296")
            page.click('[title="#985333"]')
            page.locator("#alpha").press("Home")
            page.locator("#alpha").press("PageUp")
            page.mouse.move(660, 420)
            page.mouse.wheel(0, -100)
            page.wait_for_timeout(100)
            page.keyboard.down("Space")
            page.mouse.down()
            page.mouse.move(700, 420)
            page.mouse.up()
            page.keyboard.up("Space")
            page.mouse.down()
            page.mouse.move(755, 439, steps=5)
            page.mouse.up()
            page.click("#undo")
            self.assertTrue(page.inner_text("#status").startswith("0획"))
            page.click("#redo")
            download(page, "save", tmp/"ink.json")
            download(page, "png", tmp/"ink.png")
            page.click("#undo")
            page.set_input_files("#open", tmp/"ink.json")
            page.locator("#status").filter(has_text="1획").wait_for()
            download(page, "png", tmp/"again.png")
            browser.close()
            ink = Image.open(tmp/"ink.png")
            self.assertEqual(ink.tobytes(), Image.open(tmp/"again.png").tobytes())
            self.assertEqual(ink.getchannel("A").getextrema(), (0, 28))
            with self.assertRaisesRegex(ValueError, "independent"):
                export({"base":tmp/"ink.png"}, tmp/"copy.psd", protected_id=296)
            self.assertFalse((tmp/"copy.psd").exists())
            self.assertTrue(PSDImage.open(BRASS)[-1].visible)
