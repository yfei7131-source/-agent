from pathlib import Path

import pytest

from integration.design9 import read
from integration.paste10 import build, verify

data = Path("samples/r10/design")
src = read(Path("samples/r9/design/geometry.json"))
native = read(Path("evidence/r10/native10.json"))
cfg = read(data / "parameters.json")


@pytest.mark.parametrize("side", ["F", "B"])
def test_evidence(side):
    text = (data / f"paste-{side}.svg").read_text("utf8")
    assert text == build(src, read(data / "custom.json"), cfg, side)
    result = verify(text, side, src, cfg, native)
    assert result["custom"] == 58 and result["count"] == {"F": 126, "B": 124}[side]


@pytest.mark.parametrize(
    "change",
    ["mirror", "transform", "hole", "bridge", "missing", "wrong_face", "units"],
)
def test_contamination(change):
    text = (data / "paste-F.svg").read_text("utf8")
    with pytest.raises(ValueError):
        verify(
            {
                "mirror": text.replace("<svg ", "<svg transform='scale(-1,1)' "),
                "transform": text.replace(
                    "<polygon ", "<polygon transform='translate(0,1)' "
                ),
                "hole": text.replace("</svg>", "<path/></svg>"),
                "missing": text.replace("<polygon ", "<title ", 1),
                "units": text.replace("mm", "cm"),
            }.get(change, text),
            "B" if change == "wrong_face" else "F",
            src,
            dict(cfg, bridge_mm=100) if change == "bridge" else cfg,
            native,
        )
