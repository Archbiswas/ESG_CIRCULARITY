"""
Reports Tab Module
Handles reporting and analytics functionality
"""

import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from SERVICES.logging_service import logger
from config import is_current_user_admin


# =============================================================================
# SHARED UI HELPER FUNCTIONS
# =============================================================================

def _render_report_filters(
    show_division: bool = True,
    show_date_range: bool = False,
    show_hierarchy_model: bool = False,
    show_identifier: bool = False,
    key_prefix: str = "report",
    default_days: int = 90
) -> dict:
    """
    Render common filter section for reports.

    Args:
        show_division: Show division filter
        show_date_range: Show days back filter
        show_hierarchy_model: Show hierarchy model filter
        show_identifier: Show identifier input
        key_prefix: Prefix for widget keys to avoid conflicts
        default_days: Default days for date range filter

    Returns:
        Dictionary with selected filter values
    """
    filters = {}

    # Calculate number of columns needed
    num_cols = sum([show_division, show_date_range, show_hierarchy_model, show_identifier])
    if num_cols == 0:
        return filters

    cols = st.columns(num_cols)
    col_idx = 0

    if show_division:
        with cols[col_idx]:
            # Get divisions from reports service if available
            div_options = ["All"]
            if 'reports_service' in st.session_state:
                div_options = st.session_state.reports_service.get_available_divisions()
            filters['division'] = st.selectbox(
                "Division",
                div_options,
                key=f"{key_prefix}_division"
            )
            col_idx += 1

    if show_date_range:
        with cols[col_idx]:
            filters['days_back'] = st.number_input(
                "Days to look back",
                value=default_days,
                min_value=1,
                max_value=365,
                key=f"{key_prefix}_days"
            )
            col_idx += 1

    if show_hierarchy_model:
        with cols[col_idx]:
            filters['hierarchy_model'] = st.selectbox(
                "Hierarchy Model",
                ["All", "Product Line (GPID)", "Offering Tree (CID)"],
                key=f"{key_prefix}_hierarchy"
            )
            col_idx += 1

    if show_identifier:
        with cols[col_idx]:
            filters['identifier'] = st.text_input(
                "Identifier",
                placeholder="Enter identifier...",
                key=f"{key_prefix}_identifier"
            )
            col_idx += 1

    return filters


def _render_metrics_row(metrics: dict, columns: int = 4):
    """
    Render metrics in a row of columns.

    Args:
        metrics: Dictionary of {"Label": value} pairs
        columns: Number of columns to use
    """
    cols = st.columns(columns)
    metric_items = list(metrics.items())

    for idx, (label, value) in enumerate(metric_items):
        with cols[idx % columns]:
            # Format value based on type
            if isinstance(value, float):
                display_value = f"{value:.1f}"
            else:
                display_value = value
            st.metric(label, display_value)


def _render_data_table_with_export(
    df: pd.DataFrame,
    column_config: dict,
    export_filename: str,
    show_chart: bool = False,
    chart_columns: list = None,
    height: int = 400
):
    """
    Render data table with download button and optional chart.

    Args:
        df: DataFrame to display
        column_config: Column configuration for st.dataframe
        export_filename: Filename for CSV export
        show_chart: Whether to show a bar chart
        chart_columns: Columns to use for chart (x, y)
        height: Height of the dataframe
    """
    if df.empty:
        st.info("No data available for the selected filters.")
        return

    # Export button
    col1, col2 = st.columns([4, 1])
    with col2:
        csv_data = df.to_csv(index=False)
        st.download_button(
            label="📥 Export CSV",
            data=csv_data,
            file_name=export_filename,
            mime="text/csv",
            use_container_width=True
        )

    # Data table
    st.dataframe(
        df,
        column_config=column_config,
        use_container_width=True,
        hide_index=True,
        height=height
    )

    # Optional chart
    if show_chart and chart_columns and len(chart_columns) >= 2:
        st.markdown("---")
        chart_df = df[[chart_columns[0], chart_columns[1]]].set_index(chart_columns[0])
        st.bar_chart(chart_df)


def render_system_overview():
    """Render system-wide overview of assessment submissions and validations"""
    st.markdown("### 📈 System Overview")

    st.info("""
    **Overview of circularity assessment adoption across the organization.**

    This dashboard shows submission and validation progress by hierarchy level.
    """)

    # Add load button to prevent auto-loading 4 expensive queries
    if not st.button("📊 Load System Overview", key="load_system_overview", help="Click to load system-wide metrics and analytics"):
        st.info("👆 Click the button above to load the system overview report.")
        return

    try:
        # Get session for queries
        if 'change_log_service' not in st.session_state:
            st.warning("Change log service not initialized. Please navigate to Data Input tab first.")
            return

        change_service = st.session_state.change_log_service
        session = change_service.session

        with st.spinner("Loading system overview metrics..."):
            # === Overall System Metrics ===
            st.markdown("#### 📊 Overall Statistics")

            # Query for validated assessments - count approved assessment records
            # Use APPROVAL_STATUS = 'APPROVED' to count confirmed assessments
            validated_query = """
            SELECT
                COUNT(*) as total_validated_assessments,
                COUNT(DISTINCT CASE WHEN HIERARCHY_MODEL = 'Product Line (GPID)' THEN "GP ID" END) as total_assessed_gpids,
                COUNT(DISTINCT "Product Group") as total_product_groups
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
            WHERE APPROVAL_STATUS = 'APPROVED'
            """

            validated_df = session.sql(validated_query).to_pandas()

            # Query for pending submissions - count items with pending changes
            pending_query = """
            SELECT
                COUNT(DISTINCT IDENTIFIER) as total_pending_items,
                COUNT(*) as total_pending_changes
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
            WHERE IS_VALIDATED IS NULL
            """

            pending_df = session.sql(pending_query).to_pandas()

            # Display overall metrics
            col1, col2, col3, col4 = st.columns(4)

            with col1:
                validated_count = int(validated_df['TOTAL_VALIDATED_ASSESSMENTS'].iloc[0]) if not validated_df.empty else 0
                st.metric("✅ Validated Assessments", validated_count)

            with col2:
                pending_count = int(pending_df['TOTAL_PENDING_ITEMS'].iloc[0]) if not pending_df.empty else 0
                st.metric("⏳ Pending Submissions", pending_count)

            with col3:
                total_coverage = validated_count + pending_count
                st.metric("📋 Total Assessments", total_coverage)

            with col4:
                assessed_items = int(validated_df['TOTAL_ASSESSED_GPIDS'].iloc[0]) if not validated_df.empty else 0
                st.metric("🎯 Assessed Items (GPIDs)", assessed_items)

            st.markdown("---")

            # === Breakdown by Division (Assessments in Database) ===
            st.markdown("#### 🏢 Breakdown by Division (Assessments in Database)")
            st.caption("Validated and pending assessments stored in T_CIRCULARITY_ASSESSMENTS")

            division_breakdown_query = """
            WITH normalized_divisions AS (
                -- Normalize division names to 4-character codes
                -- All ABB divisions use 4-character codes (e.g., MODP, ELGM, PAPI)
                -- Some records may have full names like "MODP Drive Products" which need to be normalized to "MODP"
                -- IMPORTANT: Use COALESCE(TEMP_DIVISION, "Division") to include manual entries with unverified identifiers
                SELECT
                    "GP ID",
                    LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) as division_normalized,
                    APPROVAL_STATUS
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                WHERE COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
                  AND TRIM(COALESCE(TEMP_DIVISION, "Division")) != ''
            ),
            validated_divisions AS (
                SELECT
                    division_normalized,
                    COUNT(*) as validated_assessments,
                    COUNT(DISTINCT "GP ID") as validated_items
                FROM normalized_divisions
                WHERE APPROVAL_STATUS = 'APPROVED'
                GROUP BY division_normalized
            ),
            ass_base AS (
                -- OPTIMIZED: Scan assessment table ONCE instead of 14 times
                -- Pre-calculate division before unpivoting (same pattern as pending validation)
                SELECT
                    "GP ID",
                    "Product Group",
                    "Product Line 1 Code",
                    "Product Line 2 Code",
                    "Product Line 3 Code",
                    "CID",
                    CID_LEVEL_1,
                    CID_LEVEL_2,
                    CID_LEVEL_3,
                    CID_LEVEL_4,
                    CID_LEVEL_5,
                    CID_LEVEL_6,
                    CID_LEVEL_7,
                    CID_LEVEL_8,
                    LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) AS division_normalized
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                WHERE COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
                  AND TRIM(COALESCE(TEMP_DIVISION, "Division")) != ''
            ),
            ass_keys AS (
                -- Unpivot the PRE-SCANNED dataset (14 in-memory operations, not 14 table scans)
                -- GPID hierarchy (5 levels)
                SELECT 'Product Line (GPID)' AS HIERARCHY_MODEL, 'GP ID' AS HIERARCHY_LEVEL,
                       "GP ID" AS IDENTIFIER, division_normalized
                FROM ass_base WHERE "GP ID" IS NOT NULL
                UNION ALL
                SELECT 'Product Line (GPID)', 'Product Group',
                       "Product Group", division_normalized
                FROM ass_base WHERE "Product Group" IS NOT NULL
                UNION ALL
                SELECT 'Product Line (GPID)', 'Product Line 1',
                       "Product Line 1 Code", division_normalized
                FROM ass_base WHERE "Product Line 1 Code" IS NOT NULL
                UNION ALL
                SELECT 'Product Line (GPID)', 'Product Line 2',
                       "Product Line 2 Code", division_normalized
                FROM ass_base WHERE "Product Line 2 Code" IS NOT NULL
                UNION ALL
                SELECT 'Product Line (GPID)', 'Product Line 3',
                       "Product Line 3 Code", division_normalized
                FROM ass_base WHERE "Product Line 3 Code" IS NOT NULL
                UNION ALL
                -- CID hierarchy (9 rows: CID itself + 8 levels)
                SELECT 'Offering Tree (CID)', 'CID',
                       "CID", division_normalized
                FROM ass_base WHERE "CID" IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 1',
                       CID_LEVEL_1, division_normalized
                FROM ass_base WHERE CID_LEVEL_1 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 2',
                       CID_LEVEL_2, division_normalized
                FROM ass_base WHERE CID_LEVEL_2 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 3',
                       CID_LEVEL_3, division_normalized
                FROM ass_base WHERE CID_LEVEL_3 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 4',
                       CID_LEVEL_4, division_normalized
                FROM ass_base WHERE CID_LEVEL_4 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 5',
                       CID_LEVEL_5, division_normalized
                FROM ass_base WHERE CID_LEVEL_5 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 6',
                       CID_LEVEL_6, division_normalized
                FROM ass_base WHERE CID_LEVEL_6 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 7',
                       CID_LEVEL_7, division_normalized
                FROM ass_base WHERE CID_LEVEL_7 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 8',
                       CID_LEVEL_8, division_normalized
                FROM ass_base WHERE CID_LEVEL_8 IS NOT NULL
            ),
            pending_divisions AS (
                SELECT
                    ak.division_normalized,
                    COUNT(DISTINCT cl.IDENTIFIER) as pending_items
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
                INNER JOIN ass_keys ak
                    ON  cl.HIERARCHY_MODEL = ak.HIERARCHY_MODEL
                    AND cl.HIERARCHY_LEVEL = ak.HIERARCHY_LEVEL
                    AND cl.IDENTIFIER = ak.IDENTIFIER
                WHERE cl.IS_VALIDATED IS NULL
                  AND ak.division_normalized IS NOT NULL
                  AND TRIM(ak.division_normalized) != ''
                GROUP BY division_normalized
            )
            SELECT
                COALESCE(v.division_normalized, p.division_normalized) as division,
                COALESCE(v.validated_assessments, 0) as validated_assessments,
                COALESCE(v.validated_items, 0) as validated_items,
                COALESCE(p.pending_items, 0) as pending,
                COALESCE(v.validated_assessments, 0) + COALESCE(p.pending_items, 0) as total_assessments
            FROM validated_divisions v
            FULL OUTER JOIN pending_divisions p ON v.division_normalized = p.division_normalized
            WHERE COALESCE(v.division_normalized, p.division_normalized) IN (
                'DMPC', 'ELGM', 'ELIS', 'ELSC', 'ELSP', 'EMIC', 'IACO', 'IAMP', 'IASU', 'MODP',
                'MOLM', 'MONM', 'MOSD', 'PAPI', 'PGGA', 'PGHV', 'PGSC', 'RABA', 'RASC', 'ZCHV',
                'ZCMO', 'ZCRO', 'ELBA', 'ELGR', 'ELPC', 'ELSE', 'EMAB', 'EMOB', 'IAEN', 'IAPI',
                'IATU', 'MODR', 'MOMG', 'MOPT', 'MOSE', 'PASV', 'PGGB', 'PGJV', 'PGSU', 'RAMA',
                'ZCCO', 'ZCIA', 'ZCPG', 'ZCSP', 'ELDS', 'ELIP', 'ELSB', 'ELSO', 'EMHC', 'IABA',
                'IAMA', 'IASC', 'MOBA', 'MOIM', 'MONB', 'MOSC', 'MOTR', 'PGCO', 'PGGI', 'PGRE',
                'PGTR', 'RARO', 'ZCGS', 'ZCJV', 'ZCRE', 'ZCVA'
            )
            ORDER BY total_assessments DESC, validated_assessments DESC
            """

            division_df = session.sql(division_breakdown_query).to_pandas()
            
            if not division_df.empty:
                # Add percentage column
                total_all = division_df['TOTAL_ASSESSMENTS'].sum()
                division_df['COVERAGE_PCT'] = (division_df['TOTAL_ASSESSMENTS'] / total_all * 100).round(1)
            
                # Display as dataframe with custom column config
                column_config = {
                    'DIVISION': st.column_config.TextColumn('Division', width='medium'),
                    'VALIDATED_ASSESSMENTS': st.column_config.NumberColumn('✅ Validated', width='small'),
                    'VALIDATED_ITEMS': st.column_config.NumberColumn('🎯 Items (GPIDs)', width='small'),
                    'PENDING': st.column_config.NumberColumn('⏳ Pending', width='small'),
                    'TOTAL_ASSESSMENTS': st.column_config.NumberColumn('📋 Total', width='small'),
                    'COVERAGE_PCT': st.column_config.NumberColumn('% of Total', format="%.1f%%", width='small')
                }
            
                st.dataframe(
                    division_df,
                    column_config=column_config,
                    use_container_width=True,
                    hide_index=True
                )
            
                # Add a bar chart visualization
                st.markdown("##### 📊 Visual Breakdown")
                chart_data = division_df[['DIVISION', 'VALIDATED_ASSESSMENTS', 'PENDING']].set_index('DIVISION')
                st.bar_chart(chart_data)
            else:
                st.info("No data available yet")

            st.markdown("---")

            # === Breakdown by Division (Uploaded Files) ===
            st.markdown("#### 📂 Breakdown by Division (Uploaded Files in Stage)")
            st.caption("Files uploaded to stage but not yet processed into assessments")

            uploaded_files_query = """
            SELECT
                LEFT(TRIM(DIVISION), 4) as division_normalized,
                COUNT(*) as file_count,
                COUNT(DISTINCT UPLOADED_BY) as unique_uploaders
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
            WHERE DIVISION IS NOT NULL
              AND TRIM(DIVISION) != ''
              AND FILE_PATH IS NOT NULL
              AND LEFT(TRIM(DIVISION), 4) IN (
                  'DMPC', 'ELGM', 'ELIS', 'ELSC', 'ELSP', 'EMIC', 'IACO', 'IAMP', 'IASU', 'MODP',
                  'MOLM', 'MONM', 'MOSD', 'PAPI', 'PGGA', 'PGHV', 'PGSC', 'RABA', 'RASC', 'ZCHV',
                  'ZCMO', 'ZCRO', 'ELBA', 'ELGR', 'ELPC', 'ELSE', 'EMAB', 'EMOB', 'IAEN', 'IAPI',
                  'IATU', 'MODR', 'MOMG', 'MOPT', 'MOSE', 'PASV', 'PGGB', 'PGJV', 'PGSU', 'RAMA',
                  'ZCCO', 'ZCIA', 'ZCPG', 'ZCSP', 'ELDS', 'ELIP', 'ELSB', 'ELSO', 'EMHC', 'IABA',
                  'IAMA', 'IASC', 'MOBA', 'MOIM', 'MONB', 'MOSC', 'MOTR', 'PGCO', 'PGGI', 'PGRE',
                  'PGTR', 'RARO', 'ZCGS', 'ZCJV', 'ZCRE', 'ZCVA'
              )
            GROUP BY division_normalized
            ORDER BY file_count DESC
            """

            uploaded_df = session.sql(uploaded_files_query).to_pandas()

            if not uploaded_df.empty:
                # Add percentage column
                total_files = uploaded_df['FILE_COUNT'].sum()
                uploaded_df['FILE_PCT'] = (uploaded_df['FILE_COUNT'] / total_files * 100).round(1)

                # Display as dataframe
                col1, col2 = st.columns([2, 1])

                with col1:
                    column_config = {
                        'DIVISION_NORMALIZED': st.column_config.TextColumn('Division', width='medium'),
                        'FILE_COUNT': st.column_config.NumberColumn('📁 Files', width='small'),
                        'UNIQUE_UPLOADERS': st.column_config.NumberColumn('👥 Uploaders', width='small'),
                        'FILE_PCT': st.column_config.NumberColumn('% of Total', format="%.1f%%", width='small')
                    }

                    st.dataframe(
                        uploaded_df,
                        column_config=column_config,
                        use_container_width=True,
                        hide_index=True
                    )

                with col2:
                    # Bar chart
                    chart_data = uploaded_df.set_index('DIVISION_NORMALIZED')['FILE_COUNT']
                    st.bar_chart(chart_data)
            else:
                st.info("No uploaded files found in stage")

            st.markdown("---")

            # === Recent Activity Timeline ===
            st.markdown("#### 📈 Recent Activity (Last 30 Days)")
            
            activity_query = """
            SELECT
                DATE_TRUNC('day', CHANGE_TIMESTAMP) as date,
                COUNT(*) as submissions,
                COUNT(CASE WHEN IS_VALIDATED = TRUE THEN 1 END) as approved,
                COUNT(CASE WHEN IS_VALIDATED = FALSE THEN 1 END) as rejected
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
            WHERE CHANGE_TIMESTAMP >= DATEADD('day', -30, CURRENT_TIMESTAMP())
            GROUP BY DATE_TRUNC('day', CHANGE_TIMESTAMP)
            ORDER BY date
            """
            
            activity_df = session.sql(activity_query).to_pandas()
            
            if not activity_df.empty:
                # Convert to datetime for proper x-axis
                activity_df['DATE'] = pd.to_datetime(activity_df['DATE'])
            
                # Create line chart
                chart_data = activity_df.set_index('DATE')[['SUBMISSIONS', 'APPROVED', 'REJECTED']]
                st.line_chart(chart_data)
            
                # Summary stats
                col1, col2, col3 = st.columns(3)
                with col1:
                    total_submissions = int(activity_df['SUBMISSIONS'].sum())
                    st.metric("📝 Submissions (30d)", total_submissions)
                with col2:
                    total_approved = int(activity_df['APPROVED'].sum())
                    st.metric("✅ Approved (30d)", total_approved)
                with col3:
                    total_rejected = int(activity_df['REJECTED'].sum())
                    st.metric("❌ Rejected (30d)", total_rejected)
            else:
                st.info("No activity in the last 30 days")
            
    except Exception as e:
        st.error(f"Error loading system overview: {str(e)}")
        logger.error("System overview error", exception=e)


