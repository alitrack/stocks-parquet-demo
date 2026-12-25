SELECT
    count(*) AS n, sum(volume) AS total_vol
FROM stocks_intraday
WHERE price > 0.01;
