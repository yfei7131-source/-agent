"""R6 on the same isolated Chrome restart harness as R2."""

from pathlib import Path

import pytest
from playwright.sync_api import expect

from tests import test_browser

BASE = test_browser.BASE
service = test_browser.service

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("width", [1440, 390])
def test_import_and_annotate(service, width):
    page = service.new_page(viewport={"width": width, "height": 840})
    errors = []
    page.on("pageerror", lambda error: errors.append(error.message))
    page.set_default_timeout(16000)
    page.goto(BASE)
    if width == 1440:
        page.get_by_role("button", name="B 缺陷", exact=True).click()
        expect(page.get_by_text("P40 / B / STD", exact=True)).to_be_visible(
            timeout=20000
        )
    tab = page.get_by_role("button", name="原板复验", exact=True)
    expect(tab).to_be_visible(timeout=2500)
    tab.click()
    page.locator("#r6-file").set_input_files(ROOT / "samples/r6/control.kicad_pcb")
    page.get_by_role("button", name="开始评审", exact=True).click()
    expect(page.get_by_test_id("r6-progress")).to_contain_text("已完成", timeout=25000)
    page.locator(".r6-check").first.click()
    expect(page.get_by_test_id("r6-location")).to_contain_text("segment[0]")
    expect(page.get_by_test_id("r6-marker")).to_be_visible()
    page.get_by_label("人工复核备注").fill("现场待核")
    page.get_by_role("button", name="保存备注").click()
    expect(page.get_by_test_id("r6-progress")).to_contain_text("已保存")
    with page.expect_download() as d:
        page.get_by_role("link", name="CSV", exact=True).click()
    assert "现场待核" in d.value.path().read_text(encoding="utf-8-sig")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors
    page.close()
