# 新攻略开始前

先读[首轮提问](../planning-guide.md#choices)。从当前任务确定依赖，优先复用当轮已核的条件与结果。还没决定是否查某项，不先要求该网站登录。只讨论偏好不用预检。现场求助先处理时效和安全。

## 按范围选命令

从 Skill 根目录运行。完整新攻略使用第一行，后几行为独立示例，按需选一条。仅本地交付加 `--local-only`，跳过 Pages 和 GitHub，仍可按 `--live` 查旅行资料。无 `--live` 只查本机。已启用 [Cloudflare 备用站](deployment.md#cloudflare-pages-备用站)时，在线预检一并核对 Wrangler 会话和目标项目。只有确认缺登录时才合并提示，网络或部署失败单独排查。线下换肤或重建不用在线检查。

```sh
python3 scripts/preflight.py --live --summary
python3 scripts/preflight.py --live --summary --only ota web amap --kinds train --web official
python3 scripts/preflight.py --live --summary --only amap xhs ota web --kinds hotel --web official reviews
python3 scripts/preflight.py --live --summary --kinds ticket --web official food --outdoor hike cycling
python3 scripts/preflight.py --summary --only outdoor --outdoor cycling
python3 scripts/preflight.py --summary --only guide --local-only
```

- 显式指定 `--only` 只查列出的模块。用 `--kinds` 筛 OTA 品类，`--providers` 限渠道。上面第四行适合略过住宿和大交通、仍需门票和餐饮的户外行程。不查任何票房时从 `--only` 去掉 `ota`。
- 按需用 `--web official reviews food` 选网页。未指定时，完整预检含三项。限定 OTA 品类时只带官方网页，酒店另加住客评论。地图、天气、生成器不会扩大网页范围。仅在需要查轨迹时加 `--outdoor hike` 或 `--outdoor cycling`，两者可并列。
- `--summary` 将本人动作、助手处理、首查待核、暂停范围及已检查结果分列为 `needs_user / assistant / first_use / paused / checked`。默认命令仍返回原列表。退出码 2 有阻断或已指定待办，1 有限制，0 仍可能待实查。配置存在只说明 `configured`，`verified` 只覆盖列明步骤。逐一核对脚本未完成项和宿主能力。

<a id="access"></a>
## 集中提示与现场移交

1. **已知动作合并。** 能自行处理的先做。将确需本人的事项按平台、专用账号和原因去重，与必要旅行问题一次弹窗。Codex 可用时调用 `request_user_input_async`，其他宿主用等效交互提问。说明原窗口、缺什么、要做的动作和复核目标。无本人动作也无关键疑问就不打扰。限额和网络异常只说明影响。
2. **现场需要本人就立即移交。** 只有列表、标题、缩略图或账号不证明详情可用。实际遇登录、扫码、换号、授权或验证码时暂停该操作，浏览器要求手动接管就先按宿主规则移交并告知用户，不等其他慢请求。普通确认沿用既有授权与工具权限。密码、Cookie、验证码和令牌只在原平台或本机隐藏输入，禁止在聊天收集。未授权不安装、升级、换号或变更配置。
3. **按原目标复核。** 在本轮私有上下文记下动作 ID、受影响的查询和下次复核点。已提示过的同一阻断不再弹。一项完成就回原会话复核对应目标及依赖，不重新全检。关窗或回复“好了”不能替代读到正文、身份一致或查询成功。新出现的验证码、身份变化或不同目标受限再单独提示。已触发反调试按[户外特殊规则](hiking.md#access)处理。
4. **按依赖继续。** 若高德坐标与路线、小红书原帖与评论任一不可用，暂停完整攻略，继续不依赖该能力的工作。其他缺口只暂停受影响的品类或步骤。某一 OTA 缺授权或限额，继续适用渠道。用户限定平台时不越界。首查出现新证据再调整，保留已确认的选择和有效结果。预检结果、账号与登录故障均不写入公开页。

可把已确定需要手动处理的项加到原命令，例如 `--need xhs.login bulu.login`。同轮已提示的小红书登录加 `--notified xhs.login`。只接受脚本内固定 ID，不传网页正文。宿主没有弹窗且允许本机提示时才加 `--popup`，macOS 只弹一次合并清单，关闭不解除阻断。不可用时直接在对话求助。脚本不监视浏览器，不会自行发起登录、发布或预订。

## 每项查到哪一步

| 能力 | 开始前与首笔实查 |
| --- | --- |
| `amap` | [高德](amap-mcp-usage.md)用公开地标各测一次坐标、步行与耗时。REST 未通过先用已有宿主高德能力核同项，确认必须本人补配置才用 `amap.configure`。实际交通方式逐段实算。[租车](rental.md)复用高德，另核网点与取还接驳，无租车平台授权要求 |
| `xhs` | [共享服务](xhs-shared.md)只查工具、登录和绑定身份。专用窗口未退出时只提醒退出该实例，等待原命令自动复核。其他任务忙就等，勿重开或删锁。身份不符、验证挑战或身份不明停查移交。版本检查留给维护。预检不发送点点问题，首篇实际读取[原帖和评论](xhs-research.md) |
| `ota` | [按品类](domestic-ota.md)查本机凭据、飞猪环境和日限额。不批量试价。首笔实查同时验授权，酒店先同程再同条件比价，火车与门票循序查。无候选、未开售、体验价与令牌失效分开。只有必需且无可用渠道时才求助 |
| `web` | 首个有效目标分别核官方与运营方、[分店中差评](hotel-planning.md)、[美团餐饮](meituan-guide-research.md)正文。酒旅令牌不能证明网页权限。12306 公开起售表无需购票登录。大众点评仅在明确要求时查 |
| `outdoor` | [按活动选站](hiking.md)，仅核当前需要的单条路线说明与节点。首选不足再看六只脚，不预先要求备选登录 |
| `weather` | [天气](weather.md)核 Node、和风本机签名验签与高德凭据。预报期内按地点和日期实查各产品的 `missing` 与 `failures`。远期留复核日，不为此重配 |
| `guide` | 用匿名样例在内存试渲染配套网页和离线件，另核浏览器启动。实际成品仍按[统一验收](user-playbook.md#guide-qa)检查 |
| `pages` | 已启用时只读核[发布](deployment.md)目标、权限、最近部署。部署异常另查，保留本地文件。限域地图和天气密钥须在真实托管域验收，区分高德与街图、和风与补报，不向每台设备索要配置 |
