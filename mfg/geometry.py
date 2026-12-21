"""Positive RS-274X, decimal Excellon and a restricted KiCad 8 profile."""

import itertools, math
import sexpdata
from shapely.geometry import Point, LineString, box, Polygon
from shapely.affinity import rotate
from .files import number, require, read_text


def child(node, k):
    return [v for v in node if isinstance(v, list) and v and str(v[0]) == k]


def one(node, k, default=None):
    found = child(node, k)
    require(len(found) == 1 or (default is not None and not found), "缺少或重复 " + k)
    return found[0][1:] if found else default


def obj(id, xy, w, h, shape="rect", end=None, **kw):
    x, y = xy
    require(w > 0 and h > 0 and abs(x) < 1e5 and abs(y) < 1e5)
    core = (
        Point(x, y)
        if shape == "circle"
        else LineString([xy, end])
        if shape == "draw"
        else box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
    )
    r = w / 2 if shape != "rect" else 0
    return dict(
        id=id,
        xy=list(xy),
        shape=shape,
        w=w,
        h=h,
        end=end,
        core=core,
        r=r,
        geom=core.buffer(r, 64) if r else core,
        **kw,
    )


def distance(a, b):
    return max(0, a["core"].distance(b["core"]) - a["r"] - b["r"])


def board(data):
    root = sexpdata.loads(read_text(data))
    require(
        str(root[0]) == "kicad_pcb" and one(root, "version") == [20240108],
        "仅 KiCad 20240108",
    )
    require(
        all(
            str(v[0])
            in "version generator generator_version general paper title_block layers setup net segment footprint gr_rect uuid".split()
            for v in root[1:]
        ),
        "板含未支持对象，如铺铜、过孔、弧或拼板",
    )
    t = one(root, "title_block")
    meta = [one(t, "title")[0], one(t, "rev")[0], one(t, "comment")[1]]
    outline = one(root, "gr_rect")
    require(one(outline, "layer")[0] == "Edge.Cuts" and not child(outline, "angle"))
    bounds = box(*one(outline, "start"), *one(outline, "end"))
    require(bounds.area > 0)
    pads = []
    tracks = []
    parts = {}
    courts = []
    nets = {int(n[1]): n[2] for n in child(root, "net")}
    for i, s in enumerate(child(root, "segment"), 1):
        w = number(one(s, "width")[0])
        side = one(s, "layer")[0]
        require(side in ("F.Cu", "B.Cu"))
        tracks.append(
            obj(
                "T" + str(i),
                one(s, "start"),
                w,
                w,
                "draw",
                one(s, "end"),
                side=side[0],
                net=nets[one(s, "net")[0]],
                source=one(s, "uuid")[0],
            )
        )
    for f in child(root, "footprint"):
        require(
            all(
                str(v[0])
                in "layer uuid at property attr fp_rect pad descr tags path sheetname sheetfile".split()
                for v in f[2:]
            ),
            "封装图元不支持",
        )
        prop = {v[1]: v[2] for v in child(f, "property")}
        ref = prop["Reference"]
        require(ref not in parts, "重复位号")
        attr = set(map(str, one(f, "attr", [])))
        side = one(f, "layer")[0]
        require(side in ("F.Cu", "B.Cu"))
        side = side[0]
        x, y, *a = one(f, "at")
        a = number((a or [0])[0])
        require(a % 90 == 0, "非直角封装")

        def local(u, v):
            c = round(math.cos(math.radians(a)))
            s = round(math.sin(math.radians(a)))
            return [x + c * u + s * v, y - s * u + c * v]

        kind = f[1].split(":")[-1]
        parts[ref] = dict(
            xy=[x, y],
            angle=a,
            side=side,
            package=kind,
            part=prop["Value"],
            dnp="dnp" in attr,
            bom="exclude_from_bom" not in attr,
            pos="exclude_from_pos_files" not in attr and "dnp" not in attr,
        )
        for c in child(f, "fp_rect"):
            require(one(c, "layer")[0] == side + ".CrtYd")
            u, v, X, Y = box(*local(*one(c, "start")), *local(*one(c, "end"))).bounds
            courts.append(obj(ref, [(u + X) / 2, (v + Y) / 2], X - u, Y - v, side=side))
        for p in child(f, "pad"):
            require(
                str(p[3]) in ("rect", "circle")
                and str(p[2]) in ("smd", "thru_hole")
                and not child(p, "options")
            )
            at = one(p, "at")
            ang = number((at[2:] or [0])[0])
            require(ang % 90 == 0)
            w, h = map(number, one(p, "size"))
            if ang % 180:
                w, h = h, w
            layers = one(p, "layers")
            drill = one(p, "drill", [])
            require(
                len(drill) <= 1
                and (
                    not drill
                    or str(p[3]) == "circle"
                    and "*.Cu" in layers
                    and number(drill[0]) > 0
                )
            )
            require(side + ".Cu" in layers or drill)
            require(str(p[3]) != "circle" or w == h)
            net = one(p, "net", [0, ""])
            require(nets.get(net[0]) == net[1])
            pads.append(
                obj(
                    ref + "." + p[1],
                    local(*at[:2]),
                    w,
                    h,
                    str(p[3]),
                    ref=ref,
                    side="*" if drill else side,
                    net=net[1],
                    hole=number(drill[0]) if drill else None,
                    fid=kind == "FID",
                    paste=side + ".Paste" in layers,
                )
            )
    require(
        len(pads) > 0
        and len(set(p["id"] for p in pads)) == len(pads)
        and len(pads) + len(tracks) <= 300,
        "空板、重号或超出小板范围",
    )
    return dict(
        meta=meta, bounds=bounds, pads=pads, tracks=tracks, courts=courts, parts=parts
    )


