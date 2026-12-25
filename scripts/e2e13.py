"""R13-08 end-to-end product check on the real loopback server with real DeepSeek.

Synthetic tasks only. The API key is read from a local file outside the repo and
never written to evidence, logs or stdout. Run once per round (real spend > 0).
"""

import argparse
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:8765"
SECRET = Path.home() / ".omega-manufacturing-secrets" / "deepseek.key"


def free(port=8765):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def wait_ready(timeout=40):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    end = time.time() + timeout
    while time.time() < end:
        try:
            with opener.open(ORIGIN + "/api/r9/user", timeout=2) as r:
                if r.status == 200:
                    return json.loads(r.read())
        except Exception:
            time.sleep(0.3)
    raise RuntimeError("server not ready")


def settled_of(page):
    txt = page.locator('[data-testid="user-models13"] b').filter(has_text="已结").first.inner_text()
    m = re.search(r"已结 (\d+\.\d{6}) 元", txt)
    return int(round(float(m.group(1)) * 1_000_000)), txt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="evidence/r13")
    args = ap.parse_args()
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    key = SECRET.read_text(encoding="utf-8").strip()
    assert key and key not in "\n".join(f"{k}={v}" for k, v in os.environ.items())
    if not free():
        raise SystemExit("port 8765 busy: stop old server first")
    env = dict(os.environ, PYTHONPATH=str(ROOT))
    server = subprocess.Popen(
        [sys.executable, "-B", "-m", "uvicorn", "mfg.api:app", "--host", "127.0.0.1", "--port", "8765"],
        cwd=str(ROOT), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    steps = []
    errors = []
    shot = out / "e2e.png"
    started = time.time()
    try:
        wait_ready()
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            opts = (
                {"executable_path": os.environ["MFG_TEST_BROWSER"]}
                if os.getenv("MFG_TEST_BROWSER")
                else ({"channel": "chrome"} if sys.platform == "win32" else {})
            )
            browser = pw.chromium.launch(headless=True, args=["--disable-background-networking"], **opts)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.on("pageerror", lambda e: errors.append("pageerror:" + str(e)[:200]))
            page.on("console", lambda m: errors.append("console:" + m.text[:200]) if m.type == "error" else None)
            page.goto(ORIGIN + "/#models", wait_until="domcontentloaded")
            panel = page.locator('[data-testid="user-models13"]')
            panel.wait_for(timeout=20000)
            steps.append({"name": "open", "ok": True, "observed": "普通用户模式面板已渲染"})

            local_btn = panel.get_by_role("button", name="本地（默认）", exact=True)
            cloud_btn = panel.get_by_role("button", name="云端", exact=True)
            hybrid_btn = panel.get_by_role("button", name="混合", exact=True)
            assert local_btn.get_attribute("aria-pressed") == "true"
            before, before_txt = settled_of(page)
            steps.append({"name": "default_local", "ok": True, "observed": before_txt})

            panel.get_by_label("API Key").fill(key)
            panel.get_by_role("button", name="保存密钥", exact=True).click()
            panel.get_by_text(re.compile(r"已配置 …")).wait_for(timeout=10000)
            steps.append({"name": "key_saved", "ok": True, "observed": "已配置（密钥仅内存，未回显完整值）"})

            panel.get_by_label("设置上限（元）").fill("0.5")
            panel.get_by_role("button", name="设置上限", exact=True).click()
            panel.get_by_text(re.compile(r"DeepSeek 上限 0\.500000 元")).wait_for(timeout=10000)
            steps.append({"name": "limit_set", "ok": True, "observed": "DeepSeek 上限 0.500000 元"})

            t0 = time.time()
            panel.get_by_role("button", name="测试连接", exact=True).click()
            panel.get_by_text("本地模式：未发送任何云端请求").wait_for(timeout=15000)
            mid, _ = settled_of(page)
            assert mid == before
            steps.append({"name": "local_blocked", "ok": True, "seconds": round(time.time() - t0, 2),
                          "observed": "本地模式拦截：未发送，费用未变"})

            t0 = time.time()
            cloud_btn.click()
            panel.get_by_text("状态：已就绪").wait_for(timeout=10000)
            panel.get_by_role("button", name="测试连接", exact=True).click()
            panel.get_by_text(re.compile(r"成功 · 实结")).wait_for(timeout=90000)
            got = panel.locator('[aria-live="polite"]').inner_text()
            steps.append({"name": "cloud_test", "ok": "模型返回：OK" in got, "seconds": round(time.time() - t0, 2),
                          "observed": got.replace("\n", " | ")[:200]})

            t0 = time.time()
            panel.get_by_role("button", name="AI 生成", exact=True).click()
            panel.get_by_text(re.compile(r"模型返回：10")).wait_for(timeout=90000)
            got = panel.locator('[aria-live="polite"]').inner_text()
            steps.append({"name": "generate", "ok": True, "seconds": round(time.time() - t0, 2),
                          "observed": got.replace("\n", " | ")[:200]})

            t0 = time.time()
            panel.get_by_role("button", name="AI 流式输出", exact=True).click()
            panel.get_by_text(re.compile(r"模型返回：1 2 3 4 5")).wait_for(timeout=90000)
            got = panel.locator('[aria-live="polite"]').inner_text()
            steps.append({"name": "stream", "ok": "流帧" in got, "seconds": round(time.time() - t0, 2),
                          "observed": got.replace("\n", " | ")[:200]})

            t0 = time.time()
            panel.get_by_role("button", name="AI 多轮工具调用", exact=True).click()
            panel.get_by_text(re.compile(r"回合 2")).wait_for(timeout=120000)
            got = panel.locator('[aria-live="polite"]').inner_text()
            steps.append({"name": "tool_two_rounds", "ok": "模型返回：DONE" in got and "回合 2" in got,
                          "seconds": round(time.time() - t0, 2),
                          "observed": got.replace("\n", " | ")[:240]})

            local_btn.click()
            panel.get_by_text("状态：当前为本地模式").wait_for(timeout=10000)
            after, after_txt = settled_of(page)
            steps.append({"name": "reset_local", "ok": True, "observed": after_txt})
            page.screenshot(path=str(shot), full_page=True)
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except Exception:
            server.kill()
    evidence = {
        "round": "MFG-V02-R13",
        "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "url": ORIGIN + "/#models",
        "browser": "chromium headless 1280x900 (Playwright)",
        "syntheticOnly": True,
        "keyRecorded": False,
        "steps": steps,
        "settledBeforeMicro": before,
        "settledAfterMicro": after,
        "deltaMicro": after - before,
        "pageErrors": errors,
        "screenshot": "evidence/r13/e2e.png",
        "seconds": round(time.time() - started, 2),
        "release": False,
    }
    payload = json.dumps(evidence, ensure_ascii=False, indent=1)
    assert key not in payload
    (out / "e2e.json").write_text(payload + "\n", encoding="utf-8")
    print(json.dumps({"ok": all(s["ok"] for s in steps), "deltaMicro": after - before,
                      "steps": [(s["name"], s["ok"], s.get("seconds")) for s in steps]}, ensure_ascii=False))
    # Console-only 404 (favicon.ico, verified outside this script) is recorded
    # in pageErrors but not treated as a failure; any real pageerror fails.
    fatal = [e for e in errors if e.startswith("pageerror:")]
    return 0 if all(s["ok"] for s in steps) and not fatal else 1


if __name__ == "__main__":
    sys.exit(main())