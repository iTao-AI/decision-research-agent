"""One-shot ARM64 AI Vision v0.6.1 experiment. See docs/observability.md.

Plan never creates an approval. Run consumes a separate operator decision.
No arbitrary prompts, server endpoint, credentials or rule can be supplied.
"""
from __future__ import annotations

import argparse
import asyncio
from base64 import b64encode
from contextlib import contextmanager, ExitStack
import gzip
import hashlib
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path
import re
import secrets
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.aivision_loop_grant import HELPER_SHA, IMAGE, consume, plan
from scripts.aivision_loop_link import BIND, HEADER, connection, health as _health, released
from scripts.aivision_privacy_job import require

STATE = ROOT / "output/aiv2b"
_HELPER = ROOT / "output/aiv0/.upstream/deploy/all-in-one/sample_trace.py"
LABEL = "io.dra.loop-contrast"
_ORIGIN = "http://127.0.0.1:25174"
_KINDS = ("network", "volume", "container")


def _stage(name):
    try:
        print("contrast", name, file=sys.stderr, flush=True)
    except (OSError, ValueError):
        pass


def _current(request):
    require(request["issued_at"] <= time.time() < request["expires_at"], "authorization expired")


def _bounded(client, request):
    # Check inside each call, including login, polling and provisioning retries.
    original = client.api
    def authorized(*args, **kwargs):
        _current(request)
        return original(*args, **kwargs)
    client.api = authorized
    return client


@contextmanager
def _defer_interrupt():
    pending = []
    def defer(signum, frame):
        pending.append(signum)
    previous = {sig: signal.signal(sig, defer) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)
    if pending:
        raise KeyboardInterrupt


def _docker(*args):
    result = subprocess.run(
        ["/usr/local/bin/docker", "--host", "unix:///var/run/docker.sock", *args],
        capture_output=True, text=True, timeout=150, check=True, start_new_session=True,
        env={"HOME": os.environ["HOME"], "PATH": "/usr/bin:/bin"},
    )
    return result.stdout.strip()


def _exists(docker, kind, name):
    flags = ("--all",) if kind == "container" else ()
    return bool(docker(kind, "ls", *flags, "--filter", "name=" + name, "--quiet"))


def _owned(docker, kind, name, nonce):
    field = ".Config.Labels" if kind == "container" else ".Labels"
    template = '{{index ' + field + ' "' + LABEL + '"}}'
    return docker(kind, "inspect", "--format", template, name) == nonce


@contextmanager
def instance(request, docker):
    name, nonce = request["target"]["name"], request["nonce"]
    require(name == "dra-contrast-" + nonce and request["target"]["endpoint"] == _ORIGIN,
            "invalid target")
    require(not any(_exists(docker, k, name) for k in _KINDS), "target exists")
    label = ("--label", LABEL + "=" + nonce)
    args = {
        "network": ("--internal", *label, name),
        "volume": (*label, name),
        "container": (
            "--name", name, *label, "--pull=never", "--network", name,
            "--cpus", "2", "--memory", "6g", "--ulimit", "nofile=65536:65536",
            "--ulimit", "core=0", "--stop-timeout", "120", "--log-driver", "none",
            "--mount", f"type=volume,source={name},target=/data",
            "--env", "AIVISION_PUBLIC_BASE_URL=" + _ORIGIN,
            "--env", "AIVISION_OTLP_INGEST_ENDPOINT=http://127.0.0.1:4318", IMAGE,
        ),
    }
    attempted = []
    try:
        for kind in _KINDS:
            _current(request)
            attempted.append(kind)  # also reconcile a lost create acknowledgement
            docker(kind, "create", *args[kind])
            if not _owned(docker, kind, name, nonce):
                raise RuntimeError("ownership mismatch")
        _current(request)
        docker("container", "start", name)
        yield name
    finally:
        with _defer_interrupt():
            _remove(docker, attempted, name, nonce)


