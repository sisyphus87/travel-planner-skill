---
name: travel-planner
description: 面向中国大陆行程的旅行规划、行前复核与临场调整 Skill。支持多轮路线取舍、按每日动线选住宿区、OTA 比价与住客差评核查，待用户选定酒店后生成并校验包含路线、餐饮、预算、预订状态、Plan B 和安全提醒的对话版攻略与响应式单文件 HTML。Use when the user asks to plan, optimize, review, update, recheck, or publish a domestic trip itinerary, including requests based on flight, train, hotel, attraction, restaurant, weather, safety, or route details.
---

# Travel Planner

把旅行需求变成可执行、可校验、可继续修改的中国大陆行程。路线讨论、补问和酒店清单都是独立的中间答复，不生成成品。定稿时同时交付可独立使用的对话版攻略与本地单文件 HTML；两者同等重要，并由同一份已校验 JSON 生成。公开分享前依用户明确的分享授权确认范围和隐私影响。

## 先判断这轮需要做什么

从用户已给的条件、选择和已订项目接着做，不重复问。单独查价、问路、比选或临场求助就直接处理。完整新行程按下面的顺序推进，可分多轮，以下规则也适用于个人定制版。

1. **补关键偏好**。只合并询问会改变路线或住宿的缺项。节奏未明时让用户选轻松留白、适中或特种兵式多看，问清兴趣和体力限制。住宿先听每间每晚预算、经济/舒适、连锁/民宿、房间与床型、安静等硬要求。已有答案直接用。
2. **有取舍先选方向**。有限天数存在互斥路线时，简要比较各线的看点、转场时间、体力、季节风险与放弃项，推荐一条并等用户选择。例如云南可比西双版纳雨林与滇西北高原，不能为了全收录硬拼。路线明确就跳过这一问。偏好讨论无需先启动外部服务。
3. **日程草案 → 住宿区域 → 酒店清单**。实查交通和票务后，先给每日大致行程及住区理由。按 [酒店选择](references/hotel-planning.md) 分段列出具体分店、可比价格和真实住客负评，给稳定编号，问用户各段选哪家。**待选时本轮到此结束**，不替用户定店、不渲染、不发布，回复“便宜点”只更新候选。已订、已指定的住宿沿用。仅用户明确委托代选才可自行选定，说明取舍。无住宿需求跳过。选定不等于已预订。
4. **定稿**。全部住宿段有决定后再算早晚通勤、补齐餐饮和预算，按 [内部复核](references/plan-checks.md) 检查再交付。只保留原版攻略结构。候选、负评材料、选择历史、执行顺序和检查报告不进入旅客版 JSON、HTML 源码、静态版或 Markdown。

## 工作原则

1. **实时信息不靠记忆。** 营业时间、闭园、票价、班次、天气、酒店和餐厅状态必须查询；查不到就标注未知或估算，不得伪造来源。
2. **硬事实优先官方。** 开放时间、预约、临时关闭、票务和交通规则以景区、场馆、铁路、航司、政府或运营方为准。
3. **路线必须可行。** POI 要有坐标，主要移动段要有查询所得的方式与时长；字符串 `source` 只是记录，不是外部查询已经发生的证明。
4. **区分事实、体验和估算。** 攻略用于发现候选与软信号，不能覆盖官方硬事实；价格区间必须带来源和查询时间。
5. **最少打扰用户。** 先利用已有信息和工具，只询问会实质改变方案的缺项。
6. **保护隐私。** 不把 API Key 写进 JSON、HTML、URL 或仓库；公开发布前明确提示页面可能暴露城市、日期、酒店和路线。
7. **不擅自改环境。** 除用户已启用的共享小红书服务及其更新外，不自动安装 MCP、浏览器扩展或 CLI；缺能力时说明影响。
8. **定稿时双输出保持一致。** 对话版攻略与 HTML 必须包含相同的核心行程事实；缺少任一输出、仅返回摘要或链接、两者版本不一致，都不算完成。
9. **小红书与高德不可降级（个人定制红线）。** 这两类源出现不可用或降级时，**中止产出并提醒用户**，不要用低质替代（网页摘要、记忆、编造）继续——宁可停下恢复能力，也不交付未经核查的内容。

## 信息源

完整行程默认逐一尝试五类来源，但按平台属性分阶段使用，不做无目的的重复搜索。详细优先级、证据字段与降级策略见 [references/data-sources.md](references/data-sources.md)。

