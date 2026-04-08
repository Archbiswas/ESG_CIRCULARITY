USE ROLE {{ sch_role_persistent_circularity }};

-- Updated: Force view recreation after adding CID Level 1-8 columns
CREATE OR REPLACE SECURE VIEW PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS AS

SELECT *
FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS t




JOIN TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2)) r



    -- RLS applies based on hierarchy model:
    -- For both Product Line (GPID) and Offering Tree (CID): use Division column
    -- Unified table stores Division for both hierarchy models

    ON (
        (t.HIERARCHY_MODEL = 'Product Line (GPID)' AND LEFT(t."Division", 4) = r.DIVISION)
        OR
        (t.HIERARCHY_MODEL = 'Offering Tree (CID)' AND LEFT(t."Division", 4) = r.DIVISION)

    );   

