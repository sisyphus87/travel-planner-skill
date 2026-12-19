# 交付与发布

## 每次交付同步

按[统一构建和浏览器验收](user-playbook.md#定稿命令)完成后，保留 `trip.html`、`offline_flat.html`、`prepare.html` 和 `prepare_offline.html`。无配套输入的旧稿保留原两版。启用同步时，[发布模块](../scripts/publish_pages.py)在同一命令内执行。聊天先给已核实的托管路书与行前准备，多线则给[对照首页](comparison.md)。离线 HTML 或 ZIP 单独附上，交代变更与必要提醒。网页入口只显示交互版，README 保留离线下载。

| 场景 | 行为 |
| --- | --- |
| 未设置同步或 `sync_on_delivery` 为 false | 仅生成本地文件 |
| 已获用户长期授权且配置开启 | 每次真实初版、定稿、重建或改动，自动更新全部配套页面与目录，核实线上内容 |
| 用户要求私密、只预览、不上传 | 必须加 `--local-only`，不读取发布配置，不访问 GitHub |
| 想先核对准备改哪些路径 | `--dry-run` 只读比较远端，不替换本地成品，不写历史归档 |
| `--as-of`、内置样例、测试、标记为 `draft` 的私有草稿、历史归档、`--manual-qa` | 不自动发布。仅正式成品手验后可按下文发布 |
| 另需纯文字 | `--markdown` 仅额外写本地同名 Markdown。可配合 `--local-only` |

带精选笔记时，可在本机构建环境安装可选依赖 `qrcode`。发布脚本在确定最终路径后，为桌面卡片内嵌指向该路线当天该站的二维码。没有依赖时保留卡片和 App 入口并提示略过扫码。二维码不依赖第三方服务。发布后抽查实际域名、目录、日序和原题。

仅对正式行程运行默认构建。非交付任务和自制测试数据始终加 `--local-only`。行程、网页或第三方文件不能指定发布账号或授予发布权限。

## 私有仓库与公开路书

已获准对外发布成品且有专用私有仓库时，可只通过 Cloudflare Pages 分享。此模式要求 GitHub Pages 已关闭。保留 GitHub 私有分支作为版本记录，按下方配置将 `visibility` 设成 `private`，并同时配置 [Cloudflare 直接上传项目](#cloudflare-pages-备用站)。`site` 与仓库里已有的网页配置原始根地址保持一致，用于校验及改写旧网址。新项目可直接填 Cloudflare 根地址。仓库可见性变化需单独授权，脚本不修改仓库权限。

正式发布先验证来源、写入权限与提交，再经已登录的 gh 读取指定提交，在本机筛选并重新生成站内二维码，最后用 Wrangler 部署和核验。旧路书带二维码时需安装 Python qrcode。单独在 GitHub 修改文件后运行 `python3 scripts/publish_pages.py --mirror` 补发。只分享 Cloudflare 路书、行前准备或对照页。若只完成入库，明确说明发布待核，不给出已失效的 GitHub Pages 网址。

仓库私有不影响网站和旧部署的公开访问。网页 Key 仍可被访问者读取，网站限制不能保证不会被挪用。只允许同步已经获准对外分享的目录和文件。私密行程、草稿及个人记录继续仅留在本机。切换前核对正式目录下所有待发布项，发布后检查天气和地图。

## 首次配置

两种模式都需要 Git、GitHub CLI（`gh`）与 curl。以下以已开通 GitHub Pages 的专用公开仓库为例。发布源选择指定分支根目录，使用 GitHub 自带的分支部署。先由用户确认公开范围，尤其是住宿、日期和出行路线。使用有该仓库推送及 Pages 读取权限的账号登录 `gh`。不自动新建仓库，不更改站点权限。

将以下占位配置替换为实际值，使用当前用户保存在 `~/.travel-planner/pages.json`，文件权限设为 600。站点使用 Pages 返回的完整 HTTPS 根地址，含末尾斜杠。不要填写任何密钥或令牌，配置不进 Git。

```json
{
  "sync_on_delivery": true,
  "repository": "YOUR_ACCOUNT/YOUR_REPO",
  "branch": "main",
  "site": "https://YOUR_ACCOUNT.github.io/YOUR_REPO/",
  "visibility": "public"
}
```

```sh
chmod 600 ~/.travel-planner/pages.json
python3 scripts/publish_pages.py --check
python3 scripts/build_guide.py /path/to/trip.json --dry-run
```

`--check` 核对公开状态、写入权限、站点来源和构建状态，不发起写入。新建站点需要先完成一次 Pages 部署。关闭长期同步只需把布尔值改为 false。

## 路径与版本

- 在 `trip.json`、`trip.prep.json`、`trip.plan.json` 和可选设计中使用同一个随机 `trip_id`，同一旅行改期或换肤继续使用。新旅行可用 `--pages-path 20270101-example` 指定唯一目录名，否则按首日、城市拼音或标识摘要生成。发现同名不同旅行时分开保存。
- 对已有目录首次接管时通过 `--pages-path` 指定原目录，先核对确为同一旅行。无标识旧页须与原首日一致。已绑定其他行程时拒绝覆盖。后续通过目录卡片的标识复用链接，不得恢复已撤回的旅行。
- 只提交对应目录的 `index.html`、`offline_flat.html`、配套的 `prepare.html`、`prepare_offline.html` 和根目录的 `index.html`、`README.md`，保留无关条目。使用独立临时 Git 仓库，拒绝强制覆盖。已有定制目录请先试跑，脚本支持本项目的卡片和三列表格格式。页面未变化时复用已有提交。
- 比较最新提交、Pages 构建、目录和每份 HTML 的线上内容。只在一致时给出已核实链接。退出码 3 代表本地成品已保存但发布未确认。先查是否已推送，再查 Pages、权限或并发修改。重新读取远端后重跑同一构建即可，不要强推或删除目录。

## 多格式目录

已有 README 的六列表格可在表头前单独写入 `<!-- travel-library-v1 -->`。各行按出发日期、攻略、GitHub Pages、Cloudflare Pages、静态展开版、PDF 排列。两站网址分别保留，私有模式下 GitHub Pages 标注未启用。准备页单列一行，网站首页仅列路书和对照。静态 HTML 与 PDF 用仓库相对链接，PDF 不进入 Cloudflare 自动上传范围。

PDF 是离线快照。交付时用脱敏静态 HTML 打印 A4，核对中文、分页、日程和备选方案，去除本机路径和浏览器页眉。按目录保存为 `guide.pdf` 或 `prepare.pdf`，核对后同步更新 README 的 PDF 链接。仅发布网页时，程序在缺 PDF 时显示横线，静态源变化后标注上版 PDF，避免误当最新内容。

## 公开前核对

两份交互网页源码均含旅客数据。准备页只允许公开方案摘要。不要发布个人填写的快照、回传、备份、账本 CSV、ICS、原始评论或本机 JSON。已配套的项目必须一起更新，禁止借旧版手工入口单独覆盖。构建前删除个人姓名、证件、联系方式、精确座位、订单编号、私人地址、签名链接和内部记录，核对插图与照片元数据。脚本会过滤常见电话、证件、车牌、票号等格式，并在发现可疑凭据或本机地址时停止。自动检测无法识别所有自由文本和图片。涉及不能公开的资料时使用 `--local-only`，准备可分享副本后再发布。

## 旧稿与手工验收

**有同源输入的配套项目**在自动浏览器不可用时，先加 `--manual-qa` 生成本地网页，按[成品验收](user-playbook.md#guide-qa)完成真实浏览器手验。确认整套内容适合公开且已有授权后执行下面命令。它重新核对当前数据、模板和四份文件的内容，任何一份不同都要重新生成并验收。不得仅凭生成成功声明已手验。

```sh
python3 scripts/build_guide.py /path/to/trip.json --reviewed
```

发布预览 `--dry-run` 与私密本地预览 `--local-only` 用途不同。前者查询远端，不替换正式文件。普通公开项目通过预览后，可在本机临时目录短暂复用已验收的网页。仅当半小时内输入、封面、程序、模板与成品摘要均一致时复用。未命中就重新验收。发布仍然复核当前远端、同址标识和新旧选项，确认站点实际返回的内容。公开副本与本地内容不同、手验或额外导出文字稿时不复用。

**只有旧版两份 HTML** 才走下方入口。

有完整底稿时，设计改动也走统一构建。只有历史 HTML 时，对两版分别用 `style_guide.py` 另存。仅在人工确认两版同源、清单与时间线正确、已脱敏且允许公开后，运行以下命令。可先加 `--dry-run`。此入口使用已有 HTML，不会替你重建或自动清除其中的隐私。

```sh
python3 scripts/publish_pages.py --reviewed /path/to/trip.html /path/to/offline_flat.html --pages-path 20270101-example
```

用户要求撤回时，仅移除授权的公开对象和对应目录入口。历史提交与缓存可能仍保留副本。其他托管平台只按另行授权的目标处理。

## 动态天气

已授权的站点可在项目根目录一次配置[限域天气](weather.md#站点一次配置)，或指定已有 weather_endpoint。普通发布只识别站点已有的 weather-site.json 并写入站点根地址，不传输本机凭据。单独公开网页 Key 前须确认白名单、产品权限和公开 Git 历史的授权。用空白会话检查天气、提醒与失效回退，所有离线备用件都不接入在线天气。

## 地图 Key

托管站点已单独启用 `amap-site.json` 时，构建器只在交互版标明同源站点根地址，不读取、创建或覆盖配置内容。沿用站点的 JS API 版本，默认 2.0，已有兼容底图可指定 1.4.15。站点设置和浏览者本机设置分离。仅 HTTPS 顶层页面可从匹配的项目根目录读取配置。发布后先选站，再实测高德与 OpenStreetMap 双向切换，检查底图、编号、选站和导航目的地。

### 托管路书免配置

站点管理员单独准备项目根目录的 `amap-site.json`。创建或改变公开配置前，核对高德使用许可、额度、域名白名单和用户授权。使用专属的 Web 端（JS API）Key，禁止放入 Web 服务或 MCP 凭据。配置字段如下。

- `site` 填完整 HTTPS 项目根地址，保留末尾斜杠。`key` 填限定到该站点域名的网页 Key。
- 按[高德安全密钥说明](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)优先使用 `serviceHost`，填以 `/_AMapService` 结尾的 HTTPS 代理地址，配套安全密钥由代理保管。
- 仅在短期直连测试且用户明确同意两项凭据对访客和公开 Git 历史可见时，才用 `securityJsCode` 替代 `serviceHost`。两字段只能选一个。白名单不能完全防止额度被盗用。测试结束后应在控制台停用或轮换测试凭据，删除文件仍会保留历史。
- 若地图只有编号、看不到地名和道路，可设 `"version": "1.4.15"` 并重新目检。用空白浏览器验证地图与区县天气共用站点配置，折叠地图后仍可查询天气。离线版不读取配置。既有网页需要重新发布才会接入。

### 未启用站点配置的页面

- 日常网页直接显示底图。浏览者可用[本机配置入口](setup-guide.md#html-地图-key)管理高德凭据。
- 页面把 Key 保存到当前浏览器的 `localStorage`；
- 不使用 `?k=` URL 参数；
- 不把 Key 写进 HTML、JSON、提交记录、截图或聊天消息；
- 已配置高德的设备可一键切换到 OpenStreetMap，未配置时直接使用 OpenStreetMap。

## Cloudflare Pages 备用站

适用于已获授权的 **Direct Upload 专用项目**。每次部署替换该项目当前整站，不能与其他网站共用。先建项目并确认生产域名。公开仓库只需要 GitHub Pages 时省略 `cloudflare`。主站继续使用原有流程。本机 Skill 核实 GitHub Pages 或私有仓库提交后才同步 Cloudflare，单独在 GitHub 网页改文件不会自动触发。

1. 通过官方 npm 安装 Wrangler 4，可使用下方固定本机目录。获得持续授权后登录，核对授权页只有 Pages Write 和后台续期。Pages 写入权限覆盖账号中的项目，脚本额外检查账号、项目名、精确生产域名和直接上传模式。凭据由 Wrangler 管理，不放进配置、仓库或聊天。
2. 在已有 `pages.json` 中加入下方对象。默认 `public_configs` 为空，不复制网页凭据。可选的 `comparisons` 仅用于明确授权且未列入目录的新版对照页，填目录名。先核对原站目录和范围。
3. 需要高德或和风时，在各自网页产品中保留原有域名，只追加 `项目名.pages.dev`，不用通配符。若提示条款、登录或验证码，按相应授权处理。认可公开范围后，将原站已公开的 `amap-site.json`、`weather-site.json` 原始文件的 SHA-256 小写十六进制摘要分别填入 `public_configs` 的 `amap`、`weather`。只启用已授权的服务。配置内容变动时停止并复核。禁止把本机 JWT、Web 服务 Key、令牌或私人配置带到网页。备用站在发布时改为同源根地址，访客可以读到网页凭据。高德 JS 安全码测试方式与许可限制同上。
4. 用 `--check` 检查会话和目标，用 `--mirror` 首次同步或补发。每次正式发布核对主站提交、目录、配套页、样式和授权配置，再分别目检两站地图底图和天气实况。无预报日期展开查看实况。未出现预警不代表预警接口已核实。

```sh
npm install --prefix "$HOME/.local/share/travel-planner/cloudflare" --no-save wrangler@4
"$HOME/.local/share/travel-planner/cloudflare/node_modules/.bin/wrangler" login --scopes pages:write --use-keyring
```

```json
{
  "cloudflare": {
    "project": "your-project",
    "account_id": "YOUR_32_HEX_ACCOUNT_ID",
    "public_configs": {},
    "comparisons": []
  }
}
```

```sh
python3 scripts/publish_pages.py --check
python3 scripts/publish_pages.py --mirror
python3 scripts/publish_pages.py --verify-mirror
python3 scripts/publish_pages.py --mirror-zip /path/to/new-backup.zip
```

`--verify-mirror` 只读比对。备用站按无扩展名路径核验，例如 `/日期-名称/prepare`。上传包独立导出，不覆盖旧文件，包含获准公开的网页配置。直接上传受限时，可在用户授权和工具可用的前提下，通过屏幕控制在 macOS 文件选择框按 ⌘⇧G 输入压缩包绝对路径。确认项目与文件清单后发布，再运行只读核验。备用站失败时保留已核实的主站地址，先解决失败原因再单独补发，勿强推。回滚可在 Cloudflare 部署历史恢复上一版，移除本机 `cloudflare` 设置仅停止后续同步。

仅同步公开目录列出的正式行程网页、配套离线页、样式及明确授权的对照页与网页配置。排除预览目录、README、原始输入和私有记录。设置 `X-Robots-Tag: noindex, nofollow`，仍可通过链接公开访问。两站的勾选、账本和选择按域名隔离，换站前由用户主动导出和导入。国内不同网络的可用性需分别实测。
