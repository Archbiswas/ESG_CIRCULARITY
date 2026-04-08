-- Add source tracking and division columns to T_CIRCULARITY_CHANGE_LOG
-- These columns enable filtering by division and tracking assessment source level

-- DIVISION: The division of the assessed item (for fast filtering without JOINs)
ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
ADD COLUMN IF NOT EXISTS DIVISION VARCHAR(255);

-- SOURCE_IDENTIFIER: The identifier where the user made the assessment (before cascade)
-- e.g., if user assesses at Product Line 2 "ABC", this stores "ABC"
ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
ADD COLUMN IF NOT EXISTS SOURCE_IDENTIFIER VARCHAR(255);

-- SOURCE_HIERARCHY_LEVEL: The hierarchy level where assessment was made
-- e.g., "Product Line 2", "CID Level 3", "GP ID"
ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
ADD COLUMN IF NOT EXISTS SOURCE_HIERARCHY_LEVEL VARCHAR(50);

-- BATCH_ID: Identifier to group all changes from a single assessment action
-- Uses filename_filesize pattern for Excel uploads, UUID for manual entries
-- Useful for "approve all from this batch" functionality
ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
ADD COLUMN IF NOT EXISTS BATCH_ID VARCHAR(255);

-- Add comments
COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG.DIVISION IS 'Division of the assessed item for fast filtering';
COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG.SOURCE_IDENTIFIER IS 'Identifier where user made the assessment (before cascade to children)';
COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG.SOURCE_HIERARCHY_LEVEL IS 'Hierarchy level where assessment was made (e.g., Product Line 2)';
COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG.BATCH_ID IS 'Identifier grouping all changes from a single assessment action (filename_filesize or UUID)';
