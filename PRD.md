# stocks-parquet-demo PRD

> 版本 v1 draft ｜ 2026-12-25 ｜ 线程 #2026122613 ｜ 依据：wiki《trillionrows stocks × DuckDB 性能实测》(trillionrows-stocks-duckdb-bench-20261225.md) + 蓝本 alitrack/places-parquet-demo

## 一句话定位

**43,360,773 行真实美股数据（1970–2011，未复权）在你的浏览器里本地可查，查询执行毫秒级（不含数据获取）**——零后端、零安装、零 CDN：DuckDB-WASM 本地引擎 + 布局即索引的 parquet 切分 + 三层信任面板，把「1.43GB 原始数据如何被剪到几 MB」讲成一个透明的故事。

## 演示主张（每条都有实测背书）

| # | 主张 | 证据 |
|---|---|---|
| P1 | 43M 行规模对现代列存引擎是毫秒级问题，浏览器里也是 | 本机实测 §4：14 条查询 1.2–38.5ms（native 表） |
| P2 | 布局即索引：按查询键排序+行组统计，点查只碰一个文件 | 蓝本 places-parquet-demo（116 行组剪枝 1/116）；本数据 q01/q05 同构 |
| P3 | 事前报价、事后对账——引擎不撒谎 | dryrun 三层信任面板模式（蓝本已验证） |
| P4 | 同一批查询在浏览器 WASM 里的真实代价可对照桌面引擎数字 | §4 基准表（DuckDB native / clickhouse-local 27.1.1）进页面作参照层 |

## 目标 / 非目标

**目标**：G1 浏览器跑通 stocks 全部 5 表 43.36M 行；G2 预置 14 条基准查询（官方 8 + 聚合 5 + join 1）逐条可点可改参；G3 三层信任面板；G4 中国网络可用（全部资源同源自托管）。

**非目标（v1）**：不做 tantivy 文本检索层（v2 可选）；不做写路径/IndexedDB 持久化（v2）；不做移动端优化（桌面级内存边界，页脚如实标注）；不做自由 SQL 输入框（v1 只预置+参数替换，收 XSS/方言面——见开放问题 O1）。

## 数据规格

| 表 | 切分 | 文件数/体积(zstd 估) | 排序键 | ROW_GROUP_SIZE |
|---|---|---|---|---|
| stocks_daily 14,910,341 行 | symbol 首字母 | 26 个 ≈150MB | (symbol, date) | 16384 |
| stocks_intraday 28,386,526 行 | 年(4)×源分片(3) | 12 个 ≈250MB | (symbol, time) | 65536 |
| 3 张小表 | 每表一文件 | 3 个 ≈1.4MB | 原序 | 默认 |

- 构建：`scripts/build.py` 从 data.clickhouse.com raw 镜像归档（本 session 同一管线）重建全部 parquet + `stats.json`（每文件：bytes/rows/row_groups/每行组行数与 symbol·date 边界）。**产物走 GitHub Release asset，git 仓只存代码（<5MB）**——蓝本同款 deploy-fetched 模式，绕开 GitHub 100MB blob 硬限。
- stats.json ≈ 数百 KB，boot 时加载，是估算层的唯一数据源（不重复请求 parquet footer）。

## 功能规格

- **F1 boot**：自托管 duckdb-wasm 1.32.0 eh 变体（34MB wasm + worker + 四文件本地 ESM 闭包，蓝本同款组合）+ parquet 扩展 v1.4.3（蓝本同款自托管）+ 3 小表 + stats.json。显示引擎启动墙钟。
- **F2 查询卡**（14 张）：名称/出处（官方 8 条标注 trillionrows 原文标题）/SQL 可折叠展开/参数位（symbol、日期可改）/「所需数据」徽章（如 q01 → `daily_I.parquet` 唯一；q07 → intraday 全部 12 个 ≈250MB）。
- **F3 估算层（fetch 前）**：每卡声明数据依赖模式（none / daily_sym / intraday_symdate / daily_all / intraday_all / both_all）；点查模式由参数实时解析文件集（symbol 首字母→daily_<L>；symbol 首字母+date 年份→intraday_<Y>_<chunk>）。由 stats.json 算「将获取 X 个文件 / Z MB / 覆盖 N 行 + 点查行组剪枝区间」——按一次按钮之前先给报价。
- **F4 执行层（fetch 后）**：按需 fetch + `registerFileBuffer`（进度条+已缓存标记）→ 全部文件注册完成后按表各重建一次视图（批量一次，非逐文件 O(n²)）→ 执行；fetch 前若估算超 300MB 弹确认框（内存守卫） → 行数、墙钟、表格（前 100 行）。已加载文件驻内存，二次查询零网络。fetch 失败给出重试按钮与原因（网络/404 分开报），不静默。
- **F5 对照层**：每卡尾注桌面实测数字（DuckDB 2.0.1 native 4 线程 / clickhouse-local 27.1.1，来源链 wiki 报告），**显式标注「桌面 2.0.1 实测，浏览器为 wasm 内核 1.4.3，数量级参照」**；14 卡在浏览器逐卡对账行数（页面徽章 + dogfood 证据）。
- **F6 诚实边界页脚**：数据 license 未声明（CMU 原始出处，商用需联系）；43.36M 行构成；桌面级内存边界；估算≠实测的声明。

