muse-xkit v3.6.0 发布

入口守卫批 + hot 扩平台/筛选/快照 + 新增 cn 热度桥命令。

守卫：count/pages/topics 坏值在发请求、写状态之前拒绝（skipped(bad-<字段>) exit 2），超大钳上限并明示；帖子链接锚定 host 校验（notx.com/redirect 套娃/截断 id 不再读错帖）；handle 接受主页链接并归一；watch 关键词去重不再双写基线；batch --delay NaN/负数拒绝。各守卫带 XKIT_*=0 回滚开关。

hot：平台 6→15（新增澎湃/财联社/华尔街见闻/少数派/IT之家/V2EX/Hacker News/Product Hunt/掘金，newsnow id 逐个实测验通；机制借鉴 TrendRadar，只借机制不抄代码），--keyword 标题筛选、--new-only 只看新增、快照历史标 ▲/▼/—/NEW/掉榜，--json 原生 items 带 rank/delta/tag。

cn：热榜话题逐个搜 X；--platforms 多平台合并去重选题池（跨平台共振优先）、--keyword 初筛、--pool-only 只出池，话题有界并行。

status 新增 hot 三源探针；MCP 新增 xkit_cn 工具、共 16 工具。全量测试 244/244。

仓库在下面 👇
github.com/Jonnyhlkw/muse-xkit
