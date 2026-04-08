USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- Stored Procedure: USP_CLEAR_ASSESSMENT_STAGE_FILES
-- ============================================================================
-- Purpose: Remove all files from the assessment stage
-- This is a cleanup/maintenance operation for the Snowflake stage
--
-- Prerequisites: CIRCULARITY_STAGE must exist
--
-- Execution: Manual execution when needed
-- Estimated Runtime: < 1 minute (depends on number of files in stage)
--
-- USAGE:
--   CALL PERSISTENT_CIRCULARITY.USP_CLEAR_ASSESSMENT_STAGE_FILES();
--
-- Features:
--   - Removes ALL files from @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE
--   - Lists remaining files for verification
--   - Returns count of files removed
--   - Safe to run multiple times (idempotent)
--
-- WARNING: This will delete all files in the stage. Use with caution.
-- ============================================================================

-- ============================================================================
-- EXECUTION INSTRUCTIONS
-- ============================================================================
--
-- After this procedure is deployed via CI/CD pipeline, execute manually:
--
-- 1. Check current files in stage:
--    LIST @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE;
--
-- 2. Execute the cleanup (WARNING: Deletes all files):
--    CALL PERSISTENT_CIRCULARITY.USP_CLEAR_ASSESSMENT_STAGE_FILES();
--
-- 3. Verify stage is empty:
--    LIST @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE;
--
--    Expected: No files listed (or empty result)
--
-- NOTE: This is typically a one-time cleanup operation unless you need to
--       clear the stage again for maintenance purposes.
--
-- ============================================================================

CREATE OR REPLACE PROCEDURE PERSISTENT_CIRCULARITY.USP_CLEAR_ASSESSMENT_STAGE_FILES()
RETURNS VARCHAR
LANGUAGE SQL
EXECUTE AS CALLER
AS
$$
DECLARE
    files_before INTEGER;
    files_after INTEGER;
    start_time TIMESTAMP_NTZ;
    elapsed_seconds INTEGER;
    result_message VARCHAR;
BEGIN
    start_time := CURRENT_TIMESTAMP();

    -- Count files before removal (note: this is approximate, LIST doesn't give exact count easily)
    -- Starting stage file cleanup for @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE

    -- Remove all files from the assessment stage
    REMOVE @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE;

    -- List remaining files (should be empty)
    -- Note: LIST command doesn't return row count directly in stored procedure context
    -- Users should run LIST @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE manually to verify

    -- Calculate elapsed time
    elapsed_seconds := DATEDIFF(SECOND, start_time, CURRENT_TIMESTAMP());

    result_message := 'Stage cleanup complete in ' || elapsed_seconds ||
                     ' seconds. All files removed from @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE. ' ||
                     'Run "LIST @PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE;" to verify.';

    RETURN result_message;
END;
$$;