| 阶段 | 来源 | 平台职责 | 必须产出 |
| --- | --- | --- | --- |
| 目的地发现 | 小红书 | 点点 AI 汇总分区、餐饮、排队、景区接驳及拼车经验，Agent 核验原帖和评论 | 候选区域、体验风险和非标准接驳线索 |
| 规则确认 | 官方与运营方 | 确认开放、预约、票务、临时通知、天气和交通规则 | 决定能不能去的硬事实 |
| 路线落地 | 高德地图 | 确认 POI、坐标、距离、路线和通勤时长 | 可执行的地点顺序与移动时间 |
| 餐饮筛选 | 美团攻略 | 围绕已确定区域建立餐厅候选池 | 菜系、预算和用餐场景候选 |
| 交易核对 | 携程等国内 OTA | 核对酒店、机票、火车、门票价格和可订状态 | 价格区间、预订状态与国内入口 |

在 `source_coverage` 中为五个平台各写一项，记录 `status`、`stages`、`purpose`、`checked_at` 和 `source_refs`。无法访问或确实不适用时仍保留该平台项，用 `unavailable` / `not_applicable` 和 `note` 说明原因，不得假装已使用。执行顺序不代表可信度；发生冲突时仍以最新官方结论为准。

大众点评不属于默认主链路。仅在用户明确要求且当前环境已有合规能力时作为补充，不要求安装或绕过反爬。

网页搜索、浏览器、WebFetch 和 MCP 是检索方式，不是信息源。用搜索发现页面后，尽量打开原始官方页并记录它；不要把搜索摘要标成官方来源。

## 进入实查前检查共享小红书 MCP

在 macOS 上，从当前 `SKILL.md` 所在目录执行 `python3 scripts/xhs.py preflight`，Codex、ZCode 和其他可运行脚本的 Agent 都走相同入口。按 [共享服务与升级](references/xhs-shared.md) 处理 JSON 结果。

- 返回 `build_intel` 时，当前 Agent 必须执行 `python3 scripts/xhs.py upgrade <latest>`，从上游稳定标签移植 Intel 适配、测试、切换共享版本。遇补丁冲突按文档修复并复测。返回 `official` 或 `pinned` 时执行同一升级命令。
- 更新失败要告知用户并核验保留版本。预检通过仅代表服务可用。小红书统一走共享入口 `python3 scripts/xhs.py`。先用 `call check_login_status` 确认登录，再按 [小红书研究](references/xhs-research.md) 调用 `research food|transit|area` 让点点整理线索，使用 `call search_feeds` 和 `call get_feed_detail` 核查原帖。**评论区必看**。不要求用户手动跑点点，不另开浏览器或旧端口。登录失效或出现验证挑战立即暂停。
- `setup_required` 表示本机尚未启用。按已获授权配置，无安装授权时先说明。非 macOS 使用宿主现有能力。

## 国内 OTA 与交通

规划、复核酒店、火车、航班或景点门票时，先在本 Skill 目录运行 `python3 scripts/ota.py status`，再按 [国内 OTA 查询与比价](references/domestic-ota.md) 运行 `search hotel|train|flight|ticket`。同一组条件优先查飞猪、同程、携程问道、美团酒旅。火车和航班先用 OTA 查班次、余票和票价，铁路回 12306、航班回航司核实。市内公交、地铁和步行用高德。景区直通车、旅游专线和县际班车先问点点找线索，再向运营方或景区确认。拼车体验、实际上车点和避坑先查小红书原帖与评论。酒旅授权不能冒充美团餐饮实查。

按平台读取结果。缺配置或授权失效时，提示受影响的平台、授权入口和本地 `set-key` 命令，不回显凭据，不要求用户发密钥到聊天。保留已成功的渠道。候选起价、脱敏价、不同入住条件、AI 参考价与指定日期可订价分开列，只在同条件实付已核实时比较高低。

## 能力发现

开始前检查当前环境实际可用的搜索、地图、浏览、文件和 GitHub 能力。按能力而非客户端名称工作：

- 有地图工具：查询 POI、坐标和路线。
- 无地图工具但有合法 API 配置：可用官方 REST 接口。
- 两者都没有：按个人规范暂停需要地图实查的部分，提示恢复高德能力。
- 有网页搜索或浏览能力：查询官方页、OTA 和攻略。
- 某个来源不可用：走合规降级，并在 `source_coverage` 记录状态、替代方法和影响，不伪造已使用痕迹。

不要假设具体工具前缀、数量或安装路径。只有用户主动要求配置环境时，才读取 [references/setup-guide.md](references/setup-guide.md)。

## 标准流程

### 1. 归一化需求

收集并确认：

- 目的地、日期、人数和出发地；
- 已订交通与酒店；
- 必去/不去、预算、节奏、饮食禁忌、步行能力；
- 老人、儿童、无障碍、行李和返程缓冲等约束。