def render_manual_entries_report():
    """
    Render manual entries report
    Shows all assessments with unverified identifiers (IDENTIFIER_SOURCE = 'MANUAL_ENTRY')
    """
    st.markdown("### ✏️ Manual Entries Report")

    with st.expander("ℹ️ What does this report show?", expanded=False):
        st.markdown("""
        ### ✏️ Manual Entries (Unverified Identifiers)

        This report shows **all manually added assessments** with unverified identifiers:

        - ✏️ Shows identifiers not found in master data (IDENTIFIER_SOURCE = 'MANUAL_ENTRY')
        - ✏️ These are identifiers created when Excel upload finds items not in master data
        - ✏️ Filter by Division or Hierarchy Model
        - ✏️ View when added, by whom, and current status

        **Use this report to:**
        - Track all manually entered identifiers that need verification
        - Review which divisions have unverified entries
        - Identify entries that should be added to master data
        - Export for verification workflows

        💡 **Note:** These entries use TEMP_DIVISION for RLS filtering until verified.
        """)

    st.caption("📊 Data Source: PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS (IDENTIFIER_SOURCE = 'MANUAL_ENTRY')")

    # Get data service
    data_service = st.session_state.get('data_service')
    if not data_service:
        st.error("❌ Data service not available")
        return

    # Check if user is admin for debug output
    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    try:
        # Load filter options
        with st.spinner("Loading filter options..."):
            filter_query = """
            SELECT DISTINCT
                HIERARCHY_MODEL,
                LEFT(COALESCE(TEMP_DIVISION, "Division"), 4) as DIVISION_CODE
            FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
            WHERE IDENTIFIER_SOURCE = 'MANUAL_ENTRY'
              AND COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
            ORDER BY HIERARCHY_MODEL, DIVISION_CODE
            """

            if is_admin:
                st.write(f"🔧 [DEBUG MANUAL ENTRIES] Loading filter options")

            filter_df = data_service.session.sql(filter_query).to_pandas()

            if is_admin:
                st.write(f"🔧 [DEBUG MANUAL ENTRIES] Found {len(filter_df)} unique hierarchy/division combinations")

        if filter_df.empty:
            st.info("📋 No manual entries found")
            st.success("✅ All identifiers in the system are verified!")
            return

        # Filters section
        st.markdown("### 🔍 Filter Options")
        col1, col2 = st.columns(2)

        with col1:
            # Hierarchy model filter
            hierarchy_models = ["All"] + sorted(filter_df['HIERARCHY_MODEL'].dropna().unique().tolist())
            hierarchy_model = st.selectbox(
                "📐 Hierarchy Model",
                options=hierarchy_models,
                help="Filter by hierarchy model"
            )

        with col2:
            # Division filter
            division_options = ["All Divisions"] + sorted(filter_df['DIVISION_CODE'].dropna().unique().tolist())
            selected_division = st.selectbox(
                "🏢 Filter by Division",
                options=division_options,
                help="Filter by division (4-letter code)"
            )

        # Build query with filters
        where_clauses = ["IDENTIFIER_SOURCE = 'MANUAL_ENTRY'"]
        params = []

        if hierarchy_model != "All":
            where_clauses.append("HIERARCHY_MODEL = ?")
            params.append(hierarchy_model)

        if selected_division != "All Divisions":
            where_clauses.append("LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = ?")
            params.append(selected_division)

        where_clause = " AND ".join(where_clauses)

        # Get manual entries
        with st.spinner("Loading manual entries..."):
            if is_admin:
                st.write(f"🔧 [DEBUG MANUAL ENTRIES] Building query with filters:")
                st.write(f"  - Hierarchy Model: {hierarchy_model}")
                st.write(f"  - Division: {selected_division}")
                st.write(f"  - WHERE clause: {where_clause}")

            manual_entries_query = f"""
            SELECT
                HIERARCHY_MODEL,
                CASE
                    WHEN HIERARCHY_MODEL = 'Product Line (GPID)' AND "GP ID" IS NOT NULL THEN "GP ID"
                    WHEN HIERARCHY_MODEL = 'Product Line (GPID)' AND "Product Line 3 Code" IS NOT NULL THEN "Product Line 3 Code"
                    WHEN HIERARCHY_MODEL = 'Product Line (GPID)' AND "Product Line 2 Code" IS NOT NULL THEN "Product Line 2 Code"
                    WHEN HIERARCHY_MODEL = 'Product Line (GPID)' AND "Product Line 1 Code" IS NOT NULL THEN "Product Line 1 Code"
                    WHEN HIERARCHY_MODEL = 'Product Line (GPID)' AND "Product Group" IS NOT NULL THEN "Product Group"
                    WHEN HIERARCHY_MODEL = 'Offering Tree (CID)' THEN CID
                    ELSE 'Unknown'
                END as IDENTIFIER,
                IDENTIFIER_LEVEL as HIERARCHY_LEVEL,
                LEFT(COALESCE(TEMP_DIVISION, "Division"), 4) as DIVISION,
                COALESCE(TEMP_DIVISION, "Division") as DIVISION_FULL,
                TEMP_BUSINESS_AREA as BUSINESS_AREA,
                "ASSESSMENT_STATUS",
                "ASSESSED_BY",
                "ASSESSMENT_DATE",
                IDENTIFIER_SOURCE,
                FLAG_REVIEW_NEEDED,
                "KPIs_fulfilled" as KPIS_FULFILLED,
                "KPI_Ratio" as KPI_RATIO,
                ROUND("KPI_Ratio" * 100, 1) as CIRCULARITY_SCORE
            FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
            WHERE {where_clause}
            ORDER BY "ASSESSMENT_DATE" DESC, IDENTIFIER
            """

            if params:
                manual_entries_df = data_service.session.sql(manual_entries_query, params).to_pandas()
            else:
                manual_entries_df = data_service.session.sql(manual_entries_query).to_pandas()

            if is_admin:
                st.write(f"🔧 [DEBUG MANUAL ENTRIES] Query returned {len(manual_entries_df)} manual entries")

        if manual_entries_df.empty:
            filter_text = f" for {selected_division}" if selected_division != "All Divisions" else ""
            st.info(f"📋 No manual entries found{filter_text}")
            return

        # Display metrics
        st.markdown("---")
        st.markdown("### 📈 Summary Metrics")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            total_entries = len(manual_entries_df)
            st.metric(
                "✏️ Manual Entries",
                total_entries,
                help="Total number of manually added identifiers"
            )

        with col2:
            unique_identifiers = manual_entries_df['IDENTIFIER'].nunique()
            st.metric(
                "🏭 Unique Identifiers",
                unique_identifiers,
                help="Unique identifiers manually entered"
            )

        with col3:
            divisions_covered = manual_entries_df['DIVISION'].nunique()
            st.metric(
                "🏢 Divisions",
                divisions_covered,
                help="Number of divisions with manual entries"
            )

        with col4:
            # Count entries needing review
            needs_review = manual_entries_df['FLAG_REVIEW_NEEDED'].sum() if 'FLAG_REVIEW_NEEDED' in manual_entries_df.columns else 0
            st.metric(
                "⚠️ Needs Review",
                int(needs_review),
                help="Entries flagged for review"
            )

        st.markdown("---")

        # Breakdown by Division
        st.markdown("### 🏢 Breakdown by Division")

        division_summary = manual_entries_df.groupby('DIVISION').agg({
            'IDENTIFIER': 'count'
        }).reset_index()
        division_summary.columns = ['Division', 'Entry Count']
        division_summary = division_summary.sort_values('Entry Count', ascending=False)

        col1, col2 = st.columns([1, 2])
        with col1:
            st.dataframe(
                division_summary,
                column_config={
                    'Division': st.column_config.TextColumn('Division', width="medium"),
                    'Entry Count': st.column_config.NumberColumn('Entries', width="small")
                },
                use_container_width=True,
                hide_index=True
            )
        with col2:
            # Bar chart
            st.bar_chart(division_summary.set_index('Division')['Entry Count'])

        st.markdown("---")

        # Detailed list
        st.markdown("### 📋 Detailed Manual Entries List")
        st.caption(f"Showing {len(manual_entries_df)} manual entry(ies)")

        # Configure columns for detailed view
        column_config = {
            'IDENTIFIER': st.column_config.TextColumn('Identifier', width="large"),
            'HIERARCHY_MODEL': st.column_config.TextColumn('Hierarchy', width="medium"),
            'HIERARCHY_LEVEL': st.column_config.TextColumn('Level', width="small"),
            'DIVISION': st.column_config.TextColumn('Division', width="small"),
            'BUSINESS_AREA': st.column_config.TextColumn('BA', width="small"),
            'ASSESSMENT_STATUS': st.column_config.TextColumn('Status', width="small"),
            'ASSESSED_BY': st.column_config.TextColumn('Added By', width="medium"),
            'ASSESSMENT_DATE': st.column_config.DatetimeColumn('Added Date', format="DD/MM/YYYY", width="medium"),
            'CIRCULARITY_SCORE': st.column_config.NumberColumn('Score (%)', width="small", format="%.1f"),
            'KPIS_FULFILLED': st.column_config.NumberColumn('KPIs', width="small"),
            'FLAG_REVIEW_NEEDED': st.column_config.CheckboxColumn('Review?', width="small")
        }

        # Build display columns list
        display_columns = [
            'IDENTIFIER', 'HIERARCHY_MODEL', 'HIERARCHY_LEVEL', 'DIVISION',
            'BUSINESS_AREA', 'ASSESSMENT_STATUS', 'ASSESSED_BY', 'ASSESSMENT_DATE',
            'CIRCULARITY_SCORE', 'KPIS_FULFILLED', 'FLAG_REVIEW_NEEDED'
        ]

        # Display detailed list
        st.dataframe(
            manual_entries_df[display_columns],
            column_config=column_config,
            use_container_width=True,
            hide_index=True
        )

        # Export option
        st.markdown("---")
        if st.button("📥 Export to CSV", help="Download this report as a CSV file"):
            csv = manual_entries_df.to_csv(index=False)
            st.download_button(
                label="Download CSV",
                data=csv,
                file_name=f"manual_entries_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv"
            )

    except Exception as e:
        st.error(f"❌ Error loading manual entries: {str(e)}")
        logger.error("Error in manual entries report", exception=e)


def render_validation_verification_report():
    """Render validation verification report showing if approved changes were applied"""
    st.markdown("### ✅ Validation Verification Report")
    st.markdown("Check if your validated changes were successfully applied to assessments")

    if 'change_log_service' not in st.session_state:
        st.error("Change log service not available")
        return

    change_service = st.session_state.change_log_service

    # Days back filter
    days_back = st.number_input("Days to look back", value=7, min_value=1, max_value=90, key="validation_verification_days")

    # Check if days_back changed - clear data if so
    if 'validation_verification_days_back' not in st.session_state:
        st.session_state.validation_verification_days_back = days_back
    elif st.session_state.validation_verification_days_back != days_back:
        st.session_state.validation_verification_days_back = days_back
        # Clear cached data when days_back changes
        if 'validation_verification_data' in st.session_state:
            del st.session_state.validation_verification_data

    # Load button
    if st.button("🔍 Load Validation Verification Report", type="primary"):
        with st.spinner("Loading validation verification data..."):
            df = change_service.get_validation_verification_report(days_back=days_back)

            if df is None or df.empty:
                st.info("No validated changes found in the selected time period")
                st.session_state.validation_verification_data = None
                return
            else:
                # Store in session state
                st.session_state.validation_verification_data = df

    # Display report if data is loaded
    if 'validation_verification_data' in st.session_state and st.session_state.validation_verification_data is not None:
        df = st.session_state.validation_verification_data.copy()

        st.success(f"Found {len(df)} validated identifier(s) in the last {days_back} days")

        # Show summary statistics (on full dataset before filtering)
        col1, col2, col3 = st.columns(3)

        with col1:
            all_applied = len(df[df['STATUS'] == '✅ All Applied'])
            st.metric("✅ All Applied", all_applied)

        with col2:
            partially_applied = len(df[df['STATUS'] == '⚠️ Partially Applied'])
            st.metric("⚠️ Partially Applied", partially_applied)

        with col3:
            none_applied = len(df[df['STATUS'] == '❌ None Applied'])
            st.metric("❌ None Applied", none_applied)

        st.markdown("---")

        # Filter by status
        status_filter = st.multiselect(
            "Filter by Status",
            options=['✅ All Applied', '⚠️ Partially Applied', '❌ None Applied'],
            default=['⚠️ Partially Applied', '❌ None Applied'],
            key="validation_verification_status_filter"
        )

        # Apply filter
        if status_filter:
            df_filtered = df[df['STATUS'].isin(status_filter)]
        else:
            df_filtered = df

        # Display main report
        st.dataframe(
            df_filtered[[
                'IDENTIFIER',
                'HIERARCHY_LEVEL',
                'VALIDATION_USER_EMAIL',
                'CHANGE_VALIDATION_TIMESTAMP',
                'TOTAL_CHANGES',
                'APPLIED_CHANGES',
                'NOT_APPLIED_CHANGES',
                'STATUS'
            ]],
            use_container_width=True,
            hide_index=True
        )

        # Detailed view for specific identifier
        st.markdown("---")
        st.markdown("### 🔍 Detailed Verification")

        identifier_options = df_filtered['IDENTIFIER'].tolist()

        if identifier_options:
            selected_identifier_display = st.selectbox(
                "Select identifier to view details",
                options=identifier_options,
                key="validation_verification_identifier_select"
            )

            if selected_identifier_display:
                # Find the full row for this identifier
                selected_row = df_filtered[df_filtered['IDENTIFIER'] == selected_identifier_display].iloc[0]

                if st.button(f"📋 Load Details for {selected_identifier_display}", key="load_identifier_details"):
                    with st.spinner("Loading detailed verification..."):
                        details = change_service.get_validation_verification_details(
                            identifier=selected_row['IDENTIFIER'],
                            hierarchy_model=selected_row['HIERARCHY_MODEL'],
                            hierarchy_level=selected_row['HIERARCHY_LEVEL']
                        )

                        if details:
                            st.session_state.validation_verification_details = details
                            st.session_state.validation_verification_selected_row = selected_row

                # Display details if loaded
                if 'validation_verification_details' in st.session_state and st.session_state.validation_verification_details is not None:
                    details = st.session_state.validation_verification_details
                    selected_row = st.session_state.validation_verification_selected_row

                    st.write(f"**Identifier:** {selected_row['IDENTIFIER']}")
                    st.write(f"**Hierarchy:** {selected_row['HIERARCHY_MODEL']} / {selected_row['HIERARCHY_LEVEL']}")
                    st.write(f"**Validator:** {selected_row['VALIDATION_USER_EMAIL']}")
                    st.write(f"**Validated:** {selected_row['CHANGE_VALIDATION_TIMESTAMP']}")

                    # Status summary
                    col1, col2 = st.columns(2)
                    with col1:
                        st.metric("Applied Changes", details['applied_count'])
                    with col2:
                        st.metric("Not Applied Changes", details['not_applied_count'])

                    # Assessment table verification
                    if details['assessment_exists']:
                        st.success("✅ Record(s) found in assessment table")
                        if not details['assessment_df'].empty:
                            st.write(f"**Records updated:** {len(details['assessment_df'])}")
                            st.write(f"**Approval Status:** {details['assessment_df'].iloc[0]['APPROVAL_STATUS']}")
                            st.write(f"**Modification Type:** {details['assessment_df'].iloc[0]['MODIFICATION_TYPE']}")
                            st.write(f"**Last Modified:** {details['assessment_df'].iloc[0]['LAST_MODIFIED']}")
                    else:
                        st.error("❌ Record NOT found in assessment table")
                        st.warning("Changes may not have been applied. Contact system administrator.")

                    # Field-level details
                    st.markdown("---")
                    st.markdown("**Field-Level Details:**")

                    changes_df = details['changes_df'].copy()
                    changes_df['APPLIED_TO_MAIN'] = changes_df['APPLIED_TO_MAIN'].map({
                        True: '✅ Yes',
                        False: '⚠️ No'
                    })

                    st.dataframe(
                        changes_df[[
                            'FIELD_UPDATED',
                            'NEW_VALUE',
                            'APPLIED_TO_MAIN',
                            'CHANGE_VALIDATION_TIMESTAMP'
                        ]],
                        use_container_width=True,
                        hide_index=True
                    )


def render_reports_tab():
    """Main reports tab renderer"""
    st.header("📊 Reports & Analytics")

    # Build report options based on user role
    # CONSOLIDATED: Reduced from 17 to 10 reports for better usability
    is_admin = is_current_user_admin()
    is_validator = st.session_state.get('is_validator', False)

    # Core reports - available to all users
    report_options = [
        "📋 My Dashboard",              # NEW: Combines submissions + coverage
        "🏢 Division Overview",         # All assessments including skeleton records
        "📊 Actual Assessments",        # Only assessments actually done (no skeleton records)
        "⏳ Open Assessments",           # Shows pending validation items by hierarchy level
        "✅ Confirmed Assessments",      # Shows confirmed assessments with hierarchy level breakdown
        "📂 Uploaded Files",            # Renamed from "Uploaded Assessments"
        "🔄 Aggregated Report",         # Renamed from "Aggregated Assessment Report"
        "📝 Parent-Level Assessments",  # Direct assessments at PL1/PL2/PL3/CID levels
        "🔍 Assessment Lookup",         # Search/browse all assessments
        "📋 Direct Assessments",        # All direct assessments per division (no inherited)
    ]

    # Validator reports (1 consolidated) - validators and admins only
    if is_validator or is_admin:
        report_options.append("⏳ Validation Queue")  # NEW: Combines workload + rejections

    # Admin/Auditor reports (2 consolidated) - admins only
    if is_admin:
        report_options.extend([
            "📅 Audit Trail",           # NEW: Combines timeline + superseded values
            "📊 Assessment Completeness",
        ])

    selected_report = st.pills(
        "Select Report Type",
        report_options,
        selection_mode="single",
        default="📋 My Dashboard",
        key="reports_pill_selector"
    )

    # Update session state when selection changes
    if selected_report:
        st.session_state.active_report = selected_report

    st.markdown("---")

    # Render the selected report
    if selected_report == "📋 My Dashboard":
        render_my_dashboard()
    elif selected_report == "🏢 Division Overview":
        render_division_overview()
    elif selected_report == "📊 Actual Assessments":
        render_actual_assessments_overview()
    elif selected_report == "⏳ Open Assessments":
        render_open_assessments_summary()
    elif selected_report == "✅ Confirmed Assessments":
        render_confirmed_assessments_summary()
    elif selected_report == "📂 Uploaded Files":
        render_uploaded_assessments()
    elif selected_report == "🔄 Aggregated Report":
        render_aggregated_assessment_report()
    elif selected_report == "📝 Parent-Level Assessments":
        render_parent_level_assessments()
    elif selected_report == "🔍 Assessment Lookup":
        render_assessment_lookup()
    elif selected_report == "📋 Direct Assessments":
        render_direct_assessments()
    elif selected_report == "⏳ Validation Queue":
        render_validation_queue()
    elif selected_report == "📅 Audit Trail":
        render_audit_trail()
    elif selected_report == "📊 Assessment Completeness":
        render_assessment_completeness()


def render_parent_level_assessments():
    """Render Parent-Level Assessments report - shows direct assessments at specific hierarchy levels"""
    st.markdown("### 📝 Parent-Level Assessments")
    st.markdown("""
    View **direct assessments** entered at parent levels (Product Line 1/2/3, Product Group, or CID levels).
    Unlike aggregated reports which show averages of children, this shows the actual values entered at each level.
    """)

    # Filters
    col1, col2, col3 = st.columns(3)

    with col1:
        hierarchy_model = st.selectbox(
            "Hierarchy Model",
            ["Product Line (GPID)", "Offering Tree (CID)"],
            key="parent_assess_hierarchy"
        )

    with col2:
        # Level options depend on hierarchy model
        if hierarchy_model == "Product Line (GPID)":
            level_options = ["Product Line 3", "Product Line 2", "Product Line 1", "Product Group"]
        else:
            level_options = ["CID Level 8", "CID Level 7", "CID Level 6", "CID Level 5",
                           "CID Level 4", "CID Level 3", "CID Level 2", "CID Level 1"]

        selected_level = st.selectbox(
            "Assessment Level",
            level_options,
            key="parent_assess_level"
        )

    with col3:
        # Get divisions
        div_options = ["All"]
        if 'reports_service' in st.session_state:
            div_options = st.session_state.reports_service.get_available_divisions()
        selected_division = st.selectbox(
            "Division",
            div_options,
            key="parent_assess_division"
        )

    # Additional filter option
    exclude_skeleton = st.checkbox(
        "Exclude skeleton records",
        value=True,
        help="Hide system-created placeholder records (USR_DEVOPS, SYSTEM_CID_IMPORT). These have no actual assessment data.",
        key="parent_assess_exclude_skeleton"
    )

    # Load data button
    if st.button("🔍 Load Assessments", key="load_parent_assessments"):
        with st.spinner("Loading parent-level assessments..."):
            data = get_parent_level_assessments(hierarchy_model, selected_level, selected_division, exclude_skeleton)
            st.session_state.parent_level_data = data

    # Display data if loaded
    if 'parent_level_data' in st.session_state and st.session_state.parent_level_data is not None:
        data = st.session_state.parent_level_data

        if data.empty:
            st.info(f"No direct assessments found at {selected_level} level")
        else:
            # Snowflake returns uppercase column names - normalize
            data.columns = [c.upper() for c in data.columns]

            # Summary metrics
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                st.metric("Total Records", len(data))
            with col2:
                if 'KPI_RATIO' in data.columns:
                    assessed_count = len(data[data['KPI_RATIO'].notna()])
                    st.metric("With KPI Score", assessed_count)
                else:
                    st.metric("With KPI Score", 0)
            with col3:
                if 'KPI_RATIO' in data.columns and data['KPI_RATIO'].notna().any():
                    avg_score = data['KPI_RATIO'].mean() * 100
                    st.metric("Avg KPI Score", f"{avg_score:.1f}%")
                else:
                    st.metric("Avg KPI Score", "N/A")
            with col4:
                if 'KPIS_FULFILLED' in data.columns and data['KPIS_FULFILLED'].notna().any():
                    avg_kpis = data['KPIS_FULFILLED'].mean()
                    st.metric("Avg KPIs Fulfilled", f"{avg_kpis:.1f}")
                else:
                    st.metric("Avg KPIs Fulfilled", "N/A")

            st.markdown("---")

            # Display columns to show (all uppercase)
            display_cols = ['IDENTIFIER', 'DIVISION', 'CHILD_COUNT']

            # Add KPI columns
            kpi_cols = ['KPI_RATIO', 'KPIS_FULFILLED',
                       'KPI1_DESIGN', 'KPI2_SOURCING', 'KPI3_WASTETOLANDFILL',
                       'KPI4_PACKAGINGANDLOGISTICS', 'KPI5_EFFICIENCY', 'KPI6_LIFETIME',
                       'KPI7_TAKEBACK', 'KPI8_RECYCLING']
            display_cols.extend([c for c in kpi_cols if c in data.columns])

            # Add metadata columns
            meta_cols = ['ASSESSMENT_DATE', 'ASSESSED_BY', 'LAST_MODIFIED']
            display_cols.extend([c for c in meta_cols if c in data.columns])

            # Filter to existing columns
            display_cols = [c for c in display_cols if c in data.columns]

            # Display table
            st.dataframe(
                data[display_cols],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "IDENTIFIER": st.column_config.TextColumn("Identifier", width="medium"),
                    "DIVISION": st.column_config.TextColumn("Division", width="small"),
                    "CHILD_COUNT": st.column_config.NumberColumn("GP IDs", format="%d", help="Number of GP IDs with this parent assessment"),
                    "KPI_RATIO": st.column_config.NumberColumn("KPI Score", format="%.2f"),
                    "KPIS_FULFILLED": st.column_config.NumberColumn("KPIs Met", format="%d"),
                    "ASSESSMENT_DATE": st.column_config.DateColumn("Assessed Date"),
                    "ASSESSED_BY": st.column_config.TextColumn("Assessed By", width="medium"),
                    "LAST_MODIFIED": st.column_config.DatetimeColumn("Last Modified"),
                }
            )

            # Download button
            st.markdown("---")
            csv_data = data[display_cols].to_csv(index=False)
            st.download_button(
                label="📥 Download CSV",
                data=csv_data,
                file_name=f"parent_level_assessments_{selected_level.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="download_parent_assessments"
            )


def render_assessment_lookup():
    """Render Assessment Lookup report - search/browse all assessments"""
    st.markdown("### 🔍 Assessment Lookup")
    st.markdown("Search and browse all assessments. Enter an identifier or filter by division/hierarchy.")

    # Filters
    col1, col2, col3 = st.columns(3)

    with col1:
        search_identifier = st.text_input(
            "Search Identifier",
            placeholder="e.g., 9AAF401968 or 322131",
            help="Enter full or partial identifier to search",
            key="lookup_identifier"
        )

    with col2:
        hierarchy_model = st.selectbox(
            "Hierarchy Model",
            ["All", "Product Line (GPID)", "Offering Tree (CID)"],
            key="lookup_hierarchy"
        )

    with col3:
        # Get divisions
        div_options = ["All"]
        if 'reports_service' in st.session_state:
            div_options = st.session_state.reports_service.get_available_divisions()
        selected_division = st.selectbox(
            "Division",
            div_options,
            key="lookup_division"
        )

    # Additional options row
    col_opt1, col_opt2 = st.columns([1, 3])

    with col_opt1:
        max_records = st.selectbox(
            "Max Records",
            [500, 1000, 2000],
            index=0,
            help="Limit the number of records returned for performance",
            key="lookup_max_records"
        )

    with col_opt2:
        exclude_skeleton = st.checkbox(
            "Exclude skeleton records",
            value=True,
            help="Hide system-created placeholder records (USR_DEVOPS, SYSTEM_CID_IMPORT). These have no actual assessment data.",
            key="lookup_exclude_skeleton"
        )

    # Load data button
    if st.button("🔍 Search", key="search_assessments"):
        with st.spinner("Searching assessments..."):
            data = get_assessment_lookup_data(search_identifier, hierarchy_model, selected_division, exclude_skeleton, max_records)
            st.session_state.lookup_data = data

    # Display data if loaded
    if 'lookup_data' in st.session_state and st.session_state.lookup_data is not None:
        data = st.session_state.lookup_data

        if data.empty:
            st.info("No assessments found matching your criteria")
        else:
            # Normalize column names to uppercase
            data.columns = [c.upper() for c in data.columns]

            # Warning if limit reached
            if len(data) >= max_records:
                st.warning(f"Showing {max_records} records (limit reached). There may be more matching records. Increase 'Max Records' or add filters to narrow results.")

            # Summary metrics
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                st.metric("Total Records", len(data))
            with col2:
                if 'KPI_RATIO' in data.columns:
                    assessed_count = len(data[data['KPI_RATIO'].notna()])
                    st.metric("With KPI Score", assessed_count)
                else:
                    st.metric("With KPI Score", 0)
            with col3:
                if 'KPI_RATIO' in data.columns and data['KPI_RATIO'].notna().any():
                    avg_score = data['KPI_RATIO'].mean() * 100
                    st.metric("Avg KPI Score", f"{avg_score:.1f}%")
                else:
                    st.metric("Avg KPI Score", "N/A")
            with col4:
                if 'KPIS_FULFILLED' in data.columns and data['KPIS_FULFILLED'].notna().any():
                    avg_kpis = data['KPIS_FULFILLED'].mean()
                    st.metric("Avg KPIs Fulfilled", f"{avg_kpis:.1f}")
                else:
                    st.metric("Avg KPIs Fulfilled", "N/A")

            st.markdown("---")

            # Display columns (all uppercase)
            display_cols = ['IDENTIFIER', 'DIVISION', 'IDENTIFIER_LEVEL']

            # Add KPI columns
            kpi_cols = ['KPI_RATIO', 'KPIS_FULFILLED',
                       'KPI1_DESIGN', 'KPI2_SOURCING', 'KPI3_WASTETOLANDFILL',
                       'KPI4_PACKAGINGANDLOGISTICS', 'KPI5_EFFICIENCY', 'KPI6_LIFETIME',
                       'KPI7_TAKEBACK', 'KPI8_RECYCLING']
            display_cols.extend([c for c in kpi_cols if c in data.columns])

            # Add metadata columns
            meta_cols = ['ASSESSMENT_DATE', 'ASSESSED_BY', 'LAST_MODIFIED']
            display_cols.extend([c for c in meta_cols if c in data.columns])

            # Filter to existing columns
            display_cols = [c for c in display_cols if c in data.columns]

            # Display table
            st.dataframe(
                data[display_cols],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "IDENTIFIER": st.column_config.TextColumn("Identifier", width="medium"),
                    "DIVISION": st.column_config.TextColumn("Division", width="small"),
                    "IDENTIFIER_LEVEL": st.column_config.TextColumn("Level", width="small"),
                    "KPI_RATIO": st.column_config.NumberColumn("KPI Score", format="%.2f"),
                    "KPIS_FULFILLED": st.column_config.NumberColumn("KPIs Met", format="%d"),
                    "ASSESSMENT_DATE": st.column_config.DateColumn("Assessed Date"),
                    "ASSESSED_BY": st.column_config.TextColumn("Assessed By", width="medium"),
                    "LAST_MODIFIED": st.column_config.DatetimeColumn("Last Modified"),
                }
            )

            # Download button
            st.markdown("---")
            csv_data = data[display_cols].to_csv(index=False)
            st.download_button(
                label="📥 Download CSV",
                data=csv_data,
                file_name=f"assessment_lookup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv",
                key="download_lookup"
            )