def _remove(docker, attempted, name, nonce):
    _stage("cleanup")
    residue = []
    for kind in reversed(attempted):
        try:
            if _exists(docker, kind, name):
                if not _owned(docker, kind, name, nonce):
                    raise RuntimeError("ownership changed")
                if kind == "container":
                    docker(kind, "stop", "--timeout", "120", name)
                docker(kind, "rm", name)
            if _exists(docker, kind, name):
                residue.append(kind)
        except Exception:
            residue.append(kind)
    if residue:
        _stage("unconfirmed_" + "_".join(residue))
        raise RuntimeError("cleanup incomplete " + ",".join(residue))
    _stage("resources_absent")


def _ready(name):
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        state = _docker("container", "inspect", "--format",
                        "{{.State.Status}} {{.State.Health.Status}}", name)
        if state == "running healthy":
            break
        require(state == "running starting", "startup failed")
        time.sleep(3)
    else:
        raise TimeoutError
    require(_docker("network", "inspect", "--format", "{{.Internal}}", name) == "true",
            "external network")
    info = json.loads(_docker("container", "inspect", "--format", "{{json .}}", name))
    ports = {k: v for k, v in info["NetworkSettings"]["Ports"].items() if v}
    mounts = info["Mounts"]
    require(info["Image"] == IMAGE and set(info["NetworkSettings"]["Networks"]) == {name}
            and not ports and not info["HostConfig"]["PortBindings"]
            and re.fullmatch("[a-f0-9]{64}", info["Id"])
            and len(mounts) == 1 and mounts[0]["Type"] == "volume"
            and mounts[0]["Name"] == name and mounts[0]["Destination"] == "/data",
            "instance scope mismatch")
    available = int(_docker("container", "exec", name, "df", "-Pk", "/data").splitlines()[-1].split()[3])
    require(available >= 2 * 1024 * 1024, "insufficient capacity")
    return available, info["Id"]


@contextmanager
def _link(request, cid):
    def owned():
        return _owned(_docker, "container", cid, request["nonce"])
    stack = ExitStack()
    try:
        yield stack.enter_context(connection(request, cid, owned))
    finally:
        with _defer_interrupt():
            _stage("closing_link")
            stack.close()


def _account(api, request, access):
    client = _bounded(api["Platform"](25174), request)
    client.request.addheaders.append((HEADER, access))
    require(client.origin == _ORIGIN, "invalid origin")
    identity = api["resource_id"]
    email = secrets.token_hex(12) + "@example.invalid"
    password = secrets.token_urlsafe(32) + "Aa!9"
    client.api("/auth/csrf")
    signup = client.api("/auth/register", body={
        "email": email, "name": "Local contrast", "password": password, "password_confirm": password,
    })
    space = identity(signup["personal_space"]["space_id"])
    require(signup["personal_space"]["type"] == 1
            and client.login(email, password)["user_uuid"] == signup["user"]["user_uuid"],
            "invalid account")
    base = f"/spaces/{space}"
    require(client.api(base + "/agents") == [], "nonempty space")
    agent = identity(client.api(base + "/agents/create", body={
        "agent_product": "langfuse", "name": "Local contrast",
    })["agent_uuid"])
    key = client.api(base + "/space-keys", body={"name": "Local contrast"})["key"]
    return client, space, agent, key


def _readback(api, client, space, agent, tid, count):
    # Preserve the exact field order used by the pinned wait helper in both GETs.
    api["wait_for_trace"](client, space, {
        "agent_uuid": agent, "agent_product": "langfuse", "trace_id": tid, "span_count": count,
    })
    return client.api(f"/spaces/{space}/signoz/trace/{tid}/detail",
                      params=dict(agent_product="langfuse", agent_uuid=agent, detail="1"))


