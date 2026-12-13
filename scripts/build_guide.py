#!/usr/bin/env python3
"""Build a local Markdown, interactive and script-free guide from one itinerary."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from check_plan import guard, verify_outputs
from render_html import inject_trip_data
from render_markdown import render_trip_markdown
from render_offline import render_offline
from style_guide import ASSETS, trip_design

SCRIPTS = Path(__file__).resolve().parent


def render(trip, design=None):
    template = (ASSETS/"template.html").read_text(encoding="utf-8")
    html = inject_trip_data(template, trip, design)
    md = render_trip_markdown(trip)
    offline = render_offline(trip, design)
    errors = verify_outputs(trip, html, md)
    if errors:
        raise ValueError("，".join(errors))
    return md, html, offline


def install(stage, outputs):
    # Keep a restorable snapshot. Independent replacements never expose partial files.
    old = [path for path in outputs if path.exists()]
    history = outputs[0].parent/"_history"/datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if any(p.is_symlink() or (p.exists() and not p.is_file()) for p in outputs):
        raise ValueError("目标须为普通文件")
    if old:
        if history.parent.is_symlink():
            raise ValueError("归档目录不能是符号链接")
        history.mkdir(parents=True, mode=0o700)
        for path in old:
            shutil.copy2(path, history/path.name)
    written = []
    try:
        for path in outputs:
            (stage/path.name).replace(path)
            written.append(path)
    except OSError:
        for path in written:
            if path in old:
                shutil.copy2(history/path.name, path)
            else:
                path.unlink()
        raise


def build(path, *, as_of=None, manual_qa=False):
    path = Path(path).absolute()
    if path.suffix != ".json" or path.name.endswith((".plan.json",".design.json")):
        raise ValueError("请指定本次行程 JSON")
    plan = path.with_suffix(".plan.json")
    if path.is_symlink() or plan.is_symlink():
        raise ValueError("行程与工作文件应在同一项目中，不能通过链接复用其他旅行")
    if not plan.is_file():
        raise ValueError("定稿缺同名 .plan.json，按 references/plan-checks.md 核对实际选择")
    design = path.with_suffix(".design.json")
    if design.is_symlink():
        raise ValueError("设计文件不能链接到其他行程")
    inputs = [path, plan, design]
    snapshot = [p.read_bytes() if p.exists() else None for p in inputs]
    trip = json.loads(snapshot[0])
    guard(path, trip)
    duration = str(trip.get("n_days", "")).strip()
    day_count = re.search(r"(\d+)\s*[天日]", duration) or re.fullmatch(r"(\d+)", duration)
    if day_count and int(day_count[1]) != len(trip["days"]):
        raise ValueError("n_days 与实际天数不符")
    cmd = [sys.executable, str(SCRIPTS/"validate.py"), str(path), "--fail-on-warn"]
    if as_of:
        cmd.extend(["--as-of",as_of])
    report = subprocess.run(cmd, capture_output=True, text=True)
    if report.returncode:
        if report.stdout:
            rules = json.loads(report.stdout)["rules"]
            raise ValueError("，".join(f'{r["id"]} {r["note"]}' for r in rules if r["status"] != "✅"))
        raise ValueError("严格校验未完成，请检查输入数据及核对日期")
    contents = render(trip, trip_design(path, trip))
    flat = path.with_name("offline_flat.html" if path.stem == "trip" else path.stem+".offline.html")
    outputs = [path.with_suffix(".md"), path.with_suffix(".html"), flat]
    with TemporaryDirectory(dir=path.parent, prefix=".guide-") as tmp:
        stage = Path(tmp)
        for dest, data in zip(outputs,contents):
            (stage/dest.name).write_text(data,encoding="utf-8")
        if not manual_qa:
            if not shutil.which("node"):
                raise ValueError("缺 Node.js，请用 --manual-qa 生成后逐项手验")
            result = subprocess.run(["node", SCRIPTS/"check_guide.cjs", path,
                                     stage/outputs[1].name, stage/flat.name])
            if result.returncode:
                raise ValueError("浏览器验收未通过，原成品保持不变")
        if snapshot != [p.read_bytes() if p.exists() else None for p in inputs]:
            raise ValueError("生成中输入有变化，请重新读取行程")
        install(stage, outputs)
    return outputs


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("trip", type=Path)
    ap.add_argument("--as-of", help="仅供历史案例测试，真实行程使用当天")
    ap.add_argument("--manual-qa", action="store_true", help="缺浏览器依赖时改由 Agent 逐项手验")
    args = ap.parse_args()
    try:
        for p in build(args.trip, as_of=args.as_of, manual_qa=args.manual_qa):
            print(p)
    except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        ap.error(str(exc))
    if args.manual_qa:
        print("尚未执行浏览器验收，请按 references/user-playbook.md 逐项手验。")


if __name__ == "__main__":
    main()
