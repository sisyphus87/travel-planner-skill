#!/usr/bin/env python3
"""Check a traveller's manual handoff. Never publish, book, or mutate the source."""
from __future__ import annotations

import argparse
from datetime import datetime
import json
import os
from pathlib import Path

from trip_bundle import expect, obj, seq, unique, validate_prep


def text(value, limit=1000):
    expect(isinstance(value, str) and len(value) <= limit and "\x00" not in value, "反馈文字缺失或过长")
    return value


def review(trip, prep, data):
    """Treat user prose as data. Resolve all identifiers using the current public input."""
    choices = validate_prep(trip, prep)
    obj(data, "format trip_id revision exported records answers handled feedback")
    expect(data["format"] == "travel-feedback/1", "请使用行前反馈文件，不要传设备备份")
    expect(data["trip_id"] == prep["trip_id"] and data["revision"] == prep["revision"],
           "行程或版本不一致，请人工比较两个版本后再合并")
    stamp = datetime.fromisoformat(text(data["exported"], 40).replace("Z", "+00:00"))
    expect(stamp.tzinfo is not None, "请保留反馈的时区")
    groups = {g["id"]: g for g in prep["groups"]}
    expect(set(unique(seq(data["records"], "records"))) == choices.keys(), "反馈缺少选择或有多余项目")
    records = {r["id"]: r for r in data["records"]}

    def is_active(item):
        for k, valid in item.get("when", {}).items():
            r = records[k]
            if (r["status"] == "skip" or (r["choice"] or groups[k]["preferred"]) not in valid
                    or not is_active(groups[k])):
                return False
        return True

    pending, conflicts, verify, result = [], [], [], []
    for key, g in groups.items():
        r = records[key]
        obj(r, "id choice status note active title selected_title")
        decision = r["status"]
        expect(decision in ("pending", "selected", "booked", "skip"), "反馈状态无效")
        expect(decision != "booked" or g["category"] != "玩法", "玩法不能标记成订单")
        expect(decision != "skip" or not g.get("branch"), "行程切换项不支持略过")
        custom = r["choice"] == "__other__" and not g.get("branch") and g["category"] != "玩法"
        expect((custom or r["choice"] in choices[key]) if decision in ("selected", "booked") else r["choice"] == "",
               "选择与预订状态不符")
        opt = next((o for o in g["options"] if o["id"] == r["choice"]), {})
        if custom:
            opt = {"title": "另有安排"}
        expect(r["title"] == g["title"] and r["selected_title"] == opt.get("title", ""),
               "选项名称与原稿不一致")
        active = is_active(g)
        expect(r["active"] is active, "条件与实际路线不符")
        if not active and decision == "booked":
            conflicts.append(key)
        if active and decision == "pending":
            pending.append(key)
        note = text(r["note"])
        if (custom or opt.get("prep_only") or (active and decision == "selected" and g["category"] != "玩法")
                or (decision == "booked" and not note.strip())):
            verify.append(key)
        result.append({**r, "use_date": g["use_date"], "end_date": g.get("end_date"),
                       "note": note, "category": g["category"]})
    questions = {q["id"]: q for q in prep["questions"] if is_active(q)}
    expect(set(unique(seq(data["answers"], "answers"))) == questions.keys(), "问题清单与当前版本不符")
    unanswered = []
    for row in data["answers"]:
        obj(row, "id title text")
        expect(row["title"] == questions[row["id"]]["title"], "反馈问题标题不一致")
        if not text(row["text"]).strip():
            unanswered.append(row["id"])
    required = [key for key in unanswered if questions[key].get("required")]
    handled = seq(data["handled"], "handled")
    allowed = {v["id"] for v in prep["events"] if is_active(v) and
               ("group" not in v or (records[v["group"]]["status"] != "skip" and is_active(groups[v["group"]])))}
    expect(len(handled) == len(set(handled)) and set(handled) <= allowed, "日历事项不匹配")
    return dict(kind="private_review", trip_id=prep["trip_id"], revision=prep["revision"],
                exported=data["exported"], records=result, pending=pending, verify=verify, conflicts=conflicts,
                unanswered=unanswered, pending_questions=required,
                feedback=text(data["feedback"], 3000), answers=data["answers"], handled=handled,
                instruction="仅供人工核对。已选不等于已订，提醒已处理不证明出票。按票面、日期与反馈核实后再更新原稿。")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("trip", type=Path)
    cli.add_argument("feedback", type=Path)
    cli.add_argument("--out", type=Path, help="新建本机私有核对文件，不覆盖现有资料")
    args = cli.parse_args()
    try:
        paths = (args.trip, args.trip.with_suffix(".prep.json"), args.feedback)
        expect(all(p.is_file() and not p.is_symlink() and p.stat().st_size < 12*1024*1024 for p in paths),
               "输入应为同次行程的普通 JSON 文件")
        result = review(*(json.loads(p.read_text(encoding="utf-8")) for p in paths))
        if args.out:
            expect(args.out.name.endswith(".review.json"), "只写入新的 .review.json 私有文件")
            with os.fdopen(os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
        print("待选择",len(result["pending"]),"待核对",len(result["verify"]),"改线后旧预订",len(result["conflicts"]))
        print("未答问题", len(result["unanswered"]), "其中影响定稿", len(result["pending_questions"]))
        print("原始行程未修改，未创建或变更任何订单。")
    except (OSError, TypeError, AttributeError, KeyError, ValueError, RecursionError) as exc:
        cli.error(str(exc) if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError)
                  else "反馈不完整、目标已存在或文件不可用，未修改行程")


if __name__ == "__main__":
    main()
