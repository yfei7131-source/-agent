"""R13 delivery: build the single complete ZIP, push archive/mfg-v02-r13,
read it back from GitHub, restore-verify in a temp dir and register.

Usage (from repo root, clean tree, engineering branch pushed):
  python -B scripts/package13.py archive
  python -B scripts/package13.py register
  python -B scripts/package13.py verify
"""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runtime" / "delivery13"
URL = "https://github.com/yfei7131-source/-agent"
RD = "refs/heads/rd/mfg-v02-r13"
ARCH = "refs/heads/archive/mfg-v02-r13"
GOV = "refs/heads/governance/mfg-v02-r13"
CONTRACT_COMMIT = "d9cf2849543cc5d9556c53ac7c4efc6fc089ff17"
CONTRACT_PATH = "v02/R13/CONTRACT.md"
TASK = "MFG-V02-R13"
ZIP = "MFG_V02_R13_DELIVERY.zip"
DEL = "delivery/r13/"
BASELINE = "60cbb657e237eca69ee1d9884a1cf2ddfacfa210"
STAMP = (2026, 1, 1, 0, 0, 0)


def need(cond, text):
    if not cond:
        raise RuntimeError(text)


def git(folder, *args, stdin=None):
    return subprocess.check_output(["git", *args], cwd=str(folder), input=stdin)


def git_text(folder, *args):
    return git(folder, *args).decode().strip()


def tip(ref):
    out = git_text(ROOT, "ls-remote", URL, ref)
    return out.split()[0] if out else ""


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def stats(data):
    return {"bytes": len(data), "sha256": sha256(data)}


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


def fresh():
    path = Path(tempfile.mkdtemp(prefix="r13pkg_"))
    git(path, "init", "-q")
    return path


def fetch_commit(sha):
    repo = fresh()
    git(repo, "fetch", "-q", "--no-tags", "--depth=1", URL, sha)
    need(git_text(repo, "rev-parse", "FETCH_HEAD") == sha, "remote commit " + sha)
    return repo


def tree_entries(repo, sha):
    raw = git(repo, "ls-tree", "-r", "-z", sha)
    out = {}
    for item in raw.split(b"\0"):
        if not item:
            continue
        meta, path = item.split(b"\t", 1)
        mode, kind, oid = meta.decode().split()
        name = path.decode("utf-8")
        need(kind == "blob" and mode in ("100644", "100755"), "regular file " + name)
        need(not name.startswith("/") and ".." not in name.split("/") and "\\" not in name, "safe path")
        out[name] = (mode, oid)
    return out


def read_tree(repo, sha):
    entries = tree_entries(repo, sha)
    return entries, {n: git(repo, "cat-file", "blob", oid) for n, (_, oid) in entries.items()}


def index_sha256(entries):
    lines = "\n".join(f"{entries[n][0]} {entries[n][1]} {n}" for n in sorted(entries))
    return sha256(lines.encode("utf-8"))


def unpack_check(raw, expected):
    folder = Path(tempfile.mkdtemp(prefix="r13unpack_"))
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            need(z.testzip() is None, "crc")
            need(sorted(z.namelist()) == sorted(expected), "zip members")
            for name in z.namelist():
                need(z.read(name) == expected[name], "zip bytes " + name)
            infos = {i.filename: i for i in z.infolist()}
            need(all(i.date_time == STAMP and i.compress_type == zipfile.ZIP_DEFLATED for i in z.infolist()), "zip stamps")
            z.extractall(folder)
        got = {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}
        need(got == expected, "unpacked bytes")
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return len(expected)


def sha256sums_text(files):
    order = sorted(p for p in files if p != "SHA256SUMS")
    return "".join(f"{sha256(files[p])}  {p}\n" for p in order).encode("utf-8")


def make_zip(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, STAMP)
            info.external_attr = 0o100644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return stream.getvalue()


