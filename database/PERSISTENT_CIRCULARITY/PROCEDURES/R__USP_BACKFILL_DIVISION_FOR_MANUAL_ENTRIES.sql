USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- Stored Procedure: USP_BACKFILL_DIVISION_FOR_MANUAL_ENTRIES
-- ============================================================================
-- Purpose: Backfill Division column from TEMP_DIVISION for existing manual entries
-- This fixes the RLS filtering issue where manual entries were not visible in
-- V_CIRCULARITY_ASSESSMENTS_WITH_RLS because the view filters on "Division" column
--
-- Prerequisites: V0.1.107 migration (no prerequisites, just runs the backfill)
--
-- Execution: Manual execution required after deployment
-- Estimated Runtime: < 1 minute (only updates manual entry records)
--
-- USAGE:
--   CALL PERSISTENT_CIRCULARITY.USP_BACKFILL_DIVISION_FOR_MANUAL_ENTRIES();
--
-- Features:
--   - Only updates records where IDENTIFIER_SOURCE IN ('MANUAL_ENTRY', 'EXCEL_IMPORT')
--   - Only updates if TEMP_DIVISION has a value
--   - Only updates if Division is NULL or empty
--   - Updates LAST_MODIFIED timestamp for audit trail
--   - Returns count of updated records
-- ============================================================================

CREATE OR REPLACE PROCEDURE PERSISTENT_CIRCULARITY.USP_BACKFILL_DIVISION_FOR_MANUAL_ENTRIES()
RETURNS VARCHAR
LANGUAGE SQL
EXECUTE AS CALLER
AS
$$
DECLARE
    records_to_update INTEGER;
    records_updated INTEGER;
    start_time TIMESTAMP_NTZ;
    elapsed_seconds INTEGER;
    result_message VARCHAR;
BEGIN
    start_time := CURRENT_TIMESTAMP();

    -- Count records that need backfilling
    SELECT COUNT(*) INTO :records_to_update
    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
    WHERE IDENTIFIER_SOURCE IN ('MANUAL_ENTRY', 'EXCEL_IMPORT')
      AND TEMP_DIVISION IS NOT NULL
      AND ("Division" IS NULL OR "Division" = '');

    -- Starting division backfill for manual entries

    -- Exit early if nothing to backfill
    IF (records_to_update = 0) THEN
        RETURN 'Backfill skipped: All manual entries already have Division populated or no TEMP_DIVISION available';
    END IF;

    -- Backfill Division from TEMP_DIVISION
    UPDATE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
    SET "Division" = TEMP_DIVISION,
        LAST_MODIFIED = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ
    WHERE IDENTIFIER_SOURCE IN ('MANUAL_ENTRY', 'EXCEL_IMPORT')
      AND TEMP_DIVISION IS NOT NULL
      AND ("Division" IS NULL OR "Division" = '');

    -- Get count of records actually updated
    records_updated := SQLROWCOUNT;

    -- Calculate elapsed time
    elapsed_seconds := DATEDIFF(SECOND, start_time, CURRENT_TIMESTAMP());

    result_message := 'Backfill complete. Updated ' || records_updated ||
                     ' manual entry records with Division in ' || elapsed_seconds || ' seconds.';

    RETURN result_message;
END;
$$;