细枝末节可以说明假设。影响路线方向、行程强度或住宿选择的缺项按开头的多轮规则处理。

### 2. 五源分阶段研究

先研究目的地与交通可行性。核对已订班次、跨城衔接和末班，再核对官方开放、门票与预约窗口，排出每日草案。用高德估算不同住区的通勤，查 OTA 价格与住客评价，待用户选定后重算实际路线。最后围绕用餐时段和位置筛选餐厅，回查门票、交通、住宿和费用。

交付前回到官方、高德和 OTA 复核最易变化的开放、路线、价格与可售状态。小红书和美团只重查会影响当前选择的体验信号。

为易变事实保存 `source`、`source_ref`、`checked_at`，并在顶层 `rechecks` 安排 `recheck_at`。无法核验时写 `unknown`，不要伪装成已验证，也不要让估算价格通过严格校验。

### 3. 建候选池并排日程

用攻略发现区域和候选，用地图确认位置，用官方页确认可用性。安排时：

- 每天围绕一个主区域或清楚的转场逻辑；
- 先放时间固定、必须预约的项目；
- 控制每日 POI 数量和步行强度；
- 午晚餐靠近当日区域或明确成为路线一站；
- 最后一日从返程时间倒排，保留安检、取行李和拥堵缓冲。
- 为天气敏感或可能临时关闭的日程写结构化 `plan_b`：触发条件、替代安排和路线影响；
- 按同行人、天气、海拔、夜间交通、行李和返程风险生成具体 `safety_notes`，避免通用套话。

酒店选择与换住判断见 [references/hotel-planning.md](references/hotel-planning.md)，整体编排细节见 [references/planning.md](references/planning.md)。

### 4. 选择完成后写旅客版数据

以 [references/trip-schema.json](references/trip-schema.json) 为核心结构。至少包含：

- `trip_name`、`city`、`date_range`、`party_size`；
- 酒店名称与坐标；
- 每日 `day`、`date`、`region`、`center`、`pois`；
- POI 的序号、时间、停留时长与坐标；
- `transports` 的端点、方式、时长与来源；
- 主餐厅坐标和价格；
- 带 `priority`、`status`、`deadline`、`id_required` 的 `prebook`；
- 五类平台完整且不重复的 `source_coverage`；
- 结构化 `plan_b`、`safety_notes`、`rechecks`、预算和关键提醒。

不要用 `scripts/seed_prices.py` 生成的演示估算冒充实时调研结果。该脚本只用于旧数据迁移和模板演示。

### 5. 校验并修正

由 Agent 按 [内部复核](references/plan-checks.md) 维护独立的 `trip.plan.json`，只根据真实回复登记选择。新行程及增量定稿依次运行以下命令，任一步未通过先修正。用户无需填表。

```bash
python3 scripts/check_plan.py trip.json
python3 scripts/validate.py trip.json --pretty --fail-on-warn
```

失败或警告时先修数据，再继续。规则含义见 [references/validation-rules.md](references/validation-rules.md)。此外人工检查用户禁忌、近期临时通知和来源是否真实访问过。

如需补酒店早晚通勤，必须显式选择输出方式：

```bash
python scripts/add_hotel_legs.py trip.json --output trip-with-hotel-legs.json
# 或明确接受覆盖
python scripts/add_hotel_legs.py trip.json --in-place
```

V12 会阻止缺失或过期的关键复核项。测试历史/未来日期时可显式传 `--as-of YYYY-MM-DD`，但真实交付默认使用今天。

### 6. 渲染双输出

```bash
python scripts/render_markdown.py trip.json -o trip.md
python scripts/render_html.py assets/template.html trip.json -o trip.html
python3 scripts/check_plan.py trip.json --html trip.html --markdown trip.md
```

交互版默认内联山水插图和亮色样式。旧稿换肤、生成静态展开版或项目层注入清单后，按[个人交付配方](references/user-playbook.md)使用 `python3 scripts/style_guide.py 原稿.html -o 新版.html`，保留原文件和全部已有组件。只调整审美时无需重排行程、更新报价或发布。

对话版必须直接使用 `trip.md` 的内容，不要另写一份可能漂移的攻略。打开 HTML 检查标题、日期、地图、五类信息源覆盖、预订状态、Plan B、安全提醒、行前复核、预算和移动端布局。高德 Web Key 只允许用户在页面内输入并保存到当前设备；不得通过 `?k=` 参数传递。

### 7. 生成对话版攻略

把 `trip.md` 的完整内容放进对话，确保无需打开附件也能使用，至少包含：

