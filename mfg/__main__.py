from pathlib import Path
import json, sys
from .review import review, load, ROOT
from .reports import export


def main(paths):
    prev = None
    for path in paths:
        result = review(load(path), prev)
        out = ROOT / "runtime" / ("run-" + str(paths.index(path) + 1))
        out.mkdir(parents=True, exist_ok=True)
        (out / "review.json").write_text(
            json.dumps(result, ensure_ascii=False), encoding="utf8"
        )
        print(
            result["meta"],
            result["coverage"],
            round(result["seconds"], 3),
            len(result["rows"]),
            [(k, v["error"]) for k, v in result["inventory"].items() if "error" in v],
        )
        print([(i["ID"], i["状态"]) for i in result["issues"]][:30])
        for kind in ("xlsx", "docx", "md", "csv"):
            (out / ("NPI." + kind)).write_bytes(export(result, kind))
        prev = result


if __name__ == "__main__":
    main(sys.argv[1:] or [ROOT / "samples" / v for v in "ABCD"])
