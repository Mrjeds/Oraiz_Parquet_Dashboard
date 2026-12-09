import duckdb


missing_counts = duckdb.sql("""
    SELECT
        COUNT(*) - COUNT(session_quality_score) as missing_session_quality_score,
        COUNT(*) - COUNT(device_type) as missing_device_type,
        COUNT(*) - COUNT(session_pages_visited) as missing_session_pages_visited,
        COUNT(*) - COUNT(session_duration_minutes) as missing_session_duration,
        COUNT(*) - COUNT(session_id) as missing_session_id,
        COUNT(*) - COUNT(session_date) as missing_session_date,
        COUNT(*) - COUNT(customer_id) as missing_customer_id
    FROM 'bronze_website_sessions.parquet'
""")
missing_counts.show()


duckdb.sql("""
    COPY (
        WITH deduplicated AS (
            SELECT DISTINCT * 
            FROM 'bronze_website_sessions.parquet'
        )
        SELECT
            * EXCLUDE (browser_os, session_quality_score),
            split_part(browser_os, '|', 1) AS browser,
            split_part(browser_os, '|', 2) AS os,
            COALESCE(session_quality_score, AVG(session_quality_score) OVER ()) AS session_quality_score
        FROM deduplicated
    ) TO 'silver_website_sessions.parquet' (FORMAT PARQUET);
""")