USE ROLE {{ sch_role_persistent_circularity }};

-- Create task to fix CID HIERARCHY_LEVEL in changelog
-- This task runs AFTER TASK_MIGRATE_CID_LEVEL_DATA completes
-- Task created in SUSPENDED state - will be resumed with parent task
-- NOTE: File version 0.0.115 prevents execution in TEST/PROD (version < last deployed 0.1.113)
--       When ready to execute: Rename to V0.1.115 and redeploy
CREATE OR REPLACE TASK PERSISTENT_CIRCULARITY.TASK_FIX_CID_HIERARCHY_LEVEL
    WAREHOUSE = WH_ESG_CIRCULARITY
    AFTER PERSISTENT_CIRCULARITY.TASK_MIGRATE_CID_LEVEL_DATA
AS
    CALL PERSISTENT_CIRCULARITY.USP_FIX_CID_HIERARCHY_LEVEL();
