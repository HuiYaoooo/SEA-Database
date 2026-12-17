SELECT pg_size_pretty(pg_database_size(current_database())) AS database_size;

SELECT relname, pg_size_pretty(pg_total_relation_size(relid)) AS table_with_indexes
FROM pg_stat_user_tables WHERE schemaname = 'sea'
ORDER BY pg_total_relation_size(relid) DESC;

SELECT category, count(*) AS files, sum(size_bytes) AS raw_bytes,
       count(v.sha256) AS verified_objects, count(source_urls) AS files_with_urls
FROM sea.catalog LEFT JOIN sea.verified_object v USING (sha256)
GROUP BY category;

SELECT country, year, material, technology, basis, count(*) AS candidates
FROM sea.treatment
GROUP BY country, year, material, technology, basis
HAVING count(*) > 1;

SELECT country, year, material, basis, technology, amount_t, total_t,
       round(100 * share, 2) AS share_pct, sha256, source_record
FROM sea.treatment_shares
ORDER BY material, basis, year, technology, country;

-- The following query should return zero rows for a complete seven-part release.
SELECT sha256,country,year,model,count(*),sum(share)
FROM sea.treatment_estimate
GROUP BY sha256,country,year,model
HAVING count(*)<>7 OR sum(share)<>1;
SELECT sha256, importer, min(year), max(year), count(*) AS hs6_observations,
       count(*) FILTER (WHERE net_estimated) AS estimated_weights
FROM sea.trade_import_hs6 GROUP BY sha256,importer ORDER BY importer;
SELECT sha256,country,year,technology,count(*) AS reports,
       count(latitude) AS with_coordinates
FROM sea.facility_report GROUP BY sha256,country,year,technology;
