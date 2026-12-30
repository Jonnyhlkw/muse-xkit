muse-xkit v3.1.0 发布

搜索多一条腿，批量读帖不再一条一条等。五项更新，全部配对实测过门才进版。

1. 新增 Parallel 免 Key 搜索腿（默认开）
Parallel 托管 Search MCP 匿名可用，不用账号不用 Key。查询经本机 Tor 发往 Parallel，只发公开搜索词；敏感查询设 XKIT_PARALLEL=0 关闭。没有 Tor 时降级直连并明示。结果带发布日期与摘录，status 新增 parallel-search 探针。隔离配对实测 8 个查询：结果中位 11.5 条涨到 21 条，耗时中位 22.2 秒降到 20.2 秒。XKIT_PARALLEL_API_KEY 可选，抬匿名限流。

2. batch 批量读帖有界并发
原来最多 100 条链接严格串行、每条间隔 0.5 秒。现在默认 4 路并发，--concurrency 或 XKIT_BATCH_CONCURRENCY 可调（钳制 1..12），结果按输入原序输出，单条失败隔离不变。--concurrency 1 回到旧串行加 --delay 限速。配对实测 8 对、12 条含失败与异常：中位 10.45 秒降到 1.33 秒，快 87%，输出与串行版逐字一致。

3. search-users 早停修真
慢腿不再拖住整条命令，超时不再崩。查账号该早停就早停。

4. status 探针并发限流加 SLOW 标签
探针并发限 6（XKIT_STATUS_PROBE_CONCURRENCY），封顶 20 秒放宽到 40 秒（XKIT_STATUS_PROBE_CAP）。超封顶报 SLOW 不再误报 DOWN，慢通道和死通道分得清。代价是 status 最长可能跑到约 40 秒。

5. 搜索去重改字段合并
同一条帖被多条腿搜到时，后到的富字段（正文、日期、作者、链接、互动数）补进先到的副本，不再整条丢弃。结果更全，条数不虚增。

离线测试 152/152 全过。免登录只读不变：不用 API 密钥、不用账号 cookie，Python 标准库零依赖。

边界说清：Parallel 腿查询会发到 Parallel 服务器，只适合公开搜索词；batch 并发再高也受上游限流，默认 4 是实测稳的档位；公开通道读不了私密账号和登录后内容。

仓库在下面 👇
github.com/Jonnyhlkw/muse-xkit
