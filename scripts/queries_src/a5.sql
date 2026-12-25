SELECT
    avg(ask - bid) AS avg_spread
FROM stocks_intraday
WHERE ask > 0 AND bid > 0;
