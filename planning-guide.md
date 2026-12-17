# 完整行程的规划顺序

实查和编排前先完成[能力预检](references/preflight.md)，汇总缺项并提示补齐。只讨论喜好可先问。单项查证和旧稿修改按[本轮任务](SKILL.md)检查涉及的能力。

<a id="choices"></a>
## 先确定会改变行程的选择

1. **核对已知条件。** 确认是新旅行还是续改。检查目的地、日期、出发地、人数、已订安排、必去与禁忌、预算、饮食、步行能力、行李、老人儿童和返程缓冲。只合并补问会改变路线、节奏或住宿选择的缺项。偏好讨论无需启动外部服务。
2. **比较互斥方向。** 时间不够兼顾时，说清各方案能看到什么、转场与体力成本、季节风险和放弃项。跨路线选择给出推荐。单日互斥玩法、不同体力分组或连续两日的回程可用[方案切换](references/preparation.md#variants)保留。方向已定则直接继续。明确要多份成品时，按[多路线对照](references/comparison.md)各自定稿，再做按日期对齐的首页。
3. **先排草案，再选住处。** 按[查证分工](#research)先锁去返程、跨城换乘、门票使用日、开放与预约时段，再按[区域与节奏](references/planning.md)安排每天首末站。需要自驾时，按[租车网点与接驳](references/rental.md)确定用车日、取还地点和缓冲，核实住宿停车条件。用实测通勤比较住区，按[酒店选择](references/hotel-planning.md)核对每晚预算、住宿类型、房间、人数、床型和安静需求，分段给出候选。
4. **只落实已确认的部分。** “便宜点”只改变筛选条件。部分选定就保留已选项，只追问剩余住宿段。没有住宿需求直接跳过。用户明确略过酒店、机票或长途高铁时，按[范围记录](references/plan-checks.md#记录选择)落实边界，范围外项目不阻塞本轮。明确委托代选时说明取舍，选定不等于已预订。完整规划有待选项时照常交付初版路书和行前准备。用明确标注的建议方案试排，列出会影响结果的问题。单查酒店才只交选店清单。
5. **按实际落脚点完善行程。** 重算酒店早晚接驳、转场和返程缓冲，按实际用餐窗口安排餐厅。另按城市整理[本地美食](references/meal-recommendations.md)，补充行程外的地方风味和已核分店。把天气影响落实到备选、退改和交通，再汇总预算。改动时回到最早受影响的环节，沿用其余有效证据。

<a id="research"></a>
## 按问题查证

完整行程按[五类来源与证据规范](references/data-sources.md)逐类尝试、如实记录 `source_coverage`。查询顺序取决于当前决定。硬事实冲突以最新官方或运营方为准，原帖体验、参考价和估算单列。保留可回查的原始出处及时间，缺证据标待核。来源字段和脚本通过都不能证明已实查。

| 要解决的问题 | 实查与交接 |
| --- | --- |
| 哪里值得去、何时拥挤、在哪里上车 | 复用本轮预检，按[共享服务](references/xhs-shared.md)处理版本提示，升级后重新核对账号。按[小红书研究](references/xhs-research.md)用点点初筛，再读独立原帖及评论。登录失效、错号或验证挑战时停止该渠道操作，立即[请求本人协助并复验](references/preparation.md#access)。专线、县际班车和直通车再向运营方核实 |
| 哪天能去、车票和门票能否使用 | 官方核开放日、最后入场、放票、证件及变更。按[国内 OTA](references/domestic-ota.md)复用预检中的品类与额度检查，再按品类询价，铁路回 12306、航班回航司核规则。按[逐站起售与预约](references/preparation.md#calendar)记录放票时刻、乘车日与证据。授权过期只提示受影响的平台和本机配置入口，不回显凭据 |
| 地点是否正确、能否赶上下一站 | 按[高德查询](references/amap-mcp-usage.md)核实具体分店、坐标、入口及主要移动段。市内出行实测方式与时长，长途票面与站间接驳分开记录 |
| 哪家店顺路、是否值得订 | 按[餐饮规则](references/meal-recommendations.md)结合[美团候选](references/meituan-guide-research.md)、原帖评论和高德实查。核分店、营业、忌口和排队，不硬凑三餐。酒旅授权不能证明查过餐饮 |
| 天气是否影响安排 | 按[国内天气与预警](references/weather.md)查实际游览点和日期，区分预报、实况与官方预警。超出预报期安排复查，分歧与未知单列。按[时效与安全](references/recheck-and-safety.md)写明触发条件、备选和影响 |
| 总费用怎么算 | 按[价格口径](references/price-research.md)核人数、间夜、票数、税费、权益、退改及重复计费。起价与指定日期可订实付分开，不能用演示值补缺 |

按当前环境已有的工具和合法官方接口工作，不假定客户端前缀或安装路径。只有用户要求配置时才进入[环境设置](references/setup-guide.md)。其他来源不可用按[降级规则](references/data-sources.md#降级规则)说明影响，不能用摘要或记忆替代必需的高德和小红书核查。

<a id="delivery"></a>
## 初版与终版交付

1. **核对决定和原件。** 按[内部复核](references/plan-checks.md)维护同名 `trip.plan.json`，记录实际选择及待决项。按[配套交付](references/preparation.md)区分初版和终版。对照本次需求和票面，逐段核首日去程、换乘、跨日抵达、末日返程及进站缓冲。再核票务、住宿、餐饮、撤销项和预算，检查用户禁忌与最新官方通知。
2. **准备旅客数据。** 按[数据结构](references/trip-schema.json)写 `trip.json` 和同名 `trip.prep.json`，包括各日时段、坐标、交通、餐饮、选定的住宿、预订状态与截止时间、五源记录、预算、Plan B、安全提醒及复核节点。按[本次资料](references/user-playbook.md#本次资料)准备清单与随站提示，对应站点可加一篇经核验的精选笔记。将当地美食写入 `food_guide`，实际餐次保留在每日 `meals`。按[视觉设计](references/visual-design.md)准备可选的同名设计文件。私有工作文件不嵌入页面或公开分享。
3. **一次生成。** 在 Skill 根目录运行 `python3 scripts/build_guide.py /path/to/trip.json`。初版核身份、日期、分支、关联和公开字段，终版另核已确认决定、票面衔接和严格校验。两者均生成并验收路书与准备四份页面，再按[本机配置](references/deployment.md)自动发布。发布前确认底稿和插图可公开。预览或私密行程加 `--local-only`。有未决项只交初版，绝不直接改标终版。核对[实际成品](references/user-playbook.md#guide-qa)，区分浏览器离线验收和在线地图验证。
4. **同一轮交付。** 主链接用已核验的路书和行前准备网页，多路线另给对照首页。离线文件或 ZIP 单独附上，简述改动、重要提醒和待核项。没有托管时给本地文件。提醒用户在准备页“反馈”导出给助手的 JSON，手动发回后再核实定稿。同步失败保留本地成品，说明仓库和网页各自状态。用户需要文字稿时才加 `--markdown`，不默认在聊天重复整篇路书。

### 只在排错时单独执行

- [分阶段检查](references/iteration-rounds.md)用于定位草案问题。[校验规则](references/validation-rules.md)说明各项失败和人工复核范围。无需在正常构建前后重复整套命令。
- 排查终版私有决定和输出一致性可用 `python3 scripts/check_plan.py trip.json`，已有成品时加 `--html trip.html`，本次另导出文字稿时可加 `--markdown trip.md`。单查结构与时效用 `python3 scripts/validate.py trip.json --pretty --fail-on-warn`。
- 需要补酒店接驳时用 `python3 scripts/add_hotel_legs.py trip.json --output trip-with-hotel-legs.json`，对照实测结果后再纳入本次底稿。只有明确接受覆盖时才用 `--in-place`。