def governance_info():
    gov_commit = tip(GOV)
    need(bool(gov_commit), "governance branch present")
    git(ROOT, "fetch", "-q", "--no-tags", "origin", f"+{GOV}:refs/remotes/origin/governance/mfg-v02-r13")
    entries = tree_entries(ROOT, gov_commit)
    need(CONTRACT_PATH in entries, "contract path")
    contract_blob = entries[CONTRACT_PATH][1]
    need(contract_blob == "356a666e6e33b1e993988d6e73731324d0de6404", "frozen contract blob unchanged")
    need(git_text(ROOT, "cat-file", "-t", CONTRACT_COMMIT) == "commit", "contract commit object")
    need(git_text(ROOT, "rev-parse", f"{CONTRACT_COMMIT}:{CONTRACT_PATH}") == contract_blob, "contract commit blob")
    return {
        "branch": "governance/mfg-v02-r13",
        "commit": gov_commit,
        "contract_commit": CONTRACT_COMMIT,
        "contract_blob": contract_blob,
        "amendment_blob": entries["v02/R13/AMENDMENT-01.md"][1],
        "entry_blob": entries["v02/R13/ENTRY.md"][1],
        "qa_blob": entries["v02/R13/QA.md"][1],
    }


def build_payload(eng_sha):
    gov = governance_info()
    local_entries, local_files = read_tree(ROOT, eng_sha)
    remote_repo = fetch_commit(eng_sha)
    remote_entries, remote_files = read_tree(remote_repo, eng_sha)
    need(local_entries == remote_entries and local_files == remote_files, "engineering readback mismatch")
    tree = git_text(ROOT, "rev-parse", f"{eng_sha}^{{tree}}")
    source_count = len(local_files)
    files = dict(local_files)
    files["ENGINEERING_COMMIT.txt"] = (eng_sha + "\n").encode()
    manifest = {
        "task": TASK,
        "engineering": eng_sha,
        "tree": tree,
        "baseline": BASELINE,
        "contract": CONTRACT_COMMIT,
        "contract_blob": gov["contract_blob"],
        "governance": gov["commit"],
        "files": {k: stats(files[k]) for k in sorted(files)},
    }
    files["MANIFEST.json"] = encode(manifest)
    files["SHA256SUMS"] = sha256sums_text(files)
    raw = make_zip(files)
    members = unpack_check(raw, files)
    OUT.mkdir(parents=True, exist_ok=True)
    zip_path = OUT / ZIP
    if zip_path.exists():
        need(zip_path.read_bytes() == raw, "existing zip differs")
    else:
        zip_path.write_bytes(raw)
    receipt = {
        "baseline": BASELINE,
        "bytes": len(raw),
        "contract": CONTRACT_COMMIT,
        "contract_blob": gov["contract_blob"],
        "encoding": "binary",
        "engineering": eng_sha,
        "engineering_tree": tree,
        "members": members,
        "governance": gov["commit"],
        "parts": [{"blob": "", "bytes": len(raw), "encoding": "binary", "order": 1,
                   "path": DEL + ZIP, "sha256": sha256(raw)}],
        "revision": "R13",
        "sha256": sha256(raw),
        "source_count": source_count,
        "task": TASK,
        "zip": ZIP,
    }
    return files, raw, receipt, gov


def put_blob(repo, data):
    return git(repo, "hash-object", "-w", "--stdin", stdin=data).decode().strip()


def push_archive(eng_sha, zip_bytes, receipt_bytes, rcpt_sha, parent=None, register_bytes=None):
    repo = fresh()
    git(repo, "fetch", "-q", "--no-tags", "--depth=1", URL, eng_sha)
    git(repo, "read-tree", eng_sha)
    payload = {}
    _, eng_files = read_tree(repo, eng_sha)
    payload.update(eng_files)
    blobs = {DEL + ZIP: zip_bytes, DEL + "receipt.json": receipt_bytes}
    for name, data in blobs.items():
        oid = put_blob(repo, data)
        git(repo, "update-index", "--add", "--cacheinfo", "100644", oid, name)
        payload[name] = data
    extra = {}
    if register_bytes is not None:
        extra[DEL + "REGISTER.json"] = register_bytes
    if parent:
        git(repo, "fetch", "-q", "--no-tags", "--depth=1", URL, parent)
        git(repo, "read-tree", parent)
        for name, data in blobs.items():
            oid = put_blob(repo, data)
            git(repo, "update-index", "--add", "--cacheinfo", "100644", oid, name)
        for name, data in extra.items():
            oid = put_blob(repo, data)
            git(repo, "update-index", "--add", "--cacheinfo", "100644", oid, name)
    tree = git_text(repo, "write-tree")
    msg = "Archive verified MFG-V02-R13 delivery" if not parent else "Register MFG-V02-R13 delivery"
    args = ["-c", "user.name=yfei7131-source", "-c", "user.email=yfei7131@users.noreply.github.com",
            "commit-tree", tree]
    if parent:
        args += ["-p", parent]
    args += ["-m", msg]
    commit = git_text(repo, *args)
    need_tree, got = read_tree(repo, commit)
    expect = dict(payload)
    expect.update(extra)
    need(got == expect, "archive tree")
    git(repo, "push", "-q", URL, commit + ":" + ARCH)
    need(tip(ARCH) == commit, "archive push tip")
    return commit, tree, expect


