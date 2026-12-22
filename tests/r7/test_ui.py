import pytest
from playwright.sync_api import expect

from mfg.review import ROOT
from tests import test_browser

service = test_browser.service


@pytest.mark.parametrize("width", [1440, 390])
def test_r7_specialties(service, width):
    page = service.new_page(viewport={"width": width, "height": 860})
    errors = []
    page.on("pageerror", lambda e: errors.append(e.message))
    page.goto(test_browser.BASE)
    if width == 1440:
        page.get_by_role("button", name="B 缺陷", exact=True).click()
        expect(page.get_by_text("P40 / B / STD", exact=True)).to_be_visible(
            timeout=20000
        )
    page.get_by_role("button", name="原板复验", exact=True).click()
    focus = "几何专项" if width == 1440 else "引用专项"
    page.get_by_role("button", name=focus, exact=True).click()
    page.locator("#r6-file").set_input_files(ROOT / "samples/r6/control.kicad_pcb")
    page.get_by_label("载入合成工艺数据", exact=False).check()
    page.get_by_role("button", name="开始评审", exact=True).click()
    expect(page.get_by_test_id("r6-progress")).to_contain_text("已完成", timeout=30000)
    expect(page.locator(".r7-steps")).to_contain_text(
        "铜层分析" if width == 1440 else "来源盘点"
    )
    page.locator(".r7-tabs button").filter(has_text="DFT").click()
    expect(page.locator(".r7-action")).to_contain_text("针距")
    expect(page.locator(".r6-rows")).to_contain_text("探针可达性")
    assert not errors and page.evaluate(
        "document.documentElement.scrollWidth<=innerWidth"
    )
    page.locator(".r7-tabs button").filter(has_text="钢网").click()
    page.locator(".r6-check").filter(has_text="面积比").click()
    expect(page.locator(".r6-grid section")).to_contain_text("0.6666666667")
    expect(page.locator(".r6-grid section")).to_contain_text("0.65 – 0.75")
    page.close()
