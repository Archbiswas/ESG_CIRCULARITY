USE ROLE {{ sch_role_persistent_circularity }};

-- Updated: Force view recreation after adding CID Level 1-8 columns
-- View for confirmed assessments (approved only) with RLS for reporting
CREATE OR REPLACE SECURE VIEW PERSISTENT_CIRCULARITY.V_CONFIRMED_ASSESSMENTS_WITH_RLS AS

SELECT *

FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS t


JOIN TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2)) r
    -- RLS applies based on hierarchy model:
    -- For both Product Line (GPID) and Offering Tree (CID): use Division column
    -- Unified table stores Division for both hierarchy models
    -- IMPORTANT: Use COALESCE(TEMP_DIVISION, "Division") to include manual entries with unverified identifiers
    ON (
        (t.HIERARCHY_MODEL = 'Product Line (GPID)' AND LEFT(COALESCE(t.TEMP_DIVISION, t."Division"), 4) = r.DIVISION)
        OR
        (t.HIERARCHY_MODEL = 'Offering Tree (CID)' AND LEFT(COALESCE(t.TEMP_DIVISION, t."Division"), 4) = r.DIVISION)
    )

WHERE t.APPROVAL_STATUS = 'APPROVED';  