import hashlib
import io
import re
import subprocess
import sys
import zipfile


def check(name, data):
    assert not re.search(
        r"(^|/)(?:\.env(?!\.example$)|node_modules|\.venv|uploads|runtime|__pycache__|\.git/|dist/)|\.(zip|pem|db|sqlite|log|pyc)$",
        name,
        re.IGNORECASE,
    ), name
    assert (
        name.startswith(
            (
                "manufacturing_data/",
                "integration/",
                "samples/",
                "scripts/",
                "tests/",
                "web/",
                "mfg/",
                "evidence/",
                "docs/",
            )
        )
        or "/" not in name
    ), name
    if name.endswith((".xlsx", ".docx")):
        assert name.startswith("samples/")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            assert all(
                p.endswith((".xml", ".rels", "thumbnail.jpeg")) for p in z.namelist()
            ), name
            data = b"\n".join(
                z.read(p) for p in z.namelist() if not p.endswith(".jpeg")
            )
    # Only six reviewed, byte-pinned synthetic captures. Never trust a suffix alone.
    captures = {
        "samples/r9/vision/drawing-positive.png": "0c933675832405ef25ed6d3fd52bdd3446fa524dee2686ba25fbb82916e46528",
        "samples/r9/vision/drawing-negative.png": "d5928e945134ef14a96c3f8f8bbf94b811675782bda69f7dc99a66d7175e7c7c",
        "samples/r9/vision/pcb-positive.png": "927676e277b29c099436ac66e3b680033555d34f3964958009d2a83eed133848",
        "samples/r9/vision/pcb-negative.png": "5a8f3a9f4176da2662a8f098d152bb85c9205ed5ccc6786e92c05d2c72621302",
        "samples/r9/vision/pdf-positive.pdf": "25f739ce04dd72230e49879dd7941c74be16a2198ef22877d7df69e690186012",
        "samples/r9/vision/pdf-negative.pdf": "831ac1710e1ef31633be2ebf7b25cd797064f916923bec19d098651bde543402",
    }
    if name in captures:
        if hashlib.sha256(data).hexdigest() != captures[name]:
            raise ValueError(name)
        s = data.decode("latin1")
    else:
        s = data.decode("utf8")
    if re.search(
        r"gh[pousr]_[a-zA-Z0-9]{24}|github_pat_\w{25}|sk-[A-Za-z0-9_-]{24}|-----BEGIN \w+ PRIVATE KEY|(?i:[a-z]:[\\/]Users[\\/]|MFG_API_KEY=[^\s#]{6})",
        s,
    ):
        raise ValueError(name)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        with zipfile.ZipFile(sys.argv[1]) as z:
            for n in z.namelist():
                check(n, z.read(n))
            print("ZIP scanned", len(z.namelist()))
    else:
        files = (
            subprocess.check_output(
                ["git", "diff", "--cached", "--diff-filter=ACMR", "--name-only", "-z"]
            )
            .decode()
            .split("\0")[:-1]
        )
        for path in files:
            b = subprocess.check_output(["git", "show", ":" + path])
            check(path, b)
        print("stage scanned", len(files))
