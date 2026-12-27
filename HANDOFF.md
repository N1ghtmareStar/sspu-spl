# SSPU SP.League Season 02 — 项目交接说明

> 给接手模型/ChatGPT 看：先读这一份，再按需读 `README.md` 和具体文件。项目目录：
> `C:\Users\疯狂窝瓜\Documents\deepseek-harness\default-workspace\sspu-spl`
> 远端仓库：`https://github.com/N1ghtmareStar/sspu-spl`，分支 `main`。
> 线上主地址：`https://spleague.pages.dev/`（Cloudflare Pages 项目 `spleague`，Direct Upload；更新站点后运行 `deploy-cloudflare.bat` 重新部署）。
> 备用地址：`https://n1ghtmarestar.github.io/sspu-spl/`（GitHub Pages）。

## 1. 项目背景与目标

这是**第二届 SSPU SP.League（上海第二工业大学麻雀联赛，Season 02 / 2027）**的赛事网站，视觉参考 2026 上海高校立直联赛和日式麻将联赛转播 UI。目标是：

1. 公开站点：首页、赛程、积分榜、选手数据、队伍/队伍详情、手册、往届记录、逐局牌谱；
2. 记录第二届比赛成绩并自动计算 PT、排名、队伍/个人统计；
3. 管理员录分后可以直接发布到 GitHub Pages，不必手工改数据文件；
4. 直播场景：一个 1920×1080 的直播姬/OBS 浏览器源，以及本地导播台，能实时改四家姓名/点数/听牌/日期/局数，并用屏幕 OCR 读点数；
5. 往届归档：第一届完整排名、奖项、120 个正赛半庄的逐局数据和选手统计。

这是**纯静态站点 + 本地可选导播服务**，没有线上数据库。公开站点可部署 GitHub Pages；录分台的 `保存并发布` 通过浏览器里粘贴的 GitHub Fine-grained token 直接提交 `data/league.js` 和页面缓存版本。

## 2. 当前赛制和规则（S2）

这些是当前 `data/league.js` 和页面/手册采用的版本，不能按旧需求随意改回：

- 8 支队伍，每队 4 名登记选手；常规赛每队 21 个比赛日、每个比赛日 2 桌 × 2 半庄，每队共 **42 半庄**；
- 常规赛前 **6** 名进半决赛；半决赛 6 队，每队 **16 半庄**；半决赛前 **4** 名进决赛；决赛 4 队，每队 **12 半庄**；
- 结算：`PT = (最终点数 - 25000) / 1000 + 顺位马点`，马点 `+45 / +5 / -15 / -35`；
- 阶段间继承 **50%**，保留 1 位小数；
- 赛程当前为：常规赛 `2027-01-15 → 2027-02-26`；半决赛 `2027-03-04 → 2027-03-28`（03-21 停赛，当天 4 桌顺延至 03-28）；决赛 `2027-04-01 → 2027-04-11`（`meta.dates` 写的是整个赛季 `2027-01-15 → 2027-04-11`）；
- 总赛程共 35 个比赛日：21 个 regular、9 个 semifinal、5 个 final；
- 半决赛/决赛每天 2 或 4 桌、每桌 1 个半庄，具体桌数按 `tools/build_data.py` 和 `data/league.js` 里的 `tables/seedIdx` 决定；每队仍然是半决赛 16、决赛 12；
- 日期、半决赛/决赛规模已按用户确认固定；不要改回 26 天、30,000 返点或 8→4。用户在 2027 年前期明确要求：第一届 25,000 返点和 45/5/-15/-35 与第二届的 30,000/50/10/-10/-30 在 PT 上等价；当前采用第一届的 25,000 原始规则。

**特别注意：S2 队伍和选手目前是占位数据。** 第二届报名名单尚未确定，当前 8 队为：

- 金队、蓝队、粉队、青队、橙队、绿队、紫队、红队；
- 32 名选手为“金队1…金队4”之类占位，头像队徽为生成的临时 SVG；
- `meta.placeholder = true`, `meta.draft = true`；
- 真实的第一届队伍/选手资料保留在往届档案，不要用第二届占位数据覆盖。

## 3. 页面与代码结构

