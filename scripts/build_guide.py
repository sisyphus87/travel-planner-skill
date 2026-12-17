#!/usr/bin/env python3
"""Build the roadbook and its preparation companion, with script-free copies."""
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
import publish_pages as pages
from render_offline import render_offline
from style_guide import ASSETS, trip_design
from trip_bundle import other_routes, render_preparation, validate_bundle

SCRIPTS = Path(__file__).resolve().parent


def render(trip, design=None, *, markdown=True, prep=None, prepare_name="prepare.html"):
    """Keep the original in-memory (text, page, flat) API for custom renderers."""
    template = (ASSETS/"template.html").read_text(encoding="utf-8")
    html = inject_trip_data(template, trip, design, prep=prep, prepare_name=prepare_name)
    md = None
    if markdown:
        from render_markdown import render_trip_markdown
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


def browser_check(path, page, flat):
    if not shutil.which("node"):
        raise ValueError("缺 Node.js，请用 --manual-qa 生成后逐项手验")
    result = subprocess.run(["node", SCRIPTS/"check_guide.cjs", path, page, flat])
    if result.returncode:
        raise ValueError("浏览器验收未通过")


def strict_check(path, trip, as_of):
    guard(path, trip)
    cmd = [sys.executable, str(SCRIPTS/"validate.py"), str(path), "--fail-on-warn"]
    if as_of:
        cmd.extend(["--as-of",as_of])
    report = subprocess.run(cmd, capture_output=True, text=True)
    if report.returncode:
        if report.stdout:
            rules = json.loads(report.stdout)["rules"]
            raise ValueError("，".join(f'{r["id"]} {r["note"]}' for r in rules if r["status"] != "✅"))
        raise ValueError("严格校验未完成，请检查输入数据及核对日期")


