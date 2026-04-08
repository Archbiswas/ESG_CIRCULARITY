USE ROLE {{ sch_role_persistent_circularity }};

-- Resume the CID migration tasks after both are created
-- This allows both tasks to be created in suspended state before starting execution
-- NOTE: File version 0.0.117 prevents execution in TEST/PROD (version < last deployed 0.1.113)
--       When ready to execute: Rename to V0.1.117 and redeploy

-- Resume the dependent task first (required order)
ALTER TASK PERSISTENT_CIRCULARITY.TASK_FIX_CID_HIERARCHY_LEVEL RESUME;

-- Resume the root task last (this will trigger the chain)
ALTER TASK PERSISTENT_CIRCULARITY.TASK_MIGRATE_CID_LEVEL_DATA RESUME;
