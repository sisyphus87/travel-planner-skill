"""One private travel research client for all local agents on macOS."""
import argparse
import fcntl
import getpass
import http.client
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import signal
import socket
import subprocess as sp
import sys
import tempfile
import time
import warnings

import xhs_build as builds
from xhs_prompts import make_question
from process_env import child_env

HOME = Path.home() / ".local/share/travel-planner/xhs"
PORT = 18061
HOST = "127.0.0.1"
BASE_TOOLS = ("check_login_status", "search_feeds", "get_feed_detail")
TOOLS = BASE_TOOLS + ("ask_diandian",)


def arch():
    if platform.system() != "Darwin":
        raise RuntimeError("managed MCP requires macOS")
    arm = sp.run(["sysctl", "-n", "hw.optional.arm64"], capture_output=True, text=True, env=child_env())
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


def protected(ver):
    return ver.endswith("-intel.3")


def binding(ver):
    path = HOME / "bound-account"
    if not protected(ver):
        if path.exists() or path.is_symlink() or (HOME / "chrome-profile").exists():
            raise RuntimeError("已绑定账号，禁止切换到缺少身份保护的版本")
        return None
    if (path.is_symlink() or not path.is_file() or path.stat().st_uid != os.getuid()
            or path.stat().st_mode & 0o077):
        raise RuntimeError("需要本机私有 bound-account 文件（权限 600）")
    number = path.read_text().strip()
    if not re.fullmatch(r"[0-9A-Za-z_-]+", number):
        raise RuntimeError("小红书号无效，已停止")
    return number


class ProfileBusy(RuntimeError):
    pass


def wait_profile():
    for _ in range(120):
        if not os.path.lexists(HOME / "chrome-profile" / "SingletonLock"):
            return
        time.sleep(.1)
    raise ProfileBusy("专用 Chrome 仍在运行，请仅退出小红书专用实例，不要删除锁")


