"""Isolated headless engineering UI smoke test. All model egress is prohibited."""

from pathlib import Path
import os, sys, subprocess, socket, tempfile, urllib.request, json, time
from playwright.sync_api import sync_playwright, expect

root = Path(__file__).resolve().parents[1]


def probe(page, origin, address):
    page.set_default_timeout(35000)
    errors = []
    page.on("pageerror", lambda e: errors.append(e.name))
    page.goto(origin + address)
    studio = page.locator(".studio")
    expect(studio).to_be_visible()

    def click(text):
        studio.get_by_role("button", name=text, exact=True).click()

    page.get_by_label("工程问题", exact=True).fill(
        "请计算钢网厚度0.1mm，矩形开口长度0.5mm，宽度0.3mm 的面积比、宽厚比及理论体积"
    )
    click("提交工程问题")
    expect(studio.locator(".answer").last).to_contain_text("15000000")
    expect(studio.locator(".answer").last).to_contain_text("15 nL")
    for w in (390, 1440):
        page.set_viewport_size({"width": w, "height": 870})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    click("工程")
    click("导入新版与 CAM")
    expect(studio.locator(".warn")).to_contain_text("76 / 686", timeout=90000)
    click("三维投影")
    click("二维视图")
    studio.get_by_label("专业域").select_option("DFT")
    expect(studio.locator(".gridlist button")).to_have_count(58)
    studio.locator("details").filter(has_text="图像区域与当前对象关联").locator(
        "summary"
    ).click()
    studio.locator("input[name=photo]").set_input_files(
        root / "samples/r9/vision/drawing-positive.png"
    )
    studio.locator("input[name=label]").fill("100 μm")
    click("读取区域")
    expect(studio.locator("details pre").first).to_contain_text('"value": 0.1')
    click("设计")
    click("钢网开口")
    expect(studio.locator(".selection")).to_contain_text("stencil-F.svg")
    click("波峰载具")
    expect(studio.locator(".selection")).to_contain_text("BLOCKED")
    click("制品")
    expect(studio.get_by_role("link", name="PFMEA")).to_be_visible()
    click("复验")
    expect(studio.locator("a").filter(has_text="· L")).to_have_count(6)
    click("设置")
    expect(studio.get_by_label("API Key", exact=True)).to_be_visible()
    click("任务")
    page.reload()
    expect(studio.locator(".answer").last).to_contain_text("15000000")
    assert not errors and not studio.locator('[role="alert"]').count(), errors
    return dict(
        headless=True,
        cloud=0,
        project=True,
        units=True,
        views=6,
        reload=True,
        svg=True,
        wave="BLOCKED",
        dft=58,
        errors=errors,
        widths=[390, 1440],
    )


def main():
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as s:
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(
                (
                    "MFG_",
                    "OMEGA_",
                    "GIT_",
                    "GH_",
                    "CODEX",
                    "DEEPSEEK",
                    "DASHSCOPE",
                    "OPENAI",
                )
            )
        }
        s.bind(("127.0.0.1", 0))
        port = str(s.getsockname()[1])
        s.close()
        origin = "http://127.0.0.1:" + port
        home = str(Path(tmp).resolve())
        env.update(
            OMEGA_PORT=port,
            OMEGA_DATA=home,
            USERPROFILE=home,
            HOME=home,
            MFG_BILLING_HOME=home,
            LOCALAPPDATA=home,
        )
        code = """from mfg.api import app;import uvicorn,sys,threading
srv=uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=int(sys.argv[1]),access_log=False,proxy_headers=False))
threading.Thread(target=lambda:(sys.stdin.readline(),setattr(srv,"should_exit",True)),daemon=True).start()
srv.run()"""
        p = subprocess.Popen(
            [sys.executable, "-B", "-c", code, port], stdin=-1, env=env, cwd=root
        )
        try:
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            for _ in range(120):
                assert p.poll() is None
                try:
                    with op.open(origin + "/api/projects", timeout=1):
                        break
                except OSError:
                    time.sleep(0.2)
            with sync_playwright() as pw:
                b = pw.chromium.launch(
                    headless=True,
                    args=["--disable-sync", "--disable-background-networking"],
                    **({"channel": "chrome"} if os.name == "nt" else {}),
                )
                page = b.new_page()
                page.route(
                    "**/*",
                    lambda r: (
                        r.continue_()
                        if r.request.url.startswith(origin + "/")
                        else r.abort()
                    ),
                )
                try:
                    print(json.dumps(probe(page, origin, "/#agent")))
                finally:
                    b.close()
        finally:
            if p.poll() is None:
                p.communicate(b"quit\n", timeout=30)


if __name__ == "__main__":
    main()
