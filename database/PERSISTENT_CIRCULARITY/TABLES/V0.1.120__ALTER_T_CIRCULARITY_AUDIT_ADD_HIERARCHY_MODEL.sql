-- Add HIERARCHY_MODEL column to T_CIRCULARITY_AUDIT
-- Separated from V0.1.119 to avoid ambiguous column error in DEV
-- DEV and TEST already have this column, PROD needs it
-- Note: No DEFAULT clause to avoid triggering validation issues

USE ROLE {{ sch_role_persistent_circularity }};

-- Add HIERARCHY_MODEL column (supports CID hierarchy)
ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
ADD COLUMN IF NOT EXISTS HIERARCHY_MODEL VARCHAR(50);
