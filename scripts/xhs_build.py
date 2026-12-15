"""Release selection and isolated Intel build for the travel-planner MCP."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
import sys

UPSTREAM = "xpzouying/xiaohongshu-mcp"
PROJECT = "sisyphus87/travel-planner-skill"
BASE = "v2.8.0"
COMMIT = "795641f9ef051d8514b0ded54caf5a1658ce01b2"
INTEL = BASE + "-intel.2"
PIN = {
    "xiaohongshu-mcp-darwin-amd64": "0631e4cfda8f92da26302846a19a3810ca6b7a253ccd02ca66b98a386251dfe6",
    "xiaohongshu-login-darwin-amd64": "f00c1b301df4ab0611d743b84feeac92c3c538d0a724ce6593288ae74a2607e5",
}
PATCH = Path(__file__).resolve().parent / "xhs" / "intel.patch"


def version(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v\d+\.\d+\.\d+", tag):
        raise ValueError("expected stable release vX.Y.Z")
    return tuple(map(int, tag[1:].split(".")))


def fetch(url, path=None):
    cmd = ["curl", "-q", "--http1.1", "-fsSL", "--proto", "=https", "--connect-timeout", "6",
           "--max-time", "120" if path else "12"]
    if path:
        cmd.extend(["--retry", "1", "-o", str(path)])
    return sp.check_output(cmd + [url])


def latest():
    endpoint = f"repos/{UPSTREAM}/releases/latest"
    try:
        data = json.loads(fetch(f"https://api.github.com/{endpoint}"))
    except sp.CalledProcessError:
        if not shutil.which("gh"):
            raise
        data = json.loads(sp.check_output(["gh", "api", "--hostname", "github.com", endpoint], timeout=15))
    if data.get("draft") or data.get("prerelease"):
        raise ValueError("not a stable release")
    version(data["tag_name"])
    if not isinstance(data.get("assets"), list):
        raise ValueError("missing asset list")
    return data


def plan(release, arch, active=None):
    tag = release["tag_name"]
    installed = active and active["tag"]
    if installed and version(tag) < version(installed):
        return {"action": "none", "latest": tag, "warning": "upstream older than installed"}
    version(tag)
    if arch not in ("amd64", "arm64"):
        raise ValueError("unsupported architecture")
    if arch == "amd64" and active and active.get("version", "").endswith("-intel.3"):
        if installed == tag:
            return {"action": "none", "latest": tag}
        return {"action": "build_intel", "latest": tag, "files": {},
                "command": f"python3 scripts/xhs.py upgrade {tag}"}
    assets = {a["name"]: a.get("digest") for a in release["assets"]}
    names = [f"xiaohongshu-{tool}-darwin-{arch}" for tool in ("mcp", "login")]
    if names[0] in assets:
        mode = "official"
        # A missing login helper does not prevent use of the MCP's login flow.
        files = {n: assets[n] for n in names if n in assets}
    elif arch == "amd64":
        mode = "pinned" if tag == BASE else "build_intel"
        files = PIN if mode == "pinned" else {}
    else:
        raise ValueError("no compatible official Mac release")
    refresh_pin = (mode == "pinned" and active and active["mode"] == "pinned"
                   and active.get("version") == BASE + "-intel.1")
    if installed == tag and not refresh_pin and (active["mode"] == mode or active["mode"] == "official"
                             or (mode == "pinned" and active["mode"] == "build_intel")):
        return {"action": "none", "latest": tag}
    return {"action": mode, "latest": tag, "files": files,
            "command": f"python3 scripts/xhs.py upgrade {tag}"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(job, dest):
    pinned = job["action"] == "pinned"
    repo, ref = (PROJECT, "xhs-" + INTEL) if pinned else (UPSTREAM, job["latest"])
    for name, digest in job["files"].items():
        digest = (digest or "").removeprefix("sha256:")
        if not re.fullmatch("[a-f0-9]{64}", digest):
            raise ValueError(f"missing trusted SHA-256 for {name}")
        path = dest / name
        fetch(f"https://github.com/{repo}/releases/download/{ref}/{name}", path)
        if sha(path) != digest:
            raise ValueError(f"checksum mismatch for {name}")
        path.chmod(0o700)
    return INTEL if pinned else ref


def build(tag, src, dest, *, resume=False, patch=PATCH, session=False):
    """Keep the isolated checkout on conflicts so the calling agent can port it."""
    version(tag)

    def run(*cmd):
        sp.run(cmd, cwd=src, env=env, check=True, timeout=900, stdout=sys.stderr)

    env = {k: os.environ[k] for k in ("HOME", "PATH", "TMPDIR", "GOPATH", "GOCACHE",
                                     "GOPROXY", "XHS_SYSTEM_CHROME") if k in os.environ}
    env.update(CGO_ENABLED="0", GOWORK="off", GIT_TERMINAL_PROMPT="0",
               COOKIES_PATH=str(dest / "no-session.json"))
    if not resume:
        # Skip the upstream demo videos and screenshots on the tested baseline.
        sparse = ["--no-checkout", "--filter=blob:limit=250k"] if tag == BASE else []
        sp.run(["git", "-c", "http.version=HTTP/1.1", "clone", "--depth=1", "--branch", tag,
                "--single-branch", *sparse, f"https://github.com/{UPSTREAM}.git", str(src)],
               env=env, check=True, timeout=180)
        if sparse:
            run("git", "sparse-checkout", "set", "--no-cone", "/*", "!/assets/", "!/examples/",
                "!/docker/", "!/donate/", "!/docs/")
            run("git", "checkout", "--detach", tag)
    def git(*args):
        return sp.check_output(["git", *args], cwd=src, env=env, text=True).strip()

    commit = git("rev-parse", "HEAD")
    if git("remote", "get-url", "origin") != f"https://github.com/{UPSTREAM}.git" or (
            git("rev-parse", f"refs/tags/{tag}^{{commit}}") != commit or
            (tag == BASE and commit != COMMIT)):
        raise ValueError("upstream tag/commit mismatch")
    if not resume:
        run("git", "apply", "--check", str(patch))
        run("git", "apply", str(patch))
        if session:
            extra = str(patch.with_name("session.patch"))
            run("git", "apply", "--check", extra)
            run("git", "apply", extra)
        # Only the exact tested baseline has this toolchain compatibility exception.
        if commit == COMMIT:
            mod = src / "go.mod"
            mod.write_text(mod.read_text().replace("\ngo 1.27.4\n", "\ngo 1.26.5\n"))
    run("go", "test", "-mod=readonly", "./...")
    tests = ["TestSystemChromeLoadsLocalPageAndRemovesProfile"]
    if session:
        tests.append("TestPersistentSession")
    pattern = "^(" + "|".join(tests) + ")$"
    output = sp.check_output(["go", "test", "-mod=readonly", "-tags=integration",
                              "./browser", "-run", pattern, "-count=1", "-v"],
                             cwd=src, env=env, timeout=180, text=True)
    if any(f"--- PASS: {test} " not in output for test in tests):
        raise RuntimeError("Intel Chrome integration test skipped or missing")
    sp.run(["go", "test", "-mod=readonly", "-tags=integration", ".", "-run",
            "^TestDianConversation$", "-count=1"], cwd=src, env=env, timeout=90, check=True, stdout=sys.stderr)
    if session:
        check = sp.check_output(["go", "test", "-mod=readonly", ".", "-run",
                                 "^(TestAccountNumber|TestBlockedAccountNeverQueries)$", "-v"],
                                cwd=src, env=env, timeout=90, text=True)
        if not all("--- PASS: " + name + " " in check for name in
                   ("TestAccountNumber", "TestBlockedAccountNeverQueries")):
            raise RuntimeError("missing account guard tests")
    ver = tag + ("-intel.3" if session else "-intel.2")
    packages = [("mcp", ".")]
    if not session:
        packages.append(("login", "./cmd/login"))
    for name, package in packages:
        flags = "-s -w" + (" -X main.version=" + ver if name == "mcp" else "")
        run("go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false", "-ldflags", flags,
            "-o", str(dest / f"xiaohongshu-{name}-darwin-amd64"), package)
    (dest / "upstream-commit").write_text(commit + "\n")
    return ver
