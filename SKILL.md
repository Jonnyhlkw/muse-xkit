---
name: muse-xkit
description: Read X (Twitter) without an API key or account cookies — read posts, read comments, scrape account timelines, and search X via free public channels (FxEmbed, Nitter instances, optional SearXNG/RSSHub). Use when the user shares an x.com link, asks what people on X are saying about a topic, wants a post's replies, or wants an account's recent posts. Muse 实测可用。
---

# muse-xkit — X 工具箱（Muse 技能包）

免费免登录读 X：不用 X API 密钥、不用账号 cookie。统一入口 `scripts/xkit.py`，四种能力各有主通道+回退链写死；每条命令末尾打印 `[xkit] channel=... elapsed=...`，汇报结果时带上实际通道。

## 安装

要求 Python 3.8+、curl，无第三方依赖。

```bash
git clone https://github.com/Jonnyhlkw/muse-xkit.git ~/workspace/custom-skills/muse-xkit
python3 ~/workspace/custom-skills/muse-xkit/scripts/xkit.py status   # 先看通道健康矩阵
```

可选通道环境变量：`XKIT_SEARXNG_URL`（本地 SearXNG，需 JSON 输出）、`XKIT_RSSHUB_URL`（RSSHub）、`XKIT_TOR_PROXY`（SOCKS5 重试）、`XKIT_NITTER_HOSTS`（自定义 Nitter 实例表）、`XKIT_WEIR_CMD` / `XKIT_SYNDICATION_CMD`（自备付费/助手通道）。不设就跳过，免费通道照常。

## 四种能力与回退链

```bash
python3 scripts/xkit.py status    # 通道健康矩阵
python3 scripts/xkit.py read <url>
python3 scripts/xkit.py comments <url> [--count 20] [--pages 5]
python3 scripts/xkit.py scrape <handle> [--count 20] [--json] [--include-replies]
python3 scripts/xkit.py search "<query>" [--count 10]
```

| 能力 | 通道链（失败落下一条） |
|---|---|
| read 读帖 | FxEmbed v2 status → FxEmbed v1 → 可选 syndication 助手 → 活浏览器兜底 |
| comments 读评论 | FxEmbed /2/conversation（cursor 分页，可全量翻）→ 活浏览器兜底 |
| scrape 扒时间线 | FxEmbed statuses?with_replies=1（分页，默认过滤回他人的回复）→ 可选 RSSHub /twitter/user → 报错说清 |
| search 搜索 | Nitter 公开实例（真 X 搜索）→ 可选 SearXNG site:x.com（索引口径）→ FxEmbed /2/search → 可选 Grok x_search → 可选 Weir → 网页搜索 site:x.com 兜底 |

跑任何 X 任务前可先 `status` 看通道矩阵。

## 路由规则（按输入判断，不许猜）

1. 用户贴 x.com 链接 → `read`；要评论区 → `comments`；要作者近况 → `scrape`。
2. 用户问「X 上大家怎么说」→ `search`（免费优先链；输出标明实际通道与所耗池）；脚本全弱时如实报，并用网页搜索 site:x.com 补，结果标注来源。
3. 找帖再深挖：`search` 出帖子链接后用 `read`/`comments` 读全文与评论区。

## 通道事实（2026-12-10 实测）

- FxEmbed statuses 必须带 `with_replies=1`，plain 调用上游 404；偶有瞬时 404 抖动，已加一次重试+回退。
- FxEmbed search 上游曾 503「API limitations」，时好时坏，排在免费链第三位。
- Nitter 公开实例免登录真 X 搜索（Top 口径）；上游 zedeus/nitter 2026-10-09 已归档（X 法务函），社区实例月月翻牌、视为临时通道；实例全灭自动落 SearXNG。`since:` 等高级算子实测返回 0，只用普通关键词。实例表可用 `XKIT_NITTER_HOSTS` 覆盖。
- SearXNG site:x.com：DDG 引擎出 x.com 真帖（status/article 链接+摘要），索引口径非实时；密集连查可能触发引擎 CAPTCHA（冷却自愈）。
- X guest-token 搜索已死（adaptive/GraphQL 搜索端点全 404），不作通道。
- 需 X 账号 cookie 的工具（twscrape、twikit、RSSHub keyword 路由）与免登录规矩冲突，不用。

## 边界

- 永不登录任何 X 账号、不发帖、不导出 cookie；只用公开通道，只读。
- Grok / Weir 是可选付费池通道，启用时输出标明实际通道与所耗池，不静默顶替。
- 批量扒取守速率：顺序请求、分页间隔、单通道失败一次就落下一路，不重试循环。
- 通道全灭时明确报错并给兜底建议，不编造帖子内容。

## 回滚

xkit 是单文件脚本、无状态：删掉仓库目录即完全移除，不改系统任何配置。可选通道只读环境变量，不写文件。
