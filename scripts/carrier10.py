import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.carrier10 import assembly
from integration.design9 import read
from scripts.design9 import recheck, solid


def run(out, check):
    out.mkdir(exist_ok=True, parents=True)
    cfg = read("samples/r10/design/parameters.json")
    src = read("samples/r9/design/geometry.json")
    data = {}
    for name in ("wave", "reflow"):
        groups, report = assembly(src, cfg, name)
        for tag, layers in zip(["body", "shoe-a", "shoe-b"], groups, strict=True):
            target = out / (name + "-" + tag)
            if not check:
                solid(layers, target)
            report[tag] = {
                ext: recheck(layers, target, ext) for ext in ["step", "brep"]
            }
        data[name] = report
        print(name, report["min_support_mm"], report["shoes"])
    if not check:
        (out / "carrier.json").write_bytes((json.dumps(data, indent=1) + "\n").encode())
    return data


if __name__ == "__main__":
    run(Path(sys.argv[1]), "--check" in sys.argv)
