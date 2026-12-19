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

from hiking import route_maps
from process_env import child_env
from check_plan import guard, verify_outputs
from render_html import inject_trip_data
import publish_pages as pages
import guide_preview as preview
from render_offline import render_offline
from style_guide import ASSETS, trip_design
from trip_bundle import other_routes, render_preparation, validate_bundle

SCRIPTS = Path(__file__).resolve().parent


def render(trip, design=None, *, markdown=True, prep=None, prepare_name="prepare.html", maps=None):
    """Keep the original in-memory (text, page, flat) API for custom renderers."""
    template = (ASSETS/"template.html").read_text(encoding="utf-8")
    with route_maps({} if maps is None else maps):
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
    history = outputs[0].parent/"_history"/datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    if any(p.is_symlink() or (p.exists() and not p.is_file()) for p in outputs):
        raise ValueError("目标须为普通文件")
    old = [p for p in outputs if p.exists()]
    outputs = [p for p in outputs if not p.exists() or p.read_bytes() != (stage/p.name).read_bytes()]
    if not outputs:
        return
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
    result = subprocess.run(["node", SCRIPTS/"check_guide.cjs", path, page, flat], env=child_env("node", "browser"))
    if result.returncode:
        raise ValueError("浏览器验收未通过")


def strict_check(path, trip, as_of):
    guard(path, trip)
    cmd = [sys.executable, str(SCRIPTS/"validate.py"), str(path), "--fail-on-warn"]
    if as_of:
        cmd.extend(["--as-of",as_of])
    report = subprocess.run(cmd, capture_output=True, text=True, env=child_env("python"))
    if report.returncode:
        if report.stdout:
            rules = json.loads(report.stdout)["rules"]
            raise ValueError("，".join(f'{r["id"]} {r["note"]}' for r in rules if r["status"] != "✅"))
        raise ValueError("严格校验未完成，请检查输入数据及核对日期")


def previous_edition(path, trip_id):
    """Only a generated local roadbook of this trip qualifies for legacy rebuilds."""
    page = path.with_suffix(".html")
    try:
        if not trip_id or page.is_symlink() or not page.is_file() or page.stat().st_size > pages.LIMIT:
            return False
        previous = pages.embedded(page.read_text(encoding="utf-8"))
        return isinstance(previous, dict) and previous.get("trip_id") == trip_id
    except (OSError, ValueError, pages.PublicationError):
        return False


