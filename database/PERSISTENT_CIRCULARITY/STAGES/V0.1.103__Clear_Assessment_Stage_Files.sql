USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- Migration V0.1.103: Clear Assessment Stage Files
-- ============================================================================
-- Purpose: Remove all files from the assessment stage (cleanup operation)
--
-- IMPORTANT: This migration does NOT perform file removal (DML) in the pipeline.
-- File removal is done via stored procedure USP_CLEAR_ASSESSMENT_STAGE_FILES
--
-- EXECUTION REQUIRED AFTER DEPLOYMENT (if cleanup needed):
--   CALL PERSISTENT_CIRCULARITY.USP_CLEAR_ASSESSMENT_STAGE_FILES();
--
-- Stored Procedure Location:
--   PERSISTENT_CIRCULARITY.USP_CLEAR_ASSESSMENT_STAGE_FILES
--   (Created by: R__USP_CLEAR_ASSESSMENT_STAGE_FILES.sql)
--
-- NOTE: This is typically a one-time cleanup operation. Only execute if you
--       need to clear the stage for maintenance purposes.
-- ============================================================================

-- Add a comment documenting the cleanup procedure
COMMENT ON STAGE PERSISTENT_CIRCULARITY.CIRCULARITY_STAGE IS
'Stage for circularity assessment file uploads.
Cleanup via USP_CLEAR_ASSESSMENT_STAGE_FILES procedure if needed.';

-- Verification query (informational only, no data modification)
SELECT 'Migration V0.1.103: Stage cleanup procedure will be available for manual execution' AS STATUS;
