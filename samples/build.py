"""Synthetic design source, independent of the reader and oracle."""

import csv
import json
from pathlib import Path
from openpyxl import Workbook
from uuid import uuid5, NAMESPACE_OID

root = Path(__file__).parent


def make(rev):
    bad = rev == "B"
    folder = root / rev
    folder.mkdir(exist_ok=True)

    def save(fn, data):
        (folder / fn).write_text(data + "\n", encoding="utf8", newline="\n")

    meta = ["P40", rev, "STD"]
    project = dict(zip(("board", "revision", "variant"), meta))
    project.update(
        schema=1,
        thickness=0.1,
        aliases={"0402": "CHIP"},
        period={"CHIP": 180},
        offset={},
        classes={},
        alternate={"R1": ["R-ALT"], "R2": ["R-ALT"]},
        files={},
    )

    def link(role, fn, matrix, points, keys=(0, 1, 2, 3)):
        project["files"][role] = dict(
            name=fn,
            matrix=matrix,
            controls=[[i, *points[i][:2]] for i in keys],
            revision=rev,
        )

    I = [1, 0, 0, 0, 1, 0]
    flip = [1, 0, 0, 0, -1, 30]
    pcb = [
        '(kicad_pcb (version 20240108) (generator "pcbnew") (general (thickness 1.6)) (paper "A4")',
        f'(title_block (title "P40") (rev "{rev}") (comment 1 "STD"))',
        '(layers (0 "F.Cu" signal) (31 "B.Cu" signal) (34 "B.Paste" user "b.paste") (35 "F.Paste" user "f.paste") (38 "B.Mask" user "b.mask") (39 "F.Mask" user "f.mask") (44 "Edge.Cuts" user) (46 "B.CrtYd" user "B.Courtyard") (47 "F.CrtYd" user "F.Courtyard")) (setup (pad_to_mask_clearance 0))',
        '(net 0 "") (net 1 "GND") (net 2 "VCC")',
        '(gr_rect (start 0 0) (end 40 30) (stroke (width 0.05) (type default)) (fill none) (layer "Edge.Cuts"))',
    ]
    width = 0.1 if rev in "BD" else 0.2
    tracks = [
        (5, 4, 10, 4, width, 1),
        (5, 4.25 if bad else 4.6, 10, 4.25 if bad else 4.6, 0.2, 2),
        (0.2 if bad else 1, 8, 0.2 if bad else 1, 11, 0.2, 1),
        (3, 18.9 if bad else 18, 5, 18.9 if bad else 18, 0.2, 1),
    ]
    for i, (x, y, X, Y, w, n) in enumerate(tracks, 1):
        pcb.append(
            f'(segment (start {x} {y}) (end {X} {Y}) (width {w}) (layer "F.Cu") (net {n}) (uuid "{uuid5(NAMESPACE_OID, str(i))}"))'
        )
    bom = [
        meta + ["R1 R2", 2, "0402", "R-ALT", "no"],
        meta + ["C1,C2,C3", 3, "CHIP", "C", "no"],
        meta + ["U1", 1, "QFN", "Q", "no"],
        meta + ["D1", 1, "LED", "L", "yes"],
    ]
    pos = {"F": [], "B": []}
    data = {s + k: [] for s in "FB" for k in ["Cu", "Mask", "Paste", "Foil"]}
    holes = []

    def part(ref, x, y, kind, val, side="F", rot=0):
        h = kind == "HOLE"
        fid = kind == "FID"
        dnp = ref == "D1"
        attr = "through_hole" if h else "smd"
        if h or fid:
            attr += " exclude_from_pos_files exclude_from_bom"
        if dnp:
            attr += " dnp"
        pcb.extend(
            [
                f'(footprint "LAB:{kind}" (layer "{side}.Cu") (at {x} {y} {rot})',
                f'(property "Reference" "{ref}" (at 0 0) (layer "{side}.Cu") hide) (property "Value" "{val}" (at 0 0) (layer "{side}.Cu") hide) (attr {attr})',
            ]
        )
        if not (h or fid or dnp):
            project["offset"][ref] = [0, 0]
            project["classes"][ref] = "热焊盘" if kind == "QFN" else "小型无源"
            pos[side].append([x, y, ref, rot])
            a = 2 if kind == "QFN" else 1
            pcb.append(
                f'(fp_rect (start -{a} -1) (end {a} 1) (stroke (width 0.05) (type default)) (fill none) (layer "{side}.CrtYd"))'
            )
        size = (
            1
            if fid
            else (0.4 if bad and ref == "H1" else 1)
            if h
            else 2
            if kind == "QFN"
            else 0.4
        )
        diameter = 0.2 if bad and ref == "H1" else 0.4
        for j, dx in enumerate([-0.35, 0.35] if kind == "CHIP" else [0], 1):
            shape = "circle" if h or fid else "rect"
            high = size if h or fid or kind == "QFN" else 0.2
            drill = f"(drill {diameter})" if h else ""
            layers = (
                '"*.Cu" "*.Mask"'
                if h
                else f'"{side}.Cu" "{side}.Mask"'
                + ("" if fid or dnp else f' "{side}.Paste"')
            )
            n = 2 if j == 2 else 1
            pcb.append(
                f'(pad "{j}" {"thru_hole" if h else "smd"} {shape} (at {dx} 0 {rot}) (size {size} {high}) {drill} (layers {layers}) (net {n} "{"VCC" if n == 2 else "GND"}"))'
            )
            X, Y = x + dx if not rot else x, y - dx if rot else y
            w, l = (high, size) if rot else (size, high)
            if h:
                holes.append([X, Y, diameter])
            for s in "FB" if h else side:
                data[s + "Cu"].append((X, Y, w, l, shape))
                extra = 0.25 if bad and ref == "R1" else 0.04
                data[s + "Mask"].append((X, Y, w + extra, l + extra, shape))
            if h or fid or dnp:
                continue
            paste = (
                [(X + u, Y, 0.8, 2, shape) for u in [-0.5, 0.5]]
                if kind == "QFN"
                else [(X, Y, w, l, shape)]
            )
            data[side + "Paste"] += paste
            if bad and ref == "R1":
                paste = [(X + 0.1, Y, 0.12, 0.1, shape)] if j == 1 else []
            if bad and ref == "U1":
                paste = [(X + u, Y, 0.96, 2, shape) for u in [-0.5, 0.5]]
            data[side + "Foil"] += paste
        pcb.append(")")

    for args in [
        ("R2", 12.25 if bad else 14, 10, "CHIP", "R"),
        ("U1", 24, 15, "QFN", "Q"),
        ("R1", 10, 10, "CHIP", "R"),
        ("C1", 8, 21, "CHIP", "C", "B", 90),
        ("C2", 15, 22, "CHIP", "C", "B"),
        ("C3", 20, 8, "CHIP", "C", "B"),
        ("D1", 29, 22, "LED", "L"),
        ("F1", 4, 20, "FID", "FID"),
    ]:
        part(*args)
    for i, (x, y) in enumerate([(32, 4), (36, 5), (33, 11), (35, 16)], 1):
        part("H" + str(i), x, y, "HOLE", "PTH")
    save("board.kicad_pcb", "\n".join(pcb + [")"]))
    project["files"]["pcb"] = dict(name="board.kicad_pcb", revision=rev)
    if bad:
        data["FFoil"].append((30, 20, 0.4, 0.2, "rect"))

    def gerber(role, items, fn):
        stream = [
            "%FSLAX36Y36*%",
            "%MOMM*%",
            f"%TF.FileFunction,{fn}*%",
            "%LPD*%",
            "G01*",
        ]

        def xy(x, y):
            return f"X{round(x * 1e6)}Y{round((30 - y) * 1e6)}"

        for i, (x, y, w, l, shape) in enumerate(items, 10):
            ap = (
                "C," + str(round(w, 6))
                if shape in ("circle", "draw")
                else f"R,{w:.6f}X{l:.6f}"
            )
            stream.extend([f"%ADD{i}{ap}*%", f"D{i}*"])
            if shape == "draw":
                stream.extend([xy(x, y) + "D02*", xy(*l) + "D01*"])
            else:
                stream.append(xy(x, y) + "D03*")
        save(role + ".gbr", "\n".join(stream + ["M02*"]))
        keys = (
            (0, 1, 2, 3)
            if role == "profile"
            else (0, 1, 2)
            if role == "FFoil" and bad
            else (0, 1, 2, 3)
        )
        link(role, role + ".gbr", flip, items, keys)

    data["FCu"] += [(x, y, w, [X, Y], "draw") for x, y, X, Y, w, n in tracks]
    for role, items in data.items():
        s = "Top" if role[0] == "F" else "Bot"
        gerber(
            role,
            items,
            {
                "Cu": "Copper," + ("L1" if s == "Top" else "L2"),
                "Mask": "Soldermask",
                "Paste": "Paste",
                "Foil": "Paste",
            }[role[1:]]
            + ","
            + s,
        )
    corners = [(0, 0), (40, 0), (40, 30), (0, 30)]
    gerber(
        "profile",
        [
            (x, y, 0.05, corners[(i + 1) % 4], "draw")
            for i, (x, y) in enumerate(corners)
        ],
        "Profile,NP",
    )
    save(
        "holes.drl",
        "\n".join(
            ["M48", "INCH,LZ"]
            + [f"T{i}C{d / 25.4:.8f}" for i, (_, _, d) in enumerate(holes, 1)]
            + ["%", "G90"]
            + [
                f"T{i}\nX{x / 25.4:.8f}Y{(30 - y) / 25.4:.8f}"
                for i, (x, y, d) in enumerate(holes, 1)
            ]
            + ["M30"]
        ),
    )
    link("drill", "holes.drl", flip, holes)

    def sheet(name, cols, rows):
        wb = Workbook()
        with (folder / (name + ".csv")).open("w", encoding="utf8", newline="") as f:
            for line in [["board", "revision", "variant", *cols.split()], *rows]:
                csv.writer(f, lineterminator="\n").writerow(line)
                wb.active.append(line)
        wb.save(folder / (name + ".xlsx"))
        return name + (".xlsx" if rev in "BD" else ".csv")

    project["files"]["bom"] = dict(
        name=sheet("bom", "refs qty package part dnp", bom), revision=rev
    )
    for s, p in pos.items():
        name = sheet(
            s + "Pos",
            "ref x y angle side unit",
            [
                meta
                + [
                    r,
                    round((40 - x) / 25.4, 8) if s == "B" else x,
                    y / 25.4 if s == "B" else y,
                    180 - a if s == "B" else a,
                    s,
                    "in" if s == "B" else "mm",
                ]
                for x, y, r, a in p
            ],
        )
        link(s + "Pos", name, [-1, 0, 40, 0, 1, 0] if s == "B" else I, p, (0, 1, 2))
    pin_artwork(project, folder)
    save("project.json", json.dumps(project, ensure_ascii=False, indent=2))


def pin_artwork(project, folder):
    from hashlib import sha256

    for entry in project["files"].values():
        path = folder / entry["name"]
        if path.suffix in (".gbr", ".drl"):
            entry["sha256"] = sha256(path.read_bytes()).hexdigest()


if __name__ == "__main__":
    for rev in "ABCD":
        make(rev)