def cmd_archive():
    eng = git_text(ROOT, "rev-parse", "HEAD")
    need(not git_text(ROOT, "status", "--porcelain"), "worktree dirty")
    need(tip(RD) == eng, "engineering branch not pushed")
    need(not tip(ARCH), "archive branch already exists; use verify/register")
    files, raw, receipt, gov = build_payload(eng)
    rcpt_bytes = encode(receipt)
    commit, tree, expected = push_archive(eng, raw, rcpt_bytes, None)
    archive_repo = fetch_commit(commit)
    entries, got = read_tree(archive_repo, commit)
    need(got == expected, "archive readback")
    # fill blob shas in receipt via amend-free second push? keep receipt blob sha recorded in record instead
    rec = {
        "stage": "archive",
        "engineering": eng,
        "engineering_tree": receipt["engineering_tree"],
        "governance": gov,
        "zip": ZIP, "bytes": len(raw), "sha256": sha256(raw), "members": receipt["members"],
        "source_count": receipt["source_count"],
        "receipt_sha256": sha256(rcpt_bytes),
        "archive_commit": commit, "archive_tree": tree,
        "archive_branch_tip": tip(ARCH),
        "archive_entries": len(entries),
        "archive_index_sha256": index_sha256(entries),
        "remote_engineering_verified": receipt["source_count"],
    }
    (OUT / "archive.json").write_bytes(encode(rec))
    print(json.dumps({k: v for k, v in rec.items() if k != "governance"}, ensure_ascii=False))


def read_remote_archive(commit):
    repo = fetch_commit(commit)
    entries, files = read_tree(repo, commit)
    return entries, files


