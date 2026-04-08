USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- Migration V0.1.107: Backfill Division for Manual Entries
-- ============================================================================
-- Purpose: Fix RLS filtering for manual entries by backfilling Division column
-- from TEMP_DIVISION
--
-- IMPORTANT: This migration does NOT perform data backfill (DML) in the pipeline.
-- Data backfill is done via stored procedure USP_BACKFILL_DIVISION_FOR_MANUAL_ENTRIES
--
-- EXECUTION REQUIRED AFTER DEPLOYMENT:
--   CALL PERSISTENT_CIRCULARITY.USP_BACKFILL_DIVISION_FOR_MANUAL_ENTRIES();
--
-- Stored Procedure Location:
--   PERSISTENT_CIRCULARITY.USP_BACKFILL_DIVISION_FOR_MANUAL_ENTRIES
--   (Created by: R__USP_BACKFILL_DIVISION_FOR_MANUAL_ENTRIES.sql)
-- ============================================================================

-- Add a comment documenting the manual execution requirement
COMMENT ON TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS IS
'Circularity Assessment data.
Manual entries require Division backfill via USP_BACKFILL_DIVISION_FOR_MANUAL_ENTRIES procedure.
Last schema update: V0.1.112 (2025-01-27)';

-- Verification query (informational only, no data modification)
SELECT 'Migration V0.1.107: Division backfill procedure will be available for manual execution' AS STATUS;
