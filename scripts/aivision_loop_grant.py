"""Preview and consume one operator-approved, AI Vision comparison or health check.

The caller fixes the private directory. An operator supplies the approval there
after reviewing the preview. A spent nonce remains consumed even on failure.
"""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import time

_LIMIT = 8192
HELPER_SHA = "8067da413ed8eb0837696bfd69359758a654c9dbf247c93612db4750cb33be7a"
# Docker Desktop OCI descriptor verified against the v0.6.1 ARM64 config.
IMAGE = "sha256:abadf7a940782f2a7163598c08e2e7af4d74eb05c44fd4acbe1603fc784cf474"


def _require(condition):
    if not condition:
        raise ValueError("invalid or expired comparison approval")


def _request(case, mode, nonce, issued, expires, scope):
    _require(type(nonce) is str and re.fullmatch("[0-9a-f]{32}", nonce))
    _require(type(issued) is int and type(expires) is int and 0 < expires - issued <= 3600)
    return {
        "version": 3,
        "nonce": nonce,
        "issued_at": issued,
        "expires_at": expires,
        "case": case,
        "collection_mode": mode,
        "scope": scope,
        "target": {
            "name": "dra-contrast-" + nonce,
            "version": "v0.6.1",
            "architecture": "arm64",
            "endpoint": "http://127.0.0.1:25174",
            "image": IMAGE,
            "network": "single internal network",
            "published_ports": [],
            "transport": {
                "listener": "temporary exclusive loopback",
                "command": "docker exec -i",
                "runtime": "official image Python standard library",
                "destination": "127.0.0.1:5174",
                "extra_containers": 0,
                "extra_networks": 0,
            },
            "volume": "dedicated",
            "account": "temporary for comparison only",
        },
        "cleanup": [
            "close loopback connection and subprocesses", "container", "volume",
            "network", "temporary workspace", "confirm 127.0.0.1:25174 is available",
        ],
    }


def _canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def _digest(request):
    return hashlib.sha256(_canonical(request)).hexdigest()


def _comparison(case, mode, nonce, issued):
    _require(type(case) is str and case in ("duplicate", "progressing"))
    _require(type(mode) is str and mode in ("privacy", "targeted-tool-io"))
    _require(type(issued) is int)
    request = _request(case, mode, nonce, issued, issued + 3600, {
        "tool": "internet_search",
        "queries": ["sample-a"] * 3 if case == "duplicate" else [
            "sample-a", "sample-b", "sample-c",
        ],
        "result": "one match",
        "exported_io": [] if mode == "privacy" else ["query", "result_summary"],
        "diagnoser": "builtin common/stuck_loop",
        "judge": False,
    })
    request["native_detail"] = {
        "query": "agent_product=langfuse&agent_uuid={agent_uuid}&detail=1",
        "helper_sha256": HELPER_SHA,
        "filter_sha256": hashlib.sha256(Path(__file__).with_name("aivision_loop_link.py").read_bytes()).hexdigest(),
    }
    return request


def health_plan(nonce: str, issued_at: int, expires_at: int) -> dict:
    """Describe one unauthenticated local GET / without starting any services."""
    request = _request("health", "none", nonce, issued_at, expires_at, {
        "method": "GET", "path": "/", "count": 1, "account": False, "keys": False,
        "login": False, "graph": False, "trace": False, "job": False, "judge": False,
        "external_requests": False,
    })
    return {"request": request, "sha256": _digest(request)}


def plan(case: str, mode: str) -> dict:
    """Return a preview only. No approval or execution state is created."""
    request = _comparison(case, mode, secrets.token_hex(16), int(time.time()))
    return {"request": request, "sha256": _digest(request)}


def _unique(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _read(directory_fd, nonce, digest):
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(nonce + ".json", flags, dir_fd=directory_fd)
    with os.fdopen(fd, "rb") as source:
        info = os.fstat(fd)
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        _require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600)
        _require(0 < info.st_size <= _LIMIT)
        data = source.read(_LIMIT + 1)
        _require(len(data) == info.st_size)
    try:
        approval = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
        _require(type(approval) is dict and approval.keys() == {"request", "approved"})
        request = approval["request"]
        _require(approval["approved"] is True and type(request) is dict)
        issued = request.get("issued_at")
        if request.get("case") == "health":
            expected = health_plan(nonce, issued, request.get("expires_at"))["request"]
        else:
            expected = _comparison(request.get("case"), request.get("collection_mode"), nonce, issued)
        _require(issued <= int(time.time()) < expected["expires_at"])
        # JSON comparison distinguishes booleans, integers and floats.
        _require(_canonical(request) == _canonical(expected) and _digest(expected) == digest)
    except (ValueError, RecursionError):
        raise ValueError("invalid or expired comparison approval") from None
    return expected


def _check_revocation(directory_fd, nonce):
    # A dangling symlink is still a revocation marker.
    try:
        os.stat(nonce + ".revoked", dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        return
    raise ValueError("revoked approval")


@contextmanager
def consume(directory: Path, nonce: str, digest: str):
    """Hold the directory lock through execution and cleanup. Never refund a nonce."""
    _require(type(nonce) is str and re.fullmatch("[0-9a-f]{32}", nonce))
    _require(type(digest) is str and re.fullmatch("[0-9a-f]{64}", digest))
    directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory_fd)
        _require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700)
        fcntl.flock(directory_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _check_revocation(directory_fd, nonce)
        request = _read(directory_fd, nonce, digest)
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        spent = os.open(nonce + ".spent", flags, 0o600, dir_fd=directory_fd)
        with os.fdopen(spent, "wb") as marker:
            marker.write(digest.encode("ascii"))
            marker.flush()
            os.fsync(spent)
        os.fsync(directory_fd)
        _check_revocation(directory_fd, nonce)
        _require(request["issued_at"] <= int(time.time()) < request["expires_at"])
        yield request
    finally:
        os.close(directory_fd)