def build(path, *, as_of=None, manual_qa=False, markdown=False, local_only=False,
          pages_path=None, dry_run=False, reviewed=False):
    if reviewed and (manual_qa or local_only or as_of or markdown):
        raise ValueError("手验确认仅用于正式网页，不能与本地、历史、文字稿或待手验选项并用")
    if dry_run and (manual_qa or local_only or as_of):
        raise ValueError("发布预览不能与本地、历史或待手验选项并用")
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
    if design.exists():
        theme = json.loads(design.read_text(encoding="utf-8"))
        if not isinstance(theme, dict):
            raise ValueError("设计文件格式不正确")
        art = theme.get("art")
        if art is not None:
            if not isinstance(art,str) or Path(art).name != art or not art or (path.parent/art).is_symlink():
                raise ValueError("封面必须为同目录普通文件")
            image = path.parent/art
            if not image.is_file() or image.stat().st_size > 3_000_000:
                raise ValueError("封面文件不存在或过大")
            inputs.append(image)
    snapshot = [p.read_bytes() if p.exists() else None for p in inputs]
    trip = json.loads(snapshot[0])
    work = json.loads(snapshot[1])
    # Older private plans sometimes keep a free-form evidence list.
    evidence = work.get("hike_evidence")
    terrain = evidence.get("terrain") if isinstance(evidence, dict) else None
    maps = terrain.get("maps", {}) if isinstance(terrain, dict) else {}
    if not isinstance(maps, dict):
        raise ValueError("户外图索引须按路线名组织")
    if maps and (not trip.get("trip_id") or trip.get("trip_id") != work.get("trip_id")):
        raise ValueError("户外图资料与当前行程不匹配")
    prep = json.loads(snapshot[3]) if snapshot[3] is not None else None
    if prep is not None or trip.get("edition"):
        if not prep:
            raise ValueError("初版和终版均需同名 .prep.json")
        # Fresh, real trips default to full research even if the scope was accidentally omitted.
        if ("research_scope" not in work and not as_of and
                not any(trip.get(k) for k in ("example", "demo", "draft")) and
                not previous_edition(path, trip.get("trip_id"))):
            work = dict(work, research_scope="full")
        validate_bundle(trip, prep, work)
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
            for group, choice, route in other_routes(trip, prep):
                alt.write_text(json.dumps(route, ensure_ascii=False), encoding="utf-8")
                try:
                    strict_check(alt, route, as_of)
                except ValueError as exc:
                    raise ValueError(f"备选 {group}/{choice} 未通过终版复核，{exc}") from exc
    design_path = trip_design(path, trip)
    prefix = "" if path.stem == "trip" else path.stem+"."
    prep_names = [prefix+"prepare.html", prefix+"prepare_offline.html"]
    flat = path.with_name("offline_flat.html" if path.stem == "trip" else path.stem+".offline.html")
    outputs = [path.with_suffix(".html"), flat]
    if prep:
        outputs.extend(path.with_name(n) for n in prep_names)
    if markdown:
        outputs.append(path.with_suffix(".md"))
    eligible = not (local_only or as_of or manual_qa) and pages.eligible(path, trip)
    if reviewed and not eligible:
        raise ValueError("手验确认只适用于可公开的正式项目")
    cacheable = eligible and not reviewed and not markdown
    key = preview.fingerprint(path, snapshot, outputs) if cacheable else None
    contents = preview.load(path, key, len(outputs)) if key else None
    reused = contents is not None
    if not reused:
        md, page, offline = render(trip, design_path, markdown=markdown, prep=prep, prepare_name=prep_names[0], maps=maps)
        contents = [page, offline]
        if prep:
            contents.extend(render_preparation(trip, prep, design_path, path.with_suffix(".html").name))
        if markdown:
            contents.append(md)
    page, offline = contents[:2]
    prep_pair = tuple(contents[2:4]) if prep else None
    if reviewed:
        if any(p.is_symlink() or not p.is_file() or p.read_bytes()!=data.encode()
               for p,data in zip(outputs,contents)):
            raise ValueError("已手验文件与当前输入或模板不一致，请重新生成并手验整套页面")
        if pages.redact(trip) != trip:
            raise ValueError("手验成品仍需脱敏，请用公开副本重新生成并验收")
    else:
        with TemporaryDirectory(dir=path.parent, prefix=".guide-") as tmp:
            stage = Path(tmp)
            for dest, data in zip(outputs,contents):
                (stage/dest.name).write_text(data,encoding="utf-8")
            if reused:
                print("输入、模板及成品摘要一致，复用刚验收的预览。")
            elif not manual_qa:
                browser_check(path, stage/outputs[0].name, stage/flat.name)
            if snapshot != [p.read_bytes() if p.exists() else None for p in inputs]:
                raise ValueError("生成中输入有变化，请重新读取行程")
            if not dry_run:
                install(stage, outputs)
    # Publishing is a distinct second phase. Keep the local pair on failure.
    if not eligible:
        if dry_run:
            raise ValueError("私密或测试资料不进行发布预览，未替换本地文件")
        print("仅本地生成，未发布。")
        return outputs
    try:
        cfg = pages.settings()
        if not cfg:
            if pages_path or dry_run or reviewed:
                raise pages.PublicationError("本机没有启用同步的 pages.json")
            print("未配置自动同步，已生成本地成品。")
            return outputs
        public = pages.redact(trip)
        if public != trip:
            _, page, offline = render(public, design_path, markdown=False, prep=prep, prepare_name=prep_names[0], maps=maps)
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
        if key and key != preview.fingerprint(path, snapshot, outputs):
            raise pages.PublicationError("生成期间模板或校验程序已变更，请重新预览")
        pages.publish(cfg, page, offline, pages_path, dry_run, prep_pair=prep_pair)
        try:
            if dry_run:
                if key and public == trip and not reused:
                    preview.save(path, key, contents)
                return []
            preview.discard(path)
        except OSError:
            print("临时预览不可用，下次重新验收。", file=sys.stderr)
            if dry_run:
                return []
    except pages.PublicationError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        raise pages.PublicationError("发布配置、公开数据或验收异常，未确认上线") from exc
    return outputs


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("path", type=Path)
    ap.add_argument("--as-of", help="仅供历史案例测试，真实行程使用当天")
    ap.add_argument("--reviewed", action="store_true", help="手验后核对同源配套文件并按授权发布，不替换文件")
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
        msg = "预览未替换本地成品。" if args.dry_run else "未确认发布完成。"
        ap.exit(3, f"{msg}{exc}\n")
    except (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError) as exc:
        ap.error(str(exc))
    if args.manual_qa:
        print("尚未执行浏览器验收，请按 references/user-playbook.md 逐项手验。")


if __name__ == "__main__":
    main()