def _trial(request, workspace, api, access):
    from opentelemetry.exporter.otlp.proto.common.trace_encoder import encode_spans
    from agent.aivision_sanitizer import _PrivacySession
    from scripts import aivision_loop_job, aivision_loop_trace

    _stage("temporary_account")
    client, space, agent, key = _account(api, request, access)
    _stage("synthetic_graph")
    _current(request)
    batch, selection = asyncio.run(asyncio.wait_for(
        aivision_loop_trace.collect(request, workspace, agent, key, _ORIGIN), timeout=60))
    wire = encode_spans(batch).SerializeToString()
    require(0 < len(wire) <= 1024 * 1024, "export blocked")
    endpoint = _ORIGIN + "/api/public/otel/v1/traces"
    authorization = "Basic " + b64encode(f"{agent}:{key}".encode()).decode("ascii")
    _stage("single_export")

    class LocalSession(_PrivacySession):
        def send(self, prepared, **kwargs):
            prepared.headers[HEADER] = access
            return super().send(prepared, **kwargs)

    with LocalSession(endpoint, authorization) as session:
        _current(request)
        session.post(endpoint, data=gzip.compress(wire), timeout=25)
    _stage("native_readback")
    native = _readback(api, client, space, agent, selection["trace_id"], len(batch))
    _stage("verify_native")
    aivision_loop_trace.verify(native, space, agent, batch, selection)
    _current(request)
    _stage("rule_only_diagnosis")
    job = aivision_loop_job.run(client, space, agent, selection)
    return dict(**job, spans=len(batch), native_verified=True, protobuf_bytes=len(wire))


def _preflight():
    require(sys.flags.isolated and sys.dont_write_bytecode
            and os.environ.keys() <= {"PYTHON_DOTENV_DISABLED", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"}
            and os.environ.get("PYTHON_DOTENV_DISABLED") == "1", "use isolated environment")
    require(version("langfuse") == "5.3.0" and version("opentelemetry-sdk") == "1.46.1",
            "wrong SDK")
    raw = _HELPER.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == HELPER_SHA, "wrong AIO helper")
    api = {"__name__": "pinned_sample_trace"}
    exec(compile(raw, "pinned_sample_trace", "exec"), api)
    return api


def _execute(request):
    _stage("preflight")
    api = _preflight()
    released(BIND)
    with TemporaryDirectory(prefix="dra-contrast-") as home:
        os.environ["HOME"] = home
        workspace = Path(home) / "workspace"
        workspace.mkdir(mode=0o700)
        require(_docker("image", "inspect", "--format", "{{.Id}} {{.Os}}/{{.Architecture}}",
                        IMAGE) == IMAGE + " linux/arm64", "wrong image")
        _stage("provision")
        with instance(request, _docker) as name:
            _stage("isolation_check")
            available, cid = _ready(name)
            _current(request)
            with _link(request, cid) as server:
                if request["case"] == "health":
                    _stage("web_root")
                    result = dict(case="health", collection_mode="none", **_health(server))
                else:
                    result = _trial(request, workspace, api, server.access)
            _stage("link_closed")
            used = int(_docker("container", "exec", name, "du", "-sk", "/data").split()[0])
    require(not Path(home).exists(), "workspace residue")
    _stage("workspace_absent")
    released(BIND)
    _stage("port_released")
    return dict(**result, free_kib_before=available, data_kib_after=used,
                cleanup=request["cleanup"], cleanup_verified=True)


def run(nonce, digest):
    with consume(STATE, nonce, digest) as request:
        result = dict(approval_sha256=digest, **_execute(request))
        with (STATE / (nonce + ".receipt.json")).open("x") as f:
            json.dump(result, f, sort_keys=True, indent=2)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_subparsers(dest="action", required=True)
    preview = action.add_parser("plan")
    preview.add_argument("case", choices=("duplicate", "progressing"))
    preview.add_argument("mode", choices=("privacy", "targeted-tool-io"))
    launch = action.add_parser("run")
    launch.add_argument("nonce")
    launch.add_argument("digest")
    args = parser.parse_args()
    if args.action == "plan":
        print(json.dumps(plan(args.case, args.mode), sort_keys=True))
        return 0

    def interrupt(*_):
        raise KeyboardInterrupt

    os.umask(0o077)
    signal.signal(signal.SIGTERM, interrupt)
    logging.disable(logging.CRITICAL)
    try:
        result = run(args.nonce, args.digest)
    except (Exception, KeyboardInterrupt) as exc:
        # Neither SDK nor upstream HTTP/Docker errors are safe to display.
        print("Contrast incomplete. Check approval and owned resources before retrying.",
              type(exc).__name__, file=sys.stderr)
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
