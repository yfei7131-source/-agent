"""Operator-owned observations, never arbitrary file paths from a prompt or HTTP client."""

import json
import os
import re
from pathlib import Path

from integration.process import present
from integration.session import CONTROL, ROOT

KEYS = {
    "scope",
    "sha256",
    "type",
    "source",
    "placements",
    "placement_source",
    "inventory",
    "inventory_source",
    "testpoints",
    "probe",
    "gap_mm",
    "gap_source",
    "speed",
    "line_force",
    "separation",
    "oxygen",
    "spi_volume",
    "spi_height",
    "spi_area",
    "foil",
    "limits",
    "uncertainty",
    "resolution",
    "raw_uncertainty",
    "target_uncertainty",
    "trials",
    "profile",
}


def validate(packet, scope, digest):
    if (
        not isinstance(packet, dict)
        or set(packet) - KEYS
        or not isinstance(packet.get("resolution", {}), dict)
        or packet.get("scope") != scope
        or packet.get("sha256") != digest
        or not present(packet.get("source"))
        or packet.get("type") != ("fixture" if scope[-1] == "synthetic" else "field")
    ):
        raise ValueError("invalid observation identity or fields")
    # Disallow NaN, Infinity and uncontrolled payload growth.
    if len(json.dumps(packet, allow_nan=False)) > 1000000:
        raise ValueError("size")
    return packet


def bound(scope, digest, demo):
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("digest")
    if demo:
        if digest != CONTROL or scope[1:] != ["DEMO-R6", "control", "synthetic"]:
            raise ValueError("fixture only")
        item = json.loads((ROOT / "samples/r7/control.json").read_bytes())
        validate(item, ["demo", *scope[1:]], digest)
        # Explicit R11 synthetic instrument only, never applied to field inputs.
        item["resolution"] = {"oxygen": 1}
        item["uncertainty"] = {**item.get("uncertainty", {}), "oxygen": 1}
        return dict(item, scope=scope)
    if (
        digest == CONTROL
        or not os.getenv("MFG_R7_OBSERVATIONS")
        or scope[0] != os.getenv("MFG_R7_PROJECT")
    ):
        return {}
    folder = Path(os.environ["MFG_R7_OBSERVATIONS"])
    if not folder.is_absolute() or folder.is_symlink() or not folder.is_dir():
        raise ValueError("operator directory")
    child = folder / (digest + ".json")
    if not child.exists():
        return {}
    if not child.is_file() or child.is_symlink() or child.stat().st_size > 1000000:
        raise ValueError("untrusted input")
    return validate(json.loads(child.read_bytes()), scope, digest)
