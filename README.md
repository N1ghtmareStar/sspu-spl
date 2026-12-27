# SSPU SP.League · Season 02 / 2027

第二届上海第二工业大学麻雀联赛（SSPU Student Mahjong League）的赛事官方网站。公开站点是纯静态页面，无后端、无外部 CDN，可直接部署到 GitHub Pages、Netlify、Vercel 或任意静态服务器。

> **当前状态：报名进行中（筹备版）。** 第二届报名 QQ 群：`958270146`；官方 Bilibili 账号：`SSPU麻雀部`，直播账号：`幻想梦魇星`；赛事主页：<https://spleague.pages.dev/>（备用：<https://n1ghtmarestar.github.io/sspu-spl/>）。第二届队伍与选手名单尚未确认，当前用八支颜色队占位：金队、蓝队、粉队、青队、橙队、绿队、紫队、红队；每队四名选手暂以「颜色队 + 编号」占位，队徽与头像为临时生成。最终名单公布后统一替换队名、队徽与选手资料。淘汰赛半庄数已沿用上届（半决赛每队 16 个、决赛每队 12 个），常规赛与淘汰赛日期已定档（2027-01-15 至 2027-04-11）。
>
> 第一届 SSPU SP.League（2025–26）的最终排名、奖项与规则对照，已整理在 `archive.html`；完整逐局牌谱在 `records.html`。

---

## 本地预览

在项目目录执行任意静态服务器即可，例如：

```powershell
python -m http.server 8765 --bind 127.0.0.1
```

然后访问 <http://127.0.0.1:8765/>。也可以双击 `start.bat`（需要系统已安装 Python 3）。

> 不建议直接双击 HTML 用 `file://` 打开：Chrome/Edge 对本地文件的 `localStorage` 与部分资源加载有额外限制，录分台的草稿和导出功能可能不稳定。

## 页面

| 页面 | 路径 | 内容 |
|---|---|---|
| 首页 | `index.html` | 主视觉、倒计时、下一比赛日、积分快照、最新赛果、赛制阶梯、队伍墙 |
| 赛程 | `schedule.html` | 按周分组、按月/阶段筛选，展开每个比赛日的桌次与半庄详情；含半决赛/决赛卡片 |
| 积分榜 | `standings.html` | 队伍 / 个人积分榜，含一至四位分布、素点、平均顺位、Top / 连对 / 避四率、最高得点、积分差与晋级线差 |
| 选手数据 | `data.html` | 选手榜单、排序、队伍筛选、CSV 导出、队伍积分分布与战绩表 |
| 参赛队伍 | `teams.html` | 八队卡片、阵容、队伍颜色 |
| 队伍详情 | `team.html?id=t1` | 队伍数据、四名选手、积分走势、近期对局 |
| 赛事手册 | `handbook.html` | 赛制、积分公式、比赛日流程、换人、同分、FAQ；可下载完整细则 DOCX |
| 赛事细则 | `第二届SP.League赛事细则.docx` | 第二届完整竞赛细则；第三部分为暗标竞价组队，第五、第六部分暂未确定 |
| 往届记录 | `archive.html` | 第一届完整排名、六强、常规赛八队、120 正赛半庄的选手数据、赛季奖项、两届规则对照 |
| 往届队伍 | `archive-team.html?id=t1` | 第一届每支队伍的独立历史页：队徽、队名、四名选手、称号、个人介绍与当届战绩 |
| 往届牌谱 | `records.html` | 第一届 120 个正赛半庄的逐局点数、选手与牌谱链接，可按阶段筛选 |
| 录分台 | `admin.html` | 管理员登录后使用：录分、自动算 PT、保存并直接发布到 GitHub、导出 `league.js` / JSON、导入、预览、阵容编辑 |
| 直播画面 | `broadcast.html` | 1920×1080 直播姬 / OBS 浏览器源；左侧四名选手，右侧雀魂游戏捕获，透明或绿幕模式 |
| 导播台 | `director.html` | 本地控制台：改赛事/四家/点数、实时同步、屏幕截图 OCR 四个点数 |

## 赛事图标

- 第一届赛事图标：`assets/archive/league-mark-2025-26.png`，在 `archive.html` 顶部「第一届赛事图标」一栏展示。
- 第二届赛事图标：`assets/brand/league-mark-2026-27.png`，由第一届图标更新赛季年份制作；用于浏览器图标、分享图与 `handbook.html` 顶部标识。
- 两组图标均为 600×600 PNG，白底深蓝，与站点深色背景形成对比。

