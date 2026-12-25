"""R12 machine policy. The HTTP service has no policy management endpoint."""

import argparse
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path

from integration.attestation import canonical, unique

ROUND = "MFG-V02-R12"


def location() -> Path:
    if os.name != "nt":
        return Path("/etc/omega-mfg-r12.json")
    import ctypes

    # CSIDL_PROGRAM_FILES, resolved by the OS, never by an environment variable.
    root = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x26, None, 0, root):
        raise ValueError("machine policy")
    return Path(root.value) / "omega-mfg-r12.json"


def validate(policy):
    if not (
        isinstance(policy, dict)
        and policy.keys()
        == {
            "round",
            "enabled",
            "account",
            "final",
            "installation",
            "issued",
            "expires",
            "generation",
        }
        and policy["round"] == ROUND
        and type(policy["enabled"]) is bool
        and all(
            isinstance(policy[k], str) and re.fullmatch("[0-9a-f]{64}", policy[k])
            for k in ("account", "final", "installation", "generation")
        )
        and policy["account"] != policy["final"]
        and type(policy["issued"]) is int
        and type(policy["expires"]) is int
        and 0 < policy["expires"] - policy["issued"] <= 86400
    ):
        raise ValueError("malformed policy")
    return policy


def read(path=None, *, active=True):
    p = location() if path is None else path
    if (
        not p.is_file()
        or p.is_symlink()
        or p.is_junction()
        or p.resolve() != p.absolute()
    ):
        raise ValueError("missing policy")
    st = p.stat()
    if (
        st.st_size > 2048
        or st.st_nlink != 1
        or (path is None and os.name != "nt" and (st.st_uid != 0 or st.st_mode & 0o022))
    ):
        raise ValueError("unprotected policy")
    policy = validate(json.loads(p.read_bytes(), object_pairs_hook=unique))
    if active and (
        not policy["enabled"] or not policy["issued"] <= time.time() < policy["expires"]
    ):
        raise ValueError("policy inactive")
    return policy


def pins(purpose):
    try:
        return frozenset([read()[purpose]])
    except (OSError, ValueError, TypeError):
        return frozenset()


def install(path, account, final, expires):
    old = read(path, active=False) if path.exists() else None
    new = validate(
        {
            "round": ROUND,
            "enabled": True,
            "account": account,
            "final": final,
            "issued": int(time.time()),
            "expires": expires,
            "generation": secrets.token_hex(32),
            "installation": old["installation"] if old else secrets.token_hex(32),
        }
    )
    save(path, new)


def save(path, policy):
    tmp = path.with_name(path.name + "." + secrets.token_hex(12))
    with tmp.open("xb") as f:
        f.write(canonical(validate(policy)))
        f.flush()
        os.fsync(f.fileno())
    if os.name != "nt":
        os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def revoke(path):
    save(path, {**read(path, active=False), "enabled": False})


def key_digest(path, expected):
    if not path.is_file() or path.stat().st_size != 44:
        raise ValueError("expected Ed25519 DER public key")
    data = path.read_bytes()
    if (
        not data.startswith(bytes.fromhex("302a300506032b6570032100"))
        or hashlib.sha256(data).hexdigest() != expected
    ):
        raise ValueError("independent fingerprint mismatch")
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True, dest="action")
    actions.add_parser("revoke")
    actions.add_parser("status")
    setup = actions.add_parser("install")
    for role in ("account", "final"):
        setup.add_argument("--" + role, required=True, type=Path)
        setup.add_argument("--" + role + "-sha256", required=True)
    setup.add_argument("--expires", required=True, type=int)
    args = parser.parse_args()
    if args.action == "status":
        print(read(active=False))
        return
    if os.name == "nt":
        import ctypes

        admin = ctypes.windll.shell32.IsUserAnAdmin()
    else:
        admin = os.geteuid() == 0
    if not admin:
        parser.error("independent machine administrator required")
    path = location()
    if args.action == "install":
        install(
            path,
            key_digest(args.account, args.account_sha256),
            key_digest(args.final, args.final_sha256),
            args.expires,
        )
    else:
        revoke(path)
    print(read(active=False))


if __name__ == "__main__":
    main()
