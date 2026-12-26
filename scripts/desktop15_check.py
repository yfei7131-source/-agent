"""Windows x64, controlled disposable profile. No inherited credentials, production DB or external request."""
import argparse
import ctypes
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import time

import psutil


def sha(data):
    return hashlib.sha256(data).hexdigest()


def check(ok, note):
    if not ok:
        raise AssertionError(note)


class Trial:
    def __init__(self, exe, sandbox):
        self.sandbox = sandbox.resolve()
        self.sandbox.mkdir(parents=True, exist_ok=False)
        self.exe = self.sandbox / "中文 含空格" / "Omega-MFG-R15-Full.exe"
        self.exe.parent.mkdir()
        shutil.copyfile(exe, self.exe)
        self.report = dict(exe=sha(exe.read_bytes()), bytes=exe.stat().st_size,
                           host="Windows x64, isolated profiles on development host",
                           headless=True, elevated=bool(ctypes.windll.shell32.IsUserAnAdmin()), cleanOS="BLOCKED", secondWindowsSID="BLOCKED",
                           networkModelCalls=0, paid=0, status="HOLD", release=False, steps={})
        self.step = self.report["steps"]
        self.proc = None
        self.child = None
        self.count = 0
        self.profile("甲")

    def profile(self, name):
        home = self.sandbox / ("本地 账户" + name)
        home.mkdir(exist_ok=True)
        self.home = home
        self.root = home / "ZYD/OmegaR15"
        self.data = self.root / "data"
        env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "ComSpec",
                                         "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS")}
        env.update({k: str(home) for k in ("LOCALAPPDATA", "USERPROFILE", "TEMP", "TMP", "APPDATA")})
        env.update(OMEGA_HEADLESS="1", PATH=env["SystemRoot"] + r"\System32")
        self.env = env

    def start(self):
        return subprocess.Popen([str(self.exe)], cwd=self.home, env=self.env,
                                creationflags=subprocess.CREATE_NO_WINDOW)

    def boot(self, name):
        self.cookie = ""
        start = time.monotonic()
        self.proc = self.start()
        f = self.root / "session.json"
        while time.monotonic() - start < 100:
            check(self.proc.poll() is None, "launcher exited before ready")
            if f.exists():
                info = json.loads(f.read_bytes())
                try:
                    child = psutil.Process(info["pid"])
                    if child.ppid() != self.proc.pid:
                        time.sleep(.1)
                        continue
                    self.app = Path(child.exe()).parent
                    check(self.app.parent == self.root and self.app.name.startswith("app-"), "foreign child")
                    self.child = child
                    self.port = info["port"]
                    self.origin = f"http://127.0.0.1:{self.port}"
                    self.address = "/__omega/" + info["ticket"]
                    hp, body = self.request("/desktop-health")
                    check(body.decode() == sha(info["ticket"].encode()), "session proof")
                    break
                except (OSError, psutil.NoSuchProcess):
                    pass
            time.sleep(.12)
        else:
            raise TimeoutError("startup")
        self.request("/api/projects", status=403)
        h, _ = self.request(self.address, status=303)
        check(h["location"] == "/#agent" and "HttpOnly" in h["set-cookie"] and
              "samesite=strict" in h["set-cookie"].lower(), "desktop redirect")
        self.cookie = h["set-cookie"].split(";", 1)[0]
        self.request("/")
        self.step[name] = dict(seconds=round(time.monotonic() - start, 3),
                               privateSession=True, port=self.port, process=self.app.name)

    def request(self, path, data=None, status=200, headers=None):
        hdr = {"X-MFG": "local", "Content-Type": "application/json",
               "Origin": self.origin, "Cookie": self.cookie, **(headers or {})}
        body = data if isinstance(data, bytes) or data is None else json.dumps(data).encode()
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
        try:
            c.request("GET" if body is None else "POST", path, body, hdr)
            r = c.getresponse()
            b = r.read()
            check(r.status == status, f"unexpected response {r.status}, expected {status}, request #{self.count+1}")
            self.count += 1
            return {k.lower(): v for k, v in r.getheaders()}, b
        finally:
            c.close()

    def read(self, path, data=None):
        return json.loads(self.request(path, data)[1])

    def stop(self, crash=False):
        if crash:
            check(self.child.ppid() == self.proc.pid and Path(self.child.exe()).parent == self.app,
                  "child identity changed")
            self.child.kill()
        else:
            check(self.read("/desktop-exit", {})["ok"], "shutdown")
        code = self.proc.wait(40)
        check(code == (3 if crash else 0), "launcher exit " + str(code))
        self.report.setdefault("launcherExit", []).append(code)
        self.proc = None
        self.child = None

    def browser(self, binary):
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True, executable_path=str(binary), env=self.env,
                                   args=["--disable-background-networking", "--no-first-run", "--no-default-browser-check"])
            try:
                page = b.new_page()
                page.route("**/*", lambda route: route.continue_() if
                           route.request.url.startswith(self.origin+"/") else route.abort())
                page.goto(self.origin+self.address, wait_until="domcontentloaded", timeout=30000)
                for _ in range(40):
                    if len(page.locator("body").inner_text().strip()) > 25:
                        break
                    page.wait_for_timeout(250)
                else:
                    raise AssertionError("empty rendered page")
                check(page.url.startswith(self.origin+"/#agent"), "browser routing")
                check(page.evaluate("async()=> (await fetch('/api/projects')).status") == 200, "browser cookie")
                from studio15 import probe
                self.step["browser"] = dict(headless=b.version, root="agent", authorized=True, workflow=probe(page,self.origin,self.address))
            finally:
                b.close()

    def board(self, name):
        raw = self.request(self.api + "/r15/public/" + name)[1]
        boundary = "test" + secrets.token_hex(12)
        parts = []
        for key, value in dict(detailed="true", published_cam=str(name == "Sofle").lower(),
                               expected_digest=sha(raw), instruction="分析走线间距，完成联合评审与改版复验").items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{key}"\r\n\r\n{value}\r\n'.encode())
        parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}.kicad_pcb"\r\n'
                      'Content-Type: application/octet-stream\r\n\r\n').encode() + raw + f'\r\n--{boundary}--\r\n'.encode())
        _, result = self.request(self.api + "/r6", b"".join(parts),
                                 headers={"Content-Type": "multipart/form-data; boundary=" + boundary})
        trace = [json.loads(row) for row in result.splitlines()]
        check(trace[-1]["state"] == "complete", "PCB review incomplete")
        key = trace[-1]["id"]
        idx = self.read(self.api+"/r15/index/"+key)
        check(idx["sha256"] == sha(raw) and idx["release"] is False and idx["rows"], "PCB source")
        self.step[name] = dict(sha256=sha(raw), events=len(trace), findings=len(idx["rows"]), counts=idx["counts"])
        if name == "Sofle":
            check(idx["counts"]["pads"] == 747 and idx["cam"]["state"] == "REJECT_CAM", "CAM guard")
            self.step[name]["cam"] = idx["cam"]["state"]
            outputs = {}
            for kind in ("xlsx", "docx", "csv", "md"):
                data = self.request(self.api+"/r6/"+key+"/"+kind)[1]
                check(len(data)>100 and (kind not in ("xlsx", "docx") or data.startswith(b"PK")), "report")
                outputs[kind] = len(data)
            self.step["exports"] = outputs
            for kind in ("stencil", "reflow", "wave"):
                rec = self.read(self.api+"/r15/design/"+key+"/"+kind)
                check(rec["release"] is False and rec["files"], "design "+kind)
                self.step[kind] = {"files":len(rec["files"]), "state":rec["state"], "release":False}
                for asset in rec["files"]:
                    path = self.app / asset
                    check(path.resolve().is_relative_to(self.app) and path.is_file(), "bound design")
                    data = self.request(self.api+"/r15/artifact/"+key+"/"+kind+"/"+path.name)[1]
                    check(data == path.read_bytes(), "artifact mismatch")
        return key

    def test(self, browser, recovery, previous):
        user = "/api/r9/user"
        if previous:
            current = self.exe
            self.exe = previous.resolve()
            old_hash = sha(self.exe.read_bytes())
            check(old_hash != self.report["exe"], "two different builds required")
            self.boot("upgradeInput")
            before = self.app
            fixture = secrets.token_hex(20)
            self.read(user, dict(op="key", credential=fixture))
            prior = self.read("/api/projects", dict(name="升级前工程"))["id"]
            self.read("/api/"+prior+"/demo/B", {})
            self.stop()
            self.exe = current
        self.boot("first")
        if previous:
            check(self.app != before and before.is_dir(), "isolated upgrade path")
            check(self.read(user)["key"]["tail"].endswith(fixture[-4:]), "lost encrypted setting")
            check(len(self.read("/api/"+prior+"/state")["reviews"]) == 1, "upgrade lost review")
            self.read(user, dict(op="key", credential=""))
            self.step["upgradedFrom"] = dict(sha256=old_hash, retained=["project", "review", "DPAPI"])

        check(self.port != 8765, "port conflict not exercised")
        check(self.start().wait(20) == 0 and self.child.is_running(), "duplicate instance")
        self.step["duplicate"] = True
        self.request("/api/projects", status=403, headers={"Origin": "http://outside.invalid"})
        self.request("/api/projects", status=403, headers={"Host": "outside.invalid"})
        self.request("/desktop-exit", {}, status=403, headers={"X-MFG": "other"})
        self.request("/deepseek")
        self.request("/quick", status=307)
        for path in ("/quick.html", "/quick.js", "/sample.csv", "/demo.txt", "/deepseek.js"):
            check(len(self.request(path)[1]) > 20, "missing asset")
        self.step["denied"] = ["missing session", "foreign origin", "foreign host", "wrong action header"]
        if browser:
            self.browser(browser)
        check(not self.read(user)["key"]["configured"], "dirty test profile")
        a, b = secrets.token_hex(20), secrets.token_hex(20)
        key = self.data / "deepseek.dpapi"
        for value in (a, b):
            self.read(user, dict(op="key", credential=value))
            check(value.encode() not in key.read_bytes() and key.stat().st_size > len(value), "plaintext")
            check(self.read(user)["key"]["tail"].endswith(value[-4:]), "replacement")
        self.step["dpapi"] = "two random synthetic fixture values; no cloud"
        self.api = "/api/" + self.read("/api/projects", {"name": "本地离线 复验"})["id"]
        self.read(self.api+"/demo/B", {})
        if not recovery:
            self.board("prior")
        key_id = self.board("Sofle")
        if not recovery:
            ctx = self.read(self.api+"/r15/context")
            check(len(ctx["history"]) == 2 and ctx["changes"]["prior"], "two revisions")
            self.step["revision"] = ctx["changes"]["counts"]
        session = secrets.token_hex(16)
        turn = dict(session=session, id=secrets.token_hex(16), mode="offline",
                    text="请计算钢网厚度0.1mm，矩形开口长度0.5mm，宽度0.3mm 的面积比、宽厚比及理论体积")
        got = self.read(self.api+"/r15/agent", turn)
        check(got["state"] == "SUCCESS" and not got["release"] and got["cost"] == 0 and
              all(x in got["answer"] for x in ("0.9375", "15000000", "15 nL")), "offline calculation")
        self.step["offline"] = {"steps": [s["name"] for s in got["steps"]], "answer": got["answer"]}
        if not recovery:
            joint = self.read(self.api+"/r15/agent", dict(turn, id=secrets.token_hex(16),
                              text="请评审当前 PCB，核对改版差异并生成 NPI 报告"))
            check(joint["state"] == "SUCCESS" and len(joint["steps"]) >= 2
                  and joint["cost"] == 0 and not joint["release"], "offline workflow")
            self.step["joint"] = [s["name"] for s in joint["steps"]]
        self.stop()
        app = self.app
        expected = sha((app / "web/dist/index.html").read_bytes())
        (app / "web/dist/index.html").write_bytes(b"controlled damage")
        self.boot("repair")
        check(sha((self.app / "web/dist/index.html").read_bytes()) == expected, "damage not repaired")
        check(self.read(user)["key"]["tail"].endswith(b[-4:]), "DPAPI restart")
        check(self.read(self.api+"/r15/context")["id"] == key_id, "lost PCB")
        check(self.read(self.api+"/r15/agent", turn) == got, "replay differs")
        self.step["restart"] = ["DPAPI", "PCB", "idempotent turn", "repaired app"]
        self.read(user, dict(op="key", credential=""))
        check(not self.read(user)["key"]["configured"] and not key.exists(), "revoke")
        if not recovery:
            self.stop(crash=True)
            key.write_bytes(b"corrupt synthetic fixture")
            self.boot("crashRecovery")
            check(not self.read(user)["key"]["configured"], "invalid ciphertext accepted")
            check(self.read(self.api+"/r15/context")["id"] == key_id, "lost PCB after crash")
            self.read(user, dict(op="key", credential=""))
            self.step["badCiphertext"] = "blocked"
            self.stop()
            self.profile("乙")
            self.boot("freshProfile")
            check(not self.read(user)["key"]["configured"] and not self.read("/api/projects")["projects"],
                  "profile leak")
        self.stop()
        self.report["requests"] = self.count
        self.report["exit"] = 0


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("exe", type=Path)
    cli.add_argument("sandbox", type=Path)
    cli.add_argument("--browser", type=Path)
    cli.add_argument("--previous", type=Path, help="Trusted prior R15 candidate only, in a new sandbox")
    cli.add_argument("--recovery", action="store_true")
    a = cli.parse_args()
    start = time.monotonic()
    t = Trial(a.exe, a.sandbox)
    with socket.socket() as guard:
        guard.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            guard.bind(("127.0.0.1",8765))
        except OSError as e:
            check(e.winerror in (10013,10048), "unexpected socket failure")
        try:
            t.test(a.browser, a.recovery, a.previous)
        finally:
            if t.proc and t.proc.poll() is None and t.child and t.child.is_running():
                t.stop()
            t.report["elapsed"] = round(time.monotonic()-start, 2)
            t.report.setdefault("exit", 1)
            raw = json.dumps(t.report, ensure_ascii=False, indent=2)
            (t.sandbox / "desktop15.json").write_text(raw + "\n", encoding="utf8")
            print(raw)


if __name__ == "__main__":
    main()


