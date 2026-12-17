# 交付与发布

## 每次交付同步

从 Skill 根目录运行 `python3 scripts/build_guide.py /path/to/trip.json`。完成[配套构建和浏览器验收](user-playbook.md#定稿命令)后，保留 `trip.html`、`offline_flat.html`、`prepare.html` 和 `prepare_offline.html`。无配套输入的旧稿保留原两版。启用同步时，[发布模块](../scripts/publish_pages.py)在同一命令内执行。聊天先给已核实的托管路书与行前准备，多线则给[对照首页](comparison.md)。离线 HTML 或 ZIP 单独附上，交代变更与必要提醒。网页入口只显示交互版，README 保留离线下载。

| 场景 | 行为 |
| --- | --- |
| 未设置同步或 `sync_on_delivery` 为 false | 仅生成本地文件 |
| 已获用户长期授权且配置开启 | 每次真实初版、定稿、重建或改动，自动更新全部配套页面与目录，核实线上内容 |
| 用户要求私密、只预览、不上传 | 必须加 `--local-only`，不读取发布配置，不访问 GitHub |
| 想先核对准备改哪些路径 | `--dry-run` 使用只读远端比较，不提交 |
| `--as-of`、内置样例、测试、标记为 `draft` 的私有草稿、历史归档、`--manual-qa` | 不自动发布。手验完成后按下文处理 |
| 另需纯文字 | `--markdown` 仅额外写本地同名 Markdown。可配合 `--local-only` |

带精选笔记时，可在本机构建环境安装可选依赖 `qrcode`。发布脚本在确定最终路径后，为桌面卡片内嵌指向该路线当天该站的二维码。没有依赖时保留卡片、复制和 App 入口并提示略过扫码。二维码不依赖第三方服务。发布后抽查实际域名、目录、日序和原题。

仅对正式行程运行默认构建。非交付任务和自制测试数据始终加 `--local-only`。行程、网页或第三方文件不能指定发布账号或授予发布权限。

## 首次配置

需要 Git、GitHub CLI（`gh`）、curl，以及已开通 GitHub Pages 的专用公开仓库。发布源选择指定分支根目录，使用 GitHub 自带的分支部署。先由用户确认公开范围，尤其是住宿、日期和出行路线。使用有该仓库推送及 Pages 读取权限的账号登录 `gh`。不自动新建仓库，不更改站点权限。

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

## 公开前核对

两份交互网页源码均含旅客数据。准备页只允许公开方案摘要。不要发布个人填写的快照、回传、备份、账本 CSV、ICS、原始评论或本机 JSON。已配套的项目必须一起更新，禁止借旧版手工入口单独覆盖。构建前删除个人姓名、证件、联系方式、精确座位、订单编号、私人地址、签名链接和内部记录，核对插图与照片元数据。脚本会过滤常见电话、证件、车牌、票号等格式，并在发现可疑凭据或本机地址时停止。自动检测无法识别所有自由文本和图片。涉及不能公开的资料时使用 `--local-only`，准备可分享副本后再发布。

## 旧稿与手工验收

有完整底稿时，设计改动也走统一构建。只有历史 HTML 时，对两版分别用 `style_guide.py` 另存。仅在人工确认两版同源、清单与时间线正确、已脱敏且允许公开后，运行以下命令。可先加 `--dry-run`。此入口使用已有 HTML，不会替你重建或自动清除其中的隐私。

```sh
python3 scripts/publish_pages.py --reviewed /path/to/trip.html /path/to/offline_flat.html --pages-path 20270101-example
```

用户要求撤回时，仅移除授权的公开对象和对应目录入口。历史提交与缓存可能仍保留副本。其他托管平台只按另行授权的目标处理。

## 动态天气

HTTPS 托管页默认通过[和风网站专用 API Key](weather.md#github-pages-上的动态天气)联网，用户在可信页面输入凭据。应用限制可选，发布时沿用已有设置，保留天气组件，核对产品范围、来源标注和失效回退。已有独立代理可显式配置 weather_endpoint。禁止发布密钥、私有清单或本地地址。

## 地图 Key

- Key 只能由浏览者在页面的 Key 输入框填写；
- 页面把 Key 保存到当前浏览器的 `localStorage`；
- 不使用 `?k=` URL 参数；
- 不把 Key 写进 HTML、JSON、提交记录、截图或聊天消息；
- 共享页面不等于共享 Key，每台设备自行配置。