def login(state):
    active = state["active"]
    if not binding(active["version"]):
        raise RuntimeError("此版本不支持专用登录")
    chrome = Path(os.environ.get("XHS_SYSTEM_CHROME") or
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not chrome.is_absolute() or not chrome.is_file() or not os.access(chrome, os.X_OK):
        raise RuntimeError("未找到系统 Google Chrome")
    profile = HOME / "chrome-profile"
    profile.mkdir(mode=0o700, exist_ok=True)
    if profile.is_symlink() or profile.stat().st_mode & 0o077:
        raise RuntimeError("专用 Chrome 资料目录权限异常")
    stop(active)
    free(PORT)
    wait_profile()
    # 用户手动登录优先，之后启动无头服务时不再导入旧 Cookie。
    (profile / ".session-started").touch(mode=0o600)
    print("请在专用窗口核对小红书号，完成后仅在该实例按 ⌘Q 退出。", file=sys.stderr)
    sp.run([str(chrome), "--user-data-dir=" + str(profile), "--no-first-run",
            "--no-default-browser-check", "https://www.xiaohongshu.com/explore"],
           stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, check=True, env=child_env("browser"))
    wait_profile()
    ensure(state)
    return rpc(PORT, state["token"], "tools/call",
               {"name": "check_login_status", "arguments": {}}, timeout=90)


def start(binary, ver, port, key, cwd):
    free(port)
    env = dict(child_env("browser", "xhs"), AUTH_TOKEN=key, COOKIES_PATH=str(cwd / "cookies.json"))
    number = binding(ver) if cwd == HOME else ("smoke-test" if protected(ver) else None)
    if number:
        if cwd == HOME:
            wait_profile()
        env.update(XHS_PROFILE_DIR=str(cwd / "chrome-profile"), XHS_EXPECTED_NUMBER=number)
    proc = sp.Popen([str(binary), "-port", f"{HOST}:{port}", "-headless=true"],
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
            if ver.endswith(("-intel.2", "-intel.3")) and "ask_diandian" not in available:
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
    out = sp.run(cmd, capture_output=True, text=True, env=child_env()).stdout.splitlines()
    if f"n{HOST}:{PORT}" not in out:
        return False
    paths = sp.check_output(["lsof", "-a", "-p", str(active["pid"]), "-d", "txt", "-Fn"],
                            text=True, env=child_env()).splitlines()
    return "n" + str(HOME / active["bin"]) in paths


def ensure(state):
    active = state["active"]
    number = binding(active["version"])
    if number and active.get("binding_sha") != builds.sha(HOME / "bound-account"):
        raise RuntimeError("本机绑定已变化，已停止，请核对后运行 xhs.py restart")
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
        for _ in range(180):
            try:
                os.kill(active["pid"], 0)
            except ProcessLookupError:
                free(PORT)
                wait_profile()
                return
            time.sleep(.1)
        raise RuntimeError("previous MCP still busy")


def activate(state, new):
    old = state.get("active")
    if binding(new.get("version", "")):
        new = dict(new, binding_sha=builds.sha(HOME / "bound-account"))
    stop(old)
    candidate = dict(state, active=new, previous=old)
    try:
        ensure(candidate)
    except Exception:
        if old and (not protected(new.get("version", "")) or protected(old.get("version", ""))):
            ensure(state)
        raise
    state.update(candidate)


def first_binding():
    """Accept a public account number locally, never in argv, logs or the repository."""
    path = HOME / "bound-account"
    if path.exists() or path.is_symlink():
        binding(builds.BASE + "-intel.3")
        return None
    if not sys.stdin.isatty():
        raise RuntimeError("请本人在本机交互终端运行 python3 scripts/xhs.py enable --bind，隐藏输入查询账号的小红书号")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            number = getpass.getpass("查询账号的小红书号（输入隐藏，不是昵称）：").strip()
    except (getpass.GetPassWarning, EOFError) as exc:
        raise RuntimeError("无法安全读取小红书号，未绑定") from exc
    if not re.fullmatch(r"[0-9A-Za-z_-]+", number):
        raise ValueError("小红书号格式有误，未绑定")
    return number


def install(state, job, machine, resume=False, *, number=None):
    mode, tag = job["action"], job["latest"]
    if mode == "none":
        return
    with tempfile.TemporaryDirectory(dir=HOME) as tmp:
        stage = Path(tmp)
        if mode == "build_intel":
            session = number is not None or (HOME / "bound-account").exists()
            src = HOME / (("source-session-" if session else "source-") + tag)
            ver = builds.build(tag, src, stage, resume=resume, session=session)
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
        if number is not None:
            if not protected(ver) or builds.sha(HOME / active["bin"]) != digest:
                raise RuntimeError("候选版本不支持安全绑定或校验失败")
            # Only persist after successful build and smoke checks. Never overwrite a binding.
            with open(HOME / "bound-account", "x", opener=lambda p, f: os.open(p, f, 0o600)) as out:
                out.write(number + "\n")
        activate(state, active)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("cmd", choices=("enable", "preflight", "upgrade", "rollback", "call", "research", "status", "login", "restart"))
    parser.add_argument("value", nargs="?")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--bind", action="store_true", help="Intel Mac 本机私密绑定查询账号")
    args = parser.parse_args()
    if args.cmd == "enable" and args.value is not None:
        parser.error("请勿在命令行传入账号，使用 enable --bind")
    if args.bind and args.cmd != "enable":
        parser.error("--bind 仅用于 enable")
    machine = arch()
    if args.bind and machine != "amd64":
        raise RuntimeError("专用会话版目前仅支持 Intel Mac")
    os.umask(0o077)
    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = HOME / "state.json"
    probe_only = args.cmd in ("preflight", "status") or (args.cmd == "call" and args.value == "check_login_status")
    fd = os.open(HOME / "service.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | (fcntl.LOCK_NB if probe_only or args.cmd == "login" else 0))
        except BlockingIOError:
            if probe_only:
                return {"action": "busy", "operation": "login" if lock.read(6) == "login" else "other"}
            raise RuntimeError("共享服务正在使用中，未重复打开登录窗口") from None
        # Ignore stale markers. Only the live lock holder can be busy.
        lock.truncate(0)
        if not path.exists() and args.cmd != "enable":
            return {"action": "setup_required", "command": "python3 scripts/xhs.py enable"}
        state = json.loads(path.read_text()) if path.exists() else {"token": secrets.token_hex(32)}
        if args.cmd == "login":
            lock.write("login")
            lock.flush()
            try:
                return login(state)
            finally:
                lock.truncate(0)
        if args.cmd == "restart":
            active = state["active"]
            number = binding(active["version"])
            stop(active)
            if number:
                active["binding_sha"] = builds.sha(HOME / "bound-account")
        if args.cmd == "rollback":
            if not state.get("previous"):
                raise RuntimeError("no previous version")
            activate(state, state["previous"])
        current = state.get("active") or {}
        use_binding = args.cmd == "enable" and machine == "amd64" and (
            args.bind or not current or (HOME / "bound-account").exists())
        if use_binding and not protected(current.get("version", "")):
            # First deployment uses the tested upstream commit, even if an unguarded
            # official package exists. Never silently downgrade an existing newer tag.
            tag = max(builds.BASE, current.get("tag", builds.BASE), key=builds.version)
            number = first_binding()
            install(state, {"action": "build_intel", "latest": tag}, machine, args.resume, number=number)
        elif args.cmd in ("upgrade", "enable"):
            release = builds.latest()
            if args.cmd == "upgrade" and args.value != release["tag_name"]:
                raise ValueError("target changed, rerun preflight")
            job = builds.plan(release, machine, state.get("active"))
            install(state, job, machine, args.resume)
        try:
            available = ensure(state)
        except ProfileBusy:
            if probe_only:
                return {"action": "busy", "operation": "window"}
            raise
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
                      session_file=(HOME / "cookies.json").is_file(), tools=available,
                      account_bound=protected(a["version"]),
                      profile_initialized=(HOME / "chrome-profile/.session-started").is_file(),
                      browser="headless_shared" if protected(a["version"]) else "legacy")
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
