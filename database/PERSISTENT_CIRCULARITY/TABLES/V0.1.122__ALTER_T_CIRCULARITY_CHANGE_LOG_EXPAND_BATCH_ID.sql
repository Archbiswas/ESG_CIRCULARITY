-- Expand BATCH_ID column from VARCHAR(36) to VARCHAR(255)
-- Original size was for UUIDs, but we use filename_filesize pattern which can be longer

ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
MODIFY COLUMN BATCH_ID VARCHAR(255);

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG.BATCH_ID IS 'Identifier grouping all changes from a single assessment action (filename_filesize or UUID)';
