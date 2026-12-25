"""Offline full-frame synthetic localisation with a withheld CSS box."""

import argparse
import hashlib
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright
from vision9 import raster, run

PROMPT = """Find the text of the physical measurement including its unit, ignoring revision and reference numbers. Output one JSON object {"bbox_2d":[x1,y1,x2,y2],"value":"digits","unit":"unit"} with a tight bounding box of the text, in normalized coordinates 0 to 1000. If absent return NONE."""


def inputs(folder):
    folder.mkdir(exist_ok=True, parents=True)
    data = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--disable-background-networking", "--disable-sync"],
        )
        try:
            page = browser.new_page(
                viewport={"width": 560, "height": 336}, offline=True
            )
            for i, kind in enumerate(["drawing", "pcb", "pdf"]):
                for j, (x, y) in enumerate([(26, 34), (355, 230), (175, 123)]):
                    value = str(17 + 11 * i + 6 * j) if j < 2 else None
                    tint = "#175950" if kind == "pcb" else "#f5f6fa"
                    page.set_content(f"""<style>@page{{size:560px 336px;margin:0}}body{{margin:0}}</style>
     <svg width="560" height="336" xmlns="http://www.w3.org/2000/svg">
     <rect width="560" height="336" fill="{tint}"/>
     <rect x="12" y="12" width="536" height="312" rx="8" fill="none" stroke="#77899b" stroke-width="3"/>
     <path stroke="#c78a31" stroke-width="8" fill="none" d="M80 184H205L246 224H432M80 239H146L200 185"/>
     <g stroke="#ba7b29" stroke-width="8" fill="#fff"><circle cx="80" cy="184" r="15"/><circle cx="432" cy="224" r="15"/></g>
     <rect x="333" y="25" width="178" height="60" fill="white"/>
     <text x="345" y="64" font-family="Arial" font-size="26">REV 52  R13</text>
     <rect x="{x}" y="{y}" width="178" height="68" fill="white"/>
     <text id="label" x="{x + 12}" y="{y + 50}" font-family="Arial" font-size="45" font-weight="bold">{value + " mm" if value else "HOLD"}</text></svg>""")
                    truth = page.locator("#label").bounding_box()
                    f = folder / (kind + str(j) + (".pdf" if kind == "pdf" else ".png"))
                    img = (
                        raster(
                            page.pdf(
                                path=f, prefer_css_page_size=True, print_background=True
                            )
                        )
                        if kind == "pdf"
                        else page.screenshot(path=f)
                    )
                    box = [
                        round(
                            (truth[axis] + (truth[delta] if k > 1 else 0)) * 1000 / size
                        )
                        for k, (axis, delta, size) in enumerate(
                            [("x", "width", 560), ("y", "height", 336)] * 2
                        )
                    ]
                    data.append(
                        (
                            {
                                "file": f.name,
                                "sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
                                "expected": value,
                                "box": box if value else None,
                            },
                            img,
                        )
                    )
        finally:
            browser.close()
    return data


def grade(meta, pred, prob):
    value = meta["expected"]
    iou = 0.0
    correct = False
    numeric = False
    refused = pred.strip() == "NONE"
    try:
        item = json.loads(
            re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$", "", pred)
        )
        x, y, u, v = item["bbox_2d"]
        if not 0 <= x < u <= 1000 or not 0 <= y < v <= 1000:
            raise ValueError()
        numeric = bool(
            set(item) == {"value", "unit", "bbox_2d"}
            and re.fullmatch(r"[0-9]{1,6}(?:[.][0-9]{1,6})?", str(item["value"]))
            and item["unit"] in ("mm", "μm", "mil")
        )
        if value:
            a, b, c, d = meta["box"]
            inter = max(0, min(c, u) - max(x, a)) * max(0, min(d, v) - max(y, b))
            iou = inter / ((u - x) * (v - y) + (c - a) * (d - b) - inter)
            correct = str(item["value"]) == value and item["unit"] == "mm"
    except (ValueError, KeyError, TypeError):
        pass
    return {
        "iou": iou,
        "numeric": numeric,
        "filtered_false_alarm": not value and numeric,
        "disposition": "manual"
        if not numeric or prob is None or prob < 0.8
        else "candidate_only",
        "value_unit": correct,
        "correct": (correct and iou >= 0.5) if value else refused,
        "false_alarm": not value and not refused,
        "miss": bool(value and iou < 0.5),
        "refused": refused,
        "low_confidence": prob is None or prob < 0.8,
    }


if __name__ == "__main__":
    import sys

    cli = argparse.ArgumentParser()
    cli.add_argument("home", type=Path)
    cli.add_argument("bundle", type=Path)
    args = cli.parse_args()
    run(args.home.resolve(), args.bundle.resolve(), sys.modules[__name__])
