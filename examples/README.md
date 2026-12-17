# 用内置样例试跑

仓库中的 `chengdu-2026-09-18.json` 是历史测试数据，只用于检查生成器和页面。以下命令在临时目录中创建一份示例工作文件，不会改动原样例，也不会访问旅行平台。

## 一次生成两版 HTML

在 Skill 根目录执行以下命令。示例中的住宿选择仅适用于这份测试数据。真实行程由 Agent 按[实际选择](../references/plan-checks.md)记录。

```bash
demo_dir="$(mktemp -d)"
cp examples/chengdu-2026-09-18.json "$demo_dir/trip.json"
cat > "$demo_dir/trip.plan.json" <<'JSON'
{
  "kind": "private_plan",
  "pending_decisions": [],
  "stay_choices": [
    {"in":"2026-09-18", "out":"2026-09-20", "basis":"selected", "name":"春熙路亚朵酒店"}
  ]
}
JSON
python3 scripts/build_guide.py "$demo_dir/trip.json" --as-of 2026-08-24
```

终端会打印 `trip.html` 和 `offline_flat.html` 的路径。`--as-of` 会禁用上传。如需同时导出本地 `trip.md`，加 `--markdown`。默认浏览器验收需要 Node.js、Playwright 和 Chrome 或 Chromium。缺少浏览器依赖时，可在最后一条命令末尾加 `--manual-qa`，随后按[验收步骤](../references/user-playbook.md#guide-qa)手动检查。

`--as-of` 只用于冻结历史样例的核对日期。真实行程使用当天日期，按[数据结构](../references/trip-schema.json)记录本次五类来源、预订状态、Plan B、安全提醒和复核时间。

## 单独排查数据和导航

```bash
python3 scripts/validate.py examples/chengdu-2026-09-18.json --pretty --fail-on-warn --as-of 2026-08-24
python3 scripts/test_day_route_urls.py examples/chengdu-2026-09-18.json
```

## 文件命名

新行程建议单独建目录，使用 `trip.json` 和 `trip.plan.json`。如果使用自定义名称，比如 `route.json`，相应工作文件为 `route.plan.json`，可选设计文件为 `route.design.json`，默认输出为 `route.html` 和 `route.offline.html`。

## 安全与来源

- 不在示例中保存真实用户隐私或未公开行程；
- 不写入高德 Key，地图 Key 由浏览者在 HTML 页面内填写；
- 价格与路线的 `source` 应对应实际查询；
- `source_coverage` 应包含五个平台各一项，并记录实际阶段、用途和证据链接；
- `demo-estimate`、`note-derived` 等演示值不会通过严格校验。

## 路书和行前准备

[配套流程](../references/preparation.md)的匿名演示使用虚构地点和金额，只用于网页验收，不作为旅行建议。在临时目录新增私有计划，原样例保持只读。

```sh
demo_dir="$(mktemp -d)"
cp examples/paired/trip.json examples/paired/trip.prep.json "$demo_dir/"
printf '%s\n' '{"trip_id":"example-paired","kind":"private_plan","pending_decisions":["住处和玩法待选"]}' > "$demo_dir/trip.plan.json"
python3 scripts/build_guide.py "$demo_dir/trip.json" --local-only
```

用 `trip.html` 和 `prepare.html` 查看交互，另存 `offline_flat.html` 和 `prepare_offline.html` 测试断网。跨页状态应在同源网页验证，文件预览的浏览器存储可能相互隔离。