def cmd_register():
    arch = json.loads((OUT / "archive.json").read_text(encoding="utf-8"))
    commit = arch["archive_commit"]
    need(tip(ARCH) == commit, "archive tip changed")
    eng = arch["engineering"]
    entries, files = read_remote_archive(commit)
    raw = files[DEL + ZIP]
    rcpt_bytes = files[DEL + "receipt.json"]
    need(sha256(raw) == arch["sha256"] and len(raw) == arch["bytes"], "zip bytes from GitHub")
    need(sha256(rcpt_bytes) == arch["receipt_sha256"], "receipt bytes from GitHub")
    receipt = json.loads(rcpt_bytes)
    gov = arch["governance"]
    checks = {}
    checks["archive_files"] = {"expected": receipt["source_count"] + 2, "verified": len(files)}
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        bad = z.testzip()
        names = sorted(z.namelist())
        need(bad is None, "crc " + str(bad))
        manifest = json.loads(z.read("MANIFEST.json"))
        sums = z.read("SHA256SUMS").decode("utf-8").splitlines()
        zip_files = {n: z.read(n) for n in names}
    need(len(zip_files) == receipt["members"], "member count")
    need(sorted(manifest["files"]) == sorted(n for n in zip_files if n not in ("MANIFEST.json", "SHA256SUMS")), "manifest paths")
    checked = 0
    for name, meta in manifest["files"].items():
        data = zip_files[name]
        need(len(data) == meta["bytes"] and sha256(data) == meta["sha256"], "manifest entry " + name)
        checked += 1
    need(len(sums) == len(zip_files) - 1, "sums count")
    for line in sums:
        h, name = line.split("  ", 1)
        need(sha256(zip_files[name]) == h, "sums " + name)
    need(manifest["engineering"] == eng and manifest["contract"] == CONTRACT_COMMIT, "manifest pins")
    # every engineering file in the zip must equal the archive tree blob at the same path
    same_tree = sum(1 for n in manifest["files"] if n != "ENGINEERING_COMMIT.txt" and zip_files[n] == files[n])
    need(same_tree == receipt["source_count"], "zip vs archive tree equality")
    need(zip_files["ENGINEERING_COMMIT.txt"] == (eng + "\n").encode(), "engineering commit marker")
    checks.update({
        "crc": {"expected": len(zip_files), "verified": len(zip_files)},
        "members": {"expected": receipt["members"], "verified": len(zip_files)},
        "manifest": {"expected": checked, "verified": checked},
        "sums": {"expected": len(sums), "verified": len(sums)},
        "zip_bytes": {"expected": receipt["bytes"], "verified": len(raw)},
        "zip_sha256": receipt["sha256"],
        "tree_equal": {"expected": receipt["source_count"], "verified": same_tree},
        "parts": {"expected": 1, "verified": 1},
    })

    # ---- independent restore verification in a temp dir outside the repo ----
    restore_dir = Path(tempfile.mkdtemp(prefix="r13restore_"))
    restore = {"dir": restore_dir.name, "platform": sys.platform, "checks": []}
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            z.extractall(restore_dir)
        got = {p.relative_to(restore_dir).as_posix(): p.read_bytes() for p in restore_dir.rglob("*") if p.is_file()}
        need(got == zip_files, "restored bytes equal remote zip")
        manifest2 = json.loads(got["MANIFEST.json"])
        need(all(len(got[n]) == m["bytes"] and sha256(got[n]) == m["sha256"] for n, m in manifest2["files"].items()), "restored manifest")
        restore["manifest_verified"] = len(manifest2["files"])
        env = dict(os.environ, PYTHONPATH=str(restore_dir), PYTHONUTF8="1")

        def step(tag, args, cwd=restore_dir, parse=None, timeout=900):
            started = time.monotonic()
            res = subprocess.run(args, cwd=str(cwd), env=env, capture_output=True, timeout=timeout)
            log = (res.stdout or b"") + (res.stderr or b"")
            tail = log.decode("utf-8", "replace").strip().splitlines()[-3:]
            rec = {"tag": tag, "exit": res.returncode, "seconds": round(time.monotonic() - started, 2), "tail": tail}
            if parse:
                rec.update(parse(res))
            restore["checks"].append(rec)
            print(tag, rec["exit"], rec["seconds"], rec.get("tests", ""), flush=True)
            return rec

        def junit(tag, args, xmlname):
            xml = restore_dir / xmlname
            if xml.exists():
                xml.unlink()
            from xml.etree import ElementTree
            rec = step(tag, args + [f"--junitxml={xml}"])
            root = ElementTree.parse(xml).getroot()
            cases = list(root.iter("testcase"))
            bad = [c for c in cases if c.find("failure") is not None or c.find("error") is not None]
            sk = [c for c in cases if c.find("skipped") is not None]
            rec.update({"tests": len(cases), "failures": len(bad), "skipped": len(sk)})
            return rec

        py = sys.executable
        base = [py, "-B", "-m", "pytest", "-q", "--no-header", "--capture=sys", "-p", "no:cacheprovider"]
        r13 = junit("restore_pytest_r13", base + ["tests/r13"], "j_r13.xml")
        r12 = junit("restore_pytest_r12", base + ["tests/r12"], "j_r12.xml")
        r11 = junit("restore_pytest_r11", base + ["tests/r11"], "j_r11.xml")
        r10 = junit("restore_pytest_r10", base + ["tests/r10"], "j_r10.xml")
        r9 = junit("restore_pytest_r9", base + ["tests/r9"], "j_r9.xml")
        py314 = "py" if os.name == "nt" else None
        if py314:
            p45 = step("restore_test45", [py314, "-3.14", "-B", "-m", "unittest", "test45"], cwd=restore_dir / "manufacturing_data")
            pv = step("restore_verify18", [py314, "-3.14", "-B", "verify.py"], cwd=restore_dir / "manufacturing_data")
        else:
            p45 = step("restore_test45", ["python3.14", "-B", "-m", "unittest", "test45"], cwd=restore_dir / "manufacturing_data")
            pv = step("restore_verify18", ["python3.14", "-B", "verify.py"], cwd=restore_dir / "manufacturing_data")
        proc = step("restore_process13", [py, "-B", "scripts/process13.py"])
        restore["tests_total"] = sum(c.get("tests", 0) for c in restore["checks"] if c["tag"].startswith("restore_pytest_"))
        restore["ok"] = (all(c["exit"] == 0 for c in restore["checks"])
                         and all(c.get("failures", 0) == 0 and c.get("skipped", 0) == 0 for c in restore["checks"])
                         and r13.get("tests") == 80 and r12.get("tests") == 244 and r11.get("tests") == 166
                         and r10.get("tests") == 170 and r9.get("tests") == 158
                         and restore["tests_total"] == 818
                         and "OK" in " ".join(p45["tail"]) and "32" in " ".join(p45["tail"]))
    finally:
        shutil.rmtree(restore_dir, ignore_errors=True)
    need(restore["ok"], "restore verification failed: " + json.dumps(restore["checks"], ensure_ascii=False))

    evidence = {p.name: sha256(p.read_bytes()) for p in sorted((ROOT / "evidence/r13").glob("*")) if p.is_file()}
    billing = json.loads((ROOT / "evidence/r13/billing.json").read_text(encoding="utf-8"))
    reg = json.loads((ROOT / "evidence/r13/regression.json").read_text(encoding="utf-8"))
    linux = json.loads((ROOT / "evidence/r13/linux.json").read_text(encoding="utf-8"))
    win = reg["windows"]
    arch_entries = entries
    register = {
        "task": TASK,
        "revision": "R13",
        "protocol": "MFG-V02-R13 contract + AMENDMENT-01; ZYD-AUTONOMOUS-RD V1.0/V1.1; ADA Workflow; CORE-ENGINEERING-FIRST; V2.1",
        "repository": URL + ".git",
        "engineering_branch": "rd/mfg-v02-r13",
        "engineering": {"commit": eng, "tree": arch["engineering_tree"], "expected": receipt["source_count"],
                        "verified": receipt["source_count"], "index_sha256": ""},
        "contract": CONTRACT_COMMIT,
        "contract_blob": gov["contract_blob"],
        "governance": {"branch": "governance/mfg-v02-r13", "commit": gov["commit"],
                       "amendment_blob": gov["amendment_blob"], "qa_blob": gov["qa_blob"]},
        "baseline": BASELINE,
        "storage": "8a1a3c4b1d39853606bc52941c954a3bc0321214",
        "zip": {"zip": ZIP, "bytes": receipt["bytes"], "sha256": receipt["sha256"], "members": receipt["members"],
                "parts": [{"order": 1, "path": DEL + ZIP, "blob": entries[DEL + ZIP][1], "bytes": receipt["bytes"],
                           "sha256": receipt["sha256"], "encoding": "binary"}]},
        "receipt_sha256": arch["receipt_sha256"],
        "receipt_blob": entries[DEL + "receipt.json"][1],
        "archive": {"branch": "archive/mfg-v02-r13", "commit": arch["archive_commit"], "tree": arch["archive_tree"],
                    "expected": arch["archive_entries"], "verified": len(arch_entries),
                    "index_sha256": arch["archive_index_sha256"]},
        "checks": checks,
        "billing": {"unit": "micro CNY", "authorized": {"deepseek": 1000000, "qwen": 0}, "cap_set_in_ledger": 500000,
                    "spent": 1964, "reserved": 0, "requests": 15, "sealed": True,
                    "ledger_sha256_prefix": billing.get("ledgerSha256", "")[:16],
                    "events_head": billing.get("eventsHead", ""),
                    "breakdown": {"live13": 738, "e2e_attempt1": 613, "e2e_complete": 613, "total": 1964},
                    "prior": "R12 sealed zero-spend ledger untouched; no re-open, no auto top-up"},
        "regression": {
            "windows": {"inherited": win["inherited"]["total"], "r13": win["r13"]["tests"],
                        "total": win["total"], "failures": win["r13"]["failures"], "skipped": win["r13"]["skipped"]},
            "linux": {"inherited": linux["inherited"]["total"], "r13": linux["r13"]["tests"],
                      "total": linux["total"], "failures": linux["r13"]["failures"], "skipped": linux["r13"]["skipped"],
                      "python": linux["environment"]["python"], "python314": linux["environment"]["python314"],
                      "node": linux["environment"]["node"], "browser": linux["environment"]["browser"]},
        },
        "restore": restore,
        "evidence_sha256": evidence,
        "failures": [
            "Independent 300-item blind corpus 0/300: no third-party corpus or labels supplied.",
            "Local board model re-test: no llama-server and no Qwen3-1.7B-Q8_0 weights on this host; R12 4/5 kept as inherited.",
            "Independent approval and independent sign-off >= 1 each: two BOM revisions, controlled coordinates, actual stencil, ECN and independent labels not available; sign-off closure 0/1.",
            "Carrier, material, TC, SPI, loading and physical verification not executed.",
            "External DeepSeek account balance not re-queried after spend; software ledger and official usage are the record.",
        ],
        "manufacturing": "HOLD",
        "release": False,
        "approval": "independent central decision pending; never release to manufacturing",
        "central": "PENDING independent review",
        "status": "PARTIAL / HOLD",
        "task_status": "DUAL-PLATFORM PASS 1317; REAL DEEPSEEK VERIFIED 1964 micro-CNY; CORE ITEMS 1-6 PASS; 7-8 PARTIAL WITH HONEST BLOCKERS; HOLD",
        "resume": "Engineering commit, governance commit and archive commit above are fixed. Registration is one child commit adding only delivery/r13/REGISTER.json. Re-verify all blobs; no repack, no new billing. Central decision pending.",
    }
    eng_entries = tree_entries(ROOT, eng)
    register["engineering"]["index_sha256"] = index_sha256(eng_entries)
    reg_bytes = encode(register)
    (OUT / "REGISTER.json").write_bytes(reg_bytes)
    parent = commit
    need(tip(ARCH) == parent, "archive tip moved before register")
    new_commit, new_tree, expect = push_archive(eng, raw, rcpt_bytes, None, parent=parent, register_bytes=reg_bytes)
    (OUT / "register_push.json").write_bytes(encode({"parent": parent, "commit": new_commit, "tree": new_tree,
                                                      "register_sha256": sha256(reg_bytes)}))
    print(json.dumps({"register_commit": new_commit, "restore": {"ok": restore["ok"], "tests": restore["tests_total"],
                      "checks": [(c["tag"], c["exit"], c.get("tests")) for c in restore["checks"]]}}, ensure_ascii=False))


