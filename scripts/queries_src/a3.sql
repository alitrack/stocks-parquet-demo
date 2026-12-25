SELECT
    symbol, count(*) AS n, round(avg(price), 3) AS avg_price, max(price) AS max_price
FROM stocks_intraday
GROUP BY symbol
ORDER BY n DESC
LIMIT 100;
