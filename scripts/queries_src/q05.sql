SELECT
    time,
    price,
    volume AS cumulative_volume,
    volume - lag(volume) OVER (ORDER BY time) AS traded,
    ask,
    bid
FROM stocks_intraday
WHERE symbol = 'AABVF' AND CAST(time AS DATE) = DATE '2011-01-03'
ORDER BY time;
