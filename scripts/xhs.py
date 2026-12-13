"""One private travel research client for all local agents on macOS."""
import argparse
import fcntl
import http.client
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import signal
import socket
import subprocess as sp
import sys
import tempfile
import time

import xhs_build as builds
from xhs_prompts import make_question

HOME = Path.home() / ".local/share/travel-planner/xhs"
PORT = 18061
HOST = "127.0.0.1"
BASE_TOOLS = ("check_login_status", "search_feeds", "get_feed_detail")
TOOLS = BASE_TOOLS + ("ask_diandian",)


def arch():
    if platform.system() != "Darwin":
        raise RuntimeError("managed MCP requires macOS")
    arm = sp.run(["sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True)
    return "arm64" if arm.stdout.strip() == "1" or platform.machine() == "arm64" else "amd64"


def write(path, value):
    tmp = path.with_suffix(".new")
    tmp.write_text(json.dumps(value))
    tmp.replace(path)


def rpc(port, key, method, params=None, timeout=4):
    conn = http.client.HTTPConnection(HOST, port, timeout=timeout)
    try:
        body = json.dumps(dict(jsonrpc="2.0", id=1, method=method, params=params or {}))
        conn.request("POST", "/mcp", body, {"Authorization": "Bearer " + key,
                     "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"MCP HTTP {response.status}")
        payload = json.loads(response.read())
        if "result" not in payload:
            raise RuntimeError("MCP protocol error")
        return payload["result"]
    finally:
        conn.close()


def probe(port, key, expected):
    conn = http.client.HTTPConnection(HOST, port, timeout=3)
    try:
        conn.request("GET", "/health")
        info = json.loads(conn.getresponse().read())["data"]
        if (info["service"], info["status"], info["version"]) != (
                "xiaohongshu-mcp", "healthy", expected):
            raise RuntimeError("wrong service or version")
    finally:
        conn.close()
    rpc(port, key, "initialize", {"protocolVersion": "2025-03-26", "capabilities": {},
                                 "clientInfo": {"name": "travel-planner", "version": "1"}})
    names = {item["name"] for item in rpc(port, key, "tools/list")["tools"]}
    if not set(BASE_TOOLS) <= names:
        raise RuntimeError("missing travel tools")
    return tuple(tool for tool in TOOLS if tool in names)


def free(port):
    with socket.socket() as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((HOST, port))
        return s.getsockname()[1]


def start(binary, ver, port, key, cwd):
    free(port)
    env = dict(os.environ, AUTH_TOKEN=key, COOKIES_PATH=str(cwd / "cookies.json"))
    proc = sp.Popen([str(binary), "-port", f"{HOST}:{port}", "-headless=false"],
                    cwd=cwd, env=env, start_new_session=True, stdin=sp.DEVNULL,
                    stdout=sp.DEVNULL, stderr=sp.DEVNULL)
    try:
        for _ in range(200):
            if proc.poll() is not None:
                raise RuntimeError("MCP exited during startup, check Chrome and architecture")
            try:
                available = probe(port, key, ver)
                return proc, available
            except ConnectionRefusedError:
                time.sleep(.1)
        raise RuntimeError("MCP startup timed out")
    except BaseException:
        if proc.poll() is None:
            proc.terminate()
        proc.wait(timeout=8)
        raise


def smoke(binary, ver):
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        port = free(0)
        proc, available = start(binary, ver, port, secrets.token_hex(32), Path(tmp))
        try:
            if ver.endswith("-intel.2") and "ask_diandian" not in available:
                raise RuntimeError("missing ask_diandian")
            try:
                rpc(port, "invalid", "tools/list")
            except RuntimeError as exc:
                if str(exc) != "MCP HTTP 401":
                    raise
            else:
                raise RuntimeError("server failed token enforcement")
        finally:
            proc.terminate()
            proc.wait(timeout=8)


def managed(active):
    """Never send a token to, or signal, an unrelated listener."""
    if not active or not active.get("pid"):
        return False
    cmd = ["lsof", "-nP", "-a", "-p", str(active["pid"]), "-iTCP:" + str(PORT),
           "-sTCP:LISTEN", "-Fn"]
    out = sp.run(cmd, capture_output=True, text=True).stdout.splitlines()
    if f"n{HOST}:{PORT}" not in out:
        return False
    paths = sp.check_output(["lsof", "-a", "-p", str(active["pid"]), "-d", "txt", "-Fn"],
                            text=True).splitlines()
    return "n" + str(HOME / active["bin"]) in paths


def ensure(state):
    active = state["active"]
    if managed(active):
        return probe(PORT, state["token"], active["version"])
    binary = HOME / active["bin"]
    if builds.sha(binary) != active["sha256"]:
        raise RuntimeError("installed MCP integrity check failed")
    proc, available = start(binary, active["version"], PORT, state["token"], HOME)
    active["pid"] = proc.pid
    write(HOME / "state.json", state)
    return available


def stop(active):
    if managed(active):
        os.kill(active["pid"], signal.SIGTERM)
        for _ in range(80):
            try:
                free(PORT)
                return
            except OSError:
                time.sleep(.1)
        raise RuntimeError("previous MCP still busy")


def activate(state, new):
    old = state.get("active")
    stop(old)
    candidate = dict(state, active=new, previous=old)
    try:
        ensure(candidate)
    except Exception:
        if old:
            ensure(state)
        raise
    state.update(candidate)


def install(state, job, machine, resume=False):
    mode, tag = job["action"], job["latest"]
    if mode == "none":
        return
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        stage = Path(tmp)
        if mode == "build_intel":
            src = HOME / ("source-" + tag)
            ver = builds.build(tag, src, stage, resume=resume)
        else:
            ver = builds.download(job, stage)
        binary = stage / f"xiaohongshu-mcp-darwin-{machine}"
        smoke(binary, ver)
        digest = builds.sha(binary)
        target = HOME / (ver + "-" + digest[:12])
        if not target.exists():
            stage.rename(target)
        active = dict(tag=tag, version=ver, mode=mode, sha256=digest,
                      bin=str(target.relative_to(HOME) / binary.name))
        activate(state, active)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cmd", choices=("enable", "preflight", "upgrade", "rollback", "call", "research", "status"))
    parser.add_argument("value", nargs="?")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    machine = arch()
    os.umask(0o077)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = HOME / "state.json"
    with (HOME / "service.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not path.exists() and args.cmd != "enable":
            return {"action": "setup_required", "command": "python3 scripts/xhs.py enable"}
        state = json.loads(path.read_text()) if path.exists() else {"token": secrets.token_hex(32)}
        if args.cmd == "rollback":
            if not state.get("previous"):
                raise RuntimeError("no previous version")
            activate(state, state["previous"])
        if args.cmd in ("upgrade", "enable"):
            release = builds.latest()
            if args.cmd == "upgrade" and args.value != release["tag_name"]:
                raise ValueError("target changed, rerun preflight")
            job = builds.plan(release, machine, state.get("active"))
            install(state, job, machine, args.resume)
        available = ensure(state)
        if args.cmd in ("call", "research"):
            tool = "ask_diandian" if args.cmd == "research" else args.value
            if tool not in TOOLS:
                raise ValueError("only travel research tools allowed")
            if tool not in available:
                raise RuntimeError("tool unavailable in this MCP version: " + tool)
            params = json.load(sys.stdin)
            if not isinstance(params, dict):
                raise ValueError("expected JSON object on stdin")
            if args.cmd == "research":
                params = {"question": make_question(args.value, params)}
            return rpc(PORT, state["token"], "tools/call",
                       {"name": tool, "arguments": params}, timeout=150)
        a = state["active"]
        result = dict(version=a["version"], pid=a["pid"], endpoint=f"http://{HOST}:{PORT}/mcp",
                      session_file=(HOME / "cookies.json").is_file(), tools=available)
        if args.cmd == "preflight":
            try:
                result.update(builds.plan(builds.latest(), machine, a))
            except (OSError, sp.SubprocessError, ValueError, KeyError, TypeError, RuntimeError) as exc:
                result.update(action="check_failed", warning=str(exc))
        return result


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, sp.SubprocessError, http.client.HTTPException) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
