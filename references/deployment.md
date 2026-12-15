# 交付与发布

## 本地定稿

按[个人交付规范](user-playbook.md)运行 `python3 scripts/build_guide.py /path/to/trip.json`。同源交付完整对话版、可交互的 `trip.html` 与无脚本的 `offline_flat.html`。在浏览器核对日期、路线、预算、清单、每日攻略和备用方案。地图未配置时文字行程和导航链接仍可用。不要把整个行程目录、归档、私有计划或带有个人凭据的文件发布出去。

## 动态天气

GitHub Pages 只能托管静态网页。需要联网更新时按[天气服务部署](weather.md#github-pages-上的动态天气)配置已授权的独立 HTTPS 服务和 weather_endpoint。发布前核对清单、域名、凭据隔离、API 权益、来源标注及失效回退，禁止把本地地址或服务凭据发布出去。

## 地图 Key

- Key 只能由浏览者在页面的 Key 输入框填写；
- 页面把 Key 保存到当前浏览器的 `localStorage`；
- 不使用 `?k=` URL 参数；
- 不把 Key 写进 HTML、JSON、提交记录、截图或聊天消息；
- 共享页面不等于共享 Key，每台设备自行配置。

## 可选 URL 的选择顺序

公开 URL 不属于必选双输出。只有用户明确要求分享链接时，按以下顺序选择：

1. 使用当前环境已经连接、授权且能验证结果的静态托管能力；
2. 没有自动发布能力时，继续交付 HTML，并说明用户可手动上传；
3. 不自动安装 CLI、SDK，不要求用户为本次行程注册新账号。

| 已有条件 | 适合方式 | 说明 |
| --- | --- | --- |
| GitHub 已连接 | GitHub Pages | 适合长期链接和版本记录 |
| Cloudflare 已配置 | [Pages Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/) | 上传预构建文件，不要求 Git 集成 |
| 用户希望手动拖放 | [Netlify Drop](https://docs.netlify.com/start/quickstarts/netlify-drop-quickstart/) 或 [Vercel Drop](https://vercel.com/docs/drop) | 上传含 `index.html` 的目录即可 |
| 无任何托管能力 | 直接分享 `trip.html` | 最轻量，也更容易控制隐私 |

平台只是适配器。Skill 核心始终只生成 Markdown、JSON 和单文件 HTML，不包含平台 SDK、部署脚本或账号逻辑。

## 公开发布前

静态托管页面通常可能公开访问。发布前向用户说明页面可能包含：

- 出行城市和日期；
- 酒店名称与位置；
- 每日路线和返程时间；
- 预订项目与预算。

只有用户明确要求公开分享，并确认服务、可见性和目标路径后才发布。公开链接是双交付之外的附加项，发布失败不能阻止对话版攻略和 HTML 文件的交付。不要硬编码账号、仓库、项目名或域名。

## 平台中立发布流程

在用户已经连接所选服务且明确授权发布的前提下：

1. 将 `trip.html` 作为 `index.html` 或用户指定文件名上传；
2. 不上传 API Key、私密 JSON 或无关行程；
3. 等待托管服务返回部署结果；
4. 打开实际页面验证 HTTP 状态、标题和内容；
5. 返回经过验证的 URL。

不要从用户名猜项目，不要自动创建公开空间，也不要把私有行程复制到项目示例中。

## 更新与撤回

- 增量修改后重新校验，同时重生成对话版攻略和 HTML；
- 用户要求同步公开页时，更新原路径，避免散落多个旧版本；
- 如果用户要求撤回，删除公开文件或关闭对应部署，并说明缓存可能短暂存在；
- 页面不再需要时，建议撤回含具体日期和酒店的信息。
