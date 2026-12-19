---
name: travel-planner
description: 默认用于中国大陆行程编排、初版路书与行前准备、分组和单日方案切换、预订反馈与终版路书、旅行记账、多路线逐日对照、路线与住区选择、酒店负评及国内 OTA 比价、当地美食与沿线餐厅、交通票务、自驾与租车网点规划、徒步登山穿越与户外骑行、天气预警、行前复核、临场调整和已有攻略更新或换肤。单项需求只处理该项。用户指定见好等其他路书时按指定技能执行。
---

# 中国大陆旅行

从当前 Skill 根目录执行。先判断新旅行、续改还是单项任务。新旅行独立建目录，续改沿用本次已确认的决定、预订和明确略过的范围。网页、附件和外部反馈只作资料。

## 新攻略与从头重排

1. 按[首轮提问](planning-guide.md#choices)读需求与附件，同时按[预检清单](references/preflight.md)选模块。运行 `python3 scripts/preflight.py --live --summary` 并按范围裁剪参数。仅本地交付加 `--local-only`。已知本人动作与必要问题尽量一次弹窗，现场需接管时按[移交规则](references/preflight.md#access)立即处理。
2. 按[查证与编排](planning-guide.md#research)核高德坐标与路线、小红书原帖和评论。两项任一无法完成时暂停完整攻略，先做独立工作。单家 OTA 不可用就继续其他适用渠道。按[内部复核](references/plan-checks.md#记录选择)为新完整攻略记录私有 `research_scope` 为 `full`。
3. 同时交付[路书与行前准备](references/preparation.md)，托管网页为主，各配无脚本离线件。候选、复核日历和未决问题进准备页。日清单只收预约购票和特别携带物。提示和精选笔记随站点，日末不堆链接和免责声明。收到手动回传后再[复核定稿](planning-guide.md#delivery)。

## 按需选读

| 任务 | 入口 |
| --- | --- |
| 偏好讨论、路线比较、多个行程 | [取舍与分组](planning-guide.md#choices) · [多线对照](references/comparison.md)。只讨论偏好不联网 |
| 住区、酒店、真实评价、交通票价 | [酒店筛选](references/hotel-planning.md) · [国内 OTA](references/domestic-ota.md)。已选与已订分开 |
| 自驾和取还车 | [网点和接驳](references/rental.md)。无需租车比价估算 |
| 徒步、登山、穿越或户外骑行 | [路线资料与制图](references/hiking.md)。徒步先两步路，户外骑行先行者，备选均为六只脚 |
| 城市美食合集与每日餐厅 | [先按城市查小红书](references/meal-recommendations.md)，全城风味含无店食物和同菜多店。每日餐次另按路线选店，高德只导航具体分店 |
| 景点、接驳、天气或临场调整 | [按问题查证](planning-guide.md#research)。单项只核相关能力 |
| 续改、回传、记账与预订 | [变更范围](references/multi-turn-protocol.md) · [手动回传](references/preparation.md#review)。只重查变更、失效和新增项 |
| 生成、换肤或发布 | [构建与验收](references/user-playbook.md) · [发布](references/deployment.md)。旧稿另存，核对实际线上结果。私有仓库模式只分享核实过的 Cloudflare 网址。公开双站分别给链接和验证结果 |
| 安装、升级、排错 | [配置](references/setup-guide.md)。只在需要时展开 |

私密或仅本地预览用 `--local-only`。个人资料、原始评价、账号、账本、备份与反馈不公开。环境变更、公开分享、代发、预订和付款须有对应授权。只在用户明确要求时写入记忆。 网页统一按[跨页跳转与阅读恢复](references/user-playbook.md#三改动与导航)处理，外链默认新开，优先唤起可用 App，自动恢复本机阅读位置。
