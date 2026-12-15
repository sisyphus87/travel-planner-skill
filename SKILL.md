---
name: travel-planner
description: 默认用于中国大陆行程编排、路线与住区选择、酒店负评及国内 OTA 比价、交通票务、行前复核、临场调整和已有攻略更新或换肤。单项需求只处理该项。用户指定见好等其他路书时按指定技能执行。
---

# 中国大陆旅行

新旅行独立建目录并分配 trip_id，只沿用明确的长期偏好。同一行程更新时沿用有效选择和预订。按本轮任务读取相关章节，脚本从技能根目录执行。

- **讨论与选择**。按[路线取舍](planning-guide.md#choices)只补问有影响的缺项。路线互斥时比较后等用户决定。按[酒店规则](references/hotel-planning.md)先比住区，再列带稳定编号、可比价格和真实负评的候选。等用户选择或明确委托，待选时不渲染。
- **查证**。按[实查要点](planning-guide.md#research)和[来源规范](references/data-sources.md)核对。按需查[小红书原帖及评论](references/xhs-research.md)、[共享服务](references/xhs-shared.md)或[国内比价](references/domestic-ota.md)。酒店先查同程，再比飞猪、美团和携程。机票、火车票查飞猪、同程和携程，景点门票另加美团。单家限额或故障只暂停该渠道，继续其余平台和后续日期。高德与小红书不可降级，缺失时停止相关产出并说明。保护凭证，环境变更以授权为限。
- **编排与定稿**。按[编排与交付](planning-guide.md#delivery)和[个人规范](references/user-playbook.md)执行。保留五源证据、餐饮、票务、安全和[内部复核](references/plan-checks.md)。候选与审查记录不进入成品。由 `scripts/build_guide.py` 统一生成和验收，同源交付完整对话攻略、原版交互 HTML 和静态展开版，按[本次行程](references/visual-design.md)设计并验收。
- **更新与临场求助**。先处理当下问题，按[变更影响](references/multi-turn-protocol.md)和[时效与安全](references/recheck-and-safety.md)复查。仅换肤时按[版式配方](references/user-playbook.md)保留原稿和组件，无需重排行程、查价或发布。
- **分享**。只在获明确授权时按[发布规范](references/deployment.md)确认目标、可见性、路径及隐私范围，验证发布结果。写入记忆另需用户明确要求。
