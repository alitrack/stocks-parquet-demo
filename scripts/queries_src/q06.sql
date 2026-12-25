SELECT
    year,
    count(*) AS companies,
    round(avg(quotes)) AS mean_quotes,
    quantile_cont(quotes, 0.5) AS median_quotes,
    max(quotes) AS busiest,
    count(*) FILTER (WHERE quotes < 100) AS quoted_under_100_times
FROM stocks_intraday_symbols
GROUP BY year
ORDER BY year;
