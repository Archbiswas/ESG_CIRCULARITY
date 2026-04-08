USE ROLE {{ sch_role_persistent_circularity }};

-- Create task to sync CID products daily
-- This is a daily maintenance task (runs 3 PM UTC)
-- Syncs new CIDs from dimension to T_CIRCULARITY_ASSESSMENTS
CREATE OR REPLACE TASK PERSISTENT_CIRCULARITY.TASK_SYNC_CID_ASSESSMENTS
    WAREHOUSE = WH_ESG_CIRCULARITY
    SCHEDULE = 'USING CRON 0 15 * * * UTC'
    COMMENT = 'Daily sync of CID products from Dimension Product Line to Circularity Assessments'
AS
    CALL PERSISTENT_CIRCULARITY.USP_SYNC_CID_ASSESSMENTS(
        0,                                    -- ACTIVITYLOGID (0 for scheduled runs)
        'T_CIRCULARITY_ASSESSMENTS',        -- TABLENAME
        'USP_SYNC_CID_ASSESSMENTS'          -- STOREDPROCNAME
    );

-- Resume (enable) the task
ALTER TASK PERSISTENT_CIRCULARITY.TASK_SYNC_CID_ASSESSMENTS RESUME;