## 直播画面（直播姬 / OBS）

`broadcast.html` 是独立的 1920×1080 浏览器源，不带头部导航，不写入站点数据。

- 布局：左侧 400px 为赛事 block + 四名选手（座位、队伍、姓名、点数、立绘）；右侧为游戏捕获；底部为话题条。
- 默认背景透明，用于叠在雀魂画面上。
- `broadcast.html?demo=1`：显示示意牌桌，用来单独预览版式。
- `broadcast.html?chroma=1`：游戏区变纯绿，用于直播姬不支持透明时做色度键。
- 听牌展示：在导播台勾选选手的「听牌」，填写待牌（如 `1m 4m 7m`、`2p 5p`、`1z 2z`、`白`、`发`、`中`；`0p/0m/0s` 为红五），直播画面会显示真实麻将牌面，并在听牌/非听牌间做上浮/下移动画。

麻将牌面来自 [FluffyStuff/riichi-mahjong-tiles](https://github.com/FluffyStuff/riichi-mahjong-tiles)（CC0），已本地化到 `assets/tiles/`，不依赖外部 CDN。
- 页面会自动轮询 `/api/state`；由导播台启动后，改分/改名会在 1 秒内同步。直接打开静态页时仍显示 HTML 内置的示例阵容。

### 导播台与自动 OCR

本地导播台会同时提供静态页面和状态接口，只需要启动一个服务：

```powershell
python -m pip install -r requirements-broadcast.txt
python tools/broadcast_server.py
# 或双击 start-director.bat
```

打开 `http://127.0.0.1:8770/director.html`。右侧是直播画面实时预览，左侧修改赛事、四家、点数后点「同步到直播画面」；直播姬的浏览器源应改为：

`http://127.0.0.1:8770/broadcast.html`

OCR 使用步骤：

1. 让雀魂比赛画面显示在屏幕上；
2. 点「截取屏幕」，导播台会自动最小化，截到后面的游戏画面后再恢复；
3. 把四个框拖到四家点数上，拖右下角缩放；框右侧的 `0°/90°/180°/270°` 用来把侧边/对家的数字转正；
4. 点「读取四家点数」；识别成功会填入点数并自动同步；
5. 勾选「自动读取（4 秒）」可持续读取；自动模式不会反复最小化窗口，使用前请把导播台最小化，或放到副屏。

OCR 优先使用 `rapidocr`，未安装时回退到 Windows OCR（`winocr`，中文语言包即可识别数字）。点数框只框数字本身，不要包含选手名或「POINTS」；框越紧越准。OCR 读取的是当前屏幕，不是浏览器里播放的视频，因此直播姬窗口不要盖住游戏点数。

直播姬添加方式：素材 → 浏览器 → URL 填 `http://127.0.0.1:8770/broadcast.html` → 宽高 **严格 1920×1080**（不要填 1480 或自动尺寸）→ 位置 `(0,0)` → 放在游戏层上方。页面会按浏览器源的实际高度自适应，但 16:9 的 1080 高才是标准输出。游戏捕获建议直接铺满 1920×1080，左侧 400px 会被 UI 覆盖。

## 数据更新

### 方式一：录分台（推荐给赛事组）

1. 打开 `admin.html` 并登录。
2. 选择比赛日与桌号，填写每名选手的点数（四人合计 100,000），选择出场选手。
3. 「保存并发布」会先把成绩写入浏览器草稿，再直接提交 `data/league.js` 与页面缓存版本到 GitHub；GitHub Pages 通常 1 分钟内自动部署，不需要再导出文件替换。
4. 首次发布时，在右侧「发布到线上」填写一个 GitHub Fine-grained token：只给 `N1ghtmareStar/sspu-spl` 仓库的 **Contents: Read and write** 权限。Token 只保存在当前页面内存，刷新即失效，不会写入仓库或 `localStorage`。
5. 不想发布时可点「仅保存本地」；侧栏仍保留「导出 league.js / JSON」作为备份。

> 发布使用 GitHub API 直接创建一次提交；如果 GitHub 账号启用了组织 SSO，Token 还需要授权该组织。Token 泄露等同仓库写权限泄露，请只在自己的可信浏览器中使用，发现异常立即在 GitHub 设置中撤销。

### 方式二：直接编辑 `data/league.js`

文件结构：

```js
window.LEAGUE_DATA = {
  meta: { season: 2, year: 2027, dates: "2027.01 — 2027.04", venue: "雀魂 · 比赛场", ... },
  teams: [
    {
      id: "t1", name: "金队", short: "金队", en: "TEAM GOLD",
      fullName: "", color: "#D9B05F", color2: "#352006",
      motto: "队伍资料待公布", logo: "assets/teams/t1.svg",
      players: [
        { id: "t1p1", name: "金队1", en: "JIN 1", avatar: "assets/players/t1p1.svg", role: "captain" }
      ]
    }
  ],
  schedule: [ /* 21 个 regular + 9 个 semifinal + 5 个 final 比赛日 */ ],
  results: [ /* 每桌一条，含两个半庄的 seats */ ],
  penalties: [ /* 可选：{ teamId, stage, points, reason } */ ]
};
```

`title`（称号）与 `intro`（个人介绍/参赛宣言）可省略；没有称号的选手不显示称号标签。`fullName` 是队伍全称，`motto` 是队伍介绍/宣言，两者都会显示在队伍详情页。

`result` 的最小结构：

```js
{ id: "d01-t1", dayId: "d01", table: 1, stage: "regular",
  halves: [
    { no: 1, seats: [
      { seat: 1, teamId: "t1", playerId: "t1p1", score: 45000 },
      { seat: 2, teamId: "t2", playerId: "t2p1", score: 25000 },
      { seat: 3, teamId: "t3", playerId: "t3p1", score: 20000 },
      { seat: 4, teamId: "t4", playerId: "t4p1", score: 5000 }
    ]}
  ]
}
```

半庄点数必须四人合计 100,000；PT 由 `assets/js/core.js` 自动计算，不需要手填。

### 方式三：往届记录

`data/archive.js` 保存第一届的冠军、四支决赛队、六强、常规赛八队、队伍历史身份（队名、队徽、四名选手、称号与介绍）与奖项；`archive.html` 和 `archive-team.html` 只读这份数据，不参与本届积分计算。修改往届档案只需编辑该文件，不会影响 `data/league.js`。`assets/archive/t1..t8.png` 是从赛事文档内嵌图片导出的 384px 队徽，替代了早期的临时 SVG 徽章。

`data/archive-stats.js` 保存 120 个正赛半庄的完整统计：常规赛 84 局、半决赛 24 局、决赛 12 局，包含每队与每名选手的场次、顺位、PT 和平均顺位。`archive.html` 的“逐半庄选手数据”直接读取这份文件，按常规赛 / 半决赛 / 决赛切换；`archive-team.html` 用同一份文件生成每支队伍的历史详情页。

`data/archive-advanced-stats.js` 保存逐局牌谱解析出的和牌率、放铳率、立直率、副露率。目前有效正式牌谱缓存及进阶统计覆盖 **75/120 个正赛半庄（62.5%）**，尚缺 **45 场**（常规赛 9 场、半决赛 24 场、决赛 12 场）；另有 2 场表演赛已单独缓存，不计入正式比赛。120 场是正式比赛总量，75 场是当前有效缓存且已纳入正式进阶统计的数量。样本仍在补齐（公开牌谱源有频率限制），页面上未解析的选手显示 `—`。抓取脚本为 `tools/fetch_archive_paipu.py`，`tools/aggregate_paipu.py` 从牌谱缓存生成该文件。

`data/archive-games.js` 保存第一届 120 个正赛半庄（84 常规 + 24 半决赛 + 12 决赛）与 2 局表演赛，`records.html` 用这份数据渲染逐局牌谱。`tools/import_archive_csv.py` 从赛事牌谱 CSV 生成该文件及 `data/archive-stats.js`：

```powershell
python tools/import_archive_csv.py "C:\path\to\牌谱记录.csv"
```

脚本按雀魂 ID 将账号映射到上届 32 人名单；`松饼咖啡` 是决赛中特级保护动物会的替补，脚本将其 2 局计入 t6。CSV 里另有 2 局 2025-12-21 的表演赛，保留在档案中但不计入正式排名。上届团队总分与选手排名以赛事文档的官方口径为准；120 个正赛半庄的逐局牌谱用于明细、复算与展示。如果重新导出 CSV，重新运行脚本即可。

落奈（playerId `13801631`，队伍 t7）在第一届比赛中使用过两个雀魂昵称：2026-01-11 为 `水龍敬说电影`，2026-01-15 起为 `電音倉鼠`。两者对应同一名选手、同一 playerId，属于昵称更改，不是两名选手，也不是身份异常；不修改选手身份、历史比赛记录或牌谱缓存。

> 逐局记录与旧赛事文档存在一处 **10 PT** 的归属差（青里纱 / 居云 的一局）：雀魂后台在同分时默认按座次决定顺位，而 SPL 规则按同分顺位马点处理，所以导出的逐局 PT 与官方排列不同。CSV 逐局求和时特级常规赛为 −31.5、武装为 −384.3；官方文档为 −21.5 / −394.3。`archive.html` 与 `archive-team.html` 采用官方总分，并在 `tools/import_archive_csv.py` 中用 `OFFICIAL_REGULAR_PLAYER_FIX` 记录这处校正；`records.html` 只展示逐局原始记录，不重新计算总分。该局个人名次统计将居云和青里纱都记为完整第二名；PT 则平分第二名 +5 与第三名 −15 的顺位马点，各使用 −5，最终 PT 均为 −6.4。原始雀魂顺位和 PT 保留，不覆盖。

## 管理员入口

`admin.html` 现在先显示管理员登录页，未登录时不会加载录分界面。当前设有两个账号：

| 账号 | 角色 |
|---|---|
| `sspu` | 赛事负责人 |
| `deepseek` | 技术管理员 |

初始密码由站长单独保存，不写入仓库或 README。登录状态只保存在当前标签页的 `sessionStorage`，8 小时后或关闭标签页即失效；录分台侧栏有「退出管理员」。

账号与密码哈希在 `assets/js/admin-auth.js` 顶部的 `ACCOUNTS` 中。更换密码时，把某个账号的 `salt` 换成新的随机串，并把 `hash` 换成 `sha256(salt + ":" + 新密码)` 的十六进制值即可；不要直接写入明文密码。可以用下面的 Python 片段生成：

```powershell
python -c "import hashlib,secrets; s=secrets.token_hex(8); p=input('new password: '); print('salt =', s); print('hash =', hashlib.sha256((s+':'+p).encode()).hexdigest())"
```

> **安全边界：** 这是纯静态站点上的客户端入口，不是真正的服务端权限。懂技术的人仍可绕过页面直接查看源码或数据；它的作用是阻止普通访客误入录分台、避免录分入口被直接打开。若需要真正的访问控制，应在 GitHub Pages 前加 Cloudflare Access（按邮箱/域名鉴权），或把录分台迁到带登录的后端。GitHub Pages 本身不提供路径级密码保护。

## 计分口径

- 每半庄基准 25,000 点，顺位马点 +45 / +5 / −15 / −35；与上届完全一致。
- 半庄 PT = `(点数 − 25000) / 1000 + 顺位马点`。
- 阶段间继承 50%；第一届比赛场 ID 为 `460732`，官方 Bilibili 账号 `SSPU麻雀部`、直播账号 `土浦高校`。
- 队伍 PT = 该阶段所有半庄 PT 之和；同分时依次比较一位数、二位数、直接对局 PT、队伍名称。
- 常规赛 8 队，前 6 名进入半决赛；半决赛前 4 名进入决赛。
- 半决赛带入常规赛积分的 50%，决赛带入半决赛积分的 50%，均保留 1 位小数。
- 半决赛 6 队单桌轮转，每半庄 4 队出战，每队 16 个半庄；决赛 4 强同场，每队 12 个半庄，沿用第一届淘汰赛规模。

> 上届（2025–26）同样使用 25,000 返点、45/5/−15/−35；常规赛 42 个半庄、前 6 名进入半决赛，淘汰赛每队 16 / 12 个半庄。两届 PT 口径一致，数据、奖项与积分仍分表展示；上届只作为档案。

## 赛程设定（已定档）

- 常规赛 21 个比赛日：2027-01-15 至 2027-02-26，沿用第一届周节奏（周四/周五夜场，周日午场与夜场两场；首周从周五开始，收官周相应调整）；春节周休赛。
- 每个比赛日 2 桌 × 2 个半庄；单队每日常规赛 2 个半庄，21 个比赛日共 42 个半庄。
- 半决赛 2027-03-04 至 03-28，沿用上届的 9 个比赛日节奏：周四/周五各 2 桌，周日 4 桌；其中 **3 月 21 日停赛**，当天 4 桌顺延至 3 月 28 日。每桌 1 个半庄，6 队单桌轮转，8 进 6 后 6 进 4，每队 16 个半庄。
- 决赛 2027-04-01 至 04-11，沿用上届的 5 个比赛日节奏：前四个比赛日各 2 桌，最后一个周日 4 桌；每桌 1 个半庄，4 强同场，每队 12 个半庄。
- 上述淘汰赛日期与半庄数已确认；具体桌号、开赛时间与转播安排以赛务组公告为准。

## 视觉与素材

- 深色竞技风：`#07080b` 底、金色 `#d8b05f` 点缀、宋体中文标题 + Bahnschrift/DIN 数字。
- 八支队伍各有独立色与 SVG 队徽；选手头像是可替换的 SVG 占位。
- 所有字体使用系统字体，不依赖 Google Fonts；可离线打开。
- 图片：`assets/teams/`、`assets/players/`、`assets/brand/`。

替换队徽/头像：保持文件名不变直接覆盖即可；或在 `data/league.js` 里改 `logo` / `avatar` 路径。头像建议 1:1 方形，队徽建议正方形或 1:1。

## 部署

### Cloudflare Pages（当前主地址）

主地址：<https://spleague.pages.dev/>。Cloudflare Pages 项目名为 `spleague`，使用 Direct Upload 手动发布。

1. 首次使用先运行 `npx --yes wrangler@latest login` 完成 Cloudflare 授权；
2. 修改站点后运行 `deploy-cloudflare.bat`；
3. 脚本会先用 `python tools\build_cloudflare_pages.py` 把 HTML、`assets/`、`data/`、`.nojekyll` 和 `robots.txt` 复制到 `cloudflare-pages/`，再执行 `npx --yes wrangler pages deploy cloudflare-pages --project-name=spleague --branch=main`。文档、测试、工具、预览图和本地导播状态不会上传。

### GitHub Pages

1. 新建仓库，把本目录所有文件推送到 `main`。
2. Settings → Pages → Source 选 `Deploy from a branch`，分支 `main`，目录 `/ (root)`。
3. 等待发布即可。项目已带 `.nojekyll`，不需要额外构建。

### Netlify / Vercel

直接拖拽整个目录，或连接仓库；不需要 build command，publish directory 填根目录。

### 自定义域名

在静态托管平台绑定域名即可。所有路径都是相对路径，放在子目录（例如 `/spl/`）也能正常工作。

## 宣传素材

`promo/` 目录包含可直接发布的报名海报、赛程海报、赛制海报、横版主视觉，以及完整的宣传文案库：

- `promo/poster-register.png`（1080×1440）
- `promo/poster-schedule.png`（1080×1440）
- `promo/poster-format.png`（1080×1440）
- `promo/poster-wide.png`（1920×1080）
- `promo/copy.md`（公告、短文案、Bilibili 动态、赛程/战报/直播模板与 FAQ）

海报二维码指向当前 GitHub Pages 赛事主页，文案统一使用报名 QQ 群 `958270146`、官方 Bilibili `SSPU麻雀部` 与比赛场地 `雀魂 · 比赛场`。具体说明见 `promo/README.md`。

## 已知限制 / 后续

- `data/league.js` 当前 8 队 / 32 名选手使用颜色占位：金队、蓝队、粉队、青队、橙队、绿队、紫队、红队，每队选手为「颜色队 + 编号」；`meta.rosterSource` 标记为“第二届队伍与选手待定（颜色占位）”。最终名单确定后，请用录分台的“阵容与设置”或 `tools/build_data.py` 统一替换队名、选手、队长、队徽、称号与介绍。
- `data/archive.js` 是上届独立档案，不参与本届计算；上届冠军为唐诗麻将，奖项与完整排名见 `archive.html`。
- 赛事手册中「最低出场半庄」「迟到罚则」「比赛场房间设置」等条目仍按筹备口径撰写；第一届的 6 半庄最低出场、25,000 返点等只作为档案对照，不自动套用到本届。
- 录分台有客户端管理员入口（账号 `sspu` / `deepseek`），但 GitHub Pages 是静态托管，没有服务端鉴权；该入口只能挡住普通访问，不能当作真正的安全边界。需要强权限时使用 Cloudflare Access 或后端登录。
- 数据页在窄屏上会自动切换为卡片列表；桌面端表格在窗口极窄时仍可横向滑动。
- 预览完整赛季效果：在任意页面加 `?demo=1`（例如 `index.html?demo=1`）；预览录分草稿加 `?preview=1`；截图/无动画模式加 `?static=1`。
- 选手头像的 SVG 大字是占位；如果只改选手姓名而不换头像，头像上的字不会自动变，需要替换对应 SVG。

## 参考

- 视觉与信息架构参考：2026 上海高校立直联赛官网 <http://rcu-league.com/sgs/index.html>。
- 赛制参考：M.League -style 8 队双半庄联赛；具体规则以赛事组最终公告为准。
