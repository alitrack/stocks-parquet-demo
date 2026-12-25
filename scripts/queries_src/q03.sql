SELECT
    symbol,
    prev_close,
    price AS close,
    round((price - prev_close) / prev_close * 100, 1) AS pct_change
FROM (
    SELECT
        symbol,
        date,
        price,
        lag(price) OVER (PARTITION BY symbol ORDER BY date) AS prev_close
    FROM stocks_daily
    WHERE date BETWEEN DATE '1987-10-15' AND DATE '1987-10-20'
)
WHERE date = DATE '1987-10-19' AND prev_close > 1
ORDER BY pct_change ASC;
