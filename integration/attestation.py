"""Local, detached Ed25519 attestations. Never provision a key or accept a trust root over HTTP."""

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

# An independently reviewed distribution supplies SHA-256 fingerprints of DER SubjectPublicKeyInfo.
# No R11 account or final billing authority has been established in the public engineering build.
ACCOUNT_PINS: frozenset[str] = frozenset()
FINAL_PINS: frozenset[str] = frozenset()


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def executable():
    paths = (
        [
            Path("C:/Program Files/OpenSSL-Win64/bin/openssl.exe"),
            Path("C:/Program Files/Git/usr/bin/openssl.exe"),
        ]
        if os.name == "nt"
        else [Path("/usr/bin/openssl")]
    )
    for path in paths:
        if path.is_file():
            return str(path)
    raise ValueError("OpenSSL unavailable")


def verify(packet, purpose, pins):
    """Authenticate only. Application validation, expiry and revocation remain mandatory."""
    if (
        not pins
        or purpose not in {"account", "final"}
        or not isinstance(packet, dict)
        or packet.keys() != {"public", "signature", "claims"}
        or not isinstance(packet["claims"], dict)
        or not isinstance(packet["public"], str)
        or not isinstance(packet["signature"], str)
    ):
        raise ValueError("untrusted")
    public = base64.b64decode(packet["public"], validate=True)
    signature = base64.b64decode(packet["signature"], validate=True)
    payload = canonical([purpose, packet["claims"]])
    if (
        len(payload) > 4096
        or len(signature) != 64
        or len(public) != 44
        or not public.startswith(bytes.fromhex("302a300506032b6570032100"))
        or hashlib.sha256(public).hexdigest() not in pins
    ):
        raise ValueError("untrusted")
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        (cwd / "pub.der").write_bytes(public)
        (cwd / "proof.sig").write_bytes(signature)
        (cwd / "claims").write_bytes(payload)
        try:
            subprocess.run(
                [
                    executable(),
                    "pkeyutl",
                    "-verify",
                    "-pubin",
                    "-keyform",
                    "DER",
                    "-inkey",
                    "pub.der",
                    "-rawin",
                    "-in",
                    "claims",
                    "-sigfile",
                    "proof.sig",
                ],
                cwd=tmp,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3,
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                env={
                    k: v
                    for k, v in os.environ.items()
                    if k.upper() in {"SYSTEMROOT", "WINDIR"}
                },
            )
        except (OSError, subprocess.SubprocessError) as e:
            raise ValueError("invalid attestation") from e
    return json.loads(payload)[1]
