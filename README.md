# Travel Planner · 国内自由行规划

一款给 Codex、ZCode 等 AI Agent 使用的旅行规划 Skill。先和你商量去哪儿、住哪儿，选好再把车次、门票、餐馆和预算排到每天。途中遇到航班改点、景区闭馆，也可以接着原行程调整。

**完整攻略从初版就有两个托管入口。** 在[行前准备](references/preparation.md)选好机酒、看购票和预约日历，出发后用路书切换方案、看天气地图和记账。两份无脚本离线 HTML 单独保存。开启 [GitHub Pages 同步](references/deployment.md)后，定稿和修改都会更新原链接。可另配 [Cloudflare Pages 备用站](references/deployment.md#cloudflare-pages-备用站)，也支持[私有仓库同步、仅分享 Cloudflare](references/deployment.md#私有仓库与公开路书)。

[核心能力](#核心能力) · [检索平台一览](#检索平台一览) · [试着这样聊](#试着这样聊) · [酒店比价](#酒店怎么选) · [交通与吃饭](#交通与吃饭) · [行程调整](#定稿与改行程) · [生成路书](#生成路书) · [安装与配置](#安装与配置) · [模块与提示词](#模块与提示词维护)

## 核心能力

| 你现在需要什么 | 这轮能拿到什么 | 具体规则 |
| --- | --- | --- |
| 时间有限，路线只能二选一 | 比较看点、转场和体力成本，选好方向再排日程 | [路线取舍](planning-guide.md#choices) |
| 选住区、挑酒店 | 按每日首末站比较通勤，列分店、可比总价和住客负评，待选项目进入行前准备 | [选店](references/hotel-planning.md) |
| 核对车票、航班、门票、接驳 | 查可订条件和价格，回到运营方核规则，衔接到实际车站和入口 | [比价](references/domestic-ota.md) · [交通](references/xhs-research.md#交通分工) |
| 徒步、登山、穿越和户外骑行 | 徒步先查两步路，户外骑行先查行者。资料不足时两者都备选六只脚。按路线区分实测、规划和点位，离线图保留节点与推荐理由 | [户外路线与轨迹](references/hiking.md) |
| 要不要自驾、在哪里取还车 | 按门到门耗时、驾驶负担和接驳比较全程租、分段租与不租车，选定后写入时间线和导航 | [租车网点与接驳](references/rental.md) |
| 找顺路餐厅、逛本地美食 | 先看全城风味、吃法和精选攻略，同菜可比多店，每日餐厅另按路线安排 | [餐饮](references/meal-recommendations.md) |
| 天气变化、闭馆、换酒店 | 提供当下可行的调整，复查受影响的交通、预约和费用 | [天气](references/weather.md) · [变更](references/multi-turn-protocol.md) |
| 多套方案一起选 | [多路线对照](references/comparison.md)按日历日期对齐各线，点地点直达当天。另可打包离线文件和准备给家人的简短说明 | [对照页生成器](scripts/compare_guides.py) |
| 定稿或只改外观 | 初版和终版各交付路书与行前准备，两者均配离线文件。仅换肤时保留原件、行程和交互 | [生成](#生成路书) · [设计](references/visual-design.md) |

## 检索平台一览

下表列出默认分工，方便判断每项结论从哪里来。**脚本查询**走本地工具，**网页核验**由 Agent 打开原页面，可能需要单独登录。只报告本次成功查到的内容。

| 检索功能 | 默认 OTA 或平台 | 查询方式与核实范围 |
| --- | --- | --- |
| 酒店房价和可订房型 | 先查同程程心，再并行查飞猪、美团酒旅、携程问道 | [`search hotel`](references/domestic-ota.md#查询) 先查候选。单家未收录或未返回不影响保留其他来源的酒店、民宿。飞猪的房间数、入住人数、早餐、退改和税费需到分店页面补核。只比较已核实的同条件含税实付 |
| 酒店住客评价 | 携程、同程、飞猪、美团等分店点评页，先选一家 | [逐店读近期中差评和追评](references/hotel-planning.md)。证据不足再补查，转载去重。不为查评论重复调用报价接口，看不到正文标「负评未核实」 |
| 火车票 | 飞猪 → 同程程心 → 携程问道 | [`search train`](references/domestic-ota.md#查询) 逐家查直达和换乘，有候选即停。只看中转加 `--transfer-only`。售票窗口、改签与停运回铁路 12306 核实 |
| 机票 | 并行查飞猪、同程程心、携程问道 | [`search flight`](references/domestic-ota.md#查询) 查航班、舱位和价格。行李、退改与航变回航司核实 |
| 景区门票 | 美团酒旅优先，按需再查飞猪 → 同程程心 → 携程问道 | [`search ticket`](references/domestic-ota.md#查询) 美团有可用候选即停。分清单票、优惠票、联票和单独服务。开放日、预约、放票及优惠回景区或场馆官方渠道核实 |
| 目的地、玩法与避坑 | 小红书点点 AI、独立原帖及评论，景区和文旅部门公告 | [点点初筛，再读原帖](references/xhs-research.md)，核对季节、排队和施工。临时关闭与管制以官方通知为准 |
| 租车网点 | 高德地图查神州租车、一嗨租车、哈啰租车 | [附近网点查询](references/rental.md) 提供门店全名、地址、直线距离与导航。营业、接驳及异地还车需另核，不查租价、不估费 |
| 住区、景点定位与市内交通 | 高德地图、当地公交和地铁运营方 | [高德 MCP 或官方 REST](references/amap-mcp-usage.md) 查具体入口、坐标和分段耗时。首末班及临时变化查运营方 |
| 景区专线、县际班车和拼车 | 小红书点点 AI、原帖与评论、高德、车站或运营方 | [接驳核查](references/xhs-research.md#交通分工) 区分方向和上车点，核对班次与末班。拼车经验只作线索 |
| 餐厅、特色菜和排队 | 小红书、美团攻略、高德地图、餐厅公开菜单 | [按分店筛选](references/meal-recommendations.md)，查实访评价、人均、营业时间和绕路成本。美团酒旅授权不含餐饮实查 |
| 点评榜单或店级信号 | 大众点评 | [按需补充](references/dianping-research.md)，仅在用户明确要求且已有合规访问能力时使用 |
| 天气、降水与预警 | 和风天气、高德天气、中央及当地气象台 | [天气脚本](references/weather.md) 用和风查点位预报和预警，用高德对照区县天气。预警缺失或信息冲突时另查官方发布，山路封闭和索道运行查景区 |

OTA 脚本只查商品与班次，不下单。用户指定渠道时只查相应可用平台。火车和门票不并发。遇限额、缺授权、超时或无候选时才按顺序换平台。酒店和机票仍跨平台比价。没有返回不代表酒店不存在或库存售罄。详见[授权与返回状态](references/domestic-ota.md)。

## 试着这样聊

> **你**　带爸妈去云南玩六天，想轻松一点。西双版纳的雨林和大理、丽江的高原风景都喜欢，怎么选？

Agent 会先问清出发地、日期和体力限制，再比较两条路线的转场时间、海拔、步行强度，以及各自要放弃的体验。选定方向后才开始排每天的行程。

> **你**　选雨林线。想少换酒店，每晚 400 元以内，双床房，最怕晚上吵。

Agent 会根据每天第一站和最后一站圈出合适的住区，列出具体分店、房价和住客反复提到的问题。**这轮停在酒店清单，等你选。**

> **你**　第二家离夜市太近，换一家安静的。最后一天的航班提前了两小时，帮我看看上午还能去哪儿。

保留已选安排，只重筛受影响的酒店。从新航班的起飞时间倒推取行李、去机场和安检要留多久，再决定上午的景点要不要删。

## 酒店怎么选

每段连续住宿通常给 **2–4 家**候选。已订或指定的酒店直接沿用，也可以明确让 Agent 代选。选中酒店不会触发预订或付款。

| 你关心的事 | Agent 怎么查 |
| --- | --- |
| 住市中心，还是住车站旁？ | 用高德比较到首站、从末站回酒店和往返车站的耗时。换酒店还要算上退房、寄存和搬行李的时间。 |
| 同一家店，哪边订划算？ | 先查[适用平台](#检索平台一览)，对齐分店、日期、人数、间数、房型、床型、早餐和退改条件，再比含税总价。起价、参考价和脱敏价单列。 |
| 高分酒店会不会很吵？ | 先看一家有近期住客原文的分店页面，证据不足或有冲突时再补查。区分个别抱怨、多位住客反复提到的问题，以及整改后的反馈。 |

例如，临街房反复有人提到夜市噪声，背街房却没出现同类反馈，选房时就值得单独确认朝向。若平台只显示差评数量，清单会注明「负评未核实」。查价授权和查看点评可能需要分别登录。

[住区与分店选择](references/hotel-planning.md) · [四平台查询与比价](references/domestic-ota.md)

## 交通与吃饭

### 怎么坐车

- **火车和飞机**用国内旅行平台查班次、换乘和价格，再向 12306 或航司核对售票状态和规则。
- **公交、地铁和步行**用高德算路线与耗时，运营方确认首末班和临时调整。
- **景区直通车、旅游专线和县际班车**先从小红书找线路别名和上车点，再向车站、景区或运营方核实班次与票价。拼车体验、集合点变动和容易走错的出口重点看乘客原帖与评论。

### 顺路吃什么

假设午饭前正好逛到昆明翠湖，Agent 会让小红书点点 AI 汇总附近云南菜馆，按分店去重，标出疑似推广、食客分歧和替代选择。如果当前版本没有点点工具，Agent 会直接搜索笔记。入围店还要查多篇独立实访笔记，**评论区必看**。点点只给了店名或标题时，就按这些线索回查原帖。

再用高德核对具体分店、评分、人均、营业时间和绕路成本。每餐通常留一家主推、至多一家备选。早餐只推荐够近且赶得上的店，景区内可以自理。

### 一座城有哪些值得尝的风味

点「每日行动清单」右侧的 **本地美食**，按城市和类别浏览全城风味。先在小红书查城市美食、实访和评论，选出有用的攻略原帖。风味卡讲口感、点单或挑选方法，鲜果和摊食也可独立收录。同一道菜可并列几家店，比较招牌、街区和排队差异。只有具体分店坐标明确时才显示高德导航。

每日餐卡仍在原来的时间线上。点「看全城美食」打开该餐所在城市的合集，收起后回到这餐。浏览候选不会改变原计划或增加预算。文字版和离线展开版按城市列出美食。

[点点查询示例](references/xhs-research.md) · [旅行场景与追问提示词](scripts/xhs_prompts.py) · [餐厅筛选规则](references/meal-recommendations.md)

## 定稿与改行程

| 成品 | 适合怎么用 |
| --- | --- |
| `trip.html` 路书 | 按天切换同游或分组方案。时间线查车次、攻略、原帖和导航。每日清单只留预订购票和特殊携带物。旅行账本登记实付与退款，可改、可撤销删除、可导出 CSV。 |
| `prepare.html` 行前准备 | 选交通、住宿、租车和玩法，核票价、分站起售、场馆预约和复核日期。选定后可修改预估价、加每人附加费、记含费实付并查看差额。按需打包衣物装备，导出当前方案待办日历，登记预订和反馈。 |
| `prepare_offline.html` 行前离线件 | 单文件查候选、日历、行李和问题。修改请用网页版，填完可保存个人快照。 |
| `offline_flat.html` 静态展开版 | 断网也能看日程、清单、笔记要点、餐饮、费用与备选。只保留页内跳转，无脚本、在线天气、地图或外部按钮。 |

**订好后再定稿。** 路书与准备页在同源、同一浏览器共用选择。试算和实付分开，网页不代订付款。进入“反馈”下载给助手的 JSON，核对后手动发回。助手根据实际班次、房型与反馈更新，未决定的可继续改初版。设备备份另含账本，只供自己换设备。清理浏览器数据会清除本机记录。[手动回传说明](references/preparation.md#review)

**路书更新后**，有效选择和账本自动沿用。已移除的旧预订会在行前准备里提醒核对。想重新选方案，可在账本或准备页底部点“按新版重新开始”，保留可读的账本和已订记录。若本机记录无法读取，仍可临时切换方案，先保存原件再重置。

**费用和预订。** 同一笔消费只合计一次，未查到车费的接驳标明待核。已订项目须逐笔核对。换日期或班次时旧编号不得指向新订单。[价格核对](references/price-research.md#汇总) · [预订与日历](references/preparation.md#一件事只录一次)

**对照和阅读。** [多路线首页](references/comparison.md)只列交互入口。顶部日期可横滑，点行程地图的编号站名可查看位置和对应时段。已配置高德的设备可切换到 OpenStreetMap 并保留选站。未配置或高德加载失败时直接尝试 OpenStreetMap，断网仍可查站名。游览提示跟着站点走，粉色按钮仅展示核过原帖和评论的[精选小红书笔记](references/xhs-research.md#站点选读)。可看原题、要点或打开 App。高德定位和路线在手机上直接唤起 App，电脑上新开网页标签。托管发布时可用 Python `qrcode` 在本机生成扫码入口。禁用脚本时，交互页直接显示全部日程。

**每趟旅行单独设计。** 根据实际路线、季节和旅行方式选择封面、配色和排版。没有合适插图时使用文字封面。两版共用本次设计，保留清晰的大字时间线、雨天备选和安全提醒。[查看设计方法](references/visual-design.md)

**改一站，连着检查后面的安排。** 例如去程改为中转，首日时间线会列出出发站、换乘站和到达站，区分提前到站与实际发车。返程航班提前时，还要复核上一站结束时间、取行李、去机场的路程和安检余量。改动后同步更新受影响的预约、餐厅、行动项、Plan B 和预算。

**出发前可以再问**「帮我复核明天的行程」。Agent 会按需重查天气预警、临时闭馆、预约和末班车。复核由对话触发。公开分享前请留意日期和住宿位置。

[定稿检查](references/plan-checks.md) · [多轮修改](references/multi-turn-protocol.md) · [行前复核](references/recheck-and-safety.md)

## 生成路书

平时直接和 Agent 对话即可。清单、每日攻略和静态版生成器都随 Skill 安装。需要手动运行时，先按[交付规范](references/user-playbook.md)准备好本次行程，再从 Skill 根目录执行以下命令，把路径替换为实际文件位置。

```bash
python3 scripts/build_guide.py /path/to/trip.json
```

| 输入文件 | 用途 |
| --- | --- |
| `trip.json` | 本次路线、班次、餐饮、预算和提醒。用 `edition` 和 `revision` 区分阶段和版本。每日可写 `reservations`、`carry`、`variants`，每个站点可用 `visit_tip` 写提示、用 `reading` 放一篇核实过的原帖。[本地美食](references/meal-recommendations.md)使用 `food_guide` 和可选的 `food_readings`，当餐用 `meals`。 |
| `trip.prep.json` | 同版本[行前准备数据](references/preparation-schema.json)，只写脱敏的公开选项、日历、行李和问题。 |
| `trip.plan.json` | 初版和终版必需的本机工作文件，记录路线和住宿选择、未决事项及撤销项。候选、负评证据与讨论记录留在这里。 |
| `trip.design.json` | 可选的本次视觉配置。插图放在同一目录，生成时嵌入两份 HTML。 |

- **新旅行**使用独立目录和新的 `trip_id`。同一行程的输入文件共用这个标识，后续调整时沿用。清单进度、选择和账本按旅行隔离，地图折叠状态另存。
- **重新生成**先核对配套输入与方案关系，终版再检查实际决定和严格校验。每份网页都配离线 HTML，旧的未配套项目保留原双版。浏览器会在手机宽度下模拟系统亮色与深色，逐日核对时间线、导航目标、勾选记忆及提示文字对比度。通过后将旧成品归档到 `_history/`，在输入目录写入新版。
- **迁移旧攻略**时，先把只存在于旧 HTML 或项目脚本里的清单和攻略核对后补回本次数据。只需换肤时可用 [style_guide.py](scripts/style_guide.py) 另存新版。
- **自动同步**由[发布脚本](scripts/publish_pages.py)读取本机 `~/.travel-planner/pages.json`。仅在用户授权并启用后上传公开副本、更新网站目录和 README，核验线上各份 HTML 后给出主链接，静态文件单独备用。新安装默认只在本地生成。详见[配置与隐私](references/deployment.md)。
- **只在本地生成**加 `--local-only`。**只预览发布差异**加 `--dry-run`，不替换本地成品。已验收的相同公开预览可在半小时内复用。需要文字版时加 `--markdown` 另存 `trip.md`，仅供本机使用。已存在的 Markdown 不随默认构建更新。

[运行内置样例](examples/README.md) · [数据结构](references/trip-schema.json) · [浏览器验收](references/user-playbook.md#guide-qa)

## 安装与配置

使用支持 Skill、联网和本地脚本的 Agent，准备 Python 3.10+。下面的命令通过 Skills CLI 安装。

```bash
npx skills add sisyphus87/travel-planner-skill
```

也可以把仓库克隆到客户端的技能目录。安装后确认 Agent 能发现 [SKILL.md](SKILL.md)。下面的命令均在该文件所在目录执行。

### 1. 本地生成与验收

自动验收需要 Node.js、Playwright 和 Chrome 或 Chromium。可通过 `CHROME_PATH` 指定浏览器路径。若当前环境缺少浏览器依赖，可使用 `--manual-qa` 生成后[逐项手验](references/user-playbook.md#guide-qa)。手验后按[四份文件核对与发布](references/deployment.md#旧稿与手工验收)执行。

### 2. 配置高德与旅行平台

```bash
python3 scripts/ota.py status
python3 scripts/ota.py set-key amap
```

按[平台授权说明](references/domestic-ota.md)逐个配置所需渠道。飞猪另需 Node.js 18+ 和 FlyAI。高德 Web 服务和旅行平台的凭据保存在本机 `~/.travel-planner/config`，请在终端输入密钥。网页内的高德地图另用 JS 密钥。`status` 只检查本地配置，授权是否有效要以实际查询为准。

托管路书按行程日期显示预报和温度范围，超出十天预报期就提示尚未发布。点开可换地点、看带时间的实况和行程日逐小时预报。同地同级同类预警合并，刷新遇有效预警、恶劣天气或明显降温时提醒。站点可一次配置[限域网页 Key](references/weather.md#站点一次配置)，访客无需逐台设置。前端 Key 对访客可见，须获单独公开授权。已有代理可用 weather_endpoint。本机复核仍使用和风 JWT 和高德 Web 服务。

### 3. 在 Mac 上启用共享小红书服务

**Intel Mac 新装或从旧版迁移**，在本机终端执行以下命令。需要本机 Google Chrome、Git 和 Go。第一步在终端隐藏输入查询账号的小红书号，仅保存在本机。第二步在独立窗口登录，完成后在该窗口按 ⌘Q 退出并自动核对。已经绑定并登录的设备只需预检。

```bash
python3 scripts/xhs.py enable --bind
python3 scripts/xhs.py login
python3 scripts/xhs.py preflight
```

同一位 macOS 用户的 Codex、ZCode 共用一个后台 Chrome，日常 Chrome 可以登录其他账号。身份不符或无法核实时停止查询。无需复制 Cookie，换设备须重新绑定和登录。Apple Silicon 仍用 `python3 scripts/xhs.py enable` 安装上游原生版，暂不包含这里的专用会话保护。详见[安装、更新与回退](references/xhs-shared.md)。

预检列出 `ask_diandian` 时可直接调用点点。提问可能留在小红书对话历史里，只发送公开的旅行需求。

### 4. 开跑前检查

先读已有消息、票面和同一旅行的决定，把影响路线的[关键问题](planning-guide.md#choices)和已知的本人操作尽量一次问清。只查本次涉及的服务。预检不试价、不向点点提问、不登录备选平台、不发布网页。遇到现场验证会当场请你接手。完成后只核对应目标，不要在聊天里发送凭据。

```bash
python3 scripts/preflight.py --summary                         # 本机自检
python3 scripts/preflight.py --live --summary                  # 完整规划，含已启用的 Pages
python3 scripts/preflight.py --summary --only ota web amap --kinds train
python3 scripts/preflight.py --summary --only outdoor --outdoor hike cycling
```

[预检清单](references/preflight.md)区分已查、本机配置、首笔实查和需要本人处理的事项。高德在线核公开坐标与步行路线，小红书核工具和专用身份。核心路线或原帖评论不可用时，暂停完整攻略。单家 OTA 限额时继续适用渠道。授权是否过期、具体天气产品权限和网页正文能否读取，用首次真实查询确认。只讨论需求、离线整理和换肤不会因此要求登录。

## 模块与提示词维护

宿主读取 [SKILL.md](SKILL.md) 决定本轮做什么。完整行程才需要串联[规划步骤](planning-guide.md)。调整行为时，从下表对应位置改起。查询模板只接收本次允许外发的条件。不要把内部规则、私人选择、订单或凭据填入查询文本。

| 要调什么 | 主要修改位置 | 怎么验证 |
| --- | --- | --- |
| 触发范围、单项任务和停止条件 | [Skill 入口](SKILL.md) 决定任务分流。[启动文案](agents/openai.yaml)只供客户端展示和发起会话 | 试问“只查票价”和“住宿再便宜点”，两者都不应直接定稿 |
| 开始前发现缺项、提示补齐 | [预检清单](references/preflight.md)与[检查脚本](scripts/preflight.py) | [预检测试](tests/test_preflight.py) |
| 选路线、排日程、等用户确认 | [规划顺序](planning-guide.md)负责阶段衔接。[分日编排](references/planning.md)、[酒店](references/hotel-planning.md)、[选餐](references/meal-recommendations.md)各管具体取舍 | [选择和复核测试](tests/test_plan.py) · [跨城行程测试](tests/test_journeys.py) |
| 查价时问什么、哪些平台参与 | [OTA 查询话术](scripts/ota_prompts.py)只拼公开问题。[查询规则](references/domestic-ota.md)解释适用渠道和返回值，[接口实现](scripts/ota.py)负责请求和解析 | [话术测试](tests/test_query_prompts.py) · [平台测试](tests/test_ota.py) |
| 点点初筛和实访核查 | [点点模板](scripts/xhs_prompts.py)按当前旅行决定组织问题，Agent 可带着疑点追问或直接查原帖和评论。[原帖核验](references/xhs-research.md)决定哪些证据可用 | [共享服务与提问测试](tests/test_xhs_shared.py) |
| 信息可靠性与天气 | [来源规范](references/data-sources.md)处理证据冲突。[天气规则](references/weather.md)与[查询脚本](scripts/weather.cjs)处理预报期和预警 | [天气测试](tests/weather.test.cjs) · [时效校验](tests/test_weather.py) |
| 定稿数据、版式与发布 | [字段](references/trip-schema.json) · [私有选择](references/plan-checks.md) · [构建](scripts/build_guide.py) · [浏览器验收](scripts/check_guide.cjs) · [授权分享](references/deployment.md) | [内置样例](examples/README.md)验证配套交付和旧双版，逐日核对并目检 |

**回看改动。** 在 Skill 根目录用 `git diff HEAD -- SKILL.md planning-guide.md references/ scripts/*_prompts.py` 查看已纳入 Git 的规则与话术改动。新增文件另看 `git status --short`。用 `git log -p -- scripts/ota_prompts.py` 追溯某组话术，换成目标文件即可查看其他模块。

**离线验证。** `python3 -m unittest discover -s tests` 包含[文档链接与模块入口检查](tests/test_skill_routes.py)。浏览器测试覆盖配套页面、迁移、天气、地图与选读，另跑 `node --test --test-concurrency=1 tests/*.test.cjs`。改动路书生成或视觉时再跑上面的内置样例。离线通过不能证明线上登录、库存或报价有效。

## 许可

[Travel Planner · MIT](LICENSE) · [小红书 MCP · Apache 2.0](scripts/xhs/LICENSE) · [MCP 修改说明](scripts/xhs/NOTICE)
