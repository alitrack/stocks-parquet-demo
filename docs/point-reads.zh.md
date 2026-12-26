# 查 IBM 周线，浏览器从下载 7.42 MB 降到 124 KB

[English](point-reads.md) · [运行 Q01](https://alitrack.github.io/stocks-parquet-demo/?lang=zh#q01) · [优化提交](https://github.com/alitrack/stocks-parquet-demo/commit/10f6515)

只查 IBM，旧版还会把另外 361 个代码的日线一起下回来。因为网页先下载整个 `daily_I.parquet`，再交给 DuckDB-WASM 筛选。现在网页发请求之前，先查清单决定该取哪些行组。

## 浏览器实际下载了多少

本地 Chromium 加载 v2-data，按首次访问各行情分片统计。表中只计相关行情 Parquet 的响应体字节，不含请求头、引擎、辅助表及清单。KB 和 MB 采用十进制。

|查询|原分片（字节）|优化后（字节）|减少|
|---|---:|---:|---:|
|[Q01 · IBM 周线](https://alitrack.github.io/stocks-parquet-demo/?lang=zh#q01)|7,418,629|124,330|98.32%|
|[Q05 · AABVF，2011-01-03](https://alitrack.github.io/stocks-parquet-demo/?lang=zh#q05)|15,754,698|386,004|97.55%|

刷新页面后，Cache Storage 命中时，两条查询新增的 Parquet 下载量均为零。浏览器可以回收缓存。首次查询仍需加载引擎，光 WASM 文件在网络压缩前就有 34,242,586 字节。表中比例只衡量行情下载量，不能用来推算页面或 SQL 加速比。

## 为什么 IBM 要读两个文件

I 分片有 362 个代码、718,894 行。行组从零编号，第 2 组最后一个代码是 IBM，第 3 组第一个代码也是 IBM。两组分别有 8,382 和 949 行 IBM 日线。只取第一个命中的行组，查出来的周线就会缺一段。

部署时，[points.py](../scripts/points.py) 把点查所需的列按行组另存成独立 Parquet。Q01 用到 `symbol, date, price, high`，两个文件分别为 65,597 和 58,733 字节。文件仍包含相邻代码，最终由 SQL 过滤。Q05 还会用日期排除时间范围不相交的行组。网页整片下载这些小文件，不依赖 HTTP Range。

[浏览器代码](../web/stocks.js) 优先复用内存中的原分片。全表统计、目录预览以及缺少小分片信息的旧清单都走原文件。每批最多并发下载四个文件。在支持 Web Crypto 的安全环境中，下载和缓存读取均核对长度与 SHA-256。清除站点数据即可释放空间。

## 成本与复现

静态站多存 1,361 个文件，共 233,928,638 字节。清单从 164,654 增至 301,188 字节，均为网络压缩前的大小。原有 41 个下载文件保持不变。主要跑全表统计的站点，很难从这份额外存储中获益。

1. 按 [README](../README.md#local-run) 准备数据并生成小分片。在仓库根目录执行 `uv run --with duckdb==2.0.1 --with pytest python -m pytest tests -q`。[测试](../tests/test_points.py) 核对文件摘要，并按物理行序逐行对比投影列。
2. 清除站点数据，打开浏览器开发者工具，在网络面板筛选 `.parquet`。先运行 Q01，应看到 `daily_I_2.parquet` 和 `daily_I_3.parquet`。运行 Q05 应看到 `intraday_2011_A_to_G_0.parquet`。保留缓存，刷新后重试。
3. 对照 `6a70047` 和相同的发布包，比较完整 CSV。本轮两条查询导出文件均逐字节一致，分别返回 1,931 行和 12 行。中英文各 14 个示例的行数均与基准一致。
