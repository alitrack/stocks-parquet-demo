SELECT
    date_part('hour', time) AS hour,
    count(*) AS quotes
FROM stocks_intraday
GROUP BY hour
ORDER BY hour;
