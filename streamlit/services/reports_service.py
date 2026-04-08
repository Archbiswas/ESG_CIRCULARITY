"""
Reports Service Module
Provides reusable query methods for all reports in the Reports tab.
Centralizes SQL queries to maximize code reuse and maintainability.
"""

import pandas as pd
import streamlit as st
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from SERVICES.logging_service import logger


class ReportService:
    """Service for generating report data with reusable query methods."""

    def __init__(self, session):
        """Initialize with Snowflake session."""
        self.session = session

    # =========================================================================
    # USER REPORTS
    # =========================================================================

    def get_user_submission_history(
        self,
        user_email: str,
        days_back: int = 90,
        division: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Get submission history for a specific user.
        Shows all assessments submitted by the user with their validation status.

        Args:
            user_email: Email of the user
            days_back: Number of days to look back
            division: Optional division filter

        Returns:
            DataFrame with columns: IDENTIFIER, HIERARCHY_MODEL, HIERARCHY_LEVEL,
            DIVISION, SUBMISSION_DATE, STATUS, VALIDATOR, VALIDATION_DATE, CHANGES_COUNT
        """
        division_filter = ""
        if division and division != "All":
            division_filter = f"AND LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a.\"Division\")), 4) = '{division}'"

        query = f"""
        WITH user_submissions AS (
            -- Get all change log entries by this user
            SELECT
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.HIERARCHY_LEVEL,
                cl.FILE_PATH,
                MIN(cl.CHANGE_TIMESTAMP) AS FIRST_SUBMISSION,
                MAX(cl.CHANGE_TIMESTAMP) AS LAST_SUBMISSION,
                COUNT(*) AS CHANGES_COUNT,
                -- Get validation status (most recent)
                MAX(CASE WHEN cl.IS_VALIDATED = TRUE THEN 'APPROVED'
                         WHEN cl.IS_VALIDATED = FALSE THEN 'REJECTED'
                         ELSE NULL END) AS VALIDATION_STATUS,
                MAX(CASE WHEN cl.IS_VALIDATED IS NOT NULL THEN cl.VALIDATED_BY END) AS VALIDATOR,
                MAX(CASE WHEN cl.IS_VALIDATED IS NOT NULL THEN cl.VALIDATION_TIMESTAMP END) AS VALIDATION_DATE
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            WHERE LOWER(cl.USER_EMAIL) = LOWER('{user_email}')
              AND cl.CHANGE_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_TIMESTAMP())
            GROUP BY cl.IDENTIFIER, cl.HIERARCHY_MODEL, cl.HIERARCHY_LEVEL, cl.FILE_PATH
        ),
        with_division AS (
            SELECT
                us.*,
                LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4) AS DIVISION
            FROM user_submissions us
            LEFT JOIN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS a
                ON us.IDENTIFIER = a."GP ID"
                OR us.IDENTIFIER = a."Product Group"
                OR us.IDENTIFIER = a."Product Line 1 Code"
                OR us.IDENTIFIER = a."Product Line 2 Code"
                OR us.IDENTIFIER = a."Product Line 3 Code"
                OR us.IDENTIFIER = a."CID"
            WHERE 1=1
            {division_filter}
        )
        SELECT DISTINCT
            IDENTIFIER,
            HIERARCHY_MODEL,
            HIERARCHY_LEVEL,
            COALESCE(DIVISION, 'Unknown') AS DIVISION,
            FIRST_SUBMISSION AS SUBMISSION_DATE,
            COALESCE(VALIDATION_STATUS, 'PENDING') AS STATUS,
            VALIDATOR,
            VALIDATION_DATE,
            CHANGES_COUNT,
            FILE_PATH
        FROM with_division
        ORDER BY SUBMISSION_DATE DESC
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_user_submission_history: {e}")
            return pd.DataFrame()

    def get_user_product_coverage(
        self,
        user_email: str,
        division: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Get product coverage for a user - which products they have approved assessments for
        vs products in their division(s) without approved assessments.

        Args:
            user_email: Email of the user
            division: Optional division filter

        Returns:
            DataFrame with columns: DIVISION, TOTAL_GPIDS, APPROVED_COUNT, PENDING_COUNT,
            NOT_STARTED_COUNT, COVERAGE_PCT
        """
        division_filter = ""
        if division and division != "All":
            division_filter = f"WHERE division_normalized = '{division}'"

        query = f"""
        WITH user_divisions AS (
            -- Get divisions the user has submitted assessments for
            SELECT DISTINCT
                LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4) AS division_normalized
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            JOIN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS a
                ON cl.IDENTIFIER = a."GP ID"
                OR cl.IDENTIFIER = a."Product Group"
                OR cl.IDENTIFIER = a."Product Line 1 Code"
                OR cl.IDENTIFIER = a."Product Line 2 Code"
                OR cl.IDENTIFIER = a."Product Line 3 Code"
                OR cl.IDENTIFIER = a."CID"
            WHERE LOWER(cl.USER_EMAIL) = LOWER('{user_email}')
              AND COALESCE(a.TEMP_DIVISION, a."Division") IS NOT NULL
        ),
        division_gpids AS (
            -- Get all GPIDs per division (from dimension)
            SELECT
                LEFT(TRIM("DIVISION"), 4) AS division_normalized,
                COUNT(DISTINCT "GP ID") AS total_gpids
            FROM PERSISTENT_CIRCULARITY.V_GPID_DIMENSION
            WHERE "DIVISION" IS NOT NULL
            GROUP BY LEFT(TRIM("DIVISION"), 4)
        ),
        approved_by_division AS (
            -- Count approved assessments per division
            SELECT
                LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) AS division_normalized,
                COUNT(DISTINCT "GP ID") AS approved_count
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
            WHERE APPROVAL_STATUS = 'APPROVED'
              AND COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
            GROUP BY LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
        ),
        pending_by_division AS (
            -- Count pending assessments per division
            SELECT
                LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4) AS division_normalized,
                COUNT(DISTINCT cl.IDENTIFIER) AS pending_count
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            JOIN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS a
                ON cl.IDENTIFIER = a."GP ID"
            WHERE cl.IS_VALIDATED IS NULL
              AND COALESCE(a.TEMP_DIVISION, a."Division") IS NOT NULL
            GROUP BY LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4)
        )
        SELECT
            ud.division_normalized AS DIVISION,
            COALESCE(dg.total_gpids, 0) AS TOTAL_GPIDS,
            COALESCE(ab.approved_count, 0) AS APPROVED_COUNT,
            COALESCE(pb.pending_count, 0) AS PENDING_COUNT,
            GREATEST(COALESCE(dg.total_gpids, 0) - COALESCE(ab.approved_count, 0) - COALESCE(pb.pending_count, 0), 0) AS NOT_STARTED_COUNT,
            CASE
                WHEN COALESCE(dg.total_gpids, 0) > 0
                THEN ROUND(COALESCE(ab.approved_count, 0) * 100.0 / dg.total_gpids, 1)
                ELSE 0
            END AS COVERAGE_PCT
        FROM user_divisions ud
        LEFT JOIN division_gpids dg ON ud.division_normalized = dg.division_normalized
        LEFT JOIN approved_by_division ab ON ud.division_normalized = ab.division_normalized
        LEFT JOIN pending_by_division pb ON ud.division_normalized = pb.division_normalized
        {division_filter}
        ORDER BY COVERAGE_PCT DESC, DIVISION
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_user_product_coverage: {e}")
            return pd.DataFrame()

    # =========================================================================
    # VALIDATOR REPORTS
    # =========================================================================

    def get_validation_workload(
        self,
        division: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Get validation workload breakdown by validator.
        Shows pending items per validator with aging analysis.

        Args:
            division: Optional division filter

        Returns:
            DataFrame with columns: SUBMITTED_BY, PENDING_ITEMS, OLDEST_ITEM_DAYS,
            AVG_WAIT_DAYS, DIVISION_BREAKDOWN
        """
        # Build division filter for GPID query
        gpid_division_filter = ""
        cid_division_filter = ""
        if division and division != "All":
            gpid_division_filter = f"AND LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a.\"Division\")), 4) = '{division}'"
            cid_division_filter = f"AND LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a.\"Division\")), 4) = '{division}'"

        # PERFORMANCE FIX: Use UNION ALL with hierarchy-specific joins instead of OR joins
        # This avoids near-cartesian join that was causing timeouts
        query = f"""
        WITH pending_gpid AS (
            -- GPID hierarchy: join on appropriate column based on HIERARCHY_LEVEL
            SELECT
                cl.USER_EMAIL AS SUBMITTED_BY,
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.CHANGE_TIMESTAMP,
                LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4) AS DIVISION,
                DATEDIFF(day, cl.CHANGE_TIMESTAMP, CURRENT_TIMESTAMP()) AS WAIT_DAYS
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            LEFT JOIN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS a
                ON cl.HIERARCHY_MODEL = 'Product Line (GPID)'
                AND a.HIERARCHY_MODEL = 'Product Line (GPID)'
                AND (
                    (cl.HIERARCHY_LEVEL = 'GP ID' AND cl.IDENTIFIER = a."GP ID")
                    OR (cl.HIERARCHY_LEVEL = 'Product Line 3' AND cl.IDENTIFIER = a."Product Line 3 Code")
                    OR (cl.HIERARCHY_LEVEL = 'Product Line 2' AND cl.IDENTIFIER = a."Product Line 2 Code")
                    OR (cl.HIERARCHY_LEVEL = 'Product Line 1' AND cl.IDENTIFIER = a."Product Line 1 Code")
                    OR (cl.HIERARCHY_LEVEL = 'Product Group' AND cl.IDENTIFIER = a."Product Group")
                )
            WHERE cl.IS_VALIDATED IS NULL
              AND cl.HIERARCHY_MODEL = 'Product Line (GPID)'
            {gpid_division_filter}
        ),
        pending_cid AS (
            -- CID hierarchy: join on CID column
            SELECT
                cl.USER_EMAIL AS SUBMITTED_BY,
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.CHANGE_TIMESTAMP,
                LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4) AS DIVISION,
                DATEDIFF(day, cl.CHANGE_TIMESTAMP, CURRENT_TIMESTAMP()) AS WAIT_DAYS
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            LEFT JOIN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS a
                ON cl.HIERARCHY_MODEL = 'Offering Tree (CID)'
                AND a.HIERARCHY_MODEL = 'Offering Tree (CID)'
                AND cl.IDENTIFIER = a."CID"
            WHERE cl.IS_VALIDATED IS NULL
              AND cl.HIERARCHY_MODEL = 'Offering Tree (CID)'
            {cid_division_filter}
        ),
        pending_items AS (
            SELECT * FROM pending_gpid
            UNION ALL
            SELECT * FROM pending_cid
        )
        SELECT
            SUBMITTED_BY,
            COUNT(DISTINCT IDENTIFIER) AS PENDING_ITEMS,
            MAX(WAIT_DAYS) AS OLDEST_ITEM_DAYS,
            ROUND(AVG(WAIT_DAYS), 1) AS AVG_WAIT_DAYS,
            LISTAGG(DISTINCT DIVISION, ', ') WITHIN GROUP (ORDER BY DIVISION) AS DIVISION_BREAKDOWN
        FROM pending_items
        GROUP BY SUBMITTED_BY
        ORDER BY PENDING_ITEMS DESC, OLDEST_ITEM_DAYS DESC
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_validation_workload: {e}")
            return pd.DataFrame()

    def get_rejection_analysis(
        self,
        division: Optional[str] = None,
        days_back: int = 90
    ) -> pd.DataFrame:
        """
        Analyze rejection patterns - which fields are most commonly rejected
        and common rejection reasons.

        Args:
            division: Optional division filter
            days_back: Number of days to look back

        Returns:
            DataFrame with columns: FIELD_UPDATED, REJECTION_COUNT, UNIQUE_IDENTIFIERS,
            COMMON_REASON, REJECTION_PCT
        """
        # Build division filter - applied to changelog directly if no division filter needed
        # or via assessment join if division filter is specified
        division_join = ""
        division_filter = ""
        if division and division != "All":
            # PERFORMANCE FIX: Use hierarchy-specific join for division filter
            division_join = f"""
            LEFT JOIN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS a
                ON (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND a.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.IDENTIFIER = a."GP ID")
                OR (cl.HIERARCHY_MODEL = 'Offering Tree (CID)' AND a.HIERARCHY_MODEL = 'Offering Tree (CID)' AND cl.IDENTIFIER = a."CID")
            """
            division_filter = f"AND LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a.\"Division\")), 4) = '{division}'"

        query = f"""
        WITH rejected_changes AS (
            SELECT
                cl.FIELD_UPDATED,
                cl.IDENTIFIER,
                cl.VALIDATION_COMMENT,
                cl.HIERARCHY_MODEL
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            {division_join}
            WHERE cl.IS_VALIDATED = FALSE
              AND cl.VALIDATION_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_TIMESTAMP())
            {division_filter}
        ),
        total_changes AS (
            SELECT
                FIELD_UPDATED,
                COUNT(*) AS total_count
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
            WHERE VALIDATION_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_TIMESTAMP())
            GROUP BY FIELD_UPDATED
        ),
        rejection_stats AS (
            SELECT
                FIELD_UPDATED,
                COUNT(*) AS REJECTION_COUNT,
                COUNT(DISTINCT IDENTIFIER) AS UNIQUE_IDENTIFIERS,
                MODE(VALIDATION_COMMENT) AS COMMON_REASON
            FROM rejected_changes
            GROUP BY FIELD_UPDATED
        )
        SELECT
            rs.FIELD_UPDATED,
            rs.REJECTION_COUNT,
            rs.UNIQUE_IDENTIFIERS,
            COALESCE(rs.COMMON_REASON, 'No comment provided') AS COMMON_REASON,
            ROUND(rs.REJECTION_COUNT * 100.0 / NULLIF(tc.total_count, 0), 1) AS REJECTION_PCT
        FROM rejection_stats rs
        LEFT JOIN total_changes tc ON rs.FIELD_UPDATED = tc.FIELD_UPDATED
        ORDER BY REJECTION_COUNT DESC
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_rejection_analysis: {e}")
            return pd.DataFrame()

    # =========================================================================
    # ADMIN/AUDITOR REPORTS
    # =========================================================================

    def get_assessment_completeness(
        self,
        division: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Get assessment completeness by division - percentage of GP IDs with
        complete, partial, or no assessments.

        Args:
            division: Optional division filter

        Returns:
            DataFrame with columns: DIVISION, TOTAL_GPIDS, COMPLETE_COUNT, PARTIAL_COUNT,
            NOT_STARTED_COUNT, COMPLETENESS_PCT
        """
        division_filter = ""
        if division and division != "All":
            division_filter = f"WHERE division_normalized = '{division}'"

        query = f"""
        WITH division_gpids AS (
            -- All GPIDs per division from dimension
            SELECT
                LEFT(TRIM("DIVISION"), 4) AS division_normalized,
                "GP ID"
            FROM PERSISTENT_CIRCULARITY.V_GPID_DIMENSION
            WHERE "DIVISION" IS NOT NULL
        ),
        assessment_status AS (
            -- Get assessment status for each GPID
            SELECT
                LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) AS division_normalized,
                "GP ID",
                APPROVAL_STATUS,
                -- Check if assessment is complete (has all required KPIs)
                CASE
                    WHEN APPROVAL_STATUS = 'APPROVED' THEN 'COMPLETE'
                    WHEN KPI_1 IS NOT NULL OR KPI_2 IS NOT NULL OR KPI_3 IS NOT NULL
                         OR KPI_4 IS NOT NULL OR KPI_5 IS NOT NULL OR KPI_6 IS NOT NULL
                         OR KPI_7 IS NOT NULL THEN 'PARTIAL'
                    ELSE 'NOT_STARTED'
                END AS COMPLETION_STATUS
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
            WHERE COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
        ),
        division_stats AS (
            SELECT
                dg.division_normalized,
                COUNT(DISTINCT dg."GP ID") AS TOTAL_GPIDS,
                COUNT(DISTINCT CASE WHEN a.COMPLETION_STATUS = 'COMPLETE' THEN dg."GP ID" END) AS COMPLETE_COUNT,
                COUNT(DISTINCT CASE WHEN a.COMPLETION_STATUS = 'PARTIAL' THEN dg."GP ID" END) AS PARTIAL_COUNT
            FROM division_gpids dg
            LEFT JOIN assessment_status a
                ON dg."GP ID" = a."GP ID"
                AND dg.division_normalized = a.division_normalized
            GROUP BY dg.division_normalized
        )
        SELECT
            division_normalized AS DIVISION,
            TOTAL_GPIDS,
            COMPLETE_COUNT,
            PARTIAL_COUNT,
            TOTAL_GPIDS - COMPLETE_COUNT - PARTIAL_COUNT AS NOT_STARTED_COUNT,
            ROUND(COMPLETE_COUNT * 100.0 / NULLIF(TOTAL_GPIDS, 0), 1) AS COMPLETENESS_PCT
        FROM division_stats
        {division_filter}
        ORDER BY COMPLETENESS_PCT DESC, DIVISION
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_assessment_completeness: {e}")
            return pd.DataFrame()

    def get_change_timeline(
        self,
        identifier: str,
        hierarchy_model: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Get chronological change timeline for a specific identifier.
        Shows all changes with who made them and validation status.

        Args:
            identifier: The identifier to look up
            hierarchy_model: Optional hierarchy model filter

        Returns:
            DataFrame with columns: CHANGE_TIMESTAMP, FIELD_UPDATED, OLD_VALUE,
            NEW_VALUE, USER_EMAIL, IS_VALIDATED, VALIDATED_BY, VALIDATION_TIMESTAMP
        """
        hierarchy_filter = ""
        if hierarchy_model:
            hierarchy_filter = f"AND HIERARCHY_MODEL = '{hierarchy_model}'"

        query = f"""
        SELECT
            CHANGE_TIMESTAMP,
            FIELD_UPDATED,
            OLD_VALUE,
            NEW_VALUE,
            USER_EMAIL,
            ASSESSMENT_TYPE,
            FILE_PATH,
            IS_VALIDATED,
            VALIDATED_BY,
            VALIDATION_TIMESTAMP,
            VALIDATION_COMMENT,
            APPLIED_TO_MAIN
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
        WHERE IDENTIFIER = '{identifier}'
        {hierarchy_filter}
        ORDER BY CHANGE_TIMESTAMP DESC
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_change_timeline: {e}")
            return pd.DataFrame()

    def get_superseded_values(
        self,
        division: Optional[str] = None,
        days_back: int = 90
    ) -> pd.DataFrame:
        """
        Get superseded values - field-level overwrites showing which values
        were replaced and when.

        Args:
            division: Optional division filter
            days_back: Number of days to look back

        Returns:
            DataFrame with columns: IDENTIFIER, FIELD_UPDATED, CURRENT_VALUE,
            SUPERSEDED_VALUE, SUPERSEDED_DATE, SUPERSEDED_BY, CURRENT_DATE, CURRENT_BY
        """
        division_filter = ""
        if division and division != "All":
            division_filter = f"AND LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a.\"Division\")), 4) = '{division}'"

        query = f"""
        WITH ranked_changes AS (
            SELECT
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.FIELD_UPDATED,
                cl.NEW_VALUE,
                cl.CHANGE_TIMESTAMP,
                cl.USER_EMAIL,
                LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4) AS DIVISION,
                ROW_NUMBER() OVER (
                    PARTITION BY cl.IDENTIFIER, cl.HIERARCHY_MODEL, cl.FIELD_UPDATED
                    ORDER BY cl.CHANGE_TIMESTAMP DESC
                ) AS version_rank
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            LEFT JOIN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS a
                ON cl.IDENTIFIER = a."GP ID"
                OR cl.IDENTIFIER = a."Product Group"
            WHERE cl.CHANGE_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_TIMESTAMP())
            {division_filter}
        ),
        current_values AS (
            SELECT * FROM ranked_changes WHERE version_rank = 1
        ),
        superseded_values AS (
            SELECT * FROM ranked_changes WHERE version_rank = 2
        )
        SELECT
            cv.IDENTIFIER,
            cv.DIVISION,
            cv.FIELD_UPDATED,
            cv.NEW_VALUE AS CURRENT_VALUE,
            sv.NEW_VALUE AS SUPERSEDED_VALUE,
            sv.CHANGE_TIMESTAMP AS SUPERSEDED_DATE,
            sv.USER_EMAIL AS SUPERSEDED_BY,
            cv.CHANGE_TIMESTAMP AS CURRENT_DATE,
            cv.USER_EMAIL AS CURRENT_BY
        FROM current_values cv
        INNER JOIN superseded_values sv
            ON cv.IDENTIFIER = sv.IDENTIFIER
            AND cv.HIERARCHY_MODEL = sv.HIERARCHY_MODEL
            AND cv.FIELD_UPDATED = sv.FIELD_UPDATED
        ORDER BY cv.CHANGE_TIMESTAMP DESC
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_superseded_values: {e}")
            return pd.DataFrame()

    def get_user_activity(
        self,
        division: Optional[str] = None,
        days_back: int = 30
    ) -> pd.DataFrame:
        """
        Get user activity report - who submitted/validated what and when.

        Args:
            division: Optional division filter
            days_back: Number of days to look back

        Returns:
            DataFrame with columns: USER_EMAIL, ROLE, SUBMISSIONS_COUNT, VALIDATIONS_COUNT,
            APPROVALS, REJECTIONS, LAST_ACTIVITY, DIVISIONS_ACTIVE
        """
        division_filter = ""
        if division and division != "All":
            division_filter = f"AND LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a.\"Division\")), 4) = '{division}'"

        query = f"""
        WITH user_submissions AS (
            SELECT
                cl.USER_EMAIL,
                COUNT(DISTINCT cl.IDENTIFIER) AS SUBMISSIONS_COUNT,
                MAX(cl.CHANGE_TIMESTAMP) AS LAST_SUBMISSION,
                LISTAGG(DISTINCT LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4), ', ')
                    WITHIN GROUP (ORDER BY LEFT(TRIM(COALESCE(a.TEMP_DIVISION, a."Division")), 4)) AS DIVISIONS_SUBMITTED
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            LEFT JOIN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS a
                ON cl.IDENTIFIER = a."GP ID"
                OR cl.IDENTIFIER = a."Product Group"
            WHERE cl.CHANGE_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_TIMESTAMP())
            {division_filter}
            GROUP BY cl.USER_EMAIL
        ),
        user_validations AS (
            SELECT
                cl.VALIDATED_BY AS USER_EMAIL,
                COUNT(DISTINCT cl.IDENTIFIER) AS VALIDATIONS_COUNT,
                SUM(CASE WHEN cl.IS_VALIDATED = TRUE THEN 1 ELSE 0 END) AS APPROVALS,
                SUM(CASE WHEN cl.IS_VALIDATED = FALSE THEN 1 ELSE 0 END) AS REJECTIONS,
                MAX(cl.VALIDATION_TIMESTAMP) AS LAST_VALIDATION
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
            WHERE cl.VALIDATED_BY IS NOT NULL
              AND cl.VALIDATION_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_TIMESTAMP())
            GROUP BY cl.VALIDATED_BY
        )
        SELECT
            COALESCE(s.USER_EMAIL, v.USER_EMAIL) AS USER_EMAIL,
            CASE
                WHEN v.VALIDATIONS_COUNT > 0 AND s.SUBMISSIONS_COUNT > 0 THEN 'Submitter & Validator'
                WHEN v.VALIDATIONS_COUNT > 0 THEN 'Validator'
                ELSE 'Submitter'
            END AS ROLE,
            COALESCE(s.SUBMISSIONS_COUNT, 0) AS SUBMISSIONS_COUNT,
            COALESCE(v.VALIDATIONS_COUNT, 0) AS VALIDATIONS_COUNT,
            COALESCE(v.APPROVALS, 0) AS APPROVALS,
            COALESCE(v.REJECTIONS, 0) AS REJECTIONS,
            GREATEST(COALESCE(s.LAST_SUBMISSION, '1900-01-01'),
                     COALESCE(v.LAST_VALIDATION, '1900-01-01')) AS LAST_ACTIVITY,
            s.DIVISIONS_SUBMITTED AS DIVISIONS_ACTIVE
        FROM user_submissions s
        FULL OUTER JOIN user_validations v ON LOWER(s.USER_EMAIL) = LOWER(v.USER_EMAIL)
        ORDER BY LAST_ACTIVITY DESC
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_user_activity: {e}")
            return pd.DataFrame()

    # =========================================================================
    # GENERAL REPORTS
    # =========================================================================

    def get_kpi_compliance_summary(
        self,
        division: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Get KPI compliance summary - breakdown of KPI1-KPI7 met/not met by division.

        Args:
            division: Optional division filter

        Returns:
            DataFrame with columns: DIVISION, KPI_NAME, MET_COUNT, NOT_MET_COUNT,
            TOTAL_ASSESSED, COMPLIANCE_PCT
        """
        division_filter = ""
        if division and division != "All":
            division_filter = f"WHERE division_normalized = '{division}'"

        query = f"""
        WITH kpi_data AS (
            SELECT
                LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) AS division_normalized,
                KPI_1, KPI_2, KPI_3, KPI_4, KPI_5, KPI_6, KPI_7
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
            WHERE APPROVAL_STATUS = 'APPROVED'
              AND COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
        ),
        unpivoted AS (
            SELECT division_normalized, 'KPI 1 - Recycled/Bio-based Content' AS KPI_NAME, KPI_1 AS KPI_VALUE FROM kpi_data WHERE KPI_1 IS NOT NULL
            UNION ALL
            SELECT division_normalized, 'KPI 2 - Design for Recycling' AS KPI_NAME, KPI_2 AS KPI_VALUE FROM kpi_data WHERE KPI_2 IS NOT NULL
            UNION ALL
            SELECT division_normalized, 'KPI 3 - Zero Waste to Landfill' AS KPI_NAME, KPI_3 AS KPI_VALUE FROM kpi_data WHERE KPI_3 IS NOT NULL
            UNION ALL
            SELECT division_normalized, 'KPI 4 - Packaging' AS KPI_NAME, KPI_4 AS KPI_VALUE FROM kpi_data WHERE KPI_4 IS NOT NULL
            UNION ALL
            SELECT division_normalized, 'KPI 5 - Efficiency' AS KPI_NAME, KPI_5 AS KPI_VALUE FROM kpi_data WHERE KPI_5 IS NOT NULL
            UNION ALL
            SELECT division_normalized, 'KPI 6 - Takeback' AS KPI_NAME, KPI_6 AS KPI_VALUE FROM kpi_data WHERE KPI_6 IS NOT NULL
            UNION ALL
            SELECT division_normalized, 'KPI 7 - EcoSolutions' AS KPI_NAME, KPI_7 AS KPI_VALUE FROM kpi_data WHERE KPI_7 IS NOT NULL
        )
        SELECT
            division_normalized AS DIVISION,
            KPI_NAME,
            SUM(CASE WHEN UPPER(KPI_VALUE) = 'MET' THEN 1 ELSE 0 END) AS MET_COUNT,
            SUM(CASE WHEN UPPER(KPI_VALUE) != 'MET' THEN 1 ELSE 0 END) AS NOT_MET_COUNT,
            COUNT(*) AS TOTAL_ASSESSED,
            ROUND(SUM(CASE WHEN UPPER(KPI_VALUE) = 'MET' THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS COMPLIANCE_PCT
        FROM unpivoted
        {division_filter}
        GROUP BY division_normalized, KPI_NAME
        ORDER BY division_normalized, KPI_NAME
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_kpi_compliance_summary: {e}")
            return pd.DataFrame()

    def get_score_distribution(
        self,
        division: Optional[str] = None
    ) -> pd.DataFrame:
        """
        Get score distribution - histogram of circularity scores by division.

        Args:
            division: Optional division filter

        Returns:
            DataFrame with columns: DIVISION, SCORE_BUCKET, COUNT, PCT_OF_DIVISION
        """
        division_filter = ""
        if division and division != "All":
            division_filter = f"WHERE division_normalized = '{division}'"

        query = f"""
        WITH scored_assessments AS (
            SELECT
                LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) AS division_normalized,
                CIRCULARITY_SCORE
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
            WHERE APPROVAL_STATUS = 'APPROVED'
              AND CIRCULARITY_SCORE IS NOT NULL
              AND COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
        ),
        bucketed AS (
            SELECT
                division_normalized,
                CASE
                    WHEN CIRCULARITY_SCORE >= 90 THEN '90-100 (Excellent)'
                    WHEN CIRCULARITY_SCORE >= 70 THEN '70-89 (Good)'
                    WHEN CIRCULARITY_SCORE >= 50 THEN '50-69 (Moderate)'
                    WHEN CIRCULARITY_SCORE >= 30 THEN '30-49 (Low)'
                    ELSE '0-29 (Very Low)'
                END AS SCORE_BUCKET,
                CASE
                    WHEN CIRCULARITY_SCORE >= 90 THEN 5
                    WHEN CIRCULARITY_SCORE >= 70 THEN 4
                    WHEN CIRCULARITY_SCORE >= 50 THEN 3
                    WHEN CIRCULARITY_SCORE >= 30 THEN 2
                    ELSE 1
                END AS BUCKET_ORDER
            FROM scored_assessments
        ),
        division_totals AS (
            SELECT division_normalized, COUNT(*) AS total_count
            FROM bucketed
            GROUP BY division_normalized
        )
        SELECT
            b.division_normalized AS DIVISION,
            b.SCORE_BUCKET,
            COUNT(*) AS COUNT,
            ROUND(COUNT(*) * 100.0 / dt.total_count, 1) AS PCT_OF_DIVISION,
            b.BUCKET_ORDER
        FROM bucketed b
        JOIN division_totals dt ON b.division_normalized = dt.division_normalized
        {division_filter}
        GROUP BY b.division_normalized, b.SCORE_BUCKET, b.BUCKET_ORDER, dt.total_count
        ORDER BY b.division_normalized, b.BUCKET_ORDER DESC
        """

        try:
            return self.session.sql(query).to_pandas()
        except Exception as e:
            logger.error(f"Error in get_score_distribution: {e}")
            return pd.DataFrame()

    # =========================================================================
    # HELPER METHODS
    # =========================================================================

    def get_available_divisions(self) -> List[str]:
        """Get list of all available divisions for filter dropdowns."""
        # Apply IA->PA unification and take first 4 characters
        query = """
        SELECT DISTINCT LEFT(
            CASE
                WHEN TRIM("DIVISION") LIKE 'IA%'
                THEN 'PA' || SUBSTRING(TRIM("DIVISION"), 3)
                ELSE TRIM("DIVISION")
            END,
            4
        ) AS DIVISION
        FROM PERSISTENT_CIRCULARITY.V_GPID_DIMENSION
        WHERE "DIVISION" IS NOT NULL
          AND TRIM("DIVISION") != ''
        ORDER BY DIVISION
        """
        try:
            df = self.session.sql(query).to_pandas()
            return ["All"] + df['DIVISION'].tolist()
        except Exception as e:
            logger.error(f"Error getting divisions: {e}")
            return ["All"]