def build(path, *, as_of=None, manual_qa=False, markdown=False, local_only=False,
          pages_path=None, dry_run=False):
    path = Path(path).absolute()
    if path.suffix != ".json" or path.name.endswith((".plan.json",".design.json",".prep.json")):
        raise ValueError("请指定本次行程 JSON")
    plan = path.with_suffix(".plan.json")
    if path.is_symlink() or plan.is_symlink():
        raise ValueError("行程与工作文件应在同一项目中，不能通过链接复用其他旅行")
    if not plan.is_file():
        raise ValueError("行程缺同名 .plan.json，按 references/plan-checks.md 核对实际选择")
    design = path.with_suffix(".design.json")
    if design.is_symlink():
        raise ValueError("设计文件不能链接到其他行程")
    companion = path.with_suffix(".prep.json")
    if companion.is_symlink():
        raise ValueError("准备页数据须为本次行程的普通文件")
    inputs = [path, plan, design, companion]
    snapshot = [p.read_bytes() if p.exists() else None for p in inputs]
    trip = json.loads(snapshot[0])
    prep = json.loads(snapshot[3]) if snapshot[3] is not None else None
    if prep is not None or trip.get("edition"):
        if not prep:
            raise ValueError("初版和终版均需同名 .prep.json")
        validate_bundle(trip, prep, json.loads(snapshot[1]))
    duration = str(trip.get("n_days", "")).strip()
    day_count = re.search(r"(\d+)\s*[天日]", duration) or re.fullmatch(r"(\d+)", duration)
    if day_count and int(day_count[1]) != len(trip["days"]):
        raise ValueError("n_days 与实际天数不符")
    if trip.get("edition") != "initial":
        strict_check(path, trip, as_of)
    if trip.get("edition") == "final" and any(d.get("variants") for d in trip["days"]):
        # Validate each alternate, not only the first tab. No shared private path or network write.
        with TemporaryDirectory(prefix="guide-routes-") as folder:
            alt = Path(folder)/"route.json"
            alt.with_suffix(".plan.json").write_bytes(snapshot[1])
            for group, choice, route in other_routes(trip):
                alt.write_text(json.dumps(route, ensure_ascii=False), encoding="utf-8")
                try:
                    strict_check(alt, route, as_of)
                except ValueError as exc:
                    raise ValueError(f"备选 {group}/{choice} 未通过终版复核，{exc}") from exc
    design_path = trip_design(path, trip)
    prefix = "" if path.stem == "trip" else path.stem+"."
    prep_names = [prefix+"prepare.html", prefix+"prepare_offline.html"]
    md, page, offline = render(trip, design_path, markdown=markdown, prep=prep, prepare_name=prep_names[0])
    contents = [page, offline]
    flat = path.with_name("offline_flat.html" if path.stem == "trip" else path.stem+".offline.html")
    outputs = [path.with_suffix(".html"), flat]
    prep_pair = None
    if prep:
        prep_pair = render_preparation(trip, prep, design_path, path.with_suffix(".html").name)
        outputs.extend(path.with_name(n) for n in prep_names)
        contents.extend(prep_pair)
    if markdown:
        outputs.append(path.with_suffix(".md"))
        contents.append(md)
    with TemporaryDirectory(dir=path.parent, prefix=".guide-") as tmp:
        stage = Path(tmp)
        for dest, data in zip(outputs,contents):
            (stage/dest.name).write_text(data,encoding="utf-8")
        if not manual_qa:
            browser_check(path, stage/outputs[0].name, stage/flat.name)
        if snapshot != [p.read_bytes() if p.exists() else None for p in inputs]:
            raise ValueError("生成中输入有变化，请重新读取行程")
        install(stage, outputs)
    # Publishing is a distinct second phase. Keep the local pair on failure.
    if local_only or as_of or manual_qa or not pages.eligible(path, trip):
        print("仅本地生成，未发布。")
        return outputs
    try:
        cfg = pages.settings()
        if not cfg:
            if pages_path or dry_run:
                raise pages.PublicationError("本机没有启用同步的 pages.json")
            print("未配置自动同步，已生成本地成品。")
            return outputs
        public = pages.redact(trip)
        if public != trip:
            _, page, offline = render(public, design_path, markdown=False, prep=prep, prepare_name=prep_names[0])
            with TemporaryDirectory(prefix="guide-public-") as tmp:
                folder = Path(tmp)
                for name, text in (("public.json", json.dumps(public)), ("index.html", page),
                                   ("offline_flat.html", offline)):
                    (folder/name).write_text(text, encoding="utf-8")
                if prep:
                    for name, text in zip(prep_names, prep_pair):
                        (folder/name).write_text(text, encoding="utf-8")
                browser_check(folder/"public.json", folder/"index.html", folder/"offline_flat.html")
        if snapshot != [p.read_bytes() if p.exists() else None for p in inputs]:
            raise pages.PublicationError("发布前输入已变动，请重新生成")
        pages.publish(cfg, page, offline, pages_path, dry_run, prep_pair=prep_pair)
    except pages.PublicationError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise pages.PublicationError("发布配置、公开数据或验收异常，未确认上线") from exc
    return outputs


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", type=Path)
    ap.add_argument("--as-of", help="仅供历史案例测试，真实行程使用当天")
    ap.add_argument("--manual-qa", action="store_true", help="缺浏览器依赖时改由 Agent 逐项手验")
    ap.add_argument("--markdown", action="store_true", help="另存本地 Markdown，不上传")
    ap.add_argument("--pages-path", help="首次指定目录或接管旧页，例如 YYYYMMDD-city")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--local-only", action="store_true", help="仅本地生成，不读取发布配置")
    mode.add_argument("--dry-run", action="store_true", help="只读预览 Pages 变更，不推送")
    args = ap.parse_args()
    try:
        for p in build(**vars(args)):
            print(p)
    except pages.PublicationError as exc:
        ap.exit(3, f"本机文件已保存在 {args.path.absolute().parent}，未确认发布完成。{exc}\n")
    except (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError) as exc:
        ap.error(str(exc))
    if args.manual_qa:
        print("尚未执行浏览器验收，请按 references/user-playbook.md 逐项手验。")


if __name__ == "__main__":
    main()