主要页面（全部在项目根目录）：

| 页面 | 作用 |
|---|---|
| `index.html` | 首页主视觉、倒计时、下场比赛、积分快照、最新赛果、赛制阶梯、队伍墙、上届冠军条 |
| `schedule.html` | 35 个比赛日、阶段/月份筛选、每桌详情、半决赛/决赛卡 |
| `standings.html` | 第二届队伍/个人积分榜；含总积分、对局数、1–4 位次数、积分差、晋级线差、继承分（淘汰赛）、Top率、连对率、避四率、最高得点 |
| `data.html` | 选手榜单、排序、队伍筛选、CSV 导出、队伍积分分布 |
| `teams.html` / `team.html?id=t1` | 第二届队伍占位页；队名、选手、宣言字段可替换 |
| `handbook.html` | 规则手册；会链接 `第二届SP.League赛事细则.docx` |
| `archive.html` | 往届记录：冠军、最终四强、六强、常规赛 8 队、选手逐半庄数据、奖项、两届规则对照 |
| `archive-team.html?id=t1` | 往届队伍历史详情页，使用第一届真实队徽/头像/称号/介绍 |
| `records.html` | 第一届 120 正赛半庄的逐局牌谱（另有 2 局表演赛） |
| `admin.html` | 录分台：管理员登录、录分、自动算 PT、保存并发布 GitHub、导出/导入、阵容编辑 |
| `broadcast.html` | 直播姬/OBS 1920×1080 浏览器源 |
| `director.html` | 本地导播台（控制 `broadcast.html`，和 OCR） |

数据/核心文件：

- `assets/js/core.js`：`window.SPL` 计算引擎、导航、格式化、积分/统计/排名/趋势/导出等；
- `assets/js/pages.js`：静态站点各页面渲染（`P.home`, `P.schedule`, `P.standings`, `P.data`, `P.teams`, `P.team`, `P.archive`, `P.archiveTeam`, `P.records` 等）；
- `assets/js/admin.js`、`assets/js/admin-auth.js`：录分台；
- `assets/css/style.css`：公开站点和录分台样式；
- `data/league.js`：第二届基础数据（当前 `results` 为空），由 `tools/build_data.py` 生成；
- `data/demo.js`：第二届完整赛季演示数据（`?demo=1` 使用）；
- `data/archive.js`：第一届最终四强/六强/常规赛/奖项/冠军等摘要；
- `data/archive-games.js`：第一届 120 正赛 + 2 表演赛逐半庄数据；
- `data/archive-advanced-stats.js`：第一届选手进阶统计（**目前汇总 75/120 正赛（62.5%）；尚缺 45 场（常规赛 9、半决赛 24、决赛 12）**，详见第 6 节）；
- `assets/tiles/*.svg`：真实麻将牌面（FluffyStuff CC0，已本地化，不依赖 CDN）。

常用生成/工具脚本：

- `tools/build_data.py`：生成 S2 `data/league.js`、`data/demo.js`、队伍/选手 SVG（占位或改配置后重新生成）；
- `tools/import_archive_csv.py`：从雀魂导出的 CSV 生成 `data/archive-games.js` 和 `data/archive-stats.js`；
- `tools/aggregate_paipu.py`：汇总 `data/paipu-cache/` 里的雀魂牌谱 JSON，生成 `data/archive-advanced-stats.js`；
- `tools/build_rules_docx.py`：生成第二届规则 DOCX；
- `tools/broadcast_server.py`：本地导播 + 静态服务 + OCR；
- `tools/build_zip.py`：打包部署 zip 到上一级 `SSPU-SPL-Season02.zip`；
- `tools/fetch_archive_*.py`：旧的 S1 牌谱抓取实验脚本，当前状态见后文。

页面资源带 `?v=` 缓存版本（不同页面目前都在用 `?v=20271207...` 一类的版本号），改 JS/CSS 后要同步提升，否则用户浏览器可能拿旧文件。**不要用 PowerShell 的 `Get-Content -Raw | Set-Content` 处理含中文的 HTML**，项目之前遇到过 UTF-8 乱码/截断；用 edit 工具或 Python 先完整读取再写入。

