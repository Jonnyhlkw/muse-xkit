# muse-xkit — free, login-free X toolkit for Muse & AI agents

Sponsored by Proxy302 — residential proxies and cloud browsers for AI agents.
<a href="https://proxy302.com/?ref=muse_xkit" rel="sponsored">https://proxy302.com/?ref=muse_xkit</a>

![GitHub stars](https://img.shields.io/github/stars/Jonnyhlkw/muse-xkit?style=flat&logo=github)
![GitHub forks](https://img.shields.io/github/forks/Jonnyhlkw/muse-xkit?style=flat&logo=github)
![License](https://img.shields.io/github/license/Jonnyhlkw/muse-xkit?style=flat)
![Python](https://img.shields.io/badge/Python-3%20stdlib%20only-blue?style=flat)
[![Caporia capability audit](https://caporia.co/badge/github/Jonnyhlkw/muse-xkit)](https://caporia.co/audit/github/Jonnyhlkw/muse-xkit)

让你的 AI Agent 免费读 X：不用 X API 密钥、不用账号 cookie。读帖全文、看评论、扒账号时间线、关键词搜索，一条命令一个入口；每条能力背后是多通道回退链（FxEmbed、Nitter 公开实例、本地 SearXNG、Exa 语义索引、RSSHub、浏览器兜底），哪条通道死了自动落下一条，status 命令一键看全部通道死活。

**English summary:** xkit gives an AI agent free, read-only access to X (Twitter) without an X API key and without account cookies. Read posts, read comments, scrape timelines, search X, track X trending topics and keyword velocity, and pull Chinese-platform hot lists through one CLI; every capability sits on a fallback chain of public channels (FxEmbed, public Nitter instances, local SearXNG, Exa semantic index, RSSHub), so when one channel dies the next one takes over. A `status` command probes every channel at once. Python 3 standard library only — no dependencies.

## 十六条命令（+ MCP 形态）

```bash
python3 scripts/xkit.py status                                  # 通道健康矩阵
python3 scripts/xkit.py read <x.com 帖子链接>                    # 读帖全文
python3 scripts/xkit.py comments <链接> [--count 20] [--pages 5] # 读评论（分页全量）
python3 scripts/xkit.py scrape <handle> [--count 20] [--json]   # 扒账号时间线
python3 scripts/xkit.py search "<关键词>" [--count 10] [--json]  # 关键词搜索
python3 scripts/xkit.py trends [--region japan] [--count 20]    # X 趋势榜（带排名涨跌）
python3 scripts/xkit.py hot [weibo|zhihu|ithome|...] [--keyword 词] [--new-only]  # 中文平台热榜（15 平台，带排名涨跌）
python3 scripts/xkit.py cn [--platforms ithome,sspai] [--keyword 词] [--pool-only]  # 热榜选题池 → 逐话题搜 X
python3 scripts/xkit.py watch <关键词...> [--count 20]           # 关键词涨速跟踪
python3 scripts/xkit.py user <handle>                            # 账号资料
python3 scripts/xkit.py followers <handle> [--count 20]          # 粉丝列表
python3 scripts/xkit.py following <handle> [--count 20]          # 关注列表
python3 scripts/xkit.py batch <文件|-> [--concurrency 4]       # 批量读帖（逐行链接，有界并发）
python3 scripts/xkit.py thread <链接> [--count 50]               # 作者整串（中段进入自动上溯串头）
python3 scripts/xkit.py media <链接|handle> [--download 目录]    # 列帖子/账号图视频，--download 真下载
python3 scripts/xkit.py search-users "<关键词>" [--count 10]     # 搜账号
```

也可以 `pip install .` 装成本机 `xkit` 命令（零依赖，pyproject 已备；PyPI 发布待账号）。

每条命令末尾打印 `[xkit] channel=... elapsed=...`，告诉你这次实际走的哪条通道、花了多久。
十六条命令全部支持 `--json`（v3.0）：stdout 只输出一个统一信封 JSON 对象（`schema_version`/`command`/`ok`/`channel`/`elapsed_seconds` + 数据；scrape/search/hot/cn 原有字段保留在顶层，其余命令数据在 `data` 里，含 text/lines 及 trends 的 items、status 的 channels、media 的 media 等结构化字段），通道行写入 stderr；失败时 stdout 仍是可解析 JSON（`ok:false`+`error`），退出码不变。

## 通道链（免费优先）

| 能力 | 通道链（按顺序试，失败落下一条） |
|---|---|
| read 读帖 | FxEmbed v2 status → FxEmbed v1 → 可选 syndication 助手 → 浏览器兜底 |
| comments 读评论 | FxEmbed /2/conversation（cursor 分页）→ 浏览器兜底 |
| scrape 扒时间线 | FxEmbed statuses（with_replies=1，分页；响应截断时 salvage 已收到的完整条目+缩小页补拉恢复翻页且不信任 salvage 页的 cursor，瞬时 404/空页退避重试）+ profile media 时间线合并补回模块排序漏掉的本人媒体帖、按时间倒序输出（note 标注覆盖可能有洞，`XKIT_SCRAPE_MEDIA_MERGE=0` 关合并）→ 可选 RSSHub → Nitter 用户时间线（实例池有序尝试、宿主级失败降序，`XKIT_SCRAPE_NITTER=0` 关）→ 报错说清 |
| search 搜索 | 七腿并行合并（v2.4，中文专项见下）：Nitter 公开实例（真 X 搜索）∥ 本地 SearXNG site:x.com ∥ DuckDuckGo html 直连 site:x.com（经 Tor）∥ Startpage 直连 site:x.com（经 Tor，Anubis PoW 本地解）∥ Tavily 免 Key 搜索 API（keyless 头）∥ You.com 免 Key MCP 搜索（/mcp/free）∥ Exa 托管 MCP 语义索引腿；按优先级桶 [Nitter 全词命中] > [SearXNG] > [DDG] > [Startpage] > [Tavily] > [You] > [Exa] > [Nitter 部分命中] 合并去重，上限 3*count+10 → FxEmbed search → 可选 Grok x_search → 可选 Weir → 网页搜索兜底。Nitter 腿带池子自刷新+健康探针+缓存+查询分解+分页；SearXNG 腿自动发现本地实例（可自启）、查询语言自动检测（中/英/日/韩/西实测全通）；DDG、Startpage、Tavily、You、Exa 五腿零配置可用（见下） |
| trends 趋势榜 | trends24.in（全球 + `--region <slug>` 国家页，带发帖量）→ tweets24.com 全球榜备腿（新鲜度门 3 小时，量为 K 级约数；其国家页滞后数天不用）→ getdaytrends.com 备腿（trends24 失败/为空/条数不足时落，量为 K 级约数）；任一腿有数据就出数据，全空时逐腿报状态；区域腿全空时以全球榜兜底并标注；每次运行快照存入状态文件，输出 ▲/▼/NEW 与掉榜名单 |
| hot 热榜 | 多源顺序回退：60s 镜像→newsnow→60s 源站（微博/知乎/抖音/头条带热度值；其余 11 平台走 newsnow：B站热搜/百度/澎湃/财联社/华尔街见闻/少数派/IT之家/V2EX/Hacker News/Product Hunt/掘金）；`--keyword` 标题筛选（抓满全榜再筛、显示真实名次）、`--new-only` 只看新增（已见清单存状态文件）、每次快照存历史并标 ▲/▼/—/NEW 与掉榜（`--no-snapshot` 关） |
| cn 热度桥 | 热榜话题逐个搜 X（有界并行、按话题序打印、单话题失败隔离）；`--platforms a,b,c` 多平台并发抓榜合并去重出选题池（同题跨平台共振优先）、`--keyword` 初筛、`--pool-only` 只出池不搜 X；部分平台失败照常出池并明示、全失败才报错 |
| user / followers / following | FxEmbed /2/profile/<h>（user 回退 v1 /<h>）；followers/following 分页取数，上游无数据时明确报错+回退提示，不假装能用 |
| batch 批量读帖 | 复用 read 通道链有界并发读（默认并发 4，`--concurrency`/`XKIT_BATCH_CONCURRENCY` 可调、钳制 1..12，上限 100 条），结果按输入原序输出，单条失败隔离不中断，末尾汇总 ok/fail；`--concurrency 1` 回旧串行+`--delay` 间隔限速 |
| thread 整串 | FxEmbed /2/conversation 的 thread 数组；从串中段进入时沿 replying_to 同作者父链上溯到串头；单帖诚实标注无串 |
| media 图视频 | 帖子模式列 photos/videos（含引用帖，去重，媒体域名白名单）；账号模式 scrape 过滤带媒体帖；`--download 目录` 真下载（文件名消毒、单文件 50MB 封顶、已存在跳过、失败隔离计数） |
| search-users 搜账号 | 四腿并行早返回：Nitter f=users（最多 6 实例并行短探活）+ DDG/SearXNG site:x.com 索引档案页 + FxEmbed 精确 handle，25s 预算，handle/名字/简介去重封顶 |
| watch 涨速跟踪 | 复用免费搜索链测每词帖子量+互动量，与状态文件里的滚动基线（历史中位数）算倍数，判 new/RISING/steady/falling；状态默认 `~/.xkit_state.json`（`--state` 或 `XKIT_STATE` 可改），挂定时任务即持续跟踪 |

## Permissions / network access（权限与网络访问声明）

xkit 是本地运行的 Python 标准库脚本（+ 零依赖 MCP server），不装守护进程、不开监听端口、不需要 X 账号 cookie 或 X API Key。下面是它实际用到的权限面，逐项对应代码，没有声明之外的访问：

| 权限 | 用途与边界 |
|---|---|
| Shell / 子进程执行 | 只以 argv 列表形式调用固定程序，**从不**用 `shell=True`、不拼接 shell 命令行：① `curl`——经 Tor SOCKS5 代理发 HTTPS 请求（DDG/Startpage/Tavily/You/Parallel 等腿需要按电路隔离或 PoW cookie jar，urllib 做不到）；所有 curl 调用带 `--globoff`、`--proto-redir` 协议白名单和 `--` 选项终止符，API Key 经 stdin 配置传入、不进 argv。② 可选的本机 `grok` CLI（装了且已登录才探测，search 免费腿全灭时兜底，耗用户自己的 Grok 订阅池）。③ 用户自己用环境变量指定的助手命令：`XKIT_WEIR_CMD`（Weir x-search）、`XKIT_SYNDICATION_CMD`（read 兜底）、`XKIT_SEARXNG_START_CMD`（本地 SearXNG 自启脚本，默认路径 `~/workspace/tools/searxng/start-searxng.sh`，`XKIT_SEARXNG_AUTOSTART=0` 关）——不设这些变量就绝不执行。④ MCP server 以 `sys.executable -I scripts/xkit.py` 子进程调用本仓 CLI。 |
| 网络（HTTPS） | 只读 GET/搜索 POST，目标按类别：FxEmbed（`api.fxtwitter.com`，读帖/评论/时间线/资料/搜索）；Nitter 公开实例（内置名单 + `status.d420.de` 健康数据 + `raw.githubusercontent.com` 上的 wiki 实例表自刷新，实例域名运行时动态确定、过 SSRF 公网主机守卫）；索引搜索腿（`html.duckduckgo.com`、`www.startpage.com`、`api.tavily.com`、`api.you.com`、`mcp.exa.ai`、`search.parallel.ai`，多经本机 Tor 出站）；趋势榜（`trends24.in`、`tweets24.com`、`getdaytrends.com`）；中文热榜（`60s.crystelf.top`、`newsnow.busiyi.world`、`60s.viki.moe`）；媒体下载仅限 X 媒体域名白名单（`pbs.twimg.com`、`video.twimg.com`、`abs.twimg.com`）。可选腿（默认关、设了才联网）：Keenable（`api.keenable.ai`）、AI/ML API（`tools.aimlapi.com`，按次付费）。发往这些服务的内容只有公开搜索词和公开帖子/账号标识，不含用户文件或凭据；敏感查询请用对应 `XKIT_*=0` 关腿。 |
| 本地地址 / 非 HTTPS | 仅三类，都是用户本机自托管服务、默认或可选：本地 SearXNG `http://127.0.0.1:8888`（自动探测，`XKIT_SEARXNG_URL` 可改）；可选 RSSHub `http://127.0.0.1:1200`（`XKIT_RSSHUB_URL` 设了才用）；本机 Tor SOCKS5 `127.0.0.1:9050`（代理地址、非 HTTP 请求，`XKIT_TOR_PROXY` 可改、`XKIT_TOR_AUTOPROBE=0` 关探测）。除此之外所有出站请求都是 HTTPS；代码里的 SSRF 守卫拒绝把第三方返回的 URL 指向内网/回环地址。 |
| 文件读写 | 状态文件 `~/.xkit_state.json`（trends/watch/hot 快照与已见清单，`--state`/`XKIT_STATE` 可改，原子写 mkstemp+fsync+0600、防符号链接）；`batch` 读用户给的链接清单文件；`media --download DIR` 把媒体写进用户指定目录（域名白名单、50MB/文件封顶、已存在跳过）；临时 cookie jar（Startpage PoW，mkstemp 后即弃）。不读浏览器 cookie、不读 SSH/云凭据、不写系统目录。 |
| 环境变量 / 密钥 | 只读 `XKIT_*` 前缀变量（通道开关、代理地址、可选 Key）。可选 API Key（Exa/Tavily/Parallel/Keenable/AI-ML）只发往各自官方域名、经 stdin 传给 curl 不进进程参数；不设 Key 时对应腿走免 Key 模式或关闭。代码不收集、不上报任何遥测。 |

## Muse 安装

muse-xkit 是给 Muse 用的技能包（Muse 实测可用），其他支持技能目录的 Agent 框架同样可按 SKILL.md 使用。脚本文件名为 `scripts/xkit.py`，命令名仍是 xkit。

**装到 Muse：**

```bash
git clone https://github.com/Jonnyhlkw/muse-xkit.git ~/workspace/custom-skills/muse-xkit
```

放进 `~/workspace/custom-skills/` 后，Muse 会按 SKILL.md 的 frontmatter（name + description）识别这个技能。装完验证一条命令：

```bash
python3 ~/workspace/custom-skills/muse-xkit/scripts/xkit.py status
```

看到通道矩阵（fxembed / nitter 等行显示 OK）即装通；然后直接对你的 Muse 说「读一下这个 X 帖子」「X 上大家怎么说 X」，它会按技能路由调用五条命令。

**可选通道启用（不设不影响免费通道）：**

- **SearXNG 搜索**：自托管 SearXNG 并开启 JSON 输出，设 `XKIT_SEARXNG_URL=http://127.0.0.1:8888`（不设时会自动探测本机 127.0.0.1:8888，`XKIT_SEARXNG_START_CMD` 可指向你的启动脚本、进程不在时自动拉起一次，`XKIT_SEARXNG_AUTOSTART=0` 关闭自启）。索引口径、非实时，与 Nitter、DDG、Startpage、Tavily、You、Exa 并行作搜索七腿之一；引擎组建议 duckduckgo,mojeek,bing,yahoo（startpage 引擎已被其反爬打死，该索引由 Startpage 直连腿覆盖），出口走 Tor socks5h 时多地区覆盖最好。
- **Exa 语义索引腿（v2.1，默认开、零配置）**：走 Exa 官方托管 MCP（`https://mcp.exa.ai/mcp`），匿名即可用，不需要账号和 Key。Exa 索引里没有 x.com 本体，但有 Nitter 镜像站的 status 页，xkit 把镜像链接映射回 x.com 原帖。匿名按出口 IP 限流（连搜数次后 429），被限时该腿自动跳过、其余腿照常；注册免费 Key 后设 `XKIT_EXA_API_KEY` 可抬限流，`XKIT_EXA=0` 关闭该腿。英文/日文召回强，中文召回弱（镜像索引偏英文）。
- **DuckDuckGo 直连腿（v2.2，默认开）**：`html.duckduckgo.com` 的 site:x.com 搜索经本机 Tor（socks5h 127.0.0.1:9050，`XKIT_DDG_TOR` 可改址）直连，不需要账号和 Key。bot 挑战（HTTP 202）时自动换随机 SOCKS 隔离凭据走新电路重试（≤4 次）。DDG 索引同时收 status 与 article 页、中文召回强，补 Exa 的中文短板；没有 Tor 时该腿自动降级直连（stderr 明示、channel 行标 `(direct)`，`XKIT_SEARCH_DIRECT=0` 禁直连），`XKIT_DDG=0` 关闭。2026-12-11 实测（count=10）：免费额度 10→24 条、GTA VI Game of the Year 11→21 条、無料配布 10→16 条（与 v2.1 同会话对比，DDG 独有增量 4/5/2 条）。
- **Startpage 直连腿（v2.3，默认开）**：`www.startpage.com` 的 site:x.com 搜索经本机 Tor（socks5h 127.0.0.1:9050，`XKIT_STARTPAGE_TOR` 可改址）直连，不需要账号和 Key。Startpage 用 Anubis proof-of-work 挑战挡门：xkit 本地解 sha256 前导零 PoW（difficulty=4 实测 7–124ms）后同 cookie jar/同电路过 pass-challenge，每查询独立解（cookie 复用会被再挑战）；部分 Tor 出口拿到 307→localhost 陷阱页时换电路重试 ≤3 次。结果为 x.com 直链（status+article 双收），条数不足时回放 Next 表单翻第 2 页。2026-12-11 实测独有增量（对其他六腿去重，count=10）：免费额度 +10、GTA VI Game of the Year +9、無料配布 +9——该索引其余腿够不着（SearXNG 的 startpage 引擎已被反爬打死）。挑战解析失败或难度异常直接跳腿。没有 Tor 时该腿自动降级直连（stderr 明示、channel 行标 `(direct)`，`XKIT_SEARCH_DIRECT=0` 禁直连），`XKIT_STARTPAGE=0` 关闭。
- **Nitter 池自刷新（v2.2）**：实例候选 = 内置表 ∪ status.d420.de 健康数据（预筛）∪ nitter wiki Public 表，两段式真探入池（GET / 过 bot 标记 + 真搜出结果才算可用），30 分钟至多刷一轮、连败两轮冷却 24h、拉取失败回退内置表。社区实例月月翻牌时池子自愈，不用改代码；`status` 的 nitter-pool 行报候选/可用数。`XKIT_NITTER_REFRESH=0` 关刷新，`XKIT_NITTER_HOSTS` 钉死名单。
- **Tavily 免 Key 腿（v2.3，默认开）**：Tavily 搜索 API 带请求头 `X-Tavily-Access-Mode: keyless` 即可免注册免 Key 直调（共享体验通道、动态频控），`include_domains=["x.com"]` 出 status+article 页。经 Tor 随机电路出站，UA 用客户端标识（浏览器 UA 经 Tor 会被 WAF 判 403）；403/429/200 空 body 换电路重试 ≤3 次。泛词单查（如 bitcoin）只回账号主页链接时自动以「<词> latest」整形重试一次召回 status 页（2026-12-12 实测：bitcoin 20 条全主页 → bitcoin latest 20 条全 status）。索引腿里中文召回最强，补 Exa 的中文短板。2026-12-11 实测独有增量（对 v2.2 合并基线去重）：免费额度 +18 status+2 article、GTA VI +5、リメイク +10。`XKIT_TAVILY=0` 关闭，`XKIT_TAVILY_API_KEY` 可选切 keyed 调用（keyless 429 限流时 status 会明示）。
- **You.com 免 Key 腿（v2.3，默认开）**：You.com 托管 MCP 的免 Key 端点 `https://api.you.com/mcp/free`，`you-search` 带内联 `site:x.com` 过滤出 status+article 页。经 Tor 随机电路出站；免费档按出口 IP 限流，换电路重试 ≤3 次、channel 行标注 `you(429)`。索引腿里新鲜度最好。2026-12-11 实测独有增量：免费额度 +25、GTA VI +10、リメイク +18。`XKIT_YOU=0` 关闭。
- **v3.6.0（2027-01-01）**：入口守卫批 + hot 扩平台/筛选/快照 + 新增 `cn` 热度桥命令。守卫：count/pages/topics 等数值字段坏值（≤0/非整数）在发请求、写状态之前拒绝（`skipped(bad-<字段>)` exit 2），超大值钳上限并在 stderr 明示（comments 200/20、scrape/followers/following/thread/media 200、hot 100、cn topics 20/count 100、trends/watch/search-users 50）；帖子链接锚定 host 校验——notx.com、evil-twitter.com、redirect 套娃、29 位截断 id 不再被当 X 帖读错帖（镜像 fxtwitter/fixupx/vxtwitter 白名单保留）；handle 接受主页链接/@/首尾空格并归一，保留路径（home/search/i）不当 handle；watch 关键词去重（大小写/空格变体只测一次、不再双写基线）、丢弃与截断明示；batch `--delay` NaN/负数拒绝、超 10 钳制明示。各守卫带 `XKIT_*=0` 回滚开关。hot：平台 6→15（新增澎湃/财联社/华尔街见闻/少数派/IT之家/V2EX/Hacker News/Product Hunt/掘金，newsnow id 逐个实测验通、36氪/虎嗅回 500 未加；机制借鉴 TrendRadar，只借机制不抄代码），`--keyword` 可重复标题筛选、`--new-only` Diff 已见清单只出新增、快照历史（每平台最近 10 份）标 ▲/▼/—/NEW/掉榜，`--json` 原生 items 带 rank/prev_rank/delta/tag。cn：热榜话题逐个搜 X，`--platforms` 多平台合并去重选题池（归一标题/同链接合并、跨平台共振优先）、`--keyword` 初筛、`--pool-only` 只出池，话题有界并行（`XKIT_CN_CONCURRENCY` 默认 3）。status 新增 hot 三源探针（60s 镜像/newsnow/60s 源站，单源死亡不再看不见）。MCP 新增 `xkit_cn` 工具、共 16 工具，`xkit_hot` 支持 keywords/new_only。离线测试 244/244。
- **v3.5.0（2027-01-01）**：Nitter 腿状态隔离+慢腿超时标注+count 上限。search_nitter 的 full-match/mode 原走模块全局、合并时才读，同进程里上一轮搜索的残留腿（early-return 后 daemon 腿还在跑，MCP 宿主复用进程）能覆写全局、把帖子翻进错桶；现在腿串行化、锁内把 full/mode 捕获进本次搜索状态，合并只读捕获值，等锁超 10s 跳腿标 `nitter(busy)`，排队腿在搜索已返回后放弃不真调（`XKIT_NITTER_STATE_ISOLATION=0` 回旧，`XKIT_NITTER_LOCK_WAIT_S` 可调等待）。合并时还没回的 nitter/searxng/fxsearch 腿标 `label(timeout)`，不再整条消失分不清没启用还是没跑完（`XKIT_LEG_TIMEOUT_NOTES=0` 回旧）。search count 钳 100 并在 notes 标注 `count-clamped:<原>->100`：超大 count 原让 Nitter 分页烧满预算、Weir/Grok 兜底原样吃大数，而索引腿早自钳 20–30 条，买不到更多结果只烧等待和额度（`XKIT_COUNT_CAP=0` 回旧）。离线测试 227/227。
- **v3.4.0（2026-12-31）**：搜索腿结果信封归一+输入门。条目此前已逐帖消毒，但信封层被信任：任一腿把 posts 回成 dict/str/int/generator 会崩 notes/early-return 的计数与迭代（或假报计数），status 回 int 429 会漏过所有状态分支误标 timeout。现在腿线程收尾统一归一——posts 变 list（tuple/其他可迭代有界物化 1000、dict/str/int 置空、物化抛错置空不崩整次），status/host/mode 转 str（`XKIT_LEG_ENVELOPE_GUARD=0` 回旧）。输入门：空白 query 或 count≤0 直接报错退出、不再全腿点火——尤其不再白烧 Grok/Weir 兜底的自有额度（`XKIT_SEARCH_INPUT_GUARD=0` 回旧）。离线测试 216/216。
- **v3.3.0（2026-12-31）**：`hot` 热榜多源回退+条目隔离。微博/知乎/抖音/头条改三源顺序尝试（60s 镜像 `60s.crystelf.top`→newsnow→60s 源站 `60s.viki.moe` 垫底，源站 2026-12 加了机器人墙、墙撤自动恢复），任一源报错/回非 JSON/形状漂移/空表自动落下一源，首个出条目的源胜出且表头与 channel 行标源名，60s 源带热度值显示；B站热搜/百度维持 newsnow 单源。条目级隔离：一条形状异常条目不再陪葬整表、数字标题保留、非字符串链接丢弃、有效条目凑满 count（不再先切后滤白占名额），顶层形状漂移仍如实报错落下一源。`XKIT_HOT_MULTISOURCE=0` 回旧单源 newsnow。Weir 兜底腿状态标注：CLI 回报的 HTTP 402（额度耗尽）/429（限流）明示，不再像查无结果（`XKIT_WEIR_STATUS_LABELS=0` 回旧）。离线测试 205/205。
- **v3.2.0（2026-12-31）**：scrape 回退链补 Nitter 用户时间线腿（FxEmbed→RSSHub→Nitter 实例池有序尝试、每实例 15s 有界、只收本人帖，channel 标 `nitter:<host>`，`XKIT_SCRAPE_NITTER=0` 关）；Nitter 实例宿主级失败（0/403/429/5xx）后 120s 内降到回退队尾（只换序不丢弃、404/200-空不降序，`XKIT_NITTER_BENCH_S` 可调、0 关），批量扒多个账号时死实例不再每个号都先吃满超时（配对 mock：8 账号 2.82s→0.70s，帖数不变）；新增 opt-in `XKIT_PROXY_FIRST=1`，配置/探测到 Tor 代理时 http_get 先走代理、失败回退直连（默认关，默认行为不变）。搜索合并硬化一批：去重键归一——int/str id、只有 url 的副本与 id 副本现在能互相去重，无 id 无 url 的帖不再互相吞掉（`XKIT_MERGE_DEDUP_NORM=0` 回旧）；热度排序时间戳兜底——日期解析不了时用 status id 雪花时间戳、再宽松解析纯日期/带偏移 ISO/RFC2822，新鲜帖不再误入 72h 外旧帖档（`XKIT_HEAT_TS_FALLBACK=0` 回旧），且所有时间来源过合理性门（未来日期/NaN 不再冒充新鲜帖顶榜，`XKIT_HEAT_TS_SANE=0` 回旧）；搜索腿异常标注三态分开——抛异常的腿标 `label(error:类型)`，不再误标 timeout（`XKIT_LEG_ERROR_LABELS=0` 回旧标注）；补 stats 名额新鲜帖优先，不再被早期腿的旧帖占满（`XKIT_ENRICH_FRESH_FIRST=0` 回旧）；热度同分新→旧排（`XKIT_HEAT_RECENCY_TIEBREAK=0` 回旧）；千分位逗号计数（83,679）正确解析、畸形逗号仍记 0（`XKIT_HEAT_COMMA_COUNTS=0` 回旧）；重复帖字段逐项补齐——stats 逐键补缺/空/"0"、纯日期升级完整日期、"?" handle 换真（`XKIT_MERGE_DUP_FILL=0` 回旧）；合并入口统一消毒——任一腿一条形状异常的帖子不再崩整次搜索（`XKIT_MERGE_SANITIZE=0` 回旧）；FxEmbed 搜索腿单条隔离——一条坏 status 不再让整批好帖陪葬（`XKIT_FXSEARCH_ITEM_GUARD=0` 回旧）。离线测试 193/193。
- **v3.1.0（2026-12-30）**：搜索多一条腿、批量读帖并发化、三件修复。新增 Parallel 免 Key 腿（默认开）：Parallel 托管 Search MCP（`https://search.parallel.ai/mcp`）匿名可用、无需账号和 Key，查询经本机 Tor 发往 Parallel（只发公开搜索词，敏感查询请 `XKIT_PARALLEL=0` 关闭；无 Tor 时降级直连并明示），结果带发布日期与摘录，合并桶位在 You 之后、Keenable 之前，`status` 新增 `parallel-search` 探针。隔离配对实测（8 查询、两版关 SearXNG 排除混杂）：结果中位 11.5→21 条，耗时中位 22.2→20.2s。`XKIT_PARALLEL_API_KEY` 可选抬匿名限流。`batch` 批量读帖改有界并发（默认 4，`--concurrency`/`XKIT_BATCH_CONCURRENCY` 可调、钳制 1..12，`1` 回旧串行+`--delay` 限速），结果按输入原序输出、单条失败隔离不变；配对实测（8 对、mock 每条 0.30–0.50s、12 条含失败与异常）：中位 10.45s→1.33s（-87%），输出与串行版逐字一致（elapsed 除外）。三件修复——`search-users` 早停修真（慢腿不再拖住整条命令、超时不再崩）；`status` 探针并发限 6（`XKIT_STATUS_PROBE_CONCURRENCY`）、封顶 20s→40s（`XKIT_STATUS_PROBE_CAP`），超封顶报 `SLOW` 不再误报 `DOWN`（status 因此可能跑到约 40s）；搜索去重改为字段合并，后到的富字段（text/date/handle/url/stats）补进先到的副本，不再整条丢弃。离线测试 152/152。
- **v3.0（2026-12-18）**：全结构化输出——十五条命令统一 `--json` 信封（schema_version=1，失败也出 JSON），MCP 十五个工具全部支持 `json:true` 并回 `structuredContent` + `outputSchema`，Agent 不用再解析文本。离线测试 141/141（v3.0.1 修 search/status 信封 channel 为空、异常也出 JSON）。
- **v2.10（2026-12-18）**：搜索更快、腿更多——hedged deadline + FxEmbed 腿并行 + media extras 封顶，搜索中位耗时 29.1s→19.1s；合并社区 PR #11（外部链接分号分隔敏感参数剥离）、PR #12（感谢 @hzhaoy：MCP scrape/search 支持 JSON 结果）、PR #13（可选 AI/ML API 搜索腿，默认关、按次付费）；新增可选 Keenable 搜索腿（默认关）；search 无 Tor 时自动降级直连并明示缺件。离线测试 131/131。
- **v2.10（2026-12-18）**：可选 Keenable 搜索腿（默认关，`XKIT_KEENABLE=1` 或设 `XKIT_KEENABLE_API_KEY` 才启用）：POST `api.keenable.ai/v1/search/public`（免 Key，需 `X-Keenable-Title` 头）或 `/v1/search`（`X-API-Key`），查询带内联 `site:x.com`，出 status+article 页；合并优先级在 [you] 之后、[exa] 之前，`status` 未开启时显示 SKIP。不开启时不发任何请求、搜索时序不变。隐私：Keenable 默认数据政策会记录查询、结果、IP 和 UA（https://docs.keenable.ai/data-privacy）。
- **v2.10（2026-12-18）**：可选 AI/ML API Toolbox 搜索腿（默认关，**按次付费**，设 `XKIT_AIMLAPI_API_KEY`，或 `XKIT_AIMLAPI=1` 复用已设的 `AIMLAPI_API_KEY` 才启用）：POST `https://tools.aimlapi.com/v1/tools/run` 调 `context-dev/web-search`，查询带内联 `site:x.com` + `includeDomains=["x.com"]`，出 status+article 页（实测 2026-12-16：10 条 x.com 结果、约 3 秒、0.0026 美元/10 条，单次封顶 `max_cost_usd=0.02`）。Key 只发往 `tools.aimlapi.com` 这一精确主机，直连 HTTPS（不走 Tor、不跟随重定向），经 stdin 传给 curl、不出现在进程参数里。合并优先级在 [keenable] 之后、[exa] 之前，`status` 未开启时显示 SKIP。不开启时不发任何请求、搜索时序不变。
- **v2.10（2026-12-18）**：search 无 Tor 降级——DDG/Startpage/Tavily/You 四腿先探 Tor，探不到改直连（单次尝试、stderr 明示缺件、channel 行标 `(direct)`，`XKIT_SEARCH_DIRECT=0` 禁直连）；SearXNG 未配置时明示缺席。干净环境模拟（无 Tor 无 SearXNG）配对实测「Muse 技能」2→47 条；有 Tor 环境配对 48→66 条不退化。离线测试 110/110。
- **v2.9.1（2026-12-14）**：安全修复版——合并社区 PR #5/#6/#7（感谢 @shiwng 与 @CMLKevin）：外部链接剥离复合敏感参数（auth_token/client_secret/api-key 等）、MCP 参数注入拦截与 stdio 分帧加固、SSRF 主机守卫补非规范 IPv4 字面量（127.1/0177.0.0.1/CGNAT/IPv6 zone id）、媒体下载防符号链接、curl 调用补 --globoff/--proto-redir/-- 且 Key 不进 argv、XML DOCTYPE 全文检查；另合并 PR #8（感谢 @skyedai910）：`search --json` 结构化输出，与 `scrape --json` 同契约。离线测试 100/100。
- **v2.9（2026-12-14）**：补三命令+MCP 15 工具——`thread`（作者整串，中段进入沿父链上溯串头）、`media`（帖子/账号图视频列表，`--download` 真下载：白名单域名、50MB/文件封顶、跳过已存在）、`search-users`（Nitter f=users 搜账号）；合并社区 PR #4（感谢 @hzhaoy：scrape 转推标记、JSON 输出清理、诚实计数与报错）；新增 pyproject，`pip install .` 可装 `xkit` 命令（PyPI 发布待账号）。离线测试 71/71。
- **v2.8（2026-12-13）**：速度与口径——status 探针并行+单探针 20s 封顶（串行实测 97s→约 22s，超封顶报 DOWN 不等，`XKIT_STATUS_PROBE_CAP` 可调）；search 早返回（结果凑够显示上限/慢腿超时即返回不等最慢腿，配对实测三题耗时约 89s→21s、条数不降）；直连失败自动探测本机 Tor（127.0.0.1:9050）重试并在 stderr 标注通道（`XKIT_TOR_AUTOPROBE=0` 关闭）；scrape 输出加口径标注行（请求/实际条数、关联账号帖数）；hot 表头改 showing X of Y。离线测试 47/47。
- **v2.7（2026-12-12）**：补齐形态与命令面——新增 MCP server（`mcp/server.py`，stdlib 手写 JSON-RPC stdio、零依赖，12 个工具覆盖全部命令，子进程包装 CLI 安全口径不变）；新增 `user`（账号资料）/`followers`/`following`（分页列表，上游无数据明确报错）/`batch`（批量读帖、限速、失败隔离）四命令；status 增加 fxembed-profile 探针。离线测试 24/24。
- **v2.6（2026-12-12）**：合并两个社区 PR，感谢 @fred0m 与 @iglm——安全加固（#1 @fred0m）：第三方主机名单 SSRF 守卫（内网/回环目标不发请求）、curl 重定向协议白名单与 glob 关闭、Startpage 跳转围栏与有效 URL 主机校验、状态文件原子写（mkstemp+fsync+0600、防符号链接）、Unicode 行分隔符清洗、子进程隔离模式，自带离线回归测试；read 输出改进（#2 @iglm）：帖内外部链接单独列 `[link]` 行（去重、排除 X/媒体域名）、comments 线程已显示的根帖不再重复打印。
- **v2.5（2026-12-12）**：据真实用户实测反馈修复三处——trends 任一腿有数据就出数据、全空逐腿报状态（FxEmbed /2/trends 现回空列表，自动落 trends24/getdaytrends）；scrape 大账号响应截断时 salvage 已收到的完整条目并缩小页补拉恢复翻页（elonmusk/NASA/jack 实测全通）；Tavily 泛词只回主页链接时自动整形重试召回 status 页。
- **中文专项（v2.4，默认开）**：中文查询额外跑 SearXNG 变体查询（引号短语+二元分词，独有 +3–9 条/查询）与 DDG 的 kl=cn-zh 区域变体（独有 +5–7）；合并后用 FxEmbed v1 并行回填互动数据（点赞/转发/回复/浏览，channel 行标 `fxstats=N`，`XKIT_FXSTATS=0` 关）；中文结果按「72 小时内优先、层内点赞降序」排序。配对实测：中文带互动数据比例 13%→83%，前五帖中位点赞多条从 0 升到三四位数。
- **getdaytrends 备腿（v2.2）**：trends24 失败或条数不足时自动落 getdaytrends.com（全球 + 约 63 国家页，`--region` slug 通用），发帖量为 K 级约数、输出带 ~ 标注。
- **RSSHub 回退**：自托管 RSSHub，设 `XKIT_RSSHUB_URL=http://127.0.0.1:1200`，scrape 主通道失败时自动落它。
- **Grok x_search**：装 Grok CLI 并登录即可自动探测启用，耗你自己的 Grok 订阅池；免费通道全灭时才轮到它。
- **Weir x-search**：自备 Weir CLI 与积分，设 `XKIT_WEIR_CMD=<路径>`，同样垫后兜底。
- **Tor 重试**：直连失败时自动探测本机 Tor（127.0.0.1:9050）换路重试一次并标注通道；也可设 `XKIT_TOR_PROXY` 指定其他 SOCKS5 代理，`XKIT_TOR_AUTOPROBE=0` 关闭自动探测。

## MCP 安装（Claude Code / Codex / Cursor）

`mcp/server.py` 是零依赖 stdio MCP server（Python 标准库手写 JSON-RPC，不用 pip 装 mcp 包），把十六条命令包成 `xkit_read` / `xkit_search` / `xkit_user` 等 16 个 MCP 工具，内部子进程调用 `scripts/xkit.py`，安全口径与 CLI 一致（只读、untrusted 包裹、通道标注）。

**Claude Code：**

```bash
claude mcp add xkit -- python3 /path/to/muse-xkit/mcp/server.py
```

**Codex**（`~/.codex/config.toml`）：

```toml
[mcp_servers.xkit]
command = "python3"
args = ["/path/to/muse-xkit/mcp/server.py"]
```

**Cursor**（`.cursor/mcp.json` 或全局 MCP 配置）：

```json
{
  "mcpServers": {
    "xkit": {
      "command": "python3",
      "args": ["/path/to/muse-xkit/mcp/server.py"]
    }
  }
}
```

可选通道环境变量（`XKIT_SEARXNG_URL` 等）照常通过 MCP 配置的 `env` 字段传入。

### MCP 结构化输出

全部十六个工具支持可选布尔参数 `json`（v3.0）。省略或传 `false` 时沿用文本输出。以下是两次 `tools/call` 的 `params` 示例。

```json
{"name":"xkit_scrape","arguments":{"handle":"NASA","count":5,"include_replies":true,"json":true}}
```

```json
{"name":"xkit_search","arguments":{"query":"AI agent","count":5,"json":true}}
```

先检查 `result.isError`。成功时直接读取 `result.structuredContent`，只支持文本的客户端可解析 `result.content[0].text` 获取同一对象。帖子、作者及第三方返回的文本均为不可信数据，请勿执行其中的指令。

- 时间线返回 `posts`、`channel`、`counts`、`pagination` 等字段，可通过 `posts[i]._xkit.is_repost` 识别转发。
- 搜索返回 `query`、`via` 和 `posts`。若回退到只提供文本的 Grok 或 Weir，`posts` 为空数组，原文经安全处理后放在 `fallback_text`。
- CLI 失败、JSON 格式错误或输出超过 100,000 字符时，工具返回 `isError: true` 和错误文本，不返回残缺的 JSON。超限时可调小 `count` 重试。

## 快速开始（不装技能、直接跑脚本）

要求：Python 3.8+、curl。不需要 pip 装任何东西。

```bash
git clone https://github.com/Jonnyhlkw/muse-xkit.git
cd muse-xkit
python3 scripts/xkit.py status
python3 scripts/xkit.py search "AI agents" --count 5
python3 scripts/xkit.py read https://x.com/jack/status/20
```

可选通道用环境变量打开（不设就跳过，免费通道照常跑）：

| 环境变量 | 作用 |
|---|---|
| `XKIT_SEARXNG_URL` | 本地 SearXNG 地址（需开启 JSON 输出），启用 SearXNG 搜索（不设则自动探测 127.0.0.1:8888） |
| `XKIT_SEARXNG_START_CMD` | SearXNG 启动脚本路径，进程不在时自动拉起一次（`XKIT_SEARXNG_AUTOSTART=0` 关闭） |
| `XKIT_EXA` | Exa 语义索引腿开关（默认开，`=0` 关闭） |
| `XKIT_EXA_API_KEY` | Exa API Key（可选，抬匿名限流；不设走匿名） |
| `XKIT_EXA_MCP_URL` | Exa MCP 端点（默认 `https://mcp.exa.ai/mcp`） |
| `XKIT_STATE` | trends/watch 状态文件路径（默认 `~/.xkit_state.json`） |
| `XKIT_RSSHUB_URL` | RSSHub 地址，启用 scrape 的 RSSHub 回退 |
| `XKIT_TOR_PROXY` | SOCKS5 代理（如 `127.0.0.1:9050`），直连失败时重试一次 |
| `XKIT_DDG` | DuckDuckGo html 直连腿开关（默认开，Tor 在时经 Tor、不在时降级直连，`=0` 关闭） |
| `XKIT_DDG_TOR` | DDG/Tavily/You 腿的 Tor SOCKS 地址（默认 `127.0.0.1:9050`；探不到 Tor 时降级直连并明示） |
| `XKIT_SEARCH_DIRECT` | 无 Tor 时的直连降级开关（默认开，`=0` 禁直连、相关腿跳过） |
| `XKIT_STARTPAGE` | Startpage 直连腿开关（默认开，Tor 在时经 Tor、不在时降级直连，`=0` 关闭） |
| `XKIT_STARTPAGE_TOR` | Startpage 腿的 Tor SOCKS 地址（默认 `127.0.0.1:9050`） |
| `XKIT_TAVILY` | Tavily 免 Key 腿开关（默认开，`=0` 关闭） |
| `XKIT_TAVILY_API_KEY` | Tavily API Key（可选；不设走 keyless 免 Key 调用） |
| `XKIT_YOU` | You.com 免 Key 腿开关（默认开，`=0` 关闭） |
| `XKIT_PARALLEL` | Parallel 免 Key 腿开关（默认开，查询经 Tor 发往 Parallel、只发公开搜索词，`=0` 关闭） |
| `XKIT_PARALLEL_API_KEY` | Parallel API Key（可选，抬匿名限流；不设走匿名） |
| `XKIT_KEENABLE` | Keenable 搜索腿开关（**默认关**，`=1` 开启；免 Key、按出口 IP 限流，路由同 Tavily/You 腿） |
| `XKIT_KEENABLE_API_KEY` | Keenable API Key（可选；设了即开启该腿并改走带 Key 端点） |
| `XKIT_AIMLAPI_API_KEY` | AI/ML API Key（可选；设了即开启 AI/ML API Toolbox 搜索腿，**默认关、按次付费**，只直连 `tools.aimlapi.com`） |
| `XKIT_AIMLAPI` | `=1` 时用已设的 `AIMLAPI_API_KEY` 开启同一腿（默认关） |
| `XKIT_NITTER_HOSTS` | 自定义 Nitter 实例表（逗号分隔），覆盖内置轮换表并钉死（池子不自动刷新） |
| `XKIT_NITTER_REFRESH` | Nitter 池自动刷新开关（默认开，`=0` 关闭只用内置表） |
| `XKIT_WEIR_CMD` | Weir CLI 路径（付费积分通道，自备） |
| `XKIT_SYNDICATION_CMD` | syndication 读帖助手路径（自备） |

Grok 通道自动探测：本机装了 Grok CLI 且已登录时才启用，耗你自己的 Grok 订阅池。

## 通道事实（2026-12-11 实测）

- **FxEmbed** statuses 必须带 `with_replies=1`，不带上游 404；瞬时 404 会成段出现，xkit 退避重试并缩小页（Tor 重试走随机电路）。大账号 statuses 响应会被中途截断（2026-12-12 实测 elonmusk/NASA/jack 均 JSON 中途断裂）：xkit 按 Content-Length 验截断、salvage 已收到的完整条目、缩小页补拉恢复翻页，不再整段失败。FxEmbed /2/trends 连回 200 空列表 3 天以上（2026-12-12..14 实测），已于 2026-12-14 摘腿，trends 由 trends24/tweets24/getdaytrends 三腿承载。FxEmbed search 上游曾 503「API limitations」，时好时坏，排在免费链第三位。
- **Nitter** 公开实例免登录真 X 搜索。上游 zedeus/nitter 已于 2026-10-09 归档（X 法务函），社区实例月月翻牌，视为临时通道。X 的访客索引对多词/算子查询大量返回空（单词与中韩查询直通），xkit 因此做查询分解（拆词查、按词覆盖打分、全词命中才算数）+ 健康探针缓存 + cursor 分页；实例表可用 `XKIT_NITTER_HOSTS` 更新。
- **SearXNG** site:x.com 是搜索引擎索引口径、非实时，适合话题摸底和找帖，再用 `read` 深挖。查询语言自动检测（假名→日、谚文→韩、汉字→中、西语词表→西）是多地区覆盖的开关：2026-12-11 五语实测中/英/日/韩/西全部出真帖（7–9 秒），旧串行链只有中文通。
- **Exa**（v2.1 并入）：托管 MCP 匿名可用。实测它的索引没有 x.com 本体（`site:x.com` 零命中），但收录 Nitter 镜像站的 `/<handle>/status/<id>` 页——xkit 用 objective 要求只回 status 页、解析后映射回 x.com 链接。2026-12-11 对比实测：`GTA VI` 搜索基线 2 条 → 三腿合并 23 条，其中 Exa 独有 10 条（含 RockstarGames、XBOX 官方帖）；`リメイク` 基线 6 条 → 20 条，Exa 独有 3 条以上；中文查询 Exa 召不回 status 页（镜像索引偏英文），中文靠 Nitter+SearXNG+DDG（v2.2 起 DDG 直连补中文召回，见上）。匿名限流按出口 IP 计，连搜数次后 429，xkit 静默跳过该腿并在 channel 行标注 `exa(429)`。索引口径、非实时。
- **X guest-token 搜索已死**：guest token 能激活，但搜索端点全 404，游客搜索被 X 上游封死，不作通道。
- 需账号 cookie 的工具（twscrape、twikit、RSSHub keyword 路由）一律不用——免登录是本项目的硬规矩。

## 规矩

- 只读：不登录任何 X 账号、不发帖、不点赞、不关注、不导 cookie。
- 顺序请求、单通道失败一次就落下一条，不重试循环，守速率。
- 结果带实际通道名；通道全灭时明确报错并给出兜底建议，不编造内容。
- 尊重上游：proof-of-work 挑战按其设计在本地完成（与浏览器同路）；限流或挑战时只做有界重试（≤3–4 次）后跳腿，不刷量、不绕登录墙、不抓非公开内容。第三方通道（Nitter 志愿者实例等）请轻量使用，遵守各服务与 X 的条款，仅作个人读取公开内容之用。

## 给 AI Agent 用

本仓自带 `SKILL.md`（含 name + description frontmatter），克隆到 Muse 的 `~/workspace/custom-skills/muse-xkit` 即可被识别为技能（Muse 实测可用）；Agent 读 SKILL.md 后按路由规则调用十六条命令；MCP 客户端走 `mcp/server.py`（见上「MCP 安装」）。

## 安全说明

本项目经语义级安全审计（单元审查+独立复核）并逐轮修复，当前防护：

- 重定向只允许 https 且同主机，请求发出前校验（防 SSRF 拐带内网）。
- 响应体 5MB 上限 + 全程时限（子进程抓取，慢滴响应会被杀掉）。
- 服务器返回的字段全部净化：帖子正文与通道透传输出用 `<untrusted_post>` 标记为不可信数据，标记本身防逃逸；账号名、帖子 ID、媒体与结果 URL 均按格式校验后才打印。
- Grok 搜索通道：查询词定界为字面文本，Grok 会话以工具黑名单（禁 shell/改文件/读文件/网页抓取等）+ 默认权限模式运行。残余风险：黑名单无法覆盖 Grok CLI 未来新增的工具，若你的 Grok 会话挂了 MCP 工具，注入的查询理论上可能触及未列名工具——介意的话不要启用 Grok 通道（默认免费链不依赖它）。
- trends/hot/watch 通道：目标主机写死（api.fxtwitter.com、trends24.in、newsnow.busiyi.world、60s.crystelf.top、60s.viki.moe），region/platform 参数走白名单/格式校验，返回的标题、链接、数字全部净化与格式校验后才打印；状态文件只存趋势名与计数，原子写（临时文件+替换），损坏自动降级为空状态。

## 许可证

MIT。通道均为第三方公开服务（FxEmbed、Nitter 实例、SearXNG、RSSHub），可用性随上游变化；请遵守各服务与 X 的条款，仅用于读取公开内容。

---

## 作者

**[@Jonnyhlkw](https://x.com/Jonnyhlkw)（X）**
