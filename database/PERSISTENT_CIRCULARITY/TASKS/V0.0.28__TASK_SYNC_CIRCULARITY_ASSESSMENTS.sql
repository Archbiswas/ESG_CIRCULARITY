USE ROLE {{ sch_role_persistent_circularity }};

-- Create task to sync products daily
CREATE OR REPLACE TASK PERSISTENT_CIRCULARITY.TASK_SYNC_CIRCULARITY_ASSESSMENTS
    WAREHOUSE = WH_ESG_CIRCULARITY
    SCHEDULE = 'USING CRON 0 14 * * * UTC'
    COMMENT = 'Daily sync of products from Dimension Product Line to Circularity Assessments'
AS
    CALL PERSISTENT_CIRCULARITY.USP_SYNC_CIRCULARITY_ASSESSMENTS(
        0,                                    -- ACTIVITYLOGID (0 for scheduled runs)
        'T_CIRCULARITY_ASSESSMENTS',        -- TABLENAME
        'USP_SYNC_CIRCULARITY_ASSESSMENTS'  -- STOREDPROCNAME
    );

-- Resume (enable) the task
ALTER TASK PERSISTENT_CIRCULARITY.TASK_SYNC_CIRCULARITY_ASSESSMENTS RESUME;