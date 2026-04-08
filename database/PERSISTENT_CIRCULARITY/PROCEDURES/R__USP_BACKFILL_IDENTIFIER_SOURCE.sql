USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- Stored Procedure: USP_BACKFILL_IDENTIFIER_SOURCE
-- ============================================================================
-- Purpose: Backfill IDENTIFIER_SOURCE, IDENTIFIER_LEVEL, and IDENTIFIER_VERIFIED_DATE
--          for existing records created before these columns existed
-- Prerequisites: V0.1.104 migration completed (columns exist)
--
-- Execution: Manual execution required after deployment
-- Estimated Runtime: 1-5 minutes depending on number of records
--
-- USAGE:
--   CALL PERSISTENT_CIRCULARITY.USP_BACKFILL_IDENTIFIER_SOURCE();
--
-- Features:
--   - Only updates records where IDENTIFIER_SOURCE IS NULL
--   - Sets IDENTIFIER_SOURCE = 'VERIFIED' for pre-existing records
--   - Derives IDENTIFIER_LEVEL from hierarchy structure
--   - Sets IDENTIFIER_VERIFIED_DATE = ASSESSMENT_DATE
--   - Returns count of updated records
-- ============================================================================

-- ============================================================================
-- EXECUTION INSTRUCTIONS
-- ============================================================================
--
-- After this procedure is deployed via CI/CD pipeline, execute manually:
--
-- 1. Verify prerequisites:
--    SELECT COUNT(*) FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
--    WHERE IDENTIFIER_SOURCE IS NULL;
--
-- 2. Execute the backfill:
--    CALL PERSISTENT_CIRCULARITY.USP_BACKFILL_IDENTIFIER_SOURCE();
--
-- 3. Verify completion:
--    SELECT COUNT(*) AS REMAINING
--    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
--    WHERE IDENTIFIER_SOURCE IS NULL;
--
--    Expected: REMAINING = 0
--
-- ============================================================================

CREATE OR REPLACE PROCEDURE PERSISTENT_CIRCULARITY.USP_BACKFILL_IDENTIFIER_SOURCE()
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
    WHERE IDENTIFIER_SOURCE IS NULL;

    -- Starting identifier source backfill

    -- Exit early if nothing to backfill
    IF (records_to_update = 0) THEN
        RETURN 'Backfill skipped: All records already have IDENTIFIER_SOURCE populated';
    END IF;

    -- Backfill existing records as VERIFIED
    UPDATE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
    SET IDENTIFIER_SOURCE = 'VERIFIED',
        IDENTIFIER_LEVEL = CASE
            WHEN HIERARCHY_MODEL = 'Product Line (GPID)' THEN
                CASE
                    WHEN "Product Group" IS NOT NULL AND "Product Line 1 Code" IS NULL THEN 'Product Group'
                    WHEN "Product Line 1 Code" IS NOT NULL AND "Product Line 2 Code" IS NULL THEN 'Product Line 1'
                    WHEN "Product Line 2 Code" IS NOT NULL AND "Product Line 3 Code" IS NULL THEN 'Product Line 2'
                    WHEN "Product Line 3 Code" IS NOT NULL AND "GP ID" IS NULL THEN 'Product Line 3'
                    WHEN "GP ID" IS NOT NULL THEN 'GP ID'
                    ELSE 'GP ID'
                END
            WHEN HIERARCHY_MODEL = 'Offering Tree (CID)' THEN
                CASE
                    WHEN CID IS NOT NULL THEN 'CID'
                    ELSE 'CID'
                END
            ELSE 'Unknown'
        END,
        IDENTIFIER_VERIFIED_DATE = ASSESSMENT_DATE
    WHERE IDENTIFIER_SOURCE IS NULL;

    -- Get count of records actually updated
    records_updated := SQLROWCOUNT;

    -- Calculate elapsed time
    elapsed_seconds := DATEDIFF(SECOND, start_time, CURRENT_TIMESTAMP());

    result_message := 'Backfill complete. Updated ' || records_updated ||
                     ' records in ' || elapsed_seconds || ' seconds.';

    RETURN result_message;
END;
$$;