## 4. 录分台和数据更新

`admin.html`：

- 本地草稿存 `localStorage`，可导出 `league.js` / JSON；
- 默认发布仓库 `N1ghtmareStar/sspu-spl`，分支 `main`；发布时会更新 `data/league.js` 并把页面引用的缓存版本递增；
- GitHub token 只存在当前页面内存，不写入仓库/本地存储；需要 Contents Read/Write；
- 账号登录信息是本地前端校验，不等同真正后端权限；录分文件公开可访问。禁止把真实 token 写进仓库或文档。
- `?preview=1` 可叠加本地草稿；`?demo=1` 使用 demo 数据。

若接手后要做真正后台，这是当前最大架构缺口之一。

## 5. 直播画面和导播台

### 5.1 直播画面

`broadcast.html` 是独立 1920×1080 页面，默认透明，用于叠加在直播姬的游戏捕获上：

- 左上/左栏：赛事标识、LIVE、日期标签、当前 `试合 · 局数`（局数由导播台 `round` 字段输入，如 `东 3 局 1 本场`，界面规范化成 `东3局1本场`）；
- 左侧 400px 全高，四名选手：座位（东/南/西/北）、队伍、姓名、点数、立绘；
- 顶部 56px 横条：LIVE、赛事名、日期、试合/桌号/时间；右上角是局数/桌号；
- 底部 56px 从 `x=400` 开始（左侧选手栏一直到底），右下角 ON AIR；
- `?demo=1`：显示示意牌桌，方便预览；`?chroma=1`：游戏区纯绿，供直播姬色度键；
- 正常访问（不带 demo/chroma）时右侧为透明洞，用于叠雀魂游戏捕获；
- 选手有 `tenpai`（听牌）和 `wait`（待牌）字段。勾选听牌后姓名/点数向上移动，显示 `待牌` 列表；取消后向下动画并淡出；牌面是 `assets/tiles/` 里真实麻将 SVG 牌，不是文字方块；
- 待牌输入：`1m 4m 7m`、`2p 5p`、`1z 2z`、`东 南 西 北 白 发 中`；`0p/0m/0s` 映射为红五；推荐使用空格分隔（当前 `waitTokens` 主要按单张牌正则匹配，紧凑式如 `147m` 不可靠）；
- `broadcast.js` 在 8770 服务下会每 ~1 秒轮询 `/api/state`；直接开静态服务器是内置示例数据，不会同步。

### 5.2 导播台服务

启动：

```powershell
python -m pip install -r requirements-broadcast.txt
python tools/broadcast_server.py
# 或双击 start-director.bat（脚本现在会先起服务，约 2 秒后开浏览器）
```

URL：`http://127.0.0.1:8770/director.html`，直播源 `http://127.0.0.1:8770/broadcast.html`。

服务端接口：

- `GET /api/state`、`POST /api/state`（状态保存在 `data/broadcast-state.json`）；
- `GET /api/screen`、`POST /api/screen`（截屏；默认先枚举并最小化标题含「导播台」/Director Console 的窗口，0.55 秒后抓屏再恢复）；
- `POST /api/ocr`（抓屏 + 裁切四个点数框 + 旋转 + 灰度/对比度/放大 + 数字识别）；
- 静态文件（root = 项目目录）。

当前服务没有实现 `/api/health` 路由；不要将其作为可用的健康检查接口。

OCR 要点：

- 优先 `rapidocr`，回退 Windows OCR（`winocr`）。`requirements-broadcast.txt` 是依赖清单；
- 导播台每名选手的框有 `0/90/180/270` 旋转；
- 截图框只框点数数字本身，不要包含“POINTS”或名字；框越紧越准；
- 手动截屏会自动最小化/恢复导播台窗口；自动读取每 4 秒执行，不自动最小化，否则会闪烁，自动模式需要把导播台最小化或放副屏；
- 目前 OCR 只读取屏幕像素，**不读取直播姬内部捕获**；直播姬窗口不要遮住游戏点数。

### 5.3 浏览器观看/控制限制

