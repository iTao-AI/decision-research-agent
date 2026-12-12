"""Temporary synthetic approvals only. No service, collection or real grants."""

import hashlib
import json
import os

import pytest

from scripts import aivision_loop_grant as grants


def digest(request):
    return hashlib.sha256(json.dumps(
        request, sort_keys=True, separators=(",", ":")
    ).encode()).hexdigest()


@pytest.fixture
def directory(tmp_path, monkeypatch):
    monkeypatch.setattr(grants.time, "time", lambda: 1700000000)
    tmp_path.chmod(0o700)
    return tmp_path


def sample(directory, case="duplicate", mode="privacy"):
    preview = grants.plan(case, mode)
    request = preview["request"]
    path = directory / (request["nonce"] + ".json")
    path.write_text(json.dumps({"request": request, "approved": True}))
    path.chmod(0o600)
    return path, request, (directory, request["nonce"], preview["sha256"])


@pytest.mark.parametrize("case,queries", [
    ("duplicate", ["sample-a"] * 3),
    ("progressing", ["sample-a", "sample-b", "sample-c"]),
])
@pytest.mark.parametrize("mode", ["privacy", "targeted-tool-io"])
def test_preview_and_consumption(directory, case, queries, mode):
    path, request, args = sample(directory, case, mode)
    nonce = request["nonce"]
    assert len(nonce) == 32 and int(nonce, 16) > 0
    assert request["case"] == case and request["collection_mode"] == mode
    assert request["scope"] == dict(
        tool="internet_search", queries=queries, result="one match",
        exported_io=[] if mode == "privacy" else ["query", "result_summary"],
        diagnoser="builtin common/stuck_loop", judge=False,
    )
    target = request["target"]
    assert target["name"] == "dra-contrast-" + nonce
    assert target["endpoint"] == "http://127.0.0.1:25174"
    assert (target["version"], target["architecture"]) == ("v0.6.1", "arm64")
    assert request["issued_at"] == 1700000000
    assert request["expires_at"] == 1700003600
    assert args[-1] == digest(request)
    assert list(directory.iterdir()) == [path]
    with grants.consume(*args) as approved:
        assert approved == request
        assert path.with_suffix(".spent").read_text().strip() == args[-1]
    with pytest.raises((FileExistsError, ValueError, RuntimeError)):
        with grants.consume(*args):
            pytest.fail("replay")


@pytest.mark.parametrize("case,mode", [
    ("ordinary", "privacy"), ("duplicate", "full-local"), ([], "privacy"), ("duplicate", None),
])
def test_no_custom_scope(case, mode):
    with pytest.raises(ValueError):
        grants.plan(case, mode)


def reject(*args):
    with pytest.raises((OSError, RuntimeError, ValueError)):
        with grants.consume(*args):
            pytest.fail("accepted invalid approval")


def test_batch_lock_and_failed_body(directory):
    path, _, args = sample(directory)
    second, _, other = sample(directory, "progressing", "targeted-tool-io")
    with pytest.raises(LookupError):
        with grants.consume(*args):
            reject(*other)
            assert not second.with_suffix(".spent").exists()
            raise LookupError
    assert path.with_suffix(".spent").is_file()
    reject(*args)
    with grants.consume(*other):
        pass


@pytest.mark.parametrize("change", [
    lambda r: r.update(version=True),
    lambda r: r.update(issued_at=1700000000.0),
    lambda r: r.update(issued_at=1700000001, expires_at=1700003601),
    lambda r: r.update(issued_at=1699996400, expires_at=1700000000),
    lambda r: r.update(expires_at=1700003601),
    lambda r: r.update(nonce="a"*32),
    lambda r: r.update(case="progressing"),
    lambda r: r.update(collection_mode="targeted-tool-io"),
    lambda r: r.update(overrides={}),
    lambda r: r["target"].update(endpoint="http://localhost:25174"),
    lambda r: r["target"].update(name="dra-contrast-elsewhere"),
    lambda r: r["scope"].update(judge=0),
    lambda r: r["scope"].update(exported_io=["query"]),
    lambda r: r["scope"].update(queries=["sample-a"]),
    lambda r: r.pop("cleanup"),
])
def test_reject_noncanonical_request_even_with_matching_digest(directory, change):
    path, request, args = sample(directory)
    change(request)
    path.write_text(json.dumps({"request": request, "approved": True}))
    reject(directory, args[1], digest(request))
    assert not path.with_suffix(".spent").exists()


@pytest.mark.parametrize("bad", [
    lambda s: s.replace('"approved": true', '"approved": 1'),
    lambda s: s.replace('"approved": true', '"approved": false'),
    lambda s: s.replace('"approved": true', '"approved": false, "approved": true'),
    lambda s: s.replace('"judge": false', '"judge": true, "judge": false'),
    lambda s: s[:-1] + ', "extra": null}',
    lambda s: s + " " * 65536,
    lambda s: "[[[[" * 1000,
    lambda s: "null",
])
def test_invalid_envelope(directory, bad):
    path, _, args = sample(directory)
    path.write_text(bad(path.read_text()))
    reject(*args)
    assert not path.with_suffix(".spent").exists()


def test_invalid_path_and_digest(directory):
    path, _, args = sample(directory)
    reject(directory, "../" + args[1], args[2])
    reject(directory, args[1], "0" * 64)
    reject(directory, args[1], args[2] + "\n")
    reject(directory, args[1] + "\n", args[2])
    assert not path.with_suffix(".spent").exists()


@pytest.mark.parametrize("unsafe", [
    "directory", "file", "symlink", "hardlink", "folder-link", "spent-link", "uid", "fifo",
])
def test_unsafe_files(directory, unsafe, monkeypatch):
    path, _, args = sample(directory)
    if unsafe == "directory":
        directory.chmod(0o750)
    elif unsafe == "file":
        path.chmod(0o640)
    elif unsafe == "symlink":
        path.symlink_to(path.rename(path.with_suffix(".other")))
    elif unsafe == "hardlink":
        os.link(path, path.with_suffix(".other"))
    elif unsafe == "folder-link":
        link = directory / "link"
        link.symlink_to(directory, target_is_directory=True)
        args = (link, *args[1:])
    elif unsafe == "spent-link":
        path.with_suffix(".spent").symlink_to(path)
    elif unsafe == "uid":
        uid = os.getuid()
        monkeypatch.setattr(grants.os, "getuid", lambda: uid + 1)
    elif unsafe == "fifo":
        path.rename(path.with_suffix(".other"))
        os.mkfifo(path, 0o600)
    reject(*args)