def matrix(spec):
    a, b, c, d, e, f = map(number, spec["matrix"])
    require(
        sorted([abs(a), abs(b)]) == [0, 1]
        and sorted([abs(d), abs(e)]) == [0, 1]
        and abs(a * e - b * d) == 1,
        "只支持正交直角镜像旋转",
    )
    return lambda x, y: [a * x + b * y + c, d * x + e * y + f]


def register(spec, items):
    ctrl = spec["controls"]
    require(
        3 <= len(ctrl) <= 12 and len(set(i for i, x, y in ctrl)) == len(ctrl),
        "缺独立校验点",
    )
    pts = [(number(x), number(y)) for i, x, y in ctrl]
    require(
        max(Polygon(p).area for p in itertools.combinations(pts, 3)) > 0.01,
        "共线或退化",
    )
    errors = [
        math.dist(items[i]["xy"], p)
        for (i, *_), p in zip(ctrl, pts)
        if type(i) == int and 0 <= i < len(items)
    ]
    require(len(errors) == len(ctrl) and max(errors) <= 0.01, "独立校验残差超 0.01 mm")
    return errors


def lex(s):
    # RS-274X word scanner, explicit XY only
    i = 0
    words = {}
    while i < len(s):
        key = s[i]
        i += 1
        require(key in "XYD" and key not in words)
        start = i
        if s[i : i + 1] in ("+", "-"):
            i += 1
        while i < len(s) and s[i].isdigit():
            i += 1
        require(i > start and i - start <= 10)
        words[key] = int(s[start:i])
    require(set(words) == set("XYD"))
    return words["X"], words["Y"], words["D"]


def gerber(data, spec, role):
    s = read_text(data).strip()
    transform = matrix(spec)
    items = []
    aps = {}
    ap = unit = fmt = prev = fn = None
    dark = False
    linear = False
    require(s.endswith("M02*"), "Gerber 缺结束符")
    for raw in s[:-4].split("*"):
        word = raw.replace("%", "").strip()
        if not word or word.startswith("G04"):
            continue
        if word.startswith("FSLA"):
            require(
                not fmt
                and len(word) == 10
                and word[4] == "X"
                and word[7] == "Y"
                and word[5:7] == word[8:]
                and word[5:7].isdigit()
                and int(word[6]) in (4, 5, 6)
            )
            fmt = int(word[6])
        elif word in ("MOMM", "MOIN"):
            require(unit is None)
            unit = 1 if word == "MOMM" else 25.4
        elif word == "LPD":
            dark = True
        elif word == "G01":
            linear = True
        elif word.startswith("TF.FileFunction,"):
            require(fn is None)
            fn = word.split(",")[1:]
        elif word.startswith("ADD"):
            name, dim = word[3:].split(",")
            shape = name[-1]
            idx = int(name[:-1])
            require(shape in ("C", "R") and idx >= 10 and idx not in aps and unit)
            dims = [unit * number(v) for v in dim.split("X")]
            require(len(dims) == (1 if shape == "C" else 2))
            aps[idx] = (dims[0], dims[-1], "circle" if shape == "C" else "rect")
        elif word.startswith("D"):
            ap = aps[int(word[1:])]
        elif word.startswith(("X", "Y")):
            require(unit and fmt and ap and dark)
            x, y, d = lex(word)
            xy = transform(x * unit / 10**fmt, y * unit / 10**fmt)
            w, h, shape = ap
            if spec["matrix"][1]:
                w, h = h, w
            if d == 1:
                require(prev and linear and shape == "circle")
                items.append(obj(role + str(len(items)), prev, w, w, "draw", xy))
            elif d == 3:
                items.append(obj(role + str(len(items)), xy, w, h, shape))
            else:
                require(d == 2)
            prev = xy
        else:
            raise ValueError("不支持的宏、极性或绘图命令")
    require(fn and items and len(items) <= 500)
    expected = (
        "Profile"
        if role == "profile"
        else {"Cu": "Copper", "Mask": "Soldermask", "Paste": "Paste", "Foil": "Paste"}[
            role[1:]
        ]
    )
    require(
        fn[0] == expected
        and (role == "profile" or ("Top" if role[0] == "F" else "Bot") in fn),
        "层功能冲突",
    )
    return items, dict(
        function=fn,
        unit="mm" if unit == 1 else "inch",
        precision=unit / 10**fmt,
        polarity="dark",
    )


def drill(data, spec):
    lines = read_text(data).strip().splitlines()
    require(
        lines[0] == "M48"
        and lines[-1] == "M30"
        and lines[1] in ("INCH,LZ", "METRIC,LZ")
    )
    unit = 25.4 if lines[1] == "INCH,LZ" else 1
    tools = {}
    items = []
    tool = None
    transform = matrix(spec)
    idx = lines.index("%")
    for s in lines[2:idx]:
        require(s.startswith("T"))
        t, v = s.split("C")
        require(t not in tools and "." in v)
        tools[t] = number(v) * unit
    require(lines[idx + 1] == "G90")
    for s in lines[idx + 2 : -1]:
        if s.startswith("T"):
            tool = tools[s]
        else:
            require(tool and s.startswith("X"))
            x, y = s[1:].split("Y")
            require("." in x and "." in y)
            items.append(
                obj(
                    "D" + str(len(items)),
                    transform(number(x) * unit, number(y) * unit),
                    tool,
                    tool,
                    "circle",
                )
            )
    require(0 < len(items) <= 300)
    return items, dict(
        function="drill", unit=lines[1].split(",")[0], precision="explicit decimal"
    )