- 浏览器可以直接打开导播台并控制 overlay；但不能直接导入直播姬内部的节目流，直播姬没有对外预览 API，浏览器也不能点直播姬的开始/停止；
- 若要“一个浏览器里看节目画面 + 控制”，可考虑浏览器 `getDisplayMedia` 共享直播姬/雀魂窗口（目前**没有实现**）；
- 另一台设备控制需把 8770 绑定到局域网并加鉴权；当前只监听 `127.0.0.1`，仅本机；
- 浏览器源在直播姬里要设 1920×1080，位置 (0,0) 放在游戏捕获上方；游戏捕获也铺满 1920×1080。若透明不生效用 `?chroma=1` + 色度键。

## 6. 第一届档案和选手统计

已导入的真实第一届数据：

- `data/archive-games.js`：**122 局** = 84 常规 + 24 半决赛 + 12 决赛 + 2 表演赛（2025-12-21，不计正式排名）；`stageCounts` 已区分 `extra`；
- 120 正赛逐局有选手、四位点数、PT、牌谱链接；`records.html` 可筛选；
- `data/archive-advanced-stats.js`：目前 `officialGames = 75`（有效正式缓存 75/120，完成率 62.5%），32 名选手都有部分样本（每人 `games` 是已处理局数，不是 42）；**还差 45 个正赛半庄（常规赛 9 场、半决赛 24 场、决赛 12 场）**；2 场表演赛已单独缓存，不计入正式比赛；
- 牌谱缓存 `data/paipu-cache/` 里当前约 77 个文件（包含正式和表演赛）；早期用雀魂牌谱接口抓取；ninklang 公共接口、雀魂桌面端/Tensoul 账号抓取都试过，受 rate limit/error 540 影响，后续可能要继续补齐；
- CSV 源：用户提供的 `C:\Users\疯狂窝瓜\Downloads\牌谱记录-赛事460732-第一届SSPU SP.League.csv`；
- CSV 里有账号/别名映射，`松饼咖啡` 是决赛替补（t6 特级保护动物会），其 2 局计入队伍总 PT 但没进入四人注册 roster；
- 落奈（playerId `13801631`，队伍 t7）在第一届使用过两个雀魂昵称：2026-01-11 为 `水龍敬说电影`，2026-01-15 起为 `電音倉鼠`。两者对应同一名选手、同一 playerId，属于昵称更改，不是两名选手，也不是身份异常；不修改选手身份、历史比赛记录、牌谱缓存或统计数据。
- 官方赛事文档中 t6/t7 常规总分有 10 pt 归属差（青里纱/居云），档案总分沿用官方文档；牌谱逐局统计可能呈现不同，不要默默改文档结论，需标注差异；
- 进阶统计口径：`he = 和牌次数`、`dealins`、`riichi`、`calls`（副露）；率的分母是 `games`（文件里写的是每局率，具体实现/口径在 `tools/aggregate_paipu.py`）；接手时先核对 `archive-advanced-stats.js` 和 `archive.js` 的字段，不要随意改 UI 公式；
- 往届个人统计 UI 已经支持 `Top率/连对率/避四率/最高得点` 等及新增的 `和牌率/放铳率/立直率/副露率` 列；目前显示的是 75 局部分样本。

已删除/停用的旧直播功能：早期 `replay_helper.py` 本地 8766 牌谱导入助手已因雀魂链接直读失败而移除；不要恢复它的 UI。

## 7. 规则 DOCX 和赛事图标

- `第二届SP.League赛事细则.docx`：6 页，由 `tools/build_rules_docx.py` 生成；
- 章节：一赛制、二竞技规则、三组队规则、四参赛要求、五赛程安排（待定）、六赛事奖励/奖项评选（待定）、七比赛规章、八附则；
- 第三部分采用用户给定的暗标竞价规则：8 队长、24 队员、3 轮、每轮 1 人、初始 100 币、每轮上限 50、加价单位 5、暗标、赢家付币输家不扣、同价加赛暗标/抽签、落选按失败出价补选（补选不扣币）、代币可留到下一轮、第三轮结束作废；8 名队长不占 24 队员名额；
- 文件内有第二届 2026-27 图标。
- 图标：`assets/archive/league-mark-2025-26.png`（第一届，600×600，白底深蓝），`assets/brand/league-mark-2026-27.png`（把年份改成 2026-27 的第二届版）；原图来自用户发的第一届赛事图标。已压缩成 PNG8。
- 图标来源和最终像素/水印处理细节不要随意重做；用户明确要求“把原图年份改为 2026-27”。

