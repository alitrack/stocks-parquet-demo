SELECT
    year(date) AS y, count(*) AS n, round(avg(price), 2) AS avg_price
FROM stocks_daily
GROUP BY y
ORDER BY y;