## 验收标准（编号即测试函数）

- **A1** 引擎 boot：本地 server 打开，boot ≤ 15s，console 0 JS error（dogfood hook 采集）。
- **A2** q01：改参 symbol=IBM → 1931 行，首行 week=1969-12-29 / avg_price=364.75 / peak=0.0（与本 session 值级一致——IBM 首日 1970-01-02 周一桶为 1969-12-29）。
- **A3** q08：5 行 shape 表逐值 = (28,386,526 / 28,386,526 / 14,910,341 / 17,963 / 7,084)。
- **A4** 估算层（默认参数）：q01 显示所需文件集恰为 `daily_I` 一个；改参 symbol=AAPL 后报价实时变为 `daily_A`；q07 显示 12 个 intraday 文件与总 MB。
- **A5** j1：20 行，CMVT quotes=283,156,192（独立来源锚：CH Play 与桌面 DuckDB 双引擎同值，非本 app 循环论证）。
- **A6** 全 14 卡：可执行、行数与 wiki 报告 §4 表逐条一致（硬编码 14 项断言）。
- **A7** 零外部依赖：`performance.getEntriesByType('resource')` 中无非同源请求（数据按需文件亦同源）。
- **A8** 构建可复现：`pytest` 跑 build.py 产物行数对表（14,910,341 / 28,386,526 / 7,084 / 17,963 / 38,859）+ stats.json 与 parquet footer 元数据一致 + 同输入两次构建行数与逐文件行组边界一致（不做字节级 checksum——并行写 parquet 的字节布局不承诺稳定）+ 构建期断言 Σ五表行数 = 43,360,773 + 每文件行组 sym_min 单调不减。
- **A9** 交付：git 仓 <5MB；Release 挂全量数据；Pages 部署后线上 URL 拉通 A1–A7 子集（浏览器实测）。

## 非功能要求

- 单文件 `web/index.html` ≤ 60KB，无 node/构建链（全浏览器化审美）；vendor 复用 swanapp 树（含 VENDOR-NOTES 升级路径）。
- 引擎/扩展版本钉死：duckdb-wasm 1.32.0（eh 变体，内核 DuckDB 1.4.3）+ parquet ext v1.4.3（wasm_eh）；升级是显式动作。
- 参数防注入：symbol 白名单 `[A-Z0-9^.\-]{1,8}`、日期 `YYYY-MM-DD` 正则，不匹配即拒绝执行（等效绑定变量：非法值永不进入 SQL 文本）。

## 里程碑

| 里程碑 | 内容 | 验收 | 依据 |
|---|---|---|---|
| M1 | PRD + review（本轮） | sigil 对抗审查意见逐条处置 | 用户三令「PRD，review，开工」 |
| M2 | build.py + 26+12+3 parquet + stats.json | A8 | 本 session 装载管线（8.4s 级）已验证 |
| M3 | index.html 引擎 boot + 小表 | A1 | 蓝本 boot 代码可平移 |
| M4 | 14 查询卡 + 估算/执行/对照三层 | A2–A6 | 14 条 SQL 本 session 双方言已值级对账 |
| M5 | 仓库/release/部署 + 双代码复审 + 线上验证 | A7, A9 | 蓝本 deploy.yml 同款 |

## 开放问题（≤3，带默认，回复「OK」=按默认全过）

- **O1** 自由 SQL 输入框？默认 **v1 不做**（参数替换足够演示，注入面收敛；v2 加带白名单校验的自由输入）。
- **O2** IndexedDB 缓存已 fetch 文件（跨刷新）？默认 **v1 不做**（内存驻留即够；450MB 落盘的隐私/配额叙事 v2 再讲）。
- **O3** 数据口径：全量 43.36M（默认）还是「十年日线」轻量档？默认 **全量** + 诚实字节报价；慢网用户自己选择只点小查询。

## 依据链

- 数字/查询/装载管线：wiki `raw/articles/research/trillionrows-stocks-duckdb-bench-20261225.md`（§3 装载、§4 查询、§5 值级等价；证据目录 94 件）。
- 蓝本：alitrack/places-parquet-demo（fetch+registerFileBuffer、三层面板、release-asset 部署、自托管扩展）。
- vendor 树：/mnt/d/wsl2/swanapp/web/vendor（duckdb-wasm 1.29.0 mvp，137 模块验证过，VENDOR-NOTES.md 在案）。