## 8. 当前未完成事项（按优先级）

1. **S1 进阶统计只完成 75/120 正赛（62.5%）**：补剩下 45 局（常规赛 9 场、半决赛 24 场、决赛 12 场），重新运行 `tools/aggregate_paipu.py`，再检查 `archive.html`/`archive-team.html` 的数值；不要用空数据覆盖已有 75 局结果。
2. **S2 名单仍是占位**：等用户给最终 8 队、32 队员、队名/队徽/称号/介绍后再改 `tools/build_data.py` 的 TEAMS/ROSTERS，再运行 `tools/build_data.py`；不要把 S1 真名单悄悄放回第二届。
3. **S2 录分台发布**：真实 GitHub token、Pages、管理员权限目前是浏览器端实现，不是真正后端；如果要做安全后台另议。
4. **直播浏览器化**：用户想“一个浏览器看直播姬画面 + 控制导播台”，当前还没做 `getDisplayMedia` 监看或内置捕获；直播姬没有可读取内部流 API，最多做窗口共享。
5. **服务不是常驻**：会话/电脑重启后 8770 可能停掉；用 `start-director.bat` 启动。运行状态和端口请在回复前先检查，不要假设一直在。
6. **打包和清理**：仓库有未提交/未跟踪的测试截图、牌谱缓存、`start-director.bat` 延迟打开修改；`SSPU-SPL-Season02.zip` 是 12 月 8 日前后生成的旧包，改了文件后要运行 `python tools/build_zip.py` 重建。`data/paipu-cache/` 是否纳入部署 zip 要先判断，避免把大量牌谱打进静态站点。
7. `README.md` 有一些早于当前状态的小段落（例如某些 OCR/直播步骤），以本文件和实际文件为准；接手时建议顺手校正。

## 9. 重要故障与经验

- **服务不可访问**：先检查 `Get-NetTCPConnection -LocalPort 8770 -State Listen`；没有就启动 `tools/broadcast_server.py`/`start-director.bat`。旧会话/电脑重启后服务不会自动存在。
- **HTML 中文乱码/文件变 0 字节**：不要用 PowerShell `Get-Content -Raw | Set-Content -Encoding UTF8`，也不要用单行 Python 同时打开读写；用 edit 或先 `read()` 全部再 `write()`。
- **页面没更新**：提升对应 HTML/JS/CSS 的 `?v=` 查询参数；直播源页面有独立版本。
- **OCR 误读**：主要问题是四家点数方向不同；每个框有旋转下拉。默认东 0、南 270、西 180、北 90；实际应视截图方向切换 90/270。自动 OCR 只会在已授权的屏幕抓取上运行，不能读取被直播姬盖住的画面。
- **直播姬不能直接读浏览器画面**：`broadcast.html` 是“透明叠加层 + 游戏捕获在下层”的设计；直播姬里不要把浏览器源和游戏源顺序放反。
- **截图按钮问题**：手动 `/api/screen` 会先最小化标题含“导播台”的窗口；自动 `/api/ocr` 不反复最小化。若浏览器有多个“导播台”标题窗口，都会暂时最小化。
- **牌谱抓取**：公共 API 有 600 秒级限流/540 保护，`tensoul` 账号/桌面端方案受风控；不要长时间无间隔批量请求。缓存文件优先复用，不要重复抓已存在的。
- **S1/S2 规则不要混淆**：S1 档案保留上届真实规则（25,000、45/5/-15/-35、120 正赛）；S2 当前也采用 25,000/45 规则、42/16/12 半庄；`archive.js` 的 S1 成绩不要被 S2 动态数据覆盖。

## 10. 最小启动/验证命令

