SELECT
    date_trunc('week', date) AS week,
    round(avg(price), 2) AS avg_price,
    max(high) AS peak
FROM stocks_daily
WHERE symbol = 'IBM'
GROUP BY week
ORDER BY week;
