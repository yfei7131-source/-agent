import hashlib
import io
import re
import subprocess
import sys
import zipfile


def check(name, data, *, exe_sha=None):
    # The archive verifier supplies an independently bound EXE digest. No other executable is allowed.
    if name == "Omega-MFG-R15-Full.exe":
        if (
            not exe_sha
            or not data.startswith(b"MZ")
            or hashlib.sha256(data).hexdigest() != exe_sha
        ):
            raise ValueError(name)
        return
    if name.endswith(".exe"):
        raise ValueError(name)
    build_files = {
        "full/Launcher15.cs",
        "full/build15.py",
        "full/runtime15.lock",
        "full/wheels15.lock",
        "full/web15.txt",
    }
    assert name == "full/runtime15.lock" or not re.search(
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
        or name in build_files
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
        "evidence/r13/e2e.png": "e28200d2095635a810558cf0ced1eedb76d2f90471b7eb0e62784112c272d2c0",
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
    # These two immutable R13 fixtures test key scrubbing with the same dummy input.
    old = {
        "tests/r13/test_access13.py": "41e6bf17ce769fbcfecd2ccd906e96d7b8a42e675010c8e4479239ae7d8edad3",
        "tests/r13/test_integration13.py": "939c91b0f4026684c5c8241ad525eb8715ef16536c2ad49ef89ea2bac0ca0f96",
    }
    if name in old and hashlib.sha256(data).hexdigest() == old[name]:
        s = re.sub(r'^KEY = "sk-[A-Za-z0-9_-]{24}"$', 'KEY = "<mock>"', s, flags=re.M)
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
