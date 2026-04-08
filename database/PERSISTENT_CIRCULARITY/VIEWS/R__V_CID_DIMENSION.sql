USE ROLE {{ sch_role_persistent_circularity }};

CREATE OR REPLACE VIEW PERSISTENT_CIRCULARITY.V_CID_DIMENSION AS


SELECT
    -- Primary CID identifier
    "C SID" AS CID,

    -- CID hierarchy levels (8 levels) - these contain the full path from root to this CID
    "CID Node 1" AS CID_Level_1,
    "CID Node 2" AS CID_Level_2,
    "CID Node 3" AS CID_Level_3,
    "CID Node 4" AS CID_Level_4,
    "CID Node 5" AS CID_Level_5,
    "CID Node 6" AS CID_Level_6,
    "CID Node 7" AS CID_Level_7,
    "CID Node 8" AS CID_Level_8,

    -- CID Node Names for each level
    "CID Node Name 1" AS CID_Level_1_Name,
    "CID Node Name 2" AS CID_Level_2_Name,
    "CID Node Name 3" AS CID_Level_3_Name,
    "CID Node Name 4" AS CID_Level_4_Name,
    "CID Node Name 5" AS CID_Level_5_Name,
    "CID Node Name 6" AS CID_Level_6_Name,
    "CID Node Name 7" AS CID_Level_7_Name,
    "CID Node Name 8" AS CID_Level_8_Name,

    -- CID metadata
    "CID Node Name" AS CID_NODE_NAME,  -- Name of this specific CID node
    "CID Tree Level" AS CID_TREE_LEVEL,  -- Which level (1-8) this CID is at
    "CID Parent CID" AS CID_PARENT_CID,
    "CID Tree Path" AS CID_TREE_PATH,
    "CID Department" AS CID_DEPARTMENT,
    "CID Business Unit" AS CID_BUSINESS_UNIT,
    LEFT("CID Department", 4) AS DIVISION_CODE,  -- For RLS matching
    LEFT("CID Business Unit", 2) AS BA_CODE,  -- Business Area code

    -- Product line info (for reference)
    "CID Product Line" AS CID_PRODUCT_LINE_BREADCRUMB,
    "CID Product Code" AS CID_PRODUCT_CODE,
    "CID Product Desc" AS CID_PRODUCT_DESC,
    "CID Product Line 1 Code" AS CID_PL1_CODE,
    "CID Product Line 1 Desc" AS CID_PL1_DESC,
    "CID Product Line 2 Code" AS CID_PL2_CODE,
    "CID Product Line 2 Desc" AS CID_PL2_DESC,
    "CID Product Line 3 Code" AS CID_PL3_CODE,
    "CID Product Line 3 Desc" AS CID_PL3_DESC,
    "CID Product Line" AS CID_PRODUCT_LINE,  -- Keep original for compatibility
    "GP SID" AS RELATED_GP_ID  -- Related GPID if available

FROM PERSISTENT_COMMON."Dimension Product Line GPID CID"

WHERE "Source System" = 'MD_ABBPRODUCTS'
    AND "C SID" IS NOT NULL
    AND "C SID" != '';  -- Exclude empty CID values (these are GPID entries)

