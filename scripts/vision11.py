"""Local full-page benchmark. Ground truth is joined only after inference."""

import argparse
import base64
import json
import re
import sys
from pathlib import Path

import vision10
from playwright.sync_api import sync_playwright
from vision9 import run

PROMPT = """Find a printed physical measurement: a number immediately followed by mm, μm or mil. First check the unit is visible. Without a number AND a unit respond with the single word NONE. Ignore part names and revisions. Otherwise return only JSON {"bbox_2d":[left,top,right,bottom],"value":"digits","unit":"unit"} tightly enclosing number and unit in 0..1000 page coordinates."""
_pages = {}


def inputs(folder):
    rows = vision10.inputs(folder)
    pages = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel="chrome",
            headless=True,
            args=["--disable-background-networking", "--disable-sync"],
        )
        try:
            page = browser.new_page(offline=True)
            for n, (key, img) in enumerate(rows):
                # Retain only sparse dark, neutral pixels. No CSS, labels or box input.
                ink = page.evaluate(
                    """async url => {
                  const im = new Image(); im.src=url; await im.decode();
                  const w=im.width,h=im.height, c=document.createElement("canvas");
                  c.width=w;c.height=h;
                  const ctx=c.getContext("2d");ctx.drawImage(im,0,0);
                  const px=ctx.getImageData(0,0,w,h).data, pts=[];
                  for(let i=0;i<w*h;i++){
                    if(Math.max(px[4*i],px[4*i+1],px[4*i+2])<75)
                      pts.push([1000*(i%w)/w,1000*Math.floor(i/w)/h])
                  }
                  return pts
                }""",
                    "data:image/png;base64," + base64.b64encode(img).decode(),
                )
                _pages[n] = (key, ink)
                pages.append(({"page": n}, img))
        finally:
            browser.close()
    return pages


def align(pred, ink):
    try:
        obj = json.loads(
            re.sub(r"^\x60\x60\x60(?:json)?\s*|\s*\x60\x60\x60$", "", pred)
        )
        l, t, r, b = obj["bbox_2d"]
        if not (
            0 <= l < r <= 1000
            and 0 <= t < b <= 1000
            and set(obj) == {"bbox_2d", "value", "unit"}
            and obj["unit"] in ("mm", "μm", "mil")
            and re.fullmatch(r"\d{1,6}(?:\.\d{1,6})?", str(obj["value"]))
        ):
            return "NONE"
        dx, dy = (r - l) / 5, (b - t) / 5
        pts = [(x, y) for x, y in ink if l - dx < x < r + dx and t - dy < y < b + dy]
        if len(pts) < 16:
            return "NONE"
        x, y = zip(*pts)
        # Restore typographic leading above and below the visible ink.
        pad = (max(y) - min(y)) / 5
        if pad < 1:
            return "NONE"
        obj["bbox_2d"] = [
            round(max(0, min(x) - pad / 3)),
            round(max(0, min(y) - pad)),
            round(min(1000, max(x) + pad / 3)),
            round(min(1000, max(y) + pad)),
        ]
        return json.dumps(obj)
    except (KeyError, TypeError, ValueError):
        return "NONE"


def grade(meta, pred, prob):
    labels, pixels = _pages.pop(meta["page"])
    refined = align(pred, pixels)
    raw = vision10.grade(labels, pred, prob)
    return dict(
        labels, raw=raw, aligned=refined, **vision10.grade(labels, refined, prob)
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("home", type=Path)
    cli.add_argument("bundle", type=Path)
    args = cli.parse_args()
    run(args.home.resolve(), args.bundle.resolve(), sys.modules[__name__])
