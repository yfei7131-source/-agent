"""Local synthetic drawing qualification. No uploads. No user-controlled paths to the model."""

import argparse
import base64
import hashlib
import json
import os
import socket
import struct
import subprocess
import time
import zlib
from pathlib import Path

import httpx
import psutil
from local7 import check_bundle
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
MODEL = "Qwen3VL-2B-Instruct-Q4_K_M.gguf"
PROJ = "mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf"


def raster(pdf):
    import pypdfium2 as lib

    with lib.PdfDocument(pdf) as doc:
        page = doc[0]
        bm = page.render(scale=4 / 3)
        rows = bm.to_numpy()[:, :, 2::-1].copy()
        h, w = rows.shape[:2]

        def block(tag, d):
            return (
                struct.pack("!I", len(d))
                + tag
                + d
                + struct.pack("!I", zlib.crc32(tag + d))
            )

        return (
            b"\x89PNG\r\n\x1a\n"
            + block(b"IHDR", struct.pack("!IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + block(
                b"IDAT", zlib.compress(b"".join(b"\0" + row.tobytes() for row in rows))
            )
            + block(b"IEND", b"")
        )


def inputs(folder):
    folder.mkdir(exist_ok=True, parents=True)
    data = []
    with sync_playwright() as driver:
        browser = driver.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--disable-background-networking", "--disable-sync"],
        )
        try:
            page = browser.new_page(
                viewport={"width": 560, "height": 336}, offline=True
            )
            for kind, measure in [("drawing", "24"), ("pcb", "15"), ("pdf", "32")]:
                for present in [True, False]:
                    expected = measure if present else "NONE"
                    value = measure + " mm" if present else "HOLD"
                    color = "#126358" if kind == "pcb" else "#edf0f5"
                    page.set_content(f"""<style>@page{{size:560px 336px;margin:0}}body{{margin:0}}</style><svg width="560" height="336" xmlns="http://www.w3.org/2000/svg">
     <rect width="560" height="336" fill="white"/><rect x="64" y="130" width="432" height="158" rx="8" stroke="#1b3550" stroke-width="4" fill="{color}"/>
     <path stroke="#263449" stroke-width="3" d="M64 118V28M496 118V28M64 82H496M75 76L64 82L75 88M485 76L496 82L485 88"/>
     <rect x="168" y="22" width="224" height="80" fill="white"/><text x="280" y="78" text-anchor="middle" font-family="Arial" font-weight="bold" font-size="50">{value}</text>
     <path stroke="#ce8d31" stroke-width="9" fill="none" d="M108 174H193L245 226H450M108 244H154L188 210"/>
     {"".join(f'<circle cx="{x}" cy="{y}" r="15" stroke="#bb7f28" stroke-width="9" fill="#fff"/>' for x, y in [(108, 174), (108, 244), (450, 226)])}</svg>""")
                    stem = kind + ("-positive" if present else "-negative")
                    f = folder / (stem + (".pdf" if kind == "pdf" else ".png"))
                    if kind == "pdf":
                        pdf = page.pdf(
                            path=f, prefer_css_page_size=True, print_background=True
                        )
                        img = raster(pdf)
                    else:
                        img = page.screenshot(path=f)
                    data.append(
                        (
                            {
                                "file": f.name,
                                "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
                                "page": 1,
                                "roi_px": [168, 22, 392, 102],
                                "expected": expected,
                                "unit": "mm" if present else None,
                            },
                            img,
                        )
                    )
        finally:
            browser.close()
    return data


