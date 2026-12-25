SELECT
    symbol, count(*) AS n, round(avg(price), 2) AS avg_price, max(high) AS max_high, sum(volume) AS total_vol
FROM stocks_daily
GROUP BY symbol
ORDER BY n DESC
LIMIT 100;
