from pathlib import Path
import duckdb
import streamlit as st

DATA_PATH = (Path(__file__).resolve().parent / "silver_website_sessions.parquet").as_posix()


def run_query(sql: str, params: list | None = None) -> list[dict]:
    """Execute a raw DuckDB SQL query and return rows as a list of dicts (no pandas)."""
    cursor = duckdb.execute(sql, params or [])
    columns = [desc[0] for desc in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def get_distinct_values(column: str) -> list[str]:
    """Fetch sorted distinct non-null values for a column using raw DuckDB SQL."""
    rows = run_query(
        f"SELECT DISTINCT {column} AS val FROM '{DATA_PATH}' WHERE {column} IS NOT NULL ORDER BY val"
    )
    return [r["val"] for r in rows]


def build_where_clause(
    start_date,
    end_date,
    devices: list[str],
    browsers: list[str],
    oses: list[str],
    purchase_filter: str,
) -> tuple[str, list]:
    """Build a parameterized SQL WHERE clause from sidebar filter selections."""
    conditions = ["session_date BETWEEN ? AND ?"]
    params: list = [start_date, end_date]

    if devices:
        placeholders = ", ".join(["?"] * len(devices))
        conditions.append(f"device_type IN ({placeholders})")
        params.extend(devices)

    if browsers:
        placeholders = ", ".join(["?"] * len(browsers))
        conditions.append(f"browser IN ({placeholders})")
        params.extend(browsers)

    if oses:
        placeholders = ", ".join(["?"] * len(oses))
        conditions.append(f"os IN ({placeholders})")
        params.extend(oses)

    if purchase_filter == "Purchased Only":
        conditions.append("session_purchase_made = TRUE")
    elif purchase_filter == "No Purchase":
        conditions.append("session_purchase_made = FALSE")

    return "WHERE " + " AND ".join(conditions), params


st.set_page_config(page_title="Website Sessions Dashboard", layout="wide")
st.title("Website Sessions Analytics Dashboard")
st.caption("Powered by raw DuckDB SQL queries on `silver_website_sessions.parquet` (without pandas).")

# Load filter bounds and options via DuckDB
date_bounds = run_query(
    f"SELECT MIN(session_date) AS min_d, MAX(session_date) AS max_d FROM '{DATA_PATH}'"
)[0]
all_devices = get_distinct_values("device_type")
all_browsers = get_distinct_values("browser")
all_oses = get_distinct_values("os")

with st.sidebar:
    st.header("Filters")
    date_range = st.date_input(
        "Session Date Range",
        value=(date_bounds["min_d"], date_bounds["max_d"]),
        min_value=date_bounds["min_d"],
        max_value=date_bounds["max_d"],
    )
    if isinstance(date_range, tuple) and len(date_range) == 2:
        start_date, end_date = date_range
    else:
        start_date = end_date = date_range[0] if isinstance(date_range, tuple) else date_range

    selected_devices = st.multiselect("Device Type", options=all_devices, default=all_devices)
    selected_browsers = st.multiselect("Browser", options=all_browsers, default=all_browsers)
    selected_oses = st.multiselect("Operating System", options=all_oses, default=all_oses)
    purchase_filter = st.selectbox(
        "Purchase Status", options=["All", "Purchased Only", "No Purchase"]
    )

where_sql, params = build_where_clause(
    start_date, end_date, selected_devices, selected_browsers, selected_oses, purchase_filter
)

# KPI Summary
kpi = run_query(
    f"""
    SELECT
        COUNT(*) AS total_sessions,
        COUNT(DISTINCT customer_id) AS unique_customers,
        ROUND(100.0 * AVG(CASE WHEN session_purchase_made THEN 1 ELSE 0 END), 1) AS purchase_rate,
        ROUND(AVG(session_duration_minutes), 1) AS avg_duration,
        ROUND(AVG(session_quality_score), 3) AS avg_quality
    FROM '{DATA_PATH}'
    {where_sql}
    """,
    params,
)[0]

if kpi["total_sessions"] == 0:
    st.warning("No sessions match the selected filters.")
    st.stop()

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("Total Sessions", f"{kpi['total_sessions']:,}")
col2.metric("Unique Customers", f"{kpi['unique_customers']:,}")
col3.metric("Purchase Rate", f"{kpi['purchase_rate']}%")
col4.metric("Avg Duration", f"{kpi['avg_duration']} min")
col5.metric("Avg Quality Score", f"{kpi['avg_quality']}")

st.divider()

# Daily Sessions Trend
st.subheader("Daily Sessions Over Time")
daily_rows = run_query(
    f"""
    SELECT
        CAST(session_date AS VARCHAR) AS session_date,
        COUNT(*) AS sessions
    FROM '{DATA_PATH}'
    {where_sql}
    GROUP BY session_date
    ORDER BY session_date
    """,
    params,
)
st.line_chart(daily_rows, x="session_date", y="sessions")

# Breakdown Charts
left, right = st.columns(2)

with left:
    st.subheader("Sessions by Device Type")
    device_rows = run_query(
        f"""
        SELECT
            device_type,
            COUNT(*) AS sessions,
            ROUND(100.0 * AVG(CASE WHEN session_purchase_made THEN 1 ELSE 0 END), 1) AS purchase_rate_pct,
            ROUND(AVG(session_quality_score), 3) AS avg_quality_score
        FROM '{DATA_PATH}'
        {where_sql}
        GROUP BY device_type
        ORDER BY sessions DESC
        """,
        params,
    )
    st.bar_chart(device_rows, x="device_type", y="sessions")
    st.table(device_rows)

with right:
    st.subheader("Sessions by Browser")
    browser_rows = run_query(
        f"""
        SELECT
            browser,
            COUNT(*) AS sessions,
            ROUND(100.0 * AVG(CASE WHEN session_purchase_made THEN 1 ELSE 0 END), 1) AS purchase_rate_pct,
            ROUND(AVG(session_duration_minutes), 1) AS avg_duration_min
        FROM '{DATA_PATH}'
        {where_sql}
        GROUP BY browser
        ORDER BY sessions DESC
        """,
        params,
    )
    st.bar_chart(browser_rows, x="browser", y="sessions")
    st.table(browser_rows)

st.subheader("Sessions by Operating System")
os_rows = run_query(
    f"""
    SELECT
        os,
        COUNT(*) AS sessions,
        ROUND(AVG(session_pages_visited), 1) AS avg_pages_visited,
        ROUND(AVG(session_quality_score), 3) AS avg_quality_score
    FROM '{DATA_PATH}'
    {where_sql}
    GROUP BY os
    ORDER BY sessions DESC
    """,
    params,
)
st.bar_chart(os_rows, x="os", y="sessions")

st.divider()

# Recent Sessions Table
st.subheader("Session Records (Latest 100)")
recent_rows = run_query(
    f"""
    SELECT
        session_id,
        CAST(session_date AS VARCHAR) AS session_date,
        customer_id,
        store_id,
        device_type,
        browser,
        os,
        session_purchase_made,
        session_duration_minutes,
        session_pages_visited,
        ROUND(session_quality_score, 3) AS session_quality_score
    FROM '{DATA_PATH}'
    {where_sql}
    ORDER BY session_date DESC, session_id DESC
    LIMIT 100
    """,
    params,
)
st.dataframe(recent_rows, width="stretch", hide_index=True)