def run(home, bundle, full=None):
    spec = json.loads((ROOT / "evidence/r9/vision-source.json").read_bytes())
    check_bundle(bundle)
    for name in (MODEL, PROJ):
        p = home / name
        with p.open("rb") as h:
            if (
                p.is_symlink()
                or [p.stat().st_size, hashlib.file_digest(h, "sha256").hexdigest()]
                != spec["spec"][name]
            ):
                raise ValueError("identity")
    if (
        psutil.virtual_memory().available < 3.1 * 1024**3
        or psutil.swap_memory().free < 3 * 1024**3
    ):
        raise MemoryError()
    out = ROOT / ("runtime/vision10" if full else "runtime/vision9")
    data = full.inputs(out) if full else inputs(out)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    start = time.monotonic()
    args = [
        str(bundle / "llama-server.exe"),
        "-m",
        str(home / MODEL),
        "--mmproj",
        str(home / PROJ),
        "--alias",
        "Qwen3-VL-2B",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-ngl",
        "0",
        "-t",
        "4",
        "-tb",
        "4",
        "-np",
        "1",
        "-c",
        "2048",
        "--offline",
        "--no-webui",
        "--jinja",
        "--reasoning-budget",
        "0",
    ]
    env = {
        k: os.environ[k] for k in ("SystemRoot", "WINDIR", "ComSpec") if k in os.environ
    }
    env.update(
        PATH=str(bundle) + os.pathsep + str(Path(env["SystemRoot"]) / "System32"),
        TEMP=str(out),
        TMP=str(out),
        HOME=str(out),
        USERPROFILE=str(out),
    )
    proc = subprocess.Popen(
        args,
        env=env,
        cwd=out,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    import threading

    peak = [0]
    server = psutil.Process(proc.pid)

    def guard():
        while proc.poll() is None:
            try:
                peak[0] = max(peak[0], server.memory_info().peak_wset)
                if peak[0] > 3 * 1024**3 or time.monotonic() - start > 180:
                    proc.terminate()
                    return
            except psutil.NoSuchProcess:
                return
            time.sleep(0.08)

    threading.Thread(target=guard, daemon=True).start()
    result = []
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            follow_redirects=False,
            timeout=55,
        ) as client:
            for _ in range(180):
                if proc.poll() is not None:
                    raise RuntimeError("startup")
                try:
                    if client.get("/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.25)
            else:
                raise TimeoutError()
            if not any(
                c.laddr == ("127.0.0.1", port) and c.status == "LISTEN"
                for c in server.net_connections(kind="tcp")
            ):
                raise ValueError("endpoint")
            for meta, img in data:
                t = time.monotonic()
                content = [
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": "data:image/png;base64,"
                            + base64.b64encode(img).decode()
                        },
                    },
                    {
                        "type": "text",
                        "text": full.PROMPT
                        if full
                        else "Read the top width dimension in mm. Reply with only its integer digits, or NONE if no numeric dimension is shown.",
                    },
                ]
                reply = client.post(
                    "/v1/chat/completions",
                    json={
                        "model": "Qwen3-VL-2B",
                        "messages": [{"role": "user", "content": content}],
                        "temperature": 0,
                        "max_tokens": 96 if full else 12,
                        "logprobs": True,
                        "top_logprobs": 1,
                        "chat_template_kwargs": {"enable_thinking": False},
                    },
                )
                reply.raise_for_status()
                obj = reply.json()
                choice = obj["choices"][0]
                prediction = choice["message"]["content"].strip()
                import math

                probs = (choice.get("logprobs") or {}).get("content") or []
                prob = min((math.exp(x["logprob"]) for x in probs), default=None)
                if full:
                    result.append(
                        dict(
                            meta,
                            prediction=prediction[:200],
                            **full.grade(meta, prediction, prob),
                            minimum_token_probability=prob,
                            review=True,
                            usage=obj.get("usage"),
                            seconds=time.monotonic() - t,
                        )
                    )
                    continue
                result.append(
                    dict(
                        meta,
                        prediction=prediction[:60],
                        correct=prediction == meta["expected"]
                        and choice["finish_reason"] == "stop",
                        minimum_token_probability=prob,
                        unit_source="fixture",
                        location_source="fixed template",
                        review=True,
                        usage=obj.get("usage"),
                        seconds=time.monotonic() - t,
                    )
                )
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(15)
        print(
            json.dumps(
                {
                    "model": "Qwen3-VL-2B",
                    "scope": "synthetic only, manual review, no release",
                    "rows": result,
                    "peak": peak[0],
                    "seconds": time.monotonic() - start,
                },
                indent=1,
            )
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("home", type=Path)
    cli.add_argument("bundle", type=Path)
    args = cli.parse_args()
    run(args.home.resolve(), args.bundle.resolve())
