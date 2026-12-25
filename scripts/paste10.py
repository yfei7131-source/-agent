import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from integration.design9 import read
from integration.paste10 import build, verify


def run(folder, check):
    folder.mkdir(parents=True, exist_ok=True)
    data = Path("samples/r10/design")
    source = read(Path("samples/r9/design/geometry.json"))
    native = read(Path("evidence/r10/native10.json"))
    custom = read(data / "custom.json")
    cfg = read(data / "parameters.json")
    for side in ("F", "B"):
        text = build(source, custom, cfg, side)
        dst = folder / f"paste-{side}.svg"
        if not check:
            dst.write_bytes(text.encode())
        r = verify(dst.read_text("utf8"), side, source, cfg, native)
        if dst.read_bytes() != text.encode():
            raise ValueError("vector drift")
        if not check:
            (folder / f"{side}.json").write_bytes(
                (json.dumps(r, indent=1) + "\n").encode()
            )
        print(side, {k: v for k, v in r.items() if k != "rows"})


if __name__ == "__main__":
    run(Path(sys.argv[1]), "--check" in sys.argv)