- 行程概览、关键假设和待核验项；
- 每日时段、POI 顺序、区域和主要交通；
- 餐饮安排、预算区间、预约事项和 Plan B；
- 与老人、儿童、天气、末班车或返程有关的安全提醒。

不要只回复“已生成 HTML”、文件链接或改动摘要来代替对话版攻略。

### 8. 双交付或额外发布

在同一次最终回复中同时提供对话版攻略与 HTML 文件。JSON 是两种输出的唯一数据源和后续修改底稿，可一并提供，但不能替代任一用户可见输出。

用户明确要求公开链接时，把链接作为 HTML 文件之外的额外交付：

1. 提示城市、日期、酒店和路线可能公开；
2. 确认发布仓库、可见性和目标路径；
3. 发布后实际打开链接验证；
4. 只返回经过验证的链接。

公开发布失败时仍交付对话版攻略与 HTML 文件，不让托管能力阻塞规划结果。

部署细节见 [references/deployment.md](references/deployment.md)。

## 行前复核与临场调整

根据首日日期自动选择核对强度：

- 距出发超过 7 天：保留当前证据，并安排每类易变事实的 `recheck_at`；
- 距出发 7 天内：重新查询开放/预约、主要路线、末班、可售状态和未付款价格；
- 距出发 1 天内：再查逐小时天气、预警、临时闭馆和机场/车站路线；
- 用户说“今天”“明天”或现场发生变化：只重算受影响日期，立即给出触发条件明确的替代方案。

细则见 [references/recheck-and-safety.md](references/recheck-and-safety.md)。这不是后台定时任务；每次 Skill 被调用时根据当前日期执行。

## 增量修改

用户后续改酒店、日期、航班或 POI 时，不要重做无关部分：

1. 读取现有 JSON 与本地决策记录。改日期、换片区或酒店不可用时，只重新比选受影响的住宿段，等用户选定再定稿。现场赶车或临时避险先答当下处置，不等整本重排；
2. 找出受影响的日期、路线、价格和预订项；
3. 只重新查询会失效的事实；
4. 按内部复核表检查旧值残留和相邻日影响，重跑两项校验；
5. 重新生成 Markdown 与 HTML；
6. 直接使用最新 Markdown 作为完整对话版攻略；
7. 在同一回复中重新交付两种最新输出；
8. 已发布且用户要求同步时，再更新同一页面。

如果来源出现冲突，保留官方结论，并在说明里记录冲突与取舍。

## 个人定制规范（sisyphus87）

在标准流程之上叠加以下定制，冲突时以定制为准：

- **检索红线**：小红书与高德不可降级。点点负责归纳，Agent 负责核对原帖、读评论和确认硬事实（见 [references/user-playbook.md](references/user-playbook.md) 与 [references/xhs-research.md](references/xhs-research.md)）。
- **美食推荐**：每餐 1-2 个就近推荐（小红书甄别 + 高德评分双核），早餐"合适且近"才推，景区内可不推（见 [references/meal-recommendations.md](references/meal-recommendations.md)）。
- **双版本交付（强制）**：仅最终交付时同时产出交互版与静态展开版，各按其版式规范——交互版（行动清单 + 攻略穿插 + 亮色锁定 + 隐藏行程信息悬浮按钮 + **在已授权的分享范围内发布 GitHub Pages 并返回验证链接**）与静态展开版（零 JS、节点全带 📍导航、只留每日行程 + 预算），版式基准、Pages 发布流程与工程纪律（改前归档、断言先行、fresh read、火车段入车站 POI）见 [references/user-playbook.md](references/user-playbook.md)。

## 资源索引

- [data-sources.md](references/data-sources.md)：五类信息源、优先级和证据规范
- [planning.md](references/planning.md)：行程编排方法
- [hotel-planning.md](references/hotel-planning.md)：酒店与换住策略
- [validation-rules.md](references/validation-rules.md)：V0–V13 校验规则（含 V12 时效性）
- [recheck-and-safety.md](references/recheck-and-safety.md)：行前复核、临场调整与安全提醒
- [deployment.md](references/deployment.md)：本地交付与可选发布
- [setup-guide.md](references/setup-guide.md)：用户明确要求时的能力配置
- [amap-mcp-usage.md](references/amap-mcp-usage.md)：高德查询与路线字段
- [xhs-research.md](references/xhs-research.md)：小红书软信号（含点点 AI、评论区甄别、不降级红线）
- [meituan-guide-research.md](references/meituan-guide-research.md)：美团餐厅候选
- [user-playbook.md](references/user-playbook.md)：个人定制总纲（检索红线、双版本版式、工程纪律）
- [meal-recommendations.md](references/meal-recommendations.md)：美食推荐规范（每餐 1-2、就近原则、甄别广告）
