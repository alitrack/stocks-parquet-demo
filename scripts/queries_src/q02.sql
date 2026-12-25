SELECT
    d.symbol,
    any_value(s.name) AS company,
    min(d.date) AS first_day,
    max(d.date) AS last_day,
    count(*) AS trading_days,
    round(count(*) / date_diff('year', min(d.date), max(d.date) + 1), 0) AS days_per_year
FROM stocks_daily d
LEFT JOIN stocks_symbols s USING (symbol)
GROUP BY d.symbol
HAVING count(*) > 5000
ORDER BY trading_days DESC, d.symbol;
