import pytest
from playwright.sync_api import expect

from mfg.review import ROOT
from tests import test_browser

service = test_browser.service


@pytest.mark.parametrize("width", [1440, 390])
def test_bidirectional(service, width):
    p = service.new_page(viewport={"width": width, "height": 850})
    errors = []
    p.on("pageerror", lambda e: errors.append(e.message))
    p.set_default_timeout(8000)
    p.goto(test_browser.BASE)
    if width == 1440:
        p.get_by_role("button", name="B 缺陷", exact=True).click()
        expect(p.get_by_text("P40 / B / STD", exact=True)).to_be_visible(timeout=20000)
    p.get_by_role("button", name="原板复验", exact=True).click()
    prompt = p.get_by_label("评审指令")
    prompt.fill("给出回流焊参数")
    p.get_by_role("button", name="核对计划", exact=True).click()
    expect(p.get_by_test_id("r8-plan").first).to_contain_text("需要补充")
    prompt.fill("检查10温区回流焊参数并核查引用和走线几何")
    p.locator("#r6-file").set_input_files(ROOT / "samples/r6/control.kicad_pcb")
    p.get_by_label("载入合成工艺数据", exact=False).check()
    p.get_by_role("button", name="开始评审", exact=True).click()
    expect(p.get_by_test_id("r6-progress")).to_contain_text("已完成", timeout=30000)
    expect(p.get_by_test_id("r8-plan").first).to_contain_text("10 温区")
    expect(p.locator(".r7-steps")).to_contain_text("工艺核验")
    marker = p.get_by_test_id("r8-point").last
    coords = marker.get_attribute("data-xy")
    i = marker.get_attribute("data-index")
    marker.click()
    expect(p.locator(".r6-check.chosen")).to_have_attribute("data-index", i)
    expect(p.get_by_test_id("r6-location")).to_contain_text(coords + " mm")
    other = p.get_by_test_id("r8-point").first
    k = other.get_attribute("data-index")
    assert k != i
    sel = f'.r6-check[data-index="{k}"]'
    p.locator(sel).click()
    xy = other.get_attribute("data-xy")
    expect(p.get_by_test_id("r6-marker")).to_have_attribute(
        "transform", "translate(" + xy.replace(",", "") + ")"
    )
    note = "人工待复核-" + str(width)
    p.get_by_label("人工复核备注").fill(note)
    p.get_by_role("button", name="保存备注").click()
    expect(p.get_by_test_id("r6-progress")).to_contain_text("已保存")
    p.reload()
    p.get_by_role("button", name="原板复验", exact=True).click()
    p.locator(sel).click()
    expect(p.get_by_label("人工复核备注")).to_have_value(note)
    assert not errors and p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.close()