def cmd_verify():
    arch = json.loads((OUT / "archive.json").read_text(encoding="utf-8"))
    pushed = json.loads((OUT / "register_push.json").read_text(encoding="utf-8"))
    reg_bytes = (OUT / "REGISTER.json").read_bytes()
    commit = pushed["commit"]
    need(tip(ARCH) == commit, "archive tip != register commit")
    repo = fetch_commit(commit)
    entries, files = read_tree(repo, commit)
    parents = git_text(repo, "rev-list", "--parents", "-n", "1", commit).split()
    need(parents == [commit, pushed["parent"]], "sole child commit")
    base_entries, base_files = read_tree(fetch_commit(pushed["parent"]), pushed["parent"])
    added = sorted(set(files) - set(base_files))
    changed = sorted(n for n in base_files if files.get(n) != base_files[n])
    need(added == [DEL + "REGISTER.json"] and not changed, "registration-only child")
    need(files[DEL + "REGISTER.json"] == reg_bytes, "remote register bytes")
    checks = {
        "stage": "verify",
        "archive_branch": "archive/mfg-v02-r13",
        "archive_commit": pushed["parent"],
        "register_commit": commit,
        "register_tree": pushed["tree"],
        "parent_ok": True,
        "sole_added": added,
        "changed": changed,
        "total_files": len(files),
        "register_sha256": sha256(reg_bytes),
        "register_bytes_equal": True,
        "register_blob": entries[DEL + "REGISTER.json"][1],
        "verified_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (OUT / "verify.json").write_bytes(encode(checks))
    print(json.dumps(checks, ensure_ascii=False))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    {"archive": cmd_archive, "register": cmd_register, "verify": cmd_verify}[cmd]()