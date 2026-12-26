"""Headless smoke test for two external, registered PCB revisions. Ephemeral project only."""

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from integration.__main__ import source_bytes

PORT = int(os.environ.get("OMEGA_TEST_PORT", 8765))
address = f"http://127.0.0.1:{PORT}"
code = """import os,uvicorn,sys,threading;os.environ['OMEGA_PORT']=os.environ.get('OMEGA_TEST_PORT','8765')
from mfg import api
api.DB=api.Path(sys.argv[1])
server=uvicorn.Server(uvicorn.Config(api.app,host='127.0.0.1',port=int(__import__('os').environ['OMEGA_PORT']),access_log=False,proxy_headers=False))
threading.Thread(target=lambda:(sys.stdin.readline(),setattr(server,'should_exit',True)),daemon=True).start()
server.run()
"""


def free():
    with socket.socket() as sock:
        assert sock.connect_ex(("127.0.0.1", PORT)) != 0, "port occupied"


def browser_run(home, folder):
    results = []
    with sync_playwright() as w:
        flags = {"channel": "chrome"} if os.name == "nt" else {}
        if path := os.getenv("MFG_TEST_BROWSER"):
            flags = {"executable_path": path}
        b = w.chromium.launch(
            **flags,
            headless=True,
            args=["--disable-background-networking", "--disable-sync"],
            downloads_path=folder,
        )
        try:
            context = b.new_context(service_workers="block", accept_downloads=True)
            context.route(
                "**/*",
                lambda r: (
                    r.continue_()
                    if r.request.url.startswith(address + "/")
                    else r.abort()
                ),
            )
            page = context.new_page()
            page.set_default_timeout(22000)
            errors = []
            page.on("pageerror", lambda e: errors.append(type(e).__name__))
            for k, width, n in [("prior", 1440, 1703), ("Sofle", 390, 1697)]:
                t = time.monotonic()
                path = home / (k + ".kicad_pcb")
                source_bytes(path, k)
                page.set_viewport_size({"width": width, "height": 850})
                page.goto(address)
                page.get_by_role("button", name="原板复验", exact=True).click()
                task = page.get_by_label("评审指令")
                plan = page.get_by_role("button", name="核对计划", exact=True)
                task.fill("残氧没有超过100ppm")
                plan.click()
                expect(page.get_by_test_id("r8-plan").first).to_contain_text(
                    "事实陈述，未执行"
                )
                task.fill("请避免残氧超过100ppm")
                plan.click()
                expect(page.get_by_test_id("r8-plan").first).to_contain_text(
                    "≤ 100 ppm"
                )
                task.fill("残氧不得超过100")
                plan.click()
                expect(page.locator(".r11-dialog")).to_contain_text("本项目可")
                task.fill("ppm")
                plan.click()
                expect(page.locator(".r11-dialog")).to_contain_text("已补全")
                page.get_by_role("button", name="清除临时记忆", exact=True).click()
                expect(task).to_have_value("")
                page.locator("#r6-file").set_input_files(path)
                page.get_by_label("评审指令").fill("分析走线铜层与间距，复验改版")
                page.get_by_role("button", name="开始评审", exact=True).click()
                expect(page.get_by_test_id("r6-progress")).to_contain_text(
                    "已完成", timeout=30000
                )
                expect(page.locator(".r6-stats")).to_contain_text(str(n))
                expect(page.locator(".r6-check")).to_have_count(32)
                expect(page.locator(".r12-review")).to_contain_text("83 个同名位号")
                expect(page.locator(".r12-review summary")).to_contain_text("未批准")
                page.locator(".r6-check").filter(has_text="异网铜距").click()
                expect(page.get_by_test_id("r6-marker")).to_be_visible()
                expect(page.get_by_test_id("r6-location")).to_contain_text("segment")
                expect(page.locator(".r7-action")).to_contain_text("间距")
                page.get_by_text("三维定位 · 板面投影", exact=True).click()
                expect(page.get_by_test_id("space-focus")).to_be_visible()
                point = page.get_by_test_id("space-point").first
                point.dispatch_event("click")
                expect(page.get_by_test_id("space-focus")).to_have_attribute(
                    "data-id", point.get_attribute("data-id")
                )
                expect(page.get_by_test_id("r6-marker")).to_have_attribute(
                    "transform",
                    "translate("
                    + point.get_attribute("data-xy").replace(", ", " ")
                    + ")",
                )
                page.locator(".r6-check").filter(has_text="异网铜距").click()
                expect(page.get_by_test_id("space-focus")).to_have_attribute(
                    "data-xy",
                    page.get_by_test_id("r6-marker")
                    .get_attribute("transform")[10:-1]
                    .replace(" ", ", "),
                )
                page.get_by_text("三维定位 · 板面投影", exact=True).click()
                if k == "Sofle":
                    expect(page.locator(".r6")).to_contain_text("铜段 +1 / −7")
                if k == "Sofle":
                    expect(page.get_by_test_id("recheck")).to_contain_text("未关闭")
                page.get_by_label("人工复核备注").fill("待补板厂公差")
                page.get_by_role("button", name="保存备注").click()
                expect(page.get_by_test_id("r6-progress")).to_contain_text("已保存")
                sizes = {}
                for link in page.locator(".r11-forms a").all():
                    with page.expect_download() as item:
                        link.click()
                    candidate = item.value
                    assert candidate.suggested_filename.endswith(".xlsx")
                    sizes[candidate.suggested_filename.split("-")[0]] = (
                        candidate.path().stat().st_size
                    )
                assert len(sizes) == 5 and min(sizes.values()) > 2500
                for name in ["XLSX", "DOCX", "CSV", "MD"]:
                    with page.expect_download() as d:
                        page.get_by_role("link", name=name, exact=True).click()
                    f = d.value.path()
                    if name == "CSV":
                        assert "待补板厂公差" in f.read_text(encoding="utf-8-sig")
                    sizes[name] = f.stat().st_size
                    assert sizes[name] > 2500
                assert (
                    page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                    and not errors
                )
                results.append(
                    {
                        "version": k,
                        "width": width,
                        "inspections": 32,
                        "fact_stopped": True,
                        "upper_ppm": 100,
                        "net_conflicts": 83,
                        "previous_note_pending": k == "Sofle",
                        "tracks": n,
                        "position": "segment pair, 2D/3D linked ID and XY",
                        "note": "persisted, no approval",
                        "download_bytes": sizes,
                        "seconds": time.monotonic() - t,
                    }
                )
        finally:
            b.close()
    return results


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--authorized", type=Path, required=True)
    args = p.parse_args()
    free()
    base = root / "runtime"
    base.mkdir(exist_ok=True)
    mem = (
        "/dev/shm"
        if sys.platform == "linux" and os.access("/dev/shm", os.W_OK)
        else base
    )
    with tempfile.TemporaryDirectory(dir=mem, prefix="MFG_V02_R7-") as folder:
        proc = subprocess.Popen(
            [sys.executable, "-B", "-c", code, str(Path(folder) / "field.db")],
            cwd=root,
            env={k: v for k, v in os.environ.items() if not k.startswith("MFG_")},
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(100):
                assert proc.poll() is None
                try:
                    with opener.open(address + "/api/projects", timeout=1) as response:
                        if (
                            response.status == 200
                            and not json.load(response)["projects"]
                        ):
                            break
                except OSError:
                    time.sleep(0.15)
            else:
                raise RuntimeError("server")
            items = browser_run(args.authorized, folder)
        finally:
            if proc.poll() is None:
                try:
                    proc.communicate(b"quit\n", timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(5)
    free()
    print(
        json.dumps(
            {
                "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "platform": sys.platform,
                "mode": "offline",
                "projects": "ephemeral, no private snapshot",
                "port_released": True,
                "tests": items,
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
