"""Independent token walk of the authorized legacy inputs. This is not an EDA tool."""

import cmath
import math
import re
from decimal import Decimal


def _tree(raw: bytes) -> list:
    # Preserve original decimal spelling. Read only, no eval or macro expansion.
    stack = [[]]
    for match in re.finditer(rb'"(?:\\.|[^"\\])*"|[()]|[^\s()"]+', raw):
        token = match[0]
        if token == b"(":
            stack.append([])
        elif token == b")":
            item = stack.pop()
            stack[-1].append(item)
        else:
            text = token.decode("utf8")
            stack[-1].append(
                text[1:-1].replace('\\"', '"').replace("\\\\", "\\")
                if text.startswith('"')
                else text
            )
    assert len(stack) == 1 and len(stack[0]) == 1
    return stack[0][0]


def _all(node: list, name: str) -> list:
    return [x for x in node if isinstance(x, list) and x and x[0] == name]


def _get(node: list, name: str) -> list:
    (item,) = _all(node, name)
    return item[1:]


def _exact(tokens: list, parsed: list):
    assert [Decimal(x) for x in tokens] == [Decimal(str(x)) for x in parsed]


def compare_geometry(raw: bytes, board: dict) -> dict:
    root = _tree(raw)
    assert root[0] == "kicad_pcb" and _get(root, "version") == ["20171130"]
    assert _get(root, "layers") == board["layers"]
    _exact(_get(_get(root, "general"), "thickness"), board["thickness"])
    assert {int(x[1]): x[2] for x in _all(root, "net")} == board["nets"]
    edges = [x for x in _all(root, "gr_line") if _get(x, "layer") == ["Edge.Cuts"]]
    for line, pts in zip(edges, board["outline"], strict=True):
        _exact(_get(line, "start"), pts[0])
        _exact(_get(line, "end"), pts[1])
    for src, track in zip(_all(root, "segment"), board["tracks"], strict=True):
        _exact(_get(src, "start"), track["xy"])
        _exact(_get(src, "end"), track["end"])
        _exact(_get(src, "width"), [track["width"]])
        assert int(_get(src, "net")[0]) == track["net"] and _get(src, "layer") == [
            track["layer"]
        ]
    holes = {h["loc"]: h for h in board["holes"]}
    for src, via in zip(_all(root, "via"), board["vias"], strict=True):
        _exact(_get(src, "at"), via["xy"])
        _exact(_get(src, "size"), [via["size"]])
        _exact(_get(src, "drill"), [via["drill"]])
        _exact(_get(src, "drill"), holes.pop(via["loc"])["drill"])
        assert (
            _get(src, "layers") == via["layers"]
            and int(_get(src, "net")[0]) == via["net"]
        )
    errors = []
    count = 0
    for module, part in zip(_all(root, "module"), board["parts"], strict=True):
        at = _get(module, "at")
        _exact(at, part["at"])
        assert _get(module, "layer") == [part["side"]]
        assert [v[2] for v in _all(module, "fp_text") if v[1] == "reference"] == [
            part["ref"]
        ]
        rotation = cmath.rect(1, -math.radians(float(at[2]) if len(at) == 3 else 0))
        origin = complex(float(at[0]), float(at[1]))
        for src in _all(module, "pad"):
            pad = board["pads"][count]
            assert src[1:4] == [pad["number"], pad["kind"], pad["shape"]]
            assert _get(src, "layers") == pad["layers"]
            assert (int(_get(src, "net")[0]) if _all(src, "net") else None) == pad[
                "net"
            ]
            _exact(_get(src, "size"), pad["size"])
            uv = _get(src, "at")
            _exact(uv, pad["local"])
            xy = origin + complex(float(uv[0]), float(uv[1])) * rotation
            errors.append(abs(xy - complex(*pad["xy"])))
            if _all(src, "drill"):
                hole = holes.pop(pad["loc"])
                assert hole["xy"] == pad["xy"]
                _exact([v for v in _get(src, "drill") if v != "oval"], hole["drill"])
            count += 1
    assert count == len(board["pads"]) and not holes and max(errors) <= 1e-6
    return {
        "raw_decimal_fields": "equal",
        "max_xy_delta_mm": max(errors),
        "pad_transforms": count,
        "original_version": 20171130,
        "file_converted": False,
        "native_cad": "BLOCKED",
        "human": "BLOCKED",
        "limit": "Raw identifiers, layer declarations, outline, nets, holes, tracks and pad positions only. Complex pad geometry, stack materials and zone fills not certified.",
    }