def get_assessment_lookup_data(identifier: str, hierarchy_model: str, division: str, exclude_skeleton: bool = True, max_records: int = 500) -> pd.DataFrame:
    """Get assessments matching search criteria"""
    try:
        # Build query
        query = """
        SELECT
            COALESCE(CID, "GP ID") as IDENTIFIER,
            LEFT(
                CASE
                    WHEN COALESCE(TEMP_DIVISION, "Division") LIKE 'IA%'
                    THEN 'PA' || SUBSTRING(COALESCE(TEMP_DIVISION, "Division"), 3)
                    ELSE COALESCE(TEMP_DIVISION, "Division")
                END,
                4
            ) as DIVISION,
            IDENTIFIER_LEVEL,
            "KPI_Ratio",
            "KPIs_fulfilled",
            "KPI1_Design",
            "KPI2_Sourcing",
            "KPI3_Wastetolandfill",
            "KPI4_PackagingandLogistics",
            "KPI5_Efficiency",
            "KPI6_Lifetime",
            "KPI7_Takeback",
            "KPI8_Recycling",
            ASSESSMENT_DATE,
            ASSESSED_BY,
            LAST_MODIFIED
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        WHERE 1=1
        """

        # Exclude skeleton records (system-created placeholder records)
        if exclude_skeleton:
            query += " AND ASSESSED_BY NOT LIKE 'USR_DEVOPS%' AND ASSESSED_BY NOT LIKE 'SYSTEM_%'"

        # Add filters
        if identifier and identifier.strip():
            # Search by identifier (partial match) - search across all identifier columns
            search_term = identifier.strip()
            query += f""" AND (
                CID LIKE '%{search_term}%'
                OR "GP ID" LIKE '%{search_term}%'
                OR "Product Line 3 Code" LIKE '%{search_term}%'
                OR "Product Line 2 Code" LIKE '%{search_term}%'
                OR "Product Line 1 Code" LIKE '%{search_term}%'
                OR "Product Group" LIKE '%{search_term}%'
            )"""

        if hierarchy_model != "All":
            query += f" AND HIERARCHY_MODEL = '{hierarchy_model}'"

        if division != "All":
            # Apply same transformation as display: first 4 chars, IA->PA unification
            query += f""" AND LEFT(
                CASE
                    WHEN COALESCE(TEMP_DIVISION, "Division") LIKE 'IA%'
                    THEN 'PA' || SUBSTRING(COALESCE(TEMP_DIVISION, "Division"), 3)
                    ELSE COALESCE(TEMP_DIVISION, "Division")
                END,
                4
            ) = '{division}'"""

        # Limit results for performance
        query += f" ORDER BY LAST_MODIFIED DESC NULLS LAST LIMIT {max_records}"

        result = st.session_state.data_service.session.sql(query).to_pandas()
        return result

    except Exception as e:
        logger.error("Failed to get assessment lookup data", exception=e)
        st.error(f"Error loading data: {str(e)}")
        return pd.DataFrame()


def render_direct_assessments():
    """Render Direct Assessments report - shows all assessments grouped by the level they were entered at"""
    st.markdown("### 📋 Direct Assessments Overview")
    st.markdown("""
    View all assessments grouped by the **level they were originally entered at**.
    Each row represents one assessment action - the "GP IDs" column shows how many products are covered.
    """)

    # Filters
    col1, col2, col3 = st.columns(3)

    with col1:
        # Get divisions
        div_options = ["All"]
        if 'reports_service' in st.session_state:
            div_options = st.session_state.reports_service.get_available_divisions()
        selected_division = st.selectbox(
            "Division",
            div_options,
            key="direct_assess_division"
        )

    with col2:
        hierarchy_model = st.selectbox(
            "Hierarchy Model",
            ["All", "Product Line (GPID)", "Offering Tree (CID)"],
            key="direct_assess_hierarchy"
        )

    with col3:
        max_records = st.selectbox(
            "Max Records",
            [500, 1000, 2000],
            index=0,
            help="Limit the number of records returned for performance",
            key="direct_assess_max_records"
        )

    # Additional filter option
    exclude_skeleton = st.checkbox(
        "Exclude skeleton records",
        value=True,
        help="Hide system-created placeholder records (USR_DEVOPS, SYSTEM_CID_IMPORT). These have no actual assessment data.",
        key="direct_assess_exclude_skeleton"
    )

    # Load data button
    if st.button("🔍 Load Direct Assessments", key="load_direct_assessments"):
        with st.spinner("Loading direct assessments..."):
            data = get_direct_assessments(selected_division, hierarchy_model, exclude_skeleton, max_records)
            st.session_state.direct_assess_data = data

    # Display data if loaded
    if 'direct_assess_data' in st.session_state and st.session_state.direct_assess_data is not None:
        data = st.session_state.direct_assess_data

        if data.empty:
            st.info("No direct assessments found matching the criteria")
        else:
            # Snowflake returns uppercase column names - normalize
            data.columns = [c.upper() for c in data.columns]

            # Summary metrics
            col1, col2, col3, col4 = st.columns(4)
            with col1:
                st.metric("Total Records", len(data))
            with col2:
                if 'IDENTIFIER_LEVEL' in data.columns:
                    unique_levels = data['IDENTIFIER_LEVEL'].nunique()
                    st.metric("Unique Levels", unique_levels)
                else:
                    st.metric("Unique Levels", 0)
            with col3:
                if 'KPI_RATIO' in data.columns and data['KPI_RATIO'].notna().any():
                    avg_score = data['KPI_RATIO'].mean() * 100
                    st.metric("Avg KPI Score", f"{avg_score:.1f}%")
                else:
                    st.metric("Avg KPI Score", "N/A")
            with col4:
                if 'KPIS_FULFILLED' in data.columns and data['KPIS_FULFILLED'].notna().any():
                    avg_kpis = data['KPIS_FULFILLED'].mean()
                    st.metric("Avg KPIs Fulfilled", f"{avg_kpis:.1f}")
                else:
                    st.metric("Avg KPIs Fulfilled", "N/A")

            st.markdown("---")

            # Show max records warning if applicable
            max_records_val = st.session_state.get('direct_assess_max_records', 500)
            if len(data) >= max_records_val:
                st.warning(f"Showing {max_records_val} records (limit reached). Increase 'Max Records' or apply filters to see more specific results.")

            # Display columns to show (all uppercase)
            display_cols = ['IDENTIFIER', 'IDENTIFIER_LEVEL', 'DIVISION', 'CHILD_COUNT']

            # Add KPI columns
            kpi_cols = ['KPI_RATIO', 'KPIS_FULFILLED',
                       'KPI1_DESIGN', 'KPI2_SOURCING', 'KPI3_WASTETOLANDFILL',
                       'KPI4_PACKAGINGANDLOGISTICS', 'KPI5_EFFICIENCY', 'KPI6_LIFETIME',
                       'KPI7_TAKEBACK', 'KPI8_RECYCLING']
            display_cols.extend([c for c in kpi_cols if c in data.columns])

            # Add metadata columns
            meta_cols = ['ASSESSMENT_DATE', 'ASSESSED_BY', 'LAST_MODIFIED']
            display_cols.extend([c for c in meta_cols if c in data.columns])

            # Filter to existing columns
            display_cols = [c for c in display_cols if c in data.columns]

            # Display table
            st.dataframe(
                data[display_cols],
                use_container_width=True,
                hide_index=True,
                column_config={
                    "IDENTIFIER": st.column_config.TextColumn("Identifier", width="medium"),
                    "IDENTIFIER_LEVEL": st.column_config.TextColumn("Level", width="small"),
                    "DIVISION": st.column_config.TextColumn("Division", width="small"),
                    "CHILD_COUNT": st.column_config.NumberColumn("GP IDs", format="%d", help="Number of GP IDs/CIDs covered by this assessment"),
                    "KPI_RATIO": st.column_config.NumberColumn("KPI Score", format="%.2f"),
                    "KPIS_FULFILLED": st.column_config.NumberColumn("KPIs Met", format="%d"),
                    "ASSESSMENT_DATE": st.column_config.DateColumn("Assessed Date"),
                    "ASSESSED_BY": st.column_config.TextColumn("Assessed By", width="medium"),
                    "LAST_MODIFIED": st.column_config.DatetimeColumn("Last Modified"),
                }
            )

            # Download button
            st.markdown("---")
            csv_data = data[display_cols].to_csv(index=False)
            st.download_button(
                label="📥 Download CSV",
                data=csv_data,
                file_name=f"direct_assessments_{datetime.now().strftime('%Y%m%d')}.csv",
                mime="text/csv",
                key="download_direct_assessments"
            )


def get_direct_assessments(division: str, hierarchy_model: str, exclude_skeleton: bool = True, max_records: int = 500) -> pd.DataFrame:
    """Get all assessments where work was actually done, grouped by the level they were entered at.

    Uses IDENTIFIER_LEVEL to determine where the assessment was originally done,
    then deduplicates to show one entry per assessed identifier.
    """
    try:
        # Build query - group by the identifier at the level where assessment was done
        # IDENTIFIER_LEVEL tells us where the assessment was entered (e.g., 'Product Line 2')
        # We extract the correct identifier code based on that level
        query = """
        SELECT
            CASE IDENTIFIER_LEVEL
                WHEN 'GP ID' THEN "GP ID"
                WHEN 'Product Line 3' THEN "Product Line 3 Code"
                WHEN 'Product Line 2' THEN "Product Line 2 Code"
                WHEN 'Product Line 1' THEN "Product Line 1 Code"
                WHEN 'Product Group' THEN "Product Group"
                WHEN 'CID' THEN CID
                WHEN 'CID Level 1' THEN CID
                WHEN 'CID Level 2' THEN CID
                WHEN 'CID Level 3' THEN CID
                WHEN 'CID Level 4' THEN CID
                WHEN 'CID Level 5' THEN CID
                WHEN 'CID Level 6' THEN CID
                WHEN 'CID Level 7' THEN CID
                WHEN 'CID Level 8' THEN CID
                ELSE COALESCE(CID, "GP ID")
            END as IDENTIFIER,
            IDENTIFIER_LEVEL,
            ANY_VALUE(LEFT(
                CASE
                    WHEN COALESCE(TEMP_DIVISION, "Division") LIKE 'IA%'
                    THEN 'PA' || SUBSTRING(COALESCE(TEMP_DIVISION, "Division"), 3)
                    ELSE COALESCE(TEMP_DIVISION, "Division")
                END,
                4
            )) as DIVISION,
            ANY_VALUE("KPI_Ratio") as "KPI_Ratio",
            ANY_VALUE("KPIs_fulfilled") as "KPIs_fulfilled",
            ANY_VALUE("KPI1_Design") as "KPI1_Design",
            ANY_VALUE("KPI2_Sourcing") as "KPI2_Sourcing",
            ANY_VALUE("KPI3_Wastetolandfill") as "KPI3_Wastetolandfill",
            ANY_VALUE("KPI4_PackagingandLogistics") as "KPI4_PackagingandLogistics",
            ANY_VALUE("KPI5_Efficiency") as "KPI5_Efficiency",
            ANY_VALUE("KPI6_Lifetime") as "KPI6_Lifetime",
            ANY_VALUE("KPI7_Takeback") as "KPI7_Takeback",
            ANY_VALUE("KPI8_Recycling") as "KPI8_Recycling",
            ANY_VALUE(ASSESSMENT_DATE) as ASSESSMENT_DATE,
            ANY_VALUE(ASSESSED_BY) as ASSESSED_BY,
            MAX(LAST_MODIFIED) as LAST_MODIFIED,
            COUNT(*) as CHILD_COUNT
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        WHERE IDENTIFIER_LEVEL IS NOT NULL
        """

        # Exclude skeleton records (system-created placeholder records)
        if exclude_skeleton:
            query += " AND ASSESSED_BY NOT LIKE 'USR_DEVOPS%' AND ASSESSED_BY NOT LIKE 'SYSTEM_%'"

        if division != "All":
            # Apply same transformation as display: first 4 chars, IA->PA unification
            query += f""" AND LEFT(
                CASE
                    WHEN COALESCE(TEMP_DIVISION, "Division") LIKE 'IA%'
                    THEN 'PA' || SUBSTRING(COALESCE(TEMP_DIVISION, "Division"), 3)
                    ELSE COALESCE(TEMP_DIVISION, "Division")
                END,
                4
            ) = '{division}'"""

        if hierarchy_model != "All":
            query += f" AND HIERARCHY_MODEL = '{hierarchy_model}'"

        # Group by the identifier at its level to deduplicate
        query += """
        GROUP BY
            CASE IDENTIFIER_LEVEL
                WHEN 'GP ID' THEN "GP ID"
                WHEN 'Product Line 3' THEN "Product Line 3 Code"
                WHEN 'Product Line 2' THEN "Product Line 2 Code"
                WHEN 'Product Line 1' THEN "Product Line 1 Code"
                WHEN 'Product Group' THEN "Product Group"
                WHEN 'CID' THEN CID
                WHEN 'CID Level 1' THEN CID
                WHEN 'CID Level 2' THEN CID
                WHEN 'CID Level 3' THEN CID
                WHEN 'CID Level 4' THEN CID
                WHEN 'CID Level 5' THEN CID
                WHEN 'CID Level 6' THEN CID
                WHEN 'CID Level 7' THEN CID
                WHEN 'CID Level 8' THEN CID
                ELSE COALESCE(CID, "GP ID")
            END,
            IDENTIFIER_LEVEL
        """

        # Order and limit
        query += f" ORDER BY LAST_MODIFIED DESC NULLS LAST LIMIT {max_records}"

        result = st.session_state.data_service.session.sql(query).to_pandas()
        return result

    except Exception as e:
        logger.error("Failed to get direct assessments", exception=e)
        st.error(f"Error loading data: {str(e)}")
        return pd.DataFrame()


def get_parent_level_assessments(hierarchy_model: str, level: str, division: str, exclude_skeleton: bool = True) -> pd.DataFrame:
    """Get direct assessments at a specific hierarchy level (deduplicated by identifier)"""
    try:
        # Determine identifier column based on hierarchy and level
        if hierarchy_model == "Product Line (GPID)":
            level_to_column = {
                "Product Line 3": '"Product Line 3 Code"',
                "Product Line 2": '"Product Line 2 Code"',
                "Product Line 1": '"Product Line 1 Code"',
                "Product Group": '"Product Group"'
            }
            id_column = level_to_column.get(level, '"Product Line 3 Code"')
        else:
            # For CID, always use CID column
            id_column = 'CID'

        # Build query - use GROUP BY to deduplicate (parent assessment propagates to all children)
        # Use MAX/ANY_VALUE to get one representative value per identifier
        # Division: first 4 letters, unify IA->PA if starts with IA
        query = f"""
        SELECT
            {id_column} as IDENTIFIER,
            ANY_VALUE(
                LEFT(
                    CASE
                        WHEN COALESCE(TEMP_DIVISION, "Division") LIKE 'IA%'
                        THEN 'PA' || SUBSTRING(COALESCE(TEMP_DIVISION, "Division"), 3)
                        ELSE COALESCE(TEMP_DIVISION, "Division")
                    END,
                    4
                )
            ) as DIVISION,
            ANY_VALUE("KPI_Ratio") as KPI_Ratio,
            ANY_VALUE("KPIs_fulfilled") as KPIs_fulfilled,
            ANY_VALUE("KPI1_Design") as KPI1_Design,
            ANY_VALUE("KPI2_Sourcing") as KPI2_Sourcing,
            ANY_VALUE("KPI3_Wastetolandfill") as KPI3_Wastetolandfill,
            ANY_VALUE("KPI4_PackagingandLogistics") as KPI4_PackagingandLogistics,
            ANY_VALUE("KPI5_Efficiency") as KPI5_Efficiency,
            ANY_VALUE("KPI6_Lifetime") as KPI6_Lifetime,
            ANY_VALUE("KPI7_Takeback") as KPI7_Takeback,
            ANY_VALUE("KPI8_Recycling") as KPI8_Recycling,
            ANY_VALUE(ASSESSMENT_DATE) as ASSESSMENT_DATE,
            ANY_VALUE(ASSESSED_BY) as ASSESSED_BY,
            MAX(LAST_MODIFIED) as LAST_MODIFIED,
            COUNT(*) as CHILD_COUNT
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        WHERE HIERARCHY_MODEL = '{hierarchy_model}'
          AND IDENTIFIER_LEVEL = '{level}'
          AND {id_column} IS NOT NULL
        """

        # Exclude skeleton records (system-created placeholder records)
        if exclude_skeleton:
            query += " AND ASSESSED_BY NOT LIKE 'USR_DEVOPS%' AND ASSESSED_BY NOT LIKE 'SYSTEM_%'"

        if division != "All":
            # Apply same transformation as display: first 4 chars, IA->PA unification
            query += f""" AND LEFT(
                CASE
                    WHEN COALESCE(TEMP_DIVISION, "Division") LIKE 'IA%'
                    THEN 'PA' || SUBSTRING(COALESCE(TEMP_DIVISION, "Division"), 3)
                    ELSE COALESCE(TEMP_DIVISION, "Division")
                END,
                4
            ) = '{division}'"""

        query += f" GROUP BY {id_column}"
        query += " ORDER BY LAST_MODIFIED DESC NULLS LAST"

        result = st.session_state.data_service.session.sql(query).to_pandas()
        return result

    except Exception as e:
        logger.error("Failed to get parent-level assessments", exception=e)
        st.error(f"Error loading data: {str(e)}")
        return pd.DataFrame()


def render_summary_report():
    """Render summary report section"""
    st.markdown("### 📄 Summary Report")
    
    identifier = st.session_state.current_identifier
    hierarchy_level = st.session_state.current_hierarchy
    
    if not identifier:
        st.warning("⚠️ Please select an identifier in the sidebar first")
        return
    
    st.info(f"Generating report for {hierarchy_level}: {identifier}")
    
    if st.button("Generate Summary"):
        generate_summary_report(identifier, hierarchy_level)


def generate_summary_report(identifier, hierarchy_level):
    """Generate a summary report"""
    with st.spinner("Generating report..."):
        # Get data
        data = st.session_state.data_service.get_data(identifier, hierarchy_level)
        
        if data.empty:
            st.warning("No data available")
            return
        
        # Display summary metrics
        display_summary_metrics(data)
        
        # Create downloadable report
        create_downloadable_report(data, identifier, hierarchy_level)


def display_summary_metrics(data):
    """Display summary metrics from data"""
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.metric("Records", len(data))
    
    with col2:
        kpis = data.get('KPIs_fulfilled', [0])[0]
        st.metric("KPIs Met", f"{kpis}/8")
    
    with col3:
        from config import ASSESSMENT_FIELD_NAMES
        recyclability = data.get(ASSESSMENT_FIELD_NAMES['recyclability_rate'], [0])[0]

        # Handle different types of recyclability values
        if pd.isna(recyclability) or recyclability is None:
            recyclability_display = "N/A"
        elif isinstance(recyclability, str):
            # Already formatted as string (e.g., "94%" or "N/A")
            recyclability_display = recyclability
        else:
            # Numeric value - format with 1 decimal
            try:
                recyclability_display = f"{float(recyclability):.1f}%"
            except (ValueError, TypeError):
                recyclability_display = str(recyclability)

        st.metric("Recyclability", recyclability_display)
    
    with col4:
        status = data.get('ASSESSMENT_STATUS', ['Not Assessed'])[0]
        st.metric("Status", status)


def create_downloadable_report(data, identifier, hierarchy_level):
    """Create a downloadable Excel report"""
    import utils
    utils.create_download_button(
        data,
        f"report_{identifier}_{hierarchy_level}_{datetime.now().strftime('%Y%m%d')}.xlsx"
    )


