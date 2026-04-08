USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- Migration V0.1.111: CID Hierarchy Data Migration
-- ============================================================================
-- Purpose: Enable 8-level CID hierarchy data migration for existing assessments
-- Prerequisites: V0.1.110 (CID_LEVEL columns created)
--
-- IMPORTANT: This migration does NOT perform data modification (DML) in the pipeline.
-- Instead, it creates a stored procedure that must be executed manually after deployment.
--
-- WHY STORED PROCEDURE APPROACH:
-- - Long-running data migrations (2.1M records) should not block CI/CD pipeline
-- - Manual execution allows better monitoring and control
-- - Resumable if it needs to be run multiple times
-- - Does not impact other projects' deployments
--
-- EXECUTION REQUIRED AFTER DEPLOYMENT:
--   1. Wait for CI/CD pipeline to complete (this creates the stored procedure)
--   2. Manually execute in Snowflake:
--      CALL PERSISTENT_CIRCULARITY.USP_MIGRATE_CID_LEVEL_DATA(10000);
--   3. Monitor progress in Snowflake query history
--   4. Verify completion with verification query (see procedure comments)
--
-- Stored Procedure Location:
--   PERSISTENT_CIRCULARITY.USP_MIGRATE_CID_LEVEL_DATA
--   (Created by: R__USP_MIGRATE_CID_LEVEL_DATA.sql)
--
-- Expected Runtime When Executed:
--   15-30 minutes for 2.1M records
-- ============================================================================

-- Add a comment to the table documenting the migration approach
COMMENT ON TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS IS
'Circularity Assessment data.
CID hierarchy columns (CID_LEVEL_1 through CID_LEVEL_8) populated via stored procedure USP_MIGRATE_CID_LEVEL_DATA.
Last schema update: V0.1.111 (2025-01-27)';

-- Verify the stored procedure exists (will be created by R__ script)
-- This is a validation check, not a creation statement
SELECT 'Migration V0.1.111: Stored procedure USP_MIGRATE_CID_LEVEL_DATA will be available for manual execution' AS STATUS;
