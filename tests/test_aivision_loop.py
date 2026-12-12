"""Offline negative paths and resource ownership. Never call Docker or a real account."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import aivision_loop as cli
from scripts.aivision_loop_grant import plan


def test_preview_does_not_need_sdk_or_operator_state(tmp_path):
    out = subprocess.run([sys.executable, "-IB", str(Path(cli.__file__).resolve()), "plan",
                          "progressing", "targeted-tool-io"], cwd=tmp_path, env={},
                         check=True, text=True, capture_output=True)
    preview = json.loads(out.stdout)
    assert preview["request"]["scope"]["queries"] == ["sample-a", "sample-b", "sample-c"]
    assert "approved" not in preview and not list(tmp_path.iterdir())


def test_execute_requires_grant_before_effects(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "STATE", tmp_path)
    monkeypatch.setattr(cli, "_execute", lambda *args: pytest.fail("execution"))
    with pytest.raises(OSError):
        cli.run("a"*32, "b"*64)


def test_single_use_and_no_receipt_until_cleanup(tmp_path, monkeypatch):
    tmp_path.chmod(0o700)
    preview = plan("duplicate", "privacy")
    req = preview["request"]
    nonce, digest = req["nonce"], preview["sha256"]
    grant = tmp_path / (nonce + ".json")
    grant.write_text(json.dumps({"approved": True, "request": req}))
    grant.chmod(0o600)
    monkeypatch.setattr(cli, "STATE", tmp_path)
    def fail(*args):
        assert (tmp_path / (nonce + ".spent")).exists()
        raise RuntimeError("no cleanup")
    monkeypatch.setattr(cli, "_execute", fail)
    with pytest.raises(RuntimeError):
        cli.run(nonce, digest)
    assert not (tmp_path / (nonce + ".receipt.json")).exists()
    with pytest.raises(FileExistsError):
        cli.run(nonce, digest)


class Local:
    """A small command transcript for lifecycle checks, never a platform proof."""

    def __init__(self, req):
        self.req = req
        self.name = req["target"]["name"]
        self.calls = []
        self.existing = set()
        self.foreign = None
        self.fail = None
        self.leak = None

    def __call__(self, *args):
        self.calls.append(args)
        kind, action = args[:2]
        if (kind, action) == self.fail:
            raise RuntimeError("injected")
        if action == "ls":
            return self.name if kind in self.existing else ""
        if action == "create":
            self.existing.add(kind)
            assert "--label" in args and cli.LABEL + "=" + self.req["nonce"] in args
            if kind == "network":
                assert "--internal" in args
            if kind == "container":
                assert "--pull=never" in args and args[-1] == cli.IMAGE
                assert not {"--publish", "--publish-all", "-p", "-P"}.intersection(args)
                assert "--mount" in args and "--privileged" not in args
            return "f"*64 if kind != "volume" else self.name
        if action == "inspect":
            owner = "other" if kind == self.foreign else self.req["nonce"]
            return owner
        if action == "rm":
            assert kind in self.existing and kind != self.foreign
            if self.leak != kind:
                self.existing.remove(kind)
            return self.name
        if action in ("start", "stop"):
            return ""
        pytest.fail(str(args))


@pytest.mark.parametrize("failure", [None, ("network", "create"), ("volume", "create"),
                                   ("container", "create"), ("container", "start"), "work"])
def test_cleanup_on_partial_start_or_execution_failure(failure):
    req = plan("duplicate", "privacy")["request"]
    docker = Local(req)
    docker.fail = failure
    def invoke():
        with cli.instance(req, docker):
            assert docker.existing == {"network", "volume", "container"}
            if failure == "work":
                raise RuntimeError
    if failure:
        with pytest.raises(RuntimeError):
            invoke()
    else:
        invoke()
    assert docker.existing == set()


@pytest.mark.parametrize("kind", ["container", "volume", "network"])
def test_never_take_over_existing_or_mismatched_resource(kind):
    req = plan("duplicate", "privacy")["request"]
    docker = Local(req)
    docker.existing.add(kind)
    with pytest.raises(ValueError):
        with cli.instance(req, docker):
            pytest.fail()
    assert all(a[1] == "ls" for a in docker.calls)
    docker.existing.clear()
    docker.foreign = kind
    with pytest.raises(RuntimeError):
        with cli.instance(req, docker):
            pytest.fail()
    assert kind in docker.existing


@pytest.mark.parametrize("kind", ["container", "volume", "network"])
def test_residue_is_not_success(kind):
    req = plan("progressing", "targeted-tool-io")["request"]
    docker = Local(req)
    docker.leak = kind
    with pytest.raises(RuntimeError):
        with cli.instance(req, docker):
            pass
    assert kind in docker.existing


def test_cleanup_rechecks_ownership(tmp_path):
    req = plan("duplicate", "privacy")["request"]
    docker = Local(req)
    with pytest.raises(RuntimeError):
        with cli.instance(req, docker):
            docker.foreign = "volume"
    assert docker.existing == {"volume"}


def test_runtime_requires_empty_environment_and_isolation(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "DO_NOT_USE")
    with pytest.raises(ValueError):
        cli._preflight()


@pytest.mark.parametrize("change", ["image", "bind", "published", "network", "volume", "capacity", "none"])
def test_ready_requires_local_internal_instance_and_capacity(change, monkeypatch):
    name = "dra-contrast-" + "b"*32
    info = {
        "Id": "f" * 64,
        "HostConfig": {"PortBindings": {"5174/tcp": [{}]} if change == "published" else {}},
        "Image": "unrelated" if change == "image" else cli.IMAGE,
        "NetworkSettings": {
            "Networks": {name: {}},
            "Ports": {"5174/tcp": [{"HostIp": "0.0.0.0", "HostPort": "25174"}] if change == "bind" else []},
        },
        "Mounts": [{"Type": "volume", "Name": "old" if change == "volume" else name,
                    "Destination": "/data"}],
    }
    def read(*args):
        if args[0] == "network":
            return "false" if change == "network" else "true"
        if args[1] == "exec":
            return "fs 5000000 100 100 99% /data" if change == "capacity" else "fs 5000000 100 4999900 1% /data"
        if "Health" in args[-2]:
            return "running healthy"
        return json.dumps(info)
    monkeypatch.setattr(cli, "_docker", read)
    if change == "none":
        assert cli._ready(name) == (4999900, "f"*64)
    else:
        with pytest.raises(ValueError):
            cli._ready(name)


def test_previews_bind_the_exact_offline_image():
    assert plan("duplicate", "privacy")["request"]["target"]["image"] == cli.IMAGE


def test_healthy_internal_aio_uses_no_published_port_and_health_only(monkeypatch):
    from contextlib import contextmanager
    from scripts.aivision_loop_grant import health_plan
    import time
    now = int(time.time())
    req = health_plan("b"*32, now, now+120)["request"]
    docker = Local(req)
    phases = []
    def read(*args):
        if args[:2] == ("image", "inspect"):
            return cli.IMAGE + " linux/arm64"
        if args[1] == "inspect" and args[-2] == "{{.Internal}}":
            return "true"
        if args[1] == "inspect" and "Health" in args[-2]:
            return "running healthy"
        if args[1] == "inspect" and args[-2] == "{{json .}}":
            return json.dumps({
                "Image": cli.IMAGE, "Id": "f"*64,
                "NetworkSettings": {"Networks": {docker.name: {}}, "Ports": {"5174/tcp": []}},
                "HostConfig": {"PortBindings": {}},
                "Mounts": [{"Type": "volume", "Name": docker.name, "Destination": "/data"}],
            })
        if args[1] == "exec":
            return "fs 5000000 100 4999900 1% /data" if "df" in args else "1024 /data"
        if args[1] == "stop":
            phases.append("stop")
        return docker(*args)
    @contextmanager
    def link(*args):
        phases.append("open")
        yield None
        phases.append("closed")
    def health(*args):
        phases.append("root")
        return dict(web_status=200)
    monkeypatch.setattr(cli, "_preflight", lambda: {})
    monkeypatch.setattr(cli, "_docker", read)
    monkeypatch.setattr(cli, "_trial", lambda *args: pytest.fail("unexpected trial"))
    monkeypatch.setattr(cli, "_link", link)
    monkeypatch.setattr(cli, "released", lambda addr: None)
    monkeypatch.setattr(cli, "_health", health)
    monkeypatch.setenv("HOME", "test")
    result = cli._execute(req)
    assert result["cleanup_verified"] and result["web_status"] == 200
    assert not docker.existing
    assert not Path(cli.os.environ["HOME"]).exists()
    assert phases == ["open", "root", "closed", "stop"]


def test_broken_diagnostics_do_not_skip_cleanup(monkeypatch):
    class Closed:
        def write(self, *args):
            raise BrokenPipeError
    req = plan("duplicate", "privacy")["request"]
    docker = Local(req)
    with cli.instance(req, docker):
        monkeypatch.setattr(sys, "stderr", Closed())
    assert not docker.existing


def test_link_exit_cannot_be_cut_short_by_interrupt(monkeypatch):
    from contextlib import contextmanager
    import signal
    closed = []

    @contextmanager
    def fake_link(*args):
        yield object()
        signal.raise_signal(signal.SIGINT)
        closed.append(True)

    monkeypatch.setattr(cli, "connection", fake_link)
    with pytest.raises(KeyboardInterrupt):
        with cli._link(plan("duplicate", "privacy")["request"], "a"*64):
            pass
    assert closed == [True]


def test_interrupt_during_cleanup_is_delivered_after_all_removals():
    import signal
    req = plan("duplicate", "privacy")["request"]
    docker = Local(req)
    def interrupt(*args):
        if args[1] == "stop":
            signal.raise_signal(signal.SIGINT)
        return docker(*args)
    previous = signal.getsignal(signal.SIGINT)
    with pytest.raises(KeyboardInterrupt):
        with cli.instance(req, interrupt):
            pass
    assert not docker.existing and signal.getsignal(signal.SIGINT) == previous


@pytest.mark.parametrize("after", ["runs/options", "runs"])
def test_approval_must_be_current_at_each_submission(monkeypatch, after):
    import time
    from test_aivision_loop_job import SelectedTrace, SPACE, AGENT, receipt, loop

    req = plan("duplicate", "privacy")["request"]
    current = req["issued_at"]
    monkeypatch.setattr(time, "time", lambda: current)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    class Slow(SelectedTrace):
        def api(self, path, **kwargs):
            nonlocal current
            result = super().api(path, **kwargs)
            if path.endswith("/" + after):
                current = req["expires_at"]
                if after == "runs":
                    result["state"] = "provisioning"
            return result
    client = Slow()
    with pytest.raises(ValueError, match="expired"):
        loop.run(cli._bounded(client, req), SPACE, AGENT, receipt())
    assert sum(name == "runs" for name, _ in client.calls) == int(after == "runs")
