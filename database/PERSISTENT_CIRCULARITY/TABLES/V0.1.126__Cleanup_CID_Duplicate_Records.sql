-- ============================================================================
-- Migration: Cleanup CID Duplicate Records
-- Purpose: Remove duplicate CID assessment records caused by sync procedure
--          before the QUALIFY ROW_NUMBER() fix was applied
--
-- Root Cause: CID sync procedure was creating duplicates from source table
--             that had duplicate CID entries in the join
--
-- Solution: Keep one record per CID (best one based on status and recency)
--           Delete all other duplicates
--
-- Selection Criteria for record to KEEP:
--   1. APPROVAL_STATUS = 'APPROVED' preferred over NULL
--   2. Most recent LAST_MODIFIED
--
-- Approach: Since table has no unique row ID, we use a 6-step process:
--   1. Backup duplicates being deleted
--   2. Create temp table with records to KEEP (one per CID)
--   3. Delete ALL CID records
--   4. Re-insert the records to keep
--   5. Drop temp table
--   6. Reset changelog for CIDs with missing data (so they can be re-applied)
-- ============================================================================

USE ROLE {{ sch_role_persistent_circularity }};

-- Step 1: Create backup table of duplicates being deleted (for audit trail)
-- This captures all records that will be removed (row_number > 1)
CREATE TABLE IF NOT EXISTS PERSISTENT_CIRCULARITY.T_CID_DUPLICATES_BACKUP_20260107 AS
SELECT *
FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
  AND CID IN (
    -- Only backup CIDs that actually have duplicates
    SELECT CID
    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
    WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
    GROUP BY CID
    HAVING COUNT(*) > 1
  )
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY CID
    ORDER BY
        CASE WHEN APPROVAL_STATUS = 'APPROVED' THEN 0 ELSE 1 END,
        LAST_MODIFIED DESC NULLS LAST
) > 1;

-- Step 2: Create temporary table with records to KEEP (exactly one per CID)
CREATE OR REPLACE TEMPORARY TABLE PERSISTENT_CIRCULARITY.T_CID_RECORDS_TO_KEEP AS
SELECT *
FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
QUALIFY ROW_NUMBER() OVER (
    PARTITION BY CID
    ORDER BY
        CASE WHEN APPROVAL_STATUS = 'APPROVED' THEN 0 ELSE 1 END,
        LAST_MODIFIED DESC NULLS LAST
) = 1;

-- Step 3: Delete ALL CID records from main table
DELETE FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
WHERE HIERARCHY_MODEL = 'Offering Tree (CID)';

-- Step 4: Re-insert the deduplicated records
INSERT INTO PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
SELECT * FROM PERSISTENT_CIRCULARITY.T_CID_RECORDS_TO_KEEP;

-- Step 5: Drop temporary table (cleanup)
DROP TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_CID_RECORDS_TO_KEEP;

-- Step 6: Reset changelog entries for CIDs where data is missing
-- These were marked APPLIED_TO_MAIN=TRUE but the sync procedure overwrote the data
-- Resetting allows users to re-apply via Admin tab "Stuck Changes" feature
UPDATE PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
SET APPLIED_TO_MAIN = FALSE
WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
  AND APPLIED_TO_MAIN = TRUE
  AND IDENTIFIER IN (
    -- CIDs where assessment has no KPI data (apply succeeded but data was lost)
    SELECT CID
    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
    WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
      AND ("KPI_Ratio" IS NULL OR "KPIs_fulfilled" IS NULL)
  );