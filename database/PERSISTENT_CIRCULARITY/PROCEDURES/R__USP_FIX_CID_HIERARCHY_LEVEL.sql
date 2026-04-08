-- ============================================================================
-- Stored Procedure: Fix CID Changelog Hierarchy Level
-- ============================================================================
-- Purpose: Update changelog entries with HIERARCHY_LEVEL='CID' to use correct
--          level (1-8) based on CID_TREE_LEVEL from V_CID_DIMENSION
-- Author: System
-- Date: 2025-10-30
-- Related: Bug fix for "Division: Unknown" in validation tab
-- ============================================================================

USE ROLE {{ sch_role_persistent_circularity }};

CREATE OR REPLACE PROCEDURE PERSISTENT_CIRCULARITY.USP_FIX_CID_HIERARCHY_LEVEL()
RETURNS VARCHAR
LANGUAGE SQL
EXECUTE AS CALLER
AS
$$
DECLARE
    ROWS_AFFECTED INTEGER DEFAULT 0;
    ERROR_MSG VARCHAR DEFAULT '';
BEGIN
    -- ========================================================================
    -- Step 1: Validate - Count how many rows will be affected
    -- ========================================================================
    SELECT COUNT(*)
    INTO :ROWS_AFFECTED
    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
    WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
      AND HIERARCHY_LEVEL = 'CID'
      AND (IS_VALIDATED IS NULL OR IS_VALIDATED = FALSE)
      AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL);

    -- If no rows to update, return success message
    IF (:ROWS_AFFECTED = 0) THEN
        RETURN 'SUCCESS: No changelog entries need correction. All CID entries use proper hierarchy levels (CID Level 1-8).';
    END IF;

    -- ========================================================================
    -- Step 2: Update - Fix HIERARCHY_LEVEL='CID' to proper level (1-8)
    -- ========================================================================
    -- Use V_CID_DIMENSION.CID_TREE_LEVEL to determine correct level
    -- CID Level X = CID_TREE_LEVEL - 1 (ROOT is level 1)

    MERGE INTO PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG AS TARGET
    USING (
        SELECT
            cl.CHANGE_ID,
            cl.IDENTIFIER,
            'CID Level ' || (d.CID_TREE_LEVEL - 1) AS CORRECT_HIERARCHY_LEVEL
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
        JOIN PERSISTENT_CIRCULARITY.V_CID_DIMENSION d
          ON cl.IDENTIFIER = d.CID
        WHERE cl.HIERARCHY_MODEL = 'Offering Tree (CID)'
          AND cl.HIERARCHY_LEVEL = 'CID'
          AND (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
          AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
          AND d.CID_TREE_LEVEL IS NOT NULL
    ) AS SOURCE
    ON TARGET.CHANGE_ID = SOURCE.CHANGE_ID
    WHEN MATCHED THEN UPDATE SET
        TARGET.HIERARCHY_LEVEL = SOURCE.CORRECT_HIERARCHY_LEVEL;

    -- ========================================================================
    -- Step 3: Return success message with count
    -- ========================================================================
    RETURN 'SUCCESS: Updated ' || :ROWS_AFFECTED || ' changelog entries from HIERARCHY_LEVEL=''CID'' to proper levels (CID Level 1-8).';

EXCEPTION
    WHEN OTHER THEN
        ERROR_MSG := 'ERROR: ' || SQLERRM;
        RETURN :ERROR_MSG;
END;
$$;

-- GRANT EXECUTE permissions
GRANT USAGE ON PROCEDURE PERSISTENT_CIRCULARITY.USP_FIX_CID_HIERARCHY_LEVEL()
TO ROLE {{ sch_role_persistent_circularity }};
