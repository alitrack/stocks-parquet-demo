SELECT * FROM (
    SELECT 'daily prices' AS part, count(*) AS n_rows, CAST(min(date) AS VARCHAR) AS first, CAST(max(date) AS VARCHAR) AS last FROM stocks_daily
    UNION ALL
    SELECT 'intraday quotes', count(*), CAST(CAST(min(time) AS DATE) AS VARCHAR), CAST(CAST(max(time) AS DATE) AS VARCHAR) FROM stocks_intraday
    UNION ALL
    SELECT 'intraday quotes the source promised', sum(quotes), '', '' FROM stocks_intraday_symbols
    UNION ALL
    SELECT 'symbols with a history', count(*), '', '' FROM stocks_symbols
    UNION ALL
    SELECT 'market listings', count(*), '', '' FROM stocks_listings
)
ORDER BY n_rows DESC;
