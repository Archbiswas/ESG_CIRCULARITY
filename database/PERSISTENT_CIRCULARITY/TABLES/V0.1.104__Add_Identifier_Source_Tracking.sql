USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- Migration V0.1.104: Add Identifier Source Tracking
-- ============================================================================
-- Purpose: Add identifier tracking columns to support manual entry with verification
-- This allows users to create assessments for identifiers not yet in dimension tables
-- (new products, sync delays, development products) while maintaining data quality
--
-- IMPORTANT: This migration does NOT perform data backfill (DML) in the pipeline.
-- Data backfill is done via stored procedure USP_BACKFILL_IDENTIFIER_SOURCE
--
-- EXECUTION REQUIRED AFTER DEPLOYMENT:
--   CALL PERSISTENT_CIRCULARITY.USP_BACKFILL_IDENTIFIER_SOURCE();
--
-- Stored Procedure Location:
--   PERSISTENT_CIRCULARITY.USP_BACKFILL_IDENTIFIER_SOURCE
--   (Created by: R__USP_BACKFILL_IDENTIFIER_SOURCE.sql)
-- ============================================================================

-- Add identifier tracking columns
ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
ADD COLUMN IF NOT EXISTS IDENTIFIER_SOURCE VARCHAR(50);

ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
ADD COLUMN IF NOT EXISTS IDENTIFIER_LEVEL VARCHAR(50);

ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
ADD COLUMN IF NOT EXISTS IDENTIFIER_VERIFIED_DATE TIMESTAMP_NTZ;

-- Add comments for documentation
COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS.IDENTIFIER_SOURCE IS
'Source of identifier: VERIFIED (found in dimension table), MANUAL_ENTRY (user entered), EXCEL_IMPORT (from uploaded file). Backfill via USP_BACKFILL_IDENTIFIER_SOURCE procedure.';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS.IDENTIFIER_LEVEL IS
'Hierarchy level of identifier: Product Group, Product Line 1/2/3, GP ID, CID Product Group, CID Line 1/2/3, CID';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS.IDENTIFIER_VERIFIED_DATE IS
'Date when identifier was verified (found in dimension table)';
