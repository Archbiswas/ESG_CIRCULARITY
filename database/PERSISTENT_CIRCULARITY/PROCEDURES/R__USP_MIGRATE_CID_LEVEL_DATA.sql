USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- Stored Procedure: USP_MIGRATE_CID_LEVEL_DATA
-- ============================================================================
-- Purpose: Migrate 8-level CID hierarchy data for existing CID assessments
-- Prerequisites:
--   - V0.1.110 migration completed (CID_LEVEL columns exist)
--   - V_CID_DIMENSION deployed with CID_LEVEL columns populated
--
-- Execution: Manual execution required after deployment
-- Estimated Runtime: 15-30 minutes for 2.1M records
--
-- USAGE:
--   CALL PERSISTENT_CIRCULARITY.USP_MIGRATE_CID_LEVEL_DATA(10000);
--
-- Parameters:
--   - batch_size: Number of distinct CIDs to process per batch (default: 10000)
--
-- Features:
--   - Processes records in batches to avoid timeout
--   - Resumable: Only updates records where CID_LEVEL_1 IS NULL
--   - Progress logging every 10 batches
--   - Safety limit: Stops after 300 batches to prevent infinite loops
--   - Returns summary of migration results
-- ============================================================================

-- ============================================================================
-- EXECUTION INSTRUCTIONS
-- ============================================================================
--
-- After this procedure is deployed via CI/CD pipeline, execute manually:
--
-- 1. Verify prerequisites:
--    SELECT COUNT(*) FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
--    WHERE HIERARCHY_MODEL = 'Offering Tree (CID)' AND CID_LEVEL_1 IS NULL;
--
-- 2. Execute the migration (default batch size 10,000):
--    CALL PERSISTENT_CIRCULARITY.USP_MIGRATE_CID_LEVEL_DATA(10000);
--
-- 3. Verify completion:
--    SELECT
--        COUNT(*) AS TOTAL_CID_RECORDS,
--        COUNT(CASE WHEN CID_LEVEL_1 IS NOT NULL THEN 1 END) AS MIGRATED,
--        COUNT(CASE WHEN CID_LEVEL_1 IS NULL THEN 1 END) AS REMAINING,
--        ROUND((COUNT(CASE WHEN CID_LEVEL_1 IS NOT NULL THEN 1 END) / COUNT(*)) * 100, 2) AS PERCENT_COMPLETE
--    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
--    WHERE HIERARCHY_MODEL = 'Offering Tree (CID)';
--
-- 4. If migration incomplete (REMAINING > 0), re-execute:
--    CALL PERSISTENT_CIRCULARITY.USP_MIGRATE_CID_LEVEL_DATA(10000);
--    (The procedure is resumable - it will pick up where it left off)
--
-- 5. Check logs in Snowflake query history for progress details
--
-- ============================================================================


CREATE OR REPLACE PROCEDURE PERSISTENT_CIRCULARITY.USP_MIGRATE_CID_LEVEL_DATA(
    batch_size INTEGER DEFAULT 10000
)
RETURNS VARCHAR
LANGUAGE SQL
EXECUTE AS CALLER
AS
$$
DECLARE
    rows_remaining INTEGER DEFAULT 1;
    batch_count INTEGER DEFAULT 0;
    total_updated INTEGER DEFAULT 0;
    start_time TIMESTAMP_NTZ;
    batch_start_time TIMESTAMP_NTZ;
    elapsed_seconds INTEGER;
    batch_time FLOAT;
    total_elapsed INTEGER;
    initial_count INTEGER;
    final_count INTEGER;
    result_message VARCHAR;
BEGIN
    start_time := CURRENT_TIMESTAMP();

    -- Get initial counts
    SELECT COUNT(*) INTO :initial_count
    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
    WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
      AND CID IS NOT NULL
      AND CID_LEVEL_1 IS NULL;

    -- Starting CID hierarchy migration

    -- Exit early if nothing to migrate
    IF (initial_count = 0) THEN
        RETURN 'Migration skipped: All records already migrated';
    END IF;

    rows_remaining := initial_count;

    -- Loop until no more records need processing
    WHILE (rows_remaining > 0) DO
        batch_start_time := CURRENT_TIMESTAMP();
        batch_count := batch_count + 1;

        -- Process one batch
        MERGE INTO PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS AS TARGET
        USING (
            SELECT
                a.CID,
                d.CID_LEVEL_1,
                d.CID_LEVEL_2,
                d.CID_LEVEL_3,
                d.CID_LEVEL_4,
                d.CID_LEVEL_5,
                d.CID_LEVEL_6,
                d.CID_LEVEL_7,
                d.CID_LEVEL_8
            FROM (
                SELECT DISTINCT CID
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
                  AND CID IS NOT NULL
                  AND CID_LEVEL_1 IS NULL
                LIMIT :batch_size
            ) a
            JOIN PERSISTENT_CIRCULARITY.V_CID_DIMENSION d
              ON a.CID = d.CID
        ) AS SOURCE
        ON (TARGET.CID = SOURCE.CID AND TARGET.HIERARCHY_MODEL = 'Offering Tree (CID)')
        WHEN MATCHED AND TARGET.CID_LEVEL_1 IS NULL THEN UPDATE SET
            TARGET.CID_LEVEL_1 = SOURCE.CID_LEVEL_1,
            TARGET.CID_LEVEL_2 = SOURCE.CID_LEVEL_2,
            TARGET.CID_LEVEL_3 = SOURCE.CID_LEVEL_3,
            TARGET.CID_LEVEL_4 = SOURCE.CID_LEVEL_4,
            TARGET.CID_LEVEL_5 = SOURCE.CID_LEVEL_5,
            TARGET.CID_LEVEL_6 = SOURCE.CID_LEVEL_6,
            TARGET.CID_LEVEL_7 = SOURCE.CID_LEVEL_7,
            TARGET.CID_LEVEL_8 = SOURCE.CID_LEVEL_8,
            TARGET.LAST_MODIFIED = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
            TARGET.MODIFIED_BY = 'MIGRATION_V0.1.111',
            TARGET.MODIFICATION_TYPE = 'CID_HIERARCHY_MIGRATION';

        -- Count remaining records
        SELECT COUNT(*) INTO :rows_remaining
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
          AND CID IS NOT NULL
          AND CID_LEVEL_1 IS NULL;

        -- Track progress (log every 10 batches)
        IF (batch_count % 10 = 0) THEN
            elapsed_seconds := DATEDIFF(SECOND, start_time, CURRENT_TIMESTAMP());
            batch_time := DATEDIFF(MILLISECOND, batch_start_time, CURRENT_TIMESTAMP()) / 1000.0;
            -- Progress: Batch complete, remaining records
        END IF;

        -- Safety check: prevent infinite loop
        IF (batch_count > 300) THEN
            RETURN 'Migration incomplete: Stopped after 300 batches. ' || rows_remaining || ' records remaining.';
        END IF;
    END WHILE;

    -- Get final count to verify
    SELECT COUNT(*) INTO :final_count
    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
    WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
      AND CID IS NOT NULL
      AND CID_LEVEL_1 IS NULL;

    -- Final summary
    total_elapsed := DATEDIFF(SECOND, start_time, CURRENT_TIMESTAMP());
    result_message := 'Migration complete. Processed ' || batch_count ||
                     ' batches in ' || total_elapsed || ' seconds. ' ||
                     'Migrated: ' || (initial_count - final_count) || ' records. ' ||
                     'Remaining: ' || final_count || ' records.';

    RETURN result_message;
END;
$$;