def render_uploaded_assessments():
    """Render uploaded assessment files viewer with download capability"""
    st.markdown("### 📂 Uploaded Assessment Files")

    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    # Show helpful message before loading
    if 'uploaded_files_loaded' not in st.session_state or not st.session_state.uploaded_files_loaded:
        st.info("👆 Select your filters below, then click **'📥 Load Files'** to see uploaded assessment files.")

    # Filters section
    st.markdown("### 🔍 Filter Options")

    try:
        # Display filters in columns
        col1, col2, col3, col4 = st.columns([2, 3, 2, 2])

        with col1:
            days_back = st.number_input("Days to look back", value=30, min_value=1, max_value=365)

        with col2:
            # Division filter - normalize to 4-letter code (LEFT 4 chars)
            # Handles both "MOTR" and "MOTR Solutions Line Motors V2" formats
            div_options = ["All"]
            div_diagnostic_info = None

            try:
                # Query with better whitespace and case handling
                div_query = """
                SELECT DISTINCT
                    LEFT(TRIM(UPPER(DIVISION)), 4) as DIVISION_CODE,
                    COUNT(*) as FILE_COUNT
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
                WHERE DIVISION IS NOT NULL
                  AND TRIM(DIVISION) != ''
                  AND FILE_PATH IS NOT NULL
                  AND (FILE_PATH LIKE '%.xlsx' OR FILE_PATH LIKE '%.xlsm')
                GROUP BY LEFT(TRIM(UPPER(DIVISION)), 4)
                ORDER BY DIVISION_CODE
                """
                div_df = st.session_state.data_service.session.sql(div_query).to_pandas()

                if not div_df.empty:
                    div_options.extend(div_df['DIVISION_CODE'].tolist())
                    div_diagnostic_info = div_df  # Store for diagnostics

                # Add "Unknown" option if any files without division exist
                unknown_count_query = """
                SELECT COUNT(*) as UNKNOWN_COUNT
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
                WHERE (DIVISION IS NULL OR TRIM(DIVISION) = '')
                  AND FILE_PATH IS NOT NULL
                  AND (FILE_PATH LIKE '%.xlsx' OR FILE_PATH LIKE '%.xlsm')
                """
                unknown_df = st.session_state.data_service.session.sql(unknown_count_query).to_pandas()
                if not unknown_df.empty and unknown_df.iloc[0]['UNKNOWN_COUNT'] > 0:
                    div_options.append("Unknown")
                else:
                    # Check if audit table has any data at all
                    check_query = """
                    SELECT COUNT(*) as TOTAL_AUDIT_RECORDS,
                           COUNT(DIVISION) as RECORDS_WITH_DIVISION,
                           COUNT(CASE WHEN TRIM(DIVISION) != '' THEN 1 END) as NON_EMPTY_DIVISION
                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
                    WHERE FILE_PATH IS NOT NULL
                    """
                    check_df = st.session_state.data_service.session.sql(check_query).to_pandas()
                    if not check_df.empty and is_current_user_admin():
                        st.warning(f"⚠️ Audit table diagnostic: {check_df.iloc[0]['TOTAL_AUDIT_RECORDS']} total records, "
                                 f"{check_df.iloc[0]['RECORDS_WITH_DIVISION']} with division, "
                                 f"{check_df.iloc[0]['NON_EMPTY_DIVISION']} non-empty")

            except Exception as e:
                if is_current_user_admin():
                    st.error(f"Division filter query failed: {str(e)}")

            selected_div = st.selectbox("Division", div_options, index=0)

            # Admin-only diagnostic expander (basic info before loading)
            if is_current_user_admin() and div_diagnostic_info is not None and not div_diagnostic_info.empty:
                with st.expander("🔍 Division Filter Diagnostics (Admin Only)", expanded=False):
                    st.markdown("**Division codes found in audit table:**")
                    st.dataframe(div_diagnostic_info, use_container_width=True)
                    st.markdown(f"**Total distinct divisions:** {len(div_diagnostic_info)}")

        with col3:
            sort_order = st.selectbox("Sort by date", ["Newest First", "Oldest First"], index=0)

        with col4:
            # Initialize page size in session state if not set
            if 'uploaded_files_page_size' not in st.session_state:
                st.session_state.uploaded_files_page_size = 10

            page_size = st.selectbox(
                "Items per page",
                options=[10, 25, 50, 100],
                index=[10, 25, 50, 100].index(st.session_state.uploaded_files_page_size),
                key="initial_page_size_selector"
            )
            # Update page size if changed
            if page_size != st.session_state.uploaded_files_page_size:
                st.session_state.uploaded_files_page_size = page_size
                # Reset to page 1 if page size changes
                if 'uploaded_files_page' in st.session_state:
                    st.session_state.uploaded_files_page = 1

        # Load Files and Refresh buttons (following validation tab pattern)
        st.markdown("---")
        col1, col2 = st.columns([1, 4])
        with col1:
            load_button = st.button(
                "📥 Load Files",
                type="primary",
                use_container_width=True,
                help="Load files from stage. Manual loading prevents performance issues with large file lists."
            )
        with col2:
            refresh_button = st.button("🔄 Refresh Data", key="refresh_files", help="Clear cache and reload")

        # Initialize files_loaded flag
        if 'uploaded_files_loaded' not in st.session_state:
            st.session_state.uploaded_files_loaded = False

        # Clear cache on refresh
        current_user = st.session_state.get('username', '')
        files_cache_key = f"uploaded_files_{current_user}_{selected_div}_{days_back}"

        if refresh_button:
            # Clear session state caches
            keys_to_clear = [k for k in st.session_state.keys() if k.startswith('uploaded_files_')]
            for key in keys_to_clear:
                del st.session_state[key]
            st.session_state.uploaded_files_loaded = False

            # Reset pagination to page 1
            if 'uploaded_files_page' in st.session_state:
                st.session_state.uploaded_files_page = 1

            st.success("✅ Cache cleared - data refreshed!")
            st.rerun()

        # Load files only when button is clicked or already loaded
        files_df = pd.DataFrame()

        if load_button or st.session_state.uploaded_files_loaded:
            st.session_state.uploaded_files_loaded = True

            # Reset pagination when loading new files
            if load_button:
                st.session_state.uploaded_files_page = 1

            # Check cache first
            cache_timestamp_key = f"{files_cache_key}_timestamp"
            import time
            current_time = time.time()

            if (files_cache_key in st.session_state and
                cache_timestamp_key in st.session_state and
                (current_time - st.session_state[cache_timestamp_key]) < 300):  # 5 minute cache
                # Use cached data
                files_df = st.session_state[files_cache_key]
                if is_admin:
                    st.info(f"📦 Using cached data (age: {int(current_time - st.session_state[cache_timestamp_key])}s)")
            else:
                # Load fresh data with timing
                start_time = time.time()
                with st.spinner("🔄 Loading files from Snowflake stage..."):
                    files_df = get_stage_files()
                load_time = time.time() - start_time

                # Cache the results
                st.session_state[files_cache_key] = files_df
                st.session_state[cache_timestamp_key] = current_time

                # Show load performance and file summary
                st.markdown("---")
                col1, col2 = st.columns([1, 1])
                with col1:
                    st.metric("Files Loaded", len(files_df), help=f"Loaded in {load_time:.2f}s")
                with col2:
                    if 'DIVISION' in files_df.columns:
                        unique_divs = files_df['DIVISION'].dropna().nunique()
                        st.metric("Divisions", unique_divs)
                st.markdown("---")

        # Only process files if they've been loaded
        if files_df.empty and st.session_state.uploaded_files_loaded:
            st.info("No files found matching your filters.")
            return

        if not st.session_state.uploaded_files_loaded:
            st.info("Click '📥 Load Files' to view uploaded assessment files.")
            return

        # Always use List view
        view_mode = "List"

        # Find the timestamp column
        timestamp_col = None
        for col in files_df.columns:
            if col.lower() in ['last_modified', '"last_modified"', 'modified', 'timestamp']:
                timestamp_col = col
                break

        # Apply filters
        filtered = files_df.copy()

        # Filter by date
        if timestamp_col:
            try:
                cutoff_date = datetime.now() - timedelta(days=days_back)
                filtered[timestamp_col] = pd.to_datetime(filtered[timestamp_col])
                filtered = filtered[filtered[timestamp_col] >= cutoff_date]
            except Exception as e:
                st.warning(f"Could not filter by date: {str(e)}")

        # Filter by Division (normalize to 4-letter code for comparison)
        if selected_div != "All" and 'DIVISION' in filtered.columns:
            if selected_div == "Unknown":
                # Show only files with "Unknown" division
                filtered = filtered[filtered['DIVISION'] == 'Unknown']
            else:
                # Normalize both sides: TRIM + UPPERCASE + first 4 characters
                # Handle NaN/NULL values, whitespace, and case differences
                def normalize_div_for_comparison(div):
                    if pd.isna(div) or div is None or div == 'Unknown':
                        return ""
                    div_str = str(div).strip().upper()
                    return div_str[:4] if len(div_str) >= 4 else div_str

                filtered['_NORMALIZED_DIV'] = filtered['DIVISION'].apply(normalize_div_for_comparison)
                filtered = filtered[filtered['_NORMALIZED_DIV'] == selected_div]
                filtered = filtered.drop(columns=['_NORMALIZED_DIV'], errors='ignore')

        # Add validation status column
        if not filtered.empty:
            filtered = add_validation_status(filtered)

        # Sort by last modified based on user selection
        if timestamp_col and not filtered.empty:
            ascending_order = (sort_order == "Oldest First")
            filtered = filtered.sort_values(by=timestamp_col, ascending=ascending_order)

        # Show total files count (no pagination - show all files)
        total_files = len(filtered)

        if not filtered.empty:
            st.markdown("---")
            st.markdown(f"*Showing {total_files} file(s)*")
            st.markdown("---")

        # Display based on view mode
        if view_mode == "Grid":
            render_files_grid(filtered, timestamp_col)
        else:
            render_files_list(filtered, timestamp_col)

    except Exception as e:
        st.error(f"Error reading stage: {str(e)}")


def format_file_size(size_bytes):
    """Format file size in human-readable format"""
    try:
        size_bytes = float(size_bytes)
        if size_bytes < 1024:
            return f"{size_bytes:.0f} B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        else:
            return f"{size_bytes / (1024 * 1024):.2f} MB"
    except:
        return "Unknown"


def format_file_date(date_obj):
    """Format file date in readable format"""
    try:
        if pd.isna(date_obj):
            return "Unknown"
        if isinstance(date_obj, str):
            date_obj = pd.to_datetime(date_obj)

        now = datetime.now()

        # Make both timezone-naive for comparison
        if date_obj.tzinfo is not None:
            date_obj = date_obj.replace(tzinfo=None)
        if now.tzinfo is not None:
            now = now.replace(tzinfo=None)

        diff = now - date_obj

        # Handle negative differences (future dates due to timezone issues)
        if diff.days < 0 or diff.total_seconds() < 0:
            return f"Today at {date_obj.strftime('%H:%M')}"
        elif diff.days == 0:
            return f"Today at {date_obj.strftime('%H:%M')}"
        elif diff.days == 1:
            return f"Yesterday at {date_obj.strftime('%H:%M')}"
        elif diff.days < 7:
            return f"{diff.days} days ago"
        else:
            return date_obj.strftime('%Y-%m-%d %H:%M')
    except:
        return str(date_obj)


def get_file_icon(filename):
    """Get appropriate icon based on file type"""
    if '.xlsx' in filename.lower() or '.xlsm' in filename.lower():
        return "📊"
    elif '.csv' in filename.lower():
        return "📄"
    else:
        return "📁"


def extract_filename(full_path):
    """Extract filename from full stage path"""
    # Stage paths look like: CIRCULARITY_STAGE/filename.xlsx
    if '/' in full_path:
        return full_path.split('/')[-1]
    return full_path




