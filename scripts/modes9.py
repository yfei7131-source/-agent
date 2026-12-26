"""Three process-isolated, no-egress UI trials. Never uses an account."""

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import psutil
from field_ui import address, code, free, root
from playwright.sync_api import expect, sync_playwright


def test(mode):
    free()
    t = time.monotonic()
    with tempfile.TemporaryDirectory(dir=root / "runtime") as temp:
        proc = subprocess.Popen(
            [sys.executable, "-B", "-c", code, str(Path(temp) / "test.db")],
            cwd=root,
            env={
                **{k: v for k, v in os.environ.items() if not k.startswith("MFG_")},
                "MFG_DEPLOY": mode,
            },
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("boot")
                try:
                    with op.open(
                        urllib.request.Request(
                            address + "/api/r9/settings", headers={"x-mfg": "local"}
                        ),
                        timeout=2,
                    ) as r:
                        initial = json.load(r)
                        assert initial["mode"] == mode and not initial["configured"]
                    break
                except OSError:
                    time.sleep(0.2)
            else:
                raise TimeoutError()
            with op.open(address + "/api/r9/health", timeout=2) as status:
                health = json.load(status)
                assert (
                    health["mode"] == mode
                    and health["offline"]
                    and not health["release"]
                )
            with sync_playwright() as driver:
                flags = {"channel": "chrome"} if os.name == "nt" else {}
                b = driver.chromium.launch(
                    **flags,
                    headless=True,
                    args=["--disable-background-networking", "--disable-sync"],
                )
                ctx = b.new_context(service_workers="block")
                leaks = []

                def route(r):
                    if r.request.url.startswith(address + "/"):
                        r.continue_()
                    else:
                        leaks.append(1)
                        r.abort()

                ctx.route("**/*", route)
                for width in [1440, 390]:
                    page = ctx.new_page()
                    page.set_default_timeout(8000)
                    page.set_viewport_size({"width": width, "height": 840})
                    page.goto(address + "/#models")
                    expect(page.get_by_test_id("models9")).to_contain_text("国产模型")

                    page.locator("summary").filter(has_text="企业审核").click()
                    panel = page.get_by_test_id("models9")

                    def click(name, page=panel):
                        page.get_by_role("button", name=name, exact=True).click()

                    expect(page.get_by_test_id("models9")).to_contain_text("本轮费用")
                    click("云端")
                    click("应用并清除旧凭据")
                    panel.locator("input[type=password]").fill("fake-only-ui")
                    click("保存或替换")
                    expect(page.get_by_test_id("models9")).to_contain_text("已临时配置")
                    assert not panel.locator("input[type=password]").input_value()
                    click("流式复验")
                    expect(panel.get_by_role("status")).to_contain_text("已拦截")
                    assert (
                        page.evaluate(
                            """async()=> (await fetch('/api/projects',{method:'POST',headers:{'X-MFG':'local','Content-Type':'application/json'},body:'{}'})).status"""
                        )
                        == 403
                    )
                    assert not page.evaluate(
                        "JSON.stringify([localStorage,sessionStorage]).includes('fake-only-ui')"
                    )
                    assert page.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
                    click("撤销本机凭据")
                    expect(page.get_by_test_id("models9")).to_contain_text("未配置")
                    panel.get_by_label("官方模型").select_option("qwen-flash-2025-07-28")
                    panel.get_by_label("北京工作空间").fill("llm-virtual")
                    click("应用并清除旧凭据")
                    expect(page.get_by_test_id("models9")).to_contain_text("未配置")
                    panel.locator("input[type=password]").fill("virtual-only")
                    click("保存或替换")
                    expect(page.get_by_test_id("models9")).to_contain_text("已临时配置")
                    click("工具复验")
                    expect(panel.get_by_role("status")).to_contain_text("已拦截")
                    click("本地")
                    click("应用并清除旧凭据")
                    expect(page.get_by_test_id("models9")).to_contain_text(
                        "当前 · 本地"
                    )
                    page.close()
                b.close()
                assert not leaks
        finally:
            if proc.poll() is None:
                children = psutil.Process(proc.pid).children(recursive=True)
                for child in reversed(children):
                    try:
                        child.terminate()
                    except psutil.NoSuchProcess:
                        pass
                _, alive = psutil.wait_procs(children, timeout=5)
                assert not alive
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(15)
    free()
    return {
        "mode": mode,
        "health": 200,
        "desktop": 1440,
        "mobile": 390,
        "external_browser_requests": len(leaks),
        "stop": "abnormal, port free",
        "account": "none",
        "cost_ui": ["deepseek", "qwen"],
        "cost_gate": "BLOCKED",
        "seconds": time.monotonic() - t,
    }


if __name__ == "__main__":
    (root / "runtime").mkdir(exist_ok=True)
    print(json.dumps([test(m) for m in ["local", "cloud", "hybrid"]], indent=1))
