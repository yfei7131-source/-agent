"""Headless only. Dedicated DB and browser contexts. Fails on an occupied port."""

import os
import tempfile
import sys
import subprocess
import socket
import time
import urllib.request
from playwright.sync_api import sync_playwright, expect
import pytest
from mfg.review import ROOT

PORT = int(os.environ.get("OMEGA_TEST_PORT", 8765))
BASE = f"http://127.0.0.1:{PORT}"


@pytest.fixture(scope="module")
def service(tmp_path_factory):
    folder = tmp_path_factory.mktemp("isolated")
    db = folder / "browser.db"

    def launch():
        with socket.socket() as sock:
            assert sock.connect_ex(("127.0.0.1", PORT)) != 0, "port occupied"
        code = "import os,uvicorn,sys,threading;os.environ['OMEGA_PORT']=os.environ.get('OMEGA_TEST_PORT','8765');from mfg import api;api.DB=api.Path(sys.argv[1]);server=uvicorn.Server(uvicorn.Config(api.app,host='127.0.0.1',port=int(__import__('os').environ['OMEGA_PORT']),access_log=False,proxy_headers=False));threading.Thread(target=lambda:(sys.stdin.readline(),setattr(server,'should_exit',True)),daemon=True).start();server.run()"
        proc = subprocess.Popen(
            [sys.executable, "-c", code, str(db)],
            cwd=ROOT,
            stdin=subprocess.PIPE,
            env={k: v for k, v in os.environ.items() if not k.startswith("MFG_")},
        )
        for _ in range(80):
            try:
                if (
                    proc.poll() is None
                    and urllib.request.urlopen(BASE + "/api/projects", timeout=1).status
                    == 200
                ):
                    return proc
            except OSError:
                pass
            time.sleep(0.15)
        shutdown(proc)
        raise RuntimeError("server startup")

    def shutdown(proc):
        if proc.poll() is None:
            try:
                proc.communicate(b"quit\n", timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)

    # Windows-backed WSL directories can retain complete .crdownload files but fail the open-file rename.
    use_ram = sys.platform == "linux" and os.access("/dev/shm", os.W_OK)
    downloads = (
        tempfile.TemporaryDirectory(prefix="MFG_V02_R7-", dir="/dev/shm")
        if use_ram
        else None
    )
    p = None
    try:
        p = launch()
        with sync_playwright() as w:
            path = os.getenv("MFG_TEST_BROWSER")
            options = {"executable_path": path} if path else {}
            if not path and sys.platform == "win32":
                options = {"channel": "chrome"}
            if downloads:
                options["downloads_path"] = downloads.name
            browser = w.chromium.launch(
                **options, headless=True, args=["--disable-background-networking"]
            )
            try:
                yield browser
                shutdown(p)
                p = launch()
                page = browser.new_page()
                page.goto(BASE)
                expect(page.get_by_text("P40 / B / STD")).to_be_visible()
                page.close()
            finally:
                browser.close()
    finally:
        if p is not None:
            shutdown(p)
        if downloads:
            downloads.cleanup()


@pytest.mark.parametrize("width", [1440, 390])
def test_workspace(service, width):
    page = service.new_page(viewport={"width": width, "height": 850})
    errors = []
    page.on("pageerror", lambda e: errors.append(e.message))
    page.set_default_timeout(10000)
    page.goto(BASE)

    def press(text):
        page.get_by_role("button", name=text, exact=True).click()

    press("B 缺陷")
    expect(page.get_by_text("P40 / B / STD", exact=True)).to_be_visible(timeout=20000)
    page.get_by_placeholder("按规则或位号定位").fill("width")
    page.locator("button.issue").first.click()
    expect(page.get_by_test_id("marker")).to_have_attribute(
        "transform", "translate(5 4)"
    )
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    press("NPI 试产")
    with page.expect_download() as d:
        page.get_by_text("XLSX", exact=True).click()
    assert d.value.path().stat().st_size > 10000
    press("知识库")
    page.locator("input[type=file]").last.set_input_files(
        {
            "name": "guide.md",
            "mimeType": "text/markdown",
            "buffer": b'SPI evidence\n<script>throw Error("unsafe")</script>',
        }
    )
    expect(page.get_by_text("guide.md", exact=True)).to_be_visible()
    press("关闭预览")
    page.get_by_placeholder("检索证据").fill("SPI")
    press("检索")
    expect(page.get_by_text("guide.md · L1").first).to_be_visible()
    page.locator("textarea").fill("hello")
    press("发送")
    expect(page.get_by_role("alert")).to_contain_text("未配置")
    page.reload()
    expect(page.get_by_text("P40 / B / STD")).to_be_visible()
    assert not errors
    page.close()


def test_legacy(service):
    page = service.new_page()
    page.goto(BASE + "/legacy")
    page.locator("#sample").click()
    expect(page.locator("article")).to_contain_text("48 分钟")
    expect(page.locator("article")).to_contain_text("28 分钟")
    page.locator("textarea").fill("按原因汇总")
    page.locator("#send").click()
    expect(page.locator("article")).to_contain_text("缺料」，共 22 分钟")
    page.close()
