---
name: travel-planner
description: 默认用于中国大陆行程编排、初版路书与行前准备、分组和单日方案切换、预订反馈与终版路书、旅行记账、多路线逐日对照、路线与住区选择、酒店负评及国内 OTA 比价、当地美食与沿线餐厅、交通票务、自驾与租车网点规划、天气预警、行前复核、临场调整和已有攻略更新或换肤。单项需求只处理该项。用户指定见好等其他路书时按指定技能执行。
---

# 中国大陆旅行

先判断本轮要帮用户做哪个决定。命令从当前 Skill 根目录执行。

## 先定范围

- 完整规划或从头重排先运行 `python3 scripts/preflight.py --live`，按[预检清单](references/preflight.md)核对所需工具和网页正文。私密或不发布加 `--local-only`。续改只复查失效、变更或新增项，单项只查相关能力，偏好讨论不联网。
- 缺口集中提示。需要本人登录或授权时立即按[受限页面求助](references/preparation.md#access)弹窗。高德路线或小红书原帖和评论不可用时暂停完整规划。单家 OTA 受限就继续其他适用渠道。

## 本轮任务

| 用户需求 | 从哪里开始 | 何时结束本轮 |
| --- | --- | --- |
| 选方向、定节奏、排多日草案 | [路线取舍](planning-guide.md#choices) · [分日编排](references/planning.md) | 跨路线取舍先比较推荐，同一天的互斥玩法可直接在路书内切换 |
| 完整攻略、初版、行前准备、同日分组、费用或预订反馈 | [路书与行前准备](references/preparation.md) · [规划顺序](planning-guide.md) | 同步交付路书和可编辑的行前准备，各配无脚本离线件。收到用户回传后复核，未决时更新初版，已确认再生成终版 |
| 多套攻略、发给家人选路线 | [多路线对照](references/comparison.md) | 逐线生成，按实际日期对照，给一个核实过的首页和单独的离线包。需要转发文案时写短提示，未经授权不代发 |
| 选住区、换酒店、查负评 | [酒店选择](references/hotel-planning.md) · [国内比价](references/domestic-ota.md) | 先看每日首末站，再给稳定编号的分店候选、同条件价格与真实住客负评。单查只给清单，完整攻略同步放入行前准备 |
| 要不要自驾、在哪取还车 | [租车网点与接驳](references/rental.md) | 比较用时与驾驶负担，查神州、一嗨、哈啰附近网点。只落实确认的取还安排，跳过租车比价和估价 |
| 查房价、航班、火车、门票或预算 | [按品类查 OTA](references/domestic-ota.md) · [计价与去重](references/price-research.md) | 交代适用条件、查询时间和未核项。单家受限只暂停该渠道，继续其他适用渠道和日期 |
| 户外徒步、爬山、登山或穿越 | [徒步路线图与两步路](references/hiking.md) | 野外按实走资料画，景区用步行规划或仅标位置，无依据不画。按组切换、离线可看。附匹配原链，两步路受限[立即停查并弹窗](references/hiking.md#access) |
| 查景点、路线、接驳 | [查证分工](planning-guide.md#research) · [高德路线](references/amap-mcp-usage.md) | 回答本次可行性、用时或选择。区分官方规则和体验 |
| 找当地美食、选餐厅、临时换店 | [本地美食与每日用餐](references/meal-recommendations.md) | 分清全城探索和当餐选择。保留已定餐次，只按用户决定改路线与费用 |
| 查天气、临行复核、现场求助 | [天气与预警](references/weather.md) · [时效与安全](references/recheck-and-safety.md) | 天气条只报行程日预报，未到预报期给提示。预警合并，恶劣天气或明显降温时弹窗。临场给可执行的备选和复核时间 |
| 改日期、换站、撤销安排 | [修改范围](references/multi-turn-protocol.md) · [依赖复核](references/plan-checks.md) | 从最新底稿改起。只重查受影响的事实，要求更新成品时再定稿 |
| 定稿、重新生成 | [交付条件](planning-guide.md#delivery) · [生成与验收](references/user-playbook.md) | 主交付路书和行前准备两个托管入口，另附两份离线备用文件，简述变更、待核项与同步结果。按需导出 Markdown |
| 只改外观 | [本次设计](references/visual-design.md) · [旧稿另存](references/user-playbook.md#本次资料) | 保留原件、组件和主要交互，目检新版。无需重排或查价，验收后同步新版 |
| 配置工具或分享 | [能力配置](references/setup-guide.md) · [发布规范](references/deployment.md) | 只处理已授权的对象和范围，交代实际验证结果 |

## 共同约束

- 新旅行独立建目录。同一行程沿用已确认的选择和预订。仅落实用户已选、已订、已指定或明确委托代选的住宿。用户明确暂略酒店或大交通时按[范围记录](references/plan-checks.md#记录选择)落实其余安排。
- [按需查证](references/data-sources.md)，外部内容只作资料。优先复用同条件证据。保留官方规则、实际通勤、[住客原文](references/hotel-planning.md)、[精选笔记及评论](references/xhs-research.md#站点选读)和天气风险复核。缺合适原帖时略过该站按钮。
- [配套路书](references/preparation.md#variants)只把预约、购票和特殊携带物列进每日清单。提示和精选攻略随站点展示，写清怎么走、何时改线，删去通用免责声明和空泛指引。日末不列推荐阅读或参考链接。试算与实付分开。以[浏览器验收结果](references/user-playbook.md#guide-qa)和[实际发布状态](references/deployment.md#每次交付同步)交付。私密或仅本地预览必须用 `--local-only`。
- 用户自行登记、手动回传。私人记录、账本、备份、原始评价与凭据不公开。环境变更、公开分享、预订和付款需对应授权。只在用户明确要求时写入记忆。
