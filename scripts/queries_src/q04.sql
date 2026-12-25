SELECT
    markets,
    count(*) AS symbols,
    round(100 * count(*) / sum(count(*)) OVER (), 1) AS pct
FROM (
    SELECT symbol, list_sort(list(market)) AS markets
    FROM stocks_listings
    GROUP BY symbol
)
GROUP BY markets
ORDER BY symbols DESC;
