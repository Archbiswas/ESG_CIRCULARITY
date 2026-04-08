USE ROLE {{ sch_role_persistent_circularity }};

-- Create task to execute the CID level migration procedure once
-- Task created in SUSPENDED state - must be manually resumed after dependent task is created
-- NOTE: File version 0.0.114 prevents execution in TEST/PROD (version < last deployed 0.1.113)
--       When ready to execute: Rename to V0.1.114 and redeploy
CREATE OR REPLACE TASK PERSISTENT_CIRCULARITY.TASK_MIGRATE_CID_LEVEL_DATA
    WAREHOUSE = WH_ESG_CIRCULARITY
    SCHEDULE = 'USING CRON * * * * * UTC'
    COMMENT = 'One-time task to populate CID_LEVEL columns in assessments'
AS
    CALL PERSISTENT_CIRCULARITY.USP_MIGRATE_CID_LEVEL_DATA(10000);
