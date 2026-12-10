# muse-xkit — free, login-free X toolkit for Muse & AI agents

![GitHub stars](https://img.shields.io/github/stars/Jonnyhlkw/muse-xkit?style=flat&logo=github)
![GitHub forks](https://img.shields.io/github/forks/Jonnyhlkw/muse-xkit?style=flat&logo=github)
![License](https://img.shields.io/github/license/Jonnyhlkw/muse-xkit?style=flat)
![Python](https://img.shields.io/badge/Python-3%20stdlib%20only-blue?style=flat)

让你的 AI Agent 免费读 X：不用 X API 密钥、不用账号 cookie。读帖全文、看评论、扒账号时间线、关键词搜索，一条命令一个入口；每条能力背后是多通道回退链（FxEmbed、Nitter 公开实例、本地 SearXNG、RSSHub、浏览器兜底），哪条通道死了自动落下一条，status 命令一键看全部通道死活。

**English summary:** xkit gives an AI agent free, read-only access to X (Twitter) without an X API key and without account cookies. Read posts, read comments, scrape timelines, and search X through one CLI; every capability sits on a fallback chain of public channels (FxEmbed, public Nitter instances, local SearXNG, RSSHub), so when one channel dies the next one takes over. A `status` command probes every channel at once. Python 3 standard library only — no dependencies.

## 五条命令

```bash
python3 scripts/xkit.py status                                  # 通道健康矩阵
python3 scripts/xkit.py read <x.com 帖子链接>                    # 读帖全文
python3 scripts/xkit.py comments <链接> [--count 20] [--pages 5] # 读评论（分页全量）
python3 scripts/xkit.py scrape <handle> [--count 20] [--json]   # 扒账号时间线
python3 scripts/xkit.py search "<关键词>" [--count 10]           # 关键词搜索
```

每条命令末尾打印 `[xkit] channel=... elapsed=...`，告诉你这次实际走的哪条通道、花了多久。

## 通道链（免费优先）

| 能力 | 通道链（按顺序试，失败落下一条） |
|---|---|
| read 读帖 | FxEmbed v2 status → FxEmbed v1 → 可选 syndication 助手 → 浏览器兜底 |
| comments 读评论 | FxEmbed /2/conversation（cursor 分页）→ 浏览器兜底 |
| scrape 扒时间线 | FxEmbed statuses（with_replies=1，分页）→ 可选 RSSHub → 报错说清 |
| search 搜索 | Nitter 公开实例（真 X 搜索）→ 可选本地 SearXNG site:x.com → FxEmbed search → 可选 Grok x_search → 可选 Weir → 网页搜索兜底 |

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

- **SearXNG 搜索**：自托管 SearXNG 并开启 JSON 输出，设 `XKIT_SEARXNG_URL=http://127.0.0.1:8888`。索引口径、非实时，作搜索第二路。
- **RSSHub 回退**：自托管 RSSHub，设 `XKIT_RSSHUB_URL=http://127.0.0.1:1200`，scrape 主通道失败时自动落它。
- **Grok x_search**：装 Grok CLI 并登录即可自动探测启用，耗你自己的 Grok 订阅池；免费通道全灭时才轮到它。
- **Weir x-search**：自备 Weir CLI 与积分，设 `XKIT_WEIR_CMD=<路径>`，同样垫后兜底。
- **Tor 重试**：本机有 Tor 时设 `XKIT_TOR_PROXY=127.0.0.1:9050`，直连失败自动换路重试一次。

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
| `XKIT_SEARXNG_URL` | 本地 SearXNG 地址（需开启 JSON 输出），启用 SearXNG 搜索 |
| `XKIT_RSSHUB_URL` | RSSHub 地址，启用 scrape 的 RSSHub 回退 |
| `XKIT_TOR_PROXY` | SOCKS5 代理（如 `127.0.0.1:9050`），直连失败时重试一次 |
| `XKIT_NITTER_HOSTS` | 自定义 Nitter 实例表（逗号分隔），覆盖内置轮换表 |
| `XKIT_WEIR_CMD` | Weir CLI 路径（付费积分通道，自备） |
| `XKIT_SYNDICATION_CMD` | syndication 读帖助手路径（自备） |

Grok 通道自动探测：本机装了 Grok CLI 且已登录时才启用，耗你自己的 Grok 订阅池。

## 通道事实（2026-12-10 实测）

- **FxEmbed** statuses 必须带 `with_replies=1`，不带上游 404；偶有瞬时 404，xkit 已加一次重试。FxEmbed search 上游曾 503「API limitations」，时好时坏，排在免费链第三位。
- **Nitter** 公开实例免登录真 X 搜索（Top 口径）。上游 zedeus/nitter 已于 2026-10-09 归档（X 法务函），社区实例月月翻牌，视为临时通道；实例全灭时自动落 SearXNG。`since:` 等高级算子实测返回 0，只用普通关键词。实例表可用 `XKIT_NITTER_HOSTS` 更新。
- **SearXNG** site:x.com 是搜索引擎索引口径、非实时，适合话题摸底和找帖，再用 `read` 深挖。
- **X guest-token 搜索已死**：guest token 能激活，但搜索端点全 404，游客搜索被 X 上游封死，不作通道。
- 需账号 cookie 的工具（twscrape、twikit、RSSHub keyword 路由）一律不用——免登录是本项目的硬规矩。

## 规矩

- 只读：不登录任何 X 账号、不发帖、不点赞、不关注、不导 cookie。
- 顺序请求、单通道失败一次就落下一条，不重试循环，守速率。
- 结果带实际通道名；通道全灭时明确报错并给出兜底建议，不编造内容。

## 给 AI Agent 用

本仓自带 `SKILL.md`（含 name + description frontmatter），克隆到 Muse 的 `~/workspace/custom-skills/muse-xkit` 即可被识别为技能（Muse 实测可用）；Agent 读 SKILL.md 后按路由规则调用五条命令。

## 许可证

MIT。通道均为第三方公开服务（FxEmbed、Nitter 实例、SearXNG、RSSHub），可用性随上游变化；请遵守各服务与 X 的条款，仅用于读取公开内容。