def render_files_grid(files_df, timestamp_col):
    """Render files in Windows Explorer-like grid view"""
    if files_df.empty:
        st.info("No files match the filter criteria")
        return

    # Find column names
    name_col = None
    size_col = None
    for col in files_df.columns:
        if col.lower() in ['name', '"name"', 'filename', 'file_name']:
            name_col = col
        if col.lower() in ['size', '"size"', 'file_size']:
            size_col = col

    if name_col is None:
        st.error("Could not find filename column")
        return

    # Display file count
    st.caption(f"**{len(files_df)}** file(s) found")

    # Create grid layout (3 columns)
    num_cols = 3
    for idx in range(0, len(files_df), num_cols):
        cols = st.columns(num_cols)

        for col_idx, col in enumerate(cols):
            row_idx = idx + col_idx
            if row_idx >= len(files_df):
                break

            row = files_df.iloc[row_idx]
            filename_full = str(row[name_col])
            filename = extract_filename(filename_full)

            with col:
                # File card container
                with st.container():
                    st.markdown(
                        f"""
                        <div style="
                            border: 1px solid #ddd;
                            border-radius: 8px;
                            padding: 16px;
                            margin-bottom: 16px;
                            background-color: #f9f9f9;
                            min-height: 180px;
                        ">
                            <div style="text-align: center; font-size: 48px; margin-bottom: 8px;">
                                {get_file_icon(filename)}
                            </div>
                            <div style="
                                font-size: 13px;
                                font-weight: 500;
                                text-align: center;
                                word-wrap: break-word;
                                margin-bottom: 8px;
                                line-height: 1.3;
                            ">
                                {filename}
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True
                    )

                    # File details below the card
                    if size_col:
                        st.caption(f"📦 {format_file_size(row[size_col])}")
                    if timestamp_col:
                        st.caption(f"🕒 {format_file_date(row[timestamp_col])}")
                    if 'BUSINESS_AREA' in files_df.columns and pd.notna(row.get('BUSINESS_AREA')):
                        st.caption(f"🏢 BA: {row['BUSINESS_AREA']}")
                    if 'DIVISION' in files_df.columns and pd.notna(row.get('DIVISION')):
                        st.caption(f"📍 Div: {row['DIVISION']}")
                    if 'UPLOADED_BY' in files_df.columns and pd.notna(row.get('UPLOADED_BY')):
                        st.caption(f"👤 {row['UPLOADED_BY']}")
                    if 'VALIDATION_STATUS' in files_df.columns:
                        status = str(row['VALIDATION_STATUS'])
                        status_icon = "✅" if "approved" in status.lower() else "⏳" if "pending" in status.lower() else "📋"
                        st.caption(f"{status_icon} {status}")


def delete_stage_file(file_path, filename):
    """Delete audit record for a file (marks file as deleted)

    Note: Cannot physically remove files from stage in Streamlit context
    (REMOVE command not supported in stored procedures).
    This deletes the audit record, effectively hiding the file from the UI.
    """
    import streamlit as st
    from config import is_current_user_admin

    if not is_current_user_admin():
        st.error("Only admins can delete files")
        return False

    try:
        session = st.session_state.data_service.session

        # Extract stage path from full path
        # file_path looks like: @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE/path/to/file.xlsx
        if file_path and '@' in file_path:
            # Already has @ prefix - use as is
            stage_path = file_path
        else:
            # Construct full stage path
            stage_path = f"@PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE/{filename}"

        # Delete audit record
        # NOTE: This doesn't physically remove the file from stage due to
        # Streamlit/stored procedure limitations. The file remains in stage
        # but won't appear in the UI since there's no audit record.
        delete_audit_query = """
        DELETE FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
        WHERE FILE_PATH = ?
        """
        session.sql(delete_audit_query, [stage_path]).collect()

        return True

    except Exception as e:
        st.error(f"Error deleting file: {str(e)}")
        return False


def check_identifier_has_assessments(filename):
    """Check if any assessments exist for identifiers in this file"""
    import streamlit as st

    try:
        # Extract identifier from filename (simplified - actual parsing may vary)
        # Filenames often contain identifier like: "20251105_114828_1b_Single GP ID ABB7PAA001436R11 50Percentage.xlsm"
        # Try to extract the identifier
        parts = filename.split('_')
        potential_identifiers = []

        # Look for patterns like GP ID, Product Group codes, etc.
        for i, part in enumerate(parts):
            if len(part) >= 8 and part[:3].isalpha():  # Potential identifier
                potential_identifiers.append(part)

        if not potential_identifiers:
            return 0, []

        # Query assessments table for these identifiers
        session = st.session_state.data_service.session
        identifiers_str = "', '".join(potential_identifiers)

        query = f"""
        SELECT COUNT(*) as count
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        WHERE "GP ID" IN ('{identifiers_str}')
           OR "Product Group" IN ('{identifiers_str}')
           OR "Product Line 1 Code" IN ('{identifiers_str}')
           OR "Product Line 2 Code" IN ('{identifiers_str}')
           OR "Product Line 3 Code" IN ('{identifiers_str}')
        """

        result = session.sql(query).to_pandas()
        count = result['COUNT'].iloc[0] if not result.empty else 0

        return count, potential_identifiers

    except Exception as e:
        # If check fails, return 0 (safe assumption)
        return 0, []


def render_files_list(files_df, timestamp_col):
    """Render files in traditional list view with delete buttons and multi-select"""
    import streamlit as st
    from config import is_current_user_admin

    if files_df.empty:
        st.info("No files match the filter criteria")
        return

    # Find column names
    name_col = None
    size_col = None
    for col in files_df.columns:
        if col.lower() in ['name', '"name"', 'filename', 'file_name']:
            name_col = col
        if col.lower() in ['size', '"size"', 'file_size']:
            size_col = col

    if name_col is None:
        st.error("Could not find filename column")
        return

    is_admin = is_current_user_admin()

    # Initialize session state for selected files
    if 'selected_files_for_deletion' not in st.session_state:
        st.session_state.selected_files_for_deletion = set()

    # Display file count
    st.caption(f"**{len(files_df)}** file(s) found")

    # Render header row
    if is_admin:
        col_select, col_file, col_size, col_modified, col_status, col_delete = st.columns([0.5, 2.5, 1, 1.5, 1.5, 1])
        with col_select:
            st.markdown("**☑️**")
    else:
        col_file, col_size, col_modified, col_status = st.columns([3, 1, 1.5, 1.5])

    with col_file:
        st.markdown("**📁 File**")
    with col_size:
        st.markdown("**📦 Size**")
    with col_modified:
        st.markdown("**🕒 Modified**")
    with col_status:
        st.markdown("**Status**")
    if is_admin:
        with col_delete:
            st.markdown("**🗑️ Delete**")

    st.markdown("---")

    # Render each file as a row
    for idx, row in files_df.iterrows():
        filename = extract_filename(row[name_col])
        file_path = row.get('FILE_PATH', row[name_col])

        if is_admin:
            col_select, col_file, col_size, col_modified, col_status, col_delete = st.columns([0.5, 2.5, 1, 1.5, 1.5, 1])
        else:
            col_file, col_size, col_modified, col_status = st.columns([3, 1, 1.5, 1.5])

        # Checkbox column (admin only)
        if is_admin:
            with col_select:
                checkbox_key = f"select_{idx}_{filename[:20]}"
                is_selected = (file_path, filename) in st.session_state.selected_files_for_deletion

                checkbox_value = st.checkbox("", value=is_selected, key=checkbox_key, label_visibility="collapsed")

                # Update selection state immediately (no rerun needed)
                if checkbox_value and not is_selected:
                    st.session_state.selected_files_for_deletion.add((file_path, filename))
                elif not checkbox_value and is_selected:
                    st.session_state.selected_files_for_deletion.discard((file_path, filename))

        with col_file:
            icon = get_file_icon(filename)
            st.write(f"{icon} {filename}")

        with col_size:
            if size_col:
                st.write(format_file_size(row[size_col]))

        with col_modified:
            if timestamp_col:
                st.write(format_file_date(row[timestamp_col]))

        with col_status:
            if 'VALIDATION_STATUS' in row:
                st.write(row['VALIDATION_STATUS'])

        if is_admin:
            with col_delete:
                # Use unique key for each delete button
                delete_key = f"delete_{idx}_{filename[:20]}"

                if st.button("🗑️", key=delete_key, help="Delete this file"):
                    # Show confirmation dialog
                    confirm_key = f"confirm_delete_{idx}"

                    if confirm_key not in st.session_state:
                        st.session_state[confirm_key] = True

        # Check if confirmation dialog should be shown
        confirm_key = f"confirm_delete_{idx}"
        if is_admin and confirm_key in st.session_state and st.session_state[confirm_key]:
            with st.expander(f"⚠️ Confirm deletion of {filename}", expanded=True):
                # Check for existing assessments
                assessment_count, identifiers = check_identifier_has_assessments(filename)

                if assessment_count > 0:
                    st.warning(f"""
                    **Warning:** Found {assessment_count} assessment record(s) that may be related to this file.

                    Potential identifiers detected: {', '.join(identifiers)}

                    **This deletion will:**
                    - ✅ Delete the audit record (file will be hidden from UI)
                    - ⚠️ **File remains in stage** (Snowflake limitation - cannot remove files from Streamlit apps)
                    - ❌ **NOT delete assessment data** (use Admin > Delete Assessments for that)

                    The file will no longer appear in this list but remains in the stage storage.
                    Assessment records will remain in the database.
                    """)
                else:
                    st.info("""
                    No assessment records found for identifiers in this filename.

                    **This deletion will:**
                    - ✅ Delete the audit record (file will be hidden from UI)
                    - ⚠️ **File remains in stage** (cannot be removed due to Snowflake limitations)

                    The file will no longer appear in this list.
                    """)

                st.write(f"**File:** {filename}")
                st.write(f"**Path:** {file_path}")

                col1, col2, col3 = st.columns([1, 1, 2])

                with col1:
                    if st.button("✅ Confirm Delete", key=f"confirm_yes_{idx}", type="primary"):
                        with st.spinner("Deleting audit record..."):
                            if delete_stage_file(file_path, filename):
                                # Clear cache so deleted file doesn't show in list
                                keys_to_clear = [k for k in st.session_state.keys() if k.startswith('uploaded_files_')]
                                for key in keys_to_clear:
                                    del st.session_state[key]
                                # Reset loaded flag so user sees fresh data
                                st.session_state.uploaded_files_loaded = False

                                st.success(f"✅ Removed {filename} from list (cache cleared)")
                                st.session_state[confirm_key] = False
                                st.rerun()
                            else:
                                st.error("Failed to delete audit record")

                with col2:
                    if st.button("❌ Cancel", key=f"confirm_no_{idx}"):
                        st.session_state[confirm_key] = False
                        st.rerun()

    # Bulk delete controls (admin only) - shown AFTER the file list
    if is_admin and len(files_df) > 0:
        st.markdown("---")
        st.markdown("### Bulk Actions")

        col_bulk1, col_bulk2, col_bulk3 = st.columns([2, 2, 4])

        with col_bulk1:
            # Check if all visible files are selected
            all_files_on_page = set()
            for idx, row in files_df.iterrows():
                filename = extract_filename(row[name_col])
                file_path = row.get('FILE_PATH', row[name_col])
                all_files_on_page.add((file_path, filename))

            all_selected = len(all_files_on_page) > 0 and all_files_on_page.issubset(st.session_state.selected_files_for_deletion)

            select_all = st.checkbox("Select All", value=all_selected, key="select_all_files")

            if select_all and not all_selected:
                # Add all files to selection
                st.session_state.selected_files_for_deletion.update(all_files_on_page)
            elif not select_all and all_selected:
                # Remove all files from selection
                st.session_state.selected_files_for_deletion -= all_files_on_page

        with col_bulk2:
            selected_count = len(st.session_state.selected_files_for_deletion)
            if selected_count > 0:
                if st.button(f"Delete Selected ({selected_count} files)", type="primary", key="bulk_delete_button"):
                    st.session_state.show_bulk_delete_confirmation = True
                    st.rerun()
                # Note: Button count updates after clicking or refreshing
                st.caption("*Click 'Refresh' if count seems incorrect*")

        with col_bulk3:
            if selected_count > 0:
                col3a, col3b = st.columns(2)
                with col3a:
                    if st.button("🔄 Refresh", key="bulk_refresh_button"):
                        st.rerun()
                with col3b:
                    if st.button("Clear Selection", key="bulk_clear_button"):
                        st.session_state.selected_files_for_deletion.clear()
                        st.rerun()

        # Show bulk delete confirmation dialog
        if st.session_state.get('show_bulk_delete_confirmation', False):
            # Recalculate count to ensure accuracy in confirmation dialog
            actual_count = len(st.session_state.selected_files_for_deletion)

            with st.expander("⚠️ Confirm Bulk Deletion", expanded=True):
                st.warning(f"""
                **You are about to delete {actual_count} file(s) from the list.**

                **This deletion will:**
                - ✅ Delete audit records (files will be hidden from UI)
                - ⚠️ **Files remain in stage** (Snowflake limitation)
                - ❌ **Does NOT delete assessment data** (use Admin > Delete Assessments for that)

                The files will no longer appear in this list but remain in stage storage.
                """)

                st.markdown("**Files to be deleted:**")
                for file_path, filename in sorted(st.session_state.selected_files_for_deletion, key=lambda x: x[1]):
                    st.write(f"- {filename}")

                st.markdown("---")

                col1, col2, col3 = st.columns([1, 1, 2])

                with col1:
                    if st.button("✅ Confirm Delete All", key="confirm_bulk_delete", type="primary"):
                        deleted_count = 0
                        failed_count = 0

                        with st.spinner(f"Deleting {actual_count} file(s)..."):
                            for file_path, filename in list(st.session_state.selected_files_for_deletion):
                                if delete_stage_file(file_path, filename):
                                    deleted_count += 1
                                else:
                                    failed_count += 1

                        # Clear selection and close dialog
                        st.session_state.selected_files_for_deletion.clear()
                        st.session_state.show_bulk_delete_confirmation = False

                        # Clear cache so deleted files don't show in list
                        if deleted_count > 0:
                            # Clear all uploaded_files_ cache keys
                            keys_to_clear = [k for k in st.session_state.keys() if k.startswith('uploaded_files_')]
                            for key in keys_to_clear:
                                del st.session_state[key]
                            # Reset loaded flag so user sees fresh data
                            st.session_state.uploaded_files_loaded = False

                            st.success(f"✅ Successfully deleted {deleted_count} file(s) - cache cleared")
                        if failed_count > 0:
                            st.error(f"❌ Failed to delete {failed_count} file(s)")

                        st.rerun()

                with col2:
                    if st.button("❌ Cancel", key="cancel_bulk_delete"):
                        st.session_state.show_bulk_delete_confirmation = False
                        st.rerun()


def get_file_metadata_from_audit():
    """Get file metadata from audit table (Division, Uploaded By)"""
    try:
        query = """
        SELECT
            FILE_PATH,
            DIVISION,
            UPLOADED_BY,
            UPLOAD_TS
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
        WHERE FILE_PATH IS NOT NULL
        ORDER BY UPLOAD_TS DESC
        """
        audit_df = st.session_state.data_service.session.sql(query).to_pandas()
        return audit_df
    except Exception as e:
        logger.warning(f"Could not load audit metadata: {str(e)}")
        return pd.DataFrame()


def get_stage_files():
    """Get files from Snowflake stage with audit metadata"""
    import streamlit as st
    from config import is_current_user_admin

    try:
        query = "LIST @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE"
        files_df = st.session_state.data_service.session.sql(query).to_pandas()

        if files_df.empty:
            return files_df

        # Debug: Check column names (commented out for production)
        # st.write("Debug - Column names:", files_df.columns.tolist())

        # Snowflake LIST command typically returns: "name", "size", "md5", "last_modified"
        # But column names might be case-sensitive or different
        # Let's handle different possible column names
        name_col = None
        for col in files_df.columns:
            if col.lower() in ['name', '"name"', 'filename', 'file_name']:
                name_col = col
                break

        if name_col is None:
            st.error(f"Could not find filename column. Available columns: {files_df.columns.tolist()}")
            return pd.DataFrame()

        # Filter out system files and keep only Excel files
        if not files_df.empty:
            files_df = files_df[
                ~files_df[name_col].str.contains('STREAMLIT_APP_FILES', case=False, na=False) &
                (files_df[name_col].str.contains('.xlsx', case=False, na=False) |
                 files_df[name_col].str.contains('.xlsm', case=False, na=False))
            ]

        # Enrich with audit metadata
        audit_df = get_file_metadata_from_audit()

        # Extract just the filename from the full stage path
        files_df['FILENAME_ONLY'] = files_df[name_col].apply(extract_filename)

        if not audit_df.empty and not files_df.empty:
            # Merge with audit data
            # Extract filename from FILE_PATH for matching
            if 'FILE_PATH' in audit_df.columns:
                # FILE_PATH looks like: @circularity_stage/filename.xlsx
                audit_df['FILENAME_ONLY'] = audit_df['FILE_PATH'].str.split('/').str[-1]

            # Store original count for debugging
            orig_count = len(files_df)

            files_df = files_df.merge(
                audit_df,
                left_on='FILENAME_ONLY',
                right_on='FILENAME_ONLY',
                how='left',  # Keep all files, even without audit records
                suffixes=('', '_audit')
            )

            # Replace NULL/empty division with "Unknown"
            if 'DIVISION' in files_df.columns:
                files_df['DIVISION'] = files_df['DIVISION'].fillna('Unknown')
                files_df.loc[files_df['DIVISION'].str.strip() == '', 'DIVISION'] = 'Unknown'

            # Replace NULL/empty uploaded by with "Unknown"
            if 'UPLOADED_BY' in files_df.columns:
                files_df['UPLOADED_BY'] = files_df['UPLOADED_BY'].fillna('Unknown')

            # Admin-only debug info
            if is_current_user_admin():
                unknown_count = len(files_df[files_df['DIVISION'] == 'Unknown'])
                if unknown_count > 0:
                    st.info(f"🔍 {unknown_count} file(s) without division information (showing as 'Unknown')")
        elif audit_df.empty and not files_df.empty:
            # No audit records at all - show all files with "Unknown" metadata
            files_df['DIVISION'] = 'Unknown'
            files_df['UPLOADED_BY'] = 'Unknown'
            files_df['UPLOAD_TS'] = None

            if is_current_user_admin():
                st.warning("⚠️ No audit records found - all files showing with 'Unknown' metadata")

        return files_df

    except Exception as e:
        st.error(f"Error querying stage files: {str(e)}")
        return pd.DataFrame()


def add_validation_status(files_df):
    """Add validation status column to staged files DataFrame"""
    try:
        # Get the change log service to check validation status
        from SERVICES import ChangeLogService
        from snowflake.snowpark.context import get_active_session

        session = get_active_session()
        change_service = ChangeLogService(session)

        # Find the name column
        name_col = None
        for col in files_df.columns:
            if col.lower() in ['name', '"name"', 'filename', 'file_name']:
                name_col = col
                break

        if name_col is None:
            files_df['VALIDATION_STATUS'] = 'Unknown'
            return files_df

        validation_statuses = []

        for _, row in files_df.iterrows():
            filename = str(row[name_col])
            status = get_file_validation_status(filename, change_service)
            validation_statuses.append(status)

        files_df['VALIDATION_STATUS'] = validation_statuses
        return files_df

    except Exception as e:
        st.warning(f"Could not determine validation status: {str(e)}")
        files_df['VALIDATION_STATUS'] = 'Error'
        return files_df


def get_file_validation_status(filename, change_service):
    """Check validation status for a specific file"""
    try:
        from config import DATABASE_TABLES

        # For now, let's just check overall validation status since we can't directly link files to changes
        # This is a simplified approach that shows general validation activity
        query = f"""
        SELECT
            COUNT(CASE WHEN IS_VALIDATED = TRUE THEN 1 END) as VALIDATED_COUNT,
            COUNT(CASE WHEN IS_VALIDATED IS NULL THEN 1 END) as PENDING_COUNT,
            COUNT(CASE WHEN IS_VALIDATED = FALSE THEN 1 END) as REJECTED_COUNT,
            COUNT(*) as TOTAL_COUNT
        FROM {DATABASE_TABLES["change_log"]}
        WHERE CHANGE_TIMESTAMP >= CURRENT_DATE() - 7  -- Check last 7 days
        """

        result = change_service.session.sql(query).to_pandas()

        if result.empty:
            return "📭 No Changes"

        row = result.iloc[0]
        validated_count = int(row['VALIDATED_COUNT'] or 0)
        pending_count = int(row['PENDING_COUNT'] or 0)
        rejected_count = int(row['REJECTED_COUNT'] or 0)
        total_count = int(row['TOTAL_COUNT'] or 0)

        if total_count == 0:
            return "📭 No Recent Changes"
        elif pending_count > 0:
            return f"⏳ {pending_count} Pending"
        elif validated_count == total_count:
            return f"✅ All Validated ({total_count})"
        elif rejected_count > 0:
            return f"⚠️ Mixed ({validated_count}✓/{rejected_count}✗)"
        else:
            return f"📊 {validated_count}/{total_count} Validated"

    except Exception as e:
        # Return a simpler error message
        return "❓ Status Unknown"


def render_assessment_history():
    """Render assessment history viewer"""
    st.markdown("### 📋 Assessment History")

    identifier = st.session_state.get('current_identifier')
    hierarchy_level = st.session_state.get('current_hierarchy')
    hierarchy_model = st.session_state.get('current_hierarchy_model', 'Product Line (GPID)')

    if not identifier:
        st.warning("Select an identifier to view its assessment history")
        return

    st.info(f"Showing history for {hierarchy_model} - {hierarchy_level}: **{identifier}**")

    # Get assessment history
    history = get_assessment_history(identifier, hierarchy_level, hierarchy_model)

    if history.empty:
        st.info("No assessment history found for this item")
        return

    # Display history
    st.dataframe(history, use_container_width=True)


def get_assessment_history(identifier, hierarchy_level, hierarchy_model):
    """Get assessment history for an identifier"""
    try:
        # Map hierarchy level to column name based on hierarchy model
        if hierarchy_model == "Offering Tree (CID)":
            level_column_map = {
                "Area": "Area",
                "BL": "BL",
                "PG": "PG",
                "CID": "CID"
            }
        else:  # Product Line (GPID)
            level_column_map = {
                "Product Group": "Product Group",
                "Product Line 1": "Product Line 1",
                "Product Line 2": "Product Line 2",
                "Product Line 3": "Product Line 3",
                "GP ID": "GP ID"
            }

        column_name = level_column_map.get(hierarchy_level, hierarchy_level)

        query = f"""
        SELECT
            ASSESSMENT_DATE,
            ASSESSMENT_STATUS,
            ASSESSED_BY,
            KPIs_fulfilled,
            KPI_Ratio,
            "{column_name}" as IDENTIFIER
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        WHERE "{column_name}" = ?
        ORDER BY ASSESSMENT_DATE DESC
        """

        return st.session_state.data_service.session.sql(
            query, [identifier]
        ).to_pandas()
    except Exception as e:
        logger.error(f"Failed to fetch assessment history for identifier {identifier}", exception=e)
        st.error(f"❌ Unable to load assessment history: {str(e)}")
        return pd.DataFrame()


def render_change_log():
    """Render change log viewer"""
    st.markdown("### 🔄 Recent Changes")
    
    if st.button("View Delta Log"):
        show_delta_log()


def show_delta_log():
    """Display recent delta changes"""
    try:
        query = """
        SELECT * FROM PERSISTENT_CIRCULARITY.T_DELTA_LOG
        ORDER BY CHANGE_TIMESTAMP DESC
        LIMIT 100
        """
        
        changes_df = st.session_state.data_service.session.sql(query).to_pandas()

        if not changes_df.empty:
            st.dataframe(changes_df, use_container_width=True, hide_index=True)
        else:
            st.info("No changes logged yet")
    except Exception as e:
        st.error(f"Error loading change log: {str(e)}")


def render_division_overview():
    """
    Division Assessment Overview - Shows all assessments per division with status breakdown
    Addresses user request for comprehensive division-level reporting
    """
    st.markdown("### 🏢 Division Assessment Overview")

    with st.expander("ℹ️ What does this report show?", expanded=False):
        st.markdown("""
        ### Division Assessment Overview

        This report provides a comprehensive view of **all assessments** in your division:

        **Status Categories:**
        - **Not Started**: Skeleton records with no KPI data entered yet
        - **Pending Validation**: Assessments submitted and awaiting validator approval
        - **Validated**: Assessments that have been approved by a validator
        - **In Progress**: Assessments with data but not yet submitted for validation

        **Features:**
        - View assessment counts by status per division
        - See who last modified each assessment
        - Drill down to view individual identifiers
        - Export data to Excel

        **Note:** This report uses data from both the main assessments table and the change log.
        """)

    # Get data service
    data_service = st.session_state.get('data_service')
    if not data_service:
        st.error("Data service not available")
        return

    # Get change log service for pending validations
    change_service = st.session_state.get('change_log_service')

    # Helper SQL expression to normalize IA* divisions to PA* (IA is legacy naming, PA is current)
    # This ensures IAPI and PAPI are treated as the same division (PAPI)
    normalize_division_sql = """CASE
        WHEN LEFT(COALESCE(TEMP_DIVISION, "Division"), 2) = 'IA'
        THEN 'PA' || SUBSTR(LEFT(COALESCE(TEMP_DIVISION, "Division"), 4), 3)
        ELSE LEFT(COALESCE(TEMP_DIVISION, "Division"), 4)
    END"""

    try:
        # Load divisions from assessments table (using RLS view)
        # Normalize IA* to PA* so they appear as single division in dropdown
        with st.spinner("Loading divisions..."):
            division_query = f"""
            SELECT DISTINCT
                {normalize_division_sql} as DIVISION_CODE,
                COALESCE(TEMP_DIVISION, "Division") as DIVISION_FULL
            FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
            WHERE COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
            ORDER BY DIVISION_CODE
            """
            divisions_df = data_service.session.sql(division_query).to_pandas()

        if divisions_df.empty:
            st.info("No assessments found in your scope")
            return

        # Division filter
        division_options = ["All Divisions"] + sorted(divisions_df['DIVISION_CODE'].dropna().unique().tolist())
        selected_division = st.selectbox(
            "🏢 Select Division",
            options=division_options,
            help="Filter by division (4-letter code). IA divisions are shown as PA (e.g., IAPI → PAPI)"
        )

        # Build division filter clause - handle IA/PA synonym
        if selected_division != "All Divisions":
            # Selected division is already normalized to PA*, but data may have IA* or PA*
            # So we need to check for both variants
            if selected_division.startswith('PA'):
                ia_equivalent = 'IA' + selected_division[2:]
                division_filter = f"(LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = '{selected_division}' OR LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = '{ia_equivalent}')"
            else:
                division_filter = f"LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = '{selected_division}'"
        else:
            division_filter = "1=1"

        # Query 1: Get assessment status summary from main table
        # Use normalized division (IA* → PA*) for proper aggregation
        with st.spinner("Loading assessment summary..."):
            summary_query = f"""
            SELECT
                {normalize_division_sql} as DIVISION,
                HIERARCHY_MODEL,
                COALESCE(APPROVAL_STATUS, 'NOT_SUBMITTED') as STATUS,
                ASSESSMENT_STATUS,
                COUNT(*) as COUNT,
                COUNT(CASE WHEN "KPI_Ratio" IS NOT NULL AND "KPI_Ratio" > 0 THEN 1 END) as WITH_DATA,
                MAX(LAST_MODIFIED) as LAST_ACTIVITY,
                MAX(MODIFIED_BY) as LAST_MODIFIED_BY
            FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
            WHERE {division_filter}
            GROUP BY
                {normalize_division_sql},
                HIERARCHY_MODEL,
                APPROVAL_STATUS,
                ASSESSMENT_STATUS
            ORDER BY DIVISION, HIERARCHY_MODEL, STATUS
            """
            summary_df = data_service.session.sql(summary_query).to_pandas()

        # Query 2: Get pending validations from change log
        # Normalize IA* to PA* for consistent aggregation with summary
        normalize_changelog_div = """CASE
            WHEN LEFT(DIVISION, 2) = 'IA' THEN 'PA' || SUBSTR(LEFT(DIVISION, 4), 3)
            ELSE LEFT(DIVISION, 4)
        END"""
        pending_query = f"""
        SELECT
            {normalize_changelog_div} as DIVISION,
            HIERARCHY_MODEL,
            COUNT(DISTINCT IDENTIFIER) as PENDING_COUNT
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
        WHERE (IS_VALIDATED IS NULL OR IS_VALIDATED = FALSE)
          AND (APPLIED_TO_MAIN IS NULL OR APPLIED_TO_MAIN = FALSE)
          AND {division_filter.replace('TEMP_DIVISION, "Division"', 'DIVISION')}
        GROUP BY {normalize_changelog_div}, HIERARCHY_MODEL
        """
        try:
            pending_df = data_service.session.sql(pending_query).to_pandas()
        except:
            pending_df = pd.DataFrame()

        if summary_df.empty:
            st.info(f"No assessments found for {selected_division}" if selected_division != "All Divisions" else "No assessments found")
            return

        # Display Summary Metrics
        st.markdown("---")
        st.markdown("### 📊 Status Summary")

        # Calculate totals
        total_assessments = summary_df['COUNT'].sum()
        not_started = summary_df[summary_df['ASSESSMENT_STATUS'] == 'Not Started']['COUNT'].sum()
        validated = summary_df[summary_df['STATUS'] == 'APPROVED']['COUNT'].sum()
        with_data = summary_df['WITH_DATA'].sum()
        pending_validation = pending_df['PENDING_COUNT'].sum() if not pending_df.empty else 0

        # In progress = has data but not approved and not pending
        in_progress = with_data - validated - pending_validation
        if in_progress < 0:
            in_progress = 0

        col1, col2, col3, col4, col5 = st.columns(5)
        with col1:
            st.metric("Total Assessments", f"{int(total_assessments):,}")
        with col2:
            st.metric("Not Started", f"{int(not_started):,}", help="Skeleton records without KPI data")
        with col3:
            st.metric("Pending Validation", f"{int(pending_validation):,}", help="Awaiting validator approval")
        with col4:
            st.metric("Validated", f"{int(validated):,}", help="Approved by validator")
        with col5:
            st.metric("In Progress", f"{int(in_progress):,}", help="Has data but not submitted")

        # Status breakdown by division
        st.markdown("---")
        st.markdown("### 📋 Status Breakdown by Division")

        # Pivot the data for better display
        pivot_data = []
        for division in summary_df['DIVISION'].unique():
            div_data = summary_df[summary_df['DIVISION'] == division]
            div_pending = pending_df[pending_df['DIVISION'] == division]['PENDING_COUNT'].sum() if not pending_df.empty else 0

            row = {
                'Division': division,
                'Total': int(div_data['COUNT'].sum()),
                'Not Started': int(div_data[div_data['ASSESSMENT_STATUS'] == 'Not Started']['COUNT'].sum()),
                'Pending Validation': int(div_pending),
                'Validated': int(div_data[div_data['STATUS'] == 'APPROVED']['COUNT'].sum()),
                'With Data': int(div_data['WITH_DATA'].sum()),
                'Last Activity': div_data['LAST_ACTIVITY'].max(),
                'Last Modified By': div_data['LAST_MODIFIED_BY'].iloc[0] if not div_data['LAST_MODIFIED_BY'].isna().all() else 'N/A'
            }
            pivot_data.append(row)

        pivot_df = pd.DataFrame(pivot_data)
        if not pivot_df.empty:
            st.dataframe(pivot_df, use_container_width=True, hide_index=True)

        # Detailed view - show individual assessments
        st.markdown("---")
        st.markdown("### 📝 Assessment Details")

        # Status filter for detailed view
        status_filter = st.selectbox(
            "Filter by Status",
            options=["All", "Not Started", "Pending Validation", "Validated", "With Data (Not Validated)"],
            help="Filter the detailed list by assessment status"
        )

        # Build detail query based on status filter
        detail_where = division_filter
        if status_filter == "Not Started":
            detail_where += " AND ASSESSMENT_STATUS = 'Not Started'"
        elif status_filter == "Validated":
            detail_where += " AND APPROVAL_STATUS = 'APPROVED'"
        elif status_filter == "With Data (Not Validated)":
            detail_where += " AND \"KPI_Ratio\" IS NOT NULL AND \"KPI_Ratio\" > 0 AND (APPROVAL_STATUS IS NULL OR APPROVAL_STATUS != 'APPROVED')"

        # For Pending Validation, we need to check the change log
        if status_filter == "Pending Validation":
            detail_query = f"""
            SELECT DISTINCT
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.HIERARCHY_LEVEL,
                {normalize_changelog_div.replace('DIVISION', 'cl.DIVISION')} as DIVISION,
                cl.USER_EMAIL as SUBMITTED_BY,
                cl.CHANGE_TIMESTAMP as SUBMITTED_AT,
                'Pending Validation' as STATUS
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            WHERE (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
              AND (cl.APPLIED_TO_MAIN IS NULL OR cl.APPLIED_TO_MAIN = FALSE)
              AND {division_filter.replace('TEMP_DIVISION, "Division"', 'cl.DIVISION')}
            ORDER BY cl.CHANGE_TIMESTAMP DESC
            LIMIT 500
            """
        else:
            detail_query = f"""
            SELECT
                COALESCE(CID, "GP ID", "Product Line 3 Code", "Product Line 2 Code", "Product Line 1 Code", "Product Group") as IDENTIFIER,
                HIERARCHY_MODEL,
                COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL) as HIERARCHY_LEVEL,
                {normalize_division_sql} as DIVISION,
                ROUND("KPI_Ratio" * 100, 1) as SCORE,
                "KPIs_fulfilled" as KPIS_MET,
                CASE
                    WHEN APPROVAL_STATUS = 'APPROVED' THEN 'Validated'
                    WHEN ASSESSMENT_STATUS = 'Not Started' THEN 'Not Started'
                    WHEN "KPI_Ratio" IS NOT NULL AND "KPI_Ratio" > 0 THEN 'In Progress'
                    ELSE 'Unknown'
                END as STATUS,
                ASSESSED_BY,
                ASSESSMENT_DATE,
                MODIFIED_BY as LAST_MODIFIED_BY,
                LAST_MODIFIED
            FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
            WHERE {detail_where}
            ORDER BY LAST_MODIFIED DESC NULLS LAST, ASSESSMENT_DATE DESC NULLS LAST
            LIMIT 500
            """

        with st.spinner("Loading assessment details..."):
            detail_df = data_service.session.sql(detail_query).to_pandas()

        if detail_df.empty:
            st.info(f"No assessments found with status: {status_filter}")
        else:
            st.caption(f"Showing {len(detail_df)} assessments (limited to 500)")

            # Export button
            col1, col2 = st.columns([1, 4])
            with col1:
                csv = detail_df.to_csv(index=False)
                st.download_button(
                    label="📥 Export to CSV",
                    data=csv,
                    file_name=f"division_assessments_{selected_division}_{status_filter.replace(' ', '_')}.csv",
                    mime="text/csv"
                )

            # Display the data
            st.dataframe(detail_df, use_container_width=True, hide_index=True)

            # Info about navigation
            st.info("💡 **To modify an assessment:** Go to the **Data Input** tab, select the hierarchy model and level, then search for the identifier.")

    except Exception as e:
        st.error(f"Error loading division overview: {str(e)}")
        import traceback
        st.code(traceback.format_exc())


def render_actual_assessments_overview():
    """
    Actual Assessments Overview - Shows only assessments actually done (excludes skeleton records)
    Same as Division Overview but filters out GPID/CID import records
    """
    st.markdown("### 📊 Actual Assessments Overview")

    with st.expander("ℹ️ What does this report show?", expanded=False):
        st.markdown("""
        ### Actual Assessments Overview

        This report shows **only assessments that were actually done** - it excludes skeleton records
        created by the GPID and CID import procedures.

        **What's excluded:**
        - Records with ASSESSED_BY starting with 'USR_DEVOPS' (GPID imports)
        - Records with ASSESSED_BY starting with 'SYSTEM_' (CID imports)

        **Report Sections:**
        1. **Status Summary** - Counts unique assessment actions (not inherited records)
           - Assessment Actions: How many actual assessments were performed
           - Items Covered: Total GP IDs/CIDs covered by these assessments
        2. **Assessment Actions** - One row per assessment action with:
           - IDENTIFIER: The code where assessment was entered
           - LEVEL: Hierarchy level (GP ID, Product Line 2, etc.)
           - ITEMS: How many GP IDs/CIDs inherit from this assessment
        3. **Assessment Details** - Individual GP ID/CID records (granular view)

        **Use this report to see:** Only the actual work done by your division.
        """)

    # Get data service
    data_service = st.session_state.get('data_service')
    if not data_service:
        st.error("Data service not available")
        return

    # Get change log service for pending validations
    change_service = st.session_state.get('change_log_service')

    # Helper SQL expression to normalize IA* divisions to PA* (IA is legacy naming, PA is current)
    normalize_division_sql = """CASE
        WHEN LEFT(COALESCE(TEMP_DIVISION, "Division"), 2) = 'IA'
        THEN 'PA' || SUBSTR(LEFT(COALESCE(TEMP_DIVISION, "Division"), 4), 3)
        ELSE LEFT(COALESCE(TEMP_DIVISION, "Division"), 4)
    END"""

    # Skeleton record exclusion filter
    skeleton_exclusion = "ASSESSED_BY NOT LIKE 'USR_DEVOPS%' AND ASSESSED_BY NOT LIKE 'SYSTEM_%'"

    try:
        # Load divisions from assessments table (using RLS view) - excluding skeleton records
        with st.spinner("Loading divisions..."):
            division_query = f"""
            SELECT DISTINCT
                {normalize_division_sql} as DIVISION_CODE,
                COALESCE(TEMP_DIVISION, "Division") as DIVISION_FULL
            FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
            WHERE COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
              AND {skeleton_exclusion}
            ORDER BY DIVISION_CODE
            """
            divisions_df = data_service.session.sql(division_query).to_pandas()

        if divisions_df.empty:
            st.info("No actual assessments found in your scope")
            return

        # Division filter
        division_options = ["All Divisions"] + sorted(divisions_df['DIVISION_CODE'].dropna().unique().tolist())
        selected_division = st.selectbox(
            "🏢 Select Division",
            options=division_options,
            help="Filter by division (4-letter code). IA divisions are shown as PA (e.g., IAPI → PAPI)",
            key="actual_assess_division"
        )

        # Build division filter clause - handle IA/PA synonym
        if selected_division != "All Divisions":
            if selected_division.startswith('PA'):
                ia_equivalent = 'IA' + selected_division[2:]
                division_filter = f"(LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = '{selected_division}' OR LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = '{ia_equivalent}')"
            else:
                division_filter = f"LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = '{selected_division}'"
        else:
            division_filter = "1=1"

        # Query 1: Get assessment status summary - excluding skeleton records
        with st.spinner("Loading assessment summary..."):
            summary_query = f"""
            SELECT
                {normalize_division_sql} as DIVISION,
                HIERARCHY_MODEL,
                COALESCE(APPROVAL_STATUS, 'NOT_SUBMITTED') as STATUS,
                ASSESSMENT_STATUS,
                COUNT(*) as COUNT,
                COUNT(CASE WHEN "KPI_Ratio" IS NOT NULL AND "KPI_Ratio" > 0 THEN 1 END) as WITH_DATA,
                MAX(LAST_MODIFIED) as LAST_ACTIVITY,
                MAX(MODIFIED_BY) as LAST_MODIFIED_BY
            FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
            WHERE {division_filter}
              AND {skeleton_exclusion}
            GROUP BY
                {normalize_division_sql},
                HIERARCHY_MODEL,
                APPROVAL_STATUS,
                ASSESSMENT_STATUS
            ORDER BY DIVISION, HIERARCHY_MODEL, STATUS
            """
            summary_df = data_service.session.sql(summary_query).to_pandas()

        # Query 2: Get pending validations from change log
        normalize_changelog_div = """CASE
            WHEN LEFT(DIVISION, 2) = 'IA' THEN 'PA' || SUBSTR(LEFT(DIVISION, 4), 3)
            ELSE LEFT(DIVISION, 4)
        END"""
        pending_query = f"""
        SELECT
            {normalize_changelog_div} as DIVISION,
            HIERARCHY_MODEL,
            COUNT(DISTINCT IDENTIFIER) as PENDING_COUNT
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
        WHERE (IS_VALIDATED IS NULL OR IS_VALIDATED = FALSE)
          AND (APPLIED_TO_MAIN IS NULL OR APPLIED_TO_MAIN = FALSE)
          AND {division_filter.replace('TEMP_DIVISION, "Division"', 'DIVISION')}
        GROUP BY {normalize_changelog_div}, HIERARCHY_MODEL
        """
        try:
            pending_df = data_service.session.sql(pending_query).to_pandas()
        except:
            pending_df = pd.DataFrame()

        if summary_df.empty:
            st.info(f"No actual assessments found for {selected_division}" if selected_division != "All Divisions" else "No actual assessments found")
            return

        # Query for UNIQUE assessment actions (deduplicated by identifier at its level)
        # This counts actual assessment work done, not inherited records
        unique_assessments_query = f"""
        SELECT
            CASE IDENTIFIER_LEVEL
                WHEN 'GP ID' THEN "GP ID"
                WHEN 'Product Line 3' THEN "Product Line 3 Code"
                WHEN 'Product Line 2' THEN "Product Line 2 Code"
                WHEN 'Product Line 1' THEN "Product Line 1 Code"
                WHEN 'Product Group' THEN "Product Group"
                WHEN 'CID' THEN CID
                WHEN 'CID Level 1' THEN CID
                WHEN 'CID Level 2' THEN CID
                WHEN 'CID Level 3' THEN CID
                WHEN 'CID Level 4' THEN CID
                WHEN 'CID Level 5' THEN CID
                WHEN 'CID Level 6' THEN CID
                WHEN 'CID Level 7' THEN CID
                WHEN 'CID Level 8' THEN CID
                ELSE COALESCE(CID, "GP ID")
            END as IDENTIFIER,
            IDENTIFIER_LEVEL,
            ANY_VALUE({normalize_division_sql}) as DIVISION,
            ANY_VALUE(HIERARCHY_MODEL) as HIERARCHY_MODEL,
            ANY_VALUE("KPI_Ratio") as KPI_RATIO,
            ANY_VALUE("KPIs_fulfilled") as KPIS_FULFILLED,
            ANY_VALUE(APPROVAL_STATUS) as APPROVAL_STATUS,
            ANY_VALUE(ASSESSED_BY) as ASSESSED_BY,
            MAX(LAST_MODIFIED) as LAST_MODIFIED,
            COUNT(*) as ITEMS
        FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
        WHERE IDENTIFIER_LEVEL IS NOT NULL
          AND {skeleton_exclusion}
          AND {division_filter}
        GROUP BY
            CASE IDENTIFIER_LEVEL
                WHEN 'GP ID' THEN "GP ID"
                WHEN 'Product Line 3' THEN "Product Line 3 Code"
                WHEN 'Product Line 2' THEN "Product Line 2 Code"
                WHEN 'Product Line 1' THEN "Product Line 1 Code"
                WHEN 'Product Group' THEN "Product Group"
                WHEN 'CID' THEN CID
                WHEN 'CID Level 1' THEN CID
                WHEN 'CID Level 2' THEN CID
                WHEN 'CID Level 3' THEN CID
                WHEN 'CID Level 4' THEN CID
                WHEN 'CID Level 5' THEN CID
                WHEN 'CID Level 6' THEN CID
                WHEN 'CID Level 7' THEN CID
                WHEN 'CID Level 8' THEN CID
                ELSE COALESCE(CID, "GP ID")
            END,
            IDENTIFIER_LEVEL
        ORDER BY LAST_MODIFIED DESC NULLS LAST
        """
        with st.spinner("Loading unique assessments..."):
            unique_assessments_df = data_service.session.sql(unique_assessments_query).to_pandas()

        # Display Summary Metrics
        st.markdown("---")
        st.markdown("### 📊 Status Summary (Actual Assessments Only)")

        # Calculate totals - use UNIQUE assessment count, not inherited records
        total_unique_assessments = len(unique_assessments_df) if not unique_assessments_df.empty else 0
        total_items_covered = unique_assessments_df['ITEMS'].sum() if not unique_assessments_df.empty else 0
        validated_unique = len(unique_assessments_df[unique_assessments_df['APPROVAL_STATUS'] == 'APPROVED']) if not unique_assessments_df.empty else 0
        pending_validation = pending_df['PENDING_COUNT'].sum() if not pending_df.empty else 0

        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.metric("Assessment Actions", f"{int(total_unique_assessments):,}",
                     help="Unique assessments performed (deduplicated by identifier level)")
        with col2:
            st.metric("Items Covered", f"{int(total_items_covered):,}",
                     help="Total GP IDs/CIDs covered by these assessments")
        with col3:
            st.metric("Validated", f"{int(validated_unique):,}", help="Approved by validator")
        with col4:
            st.metric("Pending Validation", f"{int(pending_validation):,}", help="Awaiting validator approval")

        # Assessment Actions Summary Table - one row per assessment action
        st.markdown("---")
        st.markdown("### 📋 Assessment Actions")
        st.caption("Each row represents one assessment action. ITEMS shows how many GP IDs/CIDs inherit from this assessment.")

        if not unique_assessments_df.empty:
            # Prepare display dataframe
            display_df = unique_assessments_df.copy()

            # Format columns for display
            if 'KPI_RATIO' in display_df.columns:
                display_df['SCORE'] = display_df['KPI_RATIO'].apply(
                    lambda x: f"{float(x)*100:.1f}%" if pd.notna(x) else "N/A"
                )

            # Select and order columns for display
            display_cols = ['IDENTIFIER', 'IDENTIFIER_LEVEL', 'DIVISION', 'SCORE', 'KPIS_FULFILLED',
                          'ITEMS', 'APPROVAL_STATUS', 'ASSESSED_BY', 'LAST_MODIFIED']
            available_cols = [c for c in display_cols if c in display_df.columns]
            display_df = display_df[available_cols]

            # Rename for clarity
            display_df = display_df.rename(columns={
                'IDENTIFIER_LEVEL': 'LEVEL',
                'KPIS_FULFILLED': 'KPIS',
                'APPROVAL_STATUS': 'STATUS'
            })

            # Export button
            col1, col2 = st.columns([1, 4])
            with col1:
                csv = display_df.to_csv(index=False)
                st.download_button(
                    label="📥 Export to CSV",
                    data=csv,
                    file_name=f"assessment_actions_{selected_division}.csv",
                    mime="text/csv",
                    key="assessment_actions_download"
                )

            st.dataframe(display_df, use_container_width=True, hide_index=True)
        else:
            st.info("No assessment actions found")

        # Detailed view - show individual assessments
        st.markdown("---")
        st.markdown("### 📝 Assessment Details")

        # Status filter for detailed view
        status_filter = st.selectbox(
            "Filter by Status",
            options=["All", "Pending Validation", "Validated", "With Data (Not Validated)"],
            help="Filter the detailed list by assessment status",
            key="actual_assess_status"
        )

        # Build detail query based on status filter
        detail_where = f"{division_filter} AND {skeleton_exclusion}"
        if status_filter == "Validated":
            detail_where += " AND APPROVAL_STATUS = 'APPROVED'"
        elif status_filter == "With Data (Not Validated)":
            detail_where += " AND \"KPI_Ratio\" IS NOT NULL AND \"KPI_Ratio\" > 0 AND (APPROVAL_STATUS IS NULL OR APPROVAL_STATUS != 'APPROVED')"

        # For Pending Validation, we need to check the change log
        if status_filter == "Pending Validation":
            detail_query = f"""
            SELECT DISTINCT
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.HIERARCHY_LEVEL,
                {normalize_changelog_div.replace('DIVISION', 'cl.DIVISION')} as DIVISION,
                cl.USER_EMAIL as SUBMITTED_BY,
                cl.CHANGE_TIMESTAMP as SUBMITTED_AT,
                'Pending Validation' as STATUS
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            WHERE (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
              AND (cl.APPLIED_TO_MAIN IS NULL OR cl.APPLIED_TO_MAIN = FALSE)
              AND {division_filter.replace('TEMP_DIVISION, "Division"', 'cl.DIVISION')}
            ORDER BY cl.CHANGE_TIMESTAMP DESC
            LIMIT 500
            """
        else:
            detail_query = f"""
            SELECT
                COALESCE(CID, "GP ID", "Product Line 3 Code", "Product Line 2 Code", "Product Line 1 Code", "Product Group") as IDENTIFIER,
                HIERARCHY_MODEL,
                COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL) as HIERARCHY_LEVEL,
                CASE COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL)
                    WHEN 'GP ID' THEN "GP ID"
                    WHEN 'Product Line 3' THEN "Product Line 3 Code"
                    WHEN 'Product Line 2' THEN "Product Line 2 Code"
                    WHEN 'Product Line 1' THEN "Product Line 1 Code"
                    WHEN 'Product Group' THEN "Product Group"
                    WHEN 'CID' THEN CID
                    WHEN 'CID Level 1' THEN CID
                    WHEN 'CID Level 2' THEN CID
                    WHEN 'CID Level 3' THEN CID
                    WHEN 'CID Level 4' THEN CID
                    WHEN 'CID Level 5' THEN CID
                    WHEN 'CID Level 6' THEN CID
                    WHEN 'CID Level 7' THEN CID
                    WHEN 'CID Level 8' THEN CID
                    ELSE NULL
                END as ASSESSED_AT,
                {normalize_division_sql} as DIVISION,
                ROUND("KPI_Ratio" * 100, 1) as SCORE,
                "KPIs_fulfilled" as KPIS_MET,
                CASE
                    WHEN APPROVAL_STATUS = 'APPROVED' THEN 'Validated'
                    WHEN "KPI_Ratio" IS NOT NULL AND "KPI_Ratio" > 0 THEN 'In Progress'
                    ELSE 'Unknown'
                END as STATUS,
                ASSESSED_BY,
                ASSESSMENT_DATE,
                MODIFIED_BY as LAST_MODIFIED_BY,
                LAST_MODIFIED
            FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
            WHERE {detail_where}
            ORDER BY LAST_MODIFIED DESC NULLS LAST, ASSESSMENT_DATE DESC NULLS LAST
            LIMIT 500
            """

        with st.spinner("Loading assessment details..."):
            detail_df = data_service.session.sql(detail_query).to_pandas()

        if detail_df.empty:
            st.info(f"No assessments found with status: {status_filter}")
        else:
            st.caption(f"Showing {len(detail_df)} assessments (limited to 500)")

            # Export button
            col1, col2 = st.columns([1, 4])
            with col1:
                csv = detail_df.to_csv(index=False)
                st.download_button(
                    label="📥 Export to CSV",
                    data=csv,
                    file_name=f"actual_assessments_{selected_division}_{status_filter.replace(' ', '_')}.csv",
                    mime="text/csv",
                    key="actual_assess_download"
                )

            # Display the data
            st.dataframe(detail_df, use_container_width=True, hide_index=True)

            # Info about navigation
            st.info("💡 **To modify an assessment:** Go to the **Data Input** tab, select the hierarchy model and level, then search for the identifier.")

    except Exception as e:
        st.error(f"Error loading actual assessments overview: {str(e)}")
        import traceback
        st.code(traceback.format_exc())


def render_confirmed_assessments_summary():
    """
    Render confirmed assessments summary report
    Shows overview of confirmed (approved) assessments by Division
    """
    st.markdown("### 📊 Confirmed Assessments Summary")

    with st.expander("ℹ️ What does this report show?", expanded=False):
        st.markdown("""
        ### ✅ Confirmed Assessments Summary

        This report provides an overview of **officially confirmed** circularity assessments:

        - ✅ Shows data from **V_CONFIRMED_ASSESSMENTS_WITH_RLS** (approved assessments only)
        - ✅ Filter by Division or Hierarchy Model
        - ✅ View total confirmed assessments and products covered
        - ✅ See detailed list of each confirmed assessment

        **Use this report to:**
        - Get a quick overview of confirmed assessments in your area
        - Track progress on circularity assessment coverage
        - Review approved assessment details by division

        💡 **Note:** Only assessments with APPROVAL_STATUS = 'APPROVED' are shown.
        """)

    st.caption("📊 Data Source: PERSISTENT_CIRCULARITY.V_CONFIRMED_ASSESSMENTS_WITH_RLS")

    # Get data service
    data_service = st.session_state.get('data_service')
    if not data_service:
        st.error("❌ Data service not available")
        return

    # Check if user is admin for debug output
    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    try:
        # Load unique divisions for filters
        with st.spinner("Loading filter options..."):
            filter_query = """
            SELECT DISTINCT
                LEFT(COALESCE(TEMP_DIVISION, "Division"), 4) as DIVISION_CODE,
                COALESCE(TEMP_DIVISION, "Division") as DIVISION_FULL
            FROM PERSISTENT_CIRCULARITY.V_CONFIRMED_ASSESSMENTS_WITH_RLS
            WHERE COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
            ORDER BY DIVISION_CODE
            """

            if is_admin:
                st.write(f"🔧 [DEBUG CONFIRMED REPORT] Loading filter options from V_CONFIRMED_ASSESSMENTS_WITH_RLS")

            filter_df = data_service.session.sql(filter_query).to_pandas()

            if is_admin:
                st.write(f"🔧 [DEBUG CONFIRMED REPORT] Found {len(filter_df)} divisions with confirmed assessments")

        if filter_df.empty:
            st.info("📋 No confirmed assessments found")
            if is_admin:
                st.write(f"🔧 [DEBUG CONFIRMED REPORT] No data returned from V_CONFIRMED_ASSESSMENTS_WITH_RLS")
            return

        # Filters section
        st.markdown("### 🔍 Filter Options")
        col1, col2 = st.columns(2)

        with col1:
            # Hierarchy model filter
            hierarchy_model = st.selectbox(
                "📐 Hierarchy Model",
                options=["All", "Product Line (GPID)", "Offering Tree (CID)"],
                help="Filter by hierarchy model"
            )

        with col2:
            # Division filter
            division_options = ["All Divisions"] + sorted(filter_df['DIVISION_CODE'].dropna().unique().tolist())
            selected_division = st.selectbox(
                "🏢 Filter by Division",
                options=division_options,
                help="Filter by division (4-letter code)"
            )

        # Build query with filters
        where_clauses = []
        params = []

        if hierarchy_model != "All":
            where_clauses.append("HIERARCHY_MODEL = ?")
            params.append(hierarchy_model)

        if selected_division != "All Divisions":
            where_clauses.append("LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = ?")
            params.append(selected_division)

        where_clause = " AND ".join(where_clauses) if where_clauses else "1=1"

        # Load button - don't auto-load large dataset
        st.markdown("---")
        col_load, col_refresh = st.columns([1, 1])
        with col_load:
            load_button = st.button(
                "📊 Load Confirmed Assessments",
                key="load_confirmed_assessments",
                type="primary",
                help="Click to load confirmed assessments with selected filters"
            )
        with col_refresh:
            refresh_button = st.button(
                "🔄 Refresh Data",
                key="refresh_confirmed_assessments",
                help="Clear cache and reload data"
            )

        # Track if data should be loaded
        if 'confirmed_assessments_loaded' not in st.session_state:
            st.session_state.confirmed_assessments_loaded = False
        if 'confirmed_assessments_filters' not in st.session_state:
            st.session_state.confirmed_assessments_filters = {}

        # Check if filters changed
        current_filters = {'hierarchy': hierarchy_model, 'division': selected_division}
        filters_changed = st.session_state.confirmed_assessments_filters != current_filters

        if refresh_button:
            st.session_state.confirmed_assessments_loaded = False
            st.session_state.confirmed_assessments_filters = {}
            st.rerun()

        if load_button:
            st.session_state.confirmed_assessments_loaded = True
            st.session_state.confirmed_assessments_filters = current_filters

        # Only load data if button was clicked
        if not st.session_state.confirmed_assessments_loaded:
            st.info("👆 Select filters above and click **Load Confirmed Assessments** to view data")
            return

        # Warn if filters changed since last load
        if filters_changed and st.session_state.confirmed_assessments_loaded:
            st.warning("⚠️ Filters have changed. Click **Load Confirmed Assessments** to update results.")

        # Get confirmed assessments summary
        with st.spinner("Loading confirmed assessments..."):
            if is_admin:
                st.write(f"🔧 [DEBUG CONFIRMED REPORT] Building query with filters:")
                st.write(f"  - Hierarchy Model: {hierarchy_model}")
                st.write(f"  - Division: {selected_division}")
                st.write(f"  - WHERE clause: {where_clause}")
                st.write(f"  - Parameters: {params}")

            summary_query = f"""
            SELECT DISTINCT
                HIERARCHY_MODEL,
                -- Determine actual assessment level from IDENTIFIER_LEVEL or ASSESSMENT_HIERARCHY_LEVEL
                COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL, 'Unknown') as HIERARCHY_LEVEL,
                -- Return identifier based on the actual assessment level
                CASE
                    WHEN COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL) = 'GP ID' THEN "GP ID"
                    WHEN COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL) = 'Product Line 3' THEN "Product Line 3 Code"
                    WHEN COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL) = 'Product Line 2' THEN "Product Line 2 Code"
                    WHEN COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL) = 'Product Line 1' THEN "Product Line 1 Code"
                    WHEN COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL) = 'Product Group' THEN "Product Group"
                    WHEN COALESCE(IDENTIFIER_LEVEL, ASSESSMENT_HIERARCHY_LEVEL) LIKE 'CID%' THEN CID
                    ELSE COALESCE("GP ID", "Product Line 3 Code", "Product Line 2 Code", "Product Line 1 Code", "Product Group", CID, 'Unknown')
                END as IDENTIFIER,
                LEFT(COALESCE(TEMP_DIVISION, "Division"), 4) as DIVISION,
                COALESCE(TEMP_DIVISION, "Division") as DIVISION_FULL,
                "KPIs_fulfilled" as KPIS_FULFILLED,
                "KPI_Ratio" as KPI_RATIO,
                ROUND("KPI_Ratio" * 100, 1) as CIRCULARITY_SCORE,
                "ASSESSMENT_STATUS",
                "ASSESSED_BY",
                "ASSESSMENT_DATE",
                CONFIRMED_BY as VALIDATED_BY,
                CONFIRMED_AT as VALIDATION_DATE
            FROM PERSISTENT_CIRCULARITY.V_CONFIRMED_ASSESSMENTS_WITH_RLS
            WHERE {where_clause}
              -- Only show records where we know the actual assessment level
              -- This prevents showing GP ID level records when assessment was done at PL3 level
              AND (IDENTIFIER_LEVEL IS NOT NULL OR ASSESSMENT_HIERARCHY_LEVEL IS NOT NULL)
            ORDER BY COALESCE(TEMP_DIVISION, "Division"), IDENTIFIER
            """

            if params:
                assessments_df = data_service.session.sql(summary_query, params).to_pandas()
            else:
                assessments_df = data_service.session.sql(summary_query).to_pandas()

            if is_admin:
                st.write(f"🔧 [DEBUG CONFIRMED REPORT] Query returned {len(assessments_df)} assessments")

        if assessments_df.empty:
            filter_text = f" for {selected_division}" if selected_division != "All Divisions" else ""
            st.info(f"📋 No confirmed assessments found{filter_text}")
            if is_admin:
                st.write(f"🔧 [DEBUG CONFIRMED REPORT] No data matched the filters")
            return

        # Display metrics
        st.markdown("---")
        st.markdown("### 📈 Summary Metrics")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            total_assessments = len(assessments_df)
            st.metric(
                "✅ Confirmed Assessments",
                total_assessments,
                help="Total number of confirmed circularity assessments"
            )

        with col2:
            # Count unique products (GP IDs or CIDs)
            unique_products = assessments_df['IDENTIFIER'].nunique()
            st.metric(
                "🏭 Products Covered",
                unique_products,
                help="Unique products with confirmed assessments"
            )

        with col3:
            # Average circularity score
            avg_score = assessments_df['CIRCULARITY_SCORE'].mean()
            st.metric(
                "📊 Avg. Circularity Score",
                f"{avg_score:.1f}%",
                help="Average circularity score across all confirmed assessments"
            )

        with col4:
            # Count divisions covered
            divisions_covered = assessments_df['DIVISION'].nunique()
            st.metric(
                "🏢 Divisions",
                divisions_covered,
                help="Number of divisions with confirmed assessments"
            )

        st.markdown("---")

        # Breakdown by Division
        st.markdown("### 🏢 Breakdown by Division")

        division_summary = assessments_df.groupby('DIVISION').agg({
            'IDENTIFIER': 'count',
            'CIRCULARITY_SCORE': 'mean'
        }).reset_index()
        division_summary.columns = ['Division', 'Assessment Count', 'Avg. Score (%)']
        division_summary['Avg. Score (%)'] = division_summary['Avg. Score (%)'].round(1)
        division_summary = division_summary.sort_values('Assessment Count', ascending=False)

        st.dataframe(
            division_summary,
            column_config={
                'Division': st.column_config.TextColumn('Division', width="medium"),
                'Assessment Count': st.column_config.NumberColumn('Assessments', width="small"),
                'Avg. Score (%)': st.column_config.NumberColumn('Avg. Score (%)', width="small", format="%.1f%%")
            },
            use_container_width=True,
            hide_index=True
        )

        st.markdown("---")

        # Breakdown by Hierarchy Level per Division
        st.markdown("### 📊 Assessment Level Breakdown by Division")
        st.caption("Shows at which hierarchy level assessments were entered per division")

        # Create pivot table: Division x Hierarchy Level
        level_breakdown = assessments_df.groupby(['DIVISION', 'HIERARCHY_LEVEL']).size().unstack(fill_value=0)

        # Reorder columns to logical hierarchy order
        gpid_level_order = ['Product Group', 'Product Line 1', 'Product Line 2', 'Product Line 3', 'GP ID']
        cid_level_order = ['CID', 'CID Level 1', 'CID Level 2', 'CID Level 3', 'CID Level 4', 'CID Level 5', 'CID Level 6', 'CID Level 7', 'CID Level 8']
        preferred_order = gpid_level_order + cid_level_order + ['Unknown']

        # Reorder columns based on preferred order (only include columns that exist)
        ordered_cols = [col for col in preferred_order if col in level_breakdown.columns]
        # Add any remaining columns not in preferred order
        remaining_cols = [col for col in level_breakdown.columns if col not in ordered_cols]
        level_breakdown = level_breakdown[ordered_cols + remaining_cols]

        # Add total column
        level_breakdown['Total'] = level_breakdown.sum(axis=1)

        # Sort by total descending
        level_breakdown = level_breakdown.sort_values('Total', ascending=False)

        # Reset index to make Division a column
        level_breakdown = level_breakdown.reset_index()

        # Display the breakdown table
        st.dataframe(
            level_breakdown,
            use_container_width=True,
            hide_index=True
        )

        # Show summary by level (across all divisions)
        st.markdown("#### Summary by Hierarchy Level")
        level_totals = assessments_df.groupby('HIERARCHY_LEVEL').size().reset_index(name='Count')
        level_totals = level_totals.sort_values('Count', ascending=False)

        st.dataframe(
            level_totals,
            column_config={
                'HIERARCHY_LEVEL': st.column_config.TextColumn('Hierarchy Level', width="medium"),
                'Count': st.column_config.NumberColumn('Assessments', width="small")
            },
            use_container_width=True,
            hide_index=True
        )

        st.markdown("---")

        # Detailed assessment list
        st.markdown("### 📋 Detailed Assessment List")
        st.caption(f"Showing {len(assessments_df)} confirmed assessment(s)")

        # Configure columns for detailed view
        column_config = {
            'IDENTIFIER': st.column_config.TextColumn('Identifier', width="medium"),
            'HIERARCHY_LEVEL': st.column_config.TextColumn('Level', width="small"),
            'DIVISION': st.column_config.TextColumn('Division', width="small"),
            'CIRCULARITY_SCORE': st.column_config.NumberColumn('Score (%)', width="small", format="%.1f"),
            'KPIS_FULFILLED': st.column_config.NumberColumn('KPIs', width="small"),
            'ASSESSED_BY': st.column_config.TextColumn('Assessor', width="medium"),
            'ASSESSMENT_DATE': st.column_config.DatetimeColumn('Assessed', format="DD/MM/YYYY", width="small"),
            'VALIDATED_BY': st.column_config.TextColumn('Validator', width="medium"),
            'VALIDATION_DATE': st.column_config.DatetimeColumn('Validated', format="DD/MM/YYYY", width="small")
        }

        # Build display columns list (only include columns that exist in DataFrame)
        display_columns = [
            'IDENTIFIER', 'HIERARCHY_LEVEL', 'DIVISION',
            'CIRCULARITY_SCORE', 'KPIS_FULFILLED',
            'ASSESSED_BY', 'ASSESSMENT_DATE',
            'VALIDATED_BY', 'VALIDATION_DATE'
        ]

        # Conditionally add BUSINESS_AREA if it exists (for backward compatibility)
        if 'BUSINESS_AREA' in assessments_df.columns:
            display_columns.insert(4, 'BUSINESS_AREA')  # Insert after DIVISION
            column_config['BUSINESS_AREA'] = st.column_config.TextColumn('Business Area', width="medium")

        # Display detailed list
        st.dataframe(
            assessments_df[display_columns],
            column_config=column_config,
            use_container_width=True,
            hide_index=True
        )

        # Export option
        st.markdown("---")
        if st.button("📥 Export to CSV", help="Download this report as a CSV file"):
            csv = assessments_df.to_csv(index=False)
            st.download_button(
                label="Download CSV",
                data=csv,
                file_name=f"confirmed_assessments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv"
            )

    except Exception as e:
        st.error(f"❌ Error loading confirmed assessments: {str(e)}")
        logger.error("Error in confirmed assessments summary", exception=e)


def render_open_assessments_summary():
    """
    Render open assessments summary report - items pending validation
    Shows overview by Division and hierarchy level
    """
    st.markdown("### ⏳ Open Assessments")

    with st.expander("ℹ️ What does this report show?", expanded=False):
        st.markdown("""
        ### ⏳ Open Assessments Summary

        This report provides an overview of assessments **pending validation**:

        - Shows items from **T_CIRCULARITY_CHANGE_LOG** that are not yet validated
        - Filter by Division or Hierarchy Model
        - View total pending assessments by hierarchy level
        - See who submitted each assessment and when

        **Use this report to:**
        - Track pending submissions waiting for validation
        - See at which hierarchy level assessments were submitted
        - Identify bottlenecks in the validation process
        """)

    st.caption("📊 Data Source: PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG")

    # Get change log service
    change_service = st.session_state.get('change_log_service')
    if not change_service:
        st.error("❌ Change log service not available")
        return

    # Check if user is admin for debug output
    from config import is_current_user_admin
    is_admin = is_current_user_admin()

    try:
        # Load unique divisions for filters
        with st.spinner("Loading filter options..."):
            filter_query = """
            SELECT DISTINCT
                LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4) as DIVISION_CODE
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            JOIN PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS a
                ON cl.IDENTIFIER = COALESCE(a."GP ID", a.CID)
                AND cl.HIERARCHY_MODEL = a.HIERARCHY_MODEL
            WHERE cl.IS_VALIDATED IS NULL
              AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
              AND COALESCE(a.TEMP_DIVISION, a."Division") IS NOT NULL
            ORDER BY DIVISION_CODE
            """

            filter_df = change_service.session.sql(filter_query).to_pandas()

        if filter_df.empty:
            st.info("📋 No open assessments found")
            return

        # Filters section
        st.markdown("### 🔍 Filter Options")
        col1, col2 = st.columns(2)

        with col1:
            # Hierarchy model filter
            hierarchy_model = st.selectbox(
                "📐 Hierarchy Model",
                options=["All", "Product Line (GPID)", "Offering Tree (CID)"],
                help="Filter by hierarchy model",
                key="open_assessments_hierarchy"
            )

        with col2:
            # Division filter
            division_options = ["All Divisions"] + sorted(filter_df['DIVISION_CODE'].dropna().unique().tolist())
            selected_division = st.selectbox(
                "🏢 Filter by Division",
                options=division_options,
                help="Filter by division (4-letter code)",
                key="open_assessments_division"
            )

        # Build query with filters
        where_clauses = ["cl.IS_VALIDATED IS NULL", "(cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)"]

        if hierarchy_model != "All":
            where_clauses.append(f"cl.HIERARCHY_MODEL = '{hierarchy_model}'")

        if selected_division != "All Divisions":
            where_clauses.append(f"LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a.\"Division\")), 4) = '{selected_division}'")

        where_clause = " AND ".join(where_clauses)

        # Load button - don't auto-load large dataset
        st.markdown("---")
        col_load, col_refresh = st.columns([1, 1])
        with col_load:
            load_button = st.button(
                "⏳ Load Open Assessments",
                key="load_open_assessments",
                type="primary",
                help="Click to load pending assessments with selected filters"
            )
        with col_refresh:
            refresh_button = st.button(
                "🔄 Refresh Data",
                key="refresh_open_assessments",
                help="Clear cache and reload data"
            )

        # Track if data should be loaded
        if 'open_assessments_loaded' not in st.session_state:
            st.session_state.open_assessments_loaded = False
        if 'open_assessments_filters' not in st.session_state:
            st.session_state.open_assessments_filters = {}

        # Check if filters changed
        current_filters = {'hierarchy': hierarchy_model, 'division': selected_division}
        filters_changed = st.session_state.open_assessments_filters != current_filters

        if refresh_button:
            st.session_state.open_assessments_loaded = False
            st.session_state.open_assessments_filters = {}
            st.rerun()

        if load_button:
            st.session_state.open_assessments_loaded = True
            st.session_state.open_assessments_filters = current_filters

        # Only load data if button was clicked
        if not st.session_state.open_assessments_loaded:
            st.info("👆 Select filters above and click **Load Open Assessments** to view data")
            return

        # Warn if filters changed since last load
        if filters_changed and st.session_state.open_assessments_loaded:
            st.warning("⚠️ Filters have changed. Click **Load Open Assessments** to update results.")

        # Get open assessments summary with proposed scores
        with st.spinner("Loading open assessments..."):
            # Query to get pending items with proposed KPI scores calculated from changelog
            summary_query = f"""
            WITH pending_items AS (
                SELECT DISTINCT
                    cl.HIERARCHY_MODEL,
                    cl.HIERARCHY_LEVEL,
                    cl.IDENTIFIER,
                    LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4) as DIVISION,
                    cl.USER_EMAIL as SUBMITTED_BY,
                    MIN(cl.CHANGE_TIMESTAMP) as FIRST_SUBMITTED,
                    MAX(cl.CHANGE_TIMESTAMP) as LAST_UPDATED,
                    COUNT(*) as PENDING_CHANGES
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
                JOIN PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS a
                    ON cl.IDENTIFIER = COALESCE(a."GP ID", a.CID)
                    AND cl.HIERARCHY_MODEL = a.HIERARCHY_MODEL
                WHERE {where_clause}
                GROUP BY
                    cl.HIERARCHY_MODEL,
                    cl.HIERARCHY_LEVEL,
                    cl.IDENTIFIER,
                    LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4),
                    cl.USER_EMAIL
            ),
            -- Get latest KPI values from changelog for each identifier
            latest_kpis AS (
                SELECT
                    cl.IDENTIFIER,
                    cl.HIERARCHY_MODEL,
                    MAX(CASE WHEN cl.FIELD_UPDATED = 'KPI1_Design' THEN cl.NEW_VALUE END) as KPI1,
                    MAX(CASE WHEN cl.FIELD_UPDATED = 'KPI2_Sourcing' THEN cl.NEW_VALUE END) as KPI2,
                    MAX(CASE WHEN cl.FIELD_UPDATED = 'KPI3_Wastetolandfill' THEN cl.NEW_VALUE END) as KPI3,
                    MAX(CASE WHEN cl.FIELD_UPDATED = 'KPI4_PackagingandLogistics' THEN cl.NEW_VALUE END) as KPI4,
                    MAX(CASE WHEN cl.FIELD_UPDATED = 'KPI5_Efficiency' THEN cl.NEW_VALUE END) as KPI5,
                    MAX(CASE WHEN cl.FIELD_UPDATED = 'KPI6_Lifetime' THEN cl.NEW_VALUE END) as KPI6,
                    MAX(CASE WHEN cl.FIELD_UPDATED = 'KPI7_Takeback' THEN cl.NEW_VALUE END) as KPI7,
                    MAX(CASE WHEN cl.FIELD_UPDATED = 'KPI8_Recycling' THEN cl.NEW_VALUE END) as KPI8
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
                WHERE cl.IS_VALIDATED IS NULL
                  AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
                GROUP BY cl.IDENTIFIER, cl.HIERARCHY_MODEL
            ),
            -- Calculate proposed score from KPI values
            proposed_scores AS (
                SELECT
                    lk.IDENTIFIER,
                    lk.HIERARCHY_MODEL,
                    -- Count fulfilled KPIs (value = 1 or 'true' or '"1"')
                    (CASE WHEN lk.KPI1 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                     CASE WHEN lk.KPI2 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                     CASE WHEN lk.KPI3 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                     CASE WHEN lk.KPI4 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                     CASE WHEN lk.KPI5 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                     CASE WHEN lk.KPI6 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                     CASE WHEN lk.KPI7 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                     CASE WHEN lk.KPI8 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END) as PROPOSED_KPIS,
                    -- Calculate score as percentage (KPIs fulfilled / 8 * 100)
                    ROUND(
                        (CASE WHEN lk.KPI1 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                         CASE WHEN lk.KPI2 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                         CASE WHEN lk.KPI3 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                         CASE WHEN lk.KPI4 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                         CASE WHEN lk.KPI5 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                         CASE WHEN lk.KPI6 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                         CASE WHEN lk.KPI7 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END +
                         CASE WHEN lk.KPI8 IN ('1', 'true', '"1"', '1.0') THEN 1 ELSE 0 END) / 8.0 * 100,
                    1) as PROPOSED_SCORE
                FROM latest_kpis lk
            )
            SELECT
                pi.HIERARCHY_MODEL,
                pi.HIERARCHY_LEVEL,
                pi.IDENTIFIER,
                pi.DIVISION,
                COALESCE(ps.PROPOSED_KPIS, 0) as PROPOSED_KPIS,
                COALESCE(ps.PROPOSED_SCORE, 0) as PROPOSED_SCORE,
                pi.PENDING_CHANGES,
                pi.SUBMITTED_BY,
                pi.FIRST_SUBMITTED,
                pi.LAST_UPDATED
            FROM pending_items pi
            LEFT JOIN proposed_scores ps
                ON pi.IDENTIFIER = ps.IDENTIFIER
                AND pi.HIERARCHY_MODEL = ps.HIERARCHY_MODEL
            ORDER BY pi.DIVISION, pi.IDENTIFIER
            """

            assessments_df = change_service.session.sql(summary_query).to_pandas()

        if assessments_df.empty:
            filter_text = f" for {selected_division}" if selected_division != "All Divisions" else ""
            st.info(f"📋 No open assessments found{filter_text}")
            return

        # Display metrics
        st.markdown("---")
        st.markdown("### 📈 Summary Metrics")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            total_assessments = len(assessments_df)
            st.metric(
                "⏳ Open Assessments",
                total_assessments,
                help="Total number of assessments pending validation"
            )

        with col2:
            unique_identifiers = assessments_df['IDENTIFIER'].nunique()
            st.metric(
                "🏭 Unique Identifiers",
                unique_identifiers,
                help="Unique identifiers with pending changes"
            )

        with col3:
            total_changes = assessments_df['PENDING_CHANGES'].sum()
            st.metric(
                "📝 Pending Changes",
                int(total_changes),
                help="Total number of field changes waiting for validation"
            )

        with col4:
            divisions_covered = assessments_df['DIVISION'].nunique()
            st.metric(
                "🏢 Divisions",
                divisions_covered,
                help="Number of divisions with open assessments"
            )

        st.markdown("---")

        # Breakdown by Division
        st.markdown("### 🏢 Breakdown by Division")

        division_summary = assessments_df.groupby('DIVISION').agg({
            'IDENTIFIER': 'count',
            'PENDING_CHANGES': 'sum'
        }).reset_index()
        division_summary.columns = ['Division', 'Assessment Count', 'Pending Changes']
        division_summary = division_summary.sort_values('Assessment Count', ascending=False)

        st.dataframe(
            division_summary,
            column_config={
                'Division': st.column_config.TextColumn('Division', width="medium"),
                'Assessment Count': st.column_config.NumberColumn('Assessments', width="small"),
                'Pending Changes': st.column_config.NumberColumn('Changes', width="small")
            },
            use_container_width=True,
            hide_index=True
        )

        st.markdown("---")

        # Breakdown by Hierarchy Level per Division
        st.markdown("### 📊 Assessment Level Breakdown by Division")
        st.caption("Shows at which hierarchy level assessments were submitted per division")

        # Create pivot table: Division x Hierarchy Level
        if 'HIERARCHY_LEVEL' in assessments_df.columns and assessments_df['HIERARCHY_LEVEL'].notna().any():
            level_breakdown = assessments_df.groupby(['DIVISION', 'HIERARCHY_LEVEL']).size().unstack(fill_value=0)

            # Reorder columns to logical hierarchy order
            gpid_level_order = ['Product Group', 'Product Line 1', 'Product Line 2', 'Product Line 3', 'GP ID']
            cid_level_order = ['CID', 'CID Level 1', 'CID Level 2', 'CID Level 3', 'CID Level 4', 'CID Level 5', 'CID Level 6', 'CID Level 7', 'CID Level 8']
            preferred_order = gpid_level_order + cid_level_order + ['Unknown']

            # Reorder columns based on preferred order (only include columns that exist)
            ordered_cols = [col for col in preferred_order if col in level_breakdown.columns]
            remaining_cols = [col for col in level_breakdown.columns if col not in ordered_cols]
            level_breakdown = level_breakdown[ordered_cols + remaining_cols]

            # Add total column
            level_breakdown['Total'] = level_breakdown.sum(axis=1)

            # Sort by total descending
            level_breakdown = level_breakdown.sort_values('Total', ascending=False)

            # Reset index to make Division a column
            level_breakdown = level_breakdown.reset_index()

            st.dataframe(
                level_breakdown,
                use_container_width=True,
                hide_index=True
            )

            # Show summary by level (across all divisions)
            st.markdown("#### Summary by Hierarchy Level")
            level_totals = assessments_df.groupby('HIERARCHY_LEVEL').size().reset_index(name='Count')
            level_totals = level_totals.sort_values('Count', ascending=False)

            st.dataframe(
                level_totals,
                column_config={
                    'HIERARCHY_LEVEL': st.column_config.TextColumn('Hierarchy Level', width="medium"),
                    'Count': st.column_config.NumberColumn('Assessments', width="small")
                },
                use_container_width=True,
                hide_index=True
            )
        else:
            st.info("No hierarchy level information available for breakdown")

        st.markdown("---")

        # Detailed assessment list
        st.markdown("### 📋 Detailed Open Assessments List")
        st.caption(f"Showing {len(assessments_df)} open assessment(s)")

        # Configure columns for detailed view
        column_config = {
            'IDENTIFIER': st.column_config.TextColumn('Identifier', width="medium"),
            'HIERARCHY_LEVEL': st.column_config.TextColumn('Level', width="small"),
            'DIVISION': st.column_config.TextColumn('Division', width="small"),
            'PROPOSED_SCORE': st.column_config.NumberColumn('Proposed Score (%)', width="small", format="%.1f"),
            'PROPOSED_KPIS': st.column_config.NumberColumn('Proposed KPIs', width="small"),
            'PENDING_CHANGES': st.column_config.NumberColumn('Changes', width="small"),
            'SUBMITTED_BY': st.column_config.TextColumn('Submitted By', width="medium"),
            'FIRST_SUBMITTED': st.column_config.DatetimeColumn('First Submitted', format="DD/MM/YYYY", width="small"),
            'LAST_UPDATED': st.column_config.DatetimeColumn('Last Updated', format="DD/MM/YYYY", width="small")
        }

        # Build display columns list
        display_columns = [
            'IDENTIFIER', 'HIERARCHY_LEVEL', 'DIVISION',
            'PROPOSED_SCORE', 'PROPOSED_KPIS', 'PENDING_CHANGES',
            'SUBMITTED_BY', 'FIRST_SUBMITTED', 'LAST_UPDATED'
        ]

        # Filter to only columns that exist
        display_columns = [col for col in display_columns if col in assessments_df.columns]

        st.dataframe(
            assessments_df[display_columns],
            column_config=column_config,
            use_container_width=True,
            hide_index=True
        )

        # Export option
        st.markdown("---")
        if st.button("📥 Export to CSV", help="Download this report as a CSV file", key="export_open_assessments"):
            csv = assessments_df.to_csv(index=False)
            st.download_button(
                label="Download CSV",
                data=csv,
                file_name=f"open_assessments_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                mime="text/csv"
            )

    except Exception as e:
        st.error(f"❌ Error loading open assessments: {str(e)}")
        logger.error("Error in open assessments summary", exception=e)


def render_aggregated_assessment_report():
    """
    Render aggregated assessment report with user-selectable hierarchy level.
    Aggregates child assessments to parent levels (e.g., GP IDs → PL3, PL3 → PL2).
    """
    st.markdown("### 🔄 Aggregated Assessment Report")
    st.caption("View assessments aggregated at your chosen hierarchy level")

    # Get data service
    data_service = st.session_state.get('data_service')
    if not data_service:
        st.error("Data service not available")
        return

    # Hierarchy selection
    col1, col2 = st.columns(2)

    with col1:
        hierarchy_model = st.selectbox(
            "Hierarchy Model",
            ["Product Line (GPID)", "Offering Tree (CID)"],
            key="aggregated_hierarchy_model"
        )

    with col2:
        if hierarchy_model == "Product Line (GPID)":
            aggregation_levels = ["Product Group", "Product Line 1", "Product Line 2", "Product Line 3", "GP ID"]
        else:
            aggregation_levels = ["CID"]  # CID doesn't have multiple levels like GPID

        selected_level = st.selectbox(
            "View Aggregated At Level",
            aggregation_levels,
            key="aggregated_level"
        )

    # Division filter
    division_filter = st.text_input(
        "Filter by Division (optional)",
        placeholder="e.g., ELSB, MOIM",
        key="aggregated_division_filter"
    )

    # Load button
    if st.button("📊 Load Aggregated Report", type="primary"):
        with st.spinner("Aggregating assessments..."):
            try:
                # Build aggregation query
                aggregated_df = get_aggregated_assessments(
                    data_service,
                    hierarchy_model,
                    selected_level,
                    division_filter if division_filter else None
                )

                if aggregated_df.empty:
                    st.info("No assessments found for the selected criteria")
                    return

                # Display summary metrics
                st.markdown("### 📈 Summary")
                col1, col2, col3, col4 = st.columns(4)

                with col1:
                    total_assessments = len(aggregated_df)
                    st.metric("Total Identifiers", total_assessments)

                with col2:
                    avg_score = aggregated_df['AVG_SCORE'].mean()
                    st.metric("Average Score", f"{avg_score:.1f}%")

                with col3:
                    avg_kpis = aggregated_df['AVG_KPIS_FULFILLED'].mean()
                    st.metric("Avg KPIs Fulfilled", f"{avg_kpis:.1f}/8")

                with col4:
                    child_count = aggregated_df['CHILD_COUNT'].sum()
                    st.metric("Total Child Assessments", int(child_count))

                st.markdown("---")

                # Display detailed table
                st.markdown("### 📋 Aggregated Assessments")
                st.caption(f"Showing {len(aggregated_df)} identifier(s) at {selected_level} level")

                # Configure columns
                column_config = {
                    'IDENTIFIER': st.column_config.TextColumn('Identifier', width="medium"),
                    'DIVISION': st.column_config.TextColumn('Division', width="small"),
                    'AVG_SCORE': st.column_config.NumberColumn('Avg Score (%)', format="%.1f", width="small"),
                    'AVG_KPIS_FULFILLED': st.column_config.NumberColumn('Avg KPIs', format="%.1f", width="small"),
                    'CHILD_COUNT': st.column_config.NumberColumn('Child Count', width="small"),
                    'MOST_RECENT_DATE': st.column_config.DatetimeColumn('Most Recent', format="DD/MM/YYYY", width="medium")
                }

                display_columns = ['IDENTIFIER', 'DIVISION', 'AVG_SCORE', 'AVG_KPIS_FULFILLED', 'CHILD_COUNT', 'MOST_RECENT_DATE']

                st.dataframe(
                    aggregated_df[display_columns],
                    column_config=column_config,
                    use_container_width=True,
                    hide_index=True
                )

                # Export option
                st.markdown("---")
                if st.button("📥 Export to CSV"):
                    csv = aggregated_df.to_csv(index=False)
                    st.download_button(
                        label="Download CSV",
                        data=csv,
                        file_name=f"aggregated_assessments_{selected_level}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                        mime="text/csv"
                    )

            except Exception as e:
                st.error(f"❌ Error loading aggregated report: {str(e)}")
                logger.error("Error in aggregated assessment report", exception=e)


def get_aggregated_assessments(data_service, hierarchy_model, aggregation_level, division_filter=None):
    """
    Query and aggregate assessments at the selected hierarchy level.

    Args:
        data_service: Data service instance
        hierarchy_model: 'Product Line (GPID)' or 'Offering Tree (CID)'
        aggregation_level: Level to aggregate at (e.g., 'Product Line 3', 'GP ID')
        division_filter: Optional division code filter

    Returns:
        DataFrame with aggregated assessment data
    """
    # Map level to column name
    if hierarchy_model == "Offering Tree (CID)":
        level_column = '"CID"'
    else:  # Product Line (GPID)
        level_column_map = {
            "Product Group": '"Product Group"',
            "Product Line 1": '"Product Line 1 Code"',
            "Product Line 2": '"Product Line 2 Code"',
            "Product Line 3": '"Product Line 3 Code"',
            "GP ID": '"GP ID"'
        }
        level_column = level_column_map.get(aggregation_level, '"GP ID"')

    # Build WHERE clause
    where_conditions = [
        f"HIERARCHY_MODEL = '{hierarchy_model}'",
        f"{level_column} IS NOT NULL"
    ]

    if division_filter:
        where_conditions.append(f"LEFT(COALESCE(TEMP_DIVISION, \"Division\"), 4) = '{division_filter[:4]}'")

    where_clause = " AND ".join(where_conditions)

    # Build aggregation query
    query = f"""
    SELECT
        {level_column} as IDENTIFIER,
        LEFT(COALESCE(TEMP_DIVISION, "Division"), 4) as DIVISION,
        AVG("KPI_Ratio" * 100) as AVG_SCORE,
        AVG("KPIs_fulfilled") as AVG_KPIS_FULFILLED,
        COUNT(*) as CHILD_COUNT,
        MAX(ASSESSMENT_DATE) as MOST_RECENT_DATE,
        MAX(ASSESSED_BY) as ASSESSED_BY
    FROM PERSISTENT_CIRCULARITY.V_CONFIRMED_ASSESSMENTS_WITH_RLS
    WHERE {where_clause}
    GROUP BY {level_column}, LEFT(COALESCE(TEMP_DIVISION, "Division"), 4)
    ORDER BY DIVISION, IDENTIFIER
    """

    try:
        result_df = data_service.session.sql(query).to_pandas()
        return result_df
    except Exception as e:
        logger.error(f"Error executing aggregated query", exception=e)
        raise


# =============================================================================
# NEW REPORTS - CONSOLIDATED USER REPORTS
# =============================================================================

def render_my_dashboard():
    """Render personal dashboard combining submissions and coverage."""
    st.markdown("### 📋 My Dashboard")

    st.info("""
    **Your personal assessment dashboard.**

    View your submission history, validation status, and product coverage in one place.
    """)

    # Check for reports service
    if 'reports_service' not in st.session_state:
        st.warning("Reports service not initialized. Please refresh the page.")
        return

    current_user = st.session_state.get('username', '')
    if not current_user:
        st.warning("Unable to determine current user.")
        return

    # Filters
    filters = _render_report_filters(
        show_division=True,
        show_date_range=True,
        key_prefix="my_dashboard",
        default_days=90
    )

    # Load button
    if not st.button("📊 Load My Dashboard", key="load_my_dashboard"):
        st.info("👆 Click the button above to load your dashboard.")
        return

    reports_service = st.session_state.reports_service

    # Load both datasets
    with st.spinner("Loading your dashboard..."):
        submissions_df = reports_service.get_user_submission_history(
            user_email=current_user,
            days_back=int(filters.get('days_back', 90)),
            division=filters.get('division')
        )
        coverage_df = reports_service.get_user_product_coverage(
            user_email=current_user,
            division=filters.get('division')
        )

    # === Section 1: Submission Summary ===
    st.markdown("#### Submission Summary")

    if not submissions_df.empty:
        total = len(submissions_df)
        approved = len(submissions_df[submissions_df['STATUS'] == 'APPROVED'])
        pending = len(submissions_df[submissions_df['STATUS'] == 'PENDING'])
        rejected = len(submissions_df[submissions_df['STATUS'] == 'REJECTED'])

        _render_metrics_row({
            "Total Submissions": total,
            "Approved": approved,
            "Pending": pending,
            "Rejected": rejected
        })

        # Show pending validation details if any
        if pending > 0 and 'change_log_service' in st.session_state:
            with st.expander(f"View {pending} Pending Item(s)", expanded=False):
                try:
                    change_service = st.session_state.change_log_service
                    pending_items = change_service.get_items_pending_validation_fast(user_email=current_user)

                    if not pending_items.empty:
                        for idx, row in pending_items.iterrows():
                            hierarchy_model = row.get('HIERARCHY_MODEL', 'Unknown')
                            hierarchy_level = row.get('HIERARCHY_LEVEL', 'Unknown')
                            identifier = row.get('IDENTIFIER', 'Unknown')
                            pending_changes = row.get('PENDING_CHANGES', 0)
                            model_label = "CID" if "CID" in hierarchy_model else "GPID"
                            st.markdown(f"- **{identifier}** ({model_label} - {hierarchy_level}) - {pending_changes} change(s)")
                except Exception:
                    pass
    else:
        st.info("No submissions found for the selected period.")

    st.markdown("---")

    # === Section 2: Coverage by Division ===
    st.markdown("#### Coverage by Division")

    if not coverage_df.empty:
        total_gpids = coverage_df['TOTAL_GPIDS'].sum()
        total_approved = coverage_df['APPROVED_COUNT'].sum()
        overall_coverage = (total_approved / total_gpids * 100) if total_gpids > 0 else 0

        col1, col2 = st.columns([1, 2])
        with col1:
            st.metric("Overall Coverage", f"{overall_coverage:.1f}%")
            st.caption(f"{int(total_approved)} of {int(total_gpids)} GP IDs")

        with col2:
            # Show coverage bar chart
            if len(coverage_df) > 0:
                chart_df = coverage_df[['DIVISION', 'COVERAGE_PCT']].set_index('DIVISION')
                st.bar_chart(chart_df, height=150)
    else:
        st.info("No coverage data found.")

    st.markdown("---")

    # === Section 3: Submission Details (expandable) ===
    if not submissions_df.empty:
        with st.expander(f"Submission Details ({len(submissions_df)} items)", expanded=False):
            column_config = {
                'IDENTIFIER': st.column_config.TextColumn('Identifier', width='medium'),
                'HIERARCHY_LEVEL': st.column_config.TextColumn('Level', width='small'),
                'DIVISION': st.column_config.TextColumn('Division', width='small'),
                'SUBMISSION_DATE': st.column_config.DatetimeColumn('Submitted', format='YYYY-MM-DD'),
                'STATUS': st.column_config.TextColumn('Status', width='small'),
                'VALIDATOR': st.column_config.TextColumn('Validator', width='medium'),
            }

            # Select subset of columns for cleaner display
            display_cols = ['IDENTIFIER', 'HIERARCHY_LEVEL', 'DIVISION', 'SUBMISSION_DATE', 'STATUS', 'VALIDATOR']
            display_df = submissions_df[[c for c in display_cols if c in submissions_df.columns]]

            _render_data_table_with_export(
                display_df,
                column_config,
                f"my_submissions_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            )

    # === Section 4: Coverage Details (expandable) ===
    if not coverage_df.empty:
        with st.expander(f"Coverage Details ({len(coverage_df)} divisions)", expanded=False):
            column_config = {
                'DIVISION': st.column_config.TextColumn('Division', width='small'),
                'TOTAL_GPIDS': st.column_config.NumberColumn('Total GP IDs', width='small'),
                'APPROVED_COUNT': st.column_config.NumberColumn('Approved', width='small'),
                'PENDING_COUNT': st.column_config.NumberColumn('Pending', width='small'),
                'NOT_STARTED_COUNT': st.column_config.NumberColumn('Not Started', width='small'),
                'COVERAGE_PCT': st.column_config.NumberColumn('Coverage %', format="%.1f%%", width='small'),
            }

            _render_data_table_with_export(
                coverage_df,
                column_config,
                f"my_coverage_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            )


# Keep old functions as aliases for backwards compatibility (can remove later)
def render_my_submissions_history():
    """Deprecated - redirects to My Dashboard."""
    render_my_dashboard()


def render_my_products_coverage():
    """Deprecated - redirects to My Dashboard."""
    render_my_dashboard()


# =============================================================================
# NEW REPORTS - GENERAL REPORTS (kept for now, can be merged into Division Overview)
# =============================================================================

def render_kpi_compliance_summary():
    """Render KPI compliance summary report."""
    st.markdown("### 🎯 KPI Compliance Summary")

    st.info("""
    **KPI compliance breakdown by division.**

    This report shows the percentage of approved assessments that meet each KPI
    (KPI 1-7) across divisions.
    """)

    # Check for reports service
    if 'reports_service' not in st.session_state:
        st.warning("Reports service not initialized. Please refresh the page.")
        return

    # Filters
    filters = _render_report_filters(
        show_division=True,
        show_date_range=False,
        key_prefix="kpi_compliance"
    )

    # Load button
    if not st.button("📊 Load KPI Compliance", key="load_kpi_compliance"):
        st.info("👆 Click the button above to load KPI compliance data.")
        return

    with st.spinner("Loading KPI compliance data..."):
        reports_service = st.session_state.reports_service
        df = reports_service.get_kpi_compliance_summary(
            division=filters.get('division')
        )

    if df.empty:
        st.info("No KPI compliance data found for the selected filters.")
        return

    # Overall KPI compliance
    st.markdown("#### Overall KPI Compliance")

    kpi_summary = df.groupby('KPI_NAME').agg({
        'MET_COUNT': 'sum',
        'TOTAL_ASSESSED': 'sum'
    }).reset_index()
    kpi_summary['COMPLIANCE_PCT'] = (kpi_summary['MET_COUNT'] / kpi_summary['TOTAL_ASSESSED'] * 100).round(1)

    # Show as horizontal metrics
    cols = st.columns(min(len(kpi_summary), 4))
    for idx, row in kpi_summary.iterrows():
        with cols[idx % 4]:
            kpi_short = row['KPI_NAME'].split(' - ')[0]  # Get just "KPI 1", "KPI 2", etc.
            st.metric(kpi_short, f"{row['COMPLIANCE_PCT']:.1f}%")

    st.markdown("---")
    st.markdown("#### Detailed Breakdown by Division")

    # Data table
    column_config = {
        'DIVISION': st.column_config.TextColumn('Division', width='small'),
        'KPI_NAME': st.column_config.TextColumn('KPI', width='large'),
        'MET_COUNT': st.column_config.NumberColumn('Met', width='small'),
        'NOT_MET_COUNT': st.column_config.NumberColumn('Not Met', width='small'),
        'TOTAL_ASSESSED': st.column_config.NumberColumn('Total', width='small'),
        'COMPLIANCE_PCT': st.column_config.NumberColumn('Compliance %', format="%.1f%%", width='small'),
    }

    _render_data_table_with_export(
        df,
        column_config,
        f"kpi_compliance_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    )


def render_score_distribution():
    """Render score distribution report."""
    st.markdown("### 📉 Score Distribution")

    st.info("""
    **Distribution of circularity scores across divisions.**

    This report shows how approved assessments are distributed across score ranges.
    """)

    # Check for reports service
    if 'reports_service' not in st.session_state:
        st.warning("Reports service not initialized. Please refresh the page.")
        return

    # Filters
    filters = _render_report_filters(
        show_division=True,
        show_date_range=False,
        key_prefix="score_dist"
    )

    # Load button
    if not st.button("📊 Load Score Distribution", key="load_score_dist"):
        st.info("👆 Click the button above to load score distribution data.")
        return

    with st.spinner("Loading score distribution..."):
        reports_service = st.session_state.reports_service
        df = reports_service.get_score_distribution(
            division=filters.get('division')
        )

    if df.empty:
        st.info("No score distribution data found for the selected filters.")
        return

    # Overall distribution
    st.markdown("#### Overall Score Distribution")

    overall_dist = df.groupby('SCORE_BUCKET').agg({
        'COUNT': 'sum'
    }).reset_index()
    total_count = overall_dist['COUNT'].sum()
    overall_dist['PCT'] = (overall_dist['COUNT'] / total_count * 100).round(1)

    # Display as bar chart
    chart_data = overall_dist.set_index('SCORE_BUCKET')['COUNT']
    st.bar_chart(chart_data)

    st.markdown("---")
    st.markdown("#### Breakdown by Division")

    # Data table (remove BUCKET_ORDER column if present)
    display_df = df.drop(columns=['BUCKET_ORDER'], errors='ignore')

    column_config = {
        'DIVISION': st.column_config.TextColumn('Division', width='small'),
        'SCORE_BUCKET': st.column_config.TextColumn('Score Range', width='medium'),
        'COUNT': st.column_config.NumberColumn('Count', width='small'),
        'PCT_OF_DIVISION': st.column_config.NumberColumn('% of Division', format="%.1f%%", width='small'),
    }

    _render_data_table_with_export(
        display_df,
        column_config,
        f"score_distribution_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    )


# =============================================================================
# NEW REPORTS - CONSOLIDATED VALIDATOR REPORTS
# =============================================================================

def render_validation_queue():
    """Render consolidated validation queue report for validators."""
    st.markdown("### ⏳ Validation Queue")

    st.info("""
    **Validation queue and analysis.**

    View pending items by submitter, aging analysis, and rejection patterns
    to manage your validation workload effectively.
    """)

    # Check for reports service
    if 'reports_service' not in st.session_state:
        st.warning("Reports service not initialized. Please refresh the page.")
        return

    # Filters
    filters = _render_report_filters(
        show_division=True,
        show_date_range=True,
        key_prefix="val_queue",
        default_days=90
    )

    # Load button
    if not st.button("📊 Load Validation Queue", key="load_val_queue"):
        st.info("👆 Click the button above to load validation queue data.")
        return

    reports_service = st.session_state.reports_service

    # Load both datasets
    with st.spinner("Loading validation data..."):
        workload_df = reports_service.get_validation_workload(
            division=filters.get('division')
        )
        rejection_df = reports_service.get_rejection_analysis(
            division=filters.get('division'),
            days_back=int(filters.get('days_back', 90))
        )

    # === Section 1: Pending Workload ===
    st.markdown("#### Pending Items")

    if not workload_df.empty:
        total_pending = workload_df['PENDING_ITEMS'].sum()
        unique_submitters = len(workload_df)
        max_wait = workload_df['OLDEST_ITEM_DAYS'].max()
        avg_wait = workload_df['AVG_WAIT_DAYS'].mean()

        _render_metrics_row({
            "Total Pending": int(total_pending),
            "Submitters": unique_submitters,
            "Oldest (days)": int(max_wait),
            "Avg Wait (days)": round(avg_wait, 1)
        })

        # Workload table in expander
        with st.expander(f"Pending by Submitter ({len(workload_df)} submitters)", expanded=True):
            column_config = {
                'SUBMITTED_BY': st.column_config.TextColumn('Submitted By', width='large'),
                'PENDING_ITEMS': st.column_config.NumberColumn('Pending', width='small'),
                'OLDEST_ITEM_DAYS': st.column_config.NumberColumn('Oldest (days)', width='small'),
                'AVG_WAIT_DAYS': st.column_config.NumberColumn('Avg Wait', format="%.1f", width='small'),
                'DIVISION_BREAKDOWN': st.column_config.TextColumn('Divisions', width='medium'),
            }
            _render_data_table_with_export(
                workload_df,
                column_config,
                f"validation_workload_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                height=250
            )
    else:
        st.success("No pending items awaiting validation!")

    st.markdown("---")

    # === Section 2: Rejection Patterns ===
    st.markdown("#### Rejection Patterns")

    if not rejection_df.empty:
        total_rejections = rejection_df['REJECTION_COUNT'].sum()
        most_rejected = rejection_df.iloc[0]['FIELD_UPDATED'] if len(rejection_df) > 0 else 'N/A'

        col1, col2 = st.columns(2)
        with col1:
            st.metric("Total Rejections", int(total_rejections))
        with col2:
            st.metric("Most Rejected Field", most_rejected)

        # Rejection table in expander
        with st.expander(f"Rejection Details ({len(rejection_df)} fields)", expanded=False):
            column_config = {
                'FIELD_UPDATED': st.column_config.TextColumn('Field', width='medium'),
                'REJECTION_COUNT': st.column_config.NumberColumn('Rejections', width='small'),
                'UNIQUE_IDENTIFIERS': st.column_config.NumberColumn('Items', width='small'),
                'COMMON_REASON': st.column_config.TextColumn('Common Reason', width='large'),
            }
            _render_data_table_with_export(
                rejection_df,
                column_config,
                f"rejection_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                height=250
            )
    else:
        st.success("No rejections in the selected period!")


# Keep old functions as aliases for backwards compatibility
def render_validation_workload():
    """Deprecated - redirects to Validation Queue."""
    render_validation_queue()


def render_rejection_analysis():
    """Deprecated - redirects to Validation Queue."""
    render_validation_queue()


# =============================================================================
# NEW REPORTS - ADMIN/AUDITOR REPORTS
# =============================================================================

def render_assessment_completeness():
    """Render assessment completeness report for admins."""
    st.markdown("### 📊 Assessment Completeness")

    st.info("""
    **Assessment completeness by division.**

    This report shows the percentage of GP IDs with complete (approved),
    partial, or no assessments in each division.
    """)

    # Check for reports service
    if 'reports_service' not in st.session_state:
        st.warning("Reports service not initialized. Please refresh the page.")
        return

    # Filters
    filters = _render_report_filters(
        show_division=True,
        show_date_range=False,
        key_prefix="completeness"
    )

    # Load button
    if not st.button("📊 Load Completeness Report", key="load_completeness"):
        st.info("👆 Click the button above to load assessment completeness data.")
        return

    with st.spinner("Loading completeness data..."):
        reports_service = st.session_state.reports_service
        df = reports_service.get_assessment_completeness(
            division=filters.get('division')
        )

    if df.empty:
        st.info("No completeness data found for the selected filters.")
        return

    # Overall metrics
    st.markdown("#### Overall Completeness")
    total_gpids = df['TOTAL_GPIDS'].sum()
    total_complete = df['COMPLETE_COUNT'].sum()
    total_partial = df['PARTIAL_COUNT'].sum()
    total_not_started = df['NOT_STARTED_COUNT'].sum()
    overall_pct = (total_complete / total_gpids * 100) if total_gpids > 0 else 0

    _render_metrics_row({
        "Total GP IDs": int(total_gpids),
        "Complete": int(total_complete),
        "Partial": int(total_partial),
        "Not Started": int(total_not_started)
    })

    st.markdown(f"**Overall Completeness: {overall_pct:.1f}%**")
    st.progress(overall_pct / 100)

    st.markdown("---")

    # Data table
    column_config = {
        'DIVISION': st.column_config.TextColumn('Division', width='small'),
        'TOTAL_GPIDS': st.column_config.NumberColumn('Total GP IDs', width='small'),
        'COMPLETE_COUNT': st.column_config.NumberColumn('Complete', width='small'),
        'PARTIAL_COUNT': st.column_config.NumberColumn('Partial', width='small'),
        'NOT_STARTED_COUNT': st.column_config.NumberColumn('Not Started', width='small'),
        'COMPLETENESS_PCT': st.column_config.NumberColumn('Completeness %', format="%.1f%%", width='small'),
    }

    _render_data_table_with_export(
        df,
        column_config,
        f"assessment_completeness_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
        show_chart=True,
        chart_columns=['DIVISION', 'COMPLETENESS_PCT']
    )


def render_audit_trail():
    """Render consolidated audit trail report for admins."""
    st.markdown("### 📅 Audit Trail")

    st.info("""
    **Complete audit trail for data changes.**

    Look up change history for any identifier, or view superseded values across your division.
    """)

    # Check for reports service
    if 'reports_service' not in st.session_state:
        st.warning("Reports service not initialized. Please refresh the page.")
        return

    reports_service = st.session_state.reports_service

    # Two modes: Identifier lookup OR Superseded values overview
    mode = st.radio(
        "Select mode:",
        ["Identifier Lookup", "Superseded Values Overview"],
        horizontal=True,
        key="audit_trail_mode"
    )

    if mode == "Identifier Lookup":
        # === Identifier Lookup Mode ===
        col1, col2 = st.columns([2, 1])
        with col1:
            identifier = st.text_input(
                "Enter Identifier",
                placeholder="e.g., 12345 or 9AAF123456",
                key="audit_identifier"
            )
        with col2:
            hierarchy_model = st.selectbox(
                "Hierarchy Model",
                ["All", "Product Line (GPID)", "Offering Tree (CID)"],
                key="audit_hierarchy"
            )

        if not identifier:
            st.info("👆 Enter an identifier above to view its change history.")
            return

        if not st.button("📊 Load Audit Trail", key="load_audit_trail"):
            st.info("👆 Click the button above to load the audit trail.")
            return

        with st.spinner(f"Loading audit trail for {identifier}..."):
            model_filter = hierarchy_model if hierarchy_model != "All" else None
            df = reports_service.get_change_timeline(
                identifier=identifier,
                hierarchy_model=model_filter
            )

        if df.empty:
            st.warning(f"No changes found for identifier: {identifier}")
            return

        # Summary
        st.markdown(f"#### Change History for: {identifier}")
        total_changes = len(df)
        approved = len(df[df['IS_VALIDATED'] == True])
        rejected = len(df[df['IS_VALIDATED'] == False])
        pending = len(df[df['IS_VALIDATED'].isna()])

        _render_metrics_row({
            "Total Changes": total_changes,
            "Approved": approved,
            "Rejected": rejected,
            "Pending": pending
        })

        st.markdown("---")

        # Data table
        column_config = {
            'CHANGE_TIMESTAMP': st.column_config.DatetimeColumn('Timestamp', format='YYYY-MM-DD HH:mm'),
            'FIELD_UPDATED': st.column_config.TextColumn('Field', width='medium'),
            'OLD_VALUE': st.column_config.TextColumn('Old Value', width='medium'),
            'NEW_VALUE': st.column_config.TextColumn('New Value', width='medium'),
            'USER_EMAIL': st.column_config.TextColumn('Changed By', width='medium'),
            'IS_VALIDATED': st.column_config.CheckboxColumn('Validated', width='small'),
            'VALIDATED_BY': st.column_config.TextColumn('Validator', width='medium'),
        }

        _render_data_table_with_export(
            df,
            column_config,
            f"audit_trail_{identifier}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            height=400
        )

    else:
        # === Superseded Values Overview Mode ===
        filters = _render_report_filters(
            show_division=True,
            show_date_range=True,
            key_prefix="superseded",
            default_days=90
        )

        if not st.button("📊 Load Superseded Values", key="load_superseded_overview"):
            st.info("👆 Click the button above to load superseded values.")
            return

        with st.spinner("Loading superseded values..."):
            df = reports_service.get_superseded_values(
                division=filters.get('division'),
                days_back=int(filters.get('days_back', 90))
            )

        if df.empty:
            st.info("No superseded values found for the selected period.")
            return

        # Summary
        st.markdown("#### Superseded Values Summary")
        _render_metrics_row({
            "Total Superseded": len(df),
            "Unique Identifiers": df['IDENTIFIER'].nunique(),
            "Unique Fields": df['FIELD_UPDATED'].nunique(),
            "Divisions": df['DIVISION'].nunique()
        })

        st.markdown("---")

        # Data table
        column_config = {
            'IDENTIFIER': st.column_config.TextColumn('Identifier', width='medium'),
            'DIVISION': st.column_config.TextColumn('Division', width='small'),
            'FIELD_UPDATED': st.column_config.TextColumn('Field', width='medium'),
            'CURRENT_VALUE': st.column_config.TextColumn('Current', width='medium'),
            'SUPERSEDED_VALUE': st.column_config.TextColumn('Previous', width='medium'),
            'SUPERSEDED_DATE': st.column_config.DatetimeColumn('Previous Date', format='YYYY-MM-DD'),
            'CURRENT_DATE': st.column_config.DatetimeColumn('Current Date', format='YYYY-MM-DD'),
        }

        _render_data_table_with_export(
            df,
            column_config,
            f"superseded_values_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            height=400
        )


# Keep old functions as aliases for backwards compatibility
def render_data_change_timeline():
    """Deprecated - redirects to Audit Trail."""
    render_audit_trail()


def render_superseded_values():
    """Deprecated - redirects to Audit Trail."""
    render_audit_trail()


def render_user_activity():
    """Render user activity report for admins."""
    st.markdown("### 👤 User Activity")

    st.info("""
    **User activity overview.**

    This report shows who has been submitting and validating assessments,
    useful for audit trails and identifying inactive users.
    """)

    # Check for reports service
    if 'reports_service' not in st.session_state:
        st.warning("Reports service not initialized. Please refresh the page.")
        return

    # Filters
    filters = _render_report_filters(
        show_division=True,
        show_date_range=True,
        key_prefix="user_activity",
        default_days=30
    )

    # Load button
    if not st.button("📊 Load User Activity", key="load_user_activity"):
        st.info("👆 Click the button above to load user activity data.")
        return

    with st.spinner("Loading user activity..."):
        reports_service = st.session_state.reports_service
        df = reports_service.get_user_activity(
            division=filters.get('division'),
            days_back=int(filters.get('days_back', 30))
        )

    if df.empty:
        st.info("No user activity found for the selected period.")
        return

    # Summary
    st.markdown("#### Activity Summary")
    total_users = len(df)
    total_submissions = df['SUBMISSIONS_COUNT'].sum()
    total_validations = df['VALIDATIONS_COUNT'].sum()
    total_approvals = df['APPROVALS'].sum()

    _render_metrics_row({
        "Active Users": total_users,
        "Total Submissions": int(total_submissions),
        "Total Validations": int(total_validations),
        "Approvals": int(total_approvals)
    })

    st.markdown("---")

    # Data table
    column_config = {
        'USER_EMAIL': st.column_config.TextColumn('User', width='large'),
        'ROLE': st.column_config.TextColumn('Role', width='medium'),
        'SUBMISSIONS_COUNT': st.column_config.NumberColumn('Submissions', width='small'),
        'VALIDATIONS_COUNT': st.column_config.NumberColumn('Validations', width='small'),
        'APPROVALS': st.column_config.NumberColumn('Approvals', width='small'),
        'REJECTIONS': st.column_config.NumberColumn('Rejections', width='small'),
        'LAST_ACTIVITY': st.column_config.DatetimeColumn('Last Active', format='YYYY-MM-DD HH:mm'),
        'DIVISIONS_ACTIVE': st.column_config.TextColumn('Divisions', width='large'),
    }

    _render_data_table_with_export(
        df,
        column_config,
        f"user_activity_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    )
