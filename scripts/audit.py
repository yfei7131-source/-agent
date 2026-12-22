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
