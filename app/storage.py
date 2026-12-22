"""Encrypted IPFS UnixFS objects with independent primary and mirror blockstores."""

import subprocess
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from .identity import LOCAL


def store_key():
    try:
        return Fernet((LOCAL / "documents.key").read_bytes())
    except (OSError, ValueError):
        raise HTTPException(503, "Restore documents.key")


def ipfs(data=b"", cid=None, *, replica=False, legacy=False):
    if cid is None:
        data = store_key().encrypt(data)
    for node in ["mirror"] if replica else ["primary", "mirror"]:
        try:
            result = subprocess.run(
                ["node", "ipfs.mjs", cid or "", node],
                cwd=LOCAL.parent,
                input=data,
                capture_output=True,
                check=True,
                timeout=30,
            ).stdout
            if cid is None or legacy:
                return result
            return store_key().decrypt(result)
        except (InvalidToken, OSError, subprocess.SubprocessError):
            if cid is None:
                break
    raise HTTPException(503, "IPFS object unavailable or failed authentication")