```powershell
cd "C:\Users\疯狂窝瓜\Documents\deepseek-harness\default-workspace\sspu-spl"

# 静态站点
python -m http.server 8765 --bind 127.0.0.1

# 直播导播
python -m pip install -r requirements-broadcast.txt
python tools/broadcast_server.py
# 浏览器：
# http://127.0.0.1:8770/director.html
# http://127.0.0.1:8770/broadcast.html

# 重新生成 S2 数据（名单在 build_data.py 顶部）
python tools/build_data.py

# 重建部署包
python tools/build_zip.py

# 检查 JS 语法
node --check assets/js/core.js
node --check assets/js/pages.js
node --check assets/js/admin.js
node --check assets/js/broadcast.js
node --check assets/js/director.js
```

常用预览：`?demo=1`（演示数据）、`?preview=1`（本地草稿）、`?static=1`（关闭入场动画，便于截图）。

## 11. 给接手者的最后提醒

- 先问用户/看最新消息，不要依据旧 summary 自行改赛制或把占位名单写真；
- 先确认服务的真实端口/状态，再回复“可访问”；
- 改动前先看的文件：`data/league.js` 的 `meta`、`tools/build_data.py` 的 `TEAMS/ROSTERS`、`assets/js/pages.js` 的 `P.broadcast` 相关、`assets/js/broadcast.js`/`director.js`、`tools/broadcast_server.py`；
- 任何数据层变化都应该能通过 `node --check`，并重新生成/检查 `data/league.js`、`archive*.js` 和 zip。

## 12. 第三阶段 C2：成绩导入预检与重复成绩保护（已完成）

C2 已完成实施及最终完整回归。导入流程先在独立临时对象中预检并生成变更摘要，只有用户明确确认后才保存草稿并应用候选数据；预检失败或取消不会替换当前赛事数据。

主要保护：

- 校验重复队伍、选手、比赛日、桌次及赛果记录，并验证成绩引用、选手所属队伍、四个座位、整数点数和每半庄总分精确为 100,000。
- 赛程明确列出四支队伍时，继续核对赛果阵容。半决赛/决赛的动态晋级资格依赖排名；当桌次没有明确列出四队时，导入预检无法从候选数据可靠证明资格，因此拒绝包含该桌赛果的整批导入，不推断或改变晋级规则。
- 导入数据始终属于 `import-unverified` 来源，不能直接发布。
- 草稿保存结果无法确认时，不自动重试、不覆盖或清理可能已写入的草稿，也不应用候选数据；冲突副本回读结果无法确认时会明确提示用户先检查草稿状态。

验证结果：完整 Playwright 测试 **42/42 通过**；`assets/js/core.js`、`assets/js/admin.js`、`tests/site.spec.js` 的 `node --check` 均通过；`git diff --check` 通过。

兼容限制：部分缺少必要 `no` 或 `stage` 字段的旧格式文件会被严格预检拒绝。即使导入成功，导入数据仍是未验证来源，不能直接发布。

## 13. 第三阶段 D1-B1：导播服务端状态与截图安全（有条件结项）

D1-B1 已有条件结项，范围仅包括服务端状态 schema 校验与旧字段兼容、JSON/PNG 原子替换、状态完整事务线程锁、独立截图锁及隔离测试。D1-A 的令牌认证、静态资源保护和本地/静态模式隔离保持不变。

独立只读验收未发现 P0/P1 问题，未发现状态锁死锁，也未发现原子替换失败会主动覆盖旧目标的问题。实施阶段报告的隔离测试为 21/21 通过。验收时未运行服务或测试，未访问真实导播状态、截图或牌谱缓存。

已知限制：

- **P2：显式重置只由前端确认框保护。** `director.js` 的恢复按钮先执行 `confirm()`，再发送 `POST {}`；服务端收到持有效令牌的空对象请求即执行重置，无法证明请求经过用户确认。普通 GET、非空 POST 和自动错误恢复不会触发该重置。不得将前端确认描述为服务端强制授权。若要加强服务端恢复授权，应另行设计，不属于本次结项范围。
- **P3：**原子写入临时文件清理失败时，错误诊断未完整保留原始写入原因。
- **P3：**截图并发测试没有同步屏障，不能稳定证明两次写入实际重叠。

本阶段不再修改代码；不启动正式导播服务，不读写真实状态 JSON、截图或牌谱缓存，不开始 D1-B2。
