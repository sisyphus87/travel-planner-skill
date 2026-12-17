# 可选能力配置

运行攻略先用[能力预检](preflight.md)发现缺项。只有用户明确要求配置环境时才使用本文。不同 Agent 宿主的配置格式变化很快，应优先查对应产品的官方文档，不要照搬其他客户端命令。

## 安装 travel-planner

推荐使用通用的 Skills CLI。项目级安装：

```bash
npx skills add sisyphus87/travel-planner-skill
```

全局安装：

```bash
npx skills add sisyphus87/travel-planner-skill --global
```

安装器只负责把 Skill 文件放到目标 Agent 能发现的位置，不会配置地图 Key、浏览器账号或第三方 MCP。`npx` 只用于安装；Python 渲染无需 npm，浏览器自动验收另需 Node.js 和 Playwright。

## 最小可用配置

初版和终版使用 `python3 scripts/build_guide.py /path/to/trip.json`，由 Agent 先按[生成规范](user-playbook.md)建立同名私有计划与[行前准备](preparation.md)。配套文件通过验收后按本机配置同步。仅预览时加 `--local-only`。默认离线验收使用 Node.js、Playwright 及 Chrome 或 Chromium，支持 `CHROME_PATH`。依赖缺失时可用 `--manual-qa` 生成后手验。以下成都样例只在验证工具时使用，不能复制为新行程或真实查询。

本地生成与验证使用以下环境。

- Python 3.10+；
- 一个能打开本地 HTML 的现代浏览器。

```bash
python scripts/validate.py examples/chengdu-2026-09-18.json --pretty --fail-on-warn --as-of 2026-08-24
python scripts/render_markdown.py examples/chengdu-2026-09-18.json -o /tmp/trip.md
python scripts/render_html.py assets/template.html examples/chengdu-2026-09-18.json -o /tmp/trip.html
```

## 可选能力

| 能力 | 作用 | 不可用时 |
| --- | --- | --- |
| 高德地图 MCP 或 REST | POI、坐标、路线、时长 | [暂停相关路线产出](data-sources.md#降级规则)，提示恢复 |
| 网页搜索/浏览 | 官方通知、OTA、攻略 | 只做可验证范围内的草案 |
| 已有静态托管或文件分享能力 | 按长期或单次授权同步 | 先交付配套本地 HTML，报告未同步部分 |
| 小红书访问能力 | 近期体验软信号 | 暂停依赖原帖和评论的推荐，提示恢复 |

Playwright 是一种浏览工具，不是 travel-planner 的强制依赖。美团攻略可以通过当前环境已有的网页能力访问。大众点评不需要配置。

## 共享小红书 MCP

在 Mac 上可让 Codex、ZCode 等共用本机服务。首次授权后从 Skill 根目录运行 `python3 scripts/xhs.py enable`。之后进入小红书实查前检查上游稳定版，缺少 Intel 包时由当前 Agent 构建。登录和验证由用户本人完成。详见[配置、更新与回退](xhs-shared.md)。

## 高德地图

优先使用宿主已提供的高德工具。若用户选择配置，先参考[高德地图 MCP Server 官方快速接入](https://lbs.amap.com/api/mcp-server/gettingstarted)：

1. 让用户在高德开放平台自行创建应用与 Key；
2. 按当前宿主的官方 MCP 配置文档添加服务；
3. 不要求用户把 Key 发到公共对话或写进仓库；
4. 用一次 POI 查询和一次路线查询验证能力；
5. 记录实际可用的工具名，不假设固定前缀。

若使用 REST，将 Key 放在本地环境变量中。仓库脚本 `add_hotel_legs.py` 支持 `AMAP_MCP_KEY` 或 `MCP_AMAP_API_KEY`，但不要提交包含 Key 的配置文件。

## HTML 地图 Key

浏览器地图使用高德 Web Key，与服务端 REST/MCP Key 可能不是同一类型。用户在渲染页面内输入，Key 只保存在该浏览器的 `localStorage`。JS 安全密钥如需填写只保存在标签页会话，可在地图设置清除。不要把 Key 放入分享网址、公开文件或行程数据。

## GitHub 发布

已有用户指定的长期目标时，优先按[每次交付同步](deployment.md#每次交付同步)核对，无需再次配置。首次配置分享时确认以下信息。

- 仓库所有者与仓库名；
- 页面是否允许公开；
- 要发布的文件路径；
- 页面中是否需要删除酒店、日期或返程信息。

具体发布约束见 [deployment.md](deployment.md)。

## 验收清单

- 地图查询返回了真实 POI 坐标；
- 路线查询返回了方式和时长；
- HTML 打开后不需要 URL 中的 Key；
- Key 没有出现在 `git diff`、JSON 或 HTML；
- 缺失的可选来源被明确标注，而不是伪装成已启用。
