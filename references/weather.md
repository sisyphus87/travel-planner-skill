# 国内行程天气

## 规划、复核和途中查询

从 Skill 根目录运行，使用 Node.js 20+ 内置 HTTPS 与压缩模块。行程未定稿时也可以只提供包含 day、date、region、center 的 days 数组。输出为 JSON，不改行程或自动标记已核实。单日用日序指定。

```bash
node scripts/weather.cjs query /path/to/trip.json
node scripts/weather.cjs query /path/to/trip.json 2
```

- 默认按每日 center 的经度、纬度取约两位小数的代表点。跨城、景区或山区建议显式指定当天 1–4 个 weather_points，每个点选公开地标，避免酒店门牌、个人实时位置。提前使用高德核实行政区。adcode 可省略，届时自动逆地理编码。坐标网格与区县预报有尺度差异，高山、峡谷和区界需另外核对景区实况、海拔和封路通知。
- 按北京时间匹配行程日期。今天起 10 天内查和风白天、夜间和温度，前 4 天对照高德区县预报。今天和明天加查逐小时及本次收到的预警，今天加查双源实况与未来两小时降水。不要把当前位置天气或今天预警套到未来日期。本机查询和代理中，`past` 表示过去，`later` 表示尚未进入预报期，两者均不发出供应商请求。远期记录季节性风险和下次复核时间。
- 预警通过和风 Weather Alert API 转达。保留实际发布机关、标题、发布时间、生效及到期时间、正文、防御指南及归因。中国大陆通常标明国家预警信息发布中心。`alerts` 为 `null` 表示未核实或未查，空数组表示供应商明确返回零结果。`status` 为 `active` 表示已生效，为 `upcoming` 表示未来生效。`alertsIncomplete` 为 `true` 表示预警记录不完整，读取保留的条目并另查官方发布。高风险、冲突、预警中断时查当地气象台和景区管理方，管制以现场通知为准。禁止把超时、空结果或预报晴天解读为安全，禁止以高德常规天气替代预警。[和风归因](https://developer.qweather.com/attribution.html) · [中央气象台](https://www.nmc.cn/publish/alarm.html)
- 退出码 2 表示部分来源或字段缺失。保留成功结果，检查 missing 和各自时间。退出码 1 时检查行程或运行环境。只有实际完成核对才把 rechecks.weather 标为 verified。预警不可用且没有独立核查时保留 unknown。天气分歧单列，绝不平均。逐小时抓重点出行时段，降水摘要按发布时间解读。
- 把简明、带复核日期的结论写入 day.weather，变化条件写入 weather_decision、plan_b 和受影响 POI 的 indoor_backup。weather_plan 记录来源、适用范围及备选动作。临行 24 小时内复查带时区的 checked_at。途中改动按受影响日期复查。构建器保持离线，预先完成查询与人工决策，不在构建或测试时默默消耗接口调用。

```json
{
  "weather_points": [
    {"label": "城区", "center": [112.45, 34.68], "adcode": "410303"},
    {"label": "景区", "center": [112.47, 34.56]}
  ]
}
```

## 配置天气凭据

使用和风控制台的 API Host、项目 ID 和 JWT 凭据 ID。以运行脚本的系统用户，在 `~/.travel-planner/qweather/`（权限 700）保存 `account.json`、`ed25519-private.pem` 和 `ed25519-public.pem`（三个文件均为权限 600）。在控制台登记对应的 Ed25519 公钥。已有密钥可继续使用。

以下为 `account.json` 的占位示例。`host` 填控制台分配的主机名，省略协议与路径。`sub` 填项目 ID，`kid` 填该项目关联的 Ed25519 凭据 ID。`iss` 可省略，已获配置明确要求签发者时填对应值。

```json
{
  "host": "replace-me.qweatherapi.com",
  "sub": "YOUR_PROJECT_ID",
  "kid": "YOUR_CREDENTIAL_ID",
  "fingerprint": "REPLACE_WITH_64_LOWERCASE_HEX_DIGITS"
}
```

将下列命令输出填入 `fingerprint`。脚本用相同方式校验公钥，再签发并本地验签短期 JWT。

```bash
node -e 'const fs=require("node:fs"), crypto=require("node:crypto"); console.log(crypto.createHash("sha256").update(fs.readFileSync(process.argv[1],"utf8").trim()).digest("hex"))' ~/.travel-planner/qweather/ed25519-public.pem
```

高德使用环境变量 `AMAP_MCP_KEY` 或权限 600 的 `~/.travel-planner/config` 中的同名 Web 服务凭据。本机查询和代理不使用地图 JS Key。配置、密钥、JWT 和含凭据的链接仅留在授权环境，禁止放进行程、仓库、日志和网页。天气来源字段使用无需凭据的公开链接。

## GitHub Pages 上的动态天气

### 默认使用网站专用 API Key

- 在 `days[].weather_links` 逐个写 `label` 与实查过的中央气象台城市预报 `url`，限定 www.nmc.cn 的公开预报页。多地和备选方案分别核对。可用 `weather_hint` 说明山地风雪、预报时效和海拔差。无需密钥的外链只在联网网页可用，不能冒充已收到和风预报。代理模式同日各方案的天气代表点须一致，覆盖不到时另查变化地点。
- HTTPS 托管交互版默认由浏览器直接请求和风，使用网站专用 API Key。本机规划和复核仍用上面的 JWT。静态展开版、Markdown、文件预览只读计划记录。生成器与定制样式都应保留和风接入、官方预警入口和数据归因，不擅自替换天气供应商。
- 在和风控制台为网站单独创建 API KEY 凭据。仅开放天气预报、天气预警、分钟降水，不开放控制台权限。应用限制可选“不限制”或“网站”，沿用用户已选设置，不自动变更。若选“网站”，只填发布域名，省略协议和路径。选“不限制”时，取得密钥的人可以从其他来源消耗额度。不要在 HTML、源码、行程、网址、构建日志、聊天或仓库内嵌密钥。网站限制不能保护公开的密钥。参考[和风安全指南](https://dev.qweather.com/docs/best-practices/security-guidelines/)和[请求量限制公告](https://blog.qweather.com/announce/request-volume-limit-for-api-key/)。
- 在可信托管页打开“行程天气 → 和风天气设置”，输入和风控制台的 API Host 和网站专用 Key。默认仅在当前页面内存中使用，勾选记住后保存在该标签页同来源的会话存储，可随时清除。同来源的其他页面也能读取会话存储，公共设备上请勿勾选。访客没有凭据也能读计划及查中央气象台。代访客统一提供天气时可用下方代理。
- 每次仅查当前所选区域或已公开站点，坐标保留两位小数，不导出私有 weather_points。使用 X-QW-Api-Key 请求头，限定和风 HTTPS 主机，禁止重定向。预报期内按行程日查询，远期单列今日参考，行程过期只看计划。浏览器沿用逐项缓存，遇 401、403 或 429 停止自动请求和风，检查凭据、产品权限和额度后手动重试。如设置了网站限制，还要核对来源域名。已加载的高德 JS API 可独立提供区县对照，预警缺失时查中央气象台。
- 交付前核对受信任域名、跨域响应、切换地点、清除凭据、限流及断网状态。未用真实 Key 验证时明确说明。只检查到本机签名不能判定托管页已接入。

### 可选的只读代理

显式配置 weather_endpoint 时优先使用已有 HTTPS 服务，网页不显示 Key 输入。仅在另获部署授权后配置服务器。GitHub Pages 只托管 HTML，服务端脚本、天气清单和凭据应保存在非公开目录。以下为可选部署流程。

1. 从同一份行程生成最小天气清单，包括日期、日序、代表点、可选行政区及由这些字段生成的 `weather_id`。保存在非公开目录。交互版只嵌入天气标识，省略查询专用的 `weather_points`。服务响应会公开地标名称，务必选用可公开的标签。页面核对响应中的天气标识是否与本日一致。路线调整后重新生成交互版和清单并重启服务。每套行程使用独立服务地址。
2. 在获授权的服务器上只放 scripts/weather.cjs、最小清单和天气专用凭据。使用独立系统用户，按[天气凭据配置](#配置天气凭据)单独配置和风签名文件和高德 AMAP_MCP_KEY，禁止复制包含其他平台授权的配置。配额、计费和展示许可按两家控制台核对。部署前检查来源要求。[和风归因](https://developer.qweather.com/attribution.html)
3. 以 Pages 的实际 origin 启动，仅填写协议和主机，不带仓库路径。示例域名仅作占位。默认监听 127.0.0.1:18765，可用 PORT 修改。由受控的 HTTPS 反向代理把 /weather/ 转给该进程并保留 Origin，配置限流、调用额度告警与进程托管。CORS 限制浏览器来源，不能充当鉴权。站点公开后天气结果也应按公开数据处理。服务只接受已登记的日序和日期，拒绝任意坐标、额外查询参数与转发地址。

```bash
umask 077
node scripts/weather.cjs manifest /path/to/trip.json > /private/path/points.json
node scripts/weather.cjs serve /private/path/points.json https://example.github.io
```

4. 在行程顶层填写 `"weather_endpoint": "https://weather.example.org/weather"`，重新生成交互版。仅本机联调可用 http://127.0.0.1:端口/weather，前端也须从另一回环 HTTP 端口提供，不能通过 file:// 验证跨域。不要发布回环地址。实际部署后，从目标域名检查当前日、跨日、手机、断网与预警原文。
5. 交互版按正在查看的日期拉取，切日、恢复前台和联网时复核，前台每约 5 分钟刷新，也能手动刷新。服务端按地点合并请求，预警缓存 5 分钟，实况和短时降水 10 分钟，逐小时 30 分钟，和风逐日 2 小时，高德实况 1 小时、预报 3 小时。失败短暂缓存 1 分钟。刷新不会强制供应商更新。没有后台推送，关闭页面后不会持续查询。接口数据可能延迟，紧急情况以当地官方通知为准。
